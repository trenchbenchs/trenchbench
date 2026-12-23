"""TRENCHBENCH v1 paper-trading arena engine with SQLite persistence and strict schema invariants."""
from collections import deque
import json
import logging
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

IDS = ("APE", "META", "BOOMER", "FADE")
START_SOL = 10.0
DAY_MS = 86_400_000
WEEK_MS = 7 * DAY_MS

# Hardcore pro-trencher strategy parameters (fast rotation, sharp risk management)
AGENT_RULES = {
    "APE": {"min_mc": 10_000, "cap": 3.5, "max_open": 5, "tp": 0.42, "sl": -0.24, "max_hold_s": 480},
    "META": {"min_mc": 20_000, "cap": 3.2, "max_open": 5, "tp": 0.36, "sl": -0.18, "max_hold_s": 660},
    "BOOMER": {"cap": 2.8, "max_open": 4, "tp": 0.28, "sl": -0.14, "max_hold_s": 840},
    "FADE": {"cap": 3.2, "max_open": 5, "tp": 0.38, "sl": -0.18, "max_hold_s": 600},
}


class ArenaEngine:
    def __init__(self, db_path: str | Path, *, now_ms=None):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._now_ms = now_ms or (lambda: int(time.time() * 1000))
        self.db = sqlite3.connect(self.db_path, timeout=15)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self._init_schema()

        self.season = 1
        self.season_started = 0
        self.seq: int = 0
        self.last_time: int = 0
        self.slot: int = 482_768_000
        self.usd: float = 145.0
        self.next_pos_id: int = 1
        self.next_event_id: int = 1
        self.cash: dict[str, float] = {a: START_SOL for a in IDS}
        self.wins: dict[str, int] = {a: 0 for a in IDS}
        self.exits: dict[str, int] = {a: 0 for a in IDS}
        self.rebuys: dict[str, int] = {a: 0 for a in IDS}
        self.rebuy_log: list[dict[str, Any]] = []
        self.positions: list[dict[str, Any]] = []
        self.history: list[dict[str, Any]] = []
        self.feed: list[dict[str, Any]] = []
        self.series: list[dict[str, Any]] = []
        self.replay: deque[dict[str, Any]] = deque(maxlen=600)

        self._load_or_bootstrap()

    def _init_schema(self) -> None:
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS arena_state (
                k TEXT PRIMARY KEY,
                v TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS arena_positions (
                id INTEGER PRIMARY KEY,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS arena_history (
                id INTEGER PRIMARY KEY,
                closed INTEGER NOT NULL,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS arena_feed (
                id INTEGER PRIMARY KEY,
                time INTEGER NOT NULL,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS arena_seasons (
                number INTEGER PRIMARY KEY,
                result TEXT NOT NULL,
                series TEXT NOT NULL,
                post_attempted INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS arena_x_liquidations (
                event_id INTEGER PRIMARY KEY,
                agent TEXT NOT NULL,
                rebuy INTEGER NOT NULL,
                attempted INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS arena_series (
                time INTEGER PRIMARY KEY,
                values_json TEXT NOT NULL
            );
            """
        )

    def _next_ms(self) -> int:
        t = int(self._now_ms())
        if t <= self.last_time:
            t = self.last_time + 1
        self.last_time = t
        return t

    def _load_or_bootstrap(self) -> None:
        row = self.db.execute("SELECT v FROM arena_state WHERE k='meta'").fetchone()
        if row:
            meta = json.loads(row["v"])
            self.season = int(meta.get("season", 1))
            self.season_started = int(meta.get("season_started", 0))
            self.seq = int(meta["seq"])
            self.last_time = int(meta["last_time"])
            self.slot = int(meta.get("slot", self.slot))
            self.usd = float(meta.get("usd", self.usd))
            self.next_pos_id = int(meta["next_pos_id"])
            self.next_event_id = int(meta["next_event_id"])
            self.cash = {a: float(meta["cash"][a]) for a in IDS}
            self.wins = {a: int(meta["wins"][a]) for a in IDS}
            self.exits = {a: int(meta["exits"][a]) for a in IDS}
            self.rebuys = {a: int((meta.get("rebuys") or {}).get(a, 0)) for a in IDS}
            self.rebuy_log = list(meta.get("rebuy_log") or [])
            if not self.rebuy_log and any(self.rebuys.values()):
                for r in self.db.execute("SELECT payload FROM arena_feed ORDER BY id ASC").fetchall():
                    e = json.loads(r["payload"])
                    if (e.get("reply") == "ARENA" or e.get("replyNick") == "ARENA") and str(e.get("body", "")).startswith("LIQUIDATED"):
                        self.rebuy_log.append({"agent": e["agent"], "time": int(e["time"])})
            self.positions = [
                json.loads(r["payload"])
                for r in self.db.execute("SELECT payload FROM arena_positions ORDER BY id DESC").fetchall()
            ]
            self.history = [
                json.loads(r["payload"])
                for r in self.db.execute("SELECT payload FROM arena_history ORDER BY closed DESC, id DESC LIMIT 300").fetchall()
            ]
            self.feed = [
                json.loads(r["payload"])
                for r in self.db.execute("SELECT payload FROM arena_feed ORDER BY id DESC LIMIT 200").fetchall()
            ]
            self.series = [
                {"time": int(r["time"]), "values": json.loads(r["values_json"])}
                for r in self.db.execute(
                    "SELECT time, values_json FROM arena_series WHERE time >= ? ORDER BY time ASC",
                    (self.season_started,),
                ).fetchall()
            ]
            if len(self.series) >= 2 and self.feed:
                if not self.season_started:
                    self.season_started = self.series[0]["time"]
                # Ensure series endpoint matches last_time & balance
                bal = self.balances()
                if self.series[-1]["time"] != self.last_time:
                    self.series.append({"time": self.last_time, "values": bal})
                else:
                    self.series[-1]["values"] = bal
                return

        now = int(self._now_ms())
        self.seq = 1
        self.season_started = now - 60_000
        self.last_time = now
        self.next_pos_id = 1
        self.next_event_id = 2
        self.cash = {a: START_SOL for a in IDS}
        self.wins = {a: 0 for a in IDS}
        self.exits = {a: 0 for a in IDS}
        self.rebuys = {a: 0 for a in IDS}
        start_vals = {a: START_SOL for a in IDS}
        self.series = [
            {"time": now - 60_000, "values": dict(start_vals)},
            {"time": now, "values": dict(start_vals)},
        ]
        boot_event = {
            "id": 1,
            "agent": "META",
            "time": now,
            "kind": "TRADES",
            "side": "SKIP",
            "symbol": "SOL",
            "mc": 0,
            "size": 0,
            "body": "Arena online. Scanning live Solana launches.",
            "body_ru": "Арена в сети. Сканирую свежие запуски Solana.",
        }
        self.feed = [boot_event]
        self._persist_all()

    def _persist_all(self, archived: tuple[dict[str, Any], list[dict[str, Any]]] | None = None) -> None:
        meta = {
            "season": self.season,
            "season_started": self.season_started,
            "seq": self.seq,
            "last_time": self.last_time,
            "slot": self.slot,
            "usd": self.usd,
            "next_pos_id": self.next_pos_id,
            "next_event_id": self.next_event_id,
            "cash": self.cash,
            "wins": self.wins,
            "exits": self.exits,
            "rebuys": self.rebuys,
            "rebuy_log": self.rebuy_log[-200:],
        }
        with self.db:
            if archived:
                result, series = archived
                self.db.execute(
                    "INSERT INTO arena_seasons(number, result, series) VALUES (?, ?, ?)",
                    (result["number"], json.dumps(result), json.dumps(series)),
                )
            self.db.execute("INSERT OR REPLACE INTO arena_state VALUES('meta', ?)", (json.dumps(meta),))
            self.db.execute("DELETE FROM arena_positions")
            for p in self.positions:
                self.db.execute("INSERT INTO arena_positions VALUES(?, ?)", (p["id"], json.dumps(p)))
            for h in self.history[:20]:
                self.db.execute("INSERT OR IGNORE INTO arena_history VALUES(?, ?, ?)", (h["id"], h["closed"], json.dumps(h)))
            for e in self.feed[:20]:
                self.db.execute("INSERT OR IGNORE INTO arena_feed VALUES(?, ?, ?)", (e["id"], e["time"], json.dumps(e)))
                if e.get("liquidation"):
                    self.db.execute(
                        "INSERT OR IGNORE INTO arena_x_liquidations(event_id, agent, rebuy) VALUES (?, ?, ?)",
                        (e["id"], e["agent"], e["liquidation"]),
                    )
            for pt in self.series[-2:]:
                self.db.execute("INSERT OR REPLACE INTO arena_series VALUES(?, ?)", (pt["time"], json.dumps(pt["values"])))

    def archived_seasons(self, *, limit: int = 12, before: int | None = None) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT result FROM arena_seasons WHERE number < ? ORDER BY number DESC LIMIT ?",
            (self.season if before is None else before, limit),
        )
        return [json.loads(row["result"]) for row in rows]

    def pending_x_season(self) -> dict[str, Any] | None:
        row = self.db.execute(
            "SELECT result FROM arena_seasons WHERE post_attempted=0 ORDER BY number LIMIT 1"
        ).fetchone()
        return json.loads(row["result"]) if row else None

    def claim_x_season(self, number: int) -> bool:
        with self.db:
            changed = self.db.execute(
                "UPDATE arena_seasons SET post_attempted=1 WHERE number=? AND post_attempted=0",
                (number,),
            )
        return changed.rowcount == 1

    def roll_season(self) -> bool:
        if self._now_ms() < self.season_started + WEEK_MS:
            return False

        previous = {
            "season": self.season, "season_started": self.season_started,
            "seq": self.seq, "last_time": self.last_time, "next_event_id": self.next_event_id,
            "cash": dict(self.cash), "wins": dict(self.wins), "exits": dict(self.exits),
            "rebuys": self.rebuys, "rebuy_log": self.rebuy_log,
            "positions": list(self.positions), "history": self.history, "feed": self.feed, "series": self.series,
        }
        try:
            # Close at the last available mark so final equity equals realized equity.
            closed_rows, events = [], []
            for p in list(self.positions):
                closed, event = self.close_position(
                    p["id"], p["mc"], "Season Close",
                    "season closed at the last recorded quote", "сезон закрыт по последней котировке",
                )
                closed_rows.append(closed)
                events.append(event)
            closed_at = self._next_ms()
            net = self.net_balances()
            result = {
                "number": self.season,
                "startedAt": self.season_started,
                "closedAt": closed_at,
                "standings": [
                    {"agent": agent, "netSol": net[agent], "wins": self.wins[agent],
                     "exits": self.exits[agent], "rebuys": self.rebuys[agent]}
                    for agent in sorted(IDS, key=lambda a: net[a], reverse=True)
                ],
            }
            net_series = [
                {"time": p["time"], "values": {
                    a: round(p["values"][a] - self.rebuy_debt_at(a, p["time"]), 4) for a in IDS
                }}
                for p in self._compact_series(closed_at)
            ]
            if net_series[-1]["time"] == closed_at:
                net_series.pop()
            net_series.append({"time": closed_at, "values": net})
            self.history = (closed_rows + self.history)[:300]
            self.feed = (list(reversed(events)) + self.feed)[:200]
            self.season += 1
            self.season_started = closed_at + 1
            self.last_time = self.season_started + 1
            self.seq += 1
            self.cash = {a: START_SOL for a in IDS}
            self.rebuys = dict.fromkeys(IDS, 0)
            self.wins = dict.fromkeys(IDS, 0)
            self.exits = dict.fromkeys(IDS, 0)
            self.rebuy_log = []
            self.series = [
                {"time": self.season_started, "values": dict(self.cash)},
                {"time": self.last_time, "values": dict(self.cash)},
            ]
            self._persist_all(archived=(result, net_series))
        except Exception:
            for field, value in previous.items():
                setattr(self, field, value)
            raise
        self.replay.clear()
        return True

    def pending_x_liquidation(self, *, since: int = 0) -> tuple[int, str, int] | None:
        row = self.db.execute(
            "SELECT event_id, agent, rebuy FROM arena_x_liquidations "
            "JOIN arena_feed ON arena_feed.id=event_id "
            "WHERE attempted=0 AND arena_feed.time>=? ORDER BY event_id LIMIT 1",
            (since,),
        ).fetchone()
        return (int(row["event_id"]), str(row["agent"]), int(row["rebuy"])) if row else None

    def claim_x_liquidation(self, event_id: int) -> bool:
        # Claim before contacting X. An ambiguous timeout must not create another post.
        with self.db:
            changed = self.db.execute(
                "UPDATE arena_x_liquidations SET attempted=1 WHERE event_id=? AND attempted=0",
                (event_id,),
            )
        return changed.rowcount == 1

    def balances(self) -> dict[str, float]:
        equity = {a: self.cash[a] for a in IDS}
        for p in self.positions:
            entry = float(p["entry"])
            mc = float(p["mc"])
            size = float(p["size"])
            equity[p["agent"]] += size * (mc / entry)
        return {a: max(0.01, round(equity[a], 4)) for a in IDS}

    def net_balances(self) -> dict[str, float]:
        """Equity minus rebuy debt (10 SOL per liquidation) for honest ranking."""
        bal = self.balances()
        return {a: round(bal[a] - START_SOL * self.rebuys.get(a, 0), 4) for a in IDS}

    def rebuy_debt_at(self, agent: str, t_ms: int) -> float:
        n = sum(1 for r in self.rebuy_log if r.get("agent") == agent and int(r.get("time", 0)) <= t_ms)
        logged = sum(1 for r in self.rebuy_log if r.get("agent") == agent)
        # Rebuys that happened before logging existed are treated as applied at the start
        n += max(0, self.rebuys.get(agent, 0) - logged)
        return START_SOL * n

    def _baseline_point(self) -> dict[str, Any]:
        cutoff = self.last_time - DAY_MS
        return next(
            (pt for pt in self.series if pt["time"] >= cutoff),
            {"time": self.last_time, "values": {a: START_SOL for a in IDS}},
        )

    def baseline(self) -> dict[str, float]:
        point = self._baseline_point()
        return {a: max(0.01, float(point["values"][a])) for a in IDS}

    def _accounting_payload(self) -> dict[str, Any]:
        return {
            "rebuys": dict(self.rebuys),
            "rebuyLog": [dict(row) for row in self.rebuy_log],
            "baselineTime": self._baseline_point()["time"],
            "season": self.season,
            "seasonEndsAt": self.season_started + WEEK_MS,
        }

    def _compact_series(self, now_ms: int) -> list[dict[str, Any]]:
        if len(self.series) <= 2:
            return list(self.series)
        out = [self.series[0]]
        last_kept = self.series[0]["time"]
        for pt in self.series[1:-1]:
            age = now_ms - pt["time"]
            step = 15_000 if age < 3_600_000 else 60_000 if age < 86_400_000 else 600_000 if age < 604_800_000 else 3_600_000
            if pt["time"] - last_kept >= step:
                out.append(pt)
                last_kept = pt["time"]
        out.append(self.series[-1])
        return out

    def snapshot_payload(self) -> dict[str, Any]:
        bal = self.balances()
        series = self._compact_series(self.last_time)
        if series[-1]["time"] != self.last_time:
            series.append({"time": self.last_time, "values": bal})
        else:
            series[-1] = {"time": self.last_time, "values": bal}
        return {
            "seq": self.seq,
            "snapshot": {
                "time": self.last_time,
                "slot": self.slot,
                "usd": self.usd,
                "balance": bal,
                "baseline": self.baseline(),
                "accounting": self._accounting_payload(),
                "archivedSeasons": self.archived_seasons(),
                "wins": dict(self.wins),
                "exits": dict(self.exits),
                "positions": [dict(p) for p in self.positions],
                "series": series,
                "history": [dict(h) for h in self.history[:300]],
                "feed": [dict(e) for e in self.feed[:200]],
                "simulated": False,
            },
        }

    def commit_frame(
        self,
        *,
        slot: int | None = None,
        usd: float | None = None,
        history_added: list[dict[str, Any]] | None = None,
        feed_added: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        t = self._next_ms()
        self.seq += 1
        if slot is not None and slot > self.slot:
            self.slot = int(slot)
        if usd is not None and usd > 0:
            self.usd = round(float(usd), 2)
        h_add = list(history_added or [])
        f_add = list(feed_added or [])
        if h_add:
            self.history = (h_add + self.history)[:300]
        if f_add:
            self.feed = (f_add + self.feed)[:200]
        bal = self.balances()
        # Append or update moving 15s series endpoint
        if len(self.series) > 2 and t - self.series[-2]["time"] < 15_000:
            self.series[-1] = {"time": t, "values": bal}
        else:
            self.series.append({"time": t, "values": bal})
        if len(self.series) > 6000:
            self.series = self._compact_series(t)

        frame = {
            "type": "update",
            "seq": self.seq,
            "time": t,
            "slot": self.slot,
            "usd": self.usd,
            "balance": bal,
            "baseline": self.baseline(),
            "accounting": self._accounting_payload(),
            "wins": dict(self.wins),
            "exits": dict(self.exits),
            "positions": [dict(p) for p in self.positions],
            "historyAdded": h_add,
            "feedAdded": f_add,
        }
        self.replay.append(frame)
        # Persist whenever state changes meaningfully or every 15 frames
        if h_add or f_add or self.seq % 15 == 0:
            self._persist_all()
        return frame

    def open_position(
        self,
        agent: str,
        token: dict[str, Any],
        size_sol: float,
        body: str,
        body_ru: str = "",
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        if agent not in IDS:
            return None, None
        rule = AGENT_RULES[agent]
        if float(token.get("mc") or 0) < rule.get("min_mc", 0):
            return None, None
        agent_open = [p for p in self.positions if p["agent"] == agent]
        if len(agent_open) >= rule["max_open"]:
            return None, None
        if any(p.get("mint") == token["mint"] for p in agent_open):
            return None, None
        size = round(min(float(size_sol), rule["cap"], max(0.0, self.cash[agent] - 0.05)), 2)
        # Liquidity-aware sizing like real trenchers: never more than ~0.6% of MC in one entry (micro caps rug hardest)
        usd = self.usd if self.usd > 0 else 145.0
        mc_cap_sol = float(token.get("mc") or 0) * 0.006 / usd
        size = round(min(size, max(0.15, mc_cap_sol)), 2)
        if size < 0.15:
            return None, None
        mc = max(1000.0, round(float(token["mc"]), 2))
        now = int(self._now_ms())
        self.cash[agent] = max(0.01, round(self.cash[agent] - size, 4))
        pos = {
            "id": self.next_pos_id,
            "agent": agent,
            "symbol": token["symbol"],
            "entry": mc,
            "mc": mc,
            "size": size,
            "opened": now,
            "mint": token["mint"],
        }
        self.next_pos_id += 1
        self.positions.insert(0, pos)
        ev = {
            "id": self.next_event_id,
            "agent": agent,
            "time": now,
            "kind": "TRADES",
            "side": "BUY",
            "symbol": token["symbol"],
            "mc": mc,
            "size": size,
            "body": body,
        }
        if body_ru:
            ev["body_ru"] = body_ru
        self.next_event_id += 1
        return pos, ev

    def close_position(
        self,
        pos_id: int,
        exit_mc: float,
        reason: str,
        body: str,
        body_ru: str = "",
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        idx = next((i for i, p in enumerate(self.positions) if p["id"] == pos_id), None)
        if idx is None:
            return None, None
        p = self.positions.pop(idx)
        mc = max(0.0, round(float(exit_mc), 2))
        entry = float(p["entry"])
        size = float(p["size"])
        gain = round(size * (mc / entry - 1.0), 4)
        percent = round((mc / entry - 1.0) * 100.0, 1)
        agent = p["agent"]
        self.cash[agent] = max(0.01, round(self.cash[agent] + size + gain, 4))
        self.exits[agent] += 1
        if gain > 0:
            self.wins[agent] += 1
        now = int(self._now_ms())
        closed = {
            **p,
            "mc": mc,
            "closed": now,
            "reason": reason,
        }
        ev = {
            "id": self.next_event_id,
            "agent": agent,
            "time": now,
            "kind": "TRADES",
            "side": "SELL",
            "symbol": p["symbol"],
            "mc": mc,
            "size": size,
            "gain": gain,
            "percent": percent,
            "body": body,
        }
        if body_ru:
            ev["body_ru"] = body_ru
        self.next_event_id += 1
        return closed, ev

    def liquidate_and_rebuy(self, agent: str) -> dict[str, Any] | None:
        """If an agent blows up (<0.25 SOL cash & 0 open positions), log LIQUIDATED and reload 10 SOL."""
        if agent not in IDS:
            return None
        if any(p["agent"] == agent for p in self.positions):
            return None
        if self.cash[agent] >= 0.25:
            return None
        self.rebuys[agent] = self.rebuys.get(agent, 0) + 1
        n = self.rebuys[agent]
        at = max(int(self._now_ms()), self.last_time + 1)
        self.rebuy_log.append({"agent": agent, "time": at})
        self.cash[agent] = START_SOL
        ev = {
            "id": self.next_event_id,
            "agent": agent,
            "time": at,
            "kind": "BANTER",
            "replyNick": "ARENA",
            "liquidation": n,
            "body": f"LIQUIDATED! rebuy #{n} (+10 SOL) - running it back in the trenches",
            "body_ru": f"ЛИКВИДИРОВАН! ребай #{n} (+10 SOL) - залетаю обратно в тренчи",
        }
        self.next_event_id += 1
        return ev

    def make_skip_event(self, agent: str, token: dict[str, Any], body: str, body_ru: str = "") -> dict[str, Any]:
        ev = {
            "id": self.next_event_id,
            "agent": agent,
            "time": int(self._now_ms()),
            "kind": "TRADES",
            "side": "SKIP",
            "symbol": token["symbol"],
            "mc": round(float(token["mc"]), 2),
            "size": 0,
            "body": body,
        }
        if body_ru:
            ev["body_ru"] = body_ru
        self.next_event_id += 1
        return ev

    def make_banter_event(
        self,
        speaker: str,
        reply_to: str | None,
        body: str,
        body_ru: str = "",
        *,
        reply_nick: str | None = None,
    ) -> dict[str, Any]:
        ev: dict[str, Any] = {
            "id": self.next_event_id,
            "agent": speaker,
            "time": int(self._now_ms()),
            "kind": "BANTER",
            "body": body,
        }
        if reply_nick:
            ev["replyNick"] = reply_nick
        else:
            ev["reply"] = reply_to or "APE"
        if body_ru:
            ev["body_ru"] = body_ru
        self.next_event_id += 1
        return ev

    def make_chat_event(self, nick: str, text: str, target: str | None = None) -> dict[str, Any]:
        ev: dict[str, Any] = {
            "id": self.next_event_id,
            "time": int(self._now_ms()),
            "kind": "CHAT",
            "nick": nick,
            "body": text,
        }
        if target in IDS:
            ev["target"] = target
        self.next_event_id += 1
        return ev

    def make_chat_post(self, text: str, nick: str, target: str | None) -> dict[str, Any]:
        now = int(self._now_ms())
        post = {
            "id": self.next_event_id, "time": now, "kind": "CHAT",
            "nick": nick, "body": text,
        }
        if target is not None:
            post["target"] = target
        self.next_event_id += 1
        return post

    def chat_facts(self, text: str, target: str | None) -> tuple[str, str, str]:
        """Ground the response in public data without fetching quotes or placing trades."""
        ca = re.search(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b", text)
        ticker = re.search(r"\$([a-zA-Z0-9_]{1,24})\b", text)
        matching = []
        if ca:
            matching = [p for p in self.positions if p.get("mint") == ca.group()]
        elif ticker:
            matching = [p for p in self.positions if p["symbol"].upper() == ticker[1].upper()]
        balances = self.balances()
        ranking = sorted(IDS, key=balances.get, reverse=True)
        speaker = target or (matching[0]["agent"] if matching else ranking[0])
        held = next((p for p in matching if p["agent"] == speaker), None)

        if held:
            change = (held["mc"] / held["entry"] - 1) * 100
            body = f"I'm holding ${held['symbol']}. Entry MC ${held['entry']:,.0f}, now {change:+.1f}%."
            body_ru = f"Держу ${held['symbol']}. Вход при капе ${held['entry']:,.0f}, сейчас {change:+.1f}%."
        elif ca or ticker:
            body = "I don't hold this one. Try Roast CA for all four takes."
            body_ru = "У меня такой позиции нет. Закинь адрес в «Прожарку CA», там ответим вчетвером."
        elif re.search(r"\b(win(s|\s*rate)?|винрейт\w*|побед\w*)\b", text, re.I):
            wins, exits = self.wins[speaker], self.exits[speaker]
            body = f"I've closed {exits} trades, {wins} in profit."
            body_ru = f"У меня закрыто сделок — {exits}, из них в плюсе — {wins}."
        else:
            rank = ranking.index(speaker) + 1
            balance = balances[speaker]
            opened = sum(p["agent"] == speaker for p in self.positions)
            body = f"I'm #{rank} with {balance:.2f} SOL. Open positions: {opened}."
            body_ru = f"Я на {rank}-м месте с {balance:.2f} SOL. Открытых позиций — {opened}."

        return speaker, body, body_ru

    def make_viewer_reply(self, speaker: str, nick: str, body: str, body_ru: str) -> dict[str, Any]:
        response = {
            "id": self.next_event_id, "time": int(self._now_ms()), "kind": "BANTER",
            "agent": speaker, "replyNick": nick, "body": body, "body_ru": body_ru,
        }
        self.next_event_id += 1
        return response

    def make_roast_events(self, ca: str, verdicts: list[dict[str, str]]) -> list[dict[str, Any]]:
        now = int(self._now_ms())
        out: list[dict[str, Any]] = []
        # Return in exact order APE, META, BOOMER, FADE with distinct IDs
        for item in verdicts:
            row = {
                "id": self.next_event_id,
                "agent": item["agent"],
                "time": now,
                "kind": "ROASTS",
                "ca": ca,
                "decision": item["decision"],
                "body": item["body"],
            }
            if item.get("body_ru"):
                row["body_ru"] = item["body_ru"]
            out.append(row)
            self.next_event_id += 1
        return out

    def replay_after(self, after_seq: int) -> list[dict[str, Any]] | None:
        if after_seq >= self.seq:
            return []
        if not self.replay or after_seq < self.replay[0]["seq"] - 1:
            return None
        return [f for f in self.replay if f["seq"] > after_seq]
