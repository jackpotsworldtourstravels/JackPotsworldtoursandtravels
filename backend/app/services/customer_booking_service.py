"""Creating, listing and cancelling a customer's flight bookings.

THE BOOKING REFERENCE IS REAL. THE PNR IS NOT INVENTED.

``booking_ref`` (``JPB000123``) is this platform's own identifier, drawn from a
Postgres sequence and unique by index — a genuine backend response the customer
can quote to support, and the id My Bookings addresses a booking by.

``pnr`` stays NULL. A PNR is issued by an airline through a GDS, and there is
no airline integration behind this portal. Generating a six-character string
and calling it a PNR would be worse than leaving it empty: a traveller would
quote it at a check-in desk and be told it does not exist. So the column is
nullable, the API returns ``null``, and the confirmation screen says the PNR is
pending rather than showing a fiction. When ticketing is integrated, it writes
the real one here and nothing else changes.

FOR THE SAME REASON THE STATUS IS ``pending``, NOT ``confirmed``. Nothing has
been ticketed and no money has moved. :func:`record_payment` is where a real
gateway result would promote it.
"""
from __future__ import annotations

import datetime as dt
import logging
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models_customer import (
    Customer,
    CustomerBooking,
    CustomerBookingAddon,
    CustomerBookingPassenger,
    CustomerBookingPayment,
    CustomerBookingSegment,
    CustomerBookingStatus,
    CustomerPaymentStatus,
)
from app.person_names import compose_given_name
from app.services import customer_pricing_service as pricing
from app.services import customer_traveller_service as travellers
from app.services import payments as payment_providers
from app.services import customer_payment_window as payment_window
from app.services import supplier_guard

logger = logging.getLogger(__name__)

REF_SEQ = "seq_customer_booking_ref"


def _persist_supplier_offer(
    db: Session, booking: CustomerBooking, flight: dict, quote=None,
) -> None:
    """Record the TBO supplier handle (and its own price) on a fresh booking.

    THE RECORD FIX from the audit: ``create_booking`` never stored ``supplier``,
    ``supplier_offer_id`` or ``supplier_total_amount``, so the checkout guard
    refused a TBO flight (``supplier_offer_missing``) and nothing could ticket
    it. This fills those in for a booking made while ``FLIGHT_SUPPLIER=tbo``.

    It does NOT change ``total_amount`` - the price the customer is charged
    stays the existing (demo-formula) figure. Pricing TBO bookings from the
    FareQuote (bug B5) and the OfferedFare-vs-PublishedFare selling basis (B8)
    are a deliberate business/TBO decision and are HELD, so this only stores
    the supplier's own number for the revalidation guard, never to bill.

    ``quote`` is the FareQuote :func:`_supplier_quote` already read for this
    booking (so the requirement check and this record use ONE re-price). With
    none given it re-reads, and if that fails the price is left NULL and the
    checkout guard refuses rather than selling blind - fail closed.
    """
    from app.integrations.tbo.exceptions import TBOError
    from app.services import flight_supplier_service as fss

    if fss.active_provider() != fss.TBO:
        return  # demo / mock bookings carry no supplier handle

    booking.supplier = "tbo"
    booking.supplier_offer_id = flight.get("flight_key")
    if quote is None and fss.tbo_available():
        try:
            quote = fss.revalidate_offer(flight.get("flight_key"))
        except (TBOError, ValueError):
            logger.warning(
                "Could not revalidate TBO offer at booking for %s; supplier price "
                "left unset (checkout will fail closed).", booking.booking_ref,
            )
    fare = getattr(quote, "fare", None) if quote is not None else None
    offered = getattr(fare, "offered_fare", None) if fare is not None else None
    if offered is not None:
        booking.supplier_total_amount = offered
        booking.supplier_currency = getattr(fare, "currency", None)
    db.flush()


def _supplier_quote(flight: dict):
    """The live FareQuote for a supplier (TBO/mock) offer, or ``None`` for a
    demo flight. Read BEFORE the booking is written, because its requirement
    flags decide whether the booking may be written at all. A failed read
    refuses the booking: the flags cannot be checked, so it is not taken."""
    from app.integrations.tbo.exceptions import TBOError
    from app.services import flight_supplier_service as fss

    key = flight.get("flight_key")
    if not fss.is_supplier_offer(key):
        return None
    try:
        return fss.revalidate_offer(key)
    except (TBOError, ValueError) as exc:
        logger.warning("Supplier FareQuote failed before booking: %s", type(exc).__name__)
        raise BookingError(
            "We could not confirm this fare with the airline just now. Please try again."
        ) from exc


def _enforce_supplier_requirements(passengers: list[dict], payload: dict, quote) -> None:
    """Refuse a supplier booking that lacks what the live FareQuote says the
    airline needs. Every rule here is one of TBO's own flags, read from the
    re-price of THIS offer; nothing is required that the fare did not ask for,
    except the address block, which TBO's Book contract makes mandatory.

      * PAN - ``IsPanRequiredAtBook`` or ``IsPanRequiredAtTicket``: every
        passenger except infants (whether infants also need one is an open TBO
        question; they are not refused for lacking it).
      * Passport number + expiry - ``IsPassportRequiredAtBook``/``AtTicket``:
        every passenger.
      * Passport issue date - ``IsPassportFullDetailRequiredAtBook``.
      * GST invoice details - ``IsGSTMandatory``.
      * Address (line 1, city, country code) - on the lead passenger; the TBO
        request gives other passengers the lead's (see mapper).
    """
    def kind(p):
        return str(p.get("traveller_type") or "adult").lower()

    def who(i, p):
        name = " ".join(x for x in (p.get("first_name"), p.get("last_name")) if x).strip()
        return name or f"Traveller {i + 1}"

    pan = bool(getattr(quote, "is_pan_required_at_book", None)
               or getattr(quote, "is_pan_required_at_ticket", None))
    passport = bool(getattr(quote, "is_passport_required_at_book", None)
                    or getattr(quote, "is_passport_required_at_ticket", None))
    full = bool(getattr(quote, "is_passport_full_detail_required_at_book", None))

    for i, p in enumerate(passengers):
        if pan and kind(p) != "infant" and not (p.get("pan") or "").strip():
            raise BookingError(f"{who(i, p)}: the airline requires a PAN for this fare.")
        if passport and not (p.get("passport_number") and p.get("passport_expiry")):
            raise BookingError(
                f"{who(i, p)}: the airline requires passport number and expiry for this fare.")
        if full and not p.get("passport_issue_date"):
            raise BookingError(
                f"{who(i, p)}: the airline requires the passport issue date for this fare.")

    if getattr(quote, "is_gst_mandatory", None) and not payload.get("gst"):
        raise BookingError("The airline requires GST invoice details for this fare.")

    lead = next((p for p in passengers if p.get("is_contact")), passengers[0] if passengers else {})
    missing = [label for key, label in (("address_line1", "address"), ("city", "city"),
                                        ("country_code", "country code"))
               if not (lead.get(key) or "").strip()]
    if missing:
        raise BookingError(
            "The airline needs the lead passenger's " + ", ".join(missing) + " to issue the ticket.")


