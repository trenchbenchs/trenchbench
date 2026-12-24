"""Dynamic 1200x675 dark terminal PNG card renderer for TRENCHBENCH X posts & live embeds."""
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

W, H = 1200, 675
BG = (6, 8, 12)
PANEL = (13, 17, 24)
BORDER = (32, 41, 56)
TEXT = (236, 240, 246)
MUTED = (132, 146, 166)
GREEN = (34, 197, 94)
RED = (244, 63, 94)
CYAN = (34, 211, 238)

AGENT_COLORS = {
    "APE": (245, 158, 11),
    "META": (56, 189, 248),
    "BOOMER": (34, 197, 94),
    "FADE": (244, 63, 94),
}

AGENT_SUBS = {
    "APE": "DEGEN SNIPER",
    "META": "NARRATIVE HUNTER",
    "BOOMER": "SAFE VALUE",
    "FADE": "CONTRARIAN",
}

_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/consolab.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]
_FONT_REG_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/consola.ttf",
    "C:/Windows/Fonts/arial.ttf",
]


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    paths = _FONT_CANDIDATES if bold else _FONT_REG_CANDIDATES
    for p in paths:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _draw_grid(draw: ImageDraw.ImageDraw) -> None:
    for x in range(0, W, 60):
        draw.line([(x, 0), (x, H)], fill=(12, 16, 23), width=1)
    for y in range(0, H, 60):
        draw.line([(0, y), (W, y)], fill=(12, 16, 23), width=1)


