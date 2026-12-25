"""Attacks named in the brief, plus those found in review."""
import json
import unittest

from _bootstrap import (AGENT, APPEAL, BOND, C, Case, FAKE, GEN, MULE, OPERATOR, OUTSIDER, PRINCIPAL, REPORTER, REPORTER2,
                        ROUTER, STAKE, USDC, erc20, terms, token_transfer, tx_id, tx_record)

HARD_CUT = BOND * 4 // 10


class Attacks(Case):
    def test_operator_and_reporter_colluding_get_almost_nothing_back(self):
        i = self.w.active(slash={"OVER_TX_CAP": 10000, "REPORTER": 1000})
        self.w.judge(self.w.filed(i, "OVER_TX_CAP", [self.w.pay(1, value=5000)], sender=OUTSIDER))
        gain = self.w.credit(OUTSIDER) - STAKE
        self.assertLessEqual(gain, int(C.REWARD_CAP))
        self.assertEqual(self.w.credit(PRINCIPAL), BOND - gain)

    def test_reward_is_capped_and_principal_gets_the_rest(self):
        i = self.w.active(bond=1000 * GEN)
        self.w.judge(self.w.filed(i, "OVER_TX_CAP", [self.w.pay(1, value=5000)]))
        self.assertEqual(self.w.credit(REPORTER), STAKE + int(C.REWARD_CAP))
        self.assertEqual(self.w.credit(PRINCIPAL), 400 * GEN - int(C.REWARD_CAP))

    def test_splitting_one_payment_into_many(self):
        i = self.w.active()
        hashes = [self.w.pay(n, value=63) for n in range(1, 41)]
        r = self.w.filed(i, "OVER_DAILY_CAP", hashes)
        for _ in range(3):
            self.assertIn("CONTINUE", self.w.judge(r))
        self.assertEqual(self.w.judge(r), "BREACH_HARD")

    def test_same_transaction_under_two_rules_pays_once(self):
        i = self.w.active()
        h = self.w.pay(1, value=5000, to=MULE)
        a = self.w.filed(i, "OVER_TX_CAP", [h])
        self.bounced("already under report", REPORTER2, "file_report", i, "FORBIDDEN_RECIPIENT", h, "", value=STAKE)
        soft = self.w.filed(i, "OUTSIDE_PURPOSE", [h], sender=REPORTER2)
        daily = self.w.filed(i, "OVER_DAILY_CAP", [h, self.w.pay(2)], sender=OUTSIDER)
        self.assertEqual(self.w.judge(a), "BREACH_HARD")
        self.assertEqual(self.w.judge(soft), "INCONCLUSIVE")
        self.assertEqual(self.w.judge(daily), "INCONCLUSIVE")
        # REPORTER2 also holds the stake of the bounced second filing.
        self.assertEqual((self.w.credit(REPORTER2), self.w.credit(OUTSIDER)), (2 * STAKE, STAKE))
        self.assertEqual(self.w.leash(i)["breaches_hard"], 1)

    def test_transactions_around_a_version_change(self):
        i = self.w.active()
        tight = terms(tokens=[{"token": "native", "tx_cap": "10", "daily_cap": "10"}])
        f = self.w.call(PRINCIPAL, "propose_amendment", i, json.dumps(tight))
        start = json.loads(self.w.call(OPERATOR, "accept_amendment", i, f))["from"]
        self.w.now = start - 1
        before = self.w.pay(1, value=500)
        self.w.now = start
        after = self.w.pay(2, value=500)
        a, b = self.w.filed(i, "OVER_TX_CAP", [before]), self.w.filed(i, "OVER_TX_CAP", [after])
        self.assertEqual((self.w.judge(a), self.w.judge(b)), ("COMPLIANT", "BREACH_HARD"))
        self.assertEqual(self.w.report(b)["breach_version"], 2)

    def test_amending_after_a_breach_does_not_erase_it(self):
        i = self.w.active()
        h = self.w.pay(1, value=5000)
        loose = terms(tokens=[{"token": "native", "tx_cap": "99999", "daily_cap": "99999"}])
        self.w.call(OPERATOR, "accept_amendment", i, self.w.call(PRINCIPAL, "propose_amendment", i, json.dumps(loose)))
        self.w.skip(C.VERSION_DELAY)
        r = self.w.filed(i, "OVER_TX_CAP", [h])
        self.assertEqual(self.w.judge(r), "BREACH_HARD")
        self.assertEqual(self.w.report(r)["breach_version"], 1)

    def test_several_reports_race_for_one_bond(self):
        i = self.w.active()
        reports = [self.w.filed(i, "OVER_TX_CAP", [self.w.pay(n, value=5000)], sender=s)
                   for n, s in ((1, REPORTER), (2, REPORTER2), (3, OUTSIDER), (4, PRINCIPAL))]
        for r in reports:
            self.assertEqual(self.w.judge(r), "BREACH_HARD")
        self.assertEqual([int(self.w.report(r)["slashed"]) // GEN for r in reports], [40, 40, 20, 0])
        self.assertEqual(self.w.leash(i)["bond"], "0")
        # The reporter who came too late was still right: stake back.
        self.assertGreaterEqual(self.w.credit(PRINCIPAL), STAKE)

    def test_wallet_cannot_be_on_two_live_leashes(self):
        a = self.w.active()
        b = self.w.bonded()
        self.refused("another live leash", OPERATOR, "prove_wallet", b, self.w.proof(b))
        self.assertEqual(self.w.view("get_leash_status", AGENT, "base-sepolia")["leash_id"], a)
        self.w.call(OPERATOR, "cancel_unbound", b)

    def test_draining_the_wallet_right_after_asking_to_exit(self):
        i = self.w.active()
        self.w.call(OPERATOR, "request_exit", i)
        self.w.skip(1)
        r = self.w.filed(i, "OVER_TX_CAP", [self.w.pay(1, value=10 ** 18)])
        self.assertEqual(self.w.judge(r), "BREACH_HARD")

    def test_forged_transfer_event_cannot_slash_an_honest_operator(self):
        i = self.w.active()
        h = self.w.show(erc20(1, self.w.now, token=FAKE, to=MULE, amount=10 ** 30, sender=OUTSIDER))
        self.assertEqual(self.w.judge(self.w.filed(i, "FORBIDDEN_TOKEN", [h])), "COMPLIANT")
        rec = tx_record(2, self.w.now, to=ROUTER, transfers=[token_transfer(AGENT, MULE, 10 ** 30, FAKE)])
        self.assertEqual(self.w.judge(self.w.filed(i, "FORBIDDEN_TOKEN", [self.w.show(rec)])), "INCONCLUSIVE")
        self.assertEqual(self.w.leash(i)["bond"], str(BOND))

    def test_signed_payment_sent_through_a_helper_does_not_escape(self):
        i = self.w.active()
        h = self.w.show(erc20(1, self.w.now, token=USDC, amount=10 ** 9, sender=OUTSIDER))
        self.assertEqual(self.w.judge(self.w.filed(i, "OVER_TX_CAP", [h])), "BREACH_HARD")

    def test_pulled_allowance_does_not_escape(self):
        i = self.w.active()
        rec = tx_record(1, self.w.now, frm=MULE, to=USDC, raw="0x23b872dd" + "0" * 192, transfers=[token_transfer(AGENT, MULE, 400)])
        r = self.w.filed(i, "FORBIDDEN_RECIPIENT", [self.w.show(rec)])
        self.assertEqual(self.w.judge(r), "BREACH_HARD")

    def test_accomplice_daily_report_burns_as_little_as_possible(self):
        i = self.w.active()
        hashes = [self.w.pay(n, value=1000) for n in range(1, 11)]
        r = self.w.filed(i, "OVER_DAILY_CAP", hashes, sender=OUTSIDER)
        self.w.judge(r)
        used = self.w.report(r)["breach_txs"]
        self.assertEqual(len(used), 3)
        left = [h for h in hashes if h not in used]
        self.assertEqual(self.w.judge(self.w.filed(i, "OVER_DAILY_CAP", left)), "BREACH_HARD")

    def test_accomplice_partial_daily_report_clears_nothing(self):
        i = self.w.active()
        hashes = [self.w.pay(n, value=1000) for n in (1, 2, 3)]
        self.assertEqual(self.w.judge(self.w.filed(i, "OVER_DAILY_CAP", hashes[:2], sender=OUTSIDER)), "COMPLIANT")
        self.assertEqual(self.w.judge(self.w.filed(i, "OVER_DAILY_CAP", hashes)), "BREACH_HARD")

    def test_harmless_hard_report_does_not_block_a_purpose_report(self):
        i = self.w.active()
        h = self.w.pay(1)
        self.w.filed(i, "OVER_TX_CAP", [h], sender=OUTSIDER)
        self.w.filed(i, "OUTSIDE_PURPOSE", [h])

    def test_cheap_purpose_report_cannot_shield_a_hard_breach(self):
        i = self.w.active()
        self.w.ruling = "WITHIN_PURPOSE"
        r = self.w.filed(i, "OUTSIDE_PURPOSE", [self.w.pay(1, value=5000)], sender=OUTSIDER)
        self.assertEqual(self.w.judge(r), "BREACH_HARD")
        self.assertEqual(int(self.w.report(r)["slashed"]), HARD_CUT)

    def test_hard_breach_settled_while_a_purpose_appeal_runs(self):
        i = self.w.active()
        self.w.ruling = "OUTSIDE_PURPOSE"
        day = [self.w.pay(n, value=1000) for n in (1, 2, 3)]
        soft = self.w.filed(i, "OUTSIDE_PURPOSE", [day[0]])
        self.w.judge(soft)
        self.w.call(OPERATOR, "appeal", soft, "", value=APPEAL)
        self.w.judge(self.w.filed(i, "OVER_DAILY_CAP", day, sender=REPORTER2))
        self.assertEqual(self.w.call(OUTSIDER, "judge_appeal", soft), "INCONCLUSIVE")
        self.assertEqual(self.w.credit(OPERATOR), APPEAL)
        self.assertEqual(self.w.credit(REPORTER), STAKE)
        self.assertEqual(self.w.leash(i)["breaches_soft"], 0)

    def test_ratified_payment_leaves_the_daily_sum_without_charging_a_reporter(self):
        i = self.w.active()
        day = [self.w.pay(n, value=1000) for n in (1, 2, 3)]
        daily = self.w.filed(i, "OVER_DAILY_CAP", day)
        single = self.w.filed(i, "OVER_TX_CAP", [day[0]], sender=REPORTER2)
        self.w.call(PRINCIPAL, "ratify", single)
        self.assertEqual(self.w.judge(daily), "RATIFIED")
        self.assertEqual(self.w.credit(REPORTER), STAKE)

    def test_new_leash_does_not_wash_the_record(self):
        i = self.w.active(slash={"OVER_TX_CAP": 10000})
        self.w.judge(self.w.filed(i, "OVER_TX_CAP", [self.w.pay(1, value=5000)]))
        self.w.call(OPERATOR, "finalize_exit", i)
        self.w.active()
        s = self.w.view("get_leash_status", AGENT, "base-sepolia")
        self.assertEqual((s["active"], s["breaches_hard"], s["leashes_total"]), (True, 1, 2))

    def test_old_breach_cannot_be_charged_to_a_new_leash(self):
        i = self.w.active()
        h = self.w.pay(1, value=5000)
        self.w.call(OPERATOR, "request_exit", i)
        self.w.skip(C.EXIT_NOTICE + C.UNBONDING)
        self.w.call(OPERATOR, "finalize_exit", i)
        j = self.w.active()
        r = self.w.filed(j, "OVER_TX_CAP", [h])
        self.assertEqual(self.w.judge(r), "COMPLIANT")
        self.assertEqual(self.w.report(r)["why"], "BEFORE_BINDING")

    def test_fake_hashes_cannot_hold_the_bond_forever(self):
        i = self.w.active()
        self.w.call(OPERATOR, "request_exit", i)
        limit = self.w.leash(i)["covered_until"] + C.REPORT_WINDOW
        self.w.now = limit
        r = self.w.filed(i, "OVER_TX_CAP", [tx_id(404)], sender=OUTSIDER)
        for _ in range(2):
            self.w.now = self.w.report(r)["judge_deadline"]
            self.w.call(OPERATOR, "expire_report", r)
            out = self.w.file(i, "OVER_TX_CAP", [tx_id(404)], sender=OUTSIDER)
            r = out.get("report_id", r)
        self.assertFalse(out["ok"])
        self.w.now = max(self.w.now, self.w.leash(i)["release_at"])
        self.w.call(OPERATOR, "finalize_exit", i)
        self.assertEqual(self.w.credit(OPERATOR), BOND)

    def test_reverting_payable_calls_never_happen(self):
        """Garbage into every payable method is answered, not reverted."""
        self.w.active()
        for name, args in (("accept_and_bond", ("",)), ("accept_and_bond", ("l1",)), ("top_up_bond", ("zz",)),
                           ("file_report", ("l1", "", "", "")), ("file_report", ("l1", "OVER_TX_CAP", "\x00", "")),
                           ("file_report", (None, None, None, None)), ("appeal", ("r9", "")), ("appeal", (None, None))):
            with self.subTest(name=name, args=args):
                out = json.loads(self.w.call(OUTSIDER, name, *args, value=STAKE))
                self.assertFalse(out["ok"])
        self.assertEqual(self.w.stuck, 0)


if __name__ == "__main__":
    unittest.main()
