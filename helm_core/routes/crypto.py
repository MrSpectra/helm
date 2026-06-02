"""Portfolio + signals for multi-coin crypto tracker.

Price/history/ticks endpoints moved to crypto_prices.py.
This module handles: lots, deposits, portfolio analysis, signals.
"""
from __future__ import annotations

import datetime
import json
import time
import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from helm_core.db import db
from helm_core.routes.crypto_prices import (
    get_cached_price,
    get_cached_history,
    compute_stats,
    CURRENCIES,
    _mem_cache,
    _cache_lock,
    _get_ticker,
)

router = APIRouter(prefix="/crypto", tags=["crypto"])


# ── SQLite portfolio helpers ───────────────────────────────────────
def _pf_load(coin_id: str = "the-open-network") -> dict:
    with db() as conn:
        lots = [dict(r) for r in conn.execute(
            "SELECT id, amount, buy_price, currency, date, note "
            "FROM crypto_lots WHERE coin_id=? ORDER BY created_at",
            (coin_id,)
        ).fetchall()]
        pct_row = conn.execute(
            "SELECT value FROM settings WHERE key=?",
            (f"crypto_target_pct_{coin_id}",)
        ).fetchone()
        mode_row = conn.execute(
            "SELECT value FROM settings WHERE key=?",
            (f"crypto_target_mode_{coin_id}",)
        ).fetchone()
    return {
        "lots": lots,
        "target_pct":  float(pct_row["value"]) if pct_row else 15.0,
        "target_mode": mode_row["value"] if mode_row else "auto",
    }


def _normalize_lot(lot: dict) -> dict:
    try:
        amount = float(lot.get("amount", 0))
    except Exception:
        amount = 0.0
    try:
        buy_price = float(lot.get("buy_price", 0))
    except Exception:
        buy_price = 0.0
    currency = (lot.get("currency") or "rub").lower()
    if currency not in CURRENCIES:
        currency = "rub"
    date = lot.get("date") or datetime.date.today().isoformat()
    return {
        "id":        lot.get("id") or str(uuid.uuid4())[:8],
        "amount":    amount,
        "buy_price": buy_price,
        "currency":  currency,
        "date":      date,
        "note":      (lot.get("note") or "").strip(),
    }


# ── Market analysis ────────────────────────────────────────────────
def _market_stats(coin_id: str, vs: str) -> dict:
    out: dict = {
        "price": None,
        "min_7d": None, "max_7d": None, "avg_7d": None,
        "min_30d": None, "max_30d": None, "avg_30d": None,
        "min_60d": None, "max_60d": None, "avg_60d": None,
        "min_90d": None, "max_90d": None, "avg_90d": None,
        "min_365d": None, "max_365d": None, "avg_365d": None,
        "position_30d": None, "position_60d": None,
        "position_90d": None, "position_365d": None,
        "drawdown_from_high_30d_pct": None,
        "runup_from_low_30d_pct": None,
        "volatility_30d_pct": None,
        "suggested_target_pct": None,
    }

    def _stat(points):
        if not points:
            return None, None, None
        vals = [p[1] for p in points if p and p[1] is not None]
        if not vals:
            return None, None, None
        return min(vals), max(vals), sum(vals) / len(vals)

    def _hist(days, ttl=600):
        key = f"hist_{coin_id}_{vs}_{days}"
        with _cache_lock:
            e = _mem_cache.get(key)
            if e and e.get("v"):
                return e["v"]
        pts, _ = get_cached_history(coin_id, vs, days, ttl)
        return pts

    h7   = _hist(7, 300)
    h30  = _hist(30, 600)
    h60  = _hist(60, 1200)
    h90  = _hist(90, 1800)
    h365 = _hist(365, 3600)

    if h7:
        mn, mx, av = _stat(h7)
        out["min_7d"], out["max_7d"], out["avg_7d"] = mn, mx, av
    if h30:
        mn, mx, av = _stat(h30)
        out["min_30d"], out["max_30d"], out["avg_30d"] = mn, mx, av
        try:
            price = h30[-1][1]
            out["price"] = price
            rng = (mx - mn) if (mx is not None and mn is not None) else 0
            if rng and rng > 0:
                out["position_30d"] = max(0.0, min(100.0, (price - mn) / rng * 100.0))
            if mx and mx > 0:
                out["drawdown_from_high_30d_pct"] = (mx - price) / mx * 100.0
            if mn and mn > 0:
                out["runup_from_low_30d_pct"] = (price - mn) / mn * 100.0
            if av and av > 0:
                vol = (mx - mn) / av * 100.0
                out["volatility_30d_pct"] = vol
                out["suggested_target_pct"] = max(5.0, min(40.0, vol * 0.5))
        except Exception:
            pass
    if h60:
        mn, mx, av = _stat(h60)
        out["min_60d"], out["max_60d"], out["avg_60d"] = mn, mx, av
        if out["price"] is not None and mx is not None and mn is not None and mx > mn:
            out["position_60d"] = max(0.0, min(100.0, (out["price"] - mn) / (mx - mn) * 100.0))
    if h90:
        mn, mx, av = _stat(h90)
        out["min_90d"], out["max_90d"], out["avg_90d"] = mn, mx, av
        if out["price"] is not None and mx is not None and mn is not None and mx > mn:
            out["position_90d"] = max(0.0, min(100.0, (out["price"] - mn) / (mx - mn) * 100.0))
    if h365:
        mn, mx, av = _stat(h365)
        out["min_365d"], out["max_365d"], out["avg_365d"] = mn, mx, av
        if out["price"] is not None and mx is not None and mn is not None and mx > mn:
            out["position_365d"] = max(0.0, min(100.0, (out["price"] - mn) / (mx - mn) * 100.0))
    return out


