#!/usr/bin/env python3
"""Build the LongTail Scout demo video (1920x1080, 30 fps, ~115 s).

Renders unique frames with PIL (cached by scene state), links them into a
30 fps sequence with symlinks, and encodes with ffmpeg. All names/numbers
shown come from examples/digest-sample.md and examples/decisions-sample.jsonl
(live run 2026-12-04, scan 20261204T092145Z).
"""
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1920, 1080, 30
OUT_DIR = os.path.dirname(os.path.abspath(__file__))
FRAMES = "/tmp/lts_frames"
UNIQUE = "/tmp/lts_unique"
os.makedirs(FRAMES, exist_ok=True)
os.makedirs(UNIQUE, exist_ok=True)

# palette
BG = (11, 14, 19)
PANEL = (19, 25, 34)
PANEL_EDGE = (38, 48, 61)
TERM = (13, 17, 23)
TEXT = (230, 237, 243)
MUTED = (147, 161, 176)
FAINT = (92, 107, 122)
GREEN = (63, 185, 104)
GREEN_DIM = (46, 160, 90)
AMBER = (227, 160, 32)
RED = (224, 108, 108)
WHITE = (245, 248, 250)

SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_B = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def font(path, size):
    return ImageFont.truetype(path, size)


def base():
    return Image.new("RGB", (W, H), BG)


def blend_to_bg(img, a):
    """a in [0,1]: 0 = pure background, 1 = full image."""
    if a >= 0.999:
        return img
    bgimg = Image.new("RGB", (W, H), BG)
    return Image.blend(bgimg, img, a)


def fade(f, n, in_frames=12, out_frames=12):
    if f < in_frames:
        return (f + 1) / in_frames
    if f >= n - out_frames:
        return max(0.0, (n - f) / out_frames)
    return 1.0


def appear(f, start, dur=15):
    """0..1 reveal progress for an element appearing at frame `start`."""
    if f < start:
        return 0.0
    if dur <= 0:
        return 1.0
    return min(1.0, (f - start + 1) / dur)


def blend_color(c, a):
    return tuple(round(BG[i] + (c[i] - BG[i]) * a) for i in range(3))


def centered(d, cx, y, text, fnt, fill):
    w = d.textlength(text, font=fnt)
    d.text((cx - w / 2, y), text, font=fnt, fill=fill)
    return w


# ---------------------------------------------------------------- scenes

def scene_title(f, n):
    img = base()
    d = ImageDraw.Draw(img)
    a1 = appear(f, 4, 18)
    a2 = appear(f, 16, 18)
    a3 = appear(f, 30, 18)
    if a1 > 0:
        # accent bar
        bw = 120 * a1
        d.rectangle([W / 2 - bw / 2, 330, W / 2 + bw / 2, 338], fill=blend_color(GREEN, a1))
        centered(d, W / 2, 372, "LongTail Scout", font(SANS_B, 118), blend_color(WHITE, a1))
    if a2 > 0:
        centered(d, W / 2, 540, "A research agent for the Solana long tail",
                 font(SANS, 46), blend_color(MUTED, a2))
    if a3 > 0:
        centered(d, W / 2, 900, "CoinGecko API  x  Solana", font(MONO, 34), blend_color(GREEN, a3))
    return blend_to_bg(img, fade(f, n))


PROBLEM_LINES = [
    "Thousands of new Solana pools appear every week.",
    "Most die within hours. A few turn into something real.",
    "Reading every launch by hand doesn't scale.",
]


def scene_problem(f, n):
    img = base()
    d = ImageDraw.Draw(img)
    starts = [20, 170, 320]
    y = 300
    for i, line in enumerate(PROBLEM_LINES):
        a = appear(f, starts[i], 18)
        if a <= 0:
            continue
        d.text((150, y), f"0{i + 1}", font=font(MONO, 30), fill=blend_color(GREEN, a))
        d.text((240, y - 12), line, font=font(SANS, 52), fill=blend_color(TEXT, a))
        y += 190
    return blend_to_bg(img, fade(f, n))


