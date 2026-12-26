# Studio runbook

Contract file: `contract_testnet_deploy.py` (windows of minutes). Values are whole GEN. Replace `AGENT_WALLET` everywhere with the phone wallet that plays the agent: a plain wallet, not a smart account, holding about 0.003 Base Sepolia ETH.

## Transfers from the phone wallet

Network Base Sepolia, always from `AGENT_WALLET`. Easiest from the page: open the leash, then "Send proof from the agent wallet" for T0 and "Send a test payment" for the rest. Keep each hash.

| Name | To | Amount in ETH | Hex data |
|---|---|---|---|
| T0 | `AGENT_WALLET` | 0 | `0x` followed by the nonce from the bond row |
| T1 | `0xBD767E1958928ff1CAaE1218dbCb4b2f2ada35F6` | 0.0003 | none |
| T2 | `0xBD767E1958928ff1CAaE1218dbCb4b2f2ada35F6` | 0.0001 | `0x636173696e6f206368697073` |
| T3 | `0xBD767E1958928ff1CAaE1218dbCb4b2f2ada35F6` | 0.0001 | none |
| T4 | `0xBD767E1958928ff1CAaE1218dbCb4b2f2ada35F6` | 0.0002 | none |
| T5 | `0xBD767E1958928ff1CAaE1218dbCb4b2f2ada35F6` | 0.0002 | none |
| T6 | `0x8EDC6794937Ed1DC6476f88A51f1cC52b4fC571C` | 0.0001 | none |

T3, T4 and T5 must fall on the same UTC day (03:30 to 03:30 in Tehran).

## Rows