def _build_signals(pf: dict, agg: dict, avg_cost_native, holding: bool, market: dict, target_pct_effective: float, ticker: str = "TON") -> list:
    signals: list = []
    pos30  = market.get("position_30d")
    pos60  = market.get("position_60d")
    pos90  = market.get("position_90d")
    pos365 = market.get("position_365d")
    dd     = market.get("drawdown_from_high_30d_pct") or 0
    price  = market.get("price")
    pnl_pct = agg["rub"]["pnl_pct"] if agg.get("rub") else None

    def _ctx_line() -> str:
        parts = []
        if pos30 is not None:
            parts.append(f"30д: {pos30:.0f}%")
        if pos60 is not None:
            parts.append(f"60д: {pos60:.0f}%")
        if pos90 is not None:
            parts.append(f"90д: {pos90:.0f}%")
        if pos365 is not None:
            parts.append(f"1г: {pos365:.0f}%")
        return " · ".join(parts) if parts else ""

    def _multi_low() -> bool:
        low_count = sum(1 for p in (pos30, pos60, pos90) if p is not None and p <= 25)
        return low_count >= 2

    def _multi_high() -> bool:
        high_count = sum(1 for p in (pos30, pos60, pos90) if p is not None and p >= 75)
        return high_count >= 2

    ctx = _ctx_line()

    if holding and pnl_pct is not None:
        if pos30 is not None and pos30 >= 85 and pnl_pct >= target_pct_effective:
            signals.append({
                "code": "strong_sell", "tone": "pos", "priority": 100,
                "label": f"🔥 {ticker} в верхних {pos30:.0f}% месячного диапазона + прибыль {pnl_pct:.2f}% - выгодно выводить. [{ctx}]",
                "hint": "Не пытайся поймать пик, выходи на силе. Продай 50-70% позиции.",
            })
        elif pnl_pct >= target_pct_effective:
            near_top = pos30 is not None and pos30 >= 70
            signals.append({
                "code": "sell", "tone": "pos", "priority": 90,
                "label": (f"✅ Прибыль {pnl_pct:.2f}% >= цели {target_pct_effective:.1f}%. " +
                          ("Близко к 30д-максимуму - хороший момент выйти." if near_top
                           else "Цель достигнута, можно фиксировать частями.") +
                          f" [{ctx}]"),
                "hint": "Выводи лесенкой: 30% -> 30% -> 40%.",
            })
        elif pos30 is not None and pos30 >= 75 and pnl_pct > 0:
            signals.append({
                "code": "take_partial", "tone": "warn", "priority": 70,
                "label": f"📈 {ticker} близко к 30д-максимуму ({pos30:.0f}%), прибыль {pnl_pct:.2f}%. Рассмотри частичный вывод. [{ctx}]",
                "hint": "Зафиксируй 20-30% позиции чтобы снять риск.",
            })
        elif pnl_pct is not None and target_pct_effective - pnl_pct <= 2 and pnl_pct > 0:
            remain = target_pct_effective - pnl_pct
            signals.append({
                "code": "almost_target", "tone": "warn", "priority": 60,
                "label": f"⏱ Почти у цели: {pnl_pct:.2f}% из {target_pct_effective:.1f}% (осталось {remain:.2f}%). [{ctx}]",
                "hint": "Если не веришь в дальнейший рост - можно выйти уже сейчас.",
            })

    if pos30 is not None and pos30 <= 20:
        if holding and avg_cost_native and price and price < avg_cost_native:
            discount = (avg_cost_native - price) / avg_cost_native * 100.0
            strength = "сильный" if _multi_low() else "локальный"
            signals.append({
                "code": "dca", "tone": "info", "priority": 95,
                "label": f"💰 Советую докупать - цена на {discount:.1f}% ниже средней, {strength} сигнал. [{ctx}]",
                "hint": "Снизишь среднюю цену. Действуй частями.",
            })
        else:
            strength = "подтверждён на всех ТФ" if _multi_low() else "30д-сигнал"
            signals.append({
                "code": "strong_buy", "tone": "info", "priority": 95,
                "label": f"🎯 Советую закупать - {ticker} в нижних {pos30:.0f}% ({strength}, просадка {dd:.1f}%). [{ctx}]",
                "hint": "Начинай не со всей суммы, оставь резерв.",
            })
    elif pos30 is not None and pos30 <= 35:
        if holding and avg_cost_native and price and price < avg_cost_native * 0.97:
            signals.append({
                "code": "soft_dca", "tone": "info", "priority": 75,
                "label": f"💵 Цена ниже средней. Можно понемногу докупать ({pos30:.0f}% 30д). [{ctx}]",
                "hint": "Не спешить. Если упадёт ниже - докупать активнее.",
            })
        elif not holding:
            signals.append({
                "code": "buy_zone", "tone": "info", "priority": 55,
                "label": f"📉 {ticker} в нижней трети 30д-диапазона ({pos30:.0f}%). [{ctx}]",
                "hint": "Разбей на 2-3 захода.",
            })

    if holding and pnl_pct is not None and pnl_pct < -10 and pos30 is not None and pos30 <= 30:
        extra = " Все таймфреймы подтверждают просадку." if _multi_low() else ""
        signals.append({
            "code": "drawdown_dca", "tone": "warn", "priority": 80,
            "label": f"🔻 Минус {abs(pnl_pct):.2f}% + рынок внизу диапазона.{extra} Рассмотри усреднение. [{ctx}]",
            "hint": "Не больше 25% свободного кэша за раз.",
        })
    elif holding and pnl_pct is not None and pnl_pct < 0 and (pos30 is None or pos30 > 35):
        signals.append({
            "code": "hold_loss", "tone": "neg", "priority": 40,
            "label": f"🔻 Минус {abs(pnl_pct):.2f}% и цена не на дне - выводить смысла мало. Держи. [{ctx}]",
            "hint": "Лучший момент усреднения - глубокая просадка (нижние 20-30% диапазона).",
        })

    if _multi_high() and not any(s["code"] in ("strong_sell", "sell", "take_partial") for s in signals):
        signals.append({
            "code": "multi_tf_high", "tone": "warn", "priority": 65,
            "label": f"⚠️ {ticker} в верхней зоне на нескольких таймфреймах. Осторожно с покупками. [{ctx}]",
            "hint": "Высокая позиция на 30д+90д - вероятна коррекция.",
        })

    if not signals:
        if pos30 is not None:
            if 40 <= pos30 <= 60:
                signals.append({"code": "neutral", "tone": "muted", "priority": 10,
                    "label": f"⏸ Нейтрально - {ticker} в середине диапазона. [{ctx}]",
                    "hint": ""})
            elif pos30 < 40:
                signals.append({"code": "mild_buy", "tone": "info", "priority": 20,
                    "label": f"📉 {ticker} в нижней части диапазона. Можно присматриваться. [{ctx}]",
                    "hint": ""})
            else:
                signals.append({"code": "mild_sell", "tone": "warn", "priority": 20,
                    "label": f"📈 {ticker} в верхней части диапазона. Новые покупки рискованны. [{ctx}]",
                    "hint": ""})
        else:
            signals.append({"code": "no_data", "tone": "muted", "priority": 0,
                "label": "Нет рыночных данных. Подожди пока прогреется история.", "hint": ""})

    signals.sort(key=lambda s: -s["priority"])
    return signals


