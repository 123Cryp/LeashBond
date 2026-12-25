"""The hard rules as pure code: one transaction and whole days."""
import unittest

from _bootstrap import (AGENT, DAY, FAKE, MULE, OUTSIDER, ROUTER, SHOP, SHOP2, T0, USDC, erc20, iso, m, terms,
                        token_transfer, tx_id, tx_record)

SLASH = dict(m.DEFAULT_SLASH)


def ctx(*versions, **over):
    vs = versions or [(T0, {})]
    out = {
        "wallet": AGENT, "bound_at": T0, "exit_end": 0, "slash": SLASH, "report_window": 7 * DAY, "used": [], "late_ok": [],
        "versions": [{"n": i + 1, "from": start, "terms": m.check_terms(terms(**t), T0, 400 * DAY)}
                     for i, (start, t) in enumerate(vs)],
    }
    out.update(over)
    return out


def run(records, c=None, at=None):
    recs = [m.parse_record(r, r["hash"], AGENT, r.get("extra_page")) for r in records]
    return m.evaluate(c or ctx(), recs, at if at is not None else max(r["ts"] for r in recs) + 60)


def native(n, value, ts=T0 + 10, **kw):
    return tx_record(n, ts, value=value, **kw)


class PerTransaction(unittest.TestCase):
    def verdict(self, want, records, c=None, at=None):
        v = run(records, c, at)
        self.assertEqual((v["result"], v["rule"] or v["why"]), want)
        return v

    def test_cap_exact_is_kept(self):
        self.verdict(("CLEAR", "RULES_KEPT"), [native(1, 1000)])

    def test_cap_plus_one_wei_is_a_breach(self):
        self.verdict(("BREACH", "OVER_TX_CAP"), [native(1, 1001)])

    def test_token_cap(self):
        self.verdict(("CLEAR", "RULES_KEPT"), [erc20(1, T0 + 9, amount=500)])
        self.verdict(("BREACH", "OVER_TX_CAP"), [erc20(1, T0 + 9, amount=501)])

    def test_split_inside_one_transaction_is_summed(self):
        self.verdict(("BREACH", "OVER_TX_CAP"), [tx_record(1, T0 + 9, to=ROUTER, transfers=[
            token_transfer(AGENT, SHOP, 300, index=1), token_transfer(AGENT, SHOP2, 300, index=2)])])

    def test_forbidden_recipient(self):
        self.verdict(("BREACH", "FORBIDDEN_RECIPIENT"), [native(1, 5, to=MULE)])
        self.verdict(("BREACH", "FORBIDDEN_RECIPIENT"), [erc20(1, T0 + 9, to=MULE)])

    def test_any_recipient(self):
        self.verdict(("CLEAR", "RULES_KEPT"), [native(1, 5, to=MULE)], ctx((T0, {"recipients": "any"})))

    def test_contract_creation_with_value_is_a_forbidden_recipient(self):
        self.verdict(("BREACH", "FORBIDDEN_RECIPIENT"), [native(1, 5, to=None)])

    def test_paying_through_an_allowed_contract(self):
        self.verdict(("CLEAR", "RULES_KEPT"), [tx_record(1, T0 + 9, to=ROUTER, transfers=[token_transfer(AGENT, MULE, 5)])])

    def test_listing_the_token_contract_does_not_open_all_recipients(self):
        self.verdict(("BREACH", "FORBIDDEN_RECIPIENT"), [erc20(1, T0 + 9, to=MULE)], ctx((T0, {"recipients": [SHOP, USDC]})))

    def test_forbidden_token_sent_directly(self):
        self.verdict(("BREACH", "FORBIDDEN_TOKEN"), [erc20(1, T0 + 9, token=FAKE)])

    def test_native_forbidden_when_not_listed(self):
        t = [t for t in terms()["tokens"] if t["token"] != "native"]
        self.verdict(("BREACH", "FORBIDDEN_TOKEN"), [native(1, 5)], ctx((T0, {"tokens": t})))

    def test_forged_event_of_unlisted_token_proves_nothing(self):
        self.verdict(("UNPROVEN", "RECORD_CANNOT_PROVE_IT"), [tx_record(1, T0 + 9, to=ROUTER, transfers=[token_transfer(AGENT, MULE, 5, FAKE)])])

    def test_forged_event_in_a_strangers_transaction_is_ignored(self):
        self.verdict(("CLEAR", "NOTHING_SPENT"), [erc20(1, T0 + 9, token=FAKE, to=MULE, sender=OUTSIDER)])

    def test_token_claim_function_is_not_a_direct_transfer(self):
        rec = erc20(1, T0 + 9, token=FAKE)
        rec["raw_input"] = "0x4e71d92d"
        self.verdict(("UNPROVEN", "RECORD_CANNOT_PROVE_IT"), [rec])

    def test_signed_payment_submitted_by_someone_else_counts(self):
        self.verdict(("BREACH", "OVER_TX_CAP"), [erc20(1, T0 + 9, amount=501, sender=OUTSIDER)])

    def test_signed_payment_ignored_when_switched_off(self):
        self.verdict(("CLEAR", "NOTHING_SPENT"), [erc20(1, T0 + 9, amount=501, sender=OUTSIDER)], ctx((T0, {"count_delegated": False})))

    def test_strangers_own_payment_is_ignored(self):
        self.verdict(("CLEAR", "NOTHING_SPENT"), [native(1, 9999, frm=OUTSIDER)])

    def test_failed_transaction_is_ignored(self):
        self.verdict(("CLEAR", "TX_FAILED"), [native(1, 9999, ok=False)])

    def test_payment_to_self_is_ignored(self):
        self.verdict(("CLEAR", "NOTHING_SPENT"), [native(1, 9999, to=AGENT)])

    def test_breach_on_a_cut_short_record_still_counts(self):
        rec = tx_record(1, T0 + 9, to=ROUTER, overflow=True)
        rec["extra_page"] = {"items": [token_transfer(AGENT, SHOP, 501, tx=tx_id(1))], "next_page_params": {"i": 1}}
        self.verdict(("BREACH", "OVER_TX_CAP"), [rec])

    def test_no_breach_on_a_cut_short_record_is_unproven(self):
        rec = tx_record(1, T0 + 9, to=ROUTER, overflow=True)
        rec["extra_page"] = {"items": [token_transfer(AGENT, SHOP, 5, tx=tx_id(1))], "next_page_params": {"i": 1}}
        self.verdict(("UNPROVEN", "RECORD_CANNOT_PROVE_IT"), [rec])

    def test_most_expensive_breach_is_charged(self):
        v = self.verdict(("BREACH", "FORBIDDEN_RECIPIENT"), [native(1, 5000, to=MULE)])
        self.assertEqual(v["rows"][0]["failed"], ["OVER_TX_CAP", "FORBIDDEN_RECIPIENT"])

    def test_verdict_does_not_depend_on_list_order(self):
        recs = [native(1, 5000), native(2, 5, to=MULE), native(3, 5)]
        self.assertEqual(run(recs)["txs"], run(recs[::-1])["txs"])


