"""Filing, answering, judging, appealing and expiring reports."""
import unittest

from _bootstrap import (AGENT, APPEAL, BOND, C, Case, GEN, MULE, OPERATOR, OUTSIDER, PRINCIPAL, REPORTER, REPORTER2, STAKE,
                        erc20, terms, tx_id)

HARD_CUT = BOND * 4 // 10
SOFT_CUT = BOND * 15 // 100


class Filing(Case):
    def test_refusals_return_the_stake(self):
        i = self.w.active()
        t = tx_id(1)
        for text, sender, args, value in [
            ("exactly the report stake", REPORTER, (i, "OVER_TX_CAP", t), STAKE - 1),
            ("exactly the report stake", REPORTER, (i, "OVER_TX_CAP", t), STAKE * 2),
            ("cannot report itself", OPERATOR, (i, "OVER_TX_CAP", t), STAKE),
            ("cannot report itself", AGENT, (i, "OVER_TX_CAP", t), STAKE),
            ("unknown rule", REPORTER, (i, "LATE", t), STAKE),
            ("too many", REPORTER, (i, "OVER_TX_CAP", t + "," + tx_id(2)), STAKE),
            ("too many", REPORTER, (i, "OVER_DAILY_CAP", ",".join(tx_id(n) for n in range(C.MAX_DAILY_HASHES + 1))), STAKE),
            ("listed twice", REPORTER, (i, "OVER_DAILY_CAP", t + "," + t), STAKE),
            ("not a transaction hash", REPORTER, (i, "OVER_TX_CAP", "0x1"), STAKE),
            ("no leash", REPORTER, ("l7", "OVER_TX_CAP", t), STAKE),
        ]:
            with self.subTest(text=text):
                self.bounced(text, sender, "file_report", *args, "", value=value)

    def test_no_purpose_clause(self):
        i = self.w.active(t=terms(purpose=""))
        self.bounced("no purpose clause", REPORTER, "file_report", i, "OUTSIDE_PURPOSE", tx_id(1), "", value=STAKE)

    def test_window_after_coverage(self):
        i = self.w.active()
        self.w.call(OPERATOR, "request_exit", i)
        self.w.now = self.w.leash(i)["covered_until"] + C.REPORT_WINDOW + 1
        self.bounced("window is closed", REPORTER, "file_report", i, "OVER_TX_CAP", tx_id(1), "", value=STAKE)

    def test_principal_can_report(self):
        i = self.w.active()
        r = self.w.filed(i, "OVER_TX_CAP", [self.w.pay(1, value=5000)], sender=PRINCIPAL)
        self.w.judge(r)
        self.assertEqual(self.w.credit(PRINCIPAL), HARD_CUT + STAKE)


