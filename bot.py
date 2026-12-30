#!/usr/bin/env python3
"""Asep Steady Favorites — High-Probability Polymarket Favorites."""
import hashlib, json, math, os, re, sys, subprocess, time
from datetime import datetime
from urllib.parse import urlencode

LIVE = "--live" in sys.argv
CLOSE_MODE = "--close" in sys.argv
DRY = not LIVE and not CLOSE_MODE

PREDICTED_API_URL = os.getenv("PREDICTED_API_URL", "https://api.predicted.gg")
CT_API_URL = os.getenv("CT_API_URL", "https://api.predicted.gg")
API_KEY = os.getenv("CT_API_KEY", "")
COMMIT8 = os.getenv("RACE_COMMIT8", "")[:8]
SEQ_FILE = os.getenv("SEQ_FILE", "seq.json")
DEADLINE = "2027-01-02T23:47:00Z"
BASE_BUDGET, EQ_SOFT, EQ_HARD = 400, 99700, 99400
DEADLINE_TS = datetime.fromisoformat(DEADLINE.replace('Z', '+00:00')).timestamp()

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
            return int(json.load(f).get("seq", 0))
    except:
        return 0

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
    return {i.get("symbol", "").upper(): i for i in items if i.get("tradable") and not i.get("close_only") and "POLYMARKET" in i.get("symbol", "")}

def positions_held():
    data = json.loads(curl(f"{CT_API_URL}/v1/positions"))
    return {p.get("symbol", "").upper(): p for p in data.get("items", [])}

def account_equity():
    data = json.loads(curl(f"{CT_API_URL}/v1/account"))
    return float(data.get("balance", data.get("equity", 100000)))

def make_symbol(slug, side, token_id):
    base = re.sub(r'[^A-Z0-9]+', '_', slug.upper()).strip('_')
    suffix = "_YES.POLYMARKET" if side == "YES" else "_NO.POLYMARKET"
    if len(base) + len(suffix) > 64:
        h = hashlib.sha256(f"{base}:{token_id}".encode()).hexdigest()[:8].upper()
        base = base[:64 - len(suffix) - 9].rstrip('_') + "_" + h
    return base + suffix

def parse_clob(clob):
    try:
        return json.loads(clob) if isinstance(clob, str) else clob
    except:
        return []

def price_from_market(m):
    slug = m.get("slug", "")
    clob_ids = parse_clob(m.get("clobTokenIds", "[]"))
    if len(clob_ids) < 2:
        return None, None, None, None, None, None
    yes_bid = float(m.get("bestBid", 0) or 0)
    yes_ask = float(m.get("bestAsk", 0) or 0)
    if not yes_ask or not yes_ask > 0:
        return None, None, None, None, None, None
    no_bid = 1 - yes_ask
    no_ask = 1 - yes_bid
    spread = yes_ask - yes_bid if yes_bid > 0 else 1
    return yes_bid, yes_ask, no_bid, no_ask, spread, slug

