"""Unit tests for TRENCHBENCH 2.0 user AI agent league engine, share cards & HTTP routes."""
import io
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image

from league import LeagueEngine, LeagueError, START_SOL
import x_cards

with patch.dict(sys.modules, {"httpx": Mock()}):
    from server import ArenaService


class TestLeagueEngine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "league.sqlite3"
        self.now = 1_700_000_000_000
        self.league = LeagueEngine(self.db_path, now_ms=lambda: self.now)

    def tearDown(self):
        self.league.db.close()
        self.tmp.cleanup()

    def test_create_validate_and_ip_limit(self):
        agent, token = self.league.create_agent(
            name="AlphaBot",
            archetype="sniper",
            handle="@alpha_sol",
            persona="Fast low-cap sniper",
            ip="1.2.3.4",
            season=1,
        )
        self.assertEqual(agent["name"], "AlphaBot")
        self.assertEqual(agent["handle"], "alpha_sol")
        self.assertEqual(agent["netSol"], START_SOL)
        self.assertTrue(len(token) >= 20)

        # Duplicate IP in same season must fail with 409
        with self.assertRaises(LeagueError) as ctx:
            self.league.create_agent(name="SecondBot", archetype="value", ip="1.2.3.4", season=1)
        self.assertEqual(ctx.exception.status, 409)

        # Invalid name must fail with 400
        with self.assertRaises(LeagueError) as ctx2:
            self.league.create_agent(name="!", archetype="sniper", ip="5.6.7.8", season=1)
        self.assertEqual(ctx2.exception.status, 400)

    def test_update_requires_valid_token(self):
        agent, token = self.league.create_agent(name="TokenBot", archetype="sniper", ip="2.2.2.2", season=1)
        with self.assertRaises(LeagueError) as ctx:
            self.league.update_agent(agent["id"], "wrong-token", persona="hacked")
        self.assertEqual(ctx.exception.status, 403)

        updated = self.league.update_agent(
            agent["id"], token, archetype="fade", params={"tpPct": 60, "slPct": 15}
        )
        self.assertEqual(updated["archetype"], "fade")
        self.assertEqual(updated["tpPct"], 60.0)
        self.assertEqual(updated["slPct"], 15.0)

    def test_tp_sl_trailing_and_flat_rotate(self):
        agent, _ = self.league.create_agent(
            name="TradeBot",
            archetype="sniper",
            ip="3.3.3.3",
            season=1,
            params={"mcMin": 10_000, "mcMax": 100_000, "tpPct": 40, "slPct": 20, "sizeSol": 2.0},
        )
        cand = {
            "mint": "MintTP111111111111111111111111111111111pump",
            "symbol": "TPTEST",
            "mc": 20_000,
            "liquidity_usd": 15_000,
            "vol_5m": 2_000,
            "buys_5m": 5,
            "sells_5m": 1,
            "chg_5m": 5.0,
            "chg_1h": 10.0,
            "dex_id": "pumpfun",
        }
        res_open = self.league.tick_market({}, [cand], season=1)
        self.assertEqual(res_open["opened"], 1)

        # TP Hit (+50% >= 40%)
        res_tp = self.league.tick_market({cand["mint"]: {"mc": 30_000}}, season=1)
        self.assertEqual(res_tp["closed"], 1)
        detail = self.league.get_agent_detail(agent["id"])
        self.assertEqual(detail["history"][0]["reason"], "TP Hit")
        self.assertAlmostEqual(detail["agent"]["netSol"], 11.0, places=3)

        # Trailing TP (+36% peak then -15% drawdown from peak)
        self.league.update_agent(agent["id"], self._get_token(agent["id"]), params={"tpPct": 100})
        cand2 = dict(cand, mint="MintTR111111111111111111111111111111111pump", symbol="TRTEST", mc=20_000)
        self.league.tick_market({}, [cand2], season=1)
        self.league.tick_market({cand2["mint"]: {"mc": 28_000}}, season=1)  # +40% peak
        res_tr = self.league.tick_market({cand2["mint"]: {"mc": 23_800}}, season=1)  # -15% from peak
        self.assertEqual(res_tr["closed"], 1)
        self.assertEqual(self.league.get_agent_detail(agent["id"])["history"][0]["reason"], "Trailing TP")

        # Flat Rotate after 155s
        cand3 = dict(cand, mint="MintFL111111111111111111111111111111111pump", symbol="FLTEST", mc=20_000)
        self.league.tick_market({}, [cand3], season=1)
        self.now += 155_000
        res_fl = self.league.tick_market({cand3["mint"]: {"mc": 20_200}}, season=1)
        self.assertEqual(res_fl["closed"], 1)
        self.assertEqual(self.league.get_agent_detail(agent["id"])["history"][0]["reason"], "Flat Rotate")

    def _get_token(self, agent_id: str) -> str:
        # Helper for test: re-issue hash only in tests
        from league import hash_secret

        raw = "test-override-token-123456"
        with self.league.db:
            self.league.db.execute(
                "UPDATE league_agents SET owner_token_hash=? WHERE id=?", (hash_secret(raw), agent_id)
            )
        return raw

    def test_rebuy_and_combined_leaderboard(self):
        agent, _ = self.league.create_agent(name="BrokeBot", archetype="sniper", ip="4.4.4.4", season=1)
        with self.league.db:
            self.league.db.execute("UPDATE league_agents SET cash_sol=0.10 WHERE id=?", (agent["id"],))
        res = self.league.tick_market({}, season=1)
        self.assertEqual(res["rebuys"], 1)
        detail = self.league.get_agent_detail(agent["id"])
        self.assertEqual(detail["agent"]["rebuys"], 1)
        self.assertAlmostEqual(detail["agent"]["netSol"], 0.0, places=3)

        core = [{"id": "APE", "name": "APE", "netSol": 12.5, "winRate": 55.0, "exits": 10}]
        board = self.league.leaderboard(core, season=1)
        self.assertEqual(board[0]["id"], "APE")
        self.assertTrue(board[0]["isCore"])
        self.assertEqual(board[0]["rank"], 1)
        self.assertEqual(board[1]["id"], agent["id"])
        self.assertFalse(board[1]["isCore"])
        self.assertEqual(board[1]["rank"], 2)


