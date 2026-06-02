"""Multi-source price aggregator: CoinGecko → Binance → CryptoCompare → cache.

Replaces price/history/ticks endpoints from crypto.py with coin_id-aware versions.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request
from typing import Optional

from fastapi import APIRouter, HTTPException

from helm_core.db import db
from helm_core.services.crypto_sources import fetch_ohlc

router = APIRouter(prefix="/crypto", tags=["crypto"])

_CG_BASE = "https://api.coingecko.com/api/v3"
_BINANCE_BASE = "https://api.binance.com/api/v3"
_CC_BASE = "https://min-api.cryptocompare.com/data"

CURRENCIES = ("rub", "czk")
PRICE_TTL = 30
_TICK_MAX_AGE = 600
_TICK_MAX_N = 400
_TICK_LIVE_TTL = 4

PERIOD_MAP = {
    "1h":    {"days": 1,    "ttl": 60,   "tail_hours": 1},
    "24h":   {"days": 1,    "ttl": 120,  "tail_hours": None},
    "7d":    {"days": 7,    "ttl": 300,  "tail_hours": None},
    "30d":   {"days": 30,   "ttl": 600,  "tail_hours": None},
    "60d":   {"days": 60,   "ttl": 1200, "tail_hours": None},
    "90d":   {"days": 90,   "ttl": 1800, "tail_hours": None},
    "180d":  {"days": 180,  "ttl": 3600, "tail_hours": None},
    "365d":  {"days": 365,  "ttl": 3600, "tail_hours": None},
    "1095d": {"days": 1095, "ttl": 7200, "tail_hours": None},
}

_BINANCE_MAP: dict[str, str] = {
    "bitcoin": "BTCUSDT", "ethereum": "ETHUSDT",
    "the-open-network": "TONUSDT", "solana": "SOLUSDT",
    "binancecoin": "BNBUSDT", "ripple": "XRPUSDT",
    "cardano": "ADAUSDT", "dogecoin": "DOGEUSDT",
    "tron": "TRXUSDT", "avalanche-2": "AVAXUSDT",
    "polkadot": "DOTUSDT", "litecoin": "LTCUSDT",
    "chainlink": "LINKUSDT", "uniswap": "UNIUSDT",
}

_mem_cache: dict = {}
_cache_lock = threading.Lock()
_tick_buffers: dict[str, list] = {}
_tick_lock = threading.Lock()


def _http_get(url: str, timeout: int = 12) -> dict:
    req = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "Helm/4.0 (crypto-prices)",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def _cached(key: str, ttl: float, fetch):
    now = time.time()
    with _cache_lock:
        entry = _mem_cache.get(key)
        if entry and (now - entry["t"] < ttl):
            return entry["v"], None
    try:
        value = fetch()
    except Exception as e:
        with _cache_lock:
            entry = _mem_cache.get(key)
            if entry:
                return entry["v"], f"stale: {e}"
        return None, str(e)
    with _cache_lock:
        _mem_cache[key] = {"v": value, "t": now}
    return value, None


def _tick_append(coin_id: str, price: dict) -> None:
    if not price or price.get("rub") is None:
        return
    t = int(time.time())
    with _tick_lock:
        buf = _tick_buffers.setdefault(coin_id, [])
        if buf and buf[-1]["t"] == t:
            buf[-1]["rub"] = price["rub"]
            buf[-1]["czk"] = price.get("czk")
            return
        buf.append({"t": t, "rub": price["rub"], "czk": price.get("czk")})
        cutoff = t - _TICK_MAX_AGE
        while buf and buf[0]["t"] < cutoff:
            buf.pop(0)
        if len(buf) > _TICK_MAX_N:
            del buf[: len(buf) - _TICK_MAX_N]


def _get_ticker(coin_id: str) -> str:
    with db() as conn:
        row = conn.execute(
            "SELECT ticker FROM crypto_coins WHERE id=?", (coin_id,)
        ).fetchone()
    return row["ticker"].upper() if row else coin_id[:6].upper()


def _fetch_price_coingecko(coin_id: str) -> dict:
    url = (
        f"{_CG_BASE}/simple/price?ids={coin_id}"
        "&vs_currencies=rub,czk"
        "&include_24hr_change=true&include_24hr_vol=true"
        "&include_market_cap=true&include_last_updated_at=true"
    )
    data = _http_get(url)
    node = data.get(coin_id, {})
    if not node:
        raise RuntimeError(f"CoinGecko: no data for {coin_id}")
    return {
        "rub": node.get("rub"),
        "czk": node.get("czk"),
        "rub_change_24h": node.get("rub_24h_change"),
        "czk_change_24h": node.get("czk_24h_change"),
        "rub_vol_24h": node.get("rub_24h_vol"),
        "czk_vol_24h": node.get("czk_24h_vol"),
        "rub_market_cap": node.get("rub_market_cap"),
        "czk_market_cap": node.get("czk_market_cap"),
        "updated_at": int(time.time()),
        "source": "coingecko",
    }


def _fetch_price_binance(coin_id: str) -> Optional[dict]:
    symbol = _BINANCE_MAP.get(coin_id)
    if not symbol:
        return None
    data = _http_get(f"{_BINANCE_BASE}/ticker/price?symbol={symbol}")
    usdt = float(data.get("price", 0))
    if not usdt:
        return None
    fx = _http_get(f"{_CC_BASE}/price?fsym=USDT&tsyms=RUB,CZK")
    rub_rate = float(fx.get("RUB", 0))
    czk_rate = float(fx.get("CZK", 0))
    if not rub_rate or not czk_rate:
        return None
    return {
        "rub": usdt * rub_rate,
        "czk": usdt * czk_rate,
        "rub_change_24h": None,
        "czk_change_24h": None,
        "rub_vol_24h": None,
        "czk_vol_24h": None,
        "rub_market_cap": None,
        "czk_market_cap": None,
        "updated_at": int(time.time()),
        "source": "binance",
    }


def _fetch_price_cryptocompare(coin_id: str) -> Optional[dict]:
    ticker = _get_ticker(coin_id)
    fx = _http_get(f"{_CC_BASE}/price?fsym={ticker}&tsyms=RUB,CZK")
    rub = float(fx.get("RUB", 0))
    czk = float(fx.get("CZK", 0))
    if not rub or not czk:
        return None
    return {
        "rub": rub,
        "czk": czk,
        "rub_change_24h": None,
        "czk_change_24h": None,
        "rub_vol_24h": None,
        "czk_vol_24h": None,
        "rub_market_cap": None,
        "czk_market_cap": None,
        "updated_at": int(time.time()),
        "source": "cryptocompare",
    }


def fetch_price(coin_id: str) -> dict:
    """Try CoinGecko → Binance → CryptoCompare. Raises on all failure."""
    for fetch_fn in [
        lambda: _fetch_price_coingecko(coin_id),
        lambda: _fetch_price_binance(coin_id),
        lambda: _fetch_price_cryptocompare(coin_id),
    ]:
        try:
            result = fetch_fn()
            if result:
                _tick_append(coin_id, result)
                return result
        except Exception:
            continue
    raise RuntimeError(f"All price sources failed for {coin_id}")


def fetch_history(coin_id: str, vs: str, days: int) -> list:
    ticker = _get_ticker(coin_id)
    points = fetch_ohlc(ticker, days=days, vs_currency=vs)
    if points:
        return [[ts, px] for ts, px in points]
    url = f"{_CG_BASE}/coins/{coin_id}/market_chart?vs_currency={vs}&days={days}"
    data = _http_get(url)
    return data.get("prices") or []


def compute_stats(points: list) -> dict:
    if not points:
        return {
            "min": None, "max": None, "avg": None,
            "first": None, "last": None, "change_pct": None,
        }
    vals = [p[1] for p in points if p and p[1] is not None]
    if not vals:
        return {
            "min": None, "max": None, "avg": None,
            "first": None, "last": None, "change_pct": None,
        }
    first, last = vals[0], vals[-1]
    return {
        "min": min(vals), "max": max(vals),
        "avg": sum(vals) / len(vals),
        "first": first, "last": last,
        "change_pct": ((last - first) / first * 100.0) if first else None,
    }


def get_cached_price(coin_id: str):
    key = f"price_{coin_id}"
    return _cached(key, PRICE_TTL, lambda: fetch_price(coin_id))


def get_cached_history(coin_id: str, vs: str, days: int, ttl: int):
    key = f"hist_{coin_id}_{vs}_{days}"
    return _cached(key, ttl, lambda: fetch_history(coin_id, vs, days))


def prefetch_coin(coin_id: str) -> None:
    def worker():
        try:
            get_cached_price(coin_id)
        except Exception:
            pass
        seen: set = set()
        for period, cfg in PERIOD_MAP.items():
            days = cfg["days"]
            for vs in CURRENCIES:
                if (vs, days) in seen:
                    continue
                seen.add((vs, days))
                try:
                    get_cached_history(coin_id, vs, days, 0)
                except Exception:
                    pass
                time.sleep(1.5)

    threading.Thread(target=worker, daemon=True, name=f"prefetch-{coin_id}").start()


prefetch_coin("the-open-network")


# ── API Endpoints ──────────────────────────────────────────────────

@router.get("/price")
def get_price_endpoint(coin_id: str = "the-open-network"):
    value, err = get_cached_price(coin_id)
    if value is None:
        raise HTTPException(502, err or "price unavailable")
    resp = {"ok": True, **value}
    if err:
        resp["stale"] = err
    return resp


@router.get("/ticks")
def get_ticks_endpoint(coin_id: str = "the-open-network", window: int = 120):
    window = max(10, min(600, window))
    now = time.time()
    with _tick_lock:
        buf = _tick_buffers.get(coin_id, [])
        last_t = buf[-1]["t"] if buf else 0
        buf_empty = len(buf) == 0
    if buf_empty or (now - last_t > _TICK_LIVE_TTL):
        try:
            if buf_empty:
                price = fetch_price(coin_id)
                with _cache_lock:
                    _mem_cache[f"price_{coin_id}"] = {"v": price, "t": now}
            else:
                get_cached_price(coin_id)
        except Exception:
            pass
    cutoff = int(now) - window
    with _tick_lock:
        buf = _tick_buffers.get(coin_id, [])
        ticks = [dict(p) for p in buf if p["t"] >= cutoff]
    latest = ticks[-1] if ticks else None
    return {
        "ok": True, "ticks": ticks, "count": len(ticks),
        "server_t": int(now), "latest": latest, "window_s": window,
    }


@router.get("/history")
def get_history_endpoint(
    coin_id: str = "the-open-network", period: str = "24h", vs: str = "rub"
):
    period = period.lower()
    vs = vs.lower()
    if period not in PERIOD_MAP:
        raise HTTPException(400, f"bad period: {period}. allowed: {list(PERIOD_MAP)}")
    if vs not in CURRENCIES:
        raise HTTPException(400, f"bad vs: {vs}. allowed: rub, czk")
    cfg = PERIOD_MAP[period]
    points, err = get_cached_history(coin_id, vs, cfg["days"], cfg["ttl"])
    if points is None:
        raise HTTPException(502, err or "history unavailable")
    tail_h = cfg.get("tail_hours")
    if tail_h:
        cutoff_ms = int((time.time() - tail_h * 3600) * 1000)
        points = [p for p in points if p and p[0] >= cutoff_ms]
    resp = {
        "ok": True, "period": period, "vs": vs, "coin_id": coin_id,
        "points": points, "stats": compute_stats(points), "count": len(points),
    }
    if err:
        resp["stale"] = err
    return resp


@router.get("/summary")
def get_summary():
    """Compare all active coins: price + 24h/7d/30d change + signal level.

    Returns watchlist coins (crypto_coins) with CoinGecko/Binance prices and a
    simple position-in-range signal (buy_now / watch / hold / sell_now).
    """
    with db() as conn:
        coins = [
            dict(r)
            for r in conn.execute(
                "SELECT id, ticker, name, color FROM crypto_coins "
                "WHERE is_active=1 ORDER BY sort_order"
            ).fetchall()
        ]
    results = []
    watchlist_tickers: set[str] = set()
    fx_czk_per_rub: Optional[float] = None
    for coin in coins:
        cid = coin["id"]
        price, _ = get_cached_price(cid)
        h7, _ = get_cached_history(cid, "rub", 7, 300)
        h30, _ = get_cached_history(cid, "rub", 30, 600)
        entry = {
            **coin,
            "price_rub": None, "price_czk": None,
            "change_24h": None, "change_7d": None, "change_30d": None,
            "position_30d": None, "signal": "no_data",
            "source": "watchlist",
        }
        if price:
            entry["price_rub"] = price.get("rub")
            entry["price_czk"] = price.get("czk")
            entry["change_24h"] = price.get("rub_change_24h")
            if fx_czk_per_rub is None and price.get("rub") and price.get("czk"):
                try:
                    fx_czk_per_rub = float(price["czk"]) / float(price["rub"])
                except Exception:
                    pass
        if h7 and len(h7) >= 2:
            entry["change_7d"] = (
                (h7[-1][1] - h7[0][1]) / h7[0][1] * 100 if h7[0][1] else None
            )
        if h30 and len(h30) >= 2:
            vals = [p[1] for p in h30]
            mn, mx = min(vals), max(vals)
            cur = vals[-1]
            entry["change_30d"] = (
                (cur - vals[0]) / vals[0] * 100 if vals[0] else None
            )
            if mx > mn:
                pos = (cur - mn) / (mx - mn) * 100
                entry["position_30d"] = round(pos, 1)
                chg7 = entry.get("change_7d") or 0
                if pos >= 75 and chg7 >= 20:
                    entry["signal"] = "fomo"
                elif pos <= 20:
                    entry["signal"] = "buy_now"
                elif pos <= 40:
                    entry["signal"] = "watch"
                elif pos >= 80:
                    entry["signal"] = "sell_now"
                elif pos >= 65:
                    entry["signal"] = "prepare_sell"
                else:
                    entry["signal"] = "hold"
        results.append(entry)
        if coin.get("ticker"):
            watchlist_tickers.add(coin["ticker"].upper())

    return {"ok": True, "coins": results}
