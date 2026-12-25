"""Every value a user can type: addresses, amounts, hashes, hosts, terms, slash tables."""
import json
import unittest

from _bootstrap import AGENT, DAY, HOST, SHOP, T0, USDC, iso, m, terms, tx_id


def table(cls, name, cases, check):
    """One named test per row, so a failure says which input broke."""
    for label, *args in cases:
        def test(self, args=args):
            check(self, *args)
        setattr(cls, "test_" + name + "_" + label, test)


class Inputs(unittest.TestCase):
    def test_address_is_lowercased(self):
        self.assertEqual(m.clean_address(" 0x" + "Ab" * 20 + " "), "0x" + "ab" * 20)

    def test_digits_keeps_full_uint256_precision(self):
        self.assertEqual(m.digits(str(2 ** 256 - 1)), 2 ** 256 - 1)

    def test_time_naive_is_utc(self):
        self.assertEqual(m.parse_time("2030-01-01T01:00:00"), T0)

    def test_time_accepts_explorer_format(self):
        self.assertEqual(m.parse_time("2030-01-01T01:00:00.000000Z"), T0)

    def test_hashes_split_on_any_separator(self):
        self.assertEqual(m.split_hashes(tx_id(1) + ",\n " + tx_id(2).upper().replace("0X", "0x")), [tx_id(1), tx_id(2)])

    def test_hashes_repeat_refused_even_with_other_case(self):
        with self.assertRaises(ValueError):
            m.split_hashes("0x" + "ab" * 32 + " 0x" + "AB" * 32)

    def test_hosts_default_to_the_chain_list(self):
        self.assertEqual(m.pick_hosts("base-sepolia", ""), [HOST])

    def test_terms_normalised(self):
        t = m.check_terms(json.dumps(terms(recipients=[SHOP.upper().replace("0X", "0x"), SHOP])), T0, 365 * DAY)
        self.assertEqual(t["recipients"], [SHOP])
        self.assertTrue(t["count_delegated"])
        self.assertEqual(t["starts_at"], 0)

    def test_terms_symbol_is_one_short_line(self):
        t = terms()
        t["tokens"][0]["symbol"] = "ETH\n" + "x" * 50
        self.assertLessEqual(len(m.check_terms(t, T0, 365 * DAY)["tokens"][0]["symbol"]), 16)

    def test_terms_hash_changes_with_any_term(self):
        a = m.check_terms(terms(), T0, 365 * DAY)
        b = m.check_terms(terms(purpose="Only travel bookings!"), T0, 365 * DAY)
        self.assertNotEqual(m.terms_hash(a), m.terms_hash(b))

    def test_slash_default(self):
        self.assertEqual(m.check_slash(""), m.DEFAULT_SLASH)

    def test_slash_partial_override(self):
        self.assertEqual(m.check_slash('{"OVER_TX_CAP": 10000}')["OVER_TX_CAP"], 10000)

    def test_one_line_removes_control_characters(self):
        self.assertEqual(m.one_line("a\x00b\r\nc\u202e", 10), "a b c")


def refuses(fn):
    def check(self, *args):
        with self.assertRaises(ValueError):
            fn(*args)
    return check


table(Inputs, "address_refused", [
    ("empty", ""), ("none", None), ("short", "0x1234"), ("no_prefix", "ab" * 21), ("letters", "0x" + "zz" * 20),
    ("newline", "0x" + "ab" * 20 + "\nx"),
], refuses(m.clean_address))

table(Inputs, "digits_refused", [
    ("float", "1.5"), ("negative", "-1"), ("exponent", "1e18"), ("blank", ""), ("plus", "+1"), ("int", 5), ("bool", True),
    ("other_script", "\u0661\u0662"), ("too_long", "9" * 79), ("space", "1 0"), ("none", None),
], refuses(m.digits))

table(Inputs, "hashes_refused", [
    ("empty", ""), ("short", "0x12"), ("url", "https://" + HOST + "/tx/" + tx_id(1)), ("path", tx_id(1) + "/../x"),
], refuses(m.split_hashes))

