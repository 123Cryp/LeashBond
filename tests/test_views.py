"""Read methods, the composable status view and the dry-run checker."""
import json
import unittest

from _bootstrap import (AGENT, BOND, C, Case, MULE, OPERATOR, OUTSIDER, PRINCIPAL, REPORTER, T0, erc20, iso, terms, tx_id,
                        tx_record)


class Status(Case):
    def status(self, wallet=AGENT, chain="base-sepolia", **kw):
        return self.w.view("get_leash_status", wallet, chain, **kw)

    def test_unknown_wallet(self):
        s = self.status()
        self.assertEqual((s["active"], s["status"], s["bond_left"], s["leash_id"]), (False, "NONE", "0", ""))

    def test_address_and_chain_are_case_insensitive(self):
        i = self.w.active()
        s = self.status(AGENT.upper().replace("0X", "0x"), " Base-Sepolia ")
        self.assertEqual((s["leash_id"], s["active"], s["bond_left"]), (i, True, str(BOND)))

    def test_same_wallet_on_another_chain_is_not_covered(self):
        self.w.active()
        self.assertFalse(self.status(chain="base")["active"])

    def test_turns_inactive_when_coverage_ends(self):
        i = self.w.active()
        self.w.call(OPERATOR, "request_exit", i)
        self.assertTrue(self.status()["active"])
        self.w.skip(C.EXIT_NOTICE)
        s = self.status()
        self.assertEqual((s["active"], s["status"], s["bond_left"]), (False, "EXITING", str(BOND)))

    def test_not_active_before_the_period_starts(self):
        self.w.active(t=terms(starts_at=iso(T0 + 5000)))
        self.assertFalse(self.status()["active"])
        self.w.now = T0 + 5000
        self.assertTrue(self.status()["active"])

    def test_history_and_empty_bond(self):
        i = self.w.active(slash={"OVER_TX_CAP": 10000})
        self.w.judge(self.w.filed(i, "OVER_TX_CAP", [self.w.pay(1, value=5000)]))
        s = self.status()
        self.assertEqual((s["active"], s["breaches_hard"], s["bond_left"], s["slashed_total"]), (False, 1, "0", str(BOND)))
        self.assertGreater(s["last_breach_at"], 0)

    def test_provisional_ruling_is_not_history(self):
        i = self.w.active()
        self.w.ruling = "OUTSIDE_PURPOSE"
        self.w.judge(self.w.filed(i, "OUTSIDE_PURPOSE", [self.w.pay(1)]))
        self.assertEqual((self.status()["breaches_soft"], self.status()["open_reports"]), (0, 1))

    def test_works_without_a_clock(self):
        self.w.active()
        self.assertTrue(self.status(now=False)["active"])


