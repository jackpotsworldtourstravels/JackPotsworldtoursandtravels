"""Creating, listing and cancelling a customer's hotel bookings.

Same two disciplines as ``customer_booking_service.py``, applied to a stay
instead of a flight:

THE BOOKING REFERENCE IS REAL. ``booking_ref`` (``JPH000123``) is drawn from
its own Postgres sequence, unique by index — a genuine reference the customer
can quote to support, distinct from a flight's ``JPB`` series so the two can
never collide and a reference alone says which table to look in.

THE STATUS IS ``pending``, NOT ``confirmed``. No payment gateway is
integrated, so nothing has actually been paid for yet — :func:`record_payment`
is where a real gateway result would promote it, exactly as it is for flights.
"""
from __future__ import annotations

import datetime as dt

from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models_customer import (
    Customer,
    CustomerBookingStatus,
    CustomerHotelBooking,
    CustomerHotelBookingAddon,
    CustomerHotelBookingGuest,
    CustomerHotelBookingPayment,
    CustomerHotelBookingRoom,
    CustomerPaymentStatus,
)
from app.person_names import compose_given_name
from app.services import customer_hotel_catalog_service as catalog
from app.services import customer_hotel_inventory_service as inventory
from app.services import customer_hotel_rate_plan_service as rate_plans
from app.services import customer_hotel_pricing_service as pricing
from app.services import customer_pricing_service as coupon_pricing
from app.services import payments as payment_providers
from app.services import customer_payment_window as payment_window
from app.services.customer_booking_service import PAYMENT_METHODS

REF_SEQ = "seq_customer_hotel_booking_ref"
_METHOD_IDS = {m["id"] for m in PAYMENT_METHODS}


class HotelBookingError(ValueError):
    """The stay cannot be booked or changed as asked."""


def next_booking_ref(db: Session) -> str:
    n = db.execute(text(f"SELECT nextval('{REF_SEQ}')")).scalar_one()
    return f"JPH{n:06d}"


def _validate_guests(guests: list[dict]) -> None:
    if not guests:
        raise HotelBookingError("A booking needs at least one guest.")

    adults = sum(1 for g in guests if g.get("guest_type", "adult") == "adult")
    if adults == 0:
        raise HotelBookingError("At least one adult must be staying.")

    contacts = [g for g in guests if g.get("is_contact")]
    if len(contacts) != 1:
        raise HotelBookingError("Exactly one guest must carry the booking contact details.")

    for i, g in enumerate(guests, start=1):
        if not (g.get("first_name") or "").strip():
            raise HotelBookingError(f"Guest {i}: first name is required.")
        if not (g.get("last_name") or "").strip():
            raise HotelBookingError(f"Guest {i}: last name is required.")


def _resolve_rooms(db: Session, stay: dict) -> list:
    """The rooms being booked, in order.

    ``room_ids`` names one room per room booked and may mix types; without it
    the stay is ``rooms_count`` of the single ``room_id``, which is how every
    caller before migration 0058 describes itself. Each id is resolved through
    ``catalog.get_room``, which scopes it to the property — a room id from a
    different hotel must not become bookable here just because it is an
    integer somebody could type.
    """
    hotel_id = stay["hotel_id"]
    room_ids = list(stay.get("room_ids") or [])
    rooms_count = stay.get("rooms_count") or 1

    if not room_ids:
        room_ids = [stay["room_id"]] * rooms_count
    elif len(room_ids) != rooms_count:
        raise HotelBookingError(
            f"{len(room_ids)} rooms were chosen but {rooms_count} were asked for."
        )

    rooms = []
    for rid in room_ids:
        room = catalog.get_room(db, hotel_id, rid)
        if room is None:
            raise HotelBookingError("That room is not available at this property.")
        rooms.append(room)
    return rooms


