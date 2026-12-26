"""Shared test harness: loads one contract file against the offline SDK stub
and plays transactions, a clock, a block explorer and a model.

Set LB_CONTRACT to run the whole suite against another file, for example
contract_deploy.py. Tests read window lengths from the contract, so the same
suite runs on the short-window testnet build."""
import copy
import datetime as _dt
import importlib.util
import json
import os
import sys
import unittest
from urllib.parse import parse_qsl, urlsplit

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "genlayer_stub"))
import genlayer as sdk  # noqa: E402

ROOT = os.path.dirname(_HERE)
CONTRACT_PATH = os.environ.get("LB_CONTRACT") or os.path.join(ROOT, "contract.py")
_spec = importlib.util.spec_from_file_location("leashbond_contract", CONTRACT_PATH)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)
gl = m.gl
C = next(v for v in vars(m).values() if isinstance(v, type) and issubclass(v, gl.Contract) and v is not gl.Contract)

GEN = 10 ** 18
STAKE = int(C.REPORT_STAKE)
APPEAL = int(C.APPEAL_BOND)
BOND = 100 * GEN
DAY = 86400
T0 = int(_dt.datetime(2030, 1, 1, 1, tzinfo=_dt.timezone.utc).timestamp())


def who(n):
    return "0x" + format(n, "02x") * 20


PRINCIPAL, OPERATOR, AGENT = who(0x11), who(0x22), who(0xA1)
REPORTER, REPORTER2, OUTSIDER = who(0x33), who(0x44), who(0x55)
SHOP, SHOP2, ROUTER, MULE = who(0xB1), who(0xB2), who(0xB3), who(0xEE)
USDC, FAKE = who(0xC1), who(0xCF)
HOST = "base-sepolia.blockscout.com"


def tx_id(n):
    return "0x" + format(n, "064x")


def iso(ts):
    return _dt.datetime.fromtimestamp(ts, _dt.timezone.utc).isoformat()


def party(address, **extra):
    return dict({"hash": address, "is_contract": False, "name": None, "metadata": None, "proxy_type": None}, **extra)


def token_transfer(frm, to, amount, token=USDC, index=1, kind="ERC-20", tx=None):
    """One entry shaped like Base Sepolia's Blockscout v2 answer."""
    total = {"decimals": "6", "ui_multiplier": None, "value": str(amount)} if kind == "ERC-20" else {"token_id": "7"}
    return {"from": party(frm), "to": party(to), "log_index": index, "token_type": kind, "type": "token_transfer",
            "token": {"address_hash": token, "decimals": "6", "symbol": "USDC", "type": kind}, "total": total,
            "transaction_hash": tx}


def tx_record(n, ts, frm=AGENT, to=SHOP, value=0, transfers=(), raw="0x", ok=True, confirmations=50, overflow=False,
              to_name=None, **extra):
    rec = {
        "hash": tx_id(n), "status": "ok" if ok else "error", "result": "success" if ok else "execution reverted",
        "block_number": 1000 + n, "timestamp": iso(ts).replace("+00:00", ".000000Z"), "confirmations": confirmations, "value": str(value),
        "from": party(frm), "to": party(to, name=to_name) if to else None, "raw_input": raw, "method": None,
        "token_transfers": [dict(t, transaction_hash=tx_id(n)) for t in transfers], "token_transfers_overflow": overflow,
    }
    rec.update(extra)
    return rec


def terms(**over):
    base = {
        "tokens": [
            {"token": "native", "symbol": "ETH", "decimals": "18", "tx_cap": "1000", "daily_cap": "2500"},
            {"token": USDC, "symbol": "USDC", "decimals": "6", "tx_cap": "500", "daily_cap": "1200"},
        ],
        "recipients": [SHOP, SHOP2, ROUTER], "ends_at": iso(T0 + 200 * DAY), "purpose": "Only travel bookings.",
    }
    base.update(over)
    return base


