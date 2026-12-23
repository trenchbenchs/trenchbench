import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from PIL import Image

from arena_engine import ArenaEngine
from x_autoposter import MIN_POST_INTERVAL, XAutoPoster


class XTests(unittest.IsolatedAsyncioTestCase):
    async def test_v2_upload_without_reported_scope_passes_media_id(self):
        with tempfile.TemporaryDirectory() as root:
            poster = XAutoPoster(token_path=Path(root) / "x_tokens.json")
            poster._ensure_access_token = AsyncMock(return_value="local-test")
            client = AsyncMock()
            poster._tokens["scope"] = "tweet.write"
            self.assertFalse(poster.has_media_scope())
            client.post.side_effect = [
                Mock(status_code=200, json=lambda: {"data": {"id": "123"}}),
                Mock(status_code=201, json=lambda: {"data": {"id": "345"}}),
            ]
            self.assertEqual(await poster.post_tweet(client, "test", media_png=b"png", require_media=True), {"id": "345"})
            upload, post = client.post.await_args_list
            self.assertTrue(upload.args[0].endswith("/2/media/upload"))
            self.assertEqual(upload.kwargs["files"]["media"], ("card.png", b"png", "image/png"))
            self.assertEqual(upload.kwargs["data"], {"media_category": "tweet_image"})
            self.assertEqual(post.kwargs["json"]["media"], {"media_ids": ["123"]})

    async def test_liquidation_card_has_one_attempt_across_restart(self):
        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / "arena.sqlite3"
            token_file = Path(root) / "x_tokens.json"
            engine = ArenaEngine(db)
            engine.cash["APE"] = 0.1
            event = engine.liquidate_and_rebuy("APE")
            engine.commit_frame(feed_added=[event])
            engine.db.close()

            engine = ArenaEngine(db)
            try:
                poster = XAutoPoster(token_path=token_file)
                poster.is_connected = lambda: True
                poster._tokens.update(scope="tweet.write", username="trenchbenchai")
                poster._next_post_at = 0
                poster.upload_media_png = AsyncMock(side_effect=[None, "123"])
                poster.post_tweet = AsyncMock(return_value={"id": "test"})
                await poster.tick(Mock(), engine, Mock(), "APE -10 SOL")
                self.assertEqual(engine.pending_x_liquidation()[0], event["id"])
                poster.post_tweet.assert_not_awaited()

                poster._next_post_at = 0
                await poster.tick(Mock(), engine, Mock(), "APE -10 SOL")
                sent = poster.post_tweet.await_args.kwargs
                self.assertTrue(sent["require_media"])
                self.assertEqual(sent["media_id"], "123")
                with Image.open(io.BytesIO(poster.upload_media_png.await_args.args[1])) as card:
                    self.assertEqual((card.size, card.format), ((1200, 675), "PNG"))
                self.assertIsNone(engine.pending_x_liquidation())
                self.assertFalse(engine.claim_x_liquidation(event["id"]))
                restored = XAutoPoster(token_path=token_file)
                self.assertEqual(restored._daily_posts[1], 1)
                self.assertEqual(restored._daily_attempts[1], 1)
                self.assertEqual(restored._next_post_at, poster._next_post_at)
            finally:
                engine.db.close()



    def build_poster(self, root):
        poster = XAutoPoster(token_path=Path(root) / "x_tokens.json")
        poster.is_connected = lambda: True
        poster._tokens["username"] = "trenchbenchai"
        poster._next_post_at = 0
        poster.upload_media_png = AsyncMock(return_value="media-123")
        poster.post_tweet = AsyncMock(return_value={"id": "test"})
        return poster

    async def test_real_trade_png_and_restart_safe_cadence(self):
        with tempfile.TemporaryDirectory() as root:
            engine = ArenaEngine(Path(root) / "arena.sqlite3")
            try:
                token = {"mint": "fixture-mint", "symbol": "TEST", "mc": 40_000.0}
                position, _ = engine.open_position("APE", token, 1, "fixture")
                trade, event = engine.close_position(position["id"], 60_000.0, "TP Hit", "fixture")
                engine.commit_frame(history_added=[trade], feed_added=[event])
                poster = self.build_poster(root)
                poster.post_tweet.return_value = None
                before = time.time()
                await poster.tick(Mock(), engine, Mock(), "standings")
                text = poster.post_tweet.await_args.args[1]
                self.assertIn("ape closed a solana paper trade for +0.50 sol.", text)
                self.assertIn("$40,000", text)
                self.assertIn("$60,000", text)
                self.assertTrue(poster.post_tweet.await_args.kwargs["require_media"])
                with Image.open(io.BytesIO(poster.upload_media_png.await_args.args[1])) as image:
                    self.assertEqual((image.size, image.format), ((1200, 675), "PNG"))
                restored = XAutoPoster(token_path=poster.token_path)
                self.assertGreaterEqual(restored._next_post_at, before + MIN_POST_INTERVAL)
                self.assertEqual(restored._next_post_at, poster._next_post_at)
                self.assertIn(f"exit:{trade['id']}", restored._recent_highlights)
                self.assertEqual(restored._daily_attempts[1], 1)
                self.assertEqual(restored._daily_posts[1], 0)
            finally:
                engine.db.close()

    async def test_season_result_requires_media_and_respects_daily_cap(self):
        with tempfile.TemporaryDirectory() as root:
            engine = Mock()
            engine.net_balances.return_value = {"APE":12, "META":11, "BOOMER":10, "FADE":9}
            engine.pending_x_season.return_value = {
                "number": 2, "standings": [
                    {"agent": "APE", "netSol": 12}, {"agent": "META", "netSol": 11},
                    {"agent": "BOOMER", "netSol": 10}, {"agent": "FADE", "netSol": 9},
                ],
            }
            poster = self.build_poster(root)
            day = time.strftime("%Y-%m-%d", time.gmtime())
            poster._daily_attempts = (day, 3)
            await poster.tick(Mock(), engine, Mock(), "standings")
            poster.upload_media_png.assert_not_awaited()
            poster.post_tweet.assert_not_awaited()
            poster._daily_attempts = (day, 2)
            poster.upload_media_png.side_effect = [None, "media-123"]
            await poster.tick(Mock(), engine, Mock(), "standings")
            engine.claim_x_season.assert_not_called()
            poster.post_tweet.assert_not_awaited()
            poster._next_post_at = 0
            await poster.tick(Mock(), engine, Mock(), "standings")
            engine.claim_x_season.assert_called_once_with(2)
            self.assertEqual(poster.post_tweet.await_args.kwargs["media_id"], "media-123")
            self.assertIn("s2 final", poster.post_tweet.await_args.args[1])
            self.assertEqual(poster._daily_attempts, (day, 3))
