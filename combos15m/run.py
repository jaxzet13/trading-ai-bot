"""4-leg 15-minute crypto COMBOS, REAL MONEY, small (python -m combos15m [dry]).

Account holder, Nov 29: "Do only 4 leg combos since it was profitable and start it with a budget of 5 dollars and put in a small
amount per bet, this isn't replacing anything". Nothing else changes: the live crypto bot keeps trading as before and this runner
only READS its log. Paid from the combo balance (exchange shard 1), separate from the crypto and sports cash.

Signal: the live edge model's own bets (order_intent events with rule edge:* in data/kalshi15m/real_top5_live_log.jsonl). When 4 different
coins have an edge signal in the same 15-minute window, take the 4 most confident (largest predicted edge) as one combo, YES or NO as
the model bets each leg. Backtest (research/crypto_combos, 61 unseen days): 155 four-leg combos, 29% won, +440% a dollar if priced at the
product of the legs, +262% at 50% above it, break-even about 5.4x the product.

Buying (Kalshi RFQ flow, the same as the tennis parlays): POST /multivariate_event_collections/KXMVECROSSCATEGORY-R with the 4 legs,
RFQ for the number of contracts that STAKE buys at the limit price, accept the best market-maker quote only if its price (plus the fee)
is no more than LIMIT_MULT x the product of the legs' current asks (3.0x: well inside the 5.4x break-even). Every quote is logged with
its multiple of the product, so even rejected quotes teach what combos really cost.

Budget: STAKE a combo, BUDGET total at risk. No new combo once realized P&L minus open cost minus this stake would pass -BUDGET.
Stop: touch STOP_COMBOS15M. Log: data/combos15m/log.jsonl.
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "combos15m"
LOG = DATA / "log.jsonl"
STOP = ROOT / "STOP_COMBOS15M"
SRC = ROOT / "data" / "kalshi15m" / "real_top5_live_log.jsonl"
COLLECTION = "KXMVECROSSCATEGORY-R"
LEGS = 4
STAKE = 0.50               # dollars a combo
BUDGET = 5.00              # dollars at risk in total
LIMIT_MULT = 3.0           # accept a quote up to this multiple of the product of the legs' asks
MIN_LEFT_S = 150           # seconds left in the window when the combo is requested
WINDOW_S = 900
QUOTE_WAIT_S = 40
SHARD = 1


def fee(p):
    return 0.07 * p * (1 - p)


def _log(rec):
    DATA.mkdir(parents=True, exist_ok=True)
    rec = {"ts": round(time.time(), 1), **rec}
    with open(LOG, "a") as f:
        f.write(json.dumps(rec) + "\n")
    return rec


def _events():
    return [json.loads(ln) for ln in open(LOG)] if LOG.exists() else []


def pick_legs(intents, legs=LEGS):
    """intents of ONE window (dicts with series, ticker, event, side, edge) -> the `legs` most confident, one per coin, or None."""
    best = {}
    for it in intents:
        s = it["series"]
        if s not in best or (it.get("edge") or 0) > (best[s].get("edge") or 0):
            best[s] = it
    if len(best) < legs:
        return None
    return sorted(best.values(), key=lambda x: -(x.get("edge") or 0))[:legs]


def limit_price(product, mult=LIMIT_MULT):
    """Highest combo price (per contract, before fee) we pay: mult x the product of the legs' asks, never above 0.95."""
    return min(0.95, mult * product)


def contracts_for(stake, limit):
    """Contracts that `stake` buys at the limit price including the fee (2 decimals, rounded down)."""
    return math.floor(stake / (limit + fee(limit)) * 100) / 100


def shard_balance(client):
    bd = {int(x["exchange_index"]): float(x["balance"])
          for x in client.get("/portfolio/balance").get("balance_breakdown") or []}
    return bd.get(SHARD, 0.0)


