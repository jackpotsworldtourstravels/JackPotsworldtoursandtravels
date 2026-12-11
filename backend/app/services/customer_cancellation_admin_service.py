"""B2C cancellation/refund requests — Phase 3 of the B2C Admin Portal
build-out. Completes the lifecycle the plan drew: Customer -> Booking ->
Payment -> Cancellation -> Refund.

THIS MODULE DECIDES REQUESTS; IT DOES NOT MOVE MONEY. It changes
``CustomerCancellationRequest.status`` for ``approve`` / ``reject`` and, on
approval, the underlying booking's own ``status``. The refund half of the
lifecycle (``refund_processing`` -> ``refunded``) belongs to
``customer_refund_service``: a request becomes ``refunded`` only when a provider
confirms the refund, or an audited manual record exists — never because someone
pressed a button. ``start_refund`` / ``complete_refund`` are no longer status
flips here; ``decide`` answers ``"use_refund_workflow"`` for them.

See ``customer_cancellation_requests``'s migration (0089) for why this is one
polymorphic table instead of three, and why there is no ``decided_by`` column.
"""
from __future__ import annotations

import datetime as dt
import math
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models_customer import Customer, CustomerCancellationRequest
from app.services import customer_booking_admin_service as booking_service

SEQUENCE = "seq_customer_cancellation_number"

#: The five states the migration's CHECK constraint allows.
STATUSES = ("requested", "approved", "rejected", "refund_processing", "refunded")

#: Which action is legal from which current status, and what it moves to.
#: A dict rather than a chain of ifs, so the whole machine is visible at a
#: glance and the router can report "not from here" without duplicating it.
_TRANSITIONS: dict[str, tuple[str, str]] = {
    "approve": ("requested", "approved"),
    "reject": ("requested", "rejected"),
}

#: The two actions that used to be status-only buttons. They now MOVE MONEY (or
#: record that it was moved) and live in customer_refund_service, which alone
#: decides when a request becomes `refund_processing` or `refunded`.
REFUND_ACTIONS = ("start_refund", "complete_refund")


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def next_reference(db: Session) -> str:
    """Allocate ``CXL-20260930-000001`` — the same date-stamped, sequence-
    backed pattern 0030/0046/0088 already established."""
    number = db.scalar(select(func.nextval(SEQUENCE)))
    return f"CXL-{_now():%Y%m%d}-{number:06d}"


def _service_label(product: str) -> str:
    return {"flight": "Flight", "hotel": "Hotel", "package": "Package"}.get(product, product.title())


def _row_dict(req: CustomerCancellationRequest, customer: Customer, booking) -> dict[str, Any]:
    return {
        "cancellation_id": req.cancellation_ref,
        "booking_id": req.booking_ref,
        "customer": {"id": customer.customer_id, "name": customer.full_name, "email": customer.email},
        "service_type": _service_label(req.product),
        "destination": booking_service.destination(req.product, booking) if booking else "—",
        "reason": req.reason,
        "requested_date": req.created_at,
        "status": req.status,
        "refund_amount": Decimal(str(req.refund_amount)) if req.refund_amount is not None else None,
        "booking_amount": Decimal(str(booking.total_amount or 0)) if booking else Decimal("0"),
        "admin_notes": req.admin_notes,
        "updated_at": req.updated_at,
    }


