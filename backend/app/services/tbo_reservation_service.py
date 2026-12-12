"""Resolve a HELD TBO flight booking into a confirmed, ticketed one (item 4).

This is the DB-aware bridge between the pure orchestration
(``tbo_flight_booking_service``) and the held-booking machinery
(``supplier_guard``). It runs AFTER payment capture: a TBO booking holds
(``reservation_missing``) because ``confirm_booking`` will not confirm a
live-supplier flight with no ``supplier_order_id``; this reserves+tickets it with
TBO and then confirms it through the SAME ``complete_reservation`` every held
booking uses — so the existing payment path is untouched.

SAFETY (all enforced):
  * FAIL CLOSED. If TBO is not configured, nothing happens and the booking stays
    held (money already captured and never lost); returns ``not_configured``.
  * IDEMPOTENT. ``reserve`` reconciles instead of re-booking when the booking
    already carries a supplier order id, and ``complete_reservation`` confirms at
    most once. Re-running this on a confirmed booking is a no-op.
  * NEVER CONFIRM UNTICKETED. The booking is confirmed only when TBO reports it
    genuinely ticketed; otherwise it stays held for reconciliation.
  * NEVER FABRICATE. PNR / order id come only from TBO.

LIVE VERIFICATION is unavailable (no TBO sandbox creds), so in this environment
``tbo_available()`` is False and this always fails closed. The logic is proven by
mock tests; it is NOT TBO-verified.
"""
from __future__ import annotations

import logging

from app.integrations.tbo.exceptions import TBOError
from app.services import supplier_guard
from app.services import tbo_flight_booking_service as tbo

logger = logging.getLogger(__name__)


def _passenger_dicts(booking) -> list[dict]:
    """``CustomerBookingPassenger`` rows -> the dicts the TBO mapper reads.

    The booking's contact passenger is the lead. Each passenger also carries:

      * ``seat_code`` - their chosen seat (the SSR seat ``Code``);
      * ``ssr_codes`` - their meal / extra-baggage codes: add-on rows addressed
        to them, plus party-wide rows (no ``passenger_index``), which were priced
        once per passenger;
      * the frequent-flyer pair, only when the airline is stored as a 2-letter
        IATA code (the form stores a display name such as "IndiGo"; mapping names
        to codes is not done here, so a name is not sent as a code);
      * on the lead only, the booking's GST invoice details.
    """
    import re

    addons = list(getattr(booking, "addons", None) or [])
    gst = None
    if getattr(booking, "gst_number", None):
        gst = {
            "gst_number": booking.gst_number,
            "company_name": getattr(booking, "gst_company_name", None),
            "company_address": getattr(booking, "gst_company_address", None),
            "company_email": getattr(booking, "gst_company_email", None),
            "company_contact": getattr(booking, "gst_company_contact", None),
        }
    out: list[dict] = []
    for p in sorted(booking.passengers, key=lambda x: x.passenger_index):
        mine = [a.code for a in addons
                if getattr(a, "passenger_index", None) in (None, p.passenger_index)]
        ff_air = (getattr(p, "frequent_flyer_airline", None) or "").strip().upper()
        ff_ok = bool(re.fullmatch(r"[A-Z0-9]{2}", ff_air))
        out.append({
            "title": p.title,
            "first_name": p.first_name,
            "last_name": p.last_name,
            "type": p.traveller_type,
            "gender": p.gender,
            "date_of_birth": p.date_of_birth.isoformat() if p.date_of_birth else None,
            "nationality": p.nationality,
            "passport_no": p.passport_number,
            "passport_expiry": p.passport_expiry.isoformat() if p.passport_expiry else None,
            # Address (mandatory on the TBO Book request; the mapper gives a
            # passenger without one the lead's) and the passport issue date.
            # PAN is kept on the row and enforced at booking, but not put on the
            # wire: the Air Book field name for it is unconfirmed.
            "address_line1": getattr(p, "address_line1", None),
            "city": getattr(p, "city", None),
            "country_code": getattr(p, "country_code", None),
            "pan": getattr(p, "pan", None),
            "passport_issue_date": (
                p.passport_issue_date.isoformat()
                if getattr(p, "passport_issue_date", None) else None
            ),
            "ff_airline_code": ff_air if ff_ok else None,
            "ff_number": (getattr(p, "frequent_flyer_number", None) or None) if ff_ok else None,
            "seat_code": getattr(p, "seat_number", None),
            "ssr_codes": mine,
            "gst": gst if p.is_contact else None,
            "mobile": p.mobile,
            "email": p.email,
            "is_lead": bool(p.is_contact),
        })
    return out


