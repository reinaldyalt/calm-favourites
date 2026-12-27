"""Calm Favourites: diversified favourite-buying bot for
predicted-predictions-week-01.

Runs outside the make.fun sandbox against predicted.gg paper prediction
markets. The book is a dozen small positions in liquid contracts the
market already prices as likely (0.78-0.93), each near 1.25% of equity,
so no single resolution can wreck a day: MPPM at gamma 10 punishes one
bad split far more than it rewards one good one. Positions are sold
into strength at 0.97, cut if the price falls under 0.55, and flattened
before the deadline. Every race order is tagged mf1.<commit8>.<n>.

Prices and market metadata come from Polymarket's public gamma API;
predicted.gg itself publishes no quotes. Env: CT_API_KEY and
RACE_COMMIT8 required; BOT_STATE_PATH, DRY_RUN=1, ONCE=1 optional.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
GAMMA = "https://gamma-api.polymarket.com"
UA = "calm-favourites/1.0"
PRICE_LO, PRICE_HI = 0.78, 0.93
TAKE_PROFIT, STOP = 0.97, 0.55
POSITION_FRAC = 0.0125
MAX_POSITIONS = 12
MIN_VOLUME_24H = 20000.0
FLATTEN_AFTER = "2027-01-02T21:30:00Z"
NO_NEW_BUYS_AFTER = "2027-01-02T12:00:00Z"
COMMIT8_RE = re.compile(r"^[0-9a-f]{8}$")


def http_json(url, payload=None, key=""):
    headers = {"Accept": "application/json", "User-Agent": UA}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    if key:
        headers["Authorization"] = "Bearer " + key
    req = Request(url, data=data, headers=headers,
                  method="POST" if payload is not None else "GET")
    last = None
    for attempt in range(3):
        try:
            with urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except (HTTPError, URLError, ConnectionError, TimeoutError) as exc:
            last = exc
            if isinstance(exc, HTTPError) and exc.code < 500:
                body = exc.read().decode(errors="replace")[:300]
                raise RuntimeError(f"HTTP {exc.code} {url}: {body}") from exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"request failed {url}: {last}")


def symbol_for(slug, side):
    """predicted.gg symbol for one side of a Polymarket market slug."""
    base = re.sub(r"[^A-Z0-9]+", "_", slug.upper()).strip("_")
    suffix = f"_{side}.POLYMARKET"
    if len(base) + len(suffix) > 64:
        return ""  # predicted.gg shortens long names its own way; skip those
    return base + suffix


def parse_prices(market):
    raw = market.get("outcomePrices") or []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    if len(raw) != 2:
        return None
    try:
        return float(raw[0]), float(raw[1])  # YES, NO
    except (TypeError, ValueError):
        return None


def end_epoch(market):
    raw = market.get("endDate") or ""
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def candidate_markets():
    """Liquid open markets whose favourite side sits in the buy band."""
    now = time.time()
    found = []
    for offset in (0, 100, 200):
        url = (f"{GAMMA}/markets?active=true&closed=false"
               f"&order=volume24hr&ascending=false&limit=100&offset={offset}")
        for market in http_json(url) or []:
            prices = parse_prices(market)
            slug = market.get("slug") or ""
            volume = float(market.get("volume24hr") or 0)
            ends = end_epoch(market)
            if not prices or not slug or volume < MIN_VOLUME_24H:
                continue
            if not (now + 86400 < ends < now + 60 * 86400):
                continue
            side, price = ("YES", prices[0]) if prices[0] >= prices[1] \
                else ("NO", prices[1])
            if PRICE_LO <= price <= PRICE_HI and symbol_for(slug, side):
                found.append({"slug": slug, "side": side, "price": price,
                              "volume": volume, "ends": ends,
                              "symbol": symbol_for(slug, side)})
    # Prefer sooner endings (capital recycles inside the window), then volume.
    found.sort(key=lambda c: (c["ends"], -c["volume"]))
    seen, picks = set(), []
    for cand in found:
        if cand["slug"] in seen:
            continue
        seen.add(cand["slug"])
        picks.append(cand)
    return picks


def market_price(slug, side):
    rows = http_json(f"{GAMMA}/markets?slug={quote(slug)}") or []
    if not rows:
        return None
    prices = parse_prices(rows[0])
    if not prices:
        return None
    return prices[0] if side == "YES" else prices[1]


class Bot:
    def __init__(self):
        self.key = os.environ.get("CT_API_KEY", "").strip()
        self.commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
        self.dry = os.environ.get("DRY_RUN", "") == "1"
        if not self.key and not self.dry:
            raise RuntimeError("CT_API_KEY is required")
        if not COMMIT8_RE.match(self.commit8):
            raise RuntimeError("RACE_COMMIT8 must be 8 hex chars of the submitted commit")
        self.state_path = Path(os.environ.get(
            "BOT_STATE_PATH", str(Path.home() / ".calm-favourites-state.json")))
        try:
            self.state = json.loads(self.state_path.read_text())
        except (OSError, ValueError):
            self.state = {"seq": int(time.time()), "held": {}}

    def save(self):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state))
        tmp.replace(self.state_path)

    def send(self, order):
        self.state["seq"] += 1
        order["client_order_id"] = f"mf1.{self.commit8}.{self.state['seq']}"
        order.setdefault("asset_class", "prediction")
        order.setdefault("type", "market")
        order.setdefault("time_in_force", "gtc")
        if self.dry:
            print("DRY", json.dumps(order))
            return {"order": {"status": "dry-run"}}
        result = http_json(API + "/v1/orders", payload=order, key=self.key)
        status = (result.get("order") or {}).get("status", "?")
        print(f"order {order['client_order_id']} {order['side']} "
              f"{order['symbol']} -> {status}", flush=True)
        return result

    def tradable(self, symbol):
        try:
            doc = http_json(f"{API}/v1/instruments/{quote(symbol, safe='')}",
                            key=self.key)
        except RuntimeError:
            return False
        item = doc.get("instrument", doc)
        return bool(item.get("tradable")) and not item.get("close_only") \
            and item.get("resolution_status") == "open"

    def cycle(self):
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        account = {"equity": "100000"} if self.dry else \
            http_json(API + "/v1/account", key=self.key)
        equity = float(account.get("equity") or 0)
        if equity <= 0:
            raise RuntimeError("equity unavailable")
        positions = {}
        if not self.dry:
            for item in http_json(API + "/v1/positions", key=self.key).get("items", []):
                if float(item.get("qty") or 0) > 0:
                    positions[item["symbol"]] = item
        held_meta = self.state.setdefault("held", {})
        # Exits first: strength, broken thesis, or the deadline flatten.
        for symbol, item in list(positions.items()):
            meta = held_meta.get(symbol, {})
            price = market_price(meta["slug"], meta["side"]) if meta else None
            reason = None
            if now >= FLATTEN_AFTER:
                reason = "deadline flatten"
            elif price is not None and price >= TAKE_PROFIT:
                reason = f"take profit at {price:.3f}"
            elif price is not None and price < STOP:
                reason = f"stop at {price:.3f}"
            if reason:
                print(f"sell {symbol}: {reason}")
                self.send({"symbol": symbol, "side": "sell",
                           "qty": str(item.get("qty"))})
                held_meta.pop(symbol, None)
                positions.pop(symbol, None)
        # Entries: top the book back up to MAX_POSITIONS small favourites.
        if now < NO_NEW_BUYS_AFTER:
            for cand in candidate_markets():
                if len(positions) >= MAX_POSITIONS:
                    break
                if cand["symbol"] in positions or cand["symbol"] in held_meta:
                    continue
                if not self.dry and not self.tradable(cand["symbol"]):
                    continue
                notional = equity * POSITION_FRAC
                print(f"buy {cand['symbol']} px={cand['price']:.3f} "
                      f"vol24h={cand['volume']:.0f} notional=${notional:.0f}")
                self.send({"symbol": cand["symbol"], "side": "buy",
                           "notional": f"{notional:.2f}"})
                held_meta[cand["symbol"]] = {"slug": cand["slug"],
                                             "side": cand["side"]}
                positions[cand["symbol"]] = {"qty": "1"}
        self.save()


def main():
    bot = Bot()
    poll = max(300, int(os.environ.get("POLL_INTERVAL_SEC", "21600")))
    while True:
        try:
            bot.cycle()
        except Exception as exc:
            print(f"cycle error: {exc}", file=sys.stderr, flush=True)
        if os.environ.get("ONCE", "") == "1":
            return 0
        time.sleep(poll)


if __name__ == "__main__":
    raise SystemExit(main())
