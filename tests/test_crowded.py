"""Crowded transactions: payments buried under other token transfers.

A Blockscout transaction object lists ten token transfers. These tests hide a
payment behind far more, and also make sure that a counterparty who emits junk
events cannot turn an honest payment into a breach. The page shape and the
cursor follow live Base Sepolia answers read on 26 December 2026."""
import json
import unittest

from _bootstrap import (AGENT, BOND, C, Case, FAKE, MULE, OPERATOR, OUTSIDER, PRINCIPAL, REPORTER, REPORTER2, ROUTER, SHOP, STAKE, USDC,
                        m, terms, token_transfer, tx_id, tx_record)


def junk(n, frm=AGENT, first=0):
    return [token_transfer(frm, MULE, 1, FAKE, index=first + k) for k in range(n)]


def empty(n, first):
    """Zero-amount transfers of a listed token: anyone can emit these."""
    return [token_transfer(AGENT, MULE, 0, USDC, index=first + k) for k in range(n)]


class Crowded(Case):
    def setUp(self):
        super().setUp()
        self.i = self.w.active()

    def tx(self, items, n=1, **kw):
        kw.setdefault("to", ROUTER)
        items = sorted(items, key=lambda i: i["log_index"])
        return self.w.crowd(tx_record(n, self.w.now, transfers=items[:10], overflow=len(items) > 10, **kw), items)

    def judged(self, tx, rule="OVER_TX_CAP", at=None):
        r = self.w.filed(self.i, rule, [tx + ("#" + str(at) if at is not None else "")])
        return self.w.judge(r), self.w.report(r)

    def test_payment_behind_a_thousand_junk_transfers_is_found(self):
        tx = self.tx(junk(1000) + [token_transfer(AGENT, SHOP, 501, index=5000)])
        self.assertEqual(self.judged(tx)[0], "BREACH_HARD")
        self.assertLessEqual(len(self.w.fetched), 2 * 3 + 2)

    def test_junk_from_a_counterparty_cannot_slash_an_honest_operator(self):
        """The agent pays an allowed contract an allowed amount, and that
        contract emits hundreds of made-up events."""
        tx = self.tx(junk(300), value=100)
        self.assertNotEqual(self.judged(tx)[0], "BREACH_HARD")
        self.assertEqual(self.w.leash(self.i)["bond"], str(BOND))

    def test_empty_transfers_of_a_listed_token_cannot_slash_either(self):
        tx = self.tx(empty(300, 0), value=100)
        self.assertEqual(self.judged(tx)[0], "INCONCLUSIVE")
        self.assertEqual(self.w.leash(self.i)["bond"], str(BOND))
        self.assertEqual(self.w.credit(REPORTER), STAKE)

    def test_pointing_at_the_transfer_defeats_a_wall_of_empty_ones(self):
        items = empty(300, 0) + [token_transfer(AGENT, SHOP, 501, index=400)] + empty(300, 500)
        tx = self.tx(items)
        self.assertEqual(self.judged(tx)[0], "INCONCLUSIVE")
        result, report = self.judged(tx, at=400)
        self.assertEqual((result, report["outcome_rule"], report["breach_txs"]), ("BREACH_HARD", "OVER_TX_CAP", [tx]))

    def test_pointing_at_the_wrong_place_costs_nobody(self):
        tx = self.tx(empty(300, 0) + [token_transfer(AGENT, SHOP, 501, index=400)])
        self.assertEqual(self.judged(tx, at=299)[0], "INCONCLUSIVE")
        self.assertEqual((self.w.credit(REPORTER), self.w.leash(self.i)["bond"]), (STAKE, str(BOND)))

    def test_a_pointed_read_never_proves_innocence(self):
        tx = self.tx(junk(20, frm=ROUTER) + [token_transfer(AGENT, SHOP, 5, index=30), token_transfer(AGENT, SHOP, 501, index=400)])
        self.assertEqual(self.judged(tx, at=30)[0], "INCONCLUSIVE")
        self.assertEqual(self.w.credit(REPORTER), STAKE)

    def test_pointer_is_part_of_the_same_transaction(self):
        tx = self.tx([token_transfer(AGENT, SHOP, 501, index=k) for k in range(12)])
        self.w.filed(self.i, "OVER_TX_CAP", [tx + "#3"])
        self.bounced("already under report", REPORTER2, "file_report", self.i, "OVER_TX_CAP", tx + "#4", "", value=STAKE)
        self.bounced("listed twice", REPORTER2, "file_report", self.i, "OVER_DAILY_CAP", tx + "#3," + tx + "#4", "", value=STAKE)
        for bad in ("#x", "#-1", "#1.5", "#9999999999"):
            self.bounced("", REPORTER2, "file_report", self.i, "OVER_DAILY_CAP", tx + bad, "", value=STAKE)

    def test_wallet_proof_takes_no_pointer(self):
        with self.assertRaises(ValueError):
            m.split_hashes(tx_id(1) + "#3")

    def test_split_inside_a_crowded_transaction_is_summed_once(self):
        items = junk(200, frm=ROUTER) + [token_transfer(AGENT, SHOP, 100, index=1000 + k) for k in range(5)]
        self.assertEqual(self.judged(self.tx(items))[0], "COMPLIANT")
        items = [token_transfer(AGENT, SHOP, 100, index=k) for k in range(12)]
        result, report = self.judged(self.tx(items, n=2))
        self.assertEqual((result, report["records"][0]["transfers"][0]["amount"]), ("BREACH_HARD", "1200"))

    def test_forbidden_recipient_in_a_crowd(self):
        tx = self.tx(junk(400) + [token_transfer(AGENT, MULE, 1, index=900)], to=MULE)
        self.assertEqual(self.judged(tx)[1]["outcome_rule"], "FORBIDDEN_RECIPIENT")

    def test_direct_transfer_of_an_unlisted_token_in_a_crowd(self):
        rec = tx_record(1, self.w.now, to=FAKE, raw="0xa9059cbb" + "0" * 128, overflow=True, transfers=junk(10, frm=ROUTER))
        tx = self.w.crowd(rec, [token_transfer(AGENT, SHOP, 5, FAKE, index=700)])
        self.assertEqual(self.judged(tx)[1]["outcome_rule"], "FORBIDDEN_TOKEN")

    def test_pulled_payment_in_a_strangers_crowded_transaction(self):
        tx = self.tx(junk(600) + [token_transfer(AGENT, SHOP, 501, index=900)], frm=OUTSIDER)
        self.assertEqual(self.judged(tx)[0], "BREACH_HARD")

    def test_other_transactions_of_the_block_are_not_mixed_in(self):
        items = [token_transfer(AGENT, SHOP, 10, index=k) for k in range(12)]
        tx = self.tx(items)
        self.w._listing.append(dict(token_transfer(AGENT, SHOP, 9999, index=90), block_number=1001, transaction_hash=tx_id(77)))
        self.assertEqual(self.judged(tx)[0], "COMPLIANT")

    def test_tokens_of_the_version_in_force_are_read(self):
        only_eth = terms(tokens=[{"token": "native", "tx_cap": "1000", "daily_cap": "2500"}])
        tx = self.tx(junk(20) + [token_transfer(AGENT, SHOP, 501, index=900)])
        f = self.w.call(PRINCIPAL, "propose_amendment", self.i, json.dumps(only_eth))
        self.w.call(OPERATOR, "accept_amendment", self.i, f)
        self.w.skip(C.VERSION_DELAY)
        self.assertEqual(self.judged(tx)[0], "BREACH_HARD")

    def test_broken_page_is_retried(self):
        tx = self.tx(junk(20) + [token_transfer(AGENT, SHOP, 501, index=900)])
        r = self.w.filed(self.i, "OVER_TX_CAP", [tx])
        real, self.w._outflow_page = self.w._outflow_page, lambda url: {"items": [{}], "next_page_params": None}
        self.assertIn("RETRY", self.w.judge(r))
        self.w._outflow_page = real
        self.assertEqual(self.w.judge(r), "BREACH_HARD")

    def test_worst_case_number_of_fetches(self):
        self.tx(empty(500, 0))
        self.judged(tx_id(1))
        self.assertLessEqual(len(self.w.fetched), 2 * (1 + 8 * m.MAX_TRANSFER_PAGES) + 2)

    def test_wallet_proof_in_a_crowded_transaction(self):
        i = self.w.bonded(wallet="0x" + "a2" * 20)
        rec = tx_record(5, self.w.now, frm="0x" + "a2" * 20, raw="0x" + self.w.leash(i)["nonce"], overflow=True)
        self.assertEqual(self.w.call(OPERATOR, "prove_wallet", i, self.w.show(rec)), "ACTIVE")


if __name__ == "__main__":
    unittest.main()