class Lists(Case):
    def test_config_has_every_window(self):
        c = self.w.view("get_config")
        for key in ("bind_window", "version_delay", "report_window", "response_window", "judge_timeout", "appeal_window",
                    "exit_notice", "retry_window", "unbonding", "report_stake", "appeal_bond", "min_bond", "chains"):
            self.assertTrue(c[key], key)

    def test_user_lists(self):
        i = self.w.active()
        self.w.filed(i, "OVER_TX_CAP", [tx_id(1)])
        self.assertEqual(self.w.view("list_user_leashes", PRINCIPAL, 0, 9)["total"], 1)
        self.assertEqual(self.w.view("list_user_leashes", OPERATOR.upper().replace("0X", "0x"), 0, 9)["total"], 1)
        self.assertEqual(self.w.view("list_user_leashes", OUTSIDER, 0, 9)["total"], 0)
        self.assertEqual(self.w.view("list_user_reports", REPORTER, 0, 9)["items"][0]["tx_count"], 1)
        self.assertEqual(self.w.view("list_leash_reports", i, 0, 9)["total"], 1)
        self.assertEqual(self.w.view("list_reports", 0, 9)["items"][0]["title"], "Travel agent")

    def test_timeline_tells_the_story_newest_first(self):
        i = self.w.active()
        r = self.w.filed(i, "OVER_TX_CAP", [self.w.pay(1, value=5000)])
        self.w.judge(r)
        t = self.w.view("get_timeline", i, 0, 50)["items"]
        self.assertEqual([e["kind"] for e in t], ["BREACH_HARD", "REPORTED", "ACTIVATED", "BONDED", "CREATED"])
        self.assertEqual(t[0]["report"], r)
        self.assertTrue(all(a["at"] >= b["at"] for a, b in zip(t, t[1:])))
        self.assertEqual(self.w.view("list_activity", 0, 2)["total"], 5)

    def test_stats(self):
        i = self.w.active()
        self.w.judge(self.w.filed(i, "OVER_TX_CAP", [self.w.pay(1, value=5000)]))
        self.w.judge(self.w.filed(i, "OVER_TX_CAP", [self.w.pay(2)]))
        s = self.w.view("get_stats")
        self.assertEqual((s["leashes"], s["active"], s["reports"], s["breaches_hard"], s["compliant"]), (1, 1, 2, 1, 1))
        self.assertEqual(int(s["paid_principals"]) + int(s["paid_reporters"]), BOND * 4 // 10)

    def test_unknown_ids(self):
        for name in ("get_leash", "get_report"):
            with self.assertRaises(Exception) as ctx:
                self.w.view(name, "x9")
            self.assertIn("with this id", str(ctx.exception))


class Checker(Case):
    def check(self, i, *records):
        return self.w.view("check_transactions", i, json.dumps(records))

    def test_agrees_with_a_real_report(self):
        i = self.w.active(slash={"OVER_TX_CAP": 1500, "FORBIDDEN_RECIPIENT": 1600, "OUTSIDE_PURPOSE": 500})
        cases = [tx_record(1, self.w.now, value=5000), tx_record(2, self.w.now, value=5), tx_record(3, self.w.now, value=5, to=MULE),
                 erc20(4, self.w.now, amount=501), tx_record(5, self.w.now, value=5000, ok=False)]
        for rec in cases:
            dry = self.check(i, rec)
            r = self.w.filed(i, "OVER_TX_CAP", [self.w.show(rec)])
            self.w.judge(r)
            real = self.w.report(r)
            self.assertEqual(dry["rows"], real["verdict"]["rows"])
            self.assertEqual((dry["result"], dry["slash"], dry["reward"]), (real["verdict"]["result"], real["slashed"], real["reward"]))

    def test_shows_the_purpose_question(self):
        i = self.w.active()
        out = self.check(i, tx_record(1, self.w.now, value=5, raw="0x" + b"Hotel".hex()))
        self.assertEqual((out["result"], out["purpose"], out["memo"]), ("CLEAR", "Only travel bookings.", "Hotel"))

    def test_flags_settled_transactions(self):
        i = self.w.active()
        rec = tx_record(1, self.w.now, value=5000)
        self.w.judge(self.w.filed(i, "OVER_TX_CAP", [self.w.show(rec)]))
        self.assertEqual(self.check(i, rec)["result"], "SUPERSEDED")

    def test_daily_total(self):
        i = self.w.active()
        out = self.check(i, *[tx_record(n, self.w.now, value=1000) for n in (1, 2, 3)])
        self.assertEqual((out["rule"], out["days"][0]["total"], out["days"][0]["cap"]), ("OVER_DAILY_CAP", "3000", "2500"))

    def test_refuses_nonsense(self):
        i = self.w.active()
        for bad in ("x", "{}", "[]", "[1]", '[{"hash": "0x1"}]', json.dumps([tx_record(1, T0, confirmations=0)]),
                    json.dumps([tx_record(1, T0), tx_record(1, T0)])):
            with self.subTest(bad[:20]), self.assertRaises(Exception):
                self.w.view("check_transactions", i, bad)

    def test_needs_a_started_leash(self):
        i = self.w.bonded()
        with self.assertRaises(Exception) as ctx:
            self.check(i, tx_record(1, T0))
        self.assertIn("not started", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
