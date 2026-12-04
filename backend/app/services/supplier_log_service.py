"""Record one row of supplier-API telemetry — safely, and never fatally.

Two things happen on every :func:`record` call:

  1. A structured log line is emitted (always), carrying supplier, operation,
     correlation id, status and duration — NEVER a credential or a payload.
  2. A :class:`app.models_supplier_log.SupplierApiCall` row is written
     best-effort. If the write fails (no table yet, DB down, a unit test with
     no supplier-log table), it is swallowed: logging telemetry must NEVER
     break the supplier call it is describing.

SANITIZATION. ``detail`` is passed through the same :func:`tbo.shared.safe_detail`
redaction the transport uses, so even if a caller hands us a raw error string
the TBO password and any ``"Password": "..."`` fragment are stripped. Callers
must still avoid handing over bodies or PII — this is defence in depth, not a
licence to log payloads.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger("supplier.api")


def _safe(text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    try:
        from app.integrations.tbo.shared import safe_detail
        from app.config import settings

        return safe_detail(text, settings.tbo_password)[:500]
    except Exception:  # pragma: no cover - sanitiser must never raise
        return str(text)[:500]


def record(
    *,
    supplier: str,
    operation: str,
    status: Optional[str] = None,
    duration_ms: int = 0,
    correlation_id: Optional[str] = None,
    detail: Optional[str] = None,
    db: Any = None,
) -> None:
    """Log one supplier API call to the app log and (best-effort) the DB.

    ``db`` is an optional SQLAlchemy session. When given, the row is written on
    THAT session (the caller owns the transaction). When omitted, a short-lived
    session is opened ONLY in a deployed runtime — unit tests, which run against
    an isolated test database, get the structured log line alone and never a
    stray connection. The structured log is the authoritative, always-present
    record; any failure to persist is swallowed.
    """
    safe = _safe(detail)
    logger.info(
        "supplier=%s op=%s status=%s duration_ms=%s corr=%s%s",
        supplier, operation, status, duration_ms, correlation_id,
        f" detail={safe}" if safe else "",
    )

    try:
        from app.models_supplier_log import SupplierApiCall

        row = SupplierApiCall(
            supplier=(supplier or "")[:20],
            operation=(operation or "")[:64],
            correlation_id=(correlation_id or None),
            status=(status or None),
            duration_ms=int(duration_ms or 0),
            detail=safe,
        )
        if db is not None:
            db.add(row)
            db.flush()
            return

        from app.config import settings

        if not getattr(settings, "deployed", False):
            # Local/CI: the structured log above is the record; do not open a
            # session (an isolated test DB would block the connection anyway).
            return
        from app.database.session import SessionLocal

        session = SessionLocal()
        try:
            session.add(row)
            session.commit()
        finally:
            session.close()
    except Exception:  # pragma: no cover - persistence is best-effort only
        logger.debug("supplier_log_service: DB persist skipped", exc_info=True)
