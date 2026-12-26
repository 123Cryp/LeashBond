# Security

Unaudited. Written for GenLayer Studio, a test network.

## What you trust

- **The block explorer.** Facts come from one Blockscout host per chain, from a list fixed in the contract and pinned in each leash. If that host lies, the contract believes it. If it is down, nothing is decided and nobody is charged.
- **GenLayer validators**, for consensus and for purpose rulings.
- **Every listed token's contract.** Both sides accept the list. A dishonest token contract could emit transfers that never happened. Operators should read the list before bonding.

## Known limits

1. **It cannot prevent a payment**, only make it cost the operator. The bond may be smaller than the loss.
2. **Key ownership is proven, exclusivity is not.** The nonce shows that the operator can use the agent wallet, not that nobody else can. If the principal kept a copy of the key, the principal could cause a breach. Operators should bind only a wallet whose key they created, with no old approvals. The page asks for this before the bond is locked.
3. **Plain wallets only.** Wallets with contract code are refused at binding. A wallet that delegates its code later (EIP-7702) can lose native coin in ways the contract cannot attribute.
4. **Many tiny payments.** A daily report holds 40 transactions. Overspending spread so thin that no 40 payments of a day exceed the cap stays unprovable.
5. **Indirect movement of unlisted tokens** ends without a verdict, because events of an unknown token can be forged.
6. **Overspending split inside a deliberately crowded transaction.** Pointing at a log index proves any single payment that breaks a rule. If each payment is within the caps and only their sum breaks one, and hundreds of empty transfers of a listed token stand between them, the report ends without a verdict.
7. **Gross amounts.** Change returned by a swap is not subtracted.
8. **Version changes in the middle of a day** give each version its own daily total.
9. **Purpose rulings are judgement.** Validators see the recipient, its explorer labels, amounts and a text memo. Labels can be chosen by whoever deployed a contract. Most anonymous payments will be ruled unclear, which costs nothing.
10. **An accomplice can claim the reporter reward.** Self-reporting returns at most 10% of the slash and never more than 5 GEN to the operator's side. The rest reaches the principal.
11. **One appeal per ruling, shared by the principal and the reporter.** Whoever appeals first uses it. The judgement does not depend on who asked.
12. **Someone has to press the button.** If nobody judges a report in time, it closes without a verdict and can be filed once more.
13. **Principal's grace.** The principal alone can ratify a breach. The reporter then gets the stake back but no reward.

## Attacks tested

| Attack | Defence |
|---|---|
| Report a bad payment under a harmless rule to use it up | Every hard rule is checked on every report |
| File a cheap purpose report to shield a hard breach | Hard rules are checked first and win |
| Accomplice lists many breaches in one daily report | Only the smallest proof is used up |
| Bury a payment under hundreds of transfers | Validators read only what left the agent wallet, per listed token, and a report can point at the transfer |
| Emit junk events during an honest payment to get the operator slashed | A long list is never a breach by itself |
| Same transaction under two rules | One slash per transaction |
| Several reports race for one bond | Slash is limited to what is left; a correct late reporter gets the stake back |
| Leave and drain the wallet at once | Notice period stays covered |
| Forged `Transfer` events | Ignored or unproven for unlisted tokens |
| Squatting a wallet or copying a proof | Nonce per leash, one live leash per wallet |
| Swap a proposal before it is accepted | Acceptance quotes the proposal's fingerprint |
| Look-alike hosts, userinfo, ports | Exact host match on parsed URLs |
| Prompt injection in memo, name, note, answer, purpose | One JSON line of data with instructions around it, and a closed set of rulings. A model can still be fooled; that is why the penalty is small and there is an appeal |
| Fake hashes to hold the bond | Two attempts per transaction at most |
| Washing the record with a new leash | History follows the wallet |

Report problems through GitHub issues.
