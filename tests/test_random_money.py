"""Random play. After every action:

    contract balance == locked + credits owed + treasury (always 0)

and `locked` equals what the open leashes and reports say they hold. At the end
of every game time runs out, outsiders close everything, everybody withdraws,
and the contract must hold exactly nothing.

LB_GAMES sets the number of games (default 2000, 40 actions each)."""
import json
import os
import random
import unittest

from _bootstrap import (AGENT, APPEAL, C, GEN, MULE, OPERATOR, OUTSIDER, PRINCIPAL, REPORTER, REPORTER2, ROUTER, SHOP, STAKE,
                        USDC, Refused, World, erc20, m, sdk, terms, tx_id, tx_record, who)

GAMES = int(os.environ.get("LB_GAMES", "2000"))
STEPS = 40
PEOPLE = [PRINCIPAL, OPERATOR, REPORTER, REPORTER2, OUTSIDER, AGENT]
WALLETS = [AGENT, who(0xA2)]


class Game:
    def __init__(self, seed):
        self.r = random.Random(seed)
        self.w = World()
        self.n = 0
        self.log = []
        self.w.ruling = lambda prompt: self.answer
        self.answer = "UNCLEAR"

    def ids(self, store):
        return list(getattr(self.w.c, store).keys()) or ["none"]

    def pick(self, store, status):
        """Usually a record in a useful state, sometimes any record at all."""
        ids = self.ids(store)
        if self.r.random() < .85:
            data = getattr(self.w.c, store)
            ids = [i for i in ids if i in data and json.loads(data[i])["status"] in status] or ids
        return self.r.choice(ids)

    def open_live(self, purpose_ruling):
        """A live leash, and on request a purpose ruling waiting for appeal."""
        i = self.w.active()
        if purpose_ruling:
            self.n = 1
            self.w.show(tx_record(1, self.w.now, value=5))
            r = self.w.filed(i, "OUTSIDE_PURPOSE", [tx_id(1)])
            self.answer = self.r.choice(m.RULINGS)
            self.w.judge(r)

    def try_call(self, sender, name, *args, value=0):
        self.log.append((name, args, value))
        try:
            return self.w.call(sender, name, *args, value=value)
        except (Refused, sdk.Undetermined):
            return None

    def payment(self):
        self.n += 1
        ts = self.w.now - self.r.choice([0, 0, 0, 1, 100, C.REPORT_WINDOW + 5])
        wallet = self.r.choice(WALLETS + [AGENT] * 4)
        if self.r.random() < .5:
            rec = tx_record(self.n, ts, frm=wallet, value=self.r.choice([5, 900, 1000, 1001]), to=self.r.choice([SHOP, MULE]),
                            ok=self.r.random() < .9)
        else:
            rec = erc20(self.n, ts, frm=wallet, amount=self.r.choice([5, 400, 501]), sender=self.r.choice([None, ROUTER]))
        if self.r.random() < .9:
            self.w.show(rec)

    def step(self):
        r, w = self.r, self.w
        self.answer = r.choice(m.RULINGS + ("NONSENSE",))
        someone = r.choice(PEOPLE)
        act = r.choice([0, 1, 2, 3, 4, 4, 4, 5, 6, 7, 7, 8, 9, 10, 11, 11, 12, 12, 13, 14, 15, 16, 17, 18, 19, 19])
        leash = self.pick("leashes", {0: (), 1: ("DRAFT",), 2: ("BONDED",), 3: ("BONDED",)}.get(act, ("ACTIVE", "EXITING")))
        report = self.pick("reports", {11: ("RULED",), 12: ("RULED", "APPEALED")}.get(act, ("FILED",)))
        if act == 0:
            self.try_call(PRINCIPAL, "create_leash", "T", OPERATOR, r.choice(WALLETS), "base-sepolia", json.dumps(terms()),
                          str(r.choice([5, 7, 1000]) * GEN), r.choice(["", '{"OVER_TX_CAP": 9999, "REPORTER": 777}']), "")
        elif act == 1:
            need = int(json.loads(w.c.leashes[leash])["bond_required"]) if leash in w.c.leashes else GEN
            self.try_call(r.choice([OPERATOR, OPERATOR, someone]), "accept_and_bond", leash, value=r.choice([need, need, need + 1]))
        elif act in (2, 3) and leash in w.c.leashes:
            data = json.loads(w.c.leashes[leash])
            if data["status"] == "BONDED":
                self.n += 1
                self.try_call(OPERATOR, "prove_wallet", leash, w.show(tx_record(self.n, w.now, frm=data["wallet"], raw="0x" + data["nonce"])))
        elif act == 4:
            self.payment()
        elif act in (5, 6, 7) and self.n:
            rule = r.choice(m.RULES)
            pool = [tx_id(k) for k in range(max(1, self.n - 14), self.n + 1)]
            picked = r.sample(pool, min(len(pool), r.randint(1, 12))) if rule == "OVER_DAILY_CAP" else [r.choice(pool)]
            self.try_call(someone, "file_report", leash, rule, ",".join(picked), "note", value=r.choice([STAKE, STAKE, STAKE, 3]))
        elif act in (8, 9, 10):
            if r.random() < .7:
                w.skip(C.RESPONSE_WINDOW)
            self.try_call(someone, "judge_report", report)
        elif act == 11:
            self.try_call(r.choice([OPERATOR, REPORTER, PRINCIPAL]), "appeal", report, "why", value=r.choice([APPEAL, APPEAL, 1]))
        elif act == 12:
            self.try_call(someone, r.choice(["judge_appeal", "finalize_report", "expire_report"]), report)
        elif act == 13:
            self.try_call(PRINCIPAL, "ratify", report)
        elif act == 14:
            self.try_call(OPERATOR, "respond", report, "answer")
        elif act == 15:
            self.try_call(OPERATOR, r.choice(["request_exit", "cancel_unbound", "finalize_exit"]), leash)
        elif act == 16:
            self.try_call(someone, "withdraw")
        elif act == 17:
            self.try_call(OPERATOR, "top_up_bond", leash, value=r.randint(0, 3 * GEN))
        elif act == 18:
            f = self.try_call(PRINCIPAL, "propose_amendment", leash, json.dumps(terms(recipients="any")))
            self.try_call(OPERATOR, "accept_amendment", leash, f or "x")
        else:
            w.skip(r.choice([1, C.VERSION_DELAY, C.RESPONSE_WINDOW, C.APPEAL_WINDOW, C.JUDGE_TIMEOUT]))

    def check(self):
        a = self.w.view("get_accounting")
        locked = int(a["locked"])
        assert int(a["balance"]) == locked + int(a["credits"]) + int(a["treasury"]), a
        assert a["credits"] == str(sum(int(v) for v in self.w.c.credits.values())), "credit ledger"
        held = sum(int(json.loads(x)["bond"]) for x in self.w.c.leashes.values())
        open_by_leash = {}
        for raw in self.w.c.reports.values():
            rep = json.loads(raw)
            if rep["status"] != "CLOSED":
                held += int(rep["stake"])
                open_by_leash[rep["leash"]] = open_by_leash.get(rep["leash"], 0) + 1
            if rep["status"] == "APPEALED":
                held += int(rep["appeal"]["bond"])
        assert held == locked, "locked does not match the records"
        for x in self.w.c.leashes.values():
            leash = json.loads(x)
            assert leash["open_reports"] == open_by_leash.get(leash["id"], 0)
            assert int(leash["bond"]) >= 0
        slashed = [h for raw in self.w.c.reports.values() for h in [json.loads(raw)["leash"] + t for t in json.loads(raw)["breach_txs"]
                                                                  if json.loads(raw)["outcome"].startswith("BREACH")]]
        assert len(slashed) == len(set(slashed)), "one transaction was slashed twice"

    def drain(self):
        """Nobody cooperates any more; an outsider sweeps up."""
        w = self.w
        w.pages.clear()
        w.skip(400 * 86400)
        for _ in range(2):
            for rid in self.ids("reports"):
                for name in ("finalize_report", "expire_report"):
                    self.try_call(OUTSIDER, name, rid)
            w.skip(C.RETRY_WINDOW + 1)
        for lid in self.ids("leashes"):
            for name in ("cancel_unbound", "finalize_exit"):
                self.try_call(OUTSIDER, name, lid)
        assert int(w.c.locked) == 0, "GEN stayed locked"
        for person in list(w.c.credits.keys()):
            self.try_call(person, "withdraw")
        assert w.c.balance == 0, "GEN stayed in the contract"
        assert sum(w.paid.values()) == w.received


