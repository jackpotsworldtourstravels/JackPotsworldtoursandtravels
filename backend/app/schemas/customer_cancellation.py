"""Customer-facing cancellation & refund views — the READ side a traveller sees
in My Trips (Phase 3).

Separate from ``customer_cancellation_admin`` on purpose: the admin schema
carries actor identities, provider ids and internal notes that must never reach
a customer. These models are an allow-list of exactly what the traveller may
see — an estimate before they cancel, and the status of a request and its refund
afterwards.
"""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel


class CancellationQuoteComponent(BaseModel):
    label: str
    paid: float
    refundable: float
    non_refundable: float
    note: str | None = None


class CancellationQuote(BaseModel):
    """What it would cost to cancel this flight now — a DEMO estimate. No money
    moves to produce it, and the real refund is capped at the captured amount."""

    booking_ref: str
    eligible: bool
    reason: str | None = None
    currency: str
    days_to_departure: int | None = None
    paid_total: float
    components: list[CancellationQuoteComponent]
    service_fee: float
    cancellation_charge: float
    refundable_total: float
    non_refundable_total: float
    note: str


class CustomerRefundView(BaseModel):
    """A refund attempt as the customer may see it — status and amount only,
    never the provider id, the actor or internal notes."""

    status: str              # pending | processing | succeeded | failed
    status_label: str
    amount: float
    currency: str
    created_at: dt.datetime
    completed_at: dt.datetime | None = None


class CustomerCancellationSummary(BaseModel):
    """One of the traveller's cancellation requests, for the My Trips tracker."""

    cancellation_ref: str
    booking_ref: str
    product: str
    status: str              # requested | approved | rejected | refund_processing | refunded
    status_label: str
    reason: str | None = None
    refund_amount: float | None = None
    refund: CustomerRefundView | None = None
    created_at: dt.datetime
    updated_at: dt.datetime


class CustomerCancellationList(BaseModel):
    items: list[CustomerCancellationSummary]
    total: int