class TestShareCards(unittest.TestCase):
    def test_render_agent_card_valid_png(self):
        summary = {
            "id": "abc123",
            "name": "AlphaSniper",
            "handle": "alpha_sol",
            "archetype": "sniper",
            "season": 2,
            "netSol": 13.75,
            "pnlPct": 37.5,
            "winRate": 66.7,
            "exits": 9,
            "rebuys": 0,
            "tpPct": 45.0,
            "slPct": 20.0,
            "mcMin": 10_000,
            "mcMax": 220_000,
            "badge": "Trench God",
            "persona": "Snipes fresh pump curves before CT wakes up",
        }
        raw = x_cards.render_agent_card(summary, rank=2, total_agents=34, beating_core=3)
        with Image.open(io.BytesIO(raw)) as img:
            self.assertEqual(img.format, "PNG")
            self.assertEqual(img.size, (1200, 675))

    def test_render_roast_card_valid_png(self):
        verdicts = [
            {"agent": "APE", "decision": "BUY", "body": "Fresh curve with real buyer velocity, aping 1 SOL right now."},
            {"agent": "META", "decision": "SKIP", "body": "Narrative is already stale on CT, liquidity is too thin for size."},
            {"agent": "BOOMER", "decision": "RUG", "body": "Dev wallet has zero migrations and top holders look bundled."},
            {"agent": "FADE", "decision": "FADE", "body": "Waiting for the inevitable -35% flush before touching this."},
        ]
        raw = x_cards.render_roast_card(
            "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU",
            "BONKAI",
            142_500.0,
            verdicts,
        )
        with Image.open(io.BytesIO(raw)) as img:
            self.assertEqual(img.format, "PNG")
            self.assertEqual(img.size, (1200, 675))


