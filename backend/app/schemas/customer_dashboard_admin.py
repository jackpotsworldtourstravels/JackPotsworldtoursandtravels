"""Response schema for the B2C Admin Portal dashboard — the operational
"what needs me now" snapshot (``GET /api/admin/b2c-dashboard/summary``).

Amounts are INR strings, exactly as the B2C analytics overview returns them
(``customer_analytics_admin_service._m``), so the browser renders and never
re-computes money. No customer PII is carried here — only counts and totals.
"""
from __future__ import annotations

from pydantic import BaseModel


class DashboardCustomers(BaseModel):
    total: int
    blocked: int
    guests: int
    registered: int
    new_30d: int


class DashboardBookings(BaseModel):
    total: int
    #: Count per booking status (``pending`` / ``confirmed`` / ``cancelled`` /
    #: ``completed``), summed across flights, hotels and packages.
    by_status: dict[str, int]
    #: Total ``total_amount`` of bookings that are not cancelled (INR).
    booked_value: str
    #: Sum of payments that were captured, all time (INR) — money actually in,
    #: including payments later refunded in full (status ``refunded``).
    collected: str
    #: Sum of payments in status ``refunded`` (INR) — money returned to
    #: customers in the period.
    refunded: str
    #: ESTIMATED gross profit on booked value (INR). Derived from the configured
    #: per-service markup (Commission & Markup): for each service,
    #: ``booked − booked / (1 + markup%)``. Zero where no markup is configured —
    #: it is an estimate from configuration, never a stored ledger figure.
    estimated_profit: str


class DashboardAlerts(BaseModel):
    """Live "needs attention" counts the dashboard turns into clickable alerts."""
    #: Customer payments in status ``failed`` (period-windowed).
    failed_payments: int
    #: Non-cancelled flight bookings whose supplier returned a failure status
    #: (period-windowed). 0 while no supplier (TBO) is connected.
    supplier_issues: int
    #: Open cancellation/refund requests awaiting the desk (current state).
    pending_refunds: int


class DashboardActivity(BaseModel):
    #: ISO 8601 timestamp the admin action was recorded at.
    when: str
    #: Acting admin's display name (snapshot), or ``System``.
    admin: str
    role: str | None = None
    #: The action performed (e.g. ``customer.block``).
    action: str
    #: ``entity_type entity_id`` when the action targeted a record, else None.
    entity: str | None = None
    #: ``success`` / ``partial`` / ``failure``.
    outcome: str


class DashboardReviews(BaseModel):
    pending: int
    approved: int


class DashboardSupport(BaseModel):
    #: Conversations in ``waiting`` or ``active`` (not resolved/closed).
    open_conversations: int
    #: ``waiting`` conversations with no assigned agent — the live queue.
    waiting_unassigned: int
    #: Total unread-by-admin messages across open conversations.
    admin_unread: int


class B2CDashboardSummary(BaseModel):
    #: Server clock (Asia/Kolkata, ISO 8601) the snapshot was taken at.
    generated_at: str
    #: Share of bookings in the period that reached confirmed or completed (0–100).
    service_level: int
    customers: DashboardCustomers
    bookings: DashboardBookings
    reviews: DashboardReviews
    support: DashboardSupport
    #: Live "needs attention" counts (failed payments, supplier issues, pending refunds).
    alerts: DashboardAlerts
    #: The most recent administrator actions on B2C data (newest first).
    recent_activity: list[DashboardActivity]