#: Methods the portal will offer. There is no gateway wired up yet, so this is
#: the list of what a future integration must support, not a list of things
#: that can currently take money — see :func:`record_payment`.
PAYMENT_METHODS = [
    {"id": "upi", "name": "UPI", "note": "GPay, PhonePe, Paytm, BHIM"},
    {"id": "card", "name": "Credit card", "note": "Visa, Mastercard, Amex, RuPay"},
    {"id": "debit", "name": "Debit card", "note": "All major Indian banks"},
    {"id": "netbank", "name": "Net banking", "note": "50+ banks supported"},
    {"id": "wallet", "name": "Wallet", "note": "Paytm, Amazon Pay, Mobikwik"},
]
_METHOD_IDS = {m["id"] for m in PAYMENT_METHODS}


class BookingError(ValueError):
    """The booking cannot be created or changed as asked."""


def next_booking_ref(db: Session) -> str:
    n = db.execute(text(f"SELECT nextval('{REF_SEQ}')")).scalar_one()
    return f"JPB{n:06d}"


def _validate_passengers(passengers: list[dict], *, is_international: bool,
                         travel_date: dt.date | None) -> None:
    """The rules that must hold whatever the browser let through.

    Passport is required only where it is genuinely required — international
    travel — and the six-month rule is measured from the travel date, not from
    today, which is the rule airlines and border control actually apply.
    """
    if not passengers:
        raise BookingError("A booking needs at least one traveller.")

    adults = sum(1 for p in passengers if p.get("traveller_type", "adult") == "adult")
    infants = sum(1 for p in passengers if p.get("traveller_type") == "infant")
    if adults == 0:
        raise BookingError("At least one adult must travel.")
    # One lap, one infant. This is an airline rule, not an invented one.
    if infants > adults:
        raise BookingError("Each infant must travel with an adult.")

    contacts = [p for p in passengers if p.get("is_contact")]
    if len(contacts) != 1:
        raise BookingError("Exactly one traveller must carry the booking contact details.")

    for i, p in enumerate(passengers, start=1):
        if not (p.get("first_name") or "").strip():
            raise BookingError(f"Traveller {i}: first name is required.")
        if not (p.get("last_name") or "").strip():
            raise BookingError(f"Traveller {i}: last name is required.")

        if not is_international:
            continue

        if not (p.get("passport_number") or "").strip():
            raise BookingError(
                f"Traveller {i}: passport number is required for international travel."
            )
        expiry = p.get("passport_expiry")
        if not expiry:
            raise BookingError(
                f"Traveller {i}: passport expiry is required for international travel."
            )
        months = travellers.passport_months_remaining(expiry, travel_date)
        if months is not None and months < 6:
            raise BookingError(
                f"Traveller {i}: passport must be valid for at least 6 months "
                "from the travel date."
            )


def find_by_idempotency_key(
    db: Session, customer: Customer, key: str
) -> CustomerBooking | None:
    """The booking this customer already made under this key, if any.

    Scoped to the customer as well as the key: the unique index is on the pair,
    and looking up by key alone would let one account's key surface another
    account's booking.
    """
    return db.execute(
        select(CustomerBooking)
        .options(
            selectinload(CustomerBooking.passengers),
            selectinload(CustomerBooking.addons),
            selectinload(CustomerBooking.payments),
        )
        .where(
            CustomerBooking.customer_id == customer.customer_id,
            CustomerBooking.idempotency_key == key,
        )
    ).scalar_one_or_none()


def _json_safe(rows: list | None) -> list:
    """A JSONB-storable copy of priced rows — ``Decimal`` amounts become strings,
    everything else is passed through. Keeps per-leg seat/add-on detail on a
    segment without handing psycopg2 a ``Decimal`` it cannot serialise."""
    out = []
    for r in rows or []:
        out.append({k: (str(v) if isinstance(v, Decimal) else v) for k, v in r.items()})
    return out


def _segment_row(
    booking_id: int, index: int, flight: dict, priced: dict, *, status: str
) -> CustomerBookingSegment:
    """One ``customer_booking_segments`` row from a flight + its own quote.

    The per-leg fare fields are copied straight from the segment's quote, so the
    envelope's ``total_amount`` — the sum of these — is a figure the server
    computed segment by segment, never one the client supplied."""
    return CustomerBookingSegment(
        customer_booking_id=booking_id,
        segment_index=index,
        airline=flight.get("airline"),
        flight_number=flight.get("flight_number"),
        origin_code=flight.get("origin_code"),
        origin_city=flight.get("origin_city"),
        destination_code=flight.get("destination_code"),
        destination_city=flight.get("destination_city"),
        travel_date=flight.get("travel_date"),
        departure_time=flight.get("departure_time"),
        arrival_time=flight.get("arrival_time"),
        duration_label=flight.get("duration_label"),
        stops=flight.get("stops") or 0,
        cabin_class=flight.get("cabin_class"),
        is_international=bool(flight.get("is_international")),
        base_fare=priced["base_fare"],
        taxes=priced["taxes"],
        seat_charges=priced["seat_charges"],
        baggage_total=priced["baggage_total"],
        meal_total=priced["meal_total"],
        service_total=priced["service_total"],
        discount=priced["discount"],
        total_amount=priced["total_amount"],
        status=status,
        seats_json=_json_safe(priced.get("priced_seats")),
        addons_json=_json_safe(priced.get("addon_rows")),
    )