def create_request(
    db: Session, customer: Customer, booking_ref: str, reason: str | None,
) -> dict[str, Any] | str:
    """Customer-facing submission. Returns the created row, or one of the
    string sentinels the router turns into the matching HTTP response:
    ``"not_found"`` (no such booking, or it isn't this customer's),
    ``"terminal"`` (the booking is already cancelled/completed),
    ``"duplicate"`` (an open request already exists for this booking)."""
    product, booking = booking_service.find_booking(db, booking_ref)
    if booking is None or booking.customer_id != customer.customer_id:
        return "not_found"
    if booking.status in ("cancelled", "completed"):
        return "terminal"

    existing = db.execute(
        select(CustomerCancellationRequest).where(
            CustomerCancellationRequest.booking_ref == booking_ref,
            CustomerCancellationRequest.status.in_(("requested", "approved", "refund_processing")),
        )
    ).scalars().first()
    if existing is not None:
        return "duplicate"

    row = CustomerCancellationRequest(
        cancellation_ref=next_reference(db),
        customer_id=customer.customer_id,
        product=product,
        booking_ref=booking_ref,
        reason=reason,
        status="requested",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _row_dict(row, customer, booking)


def list_requests(
    db: Session, *, search: str | None = None, status: str | None = None,
    page: int = 1, page_size: int = 25,
) -> dict[str, Any]:
    q = select(CustomerCancellationRequest, Customer).join(
        Customer, Customer.customer_id == CustomerCancellationRequest.customer_id
    )
    if status:
        q = q.where(CustomerCancellationRequest.status == status)
    if search:
        like = f"%{search.strip()}%"
        q = q.where(or_(
            CustomerCancellationRequest.cancellation_ref.ilike(like),
            CustomerCancellationRequest.booking_ref.ilike(like),
            Customer.full_name.ilike(like),
            Customer.email.ilike(like),
        ))

    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    page = max(1, page)
    page_size = max(1, min(200, page_size))
    rows = db.execute(
        q.order_by(CustomerCancellationRequest.created_at.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).all()

    items = []
    for req, customer in rows:
        _product, booking = booking_service.find_booking(db, req.booking_ref)
        items.append(_row_dict(req, customer, booking))

    return {
        "items": items, "total": total, "page": page, "page_size": page_size,
        "total_pages": max(1, math.ceil(total / page_size)) if page_size else 1,
    }


def _hotel_rate_terms(booking) -> list[dict[str, Any]]:
    """The immutable rate-plan snapshot each booked room froze at booking time
    (H2 Phase 2) — the terms the cancellation desk judges against, read straight
    off ``customer_hotel_booking_rooms`` so a later plan edit cannot change them.
    Empty when the booking has no rooms (a pre-Phase-2 hotel booking)."""
    rooms = list(getattr(booking, "rooms", None) or [])
    terms = []
    for r in sorted(rooms, key=lambda x: (x.room_index if x.room_index is not None else 0)):
        terms.append({
            "room_name": r.room_name,
            "rate_plan_id": r.rate_plan_id,
            "rate_plan_name": r.rate_plan_name,
            "rate_plan_code": r.rate_plan_code,
            "meal_plan": r.rate_meal_plan or r.meal_plan,
            "is_refundable": r.rate_is_refundable,
            "free_cancellation_deadline": r.rate_free_cancellation_deadline,
            "cancellation_policy": r.rate_cancellation_policy,
            "price_per_night": (
                Decimal(str(r.rate_price_per_night)) if r.rate_price_per_night is not None
                else (Decimal(str(r.price_per_night)) if r.price_per_night is not None else None)
            ),
            "currency": r.rate_currency,
        })
    return terms


def get_request(db: Session, cancellation_ref: str) -> dict[str, Any] | None:
    row = db.execute(
        select(CustomerCancellationRequest, Customer)
        .join(Customer, Customer.customer_id == CustomerCancellationRequest.customer_id)
        .where(CustomerCancellationRequest.cancellation_ref == cancellation_ref)
    ).first()
    if row is None:
        return None
    req, customer = row
    product, booking = booking_service.find_booking(db, req.booking_ref)
    detail = _row_dict(req, customer, booking)
    # Expose the frozen hotel rate-plan terms so the desk can see what the guest
    # actually booked and agreed to (H2 Phase 2). Hotels only; empty otherwise.
    detail["rate_plans"] = (
        _hotel_rate_terms(booking) if product == "hotel" and booking is not None else []
    )
    return detail


def decide(
    db: Session, cancellation_ref: str, action: str,
    refund_amount: Decimal | None, admin_notes: str | None,
    *, actor_name: str = "Support",
) -> dict[str, Any] | str | None:
    """Returns the updated row, ``None`` if no such request, ``"invalid_
    action"`` if ``action`` isn't one of the four, ``"wrong_state"`` if
    the request isn't currently in the status that action requires,
    ``"booking_completed"`` (owner C6) if approval would cancel a booking that
    has already been completed, or ``"booking_not_cancellable"`` if the
    booking's own cancellation refused for another reason.

    PHASE 13 (finding X1). Approval used to write ``booking.status =
    "cancelled"`` directly, skipping the product's cancellation — no refund-owed
    record, no package seats released, no ``cancelled_at``, no notification. It
    now runs ``customer_booking_admin_service.admin_cancel``, the same path as
    the admin status screen. A booking the customer already cancelled is left
    as it is (no second cancellation, no second flag). No refund is issued
    here; the refund workflow is unchanged."""
    if action in REFUND_ACTIONS:
        return "use_refund_workflow"
    if action not in _TRANSITIONS:
        return "invalid_action"

    row = db.execute(
        select(CustomerCancellationRequest)
        .where(CustomerCancellationRequest.cancellation_ref == cancellation_ref)
    ).scalars().first()
    if row is None:
        return None

    required_from, target = _TRANSITIONS[action]
    if row.status != required_from:
        return "wrong_state"

    if action == "approve":
        # The booking is cancelled the moment the request is approved — the
        # remaining two states (refund_processing/refunded) track the MONEY
        # coming back, not whether the trip itself still stands.
        product, booking = booking_service.find_booking(db, row.booking_ref)
        if booking is not None:
            db.refresh(booking, with_for_update=True)
            if booking.status == "completed":
                db.rollback()
                return "booking_completed"
            if booking.status != "cancelled":
                try:
                    booking_service.admin_cancel(db, product, booking, actor_name=actor_name)
                except booking_service.StatusChangeRefused:
                    db.rollback()
                    return "booking_not_cancellable"
                if product == "cab" and refund_amount is None and row.refund_amount is None:
                    # Cab only (Stage 3): with no amount entered, default to the
                    # booking's own frozen cancellation policy as of when the
                    # customer asked -- what an online cancellation would have
                    # refunded. Other products are unchanged.
                    from app.services import customer_cab_admin_service as cab_desk  # noqa: PLC0415

                    refund_amount = cab_desk.policy_refund_for_request(db, booking, row.created_at)
        if refund_amount is not None:
            row.refund_amount = refund_amount

    row.status = target
    if admin_notes:
        row.admin_notes = admin_notes

    db.commit()
    db.refresh(row)
    return get_request(db, cancellation_ref)


def counts(db: Session) -> dict[str, int]:
    result = {s: 0 for s in STATUSES}
    for s, n in db.execute(
        select(CustomerCancellationRequest.status, func.count())
        .group_by(CustomerCancellationRequest.status)
    ).all():
        result[s] = n
    return result
