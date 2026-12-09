#!/usr/bin/env python3
"""FINALITYWATCH — Clarke finality & block-production observability.

Read-only monitor for the GenLayer Clarke testnet base chain. It samples
public RPC block headers, computes block-interval statistics, finality lag
(latest minus finalized), stall events and throughput, and emits a
reproducible JSON dataset plus a Markdown report with pass/warn/fail
verdicts against operator thresholds.

No keys, no transactions: every value comes from public JSON-RPC reads
(eth_chainId, eth_blockNumber, eth_getBlockByNumber) and can be re-checked
by anyone with the block numbers recorded in the dataset.

Usage:
    python finalitywatch.py observe --blocks 300 --out data/obs.json
    python finalitywatch.py observe --blocks 300 --live-seconds 90
    python finalitywatch.py report --in data/obs.json --out docs/OBS.md

Exit codes: 0 = all checks pass, 1 = warnings, 2 = failures / RPC errors.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from dataclasses import dataclass, field

DEFAULT_RPC = "https://rpc.testnet-chain.genlayer.com/"
EXPECTED_CHAIN_ID = 4221


# --------------------------------------------------------------------------
# Transport
# --------------------------------------------------------------------------

class RpcError(Exception):
    pass


class RequestsTransport:
    """JSON-RPC over HTTP using requests (urllib is dropped by this endpoint)."""

    def __init__(self, url: str = DEFAULT_RPC, timeout: float = 20.0):
        import requests  # local import so tests never need the network stack

        self._session = requests.Session()
        self.url = url
        self.timeout = timeout
        self._id = 0

    def call(self, method: str, params: list | None = None):
        self._id += 1
        payload = {"jsonrpc": "2.0", "id": self._id, "method": method,
                   "params": params or []}
        try:
            resp = self._session.post(self.url, json=payload,
                                      timeout=self.timeout)
            resp.raise_for_status()
            body = resp.json()
        except Exception as exc:  # network / HTTP / JSON failure
            raise RpcError(f"{method}: {exc}") from exc
        if "error" in body:
            raise RpcError(f"{method}: {body['error']}")
        return body["result"]


def _int(value) -> int:
    if isinstance(value, int):
        return value
    return int(value, 16)


# --------------------------------------------------------------------------
# Observation
# --------------------------------------------------------------------------

@dataclass
class BlockSample:
    number: int
    timestamp: int
    tx_count: int
    gas_used: int
    gas_limit: int
    miner: str
    hash: str

    def to_dict(self) -> dict:
        return vars(self).copy()

    @classmethod
    def from_dict(cls, d: dict) -> "BlockSample":
        return cls(**d)


@dataclass
class Observation:
    rpc_url: str
    chain_id: int
    observed_at_unix: int
    latest_block: int
    finalized_block: int
    safe_block: int
    blocks: list = field(default_factory=list)
    live_polls: list = field(default_factory=list)

    @property
    def finality_lag_blocks(self) -> int:
        return self.latest_block - self.finalized_block

    def to_dict(self) -> dict:
        return {
            "rpc_url": self.rpc_url,
            "chain_id": self.chain_id,
            "observed_at_unix": self.observed_at_unix,
            "latest_block": self.latest_block,
            "finalized_block": self.finalized_block,
            "safe_block": self.safe_block,
            "finality_lag_blocks": self.finality_lag_blocks,
            "blocks": [b.to_dict() for b in self.blocks],
            "live_polls": self.live_polls,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Observation":
        return cls(
            rpc_url=d["rpc_url"], chain_id=d["chain_id"],
            observed_at_unix=d["observed_at_unix"],
            latest_block=d["latest_block"],
            finalized_block=d["finalized_block"],
            safe_block=d["safe_block"],
            blocks=[BlockSample.from_dict(b) for b in d["blocks"]],
            live_polls=d.get("live_polls", []),
        )


def _sample_block(raw: dict) -> BlockSample:
    return BlockSample(
        number=_int(raw["number"]),
        timestamp=_int(raw["timestamp"]),
        tx_count=len(raw.get("transactions", [])),
        gas_used=_int(raw["gasUsed"]),
        gas_limit=_int(raw["gasLimit"]),
        miner=raw.get("miner", ""),
        hash=raw.get("hash", ""),
    )


def observe(transport, blocks: int = 300, live_seconds: float = 0.0,
            poll_interval: float = 5.0, now_fn=time.time,
            sleep_fn=time.sleep) -> Observation:
    chain_id = _int(transport.call("eth_chainId"))
    latest = _int(transport.call("eth_blockNumber"))
    finalized_raw = transport.call("eth_getBlockByNumber", ["finalized", False])
    safe_raw = transport.call("eth_getBlockByNumber", ["safe", False])
    start = max(0, latest - blocks + 1)
    samples = []
    for n in range(start, latest + 1):
        raw = transport.call("eth_getBlockByNumber", [hex(n), False])
        if raw is None:
            raise RpcError(f"block {n} returned null")
        samples.append(_sample_block(raw))
    obs = Observation(
        rpc_url=getattr(transport, "url", DEFAULT_RPC),
        chain_id=chain_id,
        observed_at_unix=int(now_fn()),
        latest_block=latest,
        finalized_block=_int(finalized_raw["number"]),
        safe_block=_int(safe_raw["number"]),
        blocks=samples,
    )
    if live_seconds > 0:
        deadline = now_fn() + live_seconds
        while now_fn() < deadline:
            head = _int(transport.call("eth_blockNumber"))
            fin = transport.call("eth_getBlockByNumber", ["finalized", False])
            obs.live_polls.append({
                "at_unix": int(now_fn()),
                "latest_block": head,
                "finalized_block": _int(fin["number"]),
                "finality_lag_blocks": head - _int(fin["number"]),
            })
            sleep_fn(poll_interval)
    return obs


# --------------------------------------------------------------------------
# Analysis
# --------------------------------------------------------------------------

@dataclass
class Thresholds:
    stall_seconds: int = 15          # interval above this = stall event
    max_finality_lag_blocks: int = 300
    warn_finality_lag_blocks: int = 100
    max_p95_interval_seconds: float = 20.0


def block_intervals(blocks: list) -> list:
    return [b.timestamp - a.timestamp for a, b in zip(blocks, blocks[1:])]


def percentile(values: list, pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(ordered) - 1)
    frac = rank - lo
    return ordered[lo] * (1 - frac) + ordered[hi] * frac


def find_stalls(blocks: list, stall_seconds: int) -> list:
    stalls = []
    for a, b in zip(blocks, blocks[1:]):
        gap = b.timestamp - a.timestamp
        if gap > stall_seconds:
            stalls.append({"block": b.number, "gap_seconds": gap,
                           "from_block": a.number})
    return stalls


def analyze(obs: Observation, th: Thresholds | None = None) -> dict:
    th = th or Thresholds()
    intervals = block_intervals(obs.blocks)
    stalls = find_stalls(obs.blocks, th.stall_seconds)
    total_txs = sum(b.tx_count for b in obs.blocks)
    empty = sum(1 for b in obs.blocks if b.tx_count == 0)
    miners = sorted({b.miner for b in obs.blocks if b.miner})
    span_seconds = (obs.blocks[-1].timestamp - obs.blocks[0].timestamp
                    if len(obs.blocks) > 1 else 0)
    fin_ts = None
    for b in obs.blocks:
        if b.number == obs.finalized_block:
            fin_ts = b.timestamp
            break
    lag_seconds = None
    if fin_ts is not None and obs.blocks:
        lag_seconds = obs.blocks[-1].timestamp - fin_ts
    stats = {
        "blocks_sampled": len(obs.blocks),
        "first_block": obs.blocks[0].number if obs.blocks else None,
        "last_block": obs.blocks[-1].number if obs.blocks else None,
        "span_seconds": span_seconds,
        "interval_min": min(intervals) if intervals else 0,
        "interval_max": max(intervals) if intervals else 0,
        "interval_mean": round(statistics.fmean(intervals), 3) if intervals else 0.0,
        "interval_median": statistics.median(intervals) if intervals else 0,
        "interval_p95": round(percentile(intervals, 95), 3),
        "stall_threshold_seconds": th.stall_seconds,
        "stall_count": len(stalls),
        "stalls": stalls,
        "finality_lag_blocks": obs.finality_lag_blocks,
        "finality_lag_seconds": lag_seconds,
        "total_txs": total_txs,
        "empty_blocks": empty,
        "distinct_miners": len(miners),
        "miners": miners,
        "avg_gas_used_ratio": round(
            statistics.fmean([b.gas_used / b.gas_limit for b in obs.blocks
                              if b.gas_limit]), 4) if obs.blocks else 0.0,
    }
    checks = []
    checks.append({
        "name": "chain_id",
        "result": "PASS" if obs.chain_id == EXPECTED_CHAIN_ID else "FAIL",
        "detail": f"chainId {obs.chain_id} (expected {EXPECTED_CHAIN_ID})",
    })
    lag = obs.finality_lag_blocks
    checks.append({
        "name": "finality_lag",
        "result": ("FAIL" if lag > th.max_finality_lag_blocks else
                   "WARN" if lag > th.warn_finality_lag_blocks else "PASS"),
        "detail": f"latest {obs.latest_block} - finalized "
                  f"{obs.finalized_block} = {lag} blocks"
                  + (f" (~{lag_seconds}s)" if lag_seconds is not None else ""),
    })
    checks.append({
        "name": "block_stalls",
        "result": "WARN" if stalls else "PASS",
        "detail": f"{len(stalls)} intervals > {th.stall_seconds}s in "
                  f"{len(obs.blocks)} blocks",
    })
    checks.append({
        "name": "p95_interval",
        "result": ("WARN" if stats["interval_p95"] > th.max_p95_interval_seconds
                   else "PASS"),
        "detail": f"p95 block interval {stats['interval_p95']}s "
                  f"(threshold {th.max_p95_interval_seconds}s)",
    })
    checks.append({
        "name": "chain_advancing",
        "result": "PASS" if span_seconds > 0 else "FAIL",
        "detail": f"sampled window spans {span_seconds}s across "
                  f"{len(obs.blocks)} blocks",
    })
    stats["checks"] = checks
    return stats


def exit_code_for(stats: dict) -> int:
    results = {c["result"] for c in stats["checks"]}
    if "FAIL" in results:
        return 2
    if "WARN" in results:
        return 1
    return 0


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------

def render_report(obs: Observation, stats: dict) -> str:
    lines = [
        "# FINALITYWATCH observation — Clarke base chain",
        "",
        f"- RPC: `{obs.rpc_url}` (public, read-only)",
        f"- Chain ID: {obs.chain_id}",
        f"- Observed at (unix): {obs.observed_at_unix}",
        f"- Latest block: {obs.latest_block} · Finalized: "
        f"{obs.finalized_block} · Safe: {obs.safe_block}",
        f"- Finality lag: {stats['finality_lag_blocks']} blocks"
        + (f" (~{stats['finality_lag_seconds']}s)"
           if stats["finality_lag_seconds"] is not None else ""),
        "",
        "## Checks",
        "",
        "| Check | Result | Detail |",
        "|---|---|---|",
    ]
    for c in stats["checks"]:
        lines.append(f"| {c['name']} | {c['result']} | {c['detail']} |")
    lines += [
        "",
        "## Block production",
        "",
        f"- Sampled blocks: {stats['blocks_sampled']} "
        f"({stats['first_block']}–{stats['last_block']}), "
        f"span {stats['span_seconds']}s",
        f"- Block interval min/median/mean/p95/max: "
        f"{stats['interval_min']}s / {stats['interval_median']}s / "
        f"{stats['interval_mean']}s / {stats['interval_p95']}s / "
        f"{stats['interval_max']}s",
        f"- Stall events (> {stats['stall_threshold_seconds']}s): "
        f"{stats['stall_count']}",
        f"- Transactions in window: {stats['total_txs']} · "
        f"empty blocks: {stats['empty_blocks']} · "
        f"distinct miners: {stats['distinct_miners']}",
        f"- Mean gas-used ratio: {stats['avg_gas_used_ratio']}",
        "",
        "## Stall events",
        "",
    ]
    if stats["stalls"]:
        lines.append("| Block | Gap (s) | Previous block |")
        lines.append("|---|---|---|")
        for s in stats["stalls"]:
            lines.append(f"| {s['block']} | {s['gap_seconds']} | "
                         f"{s['from_block']} |")
    else:
        lines.append("None above threshold in the sampled window.")
    if obs.live_polls:
        lags = [p["finality_lag_blocks"] for p in obs.live_polls]
        lines += [
            "",
            "## Live polls",
            "",
            f"- Polls: {len(obs.live_polls)} · finality lag min/max: "
            f"{min(lags)}/{max(lags)} blocks",
        ]
    lines += [
        "",
        "Every number above derives from public block headers in the "
        "accompanying JSON dataset; re-check any block with "
        "`eth_getBlockByNumber`. Read-only observation: no keys, no "
        "transactions, no validator-runtime attestation.",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(prog="finalitywatch")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_obs = sub.add_parser("observe", help="sample blocks and write JSON")
    p_obs.add_argument("--rpc", default=DEFAULT_RPC)
    p_obs.add_argument("--blocks", type=int, default=300)
    p_obs.add_argument("--live-seconds", type=float, default=0.0)
    p_obs.add_argument("--poll-interval", type=float, default=5.0)
    p_obs.add_argument("--out", required=True)
    p_obs.add_argument("--report-out")
    p_rep = sub.add_parser("report", help="render report from saved JSON")
    p_rep.add_argument("--in", dest="in_path", required=True)
    p_rep.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    if args.cmd == "observe":
        transport = RequestsTransport(args.rpc)
        try:
            obs = observe(transport, blocks=args.blocks,
                          live_seconds=args.live_seconds,
                          poll_interval=args.poll_interval)
        except RpcError as exc:
            print(f"RPC error: {exc}", file=sys.stderr)
            return 2
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(obs.to_dict(), fh, indent=1)
        stats = analyze(obs)
        print(json.dumps({k: v for k, v in stats.items() if k != "stalls"},
                         indent=1))
        if args.report_out:
            with open(args.report_out, "w", encoding="utf-8") as fh:
                fh.write(render_report(obs, stats))
        return exit_code_for(stats)

    with open(args.in_path, encoding="utf-8") as fh:
        obs = Observation.from_dict(json.load(fh))
    stats = analyze(obs)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(render_report(obs, stats))
    return exit_code_for(stats)


if __name__ == "__main__":
    raise SystemExit(main())