def _gst_columns(payload: dict) -> dict:
    """The ``customer_bookings`` GST columns from the request payload's optional
    ``gst`` block. Empty dict (all NULL) when no GST was supplied — a personal
    booking. Keys match the model columns so this splats into ``CustomerBooking``.
    """
    gst = payload.get("gst")
    if not gst:
        return {}
    return {
        "gst_number": (gst.get("gst_number") or "").strip().upper() or None,
        "gst_company_name": (gst.get("company_name") or "").strip() or None,
        "gst_company_address": (gst.get("company_address") or "").strip() or None,
        "gst_company_email": (gst.get("company_email") or "").strip() or None,
        "gst_company_contact": (gst.get("company_contact") or "").strip() or None,
    }


def _special_fare_regular_per_pax_minor(base_fare, taxes, passenger_types, currency) -> int:
    """The server-priced regular fare share per paying passenger, in minor units.
    Product D's special fare is a discount on the FARE (base + taxes), never on
    seats/add-ons, split across paying passengers. Derived entirely from the
    server ``priced`` result — never from anything the client sent."""
    paying = max(1, len([t for t in (passenger_types or []) if t != "infant"]))
    fare = Decimal(str(base_fare or 0)) + Decimal(str(taxes or 0))
    # Convert to whole minor units FIRST, then split by integer division, so the
    # per-passenger figure is always a whole number of minor units (never a
    # fractional paisa, which to_minor rejects).
    fare_minor = payment_providers.to_minor(fare, (currency or "INR").upper())
    return fare_minor // paying


def _apply_special_fare(db, row, category: str, regular_per_pax_minor: int, travel_date) -> None:
    """Validate a per-passenger special fare through the Special Fares service and
    persist its snapshot onto ``row`` IN THIS TRANSACTION (the caller flushes /
    the router commits), so the booking and the snapshot commit or roll back
    together. FAIL-CLOSED: any ineligibility / unavailable category / stale or
    absent offer raises ``BookingError`` (rolling the whole booking back), so a
    booking can never persist an invalid special-fare selection and the booking
    API cannot be used to bypass validation. The service derives eligibility,
    availability and price; the client's category NAME is the only input trusted,
    and no supplier reference is fabricated (demo leaves it NULL)."""
    from app.services import special_fares_service as sf
    try:
        q = sf.quote(db, category, {"date_of_birth": row.date_of_birth},
                     regular_per_pax_minor, travel_date=travel_date)
        sf.confirm_snapshot(row, category=category, quote_result=q, mode=q["mode"])
    except sf.SpecialFareError as exc:
        raise BookingError(
            f"Special fare ({category}) could not be applied for passenger "
            f"{getattr(row, 'passenger_index', '?')}: {exc}") from exc


def revalidate_special_fares(db, booking) -> None:
    """Pre-payment gate: re-check every special-fare passenger on ``booking`` is
    STILL eligible and the category STILL available in the current mode, at the
    last safe point before a payment attempt is recorded. Fail-closed — a config
    change (category disabled, mode flipped) between booking and payment refuses
    the payment rather than charging for an invalid fare. Ordinary passengers
    (no category) are untouched, so ordinary bookings are unaffected."""
    from app.services import special_fares_service as sf
    rows = db.execute(
        select(CustomerBookingPassenger).where(
            CustomerBookingPassenger.customer_booking_id == booking.customer_booking_id,
            CustomerBookingPassenger.special_fare_category.isnot(None),
        )
    ).scalars().all()
    for row in rows:
        try:
            elig = sf.evaluate_eligibility(
                db, row.special_fare_category, {"date_of_birth": row.date_of_birth},
                travel_date=booking.travel_date)
        except sf.SpecialFareError as exc:
            raise BookingError(f"Special fare revalidation failed: {exc}") from exc
        if not elig["eligible"]:
            raise BookingError(
                f"Special fare ({row.special_fare_category}) for passenger "
                f"{row.passenger_index} is no longer valid: {elig['reason']}.")


