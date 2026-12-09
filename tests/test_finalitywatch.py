"""FINALITYWATCH unit tests — deterministic, no network.

A FakeTransport serves canned JSON-RPC responses so every statistic,
stall rule and verdict is checked against hand-computed expectations.
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import finalitywatch as fw


def make_block(number, timestamp, txs=1, gas_used=21000, gas_limit=100000,
               miner="0xminer"):
    return {
        "number": hex(number),
        "timestamp": hex(timestamp),
        "transactions": ["0xtx"] * txs,
        "gasUsed": hex(gas_used),
        "gasLimit": hex(gas_limit),
        "miner": miner,
        "hash": f"0xhash{number}",
    }


class FakeTransport:
    url = "fake://rpc"

    def __init__(self, blocks, finalized=None, chain_id=4221):
        self.blocks = {b["number"]: b for b in blocks}
        self.latest = max(int(n, 16) for n in self.blocks)
        self.finalized = self.latest if finalized is None else finalized
        self.chain_id = chain_id

    def call(self, method, params=None):
        params = params or []
        if method == "eth_chainId":
            return hex(self.chain_id)
        if method == "eth_blockNumber":
            return hex(self.latest)
        if method == "eth_getBlockByNumber":
            tag = params[0]
            if tag in ("finalized", "safe"):
                return self.blocks[hex(self.finalized)]
            if tag == "latest":
                return self.blocks[hex(self.latest)]
            if tag in self.blocks:
                return self.blocks[tag]
            raise fw.RpcError(f"unknown block {tag}")
        raise fw.RpcError(f"unknown method {method}")


def steady_blocks(count=10, start=100, t0=1000, step=2):
    return [make_block(start + i, t0 + i * step) for i in range(count)]


class TestObserve(unittest.TestCase):
    def test_observe_collects_window(self):
        t = FakeTransport(steady_blocks(10))
        obs = fw.observe(t, blocks=10)
        self.assertEqual(obs.latest_block, 109)
        self.assertEqual(len(obs.blocks), 10)
        self.assertEqual(obs.blocks[0].number, 100)

    def test_observe_finality_lag(self):
        t = FakeTransport(steady_blocks(10), finalized=104)
        obs = fw.observe(t, blocks=10)
        self.assertEqual(obs.finality_lag_blocks, 5)

    def test_observe_window_clamps_to_genesis(self):
        t = FakeTransport(steady_blocks(3, start=0))
        obs = fw.observe(t, blocks=50)
        self.assertEqual(len(obs.blocks), 3)

    def test_observe_chain_id(self):
        t = FakeTransport(steady_blocks(2), chain_id=999)
        obs = fw.observe(t, blocks=2)
        self.assertEqual(obs.chain_id, 999)

    def test_observe_live_polls(self):
        t = FakeTransport(steady_blocks(5), finalized=102)
        clock = {"t": 5000.0}

        def now():
            return clock["t"]

        def sleep(_s):
            clock["t"] += 5.0

        obs = fw.observe(t, blocks=5, live_seconds=12, poll_interval=5,
                         now_fn=now, sleep_fn=sleep)
        self.assertGreaterEqual(len(obs.live_polls), 2)
        self.assertEqual(obs.live_polls[0]["finality_lag_blocks"], 2)

    def test_observe_missing_block_raises(self):
        blocks = steady_blocks(3)
        t = FakeTransport(blocks)
        t.blocks.pop(hex(101))
        with self.assertRaises(fw.RpcError):
            fw.observe(t, blocks=3)


class TestIntervals(unittest.TestCase):
    def test_intervals_basic(self):
        obs_blocks = [fw.BlockSample(i, 100 + i * 3, 1, 1, 10, "m", "h")
                      for i in range(5)]
        self.assertEqual(fw.block_intervals(obs_blocks), [3, 3, 3, 3])

    def test_intervals_single_block(self):
        self.assertEqual(
            fw.block_intervals([fw.BlockSample(1, 5, 0, 0, 1, "m", "h")]),
            [])

    def test_percentile_median(self):
        self.assertEqual(fw.percentile([1, 2, 3, 4, 5], 50), 3.0)

    def test_percentile_p95(self):
        vals = list(range(1, 101))
        self.assertAlmostEqual(fw.percentile(vals, 95), 95.05, places=2)

    def test_percentile_empty(self):
        self.assertEqual(fw.percentile([], 95), 0.0)

    def test_percentile_single(self):
        self.assertEqual(fw.percentile([7], 95), 7.0)


class TestStalls(unittest.TestCase):
    def test_no_stalls_steady(self):
        t = FakeTransport(steady_blocks(10))
        obs = fw.observe(t, blocks=10)
        self.assertEqual(fw.find_stalls(obs.blocks, 15), [])

    def test_stall_detected(self):
        blocks = steady_blocks(5)
        blocks[3] = make_block(103, 1000 + 2 * 2 + 40)
        blocks[4] = make_block(104, 1000 + 2 * 2 + 42)
        t = FakeTransport(blocks)
        obs = fw.observe(t, blocks=5)
        stalls = fw.find_stalls(obs.blocks, 15)
        self.assertEqual(len(stalls), 1)
        self.assertEqual(stalls[0]["block"], 103)
        self.assertEqual(stalls[0]["gap_seconds"], 40)

    def test_stall_threshold_boundary(self):
        blocks = [make_block(1, 100), make_block(2, 115)]
        t = FakeTransport(blocks)
        obs = fw.observe(t, blocks=2)
        self.assertEqual(fw.find_stalls(obs.blocks, 15), [])
        self.assertEqual(len(fw.find_stalls(obs.blocks, 14)), 1)

    def test_multiple_stalls(self):
        blocks = [make_block(1, 0), make_block(2, 100),
                  make_block(3, 200), make_block(4, 205)]
        t = FakeTransport(blocks)
        obs = fw.observe(t, blocks=4)
        self.assertEqual(len(fw.find_stalls(obs.blocks, 15)), 2)


class TestAnalyze(unittest.TestCase):
    def _obs(self, blocks, finalized=None, chain_id=4221):
        return fw.observe(FakeTransport(blocks, finalized, chain_id),
                          blocks=len(blocks))

    def test_stats_steady(self):
        stats = fw.analyze(self._obs(steady_blocks(10)))
        self.assertEqual(stats["interval_mean"], 2.0)
        self.assertEqual(stats["interval_max"], 2)
        self.assertEqual(stats["total_txs"], 10)
        self.assertEqual(stats["empty_blocks"], 0)
        self.assertEqual(stats["distinct_miners"], 1)

    def test_finality_lag_seconds(self):
        stats = fw.analyze(self._obs(steady_blocks(10), finalized=104))
        self.assertEqual(stats["finality_lag_blocks"], 5)
        self.assertEqual(stats["finality_lag_seconds"], 10)

    def test_finality_lag_outside_window(self):
        blocks = steady_blocks(10, start=100)
        obs = fw.observe(FakeTransport(blocks, finalized=100), blocks=5)
        stats = fw.analyze(obs)
        self.assertEqual(stats["finality_lag_blocks"], 9)
        self.assertIsNone(stats["finality_lag_seconds"])

    def test_check_chain_id_fail(self):
        stats = fw.analyze(self._obs(steady_blocks(3), chain_id=1))
        check = [c for c in stats["checks"] if c["name"] == "chain_id"][0]
        self.assertEqual(check["result"], "FAIL")
        self.assertEqual(fw.exit_code_for(stats), 2)

    def test_check_finality_warn_and_fail(self):
        blocks = steady_blocks(400, start=0, step=1)
        stats = fw.analyze(self._obs(blocks, finalized=250))
        check = [c for c in stats["checks"]
                 if c["name"] == "finality_lag"][0]
        self.assertEqual(check["result"], "WARN")
        stats = fw.analyze(self._obs(blocks, finalized=50))
        check = [c for c in stats["checks"]
                 if c["name"] == "finality_lag"][0]
        self.assertEqual(check["result"], "FAIL")

    def test_check_stalls_warn(self):
        blocks = [make_block(1, 0), make_block(2, 60), make_block(3, 62)]
        stats = fw.analyze(self._obs(blocks))
        check = [c for c in stats["checks"]
                 if c["name"] == "block_stalls"][0]
        self.assertEqual(check["result"], "WARN")
        self.assertEqual(fw.exit_code_for(stats), 1)

    def test_exit_code_pass(self):
        stats = fw.analyze(self._obs(steady_blocks(5)))
        self.assertEqual(fw.exit_code_for(stats), 0)

    def test_gas_ratio(self):
        blocks = [make_block(1, 0, gas_used=50000, gas_limit=100000),
                  make_block(2, 2, gas_used=100000, gas_limit=100000)]
        stats = fw.analyze(self._obs(blocks))
        self.assertEqual(stats["avg_gas_used_ratio"], 0.75)

    def test_empty_blocks_counted(self):
        blocks = [make_block(1, 0, txs=0), make_block(2, 2, txs=3)]
        stats = fw.analyze(self._obs(blocks))
        self.assertEqual(stats["empty_blocks"], 1)
        self.assertEqual(stats["total_txs"], 3)


class TestSerialization(unittest.TestCase):
    def test_roundtrip(self):
        t = FakeTransport(steady_blocks(4), finalized=101)
        obs = fw.observe(t, blocks=4)
        restored = fw.Observation.from_dict(
            json.loads(json.dumps(obs.to_dict())))
        self.assertEqual(restored.latest_block, obs.latest_block)
        self.assertEqual(restored.finality_lag_blocks, 2)
        self.assertEqual(len(restored.blocks), 4)
        self.assertEqual(restored.blocks[2].timestamp,
                         obs.blocks[2].timestamp)


class TestReport(unittest.TestCase):
    def test_report_contains_key_numbers(self):
        blocks = [make_block(1, 0), make_block(2, 60), make_block(3, 62)]
        obs = fw.observe(FakeTransport(blocks, finalized=1), blocks=3)
        text = fw.render_report(obs, fw.analyze(obs))
        self.assertIn("Finality lag: 2 blocks", text)
        self.assertIn("| 2 | 60 | 1 |", text)
        self.assertIn("block_stalls", text)

    def test_report_no_stalls(self):
        obs = fw.observe(FakeTransport(steady_blocks(3)), blocks=3)
        text = fw.render_report(obs, fw.analyze(obs))
        self.assertIn("None above threshold", text)


if __name__ == "__main__":
    unittest.main()
