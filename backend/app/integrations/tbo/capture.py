"""Certification capture: full request/response JSON per TBO call, secrets masked.

OFF by default. Set ``TBO_CAPTURE_DIR`` to enable. Each call appends one JSON
line to ``<dir>/tbo_calls.jsonl`` and writes a pretty pair of files
``<dir>/<seq>_<Method>_request.json`` / ``_response.json`` — the format TBO's
certification team asks for. Only ``Password`` is masked. ``TokenId`` is kept:
TBO's Sample Verification checks that ONE TokenId runs through the whole
booking, and it is TBO's own day-scoped session token (it expires at the end
of the day). Nothing else is altered. Never fatal: a capture failure cannot break a supplier call.
"""
from __future__ import annotations

import datetime as dt
import itertools
import json
import logging
import re
import threading
from pathlib import Path
from typing import Any

from app.config import settings

logger = logging.getLogger(__name__)

_MASKED_KEYS = {"password"}
_lock = threading.Lock()
_seq = itertools.count(1)


def _mask(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: ("***" if str(k).lower() in _MASKED_KEYS and v else _mask(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_mask(v) for v in obj]
    return obj


def enabled() -> bool:
    return bool((getattr(settings, "tbo_capture_dir", None) or "").strip())


def record(*, url: str, path: str, request: Any, response: Any, status: Any,
           duration_ms: int, correlation_id: str) -> None:
    if not enabled():
        return
    try:
        out = Path(settings.tbo_capture_dir)
        out.mkdir(parents=True, exist_ok=True)
        method = re.sub(r"[^A-Za-z0-9]+", "", path.strip("/")) or "call"
        stamp = dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")
        req, resp = _mask(request), _mask(response)
        with _lock:
            n = next(_seq)
            base = f"{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%S}_{n:03d}_{method}"
            (out / f"{base}_request.json").write_text(json.dumps(req, indent=2, default=str), "utf-8")
            (out / f"{base}_response.json").write_text(json.dumps(resp, indent=2, default=str), "utf-8")
            with (out / "tbo_calls.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({
                    "timestamp": stamp, "method": method, "url": url, "http_status": status,
                    "duration_ms": duration_ms, "correlation_id": correlation_id,
                    "request": req, "response": resp,
                }, default=str) + "\n")
    except Exception:  # pragma: no cover
        logger.debug("TBO capture skipped", exc_info=True)