def create_booking(db: Session, customer: Customer, payload: dict) -> CustomerBooking:
    """Price the request from scratch, then write it down.

    Nothing the client sends about money is read. The itinerary, the party, the
    seats, the add-ons and the coupon are inputs; every rupee is recomputed here
    through :mod:`customer_pricing_service`.

    SUBMITTING TWICE MAKES ONE BOOKING. When the payload carries an
    ``idempotency_key`` the booking already made under it is returned as-is.
    The lookup is a fast path, not the guarantee — two simultaneous requests
    can both find nothing — so the unique index from migration 0061 is what
    actually decides, and the loser of that race re-reads the winner's row.
    """
    flight = payload["flight"]
    passengers = payload.get("passengers") or []
    travel_date = flight.get("travel_date")
    is_international = bool(flight.get("is_international"))
    key = (payload.get("idempotency_key") or "").strip() or None

    if key:
        existing = find_by_idempotency_key(db, customer, key)
        if existing is not None:
            return existing

    _validate_passengers(
        passengers, is_international=is_international, travel_date=travel_date
    )

    # A live-supplier offer: re-price it once with the airline and refuse the
    # booking now if its own requirement flags are not met.
    supplier_quote = _supplier_quote(flight)
    if supplier_quote is not None:
        _enforce_supplier_requirements(passengers, payload, supplier_quote)

    passenger_types = [p.get("traveller_type", "adult") for p in passengers]

    try:
        priced = pricing.quote(
            db,
            flight_key=flight["flight_key"],
            flight_number=flight["flight_number"],
            duration_minutes=flight.get("duration_minutes"),
            cabin=flight.get("cabin_class"),
            passenger_types=passenger_types,
            seat_selections=payload.get("seats") or [],
            addon_selections=payload.get("addons") or [],
            coupon_code=payload.get("coupon_code"),
            is_international=is_international,
        )
    except pricing.PricingError as exc:
        raise BookingError(str(exc)) from exc

    # A coupon that failed to apply is an error at booking time even though it
    # is only a warning on a quote — the customer is about to be charged, and
    # charging more than the screen last showed is not acceptable.
    if priced["coupon_error"]:
        raise BookingError(priced["coupon_error"])

    booking = CustomerBooking(
        booking_ref=next_booking_ref(db),
        pnr=None,  # see module docstring
        customer_id=customer.customer_id,
        product_type="flight",
        status=CustomerBookingStatus.PENDING.value,
        airline=flight.get("airline"),
        flight_number=flight.get("flight_number"),
        origin_code=flight.get("origin_code"),
        origin_city=flight.get("origin_city"),
        destination_code=flight.get("destination_code"),
        destination_city=flight.get("destination_city"),
        travel_date=travel_date,
        departure_time=flight.get("departure_time"),
        arrival_time=flight.get("arrival_time"),
        duration_label=flight.get("duration_label"),
        stops=flight.get("stops") or 0,
        cabin_class=flight.get("cabin_class"),
        is_international=is_international,
        base_fare=priced["base_fare"],
        taxes=priced["taxes"],
        seat_charges=priced["seat_charges"],
        baggage_total=priced["baggage_total"],
        meal_total=priced["meal_total"],
        service_total=priced["service_total"],
        discount=priced["discount"],
        total_amount=priced["total_amount"],
        currency=priced["currency"],
        coupon_code=priced["coupon_code"],
        idempotency_key=key,
        **_gst_columns(payload),
    )
    db.add(booking)
    try:
        db.flush()
    except IntegrityError:
        # Lost the race: another request carrying this same key inserted first.
        # Roll this attempt back and hand back the booking that won, so both
        # callers see one booking rather than one of them seeing an error.
        db.rollback()
        if key:
            existing = find_by_idempotency_key(db, customer, key)
            if existing is not None:
                return existing
        raise

    # Count the coupon against its usage cap now the booking is persisting, in
    # this same transaction (the router commits). The idempotent-retry path above
    # returned early, so a code is counted once per booking — never once per
    # resubmit. A code claimed out between quote and here fails the booking.
    if priced["coupon_code"]:
        try:
            pricing.record_redemption(db, priced["coupon_code"])
        except pricing.PricingError as exc:
            raise BookingError(str(exc)) from exc

    seat_by_index = {s["passenger_index"]: s for s in priced["priced_seats"]}
    _sf_regular = None
    for i, p in enumerate(passengers):
        seat = seat_by_index.get(i)
        pax_row = CustomerBookingPassenger(
            customer_booking_id=booking.customer_booking_id,
            passenger_index=i,
            traveller_type=p.get("traveller_type", "adult"),
            title=p.get("title"),
            first_name=compose_given_name(p.get("first_name"), p.get("middle_name")),
            last_name=(p.get("last_name") or "").strip(),
            gender=p.get("gender"),
            date_of_birth=p.get("date_of_birth"),
            nationality=p.get("nationality"),
            passport_number=(p.get("passport_number") or None),
            passport_expiry=p.get("passport_expiry"),
            issuing_country=p.get("issuing_country"),
            frequent_flyer_airline=p.get("frequent_flyer_airline"),
            frequent_flyer_number=p.get("frequent_flyer_number"),
            seat_number=seat["seat_number"] if seat else None,
            seat_price=seat["price"] if seat else Decimal("0"),
            is_contact=bool(p.get("is_contact")),
            mobile=p.get("mobile"),
            email=p.get("email"),
            # TBO compliance/address fields (NULL for demo). Stored verbatim;
            # for a supplier offer, presence was checked above against the
            # offer's FareQuote flags (_enforce_supplier_requirements).
            pan=(p.get("pan") or None),
            passport_issue_date=p.get("passport_issue_date"),
            address_line1=(p.get("address_line1") or None),
            city=(p.get("city") or None),
            country_code=(p.get("country_code") or None),
        )
        db.add(pax_row)
        # Product D: a passenger's OPTIONAL special-fare category. Validated +
        # persisted in THIS transaction; fail-closed rolls the whole booking back.
        category = (p.get("special_fare_category") or "").strip() or None
        if category:
            db.flush()   # assign the passenger id before writing its snapshot
            if _sf_regular is None:
                _sf_regular = _special_fare_regular_per_pax_minor(
                    priced["base_fare"], priced["taxes"], passenger_types, priced["currency"])
            _apply_special_fare(db, pax_row, category, _sf_regular, travel_date)

    for row in priced["addon_rows"]:
        db.add(CustomerBookingAddon(
            customer_booking_id=booking.customer_booking_id,
            passenger_index=row["passenger_index"],
            addon_type=row["addon_type"],
            code=row["code"],
            name=row["name"],
            description=row.get("description"),
            unit_price=row["unit_price"],
            quantity=row["quantity"],
        ))

    # One segment (index 0) so a one-way booking reads through the same segment
    # path as a round-trip/multi-city one. journey_type defaults to 'one_way'.
    db.add(_segment_row(booking.customer_booking_id, 0, flight, priced, status=booking.status))

    if payload.get("save_travellers"):
        travellers.save_many(db, customer, passengers)

    db.flush()
    _persist_supplier_offer(db, booking, flight, quote=supplier_quote)
    return booking


