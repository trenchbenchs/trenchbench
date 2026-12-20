"""TRENCHBENCH HTTP + WebSocket server (API v1 + static single-file frontend)."""
import asyncio
import json
import logging
import os
import random
import re
import time
from pathlib import Path
from typing import Any

from aiohttp import web, WSMsgType
import httpx

import agents_ai
from arena_engine import AGENT_RULES, IDS, ArenaEngine
from market import MarketFeed
import tts

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("trenchbench")

BASE58_CA_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
MAX_WS_PER_IP = 6
MAX_WS_TOTAL = 500
ROAST_COOLDOWN_S = 12.0
ROAST_CACHE_TTL_S = 300.0
MAX_ROASTS_PER_DAY = 300
CHAT_COOLDOWN_S = 3.0
MAX_VIEWER_AI_INFLIGHT = 2
CHAT_INVALID = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e\u2066-\u2069]")


def _client_ip(request: web.Request) -> str:
    remote = request.remote or "local"
    if remote in ("127.0.0.1", "::1"):
        xff = request.headers.get("X-Forwarded-For", "")
        if xff:
            return xff.split(",")[0].strip() or remote
    return remote


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    parsed: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip()
        if v and v[0] in ('"', "'"):
            q = v[0]
            end = v.find(q, 1)
            v = v[1:end] if end != -1 else v.strip(q)
        elif " #" in v:
            v = v.split(" #", 1)[0].strip()
        if k:
            parsed[k] = v
    for k, v in parsed.items():
        if k not in os.environ:
            os.environ[k] = v


