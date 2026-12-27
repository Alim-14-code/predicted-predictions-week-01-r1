#!/usr/bin/env python3
"""Predicted Predictions – compact trading bot.

Features (dry‑run by default):
  * fetch account equity & held positions via Predicted API
  * discover open prediction markets from Polymarket Gamma API
  * select up to 14 candidates respecting price, spread & expiry rules
  * compute order size (max $400 or 10 % equity, two‑decimal qty)
  * optionally place BUY (‑‑live) or CLOSE (‑‑close) orders via Predicted API

All HTTP is performed with ``curl`` subprocesses – no third‑party libraries.
"""

import argparse, os, sys, json, subprocess, hashlib, time
from datetime import datetime, timezone, timedelta

# ---------------------------------------------------------------------------
# Configuration – taken from environment or defaults
# ---------------------------------------------------------------------------
CT_API_KEY = os.getenv("CT_API_KEY")
RACE_COMMIT8 = os.getenv("RACE_COMMIT8", "DEADBEEF")  # 8‑hex string
SEQ_FILE = os.getenv("SEQ_FILE", "seq.txt")
BASE_URL = os.getenv("PREDICTED_API_URL") or os.getenv("CT_API_URL") or "https://api.predicted.gg"
ACCOUNT_URL = f"{BASE_URL}/v1/account"
POSITIONS_URL = f"{BASE_URL}/v1/positions"
INSTRUMENTS_URL = f"{BASE_URL}/v1/instruments"
ORDERS_URL = f"{BASE_URL}/v1/orders"
GAMMA_URL = "https://gamma-api.polymarket.com/markets"

HEADERS = ["Authorization: Bearer " + CT_API_KEY] if CT_API_KEY else []

# ---------------------------------------------------------------------------
# Helper: run curl and return parsed JSON (or raw text)
# ---------------------------------------------------------------------------
def curl(method, url, data=None):
    cmd = ["curl", "-s", "-X", method]
    for h in HEADERS:
        cmd += ["-H", h]
    if data is not None:
        cmd += ["-d", json.dumps(data)]
    cmd.append(url)
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"curl error {result.returncode}: {result.stderr}", file=sys.stderr)
        sys.exit(1)
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return result.stdout

# ---------------------------------------------------------------------------
# Persistence of a monotonically increasing sequence number used for client_order_id
# ---------------------------------------------------------------------------
def next_seq():
    try:
        with open(SEQ_FILE, "r") as f:
            seq = int(f.read().strip())
    except Exception:
        seq = 0
    seq += 1
    with open(SEQ_FILE, "w") as f:
        f.write(str(seq))
    return seq

# ---------------------------------------------------------------------------
# Build a deterministic symbol from Polymarket market name & token (YES/NO)
# ---------------------------------------------------------------------------
def make_symbol(name, token):
    # Upper‑case, non‑alnum -> underscore, trim
    base = "".join(c if c.isalnum() else "_" for c in name.upper())
    token_suffix = f"_{token}.POLYMARKET"
    symbol = base + token_suffix
    if len(symbol) > 64:
        # Truncate and append hash fragment
        hashfrag = hashlib.sha256(f"{name}:{token}".encode()).hexdigest()[:8].upper()
        symbol = symbol[:64 - 1 - len(hashfrag)] + "_" + hashfrag
    return symbol

# ---------------------------------------------------------------------------
# Gather open prediction instruments from Predicted (paged)
# ---------------------------------------------------------------------------
def fetch_instruments():
    instruments = []
    cursor = None
    while True:
        params = {
            "asset_class": "prediction",
            "resolution_status": "open",
            "limit": 500,
        }
        if cursor:
            params["cursor"] = cursor
        url = INSTRUMENTS_URL + "?" + "&".join(f"{k}={v}" for k, v in params.items())
        data = curl("GET", url)
        instruments.extend(data.get("results", []))
        cursor = data.get("cursor")
        if not cursor:
            break
    return instruments

# ---------------------------------------------------------------------------
# Pull market data from Polymarket Gamma API (paged by offset 0‑1900 step 100)
# ---------------------------------------------------------------------------
def fetch_gamma_markets():
    markets = []
    for offset in range(0, 2000, 100):
        url = (
            f"{GAMMA_URL}?active=true&closed=false&order=volume24hr"
            f"&ascending=false&limit=100&offset={offset}"
        )
        data = curl("GET", url)
        if isinstance(data, dict) and data.get("markets"):
            markets.extend(data["markets"])
        else:
            break
    return markets

# ---------------------------------------------------------------------------
# Determine best bid / ask for a market (YES vs NO tokens)
# ---------------------------------------------------------------------------
def extract_bid_ask(market):
    # market["tokens"] is a list of token objects with "name" ("YES"/"NO") and "price"
    price_yes = price_no = None
    for t in market.get("tokens", []):
        if t.get("name") == "YES":
            price_yes = float(t.get("price", 0))
        elif t.get("name") == "NO":
            price_no = float(t.get("price", 0))
    # If both present, YES is bid, NO is ask; otherwise invert
    if price_yes is not None and price_no is not None:
        best_bid, best_ask = price_yes, price_no
    elif price_yes is not None:
        best_bid, best_ask = price_yes, 1 - price_yes
    elif price_no is not None:
        best_bid, best_ask = 1 - price_no, price_no
    else:
        best_bid = best_ask = None
    return best_bid, best_ask

