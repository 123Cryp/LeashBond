# Architecture

## Records

A **leash** is a mandate plus a bond. A **report** claims that listed transactions broke it. Both are JSON strings in storage maps. Lists are numbered entries, so adding to one never rewrites it, and every list view is paged (50 at most).

## State machine

```
Leash
  DRAFT --accept_and_bond--> BONDED --prove_wallet--> ACTIVE --request_exit--> EXITING
    |                          |                        |                        |
 cancel_draft             cancel_unbound           finalize_exit (period over + unbonding, no open report)
    +--------------------------+------------> CLOSED <--+------------------------+

Report
  FILED --judge_report--> CLOSED                              hard breach, compliant, unproven
    |        |
    |        +--> RULED --finalize_report--> CLOSED           purpose ruling, nobody appealed
    |               +--appeal--> APPEALED --judge_appeal--> CLOSED
    +--ratify--> CLOSED
  FILED, APPEALED --expire_report--> CLOSED                   nobody could judge in time
```

Everything after a deadline is permissionless: `judge_report`, `finalize_report`, `judge_appeal`, `expire_report`, `finalize_exit`, and `cancel_unbound` once the proof window is over.

## Time windows

| Window | Production | Testnet build |
|---|---|---|
| Prove the wallet | 7 days | 2 h |
| New version starts after acceptance | 1 h | 1 min |
| Proposal stays open | 7 days | 1 h |
| Report after a payment | 7 days | 45 min |
| Answer or ratify | 2 days | 3 min |
| Judge a report or an appeal | 3 days | 10 min |
| Appeal | 2 days | 5 min |
| Exit notice, still covered | 2 days | 2 min |
| One retry after a timeout | 2 days | 10 min |
| Unbonding after coverage ends | 18 days | 75 min |

Unbonding is longer than report + answer + judge + appeal + judge, and a test enforces it.

## Wallet binding

`accept_and_bond` issues a 32-byte nonce. The operator proves control by sending any transaction from the agent wallet whose input data contains it. Validators read that transaction and must agree on sender, success, nonce and whether the wallet has contract code. Only then does the mandate start. Naming a wallet does nothing by itself, so nobody can squat one, and a wallet can be on one live leash at a time.

## The rules

`evaluate` is a pure function. Reports and the page's check tool (`check_transactions`) call the same code.

| Rule | Broken when |
|---|---|
| `OVER_TX_CAP` | one transaction moves more of a token than its cap, summed over all recipients |
| `OVER_DAILY_CAP` | the listed payments of one UTC day under one version add up to more than the cap |
| `FORBIDDEN_TOKEN` | the agent sends the native coin or calls `transfer` / `transferFrom` on a token that is not listed |
| `FORBIDDEN_RECIPIENT` | money goes to an address not on the list. Paying through a listed contract counts as paying it |
| `OUTSIDE_PURPOSE` | validators rule the payment outside the purpose clause |

What counts as spending:

- native coin, when the agent wallet sent the transaction;
- a listed token, whenever it leaves the wallet. Its contract only moves funds on the owner's transaction, allowance or signature. `count_delegated: false` limits this to the wallet's own transactions;
- an unlisted token, only on a direct call. Other movement is marked unproven and ends `INCONCLUSIVE`.

### Crowded transactions

A Blockscout transaction object lists only ten token transfers. When it says there are more, validators do not page through everything, because anyone can emit junk events. They ask the explorer for transfers **from the agent wallet**, **of one listed token**, newest first from that block, and keep the ones of this transaction (two pages of 50 per token). An unlisted token is asked for only if the agent called its transfer function directly.

Junk of other tokens never shows up, so it can neither hide a payment nor slash anybody. Only empty transfers of a listed token can still crowd the list. A report may then point at the transfer that matters by writing `HASH#LOGINDEX`; the page does this by itself. A partial read can prove a breach. It never proves innocence, and without a breach it ends `INCONCLUSIVE`.

Failed transactions, zero amounts, transfers to self and NFTs are ignored. Amounts are integers in base units everywhere.

When several rules are broken the most expensive one is charged, once. A daily breach uses up only the smallest set of payments that proves it, and payments that already break a rule on their own are left for their own report. A transaction can be slashed or ratified once, under any rule.

## Consensus

All network and model access runs in `gl.vm.run_nondet_unsafe` with module-level code. Each validator fetches the explorer record itself, derives the facts, runs the rules, and for a purpose question asks its own model. It accepts the leader only if facts, verdict and ruling are identical. There is no tolerance anywhere. The written reason is free text and only length-checked.

`gl.nondet.web.get` returns `.status` on the pinned runner; the current documentation shows `.status_code`. The contract reads whichever exists.

A daily report may list 40 transactions and is read in batches of 10 per call.

## Money

Every payout goes to a credit ledger and is collected with `withdraw`. Payable calls never revert on purpose: a refused call credits the value back and returns the reason, because value attached to a reverted call can get stuck.

| Event | Principal | Operator | Reporter | Appellant |
|---|---|---|---|---|
| Hard breach | slash minus reward | loses the slash | stake + reward | |
| Purpose breach | slash minus reward | loses the smaller slash | stake + reward | |
| Compliant | | gets the stake | loses the stake | |
| Ratified, no verdict, timeout | | | stake back | appeal bond back |
| Appeal moves the ruling their way | by the new ruling | by the new ruling | by the new ruling | appeal bond back |
| Appeal fails | gets the bond if the operator appealed | gets the bond if the other side appealed | | loses the appeal bond |

Slash = opening bond x table / 10000, limited to what is left. Reward = slash x reporter share (10% at most), limited to 5 GEN. The rest always goes to the principal.

At every moment: `balance = locked + credits owed + treasury`, with `treasury` always 0. `get_accounting` shows it.

## Why these choices

- **Exit notice.** If coverage ended the moment the operator asked to leave, the agent could empty the wallet one second later. Coverage goes on for the notice period.
- **One retry after a timeout.** If an explorer outage ate the report window, the transaction can be filed once more and the bond waits. Only once, so fake hashes cannot hold a bond.
- **No provisional effects.** A purpose ruling that can still be appealed reserves nothing, blocks no other report and is not counted in anybody's history.