def realized_and_open(client, notify=None):
    ev = _events()
    fills = [e for e in ev if e.get("event") == "fill"]
    settled = {e["ticker"]: e for e in ev if e.get("event") == "settle"}
    realized = sum(e["pnl"] for e in settled.values())
    open_cost = 0.0
    for f in fills:
        if f["ticker"] in settled:
            continue
        try:
            ss = client.settlements(ticker=f["ticker"])
        except Exception:
            ss = []
        if ss:
            s = ss[0]
            rev = float(s.get("revenue", 0)) / 100
            pnl = round(rev - f["cost"] - f["fee"], 4)
            _log({"event": "settle", "ticker": f["ticker"], "result": s.get("market_result"), "revenue": rev, "pnl": pnl})
            if notify:
                notify("🎲 15m combo settled", [f"{'Won' if pnl > 0 else 'Lost'} {pnl:+.2f} $ on a {LEGS}-leg combo"], pnl > 0)
            realized += pnl
        else:
            open_cost += f["cost"] + f["fee"]
    return realized, open_cost


def buy_combo(client, legs, tops, dry=False, log=print):
    """Request quotes for the combo, buy if inside the limit. -> fill record or None."""
    prices = []
    for lg, top in zip(legs, tops):
        ask = top.get("yes_ask") if lg["side"] == "yes" else top.get("no_ask")
        if not ask or not 0.05 <= ask <= 0.95:
            _log({"event": "skip_leg", "ticker": lg["ticker"], "why": f"ask {ask} outside 5-95c"})
            return None
        prices.append(float(ask))
    product = math.prod(prices)
    limit = limit_price(product)
    n = contracts_for(STAKE, limit)
    if n < 0.5:
        _log({"event": "skip_small", "product": round(product, 5), "limit": round(limit, 4), "contracts": n})
        return None
    combo = client._send("POST", f"/multivariate_event_collections/{COLLECTION}", body={
        "selected_markets": [{"market_ticker": lg["ticker"], "event_ticker": lg["event"], "side": lg["side"]} for lg in legs]})
    tk = combo["market_ticker"]
    rid = client._send("POST", "/communications/rfqs", body={
        "market_ticker": tk, "contracts_fp": f"{n:.2f}", "rest_remainder": False, "replace_existing": True})["id"]
    _log({"event": "rfq", "ticker": tk, "rfq_id": rid, "contracts": n, "legs": [(lg["ticker"], lg["side"]) for lg in legs],
          "leg_asks": prices, "product": round(product, 5), "limit": round(limit, 4), "dry": dry})
    try:
        best, t0, seen = None, time.time(), 0
        while time.time() - t0 < QUOTE_WAIT_S:
            time.sleep(4)
            qs = [q for q in client.get("/communications/quotes", {"rfq_id": rid, "rfq_user_filter": "self"}).get("quotes", [])
                  if q.get("status") == "open" and float(q.get("no_bid_dollars") or 0) > 0]
            seen = max(seen, len(qs))
            if qs:
                best = max(qs, key=lambda q: float(q["no_bid_dollars"]))
                if 1 - float(best["no_bid_dollars"]) + fee(1 - float(best["no_bid_dollars"])) <= limit + fee(limit) + 1e-9:
                    break
        if not best:
            _log({"event": "no_quote", "ticker": tk, "rfq_id": rid})
            return None
        price = round(1 - float(best["no_bid_dollars"]), 4)
        mult = round(price / product, 2)
        _log({"event": "quote", "ticker": tk, "price": price, "multiple_of_product": mult, "quotes_seen": seen})
        if price + fee(price) > limit + fee(limit) + 1e-9:
            _log({"event": "too_expensive", "ticker": tk, "price": price, "multiple_of_product": mult, "limit": round(limit, 4)})
            log(f"  combo quote {price:.3f} = {mult}x the product: over the {LIMIT_MULT}x limit, skipped")
            return None
        if dry:
            _log({"event": "dry_would_buy", "ticker": tk, "price": price, "multiple_of_product": mult})
            return None
        client._send("PUT", f"/communications/rfqs/{rid}/quotes/{best['id']}/accept", body={"accepted_side": "no"})
        for _ in range(10):
            time.sleep(2)
            pos = [p for p in client.positions(ticker=tk) if float(p.get("position_fp") or 0) != 0]
            if pos:
                got = float(pos[0]["position_fp"])
                fills = client.fills(ticker=tk)
                fees = sum(float(f.get("fee_cost") or 0) for f in fills)
                rec = _log({"event": "fill", "ticker": tk, "contracts": got, "price": price, "cost": round(got * price, 4),
                            "fee": round(fees, 4), "product": round(product, 5), "multiple_of_product": mult,
                            "legs": [(lg["ticker"], lg["side"]) for lg in legs], "leg_asks": prices})
                log(f"  combo bought: {got:g} @ {price:.3f} ({mult}x the product)")
                return rec
        _log({"event": "not_filled", "ticker": tk, "rfq_id": rid, "quote": best["id"]})
        return None
    finally:
        try:
            client._send("DELETE", f"/communications/rfqs/{rid}")
        except Exception:
            pass


