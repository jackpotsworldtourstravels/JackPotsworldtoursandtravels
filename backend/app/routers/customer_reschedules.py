"""Customer-facing flight rescheduling — Phase 3B.

    GET  /api/customer/bookings/{ref}/reschedule-options   priced alternatives
    POST /api/customer/reschedule-requests                 raise a desk request
    GET  /api/customer/reschedule-requests                 track your requests

ADDITIVE and demo-only. Raising a request does not change the booking — an admin
reviews it first (see admin_reschedules). A reschedule is payable, never a refund.
"""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.customer_deps import get_current_customer
from app.database.session import get_db
from app.models_customer import Customer
from app.schemas.customer_reschedule import (
    CustomerRescheduleList,
    CustomerRescheduleSummary,
    RescheduleOptions,
    RescheduleRequestCreate,
)
from app.services import activity_service, customer_audit_service
from app.services import customer_account_service as acct
from app.services import customer_booking_service as bookings
from app.services import customer_reschedule_service as service
from app.services import flight_reschedule_policy as policy

router = APIRouter(prefix="/api/customer", tags=["customer-reschedules"])

_STATUS_LABEL = {
    "requested": "Requested — under review",
    "approved": "Approved — rescheduled",
    "rejected": "Rejected",
}


def _summary(req) -> CustomerRescheduleSummary:
    return CustomerRescheduleSummary(
        reschedule_ref=req.reschedule_ref,
        booking_ref=req.booking_ref,
        product=req.product,
        status=req.status,
        status_label=_STATUS_LABEL.get(req.status, req.status.title()),
        reason=req.reason,
        original_flight_number=req.original_flight_number,
        original_travel_date=req.original_travel_date,
        new_flight_number=req.new_flight_number,
        new_travel_date=req.new_travel_date,
        new_departure=req.new_departure,
        new_arrival=req.new_arrival,
        fare_difference=float(req.fare_difference) if req.fare_difference is not None else None,
        change_fee=float(req.change_fee) if req.change_fee is not None else None,
        amount_payable=float(req.amount_payable) if req.amount_payable is not None else None,
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


@router.get(
    "/bookings/{booking_ref}/reschedule-options",
    response_model=RescheduleOptions,
    summary="Priced alternative flights for a date change",
    description=(
        "Requires a customer session; the booking must belong to it. Returns **demo** alternative "
        "flights on the booking's route for the chosen `date` (default: a week out), each priced "
        "server-side with the fare difference, change fee and amount payable. **No money moves**, "
        "and a reschedule is payable, never a refund."
    ),
    responses={404: {"description": "Booking not found on this account."}},
)
def reschedule_options(
    booking_ref: str,
    date: str | None = Query(None, description="New travel date, YYYY-MM-DD. Defaults to a week from today."),
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    booking = bookings.get_owned(db, customer, booking_ref)
    if booking is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Booking not found.")
    if date:
        try:
            new_date = dt.date.fromisoformat(date)
        except ValueError:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid date; use YYYY-MM-DD.")
    else:
        new_date = dt.date.today() + dt.timedelta(days=7)
    result = policy.alternatives(booking, new_date)
    return RescheduleOptions(booking_ref=booking.booking_ref, **result)


@router.post(
    "/reschedule-requests",
    response_model=CustomerRescheduleSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Request a flight date change",
    description="Requires a customer session. Validates and prices the chosen flight server-side and "
                "opens a desk-reviewed request; it does not change the booking itself.",
    responses={404: {"description": "No such booking on this account."},
               400: {"description": "Not eligible, a request is already open, or the choice is invalid."}},
)
def create_reschedule_request(
    payload: RescheduleRequestCreate,
    request: Request,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    booking = bookings.get_owned(db, customer, payload.booking_ref)
    if booking is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Booking not found.")
    try:
        req = service.create_request(
            db, customer, booking, payload.new_flight_number, payload.new_travel_date, payload.reason,
        )
    except service.RescheduleError as exc:
        code = status.HTTP_404_NOT_FOUND if exc.code == "not_found" else status.HTTP_400_BAD_REQUEST
        raise HTTPException(code, exc.message) from exc

    customer_audit_service.log(
        db, customer, "Reschedule requested", module="Bookings",
        description=f"{req.reschedule_ref} ({booking.booking_ref})",
        meta=activity_service.request_context(request),
    )
    # "general" is the right customer_notification_type_enum value here — there is
    # no dedicated reschedule type and adding one is not worth a migration in demo.
    acct.notify(
        db, customer.customer_id, "general",
        title="Reschedule request received",
        message=f"Your date-change request {req.reschedule_ref} for {booking.booking_ref} is under review.",
        related_ref=booking.booking_ref,
    )
    db.commit()
    db.refresh(req)
    return _summary(req)


@router.get(
    "/reschedule-requests",
    response_model=CustomerRescheduleList,
    summary="Track your reschedule requests",
    description="Requires a customer session. Lists this customer's reschedule requests, most recent first.",
)
def list_my_reschedule_requests(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    rows = service.list_for_customer(db, customer)
    return CustomerRescheduleList(items=[_summary(r) for r in rows], total=len(rows))
