"""Certification capture: full request/response JSON per TBO call, secrets masked.

Two ways to switch it on, both OFF by default and both never fatal:

* ``TBO_CAPTURE_DIR`` (process-wide, :func:`record`): every call appends one
  JSON line to ``<dir>/tbo_calls.jsonl`` and writes a pretty pair of files
  ``<dir>/<seq>_<Method>_request.json`` / ``_response.json``. Used by the flight
  sample-case script.
* :func:`recording` (scoped to one ``with`` block via a ContextVar): one file
  per call, request + response + headers together, into a folder the caller
  chooses. Used by the hotel certification runner, one folder per case.

``Password`` and ``TokenId`` are masked in both; nothing else is altered.
"""
from __future__ import annotations

import contextlib
import contextvars
import datetime as dt
import itertools
import json
import logging
import re
import threading
from pathlib import Path
from typing import Any, Iterator, Mapping

from app.config import settings

logger = logging.getLogger(__name__)

_MASKED_KEYS = {"password", "tokenid"}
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


# --------------------------------------------------------------------------- #
# Scoped recording — one folder per certification case (hotel runner)
# --------------------------------------------------------------------------- #
# Unlike ``record`` above (process-wide, switched on by TBO_CAPTURE_DIR), a
# ``recording`` is opened explicitly by a caller for one block of calls and is
# scoped by a ContextVar, so it never leaks into a web request. The hotel
# certification runner (scripts/tbo_hotel_certification.py) uses it to write
# each case's Search -> GetBookingDetail traffic into that case's own folder.
# TokenId and Password (any depth, request and response) are masked; HTTP Basic
# credentials are never written, only whether they were attached.

MASK = "***MASKED***"

#: Keys whose values are never written. Compared case-insensitively.
_SECRET_KEYS = frozenset({"tokenid", "password", "authorization"})

#: Response headers worth keeping — TBO asks for the ``sessionId`` response
#: header on Search/PreBook issues. Cookies are dropped.
_DROP_HEADERS = frozenset({"set-cookie", "cookie", "authorization"})


def mask(value: Any, *secrets: str | None) -> Any:
    """A deep copy of ``value`` with every secret key's value masked."""
    if isinstance(value, Mapping):
        return {
            k: (MASK if str(k).lower() in _SECRET_KEYS and v not in (None, "") else mask(v, *secrets))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [mask(v, *secrets) for v in value]
    if isinstance(value, str):
        out = value
        for s in secrets:
            if s:
                out = out.replace(s, MASK)
        return re.sub(r'("(?:Password|TokenId)"\s*:\s*")[^"]*(")', rf"\1{MASK}\2", out, flags=re.IGNORECASE)
    return value


class CaptureSink:
    """Writes one JSON file per TBO HTTP attempt into ``directory``."""

    def __init__(self, directory: Path, *, secrets: tuple[str, ...] = ()) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self._secrets = tuple(s for s in secrets if s)
        self._seq = 0
        self._lock = threading.Lock()
        self.files: list[Path] = []

    def add_secret(self, secret: str | None) -> None:
        if secret and secret not in self._secrets:
            self._secrets = self._secrets + (secret,)

    def record(
        self,
        *,
        method: str,
        url: str,
        path: str,
        request_body: Mapping[str, Any] | None,
        basic_auth: bool,
        status_code: int | None = None,
        response_headers: Mapping[str, Any] | None = None,
        response_body: Any = None,
        response_text: str | None = None,
        error: str | None = None,
        started_at: dt.datetime,
        duration_ms: int,
    ) -> Path:
        # A TokenId seen in any request is masked in every later file too.
        if isinstance(request_body, Mapping):
            self.add_secret(request_body.get("TokenId"))
        if isinstance(response_body, Mapping):
            self.add_secret(response_body.get("TokenId"))
        with self._lock:
            self._seq += 1
            seq = self._seq
        op = re.sub(r"[^A-Za-z0-9]+", "", path) or "call"
        headers = {
            k: v for k, v in (response_headers or {}).items() if str(k).lower() not in _DROP_HEADERS
        }
        record = {
            "sequence": seq,
            "operation": op,
            "method": method,
            "url": url,
            "started_at_utc": started_at.isoformat(),
            "duration_ms": duration_ms,
            "basic_auth_attached": basic_auth,
            "request": mask(dict(request_body) if request_body is not None else None, *self._secrets),
            "response": {
                "status_code": status_code,
                "headers": mask(headers, *self._secrets),
                "body": mask(response_body, *self._secrets),
                "text": mask(response_text, *self._secrets) if response_body is None else None,
            },
            "error": mask(error, *self._secrets),
        }
        target = self.directory / f"{seq:02d}-{op}.json"
        target.write_text(json.dumps(record, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        self.files.append(target)
        return target


_ACTIVE: contextvars.ContextVar[CaptureSink | None] = contextvars.ContextVar("tbo_capture", default=None)


def active() -> CaptureSink | None:
    """The sink currently recording, or ``None`` (the normal case)."""
    return _ACTIVE.get()


@contextlib.contextmanager
def recording(directory: Path | str, *, secrets: tuple[str, ...] = ()) -> Iterator[CaptureSink]:
    """Capture every TBO HTTP call made inside the block into ``directory``."""
    sink = CaptureSink(Path(directory), secrets=secrets)
    token = _ACTIVE.set(sink)
    try:
        yield sink
    finally:
        _ACTIVE.reset(token)