def create_multi_segment_booking(
    db: Session, customer: Customer, payload: dict
) -> CustomerBooking:
    """Price and write a journey of ONE OR MORE flights as a single booking.

    The one-way path above is the N=1 case of this; this is what round-trip
    (two segments) and multi-city (N segments) go through. Every rupee is
    recomputed here, segment by segment, through ``customer_pricing_service`` —
    the client sends the flights, the party, the seats, the add-ons and the
    coupon, never a price. The envelope's ``total_amount`` is the SUM of the
    segments' own totals, which is the figure ``confirm_booking`` later checks a
    captured payment against, so a multi-segment booking is confirmed only when
    the exact total for EVERY segment has been paid.

    A booking-level coupon is applied to the FIRST segment only, so a journey
    earns one discount rather than one per leg.
    """
    segments_in = payload.get("segments") or []
    if not segments_in:
        raise BookingError("A booking needs at least one flight segment.")
    passengers = payload.get("passengers") or []
    key = (payload.get("idempotency_key") or "").strip() or None
    if key:
        existing = find_by_idempotency_key(db, customer, key)
        if existing is not None:
            return existing

    journey_type = payload.get("journey_type") or (
        "one_way" if len(segments_in) == 1
        else "round_trip" if len(segments_in) == 2
        else "multi_city"
    )

    # The strictest leg governs the passenger document check: if any segment is
    # international, international documents are required for the whole party.
    any_international = any(bool(s["flight"].get("is_international")) for s in segments_in)
    first_date = segments_in[0]["flight"].get("travel_date")
    _validate_passengers(
        passengers, is_international=any_international, travel_date=first_date
    )
    # The booking-level supplier offer is the first leg's (multi-leg TBO is a
    # documented gap); its FareQuote flags govern the passenger requirements.
    supplier_quote = _supplier_quote(segments_in[0]["flight"])
    if supplier_quote is not None:
        _enforce_supplier_requirements(passengers, payload, supplier_quote)

    passenger_types = [p.get("traveller_type", "adult") for p in passengers]

    priced_segments: list[tuple[dict, dict]] = []
    for i, seg in enumerate(segments_in):
        flight = seg["flight"]
        try:
            priced = pricing.quote(
                db,
                flight_key=flight["flight_key"],
                flight_number=flight["flight_number"],
                duration_minutes=flight.get("duration_minutes"),
                cabin=flight.get("cabin_class"),
                passenger_types=passenger_types,
                seat_selections=seg.get("seats") or [],
                addon_selections=seg.get("addons") or [],
                # Coupon on the first leg only — one discount per journey.
                coupon_code=payload.get("coupon_code") if i == 0 else None,
                is_international=bool(flight.get("is_international")),
            )
        except pricing.PricingError as exc:
            raise BookingError(str(exc)) from exc
        if priced["coupon_error"]:
            raise BookingError(priced["coupon_error"])
        priced_segments.append((flight, priced))

    def _sum(field: str) -> Decimal:
        return sum((Decimal(str(p[field])) for _, p in priced_segments), Decimal("0"))

    first_flight = priced_segments[0][0]
    last_flight = priced_segments[-1][0]

    booking = CustomerBooking(
        booking_ref=next_booking_ref(db),
        pnr=None,
        customer_id=customer.customer_id,
        product_type="flight",
        status=CustomerBookingStatus.PENDING.value,
        journey_type=journey_type,
        # Journey summary on the envelope: first leg's flight and origin, last
        # leg's destination, so every pre-segments reader shows origin → final
        # destination rather than only the first hop.
        airline=first_flight.get("airline"),
        flight_number=first_flight.get("flight_number"),
        origin_code=first_flight.get("origin_code"),
        origin_city=first_flight.get("origin_city"),
        destination_code=last_flight.get("destination_code"),
        destination_city=last_flight.get("destination_city"),
        travel_date=first_flight.get("travel_date"),
        departure_time=first_flight.get("departure_time"),
        arrival_time=last_flight.get("arrival_time"),
        duration_label=first_flight.get("duration_label"),
        stops=first_flight.get("stops") or 0,
        cabin_class=first_flight.get("cabin_class"),
        is_international=any_international,
        base_fare=_sum("base_fare"),
        taxes=_sum("taxes"),
        seat_charges=_sum("seat_charges"),
        baggage_total=_sum("baggage_total"),
        meal_total=_sum("meal_total"),
        service_total=_sum("service_total"),
        discount=_sum("discount"),
        total_amount=_sum("total_amount"),
        currency=priced_segments[0][1]["currency"],
        coupon_code=priced_segments[0][1]["coupon_code"],
        idempotency_key=key,
        **_gst_columns(payload),
    )
    db.add(booking)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if key:
            existing = find_by_idempotency_key(db, customer, key)
            if existing is not None:
                return existing
        raise

    # Redeem the booking-level coupon once (applied to the first segment only,
    # above), in this transaction, after the idempotent-retry early return.
    if booking.coupon_code:
        try:
            pricing.record_redemption(db, booking.coupon_code)
        except pricing.PricingError as exc:
            raise BookingError(str(exc)) from exc

    for i, (flight, priced) in enumerate(priced_segments):
        db.add(_segment_row(booking.customer_booking_id, i, flight, priced, status=booking.status))

    # Passengers are shared across every leg (the same party flies the whole
    # journey). The legacy per-passenger seat column takes the FIRST segment's
    # seat; the full per-leg seat map lives in each segment's ``seats_json``.
    seat_by_index = {s["passenger_index"]: s for s in priced_segments[0][1]["priced_seats"]}
    _sf_regular = None
    for i, p in enumerate(passengers):
        seat = seat_by_index.get(i)
        pax_row = CustomerBookingPassenger(
            customer_booking_id=booking.customer_booking_id,
            passenger_index=i,
            traveller_type=p.get("traveller_type", "adult"),
            title=p.get("title"),
            first_name=compose_given_name(p.get("first_name"), p.get("middle_name")),
            last_name=(p.get("last_name") or "").strip(),
            gender=p.get("gender"),
            date_of_birth=p.get("date_of_birth"),
            nationality=p.get("nationality"),
            passport_number=(p.get("passport_number") or None),
            passport_expiry=p.get("passport_expiry"),
            issuing_country=p.get("issuing_country"),
            frequent_flyer_airline=p.get("frequent_flyer_airline"),
            frequent_flyer_number=p.get("frequent_flyer_number"),
            seat_number=seat["seat_number"] if seat else None,
            seat_price=seat["price"] if seat else Decimal("0"),
            is_contact=bool(p.get("is_contact")),
            mobile=p.get("mobile"),
            email=p.get("email"),
            # TBO compliance/address fields (NULL for demo). Stored verbatim;
            # for a supplier offer, presence was checked above against the
            # offer's FareQuote flags (_enforce_supplier_requirements).
            pan=(p.get("pan") or None),
            passport_issue_date=p.get("passport_issue_date"),
            address_line1=(p.get("address_line1") or None),
            city=(p.get("city") or None),
            country_code=(p.get("country_code") or None),
        )
        db.add(pax_row)
        # Product D: per-passenger special fare across the whole journey — the
        # regular base is the summed fare (base + taxes) over all segments.
        category = (p.get("special_fare_category") or "").strip() or None
        if category:
            db.flush()
            if _sf_regular is None:
                _sf_regular = _special_fare_regular_per_pax_minor(
                    _sum("base_fare"), _sum("taxes"), passenger_types,
                    priced_segments[0][1]["currency"])
            _apply_special_fare(db, pax_row, category, _sf_regular, first_date)

    # Add-ons bought on the journey, written at the envelope so the booking's
    # ``addons`` reads them exactly like a one-way booking's (it was empty before).
    # They are collected per leg -- each leg's own quote priced them -- and the
    # authoritative per-leg breakdown stays in each segment's ``addons_json``;
    # these envelope rows are the flat, journey-wide list the confirmation, admin
    # screens and documents already read. An add-on bought on two legs is two
    # rows, because it was charged on each.
    for _flight, _priced in priced_segments:
        for row in _priced["addon_rows"]:
            db.add(CustomerBookingAddon(
                customer_booking_id=booking.customer_booking_id,
                passenger_index=row["passenger_index"],
                addon_type=row["addon_type"],
                code=row["code"],
                name=row["name"],
                description=row.get("description"),
                unit_price=row["unit_price"],
                quantity=row["quantity"],
            ))

    if payload.get("save_travellers"):
        travellers.save_many(db, customer, passengers)

    db.flush()
    # The booking-level supplier handle is the FIRST leg's. A true multi-leg TBO
    # journey (JourneyType 2/3) needs a per-leg handle and is a documented gap
    # (search return/multi-city wiring); for a single-leg journey this is exact.
    _persist_supplier_offer(db, booking, first_flight, quote=supplier_quote)
    return booking