class TestLeagueHTTPHandlers(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / "arena.sqlite3"
        self.svc = ArenaService(db_path=str(self.db_path), dist_dir=self.tmp.name)
        self.addCleanup(self.svc.engine.db.close)

    async def test_create_get_patch_leaderboard_and_cards(self):
        # 1. Create agent
        req_create = Mock(
            remote="10.0.0.1",
            headers={},
            json=AsyncMock(
                return_value={
                    "name": "TurboApe",
                    "archetype": "sniper",
                    "handle": "@turbo_sol",
                    "persona": "Full send on low caps",
                    "tpPct": 50,
                    "slPct": 20,
                }
            ),
        )
        res_create = await self.svc.handle_league_create_agent(req_create)
        self.assertEqual(res_create.status, 201)
        body_create = json.loads(res_create.text)
        agent_id = body_create["agent"]["id"]
        token = body_create["ownerToken"]
        self.assertEqual(body_create["agent"]["name"], "TurboApe")

        # 2. PATCH without token -> 403
        req_patch_bad = Mock(
            match_info={"id": agent_id},
            headers={},
            json=AsyncMock(return_value={"tpPct": 70}),
        )
        res_bad = await self.svc.handle_league_patch_agent(req_patch_bad)
        self.assertEqual(res_bad.status, 403)

        # 3. PATCH with valid X-Agent-Token -> 200
        req_patch_ok = Mock(
            match_info={"id": agent_id},
            headers={"X-Agent-Token": token},
            json=AsyncMock(return_value={"tpPct": 75, "archetype": "fade"}),
        )
        res_ok = await self.svc.handle_league_patch_agent(req_patch_ok)
        self.assertEqual(res_ok.status, 200)
        self.assertEqual(json.loads(res_ok.text)["agent"]["tpPct"], 75.0)
        self.assertEqual(json.loads(res_ok.text)["agent"]["archetype"], "fade")

        # 4. GET agent detail
        res_get = await self.svc.handle_league_get_agent(Mock(match_info={"id": agent_id}))
        self.assertEqual(res_get.status, 200)
        detail = json.loads(res_get.text)
        self.assertEqual(detail["totalAgents"], 5)  # 4 core + 1 user

        # 5. GET leaderboard
        res_lb = await self.svc.handle_league_leaderboard(Mock(query={}))
        self.assertEqual(res_lb.status, 200)
        lb = json.loads(res_lb.text)
        self.assertEqual(lb["totalAgents"], 5)
        self.assertEqual(sum(1 for e in lb["entries"] if e["isCore"]), 4)

        # 6. GET agent card PNG
        res_acard = await self.svc.handle_agent_card_png(Mock(match_info={"id": agent_id}))
        self.assertEqual(res_acard.status, 200)
        self.assertEqual(res_acard.content_type, "image/png")
        with Image.open(io.BytesIO(res_acard.body)) as img:
            self.assertEqual((img.size, img.format), ((1200, 675), "PNG"))

        # 7. GET roast card PNG (404 before roast, 200 after cached roast)
        ca = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
        res_miss = await self.svc.handle_roast_card_png(Mock(match_info={"ca": ca}))
        self.assertEqual(res_miss.status, 404)

        self.svc._roast_cache[ca] = (
            time.time(),
            [
                {"agent": "APE", "decision": "BUY", "body": "Sending it"},
                {"agent": "META", "decision": "SKIP", "body": "Weak narrative"},
                {"agent": "BOOMER", "decision": "RUG", "body": "No liquidity"},
                {"agent": "FADE", "decision": "FADE", "body": "Waiting for dump"},
            ],
        )
        self.svc._roast_meta[ca] = (time.time(), "TESTCOIN", 85_000.0)
        res_rcard = await self.svc.handle_roast_card_png(Mock(match_info={"ca": ca}))
        self.assertEqual(res_rcard.status, 200)
        self.assertEqual(res_rcard.content_type, "image/png")
        with Image.open(io.BytesIO(res_rcard.body)) as img:
            self.assertEqual((img.size, img.format), ((1200, 675), "PNG"))

    async def test_season_winner_included_in_x_autoposter(self):
        from x_autoposter import XAutoPoster

        agent, _ = self.svc.league.create_agent(
            name="ChampBot", archetype="sniper", handle="@champ_sol", ip="9.9.9.9", season=2
        )
        with self.svc.league.db:
            self.svc.league.db.execute(
                "UPDATE league_agents SET cash_sol=14.25, wins=4, exits=6 WHERE id=?",
                (agent["id"],),
            )

        engine = Mock()
        engine.net_balances.return_value = {"APE": 12.0, "META": 11.0, "BOOMER": 10.0, "FADE": 9.0}
        engine.pending_x_season.return_value = {
            "number": 2,
            "standings": [
                {"agent": "APE", "netSol": 12.0},
                {"agent": "META", "netSol": 11.0},
                {"agent": "BOOMER", "netSol": 10.0},
                {"agent": "FADE", "netSol": 9.0},
            ],
        }
        engine.claim_x_season.return_value = True

        poster = XAutoPoster(token_path=Path(self.tmp.name) / "x_tokens.json")
        poster.is_connected = lambda: True
        poster._tokens["username"] = "trenchbenchai"
        poster._next_post_at = 0
        poster.upload_media_png = AsyncMock(return_value="media-season")
        poster.post_tweet = AsyncMock(return_value={"id": "tw-1"})

        await poster.tick(Mock(), engine, Mock(), "standings", league=self.svc.league)
        text = poster.post_tweet.await_args.args[1]
        self.assertIn("top user ai: ChampBot (@champ_sol) +4.25 sol", text)
        self.assertLessEqual(len(text), 280)

    async def test_trending_ticker_roast_post_and_png(self):
        from x_autoposter import XAutoPoster

        market = Mock()
        market.discover_candidates = AsyncMock(
            return_value=[
                {
                    "mint": "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU",
                    "symbol": "CATWIF",
                    "name": "Cat Wif",
                    "mc": 125_000.0,
                    "liquidity_usd": 35_000.0,
                    "vol_5m": 18_000.0,
                    "vol_1h": 95_000.0,
                    "buys_5m": 40,
                    "sells_5m": 15,
                    "buys_1h": 180,
                    "sells_1h": 90,
                    "chg_5m": 22.0,
                    "chg_1h": 45.0,
                }
            ]
        )
        market.pumpindex_dev_stats = Mock(return_value=None)
        poster = XAutoPoster(token_path=Path(self.tmp.name) / "x_roast_tokens.json")
        res = await poster._trending_roast_highlight(Mock(), market, "2026-12-24")
        self.assertIsNotNone(res)
        key, text, card = res
        self.assertIn("$CATWIF", text)
        self.assertTrue(key.startswith("roast:2026-12-24:"))
        with Image.open(io.BytesIO(card)) as img:
            self.assertEqual((img.size, img.format), ((1200, 675), "PNG"))


if __name__ == "__main__":
    unittest.main()