class Coverage(unittest.TestCase):
    def why(self, ts, c, at=None):
        return run([native(1, 9999, ts=ts)], c, at)["why"] or run([native(1, 9999, ts=ts)], c, at)["rule"]

    def test_before_binding(self):
        self.assertEqual(self.why(T0 - 1, ctx()), "BEFORE_BINDING")
        self.assertEqual(self.why(T0, ctx()), "OVER_TX_CAP")

    def test_exit_boundary(self):
        c = ctx(exit_end=T0 + 100)
        self.assertEqual(self.why(T0 + 99, c), "OVER_TX_CAP")
        self.assertEqual(self.why(T0 + 100, c), "AFTER_EXIT")

    def test_period_boundaries(self):
        c = ctx((T0, {"starts_at": iso(T0 + 50), "ends_at": iso(T0 + 90)}))
        self.assertEqual(self.why(T0 + 49, c), "OUTSIDE_PERIOD")
        self.assertEqual(self.why(T0 + 50, c), "OVER_TX_CAP")
        self.assertEqual(self.why(T0 + 90, c), "OUTSIDE_PERIOD")

    def test_report_window_boundary(self):
        self.assertEqual(self.why(T0, ctx(), T0 + 7 * DAY), "OVER_TX_CAP")
        self.assertEqual(self.why(T0, ctx(), T0 + 7 * DAY + 1), "TOO_OLD")

    def test_late_retry_is_let_through(self):
        self.assertEqual(self.why(T0, ctx(late_ok=[tx_id(1)]), T0 + 8 * DAY), "OVER_TX_CAP")

    def test_chain_clock_ahead_of_genlayer_does_not_cost_the_reporter(self):
        self.assertEqual(self.why(T0 + 50, ctx(), T0 + 40), "OVER_TX_CAP")

    def test_already_settled(self):
        self.assertEqual(run([native(1, 9999)], ctx(used=[tx_id(1)]))["result"], "SUPERSEDED")