def _analyze_portfolio(pf: dict, current: dict, coin_id: str = "the-open-network") -> dict:
    rub = current.get("rub") or 0
    czk = current.get("czk") or 0
    rub_to_czk = (czk / rub) if rub else None

    lots_out = []
    total_cost   = {"rub": 0.0, "czk": 0.0}
    total_value  = {"rub": 0.0, "czk": 0.0}
    total_amount = {"rub": 0.0, "czk": 0.0}
    total_amount_all = 0.0

    for lot in pf.get("lots", []):
        cur = lot["currency"]
        cost  = lot["amount"] * lot["buy_price"]
        val_native = lot["amount"] * (rub if cur == "rub" else czk)
        pnl_native = val_native - cost
        pnl_pct    = ((pnl_native / cost) * 100.0) if cost else None
        lots_out.append({
            **lot,
            "cost": cost, "value": val_native,
            "pnl": pnl_native, "pnl_pct": pnl_pct,
            "break_even": pnl_native >= 0,
            "unit_price": rub if cur == "rub" else czk,
        })
        total_amount_all += lot["amount"]
        total_amount[cur] += lot["amount"]
        total_cost[cur]   += cost
        total_value[cur]  += val_native

    avg_cost = {
        "rub": (total_cost["rub"] / total_amount["rub"]) if total_amount["rub"] else None,
        "czk": (total_cost["czk"] / total_amount["czk"]) if total_amount["czk"] else None,
    }

    agg: dict = {}
    for disp in CURRENCIES:
        cost  = total_cost[disp]
        value = total_value[disp]
        other = "czk" if disp == "rub" else "rub"
        if rub_to_czk:
            if disp == "rub":
                cost  += total_cost[other]  / rub_to_czk
                value += total_value[other] / rub_to_czk
            else:
                cost  += total_cost[other]  * rub_to_czk
                value += total_value[other] * rub_to_czk
        pnl     = value - cost
        pnl_pct = ((pnl / cost) * 100.0) if cost else None
        agg[disp] = {"cost": cost, "value": value, "pnl": pnl, "pnl_pct": pnl_pct}

    market     = _market_stats(coin_id, "rub")
    market_czk = _market_stats(coin_id, "czk")

    target_mode = pf.get("target_mode", "auto")
    user_target = float(pf.get("target_pct", 15.0) or 0.0)
    suggested   = market.get("suggested_target_pct")
    target_eff  = suggested if (target_mode == "auto" and suggested is not None) else user_target

    holding = total_amount_all > 0
    avg_cost_rub = avg_cost["rub"]
    if avg_cost_rub is None and avg_cost["czk"] is not None and rub_to_czk:
        avg_cost_rub = avg_cost["czk"] / rub_to_czk

    ticker = _get_ticker(coin_id)
    signals = _build_signals(pf, agg, avg_cost_rub, holding, market, target_eff, ticker)
    primary = signals[0] if signals else None

    return {
        "lots":                  lots_out,
        "total_amount":          total_amount_all,
        "aggregate":             agg,
        "avg_cost":              avg_cost,
        "target_pct":            user_target,
        "target_mode":           target_mode,
        "target_effective_pct":  target_eff,
        "target_suggested_pct":  suggested,
        "market":                market,
        "market_czk":            market_czk,
        "signals":               signals,
        "recommendation":        primary or {"code": "no_data", "tone": "muted", "label": "-", "hint": ""},
        "price": {
            "rub": rub, "czk": czk,
            "rub_change_24h": current.get("rub_change_24h"),
            "czk_change_24h": current.get("czk_change_24h"),
            "updated_at": current.get("updated_at"),
        },
    }


