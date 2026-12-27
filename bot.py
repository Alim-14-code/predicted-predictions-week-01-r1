"""Asep Steady Favorites — diversified high-probability favorites bot.

Race: predicted-predictions-week-01 (MPPM gamma=10, daily UTC splits).
Lesson from prior predicted races: large gross = negative MPPM. This bot
keeps gross low (~10% max), buys many independent favorite contracts
(ask 0.88-0.97, tight spread, resolving inside the race window when
possible) at ~0.4% of equity each, holds to settlement, and stops out
small. No coin-flip (0.4-0.6) contracts, no >0.97 thin-upside contracts.

Dry-run by default. --live places orders, --close flattens prediction
positions. Every order is tagged mf1.<commit8>.<n> with a persisted
sequence counter. Prices/books come from Polymarket's public APIs;
predicted.gg itself serves no quotes. HTTP goes through curl so proxy
environment variables are honored. Stdlib only.

Env: CT_API_KEY (required for --live/--close), RACE_COMMIT8 (required
for --live/--close), SEQ_FILE, PREDICTED_API_URL/CT_API_URL.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

BASE = os.environ.get("PREDICTED_API_URL") or os.environ.get("CT_API_URL") or "https://api.predicted.gg"
DEADLINE_TS = datetime(2027, 1, 2, 23, 47, tzinfo=timezone.utc).timestamp()
ASK_MIN, ASK_MAX = 0.88, 0.975
MAX_SPREAD = 0.02
PER_POSITION_USD = 400.0          # ~0.4% of $100k starting equity
MAX_POSITIONS = 24
GROSS_CAP_FRAC = 0.10
NO_NEW_BUYS_BELOW = 99_700.0
STOP_EQUITY = 99_400.0            # close all below this


def curl_json(url: str, method: str = "GET", body=None, api_key: str = ""):
    cmd = ["curl", "-s", "-m", "30", "-X", method, url,
           "-H", "Accept: application/json",
           "-H", "User-Agent: predicted-predictions-week-01-bot",
           "-w", "\n%{http_code}"]
    if api_key:
        cmd += ["-H", f"Authorization: Bearer {api_key}"]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "-d", json.dumps(body)]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=40).stdout
    text, _, code = out.rpartition("\n")
    try:
        data = json.loads(text) if text.strip() else {}
    except Exception:
        data = {"raw": text[:400]}
    return int(code or 0), data


def contract_symbol(slug: str, side: str, token: str) -> str:
    suffix = f"_{side}.POLYMARKET"
    name = re.sub(r"[^A-Z0-9]+", "_", slug.upper()).strip("_")
    room = 64 - len(suffix)
    if len(name) > room:
        digest = hashlib.sha256(f"{name}:{token}".encode()).hexdigest()[:8].upper()
        name = f"{name[:room - 9].rstrip('_')}_{digest}"
    return name + suffix


def listed_symbols(api_key: str) -> set[str]:
    out, cursor = set(), ""
    while True:
        path = "/v1/instruments?asset_class=prediction&resolution_status=open&limit=500"
        if cursor:
            path += f"&cursor={cursor}"
        code, page = curl_json(BASE + path, api_key=api_key)
        if code != 200:
            raise RuntimeError(f"instruments HTTP {code}: {str(page)[:200]}")
        for i in page.get("items", []):
            if i.get("tradable") and not i.get("close_only"):
                out.add(i["symbol"])
        cursor = page.get("next_cursor") if page.get("has_more") else ""
        if not cursor:
            return out


def candidates(api_key: str):
    """Favorite contracts: ask in band, tight spread, liquid, ending soon."""
    listed = listed_symbols(api_key)
    now = time.time()
    found = {}  # symbol -> dict(token, volume, ends_at)
    for offset in range(0, 2000, 100):
        code, markets = curl_json(
            "https://gamma-api.polymarket.com/markets?active=true&closed=false"
            f"&order=volume24hr&ascending=false&limit=100&offset={offset}")
        if code != 200 or not isinstance(markets, list):
            break
        for m in markets:
            tokens = m.get("positionIds" if m.get("version") == "v2" else "clobTokenIds") or []
            if isinstance(tokens, str):
                try:
                    tokens = json.loads(tokens)
                except Exception:
                    continue
            if not m.get("slug") or len(tokens) != 2:
                continue
            ends = 0.0
            if m.get("endDate"):
                try:
                    ends = datetime.fromisoformat(m["endDate"].replace("Z", "+00:00")).timestamp()
                except Exception:
                    ends = 0.0
            bb, ba = m.get("bestBid"), m.get("bestAsk")  # YES book (gamma GET)
            if bb is None or ba is None:
                continue
            books_side = {"YES": (float(bb), float(ba)),
                          "NO": (round(1 - float(ba), 4), round(1 - float(bb), 4))}
            for side, token in zip(("YES", "NO"), tokens):
                sym = contract_symbol(m["slug"], side, token)
                if sym in listed:
                    bid, ask = books_side[side]
                    found[sym] = {"token": token, "volume": float(m.get("volume24hr") or 0),
                                  "ends_at": ends, "bid": bid, "ask": ask}
        if len(markets) < 100:
            break
    # Books come from gamma bestBid/bestAsk (GET): POST clob /books is
    # blocked in this environment; NO book is the complement of YES.
    rows = [{**c, "symbol": sym, "spread": round(c["ask"] - c["bid"], 4)}
            for sym, c in found.items()]
    def pick(ask_min, end_max):
        sel = [r for r in rows if ask_min <= r["ask"] <= ASK_MAX
               and r["spread"] <= MAX_SPREAD and r["bid"] >= ask_min - 0.02
               and now + 6 * 3600 <= r["ends_at"] <= end_max]
        # one side per event: keep the favorite (higher ask)
        by_event = {}
        for r in sel:
            ev = re.sub(r"_(YES|NO)\.POLYMARKET$", "", r["symbol"])
            if ev not in by_event or r["ask"] > by_event[ev]["ask"]:
                by_event[ev] = r
        sel = sorted(by_event.values(), key=lambda r: (-r["volume"], r["spread"]))
        return sel
    sel = pick(ASK_MIN, DEADLINE_TS)          # resolve inside the window
    if len(sel) < 14:                          # relax: wider band, end <=10d past
        global ASK_MAX
        ASK_MAX = 0.985
        sel = pick(0.82, DEADLINE_TS + 10 * 86400)
    return sel[:MAX_POSITIONS]


class Seq:
    def __init__(self, path: str):
        self.path = Path(path)
        try:
            self.n = int(self.path.read_text().strip())
        except Exception:
            self.n = int(time.time())
    def next(self) -> int:
        self.n += 1
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(str(self.n))
        return self.n


def account_positions(api_key: str):
    code, acct = curl_json(BASE + "/v1/account", api_key=api_key)
    if code != 200:
        raise RuntimeError(f"account HTTP {code}")
    equity = float(acct.get("equity") or 0)
    code, pos = curl_json(BASE + "/v1/positions", api_key=api_key)
    positions = {}
    if code == 200:
        for item in pos.get("items", []):
            positions[str(item["symbol"])] = (float(item.get("qty") or 0), str(item.get("qty") or "0"))
    return equity, positions


def place(api_key, commit8, seq, body):
    body["client_order_id"] = f"mf1.{commit8}.{seq.next()}"
    code, data = curl_json(BASE + "/v1/orders", "POST", body, api_key=api_key)
    status = ((data.get("order") or {}).get("status") if isinstance(data, dict) else None)
    print(f"  {body['side']} {body['symbol']} id={body['client_order_id']} HTTP {code} status={status}")
    if code not in (200, 201, 202):
        print(f"    refused: {str(data)[:250]}", file=sys.stderr)
    return code in (200, 201, 202)


def close_all(api_key, commit8, seq, positions):
    n = 0
    for sym, (qty, qty_text) in positions.items():
        if qty > 0 and sym.endswith(".POLYMARKET"):
            if place(api_key, commit8, seq, {
                    "symbol": sym, "asset_class": "prediction", "side": "sell",
                    "type": "market", "qty": qty_text, "time_in_force": "gtc"}):
                n += 1
    print(f"close orders accepted: {n}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--close", action="store_true")
    args = ap.parse_args()
    api_key = os.environ.get("CT_API_KEY", "").strip()
    if not api_key:
        print("CT_API_KEY required", file=sys.stderr); return 1
    commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
    if (args.live or args.close) and not re.fullmatch(r"[0-9a-f]{8}", commit8):
        print("RACE_COMMIT8 (8 hex, final submitted commit) required for live/close", file=sys.stderr)
        return 1
    seq = Seq(os.environ.get("SEQ_FILE", os.path.expanduser("~/.predicted-predictions-seq")))
    equity, positions = account_positions(api_key)
    held = {s: q for s, (q, _) in positions.items() if q > 0}
    print(f"equity ${equity:,.2f} held={len(held)} mode={'close' if args.close else 'live' if args.live else 'dry-run'}")
    if args.close:
        close_all(api_key, commit8, seq, positions); return 0
    if equity < STOP_EQUITY:
        print(f"STOP: equity below ${STOP_EQUITY:,.0f}")
        if args.live:
            close_all(api_key, commit8, seq, positions)
        return 0
    if equity < NO_NEW_BUYS_BELOW:
        print("no new buys: equity below threshold"); return 0
    picks = candidates(api_key)
    gross_cap = equity * GROSS_CAP_FRAC
    planned = 0.0
    print(f"candidates {len(picks)} (ask {ASK_MIN}-{ASK_MAX}, spread<={MAX_SPREAD}, "
          f"${PER_POSITION_USD:.0f}/pos, gross cap ${gross_cap:,.0f})")
    for r in picks:
        if r["symbol"] in held:
            print(f"  hold {r['symbol']} ask={r['ask']:.3f}"); continue
        if planned + PER_POSITION_USD > gross_cap:
            print("  gross cap reached"); break
        qty = math.floor((PER_POSITION_USD / r["ask"]) * 100) / 100
        if qty < 5:
            continue
        planned += qty * r["ask"]
        ends = datetime.fromtimestamp(r["ends_at"], timezone.utc).strftime("%m-%d %H:%M")
        print(f"  buy {qty:.2f} {r['symbol']} @<={r['ask']:.3f} bid={r['bid']:.3f} "
              f"vol24=${r['volume']:,.0f} ends {ends}UTC")
        if args.live:
            place(api_key, commit8, seq, {
                "symbol": r["symbol"], "asset_class": "prediction", "side": "buy",
                "type": "limit", "qty": f"{qty:.2f}", "limit_price": f"{r['ask']:.3f}",
                "time_in_force": "gtc"})
    print(f"planned new gross ${planned:,.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
