"""Telegram alert helper. No-op when token/chat not configured.

Token and chat are read live from the settings store — updating them via
PATCH /settings takes effect for the next alert without restart.
"""
from __future__ import annotations

import json
import urllib.request

from helm_core import settings_store


def send_tg_alert(msg: str) -> None:
    """Fire-and-forget Telegram send. Swallows errors: alerts are non-critical."""
    token = str(settings_store.get("tg_token") or "")
    chat = str(settings_store.get("tg_chat") or "")
    if not token or not chat:
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = json.dumps(
        {"chat_id": chat, "text": msg, "parse_mode": "HTML"}
    ).encode()
    try:
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5):
            pass
    except Exception:
        pass  # alert failure should never crash the caller