def erc20(n, ts, to=SHOP, amount=100, token=USDC, frm=AGENT, sender=None):
    """A direct ERC-20 transfer() call, or one submitted by `sender`."""
    raw = "0xa9059cbb" + "0" * 128 if sender is None else "0xe3ee160e" + "0" * 128
    return tx_record(n, ts, frm=sender or frm, to=token, raw=raw, transfers=[token_transfer(frm, to, amount, token)])


class Refused(Exception):
    """The contract rejected the call; nothing changed."""


class World:
    """One deployed contract plus everything around it."""

    def __init__(self):
        self.now = T0
        self.pages = {}
        self._listing = []
        self.fetched = []
        self.prompts = []
        self.ruling = "UNCLEAR"
        self.paid = {}
        self.stuck = 0
        self.received = 0
        gl.message_raw["datetime"] = iso(self.now)
        self.c = C()
        sdk.state.forged_leader = None
        sdk.state.leader_done = None
        type(gl.nondet.web).handler = self._serve
        type(gl.nondet).model = self._answer

    def _serve(self, url):
        self.fetched.append(url)
        page = self.pages.get(url)
        if page is None and "/addresses/" in url:
            page = self._outflow_page(url)
        if isinstance(page, BaseException):
            raise page
        if page is None:
            return 404, b'{"message":"Not found"}'
        if isinstance(page, tuple):
            return page
        return 200, json.dumps(page).encode()

    def _answer(self, prompt):
        self.prompts.append(prompt)
        value = self.ruling
        if callable(value):
            value = value(prompt)
        if isinstance(value, BaseException):
            raise value
        return value if isinstance(value, dict) or value is None else {"ruling": value, "reason": "Because of the facts."}

    def crowd(self, record, items, host=HOST):
        """Serve the wallet's own token-transfer list the way Blockscout does:
        filtered by sender and token, newest first, 50 per page, with a cursor
        that stands just after the last item."""
        items = [dict(i, transaction_hash=i.get("transaction_hash") or record["hash"], block_number=i.get("block_number", record["block_number"])) for i in items]
        self._listing += items
        self.show(record, host)
        return record["hash"]

    def _outflow_page(self, url):
        parts = urlsplit(url)
        q = dict(parse_qsl(parts.query))
        wallet = parts.path.split("/")[4]
        assert (q["type"], q["filter"]) == ("ERC-20", "from"), url
        at = (int(q["block_number"]), int(q["index"]))
        rows = [i for i in self._listing if i["from"]["hash"] == wallet and i["token"]["address_hash"] == q["token"]
                and (i["block_number"], i["log_index"]) < at]
        rows.sort(key=lambda i: (i["block_number"], i["log_index"]), reverse=True)
        page, more = rows[:50], len(rows) > 50
        last = page[-1] if page else None
        return {"items": page, "next_page_params": {"index": last["log_index"], "filter": "from", "token": q["token"],
                                                      "block_number": last["block_number"]} if more else None}

    def show(self, record, host=HOST):
        base = "https://" + host + "/api/v2/transactions/" + record["hash"]
        self.pages[base] = record
        return record["hash"]

    def call(self, sender, name, *args, value=0):
        """A write transaction: rolls storage back when refused. Value attached
        to a refused call stays in the contract, as it does on Studio."""
        method = getattr(C, name)
        if method.kind == "view" or (value and method.kind != "payable"):
            raise AssertionError(name + " cannot take this call")
        gl.message_raw["datetime"] = iso(self.now)
        gl.message.sender_address = sdk.Address(sender)
        gl.message.value = sdk.u256(value)
        before = copy.deepcopy(self.c.__dict__)
        self.c.balance += value
        self.received += value
        gl.evm.transfers.clear()
        try:
            out = getattr(self.c, name)(*args)
        except (sdk.UserError, sdk.Undetermined, sdk.NondetCrash) as e:
            self.c.__dict__.clear()
            self.c.__dict__.update(before)
            self.c.balance += value
            self.stuck += value
            if isinstance(e, sdk.UserError):
                raise Refused(e.message)
            raise
        for address, amount in gl.evm.transfers:
            self.c.balance -= amount
            self.paid[address] = self.paid.get(address, 0) + amount
        gl.evm.transfers.clear()
        return out

    def view(self, name, *args, now=True):
        gl.message_raw["datetime"] = iso(self.now) if now else None
        assert getattr(C, name).kind == "view"
        before = copy.deepcopy(self.c.__dict__)
        out = getattr(self.c, name)(*args)
        assert before == self.c.__dict__, name + " changed storage"
        return json.loads(out)

    # shortcuts ------------------------------------------------------------

    def leash(self, i="l1"):
        return self.view("get_leash", i)

    def report(self, i="r1"):
        return self.view("get_report", i)

    def credit(self, address):
        return int(self.view("get_credit", address))

    def money(self):
        return self.view("get_accounting")

    def skip(self, seconds):
        self.now += seconds
        return self.now

    def draft(self, t=None, bond=BOND, slash="", operator=OPERATOR, wallet=AGENT, principal=PRINCIPAL):
        return self.call(principal, "create_leash", "Travel agent", operator, wallet, "base-sepolia",
                         json.dumps(t or terms()), str(bond), slash and json.dumps(slash), "")

    def bonded(self, **kw):
        i = self.draft(**kw)
        out = json.loads(self.call(kw.get("operator", OPERATOR), "accept_and_bond", i, value=kw.get("bond", BOND)))
        assert out["ok"], out
        return i

    def proof(self, i, n=900000, frm=None, **kw):
        leash = self.leash(i)
        rec = tx_record(n + int(i[1:]), self.now, frm=frm or leash["wallet"], to=leash["wallet"],
                        raw="0x" + leash["nonce"], **kw)
        return self.show(rec)

    def active(self, **kw):
        i = self.bonded(**kw)
        self.skip(5)
        assert self.call(kw.get("operator", OPERATOR), "prove_wallet", i, self.proof(i)) == "ACTIVE"
        self.skip(5)
        return i

    def file(self, i, rule, hashes, sender=REPORTER, note="", value=STAKE):
        hashes = hashes if isinstance(hashes, str) else ",".join(hashes)
        return json.loads(self.call(sender, "file_report", i, rule, hashes, note, value=value))

    def filed(self, *args, **kw):
        out = self.file(*args, **kw)
        assert out["ok"], out
        return out["report_id"]

    def judge(self, r, sender=OUTSIDER, wait=True):
        if wait:
            self.now = max(self.now, self.report(r)["response_deadline"])
        return self.call(sender, "judge_report", r)

    def pay(self, n, **kw):
        """A native payment by the agent now, visible on the explorer."""
        kw.setdefault("value", 100)
        return self.show(tx_record(n, self.now, **kw))


class Case(unittest.TestCase):
    def setUp(self):
        self.w = World()

    def tearDown(self):
        self.balanced()

    def balanced(self, w=None):
        w = w or self.w
        a = w.money()
        self.assertEqual(int(a["balance"]) - w.stuck, int(a["locked"]) + int(a["credits"]) + int(a["treasury"]))
        self.assertEqual(int(a["surplus"]), w.stuck)
        self.assertEqual(int(a["balance"]), w.received - sum(w.paid.values()))

    def refused(self, text, sender, name, *args):
        with self.assertRaises(Refused) as ctx:
            self.w.call(sender, name, *args)
        self.assertIn(text, str(ctx.exception))

    def bounced(self, text, sender, name, *args, value):
        """A payable refusal: money credited back, nothing else changed."""
        before = self.w.credit(sender)
        locked = self.w.money()["locked"]
        out = json.loads(self.w.call(sender, name, *args, value=value))
        self.assertFalse(out["ok"])
        self.assertIn(text, out["error"])
        self.assertEqual(self.w.credit(sender), before + value)
        self.assertEqual(self.w.money()["locked"], locked)
