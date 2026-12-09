# FINALITYWATCH

Read-only finality and block-production observability for GenLayer Clarke
testnet validators.

Clarke validators currently have no open, reproducible way to answer three
operational questions: *How far behind is finality right now? Is block
production stalling? Can I prove what the chain did in a given window?*
FINALITYWATCH samples public RPC block headers and turns them into a
verifiable dataset plus a pass/warn/fail report — no keys, no transactions,
no node access required.

## What it measures

- **Finality lag** — `latest − finalized` in blocks and seconds, polled
  live as well as computed over the sampled window.
- **Block intervals** — min / median / mean / p95 / max over N consecutive
  headers.
- **Stall events** — every interval above an operator threshold, listed
  with block numbers so anyone can re-check them.
- **Throughput shape** — transactions per window, empty blocks, distinct
  miners/sequencers, mean gas-used ratio.

## Usage

```bash
pip install -r requirements.txt
python finalitywatch.py observe --blocks 300 --live-seconds 90 \
    --out data/observation.json --report-out docs/OBSERVATION.md
python finalitywatch.py report --in data/observation.json --out report.md
```

Exit codes: `0` all checks pass, `1` warnings, `2` failures or RPC errors —
usable directly as a cron/systemd health gate.

Default thresholds (operator-tunable in code): stall > 15s, finality-lag
warn > 100 blocks, fail > 300 blocks, p95 interval warn > 20s.

## Evidence

- [docs/OBSERVATION-2026-12-09.md](docs/OBSERVATION-2026-12-09.md) — live
  Clarke observation: 300 blocks (916000–916299), finality lag 234 blocks
  (~1873s), 25 stall events, p95 interval 25.1s.
- [data/observation-2026-12-09.json](data/observation-2026-12-09.json) —
  the raw header dataset behind the report; every number re-checks with
  `eth_getBlockByNumber` against the public RPC.
- [docs/EVIDENCE.md](docs/EVIDENCE.md) — claim-by-claim evidence map.

## Tests

28 deterministic unit tests (fake transport, no network):

```bash
python -m unittest discover -s tests -v
```

## Scope

Read-only public-RPC observation of the Clarke base chain. FINALITYWATCH
does not attest validator runtime health, sync state of any specific node,
or reward eligibility; it measures what the public chain surface shows and
records it so operators can compare their own node against it.