table(Inputs, "hosts_refused", [
    ("foreign", "base-sepolia", "evil.example"), ("suffix", "base-sepolia", HOST + ".evil.example"),
    ("other_chain", "base-sepolia", "base.blockscout.com"), ("userinfo", "base-sepolia", HOST + "@evil.example"),
], refuses(m.pick_hosts))

U = "/api/v2/transactions/" + tx_id(1)
table(Inputs, "url", [
    ("good", "https://" + HOST + U, True), ("http", "http://" + HOST + U, False),
    ("userinfo", "https://" + HOST + "@evil.example" + U, False), ("userinfo_before", "https://x@" + HOST + U, False),
    ("port", "https://" + HOST + ":8443" + U, False), ("lookalike_prefix", "https://x" + HOST + U, False),
    ("lookalike_suffix", "https://" + HOST + ".evil.example" + U, False), ("other_path", "https://" + HOST + "/x", False),
    ("fragment", "https://" + HOST + U + "#x", False), ("bad_port", "https://" + HOST + ":x" + U, False),
    ("backslash", "https://" + HOST + "\\@evil.example" + U, False),
], lambda self, url, want: self.assertIs(m.explorer_url_ok(url, [HOST]), want))


def tok(**over):
    return dict({"token": USDC, "symbol": "USDC", "decimals": "6", "tx_cap": "5", "daily_cap": "9"}, **over)


def refuses_terms(self, over):
    with self.assertRaises(ValueError):
        m.check_terms(json.dumps(terms(**over)), T0, 365 * DAY)


table(Inputs, "terms_refused", [
    ("no_tokens", {"tokens": []}), ("nine_tokens", {"tokens": [tok(token="0x" + format(i, "040x")) for i in range(9)]}),
    ("token_twice", {"tokens": [tok(), tok(token=USDC.upper().replace("0X", "0x"))]}), ("token_not_object", {"tokens": ["x"]}),
    ("zero_cap", {"tokens": [tok(tx_cap="0")]}), ("daily_below_tx", {"tokens": [tok(tx_cap="10", daily_cap="9")]}),
    ("decimal_amount", {"tokens": [tok(tx_cap="0.5")]}), ("bad_token", {"tokens": [tok(token="usdc")]}),
    ("bad_decimals", {"tokens": [tok(decimals="99")]}), ("no_recipients", {"recipients": []}),
    ("many_recipients", {"recipients": ["0x" + format(i, "040x") for i in range(31)]}), ("recipient_word", {"recipients": "all"}),
    ("bad_recipient", {"recipients": ["0x1"]}), ("no_end", {"ends_at": ""}), ("past_end", {"ends_at": iso(T0 - 1)}),
    ("end_before_start", {"starts_at": iso(T0 + 9 * DAY), "ends_at": iso(T0 + 8 * DAY)}), ("too_long", {"ends_at": iso(T0 + 366 * DAY)}),
    ("bad_date", {"ends_at": "soon"}), ("long_purpose", {"purpose": "x" * 601}), ("purpose_not_text", {"purpose": ["x"]}),
    ("delegated_not_bool", {"count_delegated": "no"}), ("unknown_field", {"tx_cap": "5"}),
], refuses_terms)

table(Inputs, "slash_refused", [
    ("hard_too_low", {"OVER_TX_CAP": 999}), ("hard_too_high", {"OVER_TX_CAP": 10001}), ("soft_too_high", {"OUTSIDE_PURPOSE": 2501}),
    ("soft_zero", {"OUTSIDE_PURPOSE": 0}), ("soft_not_below_hard", {"OUTSIDE_PURPOSE": 1000, "OVER_TX_CAP": 1000}),
    ("reporter_too_high", {"REPORTER": 1001}), ("reporter_negative", {"REPORTER": -1}), ("unknown", {"OTHER": 1000}),
    ("float", {"OVER_TX_CAP": 1000.0}), ("bool", {"REPORTER": True}), ("text", {"OVER_TX_CAP": "4000"}),
], lambda self, given: refuses(m.check_slash)(self, json.dumps(given)))

if __name__ == "__main__":
    unittest.main()
