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

# Hardcore trenches strategy parameters (aligned with src/agents.ts)
AGENT_RULES = {
    "APE": {"cap": 3.5, "max_open": 4, "tp": 0.45, "sl": -0.28, "max_hold_s": 900},
    "META": {"cap": 2.8, "max_open": 4, "tp": 0.35, "sl": -0.20, "max_hold_s": 1200},
    "BOOMER": {"cap": 1.8, "max_open": 3, "tp": 0.22, "sl": -0.12, "max_hold_s": 1800},
    "FADE": {"cap": 2.5, "max_open": 3, "tp": 0.30, "sl": -0.18, "max_hold_s": 1000},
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

        self.seq: int = 0
        self.last_time: int = 0
        self.slot: int = 482_768_000
        self.usd: float = 145.0
        self.next_pos_id: int = 1
        self.next_event_id: int = 1
        self.cash: dict[str, float] = {a: START_SOL for a in IDS}
        self.wins: dict[str, int] = {a: 0 for a in IDS}
        self.exits: dict[str, int] = {a: 0 for a in IDS}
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
            self.seq = int(meta["seq"])
            self.last_time = int(meta["last_time"])
            self.slot = int(meta.get("slot", self.slot))
            self.usd = float(meta.get("usd", self.usd))
            self.next_pos_id = int(meta["next_pos_id"])
            self.next_event_id = int(meta["next_event_id"])
            self.cash = {a: float(meta["cash"][a]) for a in IDS}
            self.wins = {a: int(meta["wins"][a]) for a in IDS}
            self.exits = {a: int(meta["exits"][a]) for a in IDS}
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
                for r in self.db.execute("SELECT time, values_json FROM arena_series ORDER BY time ASC").fetchall()
            ]
            if len(self.series) >= 2 and self.feed:
                # Ensure series endpoint matches last_time & balance
                bal = self.balances()
                if self.series[-1]["time"] != self.last_time:
                    self.series.append({"time": self.last_time, "values": bal})
                else:
                    self.series[-1]["values"] = bal
                return

        now = int(self._now_ms())
        self.seq = 1
        self.last_time = now
        self.next_pos_id = 1
        self.next_event_id = 2
        self.cash = {a: START_SOL for a in IDS}
        self.wins = {a: 0 for a in IDS}
        self.exits = {a: 0 for a in IDS}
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

    def _persist_all(self) -> None:
        meta = {
            "seq": self.seq,
            "last_time": self.last_time,
            "slot": self.slot,
            "usd": self.usd,
            "next_pos_id": self.next_pos_id,
            "next_event_id": self.next_event_id,
            "cash": self.cash,
            "wins": self.wins,
            "exits": self.exits,
        }
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO arena_state VALUES('meta', ?)", (json.dumps(meta),))
            self.db.execute("DELETE FROM arena_positions")
            for p in self.positions:
                self.db.execute("INSERT INTO arena_positions VALUES(?, ?)", (p["id"], json.dumps(p)))
            for h in self.history[:20]:
                self.db.execute("INSERT OR IGNORE INTO arena_history VALUES(?, ?, ?)", (h["id"], h["closed"], json.dumps(h)))
            for e in self.feed[:20]:
                self.db.execute("INSERT OR IGNORE INTO arena_feed VALUES(?, ?, ?)", (e["id"], e["time"], json.dumps(e)))
            for pt in self.series[-2:]:
                self.db.execute("INSERT OR REPLACE INTO arena_series VALUES(?, ?)", (pt["time"], json.dumps(pt["values"])))

    def balances(self) -> dict[str, float]:
        equity = {a: self.cash[a] for a in IDS}
        for p in self.positions:
            entry = float(p["entry"])
            mc = float(p["mc"])
            size = float(p["size"])
            equity[p["agent"]] += size * (mc / entry)
        return {a: max(0.01, round(equity[a], 4)) for a in IDS}

    def baseline(self) -> dict[str, float]:
        cutoff = self.last_time - 86_400_000
        for pt in self.series:
            if pt["time"] >= cutoff:
                return {a: max(0.01, float(pt["values"][a])) for a in IDS}
        return {a: START_SOL for a in IDS}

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
        agent_open = [p for p in self.positions if p["agent"] == agent]
        if len(agent_open) >= rule["max_open"]:
            return None, None
        if any(p.get("mint") == token["mint"] for p in agent_open):
            return None, None
        size = round(min(float(size_sol), rule["cap"], max(0.0, self.cash[agent] - 0.25)), 2)
        if size < 0.2:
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
