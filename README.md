# LongTail Scout

A research agent that watches the Solana long tail so a human doesn't
have to refresh a DEX screener all day.

Thousands of new Solana pools appear every week. Most die within hours;
a few turn into something real. Telling them apart by hand means staring
at raw pool data - liquidity, volume, who is buying, who is leaving -
for every single launch. LongTail Scout does that first pass
automatically: it pulls fresh pools from CoinGecko's onchain API, scores
each one against a fixed set of published rules, writes down its
reasoning for every candidate, and keeps a watchlist of the ones that
pass. It never trades, never connects to a wallet, and never signs
anything. It only reads public onchain data and keeps notes.

Built from scratch during the Long Tail hackathon (December 2026).

## What it does

Each scan pass:

1. Fetches the newest Solana pools and the trending Solana pools.
2. For the most active candidates, also fetches hourly OHLCV to measure
   whether volume is rising, steady, or fading.
3. Scores every candidate with the rules below (0-100). A score of 60+
   is a **WATCH** verdict; anything else is a **SKIP**. A pool with zero
   trades in 24 hours is gated out regardless of score.
4. Appends one JSON record per candidate to `log/decisions.jsonl` with
   the raw metrics, the points each rule gave, and a plain-language
   reason for each rule. Nothing is hidden: if the scout liked or
   rejected a pool, the log says exactly why.
5. Updates `state/watchlist.json` with the passing pools, and remembers
   each pool's liquidity so the next scan can tell whether liquidity is
   growing or draining.

`digest` renders the latest state into a readable markdown summary:
the watchlist, the new watches with their full reasoning, and the
near-misses (score 40-59) with what held them back.

## The CoinGecko API's role

CoinGecko's onchain API (GeckoTerminal) is the scout's only data
source - the product does not work without it. Endpoints used:

- `GET /networks/solana/new_pools` - freshly created Solana pools
- `GET /networks/solana/trending_pools` - pools trending right now
- `GET /networks/solana/pools/{address}/ohlcv/hour` - hourly OHLCV,
  used for the volume-trend rule

The client runs keyless against the public API by default. If a
`COINGECKO_API_KEY` environment variable is set, it switches to the
CoinGecko Pro base and sends the key as the `x-cg-pro-api-key` header.
Requests are paced for the public rate limit and retried with backoff
on 429/5xx, so a scan degrades gracefully (it logs what it could
evaluate and what failed) instead of crashing.

## How it uses Solana

Everything the scout evaluates is Solana onchain data: Solana pool
addresses, Solana DEXes (pump.fun, PumpSwap, Meteora, Raydium and
others), liquidity held in Solana pools, and Solana transaction counts.
That is the full extent of the chain interaction - reads of public
onchain data, for research. There is no wallet integration, no
transaction building, and no signing anywhere in the codebase.

## Scoring rules

Deterministic: the same metrics always produce the same score. Every
rule's points and reason are written into the decision log.

| Rule | Max | What it measures |
|---|---|---|
| Age | 15 | Minutes since pool creation. Brand-new pools get nothing; surviving the first hours earns the most. |
| Liquidity | 25 | `reserve_in_usd`. Under $1k earns 0; $250k+ earns full marks. Pools where the API reports no reserve (e.g. bonding curves) earn 0 with the reason noted. |
| 24h volume | 20 | USD volume over the last 24 hours, from under $1k (0) to $1M+ (full marks). |
| Volume trend | 15 | From hourly OHLCV: volume in the last 3 hours vs the 3 before. Fading fast earns 2, steady 10, accelerating 15. Neutral 7 when no OHLCV is available. |
| Buy/sell balance | 15 | Buys vs sells in the last hour. Seller-dominated earns ~0, balanced 9, buyer-dominated 15. Too few trades to read earns 4. |
| Liquidity change | 5 | Current liquidity vs the scout's own previous sighting of the pool. Down 30%+ earns 0, up 10%+ earns 5. First sightings are neutral. |
| FDV sanity | 5 | Fully diluted valuation divided by liquidity. 3x or less is closely backed (5); over 20x is mostly air (0). |

Threshold: **60 / 100 for WATCH**. The threshold is a CLI flag, and
every decision record stores the threshold that was used.

## Running it

Python 3, standard library only - nothing to install.

```bash
python3 scout.py scan                  # one evaluation pass
python3 scout.py digest                # write + print log/digest-latest.md
python3 scout.py watch --interval 900  # scan every 15 minutes
python3 scout.py scan --limit 40 --ohlcv-top 12 --threshold 65
```

Outputs (created at runtime, gitignored):

- `log/decisions.jsonl` - the full decision log
- `log/digest-latest.md` - the latest digest
- `state/watchlist.json` - current watchlist
- `state/pools_seen.json` - liquidity memory for the change rule

## Sample output

`examples/` holds real output from a live run on 4 Dec 2026:
`examples/decisions-sample.jsonl` (one full scan) and
`examples/digest-sample.md` (the digest rendered from it). Headline
numbers from that scan: **30 candidates evaluated, 9 WATCH, 21 SKIP**,
top score 80/100. Excerpt:

> - **QEPE / SOL** - score 79/100, liquidity $130.3k, 24h volume $2.35M
>   - age: 15/15 - 13 h old - survived the early window
>   - liquidity: 20/25 - liquidity $130.3k - solid for the long tail
>   - volume_h24: 20/20 - 24h volume $2.35M - very heavy
>   - buy_sell_balance: 15/15 - buyers dominate the last hour (11405 buys / 4466 sells)
>   - fdv_sanity: 0/5 - FDV is 24x liquidity - mostly air

Note the last line: the scout can put a pool on the watchlist and still
flag, in writing, that its FDV is mostly air. The log is the product.

## Roadmap

- Score decay: re-evaluate watchlist pools on later scans and report
  score movement in the digest, not just new entries.
- A second data angle from the same API: top-pool holders per token,
  to catch single-wallet dominance the current rules can't see.
- Optional webhook/Telegram delivery of the digest for people running
  the watcher long-term.

## License

MIT - see `LICENSE`.
