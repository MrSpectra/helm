"""Каскадный fetch исторических цен криптовалют.

Источники в порядке приоритета:
  1. Exchange DB (таблица coin_price_history) - instant, free, без сети
  2. Binance public klines - 1200 req/min, без ключа
  3. CoinCap.io /v2/assets/{id}/history - free
  4. CoinGecko market_chart - last resort (часто 429 на free tier)

Публичный API:
  - fetch_ohlc(ticker, days, vs_currency='czk') -> list[tuple[int, float]]
  - get_source_stats() -> dict
  - clear_cache() -> None

Все sync. Кеш per (ticker, days, vs_currency) TTL 5 минут.
USD/CZK курс кеш TTL 1 час, fallback 24.0.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request
import urllib.parse
from typing import Optional

from helm_core.db import db

logger = logging.getLogger("helm.crypto.sources")

# ── Constants ───────────────────────────────────────────────────

_CACHE_TTL = 5 * 60                  # 5 минут per (ticker, days, ccy)
_FX_TTL = 60 * 60                    # 1 час для USD/CZK
_HTTP_TIMEOUT = 10
_USER_AGENT = "Helm/4.3"
_FX_FALLBACK = 24.0                  # USD->CZK fallback

# Минимум точек в exchange DB, чтобы считать источник пригодным
_EXCHANGE_MIN_POINTS = 10

# Ticker overrides для Binance (если symbol отличается от {TICKER}USDT)
_BINANCE_OVERRIDES: dict[str, str] = {
    # Большинство работает как {TICKER}USDT по умолчанию.
    # Сюда добавляем исключения если нужно.
}

# Ticker -> CoinCap asset_id. По дефолту берём lower(ticker).
# Здесь только те, где id точно отличается.
_COINCAP_OVERRIDES: dict[str, str] = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "SOL": "solana",
    "XRP": "xrp",
    "ADA": "cardano",
    "DOT": "polkadot",
    "AVAX": "avalanche",
    "BNB": "binance-coin",
    "TON": "toncoin",
    "LTC": "litecoin",
    "DOGE": "dogecoin",
    "MATIC": "polygon",
    "LINK": "chainlink",
    "TRX": "tron",
    "ATOM": "cosmos",
}

# Ticker -> CoinGecko id. По дефолту берём из crypto_coins.id по ticker.
_COINGECKO_FALLBACK: dict[str, str] = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "SOL": "solana",
    "TON": "the-open-network",
    "XRP": "ripple",
    "ADA": "cardano",
    "DOT": "polkadot",
    "AVAX": "avalanche-2",
    "BNB": "binancecoin",
    "LTC": "litecoin",
    "DOGE": "dogecoin",
}


# ── State ───────────────────────────────────────────────────────

_lock = threading.Lock()
# (ticker, days, ccy) -> (cached_at_ts, list[(ts_ms, price)])
_cache: dict[tuple[str, int, str], tuple[float, list[tuple[int, float]]]] = {}
_fx_cache: dict[str, tuple[float, float]] = {}  # ccy -> (cached_at, rate)

_source_stats: dict[str, int] = {
    "exchange": 0,
    "binance": 0,
    "coincap": 0,
    "coingecko": 0,
    "fail": 0,
    "cache_hit": 0,
    "persist_rows": 0,
    "volumes_binance": 0,
    "volumes_coingecko": 0,
    "volumes_fail": 0,
}

# (ticker, days) -> (cached_at, list[(ts_ms, vol_usdt)])
_volume_cache: dict[tuple[str, int], tuple[float, list[tuple[int, float]]]] = {}


def get_source_stats() -> dict:
    with _lock:
        return dict(_source_stats)


def clear_cache() -> None:
    with _lock:
        _cache.clear()
        _fx_cache.clear()
        _volume_cache.clear()


# ── Persist в coin_price_history ────────────────────────────────

def _persist_points(ticker: str, points: list[tuple[int, float]], vs_currency: str) -> int:
    """Дозаписывает точки цены в coin_price_history.

    points: [(ts_ms, price_in_vs_currency), ...]
    INSERT с защитой от дублей через WHERE NOT EXISTS по (ticker, recorded_at).
    Возвращает число вставленных строк.
    """
    if not points:
        return 0
    ccy = vs_currency.lower()
    col = None
    if ccy == "czk":
        col = "czk_buy"
    elif ccy == "eur":
        col = "eur_buy"
    else:
        return 0  # persist только для CZK/EUR

    inserted = 0
    try:
        with db() as conn:
            for ts_ms, price in points:
                ts_sec = int(ts_ms) // 1000
                if ts_sec <= 0 or not (price and price > 0):
                    continue
                cur = conn.execute(
                    f"INSERT OR IGNORE INTO coin_price_history (ticker, {col}, recorded_at) "
                    f"VALUES (?, ?, ?)",
                    (ticker.upper(), float(price), ts_sec),
                )
                if cur.rowcount:
                    inserted += cur.rowcount
    except Exception as e:  # noqa: BLE001
        logger.warning("[persist] %s ccy=%s failed: %s", ticker, ccy, e)
        return 0
    if inserted:
        with _lock:
            _source_stats["persist_rows"] += inserted
        logger.info("[persist] %s ccy=%s +%d rows", ticker, ccy, inserted)
    return inserted


# ── HTTP helper ─────────────────────────────────────────────────

def _http_get_json(url: str, timeout: int = _HTTP_TIMEOUT) -> Optional[dict | list]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": _USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


# ── FX: USD -> target currency ──────────────────────────────────

def _usd_to_rate(vs_currency: str) -> float:
    """USD -> vs_currency rate. Cache 1h. Fallback 24.0 для CZK, 1.0 для других."""
    ccy = vs_currency.upper()
    if ccy == "USD":
        return 1.0
    now = time.time()
    cached = _fx_cache.get(ccy)
    if cached and now - cached[0] < _FX_TTL:
        return cached[1]

    # 1) exchangerate.host
    try:
        url = f"https://api.exchangerate.host/convert?from=USD&to={ccy}"
        data = _http_get_json(url, timeout=6)
        if isinstance(data, dict):
            rate = data.get("result") or (data.get("info") or {}).get("rate")
            if rate and float(rate) > 0:
                with _lock:
                    _fx_cache[ccy] = (now, float(rate))
                logger.info("[fx] USD->%s = %.4f via exchangerate.host", ccy, rate)
                return float(rate)
    except Exception as e:  # noqa: BLE001
        logger.warning("[fx] exchangerate.host failed: %s", e)

    # 2) exchange DB: USDT в нужной валюте (если ccy=CZK)
    if ccy == "CZK":
        try:
            with db() as conn:
                row = conn.execute(
                    "SELECT czk_buy FROM coin_price_history "
                    "WHERE ticker='USDT' AND czk_buy IS NOT NULL "
                    "ORDER BY recorded_at DESC LIMIT 1"
                ).fetchone()
            if row and row["czk_buy"]:
                rate = float(row["czk_buy"])
                with _lock:
                    _fx_cache[ccy] = (now, rate)
                logger.info("[fx] USD->CZK = %.4f via exchange USDT", rate)
                return rate
        except Exception as e:  # noqa: BLE001
            logger.warning("[fx] exchange USDT lookup failed: %s", e)

    fallback = _FX_FALLBACK if ccy == "CZK" else 1.0
    logger.warning("[fx] USD->%s fallback %.2f", ccy, fallback)
    with _lock:
        _fx_cache[ccy] = (now, fallback)
    return fallback


# ── Source 1: Exchange DB ────────────────────────────────────────

def _from_exchange(ticker: str, days: int, vs_currency: str) -> list[tuple[int, float]]:
    """Точки из coin_price_history. Возвращает [] если < _EXCHANGE_MIN_POINTS."""
    if vs_currency.lower() not in ("czk", "eur"):
        return []
    col = "czk_buy" if vs_currency.lower() == "czk" else "eur_buy"
    since = int(time.time()) - days * 86400
    try:
        with db() as conn:
            rows = conn.execute(
                f"SELECT recorded_at, {col} AS price FROM coin_price_history "
                "WHERE ticker=? AND recorded_at >= ? AND " + col + " IS NOT NULL "
                "ORDER BY recorded_at ASC",
                (ticker.upper(), since),
            ).fetchall()
    except Exception as e:  # noqa: BLE001
        logger.warning("[exchange] DB error %s: %s", ticker, e)
        return []
    if len(rows) < _EXCHANGE_MIN_POINTS:
        return []
    # Требуем чтобы данные покрывали хотя бы 50% запрошенного окна -
    # иначе для длинных периодов (90/180/365/1095) DB вернёт свой жалкий
    # хвост в 7-30 дней и каскад остановится на нём. Пропускаем дальше.
    span_sec = int(rows[-1]["recorded_at"]) - int(rows[0]["recorded_at"])
    requested_sec = days * 86400
    if requested_sec >= 14 * 86400 and span_sec < requested_sec * 0.5:
        return []
    return [(int(r["recorded_at"]) * 1000, float(r["price"])) for r in rows]


# ── Source 2: Binance ───────────────────────────────────────────

def _binance_symbol(ticker: str) -> str:
    return _BINANCE_OVERRIDES.get(ticker.upper(), f"{ticker.upper()}USDT")


def _binance_interval(days: int) -> tuple[str, int]:
    """Возвращает (interval, limit). Limit = сколько точек надо."""
    if days <= 7:
        return "1h", min(days * 24 + 2, 1000)
    if days <= 30:
        return "4h", min(days * 6 + 2, 1000)
    if days <= 700:
        return "1d", min(days + 2, 1000)
    # >700d: 1d interval cap=1000 не покроет окно. Берём недельные свечи.
    return "1w", min(days // 7 + 2, 1000)


def _from_binance(ticker: str, days: int, vs_currency: str) -> list[tuple[int, float]]:
    symbol = _binance_symbol(ticker)
    interval, limit = _binance_interval(days)
    url = f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval={interval}&limit={limit}"
    try:
        data = _http_get_json(url)
    except Exception as e:  # noqa: BLE001
        logger.warning("[binance] %s failed: %s", symbol, e)
        return []
    if not isinstance(data, list) or not data:
        return []
    # Конверт USDT -> target
    rate = _usd_to_rate(vs_currency)
    # klines: [openTime, open, high, low, close, volume, closeTime, ...]
    points: list[tuple[int, float]] = []
    try:
        for k in data:
            ts_ms = int(k[0])
            close = float(k[4])
            points.append((ts_ms, close * rate))
    except (ValueError, IndexError, TypeError) as e:
        logger.warning("[binance] parse error %s: %s", symbol, e)
        return []
    return points


# ── Source 3: CoinCap ───────────────────────────────────────────

def _coincap_id(ticker: str) -> str:
    return _COINCAP_OVERRIDES.get(ticker.upper(), ticker.lower())


def _coincap_interval(days: int) -> str:
    if days <= 7:
        return "h1"
    if days <= 30:
        return "h6"
    return "d1"


def _from_coincap(ticker: str, days: int, vs_currency: str) -> list[tuple[int, float]]:
    asset_id = _coincap_id(ticker)
    interval = _coincap_interval(days)
    end_ms = int(time.time() * 1000)
    start_ms = end_ms - days * 86400 * 1000
    url = (
        f"https://api.coincap.io/v2/assets/{asset_id}/history"
        f"?interval={interval}&start={start_ms}&end={end_ms}"
    )
    try:
        data = _http_get_json(url)
    except Exception as e:  # noqa: BLE001
        logger.warning("[coincap] %s failed: %s", asset_id, e)
        return []
    if not isinstance(data, dict):
        return []
    items = data.get("data") or []
    if not items:
        return []
    rate = _usd_to_rate(vs_currency)
    points: list[tuple[int, float]] = []
    try:
        for it in items:
            ts = int(it.get("time") or 0)
            px = float(it.get("priceUsd") or 0)
            if ts and px > 0:
                points.append((ts, px * rate))
    except (ValueError, TypeError) as e:
        logger.warning("[coincap] parse error %s: %s", asset_id, e)
        return []
    return points


# ── Source 4: CoinGecko (last resort) ───────────────────────────

def _coingecko_id(ticker: str) -> Optional[str]:
    """Берём id из crypto_coins, если нет - из fallback map."""
    t = ticker.upper()
    if t in _COINGECKO_FALLBACK:
        return _COINGECKO_FALLBACK[t]
    try:
        with db() as conn:
            row = conn.execute(
                "SELECT id FROM crypto_coins WHERE UPPER(ticker)=? LIMIT 1",
                (t,),
            ).fetchone()
        if row:
            return row["id"]
    except Exception:  # noqa: BLE001
        pass
    return t.lower()


def _from_coingecko(ticker: str, days: int, vs_currency: str) -> list[tuple[int, float]]:
    cg_id = _coingecko_id(ticker)
    if not cg_id:
        return []
    interval = "daily" if days >= 2 else "hourly"
    url = (
        f"https://api.coingecko.com/api/v3/coins/{cg_id}/market_chart"
        f"?vs_currency={vs_currency.lower()}&days={days}&interval={interval}"
    )
    try:
        data = _http_get_json(url)
    except Exception as e:  # noqa: BLE001
        logger.warning("[coingecko] %s failed: %s", cg_id, e)
        return []
    if not isinstance(data, dict):
        return []
    prices = data.get("prices") or []
    points: list[tuple[int, float]] = []
    try:
        for p in prices:
            ts_ms = int(p[0])
            px = float(p[1])
            points.append((ts_ms, px))
    except (ValueError, IndexError, TypeError):
        return []
    return points


# ── Public API ──────────────────────────────────────────────────

def fetch_ohlc(
    ticker: str,
    days: int = 30,
    vs_currency: str = "czk",
) -> list[tuple[int, float]]:
    """Каскадный fetch исторических точек цены.

    Returns: список (timestamp_ms, price_<vs_currency>) в хронологическом порядке.
    На полный fail - пустой список.
    """
    ticker_u = ticker.upper()
    ccy = vs_currency.lower()
    key = (ticker_u, days, ccy)

    # Cache check
    now = time.time()
    with _lock:
        cached = _cache.get(key)
        if cached and now - cached[0] < _CACHE_TTL:
            _source_stats["cache_hit"] += 1
            return cached[1]

    # Cascade
    sources = (
        ("exchange", _from_exchange),
        ("binance", _from_binance),
        ("coincap", _from_coincap),
        ("coingecko", _from_coingecko),
    )
    for name, fn in sources:
        try:
            points = fn(ticker_u, days, ccy)
        except Exception as e:  # noqa: BLE001
            logger.warning("[%s] unexpected error %s: %s", name, ticker_u, e)
            continue
        if points and len(points) >= 2:
            logger.info(
                "[fetch_ohlc] %s days=%d ccy=%s -> %s (%d points)",
                ticker_u, days, ccy, name, len(points),
            )
            with _lock:
                _cache[key] = (now, points)
                _source_stats[name] += 1
            # Persist в coin_price_history для сетевых источников (не для exchange -
            # он уже оттуда). Не блокирует ответ - ошибки только в лог.
            if name != "exchange":
                try:
                    _persist_points(ticker_u, points, ccy)
                except Exception as e:  # noqa: BLE001
                    logger.warning("[persist] swallowed %s: %s", ticker_u, e)
            return points

    logger.warning("[fetch_ohlc] %s days=%d ccy=%s -> ALL SOURCES FAILED", ticker_u, days, ccy)
    with _lock:
        _source_stats["fail"] += 1
        # Кешируем пустой результат на короткое время чтобы не бить впустую
        _cache[key] = (now, [])
    return []


# ── Volume cascade ───────────────────────────────────────────────

def _volumes_from_binance(ticker: str, days: int) -> list[tuple[int, float]]:
    """Volume (quote = USDT) per kline для Binance.

    Используем `quote_asset_volume` (index 7) - это уже USDT.
    """
    symbol = _binance_symbol(ticker)
    interval, limit = _binance_interval(days)
    url = f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval={interval}&limit={limit}"
    try:
        data = _http_get_json(url)
    except Exception as e:  # noqa: BLE001
        logger.warning("[volumes/binance] %s failed: %s", symbol, e)
        return []
    if not isinstance(data, list) or not data:
        return []
    out: list[tuple[int, float]] = []
    try:
        for k in data:
            ts_ms = int(k[0])
            # k[5] = base asset volume, k[7] = quote (USDT) volume
            vol_q = float(k[7]) if len(k) >= 8 else float(k[5]) * float(k[4])
            out.append((ts_ms, vol_q))
    except (ValueError, IndexError, TypeError) as e:
        logger.warning("[volumes/binance] parse %s: %s", symbol, e)
        return []
    return out


def _volumes_from_coingecko(ticker: str, days: int) -> list[tuple[int, float]]:
    cg_id = _coingecko_id(ticker)
    if not cg_id:
        return []
    # CoinGecko возвращает total_volumes в vs_currency. Берём USD.
    interval = "daily" if days >= 2 else "hourly"
    url = (
        f"https://api.coingecko.com/api/v3/coins/{cg_id}/market_chart"
        f"?vs_currency=usd&days={days}&interval={interval}"
    )
    try:
        data = _http_get_json(url)
    except Exception as e:  # noqa: BLE001
        logger.warning("[volumes/coingecko] %s failed: %s", cg_id, e)
        return []
    if not isinstance(data, dict):
        return []
    vols = data.get("total_volumes") or []
    out: list[tuple[int, float]] = []
    try:
        for v in vols:
            out.append((int(v[0]), float(v[1])))
    except (ValueError, IndexError, TypeError):
        return []
    return out


def fetch_volumes(ticker: str, days: int = 14) -> list[tuple[int, float]]:
    """Каскадный fetch объёмов в USDT/USD.

    Cascade: Binance -> CoinGecko.
    CoinCap пропускаем - его /history не возвращает volume.

    Cache 5 минут per (ticker, days).
    """
    ticker_u = ticker.upper()
    key = (ticker_u, days)
    now = time.time()
    with _lock:
        cached = _volume_cache.get(key)
        if cached and now - cached[0] < _CACHE_TTL:
            return cached[1]

    for name, fn in (("binance", _volumes_from_binance), ("coingecko", _volumes_from_coingecko)):
        try:
            pts = fn(ticker_u, days)
        except Exception as e:  # noqa: BLE001
            logger.warning("[volumes/%s] unexpected %s: %s", name, ticker_u, e)
            pts = []
        if pts and len(pts) >= 2:
            logger.info("[fetch_volumes] %s days=%d -> %s (%d pts)", ticker_u, days, name, len(pts))
            with _lock:
                _volume_cache[key] = (now, pts)
                _source_stats[f"volumes_{name}"] += 1
            return pts

    logger.warning("[fetch_volumes] %s days=%d -> ALL FAIL", ticker_u, days)
    with _lock:
        _source_stats["volumes_fail"] += 1
        _volume_cache[key] = (now, [])
    return []