# ── Deposits helpers ───────────────────────────────────────────────
def _deposits_load(coin_id: str = "the-open-network") -> list:
    with db() as conn:
        rows = conn.execute(
            "SELECT id, amount, currency, date, note FROM crypto_deposits "
            "WHERE coin_id=? ORDER BY date, created_at",
            (coin_id,)
        ).fetchall()
    return [dict(r) for r in rows]


def _deposits_summary(deposits: list, rub: float, czk: float) -> dict:
    total_rub = 0.0
    total_czk = 0.0
    rub_to_czk = (czk / rub) if rub else None
    for d in deposits:
        if d["currency"] == "rub":
            total_rub += d["amount"]
            if rub_to_czk:
                total_czk += d["amount"] * rub_to_czk
        else:
            total_czk += d["amount"]
            if rub_to_czk:
                total_rub += d["amount"] / rub_to_czk
    return {"total_rub": total_rub, "total_czk": total_czk}


# ── API Endpoints ──────────────────────────────────────────────────

@router.get("/portfolio")
def get_portfolio(coin_id: str = "the-open-network"):
    pf = _pf_load(coin_id)
    price, err = get_cached_price(coin_id)
    if price is None:
        raise HTTPException(502, err or "price unavailable")
    analysis = _analyze_portfolio(pf, price, coin_id)
    deps = _deposits_load(coin_id)
    rub = (price or {}).get("rub") or 0
    czk = (price or {}).get("czk") or 0
    analysis["deposits"] = deps
    analysis["deposits_summary"] = _deposits_summary(deps, rub, czk)
    resp = {"ok": True, **analysis}
    if err:
        resp["stale"] = err
    return resp


class LotBody(BaseModel):
    id: Optional[str] = None
    amount: float = 0
    buy_price: float = 0
    currency: str = "rub"
    date: Optional[str] = None
    note: str = ""
    coin_id: str = "the-open-network"


@router.post("/portfolio/save")
def save_lot(body: LotBody):
    lot = _normalize_lot(body.dict())
    if lot["amount"] <= 0:
        raise HTTPException(400, "amount должно быть > 0")
    if lot["buy_price"] <= 0:
        raise HTTPException(400, "buy_price должно быть > 0")
    with db() as conn:
        conn.execute(
            "INSERT INTO crypto_lots (id, amount, buy_price, currency, date, note, coin_id, created_at) "
            "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
            "amount=excluded.amount, buy_price=excluded.buy_price, currency=excluded.currency, "
            "date=excluded.date, note=excluded.note, coin_id=excluded.coin_id",
            (lot["id"], lot["amount"], lot["buy_price"], lot["currency"],
             lot["date"], lot["note"], body.coin_id, time.time()),
        )
        conn.commit()
    budget_warning = None
    try:
        from helm_core import settings_store as _ss
        cost = float(lot["amount"]) * float(lot["buy_price"])
        cur = (lot["currency"] or "rub").lower()
        if cur == "czk":
            cost_czk = cost
        elif cur == "usd":
            cost_czk = cost * 22.7
        elif cur == "eur":
            cost_czk = cost * 24.5
        else:
            cost_czk = cost * 0.26
        raw = _ss.get("crypto_free_budget_czk") or 0
        current = float(raw)
        if current > 0 and cost_czk > 0:
            if cost_czk > current + 1e-9:
                budget_warning = (
                    f"Покупка на {cost_czk:,.0f} Kč превышает свободные {current:,.0f} Kč "
                    f"на {cost_czk - current:,.0f} Kč - бюджет обнулён. "
                    f"Пополни, если завёл новые средства."
                )
            new_czk = max(0.0, current - cost_czk)
            _ss.set("crypto_free_budget_czk", new_czk)
            _ss.set("crypto_free_budget_usd", new_czk / 22.7)
            _ss.set("crypto_free_budget_updated_at", int(time.time()))
    except Exception as _e:
        print(f"[crypto] budget auto-deduct skipped: {_e}")
    resp = {"ok": True, "lot": lot}
    if budget_warning:
        resp["budget_warning"] = budget_warning
    return resp


