"""TBO hotel booking-path orchestration — the hotel analogue of
:mod:`app.services.tbo_flight_booking_service`.

The single PURE place that drives the TBO hotel lifecycle over the adapter and
maps its answers onto our terms. It calls :class:`TBOHotelClient`; it never
touches the database or the payment path, so it stays fully mock-testable and
the DB-aware bridge (a later phase) can layer on top exactly as
``tbo_reservation_service`` does for flights.

LIFECYCLE
  PreBook → validate (flags + PAN + passport) → Book (hold | voucher) →
  GetBookingDetail (authority) ; GenerateVoucher (hold → voucher) ;
  SendChangeRequest → GetChangeRequestStatus (cancellation + refund).

THE SAFETY RULES (carried verbatim from the flight service, mandated by TBO)
  * FAIL CLOSED. Nothing is booked unless TBO is configured — constructing
    :class:`TBOHotelClient` raises :class:`TBONotConfigured` when credentials or
    hosts are absent, which is the fail-closed boundary of every entry point.
  * NEVER RETRY A WRITE. Book / GenerateVoucher / SendChangeRequest are
    single-shot (``_classic_write``). A timeout leaves the outcome UNKNOWN and is
    resolved by GetBookingDetail — NEVER by retrying the write (a blind retry can
    create a second booking or voucher a second time).
  * ALWAYS RECONCILE. GetBookingDetail is the authority after a SUCCESSFUL Book
    and the resolver after a TIMED-OUT one.
  * IDEMPOTENT / NO DUPLICATES. :func:`reserve` with an ``existing_booking_id``
    reconciles instead of re-booking, so re-running it never creates a second
    booking.
  * NEVER OVER-CHARGE. A PreBook re-price (NetAmount moved from what the customer
    saw) or a Book returning Status 3 (VerifyPrice) / ``IsPriceChanged`` raises
    :class:`TBOHotelPriceChanged`; we never confirm at an unseen price. The
    NetAmount sent to Book is ALWAYS the snapshot PreBook returned.
  * NEVER FABRICATE. A BookingId / ConfirmationNo / status / refund is only ever
    what TBO returned.

BLOCKED — AWAITING TBO (do not guess)
  The Corporate-PAN ``IsCorporate`` flag is COMPUTED here for validation
  (:func:`app.integrations.tbo_hotel.pan.classify_pan`) but is NOT written into
  the Book request: the exact TBO hotel Book field name/location for it is
  unconfirmed (the flight spec has none; there is no hotel spec). The single
  wiring point is marked in :func:`reserve`. See
  ``docs/TBO_CERTIFICATION_READINESS.md`` question 1.

NOT TBO-VERIFIED. TBO sandbox access (hosts + IP whitelist + credentials) is
unavailable, so this is proven against the documented contracts and mocked
payloads only — exactly like the adapter's own unit tests.
"""
from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping, Sequence

from app.integrations.tbo_hotel import mapper, pan, schemas
from app.integrations.tbo_hotel.client import TBOHotelClient
from app.integrations.tbo_hotel.exceptions import (
    TBOAPIError,
    TBOHotelDeadlinePassed,
    TBOHotelPriceChanged,
    TBOHotelValidationError,
    TBOTimeout,
)

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Result shapes, in our own vocabulary (everything read straight from TBO)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class TBOHotelReservation:
    """The outcome of a reserve/reconcile/voucher, in our terms."""

    #: TBO BookingId, as text — this is our ``supplier_booking_id``.
    booking_id: str | None
    confirmation_no: str | None
    status: int | None
    status_label: str | None
    voucher_status: bool | None
    net_amount: float | None
    invoice_number: str | None
    last_cancellation_date: str | None
    is_voucher_booking: bool | None
    #: True only when TBO reports a BookingId AND a Confirmed (1) status.
    confirmed: bool


@dataclass(frozen=True)
class TBOHotelCancellation:
    change_request_id: int | None
    status_code: int | None
    status_label: str | None
    cancellation_charge: float | None
    refund_amount: float | None
    #: True only once TBO reports ChangeRequestStatus == Processed (3). A
    #: cancellation is asynchronous; a refund is never reported before this.
    settled: bool


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _client(client: TBOHotelClient | None) -> TBOHotelClient:
    # Construction raises TBONotConfigured when credentials/hosts are absent —
    # the fail-closed boundary for every entry point here.
    return client or TBOHotelClient()


def _amounts_differ(shown: Any, now: Any) -> bool:
    try:
        return Decimal(str(shown)).normalize() != Decimal(str(now)).normalize()
    except (InvalidOperation, ValueError):
        return str(shown) != str(now)