def _resolve_selections(db: Session, stay: dict) -> list[tuple]:
    """The booked rooms paired with the chosen rate-plan id, in order (H2 Phase 2).

    EXPLICIT form: ``room_selections`` is a list of ``{room_id, rate_plan_id}``
    objects, one per physical room — no fragile parallel arrays. LEGACY form:
    without it, the stay is the old ``room_ids`` / ``room_id`` × ``rooms_count``
    with no plan (rate_plan_id None → the room's implicit default), so every
    pre-Phase-2 client is unchanged. Returns ``[(room, rate_plan_id|None), ...]``.
    """
    hotel_id = stay["hotel_id"]
    selections = stay.get("room_selections") or []
    if selections:
        out = []
        for sel in selections:
            room = catalog.get_room(db, hotel_id, sel["room_id"])
            if room is None:
                raise HotelBookingError("That room is not available at this property.")
            out.append((room, sel.get("rate_plan_id")))
        return out
    return [(r, None) for r in _resolve_rooms(db, stay)]


def _guest_counts(guests: list[dict], n_rooms: int) -> list[int]:
    """How many guests sit in each booked room, by ``room_index`` (a guest with
    none falls to the first room). Used to check a plan's occupancy limits."""
    counts = [0] * max(1, n_rooms)
    for g in guests:
        idx = g.get("room_index")
        idx = 0 if idx is None else int(idx)
        if 0 <= idx < len(counts):
            counts[idx] += 1
    return counts


def _price_stay(
    db: Session, stay: dict, addons: list[dict], coupon_code: str | None,
    *, guests: list[dict] | None = None,
) -> dict:
    selections = _resolve_selections(db, stay)
    rooms = [r for r, _ in selections]
    room = rooms[0]

    check_in, check_out = stay["check_in"], stay["check_out"]
    if check_out <= check_in:
        raise HotelBookingError("Check-out must be at least one night after check-in.")
    nights = pricing.nights_between(check_in, check_out)
    rooms_count = len(rooms)

    # Inventory is per room TYPE, so the check counts how many of each type
    # this stay asks for rather than comparing the whole party to one room's
    # stock — two Deluxe plus one Premium must not fail because three exceeds
    # the Premium's inventory of two. Rate plans do NOT change this: all plans on
    # a room share that room's stock (H2 Phase 1 reservations key on room_id).
    wanted: dict[int, int] = {}
    for r in rooms:
        wanted[r.customer_hotel_room_id] = wanted.get(r.customer_hotel_room_id, 0) + 1
    for r in rooms:
        n = wanted[r.customer_hotel_room_id]
        if n > r.total_inventory:
            raise HotelBookingError(
                f"Only {r.total_inventory} {r.name} can be booked at once."
            )

    # Resolve + validate the chosen rate plan for each room (H2 Phase 2): belongs
    # to the room, active, within validity for these dates, and occupancy allowed.
    # Occupancy is only checked when guests are known (the real booking), not the
    # anonymous quote. The resolved plan carries the authoritative nightly price.
    counts = _guest_counts(guests or [], rooms_count) if guests else [None] * rooms_count
    plans: list[dict] = []
    for i, (r, rate_plan_id) in enumerate(selections):
        try:
            plans.append(rate_plans.resolve(
                db, r, rate_plan_id, check_in=check_in, check_out=check_out,
                guests_in_room=counts[i],
            ))
        except rate_plans.RatePlanError as exc:
            raise HotelBookingError(str(exc)) from exc

    try:
        priced = pricing.quote(
            db, room=room, nights=nights, rooms_count=rooms_count, rooms=rooms,
            plans=plans, addon_selections=addons, coupon_code=coupon_code,
        )
    except pricing.HotelPricingError as exc:
        raise HotelBookingError(str(exc)) from exc

    priced["room"] = room
    priced["rooms"] = rooms
    priced["plans"] = plans
    priced["nights"] = nights
    priced["rooms_count"] = rooms_count
    return priced


def quote_stay(db: Session, stay: dict, addons: list[dict], coupon_code: str | None) -> dict:
    """Price a stay without booking it — what ``POST /hotel-bookings/quote``
    answers.

    Deliberately the SAME function the real booking prices through. The quote
    route used to resolve the room and re-implement the checks itself, and the
    two drifted the moment per-room selections arrived: the booking honoured
    ``room_ids`` while the quote silently priced ``rooms_count`` of the first
    room, so a Superior-plus-Deluxe stay was quoted as two Superiors. Sharing
    one function is what makes the endpoint's own promise — "the same code
    path prices the real booking" — actually true.
    """
    return _price_stay(db, stay, addons, coupon_code)


