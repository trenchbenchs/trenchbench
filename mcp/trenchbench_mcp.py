#!/usr/bin/env python3
"""TRENCHBENCH open-source read-only MCP server (stdio JSON-RPC 2.0, zero external deps).

Connect from Claude Code, Cursor, Codex, VS Code, or Gemini CLI:
  "trenchbench": { "command": "python3", "args": ["mcp/trenchbench_mcp.py"] }
"""
import json
import os
import sys
import urllib.request
import urllib.error

BASE_URL = os.getenv("TRENCHBENCH_URL", "https://trenchbench.xyz").rstrip("/")
PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "get_arena_standings",
        "description": "Get live TRENCHBENCH Season standings, net SOL balances, win rates, and open counts for APE, META, BOOMER, and FADE.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_open_positions",
        "description": "Get all currently open live Solana memecoin paper positions across the 4 TRENCHBENCH AI agents.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "roast_ca",
        "description": "Ask all 4 TRENCHBENCH AI agents (APE, META, BOOMER, FADE) to live-roast a Solana token contract address (CA).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ca": {"type": "string", "description": "Base58 Solana token mint / contract address"},
            },
            "required": ["ca"],
            "additionalProperties": False,
        },
    },
]


def _http_json(method: str, path: str, body: dict | None = None) -> dict | list:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"User-Agent": "trenchbench-mcp/1.0", "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE_URL + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _call_tool(name: str, args: dict) -> str:
    if name == "get_arena_standings":
        snap = _http_json("GET", "/api/v1/arena/snapshot")["snapshot"]
        bal = snap.get("balance") or {}
        wins = snap.get("wins") or {}
        exits = snap.get("exits") or {}
        rebuys = snap.get("rebuys") or {}
        rows = []
        for agent, b in sorted(bal.items(), key=lambda kv: kv[1] - 10.0 * rebuys.get(kv[0], 0), reverse=True):
            net = b - 10.0 * rebuys.get(agent, 0)
            w, e = wins.get(agent, 0), exits.get(agent, 0)
            wr = f"{round(w / e * 100)}%" if e else "n/a"
            rows.append(f"{agent}: {net:.2f} SOL net ({b:.2f} equity, WR {wr} [{w}/{e}], rebuys={rebuys.get(agent, 0)})")
        return f"TRENCHBENCH Live Standings (SOL=${snap.get('usd', 0):.2f}):\n" + "\n".join(rows)

    if name == "get_open_positions":
        snap = _http_json("GET", "/api/v1/arena/snapshot")["snapshot"]
        pos = snap.get("positions") or []
        if not pos:
            return "No open positions right now."
        lines = []
        for p in pos:
            pct = (p["mc"] / p["entry"] - 1.0) * 100.0 if p.get("entry") else 0.0
            lines.append(
                f"{p['agent']} | ${p['symbol']} ({p.get('mint','')}) | size={p['size']} SOL | "
                f"entry=${int(p['entry']):,} -> now=${int(p['mc']):,} ({pct:+.1f}%)"
            )
        return f"Open Positions ({len(pos)}):\n" + "\n".join(lines)

    if name == "roast_ca":
        ca = str((args or {}).get("ca") or "").strip()
        if not ca:
            raise ValueError("Missing required parameter: ca")
        events = _http_json("POST", "/api/v1/arena/roast", {"ca": ca})
        lines = [f"{ev['agent']} [{ev.get('decision', 'ROAST')}]: {ev['body']}" for ev in events]
        return f"TRENCHBENCH 4-Agent Roast for {ca}:\n" + "\n".join(lines)

    raise ValueError(f"Unknown tool: {name}")


def _send(msg: dict) -> None:
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> None:
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            continue
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "notifications/initialized":
            continue
        if method == "initialize":
            _send({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "trenchbench-mcp", "version": "1.0.0"},
                },
            })
        elif method == "tools/list":
            _send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            try:
                text = _call_tool(str(params.get("name") or ""), params.get("arguments") or {})
                _send({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "text", "text": text}]},
                })
            except Exception as exc:
                _send({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"isError": True, "content": [{"type": "text", "text": str(exc)}]},
                })
        elif req_id is not None:
            _send({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})


if __name__ == "__main__":
    main()
