# LeashBond

**Your agent can spend. Its operator pays if it spends outside the rules.**

LeashBond is a bonded spending leash for AI agents, built as a GenLayer Intelligent Contract with a single-file web page.

A principal lets an AI agent spend from a wallet. The operator who runs the agent locks a GEN bond behind a written mandate: tokens, caps, recipients, a period and an optional purpose in plain words. If the wallet breaks the mandate on its own chain, anyone can report the transaction and the bond pays the principal.

It never judges work or delivery, only spending. It cannot stop a payment; it makes a broken promise expensive.

## Why GenLayer

| Question | Who decides |
|---|---|
| Was the cap broken? Was the token or recipient allowed? | Code, from the explorer record every validator fetches for itself |
| Was this payment "only for travel bookings"? | LLM validators, who must agree on the exact ruling. Unclear never slashes |

## Try it

Open `index.html`. Set the contract in the wallet menu or with `?contract=0x...`. **Check a payment** shows which rules a transaction keeps or breaks before anybody stakes anything; it runs the contract's own rule code.

Live contract: not deployed yet. Nothing in this repository has run on a GenLayer node so far; see [docs/TEST_REPORT.md](docs/TEST_REPORT.md).

## What makes it different

- **Judged by the version in force.** Mandates can be amended by both sides. A payment is always judged by the version in force at its block time, never by a later one.
- **Every hard rule is checked on every report.** A report under a harmless heading can neither hide a breach nor use it up.
- **Forged token events prove nothing.** Any contract can emit a `Transfer` naming someone else's wallet, so an unlisted token only counts when the agent itself sent it.
- **Signed payments do not escape.** x402-style payments and pulled allowances are sent by someone else. They count when a listed token leaves the wallet.
- **Composable.** Other contracts and agents can ask before they deal with a wallet:

```python
status = json.loads(gl.get_contract_at(Address(LEASHBOND)).view().get_leash_status(agent_wallet, "base-sepolia"))
if not status["active"] or int(status["bond_left"]) < needed:
    raise gl.vm.UserError("this agent is not backed")
```

`status` also carries the breach history of the wallet, which survives closing a leash and opening another.

## Who gets what

| Outcome | Bond | Reporter's stake (1 GEN) |
|---|---|---|
| `BREACH_HARD` | Slashed by the fixed table. The principal gets at least 90%, the reporter at most 10% and never more than 5 GEN | Back |
| `BREACH_SOFT` | The same split, smaller penalty | Back |
| `COMPLIANT` | Untouched | To the operator |
| `RATIFIED` | Untouched, the principal approved | Back |
| `INCONCLUSIVE` | Untouched | Back |

No owner, no admin, no fee, no treasury, no upgrade.

## Files

| Path | What |
|---|---|
| `contract.py` | The readable source |
| `contract_deploy.py`, `contract_testnet_deploy.py` | Generated for GenLayer Studio: production windows, and windows of minutes |
| `tools/make_deploy.py` | Generator, with `--check` for CI |
| `index.html` | The page, no build step |
| `tests/` | Offline suite, mutation check and browser check |
| `ARCHITECTURE.md`, `SECURITY.md` | How it works, and what it cannot do |
| `docs/STUDIO_RUNBOOK.md`, `docs/TEST_REPORT.md` | Live test steps, and what has actually been tested |

## Tests

```
python3 -m unittest discover -s tests
python3 tests/mutation_check.py
python3 tools/make_deploy.py --check
```

Standard library only. `tests/frontend/page_check.py` also needs Playwright.

MIT license.