SCAN_CMD = "python3 scout.py scan"
SCAN_SUMMARY = "scan 20261204T092145Z: evaluated 30 candidates, 9 WATCH, 21 SKIP (12 API calls)"
# exact record order of the real scan output (WATCH lines only)
SCAN_WATCH = [
    "  WATCH  69  QI / SOL  liq $141.7k  vol24 $3.29M",
    "  WATCH  75  PQC / SOL  liq $72.5k  vol24 $1.90M",
    "  WATCH  75  q/acc / SOL  liq $16.8k  vol24 $1.22M",
    "  WATCH  80  QEPE / SOL  liq $129.9k  vol24 $2.35M",
    "  WATCH  80  FIONA / SOL  liq $85.0k  vol24 $274.9k",
    "  WATCH  77  Jellykit / SOL  liq $36.8k  vol24 $412.5k",
    "  WATCH  76  TRUMP / USDC  liq $3.38M  vol24 $5.12M",
    "  WATCH  72  STONK / SOL  liq $583.5k  vol24 $3.87M",
    "  WATCH  71  Jordglob / SOL  liq $24.4k  vol24 $3.43M",
]


def draw_terminal(d, x, y, w, h, title):
    d.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=TERM, outline=PANEL_EDGE, width=2)
    d.rounded_rectangle([x, y, x + w, y + 52], radius=14, fill=PANEL)
    d.rectangle([x, y + 30, x + w, y + 52], fill=PANEL)
    for i, c in enumerate([(224, 108, 108), (227, 180, 32), (63, 185, 104)]):
        cx = x + 30 + i * 34
        d.ellipse([cx - 9, y + 17, cx + 9, y + 35], fill=c)
    tw = d.textlength(title, font=font(MONO, 24))
    d.text((x + (w - tw) / 2, y + 13), title, font=font(MONO, 24), fill=MUTED)