def resolve_reservation(db, booking, *, client=None) -> str:
    """Reserve+ticket a held TBO booking with the supplier, then confirm it once.

    Returns a short stable code: ``confirmed``, ``held`` (TBO did not ticket it),
    ``not_configured`` (TBO unavailable — fail closed), ``not_live_supplier`` (not
    a TBO booking), ``supplier_error`` (a TBO failure; booking stays held). The
    caller commits.
    """
    from app.services import flight_supplier_service as supplier

    if supplier_guard.booking_supplier(booking) != tbo.mapper.SUPPLIER and supplier.active_provider() != supplier.TBO:
        return "not_live_supplier"

    # FAIL CLOSED: no credentials ⇒ do not attempt a reservation; the booking
    # stays held with its captured payment intact.
    if not supplier.tbo_available():
        logger.info("TBO reservation skipped for %s: TBO not configured (fail-closed).",
                    getattr(booking, "booking_ref", "?"))
        return "not_configured"

    offer_handle = (getattr(booking, "supplier_offer_id", None) or "").strip()
    if not offer_handle:
        logger.error("TBO reservation refused for %s: no supplier offer handle.",
                     getattr(booking, "booking_ref", "?"))
        return "supplier_error"

    try:
        res = tbo.reserve(
            offer_handle=offer_handle,
            passengers=_passenger_dicts(booking),
            existing_order_id=(getattr(booking, "supplier_order_id", None) or None),
            shown_amount=getattr(booking, "supplier_total_amount", None),
            client=client,
        )
    except TBOError as exc:
        # Any TBO failure (not configured, price change, timeout unresolved, API
        # refusal) leaves the booking HELD. The money is captured and safe; an
        # operator/sweep can retry or cancel+refund.
        logger.warning("TBO reservation failed for %s: %s", getattr(booking, "booking_ref", "?"),
                       type(exc).__name__)
        return "supplier_error"

    if not (res.ticketed and res.order_id):
        logger.error("TBO did not ticket %s (order_id=%s status=%s); staying held.",
                     getattr(booking, "booking_ref", "?"), res.order_id, res.supplier_status)
        return "held"

    # Persist the ticket record BEFORE confirming, in the same transaction the
    # caller commits: per-passenger ticket number + TicketId (TicketId is
    # required by a later SendChangeRequest — bug B7) and the TBO invoice no.
    _store_ticket_record(booking, res)

    code = supplier_guard.complete_reservation(
        db, booking.booking_ref,
        supplier_order_id=res.order_id, pnr=res.pnr,
        supplier_status=(res.supplier_status or "confirmed"), verified_by="tbo",
    )
    return "confirmed" if code in ("confirmed", "already_confirmed") else code


def resolve_held_tbo_bookings(db, *, limit: int = 50) -> dict:
    """Sweep: reserve + ticket every held TBO booking, then confirm it.

    THE AUTOMATIC "after payment capture" TRIGGER. Payment capture deliberately
    HOLDS a TBO booking (reservation_missing, money captured) rather than
    ticketing inline — capture must stay fast and money-safe. This sweep (run
    from the payment sweep loop) is what then tickets each held booking, and it
    is naturally retryable: a booking TBO could not ticket this pass stays held
    and is retried next pass.

    FAIL CLOSED / ISOLATED: a no-op when TBO is unconfigured; each booking is
    committed on its own, and one booking's failure never rolls back another's.
    Returns a small tally for the sweep log.
    """
    from sqlalchemy import select

    from app.models_customer import CustomerBooking, CustomerBookingStatus
    from app.services import flight_supplier_service as supplier

    tally = {"seen": 0, "confirmed": 0, "held": 0, "errors": 0}
    if not supplier.tbo_available():
        return tally  # unconfigured → nothing to do

    rows = db.execute(
        select(CustomerBooking)
        .where(
            CustomerBooking.supplier == tbo.mapper.SUPPLIER,
            CustomerBooking.supplier_status == supplier_guard.RESERVATION_MISSING,
            CustomerBooking.status == CustomerBookingStatus.PENDING.value,
        )
        .limit(limit)
    ).scalars().all()

    for booking in rows:
        tally["seen"] += 1
        try:
            code = resolve_reservation(db, booking)
            db.commit()
        except Exception:  # noqa: BLE001 - one booking must never sink the sweep
            db.rollback()
            tally["errors"] += 1
            logger.exception("Held TBO resolution raised for %s; left held.",
                             getattr(booking, "booking_ref", "?"))
            continue
        if code in ("confirmed", "already_confirmed"):
            tally["confirmed"] += 1
        else:
            tally["held"] += 1
    return tally


def _store_ticket_record(booking, res) -> None:
    """Write TBO's ticket numbers / TicketIds / invoice no. onto the booking.

    Only ever TBO's own values (never invented). Tickets are matched to our
    passengers by order after sorting both — TBO returns one Passenger per
    traveller. A value TBO omits is left as-is.
    """
    if getattr(res, "invoice_no", None):
        booking.supplier_invoice_no = str(res.invoice_no)[:40]
    tickets = list(getattr(res, "passenger_tickets", ()) or ())
    if not tickets:
        return
    passengers = sorted(booking.passengers, key=lambda x: x.passenger_index)
    for pax, tk in zip(passengers, tickets):
        if getattr(tk, "ticket_number", None):
            pax.supplier_ticket_number = str(tk.ticket_number)[:40]
        if getattr(tk, "ticket_id", None) is not None:
            pax.supplier_ticket_id = str(tk.ticket_id)[:40]
