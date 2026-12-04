"""Supplier-API call telemetry — one row per outbound supplier request.

Standalone module with its OWN ``Base``, like ``models_customer`` and
``models_v2``: this table is operational telemetry, not customer- or
merchant-scoped, so it lives in its own mapper registry and holds no
relationship across any boundary.

WHAT IT IS FOR. When a search (or, later, a booking) calls a real supplier —
TBO today — we record that the call happened: which supplier, which operation,
a correlation id to tie retries and multi-step flows together, the response
status, how long it took, and a SANITIZED error detail when it failed. This is
the audit/debug trail certification and production support need.

WHAT IT MUST NEVER HOLD. No passwords, tokens, card or passenger PII, and no
raw request/response bodies. ``detail`` is a short, already-sanitized string
(route + counts, or a redacted error message) — never a payload dump. The
writer (``services.supplier_log_service``) enforces this; this model only
stores what it is handed.

The table is created by migration ``0105_supplier_api_calls`` (hand-written,
like every migration here). Writes are best-effort: a logging failure must
never break the supplier call it describes.
"""
from __future__ import annotations

import datetime as dt
from typing import Optional

from sqlalchemy import BigInteger, DateTime, Integer, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for supplier telemetry. Deliberately not shared."""


class SupplierApiCall(Base):
    """One outbound supplier API call, logged for audit and debugging."""

    __tablename__ = "supplier_api_calls"

    supplier_api_call_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    #: "tbo" | "mock" | ... — the supplier the call went to.
    supplier: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    #: The API operation, by its route path ("/Search", "/FareQuote", ...).
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    #: Ties retries and multi-step flows together (a TBO TraceId, or a uuid).
    correlation_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)
    #: HTTP status ("200"/"502") or an exception class name ("TBOTimeout").
    status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    #: Wall-clock duration of the call, in milliseconds.
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    #: A short, already-sanitized detail — NEVER a payload or a credential.
    detail: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
