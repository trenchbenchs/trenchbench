import sqlite3
import time
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock
from urllib.parse import parse_qs, urlsplit

from aiohttp.test_utils import TestClient, TestServer

from x_review import DAILY_LIMIT, HOST, ReplyReview, traction_score, utc_day


class ReviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.review = ReplyReview(self.db)
        self.now = int(time.time())

    async def test_daily_budget_and_read_only_collection(self):
        token = Mock()
        token._tokens = {"username": "trenchbenchai", "user_id": "1"}
        token.is_connected.return_value = True
        token._ensure_access_token = AsyncMock(return_value="local-fixture")
        token._compose_ct_reply = AsyncMock(return_value="thin liquidity makes exits more interesting here.")
        token.post_tweet = AsyncMock()
        original = "solana paper trading results with a question about risk and how you handle thin liquidity."
        people = [{"id": str(i + 11), "username": f"trader{i}"} for i in range(10)]
        midnight = self.now - self.now % 86400
        created = datetime.fromtimestamp(midnight, timezone.utc).isoformat()
        posts = [{"id": str(i + 100), "author_id": u["id"], "text": original,
                  "created_at": created, "public_metrics": {"like_count": 120}}
                 for i, u in enumerate(people)]
        http = Mock()
        http.get = AsyncMock(return_value=Mock(status_code=200, json=lambda: {"data": posts, "includes": {"users": people}}))
        now = midnight
        for offset in (0, 60, 6 * 3600, 12 * 3600, 18 * 3600):
            await self.review.collect(token, http, "sample", now=now + offset)
        self.assertEqual(self.review.count(utc_day(now)), DAILY_LIMIT)
        self.assertEqual(token._compose_ct_reply.await_count, DAILY_LIMIT)
        self.assertEqual(http.get.await_count, 3)
        token.post_tweet.assert_not_awaited()

    def test_prefers_fresh_engagement_and_rejects_low_traction(self):
        recent = datetime.fromtimestamp(self.now - 3600, timezone.utc).isoformat()
        older = datetime.fromtimestamp(self.now - 16 * 3600, timezone.utc).isoformat()
        stale = datetime.fromtimestamp(self.now - 25 * 3600, timezone.utc).isoformat()
        strong = {"like_count": 100, "reply_count": 12}
        self.assertIsNone(traction_score({"like_count": 4, "impression_count": 150_000}, recent, self.now))
        self.assertIsNone(traction_score(strong, stale, self.now))
        self.assertGreater(traction_score(strong, recent, self.now), traction_score(strong, older, self.now))

    async def test_review_escapes_posts_and_requires_same_origin_csrf(self):
        self.assertTrue(self.review._reserve(utc_day(self.now), self.now, "123", "88", "seller", "<script>bad</script>"))
        with self.db:
            self.db.execute("UPDATE arena_x_reply_drafts SET state='pending', reply='one valid draft reply'")
        async with TestClient(TestServer(self.review.app())) as client:
            response = await client.get("/")
            self.assertEqual(response.status, 403)
            headers = {"Host": HOST, "Origin": "http://" + HOST}
            response = await client.get("/", headers=headers)
            html = await response.text()
            self.assertIn("&lt;script&gt;bad", html)
            self.assertNotIn("intent/tweet", html)
            fields = {"action": "approve", "csrf": self.review.csrf, "reply": "this is the edited response"}
            response = await client.post("/review/123", headers={"Host": HOST}, data=fields)
            self.assertEqual(response.status, 403)
            response = await client.post("/review/123", headers=headers, data={**fields, "csrf": "bad"})
            self.assertEqual(response.status, 403)
            response = await client.post("/review/123", headers=headers, data=fields, allow_redirects=False)
            self.assertEqual(response.status, 303)
            response = await client.get("/", headers=headers)
            html = await response.text()
            url = next(chunk for chunk in html.split('"') if chunk.startswith("https://x.com/intent/tweet?"))
            query = parse_qs(urlsplit(url.replace("&amp;", "&")).query)
            self.assertEqual(query, {"in_reply_to": ["123"], "text": ["this is the edited response"]})
            response = await client.post("/review/123", headers=headers, data=fields, allow_redirects=False)
            self.assertEqual(response.status, 409)