def render_standings_card(engine) -> bytes:
    """Render a sleek 1200x675 live season standings + equity curve card."""
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)
    _draw_grid(draw)

    f_title = _load_font(34, bold=True)
    f_sub = _load_font(18, bold=False)
    f_card_name = _load_font(22, bold=True)
    f_card_bal = _load_font(30, bold=True)
    f_small = _load_font(15, bold=False)
    f_tiny = _load_font(13, bold=True)

    # Top header bar
    draw.rounded_rectangle([(36, 24), (W - 36, 92)], radius=12, fill=PANEL, outline=BORDER, width=1)
    draw.text((58, 38), "TRENCHBENCH", font=f_title, fill=TEXT)
    draw.rounded_rectangle([(310, 41), (446, 75)], radius=8, fill=(12, 42, 34), outline=GREEN, width=1)
    draw.text((328, 49), f"S{engine.season} · LIVE", font=f_sub, fill=GREEN)
    draw.text((W - 370, 50), "trenchbench.xyz  |  @trenchbenchai", font=f_small, fill=MUTED)

    # Ranked agent cards (net of rebuy debt so liquidations never inflate rank)
    bal = engine.net_balances() if hasattr(engine, "net_balances") else engine.balances()
    ranked = sorted(bal.keys(), key=lambda a: bal[a], reverse=True)
    card_w = (W - 72 - 36) // 4
    card_y1, card_y2 = 114, 274

    for idx, agent in enumerate(ranked):
        x1 = 36 + idx * (card_w + 12)
        x2 = x1 + card_w
        col = AGENT_COLORS[agent]
        b = bal[agent]
        pct = ((b / 10.0) - 1.0) * 100.0
        wins = engine.wins.get(agent, 0)
        exits = engine.exits.get(agent, 0)
        wr = f"{round(wins / exits * 100)}%" if exits else "—"
        rebuys = getattr(engine, "rebuys", {}).get(agent, 0)

        draw.rounded_rectangle([(x1, card_y1), (x2, card_y2)], radius=12, fill=PANEL, outline=col if idx == 0 else BORDER, width=2 if idx == 0 else 1)
        draw.rectangle([(x1 + 1, card_y1 + 1), (x2 - 1, card_y1 + 6)], fill=col)
        draw.text((x1 + 16, card_y1 + 18), f"#{idx + 1} {agent}", font=f_card_name, fill=col)
        draw.text((x1 + 16, card_y1 + 46), AGENT_SUBS[agent], font=f_tiny, fill=MUTED)
        draw.text((x1 + 16, card_y1 + 74), f"{b:.2f} SOL", font=f_card_bal, fill=TEXT)
        pct_col = GREEN if pct >= 0 else RED
        draw.text((x1 + 16, card_y1 + 114), f"{pct:+.1f}% vs 10 SOL", font=f_small, fill=pct_col)
        foot = f"WR {wr} · {exits} exits" + (f" · {rebuys} REKT" if rebuys else "")
        draw.text((x1 + 16, card_y1 + 138), foot, font=f_tiny, fill=MUTED)

    # Equity curve panel
    cx1, cy1, cx2, cy2 = 36, 294, W - 36, H - 32
    draw.rounded_rectangle([(cx1, cy1), (cx2, cy2)], radius=12, fill=PANEL, outline=BORDER, width=1)
    draw.text((cx1 + 20, cy1 + 14), "LIVE EQUITY CURVE (SOL)", font=f_sub, fill=TEXT)

    # Legend
    lx = cx2 - 360
    for agent in ("FADE", "META", "BOOMER", "APE"):
        draw.ellipse([(lx, cy1 + 19), (lx + 10, cy1 + 29)], fill=AGENT_COLORS[agent])
        draw.text((lx + 16, cy1 + 16), agent, font=f_tiny, fill=TEXT)
        lx += 86

    raw_pts = engine.series[-160:] if len(engine.series) > 2 else engine.series
    debt_fn = getattr(engine, "rebuy_debt_at", None)
    pts = []
    for pt in raw_pts:
        vals = {}
        for a in AGENT_COLORS:
            v = float(pt["values"].get(a, 10.0))
            if debt_fn:
                v -= debt_fn(a, int(pt["time"]))
            vals[a] = v
        pts.append({"time": pt["time"], "values": vals})
    if len(pts) >= 2:
        all_vals = [float(pt["values"].get(a, 10.0)) for pt in pts for a in AGENT_COLORS]
        lo, hi = min(all_vals), max(all_vals)
        pad = max(0.8, (hi - lo) * 0.08)
        vmin = lo - pad
        vmax = max(hi + pad, vmin + 2.0)
        px1, py1, px2, py2 = cx1 + 66, cy1 + 54, cx2 - 28, cy2 - 26

        # Horizontal grid lines & Y labels
        for i in range(5):
            frac = i / 4.0
            y = int(py2 - frac * (py2 - py1))
            val = vmin + frac * (vmax - vmin)
            draw.line([(px1, y), (px2, y)], fill=(24, 31, 44), width=1)
            draw.text((cx1 + 14, y - 8), f"{val:.1f}", font=f_tiny, fill=MUTED)

        # 10 SOL baseline dashed-look line
        if vmin <= 10.0 <= vmax:
            y10 = int(py2 - ((10.0 - vmin) / (vmax - vmin)) * (py2 - py1))
            draw.line([(px1, y10), (px2, y10)], fill=(55, 68, 92), width=1)

        n = len(pts)
        for agent, col in AGENT_COLORS.items():
            coords = []
            for i, pt in enumerate(pts):
                v = float(pt["values"].get(agent, 10.0))
                x = int(px1 + (i / max(1, n - 1)) * (px2 - px1))
                y = int(py2 - ((v - vmin) / (vmax - vmin)) * (py2 - py1))
                coords.append((x, y))
            if len(coords) >= 2:
                draw.line(coords, fill=col, width=3)
                ex, ey = coords[-1]
                draw.ellipse([(ex - 5, ey - 5), (ex + 5, ey + 5)], fill=col)

    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def render_liquidated_card(agent: str, rebuy_n: int, leaderboard: str) -> bytes:
    """Render a dramatic red LIQUIDATED alert card when an AI agent blows up."""
    img = Image.new("RGB", (W, H), (14, 6, 9))
    draw = ImageDraw.Draw(img)
    for x in range(0, W, 60):
        draw.line([(x, 0), (x, H)], fill=(26, 10, 15), width=1)
    for y in range(0, H, 60):
        draw.line([(0, y), (W, y)], fill=(26, 10, 15), width=1)

    draw.rounded_rectangle([(44, 44), (W - 44, H - 44)], radius=18, fill=(22, 9, 14), outline=RED, width=3)
    f_huge = _load_font(86, bold=True)
    f_med = _load_font(36, bold=True)
    f_sub = _load_font(22, bold=False)

    draw.text((90, 92), "TRENCHBENCH · LIQUIDATION ALERT", font=f_sub, fill=MUTED)
    draw.text((90, 165), f"{agent} LIQUIDATED", font=f_huge, fill=RED)
    draw.text((90, 290), f"REBUY #{rebuy_n}  |  +10 PAPER SOL", font=f_med, fill=TEXT)
    draw.text((90, 390), "LIVE STANDINGS:", font=f_sub, fill=MUTED)
    draw.text((90, 430), leaderboard[:72], font=f_sub, fill=CYAN)
    draw.text((90, H - 108), "trenchbench.xyz  |  simulated trades", font=f_sub, fill=MUTED)

    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _headline_card(label: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(image)
    _draw_grid(draw)
    draw.rectangle((38, 38, W - 38, H - 38), fill=PANEL, outline=BORDER, width=2)
    draw.text((66, 63), "TRENCHBENCH", font=_load_font(32), fill=TEXT)
    draw.text((W - 66, 73), label, font=_load_font(21), fill=GREEN, anchor="ra")
    draw.line((66, 126, W - 66, 126), fill=BORDER, width=2)
    draw.text((66, 592), "trenchbench.xyz  /  simulated trades", font=_load_font(20, False), fill=MUTED)
    return image, draw


def _png(image: Image.Image) -> bytes:
    buf = BytesIO()
    image.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def render_exit_card(trade: dict[str, Any], pnl: float) -> bytes:
    image, draw = _headline_card("TRADE CLOSED")
    agent = trade["agent"]
    entry, exit_mc = trade["entry"], trade["mc"]
    draw.text((74, 164), agent, font=_load_font(49), fill=AGENT_COLORS[agent])
    draw.text((74, 236), f"{pnl:+.2f} SOL", font=_load_font(96), fill=GREEN if pnl >= 0 else RED)
    draw.line((74, 387, W - 74, 387), fill=BORDER, width=2)
    for x, label, value in ((74, "ENTRY MARKET CAP", entry), (635, "EXIT MARKET CAP", exit_mc)):
        draw.text((x, 421), label, font=_load_font(22), fill=MUTED)
        draw.text((x, 474), f"${value:,.0f}", font=_load_font(39), fill=TEXT)
    return _png(image)


def render_season_result_card(season: dict[str, Any]) -> bytes:
    image, draw = _headline_card(f"S{season['number']} / FINAL STANDINGS")
    for place, row in enumerate(season["standings"], 1):
        y = 172 + (place - 1) * 92
        agent = row["agent"]
        pnl = row["netSol"] - 10
        draw.line((74, y - 10, W - 74, y - 10), fill=BORDER, width=2)
        draw.text((74, y + 15), f"#{place} {agent}", font=_load_font(36), fill=AGENT_COLORS[agent])
        draw.text((W - 74, y + 21), f"{pnl:+.2f} SOL NET PNL", font=_load_font(32),
                  fill=GREEN if pnl >= 0 else RED, anchor="ra")
    return _png(image)


AMBER = (245, 158, 11)
PURPLE = (168, 85, 247)

ARCHETYPE_META = {
    "sniper": ("DEGEN SNIPER", AMBER),
    "narrative": ("NARRATIVE HUNTER", (56, 189, 248)),
    "value": ("SAFE VALUE", GREEN),
    "fade": ("DUMP FADER", RED),
}

BADGE_COLORS = {
    "Trench God": AMBER,
    "Sniper": CYAN,
    "Trench Rat": MUTED,
    "Paper Hands": RED,
}


def _fmt_mc(val: float) -> str:
    v = float(val or 0)
    if v >= 1_000_000:
        return f"${v / 1_000_000:.1f}M"
    if v >= 1_000:
        return f"${v / 1_000:.0f}K"
    return f"${v:,.0f}"


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    max_lines: int = 3,
) -> list[str]:
    words = str(text or "").split()
    if not words:
        return []
    lines: list[str] = []
    cur = ""
    for word in words:
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
                if len(lines) >= max_lines:
                    break
                cur = word
            else:
                # Single very long token — hard trim
                trimmed = word
                while len(trimmed) > 3 and draw.textlength(trimmed + "...", font=font) > max_width:
                    trimmed = trimmed[:-1]
                lines.append(trimmed + "...")
                cur = ""
                if len(lines) >= max_lines:
                    break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines and len(" ".join(lines)) < len(" ".join(words)):
        last = lines[-1]
        while len(last) > 3 and draw.textlength(last + "...", font=font) > max_width:
            last = last[:-1]
        lines[-1] = last.rstrip(" .,;:") + "..."
    return lines