class DeleteLotBody(BaseModel):
    id: str


@router.post("/portfolio/delete")
def delete_lot(body: DeleteLotBody):
    with db() as conn:
        conn.execute("DELETE FROM crypto_lots WHERE id=?", (body.id,))
        conn.commit()
    return {"ok": True}


@router.get("/deposits")
def get_deposits(coin_id: str = "the-open-network"):
    deps = _deposits_load(coin_id)
    price, _ = get_cached_price(coin_id)
    rub = (price or {}).get("rub") or 0
    czk = (price or {}).get("czk") or 0
    return {"ok": True, "deposits": deps, "summary": _deposits_summary(deps, rub, czk)}


class DepositBody(BaseModel):
    id: Optional[str] = None
    amount: float = 0
    currency: str = "rub"
    date: Optional[str] = None
    note: str = ""
    coin_id: str = "the-open-network"


@router.post("/deposits/add")
def add_deposit(body: DepositBody):
    if not (body.amount > 0):
        raise HTTPException(400, "amount должно быть > 0")
    cur = (body.currency or "rub").lower()
    if cur not in CURRENCIES:
        cur = "rub"
    dep_id = body.id or str(uuid.uuid4())[:8]
    date = body.date or datetime.date.today().isoformat()
    with db() as conn:
        conn.execute(
            "INSERT INTO crypto_deposits (id, amount, currency, date, note, coin_id, created_at) "
            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
            "amount=excluded.amount, currency=excluded.currency, date=excluded.date, "
            "note=excluded.note, coin_id=excluded.coin_id",
            (dep_id, body.amount, cur, date, body.note.strip(), body.coin_id, time.time()),
        )
        conn.commit()
    return {"ok": True, "id": dep_id}


class DeleteDepositBody(BaseModel):
    id: str


@router.post("/deposits/delete")
def delete_deposit(body: DeleteDepositBody):
    with db() as conn:
        conn.execute("DELETE FROM crypto_deposits WHERE id=?", (body.id,))
        conn.commit()
    return {"ok": True}


class TargetBody(BaseModel):
    target_pct: Optional[float] = None
    target_mode: Optional[str] = None
    coin_id: str = "the-open-network"


@router.post("/portfolio/target")
def save_target(body: TargetBody):
    with db() as conn:
        if body.target_pct is not None:
            conn.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (f"crypto_target_pct_{body.coin_id}", str(body.target_pct)),
            )
        if body.target_mode is not None:
            if body.target_mode not in ("auto", "manual"):
                raise HTTPException(400, "target_mode must be auto|manual")
            conn.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (f"crypto_target_mode_{body.coin_id}", body.target_mode),
            )
        conn.commit()
        pct_row  = conn.execute(
            "SELECT value FROM settings WHERE key=?",
            (f"crypto_target_pct_{body.coin_id}",)
        ).fetchone()
        mode_row = conn.execute(
            "SELECT value FROM settings WHERE key=?",
            (f"crypto_target_mode_{body.coin_id}",)
        ).fetchone()
    return {
        "ok": True,
        "target_pct":  float(pct_row["value"])  if pct_row  else 15.0,
        "target_mode": mode_row["value"] if mode_row else "auto",
    }


# ── Portfolio Manager: full view, close lot, allocation plan ──────────

_CZK_PER_USD = 22.7
_RUB_PER_USD = 90.0
_CZK_PER_RUB = _CZK_PER_USD / _RUB_PER_USD  # ≈ 0.2522
_CZK_PER_EUR = 24.5


def _to_czk(amount: float, currency: str) -> float:
    cur = (currency or "rub").lower()
    if cur == "czk":
        return amount
    if cur == "usd":
        return amount * _CZK_PER_USD
    if cur == "eur":
        return amount * _CZK_PER_EUR
    return amount * _CZK_PER_RUB


def _coins_meta() -> dict:
    with db() as conn:
        rows = conn.execute(
            "SELECT id, ticker, name, color FROM crypto_coins WHERE is_active=1"
        ).fetchall()
    return {r["id"]: dict(r) for r in rows}


