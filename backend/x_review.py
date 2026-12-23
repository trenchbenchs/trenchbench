"""Private dashboard for reviewing draft replies. It has no X write client."""
from __future__ import annotations

import html
import logging
import math
import re
import secrets
import sqlite3
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

from aiohttp import web

DAILY_LIMIT = 7
SCAN_INTERVAL = 6 * 3600
BATCH_LIMIT = 3
OWNER = "trenchbenchai"
HOST = "127.0.0.1:18786"
TWEET_ID = re.compile(r"[0-9]{1,20}")
HANDLE = re.compile(r"[a-zA-Z0-9_]{1,15}")
QUERY = '(Solana OR "pump.fun") (memecoin OR memecoins OR trading OR liquidity OR trenches OR agents) -is:retweet -is:reply -is:quote -is:nullcast -from:trenchbenchai -giveaway -airdrop lang:en'
SPAM = re.compile(r"airdrop|giveaway|presale|dm me|t\.me/|claim now|100x gem|join telegram", re.I)
LOG = logging.getLogger(__name__)


def utc_day(now: float) -> str:
    return datetime.fromtimestamp(now, timezone.utc).date().isoformat()


def reply_text(text: str) -> str:
    return " ".join(text.split()).strip()


def valid_reply(text: str) -> bool:
    return 12 <= len(text) <= 230 and not re.search(r"https?://|www\.|[#@]|[\u202a-\u202e\u2066-\u2069]", text, re.I)


