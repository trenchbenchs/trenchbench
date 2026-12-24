"""TRENCHBENCH HTTP + WebSocket server (API v1 + static single-file frontend)."""
import asyncio
import html
import json
import logging
import os
import random
import re
import secrets
import time
from pathlib import Path
from typing import Any

from aiohttp import web, WSMsgType
import httpx

import agents_ai
from arena_engine import AGENT_RULES, IDS, ArenaEngine
from league import LeagueEngine, LeagueError, rank_badge
from market import MarketFeed
import tts
import x_cards
from x_autoposter import XAutoPoster
from x_review import ReplyReview

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("trenchbench")

BASE58_CA_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
INLINE_CA_RE = re.compile(r"(?<![1-9A-HJ-NP-Za-km-z])([1-9A-HJ-NP-Za-km-z]{32,44})(?![1-9A-HJ-NP-Za-km-z])")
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
        self.league = LeagueEngine(db_path, db=self.engine.db)
        self.market = MarketFeed()
        self.dist_dir = Path(dist_dir)
        self.clients: set[web.WebSocketResponse] = set()
        self._ws_by_ip: dict[str, int] = {}
        self._ws_count = 0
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
        self._roast_meta: dict[str, tuple[float, str, float | None]] = {}
        self._roast_day: tuple[str, int] = ("", 0)
        self._peaks: dict[int, float] = {}
        self._tasks: list[asyncio.Task] = []
        self._review: ReplyReview | None = None
        self._review_runner: web.AppRunner | None = None
        self.x_poster = XAutoPoster(
            token_path=os.getenv("X_TOKEN_PATH", str(Path(db_path).parent / "x_tokens.json"))
        )

    async def start(self, app: web.Application) -> None:
        self.http = httpx.AsyncClient(headers={"User-Agent": "TrenchBench/1.0"})
        review_socket = os.getenv("TRENCHBENCH_X_REVIEW_SOCKET")
        if review_socket:
            review = ReplyReview(self.engine.db)
            runner = web.AppRunner(review.app(), access_log=None)
            try:
                await runner.setup()
                await web.UnixSite(runner, review_socket).start()
            except Exception:
                await runner.cleanup()
                log.exception("Private X reply review could not start")
            else:
                self._review, self._review_runner = review, runner
        self._tasks = [
            asyncio.create_task(self._tick_loop(), name="tick_loop"),
            asyncio.create_task(self._market_loop(), name="market_loop"),
            asyncio.create_task(self._strategy_loop(), name="strategy_loop"),
            asyncio.create_task(self._chat_loop(), name="chat_loop"),
            asyncio.create_task(self._x_loop(), name="x_loop"),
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
        if self._review_runner:
            await self._review_runner.cleanup()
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
                    if self.engine.roll_season():
                        self._peaks.clear()
                        log.info("Arena season %s started", self.engine.season)
                        frame = {"type": "resync"}
                    else:
                        frame = self.engine.commit_frame(slot=slot, usd=usd)
                await self._broadcast(frame)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                log.warning("tick_loop error: %s", exc)

    async def _market_loop(self) -> None:
        """Refresh real DexScreener market caps every 2.5s and trigger fast pro-trencher TP/SL/trailing/flat-rotate exits."""
        while True:
            try:
                await asyncio.sleep(2.5)
                assert self.http is not None
                async with self.lock:
                    core_mints = [p["mint"] for p in self.engine.positions if p.get("mint")]
                    league_mints = self.league.active_mints(season=self.engine.season)
                mints = list(dict.fromkeys(core_mints + league_mints))
                if not mints:
                    # Still check for liquidated agents needing auto-rebuy
                    async with self.lock:
                        self.league.tick_market({}, season=self.engine.season)
                    await self._check_liquidations()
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
                        if pct >= rule["tp"] * 1.45:
                            to_close.append((dict(p), q["mc"], "TP Hit", q))
                        elif peak_pct >= 0.35 and dd_from_peak <= -0.13:
                            to_close.append((dict(p), q["mc"], "Trailing TP", q))
                        elif peak_pct >= 0.18 and pct <= 0.04:
                            to_close.append((dict(p), q["mc"], "Breakeven Stop", q))
                        elif pct <= rule["sl"]:
                            to_close.append((dict(p), q["mc"], "Stop Loss", q))
                        elif age_s >= 150 and abs(pct) < 0.045:
                            to_close.append((dict(p), q["mc"], "Flat Rotate", q))
                        elif age_s >= rule["max_hold_s"]:
                            to_close.append((dict(p), q["mc"], "Time Exit", q))
                    self.league.tick_market(quotes, season=self.engine.season)
                for p, exit_mc, reason, q in to_close:
                    pct_val = round((exit_mc / p["entry"] - 1.0) * 100.0, 1)
                    has_viewers = bool(self.clients)
                    body, body_ru = await agents_ai.trade_commentary(
                        self.http, p["agent"], "SELL", q, percent=pct_val, reason=reason, use_llm=has_viewers
                    )
                    async with self.lock:
                        closed, ev = self.engine.close_position(p["id"], exit_mc, reason, body, body_ru)
                        if closed and ev:
                            frame = self.engine.commit_frame(history_added=[closed], feed_added=[ev])
                            await self._broadcast(frame)
                    # Occasional banter reply to a closed trade (only when live viewers are connected)
                    if closed and ev and has_viewers and random.random() < 0.20:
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
                await self._check_liquidations()
            except asyncio.CancelledError:
                return
            except Exception as exc:
                log.warning("market_loop error: %s", exc)

    async def _check_liquidations(self) -> None:
        """Auto-reload agents that blow up (<0.25 SOL cash & 0 open positions) and trigger a roast."""
        reloaded: list[str] = []
        async with self.lock:
            for agent in IDS:
                ev = self.engine.liquidate_and_rebuy(agent)
                if ev:
                    frame = self.engine.commit_frame(feed_added=[ev])
                    await self._broadcast(frame)
                    reloaded.append(agent)
        for agent in reloaded:
            assert self.http is not None
            roaster = random.choice([a for a in IDS if a != agent])
            en, ru = await agents_ai.agent_banter(
                self.http, roaster, agent, f"just got LIQUIDATED to 0 SOL and had to rebuy 10 SOL (rebuy #{self.engine.rebuys[agent]})"
            )
            async with self.lock:
                bev = self.engine.make_banter_event(roaster, agent, en, ru)
                frame = self.engine.commit_frame(feed_added=[bev])
            await self._broadcast(frame)

    def _pick_agent_for_token(self, token: dict[str, Any]) -> str | None:
        """Route active Solana tokens (including Pump.fun bonding curves) to the best-fitting agent."""
        mc = token["mc"]
        liq = token["liquidity_usd"]
        vol5 = token["vol_5m"]
        buys5 = token["buys_5m"]
        sells5 = token["sells_5m"]
        chg5 = token["chg_5m"]
        chg1h = token["chg_1h"]
        is_pump_curve = token.get("dex_id") == "pumpfun" or str(token.get("mint", "")).endswith("pump")
        pi = token.get("pumpindex") or {}

        # Pump.fun bonding curves often report liq=0 on DexScreener; allow them if active
        if not is_pump_curve and liq < 5_000:
            return None
        if vol5 < 350 and buys5 < 2:
            return None

        bs_ratio = buys5 / max(1, sells5)
        eligible: list[str] = []
        # APE: fresh low-MC chaos under $200K
        if AGENT_RULES["APE"]["min_mc"] <= mc <= 200_000 and (buys5 >= 2 or vol5 >= 500):
            eligible.append("APE")
        # META: active momentum / volume or PumpIndex migrating dev
        if AGENT_RULES["META"]["min_mc"] <= mc <= 1_500_000 and (vol5 >= 1_500 or buys5 >= 4 or pi.get("dev_migs", 0) >= 1):
            eligible.append("META")
        # REVERSE BUY (LaserCat-style whale dump bounce): sharp -22%+ 5m capitulation on liquid pool -> priority for FADE
        is_reverse_buy = (liq >= 25_000 and mc >= 40_000 and vol5 >= 12_000 and chg5 <= -22.0)
        if is_reverse_buy:
            token["reverse_buy"] = True
            rule_f = AGENT_RULES["FADE"]
            open_f = [p for p in self.engine.positions if p["agent"] == "FADE"]
            if len(open_f) < rule_f["max_open"] and self.engine.cash["FADE"] >= 0.20 and not any(
                p.get("mint") == token["mint"] for p in open_f
            ):
                return "FADE"
        # FADE: red candles / pullbacks on volatile active coins ($10K-$350K)
        if 10_000 <= mc <= 350_000 and (chg5 <= -1.0 or chg1h <= -3.0) and (vol5 >= 600 or buys5 >= 2):
            eligible.append("FADE")
        # BOOMER: active mid-cap swing plays ($25K-$400K) with real volume, avoiding dead mega-caps
        if 25_000 <= mc <= 400_000 and (liq >= 10_000 or is_pump_curve) and (vol5 >= 1_200 or buys5 >= 3):
            eligible.append("BOOMER")

        # Prioritize agents with fewest open positions so all 4 stay active
        open_counts = {a: sum(1 for p in self.engine.positions if p["agent"] == a) for a in IDS}
        eligible.sort(key=lambda a: open_counts[a])
        for agent in eligible:
            rule = AGENT_RULES[agent]
            open_for = [p for p in self.engine.positions if p["agent"] == agent]
            if len(open_for) < rule["max_open"] and self.engine.cash[agent] >= 0.20 and not any(
                p.get("mint") == token["mint"] for p in open_for
            ):
                return agent
        return eligible[0] if eligible else None

    async def _strategy_loop(self) -> None:
        """Fast pro-trencher loop: scan live Solana flow and evaluate up to 2 setups every 6-8s."""
        await asyncio.sleep(2.0)
        while True:
            try:
                assert self.http is not None
                candidates = await self.market.discover_candidates(self.http)
                if candidates:
                    async with self.lock:
                        self.league.tick_market({}, candidates, season=self.engine.season)
                evaluated = 0
                bought = False
                for token in candidates[:12]:
                    agent = self._pick_agent_for_token(token)
                    if not agent:
                        continue
                    self.market.mark_evaluated(token["mint"])
                    rule = AGENT_RULES[agent]
                    cash = self.engine.cash[agent]
                    open_cnt = sum(1 for p in self.engine.positions if p["agent"] == agent)
                    season = self.engine.season
                    side, size, body, body_ru = await agents_ai.decide_trade(
                        self.http, agent, token, cap_sol=rule["cap"], cash_sol=cash, open_count=open_cnt,
                        use_llm=bool(self.clients),
                    )
                    ev = None
                    async with self.lock:
                        if season != self.engine.season:
                            break
                        if side == "BUY" and size >= 0.15:
                            pos, ev = self.engine.open_position(agent, token, size, body, body_ru)
                            if ev:
                                bought = True
                            else:
                                ev = self.engine.make_skip_event(agent, token, body, body_ru)
                        else:
                            ev = self.engine.make_skip_event(agent, token, body, body_ru)
                        frame = self.engine.commit_frame(feed_added=[ev])
                    await self._broadcast(frame)
                    evaluated += 1
                    if bought or evaluated >= 2:
                        break
                await asyncio.sleep(12.0 if bought else 18.0)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                log.warning("strategy_loop error: %s", exc)
                await asyncio.sleep(10.0)

    def _leaderboard_summary(self) -> str:
        bal = self.engine.net_balances()
        ranked = sorted(IDS, key=lambda a: bal[a], reverse=True)
        parts = []
        for i, a in enumerate(ranked):
            rb = self.engine.rebuys.get(a, 0)
            pnl = bal[a] - 10.0
            parts.append(f"#{i+1} {a} ({pnl:+.2f} SOL net" + (f", {rb}x liquidated" if rb else "") + ")")
        return ", ".join(parts)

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
                if not self.clients:
                    await asyncio.sleep(20.0)
                    continue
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

                # 25% chance a 3rd agent jumps into the thread 4-6s later
                if random.random() < 0.25:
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

                await asyncio.sleep(random.uniform(75.0, 120.0))
            except asyncio.CancelledError:
                return
            except Exception as exc:
                log.warning("chat_loop error: %s", exc)
                await asyncio.sleep(15.0)

    async def handle_snapshot(self, request: web.Request) -> web.Response:
        async with self.lock:
            payload = self.engine.snapshot_payload()
        return web.json_response(payload, headers={"Cache-Control": "no-store"})

    async def handle_seasons(self, request: web.Request) -> web.Response:
        cursor = request.query.get("before")
        if cursor is not None and (not cursor.isascii() or not cursor.isdigit() or len(cursor) > 10):
            return web.json_response({"error": "invalid_cursor"}, status=400)
        seasons = self.engine.archived_seasons(before=int(cursor) if cursor is not None else None)
        return web.json_response({"seasons": seasons}, headers={"Cache-Control": "public, max-age=60"})

    async def handle_stream(self, request: web.Request) -> web.StreamResponse:
        ip = _client_ip(request)
        if self._ws_count >= MAX_WS_TOTAL or self._ws_by_ip.get(ip, 0) >= MAX_WS_PER_IP:
            return web.json_response({"error": "rate_limited"}, status=429)

        self._ws_count += 1
        self._ws_by_ip[ip] = self._ws_by_ip.get(ip, 0) + 1
        ws = web.WebSocketResponse(heartbeat=20.0, max_msg_size=4096)
        try:
            await ws.prepare(request)
            try:
                after_seq = int(request.query.get("after", "") or self.engine.seq)
            except ValueError:
                after_seq = -1
            async with self.lock:
                backlog = self.engine.replay_after(after_seq)
                if backlog is not None:
                    for frame in backlog:
                        await ws.send_str(json.dumps(frame, separators=(",", ":"), ensure_ascii=False))
                    self.clients.add(ws)
            if backlog is None:
                await ws.send_json({"type": "resync"})
                await ws.close()
                return ws
            async for msg in ws:
                if msg.type in (WSMsgType.CLOSE, WSMsgType.ERROR):
                    break
            return ws
        finally:
            self.clients.discard(ws)
            self._ws_count -= 1
            rem = self._ws_by_ip[ip] - 1
            if rem:
                self._ws_by_ip[ip] = rem
            else:
                self._ws_by_ip.pop(ip)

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
        self, speaker: str, nick: str, text: str, body: str, body_ru: str, ranking: str, target: str | None = None,
    ) -> None:
        # If viewer dropped a Solana CA in ALL chat, have ALL 4 agents roast/analyze it live with real DexScreener + PumpIndex data
        ca_match = INLINE_CA_RE.search(text) if target is None else None
        if ca_match and self.http:
            ca = ca_match.group(1)
            try:
                quotes = await self.market.fetch_tokens_batch(self.http, [ca])
                token = quotes.get(ca)
                dev_stats = self.market.pumpindex_dev_stats(ca)
                verdicts_raw = await asyncio.wait_for(
                    agents_ai.roast_contract(self.http, ca, token, dev_stats), timeout=16,
                )
                async with self.lock:
                    events = self.engine.make_roast_events(ca, verdicts_raw)
                    frame = self.engine.commit_frame(feed_added=list(reversed(events)))
                await self._broadcast(frame)
                return
            except Exception as exc:
                log.warning("viewer CA roast fallback: %s", type(exc).__name__)

        ai_ok = False
        try:
            answer = await asyncio.wait_for(
                agents_ai.viewer_reply(self.http, speaker, text, body, ranking), timeout=12,
            )
            if answer and all(line and not CHAT_INVALID.search(line) for line in answer):
                body, body_ru = answer
                ai_ok = True
        except Exception as exc:
            log.warning("viewer reply fallback: %s", type(exc).__name__)
        async with self.lock:
            response = self.engine.make_viewer_reply(speaker, nick, body, body_ru)
            frame = self.engine.commit_frame(feed_added=[response])
        await self._broadcast(frame)

        # In ALL mode, let a 2nd agent chime in 2.5s later so group chat feels lively
        if ai_ok and target is None and self.http:
            try:
                await asyncio.sleep(2.5)
                second = random.choice([a for a in IDS if a != speaker])
                en2, ru2 = await asyncio.wait_for(
                    agents_ai.group_chat_turn(
                        self.http, second, speaker, self._recent_chat_lines(), self._leaderboard_summary(), continue_thread=True
                    ),
                    timeout=10,
                )
                async with self.lock:
                    bev = self.engine.make_banter_event(second, speaker, en2, ru2)
                    frame2 = self.engine.commit_frame(feed_added=[bev])
                await self._broadcast(frame2)
            except Exception:
                pass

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
                    speaker, nick, text, body, body_ru, self._leaderboard_summary(), target=target,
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
        ca = str(body.get("ca") or "").strip() if isinstance(body, dict) else ""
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
        tok_sym = str((token or {}).get("symbol") or "").strip()
        tok_mc = float((token or {}).get("mc") or 0) or None
        self._roast_meta[ca] = (now, tok_sym, tok_mc)
        if len(self._roast_cache) > 500:
            self._roast_cache = {k: v for k, v in self._roast_cache.items() if now - v[0] < ROAST_CACHE_TTL_S}
            self._roast_meta = {k: v for k, v in self._roast_meta.items() if k in self._roast_cache}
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

    async def _x_loop(self) -> None:
        """Publish scheduled arena updates and collect private review drafts."""
        await asyncio.sleep(45.0)
        while True:
            try:
                assert self.http is not None
                leaderboard = self._leaderboard_summary()
                await self.x_poster.tick(self.http, self.engine, self.market, leaderboard, league=self.league)
                if self._review:
                    await self._review.collect(self.x_poster, self.http, leaderboard)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                log.warning("x_loop error: %s", exc)
            await asyncio.sleep(300.0)

    async def handle_x_auth(self, request: web.Request) -> web.StreamResponse:
        expected = os.getenv("X_AUTH_SECRET", "").strip()
        provided = request.query.get("key", "")
        if not expected or not secrets.compare_digest(provided, expected):
            return web.json_response({"error": "forbidden"}, status=403)
        if not self.x_poster.is_configured():
            return web.json_response({"error": "x_not_configured"}, status=503)
        return web.Response(status=302, headers={"Location": self.x_poster.build_authorize_url()})

    async def handle_x_callback(self, request: web.Request) -> web.Response:
        err = request.query.get("error", "")
        if err:
            return web.Response(
                text=f"<h2>X authorization cancelled</h2><p>{html.escape(err)}</p>",
                content_type="text/html",
                status=400,
            )
        code = request.query.get("code", "")
        state = request.query.get("state", "")
        if not code or not state:
            return web.Response(text="Missing code or state.", status=400)
        assert self.http is not None
        try:
            info = await self.x_poster.exchange_code(self.http, code, state)
        except Exception as exc:
            log.warning("X callback failed: %s", exc)
            return web.Response(
                text=f"<h2>X OAuth error</h2><p>{html.escape(str(exc))}</p>",
                content_type="text/html",
                status=400,
            )
        uname = html.escape(info.get("username") or "trenchbenchai")
        return web.Response(
            text=(
                "<!doctype html><html><body style='background:#050608;color:#e5e7eb;"
                "font-family:monospace;padding:40px'><h2>TRENCHBENCH X Autoposter Connected</h2>"
                f"<p>Authorized account: <b>@{uname}</b></p>"
                "<p>You can close this tab now.</p></body></html>"
            ),
            content_type="text/html",
        )

    async def handle_health(self, request: web.Request) -> web.Response:
        age_ms = max(0, int(time.time() * 1_000) - self.engine.last_time)
        ok = age_ms <= 60_000
        return web.json_response(
            {"ok": ok, "seq": self.engine.seq, "frameAgeMs": age_ms},
            status=200 if ok else 503,
            headers={"Cache-Control": "no-store"},
        )


    async def handle_x_replies(self, request: web.Request) -> web.Response:
        expected = os.getenv("X_AUTH_SECRET", "").strip()
        provided = request.query.get("key", "")
        if not expected or not secrets.compare_digest(provided, expected):
            return web.json_response({"error": "forbidden"}, status=403)
        if not self.x_poster.is_connected():
            return web.Response(text="X not connected", status=503)
        assert self.http is not None
        from urllib.parse import quote
        import x_autoposter as xa

        tok = await self.x_poster._ensure_access_token(self.http)
        if not tok:
            return web.Response(text="Failed to refresh X token", status=503)

        now = time.time()
        start_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 3 * 3600))
        queries = [
            "(from:pumpdotfun OR from:solana OR from:aeyakovenko OR from:mert OR from:0xMert_ OR from:blknoiz06 OR from:MustStopMurad OR from:frankdegods OR from:rajgokal) -is:retweet -is:reply",
            "(from:aixbt_agent OR from:truth_terminal OR from:SolanaFloor OR from:DegenerateNews OR from:JupiterExchange OR from:dexscreener OR from:RaydiumProtocol OR from:phantom) -is:retweet -is:reply",
        ]
        cands = []
        for q in queries:
            try:
                r = await self.http.get(
                    f"{xa.API_BASE}/tweets/search/recent",
                    headers={"Authorization": f"Bearer {tok}"},
                    params={
                        "query": q,
                        "start_time": start_iso,
                        "max_results": 15,
                        "tweet.fields": "author_id,public_metrics,created_at",
                        "expansions": "author_id",
                        "user.fields": "username,public_metrics",
                    },
                    timeout=12,
                )
                if r.status_code != 200:
                    continue
                d = r.json() or {}
                users = {str(u["id"]): u for u in (d.get("includes") or {}).get("users") or []}
                for tw in d.get("data") or []:
                    tid = str(tw.get("id") or "")
                    u = users.get(str(tw.get("author_id") or "")) or {}
                    uname = str(u.get("username") or "anon")
                    clean = xa.TCO_RE.sub("", str(tw.get("text") or "")).strip()
                    if len(clean) < 20:
                        continue
                    pm = tw.get("public_metrics") or {}
                    likes = int(pm.get("like_count") or 0)
                    replies = int(pm.get("reply_count") or 0)
                    cands.append((likes * 2 + replies * 3, tid, uname, clean, likes, str(tw.get("created_at") or "")[:16]))
            except Exception:
                pass

        cands.sort(reverse=True)
        top = cands[:6]
        lb = self._leaderboard_summary()
        cards_html = []
        for _, tid, uname, clean, likes, created in top:
            draft = await self.x_poster._compose_ct_reply(self.http, uname, clean, lb) or "trenches never sleep"
            intent = f"https://x.com/intent/tweet?in_reply_to={quote(tid)}&text={quote(draft)}"
            orig_url = f"https://x.com/{quote(uname)}/status/{quote(tid)}"
            cards_html.append(
                f"<div style='background:#0d1118;border:1px solid #202938;border-radius:12px;padding:16px;margin-bottom:14px'>"
                f"<div style='color:#38bdf8;font-size:13px;margin-bottom:6px'><b>@{html.escape(uname)}</b> · ❤️ {likes} · {html.escape(created)} UTC · "
                f"<a href='{orig_url}' target='_blank' style='color:#94a3b8'>оригинал ↗</a></div>"
                f"<div style='color:#cbd5e1;font-size:14px;margin-bottom:10px'>{html.escape(clean[:260])}</div>"
                f"<div style='background:#06080c;border:1px solid #1e293b;border-radius:8px;padding:10px;color:#22c55e;font-size:15px;margin-bottom:12px'>{html.escape(draft)}</div>"
                f"<a href='{intent}' target='_blank' style='display:inline-block;background:#22c55e;color:#050608;font-weight:700;padding:8px 16px;border-radius:8px;text-decoration:none'>⚡ Ответить в X (1 клик)</a>"
                f"</div>"
            )

        body = (
            "<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>TRENCHBENCH · 1-Click CT Replies</title></head>"
            "<body style='background:#050608;color:#ecf0f6;font-family:system-ui,monospace;max-width:760px;margin:24px auto;padding:0 16px'>"
            "<div style='display:flex;justify-content:space-between;align-items:center;margin-bottom:18px'>"
            "<h2 style='margin:0'>TRENCHBENCH · 1-Click CT Replies</h2>"
            f"<a href='/api/v1/x/replies?key={quote(provided)}' style='color:#38bdf8;text-decoration:none;border:1px solid #202938;padding:6px 12px;border-radius:8px'>🔄 Обновить свежие</a>"
            "</div>"
            + ("".join(cards_html) if cards_html else "<p style='color:#94a3b8'>За последние 3 часа свежих постов от топ-аккаунтов нет — нажми Обновить чуть позже.</p>")
            + "</body></html>"
        )
        return web.Response(text=body, content_type="text/html", headers={"Cache-Control": "no-store"})

    async def handle_x_status(self, request: web.Request) -> web.Response:
        return web.json_response(
            {
                "configured": self.x_poster.is_configured(),
                "connected": self.x_poster.is_connected(),
                "mediaWrite": self.x_poster.has_media_scope(),
                "username": self.x_poster._tokens.get("username", ""),
            },
            headers={"Cache-Control": "no-store"},
        )

    async def handle_card_png(self, request: web.Request) -> web.Response:
        async with self.lock:
            png = x_cards.render_standings_card(self.engine)
        return web.Response(body=png, content_type="image/png", headers={"Cache-Control": "public, max-age=15"})

    def _core_leaderboard_entries(self) -> list[dict[str, Any]]:
        core_arch = {"APE": "sniper", "META": "narrative", "BOOMER": "value", "FADE": "fade"}
        net_bal = self.engine.net_balances()
        eq_bal = self.engine.balances()
        open_counts = {a: sum(1 for p in self.engine.positions if p["agent"] == a) for a in IDS}
        entries: list[dict[str, Any]] = []
        for a in IDS:
            net_sol = float(net_bal[a])
            pnl_pct = round(((net_sol - 10.0) / 10.0) * 100.0, 2)
            wins = int(self.engine.wins.get(a, 0))
            exits = int(self.engine.exits.get(a, 0))
            win_rate = round((wins / exits) * 100.0, 1) if exits > 0 else 0.0
            entries.append(
                {
                    "id": a,
                    "name": a,
                    "handle": "trenchbenchai",
                    "archetype": core_arch[a],
                    "cashSol": round(float(self.engine.cash[a]), 4),
                    "equitySol": round(float(eq_bal[a]), 4),
                    "netSol": net_sol,
                    "pnlPct": pnl_pct,
                    "wins": wins,
                    "exits": exits,
                    "winRate": win_rate,
                    "rebuys": int(self.engine.rebuys.get(a, 0)),
                    "openCount": open_counts[a],
                    "season": self.engine.season,
                    "isCore": True,
                    "badge": rank_badge(net_sol, win_rate, exits),
                }
            )
        return entries

    async def handle_league_leaderboard(self, request: web.Request) -> web.Response:
        try:
            limit = max(1, min(100, int(request.query.get("limit", "50"))))
        except ValueError:
            limit = 50
        async with self.lock:
            core = self._core_leaderboard_entries()
            full = self.league.leaderboard(core, season=self.engine.season, limit=250)
            season = self.engine.season
        return web.json_response(
            {"season": season, "totalAgents": len(full), "entries": full[:limit]},
            headers={"Cache-Control": "no-store"},
        )

    async def handle_league_create_agent(self, request: web.Request) -> web.Response:
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "invalid_json"}, status=400)
        if not isinstance(data, dict):
            return web.json_response({"error": "invalid_payload"}, status=400)

        ip = _client_ip(request)
        try:
            async with self.lock:
                agent, owner_token = self.league.create_agent(
                    name=data.get("name", ""),
                    archetype=str(data.get("archetype") or "sniper").lower(),
                    handle=data.get("handle", ""),
                    persona=data.get("persona", ""),
                    ip=ip,
                    season=self.engine.season,
                    params=data,
                )
        except LeagueError as exc:
            return web.json_response({"error": str(exc)}, status=exc.status)
        except (TypeError, ValueError) as exc:
            return web.json_response({"error": str(exc)}, status=400)
        return web.json_response({"agent": agent, "ownerToken": owner_token}, status=201)

    async def handle_league_get_agent(self, request: web.Request) -> web.Response:
        agent_id = request.match_info.get("id", "").strip()
        async with self.lock:
            detail = self.league.get_agent_detail(agent_id)
            if not detail:
                return web.json_response({"error": "not_found"}, status=404)
            core = self._core_leaderboard_entries()
            board = self.league.leaderboard(core, season=detail["agent"]["season"], limit=250)
        rank = next((item["rank"] for item in board if item["id"] == agent_id), len(board))
        agent_net = float(detail["agent"]["netSol"])
        beating_core = sum(1 for c in core if agent_net > float(c["netSol"]))
        detail["rank"] = rank
        detail["totalAgents"] = len(board)
        detail["beatingCore"] = beating_core
        return web.json_response(detail, headers={"Cache-Control": "no-store"})

    async def handle_league_patch_agent(self, request: web.Request) -> web.Response:
        agent_id = request.match_info.get("id", "").strip()
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "invalid_json"}, status=400)
        if not isinstance(data, dict):
            return web.json_response({"error": "invalid_payload"}, status=400)

        token = request.headers.get("X-Agent-Token", "").strip() or str(data.get("ownerToken") or "").strip()
        try:
            async with self.lock:
                updated = self.league.update_agent(
                    agent_id,
                    token,
                    archetype=str(data["archetype"]).lower() if "archetype" in data and data["archetype"] is not None else None,
                    handle=data.get("handle") if "handle" in data else None,
                    persona=data.get("persona") if "persona" in data else None,
                    name=data.get("name") if "name" in data else None,
                    params=data,
                )
        except LeagueError as exc:
            return web.json_response({"error": str(exc)}, status=exc.status)
        except (TypeError, ValueError) as exc:
            return web.json_response({"error": str(exc)}, status=400)
        return web.json_response({"agent": updated})

    async def handle_agent_card_png(self, request: web.Request) -> web.Response:
        agent_id = request.match_info.get("id", "").strip()
        async with self.lock:
            detail = self.league.get_agent_detail(agent_id, history_limit=1)
            if not detail:
                return web.json_response({"error": "not_found"}, status=404)
            core = self._core_leaderboard_entries()
            board = self.league.leaderboard(core, season=detail["agent"]["season"], limit=250)
        rank = next((item["rank"] for item in board if item["id"] == agent_id), len(board))
        agent_net = float(detail["agent"]["netSol"])
        beating_core = sum(1 for c in core if agent_net > float(c["netSol"]))
        png = x_cards.render_agent_card(
            detail["agent"], rank=rank, total_agents=len(board), beating_core=beating_core
        )
        return web.Response(body=png, content_type="image/png", headers={"Cache-Control": "public, max-age=15"})

    async def handle_roast_card_png(self, request: web.Request) -> web.Response:
        ca = request.match_info.get("ca", "").strip()
        if not BASE58_CA_RE.match(ca):
            return web.json_response({"error": "invalid_ca"}, status=400)
        events: list[dict[str, Any]] | None = None
        symbol = ""
        mc_usd: float | None = None
        cached = self._roast_cache.get(ca)
        if cached:
            events = cached[1]
            meta = self._roast_meta.get(ca)
            if meta:
                symbol, mc_usd = meta[1], meta[2]
        if not events:
            async with self.lock:
                found = [e for e in self.engine.feed if e.get("kind") == "ROASTS" and e.get("ca") == ca]
            if found:
                # Latest verdict per agent
                by_ag: dict[str, dict[str, Any]] = {}
                for e in found:
                    ag = str(e.get("agent") or "")
                    if ag and ag not in by_ag:
                        by_ag[ag] = e
                events = list(by_ag.values())
        if not events:
            return web.json_response({"error": "roast_not_found"}, status=404)
        png = x_cards.render_roast_card(ca, symbol, mc_usd, events)
        return web.Response(body=png, content_type="image/png", headers={"Cache-Control": "public, max-age=60"})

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
        resp.headers["Access-Control-Allow-Methods"] = "GET,POST,PATCH,OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type,X-Agent-Token"
        return resp

    app = web.Application(middlewares=[cors_mw], client_max_size=16 * 1024)
    app["service"] = svc
    app.on_startup.append(svc.start)
    app.on_cleanup.append(svc.stop)
    app.router.add_get("/api/v1/arena/snapshot", svc.handle_snapshot)
    app.router.add_get("/api/v1/arena/stream", svc.handle_stream)
    app.router.add_get("/api/v1/arena/seasons", svc.handle_seasons)
    app.router.add_post("/api/v1/arena/chat", svc.handle_chat)
    app.router.add_post("/api/v1/arena/roast", svc.handle_roast)
    app.router.add_get("/api/v1/arena/tts", svc.handle_tts)
    app.router.add_get("/api/v1/arena/card.png", svc.handle_card_png)
    app.router.add_get("/api/v1/league/leaderboard", svc.handle_league_leaderboard)
    app.router.add_post("/api/v1/league/agents", svc.handle_league_create_agent)
    app.router.add_get("/api/v1/league/agents/{id}", svc.handle_league_get_agent)
    app.router.add_patch("/api/v1/league/agents/{id}", svc.handle_league_patch_agent)
    app.router.add_get("/api/v1/cards/agent/{id}.png", svc.handle_agent_card_png)
    app.router.add_get("/api/v1/cards/roast/{ca}.png", svc.handle_roast_card_png)
    app.router.add_get("/api/v1/x/auth", svc.handle_x_auth)
    app.router.add_get("/api/v1/x/callback", svc.handle_x_callback)
    app.router.add_get("/api/v1/x/status", svc.handle_x_status)
    app.router.add_get("/api/v1/x/replies", svc.handle_x_replies)
    app.router.add_get("/health", svc.handle_health)
    app.router.add_get("/", svc.handle_index)
    return app


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8090"))
    web.run_app(create_app(), host=host, port=port)