def _is_confirmed(b: schemas.TBOHotelBooking) -> bool:
    return b.booking_id is not None and b.status == schemas.STATUS_CONFIRMED


def _reservation_from(
    b: schemas.TBOHotelBooking, *, is_voucher_booking: bool | None = None
) -> TBOHotelReservation:
    return TBOHotelReservation(
        booking_id=str(b.booking_id) if b.booking_id is not None else None,
        confirmation_no=b.confirmation_no,
        status=b.status,
        status_label=b.status_label,
        voucher_status=b.voucher_status,
        net_amount=b.net_amount,
        invoice_number=b.invoice_number,
        last_cancellation_date=b.last_cancellation_date,
        is_voucher_booking=is_voucher_booking,
        confirmed=_is_confirmed(b),
    )


def _parse_deadline(value: Any) -> dt.datetime | None:
    """Parse a TBO ``LastCancellationDate`` into an aware datetime, or ``None``.

    TBO's exact datetime format for this field is not pinned by any spec in the
    repo, so parsing is defensive: a value we cannot read returns ``None`` and
    the deadline is NOT enforced on an unreadable value (logged), rather than
    guessing a format. ISO-8601 (with or without a trailing ``Z``) is handled.
    """
    if not value:
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        logger.info("TBO LastCancellationDate %r is not ISO-parseable; deadline not enforced.", value)
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)


# --------------------------------------------------------------------------- #
# PreBook + pre-Book validation
# --------------------------------------------------------------------------- #
def prebook(
    booking_code: str, *, shown_net_amount: Any = None, client: TBOHotelClient | None = None
) -> schemas.TBOHotelPreBook:
    """Re-price the chosen room (the authoritative NetAmount) and guard price.

    When ``shown_net_amount`` is given and PreBook's NetAmount moved away from
    it, raises :class:`TBOHotelPriceChanged` — we never carry an unseen price
    into Book.
    """
    pb = _client(client).prebook(booking_code)
    if (
        shown_net_amount is not None
        and pb.net_amount is not None
        and _amounts_differ(shown_net_amount, pb.net_amount)
    ):
        raise TBOHotelPriceChanged(
            booking_code, str(shown_net_amount), str(pb.net_amount), pb.currency or ""
        )
    return pb


def _enforce_name_length(flags: Mapping[str, Any], guests: Sequence[Mapping[str, Any]]) -> None:
    """Enforce PreBook PaxNameMinLength/PaxNameMaxLength when TBO states them.

    Only acts on flags TBO actually returned as positive integers; absent flags
    impose nothing (no invented default).
    """
    lo = flags.get("PaxNameMinLength")
    hi = flags.get("PaxNameMaxLength")
    lo = int(lo) if isinstance(lo, (int, float)) and lo else None
    hi = int(hi) if isinstance(hi, (int, float)) and hi else None
    if lo is None and hi is None:
        return
    for g in guests:
        for part in (g.get("first_name") or g.get("FirstName"), g.get("last_name") or g.get("LastName")):
            name = str(part or "").strip()
            if not name:
                continue
            if lo is not None and len(name) < lo:
                raise TBOHotelValidationError(f"PreBook requires each name be at least {lo} characters")
            if hi is not None and len(name) > hi:
                raise TBOHotelValidationError(f"PreBook requires each name be at most {hi} characters")


def validate_booking(
    prebook_result: schemas.TBOHotelPreBook, rooms_guests: Sequence[Sequence[Mapping[str, Any]]]
) -> list[bool]:
    """Enforce the PreBook requirement flags BEFORE any write (items 2, 4, 5).

    Enforces, from the flags PreBook returned:
      * ``PanMandatory`` / ``PanCountRequired`` and PAN validity/classification
        (via :mod:`app.integrations.tbo_hotel.pan`);
      * ``PassportMandatory`` — every guest must carry a passport number;
      * ``PaxNameMinLength`` / ``PaxNameMaxLength``.

    Returns the per-guest ``is_corporate`` classification (input order, across
    all rooms). **This list is NOT written into the Book request** — see the
    blocked note in :func:`reserve`. Raises :class:`TBOHotelValidationError` (no
    network call made) on any unmet requirement, so an invalid PAN or a missing
    mandatory field never reaches TBO.
    """
    flags = prebook_result.requirement_flags or {}
    all_guests = [g for room in rooms_guests for g in room]
    pans = [g.get("pan") or g.get("PAN") for g in all_guests]

    try:
        corporate_flags = pan.enforce_prebook_pan_requirements(flags, pans)
    except pan.PANValidationError as exc:
        # Surface as the hotel booking family so the caller has one error type.
        raise TBOHotelValidationError(str(exc)) from exc

    if flags.get("PassportMandatory"):
        for g in all_guests:
            if not (g.get("passport_no") or g.get("PassportNo")):
                raise TBOHotelValidationError(
                    "PreBook flags PassportMandatory, but a guest has no passport number"
                )

    _enforce_name_length(flags, all_guests)
    return corporate_flags


