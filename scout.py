#!/usr/bin/env python3
"""LongTail Scout - a research agent for the Solana long tail.

Watches new and trending Solana pools through CoinGecko's onchain API
(GeckoTerminal), scores every candidate with a fixed set of published
rules, keeps a full decision log, and maintains a watchlist.

It is a research tool only. It never trades, never connects to a wallet,
and never signs anything. Its outputs are a JSONL decision log, a
watchlist file, and a markdown digest.

Python 3 standard library only - no dependencies.

Usage:
    python3 scout.py scan                 one evaluation pass
    python3 scout.py digest               render log/digest-latest.md
    python3 scout.py watch --interval N   repeat scans every N seconds
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

PUBLIC_BASE = "https://api.geckoterminal.com/api/v2"
PRO_BASE = "https://pro-api.coingecko.com/api/v3/onchain"
NETWORK = "solana"

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / "log"
STATE_DIR = ROOT / "state"
DECISIONS_FILE = LOG_DIR / "decisions.jsonl"
DIGEST_FILE = LOG_DIR / "digest-latest.md"
WATCHLIST_FILE = STATE_DIR / "watchlist.json"
SEEN_FILE = STATE_DIR / "pools_seen.json"

WATCH_THRESHOLD = 60  # score out of 100 needed for a WATCH verdict


# --------------------------------------------------------------------------
# CoinGecko onchain API client (GeckoTerminal public API, or Pro with a key)
# --------------------------------------------------------------------------

class Api:
    """Minimal client with pacing and backoff.

    Uses the free public GeckoTerminal base unless COINGECKO_API_KEY is
    set, in which case requests go to the CoinGecko Pro base with the
    x-cg-pro-api-key header.
    """

    def __init__(self):
        self.key = os.environ.get("COINGECKO_API_KEY", "").strip()
        self.base = PRO_BASE if self.key else PUBLIC_BASE
        self.min_gap = 0.25 if self.key else 1.2  # public API asks for pacing
        self._last_call = 0.0
        self.calls = 0
        self.failures = []

    def get(self, path, params=None):
        """GET a JSON document. Returns parsed JSON or None on failure.

        Retries on 429 / 5xx / network errors with backoff, so a scan
        pass degrades gracefully instead of dying on a rate limit.
        """
        url = self.base + path
        if params:
            qs = "&".join(f"{k}={v}" for k, v in params.items())
            url = f"{url}?{qs}"
        headers = {"Accept": "application/json;version=20230302",
                   "User-Agent": "longtail-scout/0.1"}
        if self.key:
            headers["x-cg-pro-api-key"] = self.key
        backoff = [3, 8, 20]
        for attempt in range(len(backoff) + 1):
            wait = self.min_gap - (time.time() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    self._last_call = time.time()
                    self.calls += 1
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self._last_call = time.time()
                self.calls += 1
                if e.code in (429, 500, 502, 503, 504) and attempt < len(backoff):
                    time.sleep(backoff[attempt])
                    continue
                self.failures.append(f"{path}: HTTP {e.code}")
                return None
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                self._last_call = time.time()
                self.calls += 1
                if attempt < len(backoff):
                    time.sleep(backoff[attempt])
                    continue
                self.failures.append(f"{path}: {e}")
                return None
        return None


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def fnum(value, default=0.0):
    """Parse an API numeric (often a string) into a float."""
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def inum(value, default=0):
    return int(fnum(value, default))


def utcnow():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(text):
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except ValueError:
        return None


def fmt_usd(v):
    if v is None:
        return "n/a"
    if v >= 1_000_000:
        return f"${v / 1_000_000:.2f}M"
    if v >= 1_000:
        return f"${v / 1_000:.1f}k"
    return f"${v:.0f}"


def load_json(path, default):
    if path.exists():
        try:
            return json.loads(path.read_text())
        except (ValueError, OSError):
            return default
    return default


def save_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=True))
    tmp.replace(path)


# --------------------------------------------------------------------------
# Pool records
# --------------------------------------------------------------------------

def pool_from_api(item, source):
    a = item.get("attributes", {})
    rel = item.get("relationships", {})
    base_id = (rel.get("base_token", {}).get("data") or {}).get("id", "")
    dex_id = (rel.get("dex", {}).get("data") or {}).get("id", "")
    tx = a.get("transactions", {})
    vol = a.get("volume_usd", {})
    created = parse_ts(a.get("pool_created_at"))
    now = utcnow()
    age_min = None
    if created:
        age_min = max(0.0, (now - created).total_seconds() / 60.0)
    return {
        "pool_address": a.get("address", ""),
        "base_token": base_id.split("_", 1)[-1] if base_id else "",
        "name": a.get("name", "?"),
        "dex": dex_id,
        "source": source,
        "metrics": {
            "age_minutes": round(age_min, 1) if age_min is not None else None,
            "liquidity_usd": fnum(a.get("reserve_in_usd")),
            "liquidity_reported": a.get("reserve_in_usd") is not None,
            "volume_h1_usd": fnum((vol or {}).get("h1")),
            "volume_h24_usd": fnum((vol or {}).get("h24")),
            "buys_h1": inum((tx.get("h1") or {}).get("buys")),
            "sells_h1": inum((tx.get("h1") or {}).get("sells")),
            "buyers_h1": inum((tx.get("h1") or {}).get("buyers")),
            "buys_h24": inum((tx.get("h24") or {}).get("buys")),
            "sells_h24": inum((tx.get("h24") or {}).get("sells")),
            "fdv_usd": fnum(a.get("fdv_usd")) if a.get("fdv_usd") else None,
            "price_change_h24_pct": fnum(
                (a.get("price_change_percentage") or {}).get("h24")),
        },
    }


def fetch_ohlcv_trend(api, pool_address):
    """Volume trend from hourly OHLCV: last 3 hours vs the 3 before.

    Returns (ratio, recent_vol, prev_vol) or None when data is missing.
    """
    doc = api.get(f"/networks/{NETWORK}/pools/{pool_address}/ohlcv/hour",
                  {"aggregate": 1, "limit": 12})
    if not doc:
        return None
    rows = (doc.get("data", {}).get("attributes", {}) or {}).get(
        "ohlcv_list") or []
    vols = [fnum(r[5]) for r in rows if isinstance(r, list) and len(r) >= 6]
    if len(vols) < 2:
        return None
    recent = sum(vols[:3])
    prev = sum(vols[3:6])
    return recent, prev


# --------------------------------------------------------------------------
# Scoring - fixed published rules. Same input always gives the same score.
# Every rule returns its points and the reason, which go into the log.
# --------------------------------------------------------------------------

def rule_age(m):
    age = m["age_minutes"]
    if age is None:
        return 0, 15, "creation time unknown - no age credit"
    if age < 10:
        return 0, 15, f"only {age:.0f} min old - no track record yet"
    if age < 60:
        return 5, 15, f"{age:.0f} min old - still proving itself"
    if age < 360:
        return 10, 15, f"{age / 60:.1f} h old - past the first minutes"
    if age < 2880:
        return 15, 15, f"{age / 60:.0f} h old - survived the early window"
    if age < 10080:
        return 12, 15, f"{age / 1440:.1f} d old - established for a new pool"
    return 8, 15, f"{age / 1440:.0f} d old - older, less of a fresh find"


def rule_liquidity(m):
    liq = m["liquidity_usd"]
    if not m["liquidity_reported"]:
        return 0, 25, "API reports no reserve for this pool (e.g. bonding curve)"
    if liq < 1_000:
        return 0, 25, f"liquidity {fmt_usd(liq)} - under the $1k floor"
    if liq < 10_000:
        return 6, 25, f"liquidity {fmt_usd(liq)} - thin"
    if liq < 50_000:
        return 13, 25, f"liquidity {fmt_usd(liq)} - workable"
    if liq < 250_000:
        return 20, 25, f"liquidity {fmt_usd(liq)} - solid for the long tail"
    return 25, 25, f"liquidity {fmt_usd(liq)} - deep for the long tail"


def rule_volume_h24(m):
    v = m["volume_h24_usd"]
    if v < 1_000:
        return 0, 20, f"24h volume {fmt_usd(v)} - barely traded"
    if v < 10_000:
        return 5, 20, f"24h volume {fmt_usd(v)} - light"
    if v < 100_000:
        return 11, 20, f"24h volume {fmt_usd(v)} - real activity"
    if v < 1_000_000:
        return 16, 20, f"24h volume {fmt_usd(v)} - strong"
    return 20, 20, f"24h volume {fmt_usd(v)} - very heavy"


def rule_volume_trend(trend):
    if trend is None:
        return 7, 15, "no OHLCV history available - neutral"
    recent, prev = trend
    if prev <= 0:
        if recent > 0:
            return 12, 15, "volume appeared in the last 3 h after a quiet spell"
        return 4, 15, "no hourly volume in the last 6 h"
    ratio = recent / prev
    if ratio < 0.4:
        return 2, 15, f"volume fading (last 3 h is {ratio:.0%} of prior 3 h)"
    if ratio < 0.8:
        return 6, 15, f"volume cooling (last 3 h is {ratio:.0%} of prior 3 h)"
    if ratio <= 1.25:
        return 10, 15, f"volume steady (last 3 h is {ratio:.0%} of prior 3 h)"
    if ratio <= 2.5:
        return 13, 15, f"volume rising (last 3 h is {ratio:.0%} of prior 3 h)"
    return 15, 15, f"volume accelerating (last 3 h is {ratio:.0%} of prior 3 h)"


def rule_buy_sell(m):
    buys, sells = m["buys_h1"], m["sells_h1"]
    total = buys + sells
    if total < 5:
        return 4, 15, f"only {total} trades in the last hour - too few to read"
    share = buys / total
    if share < 0.35:
        return 1, 15, f"sellers dominate the last hour ({buys} buys / {sells} sells)"
    if share < 0.45:
        return 5, 15, f"sell-leaning last hour ({buys} buys / {sells} sells)"
    if share < 0.55:
        return 9, 15, f"balanced last hour ({buys} buys / {sells} sells)"
    if share <= 0.70:
        return 13, 15, f"buy-leaning last hour ({buys} buys / {sells} sells)"
    return 15, 15, f"buyers dominate the last hour ({buys} buys / {sells} sells)"


def rule_liquidity_change(m, seen_entry):
    if not seen_entry or seen_entry.get("liquidity_usd") is None:
        return 3, 5, "first sighting - no liquidity history yet"
    prev = seen_entry["liquidity_usd"]
    if prev <= 0:
        return 3, 5, "previous sighting had no measurable liquidity"
    change = (m["liquidity_usd"] - prev) / prev * 100
    if change <= -30:
        return 0, 5, f"liquidity down {abs(change):.0f}% since last sighting"
    if change <= -10:
        return 2, 5, f"liquidity down {abs(change):.0f}% since last sighting"
    if change <= 10:
        return 4, 5, f"liquidity roughly flat ({change:+.0f}%) since last sighting"
    return 5, 5, f"liquidity up {change:.0f}% since last sighting"


def rule_fdv_sanity(m):
    fdv, liq = m["fdv_usd"], m["liquidity_usd"]
    if not fdv or liq <= 0:
        return 1, 5, "cannot sanity-check FDV against liquidity (data missing)"
    ratio = fdv / liq
    if ratio <= 3:
        return 5, 5, f"FDV is {ratio:.1f}x liquidity - closely backed"
    if ratio <= 8:
        return 4, 5, f"FDV is {ratio:.1f}x liquidity - reasonable"
    if ratio <= 20:
        return 2, 5, f"FDV is {ratio:.1f}x liquidity - thin backing"
    return 0, 5, f"FDV is {ratio:.0f}x liquidity - mostly air"


def score_candidate(m, trend, seen_entry):
    rules = [
        ("age",) + rule_age(m),
        ("liquidity",) + rule_liquidity(m),
        ("volume_h24",) + rule_volume_h24(m),
        ("volume_trend",) + rule_volume_trend(trend),
        ("buy_sell_balance",) + rule_buy_sell(m),
        ("liquidity_change",) + rule_liquidity_change(m, seen_entry),
        ("fdv_sanity",) + rule_fdv_sanity(m),
    ]
    total = sum(r[1] for r in rules)
    return total, [
        {"rule": r[0], "points": r[1], "max": r[2], "reason": r[3]}
        for r in rules
    ]


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def cmd_scan(args):
    api = Api()
    now = utcnow()
    scan_id = now.strftime("%Y%m%dT%H%M%SZ")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)

    candidates = {}
    for path, source in (("/networks/%s/new_pools" % NETWORK, "new"),
                         ("/networks/%s/trending_pools" % NETWORK, "trending")):
        doc = api.get(path)
        if not doc:
            print(f"warning: {path} unavailable this pass", file=sys.stderr)
            continue
        for item in doc.get("data", []):
            rec = pool_from_api(item, source)
            addr = rec["pool_address"]
            if not addr:
                continue
            if addr in candidates:
                candidates[addr]["source"] = "new+trending"
            else:
                candidates[addr] = rec
    pools = list(candidates.values())[: args.limit]

    seen = load_json(SEEN_FILE, {})
    watchlist = load_json(WATCHLIST_FILE, {"entries": {}})

    # OHLCV is the expensive call: spend it on the most active candidates.
    ranked = sorted(
        pools,
        key=lambda r: r["metrics"]["volume_h24_usd"]
        + r["metrics"]["liquidity_usd"],
        reverse=True)
    ohlcv_for = {r["pool_address"] for r in ranked[: args.ohlcv_top]}

    records = []
    watches = 0
    for rec in pools:
        m = rec["metrics"]
        trend = None
        if rec["pool_address"] in ohlcv_for:
            trend = fetch_ohlcv_trend(api, rec["pool_address"])
        seen_entry = seen.get(rec["pool_address"])
        score, rules = score_candidate(m, trend, seen_entry)
        gate = None
        if m["buys_h24"] + m["sells_h24"] == 0:
            gate = "no trades at all in the last 24 h"
        verdict = "WATCH" if (score >= args.threshold and not gate) else "SKIP"
        if verdict == "WATCH":
            watches += 1
            entry = watchlist["entries"].get(rec["pool_address"], {})
            entry.update({
                "name": rec["name"],
                "base_token": rec["base_token"],
                "dex": rec["dex"],
                "last_score": score,
                "liquidity_usd": m["liquidity_usd"],
                "volume_h24_usd": m["volume_h24_usd"],
                "last_seen_at": iso(now),
                "times_seen": entry.get("times_seen", 0) + 1,
            })
            entry.setdefault("first_watchlisted_at", iso(now))
            watchlist["entries"][rec["pool_address"]] = entry
        seen[rec["pool_address"]] = {
            "liquidity_usd": m["liquidity_usd"] if m["liquidity_reported"]
            else None,
            "last_seen_at": iso(now),
        }
        records.append({
            "type": "decision",
            "ts": iso(now),
            "scan_id": scan_id,
            "pool_address": rec["pool_address"],
            "base_token": rec["base_token"],
            "name": rec["name"],
            "dex": rec["dex"],
            "source": rec["source"],
            "metrics": m,
            "rules": rules,
            "score": score,
            "threshold": args.threshold,
            "verdict": verdict,
            "gate": gate,
            "reasons": [r["reason"] for r in rules],
        })

    with DECISIONS_FILE.open("a") as fh:
        for rec in records:
            fh.write(json.dumps(rec) + "\n")
        fh.write(json.dumps({
            "type": "scan",
            "ts": iso(now),
            "scan_id": scan_id,
            "evaluated": len(records),
            "watch": watches,
            "skip": len(records) - watches,
            "api_calls": api.calls,
            "api_failures": api.failures,
        }) + "\n")

    watchlist["updated_at"] = iso(now)
    save_json(WATCHLIST_FILE, watchlist)
    save_json(SEEN_FILE, seen)

    print(f"scan {scan_id}: evaluated {len(records)} candidates, "
          f"{watches} WATCH, {len(records) - watches} SKIP "
          f"({api.calls} API calls)")
    for rec in records:
        if rec["verdict"] == "WATCH":
            print(f"  WATCH {rec['score']:>3}  {rec['name']}  "
                  f"liq {fmt_usd(rec['metrics']['liquidity_usd'])}  "
                  f"vol24 {fmt_usd(rec['metrics']['volume_h24_usd'])}")
    if api.failures:
        print("api failures: " + "; ".join(api.failures), file=sys.stderr)
    return 0 if records else 1


def read_decisions():
    if not DECISIONS_FILE.exists():
        return []
    out = []
    for line in DECISIONS_FILE.read_text().splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def cmd_digest(args):
    rows = read_decisions()
    if not rows:
        print("no decisions logged yet - run `python3 scout.py scan` first",
              file=sys.stderr)
        return 1
    scans = [r for r in rows if r.get("type") == "scan"]
    last_scan = scans[-1] if scans else None
    last_id = last_scan["scan_id"] if last_scan else None
    latest = [r for r in rows
              if r.get("type") == "decision" and r.get("scan_id") == last_id]
    total_decisions = sum(1 for r in rows if r.get("type") == "decision")
    total_watch = sum(1 for r in rows
                      if r.get("type") == "decision"
                      and r.get("verdict") == "WATCH")
    watchlist = load_json(WATCHLIST_FILE, {"entries": {}})
    entries = watchlist.get("entries", {})

    lines = []
    lines.append("# LongTail Scout - digest")
    lines.append("")
    lines.append(f"Generated: {iso(utcnow())}")
    if last_scan:
        lines.append(
            f"Last scan: {last_scan['ts']} - {last_scan['evaluated']} "
            f"candidates evaluated, {last_scan['watch']} WATCH, "
            f"{last_scan['skip']} SKIP")
    lines.append(
        f"All time: {total_decisions} decisions logged, "
        f"{total_watch} WATCH verdicts, {len(scans)} scans")
    lines.append("")
    lines.append("## Watchlist")
    lines.append("")
    if entries:
        lines.append("| Pool | Score | Liquidity | 24h volume | DEX | "
                     "First watchlisted |")
        lines.append("|---|---|---|---|---|---|")
        for addr, e in sorted(entries.items(),
                              key=lambda kv: kv[1].get("last_score", 0),
                              reverse=True):
            lines.append(
                f"| {e.get('name', '?')} (`{addr[:6]}...{addr[-4:]}`) "
                f"| {e.get('last_score', '?')} "
                f"| {fmt_usd(e.get('liquidity_usd'))} "
                f"| {fmt_usd(e.get('volume_h24_usd'))} "
                f"| {e.get('dex', '')} "
                f"| {e.get('first_watchlisted_at', '')} |")
    else:
        lines.append("Nothing on the watchlist yet.")
    lines.append("")
    lines.append("## New watches in the last scan")
    lines.append("")
    new_watches = [r for r in latest if r["verdict"] == "WATCH"]
    if new_watches:
        for r in sorted(new_watches, key=lambda r: -r["score"]):
            m = r["metrics"]
            lines.append(
                f"- **{r['name']}** - score {r['score']}/100, "
                f"liquidity {fmt_usd(m['liquidity_usd'])}, "
                f"24h volume {fmt_usd(m['volume_h24_usd'])}, "
                f"pool `{r['pool_address']}`")
            for rule in r["rules"]:
                lines.append(
                    f"  - {rule['rule']}: {rule['points']}/{rule['max']} - "
                    f"{rule['reason']}")
    else:
        lines.append("No WATCH verdicts in the last scan.")
    lines.append("")
    lines.append("## Notable skips (score 40-59, close to the line)")
    lines.append("")
    close = [r for r in latest
             if r["verdict"] == "SKIP" and 40 <= r["score"] < 60]
    if close:
        for r in sorted(close, key=lambda r: -r["score"]):
            m = r["metrics"]
            worst = sorted(r["rules"], key=lambda x: x["points"] - x["max"])[:2]
            why = "; ".join(x["reason"] for x in worst)
            lines.append(
                f"- **{r['name']}** - score {r['score']}/100, "
                f"liquidity {fmt_usd(m['liquidity_usd'])}, "
                f"24h volume {fmt_usd(m['volume_h24_usd'])}. Held back by: "
                f"{why}")
    else:
        lines.append("No close calls in the last scan.")
    lines.append("")
    hard = [r for r in latest if r["verdict"] == "SKIP" and r["score"] < 40]
    gated = [r for r in latest if r.get("gate")]
    lines.append(
        f"Plus {len(hard)} clear skips (score under 40) and {len(gated)} "
        f"pools gated out for having no trades in 24 h. Every decision, "
        f"with full metrics and per-rule reasons, is in "
        f"`log/decisions.jsonl`.")
    lines.append("")
    lines.append("Research only - the scout never trades and never "
                 "touches a wallet.")
    text = "\n".join(lines) + "\n"
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    DIGEST_FILE.write_text(text)
    print(text)
    return 0


def cmd_watch(args):
    print(f"watching: scan every {args.interval}s (Ctrl-C to stop)")
    try:
        while True:
            try:
                cmd_scan(args)
            except Exception as e:  # one bad pass must not kill the loop
                print(f"scan pass failed: {e}", file=sys.stderr)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nstopped")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(
        description="LongTail Scout - Solana long-tail research agent")
    sub = p.add_subparsers(dest="cmd", required=True)

    def scan_args(sp):
        sp.add_argument("--limit", type=int, default=30,
                        help="max candidates evaluated per pass (default 30)")
        sp.add_argument("--ohlcv-top", type=int, default=10,
                        help="how many top candidates get an OHLCV call "
                             "(default 10)")
        sp.add_argument("--threshold", type=int, default=WATCH_THRESHOLD,
                        help=f"WATCH score threshold (default "
                             f"{WATCH_THRESHOLD})")

    scan_args(sub.add_parser("scan", help="one evaluation pass"))
    sub.add_parser("digest", help="render the digest from the decision log")
    wp = sub.add_parser("watch", help="repeat scans on an interval")
    scan_args(wp)
    wp.add_argument("--interval", type=int, default=900,
                    help="seconds between scans (default 900)")

    args = p.parse_args(argv)
    if args.cmd == "scan":
        return cmd_scan(args)
    if args.cmd == "digest":
        return cmd_digest(args)
    if args.cmd == "watch":
        return cmd_watch(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
