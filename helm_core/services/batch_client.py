"""Anthropic Messages Batch API client using stdlib urllib (no SDK dependency).

Equivalent to ``anthropic.beta.messages.batches.create`` in the Python SDK.
Uses the same Anthropic API key already stored in Helm's settings_store.

The Batch API offers a 50 % cost reduction for non-urgent requests at the
expense of higher latency (results available in minutes, up to 24 hours).

Usage::

    client = BatchClient()
    if not client.available:
        # fall back to synchronous path
        ...

    batch_id = client.create([{
        "custom_id": "req-1",
        "params": {
            "model": "claude-haiku-4-5-20251001",
            "max_tokens": 4096,
            "messages": [{"role": "user", "content": "..."}],
        },
    }])
    if batch_id is None:
        # submission failed - fall back
        ...

    # Poll until done:
    while True:
        status, results = client.poll(batch_id)
        if status == "ended":
            break
        await asyncio.sleep(30)
    # results: list[dict] with keys custom_id, content, error
"""
from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from typing import Optional

log = logging.getLogger(__name__)

_BATCHES_URL = "https://api.anthropic.com/v1/messages/batches"
_API_VERSION = "2023-06-01"
# Required beta header for the Messages Batches API.
_BETA_HEADER = "message-batches-2024-09-24"


class BatchClient:
    """Thin wrapper around the Anthropic Messages Batch API."""

    def __init__(self) -> None:
        self._key: Optional[str] = self._resolve_key()

    # ── internal ──────────────────────────────────────────────────────────

    @staticmethod
    def _resolve_key() -> Optional[str]:
        try:
            from helm_core import settings_store
            key = str(settings_store.get("anthropic_key") or "").strip()
        except Exception:
            key = ""
        if not key:
            key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        return key or None

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self._key or "",
            "anthropic-version": _API_VERSION,
            "anthropic-beta": _BETA_HEADER,
            "content-type": "application/json",
        }

    def _request(self, method: str, url: str, body: Optional[dict] = None) -> dict:
        """Make a synchronous HTTP request; return parsed JSON."""
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, headers=self._headers(), method=method)
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())

    # ── public API ────────────────────────────────────────────────────────

    @property
    def available(self) -> bool:
        """True when an Anthropic API key is configured."""
        return self._key is not None

    def create(self, requests: list[dict]) -> Optional[str]:
        """Submit a batch of message requests.

        Returns the Anthropic batch ID (``msgbatch_...``) or None on error.
        Each request dict must have ``custom_id`` (str) and ``params`` (dict
        matching the Messages API body).
        """
        if not self.available:
            return None
        try:
            result = self._request("POST", _BATCHES_URL, {"requests": requests})
            batch_id = result.get("id")
            if batch_id:
                log.info("batch_client: submitted batch %s (%d requests)", batch_id, len(requests))
            return batch_id or None
        except urllib.error.HTTPError as exc:
            body = exc.read().decode(errors="replace")
            log.warning("batch_client.create HTTP %s: %s", exc.code, body[:400])
            return None
        except Exception as exc:
            log.warning("batch_client.create failed: %s", exc)
            return None

    def poll(self, batch_id: str) -> tuple[str, list[dict]]:
        """Check batch status; return results when ready.

        Returns
        -------
        (status, results)
            *status* is one of ``"processing"`` | ``"ended"`` | ``"error"``.
            *results* is a list of dicts with keys:
              - ``custom_id`` (str)
              - ``content`` (str | None) - concatenated text blocks on success
              - ``error`` (str | None) - error description on failure
        """
        if not self.available:
            return "error", []
        try:
            batch = self._request("GET", f"{_BATCHES_URL}/{batch_id}")
        except Exception as exc:
            log.warning("batch_client.poll retrieve %s failed: %s", batch_id, exc)
            return "error", []

        processing_status = batch.get("processing_status", "")
        if processing_status != "ended":
            return "processing", []

        # Fetch results NDJSON stream.
        results: list[dict] = []
        try:
            req = urllib.request.Request(
                f"{_BATCHES_URL}/{batch_id}/results",
                headers=self._headers(),
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                for raw_line in resp:
                    line = raw_line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    custom_id = item.get("custom_id", "")
                    result_obj = item.get("result", {})
                    rtype = result_obj.get("type", "")
                    if rtype == "succeeded":
                        message = result_obj.get("message", {})
                        content = "".join(
                            block.get("text", "")
                            for block in message.get("content", [])
                            if block.get("type") == "text"
                        )
                        results.append({
                            "custom_id": custom_id,
                            "content": content,
                            "error": None,
                        })
                    else:
                        err = result_obj.get("error", {})
                        results.append({
                            "custom_id": custom_id,
                            "content": None,
                            "error": str(err),
                        })
        except Exception as exc:
            log.warning("batch_client.poll results %s failed: %s", batch_id, exc)
            return "error", []

        log.info("batch_client: batch %s ended, %d results", batch_id, len(results))
        return "ended", results

    def cancel(self, batch_id: str) -> bool:
        """Cancel a pending batch. Returns True on success."""
        if not self.available:
            return False
        try:
            self._request("POST", f"{_BATCHES_URL}/{batch_id}/cancel")
            return True
        except Exception as exc:
            log.warning("batch_client.cancel %s failed: %s", batch_id, exc)
            return False
