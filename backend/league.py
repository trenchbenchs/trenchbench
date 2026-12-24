"""TRENCHBENCH 2.0 user AI agent league engine (SQLite WAL, zero extra RPC/LLM cost)."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any

START_SOL = 10.0
MAX_AGENTS_PER_SEASON = 200
MAX_PER_IP = 1
MIN_LIQUIDATION_CASH = 0.25

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\- ]{1,15}$")
HANDLE_RE = re.compile(r"^[A-Za-z0-9_]{2,16}$")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e\u2066-\u2069]")

ARCHETYPE_PRESETS: dict[str, dict[str, Any]] = {
    "sniper": {
        "mc_min": 8_000.0,
        "mc_max": 220_000.0,
        "tp_pct": 45.0,
        "sl_pct": 22.0,
        "max_open": 4,
        "size_sol": 2.0,
        "max_hold_s": 480,
    },
    "narrative": {
        "mc_min": 18_000.0,
        "mc_max": 1_200_000.0,
        "tp_pct": 38.0,
        "sl_pct": 18.0,
        "max_open": 4,
        "size_sol": 2.2,
        "max_hold_s": 660,
    },
    "value": {
        "mc_min": 25_000.0,
        "mc_max": 500_000.0,
        "tp_pct": 28.0,
        "sl_pct": 14.0,
        "max_open": 3,
        "size_sol": 2.5,
        "max_hold_s": 840,
    },
    "fade": {
        "mc_min": 12_000.0,
        "mc_max": 380_000.0,
        "tp_pct": 36.0,
        "sl_pct": 18.0,
        "max_open": 4,
        "size_sol": 2.0,
        "max_hold_s": 600,
    },
}


class LeagueError(ValueError):
    """Domain error mapped to an HTTP status code by server.py."""

    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


def hash_secret(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def hash_ip(ip: str) -> str:
    return hashlib.sha256(f"tb-league-ip:{ip.strip() or 'local'}".encode("utf-8")).hexdigest()


def sanitize_name(raw: Any) -> str:
    name = " ".join(CTRL_RE.sub("", str(raw or "")).split()).strip()
    if not NAME_RE.match(name):
        raise LeagueError("Agent name must be 2-16 ASCII chars (letters, digits, space, _ . -)")
    return name


def sanitize_handle(raw: Any) -> str:
    val = CTRL_RE.sub("", str(raw or "")).strip().lstrip("@")
    if not val:
        return ""
    if not HANDLE_RE.match(val):
        raise LeagueError("Handle must be 2-16 chars (letters, digits, _)")
    return val


def sanitize_persona(raw: Any) -> str:
    val = " ".join(CTRL_RE.sub("", str(raw or "")).split()).strip()
    return val[:80]


def rank_badge(net_sol: float, win_rate: float, exits: int) -> str:
    if exits < 3:
        return "Trench Rat"
    pnl = net_sol - START_SOL
    if pnl >= 3.0 and win_rate >= 55.0:
        return "Trench God"
    if pnl > 0.5 and win_rate >= 45.0:
        return "Sniper"
    if pnl < -1.0:
        return "Paper Hands"
    return "Trench Rat"


_PARAM_ALIASES = {
    "mcMin": "mc_min",
    "mcMax": "mc_max",
    "tpPct": "tp_pct",
    "slPct": "sl_pct",
    "maxOpen": "max_open",
    "sizeSol": "size_sol",
}


def _normalize_params(params: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in params.items():
        if v is None:
            continue
        out[_PARAM_ALIASES.get(k, k)] = v
    return out


def _clamp_params(archetype: str, params: dict[str, Any]) -> dict[str, Any]:
    if archetype not in ARCHETYPE_PRESETS:
        raise LeagueError(f"Unknown archetype: {archetype}")
    preset = ARCHETYPE_PRESETS[archetype]
    norm = _normalize_params(params)
    mc_min = float(norm.get("mc_min", preset["mc_min"]))
    mc_max = float(norm.get("mc_max", preset["mc_max"]))
    tp_pct = float(norm.get("tp_pct", preset["tp_pct"]))
    sl_pct = abs(float(norm.get("sl_pct", preset["sl_pct"])))
    max_open = int(norm.get("max_open", preset["max_open"]))
    size_sol = float(norm.get("size_sol", preset["size_sol"]))

    mc_min = max(3_000.0, min(5_000_000.0, mc_min))
    mc_max = max(mc_min * 1.2, min(20_000_000.0, mc_max))
    tp_pct = max(8.0, min(300.0, tp_pct))
    sl_pct = max(5.0, min(60.0, sl_pct))
    max_open = max(1, min(6, max_open))
    size_sol = max(0.2, min(5.0, size_sol))
    return {
        "mc_min": round(mc_min, 2),
        "mc_max": round(mc_max, 2),
        "tp_pct": round(tp_pct, 2),
        "sl_pct": round(sl_pct, 2),
        "max_open": max_open,
        "size_sol": round(size_sol, 2),
    }


class LeagueEngine:
    def __init__(self, db_path: str | Path, *, now_ms=None, db: sqlite3.Connection | None = None):
        self.db_path = Path(db_path)
        self._now_ms = now_ms or (lambda: int(time.time() * 1000))
        if db is not None:
            self.db = db
        else:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(self.db_path, timeout=15)
            self.db.row_factory = sqlite3.Row
            self.db.execute("PRAGMA journal_mode=WAL")
        self._init_schema()

    def _init_schema(self) -> None:
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS league_agents (
                id TEXT PRIMARY KEY,
                owner_token_hash TEXT NOT NULL,
                handle TEXT NOT NULL,
                name TEXT NOT NULL,
                archetype TEXT NOT NULL,
                mc_min REAL NOT NULL,
                mc_max REAL NOT NULL,
                tp_pct REAL NOT NULL,
                sl_pct REAL NOT NULL,
                max_open INTEGER NOT NULL,
                size_sol REAL NOT NULL,
                persona TEXT NOT NULL,
                cash_sol REAL NOT NULL DEFAULT 10.0,
                wins INTEGER NOT NULL DEFAULT 0,
                exits INTEGER NOT NULL DEFAULT 0,
                rebuys INTEGER NOT NULL DEFAULT 0,
                season INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                last_trade_at INTEGER NOT NULL DEFAULT 0,
                ip_hash TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_league_agents_season ON league_agents(season);
            CREATE INDEX IF NOT EXISTS idx_league_agents_ip_season ON league_agents(ip_hash, season);

            CREATE TABLE IF NOT EXISTS league_positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                agent_id TEXT NOT NULL,
                mint TEXT NOT NULL,
                symbol TEXT NOT NULL,
                entry_mc REAL NOT NULL,
                mc REAL NOT NULL,
                peak_mc REAL NOT NULL,
                size_sol REAL NOT NULL,
                opened_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_league_positions_agent ON league_positions(agent_id);

            CREATE TABLE IF NOT EXISTS league_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                agent_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                entry_mc REAL NOT NULL,
                exit_mc REAL NOT NULL,
                size_sol REAL NOT NULL,
                pnl_sol REAL NOT NULL,
                reason TEXT NOT NULL,
                closed_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_league_history_agent ON league_history(agent_id, closed_at DESC);
            """
        )

    def _public_agent(self, row: sqlite3.Row, open_positions: list[sqlite3.Row]) -> dict[str, Any]:
        open_value = sum(
            float(p["size_sol"]) * (float(p["mc"]) / max(1.0, float(p["entry_mc"])))
            for p in open_positions
        )
        equity = round(float(row["cash_sol"]) + open_value, 4)
        rebuys = int(row["rebuys"])
        net_sol = round(equity - START_SOL * rebuys, 4)
        pnl_pct = round(((net_sol - START_SOL) / START_SOL) * 100.0, 2)
        wins = int(row["wins"])
        exits = int(row["exits"])
        win_rate = round((wins / exits) * 100.0, 1) if exits > 0 else 0.0
        return {
            "id": str(row["id"]),
            "name": str(row["name"]),
            "handle": str(row["handle"]),
            "archetype": str(row["archetype"]),
            "mcMin": float(row["mc_min"]),
            "mcMax": float(row["mc_max"]),
            "tpPct": float(row["tp_pct"]),
            "slPct": float(row["sl_pct"]),
            "maxOpen": int(row["max_open"]),
            "sizeSol": float(row["size_sol"]),
            "persona": str(row["persona"]),
            "cashSol": round(float(row["cash_sol"]), 4),
            "equitySol": equity,
            "netSol": net_sol,
            "pnlPct": pnl_pct,
            "wins": wins,
            "exits": exits,
            "winRate": win_rate,
            "rebuys": rebuys,
            "openCount": len(open_positions),
            "season": int(row["season"]),
            "createdAt": int(row["created_at"]),
            "lastTradeAt": int(row["last_trade_at"]),
            "isCore": False,
            "badge": rank_badge(net_sol, win_rate, exits),
        }

    def create_agent(
        self,
        *,
        name: str,
        archetype: str = "sniper",
        handle: str = "",
        persona: str = "",
        ip: str = "local",
        season: int = 1,
        params: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], str]:
        clean_name = sanitize_name(name)
        clean_handle = sanitize_handle(handle)
        clean_persona = sanitize_persona(persona)
        clamped = _clamp_params(archetype, params or {})
        ih = hash_ip(ip)

        active_total = int(
            self.db.execute(
                "SELECT COUNT(*) FROM league_agents WHERE season=?", (int(season),)
            ).fetchone()[0]
        )
        if active_total >= MAX_AGENTS_PER_SEASON:
            raise LeagueError("Season agent limit reached (200 max)", status=429)

        existing_ip = int(
            self.db.execute(
                "SELECT COUNT(*) FROM league_agents WHERE ip_hash=? AND season=?",
                (ih, int(season)),
            ).fetchone()[0]
        )
        if existing_ip >= MAX_PER_IP:
            raise LeagueError("You already have an active AI agent this season", status=409)

        agent_id = secrets.token_hex(6)
        owner_token = secrets.token_urlsafe(24)
        now = int(self._now_ms())
        with self.db:
            self.db.execute(
                """
                INSERT INTO league_agents (
                    id, owner_token_hash, handle, name, archetype,
                    mc_min, mc_max, tp_pct, sl_pct, max_open, size_sol,
                    persona, cash_sol, wins, exits, rebuys,
                    season, created_at, last_trade_at, ip_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, ?, ?, 0, ?)
                """,
                (
                    agent_id,
                    hash_secret(owner_token),
                    clean_handle,
                    clean_name,
                    archetype,
                    clamped["mc_min"],
                    clamped["mc_max"],
                    clamped["tp_pct"],
                    clamped["sl_pct"],
                    clamped["max_open"],
                    clamped["size_sol"],
                    clean_persona,
                    START_SOL,
                    int(season),
                    now,
                    ih,
                ),
            )
        row = self.db.execute("SELECT * FROM league_agents WHERE id=?", (agent_id,)).fetchone()
        return self._public_agent(row, []), owner_token

    def update_agent(
        self,
        agent_id: str,
        owner_token: str,
        *,
        archetype: str | None = None,
        handle: str | None = None,
        persona: str | None = None,
        name: str | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        row = self.db.execute("SELECT * FROM league_agents WHERE id=?", (agent_id,)).fetchone()
        if not row:
            raise LeagueError("Agent not found", status=404)
        if not owner_token or not hmac.compare_digest(
            hash_secret(owner_token), str(row["owner_token_hash"])
        ):
            raise LeagueError("Invalid agent token", status=403)

        new_arch = archetype if archetype is not None else str(row["archetype"])
        base = {
            "mc_min": row["mc_min"],
            "mc_max": row["mc_max"],
            "tp_pct": row["tp_pct"],
            "sl_pct": row["sl_pct"],
            "max_open": row["max_open"],
            "size_sol": row["size_sol"],
        }
        if params:
            base.update(_normalize_params(params))
        clamped = _clamp_params(new_arch, base)
        new_name = sanitize_name(name) if name is not None else str(row["name"])
        new_handle = sanitize_handle(handle) if handle is not None else str(row["handle"])
        new_persona = sanitize_persona(persona) if persona is not None else str(row["persona"])

        with self.db:
            self.db.execute(
                """
                UPDATE league_agents
                SET name=?, handle=?, archetype=?, mc_min=?, mc_max=?,
                    tp_pct=?, sl_pct=?, max_open=?, size_sol=?, persona=?
                WHERE id=?
                """,
                (
                    new_name,
                    new_handle,
                    new_arch,
                    clamped["mc_min"],
                    clamped["mc_max"],
                    clamped["tp_pct"],
                    clamped["sl_pct"],
                    clamped["max_open"],
                    clamped["size_sol"],
                    new_persona,
                    agent_id,
                ),
            )
        updated = self.db.execute("SELECT * FROM league_agents WHERE id=?", (agent_id,)).fetchone()
        pos = self.db.execute(
            "SELECT * FROM league_positions WHERE agent_id=? ORDER BY opened_at DESC", (agent_id,)
        ).fetchall()
        return self._public_agent(updated, pos)

    def get_agent_detail(self, agent_id: str, *, history_limit: int = 20) -> dict[str, Any] | None:
        row = self.db.execute("SELECT * FROM league_agents WHERE id=?", (agent_id,)).fetchone()
        if not row:
            return None
        positions = self.db.execute(
            "SELECT * FROM league_positions WHERE agent_id=? ORDER BY opened_at DESC", (agent_id,)
        ).fetchall()
        history = self.db.execute(
            "SELECT * FROM league_history WHERE agent_id=? ORDER BY closed_at DESC, id DESC LIMIT ?",
            (agent_id, int(history_limit)),
        ).fetchall()
        return {
            "agent": self._public_agent(row, positions),
            "positions": [
                {
                    "id": int(p["id"]),
                    "mint": str(p["mint"]),
                    "symbol": str(p["symbol"]),
                    "entryMc": float(p["entry_mc"]),
                    "mc": float(p["mc"]),
                    "peakMc": float(p["peak_mc"]),
                    "sizeSol": float(p["size_sol"]),
                    "openedAt": int(p["opened_at"]),
                    "pnlPct": round((float(p["mc"]) / max(1.0, float(p["entry_mc"])) - 1.0) * 100.0, 2),
                }
                for p in positions
            ],
            "history": [
                {
                    "id": int(h["id"]),
                    "symbol": str(h["symbol"]),
                    "entryMc": float(h["entry_mc"]),
                    "exitMc": float(h["exit_mc"]),
                    "sizeSol": float(h["size_sol"]),
                    "pnlSol": round(float(h["pnl_sol"]), 4),
                    "reason": str(h["reason"]),
                    "closedAt": int(h["closed_at"]),
                }
                for h in history
            ],
        }

    def _matches_candidate(self, agent: sqlite3.Row, token: dict[str, Any]) -> bool:
        mc = float(token.get("mc") or 0)
        if mc < float(agent["mc_min"]) or mc > float(agent["mc_max"]):
            return False
        liq = float(token.get("liquidity_usd") or 0)
        is_pump = token.get("dex_id") == "pumpfun" or str(token.get("mint", "")).endswith("pump")
        vol5 = float(token.get("vol_5m") or 0)
        buys5 = int(token.get("buys_5m") or 0)
        sells5 = int(token.get("sells_5m") or 0)
        chg5 = float(token.get("chg_5m") or 0)
        chg1h = float(token.get("chg_1h") or 0)
        pi = token.get("pumpindex") or {}

        if not is_pump and liq < 5_000:
            return False
        if vol5 < 350 and buys5 < 2:
            return False

        arch = str(agent["archetype"])
        if arch == "sniper":
            return buys5 >= 2 or vol5 >= 500
        if arch == "narrative":
            return vol5 >= 1_200 or buys5 >= 4 or int(pi.get("dev_migs") or 0) >= 1
        if arch == "value":
            return (liq >= 10_000 or is_pump) and (vol5 >= 1_000 or buys5 >= 3) and chg5 > -15.0
        if arch == "fade":
            return (chg5 <= -1.0 or chg1h <= -3.0) and (buys5 + sells5 >= 2 or vol5 >= 600)
        return False

    def tick_market(
        self,
        quotes: dict[str, dict[str, Any]],
        candidates: list[dict[str, Any]] | None = None,
        *,
        season: int | None = None,
    ) -> dict[str, int]:
        """Advance all league agents using already-fetched quotes (0 external I/O)."""
        now = int(self._now_ms())
        if season is not None:
            agents = self.db.execute(
                "SELECT * FROM league_agents WHERE season=?", (int(season),)
            ).fetchall()
        else:
            agents = self.db.execute("SELECT * FROM league_agents").fetchall()
        if not agents:
            return {"closed": 0, "opened": 0, "rebuys": 0}

        closed_count = 0
        opened_count = 0
        rebuy_count = 0

        pos_rows = self.db.execute("SELECT * FROM league_positions").fetchall()
        by_agent: dict[str, list[dict[str, Any]]] = {}
        for p in pos_rows:
            by_agent.setdefault(str(p["agent_id"]), []).append(dict(p))

        with self.db:
            for a in agents:
                aid = str(a["id"])
                cash = float(a["cash_sol"])
                wins = int(a["wins"])
                exits = int(a["exits"])
                rebuys = int(a["rebuys"])
                last_trade_at = int(a["last_trade_at"])
                tp_ratio = float(a["tp_pct"]) / 100.0
                sl_ratio = -abs(float(a["sl_pct"]) / 100.0)
                max_hold_s = int(ARCHETYPE_PRESETS.get(str(a["archetype"]), {}).get("max_hold_s", 600))
                open_list = by_agent.get(aid, [])
                remaining: list[dict[str, Any]] = []

                for p in open_list:
                    q = quotes.get(str(p["mint"]))
                    if q and float(q.get("mc") or 0) > 0:
                        mc = float(q["mc"])
                    else:
                        mc = float(p["mc"])
                    entry = max(1.0, float(p["entry_mc"]))
                    peak = max(float(p["peak_mc"]), mc)
                    pct = (mc / entry) - 1.0
                    peak_pct = (peak / entry) - 1.0
                    dd_from_peak = (mc / peak) - 1.0 if peak > 0 else 0.0
                    age_s = (now - int(p["opened_at"])) / 1000.0

                    reason = ""
                    if pct >= tp_ratio:
                        reason = "TP Hit"
                    elif peak_pct >= 0.35 and dd_from_peak <= -0.13:
                        reason = "Trailing TP"
                    elif peak_pct >= 0.18 and pct <= 0.04:
                        reason = "Breakeven Stop"
                    elif pct <= sl_ratio:
                        reason = "Stop Loss"
                    elif age_s >= 150 and abs(pct) < 0.045:
                        reason = "Flat Rotate"
                    elif age_s >= max_hold_s:
                        reason = "Time Exit"

                    if reason:
                        size = float(p["size_sol"])
                        returned = size * (mc / entry)
                        pnl_sol = returned - size
                        cash += returned
                        exits += 1
                        if pnl_sol > 0:
                            wins += 1
                        last_trade_at = now
                        closed_count += 1
                        self.db.execute("DELETE FROM league_positions WHERE id=?", (int(p["id"]),))
                        self.db.execute(
                            """
                            INSERT INTO league_history(
                                agent_id, symbol, entry_mc, exit_mc, size_sol, pnl_sol, reason, closed_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (aid, str(p["symbol"]), entry, mc, size, round(pnl_sol, 4), reason, now),
                        )
                    else:
                        if mc != float(p["mc"]) or peak != float(p["peak_mc"]):
                            p["mc"] = mc
                            p["peak_mc"] = peak
                            self.db.execute(
                                "UPDATE league_positions SET mc=?, peak_mc=? WHERE id=?",
                                (mc, peak, int(p["id"])),
                            )
                        remaining.append(p)

                # Auto-rebuy if liquidated
                if not remaining and cash < MIN_LIQUIDATION_CASH:
                    cash = START_SOL
                    rebuys += 1
                    rebuy_count += 1

                # Open up to 1 new position per tick if matching candidate exists
                if candidates and len(remaining) < int(a["max_open"]) and cash >= 0.20:
                    held_mints = {str(p["mint"]) for p in remaining}
                    for token in candidates:
                        mint = str(token.get("mint") or "")
                        mc = float(token.get("mc") or 0)
                        if not mint or mc <= 0 or mint in held_mints:
                            continue
                        if not self._matches_candidate(a, token):
                            continue
                        size = min(float(a["size_sol"]), cash)
                        if size < 0.20:
                            break
                        cash -= size
                        last_trade_at = now
                        opened_count += 1
                        sym = str(token.get("symbol") or "TOKEN")[:12]
                        self.db.execute(
                            """
                            INSERT INTO league_positions(
                                agent_id, mint, symbol, entry_mc, mc, peak_mc, size_sol, opened_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (aid, mint, sym, mc, mc, mc, round(size, 4), now),
                        )
                        break

                self.db.execute(
                    """
                    UPDATE league_agents
                    SET cash_sol=?, wins=?, exits=?, rebuys=?, last_trade_at=?
                    WHERE id=?
                    """,
                    (round(cash, 4), wins, exits, rebuys, last_trade_at, aid),
                )

        return {"closed": closed_count, "opened": opened_count, "rebuys": rebuy_count}

    def leaderboard(
        self,
        core_entries: list[dict[str, Any]] | None = None,
        *,
        season: int | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        if season is not None:
            rows = self.db.execute(
                "SELECT * FROM league_agents WHERE season=?", (int(season),)
            ).fetchall()
        else:
            rows = self.db.execute("SELECT * FROM league_agents").fetchall()
        pos_rows = self.db.execute("SELECT * FROM league_positions").fetchall()
        pos_by_agent: dict[str, list[sqlite3.Row]] = {}
        for p in pos_rows:
            pos_by_agent.setdefault(str(p["agent_id"]), []).append(p)

        entries: list[dict[str, Any]] = []
        if core_entries:
            for c in core_entries:
                item = dict(c)
                item["isCore"] = True
                entries.append(item)

        league_entries = [self._public_agent(r, pos_by_agent.get(str(r["id"]), [])) for r in rows]
        entries.extend(league_entries)
        entries.sort(key=lambda e: (float(e.get("netSol", 0.0)), float(e.get("winRate", 0.0))), reverse=True)
        out = entries[: max(1, int(limit))]
        for idx, item in enumerate(out, start=1):
            item["rank"] = idx
        return out

    def active_mints(self, season: int | None = None) -> list[str]:
        if season is not None:
            rows = self.db.execute(
                """
                SELECT DISTINCT p.mint
                FROM league_positions p
                JOIN league_agents a ON a.id = p.agent_id
                WHERE a.season = ?
                """,
                (int(season),),
            ).fetchall()
        else:
            rows = self.db.execute("SELECT DISTINCT mint FROM league_positions").fetchall()
        return [str(r["mint"]) for r in rows if r["mint"]]

    def season_winner(self, season: int | None = None, *, min_exits: int = 5) -> dict[str, Any] | None:
        board = [
            e
            for e in self.leaderboard(season=season, limit=MAX_AGENTS_PER_SEASON)
            if not e.get("isCore") and int(e.get("exits", 0)) >= int(min_exits)
        ]
        return board[0] if board else None
