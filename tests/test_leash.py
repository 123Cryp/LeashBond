"""Mandate, bond, wallet proof, amendments and exit."""
import json
import unittest

from _bootstrap import (AGENT, BOND, C, Case, GEN, HOST, OPERATOR, OUTSIDER, PRINCIPAL, REPORTER, SHOP, T0, iso, m, terms,
                        tx_id, tx_record, who)

LATER = {"purpose": "", "recipients": "any"}


class Create(Case):
    def test_draft_locks_nothing(self):
        i = self.w.draft()
        self.assertEqual(self.w.leash(i)["status"], "DRAFT")
        self.assertEqual(self.w.money()["locked"], "0")

    def args(self, **over):
        a = dict(title="T", operator=OPERATOR, wallet=AGENT, chain="base-sepolia", terms=json.dumps(terms()), bond=str(BOND), slash="", hosts="")
        a.update(over)
        return list(a.values())

    def test_refusals(self):
        for text, over in [
            ("title", {"title": " \n "}), ("someone else", {"operator": PRINCIPAL}), ("principal's own", {"wallet": PRINCIPAL}),
            ("unknown chain", {"chain": "solana"}), ("not on this chain's list", {"hosts": "evil.example"}),
            ("minimum", {"bond": str(int(C.MIN_BOND) - 1)}), ("whole number", {"bond": "1.5"}), ("ends_at", {"terms": json.dumps(terms(ends_at=""))}),
            ("basis points", {"slash": '{"REPORTER": 5000}'}), ("0x address", {"operator": "bob"}),
        ]:
            with self.subTest(text):
                self.refused(text, PRINCIPAL, "create_leash", *self.args(**over))

    def test_cancel_draft(self):
        i = self.w.draft()
        self.refused("only the principal", OPERATOR, "cancel_draft", i)
        self.w.call(PRINCIPAL, "cancel_draft", i)
        self.assertEqual(self.w.leash(i)["status"], "CLOSED")
        self.bounced("not waiting", OPERATOR, "accept_and_bond", i, value=BOND)

    def test_bonded_mandate_cannot_be_cancelled_by_the_principal(self):
        i = self.w.bonded()
        self.refused("only a draft", PRINCIPAL, "cancel_draft", i)


class Bond(Case):
    def test_accept_issues_a_nonce(self):
        i = self.w.bonded()
        leash = self.w.leash(i)
        self.assertEqual(len(leash["nonce"]), 64)
        self.assertEqual((leash["status"], self.w.money()["locked"]), ("BONDED", str(BOND)))

    def test_nonces_differ(self):
        a, b = self.w.bonded(), self.w.bonded(wallet=who(0xA2))
        self.assertNotEqual(self.w.leash(a)["nonce"], self.w.leash(b)["nonce"])

    def test_refusals_return_the_money(self):
        i = self.w.draft()
        self.bounced("named operator", OUTSIDER, "accept_and_bond", i, value=BOND)
        self.bounced("exactly the required", OPERATOR, "accept_and_bond", i, value=BOND - 1)
        self.bounced("exactly the required", OPERATOR, "accept_and_bond", i, value=BOND + 1)
        self.bounced("no leash", OPERATOR, "accept_and_bond", "l9", value=BOND)
        self.assertEqual(self.w.leash(i)["status"], "DRAFT")

    def test_expired_draft_cannot_be_bonded(self):
        i = self.w.draft(t=terms(ends_at=iso(T0 + 100)))
        self.w.skip(100)
        self.bounced("already ended", OPERATOR, "accept_and_bond", i, value=BOND)

    def test_cancel_unbound(self):
        i = self.w.bonded()
        self.refused("before the proof window", OUTSIDER, "cancel_unbound", i)
        self.w.call(OPERATOR, "cancel_unbound", i)
        self.assertEqual(self.w.credit(OPERATOR), BOND)

    def test_top_up(self):
        i = self.w.active()
        self.w.call(OPERATOR, "top_up_bond", i, value=5 * GEN)
        leash = self.w.leash(i)
        self.assertEqual((leash["bond"], leash["bond_initial"]), (str(BOND + 5 * GEN), str(BOND)))
        self.bounced("only the operator", OUTSIDER, "top_up_bond", i, value=GEN)
        self.w.call(OPERATOR, "request_exit", i)
        self.bounced("only an active", OPERATOR, "top_up_bond", i, value=GEN)


