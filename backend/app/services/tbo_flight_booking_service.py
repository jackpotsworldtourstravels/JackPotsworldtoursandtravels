"""TBO flight booking-path orchestration (Phase 2, items 2–5).

The single place that drives the TBO Air lifecycle over the adapter and maps its
answers onto our internal contracts. It calls the TBO client; it never touches
the database or the payment path directly — the caller (``supplier_guard`` /
reconciliation) owns the transaction, so this stays pure and fully mock-testable.

WHAT IT COVERS
  * fare rules      — FareRule (free-text airline rules, sanitised)
  * fare quote      — FareQuote re-price + fare-family flags + price-change guard
  * ancillaries     — SSR mapped to the seats / meals / baggage contract
  * reserve         — FareQuote → Book/Ticket (LCC vs Non-LCC) → GetBookingDetails
  * cancel          — SendChangeRequest
  * reconcile       — GetChangeRequestStatus (refund settlement)

THE SAFETY RULES (mandated, enforced here)
  * FAIL CLOSED. Nothing is reserved or ticketed unless TBO is actually
    configured; an absent credential raises :class:`TBONotConfigured` and the
    caller leaves the booking held rather than confirming it.
  * IDEMPOTENT. ``reserve`` never issues a second PNR/ticket: if the booking
    already carries a supplier order id it RECONCILES via GetBookingDetails
    instead of booking again, and a write (Book/Ticket) TIMEOUT is resolved by
    GetBookingDetails(TraceId) — never by retrying the write.
  * NEVER FABRICATE. A PNR / ticket number / status is only ever what TBO
    returned; a field TBO omits stays ``None``. A booking is reported ticketed
    ONLY when TBO says every passenger has a ticket number and a success status.
  * NEVER OVER-CHARGE. A FareQuote that reprices above what the customer was
    shown raises :class:`TBOPriceChanged`; we do not book at the new price.

NO LIVE VERIFICATION. TBO sandbox access (hosts + IP whitelist + credentials)
is unavailable, so this is proven against the documented contracts and mocked
payloads only — exactly like the adapter's own unit tests. It is wired behind
``flight_supplier_service.tbo_available()`` and the ``FLIGHT_SUPPLIER=tbo``
switch; the demo path is untouched and remains the default.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping, Sequence

from app.integrations.tbo import mapper
from app.integrations.tbo.client import TBOFlightClient
from app.integrations.tbo.exceptions import TBOAPIError, TBOError, TBOTimeout
from app.integrations.tbo.schemas import BOOKING_STATUS, TBOItinerary, TBOTicketInfo

logger = logging.getLogger(__name__)

#: ``FlightItinerary.Status`` values that can mean "ticketed". EVIDENCE: every
#: issued UAT Ticket and GetBookingDetails (tbo_cert_logs/sample_full*, 9 Dec
#: 2026) returned **5**; 1 ("Successful") is what both doc tables give for
#: Book/Ticket and is kept. The old check accepted ONLY 1, so a genuinely
#: ticketed booking read as not ticketed.
_STATUS_TICKETED = frozenset({1, 5})
#: Ticket's top-level ``TicketStatus`` on success (1 on every issued UAT ticket).
_TICKET_STATUS_OK = 1
#: Per-passenger ``Ticket.Status`` values meaning issued. UAT returns "OK"; the
#: rest are kept from the docs.
_TICKET_OK = {"OK", "Ticketed", "Success", "Successful", "Confirmed"}
#: Ticket refusal TBO sends when the same booking was already made (UAT:
#: ErrorCode 2, "Booking already exists for the same criteria (PNR: ...)").
#: Matched on the code AND the wording, since one sample is all we have.
_ERR_DUPLICATE_BOOKING = 2

#: TBO ``GetChangeRequestStatus`` → ``ChangeRequestStatus`` enum, verbatim from
#: the Air API docs (read 8 Dec 2026). Bug B6: the previous labels for 1–3 were
#: wrong (they read 1/2/3 as requested/in_progress/pending) and 6–8 were
#: missing entirely, so a refund's reported state could be wrong or unknown.
#: Only ``completed`` (4) settles a refund; every other code is in-flight.
CHANGE_REQUEST_STATUS = {
    0: "not_set",
    1: "unassigned",
    2: "assigned",
    3: "acknowledged",
    4: "completed",
    5: "rejected",
    6: "closed",
    7: "pending",
    8: "other",
}
#: The one terminal "money settled" code. Kept as a named constant so callers
#: never hard-code the integer.
CHANGE_REQUEST_COMPLETED = 4


# --------------------------------------------------------------------------- #
# Result shapes mapped onto our own vocabulary
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class TBOReservation:
    """The outcome of a reserve/reconcile, in our terms. Everything here is read
    straight from TBO — nothing is invented."""

    #: TBO BookingId, as text — this is our ``supplier_order_id``.
    order_id: str | None
    pnr: str | None
    ticket_numbers: tuple[str, ...]
    #: Our label for the supplier state, from BOOKING_STATUS.
    supplier_status: str | None
    #: True only when TBO reports a BookingId AND every passenger has a ticket
    #: number AND the itinerary status is Successful.
    ticketed: bool
    is_lcc: bool | None = None
    raw_status: int | None = None
    #: Per-passenger (PaxId, TicketId, TicketNumber) straight from TBO. TicketId
    #: is REQUIRED by SendChangeRequest (bug B7), so it must be persisted.
    passenger_tickets: tuple[TBOTicketInfo, ...] = field(default_factory=tuple)
    #: Every TicketId TBO issued — passed verbatim to a full cancellation.
    ticket_ids: tuple[int, ...] = field(default_factory=tuple)
    #: TBO InvoiceNo (finance/admin). ``None`` until TBO issues one.
    invoice_no: str | None = None


@dataclass(frozen=True)
class TBOFareOption:
    """A customer-facing fare option from FareQuote (the re-priced, bookable fare)."""

    offer_handle: str
    currency: str | None
    base_fare: float | None
    taxes: float | None
    total: float | None
    is_lcc: bool | None
    is_refundable: bool | None
    is_price_changed: bool | None
    passport_required_at_book: bool | None
    passport_required_at_ticket: bool | None
    pan_required_at_book: bool | None
    gst_mandatory: bool | None
    last_ticket_date: str | None
    fare_lines: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class TBOCancellation:
    change_request_id: int | None
    status_code: int | None
    status_label: str | None
    refund_amount: float | None
    currency: str | None


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _client(client: TBOFlightClient | None) -> TBOFlightClient:
    # An explicit client (tests, or the caller's own) always wins. Otherwise use
    # the client for the provider in force: the credential-free mock stand-in
    # under FLIGHT_SUPPLIER=mock, else the real TBOFlightClient (whose
    # construction raises TBONotConfigured when credentials/hosts are absent —
    # the fail-closed boundary for every live entry point here).
    if client is not None:
        return client
    from app.services.flight_supplier_service import active_flight_client
    return active_flight_client()


def _num(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(Decimal(str(value)))
    except (InvalidOperation, ValueError):
        return None


def _amounts_differ(shown: Any, now: Any) -> bool:
    try:
        return Decimal(str(shown)).normalize() != Decimal(str(now)).normalize()
    except (InvalidOperation, ValueError):
        return str(shown) != str(now)


def _is_ticketed(itin: TBOItinerary) -> bool:
    """True only when TBO shows a finished, issued ticket for every passenger:
    a BookingId and a PNR, an itinerary status that means ticketed, a successful
    ``TicketStatus`` when TBO sends one, and a ticket number with an issued
    status on every passenger. Read from real UAT Ticket/GetBookingDetails
    answers (status 5, ``TicketStatus`` 1, ``Ticket.Status`` "OK")."""
    if itin.booking_id is None or not itin.pnr:
        return False
    if itin.status not in _STATUS_TICKETED:
        return False
    ticket_status = getattr(itin, "ticket_status", None)
    if ticket_status is not None and ticket_status != _TICKET_STATUS_OK:
        return False
    if not itin.tickets:
        return False
    return all(t.ticket_number and (t.status is None or t.status in _TICKET_OK) for t in itin.tickets)


def _reservation_from(itin: TBOItinerary) -> TBOReservation:
    return TBOReservation(
        order_id=str(itin.booking_id) if itin.booking_id is not None else None,
        pnr=itin.pnr,
        ticket_numbers=tuple(t.ticket_number for t in itin.tickets if t.ticket_number),
        supplier_status=BOOKING_STATUS.get(itin.status) if itin.status is not None else None,
        ticketed=_is_ticketed(itin),
        is_lcc=itin.is_lcc,
        raw_status=itin.status,
        passenger_tickets=tuple(itin.tickets),
        ticket_ids=tuple(t.ticket_id for t in itin.tickets if t.ticket_id is not None),
        invoice_no=itin.invoice_no,
    )


# --------------------------------------------------------------------------- #
# Item 2 — fare families & rules
# --------------------------------------------------------------------------- #
def fare_rules(offer_handle: str, *, client: TBOFlightClient | None = None) -> dict:
    """FareRule for an offer — the airline's rules panel (free text). Read-only.

    Returned verbatim from TBO (the client already sanitises the transport); the
    UI renders it as supplier-provided rules, never as our own promise.
    """
    trace_id, result_index = mapper.parse_offer_handle(offer_handle)
    return _client(client).fare_rule(trace_id, result_index)


def fare_quote(
    offer_handle: str, *, shown_amount: Any = None, client: TBOFlightClient | None = None,
) -> TBOFareOption:
    """FareQuote — the re-priced, bookable fare and its flags (item 2).

    This is the single source of ``IsLCC`` and the required-field flags, per the
    spec. When ``shown_amount`` is given and the re-price moved above it, raises
    :class:`TBOPriceChanged` so we never book a fare the customer did not see.
    The provider-in-force gate is the caller's; this just drives the API.
    """
    trace_id, result_index = mapper.parse_offer_handle(offer_handle)
    quote = _client(client).fare_quote(trace_id, result_index)
    if shown_amount is not None and quote.fare.offered_fare is not None:
        if _amounts_differ(shown_amount, quote.fare.offered_fare):
            from app.integrations.tbo.exceptions import TBOPriceChanged
            raise TBOPriceChanged(
                offer_handle, str(shown_amount), str(quote.fare.offered_fare),
                quote.fare.currency or "",
            )
    return TBOFareOption(
        offer_handle=offer_handle,
        currency=quote.fare.currency,
        base_fare=_num(quote.fare.base_fare),
        taxes=_num(quote.fare.tax),
        total=_num(quote.fare.offered_fare),
        is_lcc=quote.is_lcc,
        is_refundable=quote.is_refundable,
        is_price_changed=quote.is_price_changed,
        passport_required_at_book=quote.is_passport_required_at_book,
        passport_required_at_ticket=quote.is_passport_required_at_ticket,
        pan_required_at_book=quote.is_pan_required_at_book,
        gst_mandatory=quote.is_gst_mandatory,
        last_ticket_date=quote.last_ticket_date,
        fare_lines=tuple(quote.fare_breakdown),
    )


# --------------------------------------------------------------------------- #
# Item 3 — SSR / ancillaries (seats, meals, baggage)
# --------------------------------------------------------------------------- #
def ancillaries(offer_handle: str, *, client: TBOFlightClient | None = None) -> dict:
    """SSR for an offer, mapped to our extras contract (item 3).

    Returns ``{seats, meals, baggage, unsupported}``. TBO states each group by
    segment; a group it does not return comes back EMPTY and is named in
    ``unsupported`` so the UI can show "not offered on this flight" rather than
    invent choices. Seat SELECTION itself is sent at Book/Ticket, not here.
    """
    trace_id, result_index = mapper.parse_offer_handle(offer_handle)
    raw = _client(client).ssr(trace_id, result_index)

    seats = raw.get("SeatDynamic") or raw.get("SegmentSeat") or []
    meals = raw.get("MealDynamic") or raw.get("Meal") or []
    baggage = raw.get("Baggage") or []
    unsupported = [name for name, group in
                   (("seats", seats), ("meals", meals), ("baggage", baggage)) if not group]
    return {
        "seats": seats,
        "meals": meals,
        "baggage": baggage,
        "unsupported": unsupported,
    }


# --------------------------------------------------------------------------- #
# Item 4 — Book / Ticket / GetBookingDetails
# --------------------------------------------------------------------------- #
def _price_changed(itin: TBOItinerary) -> bool:
    """TBO refused to issue at the old fare (Ticket ``IsPriceChanged`` or
    ``TicketStatus`` 8) and did not issue a ticket."""
    from app.integrations.tbo.schemas import TICKET_STATUS_PRICE_CHANGED

    changed = bool(itin.is_price_changed) or itin.ticket_status == TICKET_STATUS_PRICE_CHANGED
    return changed and not _is_ticketed(itin)


def issue_ticket(ticket_call, *, shown_amount: Any = None, label: str = "") -> TBOItinerary:
    """Run a Ticket call; on a price change, re-send it ONCE accepting the new price.

    ``ticket_call(price_change_accepted)`` is the bound LCC or Non-LCC Ticket
    call. TBO's Ticket doc: when the price changed, call Ticket again with
    ``IsPriceChangeAccepted=true`` and the new price applies.

    NEVER OVER-CHARGE, NEVER LOSE MONEY SILENTLY: when ``shown_amount`` (what the
    customer paid for the fare) is known and TBO's new fare is ABOVE it, we do
    not accept — :class:`TBOPriceChanged` is raised and the caller keeps the
    booking held for an operator. A new fare at or below it is accepted. With no
    ``shown_amount`` (the UAT certification script) the change is accepted once.
    A second price change is not chased: that answer is returned as-is.
    """
    itin = ticket_call(False)
    if not _price_changed(itin):
        return itin
    new_fare = itin.fare.offered_fare if itin.fare.offered_fare is not None else itin.fare.published_fare
    if shown_amount is not None and new_fare is not None:
        try:
            higher = Decimal(str(new_fare)) > Decimal(str(shown_amount))
        except (InvalidOperation, ValueError):
            higher = True
        if higher:
            from app.integrations.tbo.exceptions import TBOPriceChanged
            raise TBOPriceChanged(label, str(shown_amount), str(new_fare), itin.fare.currency or "")
    logger.info("TBO price changed at Ticket for %s (new fare %s); re-sending once with "
                "IsPriceChangeAccepted=true.", label, new_fare)
    return ticket_call(True)


def reserve(
    *,
    offer_handle: str,
    passengers: Sequence[Mapping[str, Any]],
    existing_order_id: str | None = None,
    shown_amount: Any = None,
    passport: Sequence[Mapping[str, Any]] | None = None,
    client: TBOFlightClient | None = None,
) -> TBOReservation:
    """Reserve and ticket a TBO flight, idempotently (item 4).

    Order: FareQuote (re-price guard) → branch on ``IsLCC`` → Book/Ticket →
    GetBookingDetails (the authority). Returns a :class:`TBOReservation`.

    IDEMPOTENCE / DUPLICATE PREVENTION
      * If ``existing_order_id`` is set (we already booked), this NEVER books
        again — it reconciles that BookingId via GetBookingDetails and returns
        its current state.
      * A write (Book/Ticket) TIMEOUT does not retry the write; it resolves the
        unknown outcome via GetBookingDetails(TraceId). If that cannot confirm a
        booking, the TBOTimeout propagates and the caller leaves the booking held.
    """
    c = _client(client)

    # Already reserved → reconcile, never re-book.
    if existing_order_id:
        return reconcile_booking(existing_order_id, client=c)

    trace_id, result_index = mapper.parse_offer_handle(offer_handle)

    # 1. Re-price and guard against a price change before any write.
    quote = c.fare_quote(trace_id, result_index)
    if shown_amount is not None and quote.fare.offered_fare is not None:
        if _amounts_differ(shown_amount, quote.fare.offered_fare):
            from app.integrations.tbo.exceptions import TBOPriceChanged
            raise TBOPriceChanged(
                offer_handle, str(shown_amount), str(quote.fare.offered_fare),
                quote.fare.currency or "",
            )

    pax = mapper.passengers_to_book(passengers, quote.fare_breakdown)

    # The customer's chosen seats / meals / extra baggage go into the request
    # itself (LCC: SeatDynamic/MealDynamic/Baggage on Ticket; non-LCC: Meal/Seat
    # on Book), echoed from a fresh SSR read of this same offer. A selection the
    # SSR no longer offers raises TBOError BEFORE any write, so nothing paid for
    # is silently dropped — the caller leaves the booking held.
    if any((p.get("seat_code") or p.get("ssr_codes")) for p in passengers):
        ssr_raw = c.ssr(trace_id, result_index)
        pax = mapper.attach_ssr(pax, passengers, ssr_raw, is_lcc=bool(quote.is_lcc))

    # 2. LCC books AND issues in one Ticket call; Non-LCC holds a PNR then issues.
    try:
        if quote.is_lcc:
            itin = issue_ticket(
                lambda accept: c.ticket_lcc(trace_id=trace_id, result_index=result_index,
                                            passengers=pax, price_change_accepted=accept),
                shown_amount=shown_amount, label=offer_handle,
            )
        else:
            booked = c.book(trace_id=trace_id, result_index=result_index, passengers=pax)
            if booked.booking_id is None:
                # Book did not return a handle — nothing to ticket; surface the state.
                return _reservation_from(booked)
            itin = issue_ticket(
                lambda accept: c.ticket_non_lcc(
                    trace_id=trace_id, pnr=booked.pnr or "", booking_id=booked.booking_id,
                    passport=passport, price_change_accepted=accept,
                ),
                shown_amount=shown_amount, label=offer_handle,
            )
    except TBOTimeout:
        # The write's outcome is UNKNOWN. Do NOT retry it. Ask the authority.
        logger.warning("TBO write timed out for %s — resolving via GetBookingDetails(TraceId).",
                       offer_handle)
        resolved = c.get_booking_details(trace_id=trace_id)
        if resolved.booking_id is None:
            raise  # genuinely unknown: let the caller hold the booking
        itin = resolved
    except TBOAPIError as exc:
        # TBO refused because THIS booking already exists (an earlier attempt -
        # e.g. a sweep that crashed after Ticket - already issued it). Never
        # re-send; find the existing booking and report its real state.
        if not _is_duplicate_booking(exc):
            raise
        logger.warning("TBO says the booking for %s already exists; looking it up.", offer_handle)
        resolved = _find_existing_booking(c, trace_id, exc, passengers)
        if resolved is None:
            raise  # could not identify it: hold for an operator
        itin = resolved

    # 3. GetBookingDetails is the authority on the final state.
    if itin.booking_id is not None:
        try:
            itin = c.get_booking_details(booking_id=int(itin.booking_id))
        except TBOTimeout:
            logger.info("GetBookingDetails timed out post-ticket for %s; using the ticket response.",
                        offer_handle)
    return _reservation_from(itin)


def _is_duplicate_booking(exc: TBOAPIError) -> bool:
    """TBO's "Booking already exists for the same criteria (PNR: ...)" refusal."""
    return exc.code == _ERR_DUPLICATE_BOOKING and "already exists" in str(exc.detail or "").lower()