# --------------------------------------------------------------------------- #
# Reserve (PreBook → validate → Book → GetBookingDetail), idempotent + no-retry
# --------------------------------------------------------------------------- #
def reserve(
    *,
    booking_code: str,
    guest_nationality: str,
    rooms_guests: Sequence[Sequence[Mapping[str, Any]]],
    is_voucher_booking: bool,
    shown_net_amount: Any = None,
    existing_booking_id: str | int | None = None,
    reconcile_hint: Mapping[str, Any] | None = None,
    client: TBOHotelClient | None = None,
) -> TBOHotelReservation:
    """Reserve a TBO hotel room idempotently (items 1–9).

    Order: PreBook (re-price guard + NetAmount snapshot) → validate guests
    against the PreBook flags → Book (``IsVoucherBooking`` decides hold vs
    voucher) → GetBookingDetail (the authority).

    NO DUPLICATES
      * ``existing_booking_id`` set ⇒ this NEVER books again; it reconciles that
        BookingId via GetBookingDetail and returns its current state.
      * A Book TIMEOUT does not retry the write. If ``reconcile_hint`` (a
        ``get_booking_detail`` kwarg set — e.g. ``{"confirmation_no": ..,
        "first_name": .., "last_name": ..}`` or ``{"trace_id": ..}``) is given,
        the unknown outcome is resolved with GetBookingDetail; otherwise the
        TBOTimeout propagates and the caller leaves the booking held.
    """
    c = _client(client)

    # Already reserved → reconcile, never re-book.
    if existing_booking_id:
        return reconcile_booking(existing_booking_id, client=c)

    # 1. PreBook: authoritative NetAmount + price guard.
    pb = prebook(booking_code, shown_net_amount=shown_net_amount, client=c)
    if pb.net_amount is None:
        # Without PreBook's NetAmount there is no authoritative price to send.
        raise TBOAPIError("PreBook returned no NetAmount; refusing to Book without an authoritative price")

    # 2 + 4 + 5. Validate guests against the PreBook flags (PAN/passport/names).
    corporate_flags = validate_booking(pb, rooms_guests)

    # ---------------------------------------------------------------- BLOCKED #
    # `corporate_flags` carries the per-guest IsCorporate classification from the
    # completed PAN classifier. It is DELIBERATELY NOT placed into the Book body:
    # the exact TBO hotel Book field name/location for IsCorporate is unconfirmed
    # (see docs/TBO_CERTIFICATION_READINESS.md Q1). Wire it HERE — and only here —
    # once TBO confirms it; until then the Book body is the verified schema only.
    _ = corporate_flags
    # ------------------------------------------------------------------------ #

    # 3 + 6. Book with the SNAPSHOT NetAmount and the verified Book schema.
    rooms = mapper.rooms_to_book(rooms_guests)
    try:
        booked = c.book(
            booking_code=pb.booking_code or booking_code,
            net_amount=pb.net_amount,
            guest_nationality=guest_nationality,
            is_voucher_booking=is_voucher_booking,
            rooms=rooms,
        )
    except TBOTimeout:
        # 7 + 8. The write's outcome is UNKNOWN. Do NOT retry. Reconcile if we can.
        logger.warning("TBO hotel Book timed out for %s — reconciling via GetBookingDetail.", booking_code)
        if reconcile_hint:
            resolved = c.get_booking_detail(**dict(reconcile_hint))
            if resolved.booking_id is not None:
                return _reservation_from(resolved, is_voucher_booking=is_voucher_booking)
        raise  # genuinely unknown: let the caller hold the booking

    # Never confirm at an unseen price (Book re-price / VerifyPrice).
    if booked.status == schemas.STATUS_VERIFY_PRICE or booked.is_price_changed is True:
        raise TBOHotelPriceChanged(
            booking_code, str(pb.net_amount), str(booked.net_amount), pb.currency or ""
        )

    if booked.booking_id is None:
        # Book returned no handle — surface the state; nothing to reconcile.
        return _reservation_from(booked, is_voucher_booking=is_voucher_booking)

    # 8. GetBookingDetail is the authority on the final state after a success.
    try:
        detail = c.get_booking_detail(booking_id=int(booked.booking_id))
    except TBOTimeout:
        logger.info("GetBookingDetail timed out post-Book for %s; using the Book response.", booking_code)
        detail = booked
    return _reservation_from(detail, is_voucher_booking=is_voucher_booking)