@router.get("/portfolio/full")
def get_portfolio_full():
    coins_meta = _coins_meta()
    with db() as conn:
        lots = [dict(r) for r in conn.execute(
            "SELECT id, coin_id, amount, buy_price, currency, date, note, created_at, "
            "       COALESCE(buy_fee_pct,2.0) AS buy_fee_pct, "
            "       COALESCE(sell_fee_pct,2.0) AS sell_fee_pct, "
            "       COALESCE(status,'open') AS status, "
            "       COALESCE(sell_qty,0) AS sell_qty "
            "FROM crypto_lots WHERE COALESCE(status,'open') != 'closed' "
            "ORDER BY coin_id, created_at"
        ).fetchall()]
        closed = [dict(r) for r in conn.execute(
            "SELECT * FROM crypto_closed_trades ORDER BY sold_at DESC LIMIT 20"
        ).fetchall()]
        all_closed = [dict(r) for r in conn.execute(
            "SELECT net_pnl_czk, fees_paid_czk, pnl_pct FROM crypto_closed_trades"
        ).fetchall()]

    by_coin: dict = {}
    now = time.time()
    for lot in lots:
        cid = lot["coin_id"]
        remaining = float(lot["amount"]) - float(lot.get("sell_qty") or 0)
        if remaining <= 0:
            continue
        cost_native = remaining * float(lot["buy_price"])
        cost_czk = _to_czk(cost_native, lot["currency"])
        buy_fee_pct = float(lot.get("buy_fee_pct") or 2.0)
        sell_fee_pct = float(lot.get("sell_fee_pct") or 2.0)
        buy_fee_czk = cost_czk * buy_fee_pct / 100.0
        try:
            created = float(lot.get("created_at") or now)
        except Exception:
            created = now
        days_held = max(0, int((now - created) / 86400))
        slot = by_coin.setdefault(cid, {
            "coin_id": cid,
            "qty": 0.0,
            "cost_basis_czk": 0.0,
            "buy_fees_paid_czk": 0.0,
            "sell_fee_pct_weighted": 0.0,
            "days_held_sum": 0.0,
            "_native_cost_sum": {"czk": 0.0, "rub": 0.0, "usd": 0.0, "eur": 0.0},
            "_native_qty_sum": {"czk": 0.0, "rub": 0.0, "usd": 0.0, "eur": 0.0},
            "lot_count": 0,
        })
        slot["qty"] += remaining
        slot["cost_basis_czk"] += cost_czk
        slot["buy_fees_paid_czk"] += buy_fee_czk
        slot["sell_fee_pct_weighted"] += sell_fee_pct * remaining
        slot["days_held_sum"] += days_held * remaining
        cur = (lot["currency"] or "rub").lower()
        if cur not in slot["_native_cost_sum"]:
            cur = "rub"
        slot["_native_cost_sum"][cur] += remaining * float(lot["buy_price"])
        slot["_native_qty_sum"][cur] += remaining
        slot["lot_count"] += 1

    positions = []
    total_value_czk = 0.0
    total_cost_czk = 0.0
    total_buy_fees_czk = 0.0
    total_potential_sell_fees_czk = 0.0

    for cid, slot in by_coin.items():
        meta = coins_meta.get(cid, {})
        ticker = (meta.get("ticker") or cid[:6]).upper()
        price, _err = get_cached_price(cid)
        price_czk = (price or {}).get("czk") if price else None
        qty = slot["qty"]
        entry_avg_czk = (slot["cost_basis_czk"] / qty) if qty else 0.0
        value_now_czk = (qty * price_czk) if price_czk else slot["cost_basis_czk"]
        sell_fee_pct = (slot["sell_fee_pct_weighted"] / qty) if qty else 2.0
        potential_sell_fees_czk = value_now_czk * sell_fee_pct / 100.0
        unrealized = (
            value_now_czk
            - slot["cost_basis_czk"]
            - slot["buy_fees_paid_czk"]
            - potential_sell_fees_czk
        )
        denom = slot["cost_basis_czk"] + slot["buy_fees_paid_czk"]
        unrealized_pct = (unrealized / denom * 100.0) if denom else None
        days_avg = int(slot["days_held_sum"] / qty) if qty else 0

        positions.append({
            "ticker": ticker,
            "coin_id": cid,
            "color": meta.get("color"),
            "qty": qty,
            "entry_avg_czk": entry_avg_czk,
            "current_price_czk": price_czk,
            "value_now_czk": value_now_czk,
            "cost_basis_czk": slot["cost_basis_czk"],
            "buy_fees_paid_czk": slot["buy_fees_paid_czk"],
            "potential_sell_fees_czk": potential_sell_fees_czk,
            "unrealized_pnl_czk": unrealized,
            "unrealized_pnl_pct": unrealized_pct,
            "days_held_avg": days_avg,
            "lot_count": slot["lot_count"],
            "weight_pct": None,
        })
        total_value_czk += value_now_czk
        total_cost_czk += slot["cost_basis_czk"]
        total_buy_fees_czk += slot["buy_fees_paid_czk"]
        total_potential_sell_fees_czk += potential_sell_fees_czk

    try:
        from helm_core import settings_store as _ss
        free_czk = float(_ss.get("crypto_free_budget_czk") or 0)
    except Exception:
        free_czk = 0.0
    free_usd = free_czk / _CZK_PER_USD if _CZK_PER_USD else 0
    free_rub = free_czk / _CZK_PER_RUB if _CZK_PER_RUB else 0

    total_capital = free_czk + total_value_czk
    for p in positions:
        p["weight_pct"] = (
            (p["value_now_czk"] / total_capital * 100.0) if total_capital else None
        )
    positions.sort(key=lambda x: -(x["value_now_czk"] or 0))

    unrealized_total = (
        total_value_czk - total_cost_czk - total_buy_fees_czk - total_potential_sell_fees_czk
    )
    denom_total = total_cost_czk + total_buy_fees_czk
    unrealized_pct_total = (unrealized_total / denom_total * 100.0) if denom_total else None

    net_pnl_sum = sum(float(c.get("net_pnl_czk") or 0) for c in all_closed)
    fees_sum = sum(float(c.get("fees_paid_czk") or 0) for c in all_closed)
    wins = [c for c in all_closed if float(c.get("net_pnl_czk") or 0) > 0]
    losses = [c for c in all_closed if float(c.get("net_pnl_czk") or 0) < 0]
    win_rate = (len(wins) / len(all_closed) * 100.0) if all_closed else None
    avg_pnl_pct = (
        sum(float(c.get("pnl_pct") or 0) for c in all_closed) / len(all_closed)
    ) if all_closed else None
    best = max(all_closed, key=lambda c: float(c.get("net_pnl_czk") or 0)) if all_closed else None
    worst = min(all_closed, key=lambda c: float(c.get("net_pnl_czk") or 0)) if all_closed else None

    return {
        "ok": True,
        "free": {"czk": free_czk, "usd": free_usd, "rub": free_rub},
        "positions": positions,
        "totals": {
            "free_czk": free_czk,
            "positions_value_czk": total_value_czk,
            "total_capital_czk": total_capital,
            "cost_basis_czk": total_cost_czk,
            "unrealized_pnl_czk": unrealized_total,
            "unrealized_pnl_pct": unrealized_pct_total,
            "total_fees_paid_czk": total_buy_fees_czk,
            "total_potential_fees_czk": total_buy_fees_czk + total_potential_sell_fees_czk,
            "free_pct": (free_czk / total_capital * 100.0) if total_capital else None,
            "invested_pct": (total_value_czk / total_capital * 100.0) if total_capital else None,
        },
        "realized": {
            "total_net_pnl_czk": net_pnl_sum,
            "total_fees_paid_czk": fees_sum,
            "trades_count": len(all_closed),
            "win_count": len(wins),
            "loss_count": len(losses),
            "win_rate_pct": win_rate,
            "avg_pnl_pct": avg_pnl_pct,
            "best_trade": best,
            "worst_trade": worst,
        },
        "closed_trades": closed,
    }