def traction_score(metrics: dict, created: str, now: int) -> float | None:
    try:
        posted = datetime.fromisoformat(created.replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None
    age = (now - posted) / 3600
    if not 0 <= age <= 24:
        return None
    likes = int(metrics.get("like_count") or 0)
    replies = int(metrics.get("reply_count") or 0)
    reposts = int(metrics.get("retweet_count") or 0)
    views = int(metrics.get("impression_count") or 0)
    if likes < 80 and not (views >= 10_000 and replies >= 15 and reposts >= 10):
        return None
    return (likes + 3 * replies + 2 * reposts) / math.sqrt(max(2, age))


class ReplyReview:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        self.csrf = secrets.token_urlsafe(32)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS arena_x_reply_drafts (
                post_id TEXT PRIMARY KEY, author_id TEXT NOT NULL, author TEXT NOT NULL,
                original TEXT NOT NULL, created INTEGER NOT NULL, day TEXT NOT NULL,
                reply TEXT NOT NULL DEFAULT '',
                state TEXT NOT NULL CHECK(state IN ('building','failed','pending','approved','discarded'))
            );
            CREATE INDEX IF NOT EXISTS arena_x_reply_drafts_day ON arena_x_reply_drafts(day);
            CREATE INDEX IF NOT EXISTS arena_x_reply_drafts_author ON arena_x_reply_drafts(author_id, created);
            CREATE TABLE IF NOT EXISTS arena_x_review_scan (
                id INTEGER PRIMARY KEY CHECK(id=1), last_scan INTEGER NOT NULL, status TEXT NOT NULL
            );
        """)
        with self.db:
            self.db.execute("UPDATE arena_x_reply_drafts SET state='failed' WHERE state='building'")

    def count(self, day: str) -> int:
        return self.db.execute(
            "SELECT count(*) FROM arena_x_reply_drafts WHERE day=?", (day,)
        ).fetchone()[0]

    def _set_status(self, now: int, status: str) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO arena_x_review_scan VALUES(1,?,?)", (now, status)
            )

    def _reserve(self, day: str, now: int, post_id: str, author_id: str, author: str, original: str) -> bool:
        with self.db:
            changed = self.db.execute("""
                INSERT OR IGNORE INTO arena_x_reply_drafts
                    (post_id, author_id, author, original, created, day, state)
                SELECT ?,?,?,?,?,?,'building'
                WHERE (SELECT count(*) FROM arena_x_reply_drafts WHERE day=?) < ?
                  AND NOT EXISTS (
                    SELECT 1 FROM arena_x_reply_drafts WHERE author_id=? AND created>?
                  )
            """, (post_id, author_id, author, original, now, day, day, DAILY_LIMIT, author_id, now - 86400))
        return changed.rowcount == 1

    async def collect(self, poster, http, leaderboard: str, *, now: float | None = None) -> None:
        now = int(time.time() if now is None else now)
        day = utc_day(now)
        if self.count(day) >= DAILY_LIMIT:
            return
        previous = self.db.execute("SELECT last_scan FROM arena_x_review_scan WHERE id=1").fetchone()
        if previous and now < previous[0] + SCAN_INTERVAL:
            return
        if not poster.is_connected() or str(poster._tokens.get("username", "")).lower() != OWNER:
            return
        self._set_status(now, "Идёт поиск постов")
        try:
            token = await poster._ensure_access_token(http)
            if not token:
                self._set_status(now, "Не удалось обновить доступ X")
                return
            response = await http.get(
                "https://api.x.com/2/tweets/search/recent",
                headers={"Authorization": f"Bearer {token}"},
                params={
                    "query": QUERY, "max_results": 10, "sort_order": "relevancy",
                    "tweet.fields": "author_id,created_at,public_metrics,note_tweet",
                    "expansions": "author_id", "user.fields": "username",
                    "start_time": datetime.fromtimestamp(now - 86400, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                },
                timeout=15,
            )
            if response.status_code != 200:
                self._set_status(now, f"Поиск X вернул HTTP {int(response.status_code)}")
                return
            data = response.json()
            users = {u["id"]: u["username"] for u in data.get("includes", {}).get("users", [])}
            candidates = []
            for item in data.get("data") or []:
                post_id = str(item.get("id", ""))
                author_id = str(item.get("author_id", ""))
                author = str(users.get(author_id, ""))
                original = str((item.get("note_tweet") or {}).get("text") or item.get("text") or "").strip()
                if not TWEET_ID.fullmatch(post_id) or not TWEET_ID.fullmatch(author_id) or not HANDLE.fullmatch(author):
                    continue
                if author.lower() == OWNER or author_id == str(poster._tokens.get("user_id")):
                    continue
                if len(original) < 70 or SPAM.search(original) or "https://t.co/" in original.lower():
                    continue
                if not re.search(r"\bsolana\b|\bpump\.fun\b", original, re.I):
                    continue
                score = traction_score(item.get("public_metrics") or {}, str(item.get("created_at") or ""), now)
                if score is not None:
                    candidates.append((score, post_id, author_id, author, original[:2500]))
            attempts = ready = 0
            for _, post_id, author_id, author, original in sorted(candidates, reverse=True):
                if attempts >= BATCH_LIMIT or self.count(day) >= DAILY_LIMIT:
                    break
                if not self._reserve(day, now, post_id, author_id, author, original):
                    continue
                attempts += 1
                try:
                    draft = reply_text(await poster._compose_ct_reply(http, author, original, leaderboard) or "")
                except Exception as exc:
                    LOG.warning("X reply draft failed: %s", type(exc).__name__)
                    draft = ""
                pending = valid_reply(draft)
                with self.db:
                    self.db.execute(
                        "UPDATE arena_x_reply_drafts SET state=?, reply=? WHERE post_id=?",
                        ("pending" if pending else "failed", draft if pending else "", post_id),
                    )
                ready += int(pending)
            self._set_status(now, f"Добавлено черновиков: {ready}" if ready else "Нет новых постов с достаточным охватом")
            LOG.info("X reply draft search: %s candidates, %s new drafts", len(candidates), ready)
        except Exception as exc:
            self._set_status(now, "Сбой при поиске или подготовке черновиков")
            LOG.warning("X reply draft scan failed: %s", type(exc).__name__)

    def app(self) -> web.Application:
        @web.middleware
        async def local_only(request, handler):
            if request.headers.get("Host") != HOST:
                raise web.HTTPForbidden()
            if request.method == "POST" and request.headers.get("Origin") != f"http://{HOST}":
                raise web.HTTPForbidden()
            response = await handler(request)
            response.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["X-Content-Type-Options"] = "nosniff"
            return response

        app = web.Application(middlewares=[local_only], client_max_size=8192)
        app.router.add_get("/", self.page)
        app.router.add_post("/review/{post_id}", self.submit)
        return app

    async def submit(self, request: web.Request) -> web.Response:
        form = await request.post()
        if not secrets.compare_digest(str(form.get("csrf", "")).encode(), self.csrf.encode()):
            raise web.HTTPForbidden()
        action = form.get("action")
        draft = reply_text(str(form.get("reply", "")))
        if action not in ("approve", "discard") or (action == "approve" and not valid_reply(draft)):
            return web.Response(text="Проверь текст ответа. От 12 до 230 символов, без ссылок, @ и хэштегов.", status=400)
        post_id = request.match_info["post_id"]
        with self.db:
            changed = self.db.execute(
                "UPDATE arena_x_reply_drafts SET state=?, reply=CASE WHEN ?='approved' THEN ? ELSE reply END "
                "WHERE post_id=? AND state='pending'",
                ("approved" if action == "approve" else "discarded",
                 "approved" if action == "approve" else "discarded", draft, post_id),
            )
        if changed.rowcount != 1:
            return web.Response(text="Черновик уже обработан или отсутствует. Обнови очередь.", status=409)
        return web.Response(status=303, headers={"Location": f"/#post-{post_id}"})

    async def page(self, _: web.Request) -> web.Response:
        rows = self.db.execute(
            "SELECT post_id, author, original, reply, state FROM arena_x_reply_drafts "
            "WHERE created>=? AND state IN ('pending','approved') "
            "ORDER BY CASE state WHEN 'pending' THEN 0 ELSE 1 END, created DESC LIMIT 50",
            (int(time.time()) - 7 * 86400,),
        )
        scan = self.db.execute("SELECT last_scan,status FROM arena_x_review_scan WHERE id=1").fetchone()
        status = "Первый поиск ещё не запущен."
        if scan:
            status = f"{scan[1]} · {datetime.fromtimestamp(scan[0], timezone.utc):%d.%m %H:%M} UTC"
        cards = "".join(self._card(*row) for row in rows) or "<p>Готовых черновиков пока нет.</p>"
        body = f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Черновики X · TRENCHBENCH</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#060709;color:#e5e7eb;font:15px/1.53 system-ui}}
main{{max-width:780px;margin:auto;padding:28px 16px 70px}} h1{{font-size:clamp(23px,5vw,36px);margin:7px 0}}
a{{color:#6ee7b7}} small,.dim{{color:#a1a1aa}} header{{border-bottom:1px solid #252932;padding-bottom:15px;margin-bottom:18px}}
article{{background:#0b0d11;border:1px solid #252932;margin:12px 0;padding:16px;border-radius:6px;overflow-wrap:anywhere}}
article p{{white-space:pre-wrap}} .actions{{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}}
textarea{{width:100%;margin-top:5px;padding:10px;font:inherit;color:inherit;background:#060709;border:1px solid #363b45;resize:vertical}}
button,.button{{font:inherit;font-weight:650;color:#04130e;background:#6ee7b7;border:1px solid #6ee7b7;border-radius:4px;padding:7px 12px;text-decoration:none;cursor:pointer}}
.secondary{{color:#e5e7eb;border-color:#363b45;background:none}} b{{color:#6ee7b7}}
</style>
<main><header><small>TRENCHBENCH / @trenchbenchai</small><h1>Черновики ответов в X</h1>
<p>Прочитай пост, отредактируй и одобри ответ. Затем открой его в X, проверь аккаунт <b>@trenchbenchai</b> и нажми Reply.</p>
<small>{html.escape(status)} · Сегодня использовано {self.count(utc_day(time.time()))}/{DAILY_LIMIT} попыток генерации</small>
</header>{cards}</main></html>"""
        return web.Response(text=body, content_type="text/html")

    def _card(self, post_id: str, author: str, original: str, draft: str, state: str) -> str:
        # The values come from the API or reviewer and are always escaped before HTML rendering.
        url = html.escape(f"https://x.com/{author}/status/{post_id}", quote=True)
        if state == "approved":
            intent = html.escape(
                "https://x.com/intent/tweet?" + urlencode({"in_reply_to": post_id, "text": draft}), quote=True
            )
            controls = f'<p>{html.escape(draft)}</p><a class="button" href="{intent}" target="_blank" rel="noopener noreferrer">Открыть ответ в X</a>'
        else:
            controls = f"""<form action="/review/{post_id}" method="post">
<input type="hidden" name="csrf" value="{self.csrf}">
<label>Текст ответа<textarea name="reply" rows="3" maxlength="230">{html.escape(draft)}</textarea></label>
<div class="actions"><button name="action" value="approve">Одобрить</button>
<button class="secondary" name="action" value="discard">Пропустить</button></div></form>"""
        return f"""<article id="post-{post_id}"><small>{"Одобрен" if state == "approved" else "На проверке"}</small>
<p><a href="{url}" target="_blank" rel="noopener noreferrer">@{html.escape(author)} · исходный пост</a></p>
<p>{html.escape(original)}</p>{controls}</article>"""

