"""What do market makers quote for 15-minute crypto combos? (Nov 29 2026, read-only: quotes are requested, NEVER accepted.)

For the 15-minute windows open right now, ask for quotes on combos of k crypto legs (all YES, or all NO) and compare the best quote
with the product of the legs' asks. The request is cancelled straight after. Nothing is bought.

    python3 research/crypto_combos/probe_quotes.py [k ...]   -> appends to research/crypto_combos/quotes.jsonl
"""
import json
import math
import sys
import time

sys.path.insert(0, ".")
from kalshi15m import real as KR                       # noqa: E402
from tennis import api as tapi                         # noqa: E402

COLLECTIONS = ["KXMVECROSSCATEGORY-R", "KXMVECROSSCATEGORY-SHARD1-R"]
SERIES = ["KXBTC15M", "KXETH15M", "KXSOL15M", "KXXRP15M", "KXDOGE15M", "KXNEAR15M", "KXHYPE15M", "KXZEC15M", "KXBNB15M"]
OUT = "research/crypto_combos/quotes.jsonl"
WAIT_S = 30


def fee(p):
    return 0.07 * p * (1 - p)


def open_markets():
    out = []
    for s in SERIES:
        d = tapi.get("/markets", {"series_ticker": s, "status": "open", "limit": 5})
        ms = sorted(d.get("markets", []), key=lambda m: m["close_time"])
        if ms:
            m = ms[0]
            top = tapi.orderbook_top(m["ticker"])
            out.append({"series": s, "ticker": m["ticker"], "event": m["event_ticker"], "close": m["close_time"],
                        "yes_ask": top.get("yes_ask"), "yes_bid": top.get("yes_bid")})
    return out


def probe(client, legs, side, collection):
    asks = [(lg["yes_ask"] if side == "yes" else (1 - lg["yes_bid"] if lg.get("yes_bid") is not None else None)) for lg in legs]
    if any(a is None for a in asks):
        return {"error": "no book"}
    fair = math.prod(asks)
    combo = client._send("POST", f"/multivariate_event_collections/{collection}", body={
        "selected_markets": [{"market_ticker": lg["ticker"], "event_ticker": lg["event"], "side": side} for lg in legs]})
    tk = combo["market_ticker"]
    rid = client._send("POST", "/communications/rfqs", body={"market_ticker": tk, "contracts_fp": "1.00", "rest_remainder": False,
                                                              "replace_existing": True})["id"]
    best, t0, seen = None, time.time(), 0
    try:
        while time.time() - t0 < WAIT_S:
            time.sleep(3)
            qs = [q for q in client.get("/communications/quotes", {"rfq_id": rid, "rfq_user_filter": "self"}).get("quotes", [])
                  if q.get("status") == "open"]
            seen = max(seen, len(qs))
            qs = [q for q in qs if float(q.get("no_bid_dollars") or 0) > 0]
            if qs:
                best = max(qs, key=lambda q: float(q["no_bid_dollars"]))
                break
    finally:
        try:
            client._send("DELETE", f"/communications/rfqs/{rid}")
        except Exception:
            pass
    price = round(1 - float(best["no_bid_dollars"]), 4) if best else None
    return {"combo": tk, "legs": [lg["ticker"] for lg in legs], "side": side, "leg_asks": [round(a, 3) for a in asks],
            "product_of_asks": round(fair, 5), "quote_price_to_buy": price, "quotes_seen": seen,
            "quote_over_product": round(price / fair, 2) if price else None}


def main(ks):
    client = KR.KalshiAPI.from_env(KR.PROD)
    ms = open_markets()
    ms = [m for m in ms if m["yes_ask"] and m["yes_bid"] is not None]
    print(len(ms), "open crypto markets", [m["series"] for m in ms])
    for k in ks:
        for side in ("yes", "no"):
            for col in COLLECTIONS[:1]:
                try:
                    r = probe(client, ms[:k], side, col)
                except Exception as e:
                    r = {"error": repr(e)[:300]}
                r.update({"ts": round(time.time(), 1), "k": k, "collection": col})
                with open(OUT, "a") as f:
                    f.write(json.dumps(r) + "\n")
                print(json.dumps(r))


if __name__ == "__main__":
    main([int(x) for x in sys.argv[1:]] or [2, 3])
