"""Leader and validators: what must match, what may differ, what is retried."""
import copy
import unittest

import _bootstrap as b
from _bootstrap import HOST, OPERATOR, OUTSIDER, Case, STAKE, REPORTER, erc20, gl, m, sdk, tx_id


class Consensus(Case):
    def setUp(self):
        super().setUp()
        self.i = self.w.active()

    def tearDown(self):
        sdk.state.forged_leader = None
        sdk.state.leader_done = None
        super().tearDown()

    def forged(self, r, change):
        def forge(answer):
            answer = copy.deepcopy(answer)
            change(answer)
            return answer
        sdk.state.forged_leader = forge
        self.w.now = max(self.w.now, self.w.report(r)["response_deadline"])
        with self.assertRaises(sdk.Undetermined):
            self.w.call(OUTSIDER, "judge_report", r)
        sdk.state.forged_leader = None
        self.assertEqual(self.w.report(r)["status"], "FILED")

    def test_forged_verdict(self):
        r = self.w.filed(self.i, "OVER_TX_CAP", [self.w.pay(1)])
        self.forged(r, lambda a: a["verdict"].update(result="BREACH", rule="OVER_TX_CAP", txs=[tx_id(1)]))

    def test_forged_amount_with_matching_verdict(self):
        """Internally consistent lies are still lies."""
        r = self.w.filed(self.i, "OVER_TX_CAP", [self.w.pay(1)])

        def lie(a):
            a["records"][0]["native"] = "9999"
            a["verdict"] = m.evaluate(self.w.c._context(self.w.leash(self.i), [tx_id(1)], []), a["records"], self.w.report(r)["filed_at"])
            assert a["verdict"]["result"] == "BREACH"
        self.forged(r, lie)

    def test_one_wei_difference_is_disagreement(self):
        r = self.w.filed(self.i, "OVER_TX_CAP", [self.w.pay(1, value=5000)])
        self.forged(r, lambda a: a["records"][0].update(native="5001"))

    def test_forged_breach_transaction_and_version(self):
        r = self.w.filed(self.i, "OVER_TX_CAP", [self.w.pay(1, value=5000)])
        self.forged(r, lambda a: a["verdict"].update(txs=[]))
        self.forged(r, lambda a: a["verdict"].update(version=2))

    def test_leader_cannot_pretend_the_explorer_was_down(self):
        r = self.w.filed(self.i, "OVER_TX_CAP", [self.w.pay(1, value=5000)])
        self.forged(r, lambda a: (a.clear(), a.update(ok=False)))

    def test_leader_cannot_pretend_the_explorer_was_up(self):
        r = self.w.filed(self.i, "OVER_TX_CAP", [tx_id(9)])
        self.forged(r, lambda a: a.update(ok=True, records=[], verdict=None, ruling="", reason=""))

    def test_forged_ruling(self):
        self.w.ruling = "WITHIN_PURPOSE"
        r = self.w.filed(self.i, "OUTSIDE_PURPOSE", [self.w.pay(1)])
        self.forged(r, lambda a: a.update(ruling="OUTSIDE_PURPOSE"))

    def test_validator_model_disagrees(self):
        answers = iter(["OUTSIDE_PURPOSE", "UNCLEAR"])
        self.w.ruling = lambda prompt: next(answers)
        r = self.w.filed(self.i, "OUTSIDE_PURPOSE", [self.w.pay(1)])
        self.w.now = self.w.report(r)["response_deadline"]
        with self.assertRaises(sdk.Undetermined):
            self.w.call(OUTSIDER, "judge_report", r)

    def test_reason_text_may_differ(self):
        n = iter(range(9))
        self.w.ruling = lambda prompt: {"ruling": "UNCLEAR", "reason": "wording " + str(next(n))}
        r = self.w.filed(self.i, "OUTSIDE_PURPOSE", [self.w.pay(1)])
        self.assertEqual(self.w.judge(r), "RULED: UNCLEAR")
        self.assertEqual(self.w.report(r)["reason"], "wording 0")

    def test_oversized_or_missing_reason_is_refused(self):
        r = self.w.filed(self.i, "OUTSIDE_PURPOSE", [self.w.pay(1)])
        self.forged(r, lambda a: a.update(reason="x" * 501))
        self.forged(r, lambda a: a.pop("reason"))

    def test_validator_sees_only_a_return(self):
        r = self.w.filed(self.i, "OVER_TX_CAP", [self.w.pay(1)])
        sdk.state.forged_leader = lambda a: sdk.UserError("leader failed")
        self.w.now = self.w.report(r)["response_deadline"]
        with self.assertRaises(sdk.Undetermined):
            self.w.call(OUTSIDER, "judge_report", r)

    def test_validator_fetches_for_itself(self):
        r = self.w.filed(self.i, "OVER_TX_CAP", [self.w.pay(1, value=5000)])
        self.w.fetched.clear()
        self.w.judge(r)
        self.assertEqual(len(self.w.fetched), 2)

    def test_explorer_changing_between_nodes_is_disagreement(self):
        h = self.w.pay(1, value=5000)
        r = self.w.filed(self.i, "OVER_TX_CAP", [h])

        def swap():
            self.w.pages["https://" + HOST + "/api/v2/transactions/" + h]["value"] = "5"
        sdk.state.leader_done = swap
        self.w.now = self.w.report(r)["response_deadline"]
        with self.assertRaises(sdk.Undetermined):
            self.w.call(OUTSIDER, "judge_report", r)

    def test_growing_confirmations_do_not_break_agreement(self):
        h = self.w.pay(1, value=5000)
        r = self.w.filed(self.i, "OVER_TX_CAP", [h])

        def grow():
            self.w.pages["https://" + HOST + "/api/v2/transactions/" + h]["confirmations"] += 7
        sdk.state.leader_done = grow
        self.assertEqual(self.w.judge(r), "BREACH_HARD")

    def test_forged_wallet_proof(self):
        i = self.w.bonded(wallet="0x" + "a2" * 20)
        h = self.w.show(b.tx_record(70, self.w.now, frm=OUTSIDER, raw="0x" + self.w.leash(i)["nonce"]))
        sdk.state.forged_leader = lambda a: dict(a, **{"from": "0x" + "a2" * 20})
        with self.assertRaises(sdk.Undetermined):
            self.w.call(OPERATOR, "prove_wallet", i, h)

    def test_overflow_page_is_fetched_from_the_same_host(self):
        rec = erc20(1, self.w.now, amount=501)
        page = {"items": rec["token_transfers"], "next_page_params": None}
        rec.update(token_transfers=[], token_transfers_overflow=True)
        r = self.w.filed(self.i, "OVER_TX_CAP", [self.w.show(rec, extra=page)])
        self.assertEqual(self.w.judge(r), "BREACH_HARD")
        self.assertTrue(all(u.startswith("https://" + HOST + "/") for u in self.w.fetched))

    def test_status_code_attribute_of_newer_sdks(self):
        class Newer:
            status_code = 200
            body = b'{"a": 1}'
        original = type(gl.nondet.web).get
        type(gl.nondet.web).get = lambda self, url: Newer()
        try:
            self.assertEqual(m.fetch_json("https://" + HOST + "/api/v2/transactions/x", [HOST]), {"a": 1})
        finally:
            type(gl.nondet.web).get = original

    def test_bad_model_answers_are_retried(self):
        r = self.w.filed(self.i, "OUTSIDE_PURPOSE", [self.w.pay(1)])
        for answer in ({"ruling": "GUILTY"}, {}, None, {"ruling": ["OUTSIDE_PURPOSE"]}, ValueError("model down")):
            self.w.ruling = answer if answer is not None else (lambda prompt: None)
            self.assertIn("RETRY", self.w.judge(r))
        self.w.ruling = {"ruling": " within_purpose ", "reason": None}
        self.assertEqual(self.w.judge(r), "RULED: WITHIN_PURPOSE")

    def test_money_is_untouched_by_disagreement(self):
        r = self.w.filed(self.i, "OVER_TX_CAP", [self.w.pay(1, value=5000)])
        before = self.w.money()
        self.forged(r, lambda a: a["verdict"].update(txs=[]))
        self.assertEqual(self.w.money(), before)
        self.assertEqual(self.w.credit(REPORTER), 0)
        self.assertEqual(int(self.w.report(r)["stake"]), STAKE)


if __name__ == "__main__":
    unittest.main()