def find_by_idempotency_key(
    db: Session, customer: Customer, key: str
) -> CustomerHotelBooking | None:
    """The booking this customer already made under this key, if any.

    Scoped to the customer as well as the key: the unique index is on the pair,
    and looking up by key alone would let one account's key surface another
    account's booking.
    """
    return db.execute(
        select(CustomerHotelBooking)
        .options(
            selectinload(CustomerHotelBooking.rooms),
            selectinload(CustomerHotelBooking.guests),
            selectinload(CustomerHotelBooking.addons),
            selectinload(CustomerHotelBooking.payments),
        )
        .where(
            CustomerHotelBooking.customer_id == customer.customer_id,
            CustomerHotelBooking.idempotency_key == key,
        )
    ).scalar_one_or_none()


def create_booking(db: Session, customer: Customer, payload: dict) -> CustomerHotelBooking:
    """Price the request from scratch, then write it down.

    Nothing the client sends about money is read — the room, the dates, the
    party and the add-ons are inputs; every rupee is recomputed here.

    SUBMITTING TWICE MAKES ONE BOOKING. When the payload carries an
    ``idempotency_key`` the booking already made under it is returned as-is.
    The lookup is a fast path, not the guarantee — two simultaneous requests
    can both find nothing — so the unique index from migration 0060 is what
    actually decides, and the loser of that race re-reads the winner's row.
    """
    stay = payload["stay"]
    guests = payload.get("guests") or []
    key = (payload.get("idempotency_key") or "").strip() or None

    if key:
        existing = find_by_idempotency_key(db, customer, key)
        if existing is not None:
            return existing

    _validate_guests(guests)

    priced = _price_stay(db, stay, payload.get("addons") or [], payload.get("coupon_code"), guests=guests)
    if priced["coupon_error"]:
        raise HotelBookingError(priced["coupon_error"])
    room = priced["room"]
    hotel = room.hotel

    # Optional GST business-invoice details (P2/HB-04). The GSTIN was already
    # validated and upper-cased by the GstInput schema; the upper()/strip() here
    # is defensive and mirrors the flight path. Absent GST leaves every column
    # NULL — a personal booking is unchanged — and GST never touches the price.
    gst = payload.get("gst") or {}

    booking = CustomerHotelBooking(
        booking_ref=next_booking_ref(db),
        customer_id=customer.customer_id,
        status=CustomerBookingStatus.PENDING.value,
        hotel_id=stay["hotel_id"],
        hotel_name=hotel.name,
        hotel_location=hotel.location,
        room_id=room.customer_hotel_room_id,
        room_name=room.name,
        meal_plan=priced["plans"][0]["meal_plan"],
        check_in_date=stay["check_in"],
        check_out_date=stay["check_out"],
        nights=priced["nights"],
        rooms_count=priced["rooms_count"],
        adults=stay.get("adults") or 1,
        children=stay.get("children") or 0,
        child_ages=stay.get("child_ages") or None,
        special_requests=payload.get("special_requests") or None,
        notes=payload.get("notes"),
        room_subtotal=priced["room_subtotal"],
        taxes=priced["taxes"],
        addon_total=priced["addon_total"],
        discount=priced["discount"],
        total_amount=priced["total_amount"],
        currency=priced["currency"],
        coupon_code=priced["coupon_code"],
        idempotency_key=key,
        gst_number=(gst.get("gst_number") or "").strip().upper() or None,
        gst_company_name=(gst.get("company_name") or "").strip() or None,
        gst_company_address=(gst.get("company_address") or "").strip() or None,
        gst_company_email=(gst.get("company_email") or "").strip() or None,
        gst_company_contact=(gst.get("company_contact") or "").strip() or None,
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

    # Count the coupon against its usage cap in this transaction, after the
    # idempotent-retry early return, so a code is redeemed once per booking.
    if priced["coupon_code"]:
        try:
            coupon_pricing.record_redemption(db, priced["coupon_code"])
        except coupon_pricing.PricingError as exc:
            raise HotelBookingError(str(exc)) from exc

    # ATOMIC INVENTORY HOLD (H2 Phase 1). Every room-night this stay needs is
    # held now, under a FOR UPDATE lock on each night's supply row, so two
    # bookings racing for the last room cannot both succeed. A shortfall on ANY
    # night raises and the whole booking (its other held nights included) rolls
    # back with it. The hold lapses if the booking is never paid; payment
    # confirmation turns it permanent — see
    # payment_verification_hotel_service.confirm_booking.
    try:
        inventory.reserve_rooms(
            db,
            hotel_booking_id=booking.customer_hotel_booking_id,
            rooms=priced["rooms"],
            check_in=stay["check_in"],
            check_out=stay["check_out"],
        )
    except inventory.HotelInventoryUnavailable as exc:
        raise HotelBookingError(str(exc)) from exc

    # One row per room booked, in the order they were configured — see migration
    # 0058. Each carries an IMMUTABLE rate-plan snapshot (H2 Phase 2, migration
    # 0119): the plan id (a historical reference only — not required to stay
    # active), its code/name, meal, refundability, the ABSOLUTE free-cancellation
    # deadline, the policy text, the nightly price, currency and the full price
    # breakdown. A later edit or deactivation of the plan never rewrites these.
    supplier_sub = Decimal(str(priced["supplier_subtotal"]))
    selling_sub = Decimal(str(priced["original_base"]))
    factor = (selling_sub / supplier_sub) if supplier_sub > 0 else Decimal("1")
    for i, r in enumerate(priced["rooms"]):
        plan = priced["plans"][i]
        base_nightly = Decimal(str(plan["price_per_night"]))
        selling_nightly = (base_nightly * factor).quantize(Decimal("0.01"))
        snapshot = rate_plans.booked_snapshot(
            plan, base_price_per_night=base_nightly, selling_price_per_night=selling_nightly,
            markup=priced["markup_detail"], tax_rate="0.12", nights=priced["nights"],
        )
        db.add(CustomerHotelBookingRoom(
            hotel_booking_id=booking.customer_hotel_booking_id,
            room_index=i,
            room_id=r.customer_hotel_room_id,
            room_name=r.name,
            meal_plan=plan["meal_plan"],
            price_per_night=base_nightly,
            rate_plan_id=plan["rate_plan_id"],
            rate_plan_code=plan["code"],
            rate_plan_name=plan["name"],
            rate_meal_plan=plan["meal_plan"],
            rate_is_refundable=plan["is_refundable"],
            rate_free_cancellation_deadline=plan["free_cancellation_deadline"],
            rate_cancellation_policy=plan["cancellation_policy"],
            rate_price_per_night=base_nightly,
            rate_currency=plan["currency"],
            rate_snapshot=snapshot,
        ))

    for i, g in enumerate(guests):
        db.add(CustomerHotelBookingGuest(
            hotel_booking_id=booking.customer_hotel_booking_id,
            guest_index=i,
            room_index=g.get("room_index"),
            guest_type=g.get("guest_type", "adult"),
            title=g.get("title"),
            first_name=compose_given_name(g.get("first_name"), g.get("middle_name")),
            last_name=(g.get("last_name") or "").strip(),
            gender=g.get("gender"),
            date_of_birth=g.get("date_of_birth"),
            nationality=g.get("nationality"),
            is_contact=bool(g.get("is_contact")),
            mobile=g.get("mobile"),
            email=g.get("email"),
        ))

    for row in priced["addon_rows"]:
        db.add(CustomerHotelBookingAddon(
            hotel_booking_id=booking.customer_hotel_booking_id,
            addon_type=row["addon_type"], code=row["code"], name=row["name"],
            description=row.get("description"), unit_price=row["unit_price"],
            quantity=row["quantity"],
        ))

    db.flush()
    return booking


def list_for_customer(db: Session, customer: Customer) -> list[CustomerHotelBooking]:
    return list(
        db.execute(
            select(CustomerHotelBooking)
            .options(
                selectinload(CustomerHotelBooking.rooms),
                selectinload(CustomerHotelBooking.guests),
                selectinload(CustomerHotelBooking.addons),
                selectinload(CustomerHotelBooking.payments),
            )
            .where(CustomerHotelBooking.customer_id == customer.customer_id)
            .order_by(CustomerHotelBooking.created_at.desc())
        ).scalars()
    )


def get_owned(db: Session, customer: Customer, booking_ref: str) -> CustomerHotelBooking | None:
    """One booking by reference, scoped to its owner — same rule as flights:
    booking references are sequential and therefore guessable, so ownership
    is a filter applied server-side, not an afterthought."""
    return db.execute(
        select(CustomerHotelBooking)
        .options(
            selectinload(CustomerHotelBooking.rooms),
                selectinload(CustomerHotelBooking.guests),
            selectinload(CustomerHotelBooking.addons),
            selectinload(CustomerHotelBooking.payments),
        )
        .where(
            CustomerHotelBooking.booking_ref == booking_ref,
            CustomerHotelBooking.customer_id == customer.customer_id,
        )
    ).scalar_one_or_none()


def cancel(db: Session, booking: CustomerHotelBooking) -> CustomerHotelBooking:
    if booking.status == CustomerBookingStatus.CANCELLED.value:
        raise HotelBookingError("This booking is already cancelled.")
    if booking.status == CustomerBookingStatus.COMPLETED.value:
        raise HotelBookingError("A completed booking cannot be cancelled.")
    # Phase 13 (owner decision D6 / finding X2): read BEFORE the status changes,
    # exactly as the package flow does, so a cancellation that leaves the
    # customer's money captured is recorded as "refund owed".
    paid = captured_payment(db, booking)
    booking.status = CustomerBookingStatus.CANCELLED.value
    booking.cancelled_at = dt.datetime.now(dt.timezone.utc)
    # Give the room-nights back (H2 Phase 1). EXACTLY ONCE: release flips only
    # still-active reservations, so a second cancellation frees nothing twice.
    inventory.release_reservations(db, booking.customer_hotel_booking_id)
    if paid is not None:
        _open_refund_request(db, booking, paid)
    db.flush()
    return booking


def _open_refund_request(
    db: Session, booking: CustomerHotelBooking, payment: CustomerHotelBookingPayment,
    *, reason: str | None = None,
) -> str:
    """A cancelled hotel booking holding a captured payment opens a refund
    request on the existing B2C cancellations/refund desk (HP-05 / HA-14).

    THIS STILL ISSUES NO REFUND AND DECIDES NO AMOUNT. It replaces the earlier
    "flag refund owed and stop" (an ERROR log + a FAILED audit line) with a
    tracked ``CustomerCancellationRequest`` (``product='hotel'``,
    ``status='requested'``) — the SAME polymorphic request a customer or admin
    raises for a flight or package (migration 0089). From there the money moves
    only through controls this function does not touch:

      * the Cancellations desk reviews the request and, on approval, sets the
        refund amount from the booking and payment it can see — never a figure
        from the browser (``customer_cancellation_admin_service.decide``);
      * the refund itself is released by the maker-checker refund workflow
        (``customer_refund_service.initiate_refund`` →
        ``authorize_refund``), which resolves THIS hotel payment through
        ``customer_booking_admin_service.booking_payment_rows`` and records a
        ``CustomerRefundAttempt`` with ``source_type='cancellation'`` — the
        existing path, unchanged, so the per-payment balance guard, the
        "nobody approves their own refund" rule and reconciliation all apply.

    IDEMPOTENT. One open request per booking: a retried cancellation, an admin
    who already opened the request, or a race all resolve to the request that
    already exists rather than a second one. ``commit=False`` semantics: the row
    and its audit belong to the cancellation's own transaction (the router
    commits), so a rollback of the cancellation rolls back the request too.

    The booking is ALREADY cancelled by the time this runs (self-service), so
    approving the request later does not re-cancel it — ``decide`` skips the
    product cancel for a booking already ``cancelled`` and only records the
    refund decision. Returns the cancellation reference for the audit line.
    """
    import logging  # noqa: PLC0415 - this module has no logger of its own

    from app.models_customer import (  # noqa: PLC0415
        CustomerAuditStatus,
        CustomerCancellationRequest,
    )
    from app.services import customer_audit_service  # noqa: PLC0415
    from app.services import (  # noqa: PLC0415
        customer_cancellation_admin_service as cancellations,
    )

    # Duplicate guard: an open request (requested/approved/refund_processing)
    # for this booking already covers the refund. Resolve to it.
    existing = db.execute(
        select(CustomerCancellationRequest).where(
            CustomerCancellationRequest.booking_ref == booking.booking_ref,
            CustomerCancellationRequest.status.in_(
                ("requested", "approved", "refund_processing")
            ),
        )
    ).scalars().first()

    if existing is not None:
        ref = existing.cancellation_ref
        created = False
    else:
        request = CustomerCancellationRequest(
            cancellation_ref=cancellations.next_reference(db),
            customer_id=booking.customer_id,
            product="hotel",
            booking_ref=booking.booking_ref,
            reason=reason or (
                "Hotel booking cancelled while a payment was captured. The "
                "refund amount is set by the Cancellations desk and released "
                "through the maker-checker refund workflow; nothing is "
                "refunded automatically."
            ),
            status="requested",
        )
        db.add(request)
        db.flush()
        ref = request.cancellation_ref
        created = True

    logging.getLogger(__name__).info(
        "REFUND REQUEST %s %s for hotel %s holding a captured payment "
        "(payment_id=%s provider_payment_id=%s amount=%s %s). "
        "Routed to the Cancellations desk; no refund is issued automatically.",
        ref, "opened" if created else "already open",
        booking.booking_ref, payment.customer_hotel_booking_payment_id,
        payment.provider_payment_id, payment.amount, payment.currency,
    )
    customer_audit_service.log(
        db, db.get(Customer, booking.customer_id),
        "Refund request opened for a cancelled hotel booking",
        module="Payments",
        description=(
            f"{booking.booking_ref} was cancelled while payment "
            f"{payment.provider_payment_id or payment.customer_hotel_booking_payment_id} "
            f"was captured for {payment.amount} {payment.currency}. "
            f"Refund request {ref} is on the Cancellations desk; the refund "
            f"amount is set and released there under maker-checker. "
            f"No refund has been issued automatically."
        )[:1000],
        status=CustomerAuditStatus.SUCCESS,
        commit=False,
    )
    return ref


def record_payment(
    db: Session, booking: CustomerHotelBooking, method: str
) -> CustomerHotelBookingPayment:
    """Record a payment attempt. Does not take money — see
    ``customer_booking_service.record_payment``, which this mirrors exactly."""
    if method not in _METHOD_IDS:
        raise HotelBookingError(f"'{method}' is not a supported payment method.")
    if booking.status == CustomerBookingStatus.CANCELLED.value:
        raise HotelBookingError("This booking has been cancelled.")

    payment = CustomerHotelBookingPayment(
        hotel_booking_id=booking.customer_hotel_booking_id,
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
def payable_amount(booking: CustomerHotelBooking) -> Decimal:
    """What this booking costs, read from the row the server priced.

    THE WHOLE POINT OF THIS FUNCTION IS THAT IT TAKES NO ARGUMENT FROM A
    REQUEST. ``create_booking`` recomputed every rupee through
    ``customer_hotel_pricing_service`` and wrote the total down; this reads that total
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
        select(CustomerHotelBookingPayment).where(
            CustomerHotelBookingPayment.hotel_booking_id == booking.customer_hotel_booking_id,
            CustomerHotelBookingPayment.status == CustomerPaymentStatus.REFUNDED.value,
        )
    ).scalars().first()


def captured_payment(
    db: Session, booking: CustomerHotelBooking
) -> CustomerHotelBookingPayment | None:
    """The verified payment for this booking, if it has been paid.

    Used to refuse a second checkout on a booking that is already paid for --
    the failure mode a customer reaches by pressing Back from the confirmation
    screen and paying again.
    """
    return db.execute(
        select(CustomerHotelBookingPayment).where(
            CustomerHotelBookingPayment.hotel_booking_id == booking.customer_hotel_booking_id,
            CustomerHotelBookingPayment.status == CustomerPaymentStatus.CAPTURED.value,
        )
    ).scalars().first()


def reconcilable_payment(
    db: Session, booking: CustomerHotelBooking
) -> CustomerHotelBookingPayment | None:
    """The attempt worth asking the provider about, if there is one.

    The most recent one that actually reached the provider. An attempt with no
    ``provider_order_id`` was never opened there and there is nothing to ask
    about, so it is skipped rather than reported as unpayable. A captured row is
    returned rather than filtered out: the verifier answers ``already_captured``
    for it in one cheap read, which is the honest answer to "did this get paid?".
    """
    return db.execute(
        select(CustomerHotelBookingPayment)
        .where(
            CustomerHotelBookingPayment.hotel_booking_id == booking.customer_hotel_booking_id,
            CustomerHotelBookingPayment.provider_order_id.isnot(None),
        )
        .order_by(CustomerHotelBookingPayment.created_at.desc())
    ).scalars().first()


def find_payment_by_idempotency_key(
    db: Session, booking: CustomerHotelBooking, key: str
) -> CustomerHotelBookingPayment | None:
    """The attempt this booking already has under this key, if any.

    Scoped to the booking as well as the key, matching the unique index from
    migration 0062.
    """
    return db.execute(
        select(CustomerHotelBookingPayment).where(
            CustomerHotelBookingPayment.hotel_booking_id == booking.customer_hotel_booking_id,
            CustomerHotelBookingPayment.idempotency_key == key,
        )
    ).scalar_one_or_none()


def _checkout_options(booking: CustomerHotelBooking, customer: Customer) -> dict:
    """Non-secret display detail for the provider's checkout widget.

    Prefill is a convenience the customer can overwrite and is never used for
    verification. No passport and no document detail -- a checkout widget has no
    use for any of it, and this is the boundary where that is decided.
    """
    label = booking.hotel_name or "Hotel stay"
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
    booking: CustomerHotelBooking,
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
    2. the unique index on ``(hotel_booking_id, idempotency_key)`` decides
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
        raise HotelBookingError("This booking belongs to another customer.")
    if booking.status == CustomerBookingStatus.CANCELLED.value:
        raise HotelBookingError("This booking has been cancelled and cannot be paid for.")
    if booking.status == CustomerBookingStatus.COMPLETED.value:
        raise HotelBookingError("This booking is already completed.")

    already = captured_payment(db, booking)
    if already is not None:
        raise HotelBookingError(
            f"{booking.booking_ref} has already been paid for. "
            "No further payment is needed."
        )

    refunded = refunded_payment(db, booking)
    if refunded is not None:
        raise HotelBookingError(payment_window.refunded_message(booking.booking_ref))
    if payment_window.window_closed(booking.created_at):
        raise HotelBookingError(payment_window.expired_message(booking.booking_ref))

    key = (idempotency_key or "").strip()
    if len(key) < 8:
        raise HotelBookingError(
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
                raise HotelBookingError(
                    f"{booking.booking_ref} has an open payment with "
                    f"{existing.provider}, which is not available on this "
                    "deployment. Contact support rather than paying twice."
                )
        # THE GATE AGAIN, ON THE PROVIDER THAT HOLDS THE ORDER. `opener` can be a
        # different provider from the configured one (PAYMENT_PROVIDER switched,
        # a pilot booking), and _session_for hands back ITS payment link: an old
        # HDFC sandbox order must not be re-opened through the back door.
        payment_providers.require_customer_access(opener, customer)
        return existing, _session_for(existing, booking, customer, opener)

    amount = payable_amount(booking)
    if amount <= 0:
        raise HotelBookingError(
            f"{booking.booking_ref} has no amount to pay. "
            "Contact support rather than paying zero."
        )
    currency = (booking.currency or payment_providers.INR).upper()
    amount_minor = payment_providers.to_minor(amount, currency)

    payment = existing
    if payment is None:
        payment = CustomerHotelBookingPayment(
            hotel_booking_id=booking.customer_hotel_booking_id,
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
            "product_type": "hotel",
            "customer_id": customer.customer_id,
        },
    )

    # WHAT THE PROVIDER OPENED MUST BE WHAT WE ASKED FOR. Checked here as well
    # as at capture, so a mismatch is caught before the customer is shown a
    # figure rather than after they have paid it.
    if session.amount_minor != amount_minor or (session.currency or "").upper() != currency:
        raise HotelBookingError(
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