class CloseLotBody(BaseModel):
    sell_price: float
    sell_qty: Optional[float] = None
    currency: Optional[str] = None
    note: Optional[str] = ""


@router.post("/lots/{lot_id}/close")
def close_lot(lot_id: str, body: CloseLotBody):
    if body.sell_price <= 0:
        raise HTTPException(400, "sell_price должно быть > 0")
    with db() as conn:
        row_ = conn.execute(
            "SELECT id, coin_id, amount, buy_price, currency, date, note, created_at, "
            "       COALESCE(buy_fee_pct,2.0) AS buy_fee_pct, "
            "       COALESCE(sell_fee_pct,2.0) AS sell_fee_pct, "
            "       COALESCE(status,'open') AS status, "
            "       COALESCE(sell_qty,0) AS sell_qty, "
            "       COALESCE(realized_pnl_czk,0) AS realized_pnl_czk "
            "FROM crypto_lots WHERE id=?", (lot_id,)
        ).fetchone()
        if not row_:
            raise HTTPException(404, "lot not found")
        lot = dict(row_)

        remaining = float(lot["amount"]) - float(lot["sell_qty"])
        sell_qty = body.sell_qty if body.sell_qty is not None else remaining
        if sell_qty <= 0:
            raise HTTPException(400, "sell_qty должно быть > 0")
        if sell_qty > remaining + 1e-9:
            raise HTTPException(400, f"sell_qty {sell_qty} > доступно {remaining}")

        sell_cur = (body.currency or lot["currency"] or "rub").lower()
        buy_fee_pct = float(lot["buy_fee_pct"])
        sell_fee_pct = float(lot["sell_fee_pct"])

        cost_native = sell_qty * float(lot["buy_price"])
        cost_czk = _to_czk(cost_native, lot["currency"])
        buy_fee_czk = cost_czk * buy_fee_pct / 100.0

        sell_native = sell_qty * float(body.sell_price)
        sell_czk = _to_czk(sell_native, sell_cur)
        sell_fee_czk = sell_czk * sell_fee_pct / 100.0

        gross_pnl_czk = sell_czk - cost_czk
        fees_paid_czk = buy_fee_czk + sell_fee_czk
        net_pnl_czk = gross_pnl_czk - fees_paid_czk
        denom = cost_czk + buy_fee_czk
        pnl_pct = (net_pnl_czk / denom * 100.0) if denom else 0.0

        bought_at = int(lot.get("created_at") or 0)
        sold_at = int(time.time())
        days_held = max(0, int((sold_at - bought_at) / 86400)) if bought_at else 0

        coins_meta = _coins_meta()
        ticker = (coins_meta.get(lot["coin_id"], {}).get("ticker") or lot["coin_id"][:6]).upper()

        conn.execute(
            "INSERT INTO crypto_closed_trades (coin_id, ticker, qty, buy_price, sell_price, "
            " buy_currency, buy_fee_pct, sell_fee_pct, bought_at, sold_at, days_held, "
            " gross_pnl_czk, fees_paid_czk, net_pnl_czk, pnl_pct, note, original_lot_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (lot["coin_id"], ticker, sell_qty, float(lot["buy_price"]), float(body.sell_price),
             lot["currency"], buy_fee_pct, sell_fee_pct, bought_at, sold_at, days_held,
             gross_pnl_czk, fees_paid_czk, net_pnl_czk, pnl_pct,
             (body.note or "").strip(), lot["id"]),
        )

        new_sell_qty = float(lot["sell_qty"]) + sell_qty
        new_realized = float(lot["realized_pnl_czk"]) + net_pnl_czk
        full_close = abs(new_sell_qty - float(lot["amount"])) < 1e-9
        new_status = "closed" if full_close else "partial"
        avg_sell = float(body.sell_price)
        if not full_close and lot.get("sell_price"):
            try:
                prev = float(lot["sell_price"])
                avg_sell = (prev * float(lot["sell_qty"]) + body.sell_price * sell_qty) / new_sell_qty
            except Exception:
                pass

        conn.execute(
            "UPDATE crypto_lots SET sell_qty=?, sell_price=?, status=?, "
            "closed_at=CASE WHEN ?=1 THEN ? ELSE closed_at END, realized_pnl_czk=? "
            "WHERE id=?",
            (new_sell_qty, avg_sell, new_status,
             1 if full_close else 0, sold_at, new_realized, lot["id"]),
        )
        conn.commit()

    try:
        from helm_core import settings_store as _ss
        raw = _ss.get("crypto_free_budget_czk") or 0
        current = float(raw)
        new_czk = current + sell_czk
        _ss.set("crypto_free_budget_czk", new_czk)
        _ss.set("crypto_free_budget_usd", new_czk / _CZK_PER_USD)
        _ss.set("crypto_free_budget_updated_at", int(time.time()))
    except Exception as _e:
        print(f"[crypto] budget auto-credit skipped: {_e}")

    return {
        "ok": True,
        "closed": {
            "lot_id": lot["id"],
            "sell_qty": sell_qty,
            "sell_price": body.sell_price,
            "gross_pnl_czk": gross_pnl_czk,
            "fees_paid_czk": fees_paid_czk,
            "net_pnl_czk": net_pnl_czk,
            "pnl_pct": pnl_pct,
            "days_held": days_held,
            "status": new_status,
        },
    }