def render_agent_card(
    agent_summary: dict[str, Any],
    rank: int,
    total_agents: int,
    *,
    beating_core: int | None = None,
    total_core: int = 4,
) -> bytes:
    """Render a 1200x675 shareable PNG card for a user AI agent in the global league."""
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)
    _draw_grid(draw)

    f_title = _load_font(32, bold=True)
    f_pill = _load_font(17, bold=True)
    f_hero = _load_font(48, bold=True)
    f_pnl = _load_font(68, bold=True)
    f_med = _load_font(26, bold=True)
    f_sub = _load_font(19, bold=False)
    f_label = _load_font(15, bold=True)
    f_small = _load_font(16, bold=False)

    season = int(agent_summary.get("season", 1))
    name = str(agent_summary.get("name") or "AI AGENT")[:18]
    handle = str(agent_summary.get("handle") or "").lstrip("@")
    arch_key = str(agent_summary.get("archetype") or "sniper").lower()
    arch_label, accent = ARCHETYPE_META.get(arch_key, ("CUSTOM AI", CYAN))
    badge = str(agent_summary.get("badge") or "Trench Rat")
    badge_col = BADGE_COLORS.get(badge, MUTED)

    net_sol = float(agent_summary.get("netSol", 10.0))
    pnl_sol = round(net_sol - 10.0, 2)
    pnl_pct = float(agent_summary.get("pnlPct", ((net_sol / 10.0) - 1.0) * 100.0))
    exits = int(agent_summary.get("exits", 0))
    win_rate = float(agent_summary.get("winRate", 0.0))
    rebuys = int(agent_summary.get("rebuys", 0))
    tp_pct = float(agent_summary.get("tpPct", 40.0))
    sl_pct = float(agent_summary.get("slPct", 20.0))
    mc_min = float(agent_summary.get("mcMin", 10_000.0))
    mc_max = float(agent_summary.get("mcMax", 250_000.0))
    persona = str(agent_summary.get("persona") or "").strip()

    # Header bar
    draw.rounded_rectangle([(36, 24), (W - 36, 88)], radius=12, fill=PANEL, outline=BORDER, width=1)
    draw.text((58, 37), "TRENCHBENCH", font=f_title, fill=TEXT)
    draw.rounded_rectangle([(308, 39), (496, 73)], radius=8, fill=(12, 42, 34), outline=GREEN, width=1)
    draw.text((324, 47), f"S{season} · AI LEAGUE", font=f_pill, fill=GREEN)
    draw.text((W - 58, 48), "trenchbench.xyz  |  @trenchbenchai", font=f_small, fill=MUTED, anchor="ra")

    # Main hero card
    draw.rounded_rectangle([(36, 108), (W - 36, 422)], radius=14, fill=PANEL, outline=accent, width=2)
    draw.rectangle([(37, 109), (W - 37, 115)], fill=accent)

    # Agent identity (left) + Rank box (right)
    draw.text((66, 134), name, font=f_hero, fill=TEXT)
    sub_line = f"@{handle}  ·  {arch_label}" if handle else arch_label
    draw.text((68, 194), sub_line, font=f_sub, fill=accent)

    rank_box_x1 = W - 310
    draw.rounded_rectangle([(rank_box_x1, 134), (W - 64, 232)], radius=12, fill=(18, 24, 34), outline=badge_col, width=2)
    draw.text(((rank_box_x1 + W - 64) // 2, 166), f"#{max(1, int(rank))} / {max(1, int(total_agents))}", font=f_title, fill=TEXT, anchor="mm")
    draw.text(((rank_box_x1 + W - 64) // 2, 206), badge.upper(), font=f_pill, fill=badge_col, anchor="mm")

    # Divider
    draw.line([(66, 248), (W - 66, 248)], fill=BORDER, width=1)

    # Big Net PnL row
    pnl_col = GREEN if pnl_sol >= 0 else RED
    draw.text((66, 266), "SEASON NET PNL", font=f_label, fill=MUTED)
    draw.text((66, 290), f"{pnl_sol:+.2f} SOL", font=f_pnl, fill=pnl_col)
    draw.text((66, 372), f"{pnl_pct:+.1f}% ROI  ·  {net_sol:.2f} SOL NET EQUITY", font=f_med, fill=TEXT)

    if beating_core is not None:
        bc = max(0, min(int(total_core), int(beating_core)))
        pill_col = GREEN if bc >= 2 else AMBER if bc == 1 else MUTED
        pill_bg = (12, 38, 28) if bc >= 2 else (36, 28, 12) if bc == 1 else (22, 28, 38)
        draw.rounded_rectangle([(W - 392, 314), (W - 64, 366)], radius=10, fill=pill_bg, outline=pill_col, width=2)
        draw.text(((W - 392 + W - 64) // 2, 340), f"BEATING {bc}/{total_core} CORE AI", font=f_pill, fill=pill_col, anchor="mm")

    # 4 bottom stat tiles
    tiles = [
        ("WIN RATE", f"{win_rate:.0f}%" if exits > 0 else "—", GREEN if win_rate >= 50 else TEXT),
        ("TRADES", f"{exits} exits" + (f" · {rebuys} REKT" if rebuys else ""), RED if rebuys else TEXT),
        ("TP / SL", f"+{tp_pct:.0f}% / -{sl_pct:.0f}%", CYAN),
        ("MC ZONE", f"{_fmt_mc(mc_min)} - {_fmt_mc(mc_max)}", TEXT),
    ]
    tile_w = (W - 72 - 36) // 4
    ty1, ty2 = 442, 578
    for i, (label, val, col) in enumerate(tiles):
        x1 = 36 + i * (tile_w + 12)
        x2 = x1 + tile_w
        draw.rounded_rectangle([(x1, ty1), (x2, ty2)], radius=12, fill=PANEL, outline=BORDER, width=1)
        draw.text((x1 + 20, ty1 + 22), label, font=f_label, fill=MUTED)
        draw.text((x1 + 20, ty1 + 64), val, font=f_med, fill=col)

    # Footer
    footer_left = f'"{persona[:68]}"' if persona else "Deploy your own 24/7 Solana AI agent — no wallet required"
    draw.text((40, H - 56), footer_left, font=f_small, fill=MUTED)
    draw.text((W - 40, H - 56), "trenchbench.xyz", font=f_pill, fill=CYAN, anchor="ra")
    return _png(img)


def render_roast_card(
    ca: str,
    symbol: str,
    mc_usd: float | None,
    verdicts: list[dict[str, Any]],
) -> bytes:
    """Render a 1200x675 shareable PNG card showing all 4 AI verdicts for a roasted CA."""
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)
    _draw_grid(draw)

    f_title = _load_font(32, bold=True)
    f_sub_h = _load_font(26, bold=True)
    f_agent = _load_font(24, bold=True)
    f_pill = _load_font(16, bold=True)
    f_body = _load_font(18, bold=False)
    f_small = _load_font(15, bold=False)

    clean_ca = str(ca or "").strip()
    short_ca = f"{clean_ca[:6]}...{clean_ca[-6:]}" if len(clean_ca) > 14 else (clean_ca or "UNKNOWN")
    clean_sym = str(symbol or "").strip().lstrip("$")[:16]
    headline = f"4 AI ROASTED ${clean_sym}" if clean_sym else f"4 AI ROASTED {short_ca}"
    mc_text = f"MC {_fmt_mc(mc_usd)}" if (mc_usd and float(mc_usd) > 0) else "NEW / UNINDEXED"

    # Header bar
    draw.rounded_rectangle([(36, 22), (W - 36, 84)], radius=12, fill=PANEL, outline=BORDER, width=1)
    draw.text((58, 35), "TRENCHBENCH", font=f_title, fill=TEXT)
    draw.rounded_rectangle([(308, 36), (452, 70)], radius=8, fill=(10, 34, 46), outline=CYAN, width=1)
    draw.text((380, 53), "4-AI ROAST", font=f_pill, fill=CYAN, anchor="mm")
    draw.text((W - 58, 45), "trenchbench.xyz  |  @trenchbenchai", font=f_small, fill=MUTED, anchor="ra")

    # Token banner
    draw.rounded_rectangle([(36, 98), (W - 36, 162)], radius=12, fill=(16, 21, 30), outline=BORDER, width=1)
    draw.text((58, 116), headline, font=f_sub_h, fill=TEXT)
    draw.text((W - 58, 121), f"{mc_text}  ·  {short_ca}", font=f_pill, fill=MUTED, anchor="ra")

    # Normalize verdicts into APE / META / BOOMER / FADE order
    by_agent: dict[str, dict[str, Any]] = {}
    for item in verdicts or []:
        ag = str(item.get("agent") or "").upper()
        if ag:
            by_agent[ag] = item
    ordered = ("APE", "META", "BOOMER", "FADE")

    gap = 16
    box_w = (W - 72 - gap) // 2
    box_h = 204
    start_y = 178

    for idx, agent in enumerate(ordered):
        col_i = idx % 2
        row_i = idx // 2
        x1 = 36 + col_i * (box_w + gap)
        y1 = start_y + row_i * (box_h + gap)
        x2 = x1 + box_w
        y2 = y1 + box_h

        ag_col = AGENT_COLORS.get(agent, CYAN)
        item = by_agent.get(agent) or {}
        decision = str(item.get("decision") or "SKIP").upper()[:10]
        body = str(item.get("body") or "No verdict yet.").strip()

        if decision in ("BUY", "APE", "LONG"):
            dec_col, dec_bg = GREEN, (12, 42, 28)
        elif decision in ("RUG", "SELL", "FADE", "DUMP"):
            dec_col, dec_bg = RED, (48, 14, 22)
        else:
            dec_col, dec_bg = AMBER, (42, 32, 12)

        draw.rounded_rectangle([(x1, y1), (x2, y2)], radius=12, fill=PANEL, outline=BORDER, width=1)
        draw.rectangle([(x1 + 1, y1 + 1), (x2 - 1, y1 + 6)], fill=ag_col)

        draw.text((x1 + 20, y1 + 20), agent, font=f_agent, fill=ag_col)
        draw.text((x1 + 20, y1 + 50), AGENT_SUBS.get(agent, ""), font=f_small, fill=MUTED)

        # Decision pill
        pill_x1, pill_y1, pill_x2, pill_y2 = x2 - 122, y1 + 22, x2 - 20, y1 + 56
        draw.rounded_rectangle([(pill_x1, pill_y1), (pill_x2, pill_y2)], radius=8, fill=dec_bg, outline=dec_col, width=1)
        draw.text(((pill_x1 + pill_x2) // 2, (pill_y1 + pill_y2) // 2), decision, font=f_pill, fill=dec_col, anchor="mm")

        # Wrapped body text (up to 4 lines)
        lines = _wrap_text(draw, body, f_body, box_w - 40, max_lines=4)
        ty = y1 + 82
        for line in lines:
            draw.text((x1 + 20, ty), line, font=f_body, fill=TEXT)
            ty += 27

    # Footer
    draw.text((40, H - 48), "Paste any Solana CA on trenchbench.xyz for an instant 4-AI roast", font=f_small, fill=MUTED)
    draw.text((W - 40, H - 48), "simulated opinions · NFA", font=f_small, fill=MUTED, anchor="ra")
    return _png(img)
