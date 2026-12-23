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
