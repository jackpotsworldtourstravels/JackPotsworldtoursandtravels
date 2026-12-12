"""Admin Cab Booking desk — ``/api/admin/cabs`` (Cab Stage 3).

RBAC (backend-enforced through ``require_scope``; a super admin holds every scope,
everyone else needs an explicit grant — no role default carries these):
  * ``b2c.cabs.view``   — dashboard, bookings, timelines, fleet, suppliers, prices.
  * ``b2c.cabs.manage`` — assign / reassign, trip statuses, cancel, notes, and
    creating / editing / deactivating drivers, vehicles and suppliers.
  * cab PRICE writes need ``b2c.cabs.manage`` AND ``b2c.pricing.manage``
    (owner decision D1): they move what customers pay.

Refunds are NOT made here. A cancellation that owes money opens a row on the
shared cancellation desk; the refund then goes through ``/api/admin/cancellations``
(refund.execute, a second approver's refund.authorize, provider verification,
idempotency) exactly as for hotels and packages.

Every write records an append-only ``customer_admin_audit_logs`` row (and the
admin activity log) in the SAME transaction as the change; a refused write is
audited as a failure in its own transaction. Writes are refused with 503 while
the audit store is unavailable.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.rbac import P, require_scope
from app.database.session import get_db
from app.models_customer import AdminAuditOutcome
from app.models_v2 import User
from app.schemas.admin_cab import (
    AdminCancelRequest,
    AssignRequest,
    CabModelUpdate,
    DriverAvailability,
    DriverCreate,
    DriverUpdate,
    FareRuleUpdate,
    MaintenanceToggle,
    NoteRequest,
    PricingPreviewRequest,
    PricingSettingsUpdate,
    RentalPackageCreate,
    RentalPackageUpdate,
    StatusChange,
    SupplierCreate,
    SupplierStatus,
    SupplierUpdate,
    UnassignRequest,
    VehicleCreate,
    VehicleUpdate,
)
from app.services import customer_admin_audit_service as b2c_audit
from app.services import customer_cab_admin_service as desk
from app.services import customer_cab_booking_service as cxb
from app.services import customer_cab_fleet_admin_service as fleet
from app.services import tripjack_cab_booking_lifecycle as lifecycle
from app.services.b2c_admin_readiness import require_audit_ready
from app.services.catalogue_common import log_change
from app.services.customer_cab_fleet_admin_service import CabAdminError

router = APIRouter(prefix="/api/admin/cabs", tags=["admin-cabs"])

VIEW = require_scope(P.B2C_CABS_VIEW, P.B2C_CABS_MANAGE)
MANAGE = require_scope(P.B2C_CABS_MANAGE)
PRICE = require_scope(P.B2C_CABS_MANAGE, P.B2C_PRICING_MANAGE, require_all=True)
_AUDITED = [Depends(require_audit_ready)]


# ----------------------------------------------------------------- helpers
def _plain(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    return value


def _http(exc: CabAdminError) -> HTTPException:
    return HTTPException(status_code=exc.http_status, detail=str(exc))


def _refused(db: Session, user: User, action: str, entity_type: str, entity_id, exc: CabAdminError) -> HTTPException:
    """Roll back, record the refusal durably (its own transaction), answer."""
    db.rollback()
    b2c_audit.record_independently(
        admin=user, action=action, outcome=AdminAuditOutcome.FAILURE, entity_type=entity_type,
        entity_id=entity_id, reason=str(exc)[:500],
    )
    return _http(exc)


def _commit(db: Session, request: Request, user: User, *, action: str, entity_type: str, entity_id,
            summary: str, previous: dict | None = None, new: dict | None = None,
            reference_id: int | None = None) -> None:
    log_change(db, request, user, action=summary[:100], reference_id=reference_id, module="B2CCabs",
               description=f"{user.full_name}: {summary}"[:1000])
    b2c_audit.record_in_session(
        db, admin=user, action=action, outcome=AdminAuditOutcome.SUCCESS, entity_type=entity_type,
        entity_id=entity_id, previous=_plain(previous) if previous else None, new=_plain(new) if new else None,
    )
    try:
        db.commit()
    except IntegrityError as exc:  # a concurrent duplicate code / licence / registration
        db.rollback()
        raise HTTPException(409, "That conflicts with a change someone else just saved; reload and try again.") from exc


# ================================================================ dashboard
@router.get("/dashboard", summary="Cab dashboard",
            description="Requires `b2c.cabs.view`. Totals, statuses, revenue, payments, cancellations, refunds, "
                        "a daily trend and a needs-review list. Range at most 90 days (IST dates).")
def dashboard(date_from: dt.date | None = Query(None, alias="from"), date_to: dt.date | None = Query(None, alias="to"),
              db: Session = Depends(get_db), _: User = Depends(VIEW)):
    try:
        return desk.dashboard(db, date_from=date_from, date_to=date_to)
    except CabAdminError as exc:
        raise _http(exc)


# ================================================================ bookings
@router.get("/bookings", summary="Cab bookings", description="Requires `b2c.cabs.view`. Search and filter.")
def list_bookings(
    search: str | None = Query(None, max_length=100), status: str | None = None, trip_type: str | None = None,
    category: str | None = None, supplier_id: int | None = None, driver_id: int | None = None,
    vehicle_id: int | None = None, unassigned: bool = False, pickup_from: dt.date | None = None,
    pickup_to: dt.date | None = None, payment_status: str | None = None,
    source_supplier: str | None = Query(None, description="fleet or tripjack — which cab supplier sourced it."),
    page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db), _: User = Depends(VIEW),
):
    try:
        return desk.list_bookings(db, search=search, status=status, trip_type=trip_type, category=category,
                                  supplier_id=supplier_id, driver_id=driver_id, vehicle_id=vehicle_id,
                                  unassigned=unassigned, pickup_from=pickup_from, pickup_to=pickup_to,
                                  payment_status=payment_status, source_supplier=source_supplier,
                                  page=page, page_size=page_size)
    except CabAdminError as exc:
        raise _http(exc)


@router.get("/bookings/{booking_ref}", summary="One cab booking",
            description="Requires `b2c.cabs.view`. Fare, customer, assignment, payments, cancellation and refund "
                        "status, and the full timeline (including staff-only entries).")
def get_booking(booking_ref: str, db: Session = Depends(get_db), _: User = Depends(VIEW)):
    try:
        return desk.get_booking(db, booking_ref)
    except CabAdminError as exc:
        raise _http(exc)


@router.get("/bookings/{booking_ref}/assignable", summary="Drivers and vehicles for a booking",
            description="Requires `b2c.cabs.view`. Every active driver and vehicle, each marked eligible or with "
                        "the reasons it is not (category, seats, licence, maintenance, overlapping trips).")
def assignable(booking_ref: str, db: Session = Depends(get_db), _: User = Depends(VIEW)):
    try:
        return desk.assignable(db, booking_ref)
    except CabAdminError as exc:
        raise _http(exc)


@router.post("/bookings/{booking_ref}/assign", dependencies=_AUDITED, summary="Assign or reassign",
             description="Requires `b2c.cabs.manage`. Refused when the driver or vehicle is unavailable, of the "
                         "wrong category or size, from another supplier, unlicensed on the pickup date or "
                         "already on an overlapping trip.")
def assign(booking_ref: str, payload: AssignRequest, request: Request,
           db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    try:
        out = desk.assign(db, booking_ref, payload.driver_id, payload.vehicle_id, user, payload.note)
    except CabAdminError as exc:
        raise _refused(db, user, "cab.booking.assign", "cab_booking", booking_ref, exc)
    b = out["booking"]
    if out["changed"]:
        _commit(db, request, user, action="cab.booking.reassign" if out.get("reassigned") else "cab.booking.assign",
                entity_type="cab_booking", entity_id=b.booking_ref, reference_id=b.customer_cab_booking_id,
                summary=f"assigned driver {b.driver_id} / vehicle {b.vehicle_id} to {b.booking_ref}",
                previous=out["previous"], new={"status": b.status, "driver_id": b.driver_id,
                                               "vehicle_id": b.vehicle_id, "supplier_id": b.supplier_id})
    else:
        db.rollback()
    return desk.get_booking(db, b.booking_ref)


@router.post("/bookings/{booking_ref}/unassign", dependencies=_AUDITED, summary="Unassign driver and vehicle",
             description="Requires `b2c.cabs.manage`. Back to confirmed, ready for a new assignment.")
def unassign(booking_ref: str, payload: UnassignRequest, request: Request,
             db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    try:
        out = desk.unassign(db, booking_ref, user, payload.note)
    except CabAdminError as exc:
        raise _refused(db, user, "cab.booking.unassign", "cab_booking", booking_ref, exc)
    b = out["booking"]
    _commit(db, request, user, action="cab.booking.unassign", entity_type="cab_booking", entity_id=b.booking_ref,
            reference_id=b.customer_cab_booking_id, summary=f"unassigned the driver from {b.booking_ref}",
            previous=out["previous"], new={"status": b.status})
    return desk.get_booking(db, b.booking_ref)


@router.patch("/bookings/{booking_ref}/status", dependencies=_AUDITED, summary="Change trip status",
              description="Requires `b2c.cabs.manage`. pending->confirmed only through payment verification "
                          "(captured payment == total); driver_assigned->on_trip; on_trip->completed; "
                          "confirmed/driver_assigned->no_show after pickup. Cancel and assign have their own actions.")
def change_status(booking_ref: str, payload: StatusChange, request: Request,
                  db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    try:
        out = desk.change_status(db, booking_ref, payload.status, user, payload.note)
    except CabAdminError as exc:
        raise _refused(db, user, "cab.booking.status", "cab_booking", booking_ref, exc)
    b = out["booking"]
    _commit(db, request, user, action="cab.booking.status", entity_type="cab_booking", entity_id=b.booking_ref,
            reference_id=b.customer_cab_booking_id, summary=f"moved {b.booking_ref} {out['previous']} -> {b.status}",
            previous={"status": out["previous"]}, new={"status": b.status})
    return desk.get_booking(db, b.booking_ref)


@router.post("/bookings/{booking_ref}/cancel", dependencies=_AUDITED, summary="Cancel (admin)",
             description="Requires `b2c.cabs.manage`. With a captured payment, opens a refund on the shared "
                         "cancellation desk for the FULL amount unless `refund_amount` is given. No money moves "
                         "here: the refund is made from /api/admin/cancellations with maker-checker approval.")
def cancel(booking_ref: str, payload: AdminCancelRequest, request: Request,
           db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    try:
        out = desk.cancel_by_admin(db, booking_ref, reason=payload.reason, refund_amount=payload.refund_amount,
                                   actor=user)
    except CabAdminError as exc:
        raise _refused(db, user, "cab.booking.cancel", "cab_booking", booking_ref, exc)
    b, req = out["booking"], out["request"]
    _commit(db, request, user, action="cab.booking.cancel", entity_type="cab_booking", entity_id=b.booking_ref,
            reference_id=b.customer_cab_booking_id,
            summary=f"cancelled {b.booking_ref}" + (f"; refund {req.refund_amount} on {req.cancellation_ref}" if req else ""),
            previous={"status": out["previous"]},
            new={"status": "cancelled", "reason": payload.reason,
                 "cancellation_ref": req.cancellation_ref if req else None,
                 "refund_amount": req.refund_amount if req else None})
    return desk.get_booking(db, b.booking_ref)


@router.post("/bookings/{booking_ref}/notes", dependencies=_AUDITED, summary="Add a staff note",
             description="Requires `b2c.cabs.manage`. Staff-only timeline entry; never shown to the customer.")
def add_note(booking_ref: str, payload: NoteRequest, request: Request,
             db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    try:
        row = desk.add_note(db, booking_ref, payload.note, user)
    except CabAdminError as exc:
        raise _refused(db, user, "cab.booking.note", "cab_booking", booking_ref, exc)
    _commit(db, request, user, action="cab.booking.note", entity_type="cab_booking", entity_id=booking_ref.upper(),
            reference_id=row.cab_booking_id, summary=f"added a note to {booking_ref.upper()}")
    return desk.get_booking(db, booking_ref)


def _require_tripjack_booking(db: Session, user: User, booking_ref: str, action: str) -> Any:
    """Shared precondition for every TripJack supplier-lifecycle admin
    action: the booking must exist and be TripJack-sourced. Raised as a
    refusal (audited) rather than returned, so every caller gets the same
    403/404/400 shape."""
    booking = desk.booking_by_ref(db, booking_ref)
    if booking is None:
        raise _refused(db, user, action, "cab_booking", booking_ref,
                        CabAdminError("not_found", "No such cab booking.", 404))
    if booking.source_supplier != "tripjack":
        raise _refused(db, user, action, "cab_booking", booking_ref,
                        CabAdminError("not_tripjack", "This booking was not sourced from TripJack.", 400))
    return booking


def _require_customer_payment_captured(db: Session, user: User, booking: Any, action: str) -> None:
    """The HDFC payment-capture gate (Phase 3, item 1): every TripJack
    supplier action that would talk to the vendor (create booking, pay,
    confirm) must first prove — from the server's own, authoritative
    ``CustomerCabBookingPayment`` row, never a client-supplied status or
    the booking's ``status`` column alone — that the CUSTOMER's HDFC
    payment was actually captured. Checked fresh on every call, so a
    duplicate request gets the same check every time; nothing here can be
    bypassed by the client asserting anything."""
    if cxb.captured_payment(db, booking) is None:
        raise _refused(db, user, action, "cab_booking", booking.booking_ref,
                        CabAdminError("payment_not_captured",
                                       "Verified customer payment (HDFC capture) is required before any "
                                       "TripJack supplier action.", 409))


@router.post("/bookings/{booking_ref}/tripjack/book", dependencies=_AUDITED,
             summary="Create the TripJack vendor booking",
             description=("Requires `b2c.cabs.manage`. The ONLY path that calls TripJack's own create-booking "
                          "API for a TripJack-sourced customer booking — the customer's own `/cab-bookings/"
                          "tripjack` only ever writes the local `pending` row (see "
                          "customer_cab_booking_service.create_tripjack_booking's docstring). Goes through the "
                          "durable claim/lease state machine in tripjack_cab_booking_lifecycle.py: a no-op, "
                          "returned as-is, for any booking that is not `not_started`/`creation_failed` — in "
                          "particular, calling this twice never creates a second vendor booking. Refused with "
                          "409 unless the customer's HDFC payment is already captured."))
def create_tripjack_vendor_booking(booking_ref: str, request: Request,
                                    db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    # A plain, UNLOCKED read — never _lock_booking's FOR UPDATE here. Locking
    # the row and then calling advance_booking_creation (which makes its own
    # external HTTP call to TripJack) would hold that lock across the
    # request, exactly the bug Phase 1's critical fix removed. The lifecycle
    # service claims the row itself, atomically, with no lock held during
    # the call — see _claim/_record_booking_result in that module.
    booking = _require_tripjack_booking(db, user, booking_ref, "cab.booking.tripjack_book")
    _require_customer_payment_captured(db, user, booking, "cab.booking.tripjack_book")
    previous_status = booking.tripjack_booking_status
    already_had_vendor_id = booking.tripjack_booking_id
    try:
        booking = lifecycle.advance_booking_creation(db, booking)
    except lifecycle.TripJackSupplierMisconfigured as exc:
        # OUR credential/config problem, not this booking's — left exactly
        # as it was, untouched and retryable once the deployment is fixed.
        raise _refused(db, user, "cab.booking.tripjack_book", "cab_booking", booking_ref,
                        CabAdminError("not_configured", str(exc), 503))
    # advance_booking_creation is a no-op, returned as-is, for anything NOT
    # eligible to claim (already has a vendor id, already in flight, or
    # already past this step) — see its own docstring. Nothing changed, so
    # this must not be recorded as a fresh success: a second call here (or
    # a race with another worker that claimed it first) would otherwise log
    # a misleading duplicate "created the vendor booking" entry.
    if booking.tripjack_booking_status == previous_status and booking.tripjack_booking_id == already_had_vendor_id:
        db.rollback()
        return {
            "booking_ref": booking.booking_ref,
            "tripjack_booking_status": booking.tripjack_booking_status,
            "tripjack_booking_id": booking.tripjack_booking_id,
        }
    # advance_booking_creation already committed the booking's own state
    # change (TRANSACTION 1 claim, TRANSACTION 2 result) before returning —
    # that durability is what the claim/lease design is for. This is a
    # THIRD, separate transaction for the audit trail alone: if it fails,
    # the booking's state change still stands (it was already durable), but
    # this particular admin action would not show up in the audit log. That
    # asymmetry is the accepted trade-off of never holding a lock across
    # the external call; it was flagged, not hidden, in review.
    _commit(db, request, user, action="cab.booking.tripjack_book", entity_type="cab_booking",
            entity_id=booking.booking_ref, reference_id=booking.customer_cab_booking_id,
            summary=f"invoked the TripJack vendor booking state machine for {booking.booking_ref}",
            previous={"tripjack_booking_status": previous_status},
            new={"tripjack_booking_status": booking.tripjack_booking_status,
                 "tripjack_booking_id": booking.tripjack_booking_id})
    return {
        "booking_ref": booking.booking_ref,
        "tripjack_booking_status": booking.tripjack_booking_status,
        "tripjack_booking_id": booking.tripjack_booking_id,
    }


@router.post("/bookings/{booking_ref}/tripjack/pay", dependencies=_AUDITED,
             summary="Pay the TripJack vendor for this booking",
             description=("Requires `b2c.cabs.manage`. Debits the TripJack wallet once, through "
                          "tripjack_cab_booking_lifecycle.advance_payment — a no-op for any booking not "
                          "currently `payment_pending`/`payment_failed`, so calling this twice never pays "
                          "twice. This is SUPPLIER payment (our TripJack wallet), never the customer's HDFC "
                          "payment — the two are never conflated. Refused with 409 unless the customer's HDFC "
                          "payment is already captured."))
def pay_tripjack_vendor_booking(booking_ref: str, request: Request,
                                 db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    booking = _require_tripjack_booking(db, user, booking_ref, "cab.booking.tripjack_pay")
    _require_customer_payment_captured(db, user, booking, "cab.booking.tripjack_pay")
    previous_status = booking.tripjack_booking_status
    try:
        booking = lifecycle.advance_payment(db, booking)
    except lifecycle.TripJackSupplierMisconfigured as exc:
        raise _refused(db, user, "cab.booking.tripjack_pay", "cab_booking", booking_ref,
                        CabAdminError("not_configured", str(exc), 503))
    except ValueError as exc:
        raise _refused(db, user, "cab.booking.tripjack_pay", "cab_booking", booking_ref,
                        CabAdminError("invalid_state", str(exc), 400))
    if booking.tripjack_booking_status == previous_status:
        db.rollback()
        return {"booking_ref": booking.booking_ref, "tripjack_booking_status": booking.tripjack_booking_status}
    _commit(db, request, user, action="cab.booking.tripjack_pay", entity_type="cab_booking",
            entity_id=booking.booking_ref, reference_id=booking.customer_cab_booking_id,
            summary=f"invoked the TripJack supplier-payment state machine for {booking.booking_ref}",
            previous={"tripjack_booking_status": previous_status},
            new={"tripjack_booking_status": booking.tripjack_booking_status})
    return {"booking_ref": booking.booking_ref, "tripjack_booking_status": booking.tripjack_booking_status}


@router.post("/bookings/{booking_ref}/tripjack/confirm", dependencies=_AUDITED,
             summary="Confirm the TripJack supplier payment",
             description=("Requires `b2c.cabs.manage`. Calls tripjack_cab_booking_lifecycle."
                          "mark_paid_confirmed — the ONLY way a booking reaches `paid`. Only valid once the "
                          "booking is `payment_awaiting_manual_verification` (i.e. advance_payment already "
                          "recorded a genuine supplier-payment success); a repeat call once already `paid` is "
                          "a safe no-op. The admin identity recorded is always the authenticated caller, never "
                          "anything the client asserts. Refused with 409 unless the customer's HDFC payment is "
                          "already captured."))
def confirm_tripjack_vendor_payment(booking_ref: str, payload: NoteRequest, request: Request,
                                     db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    booking = _require_tripjack_booking(db, user, booking_ref, "cab.booking.tripjack_confirm")
    _require_customer_payment_captured(db, user, booking, "cab.booking.tripjack_confirm")
    if booking.tripjack_booking_status == "paid":
        return {"booking_ref": booking.booking_ref, "tripjack_booking_status": "paid"}
    try:
        booking = lifecycle.mark_paid_confirmed(db, booking, admin_name=user.full_name, note=payload.note)
    except ValueError as exc:
        raise _refused(db, user, "cab.booking.tripjack_confirm", "cab_booking", booking_ref,
                        CabAdminError("invalid_state", str(exc), 409))
    _commit(db, request, user, action="cab.booking.tripjack_confirm", entity_type="cab_booking",
            entity_id=booking.booking_ref, reference_id=booking.customer_cab_booking_id,
            summary=f"confirmed the TripJack supplier payment for {booking.booking_ref}",
            previous={"tripjack_booking_status": "payment_awaiting_manual_verification"},
            new={"tripjack_booking_status": "paid"})
    return {"booking_ref": booking.booking_ref, "tripjack_booking_status": booking.tripjack_booking_status}


# ================================================================ suppliers
@router.get("/suppliers", summary="Cab suppliers", description="Requires `b2c.cabs.view`.")
def list_suppliers(search: str | None = Query(None, max_length=100), status: str | None = None,
                   db: Session = Depends(get_db), _: User = Depends(VIEW)):
    return fleet.list_suppliers(db, search=search, status=status)


@router.get("/suppliers/{supplier_id}", summary="One supplier", description="Requires `b2c.cabs.view`.")
def get_supplier(supplier_id: int, db: Session = Depends(get_db), _: User = Depends(VIEW)):
    try:
        return fleet.supplier_dict(db, fleet.get_supplier(db, supplier_id))
    except CabAdminError as exc:
        raise _http(exc)


@router.post("/suppliers", status_code=201, dependencies=_AUDITED, summary="Add a supplier",
             description="Requires `b2c.cabs.manage`.")
def create_supplier(payload: SupplierCreate, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(MANAGE)):
    try:
        row = fleet.create_supplier(db, payload.model_dump(), user.user_id)
    except CabAdminError as exc:
        raise _refused(db, user, "cab.supplier.create", "cab_supplier", payload.code, exc)
    out = fleet.supplier_dict(db, row, counts=False)
    _commit(db, request, user, action="cab.supplier.create", entity_type="cab_supplier",
            entity_id=row.customer_cab_supplier_id, reference_id=row.customer_cab_supplier_id,
            summary=f"added cab supplier {row.code}", new=out)
    return fleet.supplier_dict(db, row)


@router.patch("/suppliers/{supplier_id}", dependencies=_AUDITED, summary="Edit a supplier",
              description="Requires `b2c.cabs.manage`.")
def update_supplier(supplier_id: int, payload: SupplierUpdate, request: Request,
                    db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    try:
        row, before, after = fleet.update_supplier(db, supplier_id, payload.model_dump(exclude_unset=True), user.user_id)
    except CabAdminError as exc:
        raise _refused(db, user, "cab.supplier.update", "cab_supplier", supplier_id, exc)
    if after:
        _commit(db, request, user, action="cab.supplier.update", entity_type="cab_supplier", entity_id=supplier_id,
                reference_id=supplier_id, summary=f"edited cab supplier {row.code}", previous=before, new=after)
    else:
        db.rollback()
    return fleet.supplier_dict(db, fleet.get_supplier(db, supplier_id))


@router.post("/suppliers/{supplier_id}/status", dependencies=_AUDITED, summary="Activate / deactivate a supplier",
             description="Requires `b2c.cabs.manage`. Deactivation is refused while the supplier has live trips.")
def set_supplier_status(supplier_id: int, payload: SupplierStatus, request: Request,
                        db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    try:
        row, previous = fleet.set_supplier_status(db, supplier_id, payload.status, user.user_id)
    except CabAdminError as exc:
        raise _refused(db, user, "cab.supplier.status", "cab_supplier", supplier_id, exc)
    _commit(db, request, user, action="cab.supplier.status", entity_type="cab_supplier", entity_id=supplier_id,
            reference_id=supplier_id, summary=f"set cab supplier {row.code} {row.status}",
            previous={"status": previous}, new={"status": row.status})
    return fleet.supplier_dict(db, fleet.get_supplier(db, supplier_id))


# ================================================================ vehicles
@router.get("/vehicles", summary="Cab vehicles", description="Requires `b2c.cabs.view`.")
def list_vehicles(search: str | None = Query(None, max_length=40), supplier_id: int | None = None,
                  availability: str | None = None, category: str | None = None,
                  db: Session = Depends(get_db), _: User = Depends(VIEW)):
    return fleet.list_vehicles(db, search=search, supplier_id=supplier_id, availability=availability, category=category)


@router.get("/vehicles/{vehicle_id}", summary="One vehicle", description="Requires `b2c.cabs.view`.")
def get_vehicle(vehicle_id: int, db: Session = Depends(get_db), _: User = Depends(VIEW)):
    try:
        return fleet.vehicle_dict(db, fleet.get_vehicle(db, vehicle_id), detail=True)
    except CabAdminError as exc:
        raise _http(exc)


@router.post("/vehicles", status_code=201, dependencies=_AUDITED, summary="Add a vehicle",
             description="Requires `b2c.cabs.manage`. Registration must be a valid Indian number plate and unique.")
def create_vehicle(payload: VehicleCreate, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(MANAGE)):
    try:
        row = fleet.create_vehicle(db, payload.model_dump(), user.user_id)
    except CabAdminError as exc:
        raise _refused(db, user, "cab.vehicle.create", "cab_vehicle", payload.registration_no, exc)
    out = fleet.vehicle_dict(db, row)
    _commit(db, request, user, action="cab.vehicle.create", entity_type="cab_vehicle",
            entity_id=row.customer_cab_vehicle_id, reference_id=row.customer_cab_vehicle_id,
            summary=f"added vehicle {row.registration_no}", new=out)
    return fleet.vehicle_dict(db, row, detail=True)


@router.patch("/vehicles/{vehicle_id}", dependencies=_AUDITED, summary="Edit a vehicle",
              description="Requires `b2c.cabs.manage`. Supplier, category, seats and model cannot change while "
                          "the vehicle is on live trips.")
def update_vehicle(vehicle_id: int, payload: VehicleUpdate, request: Request,
                   db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    try:
        row, before, after = fleet.update_vehicle(db, vehicle_id, payload.model_dump(exclude_unset=True), user.user_id)
    except CabAdminError as exc:
        raise _refused(db, user, "cab.vehicle.update", "cab_vehicle", vehicle_id, exc)
    if after:
        _commit(db, request, user, action="cab.vehicle.update", entity_type="cab_vehicle", entity_id=vehicle_id,
                reference_id=vehicle_id, summary=f"edited vehicle {row.registration_no}", previous=before, new=after)
    else:
        db.rollback()
    return fleet.vehicle_dict(db, fleet.get_vehicle(db, vehicle_id), detail=True)


@router.post("/vehicles/{vehicle_id}/maintenance", dependencies=_AUDITED, summary="Maintenance on / off",
             description="Requires `b2c.cabs.manage`. Refused while the vehicle is on live trips.")
def vehicle_maintenance(vehicle_id: int, payload: MaintenanceToggle, request: Request,
                        db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    try:
        row, previous = fleet.set_vehicle_maintenance(db, vehicle_id, payload.on, user.user_id)
    except CabAdminError as exc:
        raise _refused(db, user, "cab.vehicle.maintenance", "cab_vehicle", vehicle_id, exc)
    _commit(db, request, user, action="cab.vehicle.maintenance", entity_type="cab_vehicle", entity_id=vehicle_id,
            reference_id=vehicle_id, summary=f"vehicle {row.registration_no}: {previous} -> {row.availability}",
            previous={"availability": previous}, new={"availability": row.availability, "note": payload.note})
    return fleet.vehicle_dict(db, row, detail=True)


@router.post("/vehicles/{vehicle_id}/deactivate", dependencies=_AUDITED, summary="Deactivate a vehicle",
             description="Requires `b2c.cabs.manage`. Refused while the vehicle is on live trips.")
def deactivate_vehicle(vehicle_id: int, request: Request, db: Session = Depends(get_db),
                       user: User = Depends(MANAGE)):
    return _vehicle_active(vehicle_id, False, request, db, user)


@router.post("/vehicles/{vehicle_id}/reactivate", dependencies=_AUDITED, summary="Reactivate a vehicle",
             description="Requires `b2c.cabs.manage`. Its supplier must be active.")
def reactivate_vehicle(vehicle_id: int, request: Request, db: Session = Depends(get_db),
                       user: User = Depends(MANAGE)):
    return _vehicle_active(vehicle_id, True, request, db, user)


def _vehicle_active(vehicle_id: int, active: bool, request: Request, db: Session, user: User):
    action = "cab.vehicle.reactivate" if active else "cab.vehicle.deactivate"
    try:
        row, previous = fleet.set_vehicle_active(db, vehicle_id, active, user.user_id)
    except CabAdminError as exc:
        raise _refused(db, user, action, "cab_vehicle", vehicle_id, exc)
    _commit(db, request, user, action=action, entity_type="cab_vehicle", entity_id=vehicle_id, reference_id=vehicle_id,
            summary=f"vehicle {row.registration_no}: {previous} -> {row.availability}",
            previous={"availability": previous}, new={"availability": row.availability})
    return fleet.vehicle_dict(db, row, detail=True)


# ================================================================ drivers
@router.get("/drivers", summary="Cab drivers", description="Requires `b2c.cabs.view`.")
def list_drivers(search: str | None = Query(None, max_length=100), supplier_id: int | None = None,
                 availability: str | None = None,
                 licence_expiring_within: int | None = Query(None, ge=0, le=3650),
                 db: Session = Depends(get_db), _: User = Depends(VIEW)):
    return fleet.list_drivers(db, search=search, supplier_id=supplier_id, availability=availability,
                              licence_expiring_within=licence_expiring_within)


@router.get("/drivers/{driver_id}", summary="One driver", description="Requires `b2c.cabs.view`.")
def get_driver(driver_id: int, db: Session = Depends(get_db), _: User = Depends(VIEW)):
    try:
        return fleet.driver_dict(db, fleet.get_driver(db, driver_id), detail=True)
    except CabAdminError as exc:
        raise _http(exc)


@router.post("/drivers", status_code=201, dependencies=_AUDITED, summary="Add a driver",
             description="Requires `b2c.cabs.manage`. 15-character Indian licence, unique, not expired.")
def create_driver(payload: DriverCreate, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(MANAGE)):
    try:
        row = fleet.create_driver(db, payload.model_dump(), user.user_id)
    except CabAdminError as exc:
        raise _refused(db, user, "cab.driver.create", "cab_driver", None, exc)
    out = fleet.driver_dict(db, row)
    _commit(db, request, user, action="cab.driver.create", entity_type="cab_driver",
            entity_id=row.customer_cab_driver_id, reference_id=row.customer_cab_driver_id,
            summary=f"added driver {row.full_name}", new=out)
    return fleet.driver_dict(db, row, detail=True)


@router.patch("/drivers/{driver_id}", dependencies=_AUDITED, summary="Edit a driver",
              description="Requires `b2c.cabs.manage`.")
def update_driver(driver_id: int, payload: DriverUpdate, request: Request,
                  db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    try:
        row, before, after = fleet.update_driver(db, driver_id, payload.model_dump(exclude_unset=True), user.user_id)
    except CabAdminError as exc:
        raise _refused(db, user, "cab.driver.update", "cab_driver", driver_id, exc)
    if after:
        _commit(db, request, user, action="cab.driver.update", entity_type="cab_driver", entity_id=driver_id,
                reference_id=driver_id, summary=f"edited driver {row.full_name}", previous=before, new=after)
    else:
        db.rollback()
    return fleet.driver_dict(db, fleet.get_driver(db, driver_id), detail=True)


@router.post("/drivers/{driver_id}/availability", dependencies=_AUDITED, summary="Available / off duty",
             description="Requires `b2c.cabs.manage`. Off duty is refused while the driver has live trips.")
def driver_availability(driver_id: int, payload: DriverAvailability, request: Request,
                        db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    try:
        row, previous = fleet.set_driver_availability(db, driver_id, payload.availability, user.user_id)
    except CabAdminError as exc:
        raise _refused(db, user, "cab.driver.availability", "cab_driver", driver_id, exc)
    _commit(db, request, user, action="cab.driver.availability", entity_type="cab_driver", entity_id=driver_id,
            reference_id=driver_id, summary=f"driver {row.full_name}: {previous} -> {row.availability}",
            previous={"availability": previous}, new={"availability": row.availability})
    return fleet.driver_dict(db, row, detail=True)


@router.post("/drivers/{driver_id}/deactivate", dependencies=_AUDITED, summary="Deactivate a driver",
             description="Requires `b2c.cabs.manage`. Refused while the driver has live trips.")
def deactivate_driver(driver_id: int, request: Request, db: Session = Depends(get_db),
                      user: User = Depends(MANAGE)):
    return _driver_active(driver_id, False, request, db, user)


@router.post("/drivers/{driver_id}/reactivate", dependencies=_AUDITED, summary="Reactivate a driver",
             description="Requires `b2c.cabs.manage`. Needs a valid licence and an active supplier.")
def reactivate_driver(driver_id: int, request: Request, db: Session = Depends(get_db),
                      user: User = Depends(MANAGE)):
    return _driver_active(driver_id, True, request, db, user)


def _driver_active(driver_id: int, active: bool, request: Request, db: Session, user: User):
    action = "cab.driver.reactivate" if active else "cab.driver.deactivate"
    try:
        row, previous = fleet.set_driver_active(db, driver_id, active, user.user_id)
    except CabAdminError as exc:
        raise _refused(db, user, action, "cab_driver", driver_id, exc)
    _commit(db, request, user, action=action, entity_type="cab_driver", entity_id=driver_id, reference_id=driver_id,
            summary=f"driver {row.full_name}: {previous} -> {row.availability}",
            previous={"availability": previous}, new={"availability": row.availability})
    return fleet.driver_dict(db, row, detail=True)


# ================================================================ pricing
@router.get("/pricing", summary="Cab rate card", description="Requires `b2c.cabs.view`. Includes `pricing_version`, "
            "which every pricing write must echo as `expected_version`.")
def get_pricing(db: Session = Depends(get_db), _: User = Depends(VIEW)):
    return fleet.pricing_overview(db)


@router.post("/pricing/preview", summary="Preview the live fare",
             description="Requires `b2c.cabs.view`. Runs the same pricing the customer search and booking run.")
def pricing_preview(payload: PricingPreviewRequest, db: Session = Depends(get_db), _: User = Depends(VIEW)):
    criteria = payload.model_dump(exclude={"model_code"})
    try:
        return fleet.preview(db, criteria, payload.model_code)
    except CabAdminError as exc:
        raise _http(exc)


def _price_write(db, request, user, action, entity_type, entity_id, fn):
    try:
        result = fn()
    except CabAdminError as exc:
        raise _refused(db, user, action, entity_type, entity_id, exc)
    return result


@router.put("/pricing/fare-rules/{category}", dependencies=_AUDITED, summary="Edit a category's rate card",
            description="Requires `b2c.cabs.manage` AND `b2c.pricing.manage`. Bumps `pricing_version`; a stale "
                        "`expected_version` is refused with 409. Existing bookings keep their frozen fares.")
def update_fare_rule(category: str, payload: FareRuleUpdate, request: Request,
                     db: Session = Depends(get_db), user: User = Depends(PRICE)):
    data = payload.model_dump(exclude={"expected_version"}, exclude_unset=True)
    rule, before, after, version = _price_write(
        db, request, user, "cab.pricing.fare_rule", "cab_fare_rule", category,
        lambda: fleet.update_fare_rule(db, category, data, payload.expected_version, user.user_id))
    if after:
        _commit(db, request, user, action="cab.pricing.fare_rule", entity_type="cab_fare_rule", entity_id=rule.category,
                summary=f"edited the {rule.category} cab rate card (pricing v{version})",
                previous=before, new={**after, "pricing_version": version})
    else:
        db.rollback()
    return fleet.pricing_overview(db)


@router.patch("/pricing/settings", dependencies=_AUDITED, summary="Edit GST, charges, policy and booking window",
              description="Requires `b2c.cabs.manage` AND `b2c.pricing.manage`. Version-checked.")
def update_pricing_settings(payload: PricingSettingsUpdate, request: Request,
                            db: Session = Depends(get_db), user: User = Depends(PRICE)):
    data = payload.model_dump(exclude={"expected_version"}, exclude_unset=True)
    s, before, after = _price_write(
        db, request, user, "cab.pricing.settings", "cab_pricing_settings", 1,
        lambda: fleet.update_settings(db, data, payload.expected_version, user.user_id))
    if after:
        _commit(db, request, user, action="cab.pricing.settings", entity_type="cab_pricing_settings", entity_id=1,
                summary=f"edited cab pricing settings (pricing v{s.pricing_version})",
                previous=before, new={**after, "pricing_version": int(s.pricing_version)})
    else:
        db.rollback()
    return fleet.pricing_overview(db)


@router.post("/pricing/rental-packages", status_code=201, dependencies=_AUDITED, summary="Add a rental package",
             description="Requires `b2c.cabs.manage` AND `b2c.pricing.manage`. Version-checked.")
def create_rental_package(payload: RentalPackageCreate, request: Request,
                          db: Session = Depends(get_db), user: User = Depends(PRICE)):
    data = payload.model_dump(exclude={"expected_version"})
    row, version = _price_write(
        db, request, user, "cab.pricing.rental_package.create", "cab_rental_package", payload.code,
        lambda: fleet.create_rental_package(db, data, payload.expected_version, user.user_id))
    _commit(db, request, user, action="cab.pricing.rental_package.create", entity_type="cab_rental_package",
            entity_id=row.code, summary=f"added rental package {row.code} (pricing v{version})",
            new={"code": row.code, "hours": row.hours, "included_km": row.included_km,
                 "is_active": row.is_active, "pricing_version": version})
    return fleet.pricing_overview(db)


@router.patch("/pricing/rental-packages/{code}", dependencies=_AUDITED, summary="Edit a rental package",
              description="Requires `b2c.cabs.manage` AND `b2c.pricing.manage`. Version-checked.")
def update_rental_package(code: str, payload: RentalPackageUpdate, request: Request,
                          db: Session = Depends(get_db), user: User = Depends(PRICE)):
    data = payload.model_dump(exclude={"expected_version"}, exclude_unset=True)
    row, before, after, version = _price_write(
        db, request, user, "cab.pricing.rental_package.update", "cab_rental_package", code,
        lambda: fleet.update_rental_package(db, code, data, payload.expected_version, user.user_id))
    if after:
        _commit(db, request, user, action="cab.pricing.rental_package.update", entity_type="cab_rental_package",
                entity_id=row.code, summary=f"edited rental package {row.code} (pricing v{version})",
                previous=before, new={**after, "pricing_version": version})
    else:
        db.rollback()
    return fleet.pricing_overview(db)


@router.patch("/pricing/models/{code}", dependencies=_AUDITED, summary="Edit a car model's price multiplier / sale",
              description="Requires `b2c.cabs.manage` AND `b2c.pricing.manage`. Version-checked.")
def update_model(code: str, payload: CabModelUpdate, request: Request,
                 db: Session = Depends(get_db), user: User = Depends(PRICE)):
    data = payload.model_dump(exclude={"expected_version"}, exclude_unset=True)
    row, before, after, version = _price_write(
        db, request, user, "cab.pricing.model", "cab_model", code,
        lambda: fleet.update_model(db, code, data, payload.expected_version, user.user_id))
    if after:
        _commit(db, request, user, action="cab.pricing.model", entity_type="cab_model", entity_id=row.code,
                summary=f"edited car model {row.code} (pricing v{version})",
                previous=before, new={**after, "pricing_version": version})
    else:
        db.rollback()
    return fleet.pricing_overview(db)