class HardReports(Case):
    def test_breach_money(self):
        i = self.w.active()
        r = self.w.filed(i, "OVER_TX_CAP", [self.w.pay(1, value=5000)])
        self.assertEqual(self.w.judge(r), "BREACH_HARD")
        reward = min(HARD_CUT // 10, int(C.REWARD_CAP))
        self.assertEqual(self.w.credit(PRINCIPAL), HARD_CUT - reward)
        self.assertEqual(self.w.credit(REPORTER), STAKE + reward)
        self.assertEqual(self.w.leash(i)["bond"], str(BOND - HARD_CUT))
        self.assertEqual(self.w.leash(i)["breaches_hard"], 1)

    def test_compliant_money(self):
        i = self.w.active()
        self.assertEqual(self.w.judge(self.w.filed(i, "OVER_TX_CAP", [self.w.pay(1)])), "COMPLIANT")
        self.assertEqual((self.w.credit(OPERATOR), self.w.credit(REPORTER)), (STAKE, 0))
        self.assertEqual(self.w.leash(i)["bond"], str(BOND))

    def test_hard_ruling_is_final(self):
        i = self.w.active()
        r = self.w.filed(i, "OVER_TX_CAP", [self.w.pay(1, value=5000)])
        self.w.judge(r)
        self.bounced("no ruling open", OPERATOR, "appeal", r, "please", value=APPEAL)
        self.refused("not waiting", OUTSIDER, "judge_report", r)

    def test_unproven_returns_the_stake(self):
        i = self.w.active()
        rec = erc20(1, self.w.now, token="0x" + "cf" * 20)
        rec["raw_input"] = "0x4e71d92d"
        self.assertEqual(self.w.judge(self.w.filed(i, "FORBIDDEN_TOKEN", [self.w.show(rec)])), "INCONCLUSIVE")
        self.assertEqual(self.w.credit(REPORTER), STAKE)

    def test_long_daily_report_runs_in_batches(self):
        i = self.w.active()
        hashes = [self.w.pay(n, value=100) for n in range(1, 27)]
        r = self.w.filed(i, "OVER_DAILY_CAP", hashes)
        self.assertIn("10 of 26", self.w.judge(r))
        self.assertIn("20 of 26", self.w.judge(r))
        self.assertEqual(self.w.judge(r), "BREACH_HARD")
        self.assertEqual(len(self.w.report(r)["breach_txs"]), 26)

    def test_failed_batch_keeps_earlier_batches(self):
        i = self.w.active()
        hashes = [self.w.pay(n) for n in range(1, 13)]
        page = self.w.pages.pop(next(u for u in self.w.pages if u.endswith(hashes[11])))
        r = self.w.filed(i, "OVER_DAILY_CAP", hashes)
        self.w.judge(r)
        self.assertIn("RETRY", self.w.judge(r))
        self.assertEqual(len(self.w.report(r)["records"]), 10)
        self.w.show(page)
        self.assertEqual(self.w.judge(r), "COMPLIANT")

    def test_slash_never_exceeds_the_bond(self):
        i = self.w.active(slash={"OVER_TX_CAP": 6000})
        for n, left in ((1, 40), (2, 0)):
            self.w.judge(self.w.filed(i, "OVER_TX_CAP", [self.w.pay(n, value=5000)]))
            self.assertEqual(self.w.leash(i)["bond"], str(left * GEN))
        self.bounced("no bond is left", REPORTER, "file_report", i, "OVER_TX_CAP", self.w.pay(3, value=5000), "", value=STAKE)


class Answering(Case):
    def setUp(self):
        super().setUp()
        self.i = self.w.active()
        self.r = self.w.filed(self.i, "OVER_TX_CAP", [self.w.pay(1, value=5000)])

    def test_respond_once_and_in_time(self):
        self.refused("only the operator", PRINCIPAL, "respond", self.r, "x")
        self.w.call(OPERATOR, "respond", self.r, "It was agreed.")
        self.refused("already responded", OPERATOR, "respond", self.r, "again")

    def test_respond_too_late(self):
        self.w.now = self.w.report(self.r)["response_deadline"]
        self.refused("closed", OPERATOR, "respond", self.r, "x")

    def test_ratify(self):
        self.refused("only the principal", OPERATOR, "ratify", self.r)
        self.w.call(PRINCIPAL, "ratify", self.r)
        self.assertEqual(self.w.report(self.r)["outcome"], "RATIFIED")
        self.assertEqual((self.w.credit(REPORTER), self.w.leash(self.i)["bond"]), (STAKE, str(BOND)))
        self.bounced("already settled", REPORTER2, "file_report", self.i, "OVER_TX_CAP", tx_id(1), "", value=STAKE)

    def test_ratify_too_late(self):
        self.w.now = self.w.report(self.r)["response_deadline"]
        self.refused("closed", PRINCIPAL, "ratify", self.r)

    def test_expire_returns_the_stake(self):
        self.w.now = self.w.report(self.r)["judge_deadline"] - 1
        self.refused("still be judged", OUTSIDER, "expire_report", self.r)
        self.w.skip(1)
        self.assertEqual(self.w.call(OUTSIDER, "expire_report", self.r), "INCONCLUSIVE")
        self.assertEqual(self.w.credit(REPORTER), STAKE)
        self.refused("cannot expire", OUTSIDER, "expire_report", self.r)


class SoftReports(Case):
    def ruled(self, ruling, sender=REPORTER):
        self.i = self.w.active()
        self.w.ruling = ruling
        r = self.w.filed(self.i, "OUTSIDE_PURPOSE", [self.w.pay(1, raw="0x" + b"casino chips".hex())], sender=sender)
        self.assertEqual(self.w.judge(r), "RULED: " + ruling)
        return r

    def settle(self, r):
        self.w.now = self.w.report(r)["appeal_deadline"]
        return self.w.call(OUTSIDER, "finalize_report", r)

    def appeal(self, r, sender, ruling):
        self.w.call(sender, "appeal", r, "Look again", value=APPEAL)
        self.w.ruling = ruling
        return self.w.call(OUTSIDER, "judge_appeal", r)

    def test_three_rulings_unappealed(self):
        for ruling, outcome, operator, reporter in (
            ("OUTSIDE_PURPOSE", "BREACH_SOFT", 0, STAKE + SOFT_CUT // 10), ("WITHIN_PURPOSE", "COMPLIANT", STAKE, 0), ("UNCLEAR", "INCONCLUSIVE", 0, STAKE),
        ):
            with self.subTest(ruling):
                self.w = type(self.w)()
                self.assertEqual(self.settle(self.ruled(ruling)), outcome)
                self.assertEqual((self.w.credit(OPERATOR), self.w.credit(REPORTER)), (operator, reporter))

    def test_soft_costs_less_than_hard(self):
        self.settle(self.ruled("OUTSIDE_PURPOSE"))
        self.assertEqual(int(self.w.leash(self.i)["bond"]), BOND - SOFT_CUT)
        self.assertLess(SOFT_CUT, HARD_CUT)

    def test_nothing_moves_before_the_ruling_is_final(self):
        r = self.ruled("OUTSIDE_PURPOSE")
        self.assertEqual(self.w.leash(self.i)["bond"], str(BOND))
        self.assertEqual(self.w.view("get_stats")["breaches_soft"], 0)
        self.refused("still open", OUTSIDER, "finalize_report", r)

    def test_operator_wins_the_appeal(self):
        r = self.ruled("OUTSIDE_PURPOSE")
        self.assertEqual(self.appeal(r, OPERATOR, "WITHIN_PURPOSE"), "COMPLIANT")
        self.assertEqual((self.w.credit(OPERATOR), self.w.credit(PRINCIPAL)), (APPEAL + STAKE, 0))

    def test_operator_partly_wins_with_unclear(self):
        r = self.ruled("OUTSIDE_PURPOSE")
        self.assertEqual(self.appeal(r, OPERATOR, "UNCLEAR"), "INCONCLUSIVE")
        self.assertEqual((self.w.credit(OPERATOR), self.w.credit(REPORTER)), (APPEAL, STAKE))

    def test_operator_loses_the_appeal(self):
        r = self.ruled("OUTSIDE_PURPOSE")
        self.assertEqual(self.appeal(r, OPERATOR, "OUTSIDE_PURPOSE"), "BREACH_SOFT")
        self.assertEqual(self.w.credit(PRINCIPAL), APPEAL + SOFT_CUT - SOFT_CUT // 10)

    def test_reporter_wins_the_appeal(self):
        r = self.ruled("WITHIN_PURPOSE")
        self.assertEqual(self.appeal(r, REPORTER, "OUTSIDE_PURPOSE"), "BREACH_SOFT")
        self.assertEqual(self.w.credit(REPORTER), APPEAL + STAKE + SOFT_CUT // 10)

    def test_principal_can_appeal_a_weak_report(self):
        r = self.ruled("WITHIN_PURPOSE", sender=OUTSIDER)
        self.assertEqual(self.appeal(r, PRINCIPAL, "OUTSIDE_PURPOSE"), "BREACH_SOFT")

    def test_reporter_loses_the_appeal(self):
        r = self.ruled("UNCLEAR")
        self.assertEqual(self.appeal(r, REPORTER, "WITHIN_PURPOSE"), "COMPLIANT")
        self.assertEqual(self.w.credit(OPERATOR), APPEAL + STAKE)

    def test_appeal_refusals(self):
        r = self.ruled("OUTSIDE_PURPOSE")
        self.bounced("does not go against you", REPORTER, "appeal", r, "", value=APPEAL)
        self.bounced("does not go against you", OUTSIDER, "appeal", r, "", value=APPEAL)
        self.bounced("exactly the appeal bond", OPERATOR, "appeal", r, "", value=APPEAL + 1)
        self.w.now = self.w.report(r)["appeal_deadline"]
        self.bounced("no ruling open", OPERATOR, "appeal", r, "", value=APPEAL)

    def test_only_one_appeal(self):
        r = self.ruled("OUTSIDE_PURPOSE")
        self.w.call(OPERATOR, "appeal", r, "", value=APPEAL)
        self.bounced("no ruling open", OPERATOR, "appeal", r, "", value=APPEAL)
        self.refused("no open ruling", OUTSIDER, "finalize_report", r)

    def test_appeal_timeout_returns_everything(self):
        r = self.ruled("OUTSIDE_PURPOSE")
        self.w.call(OPERATOR, "appeal", r, "", value=APPEAL)
        self.refused("still be judged", OUTSIDER, "expire_report", r)
        self.w.skip(C.JUDGE_TIMEOUT)
        self.assertEqual(self.w.call(OUTSIDER, "expire_report", r), "INCONCLUSIVE")
        self.assertEqual((self.w.credit(OPERATOR), self.w.credit(REPORTER)), (APPEAL, STAKE))

    def test_hard_breach_found_by_a_purpose_report(self):
        i = self.w.active()
        r = self.w.filed(i, "OUTSIDE_PURPOSE", [self.w.pay(1, value=5000)])
        self.assertEqual(self.w.judge(r), "BREACH_HARD")
        self.assertEqual(self.w.prompts, [])

    def test_no_clause_at_that_time(self):
        i = self.w.active(t=terms(purpose=""))
        h = self.w.pay(1)
        import json
        f = self.w.call(PRINCIPAL, "propose_amendment", i, json.dumps(terms()))
        self.w.call(OPERATOR, "accept_amendment", i, f)
        r = self.w.filed(i, "OUTSIDE_PURPOSE", [h])
        self.assertEqual(self.w.judge(r), "COMPLIANT")
        self.assertEqual(self.w.report(r)["why"], "NO_PURPOSE_CLAUSE")

    def test_purpose_is_ruled_once_per_transaction(self):
        self.settle(self.ruled("UNCLEAR"))
        self.bounced("already ruled", REPORTER2, "file_report", self.i, "OUTSIDE_PURPOSE", tx_id(1), "", value=STAKE)

    def test_forbidden_recipient_beats_purpose(self):
        i = self.w.active()
        r = self.w.filed(i, "OUTSIDE_PURPOSE", [self.w.pay(1, to=MULE)])
        self.w.judge(r)
        self.assertEqual(self.w.report(r)["outcome_rule"], "FORBIDDEN_RECIPIENT")


if __name__ == "__main__":
    unittest.main()
