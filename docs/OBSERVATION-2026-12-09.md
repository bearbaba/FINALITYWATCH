# FINALITYWATCH observation — Clarke base chain

- RPC: `https://rpc.testnet-chain.genlayer.com/` (public, read-only)
- Chain ID: 4221
- Observed at (unix): 1796779677
- Latest block: 916299 · Finalized: 916065 · Safe: 916065
- Finality lag: 234 blocks (~1873s)

## Checks

| Check | Result | Detail |
|---|---|---|
| chain_id | PASS | chainId 4221 (expected 4221) |
| finality_lag | WARN | latest 916299 - finalized 916065 = 234 blocks (~1873s) |
| block_stalls | WARN | 25 intervals > 15s in 300 blocks |
| p95_interval | WARN | p95 block interval 25.1s (threshold 20.0s) |
| chain_advancing | PASS | sampled window spans 2139s across 300 blocks |

## Block production

- Sampled blocks: 300 (916000–916299), span 2139s
- Block interval min/median/mean/p95/max: 0s / 1s / 7.154s / 25.1s / 180s
- Stall events (> 15s): 25
- Transactions in window: 618 · empty blocks: 0 · distinct miners: 1
- Mean gas-used ratio: 0.0

## Stall events

| Block | Gap (s) | Previous block |
|---|---|---|
| 916038 | 34 | 916037 |
| 916040 | 54 | 916039 |
| 916042 | 22 | 916041 |
| 916059 | 20 | 916058 |
| 916066 | 37 | 916065 |
| 916067 | 16 | 916066 |
| 916071 | 180 | 916070 |
| 916078 | 153 | 916077 |
| 916113 | 23 | 916112 |
| 916167 | 90 | 916166 |
| 916175 | 16 | 916174 |
| 916201 | 16 | 916200 |
| 916210 | 35 | 916209 |
| 916214 | 136 | 916213 |
| 916216 | 50 | 916215 |
| 916218 | 16 | 916217 |
| 916232 | 63 | 916231 |
| 916234 | 166 | 916233 |
| 916236 | 21 | 916235 |
| 916253 | 20 | 916252 |
| 916265 | 29 | 916264 |
| 916279 | 25 | 916278 |
| 916280 | 38 | 916279 |
| 916282 | 26 | 916281 |
| 916286 | 41 | 916285 |

## Live polls

- Polls: 9 · finality lag min/max: 236/236 blocks

Every number above derives from public block headers in the accompanying JSON dataset; re-check any block with `eth_getBlockByNumber`. Read-only observation: no keys, no transactions, no validator-runtime attestation.