def scene_scan(f, n):
    img = base()
    d = ImageDraw.Draw(img)
    tx, ty, tw, th = 120, 110, 1680, 860
    draw_terminal(d, tx, ty, tw, th, "scout - ~/longtail-scout")
    fx, fy = tx + 42, ty + 92
    lh = 52
    fmono = font(MONO, 30)
    # type the command: 1 char per 2 frames after frame 15
    typed = max(0, min(len(SCAN_CMD), (f - 15) // 2)) if f >= 15 else 0
    line = "$ " + SCAN_CMD[:typed]
    d.text((fx, fy), line, font=fmono, fill=TEXT)
    # blinking cursor while typing / at end
    if f < 15 + len(SCAN_CMD) * 2 or f >= 830:
        if (f // 15) % 2 == 0:
            cx = fx + d.textlength(line, font=fmono) + 4
            d.rectangle([cx, fy + 4, cx + 17, fy + 38], fill=GREEN)
    y = fy + lh + 14
    # summary line appears at frame 120
    if appear(f, 120, 1) > 0:
        d.text((fx, y), SCAN_SUMMARY, font=fmono, fill=MUTED)
    y += lh + 10
    # WATCH lines, one every 62 frames starting at 170
    for i, wl in enumerate(SCAN_WATCH):
        if appear(f, 170 + i * 62, 1) <= 0:
            break
        parts = wl.split("  ")
        d.text((fx, y), wl, font=fmono, fill=TEXT)
        # green WATCH tag overlay: redraw the word in green
        pre = "  "
        d.text((fx + d.textlength(pre, font=fmono), y), "WATCH", font=font(MONO_B, 30), fill=GREEN)
        y += lh
    # fresh prompt at the bottom after last line
    if f >= 830:
        d.text((fx, y + 6), "$", font=fmono, fill=TEXT)
    return blend_to_bg(img, fade(f, n))


RULES = [
    ("Age", "15", "Surviving the first hours earns the most"),
    ("Liquidity", "25", "Reserve in USD - under $1k earns 0, $250k+ full marks"),
    ("24h volume", "20", "USD volume in 24 h - $1M+ earns full marks"),
    ("Volume trend", "15", "Last 3 h vs the 3 h before, from hourly OHLCV"),
    ("Buy/sell balance", "15", "Buys vs sells in the last hour"),
    ("Liquidity change", "5", "Vs the scout's own previous sighting of the pool"),
    ("FDV sanity", "5", "FDV / liquidity - over 20x is mostly air"),
]


def scene_rules(f, n):
    img = base()
    d = ImageDraw.Draw(img)
    centered(d, W / 2, 96, "Seven rules. Fixed points. Published in the log.",
             font(SANS_B, 52), TEXT)
    x0, x1 = 170, 1750
    y = 226
    rh = 86
    # header
    d.text((x0 + 10, y), "RULE", font=font(MONO_B, 28), fill=FAINT)
    d.text((x0 + 470, y), "MAX", font=font(MONO_B, 28), fill=FAINT)
    d.text((x0 + 580, y), "WHAT IT MEASURES", font=font(MONO_B, 28), fill=FAINT)
    y += 52
    d.line([x0, y, x1, y], fill=PANEL_EDGE, width=2)
    y += 14
    for i, (name, mx, desc) in enumerate(RULES):
        if appear(f, 30 + i * 34, 1) <= 0:
            break
        if i % 2 == 0:
            d.rectangle([x0 - 8, y - 8, x1 + 8, y + rh - 14], fill=PANEL)
        d.text((x0 + 10, y + 8), name, font=font(SANS, 36), fill=TEXT)
        d.text((x0 + 470, y + 8), mx, font=font(MONO, 36), fill=GREEN)
        d.text((x0 + 580, y + 12), desc, font=font(SANS, 31), fill=MUTED)
        y += rh
    # total row
    if appear(f, 290, 1) > 0:
        d.line([x0, y - 4, x1, y - 4], fill=PANEL_EDGE, width=2)
        d.text((x0 + 10, y + 10), "Total", font=font(SANS_B, 36), fill=TEXT)
        d.text((x0 + 470, y + 10), "100", font=font(MONO_B, 36), fill=GREEN)
    if appear(f, 340, 18) > 0:
        a = appear(f, 340, 18)
        centered(d, W / 2, 972,
                 "WATCH at 60 / 100 - and zero trades in 24 h is a hard gate, whatever the score.",
                 font(SANS, 33), blend_color(AMBER, a))
    return blend_to_bg(img, fade(f, n))


QEPE_RULES = [
    ("age: 15/15", "13 h old - survived the early window", TEXT),
    ("liquidity: 20/25", "liquidity $129.9k - solid for the long tail", TEXT),
    ("volume_h24: 20/20", "24h volume $2.35M - very heavy", TEXT),
    ("volume_trend: 6/15", "volume cooling (last 3 h is 72% of prior 3 h)", TEXT),
    ("buy_sell_balance: 15/15", "buyers dominate the last hour (10758 buys / 4245 sells)", TEXT),
    ("liquidity_change: 4/5", "liquidity roughly flat (-0%) since last sighting", TEXT),
    ("fdv_sanity: 0/5", "FDV is 24x liquidity - mostly air", AMBER),
]


def scene_qepe(f, n):
    img = base()
    d = ImageDraw.Draw(img)
    x, y, w, h = 120, 96, 1680, 888
    d.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=PANEL, outline=PANEL_EDGE, width=2)
    fx = x + 56
    fy = y + 44
    d.text((fx, fy), "QEPE / SOL", font=font(SANS_B, 54), fill=WHITE)
    tag = "WATCH  80/100"
    twd = d.textlength(tag, font=font(MONO_B, 40))
    d.rounded_rectangle([x + w - 56 - twd - 36, fy + 2, x + w - 56, fy + 66], radius=10, fill=(24, 46, 34))
    d.text((x + w - 56 - twd - 18, fy + 12), tag, font=font(MONO_B, 40), fill=GREEN)
    fy += 92
    d.text((fx, fy), "liquidity $129.9k  -  24h volume $2.35M  -  pumpswap",
           font=font(MONO, 30), fill=MUTED)
    fy += 74
    d.line([fx, fy, x + w - 56, fy], fill=PANEL_EDGE, width=2)
    fy += 30
    fmono = font(MONO, 29)
    for i, (head, reason, col) in enumerate(QEPE_RULES):
        if appear(f, 40 + i * 58, 1) <= 0:
            break
        d.text((fx, fy), head, font=font(MONO_B, 29), fill=col if col != TEXT else GREEN)
        hw = d.textlength(head, font=font(MONO_B, 29))
        d.text((fx + hw + 22, fy), "- " + reason, font=fmono, fill=col)
        fy += 56
    if appear(f, 480, 18) > 0:
        a = appear(f, 480, 18)
        d.text((fx, fy + 26),
               "Watchlisted - and still flagged, in writing. The log is the product.",
               font=font(SANS, 34), fill=blend_color(AMBER, a))
    return blend_to_bg(img, fade(f, n))


DIGEST_CMD = "python3 scout.py digest"
WATCHLIST = [
    ("FIONA / SOL", "80", "$85.0k", "$274.9k", "pumpswap"),
    ("QEPE / SOL", "80", "$129.9k", "$2.35M", "pumpswap"),
    ("Jellykit / SOL", "77", "$36.8k", "$412.5k", "pumpswap"),
    ("TRUMP / USDC", "76", "$3.38M", "$5.12M", "meteora"),
    ("q/acc / SOL", "75", "$16.8k", "$1.22M", "pumpswap"),
    ("PQC / SOL", "75", "$72.5k", "$1.90M", "pumpswap"),
    ("STONK / SOL", "72", "$583.5k", "$3.87M", "meteora"),
    ("Jordglob / SOL", "71", "$24.4k", "$3.43M", "pumpswap"),
    ("QI / SOL", "69", "$141.7k", "$3.29M", "pumpswap"),
]


def scene_digest(f, n):
    img = base()
    d = ImageDraw.Draw(img)
    tx, ty, tw, th = 120, 96, 1680, 888
    draw_terminal(d, tx, ty, tw, th, "scout - ~/longtail-scout")
    fx, fy = tx + 42, ty + 92
    fmono = font(MONO, 29)
    typed = max(0, min(len(DIGEST_CMD), (f - 12) // 2)) if f >= 12 else 0
    d.text((fx, fy), "$ " + DIGEST_CMD[:typed], font=fmono, fill=TEXT)
    if f >= 130:
        y = fy + 66
        d.text((fx, y), "Last scan: 30 candidates evaluated, 9 WATCH, 21 SKIP",
               font=fmono, fill=MUTED)
        y += 62
        d.text((fx, y), "WATCHLIST", font=font(MONO_B, 29), fill=GREEN)
        y += 50
        # column x offsets
        c_name, c_score, c_liq, c_vol, c_dex = fx, fx + 400, fx + 520, fx + 760, fx + 1010
        for i, (nm, sc, lq, vl, dx) in enumerate(WATCHLIST):
            if appear(f, 150 + i * 20, 1) <= 0:
                break
            d.text((c_name, y), nm, font=fmono, fill=TEXT)
            d.text((c_score, y), sc, font=font(MONO_B, 29), fill=GREEN)
            d.text((c_liq, y), lq, font=fmono, fill=MUTED)
            d.text((c_vol, y), vl, font=fmono, fill=MUTED)
            d.text((c_dex, y), dx, font=fmono, fill=FAINT)
            y += 44
        if appear(f, 360, 1) > 0:
            y += 16
            d.text((fx, y), "Near-misses (40-59):  BB84 / SOL 51  -  ELON / SOL 44",
                   font=fmono, fill=AMBER)
            y += 50
            d.text((fx, y), "Plus 17 clear skips. Every decision, with reasons, is in the log.",
                   font=fmono, fill=MUTED)
    return blend_to_bg(img, fade(f, n))


def scene_closing(f, n):
    img = base()
    d = ImageDraw.Draw(img)
    a1 = appear(f, 6, 18)
    a2 = appear(f, 26, 18)
    a3 = appear(f, 48, 18)
    if a1 > 0:
        centered(d, W / 2, 330, "Research only - it never trades.",
                 font(SANS_B, 72), blend_color(WHITE, a1))
    if a2 > 0:
        centered(d, W / 2, 470,
                 "It never trades, never connects to a wallet, and never signs anything.",
                 font(SANS, 38), blend_color(MUTED, a2))
    if a3 > 0:
        centered(d, W / 2, 660, "github.com/0xidan/longtail-scout",
                 font(MONO_B, 44), blend_color(GREEN, a3))
        centered(d, W / 2, 736, "LongTail Scout  -  CoinGecko API x Solana",
                 font(MONO, 30), blend_color(FAINT, a3))
    return blend_to_bg(img, fade(f, n, out_frames=20))


SCENES = [
    (scene_title, 180),     # 0-6 s
    (scene_problem, 420),   # 6-20 s
    (scene_scan, 900),      # 20-50 s
    (scene_rules, 600),     # 50-70 s
    (scene_qepe, 600),      # 70-90 s
    (scene_digest, 450),    # 90-105 s
    (scene_closing, 300),   # 105-115 s
]


def main():
    cache = {}
    frame_idx = 0
    for si, (fn, count) in enumerate(SCENES):
        for f in range(count):
            img = fn(f, count)
            import hashlib
            h = hashlib.md5(img.resize((480, 270)).tobytes()).hexdigest()
            path = os.path.join(UNIQUE, h + ".png")
            if h not in cache:
                img.save(path)
                cache[h] = path
            link = os.path.join(FRAMES, f"f{frame_idx:05d}.png")
            if os.path.islink(link) or os.path.exists(link):
                os.remove(link)
            os.symlink(path, link)
            frame_idx += 1
        print(f"scene {si + 1} done, {frame_idx} frames, {len(cache)} unique", flush=True)
    out = os.path.join(OUT_DIR, "longtail-scout-demo.mp4")
    cmd = [
        "ffmpeg", "-y", "-framerate", str(FPS), "-i", os.path.join(FRAMES, "f%05d.png"),
        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", out,
    ]
    subprocess.run(cmd, check=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
