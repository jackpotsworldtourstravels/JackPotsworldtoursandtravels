"""Customer hotel bookings — ``/api/customer/hotels/*`` and ``/hotel-bookings/*``.

The hotel flow's server side, in the order the customer meets it:

    GET  /api/customer/hotels                 Hotel Results (replaces SAMPLE_HOTELS)
    GET  /api/customer/hotels/{id}             Hotel Details, with its rooms
    GET  /api/customer/hotels/addons           breakfast, transfers, late checkout
    POST /api/customer/hotel-bookings/quote    the fare, recomputed (every step)
    POST /api/customer/hotel-bookings          the booking
    POST /api/customer/hotel-bookings/{ref}/pay a payment attempt
    GET  /api/customer/hotel-bookings          My Trips (step 6 and after)

Deliberately a separate path from ``customer_bookings.py`` and a separate
table underneath it — see migration 0055. The catalogue routes are public for
the same reason a flight's seat map is: browsing a room before signing in is
normal. Everything that touches a booking requires a session.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

import datetime as dt
import logging

from app.auth.customer_deps import get_current_customer
from app.auth.rate_limit import limiter
from app.services import booking_confirmation_service
from app.database.session import get_db
from app.models_customer import Customer, CustomerBookingStatus
from app.schemas.customer_hotel_booking import (
    HotelCheckoutRequest,
    HotelCheckoutResponse,
    HotelReconcileRequest,
    HotelReconcileResponse,
    HotelBookingCreate,
    HotelBookingResponse,
    HotelDetail,
    HotelPaymentRequest,
    HotelQuoteRequest,
    HotelQuoteResponse,
    HotelSearchResult,
)
from app.schemas.hotel_experience import HotelExperiencesResponse
from app.schemas.hotel_video import HotelVideosResponse
from app.schemas.hotel_curated import CuratedCollection, CuratedResponse
from app.schemas.hotel_travel_tip import HotelTravelTipsResponse, TravelTipOut
from app.services import activity_service, customer_audit_service
from app.services import customer_account_service as acct
from app.services import customer_hotel_booking_service as bookings
from app.services import customer_hotel_inventory_service as inventory
from app.services import payment_verification_hotel_service as verify_hotel
from app.services import payments as payment_providers
from app.services import customer_hotel_catalog_service as catalog
from app.services import customer_hotel_experience_service as experiences
from app.services import customer_hotel_video_service as videos
from app.services import customer_hotel_curated_service as curated
from app.services import customer_hotel_travel_tips_service as travel_tips
from app.services import customer_hotel_pricing_service as pricing
from app.services import service_registry_service as registry
from app.services import hotel_supplier_service as hotel_supplier
from app.integrations.tbo.exceptions import (
    TBOAPIError,
    TBONotConfigured,
    TBOTimeout,
    TBOTransportError,
)

router = APIRouter(prefix="/api/customer", tags=["customer-hotel-bookings"])

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------
@router.get(
    "/hotels",
    dependencies=[Depends(registry.require_service_available("hotels"))],
    response_model=list[HotelSearchResult],
    summary="Hotel Results",
    description=(
        "Public. Active properties with their lowest nightly rate and H3 geography "
        "(coordinates, city, nearest sold airport). With no parameters it returns the whole "
        "active list in id order — exactly as before — so the existing results page is "
        "unchanged; the optional parameters below are the server-side Smart Search, map "
        "viewport filter and pagination layered on top."
    ),
    responses={422: {"description": "A malformed search parameter (e.g. a bbox that is not four numbers)."}},
)
def list_hotels(
    q: str | None = Query(None, max_length=120, description="Free text: hotel, area or city."),
    destination_id: int | None = Query(None, ge=1, description="Filter to one destination (migration 0072)."),
    bbox: str | None = Query(
        None,
        description="Map viewport as 'min_lng,min_lat,max_lng,max_lat'. Excludes hotels without coordinates.",
    ),
    sort: str | None = Query(None, description="price_asc | price_desc | stars | rating. Anything else keeps id order."),
    limit: int | None = Query(None, ge=1, le=200, description="Page size. Omit for the whole (narrowed) list."),
    offset: int = Query(0, ge=0, description="Rows to skip; used with limit."),
    db: Session = Depends(get_db),
):
    parsed_bbox = _parse_bbox(bbox)
    return catalog.search_hotels(
        db, q=q, destination_id=destination_id, bbox=parsed_bbox,
        sort=sort, limit=limit, offset=offset,
    )


def _parse_bbox(raw: str | None) -> tuple[float, float, float, float] | None:
    """Validate and parse a 'min_lng,min_lat,max_lng,max_lat' viewport string.

    Rejected with 422 — never silently ignored — when it is not four numbers, when a
    coordinate is out of range, or when min >= max on either axis. A viewport the
    server cannot trust must fail loudly, not quietly return the wrong set of hotels.
    """
    if raw is None or raw.strip() == "":
        return None
    parts = raw.split(",")
    if len(parts) != 4:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "bbox must be four comma-separated numbers.")
    try:
        min_lng, min_lat, max_lng, max_lat = (float(p) for p in parts)
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "bbox values must be numbers.")
    if not (-180 <= min_lng <= 180 and -180 <= max_lng <= 180):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "bbox longitude out of range.")
    if not (-90 <= min_lat <= 90 and -90 <= max_lat <= 90):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "bbox latitude out of range.")
    if min_lng >= max_lng or min_lat >= max_lat:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "bbox min must be below max on both axes.")
    return (min_lng, min_lat, max_lng, max_lat)


@router.get(
    "/hotels/curated",
    response_model=CuratedResponse,
    summary="Curated For You — themed demo collections",
    description=(
        "Public. Themed collections (beachfront, luxury, family-friendly, weekend, budget, "
        "popular destinations) built from the ACTUAL hotel catalogue by transparent DEMO "
        "recommendation logic — each collection returns the rule it used in `logic`. Nothing "
        "here books or prices; the cards reuse the results-grid shape and link to the same "
        "detail page. Declared before `/hotels/{hotel_id}` so 'curated' is not read as an id."
    ),
)
def get_curated_hotels(db: Session = Depends(get_db)):
    collections = curated.build(db)
    return CuratedResponse(
        is_demo=True,
        count=len(collections),
        collections=[
            CuratedCollection(
                key=c["key"], label=c["label"], description=c["description"],
                logic=c["logic"], count=len(c["hotels"]),
                hotels=[HotelSearchResult.model_validate(h) for h in c["hotels"]],
            )
            for c in collections
        ],
    )


@router.get(
    "/hotels/search",
    dependencies=[Depends(registry.require_service_available("hotels"))],
    summary="Search hotels with the active supplier",
    description=(
        "Public. Returns ``{provider, currency, results}`` where ``results`` are rows in the "
        "SAME shape as ``/hotels`` (the shape ``normaliseHotel()`` reads), so a supplier result "
        "renders through the same grid/card path as a catalogue property.\n\n"
        "With ``HOTEL_SUPPLIER=catalogue`` (the default) this serves the database catalogue — "
        "identical rows to ``/hotels`` — so nothing the live site shows changes. With "
        "``HOTEL_SUPPLIER=mock`` it returns a deterministic supplier-shaped set for the destination "
        "(clearly marked ``provider=mock``). With ``HOTEL_SUPPLIER=tbo`` it runs the live adapter. "
        "Query params: ``destination`` (city), ``check_in``/``check_out`` (YYYY-MM-DD), ``adults``, "
        "``children``, ``rooms``."
    ),
)
def search_hotels(request: Request, db: Session = Depends(get_db)):
    """Thin HTTP wrapper over ``hotel_supplier_service.search_site_hotels``.

    The catalogue branch is served here (it needs the DB session); mock/TBO are
    delegated to the service, whose failure modes are mapped onto HTTP — a
    missing credential is a 503, a supplier refusal a 502, a timeout a 504.
    """
    if hotel_supplier.active_provider() == hotel_supplier.CATALOGUE:
        rows = catalog.list_hotels(db)
        results = [HotelSearchResult.model_validate(r).model_dump() for r in rows]
        return {"provider": hotel_supplier.CATALOGUE, "currency": "INR", "results": results}
    params = dict(request.query_params)
    try:
        return hotel_supplier.search_site_hotels(params)
    except TBONotConfigured as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    except TBOTimeout as exc:
        raise HTTPException(status.HTTP_504_GATEWAY_TIMEOUT, str(exc))
    except (TBOAPIError, TBOTransportError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc))


@router.get(
    "/hotels/addons",
    summary="Hotel add-on catalogue",
    description="Public. Breakfast, airport pickup, late checkout and travel insurance.",
)
def get_hotel_addons():
    return catalog.addons()


@router.get(
    "/hotels/rooms",
    summary="Room options for a property",
    description=(
        "Public. The room tiers ``booking-data.js``'s local generator used to invent from a "
        "hotel's nightly rate — this is the seam it already named "
        "(``BookingData.config.endpoints.rooms``), now answered for real. Shaped to match that "
        "generator's own fields exactly, so the Room Selection step needed no changes to read it."
    ),
    responses={404: {"description": "No such hotel."}},
)
def get_hotel_rooms(
    hotel: int = Query(..., description="The hotel's id."),
    check_in: dt.date | None = Query(None, description="Stay start (YYYY-MM-DD) for real availability."),
    check_out: dt.date | None = Query(None, description="Stay end, exclusive (YYYY-MM-DD)."),
    db: Session = Depends(get_db),
):
    property_ = catalog.get_hotel(db, hotel)
    if property_ is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hotel not found.")
    # When the stay dates are given, ``left`` is the REAL date-based availability
    # for the whole stay (H2 Phase 1); without them it falls back to the room's
    # static stock, exactly as before — so every existing caller is unchanged.
    dated = bool(check_in and check_out and check_out > check_in)
    return [
        {
            "id": str(r.customer_hotel_room_id),
            "name": r.name,
            "beds": r.bed_type,
            "size": r.size_label,
            "price": float(r.base_price_per_night),
            "maxGuests": r.max_guests,
            "perks": list(r.perks or []),
            "left": (inventory.available_for_stay(db, r, check_in, check_out)
                     if dated else r.total_inventory),
            "mealPlan": r.meal_plan,
            "cancellationPolicy": r.cancellation_policy,
            "description": r.description,
            # Structured room attributes (0105): the Room Selection step shows
            # the view and room-level amenities. Empty/None on rooms that
            # predate them, which the renderer treats as "not shown".
            "view": r.room_view,
            "roomAmenities": list(r.room_amenities or []),
        }
        for r in property_.rooms
    ]


@router.get(
    "/hotels/availability",
    summary="Date-based room availability for a stay",
    description=(
        "Public. How many of each room type can be booked for the WHOLE stay "
        "(the minimum across its nights; check-out is exclusive). This is the "
        "authoritative read the Room Selection step uses to show scarcity and to "
        "stop a sold-out room being chosen; the booking call re-checks it under a "
        "lock, so a room can still turn out to be gone at the moment of booking."
    ),
    responses={
        404: {"description": "No such hotel."},
        400: {"description": "Check-out is not after check-in."},
    },
)
def get_hotel_availability(
    hotel: int = Query(..., description="The hotel's id."),
    check_in: dt.date = Query(..., description="Stay start (YYYY-MM-DD)."),
    check_out: dt.date = Query(..., description="Stay end, exclusive (YYYY-MM-DD)."),
    db: Session = Depends(get_db),
):
    property_ = catalog.get_hotel(db, hotel)
    if property_ is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hotel not found.")
    if check_out <= check_in:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Check-out must be at least one night after check-in.",
        )
    out = []
    for r in property_.rooms:
        if not r.is_active:
            continue
        avail = inventory.available_for_stay(db, r, check_in, check_out)
        out.append({
            "room_id": r.customer_hotel_room_id,
            "available": avail,
            "sold_out": avail <= 0,
        })
    return out


@router.get(
    "/hotels/{hotel_id}",
    response_model=HotelDetail,
    summary="Hotel Details",
    description="Public. Images, description, amenities, policies and every room option.",
    responses={404: {"description": "No such hotel."}},
)
def get_hotel(hotel_id: int, db: Session = Depends(get_db)):
    hotel = catalog.get_hotel(db, hotel_id)
    if hotel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hotel not found.")
    return hotel


@router.get(
    "/hotels/{hotel_id}/experiences",
    response_model=HotelExperiencesResponse,
    summary="Activities & Experiences near this stay (DEMO)",
    description=(
        "Public. Destination-level demo activities (sightseeing, city, adventure, spa, "
        "attractions, family) for the hotel's city, grouped by category. Every item is "
        "demo content with an indicative price — never a bookable quote. A known hotel "
        "with no seeded content returns an empty, well-formed block."
    ),
    responses={404: {"description": "No such hotel."}},
)
def get_hotel_experiences(hotel_id: int, db: Session = Depends(get_db)):
    hotel, rows = experiences.list_for_hotel(db, hotel_id)
    if hotel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hotel not found.")
    return HotelExperiencesResponse(
        city=hotel.city,
        is_demo=any(r.is_demo for r in rows) if rows else True,
        count=len(rows),
        groups=experiences.group(rows),
    )


@router.get(
    "/hotels/{hotel_id}/videos",
    response_model=HotelVideosResponse,
    summary="Gallery videos for this stay (DEMO)",
    description=(
        "Public. Clearly-marked demo gallery clips for the hotel's destination — "
        "locally stored sample footage, never presented as the property's own video. "
        "A known hotel with no clips returns an empty, well-formed block."
    ),
    responses={404: {"description": "No such hotel."}},
)
def get_hotel_videos(hotel_id: int, db: Session = Depends(get_db)):
    hotel, rows = videos.list_for_hotel(db, hotel_id)
    if hotel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hotel not found.")
    return HotelVideosResponse(
        city=hotel.city,
        is_demo=any(r.is_demo for r in rows) if rows else True,
        count=len(rows),
        videos=rows,
    )


@router.get(
    "/hotels/{hotel_id}/travel-tips",
    response_model=HotelTravelTipsResponse,
    summary="Travel tips for this stay's destination (DEMO)",
    description=(
        "Public. Destination-level demo travel guidance for the hotel's city — overview, "
        "when to visit, getting around, nearby places and practical pointers. Structured "
        "demo editorial content to verify before travelling, never a booking, price or "
        "guarantee. A known hotel whose destination has no tips returns a well-formed empty block."
    ),
    responses={404: {"description": "No such hotel."}},
)
def get_hotel_travel_tips(hotel_id: int, db: Session = Depends(get_db)):
    hotel, tip = travel_tips.get_for_hotel(db, hotel_id)
    if hotel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hotel not found.")
    return HotelTravelTipsResponse(
        city=hotel.city,
        is_demo=tip.is_demo if tip is not None else True,
        has_tips=tip is not None,
        tips=TravelTipOut.model_validate(tip) if tip is not None else None,
    )


# ---------------------------------------------------------------------------
# Pricing
# ---------------------------------------------------------------------------
@router.post(
    "/hotel-bookings/quote",
    response_model=HotelQuoteResponse,
    summary="Price a stay in progress",
    description=(
        "Public. Recomputes the whole fare from the choices sent: the room, the dates, the party, "
        "add-ons, a coupon. The request carries no prices — this is what the Fare Summary re-reads "
        "on every change, and the same code path prices the real booking."
    ),
)
def quote_hotel_booking(payload: HotelQuoteRequest, db: Session = Depends(get_db)):
    # Priced through the booking service, NOT by resolving a room here: this
    # route used to do its own lookup and its own checks, which is how it came
    # to ignore `room_ids` and quote two of the first room for a stay that
    # mixes types. One function now answers both the quote and the booking.
    try:
        return bookings.quote_stay(
            db,
            payload.stay.model_dump(),
            [a.model_dump() for a in payload.addons],
            payload.coupon_code,
        )
    except bookings.HotelBookingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Bookings
# ---------------------------------------------------------------------------
@router.post(
    "/hotel-bookings",
    dependencies=[Depends(registry.require_service_available("hotels"))],
    response_model=HotelBookingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a hotel booking",
    description=(
        "Requires a customer session. Re-prices everything server-side and writes the booking, "
        "its guests and its add-ons.\n\n"
        "`booking_ref` (`JPH000123`) is this platform's own reference, from its own sequence — "
        "distinct from a flight's `JPB` series. `status` is `pending`: no payment gateway is "
        "integrated, so nothing has been charged yet."
    ),
    responses={400: {"description": "A validation, pricing or availability problem, named."}},
)
def create_hotel_booking(
    request: Request,
    payload: HotelBookingCreate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        booking = bookings.create_booking(db, customer, payload.model_dump())
    except bookings.HotelBookingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    customer_audit_service.log(
        db, customer, "Hotel booking created", module="Bookings",
        description=f"{booking.booking_ref} — {booking.hotel_name}",
        meta=activity_service.request_context(request),
    )
    acct.notify(
        db, customer.customer_id, "booking_created",
        title="Booking confirmed",
        message=f"Your stay at {booking.hotel_name} ({booking.booking_ref}) has been recorded.",
        related_ref=booking.booking_ref,
    )
    db.commit()
    db.refresh(booking)
    return booking


@router.get(
    "/hotel-bookings",
    response_model=list[HotelBookingResponse],
    summary="My hotel bookings",
    description="Requires a customer session. This customer's hotel bookings, newest first.",
)
def list_hotel_bookings(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    return bookings.list_for_customer(db, customer)


@router.get(
    "/hotel-bookings/{booking_ref}",
    response_model=HotelBookingResponse,
    summary="One hotel booking",
    description="Requires a customer session. Scoped to the owner.",
    responses={404: {"description": "No such booking for this customer."}},
)
def get_hotel_booking(
    booking_ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    booking = bookings.get_owned(db, customer, booking_ref)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.")
    return booking


@router.post(
    "/hotel-bookings/{booking_ref}/pay",
    response_model=HotelBookingResponse,
    summary="Record a payment attempt",
    description=(
        "Requires a customer session. No payment gateway is integrated for hotels, so "
        "the attempt is recorded as `pending` and nothing is charged — the same "
        "honesty as the flight path.\n\n"
        "Tour packages have an online gateway at "
        "`POST /customer/package-bookings/{ref}/checkout`. This endpoint is not it, "
        "and never captures a payment or confirms a booking."
    ),
)
def pay_hotel_booking(
    request: Request,
    booking_ref: str,
    payload: HotelPaymentRequest,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    booking = bookings.get_owned(db, customer, booking_ref)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.")
    try:
        bookings.record_payment(db, booking, payload.method)
    except bookings.HotelBookingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    customer_audit_service.log(
        db, customer, "Hotel payment attempted", module="Bookings",
        description=f"{booking.booking_ref} via {payload.method}",
        meta=activity_service.request_context(request),
    )
    acct.notify(
        db, customer.customer_id, "booking_payment",
        title="Payment recorded",
        message=f"A payment attempt via {payload.method} was recorded on {booking.booking_ref}.",
        related_ref=booking.booking_ref,
    )
    db.commit()
    db.refresh(booking)
    return booking


@router.post(
    "/hotel-bookings/{booking_ref}/cancel",
    response_model=HotelBookingResponse,
    summary="Cancel a hotel booking",
    description="Requires a customer session. Marks the booking cancelled and stamps `cancelled_at`.",
    responses={400: {"description": "Already cancelled, or completed."}},
)
def cancel_hotel_booking(
    request: Request,
    booking_ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    """Cancellation only — does NOT initiate a payment-gateway refund."""
    booking = bookings.get_owned(db, customer, booking_ref)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.")
    try:
        bookings.cancel(db, booking)
    except bookings.HotelBookingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    customer_audit_service.log(
        db, customer, "Hotel booking cancelled", module="Bookings",
        description=booking.booking_ref,
        meta=activity_service.request_context(request),
    )
    acct.notify(
        db, customer.customer_id, "booking_cancelled",
        title="Booking cancelled",
        message=f"{booking.booking_ref} has been cancelled.",
        related_ref=booking.booking_ref,
    )
    db.commit()
    db.refresh(booking)
    return booking

# ---------------------------------------------------------------------------
# Taking a real payment for a hotel booking.
#
# These mirror the package endpoints in customer_package_bookings.py. The
# CustomerPaymentStatus import is local to keep this block self-contained.
# ---------------------------------------------------------------------------
@router.post(
    "/hotel-bookings/{booking_ref}/checkout",
    response_model=HotelCheckoutResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Open a payment checkout for a hotel booking",
    description=(
        "Requires a customer session, and the booking must belong to it.\n\n"
        "**This takes no money.** It asks the provider to open an order for the "
        "amount held on the booking row, records the order id against a "
        "`pending` payment, and returns what the browser needs to display the "
        "provider's own checkout. The booking is not touched.\n\n"
        "**The amount is never read from the request.** There is no field for "
        "one. Every rupee comes from the booking the server priced at creation."
    ),
    responses={
        400: {"description": "Cancelled, already paid, or a bad idempotency key."},
        404: {"description": "No such booking for this customer."},
        503: {"description": "No payment provider is configured, or it is unreachable."},
    },
)
def start_hotel_checkout(
    request: Request,
    booking_ref: str,
    payload: HotelCheckoutRequest,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    from app.models_customer import CustomerPaymentStatus

    booking = bookings.get_owned(db, customer, booking_ref)
    if booking is None:
        # 404 not 403: booking references are sequential and therefore
        # guessable, and a 403 would confirm that one exists.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.")

    try:
        payment, session = bookings.start_checkout(
            db, customer, booking, idempotency_key=payload.idempotency_key,
        )
    except payment_providers.PaymentNotConfigured as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.customer_message,
        ) from exc
    except payment_providers.PaymentProviderError as exc:
        logger.warning(
            "Hotel checkout could not be opened for %s: %s", booking.booking_ref, exc,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.customer_message,
        ) from exc
    except bookings.HotelBookingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    customer_audit_service.log(
        db, customer, "Payment checkout opened", module="Bookings",
        description=(
            f"{booking.booking_ref} via {session.provider} order {session.order_id} "
            f"for {payment.currency} {payment.amount}"
        ),
        meta=activity_service.request_context(request),
    )
    db.commit()

    return HotelCheckoutResponse(
        provider=session.provider,
        order_id=session.order_id,
        amount=session.amount_minor,
        currency=session.currency,
        key_id=session.publishable_key,
        booking_ref=booking.booking_ref,
        options=dict(session.options),
        redirect_url=session.redirect_url,
        # Always pending here. Said explicitly rather than read off the row so
        # that a future change to the row cannot make this endpoint start
        # reporting a success it has no business reporting.
        payment_status=CustomerPaymentStatus.PENDING.value,
    )


@router.post(
    "/hotel-bookings/{booking_ref}/reconcile",
    response_model=HotelReconcileResponse,
    summary="Ask the provider where this hotel booking's payment actually stands",
    description=(
        "Requires a customer session. **Asks the provider**, over an "
        "authenticated server-side channel, and applies the answer through the "
        "same verifier the webhook uses. Nothing the browser sends decides "
        "anything.\n\n"
        "This is what lets a payment finish where no webhook can arrive."
    ),
    responses={
        404: {"description": "No such booking for this customer."},
        503: {"description": "No payment provider is configured."},
    },
)
def reconcile_hotel_payment(
    request: Request,
    booking_ref: str,
    payload: HotelReconcileRequest,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    # Local import, matching the checkout handler above: keeps this block
    # self-contained and the status comparison below readable.
    from app.models_customer import CustomerPaymentStatus

    booking = bookings.get_owned(db, customer, booking_ref)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.")

    payment = bookings.reconcilable_payment(db, booking)
    if payment is None:
        # No checkout was ever opened. Not an error: it is what a booking looks
        # like before anyone has pressed Pay Now, and the honest answer is the
        # booking's own status rather than a 4xx.
        return HotelReconcileResponse(
            booking_ref=booking.booking_ref,
            booking_status=booking.status,
            payment_status=None,
            captured=False,
            code="no_payment",
            retryable=False,
        )

    # ---- the handler's signature, when the browser still has it -----------
    # CORROBORATION, NOT AUTHORISATION. A valid signature does not capture
    # anything and an absent one does not block anything; the provider read
    # below is what settles the payment either way.
    #
    # The order id compared is OURS, off the payment row. Verifying against the
    # order id returned by the checkout proves nothing, because an attacker
    # supplies both halves.
    if payload.signature and payload.provider_payment_id:
        try:
            adapter = payment_providers.get_provider_named(payment.provider or "")
            verify_sig = getattr(adapter, "verify_checkout_signature", None)
            if callable(verify_sig) and payment.provider_order_id:
                if not verify_sig(
                    order_id=payment.provider_order_id,
                    payment_id=payload.provider_payment_id,
                    signature=payload.signature,
                ):
                    logger.warning(
                        "Checkout signature did not match for %s (order %s). "
                        "Verifying against the provider anyway; the provider "
                        "read is what decides.",
                        booking.booking_ref, payment.provider_order_id,
                    )
        except payment_providers.PaymentProviderError:
            # Not configured, or a different provider. The verifier below
            # reports that properly; nothing to add here.
            pass

    # ---- the authoritative path -------------------------------------------
    result = verify_hotel.verify_and_capture(
        db, payment.customer_hotel_booking_payment_id,
    )

    if result.captured_now or result.booking_confirmed_now:
        # Audited only when something actually MOVED. A poller calling this
        # every two seconds must not write an audit row every two seconds.
        customer_audit_service.log(
            db, customer, "Payment reconciled", module="Bookings",
            description=(
                f"{booking.booking_ref}: {result.code} "
                f"(payment {payment.customer_hotel_booking_payment_id}, "
                f"captured={result.captured_now}, "
                f"confirmed={result.booking_confirmed_now})"
            ),
            meta=activity_service.request_context(request),
        )

    db.commit()
    db.refresh(booking)
    db.refresh(payment)

    return HotelReconcileResponse(
        booking_ref=booking.booking_ref,
        booking_status=booking.status,
        payment_status=payment.status,
        captured=result.captured_now,
        code=result.code,
        retryable=result.disposition == verify_hotel.RETRYABLE,
        # The authoritative figure, straight off the reconciled payment row.
        amount=float(payment.amount) if payment.amount is not None else None,
        currency=payment.currency,
        # The gateway order id, but ONLY once the payment is captured — only
        # after the verifier above confirmed this money against this booking.
        # Gating on the captured status keeps the reference from leaking for a
        # pending/failed/cancelled payment, which carries it on the row too.
        gateway_order_id=(
            payment.provider_order_id
            if payment.status == CustomerPaymentStatus.CAPTURED.value
            else None
        ),
    )


@router.post(
    "/hotel-bookings/{booking_ref}/resend-confirmation",
    summary="Resend my hotel booking confirmation (email/SMS)",
    description=(
        "Requires a customer session. Re-queues the confirmation for a hotel booking the caller "
        "OWNS and that is confirmed; the best-effort sweep delivers it. Rate-limited. 404 for a "
        "reference that is not this customer's; 409 if the booking is not confirmed yet."
    ),
    responses={404: {"description": "Booking not found."},
               409: {"description": "Booking is not confirmed."}},
)
@limiter.limit("5/hour")
def resend_hotel_confirmation(
    request: Request,
    booking_ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    booking = bookings.get_owned(db, customer, booking_ref)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.")
    if booking.status not in (CustomerBookingStatus.CONFIRMED.value, CustomerBookingStatus.COMPLETED.value):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This booking is not confirmed yet, so there is no confirmation to resend.",
        )
    rows = booking_confirmation_service.resend(db, booking, "hotel")
    customer_audit_service.log(
        db, customer, "Booking confirmation resend requested", module="Bookings",
        description=f"{booking.booking_ref} confirmation re-queued ({len(rows)} channel(s))",
        meta=activity_service.request_context(request),
    )
    db.commit()
    return {"booking_ref": booking.booking_ref, "queued": len(rows),
            "channels": sorted({r.channel for r in rows})}