def list_for_customer(db: Session, customer: Customer) -> list[CustomerBooking]:
    return list(
        db.execute(
            select(CustomerBooking)
            .options(
                selectinload(CustomerBooking.passengers),
                selectinload(CustomerBooking.addons),
                selectinload(CustomerBooking.payments),
            )
            .where(CustomerBooking.customer_id == customer.customer_id)
            .order_by(CustomerBooking.created_at.desc())
        ).scalars()
    )


def get_owned(db: Session, customer: Customer, booking_ref: str) -> CustomerBooking | None:
    """One booking by reference, scoped to its owner.

    Scoped rather than looked up globally: booking references are sequential
    and therefore guessable, so ownership is a filter, not an afterthought.
    """
    return db.execute(
        select(CustomerBooking)
        .options(
            selectinload(CustomerBooking.passengers),
            selectinload(CustomerBooking.addons),
            selectinload(CustomerBooking.payments),
        )
        .where(
            CustomerBooking.booking_ref == booking_ref,
            CustomerBooking.customer_id == customer.customer_id,
        )
    ).scalar_one_or_none()


def cancel(db: Session, booking: CustomerBooking) -> CustomerBooking:
    if booking.status == CustomerBookingStatus.CANCELLED.value:
        raise BookingError("This booking is already cancelled.")
    if booking.status == CustomerBookingStatus.COMPLETED.value:
        raise BookingError("A completed booking cannot be cancelled.")
    if booking.supplier_status == supplier_guard.RESERVATION_MISSING:
        # Paid, never reserved with the supplier, now cancelled: the customer's
        # money is still held. Flag it (no refund is issued here) so the
        # Cancellations desk finds it.
        held = captured_payment(db, booking)
        if held is not None:
            supplier_guard.flag_refund_owed(db, booking, held)
    booking.status = CustomerBookingStatus.CANCELLED.value
    booking.cancelled_at = dt.datetime.now(dt.timezone.utc)
    db.flush()
    return booking


def record_payment(
    db: Session, booking: CustomerBooking, method: str
) -> CustomerBookingPayment:
    """Record a payment attempt against the booking.

    THIS DOES NOT TAKE MONEY, AND MUST NOT PRETEND TO. No gateway is
    integrated, so the attempt is written as ``pending`` and the booking stays
    ``pending`` with it. Returning ``captured`` here would tell the customer
    they had paid when nothing had been charged, and would mark a ticket
    payable that no one has paid for.

    A real integration replaces the body below: create the provider's order,
    hand the client back whatever it needs to complete the payment, and let the
    provider's webhook — not this call — move the row to ``captured`` and the
    booking to ``confirmed``.
    """
    if method not in _METHOD_IDS:
        raise BookingError(f"'{method}' is not a supported payment method.")
    if booking.status == CustomerBookingStatus.CANCELLED.value:
        raise BookingError("This booking has been cancelled.")
    # Product D: last safe point before a payment attempt — re-validate every
    # special-fare passenger (eligibility + category still available). Fail-closed.
    revalidate_special_fares(db, booking)

    payment = CustomerBookingPayment(
        customer_booking_id=booking.customer_booking_id,
        method=method,
        status=CustomerPaymentStatus.PENDING.value,
        amount=booking.total_amount,
        currency=booking.currency,
        provider=None,
        provider_reference=None,
    )
    db.add(payment)
    db.flush()
    return payment

# ---------------------------------------------------------------------------
# Taking a real payment. Opening a checkout only -- nothing here moves
# money-state, and nothing here trusts a browser.
#
# This mirrors customer_package_booking_service function for function. Packages
# were wired first and are the reference implementation; anything that differs
# here is a bug in one of the two, not a deliberate variation.
# ---------------------------------------------------------------------------
def payable_amount(booking: CustomerBooking) -> Decimal:
    """What this booking costs, read from the row the server priced.

    THE WHOLE POINT OF THIS FUNCTION IS THAT IT TAKES NO ARGUMENT FROM A
    REQUEST. ``create_booking`` recomputed every rupee through
    ``customer_pricing_service`` and wrote the total down; this reads that total
    back. A client that sends ``{"amount": 1}`` alongside its booking reference
    changes nothing, because no code path reads an amount out of a payment
    request -- there is no field for one to arrive in.
    """
    return Decimal(str(booking.total_amount or 0))