class RandomPlay(unittest.TestCase):
    def test_money_adds_up_after_every_action(self):
        closed, breaches, appeals, seen = 0, 0, 0, set()
        for seed in range(GAMES):
            game = Game(seed)
            # A live leash first, so that games reach the interesting states.
            if seed % 4:
                game.open_live(purpose_ruling=seed % 4 == 3)
            try:
                for _ in range(STEPS):
                    game.step()
                    game.check()
                game.drain()
            except AssertionError as e:
                self.fail("seed " + str(seed) + ": " + str(e) + "\n" + "\n".join(map(str, game.log[-12:])))
            stats = json.loads(game.w.c.stats)
            breaches += stats["breaches_hard"] + stats["breaches_soft"]
            closed += stats["reports"]
            for raw in game.w.c.reports.values():
                rep = json.loads(raw)
                seen.add(rep["outcome"])
                appeals += rep["appeal"] is not None
        if GAMES >= 500:
            self.assertGreater(breaches, GAMES // 20, "the games are too tame to mean anything")
            self.assertGreater(closed, GAMES)
            self.assertGreater(appeals, GAMES // 50)
            self.assertEqual(seen, {"BREACH_HARD", "BREACH_SOFT", "COMPLIANT", "RATIFIED", "INCONCLUSIVE"})


if __name__ == "__main__":
    unittest.main()
