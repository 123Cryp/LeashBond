"""Reading explorer records: what counts, what is retried, what is ignored."""
import unittest

from _bootstrap import AGENT, FAKE, MULE, SHOP, T0, USDC, m, party, token_transfer, tx_id, tx_record


def parse(rec, extra=None):
    return m.parse_record(rec, tx_id(1), AGENT, extra)


class Records(unittest.TestCase):
    def bad(self, extra=None, **over):
        with self.assertRaises(ValueError):
            parse(tx_record(1, T0, **over), extra)

    def test_native_payment(self):
        r = parse(tx_record(1, T0, value=77))
        self.assertEqual((r["from"], r["to"], r["native"], r["ts"], r["ok"]), (AGENT, SHOP, "77", T0, True))

    def test_checksummed_addresses_are_lowercased(self):
        r = parse(tx_record(1, T0, frm=AGENT.upper().replace("0X", "0x")))
        self.assertEqual(r["from"], AGENT)

    def test_other_hash_is_retried(self):
        with self.assertRaises(ValueError):
            m.parse_record(tx_record(2, T0), tx_id(1), AGENT)

    def test_pending_is_retried(self):
        self.bad(status=None)

    def test_awaiting_internal_is_retried(self):
        self.bad(result="awaiting_internal_transactions")

    def test_fresh_block_is_retried(self):
        self.bad(confirmations=4)

    def test_confirmations_must_be_a_number(self):
        self.bad(confirmations="50")

    def test_missing_transfer_list_is_retried(self):
        self.bad(token_transfers=None)

    def test_missing_overflow_flag_is_retried(self):
        self.bad(token_transfers_overflow=None)

    def test_value_as_number_is_retried(self):
        self.bad(value="1e18")

    def test_missing_input_is_retried(self):
        self.bad(raw_input=None)

    def test_failed_transaction_is_final_with_no_transfers(self):
        r = parse(tx_record(1, T0, ok=False, value=5, transfers=[token_transfer(AGENT, SHOP, 9)]))
        self.assertFalse(r["ok"])
        self.assertEqual(r["transfers"], [])

    def test_contract_creation_has_no_recipient(self):
        self.assertEqual(parse(tx_record(1, T0, to=None, value=5))["to"], "")

    def test_transfers_are_summed_per_recipient(self):
        r = parse(tx_record(1, T0, transfers=[token_transfer(AGENT, SHOP, 5, index=1), token_transfer(AGENT, SHOP, 6, index=2)]))
        self.assertEqual(r["transfers"], [{"token": USDC, "to": SHOP, "amount": "11"}])

    def test_repeated_log_entry_counts_once(self):
        r = parse(tx_record(1, T0, transfers=[token_transfer(AGENT, SHOP, 5), token_transfer(AGENT, SHOP, 5)]))
        self.assertEqual(r["transfers"][0]["amount"], "5")

    def test_incoming_self_and_zero_transfers_ignored(self):
        r = parse(tx_record(1, T0, transfers=[token_transfer(SHOP, AGENT, 5, index=1), token_transfer(AGENT, AGENT, 5, index=2),
                                              token_transfer(AGENT, SHOP, 0, index=3)]))
        self.assertEqual(r["transfers"], [])

    def test_nft_is_ignored(self):
        self.assertEqual(parse(tx_record(1, T0, transfers=[token_transfer(AGENT, SHOP, 1, kind="ERC-721")]))["transfers"], [])

    def test_broken_erc20_entry_is_retried_not_half_counted(self):
        t = token_transfer(AGENT, SHOP, 5)
        t["total"] = {"value": 5}
        self.bad(transfers=[t])

    def test_entry_of_another_transaction_is_refused(self):
        rec = tx_record(1, T0, transfers=[token_transfer(AGENT, SHOP, 5)])
        rec["token_transfers"][0]["transaction_hash"] = tx_id(2)
        with self.assertRaises(ValueError):
            parse(rec)

    def test_overflow_needs_the_second_page(self):
        self.bad(overflow=True)

    def test_overflow_uses_the_second_page(self):
        r = parse(tx_record(1, T0, overflow=True), {"items": [token_transfer(AGENT, MULE, 8, FAKE, tx=tx_id(1))], "next_page_params": None})
        self.assertTrue(r["complete"])
        self.assertEqual(r["transfers"][0]["to"], MULE)

    def test_more_pages_mark_the_record_incomplete(self):
        r = parse(tx_record(1, T0, overflow=True), {"items": [], "next_page_params": {"index": 1}})
        self.assertFalse(r["complete"])

    def test_page_without_paging_field_is_retried(self):
        self.bad(extra={"items": []}, overflow=True)

    def test_memo_reads_printable_text(self):
        self.assertEqual(m.read_memo("0x" + "Hotel in Lisbon".encode().hex()), "Hotel in Lisbon")

    def test_memo_ignores_call_data(self):
        self.assertEqual(m.read_memo("0xa9059cbb" + "00" * 64), "")

    def test_memo_ignores_bad_hex_and_huge_input(self):
        self.assertEqual(m.read_memo("0xzz"), "")
        self.assertEqual(m.read_memo("0x" + "61" * 5000), "")

    def test_changing_fields_do_not_change_the_facts(self):
        a = parse(tx_record(1, T0, value=5, confirmations=9))
        b = parse(tx_record(1, T0, value=5, confirmations=900, gas_used="1"))
        self.assertEqual(a, b)

    def test_label_never_raises(self):
        for data in (None, {}, {"to": None}, {"to": {"metadata": {"tags": [None, {"name": 5}]}}}, {"to": party(SHOP, name="A\nB")}):
            self.assertIn("recipient_name", m.read_label(data))


if __name__ == "__main__":
    unittest.main()
