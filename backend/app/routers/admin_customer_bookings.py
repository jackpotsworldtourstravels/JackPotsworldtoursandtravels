"""Admin view of B2C bookings — ``/api/admin/customer-bookings/*``. Phase 2 of
the B2C Admin Portal build-out: this is the module that answers "when a
customer books from the B2C site, where does admin see it?" — see the module
docstring on ``customer_booking_admin_service`` for what it reads and why
Gaming Packages returns no rows here.

READ + ONE WRITE. Reads need `b2c.customers.view` (or explicit `customer.view`).
The status PATCH (Phase 13) needs `b2c.customers.manage` and goes through the
existing workflows — the product's own cancellation, or payment confirmation —
instead of writing the column directly; see
`customer_booking_admin_service.update_status` for the transition rules. It
never refunds anything and never creates or captures a payment.
"""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user
from app.auth.rbac import P, has_b2c_scope, require_scope
from app.models_customer import AdminAuditOutcome
from app.services import customer_admin_audit_service as b2c_audit
from app.database.session import get_db
from app.models_v2 import User
from app.schemas.customer_booking_admin import (
    BookingDetail,
    BookingList,
    BookingStatusUpdate,
    DashboardBookingCounts,
)
from app.services import activity_service, customer_booking_admin_service as service

router = APIRouter(prefix="/api/admin/customer-bookings", tags=["admin-customer-bookings"])


@router.get(
    "",
    response_model=BookingList,
    summary="List B2C bookings across flights, hotels and packages",
    description=(
        "Requires `customer.view` (admin only). Newest first.\n\n"
        "`service_type`: flight | hotel | package | gaming (gaming always "
        "returns zero rows — see the service module's docstring).\n"
        "`status`: pending | confirmed | cancelled | completed."
    ),
)
def list_bookings(
    db: Session = Depends(get_db),
    _: User = Depends(require_scope(P.B2C_CUSTOMERS_VIEW, P.CUSTOMER_VIEW)),
    search: str | None = Query(None, max_length=120),
    service_type: str | None = Query(None),
    status_: str | None = Query(None, alias="status"),
    payment_status: str | None = Query(None, description="captured | pending | failed | refunded | no_payment"),
    travel_from: dt.date | None = Query(None, description="Travel date on/after (YYYY-MM-DD)"),
    travel_to: dt.date | None = Query(None, description="Travel date on/before (YYYY-MM-DD)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
):
    if service_type and service_type not in service.SERVICE_TYPES:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Unknown service_type {service_type!r}. Use one of {service.SERVICE_TYPES}.",
        )
    if status_ and status_.lower() not in service.BOOKING_STATUSES:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Unknown status {status_!r}. Use one of {service.BOOKING_STATUSES}.",
        )
    if travel_from and travel_to and travel_to < travel_from:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "travel_to cannot be before travel_from.")
    return service.list_bookings(
        db, search=search, service_type=service_type, booking_status=status_,
        payment_status=payment_status, travel_from=travel_from, travel_to=travel_to,
        page=page, page_size=page_size,
    )


@router.get(
    "/counts",
    response_model=DashboardBookingCounts,
    summary="Booking counts by product, for the B2C dashboard cards",
    description="Requires `customer.view` (admin only).",
)
def booking_counts(
    db: Session = Depends(get_db),
    _: User = Depends(require_scope(P.B2C_CUSTOMERS_VIEW, P.CUSTOMER_VIEW)),
):
    return service.dashboard_counts(db)


@router.get(
    "/{booking_id}",
    response_model=BookingDetail,
    summary="One booking: customer, trip, passengers and payment",
    description="Requires `customer.view` (admin only).",
    responses={404: {"description": "No such booking."}},
)
def get_booking(
    booking_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_scope(P.B2C_CUSTOMERS_VIEW, P.CUSTOMER_VIEW)),
):
    detail = service.get_booking(db, booking_id)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such booking.")

    meta = activity_service.request_context(request)
    activity_service.log_activity(
        db, user.user_id, "Customer booking viewed", meta["ip_address"],
        activity_type="Read", module="B2CBookings",
        description=f"{user.full_name} opened booking {booking_id} ({detail['customer']['email']})",
        browser=meta["browser"], device=meta["device"],
        merchant_id=getattr(user, "merchant_id", None),
    )
    b2c_audit.record_in_session(
        db, admin=user, action="booking.view_detail", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_booking", entity_id=booking_id,
    )
    db.commit()
    return detail


def _manage_bookings(user: User = Depends(get_current_user)) -> User:
    """Phase 13 (owner decision D1): changing a booking's status needs
    ``b2c.customers.manage`` (a super admin passes). The view scopes no longer
    suffice. A refusal is written to the B2C audit trail (metadata only)."""
    if not has_b2c_scope(user, P.B2C_CUSTOMERS_MANAGE):
        b2c_audit.record_independently(
            admin=user, action="booking.update", outcome=AdminAuditOutcome.DENIED,
            entity_type="customer_booking", reason="missing b2c.customers.manage",
        )
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing required scope: b2c.customers.manage")
    return user


@router.patch(
    "/{booking_id}/status",
    response_model=BookingDetail,
    summary="Update a booking's status",
    description=(
        "Requires `b2c.customers.manage`. Runs the existing workflows rather than writing the "
        "status directly: `cancelled` uses the product's own cancellation (refund-owed record "
        "for a captured payment, package seats released, in-app notification; NO refund is "
        "issued); `confirmed` only through payment confirmation (captured payment equal to the "
        "total, supplier guard for flights). `completed` is not available until a "
        "completion-evidence workflow is approved; `pending` and reopening cancelled/completed "
        "bookings are refused (409)."
    ),
    responses={
        404: {"description": "No such booking."},
        400: {"description": "Unknown status."},
        409: {"description": "Transition not allowed; the message says what to do instead."},
    },
)
def update_booking_status(
    booking_id: str,
    payload: BookingStatusUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(_manage_bookings),
):
    try:
        result = service.update_status(db, booking_id, payload.status, actor_name=user.full_name)
    except service.StatusChangeRefused as exc:
        db.rollback()
        b2c_audit.record_independently(
            admin=user, action="booking.update", outcome=AdminAuditOutcome.FAILURE,
            entity_type="customer_booking", entity_id=booking_id,
            new={"requested": payload.status.strip().lower()}, reason=str(exc)[:200],
        )
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if result == "invalid":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Unknown status {payload.status!r}. Use one of {service.BOOKING_STATUSES}.",
        )
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such booking.")
    if not result.get("changed"):
        return result          # same -> same: nothing written, nothing audited

    meta = activity_service.request_context(request)
    activity_service.log_activity(
        db, user.user_id, "Customer booking status changed", meta["ip_address"],
        activity_type="Update", module="B2CBookings",
        description=(
            f"{user.full_name} changed booking {booking_id} from {result['previous_status']} to "
            f"{result['booking_status']} ({result['customer']['email']})"
        ),
        browser=meta["browser"], device=meta["device"],
        merchant_id=getattr(user, "merchant_id", None),
    )
    b2c_audit.record_in_session(
        db, admin=user, action="booking.update", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_booking", entity_id=booking_id,
        previous={"status": result["previous_status"]},
        # Same canonical lowercase form as ``previous`` (``booking_status`` in the
        # response is the upper-cased display value).
        new={"status": str(result.get("booking_status") or "").lower()},
    )
    # ONE commit: the status change, its side effects (refund-owed record,
    # seats, notification) and both audit rows land together or not at all.
    db.commit()
    return result
