#!/usr/bin/env python3
"""Asep Steady Favorites — High-Probability Polymarket Favorites."""
import json, os, sys, subprocess, time
from urllib.parse import urlencode

LIVE = "--live" in sys.argv
CLOSE_MODE = "--close" in sys.argv
DRY = not LIVE

PREDICTED_API_URL = os.getenv("PREDICTED_API_URL", "https://api.predicted.gg")
CT_API_URL = os.getenv("CT_API_URL", "https://api.predicted.gg")
API_KEY = os.getenv("CT_API_KEY", "")
COMMIT8 = os.getenv("RACE_COMMIT8", "")[:8]
SEQ_FILE = os.getenv("SEQ_FILE", "seq.json")
DEADLINE = "2027-01-02T23:47:00Z"
BASE_BUDGET, EQ_SOFT, EQ_HARD = 400, 99700, 99400

def curl(url, body=None, method="GET", headers=None):
    h = {"Authorization": f"Bearer {API_KEY}"}
    if headers:
        h.update(headers)
    cmd = ["curl", "-s", url, "-X", method, "-H", f"Authorization: Bearer {API_KEY}"]
    if body:
        cmd += ["-H", "Content-Type: application/json", "-d", json.dumps(body)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.stdout

def load_seq():
    try:
        with open(SEQ_FILE) as f:
            return json.load(f).get("seq", int(time.time()))
    except:
        return int(time.time())

def save_seq(seq):
    with open(SEQ_FILE, "w") as f:
        json.dump({"seq": seq}, f)

def gamma_markets(offset=0):
    url = f"https://gamma-api.polymarket.com/markets?active=true&closed=false&order=volume24hr&ascending=false&limit=100&offset={offset}"
    return json.loads(curl(url))

def instruments_listed():
    cursor, items = None, []
    while True:
        params = {"asset_class": "prediction", "resolution_status": "open", "limit": 500}
        if cursor:
            params["cursor"] = cursor
        url = f"{CT_API_URL}/v1/instruments?{urlencode(params)}"
        data = json.loads(curl(url))
        items.extend(data.get("items", []))
        if not data.get("has_more"):
            break
        cursor = data.get("next_cursor")
    return {i.get("symbol", "").upper(): i for i in items if i.get("listed") and "POLYMARKET" in i.get("symbol", "")}

def positions_held():
    data = json.loads(curl(f"{CT_API_URL}/v1/positions"))
    return {p.get("symbol", "").upper(): p for p in data.get("items", [])}

def account_equity():
    data = json.loads(curl(f"{CT_API_URL}/v1/account"))
    return data.get("balance", data.get("equity", 100000))

def make_symbol(slug, token):
    clean = "".join(c if c.isalnum() else "_" for c in slug.upper()).strip("_")
    side = "YES" if token == 0 else "NO"
    name = f"{clean}_{side}.POLYMARKET"
    if len(name) > 64:
        h = hashlib.sha256(f"{slug}:{token}".encode()).hexdigest()[:8].upper()
        name = f"{clean[:64-9]}_{h}"
    return name.upper()

def parse_clob(clob):
    try:
        return json.loads(clob) if isinstance(clob, str) else clob
    except:
        return []

def price_from_market(m):
    slug = m.get("slug", "")
    clob_ids = parse_clob(m.get("clobTokenIds", "[]"))
    if len(clob_ids) < 2:
        return None, None, None, None
    yes_book = m.get("bestBid", 0) or 0
    yes_ask = m.get("bestAsk", 0) or 0
    if not yes_ask or not yes_ask > 0:
        return None, None, None, None
    no_ask = 1 - yes_book if yes_book else None
    no_bid = 1 - yes_ask if yes_ask else None
    spread = yes_ask - yes_book if yes_book else 1
    return yes_ask, no_ask, spread, slug

def select_candidates(markets, listed, held, count=24):
    now_ts = time.time()
    deadline_ts = time.mktime(time.strptime(DEADLINE, "%Y-%m-%dT%H:%M:%SZ"))
    six_h = 6 * 3600
    candidates = []
    for m in markets:
        end_str = m.get("endDate", "")
        if not end_str:
            continue
        try:
            end_ts = time.mktime(time.strptime(end_str, "%Y-%m-%dT%H:%M:%SZ"))
        except:
            continue
        if end_ts < now_ts + six_h or end_ts > deadline_ts + 10 * 86400:
            continue
        yes_ask, no_ask, spread, slug = price_from_market(m)
        if yes_ask is None:
            continue
        clob_ids = parse_clob(m.get("clobTokenIds", "[]"))
        if len(clob_ids) < 2:
            continue
        sym_yes = make_symbol(slug, 0)
        sym_no = make_symbol(slug, 1)
        if sym_yes not in listed and sym_no not in listed:
            continue
        min_ask = min(yes_ask, no_ask) if no_ask else yes_ask
        if min_ask < 0.88 - 0.001:
            continue
        max_ask = max(yes_ask, no_ask) if no_ask else yes_ask
        relaxed = len(candidates) < 14
        if relaxed:
            lo, hi, sp = 0.82, 0.985, 0.03
        else:
            lo, hi, sp = 0.88, 0.975, 0.02
        if max_ask < lo or max_ask > hi:
            continue
        if spread > sp:
            continue
        higher_ask = "YES" if yes_ask > (no_ask or 0) else "NO"
        sym = sym_yes if higher_ask == "YES" else sym_no
        if sym in held:
            continue
        ask = yes_ask if higher_ask == "YES" else no_ask
        vol = float(m.get("volume24hr", 0) or 0)
        candidates.append({"symbol": sym, "ask": ask, "volume": vol, "spread": spread})
    candidates.sort(key=lambda x: (-x["volume"], x["spread"]))
    return candidates[:count]

def size_position(ask, equity):
    raw_qty = 400 / ask
    qty = float(int(raw_qty * 100)) / 100
    if qty < 5:
        return None
    if 400 > equity * 0.10:
        qty = float(int(equity * 0.10 / ask * 100)) / 100
    return qty if qty >= 5 else None

def close_all_positions(positions, listed):
    orders = []
    for sym, pos in positions.items():
        if "POLYMARKET" not in sym:
            continue
        qty = float(pos.get("quantity", 0) or 0)
        if qty <= 0:
            continue
        avg = float(pos.get("average_price", 0) or 0)
        orders.append({"symbol": sym, "qty": qty, "price": max(0.01, avg - 0.01), "side": "SELL", "action": "CLOSE"})
    return orders

def plan_orders(candidates, held, equity):
    orders = []
    gross = 0
    for c in candidates:
        sym, ask = c["symbol"], c["ask"]
        if sym in held:
            continue
        qty = size_position(ask, equity)
        if not qty:
            continue
        orders.append({"symbol": sym, "qty": qty, "price": ask, "side": "BUY", "action": "OPEN"})
        gross += qty * ask
        c["qty"] = qty
    return orders, gross

def submit_order(order, seq):
    oid = f"mf1.{COMMIT8}.{seq}"
    body = {
        "symbol": order["symbol"], "side": order["side"],
        "quantity": round(order["qty"], 2),
        "type": "LIMIT", "time_in_force": "GTC",
        "limit_price": round(order["price"], 3),
        "asset_class": "prediction", "client_order_id": oid
    }
    print(f"  {'[LIVE]' if LIVE else '[DRY]'} {order['side']} {order['qty']:.2f} {order['symbol']} @ {order['price']:.3f} ({order['action']})")
    if LIVE:
        curl(f"{PREDICTED_API_URL}/v1/orders", body, "POST")
        save_seq(seq + 1)
    return oid

def main():
    if CLOSE_MODE:
        positions = positions_held()
        eq = account_equity()
        print(f"Equity: ${eq:,.2f}")
        orders = close_all_positions(positions, {})
        print(f"Close orders planned: {len(orders)}")
        for o in orders:
            print(f"  {'[LIVE]' if LIVE else '[DRY]'} {o['side']} {o['qty']:.2f} {o['symbol']}")
        if LIVE and orders:
            seq = load_seq()
            for o in orders:
                submit_order(o, seq)
                seq += 1
            save_seq(seq)
        return
    if not COMMIT8:
        print("Set RACE_COMMIT8 (8 hex chars)")
        sys.exit(1)
    if LIVE and not API_KEY:
        print("Set CT_API_KEY")
        sys.exit(1)

    eq = account_equity()
    print(f"Equity: ${eq:,.2f} ({'LIVE' if LIVE else 'DRY'})")

    all_markets = []
    for offset in range(0, 2000, 100):
        markets = gamma_markets(offset)
        if not markets:
            break
        all_markets.extend(markets)
        if len(markets) < 100:
            break

    listed = instruments_listed()
    held = positions_held()
    print(f"Listed: {len(listed)}, Held: {len(held)}")

    if eq < EQ_HARD:
        print(f"Equity ${eq} < ${EQ_HARD}, closing all POLYMARKET positions")
        orders = close_all_positions(held, listed)
    elif eq < EQ_SOFT:
        print(f"Equity ${eq} < ${EQ_SOFT}, no new buys")
        candidates = []
        orders = []
    else:
        candidates = select_candidates(all_markets, listed, held)
        orders, gross = plan_orders(candidates, held, eq)
        print(f"Candidates: {len(candidates)}, Orders: {len(orders)}, Gross: ${gross:.2f}")

    if LIVE:
        seq = load_seq()
        for o in orders:
            submit_order(o, seq)
            seq += 1
        save_seq(seq)
    else:
        for o in orders[:10]:
            print(f"  [DRY] {o['side']} {o['qty']:.2f} {o['symbol']} @ {o['price']:.3f}")

if __name__ == "__main__":
    main()
