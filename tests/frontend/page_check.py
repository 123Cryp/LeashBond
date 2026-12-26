"""Drives index.html in Chromium against the real contract code.

The page's SDK import is answered with a small shim whose reads and writes run
the offline contract (tests/_bootstrap.py), and explorer requests are answered
from the same fake explorer, so every number on the screen comes out of the
contract. Needs Playwright, so CI does not run it.

    python3 tests/frontend/page_check.py [folder for screenshots]
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
os.environ.setdefault("LB_CONTRACT", os.path.join(ROOT, "contract_testnet_deploy.py"))
sys.path.insert(0, os.path.dirname(HERE))
import _bootstrap as b  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

SHOTS = sys.argv[1] if len(sys.argv) > 1 else ""
CONTRACT = "0x" + "c0" * 20
GEN = b.GEN
SDK = """
const call = async (path, body) => (await fetch("https://rpc.test/" + path, { method: "POST", body: JSON.stringify(body) })).json();
let n = 0;
export const createAccount = (key) => ({ address: window.__acct || "0x" + "55".repeat(20) });
export const createClient = ({ account }) => ({
  readContract: async (q) => { const r = await call("read", q); if (r.error) throw new Error(r.error); return r.value; },
  request: async () => window.__balance || "0x3635c9adc5dea00000",
  writeContract: async (q) => {
    if (window.__walletError) { const e = new Error(window.__walletError); throw e; }
    const r = await call("write", { ...q, value: String(q.value), from: account.address || account });
    window.__receipts = window.__receipts || {}; const hash = "0x" + (++n).toString(16).padStart(64, "0"); window.__receipts[hash] = r; return hash;
  },
  waitForTransactionReceipt: async ({ hash }) => window.__receipts[hash]
});
export const studionet = { id: 61999, name: "GenLayer Studio" };
"""


def seed():
    w = b.World()
    w.now = int(time.time()) - 5 * 3600
    end = lambda days: b.iso(w.now + days * 86400)  # noqa: E731
    travel = lambda **kw: b.terms(ends_at=end(90), purpose="Only flights, hotels and trains for company trips.", tokens=[  # noqa: E731
        {"token": "native", "symbol": "ETH", "decimals": "18", "tx_cap": str(10 ** 15), "daily_cap": str(2 * 10 ** 15)},
        {"token": b.USDC, "symbol": "USDC", "decimals": "6", "tx_cap": "50000000", "daily_cap": "120000000"}], **kw)

    def make(title, wallet, terms, bond=25, bind=True, accept=True):
        i = w.call(b.PRINCIPAL, "create_leash", title, b.OPERATOR, wallet, "base-sepolia", json.dumps(terms), str(bond * GEN), "", "")
        if accept:
            w.call(b.OPERATOR, "accept_and_bond", i, value=bond * GEN)
        if accept and bind:
            w.call(b.OPERATOR, "prove_wallet", i, w.proof(i))
        w.skip(30)
        return i

    one = make("Travel booking agent", b.AGENT, travel())
    r = w.filed(one, "OVER_TX_CAP", [w.pay(1, value=3 * 10 ** 15)], note="Three times the cap in one go")
    w.call(b.OPERATOR, "respond", r, "The fare went up while the agent was paying.")
    w.judge(r)
    f = w.call(b.PRINCIPAL, "propose_amendment", one, json.dumps(travel(recipients="any")))
    w.call(b.OPERATOR, "accept_amendment", one, f)
    w.skip(600)
    w.ruling = {"ruling": "OUTSIDE_PURPOSE", "reason": "The memo names casino chips, which is not travel."}
    casino = w.filed(one, "OUTSIDE_PURPOSE", [w.pay(2, value=10 ** 14, raw="0x" + b"casino chips".hex())])
    w.judge(casino)
    w.now = w.report(casino)["appeal_deadline"]
    w.call(b.OUTSIDER, "finalize_report", casino)
    w.judge(w.filed(one, "FORBIDDEN_TOKEN", [w.pay(3, value=10 ** 14)], sender=b.REPORTER2))
    two = make("Cloud bills agent", b.who(0xA2), travel(), 10)
    make("Research data buyer", b.who(0xA3), travel(), 5, bind=False)
    make("Ad spend agent with a rather long title that wraps over lines", b.who(0xA4), travel(), 100, accept=False)
    gone = make("Old shopping agent", b.who(0xA5), travel(), 5)
    w.call(b.OPERATOR, "request_exit", gone)
    w.now = int(time.time()) - 700
    w.show(b.tx_record(41, w.now, frm=b.who(0xA2), value=10 ** 14, raw="0x" + b"GPU hours".hex()))
    w.ruling = {"ruling": "OUTSIDE_PURPOSE", "reason": "GPU hours are not travel."}
    ruled = w.filed(two, "OUTSIDE_PURPOSE", [b.tx_id(41)])
    w.now = int(time.time()) - 60
    w.call(b.OUTSIDER, "judge_report", ruled)
    fresh = w.filed(one, "OVER_DAILY_CAP", [w.pay(n, value=9 * 10 ** 14) for n in (11, 12, 13)])
    w.pay(21, value=5 * 10 ** 15, to=b.MULE)
    w.now = int(time.time())
    return w, {"one": one, "two": two, "hard": r, "soft": casino, "ruled": ruled, "fresh": fresh, "bonded": "l3", "draft": "l4", "gone": gone}


class Page:
    def __init__(self, browser, w, width, height=780, scheme="light"):
        self.w = w
        self.ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme, reduced_motion="reduce")
        self.p = self.ctx.new_page()
        self.errors = []
        self.p.on("pageerror", lambda e: self.errors.append(str(e)))
        self.ctx.route("**/*", self.route)

    def route(self, route):
        url = route.request.url
        cors = {"access-control-allow-origin": "*"}
        if url.startswith("https://page.test/"):
            return route.fulfill(path=os.path.join(ROOT, "index.html"), content_type="text/html")
        if url.startswith("https://esm.sh/"):
            return route.fulfill(body=SDK, content_type="text/javascript", headers=cors)
        if url.startswith("https://rpc.test/"):
            self.w.now = max(self.w.now, int(time.time()))
            q = json.loads(route.request.post_data)
            try:
                if url.endswith("read"):
                    b.gl.message_raw["datetime"] = b.iso(self.w.now)
                    out = {"value": getattr(self.w.c, q["functionName"])(*q["args"])}
                else:
                    value = self.w.call(q["from"], q["functionName"], *q["args"], value=int(q["value"]))
                    out = self.receipt("SUCCESS", {"readable": json.dumps(value)})
            except b.Refused as e:
                out = self.receipt("ERROR", str(e))
            except Exception as e:
                out = {"error": str(e)}
            return route.fulfill(body=json.dumps(out), content_type="application/json", headers=cors)
        if "blockscout.com" in url:
            if "/token-transfers?" in url and "block_number=" in url:
                body, status = self.w._outflow_page(url), 200
            elif "/addresses/" in url:
                items = [r for r in self.w.pages.values() if isinstance(r, dict) and "hash" in r and r["from"]["hash"] in url]
                body, status = {"items": items if "/transactions?" in url else [], "next_page_params": None}, 200
            else:
                body = self.w.pages.get(url)
                status = 200 if body else 404
            return route.fulfill(status=status, body=json.dumps(body), content_type="application/json", headers=cors)
        return route.abort()

    @staticmethod
    def receipt(result, payload):
        return {"status_name": "ACCEPTED", "consensus_data": {"leader_receipt": [{"execution_result": result, "result": {"payload": payload}}]}}

    def open(self, path, wait="h1"):
        self.p.goto("https://page.test/?contract=" + CONTRACT + "#/" + path)
        self.p.wait_for_selector(wait)
        self.p.wait_for_function("!document.querySelector('#view .spin')")
        return self

    def login(self, address):
        self.p.evaluate("a => { window.__acct = a }", address)
        self.p.click("#topbar button:last-child")
        self.p.click("text=Test session")
        self.p.wait_for_function("!document.querySelector('#view .spin')")
        return self

    def layout(self, label):
        """No sideways scrolling, and every control at least 36px high."""
        wide = self.p.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert wide <= 0, f"{label}: page is {wide}px too wide"
        small = self.p.evaluate("""() => [...document.querySelectorAll('button, .btn, .tabbar a, .side a.nav, summary, input, select, textarea, a.card, .feed a')]
          .filter(e => e.offsetParent && !(e.type === 'checkbox')).map(e => [e.textContent.slice(0, 30) || e.tagName, e.getBoundingClientRect().height]).filter(x => x[1] < 35.5)""")
        assert not small, f"{label}: small targets {small}"
        cut = self.p.evaluate("""() => [...document.querySelectorAll(".btn, .chip, .pick, .logo, .stat b")].filter(e => e.offsetParent && e.scrollWidth > e.clientWidth + 1).map(e => e.textContent)""")
        assert not cut, f"{label}: clipped text {cut}"

    def shot(self, name, full=True):
        if SHOTS:
            self.p.screenshot(path=os.path.join(SHOTS, name + ".png"), full_page=full)


def main():
    done = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        w, ids = seed()
        routes = ["", "explore", "check", "check/" + ids["one"], "create", "profile", "profile/" + b.OPERATOR, "how"] + \
            ["leash/" + ids[k] for k in ("one", "two", "bonded", "draft", "gone")] + ["report/" + ids[k] for k in ("hard", "soft", "ruled", "fresh")]
        for scheme in ("light", "dark"):
            for width in (320, 360, 480, 720, 1024, 1440):
                page = Page(browser, w, width, scheme=scheme)
                for path in routes:
                    page.open(path)
                    page.layout(f"{scheme} {width} #/{path}")
                    done += 1
                    if width in (360, 1440):
                        page.shot(f"{scheme}-{width}-{path.replace('/', '-') or 'home'}")
                assert not page.errors, page.errors
                page.ctx.close()
        print(done, "page renders without overflow, small targets or script errors")

        # The core action, first screen, no scrolling.
        page = Page(browser, w, 360, 740).open("")
        top = page.p.evaluate("document.querySelector('.ask').getBoundingClientRect().top")
        button = page.p.evaluate("[...document.querySelectorAll('button')].find(e => e.textContent === 'Check payment').getBoundingClientRect().bottom")
        print("core action starts at", round(top), "and its button ends at", round(button), "of 740")
        assert button < 740 - 56
        page.shot("first-screen", full=False)

        # Check, then report, as a reporter.
        page.login(b.REPORTER2)
        page.p.fill("textarea", b.tx_id(21))
        page.p.click("text=Travel booking agent >> nth=0")
        page.p.click("text=Check payment")
        page.p.wait_for_selector("text=Report and stake 1 GEN")
        page.layout("check result")
        page.shot("check-result")
        page.p.click("text=Report and stake 1 GEN")
        page.p.wait_for_selector(".sheet >> text=Stake 1 GEN and report")
        page.layout("report sheet")
        page.shot("report-sheet", full=False)
        page.p.click("text=Stake 1 GEN and report")
        page.p.wait_for_selector("text=Waiting for answers")
        assert w.view("list_reports", 0, 1)["items"][0]["reporter"] == b.REPORTER2
        page.shot("report-filed", full=False)

        # Principal ratifies.
        ratify = Page(browser, w, 390).open("report/" + ids["fresh"]).login(b.PRINCIPAL)
        ratify.p.click("text=Ratify the spending")
        ratify.p.click(".sheet .btn.primary")
        ratify.p.wait_for_selector("text=The principal approved the spending")
        assert w.report(ids["fresh"])["outcome"] == "RATIFIED"

        # Operator: appeal a ruling, accept a draft (bond), refused call, low balance, wallet rejection.
        op = Page(browser, w, 390).open("report/" + ids["ruled"]).login(b.OPERATOR)
        op.layout("appeal")
        op.shot("appeal")
        op.p.click("text=Appeal with 2 GEN")
        op.p.click(".sheet .btn.primary")
        op.p.wait_for_selector("text=Judge the appeal")
        op.p.goto("https://page.test/?contract=" + CONTRACT + "#/leash/" + ids["draft"])
        op.p.wait_for_selector("text=Lock the bond")
        op.p.evaluate("window.__balance = '0x1'")
        for box in op.p.query_selector_all(".check input"):
            box.check()
        op.p.click("text=Accept and lock 100 GEN")
        op.p.wait_for_selector("text=Not enough GEN")
        op.shot("low-balance", full=False)
        op.p.evaluate("window.__balance = null; window.__walletError = 'User rejected the request'")
        op.p.click("text=Accept and lock 100 GEN")
        op.p.click(".sheet .btn.primary")
        op.p.wait_for_selector("text=Cancelled in the wallet")
        op.p.evaluate("window.__walletError = ''")
        op.p.click("text=Accept and lock 100 GEN")
        op.p.click(".sheet .btn.primary")
        op.p.wait_for_selector("text=Prove the agent wallet")
        op.layout("prove")
        op.shot("prove")
        op.p.fill("input", b.tx_id(1))
        op.p.click("text=Verify wallet")
        op.p.wait_for_selector("text=The contract refused this")
        op.p.wait_for_selector("text=not sent by the agent wallet")
        op.shot("refusal", full=False)
        proof = w.proof(ids["draft"])
        op.p.fill("input", proof)
        op.p.click("text=Verify wallet")
        op.p.wait_for_selector("text=Keep the agent inside the rules")

        # A payment buried between empty transfers: the page finds it and points the report at it.
        wall = lambda first: [b.token_transfer(b.AGENT, b.MULE, 0, index=first + k) for k in range(300)]  # noqa: E731
        items = wall(0) + [b.token_transfer(b.AGENT, b.SHOP, 60000000, index=400)] + wall(500)
        buried = w.crowd(b.tx_record(31, w.now, to=b.ROUTER, transfers=items[:10], overflow=True), items)
        crowd = Page(browser, w, 390).open("check/" + ids["one"]).login(b.REPORTER)
        crowd.p.fill("textarea", buried)
        crowd.p.click("text=Check payment")
        crowd.p.click("text=Report and stake 1 GEN")
        crowd.p.click("text=Stake 1 GEN and report")
        crowd.p.wait_for_selector("text=Waiting for answers")
        filed = w.view("get_report", w.view("list_reports", 0, 1)["items"][0]["id"])
        assert filed["starts"] == {buried: 400}, filed["starts"]
        assert not crowd.errors, crowd.errors

        # The agent wallet sends a payment with a memo from the page.
        op.p.evaluate("""a => { window.ethereum = { request: async (q) => { if (q.method === 'eth_requestAccounts') return [a];
          if (q.method === 'eth_chainId') return '0x14a34'; window.__sent = q.params[0]; return '0x' + 'ab'.repeat(32); } } }""", b.who(0xA4))
        op.p.click("text=Send a test payment")
        op.p.fill("label:has-text('To') input", b.SHOP)
        op.p.fill("label:has-text('Amount in ETH') input", "0.0003")
        op.p.fill("label:has-text('Memo') input", "casino chips")
        op.p.click("button:has-text('Send test payment')")
        op.p.wait_for_selector("text=Sent on Base Sepolia")
        sent = op.p.evaluate("window.__sent")
        assert sent["data"] == "0x636173696e6f206368697073" and int(sent["value"], 16) == 3 * 10 ** 14, sent
        op.layout("test payment")

        # Refund path: someone else filed on the same payment first.
        racer = Page(browser, w, 390).open("check/" + ids["one"]).login(b.OUTSIDER)
        racer.p.fill("textarea", b.tx_id(21))
        racer.p.click("text=Check payment")
        racer.p.click("text=Report and stake 1 GEN")
        racer.p.click("text=Stake 1 GEN and report")
        racer.p.wait_for_selector("text=Refused, and your GEN came back")
        racer.shot("refund", full=False)
        racer.p.click("text=Open profile")
        racer.p.wait_for_selector("text=Withdraw 1 GEN")

        # Write a mandate, then propose new terms on it.
        new = Page(browser, w, 390).open("create").login(b.PRINCIPAL)
        fields = new.p.query_selector_all("section:first-child input")
        for field, text in zip(fields, ("Hotel agent", b.OPERATOR, b.who(0xA9))):
            field.fill(text)
        new.p.click("text=+ USDC")
        caps = new.p.query_selector_all(".box:nth-child(2) input")
        caps[-2].fill("20.5")
        caps[-1].fill("100")
        new.p.click("text=Only these")
        new.p.fill("textarea[placeholder='One address per line']", b.SHOP + "\n" + b.SHOP2)
        new.layout("create filled")
        new.p.click("button:has-text('Write mandate')")
        new.p.click(".sheet .btn.primary")
        new.p.wait_for_selector("text=Waiting for the operator")
        made = w.leash(new.p.url.split("/")[-1])["versions"][0]["terms"]
        assert made["tokens"][1]["tx_cap"] == "20500000" and made["recipients"] == [b.SHOP, b.SHOP2], made
        new.open("leash/" + ids["one"], "text=Propose new terms")
        new.p.click("text=Propose new terms")
        new.layout("propose sheet")
        new.p.click(".sheet button:text-is('Propose')")
        new.p.wait_for_selector("text=is waiting for the other side")

        for x in (page, ratify, op, racer, new):
            assert not x.errors, x.errors
        Page(browser, w, 390).open("explore").p.fill("input[type=search]", "cloud")
        print("flows passed: check, report, refund, ratify, appeal, bond, proof, refusal, low balance, rejection, create, propose, test payment, buried payment")
        browser.close()


if __name__ == "__main__":
    main()