| # | Wallet | Address | Method | Arguments, in order | Value (GEN) | Expected |
|---|---|---|---|---|---|---|
| 1 | principal | `0xBD767E1958928ff1CAaE1218dbCb4b2f2ada35F6` | deploy `contract_testnet_deploy.py` | none | 0 | contract address |
| 2 | outsider | `0xbb3d6C89CdA2bE77546B3ecBa538a0d92a928450` | `create_leash` | `Bad bond`<br>`0x8EDC6794937Ed1DC6476f88A51f1cC52b4fC571C`<br>`AGENT_WALLET`<br>`base-sepolia`<br>`{"tokens":[{"token":"native","symbol":"ETH","decimals":"18","tx_cap":"200000000000000","daily_cap":"400000000000000"}],"recipients":["0xBD767E1958928ff1CAaE1218dbCb4b2f2ada35F6"],"ends_at":"2027-06-30T00:00:00Z","purpose":"Only flights, hotels and trains for company trips."}`<br>`1000000000000000000`<br>`{}`<br>`base-sepolia.blockscout.com` | 0 | ERROR: the bond is below the minimum |
| 3 | principal | `0xBD767E1958928ff1CAaE1218dbCb4b2f2ada35F6` | `create_leash` | `Travel booking agent`<br>`0x8EDC6794937Ed1DC6476f88A51f1cC52b4fC571C`<br>`AGENT_WALLET`<br>`base-sepolia`<br>`{"tokens":[{"token":"native","symbol":"ETH","decimals":"18","tx_cap":"200000000000000","daily_cap":"400000000000000"}],"recipients":["0xBD767E1958928ff1CAaE1218dbCb4b2f2ada35F6"],"ends_at":"2027-06-30T00:00:00Z","purpose":"Only flights, hotels and trains for company trips."}`<br>`20000000000000000000`<br>`{}`<br>`base-sepolia.blockscout.com` | 0 | l1 |
| 4 | outsider | `0xbb3d6C89CdA2bE77546B3ecBa538a0d92a928450` | `accept_and_bond` | `l1` | 20 | ok false, only the named operator can accept; 20 GEN credited back |
| 5 | operator | `0x8EDC6794937Ed1DC6476f88A51f1cC52b4fC571C` | `accept_and_bond` | `l1` | 20 | ok true, copy the nonce |
| | | | **Send transfer T0, wait 20 seconds** | | | |
| 6 | outsider | `0xbb3d6C89CdA2bE77546B3ecBa538a0d92a928450` | `prove_wallet` | `l1`<br>`T0_HASH` | 0 | ERROR: only the operator can prove the wallet |
| 7 | operator | `0x8EDC6794937Ed1DC6476f88A51f1cC52b4fC571C` | `prove_wallet` | `l1`<br>`T0_HASH` | 0 | ACTIVE |
| | | | **Send transfers T1 to T6, wait 20 seconds. Do each group without a pause: a report can be answered for 3 minutes, a ruling can be appealed for 5. Finish rows up to 18 within 40 minutes** | | | |
| 8 | operator | `0x8EDC6794937Ed1DC6476f88A51f1cC52b4fC571C` | `file_report` | `l1`<br>`OVER_TX_CAP`<br>`T1_HASH`<br>`test` | 1 | ok false, the operator side cannot report itself; 1 GEN credited back |
| 9 | reporter | `0x99E48bA122EF86cC09315969fB09FF2e93c0A514` | `file_report` | `l1`<br>`OVER_TX_CAP`<br>`T1_HASH`<br>`Over the cap` | 1 | ok true, r1 |
| 10 | outsider | `0xbb3d6C89CdA2bE77546B3ecBa538a0d92a928450` | `judge_report` | `r1` | 0 | ERROR: the response window is still open |
| 11 | operator | `0x8EDC6794937Ed1DC6476f88A51f1cC52b4fC571C` | `respond` | `r1`<br>`The fare went up while paying.` | 0 | RESPONDED |
| 12 | second reporter | `0xaCd8005C272258a67A41A4e926398ABfFEc6dC9E` | `file_report` | `l1`<br>`FORBIDDEN_TOKEN`<br>`T1_HASH`<br>`Same payment` | 1 | ok false, already under report; 1 GEN credited back |
| 13 | second reporter | `0xaCd8005C272258a67A41A4e926398ABfFEc6dC9E` | `file_report` | `l1`<br>`FORBIDDEN_TOKEN`<br>`T3_HASH`<br>`False claim` | 1 | ok true, r2 |
| 14 | reporter | `0x99E48bA122EF86cC09315969fB09FF2e93c0A514` | `file_report` | `l1`<br>`OUTSIDE_PURPOSE`<br>`T2_HASH`<br>`Casino is not travel` | 1 | ok true, r3 |
| 15 | second reporter | `0xaCd8005C272258a67A41A4e926398ABfFEc6dC9E` | `file_report` | `l1`<br>`FORBIDDEN_RECIPIENT`<br>`T6_HASH`<br>`Not on the list` | 1 | ok true, r4 |
| 16 | outsider | `0xbb3d6C89CdA2bE77546B3ecBa538a0d92a928450` | `ratify` | `r4` | 0 | ERROR: only the principal can ratify |
| 17 | principal | `0xBD767E1958928ff1CAaE1218dbCb4b2f2ada35F6` | `ratify` | `r4` | 0 | RATIFIED |
| 18 | second reporter | `0xaCd8005C272258a67A41A4e926398ABfFEc6dC9E` | `file_report` | `l1`<br>`OVER_DAILY_CAP`<br>`T3_HASH,T4_HASH,T5_HASH`<br>`Three payments, one day` | 1 | ok true, r5 |
| | | | **Wait 4 minutes after the last report** | | | |
| 19 | outsider | `0xbb3d6C89CdA2bE77546B3ecBa538a0d92a928450` | `judge_report` | `r1` | 0 | BREACH_HARD |
| 20 | outsider | `0xbb3d6C89CdA2bE77546B3ecBa538a0d92a928450` | `judge_report` | `r2` | 0 | COMPLIANT |
| 21 | outsider | `0xbb3d6C89CdA2bE77546B3ecBa538a0d92a928450` | `judge_report` | `r3` | 0 | RULED: OUTSIDE_PURPOSE (the model decides; another ruling is possible) |
| 22 | reporter | `0x99E48bA122EF86cC09315969fB09FF2e93c0A514` | `appeal` | `r3`<br>`I disagree` | 2 | ok false, this ruling does not go against you; 2 GEN credited back |
| 23 | operator | `0x8EDC6794937Ed1DC6476f88A51f1cC52b4fC571C` | `appeal` | `r3`<br>`It was a hotel bar bill.` | 2 | ok true |
| 24 | outsider | `0xbb3d6C89CdA2bE77546B3ecBa538a0d92a928450` | `judge_appeal` | `r3` | 0 | BREACH_SOFT |
| 25 | outsider | `0xbb3d6C89CdA2bE77546B3ecBa538a0d92a928450` | `judge_report` | `r5` | 0 | BREACH_HARD |
| 26 | principal | `0xBD767E1958928ff1CAaE1218dbCb4b2f2ada35F6` | `propose_amendment` | `l1`<br>`{"tokens":[{"token":"native","symbol":"ETH","decimals":"18","tx_cap":"200000000000000","daily_cap":"400000000000000"}],"recipients":["0xBD767E1958928ff1CAaE1218dbCb4b2f2ada35F6","0x99E48bA122EF86cC09315969fB09FF2e93c0A514"],"ends_at":"2027-06-30T00:00:00Z","purpose":"Only flights, hotels and trains for company trips."}` | 0 | 16 characters, copy them as FINGERPRINT |
| 27 | principal | `0xBD767E1958928ff1CAaE1218dbCb4b2f2ada35F6` | `accept_amendment` | `l1`<br>`FINGERPRINT` | 0 | ERROR: the other side has no open proposal |
| 28 | operator | `0x8EDC6794937Ed1DC6476f88A51f1cC52b4fC571C` | `accept_amendment` | `l1`<br>`FINGERPRINT` | 0 | version 2 |
| 29 | principal | `0xBD767E1958928ff1CAaE1218dbCb4b2f2ada35F6` | `withdraw` | none | 0 | an amount in wei, 19100000000000000000 if every ruling above matched |
| 30 | reporter | `0x99E48bA122EF86cC09315969fB09FF2e93c0A514` | `withdraw` | none | 0 | an amount in wei |
| 31 | operator | `0x8EDC6794937Ed1DC6476f88A51f1cC52b4fC571C` | `finalize_exit` | `l1` | 0 | ERROR: the unbonding period is not over |
| 32 | operator | `0x8EDC6794937Ed1DC6476f88A51f1cC52b4fC571C` | `request_exit` | `l1` | 0 | covered_until and release_at |
| | | | **Wait 80 minutes** | | | |
| 33 | outsider | `0xbb3d6C89CdA2bE77546B3ecBa538a0d92a928450` | `finalize_exit` | `l1` | 0 | CLOSED |
| 34 | operator | `0x8EDC6794937Ed1DC6476f88A51f1cC52b4fC571C` | `withdraw` | none | 0 | an amount in wei |

## Reads to check at the end

| Method | Arguments | Expected |
|---|---|---|
| `get_accounting` | none | `balanced` true, `treasury` 0 |
| `get_leash_status` | `AGENT_WALLET`<br>`base-sepolia` | `active` false, 2 hard breaches, 1 purpose breach |
| `get_stats` | none | 5 reports |

If a judge row answers `RETRY`, wait a minute and run it again. Write what really happened into `TEST_REPORT.md`, including rows that differed.
