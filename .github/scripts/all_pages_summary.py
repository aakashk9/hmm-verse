#!/usr/bin/env python3
"""Combine <page>_latest.json files into ALL_PAGES.md: one comparable line per page (last 14 reels).

Usage: all_pages_summary.py <dir with *_latest.json> <output .md>. Prints nothing but a count (public log).
"""
import glob
import json
import os
import statistics
import sys

src, out = sys.argv[1], sys.argv[2]
pages = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(src, "*_latest.json")))]


def med(vals):
    vals = [v for v in vals if isinstance(v, (int, float))]
    return round(statistics.median(vals), 1) if vals else None


def tot(rows, k):
    vals = [r[k] for r in rows if isinstance(r.get(k), (int, float))]
    return sum(vals) if vals else None


def per_k(a, b):
    return round(a / b * 1000, 2) if a is not None and b else None


def c(v, s=""):
    return "–" if v is None else f"{v}{s}"


lines = ["# All pages — Instagram stats (last 14 reels each)", "",
         "Read-only, refreshed daily by hmm-verse `all-pages-stats.yml`. Skip rate = % of views that left in the first "
         "3 s (lower is better). Rates are per 1,000 accounts reached.", "",
         "| Page | Followers | Median views | Reels ≥1k | Median skip rate | Median avg watch | Shares/1k | "
         "Saves/1k | Follows/1k | Read at (UTC) |",
         "|---|---|---|---|---|---|---|---|---|---|"]
for p in pages:
    rows = sorted(p["reels"], key=lambda r: r.get("posted") or "", reverse=True)[:14]
    reach = tot(rows, "reach")
    lines.append(
        f"| {p['page']} (@{p.get('username')}) | {c(p.get('followers'))} | {c(med([r['views'] for r in rows]))} | "
        f"{sum(1 for r in rows if (r.get('views') or 0) >= 1000)} of {len(rows)} | "
        f"{c(med([r['skip_rate'] for r in rows]), '%')} | {c(med([r['avg_watch_s'] for r in rows]), ' s')} | "
        f"{c(per_k(tot(rows, 'shares'), reach))} | {c(per_k(tot(rows, 'saves'), reach))} | "
        f"{c(per_k(tot(rows, 'follows'), reach))} | {p.get('read_at', '')[:16]} |")
lines += ["", "Per-reel tables: `<page>_latest.md` next to this file. Full history: `<page>_history.jsonl`."]
open(out, "w").write("\n".join(lines) + "\n")
print(f"summary: {len(pages)} pages")
