# FINALITYWATCH — evidence map

Every claim below re-checks from public data. Observation run:
2026-12-09 (Asia/Ho_Chi_Minh), Clarke public RPC
`https://rpc.testnet-chain.genlayer.com/`, chainId 4221.

## Claim 1 — Finality lag is large and measurable on Clarke today

- Latest block 916299, finalized 916065 → **lag 234 blocks (~1873s)**.
- Re-check: `eth_blockNumber` and `eth_getBlockByNumber("finalized")`;
  timestamps of blocks 916065 and 916299 in
  `data/observation-2026-12-09.json`.
- Live polls over 90s recorded the head frozen at block 916301 with
  finalized stuck at 916065 (lag 236 throughout; see `live_polls` in the
  dataset). A re-check minutes later found head 916305, finalized still
  916065 — lag had grown to 240: finality was not advancing while the
  head crept forward.

## Claim 2 — Block production is bursty, with real stall events

- 300 consecutive headers 916000–916299, span 2139s.
- Interval min/median/mean/p95/max: **0s / 1s / 7.154s / 25.1s / 180s**.
- **25 stall events** above the 15s operator threshold; worst gap 180s.
  Each stall lists its block number in
  [OBSERVATION-2026-12-09.md](OBSERVATION-2026-12-09.md) for re-checking.
- Median 1s with p95 25.1s shows burst-then-stall production rather than
  steady cadence — exactly the pattern a validator operator needs flagged
  before blaming their own node.

## Claim 3 — Throughput shape of the window

- 618 transactions across 300 blocks, 0 empty blocks.
- 1 distinct miner: `0xa4b000000000000000000073657175656e636572`
  (sequencer), consistent with a single-sequencer base chain.

## Claim 4 — The tool is tested and reproducible

- 28 deterministic unit tests (fake transport): observation windowing,
  finality-lag math, stall detection incl. threshold boundary, percentile
  stats, verdict/exit-code rules, JSON round-trip, report rendering.
- CI runs the suite on Ubuntu + Windows × Python 3.11/3.12.
- The committed dataset regenerates the report byte-for-byte via
  `python finalitywatch.py report --in data/observation-2026-12-09.json`.

## Honest scope

Public-RPC header observation only. Finality here is the base chain's
`finalized` tag as served by the public endpoint; FINALITYWATCH does not
measure GenLayer consensus finality of Intelligent Contract transactions,
does not attest any individual validator's runtime or sync, and makes no
reward/eligibility claim. Thresholds are operator defaults, not official
GenLayer SLOs.
