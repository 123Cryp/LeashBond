# Test report

## Offline, 25 December 2026

Run with Python 3.13 against a stub of the GenLayer SDK, a fake explorer and a fake model. None of this ran on a GenLayer node.

| Check | Result |
|---|---|
| Unit and scenario tests on `contract.py` | 300 passed |
| The same on `contract_deploy.py` | 300 passed |
| The same on `contract_testnet_deploy.py` | 300 passed |
| Random play, inside the suite | 2000 games of 40 actions, books checked after every action, contract empty at the end of every game |
| Mutation check | 38 of 38 deliberate faults caught |
| Page in Chromium, wired to the real contract code | 204 renders at 320, 360, 480, 720, 1024 and 1440 px, light and dark: no sideways scroll, no control under 36 px, no script error |
| Page flows | check, report, refund, ratify, appeal, bond, wallet proof, refusal, low balance, wallet rejection, create, propose, test payment |
| Studio runbook | Every row rehearsed offline on `contract_testnet_deploy.py`, all results as listed there |

## Explorer data

| Item | State |
|---|---|
| Base Sepolia transaction object, token transfer object, token-transfers page | Compared with live answers on 25 December 2026 |
| Unknown transaction gives a client error | Seen live |
| `token_transfers_overflow: true` and a second page | Field names from the published schema only. No live example was found |
| Ethereum Sepolia and Base hosts | Answer in a browser, but refused a plain fetch. Validators may not be able to read them. A leash there cannot start unless its wallet proof is readable |

## Live on GenLayer Studio

Not run yet. This section is filled in only from real runs of `STUDIO_RUNBOOK.md`.