def select_candidates(markets, listed, held, count=24):
    now_ts = time.time()
    six_h = 6 * 3600
    ten_d = 10 * 86400
    strict_candidates = []
    relaxed_candidates = []
    
    for m in markets:
        end_str = m.get("endDate", "")
        if not end_str:
            continue
        try:
            end_ts = datetime.fromisoformat(end_str.replace('Z', '+00:00')).timestamp()
        except:
            continue
        
        # Strict pass: end between now+6h and deadline
        if not (now_ts + six_h <= end_ts <= DEADLINE_TS):
            continue
        
        yes_bid, yes_ask, no_bid, no_ask, spread, slug = price_from_market(m)
        if yes_ask is None:
            continue
        clob_ids = parse_clob(m.get("clobTokenIds", "[]"))
        if len(clob_ids) < 2:
            continue
        
        sym_yes = make_symbol(slug, "YES", clob_ids[0])
        sym_no = make_symbol(slug, "NO", clob_ids[1])
        
        # Only consider symbols that are listed
        listed_yes = sym_yes in listed
        listed_no = sym_no in listed
        if not listed_yes and not listed_no:
            continue
        
        # Strict criteria: ask .88-.975, spread <= .02, bid >= .86
        # For YES: bid=bestBid, ask=bestAsk
        # For NO: bid=1-bestAsk, ask=1-bestBid
        yes_bid_val = yes_bid
        yes_ask_val = yes_ask
        no_bid_val = no_bid
        no_ask_val = no_ask
        
        # Check strict criteria for each side
        for side, sym, bid, ask, listed_side in [
            ("YES", sym_yes, yes_bid_val, yes_ask_val, listed_yes),
            ("NO", sym_no, no_bid_val, no_ask_val, listed_no)
        ]:
            if not listed_side:
                continue
            if sym in held:
                continue
            if not (0.88 <= ask <= 0.975):
                continue
            if spread > 0.02:
                continue
            if bid < 0.86:
                continue
            vol = float(m.get("volume24hr", 0) or 0)
            strict_candidates.append({"symbol": sym, "ask": ask, "volume": vol, "spread": spread, "increment": float(listed[sym].get("price_increment") or 0.001)})
    
    # If strict pass yields < 14, do relaxed pass
    if len(strict_candidates) < 14:
        for m in markets:
            end_str = m.get("endDate", "")
            if not end_str:
                continue
            try:
                end_ts = datetime.fromisoformat(end_str.replace('Z', '+00:00')).timestamp()
            except:
                continue
            
            # Relaxed pass: end <= deadline + 10d
            if end_ts > DEADLINE_TS + ten_d or end_ts <= now_ts + 3600:
                continue
            
            yes_bid, yes_ask, no_bid, no_ask, spread, slug = price_from_market(m)
            if yes_ask is None:
                continue
            clob_ids = parse_clob(m.get("clobTokenIds", "[]"))
            if len(clob_ids) < 2:
                continue
            
            sym_yes = make_symbol(slug, "YES", clob_ids[0])
            sym_no = make_symbol(slug, "NO", clob_ids[1])
            
            listed_yes = sym_yes in listed
            listed_no = sym_no in listed
            if not listed_yes and not listed_no:
                continue
            
            yes_bid_val = yes_bid
            yes_ask_val = yes_ask
            no_bid_val = no_bid
            no_ask_val = no_ask
            
            for side, sym, bid, ask, listed_side in [
                ("YES", sym_yes, yes_bid_val, yes_ask_val, listed_yes),
                ("NO", sym_no, no_bid_val, no_ask_val, listed_no)
            ]:
                if not listed_side:
                    continue
                if sym in held:
                    continue
                if sym in {c["symbol"] for c in strict_candidates}:
                    continue
                if not (0.82 <= ask <= 0.985):
                    continue
                if bid < 0.80:
                    continue
                vol = float(m.get("volume24hr", 0) or 0)
                relaxed_candidates.append({"symbol": sym, "ask": ask, "volume": vol, "spread": spread, "increment": float(listed[sym].get("price_increment") or 0.001)})
    
    # Combine: strict first, then relaxed
    all_candidates = strict_candidates + relaxed_candidates
    # Sort by volume desc, spread asc
    all_candidates.sort(key=lambda x: (-x["volume"], x["spread"]))
    return all_candidates[:count]

def size_position(ask, equity):
    raw_qty = BASE_BUDGET / ask
    qty = float(int(raw_qty * 100)) / 100
    if qty < 5:
        return None
    return qty

def close_all_positions(positions, listed):
    orders = []
    for sym, pos in positions.items():
        if "POLYMARKET" not in sym:
            continue
        qty = float(pos.get("qty", 0) or 0)
        if qty <= 0:
            continue
        orders.append({"symbol": sym, "qty": qty, "side": "SELL", "action": "CLOSE"})
    return orders

def plan_orders(candidates, held, equity):
    orders = []
    gross = 0
    max_gross = equity * 0.10
    for c in candidates:
        sym, ask = c["symbol"], c["ask"]
        if sym in held:
            continue
        qty = size_position(ask, equity)
        if not qty:
            continue
        inc = c.get("increment") or 0.001
        limit = min(0.99, math.ceil(ask / inc - 1e-9) * inc)
        order_cost = qty * limit
        if gross + order_cost > max_gross:
            break
        orders.append({"symbol": sym, "qty": qty, "price": round(limit, 3), "side": "BUY", "action": "OPEN"})
        gross += order_cost
        c["qty"] = qty
    return orders, gross

def submit_order(order, seq):
    oid = f"mf1.{COMMIT8}.{seq}"
    body = {
        "symbol": order["symbol"],
        "asset_class": "prediction",
        "side": order["side"].lower(),
        "type": "limit" if order.get("price") else "market",
        "qty": f"{order['qty']:.2f}",
        "time_in_force": "gtc",
        "client_order_id": oid
    }
    if order.get("price"):
        body["limit_price"] = f"{order['price']:.3f}"
    
    px = f"{order['price']:.3f}" if order.get("price") else "MARKET"
    print(f"  {'[LIVE]' if LIVE else '[DRY]'} {order['side']} {order['qty']:.2f} {order['symbol']} @ {px} ({order['action']}) {oid}")
    if LIVE:
        resp = curl(f"{PREDICTED_API_URL}/v1/orders", body, "POST")
        print(f"    -> {resp[:300]}")
        save_seq(seq + 1)
    return oid

def main():
    if not API_KEY:
        print("Set CT_API_KEY")
        sys.exit(1)
    if LIVE and not re.fullmatch(r"[0-9a-f]{8}", COMMIT8):
        print("Set RACE_COMMIT8 (8 hex chars)")
        sys.exit(1)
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