def _find_existing_booking(c, trace_id: str, exc: TBOAPIError, passengers) -> TBOItinerary | None:
    """Look up the booking TBO says already exists, using GetBookingDetails'
    documented lookups: by TraceId first (the same search session), then by
    the PNR quoted in TBO's message plus the lead passenger's name. Returns
    ``None`` when neither finds a booking id."""
    import re

    try:
        found = c.get_booking_details(trace_id=trace_id)
        if found.booking_id is not None:
            return found
    except TBOError:
        pass
    m = re.search(r"PNR:\s*([A-Z0-9]{5,8})", str(exc.detail or ""))
    lead = next((p for p in passengers if p.get("is_lead")), passengers[0] if passengers else {})
    if m and lead.get("first_name") and lead.get("last_name"):
        try:
            found = c.get_booking_details(pnr=m.group(1), first_name=lead["first_name"],
                                          last_name=lead["last_name"])
            if found.booking_id is not None:
                return found
        except TBOError:
            pass
    return None


def reconcile_booking(order_id: str, *, client: TBOFlightClient | None = None) -> TBOReservation:
    """Read the current TBO state of an already-booked order (GetBookingDetails).

    Used by the idempotent reserve path and by reconciliation sweeps — it books
    nothing and issues nothing.
    """
    itin = _client(client).get_booking_details(booking_id=int(order_id))
    return _reservation_from(itin)


