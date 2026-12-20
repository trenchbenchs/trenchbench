"""Live Solana market data adapter: PumpIndex (read-only) + DexScreener + Solana RPC slot."""
import asyncio
import logging
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

import httpx

log = logging.getLogger(__name__)

DEX_BASE = "https://api.dexscreener.com"
WSOL_MINT = "So11111111111111111111111111111111111111112"


class MarketFeed:
    def __init__(self, *, pumpindex_path: str | None = None, rpc_url: str | None = None):
        self.pumpindex_path = pumpindex_path or os.getenv("PUMPINDEX_DB", "/opt/narrabot/app/pumpindex.sqlite3")
        self.rpc_url = rpc_url or os.getenv("SOLANA_RPC_URL", "")
        self._sol_usd: float = 145.0
        self._sol_usd_at: float = 0.0
        self._slot: int = 482_768_000
        self._slot_at: float = 0.0
        self._seen_mints: dict[str, float] = {}

    async def sol_usd(self, client: httpx.AsyncClient) -> float:
        now = time.time()
        if now - self._sol_usd_at < 30:
            return self._sol_usd
        try:
            r = await client.get(f"{DEX_BASE}/latest/dex/tokens/{WSOL_MINT}", timeout=6)
            if r.status_code == 200:
                pairs = r.json().get("pairs") or []
                for p in pairs:
                    if p.get("chainId") == "solana" and (p.get("quoteToken") or {}).get("symbol") in {"USDC", "USDT"}:
                        price = float(p.get("priceUsd") or 0)
                        if 10 < price < 10000:
                            self._sol_usd = round(price, 2)
                            self._sol_usd_at = now
                            return self._sol_usd
        except Exception as exc:
            log.debug("sol_usd fetch failed: %s", type(exc).__name__)
        return self._sol_usd

    async def current_slot(self, client: httpx.AsyncClient) -> int:
        now = time.time()
        if self.rpc_url and now - self._slot_at >= 5:
            try:
                r = await client.post(
                    self.rpc_url,
                    json={"jsonrpc": "2.0", "id": 1, "method": "getSlot", "params": [{"commitment": "confirmed"}]},
                    timeout=4,
                )
                if r.status_code == 200:
                    val = r.json().get("result")
                    if isinstance(val, int) and val > self._slot:
                        self._slot = val
                        self._slot_at = now
                        return self._slot
            except Exception as exc:
                log.debug("getSlot failed: %s", type(exc).__name__)
        # Smooth ~2.5 slots/sec progression between RPC polls
        elapsed = max(0.0, now - self._slot_at) if self._slot_at else 0.4
        return self._slot + int(elapsed * 2.5)

    def _pumpindex_recent_mints(self, limit: int = 25) -> list[dict[str, Any]]:
        path = Path(self.pumpindex_path)
        if not path.exists():
            return []
        try:
            uri = f"file:{path}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=2)
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT mint, dev, symbol, name, created_at, dev_buy_sol, migrated, ath_mc_usd
                FROM launches
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            out = [dict(r) for r in rows]
            conn.close()
            return out
        except Exception as exc:
            log.debug("pumpindex read failed: %s", type(exc).__name__)
            return []

    def pumpindex_dev_stats(self, mint: str) -> dict[str, Any] | None:
        path = Path(self.pumpindex_path)
        if not path.exists():
            return None
        try:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT dev, symbol, name, dev_buy_sol, migrated, ath_mc_usd FROM launches WHERE mint = ?",
                (mint,),
            ).fetchone()
            if not row:
                conn.close()
                return None
            dev = row["dev"]
            agg = conn.execute(
                "SELECT COUNT(*) AS total, SUM(migrated) AS migs, MAX(ath_mc_usd) AS best_ath FROM launches WHERE dev = ?",
                (dev,),
            ).fetchone()
            conn.close()
            return {
                "dev": dev,
                "dev_buy_sol": float(row["dev_buy_sol"] or 0),
                "migrated": bool(row["migrated"]),
                "dev_total": int(agg["total"] or 0),
                "dev_migs": int(agg["migs"] or 0),
                "dev_best_ath": float(agg["best_ath"] or 0),
            }
        except Exception:
            return None

    async def fetch_tokens_batch(self, client: httpx.AsyncClient, mints: list[str]) -> dict[str, dict[str, Any]]:
        """Fetch live DexScreener pair metrics for up to 30 Solana mints in one call."""
        clean = [m for m in dict.fromkeys(mints) if m and len(m) >= 32][:30]
        if not clean:
            return {}
        try:
            r = await client.get(f"{DEX_BASE}/latest/dex/tokens/{','.join(clean)}", timeout=8)
            if r.status_code != 200:
                return {}
            pairs = r.json().get("pairs") or []
        except Exception as exc:
            log.debug("dex batch failed: %s", type(exc).__name__)
            return {}

        best: dict[str, dict[str, Any]] = {}
        for p in pairs:
            if p.get("chainId") != "solana":
                continue
            base = p.get("baseToken") or {}
            mint = str(base.get("address") or "")
            if not mint:
                continue
            liq = float((p.get("liquidity") or {}).get("usd") or 0)
            mc = float(p.get("marketCap") or p.get("fdv") or 0)
            if mc <= 0:
                continue
            prev = best.get(mint)
            if prev is None or liq > prev["liquidity_usd"]:
                tx5 = (p.get("txns") or {}).get("m5") or {}
                tx1 = (p.get("txns") or {}).get("h1") or {}
                pc = p.get("priceChange") or {}
                vol = p.get("volume") or {}
                symbol = str(base.get("symbol") or "TOKEN").strip().lstrip("$")[:14] or "TOKEN"
                best[mint] = {
                    "mint": mint,
                    "symbol": symbol,
                    "name": str(base.get("name") or symbol)[:40],
                    "mc": round(mc, 2),
                    "liquidity_usd": round(liq, 2),
                    "vol_5m": float(vol.get("m5") or 0),
                    "vol_1h": float(vol.get("h1") or 0),
                    "vol_24h": float(vol.get("h24") or 0),
                    "buys_5m": int(tx5.get("buys") or 0),
                    "sells_5m": int(tx5.get("sells") or 0),
                    "buys_1h": int(tx1.get("buys") or 0),
                    "sells_1h": int(tx1.get("sells") or 0),
                    "chg_5m": float(pc.get("m5") or 0),
                    "chg_1h": float(pc.get("h1") or 0),
                    "pair_created_at": int(p.get("pairCreatedAt") or 0),
                    "dex_id": str(p.get("dexId") or ""),
                }
        return best

    async def discover_candidates(self, client: httpx.AsyncClient) -> list[dict[str, Any]]:
        """Discover live active Solana memecoins from PumpIndex + DexScreener boosts/profiles."""
        now = time.time()
        # Prune seen mints older than 25 minutes
        self._seen_mints = {m: t for m, t in self._seen_mints.items() if now - t < 1500}

        candidate_mints: list[str] = []
        pi_rows = self._pumpindex_recent_mints(20)
        pi_map = {r["mint"]: r for r in pi_rows}
        candidate_mints.extend(r["mint"] for r in pi_rows)

        for endpoint in ("/token-boosts/latest/v1", "/token-profiles/latest/v1"):
            try:
                r = await client.get(DEX_BASE + endpoint, timeout=6)
                if r.status_code == 200:
                    data = r.json()
                    if isinstance(data, list):
                        for item in data:
                            if item.get("chainId") == "solana" and item.get("tokenAddress"):
                                candidate_mints.append(str(item["tokenAddress"]))
            except Exception:
                pass

        fresh_mints = [m for m in dict.fromkeys(candidate_mints) if m not in self._seen_mints][:28]
        if not fresh_mints:
            return []
        metrics = await self.fetch_tokens_batch(client, fresh_mints)
        results: list[dict[str, Any]] = []
        for mint, info in metrics.items():
            if info["mc"] < 4000 or info["mc"] > 5_000_000:
                continue
            if mint in pi_map:
                info["pumpindex"] = self.pumpindex_dev_stats(mint)
            results.append(info)
        # Sort by 5m activity + volume
        results.sort(key=lambda x: (x["vol_5m"] + x["buys_5m"] * 250), reverse=True)
        return results

    def mark_evaluated(self, mint: str) -> None:
        self._seen_mints[mint] = time.time()
