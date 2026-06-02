"""Coin registry: CRUD + CoinGecko search."""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from helm_core.db import db

router = APIRouter(prefix="/crypto", tags=["crypto"])

_CG_BASE = "https://api.coingecko.com/api/v3"


def _cg_get(url: str) -> dict:
    req = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "Helm/4.0 (crypto-coins)",
    })
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


@router.get("/coins")
def list_coins():
    with db() as conn:
        rows = conn.execute(
            "SELECT id, ticker, name, color, is_active, sort_order, on_exchange "
            "FROM crypto_coins WHERE is_active=1 ORDER BY sort_order, name"
        ).fetchall()
    return {"ok": True, "coins": [dict(r) for r in rows]}


@router.get("/coins/search")
def search_coins(q: str = ""):
    if len(q) < 2:
        raise HTTPException(400, "query too short")
    try:
        data = _cg_get(f"{_CG_BASE}/search?query={urllib.parse.quote(q)}")
    except Exception as e:
        raise HTTPException(502, f"CoinGecko search failed: {e}")
    coins = data.get("coins", [])[:20]
    return {"ok": True, "results": [
        {"id": c["id"], "ticker": c.get("symbol", "").upper(),
         "name": c["name"], "thumb": c.get("thumb", "")}
        for c in coins
    ]}


class CoinAddBody(BaseModel):
    coin_id: str
    color: Optional[str] = None
    on_exchange: int = 0


@router.post("/coins/add")
def add_coin(body: CoinAddBody):
    coin_id = body.coin_id.strip().lower()
    if not coin_id:
        raise HTTPException(400, "coin_id required")
    try:
        data = _cg_get(
            f"{_CG_BASE}/coins/{coin_id}"
            "?localization=false&tickers=false&market_data=false"
            "&community_data=false&developer_data=false"
        )
    except Exception as e:
        raise HTTPException(502, f"CoinGecko validation failed: {e}")
    ticker = (data.get("symbol") or coin_id[:6]).upper()
    name   = data.get("name") or coin_id
    color  = body.color or "#10B981"
    with db() as conn:
        existing = conn.execute("SELECT id FROM crypto_coins WHERE id=?", (coin_id,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE crypto_coins SET is_active=1, on_exchange=? WHERE id=?",
                (body.on_exchange, coin_id)
            )
        else:
            max_order = conn.execute(
                "SELECT COALESCE(MAX(sort_order),0) FROM crypto_coins"
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO crypto_coins "
                "(id, ticker, name, color, is_active, sort_order, on_exchange, created_at) "
                "VALUES (?,?,?,?,1,?,?,?)",
                (coin_id, ticker, name, color, max_order + 1, body.on_exchange, time.time())
            )
        conn.commit()
    return {"ok": True, "coin": {"id": coin_id, "ticker": ticker, "name": name}}


class CoinDeleteBody(BaseModel):
    coin_id: str


@router.post("/coins/delete")
def delete_coin(body: CoinDeleteBody):
    with db() as conn:
        conn.execute("UPDATE crypto_coins SET is_active=0 WHERE id=?", (body.coin_id,))
        conn.commit()
    return {"ok": True}