class Proof(Case):
    def test_activation(self):
        i = self.w.active()
        leash = self.w.leash(i)
        self.assertEqual((leash["status"], leash["version_in_force"]), ("ACTIVE", 1))
        self.assertGreater(leash["bound_at"], 0)

    def test_mandate_is_not_active_before_the_proof(self):
        i = self.w.bonded()
        self.assertFalse(self.w.view("get_leash_status", AGENT, "base-sepolia")["active"])
        self.bounced("not live", REPORTER, "file_report", i, "OVER_TX_CAP", tx_id(1), "", value=GEN)

    def test_wrong_proofs(self):
        i = self.w.bonded()
        leash = self.w.leash(i)
        good = "0x" + leash["nonce"]
        for n, (text, kw) in enumerate([
            ("not sent by", {"frm": OUTSIDER, "raw": good}), ("does not carry", {"raw": "0x" + "00" * 32}),
            ("failed on its chain", {"raw": good, "ok": False}),
        ]):
            with self.subTest(text):
                h = self.w.show(tx_record(50 + n, self.w.now, **kw))
                self.refused(text, OPERATOR, "prove_wallet", i, h)
        rec = tx_record(60, self.w.now, raw=good)
        rec["from"].update(is_contract=True, proxy_type="eip7702")
        self.refused("contract code", OPERATOR, "prove_wallet", i, self.w.show(rec))
        self.assertEqual(self.w.leash(i)["status"], "BONDED")

    def test_only_the_operator_and_only_one_hash(self):
        i = self.w.bonded()
        h = self.w.proof(i)
        self.refused("only the operator", PRINCIPAL, "prove_wallet", i, h)
        self.refused("one transaction", OPERATOR, "prove_wallet", i, h + "," + tx_id(3))

    def test_explorer_down_is_retryable(self):
        i = self.w.bonded()
        self.assertIn("RETRY", self.w.call(OPERATOR, "prove_wallet", i, tx_id(77)))
        self.assertEqual(self.w.leash(i)["status"], "BONDED")
        self.assertEqual(self.w.call(OPERATOR, "prove_wallet", i, self.w.proof(i)), "ACTIVE")

    def test_proof_after_the_window(self):
        i = self.w.bonded()
        h = self.w.proof(i)
        self.w.skip(C.BIND_WINDOW)
        self.refused("is over", OPERATOR, "prove_wallet", i, h)

    def test_nonce_works_inside_longer_input(self):
        i = self.w.bonded()
        rec = tx_record(61, self.w.now, raw="0xdeadbeef" + self.w.leash(i)["nonce"].upper() + "00")
        self.assertEqual(self.w.call(OPERATOR, "prove_wallet", i, self.w.show(rec)), "ACTIVE")


class Amendments(Case):
    def propose(self, i, sender=PRINCIPAL, **over):
        return self.w.call(sender, "propose_amendment", i, json.dumps(terms(**over)))

    def test_either_side_proposes_the_other_accepts(self):
        for proposer, other in ((PRINCIPAL, OPERATOR), (OPERATOR, PRINCIPAL)):
            self.w = type(self.w)()
            i = self.w.active()
            h = self.propose(i, proposer, **LATER)
            self.refused("other side has no", proposer, "accept_amendment", i, h)
            out = json.loads(self.w.call(other, "accept_amendment", i, h))
            self.assertEqual(out, {"version": 2, "from": self.w.now + C.VERSION_DELAY})

    def test_new_version_waits_for_the_delay(self):
        i = self.w.active()
        self.w.call(OPERATOR, "accept_amendment", i, self.propose(i, **LATER))
        self.assertEqual(self.w.leash(i)["version_in_force"], 1)
        self.w.skip(C.VERSION_DELAY)
        self.assertEqual(self.w.leash(i)["version_in_force"], 2)

    def test_swapped_proposal_cannot_be_accepted_by_accident(self):
        i = self.w.active()
        read = self.propose(i, **LATER)
        self.propose(i, purpose="Anything at all")
        self.refused("not the one you read", OPERATOR, "accept_amendment", i, read)

    def test_proposals_do_not_overwrite_each_other(self):
        i = self.w.active()
        mine = self.propose(i, PRINCIPAL, **LATER)
        self.propose(i, OPERATOR, purpose="Other")
        self.w.call(OPERATOR, "accept_amendment", i, mine)
        self.assertEqual(self.w.leash(i)["proposals"], {"principal": None, "operator": None})

    def test_proposal_expires_and_can_be_withdrawn(self):
        i = self.w.active()
        h = self.propose(i, **LATER)
        self.w.skip(C.PROPOSAL_TTL)
        self.refused("expired", OPERATOR, "accept_amendment", i, h)
        self.w.call(PRINCIPAL, "withdraw_amendment", i)
        self.refused("no open proposal", PRINCIPAL, "withdraw_amendment", i)

    def test_outsiders_and_wrong_states(self):
        i = self.w.active()
        self.refused("only the principal or the operator", OUTSIDER, "propose_amendment", i, json.dumps(terms()))
        self.refused("only the principal or the operator", OUTSIDER, "accept_amendment", i, "x")
        h = self.propose(i, **LATER)
        self.w.call(OPERATOR, "request_exit", i)
        self.refused("only a live leash", OPERATOR, "accept_amendment", i, h)
        self.refused("only a live leash", PRINCIPAL, "propose_amendment", i, json.dumps(terms()))

    def test_ended_leash_cannot_be_revived_by_amendment(self):
        i = self.w.active(t=terms(ends_at=iso(T0 + 100)))
        h = self.propose(i)
        self.w.now = T0 + 100
        self.refused("only a live leash", OPERATOR, "accept_amendment", i, h)

    def test_version_limit(self):
        i = self.w.active()
        for _ in range(C.MAX_VERSIONS - 1):
            self.w.call(OPERATOR, "accept_amendment", i, self.propose(i))
        starts = [v["from"] for v in self.w.leash(i)["versions"]]
        self.assertEqual(starts, sorted(set(starts)))
        self.refused("version limit", PRINCIPAL, "propose_amendment", i, json.dumps(terms()))

    def test_economics_cannot_be_amended(self):
        i = self.w.active()
        self.refused("unknown field", PRINCIPAL, "propose_amendment", i, json.dumps(terms(slash={"OVER_TX_CAP": 10000})))


