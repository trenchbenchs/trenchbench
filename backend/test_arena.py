import tempfile
import unittest
from pathlib import Path

from arena_engine import IDS, ArenaEngine


class ArenaEngineTests(unittest.TestCase):
    def test_bootstrap_snapshot_invariants(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = [1_800_000_000_000]
            eng = ArenaEngine(Path(tmp) / "arena.sqlite3", now_ms=lambda: t[0])
            boot = eng.snapshot_payload()
            snap = boot["snapshot"]
            self.assertIs(snap["simulated"], False)
            self.assertGreaterEqual(len(snap["series"]), 2)
            self.assertGreaterEqual(len(snap["feed"]), 1)
            self.assertEqual(snap["series"][-1]["time"], snap["time"])
            self.assertEqual(snap["series"][-1]["values"], snap["balance"])
            for a in IDS:
                self.assertEqual(snap["balance"][a], 10.0)
                self.assertEqual(snap["baseline"][a], 10.0)
            eng.db.close()

    def test_open_mark_close_accounting_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = [1_800_000_000_000]
            db_path = Path(tmp) / "arena.sqlite3"
            eng = ArenaEngine(db_path, now_ms=lambda: t[0])
            token = {"mint": "Mint111111111111111111111111111111111111111", "symbol": "CLAWD", "mc": 20_000.0}

            t[0] += 1000
            pos, buy_ev = eng.open_position("APE", token, 1.0, "First dip. I'm in.")
            self.assertIsNotNone(pos)
            self.assertEqual(buy_ev["side"], "BUY")
            f1 = eng.commit_frame(feed_added=[buy_ev])
            self.assertEqual(f1["balance"]["APE"], 10.0)

            # Price pumps 25% -> marked equity = 9.0 + 1.25 = 10.25 SOL
            t[0] += 1000
            eng.positions[0]["mc"] = 25_000.0
            f2 = eng.commit_frame()
            self.assertEqual(f2["balance"]["APE"], 10.25)

            # Atomic close
            t[0] += 1000
            closed, sell_ev = eng.close_position(pos["id"], 25_000.0, "TP Hit", "Taking the bid.")
            self.assertIsNotNone(closed)
            self.assertEqual(sell_ev["gain"], 0.25)
            self.assertEqual(sell_ev["percent"], 25.0)
            f3 = eng.commit_frame(history_added=[closed], feed_added=[sell_ev])
            self.assertEqual(f3["balance"]["APE"], 10.25)
            self.assertEqual(f3["wins"]["APE"], 1)
            self.assertEqual(f3["exits"]["APE"], 1)
            self.assertEqual(f3["positions"], [])
            self.assertEqual(len(f3["historyAdded"]), 1)

            # Replay works
            replayed = eng.replay_after(f1["seq"])
            self.assertEqual([f["seq"] for f in replayed], [f2["seq"], f3["seq"]])

            # Persistence across restart
            eng2 = ArenaEngine(db_path, now_ms=lambda: t[0] + 1000)
            snap2 = eng2.snapshot_payload()["snapshot"]
            self.assertEqual(snap2["balance"]["APE"], 10.25)
            self.assertEqual(snap2["wins"]["APE"], 1)
            self.assertEqual(len(snap2["history"]), 1)
            eng.db.close()
            eng2.db.close()

    def test_roast_events_order_and_uniqueness(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = ArenaEngine(Path(tmp) / "arena.sqlite3")
            ca = "So11111111111111111111111111111111111111112"
            verdicts = [{"agent": a, "decision": "WATCH", "body": f"{a} verdict"} for a in IDS]
            evs = eng.make_roast_events(ca, verdicts)
            self.assertEqual([e["agent"] for e in evs], list(IDS))
            self.assertEqual(len({e["id"] for e in evs}), 4)
            self.assertTrue(all(e["kind"] == "ROASTS" and e["ca"] == ca for e in evs))
            eng.db.close()


if __name__ == "__main__":
    unittest.main()
