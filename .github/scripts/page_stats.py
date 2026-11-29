#!/usr/bin/env python3
"""Read-only Instagram stats for one page: account totals + per-reel insights incl. skip rate and watch time.

Used by .github/workflows/all-pages-stats.yml. Never posts anything. Prints no numbers (this repo's logs are public):
only "<page>: <n> reels read" or an error code. The numbers are written to files that the workflow commits to the
PRIVATE repos.

Env: PAGE (label), IG_ACCESS_TOKEN, IG_USER_ID, IG_API_VERSION (default v23.0), N (latest posts, default 40),
     OUT_DIR (folder to write <page>_latest.md / _latest.json / _history.jsonl).
"""
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

PAGE = os.environ.get("PAGE", "page")
TOKEN = os.environ.get("IG_ACCESS_TOKEN", "")
USER = os.environ.get("IG_USER_ID", "")
VER = os.environ.get("IG_API_VERSION") or "v23.0"
N = int(os.environ.get("N") or 40)
OUT = os.environ.get("OUT_DIR", ".")
# Instagram-login tokens start with "IG" and live on graph.instagram.com; system-user tokens on graph.facebook.com.
HOST = "https://graph.instagram.com" if TOKEN.startswith("IG") else "https://graph.facebook.com"

REEL_METRICS = ["views", "reach", "likes", "comments", "saved", "shares", "total_interactions",
                "ig_reels_avg_watch_time", "ig_reels_video_view_total_time", "reels_skip_rate", "reposts",
                "follows", "profile_visits"]


class ApiError(Exception):
    def __init__(self, code, kind):
        super().__init__(f"{kind} {code}")
        self.code, self.kind = code, kind


def get(path, **params):
    params["access_token"] = TOKEN
    url = f"{HOST}/{VER}/{path}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            err = json.load(e).get("error", {})
        except Exception:
            err = {}
        raise ApiError(err.get("code", e.code), err.get("type", "HTTPError")) from None


def media_list():
    items, after = [], None
    while len(items) < N:
        p = {"fields": "id,caption,timestamp,permalink,media_type,media_product_type,like_count,comments_count",
             "limit": min(50, N - len(items))}
        if after:
            p["after"] = after
        d = get(f"{USER}/media", **p)
        items += d.get("data", [])
        after = d.get("paging", {}).get("cursors", {}).get("after")
        if not after or not d.get("data"):
            break
    return items[:N]


SUPPORTED = None  # metrics this token/API version accepts for reels, learned on the first reel


def insights(mid):
    global SUPPORTED

    def ask(ms):
        d = get(f"{mid}/insights", metric=",".join(ms))
        out = {}
        for m in d.get("data", []):
            v = m.get("values", [{}])
            out[m["name"]] = m.get("total_value", {}).get("value", v[0].get("value") if v else None)
        return out

    if SUPPORTED is None:
        try:
            res = ask(REEL_METRICS)
            SUPPORTED = list(REEL_METRICS)
            return res
        except ApiError as e:
            if e.code in (10, 190, 200):  # permission / token problems: no point trying metric by metric
                raise
            SUPPORTED, res = [], {}
            for m in REEL_METRICS:
                try:
                    res.update(ask([m]))
                    SUPPORTED.append(m)
                except ApiError:
                    pass
            return res
    return ask(SUPPORTED) if SUPPORTED else {}


def num(v):
    return v if isinstance(v, (int, float)) else None


def main():
    if not TOKEN or not USER:
        print(f"{PAGE}: token or user id missing - skipped")
        return 0
    now = dt.datetime.now(dt.timezone.utc)
    try:
        acct = get(USER, fields="username,followers_count,media_count")
        posts = media_list()
    except ApiError as e:
        print(f"{PAGE}: could not read the account ({e})")
        return 1
    rows, failed = [], 0
    for p in posts:
        if p.get("media_product_type") != "REELS":
            continue
        try:
            ins = insights(p["id"])
        except ApiError as e:
            if e.code in (10, 200):
                print(f"{PAGE}: insights refused ({e}) - the token needs instagram_manage_insights")
                return 1
            failed += 1
            ins = {}
        views, reach = num(ins.get("views")), num(ins.get("reach"))
        avg = num(ins.get("ig_reels_avg_watch_time"))
        rows.append({
            "date": now.date().isoformat(), "page": PAGE, "id": p["id"], "posted": p.get("timestamp"),
            "permalink": p.get("permalink"), "title": (p.get("caption") or "").split("\n")[0][:90],
            "views": views, "reach": reach, "likes": num(ins.get("likes", p.get("like_count"))),
            "comments": num(ins.get("comments", p.get("comments_count"))), "saves": num(ins.get("saved")),
            "shares": num(ins.get("shares")), "reposts": num(ins.get("reposts")),
            "follows": num(ins.get("follows")), "profile_visits": num(ins.get("profile_visits")),
            "interactions": num(ins.get("total_interactions")),
            "skip_rate": num(ins.get("reels_skip_rate")),
            "avg_watch_s": round(avg / 1000, 1) if avg is not None else None,
            "total_watch_min": round(ins["ig_reels_video_view_total_time"] / 60000, 1)
            if num(ins.get("ig_reels_video_view_total_time")) is not None else None,
        })

    def per_k(a, b):
        return round(a / b * 1000, 1) if a is not None and b else None

    for r in rows:
        r["shares_per_1k_reach"] = per_k(r["shares"], r["reach"])
        r["saves_per_1k_reach"] = per_k(r["saves"], r["reach"])
        r["follows_per_1k_reach"] = per_k(r["follows"], r["reach"])

    os.makedirs(OUT, exist_ok=True)
    base = os.path.join(OUT, PAGE)
    summary = {"page": PAGE, "username": acct.get("username"), "followers": acct.get("followers_count"),
               "media_count": acct.get("media_count"), "read_at": now.isoformat(timespec="seconds"),
               "metrics_available": SUPPORTED, "reels": rows}
    json.dump(summary, open(base + "_latest.json", "w"), indent=1, ensure_ascii=False)
    with open(base + "_history.jsonl", "a") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    def cell(v, suffix=""):
        return "–" if v is None else f"{v}{suffix}"

    lines = [f"# {PAGE} (@{acct.get('username')}) — Instagram stats",
             "", f"Read {now:%Y-%m-%d %H:%M} UTC · followers {acct.get('followers_count')} · "
                 f"{len(rows)} reels (latest {N} posts). Read-only; made by hmm-verse all-pages-stats.yml.",
             "", "| Posted | Reel | Views | Reach | Skip rate | Avg watch | Shares/1k | Saves/1k | Follows | Likes |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {(r['posted'] or '')[:10]} | [{r['title'] or r['id']}]({r['permalink']}) | "
                     f"{cell(r['views'])} | {cell(r['reach'])} | {cell(r['skip_rate'], '%')} | "
                     f"{cell(r['avg_watch_s'], ' s')} | {cell(r['shares_per_1k_reach'])} | "
                     f"{cell(r['saves_per_1k_reach'])} | {cell(r['follows'])} | {cell(r['likes'])} |")
    if SUPPORTED is not None and len(SUPPORTED) < len(REEL_METRICS):
        lines += ["", "Not available with this token/API version: "
                  + ", ".join(m for m in REEL_METRICS if m not in SUPPORTED)]
    open(base + "_latest.md", "w").write("\n".join(lines) + "\n")
    print(f"{PAGE}: {len(rows)} reels read" + (f", {failed} without insights" if failed else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
