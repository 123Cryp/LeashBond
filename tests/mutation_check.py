"""Breaks the contract on purpose and checks that the suite notices.

Each entry changes one thing in contract.py. The whole suite runs on the broken
copy and must fail; a mutant that survives means a missing test.

    python3 tests/mutation_check.py
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MUTANTS = [
    ("cap lets one extra wei through", "total > caps[token]", "total > caps[token] + 1"),
    ("daily cap ignored", '"over": total > cap', '"over": False'),
    ("day boundary moved", 'row["ts"] // DAY)', '(row["ts"] + 1) // DAY)'),
    ("newest version judges the past", 'if version["from"] <= ts:', "if True:"),
    ("failed transactions count", 'ok = status == "ok"', "ok = True"),
    ("forged token events count", "items.append(dict(tr, proven=direct))", "items.append(dict(tr, proven=True))"),
    ("signed payments escape", 'if own or terms["count_delegated"]:', "if own:"),
    ("allowlisting a token opens every recipient", ' and record["to"] != item["token"]', ""),
    ("validator trusts the leader's records", 'leader.get("records") == mine["records"]', "True"),
    ("validator trusts the leader's verdict", 'and leader.get("verdict") == mine["verdict"]', ""),
    ("validator trusts the leader's ruling", 'and leader.get("ruling") == mine["ruling"]', ""),
    ("wallet proof not compared", "return leader_result.calldata == binding_block(hosts, tx_hash, wallet, nonce)", "return True"),
    ("wallet proof without nonce", 'self._need(proof["nonce_found"],', "self._need(True,"),
    ("wallet proof from anyone", 'self._need(proof["from"] == leash["wallet"],', "self._need(True,"),
    ("wallet on two leashes", 'self._need(not (key in self.bindings and self.bindings[key]),', "self._need(True,"),
    ("judging before the response window ends", 'self._need(now >= report["response_deadline"],', "self._need(True,"),
    ("settling before the appeal window ends", 'self._need(self._now() >= report["appeal_deadline"],', "self._need(True,"),
    ("fetch failure counts against the reporter", 'return {"ok": False}\n            records.append', 'continue\n            records.append'),
    ("transaction can be slashed twice", 'self._set_mark(leash["id"], tx_hash, "slashed:" + report["id"])', "pass"),
    ("purpose can be ruled twice", 'self._set_mark(leash["id"], "ruled:" + tx_hash, report["id"])', "pass"),
    ("bond paid out without unlocking", "self._unlock(left)", "pass"),
    ("slash not limited to the bond", ' // 10000, int(leash["bond"]))\n            reward', " // 10000, 10 ** 60)\n            reward"),
    ("reporter reward uncapped", "int(self.REWARD_CAP))\n            leash", "10 ** 60)\n            leash"),
    ("reporter paid on a false report", 'leash["operator"] if outcome == "COMPLIANT" else', 'report["reporter"] if outcome == "COMPLIANT" else'),
    ("exit ends coverage at once", 'exit_end=now + self.EXIT_NOTICE', "exit_end=now"),
    ("exit ignores open reports", 'self._need(leash["open_reports"] == 0,', "self._need(True,"),
    ("exit skips unbonding", 'self._need(int(leash["bond"]) == 0 or self._now() >= self._release_at(leash),', "self._need(True,"),
    ("anyone can ratify", 'self._need(self._caller() == leash["principal"], "only the principal can ratify")', "pass"),
    ("amendment accepted unread", 'self._need(str(fingerprint).strip().lower() == proposal["hash"],', "self._need(True,"),
    ("amendment starts at once", "starts = max(now + self.VERSION_DELAY,", "starts = max(now,"),
    ("look-alike hosts accepted", 'and parts.hostname in hosts', 'and any((parts.hostname or "").startswith(h) for h in hosts)'),
    ("userinfo accepted", "and parts.netloc == parts.hostname", ""),
    ("refused stake kept", "self._credit(self._caller(), value)\n        reason", "reason"),
    ("lost appeal bond returned", "        if won:\n", "        if True:\n"),
    ("timeout gives no second chance", 'str(now + self.RETRY_WINDOW))', '"0")'),
    ("withdraw does not clear the credit", "self.credits[caller] = u256(0)", "pass"),
    ("half-read token list treated as whole", 'complete = extra["next_page_params"] is None', "complete = True"),
    ("unread transfers treated as read", "        unread = unread or cursor\n", ""),
    ("pointed report treated as a full read", 'unread = {"start": start} if start is not None else None', "unread = None"),
    ("pointer ignored", 'job["starts"].get(tx_hash))', "None)"),
    ("transfers of other transactions mixed in", ' if str(i["transaction_hash"]).lower() == tx_hash]', "]"),
    ("crowded direct transfer of an unlisted token missed", "        wanted.append(called)\n", "        pass\n"),
    ("only the named rule is checked", 'for rule in row["failed"]:', 'for rule in row["failed"][:0]:'),
]


def main():
    with open(os.path.join(ROOT, "contract.py"), encoding="utf-8") as fh:
        source = fh.read()
    survived = []
    for label, old, new in MUTANTS:
        if source.count(old) != 1:
            raise SystemExit("mutant no longer applies: " + label + " (" + str(source.count(old)) + " matches)")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "mutant.py")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(source.replace(old, new))
            env = dict(os.environ, LB_CONTRACT=path, LB_GAMES="40", PYTHONDONTWRITEBYTECODE="1")
            run = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-f"], cwd=ROOT, env=env,
                                 capture_output=True, text=True)
        caught = run.returncode != 0
        first = next((x for x in run.stderr.splitlines() if x.startswith(("FAIL:", "ERROR:"))), "")
        print(("caught    " if caught else "SURVIVED  ") + label + ("  <- " + first.split(" ")[1] if first else ""))
        if not caught:
            survived.append(label)
    print(str(len(MUTANTS) - len(survived)) + " of " + str(len(MUTANTS)) + " mutants caught")
    if survived:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