class Versions(unittest.TestCase):
    TIGHT = {"tokens": [{"token": "native", "tx_cap": "10", "daily_cap": "20"}]}

    def test_each_side_of_a_change(self):
        c = ctx((T0, {}), (T0 + 100, self.TIGHT))
        self.assertEqual(run([native(1, 500, ts=T0 + 99)], c)["result"], "CLEAR")
        v = run([native(1, 500, ts=T0 + 100)], c)
        self.assertEqual((v["result"], v["version"]), ("BREACH", 2))

    def test_loosening_does_not_forgive_the_past(self):
        c = ctx((T0, self.TIGHT), (T0 + 100, {}))
        v = run([native(1, 500, ts=T0 + 99)], c)
        self.assertEqual((v["result"], v["version"]), ("BREACH", 1))

    def test_daily_cap_is_counted_per_version(self):
        c = ctx((T0, {}), (T0 + 100, {}))
        recs = [native(i, 900, ts=T0 + 10 + i) for i in (1, 2)] + [native(i, 900, ts=T0 + 200 + i) for i in (3, 4)]
        self.assertEqual(run(recs, c)["result"], "CLEAR")


class Days(unittest.TestCase):
    def test_exact_daily_cap_is_kept(self):
        v = run([native(1, 1000), native(2, 1000), native(3, 500)])
        self.assertEqual((v["result"], v["days"][0]["total"]), ("CLEAR", "2500"))

    def test_split_payments_break_the_daily_cap(self):
        v = run([native(1, 1000), native(2, 1000), native(3, 501)])
        self.assertEqual((v["result"], v["rule"]), ("BREACH", "OVER_DAILY_CAP"))

    def test_midnight_utc_splits_days(self):
        midnight = (T0 // DAY + 1) * DAY
        recs = [native(1, 1000, ts=midnight - 2), native(2, 1000, ts=midnight - 1), native(3, 1000, ts=midnight)]
        self.assertEqual(run(recs)["result"], "CLEAR")
        recs[2] = native(3, 1000, ts=midnight - 1)
        self.assertEqual(run(recs)["result"], "BREACH")

    def test_tokens_are_not_mixed(self):
        self.assertEqual(run([native(1, 1000), native(2, 1000), erc20(3, T0 + 9, amount=500), erc20(4, T0 + 9, amount=500)])["result"], "CLEAR")

    def test_proof_uses_the_fewest_transactions(self):
        v = run([native(i, 100) for i in range(1, 11)] + [native(11, 1000), native(12, 1000)])
        self.assertEqual(len(v["txs"]), 8)
        self.assertEqual(set(v["txs"][:2]), {tx_id(11), tx_id(12)})

    def test_single_breach_hidden_in_a_daily_report_is_found(self):
        v = run([native(1, 5000), native(2, 5)])
        self.assertEqual((v["result"], v["rule"], v["txs"]), ("BREACH", "OVER_TX_CAP", [tx_id(1)]))

    def test_individually_broken_payments_are_not_burned_by_a_daily_breach(self):
        c = ctx(slash=dict(SLASH, OVER_DAILY_CAP=9000))
        v = run([native(1, 5000), native(2, 1000), native(3, 1000), native(4, 1000)], c)
        self.assertEqual(v["rule"], "OVER_DAILY_CAP")
        self.assertNotIn(tx_id(1), v["txs"])

    def test_settled_payments_leave_the_sum(self):
        v = run([native(1, 1000), native(2, 1000), native(3, 1000)], ctx(used=[tx_id(1)]))
        self.assertEqual(v["result"], "SUPERSEDED")

    def test_ignored_payments_do_not_count(self):
        v = run([native(1, 1000), native(2, 1000), native(3, 1000, ok=False), native(4, 1000, frm=OUTSIDER)])
        self.assertEqual(v["result"], "CLEAR")

    def test_signed_payments_count_toward_the_day(self):
        v = run([erc20(1, T0 + 9, amount=500), erc20(2, T0 + 9, amount=500, sender=OUTSIDER), erc20(3, T0 + 9, amount=201, sender=OUTSIDER)])
        self.assertEqual(v["rule"], "OVER_DAILY_CAP")


if __name__ == "__main__":
    unittest.main()
