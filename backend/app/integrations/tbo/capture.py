"""Certification capture — full TBO request/response JSON, secrets masked.

TBO certification asks for the JSON request AND response of every call, from
Search to GetBookingDetail, one bundle per test case. Our normal telemetry
(``supplier_log_service``) deliberately stores no bodies, so it cannot produce
that. This module can, but ONLY while a caller has explicitly opened a
recording with :func:`recording` — it is scoped by a ``ContextVar``, so it is
off by default, off in every web request, and cannot be switched on from
settings or the environment. The certification runner
(``scripts/tbo_hotel_certification.py``) is the one intended caller.

WHAT IS MASKED, ALWAYS
  * ``TokenId`` and ``Password`` (any case, at any depth), in the request and
    the response — the Authenticate response carries the TokenId too;
  * HTTP Basic auth is never written (only whether it was attached);
  * any configured password string found anywhere in the text.

WHAT IS KEPT
  Everything else, verbatim — including guest names and contact details, which
  TBO needs to see. Use test guests only; the files are local evidence.
"""
from __future__ import annotations

import contextlib
import contextvars
import datetime as dt
import json
import re
import threading
from pathlib import Path
from typing import Any, Iterator, Mapping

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