def refunded_payment(db: Session, booking):
    """A refunded payment against this booking, if there is one.

    Used to refuse a SECOND checkout on a booking whose money has already been
    taken and given back. Without this the traveller is offered a Pay button on
    a booking that is, commercially, finished -- and paying it would collect
    money against a reference nobody is going to honour.
    """
    return db.execute(
        select(CustomerBookingPayment).where(
            CustomerBookingPayment.customer_booking_id == booking.customer_booking_id,
            CustomerBookingPayment.status == CustomerPaymentStatus.REFUNDED.value,
        )
    ).scalars().first()


def captured_payment(
    db: Session, booking: CustomerBooking
) -> CustomerBookingPayment | None:
    """The verified payment for this booking, if it has been paid.

    Used to refuse a second checkout on a booking that is already paid for --
    the failure mode a customer reaches by pressing Back from the confirmation
    screen and paying again.
    """
    return db.execute(
        select(CustomerBookingPayment).where(
            CustomerBookingPayment.customer_booking_id == booking.customer_booking_id,
            CustomerBookingPayment.status == CustomerPaymentStatus.CAPTURED.value,
        )
    ).scalars().first()


def reconcilable_payment(
    db: Session, booking: CustomerBooking
) -> CustomerBookingPayment | None:
    """The attempt worth asking the provider about, if there is one.

    The most recent one that actually reached the provider. An attempt with no
    ``provider_order_id`` was never opened there and there is nothing to ask
    about, so it is skipped rather than reported as unpayable. A captured row is
    returned rather than filtered out: the verifier answers ``already_captured``
    for it in one cheap read, which is the honest answer to "did this get paid?".
    """
    return db.execute(
        select(CustomerBookingPayment)
        .where(
            CustomerBookingPayment.customer_booking_id == booking.customer_booking_id,
            CustomerBookingPayment.provider_order_id.isnot(None),
        )
        .order_by(CustomerBookingPayment.created_at.desc())
    ).scalars().first()


def find_payment_by_idempotency_key(
    db: Session, booking: CustomerBooking, key: str
) -> CustomerBookingPayment | None:
    """The attempt this booking already has under this key, if any.

    Scoped to the booking as well as the key, matching the unique index from
    migration 0062.
    """
    return db.execute(
        select(CustomerBookingPayment).where(
            CustomerBookingPayment.customer_booking_id == booking.customer_booking_id,
            CustomerBookingPayment.idempotency_key == key,
        )
    ).scalar_one_or_none()


def _checkout_options(booking: CustomerBooking, customer: Customer) -> dict:
    """Non-secret display detail for the provider's checkout widget.

    Prefill is a convenience the customer can overwrite and is never used for
    verification. No passport and no document detail -- a checkout widget has no
    use for any of it, and this is the boundary where that is decided.
    """
    flight = " ".join(p for p in (booking.airline, booking.flight_number) if p)
    route = " - ".join(
        p for p in (booking.origin_city, booking.destination_city) if p
    )
    label = flight or route or "Flight"
    return {
        "name": "JackPots World Tours & Travels",
        "description": f"{label} - {booking.booking_ref}",
        "prefill": {
            "name": customer.full_name,
            "email": customer.email,
            "contact": customer.mobile,
        },
    }


def _session_for(payment, booking, customer, provider):
    """Rebuild the checkout session for an attempt that already has an order.

    Rebuilt rather than stored: the amount comes back off the payment row, so a
    session handed to a returning customer cannot drift from what was recorded.
    """
    return payment_providers.CheckoutSession(
        order_id=payment.provider_order_id,
        amount_minor=payment_providers.to_minor(
            Decimal(str(payment.amount)), payment.currency
        ),
        currency=payment.currency,
        publishable_key=provider.publishable_key,
        provider=provider.name,
        # A hosted page (HDFC) needs its link again; a drop-in answers None,
        # which is what this always carried.
        redirect_url=payment_providers.resume_redirect(
            provider, payment.provider_order_id
        ),
        options=_checkout_options(booking, customer),
    )