class ArenaService:
    def __init__(self, *, db_path: str, dist_dir: str):
        self.engine = ArenaEngine(db_path)
        self.market = MarketFeed()
        self.dist_dir = Path(dist_dir)
        self.clients: set[web.WebSocketResponse] = set()
        self._ws_by_ip: dict[str, int] = {}
        self.http: httpx.AsyncClient | None = None
        self.lock = asyncio.Lock()
        self._roast_rl: dict[str, float] = {}
        self._tts_rl: dict[str, list[float]] = {}
        self._chat_rl: dict[str, float] = {}
        self._viewer_tasks: set[asyncio.Task] = set()
        self._viewer_day = ("", 0)
        try:
            self._viewer_limit = max(0, int(os.getenv("ARENA_VIEWER_AI_DAILY_LIMIT", "0")))
        except ValueError:
            self._viewer_limit = 0
        self._roast_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        self._roast_day: tuple[str, int] = ("", 0)
        self._peaks: dict[int, float] = {}
        self._tasks: list[asyncio.Task] = []

    async def start(self, app: web.Application) -> None:
        self.http = httpx.AsyncClient(headers={"User-Agent": "TrenchBench/1.0"})
        self._tasks = [
            asyncio.create_task(self._tick_loop(), name="tick_loop"),
            asyncio.create_task(self._market_loop(), name="market_loop"),
            asyncio.create_task(self._strategy_loop(), name="strategy_loop"),
            asyncio.create_task(self._chat_loop(), name="chat_loop"),
        ]
        log.info("TRENCHBENCH live service started (seq=%s)", self.engine.seq)

    async def stop(self, app: web.Application) -> None:
        for t in self._tasks:
            t.cancel()
        for task in self._viewer_tasks:
            task.cancel()
        await asyncio.gather(*self._viewer_tasks, return_exceptions=True)
        for ws in list(self.clients):
            await ws.close()
        if self.http:
            await self.http.aclose()

    async def _broadcast(self, frame: dict[str, Any]) -> None:
        if not self.clients:
            return
        payload = json.dumps(frame, separators=(",", ":"), ensure_ascii=False)
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_str(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def _tick_loop(self) -> None:
        """Emit 1s heartbeat/price ticks so connected clients stay strictly synced."""
        while True:
            try:
                await asyncio.sleep(1.0)
                assert self.http is not None
                slot = await self.market.current_slot(self.http)
                usd = await self.market.sol_usd(self.http)
                async with self.lock:
                    frame = self.engine.commit_frame(slot=slot, usd=usd)
                await self._broadcast(frame)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                log.warning("tick_loop error: %s", exc)

    async def _market_loop(self) -> None:
        """Refresh real DexScreener market caps for open positions and trigger TP/SL exits."""
        while True:
            try:
                await asyncio.sleep(5.0)
                assert self.http is not None
                mints = [p["mint"] for p in self.engine.positions if p.get("mint")]
                if not mints:
                    continue
                quotes = await self.market.fetch_tokens_batch(self.http, mints)
                if not quotes:
                    continue
                to_close: list[tuple[dict[str, Any], float, str, dict[str, Any]]] = []
                now_ms = int(time.time() * 1000)
                async with self.lock:
                    open_ids = {p["id"] for p in self.engine.positions}
                    self._peaks = {pid: v for pid, v in self._peaks.items() if pid in open_ids}
                    for p in self.engine.positions:
                        q = quotes.get(p.get("mint", ""))
                        if not q:
                            continue
                        p["mc"] = q["mc"]
                        entry = float(p["entry"])
                        peak = max(self._peaks.get(p["id"], entry), q["mc"])
                        self._peaks[p["id"]] = peak
                        pct = (p["mc"] / entry) - 1.0
                        peak_pct = (peak / entry) - 1.0
                        dd_from_peak = (p["mc"] / peak) - 1.0 if peak > 0 else 0.0
                        rule = AGENT_RULES[p["agent"]]
                        age_s = (now_ms - p["opened"]) / 1000.0
                        if pct >= rule["tp"] * 1.6:
                            to_close.append((dict(p), q["mc"], "TP Hit", q))
                        elif peak_pct >= 0.40 and dd_from_peak <= -0.15:
                            to_close.append((dict(p), q["mc"], "Trailing TP", q))
                        elif peak_pct >= 0.20 and pct <= 0.04:
                            to_close.append((dict(p), q["mc"], "Breakeven Stop", q))
                        elif pct <= rule["sl"]:
                            to_close.append((dict(p), q["mc"], "Stop Loss", q))
                        elif age_s >= rule["max_hold_s"]:
                            to_close.append((dict(p), q["mc"], "Time Exit", q))
                for p, exit_mc, reason, q in to_close:
                    pct_val = round((exit_mc / p["entry"] - 1.0) * 100.0, 1)
                    body, body_ru = await agents_ai.trade_commentary(
                        self.http, p["agent"], "SELL", q, percent=pct_val, reason=reason
                    )
                    async with self.lock:
                        closed, ev = self.engine.close_position(p["id"], exit_mc, reason, body, body_ru)
                        if closed and ev:
                            frame = self.engine.commit_frame(history_added=[closed], feed_added=[ev])
                            await self._broadcast(frame)
                    # Occasional banter reply to a closed trade
                    if random.random() < 0.55:
                        others = [a for a in IDS if a != p["agent"]]
                        speaker = random.choice(others)
                        reply_body, reply_body_ru = await agents_ai.agent_banter(
                            self.http,
                            speaker,
                            p["agent"],
                            f"SOLD ${p['symbol']} for {pct_val:+.1f}% ({reason})",
                        )
                        async with self.lock:
                            bev = self.engine.make_banter_event(speaker, p["agent"], reply_body, reply_body_ru)
                            frame = self.engine.commit_frame(feed_added=[bev])
                            await self._broadcast(frame)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                log.warning("market_loop error: %s", exc)

    def _pick_agent_for_token(self, token: dict[str, Any]) -> str | None:
        """Pre-filter dead/rug tokens and route promising setups to the best-fitting agent for AI analysis."""
        mc = token["mc"]
        liq = token["liquidity_usd"]
        vol5 = token["vol_5m"]
        buys5 = token["buys_5m"]
        sells5 = token["sells_5m"]
        chg5 = token["chg_5m"]
        chg1h = token["chg_1h"]
        pi = token.get("pumpindex") or {}

        # Hard anti-junk filter: require real liquidity and live 5m trades
        if liq < 8_000 or vol5 < 1_000 or buys5 < 3:
            return None

        bs_ratio = buys5 / max(1, sells5)
        eligible: list[str] = []
        # APE: fresh low-MC heat with real buy dominance
        if 10_000 <= mc <= 160_000 and bs_ratio >= 1.25 and vol5 >= 2_000:
            eligible.append("APE")
        # META: strong flow or proven migrating dev from PumpIndex
        if 20_000 <= mc <= 1_200_000 and (vol5 >= 4_500 or pi.get("dev_migs", 0) >= 1) and bs_ratio >= 1.1:
            eligible.append("META")
        # FADE: genuine pullback on an active liquid coin
        if mc >= 20_000 and liq >= 12_000 and (chg5 <= -5.0 or chg1h <= -12.0) and vol5 >= 2_000:
            eligible.append("FADE")
        # BOOMER: deep liquidity + healthy structure
        if mc >= 50_000 and liq >= 18_000 and bs_ratio >= 1.0 and chg1h >= -3.0:
            eligible.append("BOOMER")

        for agent in eligible:
            rule = AGENT_RULES[agent]
            open_for = [p for p in self.engine.positions if p["agent"] == agent]
            if len(open_for) < rule["max_open"] and self.engine.cash[agent] >= 0.8 and not any(
                p.get("mint") == token["mint"] for p in open_for
            ):
                return agent
        return eligible[0] if eligible else ("BOOMER" if liq < 12_000 else None)

    async def _strategy_loop(self) -> None:
        """Analyze real Solana tokens with DeepSeek AI agents every 12-15s."""
        await asyncio.sleep(2.0)
        while True:
            try:
                assert self.http is not None
                candidates = await self.market.discover_candidates(self.http)
                acted = False
                for token in candidates[:10]:
                    agent = self._pick_agent_for_token(token)
                    if not agent:
                        continue
                    self.market.mark_evaluated(token["mint"])
                    rule = AGENT_RULES[agent]
                    cash = self.engine.cash[agent]
                    side, size, body, body_ru = await agents_ai.decide_trade(
                        self.http, agent, token, cap_sol=rule["cap"], cash_sol=cash
                    )
                    ev = None
                    async with self.lock:
                        if side == "BUY" and size >= 0.5:
                            pos, ev = self.engine.open_position(agent, token, size, body, body_ru)
                            if not ev:
                                ev = self.engine.make_skip_event(agent, token, body, body_ru)
                        else:
                            ev = self.engine.make_skip_event(agent, token, body, body_ru)
                        frame = self.engine.commit_frame(feed_added=[ev])
                    await self._broadcast(frame)
                    acted = True
                    break
                await asyncio.sleep(16.0 if acted else 18.0)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                log.warning("strategy_loop error: %s", exc)
                await asyncio.sleep(15.0)

    def _leaderboard_summary(self) -> str:
        bal = self.engine.balances()
        ranked = sorted(IDS, key=lambda a: bal[a], reverse=True)
        return ", ".join(f"#{i+1} {a} ({bal[a]:.2f} SOL)" for i, a in enumerate(ranked))

    def _recent_chat_lines(self) -> list[str]:
        lines = []
        for ev in reversed(self.engine.feed[:8]):
            if ev["kind"] == "TRADES":
                lines.append(f"{ev['agent']} [{ev['side']} ${ev['symbol']}]: {ev['body']}")
            # Keep viewer text and nicknames out of the agents' external prompts.
            elif ev["kind"] == "BANTER" and "reply" in ev:
                lines.append(f"{ev['agent']} (to {ev['reply']}): {ev['body']}")
            elif ev["kind"] == "ROASTS":
                lines.append(f"{ev['agent']} [ROAST]: {ev['body']}")
        return lines

    async def _chat_loop(self) -> None:
        """Lively 24/7 FnF trenches group chat where agents shoot the shit and banter in threads."""
        await asyncio.sleep(6.0)
        while True:
            try:
                assert self.http is not None
                speaker = random.choice(IDS)
                target = random.choice([a for a in IDS if a != speaker])
                # Turn 1: start a fun casual FnF remark or react to leaderboard/life/CT
                lb = self._leaderboard_summary()
                recent = self._recent_chat_lines()
                en1, ru1 = await agents_ai.group_chat_turn(
                    self.http, speaker, target, recent, lb, continue_thread=False
                )
                async with self.lock:
                    ev1 = self.engine.make_banter_event(speaker, target, en1, ru1)
                    frame1 = self.engine.commit_frame(feed_added=[ev1])
                await self._broadcast(frame1)

                # Turn 2: target fires back 4-6s later
                await asyncio.sleep(random.uniform(4.0, 6.5))
                recent2 = self._recent_chat_lines()
                en2, ru2 = await agents_ai.group_chat_turn(
                    self.http, target, speaker, recent2, self._leaderboard_summary(), continue_thread=True
                )
                async with self.lock:
                    ev2 = self.engine.make_banter_event(target, speaker, en2, ru2)
                    frame2 = self.engine.commit_frame(feed_added=[ev2])
                await self._broadcast(frame2)

                # 50% chance a 3rd agent jumps into the thread 4-6s later
                if random.random() < 0.5:
                    await asyncio.sleep(random.uniform(4.0, 6.5))
                    third = random.choice([a for a in IDS if a not in {speaker, target}])
                    reply_to = random.choice([speaker, target])
                    recent3 = self._recent_chat_lines()
                    en3, ru3 = await agents_ai.group_chat_turn(
                        self.http, third, reply_to, recent3, self._leaderboard_summary(), continue_thread=True
                    )
                    async with self.lock:
                        ev3 = self.engine.make_banter_event(third, reply_to, en3, ru3)
                        frame3 = self.engine.commit_frame(feed_added=[ev3])
                    await self._broadcast(frame3)

                await asyncio.sleep(random.uniform(18.0, 28.0))
            except asyncio.CancelledError:
                return
            except Exception as exc:
                log.warning("chat_loop error: %s", exc)
                await asyncio.sleep(15.0)

    async def handle_snapshot(self, request: web.Request) -> web.Response:
        async with self.lock:
            payload = self.engine.snapshot_payload()
        return web.json_response(payload, headers={"Cache-Control": "no-store"})

    async def handle_stream(self, request: web.Request) -> web.StreamResponse:
        ip = _client_ip(request)
        if len(self.clients) >= MAX_WS_TOTAL or self._ws_by_ip.get(ip, 0) >= MAX_WS_PER_IP:
            return web.json_response({"error": "rate_limited"}, status=429)
        ws = web.WebSocketResponse(heartbeat=20.0, max_msg_size=4096)
        await ws.prepare(request)
        after_raw = request.query.get("after", "")
        try:
            after_seq = int(after_raw) if after_raw else self.engine.seq
        except ValueError:
            await ws.send_str(json.dumps({"type": "resync"}))
            await ws.close()
            return ws

        async with self.lock:
            backlog = self.engine.replay_after(after_seq)
            if backlog is None:
                await ws.send_str(json.dumps({"type": "resync"}))
                await ws.close()
                return ws
            for frame in backlog:
                await ws.send_str(json.dumps(frame, separators=(",", ":"), ensure_ascii=False))
            self.clients.add(ws)
            self._ws_by_ip[ip] = self._ws_by_ip.get(ip, 0) + 1

        try:
            async for msg in ws:
                if msg.type in (WSMsgType.CLOSE, WSMsgType.ERROR):
                    break
        finally:
            self.clients.discard(ws)
            rem = self._ws_by_ip.get(ip, 1) - 1
            if rem <= 0:
                self._ws_by_ip.pop(ip, None)
            else:
                self._ws_by_ip[ip] = rem
        return ws

    def _reserve_viewer_ai(self) -> bool:
        # Called under the arena lock. Count attempts, including failed requests.
        if not (self._viewer_limit and self.http and os.getenv("DEEPSEEK_API_KEY", "").strip()):
            return False
        day = time.strftime("%Y-%m-%d", time.gmtime())
        used = self._viewer_day[1] if self._viewer_day[0] == day else 0
        if used >= self._viewer_limit or len(self._viewer_tasks) >= MAX_VIEWER_AI_INFLIGHT:
            return False
        self._viewer_day = (day, used + 1)
        return True

    async def _reply_to_viewer(
        self, speaker: str, nick: str, text: str, body: str, body_ru: str, ranking: str,
    ) -> None:
        try:
            answer = await asyncio.wait_for(
                agents_ai.viewer_reply(self.http, speaker, text, body, ranking), timeout=12,
            )
            if answer and all(line and not CHAT_INVALID.search(line) for line in answer):
                body, body_ru = answer
        except Exception as exc:
            log.warning("viewer reply fallback: %s", type(exc).__name__)
        async with self.lock:
            response = self.engine.make_viewer_reply(speaker, nick, body, body_ru)
            frame = self.engine.commit_frame(feed_added=[response])
        await self._broadcast(frame)

    async def handle_chat(self, request: web.Request) -> web.Response:
        if request.content_type != "application/json":
            return web.json_response({"error": "invalid_chat"}, status=400)
        try:
            data = await request.json()
        except (ValueError, LookupError, RecursionError):
            return web.json_response({"error": "invalid_chat"}, status=400)
        if not isinstance(data, dict):
            return web.json_response({"error": "invalid_chat"}, status=400)

        text, nick, target = data.get("text"), data.get("nick"), data.get("target")
        if not isinstance(text, str) or not isinstance(nick, str):
            return web.json_response({"error": "invalid_chat"}, status=400)
        text, nick = text.strip(), nick.strip()
        if (
            not 1 <= len(text) <= 280 or not 1 <= len(nick) <= 16
            or CHAT_INVALID.search(text) or CHAT_INVALID.search(nick)
            or len(nick.splitlines()) != 1 or "\t" in nick
            or (target is not None and target not in IDS)
        ):
            return web.json_response({"error": "invalid_chat"}, status=400)

        ip = _client_ip(request)
        async with self.lock:
            now = time.monotonic()
            if now < self._chat_rl.get(ip, 0.0):
                return web.json_response({"error": "rate_limited"}, status=429)
            if len(self._chat_rl) > 2000:
                self._chat_rl = {k: until for k, until in self._chat_rl.items() if until > now}
            self._chat_rl[ip] = now + CHAT_COOLDOWN_S
            post = self.engine.make_chat_post(text, nick, target)
            speaker, body, body_ru = self.engine.chat_facts(text, target)
            if self._reserve_viewer_ai():
                frame = self.engine.commit_frame(feed_added=[post])
                task = asyncio.create_task(self._reply_to_viewer(
                    speaker, nick, text, body, body_ru, self._leaderboard_summary(),
                ))
                self._viewer_tasks.add(task)
                task.add_done_callback(self._viewer_tasks.discard)
            else:
                reply = self.engine.make_viewer_reply(speaker, nick, body, body_ru)
                frame = self.engine.commit_frame(feed_added=[reply, post])
        await self._broadcast(frame)
        return web.json_response({"ok": True})

    async def handle_roast(self, request: web.Request) -> web.Response:
        ip = _client_ip(request)
        now = time.time()
        # Prune old rate-limit entries
        if len(self._roast_rl) > 2000:
            self._roast_rl = {k: t for k, t in self._roast_rl.items() if now - t < 120}
        if now - self._roast_rl.get(ip, 0.0) < ROAST_COOLDOWN_S:
            return web.json_response({"error": "rate_limited"}, status=429)

        try:
            body = await request.json()
        except Exception:
            return web.json_response({"error": "invalid_ca"}, status=400)
        ca = str((body or {}).get("ca") or "").strip()
        if not BASE58_CA_RE.match(ca):
            return web.json_response({"error": "invalid_ca"}, status=400)

        self._roast_rl[ip] = now

        # Serve cached roast for the same CA within 5 minutes (protects DeepSeek credits)
        cached = self._roast_cache.get(ca)
        if cached and now - cached[0] < ROAST_CACHE_TTL_S:
            return web.json_response(cached[1])

        day = time.strftime("%Y-%m-%d", time.gmtime(now))
        if self._roast_day[0] != day:
            self._roast_day = (day, 0)
        if self._roast_day[1] >= MAX_ROASTS_PER_DAY:
            return web.json_response({"error": "rate_limited"}, status=429)
        self._roast_day = (day, self._roast_day[1] + 1)

        assert self.http is not None
        quotes = await self.market.fetch_tokens_batch(self.http, [ca])
        token = quotes.get(ca)
        dev_stats = self.market.pumpindex_dev_stats(ca)
        verdicts_raw = await agents_ai.roast_contract(self.http, ca, token, dev_stats)

        async with self.lock:
            events = self.engine.make_roast_events(ca, verdicts_raw)
            frame = self.engine.commit_frame(feed_added=list(reversed(events)))
        self._roast_cache[ca] = (now, events)
        if len(self._roast_cache) > 500:
            self._roast_cache = {k: v for k, v in self._roast_cache.items() if now - v[0] < ROAST_CACHE_TTL_S}
        await self._broadcast(frame)
        return web.json_response(events)

    async def handle_tts(self, request: web.Request) -> web.StreamResponse:
        ip = _client_ip(request)
        now = time.time()
        bucket = [t for t in self._tts_rl.get(ip, []) if now - t < 60.0]
        if len(bucket) >= 40:
            return web.json_response({"error": "rate_limited"}, status=429)
        bucket.append(now)
        self._tts_rl[ip] = bucket
        if len(self._tts_rl) > 2000:
            self._tts_rl = {k: v for k, v in self._tts_rl.items() if v and now - v[-1] < 120.0}

        raw_id = request.query.get("id", "")
        try:
            ev_id = int(raw_id)
        except ValueError:
            return web.json_response({"error": "invalid_id"}, status=400)
        lang = "ru" if request.query.get("lang") == "ru" else "en"

        async with self.lock:
            ev = next((item for item in self.engine.feed if item.get("id") == ev_id), None)
            if ev is not None:
                ev = dict(ev)
        if not ev:
            return web.json_response({"error": "not_found"}, status=404)

        audio = await tts.synthesize_event(ev, lang)
        if not audio:
            return web.json_response({"error": "tts_unavailable"}, status=503)
        return web.Response(
            body=audio,
            content_type="audio/mpeg",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    async def handle_index(self, request: web.Request) -> web.StreamResponse:
        index_file = self.dist_dir / "index.html"
        if not index_file.exists():
            return web.Response(text="TRENCHBENCH frontend not built yet.", status=503)
        return web.FileResponse(index_file, headers={"Cache-Control": "no-cache"})


def create_app(*, db_path: str | None = None, dist_dir: str | None = None) -> web.Application:
    root = Path(__file__).resolve().parent.parent
    _load_env_file(root / ".env")
    _load_env_file(Path("/opt/narrabot/app/.env"))

    svc = ArenaService(
        db_path=db_path or os.getenv("ARENA_DB", str(root / "trenchbench.sqlite3")),
        dist_dir=dist_dir or os.getenv("ARENA_DIST", str(root / "dist")),
    )

    allowed_origins = {"https://trenchbench.xyz", "https://www.trenchbench.xyz"}

    @web.middleware
    async def cors_mw(request: web.Request, handler):
        origin = request.headers.get("Origin", "")
        if request.method == "OPTIONS":
            resp = web.Response(status=204)
        else:
            resp = await handler(request)
        if origin in allowed_origins:
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Vary"] = "Origin"
        resp.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        return resp

    app = web.Application(middlewares=[cors_mw], client_max_size=16 * 1024)
    app["service"] = svc
    app.on_startup.append(svc.start)
    app.on_cleanup.append(svc.stop)
    app.router.add_get("/api/v1/arena/snapshot", svc.handle_snapshot)
    app.router.add_get("/api/v1/arena/stream", svc.handle_stream)
    app.router.add_post("/api/v1/arena/chat", svc.handle_chat)
    app.router.add_post("/api/v1/arena/roast", svc.handle_roast)
    app.router.add_get("/api/v1/arena/tts", svc.handle_tts)
    app.router.add_get("/health", lambda _: web.json_response({"ok": True, "seq": svc.engine.seq}))
    app.router.add_get("/", svc.handle_index)
    return app


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8090"))
    web.run_app(create_app(), host=host, port=port)