def _notify(title, lines, good=True):
    try:
        from tennis import notify
        notify.post(title, lines, notify.GREEN if good else 0xEF4444)
    except Exception:
        pass


def run(dry=False, log=print):
    from kalshi15m import real as KR
    from tennis import api as tapi
    client = KR.KalshiAPI.from_env(KR.PROD)
    bal = shard_balance(client)
    _log({"event": "start", "dry": dry, "legs": LEGS, "stake": STAKE, "budget": BUDGET, "limit_mult": LIMIT_MULT, "balance_shard1": bal})
    log(f"15m combos: {LEGS} legs, ${STAKE:.2f} a combo, ${BUDGET:.2f} budget, limit {LIMIT_MULT}x the product, combo balance ${bal:.2f}{' (DRY)' if dry else ''}")
    tried = {e["window"] for e in _events() if e.get("event") in ("try",)}
    offset = SRC.stat().st_size if SRC.exists() else 0
    windows = {}                                              # close_ts -> intents of the model
    while True:
        if STOP.exists():
            log("STOP_COMBOS15M present: stopping"); _log({"event": "stop", "why": "stop file"}); break
        now = time.time()
        try:
            size = SRC.stat().st_size
            if size < offset:
                offset = 0
            with open(SRC, "rb") as f:
                f.seek(offset)
                chunk = f.read()
                offset = f.tell()
            for ln in chunk.decode("utf-8", "replace").splitlines():
                try:
                    e = json.loads(ln)
                except ValueError:
                    continue
                if e.get("event") == "order_intent" and str(e.get("rule", "")).startswith("edge:") and e.get("close_ts"):
                    windows.setdefault(int(e["close_ts"]), []).append(
                        {"series": e["series"], "ticker": e["ticker"], "event": e["event"], "side": e["side"], "edge": e.get("edge")})
        except OSError:
            pass
        for close_ts in sorted(windows):
            left = close_ts - now
            if left < -60:
                del windows[close_ts]; continue
            if close_ts in tried or left < MIN_LEFT_S:
                continue
            legs = pick_legs(windows[close_ts])
            if not legs:
                continue
            tried.add(close_ts)
            _log({"event": "try", "window": close_ts, "legs": [(lg["ticker"], lg["side"], lg["edge"]) for lg in legs]})
            realized, open_cost = realized_and_open(client, _notify)
            if realized - open_cost - STAKE < -BUDGET:
                _log({"event": "skip_budget", "realized": realized, "open": open_cost}); log("  budget used up"); continue
            if shard_balance(client) < STAKE * 1.05:
                _log({"event": "skip_balance", "balance_shard1": shard_balance(client)}); continue
            try:
                tops = [tapi.orderbook_top(lg["ticker"]) for lg in legs]
                rec = buy_combo(client, legs, tops, dry=dry, log=log)
            except Exception as e:
                _log({"event": "error", "why": repr(e)[:300]}); log(f"  combo failed: {e!r}"); rec = None
            if rec:
                _notify("🎲 15m combo bought", [f"{rec['contracts']:g} contracts @ {rec['price'] * 100:.1f}¢ "
                                                f"({rec['multiple_of_product']}x the legs' product) · pays ${rec['contracts']:.2f} if all {LEGS} win"])
        if int(now) % 600 < 6:
            realized_and_open(client, _notify)
        time.sleep(5)
