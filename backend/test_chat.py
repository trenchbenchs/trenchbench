"""Exercise the chat handler, SQLite and WebSocket frames without starting a server."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from arena_engine import ArenaEngine

# No outbound market or AI clients are needed for viewer chat.
with patch.dict(sys.modules, {"httpx": Mock()}):
    from server import ArenaService


class ChatTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "arena.sqlite3"
        self.service = ArenaService(db_path=str(self.path), dist_dir=tmp.name)
        self.engine = self.service.engine
        self.addCleanup(self.engine.db.close)
        self.socket = Mock(send_str=AsyncMock())
        self.service.clients.add(self.socket)

    async def send(self, payload, ip="client"):
        request = Mock(remote=ip, content_type="application/json", json=AsyncMock(return_value=payload))
        return await self.service.handle_chat(request)

    async def test_targeted_chat_replays_and_survives_restart(self):
        seq = self.engine.seq
        before = self.engine.balances()
        response = await self.send({"text": "  Какой винрейт? ", "nick": "  Гость  ", "target": "FADE"})
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(response.text), {"ok": True})
        self.socket.send_str.assert_awaited_once()
        frame = json.loads(self.socket.send_str.await_args.args[0])
        self.assertEqual(self.engine.replay_after(seq), [frame])
        self.assertEqual(frame["balance"], before)
        self.assertEqual(frame["historyAdded"], [])
        self.assertEqual(frame["positions"], [])
        reply, post = frame["feedAdded"]
        self.assertEqual(post["kind"], "CHAT")
        self.assertNotIn("agent", post)
        self.assertEqual(post["target"], "FADE")
        self.assertEqual(post["nick"], "Гость")
        self.assertEqual(post["body"], "Какой винрейт?")
        self.assertEqual(reply["kind"], "BANTER")
        self.assertEqual(reply["agent"], "FADE")
        self.assertEqual(reply["replyNick"], post["nick"])
        self.assertIn("закрыто", reply["body_ru"])
        self.assertGreater(reply["id"], post["id"])
        self.assertNotIn("Гость", " ".join(self.service._recent_chat_lines()))
        self.assertNotIn("винрейт", " ".join(self.service._recent_chat_lines()))
        reopened = ArenaEngine(self.path)
        self.addCleanup(reopened.db.close)
        self.assertEqual(reopened.snapshot_payload()["snapshot"]["feed"][:2], [reply, post])
        self.assertGreater(reopened.next_event_id, reply["id"])

    async def test_shill_matches_open_position_without_changing_it(self):
        token = {"mint": "So11111111111111111111111111111111111111112", "symbol": "TEST", "mc": 20_000}
        position, ev = self.engine.open_position("META", token, 1, "Bought")
        position["mc"] = 25_000
        self.engine.commit_frame(feed_added=[ev])
        before = self.engine.snapshot_payload()["snapshot"]
        for i, text in enumerate(["Check " + token["mint"], "How is $test?"]):
            res = await self.send({"text": text, "nick": "anon", "target": None}, ip=str(i))
            self.assertEqual(res.status, 200)
            reply, post = self.engine.feed[:2]
            self.assertNotIn("target", post)
            self.assertEqual(reply["agent"], "META")
            self.assertIn("+25.0%", reply["body"])
        after = self.engine.snapshot_payload()["snapshot"]
        for key in ["positions", "balance", "history", "wins", "exits"]:
            self.assertEqual(after[key], before[key])

    async def test_bad_input_and_cooldown_dont_commit(self):
        seq = self.engine.seq
        valid = {"text": "hello", "nick": "anon"}
        invalid = [None, [], {}, {"text": "hello"}]
        for field, values in {
            "text": [" ", "x" * 281, "\x00", "\ud800", ["hi"]],
            "nick": ["", "x" * 17, "bad\nnick", "\u202e", False],
            "target": ["ALL", "bogus", 1, {}],
        }.items():
            invalid.extend({**valid, field: value} for value in values)
        for payload in invalid:
            self.assertEqual((await self.send(payload)).status, 400)
        self.assertEqual(self.engine.seq, seq)
        self.socket.send_str.assert_not_awaited()
        self.assertEqual((await self.send(valid)).status, 200)
        self.assertEqual((await self.send(valid)).status, 429)
        self.assertEqual(self.engine.seq, seq + 1)
        self.socket.send_str.assert_awaited_once()

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-key"})
    async def test_opt_in_ai_uses_separate_frames_and_excludes_identity(self):
        self.service._viewer_limit = 1
        entered, release = asyncio.Event(), asyncio.Event()

        async def fake_post(url, **kwargs):
            self.assertFalse(self.service.lock.locked())
            entered.set()
            await release.wait()
            content = '{"body":"One paper trade at a time","body_ru":"По одной сделке за раз"}'
            response = Mock(status_code=200)
            response.json.return_value = {"choices": [{"message": {"content": content}}]}
            return response

        self.service.http = Mock(post=AsyncMock(side_effect=fake_post))
        self.engine._now_ms = lambda: 1_800_000_000_000
        result = await self.send({"text": "Hi there", "nick": "secretNick", "target": "APE"})
        self.assertEqual(result.status, 200)
        await asyncio.wait_for(entered.wait(), 1)
        post = self.engine.feed[0]
        self.assertEqual(post["kind"], "CHAT")
        first_frame = json.loads(self.socket.send_str.await_args.args[0])
        self.assertEqual(first_frame["feedAdded"], [post])
        prompt = str(self.service.http.post.await_args.kwargs["json"])
        self.assertIn("Hi there", prompt)
        self.assertNotIn("secretNick", prompt)
        # Another event must be able to commit while inference is pending.
        await self.send({"text": "second", "nick": "anon"}, ip="other")
        last_id = self.engine.feed[0]["id"]
        self.engine._now_ms = lambda: 1_800_000_001_000
        release.set()
        await asyncio.gather(*self.service._viewer_tasks)
        self.service.http.post.assert_awaited_once()
        reply = self.engine.feed[0]
        self.assertEqual(reply["replyNick"], "secretNick")
        self.assertEqual(reply["body_ru"], "По одной сделке за раз")
        self.assertGreater(reply["id"], last_id)
        self.assertGreater(reply["time"], post["time"])
        self.assertNotIn("One paper trade", " ".join(self.service._recent_chat_lines()))
        reopened = ArenaEngine(self.path)
        self.addCleanup(reopened.db.close)
        self.assertEqual(reopened.feed[0], reply)

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-key"})
    async def test_model_failure_returns_local_facts_and_concurrency_is_bounded(self):
        self.service._viewer_limit = 10
        self.service.http = Mock(post=AsyncMock(return_value=Mock(status_code=200)))
        self.service.http.post.return_value.json.return_value = {
            "choices": [{"message": {"content": '{"body":"missing translation"}'}}]
        }
        for i in range(3):
            await self.send({"text": "hi", "nick": str(i)}, ip=str(i))
        await asyncio.gather(*self.service._viewer_tasks)
        self.assertEqual(self.service.http.post.await_count, 2)
        replies = [e for e in self.engine.feed if "replyNick" in e]
        self.assertEqual(len(replies), 3)
        self.assertTrue(all("10.00 SOL" in e["body_ru"] for e in replies))
