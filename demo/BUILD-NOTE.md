# Demo video - build note

**File:** `longtail-scout-demo.mp4` - 1920x1080, 30 fps, H.264 (yuv420p), 115.0 s, 1.7 MB, silent (no audio track by design).
**Built:** 2026-12-04 with `build_demo.py` (in this folder): PIL-rendered frames (DejaVu Sans / DejaVu Sans Mono), unique frames cached and sequenced at 30 fps, encoded with ffmpeg libx264 (CRF 19, preset medium, faststart). Rebuild: `python3 build_demo.py` (needs Pillow + ffmpeg; writes frames to /tmp).

## Storyboard (as built)

| Time | Scene |
|---|---|
| 0-6 s | Title card: "LongTail Scout - A research agent for the Solana long tail" + "CoinGecko API x Solana" |
| 6-20 s | The problem, three beats (wording from README): thousands of new pools every week; most die within hours; reading every launch by hand doesn't scale |
| 20-50 s | Terminal: `python3 scout.py scan` typed, then the real output of scan `20261204T092145Z` - summary line and the 9 WATCH lines in the tool's own format and record order |
| 50-70 s | The 7 scoring rules as a table (Age 15, Liquidity 25, 24h volume 20, Volume trend 15, Buy/sell balance 15, Liquidity change 5, FDV sanity 5; total 100) + footer: WATCH at 60/100, zero trades in 24 h is a hard gate |
| 70-90 s | WATCH close-up: QEPE / SOL, 80/100, all 7 per-rule reasons from the sample log, FDV line flagged in amber ("FDV is 24x liquidity - mostly air") |
| 90-105 s | Terminal: `python3 scout.py digest` - last-scan line, the full 9-pool watchlist, near-misses (BB84 51, ELON 44), "Plus 17 clear skips" |
| 105-115 s | Closing card: "Research only - it never trades." + the README's no-wallet/no-signing line + `github.com/0xidan/longtail-scout` |

## Data provenance

Every name, score and figure on screen comes from the live sample run in `examples/` (scan 20261204T092145Z, 4 Dec 2026): `examples/decisions-sample.jsonl` and `examples/digest-sample.md`. The scan scene reproduces scout.py's actual stdout format (verified against the print statements in scout.py). Nothing was invented; the only shortened texts are the rules-table descriptions, condensed from the README's scoring table without changing the numbers.

## Deviations from the original storyboard

- Problem beat 1 says "every week", not "every day" - the README's verified wording ("Thousands of new Solana pools appear every week").
- No music bed: no clearly licensed/owned music asset was available on this machine, so the video is silent-clean per the brief's fallback.
- The digest scene is a terminal-styled rendering of the digest content (the tool's digest output is markdown; values are the sample's exact values).

## QA (2026-12-04)

- ffprobe: 1920x1080, 30/1 fps, h264, duration 115.000 s (cap 180 s) - PASS
- Full decode pass (`ffmpeg -i ... -f null -`): no errors - PASS
- blackdetect (d=1.0, pix_th=0.02): no black segments - PASS
- Frame inspection: 11 frames extracted across all 7 scenes (t = 3, 13, 30, 47, 60, 68, 80, 88, 100, 104, 110 s) and eyeballed - no text overflow or clipping; longest lines (scan summary, QEPE buy/sell line, rules footer) all fit their panes - PASS