# ---------------------------------------------------------------------------
# Candidate selection according to spec
# ---------------------------------------------------------------------------
def select_candidates(markets, now, deadline, min_candidates=14):
    candidates = []
    for m in markets:
        end_ts = int(m.get("endDate", 0)) / 1000  # milliseconds
        end_dt = datetime.fromtimestamp(end_ts, tz=timezone.utc)
        if not (now + timedelta(hours=6) <= end_dt <= deadline):
            continue
        bid, ask = extract_bid_ask(m)
        if bid is None or ask is None:
            continue
        spread = ask - bid
        if not (0.88 <= ask <= 0.975 and spread <= 0.02):
            continue
        # store for later sorting
        candidates.append({
            "market": m,
            "bid": bid,
            "ask": ask,
            "spread": spread,
            "volume": m.get("volume24hr", 0),
        })
    # sort by volume desc, spread asc, keep top N
    candidates.sort(key=lambda x: (-x["volume"], x["spread"]))
    if len(candidates) < min_candidates:
        # relax criteria
        relaxed = []
        for m in markets:
            end_ts = int(m.get("endDate", 0)) / 1000
            end_dt = datetime.fromtimestamp(end_ts, tz=timezone.utc)
            if not (now + timedelta(hours=6) <= end_dt <= deadline + timedelta(days=10)):
                continue
            bid, ask = extract_bid_ask(m)
            if bid is None or ask is None:
                continue
            spread = ask - bid
            if not (0.82 <= ask <= 0.985 and spread <= 0.04):
                continue
            relaxed.append({
                "market": m,
                "bid": bid,
                "ask": ask,
                "spread": spread,
                "volume": m.get("volume24hr", 0),
            })
        relaxed.sort(key=lambda x: (-x["volume"], x["spread"]))
        candidates = relaxed[:min_candidates]
    else:
        candidates = candidates[:min_candidates]
    return candidates

# ---------------------------------------------------------------------------
# Compute order size – $400 gross cap, max 10 % equity, qty rounded down to 0.01
# ---------------------------------------------------------------------------
def compute_qty(equity, ask):
    max_gross = min(400, equity * 0.10)
    qty = int((max_gross / ask) * 100) / 100.0
    return qty

# ---------------------------------------------------------------------------
# Main execution
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Predicted Predictions trading bot")
    parser.add_argument("--live", action="store_true", help="actually place BUY orders")
    parser.add_argument("--close", action="store_true", help="close held positions")
    args = parser.parse_args()

    # 1️⃣ Account snapshot
    acct = curl("GET", ACCOUNT_URL)
    equity = float(acct.get("equity", 0))
    print(f"Equity: ${equity:,.2f}")

    # 2️⃣ Held positions (for close mode & to avoid duplicates)
    held = {}
    if args.close:
        pos = curl("GET", POSITIONS_URL)
        for p in pos.get("results", []):
            symbol = p.get("symbol")
            held[symbol] = p
        print(f"Held positions: {len(held)}")

    # 3️⃣ Market data
    now = datetime.now(timezone.utc)
    deadline = datetime.fromisoformat("2027-01-02T23:47:00+00:00")
    gamma_markets = fetch_gamma_markets()
    candidates = select_candidates(gamma_markets, now, deadline)
    print(f"Selected {len(candidates)} candidate markets")

    orders = []
    seq = next_seq()
    for cand in candidates:
        m = cand["market"]
        # Determine token side (choose side with higher ask)
        bid, ask = cand["bid"], cand["ask"]
        token = "YES" if ask > bid else "NO"
        symbol = make_symbol(m.get("name", "UNKNOWN"), token)
        if symbol in held:
            continue
        qty = compute_qty(equity, ask)
        if qty < 5:
            continue
        if equity < 99700:
            print("Equity below threshold – aborting buys")
            break
        order = {
            "symbol": symbol,
            "qty": qty,
            "price": ask,
            "side": "buy",
            "type": "limit",
            "time_in_force": "gtc",
            "asset_class": "prediction",
            "client_order_id": f"mf1.{RACE_COMMIT8}.{seq}",
        }
        orders.append(order)
        seq += 1
        print(f"Planned BUY {symbol} qty={qty} @ {ask:.3f}")

    # Close mode – sell all held positions if equity low
    if args.close:
        for symbol, pos in held.items():
            qty = float(pos.get("qty", 0))
            if qty <= 0:
                continue
            order = {
                "symbol": symbol,
                "qty": qty,
                "price": None,
                "side": "sell",
                "type": "market",
                "asset_class": "prediction",
                "client_order_id": f"mf1.{RACE_COMMIT8}.{seq}",
            }
            orders.append(order)
            seq += 1
            print(f"Planned SELL {symbol} qty={qty}")

    # 4️⃣ Execute if live
    if args.live:
        for o in orders:
            payload = {
                "symbol": o["symbol"],
                "qty": o["qty"],
                "side": o["side"],
                "type": o["type"],
                "asset_class": o["asset_class"],
                "client_order_id": o["client_order_id"],
            }
            if o["type"] == "limit":
                payload["limit_price"] = round(o["price"], 3)
            resp = curl("POST", ORDERS_URL, payload)
            print(f"Order response: {resp}")
    else:
        print("Dry‑run mode – no orders submitted")

if __name__ == "__main__":
    main()