def reconcile_booking(
    booking_id: str | int, *, client: TBOHotelClient | None = None
) -> TBOHotelReservation:
    """Read the current TBO state of an already-made booking (GetBookingDetail).

    Books nothing and vouchers nothing — used by the idempotent reserve path and
    by reconciliation sweeps.
    """
    detail = _client(client).get_booking_detail(booking_id=int(booking_id))
    return _reservation_from(detail)


# --------------------------------------------------------------------------- #
# Hold → Voucher, with the LastCancellationDate guard
# --------------------------------------------------------------------------- #
def enforce_voucher_before_deadline(last_cancellation_date: Any, *, now: dt.datetime | None = None) -> None:
    """Refuse to voucher a hold whose LastCancellationDate has passed (item 12).

    A ``None``/blank or unparseable deadline imposes nothing (logged). Raises
    :class:`TBOHotelDeadlinePassed` when the deadline is in the past.
    """
    deadline = _parse_deadline(last_cancellation_date)
    if deadline is None:
        return
    current = now or dt.datetime.now(dt.timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=dt.timezone.utc)
    if current > deadline:
        raise TBOHotelDeadlinePassed(
            f"The hold's LastCancellationDate ({last_cancellation_date}) has passed; it cannot be vouchered"
        )


def generate_voucher(
    booking_id: str | int,
    *,
    last_cancellation_date: Any = None,
    now: dt.datetime | None = None,
    client: TBOHotelClient | None = None,
) -> TBOHotelReservation:
    """Voucher a held booking before its deadline (items 10, 12).

    Enforces :func:`enforce_voucher_before_deadline` first, then GenerateVoucher
    (a WRITE — never retried) and GetBookingDetail as the authority. A voucher
    timeout is reconciled via GetBookingDetail, never retried.
    """
    c = _client(client)
    enforce_voucher_before_deadline(last_cancellation_date, now=now)
    try:
        vouchered = c.generate_voucher(int(booking_id))
    except TBOTimeout:
        # Voucher outcome UNKNOWN — reconcile, never retry the write.
        logger.warning("TBO GenerateVoucher timed out for %s — reconciling via GetBookingDetail.", booking_id)
        resolved = c.get_booking_detail(booking_id=int(booking_id))
        return _reservation_from(resolved, is_voucher_booking=True)
    # GetBookingDetail is the authority; fall back to the voucher response if the
    # authority read itself times out (the voucher write already succeeded).
    try:
        detail = c.get_booking_detail(booking_id=int(booking_id))
    except TBOTimeout:
        detail = vouchered
    return _reservation_from(detail, is_voucher_booking=True)


# --------------------------------------------------------------------------- #
# Cancellation (async) + status reconciliation
# --------------------------------------------------------------------------- #
def request_cancellation(
    booking_id: str | int, *, remarks: str = "Customer cancellation", client: TBOHotelClient | None = None
) -> TBOHotelCancellation:
    """SendChangeRequest — open an (async) cancellation (item 11). WRITE, not retried.

    Cannot be withdrawn once raised; the caller must persist the returned
    ``change_request_id`` so the refund can be reconciled against it. A refund is
    NEVER reported here — cancellation is asynchronous (see
    :func:`reconcile_cancellation`).
    """
    b = _client(client).send_change_request(int(booking_id), remarks=remarks)
    return TBOHotelCancellation(
        change_request_id=b.change_request_id,
        status_code=b.change_request_status,
        status_label=schemas.CHANGE_STATUS.get(b.change_request_status)
        if isinstance(b.change_request_status, int)
        else "requested",
        cancellation_charge=b.cancellation_charge,
        refund_amount=None,  # never an instant refund
        settled=False,
    )


def reconcile_cancellation(
    change_request_id: int, *, client: TBOHotelClient | None = None
) -> TBOHotelCancellation:
    """GetChangeRequestStatus — poll until Processed (3) for the final charge/refund.

    The refund amount is only read from TBO's ``RefundAmount`` and only reported
    as settled once ``ChangeRequestStatus`` is Processed (3); we never compute a
    refund from a cancellation we cannot confirm.
    """
    b = _client(client).get_change_request_status(int(change_request_id))
    settled = b.change_request_status == schemas.CHANGE_PROCESSED
    return TBOHotelCancellation(
        change_request_id=change_request_id,
        status_code=b.change_request_status,
        status_label=schemas.CHANGE_STATUS.get(b.change_request_status)
        if isinstance(b.change_request_status, int)
        else None,
        cancellation_charge=b.cancellation_charge,
        refund_amount=b.refund_amount if settled else None,
        settled=settled,
    )