# --------------------------------------------------------------------------- #
# Item 5 — cancellation & reconciliation
# --------------------------------------------------------------------------- #
def cancellation_charges(order_id: str, *, client: TBOFlightClient | None = None) -> dict:
    """GetCancellationCharges — a quote only; cancels nothing."""
    return _client(client).get_cancellation_charges(int(order_id))


def request_cancellation(
    order_id: str,
    *,
    ticket_ids: Sequence[int] | None = None,
    request_type: int = 1,
    cancellation_type: int = 3,
    sectors: Sequence[Mapping[str, str]] | None = None,
    remarks: str = "Customer cancellation",
    client: TBOFlightClient | None = None,
) -> TBOCancellation:
    """SendChangeRequest — raise a cancellation (item 5).

    Cannot be withdrawn once raised; the caller must persist the returned
    ``change_request_id`` so the refund can be reconciled against it.

    BUG B7: TBO requires ``TicketId`` on the request — ALL of a booking's
    ticket ids for a full cancellation (``RequestType=1``), the affected
    ``Sectors`` for a partial one (``RequestType=2``). A request with no
    ``TicketId`` is rejected by TBO, so the ids must be stored at ticketing and
    passed here. ``request_type``/``cancellation_type`` default to a full
    customer-initiated cancellation (1 / 3 = "others"), matching the docs.

    FAIL LOUD, NOT SILENT: a full cancellation with no ticket ids raises rather
    than sending an invalid body TBO will reject — the caller (which stores the
    ids) must supply them.
    """
    ids = [int(t) for t in (ticket_ids or []) if t is not None]
    if request_type == 1 and not ids:
        raise ValueError(
            "A full cancellation (RequestType=1) requires every TicketId of the "
            "booking; none were supplied. Store the ticket ids at ticketing "
            "(GetBookingDetails Passenger[].Ticket.TicketId) and pass them here."
        )
    raw = _client(client).send_change_request(
        int(order_id),
        remarks=remarks,
        request_type=request_type,
        cancellation_type=cancellation_type,
        ticket_ids=ids or None,
        sectors=sectors,
    )
    crid = raw.get("ChangeRequestId") if isinstance(raw, Mapping) else None
    return TBOCancellation(
        change_request_id=int(crid) if crid is not None else None,
        status_code=None, status_label="requested", refund_amount=None, currency=None,
    )


def reconcile_cancellation(
    change_request_id: int, *, client: TBOFlightClient | None = None,
) -> TBOCancellation:
    """GetChangeRequestStatus — settle a refund once the status is Completed (4).

    The refund amount is only read from TBO's ``RefundedAmount``; we never
    compute a refund ourselves from a cancellation we cannot confirm.
    """
    raw = _client(client).get_change_request_status(int(change_request_id))
    status = raw.get("ChangeRequestStatus") if isinstance(raw, Mapping) else None
    refunded = raw.get("RefundedAmount") if isinstance(raw, Mapping) else None
    status_code = int(status) if status is not None else None
    return TBOCancellation(
        change_request_id=change_request_id,
        status_code=status_code,
        status_label=CHANGE_REQUEST_STATUS.get(status_code) if status_code is not None else None,
        refund_amount=_num(refunded),
        currency=(raw.get("Currency") if isinstance(raw, Mapping) else None),
    )