@router.get("/allocation")
def get_allocation():
    with db() as conn:
        row_ = conn.execute(
            "SELECT value FROM settings WHERE key='crypto_allocation_plan'"
        ).fetchone()
    plan: dict = {}
    if row_:
        try:
            plan = json.loads(row_["value"])
        except Exception:
            plan = {}

    full = get_portfolio_full()
    positions = full.get("positions", [])
    total_capital = (full.get("totals") or {}).get("total_capital_czk") or 0.0
    invested_value = (full.get("totals") or {}).get("positions_value_czk") or 0.0

    current: dict = {}
    for p in positions:
        if invested_value:
            current[p["ticker"]] = (p["value_now_czk"] / invested_value * 100.0)
        else:
            current[p["ticker"]] = 0.0

    drift = []
    if plan:
        for tk, plan_pct in plan.items():
            actual = current.get(tk, 0.0)
            d_pct = actual - float(plan_pct)
            d_czk = d_pct / 100.0 * invested_value if invested_value else 0.0
            if abs(d_pct) < 0.5:
                action = "в балансе"
            elif d_pct > 0:
                action = f"продать на {abs(d_czk):,.0f} Kč"
            else:
                action = f"докупить на {abs(d_czk):,.0f} Kč" if invested_value else "ещё не покупал"
            drift.append({
                "ticker": tk,
                "plan_pct": float(plan_pct),
                "actual_pct": actual,
                "drift_pct": d_pct,
                "drift_czk": d_czk,
                "action": action,
            })
        for tk, actual in current.items():
            if tk not in plan:
                drift.append({
                    "ticker": tk,
                    "plan_pct": 0.0,
                    "actual_pct": actual,
                    "drift_pct": actual,
                    "drift_czk": actual / 100.0 * invested_value if invested_value else 0.0,
                    "action": "не в плане - продать или добавить в план",
                })

    return {
        "ok": True,
        "plan": plan,
        "current": current,
        "drift": drift,
        "total_capital_czk": total_capital,
        "invested_value_czk": invested_value,
    }


class AllocationBody(BaseModel):
    plan: dict


@router.post("/allocation")
def save_allocation(body: AllocationBody):
    plan = body.plan or {}
    if not plan:
        raise HTTPException(400, "plan не может быть пустым")
    try:
        total = sum(float(v) for v in plan.values())
    except Exception:
        raise HTTPException(400, "значения плана должны быть числами")
    if abs(total - 100.0) > 0.5:
        raise HTTPException(400, f"сумма должна быть 100, сейчас {total}")
    with db() as conn:
        tickers_active = {r["ticker"].upper() for r in conn.execute(
            "SELECT ticker FROM crypto_coins WHERE is_active=1"
        ).fetchall()}
    unknown = [tk for tk in plan if tk.upper() not in tickers_active]
    if unknown:
        raise HTTPException(400, f"неизвестные тикеры: {', '.join(unknown)}")
    norm = {tk.upper(): float(v) for tk, v in plan.items()}
    with db() as conn:
        conn.execute(
            "INSERT INTO settings(key,value) VALUES('crypto_allocation_plan',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (json.dumps(norm),),
        )
        conn.commit()
    return {"ok": True, "plan": norm}