class Exit(Case):
    def test_notice_then_unbonding(self):
        i = self.w.active()
        self.refused("only the operator", PRINCIPAL, "request_exit", i)
        out = json.loads(self.w.call(OPERATOR, "request_exit", i))
        self.assertEqual(out["covered_until"], self.w.now + C.EXIT_NOTICE)
        self.assertEqual(out["release_at"], self.w.now + C.EXIT_NOTICE + C.UNBONDING)
        self.refused("only an active", OPERATOR, "request_exit", i)
        self.w.now = out["release_at"] - 1
        self.refused("not over", OPERATOR, "finalize_exit", i)
        self.w.skip(1)
        self.w.call(OUTSIDER, "finalize_exit", i)
        self.assertEqual(self.w.credit(OPERATOR), BOND)
        self.w.call(OPERATOR, "withdraw")
        self.assertEqual(self.w.paid[OPERATOR], BOND)

    def test_unbonding_is_longer_than_every_path_a_report_can_take(self):
        path = C.REPORT_WINDOW + C.RESPONSE_WINDOW + C.JUDGE_TIMEOUT + C.APPEAL_WINDOW + C.JUDGE_TIMEOUT
        self.assertGreater(C.UNBONDING, path)

    def test_natural_end_needs_no_request(self):
        i = self.w.active(t=terms(ends_at=iso(T0 + 100)))
        self.w.now = T0 + 100 + C.UNBONDING
        self.w.call(OUTSIDER, "finalize_exit", i)
        self.assertEqual(self.w.leash(i)["status"], "CLOSED")

    def test_wallet_is_free_after_close(self):
        i = self.w.active()
        self.w.call(OPERATOR, "request_exit", i)
        self.w.skip(C.EXIT_NOTICE + C.UNBONDING)
        self.w.call(OPERATOR, "finalize_exit", i)
        self.w.active()
        self.assertEqual(self.w.view("get_leash_status", AGENT, "base-sepolia")["leashes_total"], 2)

    def test_open_report_holds_the_bond(self):
        i = self.w.active()
        self.w.call(OPERATOR, "request_exit", i)
        end = self.w.leash(i)["covered_until"]
        self.w.now = end - 1
        h = self.w.pay(1, value=5000)
        self.w.now = end + C.REPORT_WINDOW - 1
        r = self.w.filed(i, "OVER_TX_CAP", [h])
        self.w.now = end + C.UNBONDING
        self.refused("still open", OPERATOR, "finalize_exit", i)
        self.assertEqual(self.w.judge(r), "BREACH_HARD")
        self.w.call(OPERATOR, "finalize_exit", i)
        self.assertEqual(self.w.credit(OPERATOR), BOND * 6 // 10)

    def test_empty_bond_closes_at_once(self):
        i = self.w.active(slash={"OVER_TX_CAP": 10000})
        self.w.judge(self.w.filed(i, "OVER_TX_CAP", [self.w.pay(1, value=5000)]))
        self.w.call(OUTSIDER, "finalize_exit", i)
        self.assertEqual(self.w.leash(i)["status"], "CLOSED")

    def test_double_close_refused(self):
        i = self.w.active()
        self.w.call(OPERATOR, "request_exit", i)
        self.w.skip(C.EXIT_NOTICE + C.UNBONDING)
        self.w.call(OPERATOR, "finalize_exit", i)
        self.refused("no bond to release", OPERATOR, "finalize_exit", i)


class Withdraw(Case):
    def test_pull_payment(self):
        self.refused("nothing", OUTSIDER, "withdraw")
        i = self.w.bonded()
        self.w.call(OPERATOR, "cancel_unbound", i)
        self.assertEqual(self.w.call(OPERATOR, "withdraw"), str(BOND))
        self.refused("nothing", OPERATOR, "withdraw")


if __name__ == "__main__":
    unittest.main()