def start_checkout(
    db: Session,
    customer: Customer,
    booking: CustomerBooking,
    *,
    idempotency_key: str,
):
    """Open a provider checkout for this booking. Takes no money.

    Returns ``(payment_row, CheckoutSession)``.

    WHAT THIS RETURNS IS AN INVITATION TO PAY, NOT A PAYMENT.
    The payment row is written ``pending`` and the booking is not touched at
    all. Only the verified provider path may promote either, which is why the
    words ``CAPTURED`` and ``CONFIRMED`` appear nowhere in this function.

    PRESSING PAY NOW TWICE OPENS ONE ORDER. Three mechanisms, in order:

    1. the attempt already recorded under this key is returned as-is, so a
       double-click or a reload re-uses the order it already opened;
    2. the unique index on ``(customer_booking_id, idempotency_key)`` decides
       the race the lookup above cannot -- two simultaneous requests can both
       find nothing -- and the loser re-reads the winner's row;
    3. when a row already claimed this key but carries no order id -- a previous
       attempt that failed between claiming and recording -- ``may_exist`` makes
       the adapter LOOK THE ORDER UP BEFORE CREATING ONE.

    Any one would usually do. All three are here because what is being guarded
    against is a customer paying twice.
    """
    if booking.customer_id != customer.customer_id:
        # Belt and braces: the router already resolved this booking through
        # get_owned(). Repeated because this function WRITES a payment, and a
        # payment written against someone else's booking is the worst outcome
        # available in this module.
        raise BookingError("This booking belongs to another customer.")
    if booking.status == CustomerBookingStatus.CANCELLED.value:
        raise BookingError("This booking has been cancelled and cannot be paid for.")
    if booking.status == CustomerBookingStatus.COMPLETED.value:
        raise BookingError("This booking is already completed.")
    # Product D: the SAME authoritative Special Fares revalidation the no-gateway
    # /pay path runs, applied here BEFORE any payment-gateway session is opened,
    # so every customer payment-initiation route is covered. Fail-closed on a
    # category / eligibility / config change; a no-op for ordinary bookings.
    revalidate_special_fares(db, booking)

    already = captured_payment(db, booking)
    if already is not None:
        raise BookingError(
            f"{booking.booking_ref} has already been paid for. "
            "No further payment is needed."
        )

    refunded = refunded_payment(db, booking)
    if refunded is not None:
        raise BookingError(payment_window.refunded_message(booking.booking_ref))
    if payment_window.window_closed(booking.created_at):
        raise BookingError(payment_window.expired_message(booking.booking_ref))

    key = (idempotency_key or "").strip()
    if len(key) < 8:
        raise BookingError(
            "A payment needs an idempotency key of at least 8 characters."
        )

    # WHICH ADAPTER COLLECTS FOR THIS BOOKING. Almost always the configured
    # provider; a booking named in TRUSTBRICK_PILOT_BOOKING_REFS goes through
    # TrustBrick instead. An empty pilot list makes this exactly get_provider().
    provider = payment_providers.get_provider_for_booking(booking.booking_ref)
    # A sandbox gateway on a deployed host opens only for allowlisted customers,
    # decided from the authenticated session. Before the idempotent resume below
    # on purpose: a customer who may not use a sandbox is handed nothing from it.
    payment_providers.require_customer_access(provider, customer)
    # NO PAYMENT WITHOUT A SUPPLIER BEHIND THE FLIGHT. A live-supplier flight must
    # pass offer revalidation now; live HDFC refuses a flight no supplier backs.
    # A demo flight on a laptop or HDFC UAT passes straight through. Before the
    # resume below, so an expired offer is never handed back as a payment link,
    # and before any payment row exists.
    supplier_guard.assert_checkout_allowed(booking, provider.name)

    # (1) The attempt this key already produced.
    existing = find_payment_by_idempotency_key(db, booking, key)
    if existing is not None and existing.provider_order_id:
        # Rebuilt with the adapter that ACTUALLY opened it, not with whatever is
        # configured now: a pilot list edited between two attempts would
        # otherwise hand the customer a session carrying the wrong provider's
        # publishable key, and a checkout that cannot open.
        opener = provider
        if existing.provider and existing.provider != provider.name:
            try:
                opener = payment_providers.get_provider_named(existing.provider)
            except payment_providers.PaymentProviderError:
                raise BookingError(
                    f"{booking.booking_ref} has an open payment with "
                    f"{existing.provider}, which is not available on this "
                    "deployment. Contact support rather than paying twice."
                )
        # THE GATE AGAIN, ON THE PROVIDER THAT HOLDS THE ORDER. `opener` can be a
        # different provider from the configured one (PAYMENT_PROVIDER switched,
        # a pilot booking), and _session_for hands back ITS payment link: an old
        # HDFC sandbox order must not be re-opened through the back door.
        payment_providers.require_customer_access(opener, customer)
        # The opener may be a different provider from the configured one; the
        # live-money rule is about the provider that would take the money.
        supplier_guard.assert_live_payment_allowed(booking, opener.name)
        return existing, _session_for(existing, booking, customer, opener)

    amount = payable_amount(booking)
    if amount <= 0:
        raise BookingError(
            f"{booking.booking_ref} has no amount to pay. "
            "Contact support rather than paying zero."
        )
    currency = (booking.currency or payment_providers.INR).upper()
    amount_minor = payment_providers.to_minor(amount, currency)

    payment = existing
    if payment is None:
        payment = CustomerBookingPayment(
            customer_booking_id=booking.customer_booking_id,
            # The provider decides between UPI Intent and UPI QR from the
            # device, and offers cards/netbanking if the account has them. What
            # the customer ACTUALLY used is written back by the webhook from the
            # provider's own answer -- guessing it here would put a method on
            # the row that nobody chose.
            method="gateway",
            status=CustomerPaymentStatus.PENDING.value,
            amount=amount,
            currency=currency,
            provider=provider.name,
            idempotency_key=key,
        )
        db.add(payment)
        try:
            # (2) Claim the key before calling out, so a race is decided by the
            # index rather than by two requests both opening an order.
            db.flush()
        except IntegrityError:
            db.rollback()
            won = find_payment_by_idempotency_key(db, booking, key)
            if won is not None and won.provider_order_id:
                return won, _session_for(won, booking, customer, provider)
            raise

    # (3) The provider call. ``may_exist`` is true only when a row already
    # claimed this key and has no provider_order_id -- which is exactly "an
    # earlier attempt may have opened an order and failed before telling us".
    # In that state the adapter must look before it creates.
    session = provider.create_checkout(
        amount_minor=amount_minor,
        currency=currency,
        reference=booking.booking_ref,
        idempotency_key=key,
        may_exist=existing is not None,
        customer={
            "name": customer.full_name,
            "email": customer.email,
            "contact": customer.mobile,
        },
        notes={
            "booking_ref": booking.booking_ref,
            "product_type": "flight",
            "customer_id": customer.customer_id,
        },
    )

    # WHAT THE PROVIDER OPENED MUST BE WHAT WE ASKED FOR. Checked here as well
    # as at capture, so a mismatch is caught before the customer is shown a
    # figure rather than after they have paid it.
    if session.amount_minor != amount_minor or (session.currency or "").upper() != currency:
        raise BookingError(
            "The payment provider opened an order for a different amount than "
            f"{booking.booking_ref} is for. Nothing has been charged."
        )

    payment.provider = session.provider
    payment.provider_order_id = session.order_id
    payment.provider_status = "created"
    db.flush()

    return payment, payment_providers.CheckoutSession(
        order_id=session.order_id,
        amount_minor=session.amount_minor,
        currency=session.currency,
        publishable_key=session.publishable_key,
        provider=session.provider,
        redirect_url=session.redirect_url,
        options={**dict(session.options), **_checkout_options(booking, customer)},
    )
