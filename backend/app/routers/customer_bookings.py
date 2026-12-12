"""Customer flight bookings — ``/api/customer/bookings/*`` and the catalogue.

The booking flow's server side, in the order the customer meets it:

    GET  /api/customer/flights/seatmap   the aircraft (step 2)
    GET  /api/customer/addons            baggage, meals, services (step 3)
    POST /api/customer/bookings/quote    the fare, recomputed (every step)
    POST /api/customer/coupons/validate  a coupon, checked (step 4)
    POST /api/customer/bookings          the booking (step 5)
    POST /api/customer/bookings/{ref}/pay a payment attempt (step 5)
    GET  /api/customer/bookings          My Bookings (step 6 and after)

The catalogue routes are deliberately open to signed-out visitors — a seat map
is not private and browsing one before signing in is normal. Everything that
touches a booking requires a session.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

import logging
import datetime as dt

from app.auth.customer_deps import get_current_customer
from app.auth.rate_limit import limiter
from app.database.session import get_db
from app.models_customer import Customer, CustomerBookingStatus
from app.services import booking_confirmation_service
from app.schemas.customer_booking import (
    FlightCheckoutRequest,
    FlightCheckoutResponse,
    FlightReconcileRequest,
    FlightReconcileResponse,
    BookingCreate,
    MultiSegmentBookingCreate,
    CouponOffer,
    BookingResponse,
    CouponValidateRequest,
    CouponValidateResponse,
    PaymentRequest,
    QuoteRequest,
    QuoteResponse,
)
from app.services import activity_service, customer_audit_service
from app.services import customer_account_service as acct
from app.services import customer_booking_service as bookings
from app.services import customer_invoice_service
from app.services import flight_fare_calendar_service as fare_calendar_service
from app.services import price_lock_service
from app.services import payment_verification_flight_service as verify_flight
from app.services import payments as payment_providers
from app.services import customer_catalog_service as catalog
from app.services import customer_pricing_service as pricing
from app.services import customer_markup_service as markup
from app.services import flight_supplier_service as flight_supplier
from app.services import flight_cancellation_policy
from app.services import service_registry_service as registry
from app.schemas.customer_cancellation import CancellationQuote
from app.integrations.tbo.exceptions import (
    TBOAPIError,
    TBONotConfigured,
    TBOPriceChanged,
    TBOTimeout,
    TBOTransportError,
)
from app.services import hotel_supplier_service

router = APIRouter(prefix="/api/customer", tags=["customer-bookings"])

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Catalogue — what can be added to a flight, and what it costs.
# ---------------------------------------------------------------------------
@router.get(
    "/flights/search",
    dependencies=[Depends(registry.require_service_available("flights"))],
    summary="Search flights with the active supplier",
    description=(
        "Public. Returns ``{provider, currency, results}`` where ``results`` are internal "
        "flight objects.\n\n"
        "With ``FLIGHT_SUPPLIER=demo`` (the default) flights are served client-side from the "
        "sample set and this route returns an empty envelope. With ``FLIGHT_SUPPLIER=tbo`` it "
        "searches TBO and normalises the offers. ``currency`` is the supplier's own "
        "currency, surfaced without any assumption of INR."
    ),
)
def search_flights(request: Request):
    """Thin HTTP wrapper over ``flight_supplier_service.search_flights``.

    The service owns provider selection and normalisation; this only maps the
    supplier's failure modes onto HTTP. A missing/again-only-test token is a
    503 (misconfiguration), a supplier refusal a 502, a timeout a 504.
    """
    params = dict(request.query_params)
    try:
        return flight_supplier.search_flights(params)
    except TBONotConfigured as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    except TBOTimeout as exc:
        raise HTTPException(status.HTTP_504_GATEWAY_TIMEOUT, str(exc))
    except (TBOAPIError, TBOTransportError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc))


@router.get(
    "/suppliers",
    summary="Which supplier is serving flights and hotels",
    description=(
        "Public. Returns ``{flights, hotels}`` naming the ACTIVE provider for each product "
        "(``demo``/``tbo``/``mock`` for flights; ``catalogue``/``tbo``/``mock`` for "
        "hotels). The frontend reads this once to decide whether to call a live supplier search "
        "or fall back to its sample/catalogue path. Only the provider NAME is exposed — never a "
        "credential, token or host — so it is safe for an unauthenticated page."
    ),
)
def get_active_suppliers():
    return {
        "flights": flight_supplier.active_provider(),
        "hotels": hotel_supplier_service.active_provider(),
    }


@router.get(
    "/flights/fare-calendar",
    dependencies=[Depends(registry.require_service_available("flights"))],
    summary="Lowest fare per nearby date (flexible-date / fare calendar)",
    description=(
        "Phase 4. Returns the lowest ACTUAL fare for each date in a window around "
        "``date`` (``span`` days either side, default 3). Each date is searched "
        "independently through the active supplier; a date with no flights is "
        "``available:false`` and a failed date carries ``status:error|timeout`` "
        "(``partial:true``). No price is ever copied between dates or invented. "
        "Live-supplier gated: under the demo provider (the default) the response is "
        "``supported:false`` with a message, because the demo supplier cannot price a "
        "date range. The UI enables itself when a configured supplier is active."
    ),
)
def flight_fare_calendar(request: Request):
    """Thin HTTP wrapper over ``flight_fare_calendar_service.fare_calendar``."""
    params = dict(request.query_params)
    date_raw = params.get("date") or params.get("departure_date")
    if not date_raw:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "a departure 'date' is required")
    try:
        center = dt.date.fromisoformat(date_raw)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "date must be ISO yyyy-mm-dd")
    return_date = None
    if params.get("return_date"):
        try:
            return_date = dt.date.fromisoformat(params["return_date"])
        except ValueError:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "return_date must be ISO yyyy-mm-dd")
    try:
        span = int(params.get("span", fare_calendar_service.DEFAULT_SPAN_DAYS))
    except (TypeError, ValueError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "span must be an integer")
    try:
        return fare_calendar_service.fare_calendar(
            params, center_date=center, span_days=span,
            trip_type=params.get("trip_type") or "one_way", return_date=return_date,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))


@router.get(
    "/flights/seatmap",
    summary="Seat map for a flight",
    description=(
        "Public. The cabin layout, which seats are taken and what each one costs.\n\n"
        "Prices come from here, not from the browser: the booking path re-reads this map when "
        "it prices a booking, so a seat cannot be bought for a number the client made up."
    ),
)
def get_seat_map(
    flight_key: str = Query(..., description="The itinerary's id — seeds the cabin, so the same flight always shows the same seats."),
    rows: int = Query(catalog.DEFAULT_ROWS, ge=10, le=60),
):
    return catalog.seat_map(flight_key, rows)


def _require_tbo_offers():
    """Fare rules / revalidation / SSR are live-supplier features. Under the demo
    provider there is no offer to ask about, so refuse clearly (404) rather than
    pretend. Returns nothing; raises on the demo/unknown provider."""
    if flight_supplier.active_provider() == flight_supplier.DEMO:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Fare rules, revalidation and seat/meal/baggage come from the live "
            "supplier; the demo provider serves none.",
        )


def _map_tbo_http(exc: Exception) -> HTTPException:
    if isinstance(exc, TBOPriceChanged):
        # 409: the offer is still valid but the price moved; the client re-quotes.
        return HTTPException(status.HTTP_409_CONFLICT, "The supplier price has changed.")
    if isinstance(exc, TBONotConfigured):
        return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))
    if isinstance(exc, TBOTimeout):
        return HTTPException(status.HTTP_504_GATEWAY_TIMEOUT, str(exc))
    if isinstance(exc, (TBOAPIError, TBOTransportError)):
        return HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    raise exc


@router.get(
    "/flights/fare-rules",
    dependencies=[Depends(registry.require_service_available("flights"))],
    summary="Airline fare rules for a selected offer (TBO FareRule)",
    description=(
        "Public. Returns the supplier's fare-rule text VERBATIM for a selected offer "
        "handle (``offer_id`` = ``\"<TraceId>|<ResultIndex>\"`` from search). These are "
        "the airline's own rules, never this platform's promise. Live supplier only — the "
        "demo provider returns 404."
    ),
)
def get_fare_rules(offer_id: str = Query(..., description="The offer handle from search.")):
    _require_tbo_offers()
    try:
        return flight_supplier.fare_rules(offer_id)
    except (TBONotConfigured, TBOTimeout, TBOAPIError, TBOTransportError, ValueError) as exc:
        raise _map_tbo_http(exc)


@router.get(
    "/flights/revalidate",
    dependencies=[Depends(registry.require_service_available("flights"))],
    summary="Re-price a selected offer before booking (TBO FareQuote)",
    description=(
        "Public. Re-prices a selected offer against live inventory and returns the bookable "
        "fare and its requirement flags (LCC, refundable, PAN/passport/GST). If "
        "``shown_amount`` is given and the price has moved, returns 409 so the client re-quotes "
        "— a booking is never taken at a price the customer did not see. Live supplier only.\n\n"
        "**Note:** the figures here are the SUPPLIER's own (OfferedFare). What the customer is "
        "charged is still priced separately — the FareQuote-based pricing (B5) and the selling "
        "basis (B8) are a pending TBO/finance decision."
    ),
)
def revalidate_offer(
    offer_id: str = Query(..., description="The offer handle from search."),
    shown_amount: str | None = Query(None, description="The amount last shown, to detect a change."),
):
    _require_tbo_offers()
    from app.services import tbo_flight_booking_service as tbo
    try:
        opt = tbo.fare_quote(offer_id, shown_amount=shown_amount)
    except (TBOPriceChanged, TBONotConfigured, TBOTimeout, TBOAPIError, TBOTransportError, ValueError) as exc:
        raise _map_tbo_http(exc)
    return {
        "offer_id": opt.offer_handle,
        "currency": opt.currency,
        "base_fare": opt.base_fare,
        "taxes": opt.taxes,
        "total": opt.total,
        "is_lcc": opt.is_lcc,
        "is_refundable": opt.is_refundable,
        "is_price_changed": opt.is_price_changed,
        "pan_required_at_book": opt.pan_required_at_book,
        "passport_required_at_book": opt.passport_required_at_book,
        "passport_required_at_ticket": opt.passport_required_at_ticket,
        "gst_mandatory": opt.gst_mandatory,
        "last_ticket_date": opt.last_ticket_date,
    }


@router.get(
    "/flights/ancillaries",
    dependencies=[Depends(registry.require_service_available("flights"))],
    summary="Seats, meals and baggage for a selected offer (TBO SSR)",
    description=(
        "Public. Returns ``{seats, meals, baggage, unsupported}`` for a selected offer handle. "
        "A group TBO does not return comes back EMPTY and is named in ``unsupported`` so the UI "
        "can say 'not offered on this flight' rather than invent choices. The chosen seats/meals/"
        "baggage are sent at ticketing, not here. Live supplier only; the demo seat map stays at "
        "``GET /flights/seatmap``."
    ),
)
def get_ancillaries(offer_id: str = Query(..., description="The offer handle from search.")):
    _require_tbo_offers()
    try:
        return flight_supplier.seat_map(offer_id)
    except (TBONotConfigured, TBOTimeout, TBOAPIError, TBOTransportError, ValueError) as exc:
        raise _map_tbo_http(exc)


@router.get(
    "/addons",
    summary="Add-on catalogue",
    description=(
        "Public. Baggage, meals and services available on a product, with the allowance already "
        "included in the fare listed separately so a traveller can see what they have before "
        "being sold more of it."
    ),
)
def get_addons(product_type: str = Query("flight")):
    return catalog.addons(product_type)


@router.get(
    "/reference",
    summary="Reference lists for the traveller form",
    description="Public. Titles, genders, nationalities, cabin classes and frequent-flyer airlines.",
)
def get_reference():
    return catalog.reference_lists()


@router.get(
    "/payment-methods",
    summary="Supported payment methods",
    description=(
        "Public. Lists the methods the **legacy** payment step offers, and always "
        "reports `gateway_configured: false` — that flow records an attempt and "
        "moves no money, for every product including tour packages.\n\n"
        "**This is not the online gateway.** Tour packages take real payments "
        "through `GET /customer/payments/config` and "
        "`POST /customer/package-bookings/{ref}/checkout`, which report their own "
        "configuration separately. Flights and hotels have no gateway, so for "
        "those two this is the whole story. See `POST /bookings/{ref}/pay`."
    ),
)
def get_payment_methods():
    return {"gateway_configured": False, "methods": bookings.PAYMENT_METHODS}


# ---------------------------------------------------------------------------
# Pricing
# ---------------------------------------------------------------------------
@router.post(
    "/bookings/quote",
    response_model=QuoteResponse,
    summary="Price a booking in progress",
    description=(
        "Public — a fare is quotable before signing in. Recomputes the whole fare from the "
        "choices sent: flight, cabin, party, seats, add-ons, coupon.\n\n"
        "**The request carries no prices.** This is what the Fare Summary re-reads whenever a "
        "seat or an add-on changes, and it is the same code path that prices the real booking, "
        "so the reviewed total and the charged total cannot drift apart.\n\n"
        "A coupon that does not apply comes back in `coupon_error` with the fare still priced — "
        "the customer needs to see the fare while they fix the code."
    ),
)
def quote_booking(payload: QuoteRequest, db: Session = Depends(get_db)):
    try:
        result = pricing.quote(
            db,
            flight_key=payload.flight.flight_key,
            flight_number=payload.flight.flight_number,
            duration_minutes=payload.flight.duration_minutes,
            cabin=payload.flight.cabin_class,
            passenger_types=payload.passenger_types,
            seat_selections=[s.model_dump() for s in payload.seats],
            addon_selections=[a.model_dump() for a in payload.addons],
            coupon_code=payload.coupon_code,
            is_international=payload.flight.is_international,
        )
    except pricing.PricingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return result


@router.get(
    "/coupons",
    response_model=list[CouponOffer],
    summary="Coupons available for a product",
    description=(
        "Public. The active coupons that could apply to this product — what the booking form's "
        "**View available coupons** panel lists.\n\n"
        "Listing is not the same as applying: what a code is actually worth depends on the fare, "
        "the party and whether the route is international, so the panel offers a code to try and "
        "`POST /coupons/validate` is what prices it."
    ),
)
def list_coupons(product_type: str = Query("flight"), db: Session = Depends(get_db)):
    return pricing.available_coupons(db, product_type=product_type)


@router.get(
    "/pricing/config",
    summary="Live markup + festival pricing config",
    description=(
        "Public. The active per-service supplier markup and any running festival discount, so "
        "the site can price a listing card the SAME way the server prices its quote — a card and "
        "its checkout never disagree. Empty config means no markup and no discount."
    ),
)
def pricing_config(db: Session = Depends(get_db)):
    return markup.config_snapshot(db)


@router.post(
    "/coupons/validate",
    response_model=CouponValidateResponse,
    summary="Check a coupon against a fare",
    description=(
        "Public. Resolves a code against the coupon table and returns what it is actually worth "
        "on this fare — discounts are looked up, never invented. An unknown and an inactive code "
        "give the same answer, so the table cannot be enumerated."
    ),
)
def validate_coupon(payload: CouponValidateRequest, db: Session = Depends(get_db)):
    base_fare, _ = pricing.flight_fare(
        payload.flight.flight_number, payload.flight.duration_minutes
    )
    mult = pricing.cabin_multiplier(payload.flight.cabin_class)
    paying = max(1, len([t for t in payload.passenger_types if t != "infant"]))
    supplier_base = pricing._money(base_fare * mult * paying)
    # The coupon is checked against the fare the customer actually pays — after
    # the supplier markup and any festival discount — exactly as quote() does.
    amount = markup.apply(db, service="flight", base=supplier_base)["final"]

    try:
        discount, coupon = pricing.validate_coupon(
            db, payload.code, product_type="flight",
            is_international=payload.flight.is_international, amount=amount,
            airline=pricing.flight_carrier(payload.flight.flight_number),
        )
    except pricing.PricingError as exc:
        return CouponValidateResponse(
            code=payload.code.strip().upper(), title="", discount=0,
            applies=False, message=str(exc),
        )
    return CouponValidateResponse(
        code=coupon.code, title=coupon.title, description=coupon.description,
        discount=discount, applies=True,
        message=f"{coupon.code} applied — you save ₹{discount:,.0f}.",
    )


# ---------------------------------------------------------------------------
# Bookings
# ---------------------------------------------------------------------------
@router.post(
    "/bookings",
    dependencies=[Depends(registry.require_service_available("flights"))],
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a booking",
    description=(
        "Requires a customer session. Re-prices everything server-side and writes the booking, "
        "its passengers and its add-ons.\n\n"
        "**What comes back is real and what does not is null.** `booking_ref` (`JPB000123`) is "
        "this platform's own reference, from a sequence, unique by index. `pnr` is `null`: a PNR "
        "is issued by an airline through a GDS and there is no airline integration here, so "
        "returning a made-up one would give the traveller a code that fails at a check-in desk. "
        "`status` is `pending` for the same reason — nothing has been ticketed and no money has "
        "moved.\n\n"
        "Passport rules are enforced here, not just in the form: required for international "
        "travel, and valid for six months **from the travel date**."
    ),
    responses={400: {"description": "A validation, pricing or availability problem, named."}},
)
def create_booking(
    request: Request,
    payload: BookingCreate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        booking = bookings.create_booking(db, customer, payload.model_dump())
    except bookings.BookingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    customer_audit_service.log(
        db, customer, "Booking created", module="Bookings",
        description=f"{booking.booking_ref} — {booking.airline} {booking.flight_number}",
        meta=activity_service.request_context(request),
    )
    acct.notify(
        db, customer.customer_id, "booking_created",
        title="Booking confirmed",
        message=f"Your {booking.airline} {booking.flight_number} booking "
                f"({booking.booking_ref}) has been recorded.",
        related_ref=booking.booking_ref,
    )
    db.commit()
    db.refresh(booking)
    return booking


@router.post(
    "/bookings/multi-segment",
    dependencies=[Depends(registry.require_service_available("flights"))],
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a round-trip or multi-city booking",
    description=(
        "Requires a customer session. Creates ONE booking that owns one or more "
        "flight segments — a round trip is two segments, a multi-city journey is "
        "three or more. A single segment is accepted and behaves exactly like the "
        "one-way `POST /bookings`.\n\n"
        "**No prices are read from the request.** Every segment is repriced on the "
        "server from its `flight_key` / `flight_number`, and the booking's "
        "`total_amount` is the SUM of the per-segment totals. Payment later confirms "
        "the booking only when the captured amount equals that total across ALL "
        "segments, through the same verifier the one-way flow uses.\n\n"
        "The response carries the booking id, its `journey_type`, and the full "
        "ordered `segments` list."
    ),
    responses={400: {"description": "A validation, pricing or availability problem, named."}},
)
def create_multi_segment_booking(
    request: Request,
    payload: MultiSegmentBookingCreate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        booking = bookings.create_multi_segment_booking(db, customer, payload.model_dump())
    except bookings.BookingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    customer_audit_service.log(
        db, customer, "Booking created", module="Bookings",
        description=(
            f"{booking.booking_ref} — {booking.journey_type} "
            f"{booking.origin_code}→{booking.destination_code} "
            f"({len(booking.segments)} segment(s))"
        ),
        meta=activity_service.request_context(request),
    )
    acct.notify(
        db, customer.customer_id, "booking_created",
        title="Booking confirmed",
        message=(
            f"Your {booking.journey_type.replace('_', '-')} booking "
            f"({booking.booking_ref}) with {len(booking.segments)} flight(s) has been recorded."
        ),
        related_ref=booking.booking_ref,
    )
    db.commit()
    db.refresh(booking)
    return booking


@router.get(
    "/bookings",
    response_model=list[BookingResponse],
    summary="My bookings",
    description=(
        "Requires a customer session. This customer's bookings, newest first, each with its "
        "passengers, add-ons and payment attempts — everything the My Bookings list and its "
        "detail view show."
    ),
)
def list_bookings(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    return bookings.list_for_customer(db, customer)


@router.get(
    "/bookings/{booking_ref}",
    response_model=BookingResponse,
    summary="One booking",
    description=(
        "Requires a customer session. Scoped to the owner — booking references are sequential "
        "and therefore guessable, so another customer's reference returns 404 rather than a "
        "booking."
    ),
    responses={404: {"description": "No such booking for this customer."}},
)
def get_booking(
    booking_ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    booking = bookings.get_owned(db, customer, booking_ref)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.")
    return booking


@router.get(
    "/bookings/{booking_ref}/invoice",
    summary="Download the tax invoice for one of my bookings",
    description=(
        "Requires a customer session and ownership of the booking (another "
        "customer's reference returns 404). The invoice is a PDF and is "
        "available only once the booking has a captured payment; before then "
        "there is no transaction to invoice and the call returns 409."
    ),
    responses={
        200: {"content": {"application/pdf": {}}, "description": "The invoice PDF."},
        404: {"description": "No such booking for this customer."},
        409: {"description": "No invoice yet — the booking has no captured payment."},
    },
)
def download_invoice(
    booking_ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    booking = bookings.get_owned(db, customer, booking_ref)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.")
    eligible, reason = customer_invoice_service.eligibility(booking)
    if not eligible:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No invoice is available yet. An invoice is issued once the booking's payment is captured.",
        )
    pdf, filename = customer_invoice_service.build_invoice(booking)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/bookings/{booking_ref}/pay",
    response_model=BookingResponse,
    summary="Record a payment attempt",
    description=(
        "Requires a customer session.\n\n"
        "**This does not take money.** No payment gateway is integrated for flights, "
        "so the attempt is recorded as `pending`, the booking stays `pending`, and "
        "nothing is charged. Reporting success here would tell a customer they had "
        "paid when they had not.\n\n"
        "Tour packages DO have an online gateway, and it was added **alongside** "
        "this endpoint rather than inside it — see "
        "`POST /customer/package-bookings/{ref}/checkout`. Only the provider's "
        "verified webhook path may move a payment to `captured` or a booking to "
        "`confirmed`; this endpoint never does, for any product."
    ),
    responses={400: {"description": "Unsupported method, or the booking is cancelled."}},
)
def pay_booking(
    request: Request,
    booking_ref: str,
    payload: PaymentRequest,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    booking = bookings.get_owned(db, customer, booking_ref)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.")
    try:
        bookings.record_payment(db, booking, payload.method)
    except bookings.BookingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    customer_audit_service.log(
        db, customer, "Payment attempted", module="Bookings",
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
    "/bookings/{booking_ref}/cancel",
    response_model=BookingResponse,
    summary="Cancel a booking",
    description=(
        "Requires a customer session. Marks the booking cancelled and stamps `cancelled_at`. "
        "No refund is computed — there is no payment to refund until a gateway is integrated."
    ),
    responses={400: {"description": "Already cancelled, or completed."}},
)
def cancel_booking(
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
    except bookings.BookingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    customer_audit_service.log(
        db, customer, "Booking cancelled", module="Bookings",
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


@router.get(
    "/bookings/{booking_ref}/cancellation-quote",
    response_model=CancellationQuote,
    summary="Estimate the refund for cancelling a flight booking",
    description=(
        "Requires a customer session, and the booking must belong to it. Returns a "
        "**demo estimate** of what cancelling now would keep and return — eligibility, the "
        "cancellation charge, and a per-component (base / taxes / seat / meals / services) "
        "breakdown. **No money moves**: the real refund is run by our team against a captured "
        "payment and is capped at the amount paid. A live supplier returns its own charges."
    ),
    responses={404: {"description": "Booking not found on this account."}},
)
def cancellation_quote(
    booking_ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    booking = bookings.get_owned(db, customer, booking_ref)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.")
    q = flight_cancellation_policy.quote(booking)
    return CancellationQuote(booking_ref=booking.booking_ref, **q)


# ---------------------------------------------------------------------------
# Taking a real payment for a flight booking.
#
# These mirror the package endpoints in customer_package_bookings.py. The
# CustomerPaymentStatus import is local to keep this block self-contained.
# ---------------------------------------------------------------------------
@router.post(
    "/bookings/{booking_ref}/checkout",
    response_model=FlightCheckoutResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Open a payment checkout for a flight booking",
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
def start_flight_checkout(
    request: Request,
    booking_ref: str,
    payload: FlightCheckoutRequest,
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
            "Flight checkout could not be opened for %s: %s", booking.booking_ref, exc,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.customer_message,
        ) from exc
    except bookings.BookingError as exc:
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

    return FlightCheckoutResponse(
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
    "/bookings/{booking_ref}/reconcile",
    response_model=FlightReconcileResponse,
    summary="Ask the provider where this flight booking's payment actually stands",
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
def reconcile_flight_payment(
    request: Request,
    booking_ref: str,
    payload: FlightReconcileRequest,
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
        return FlightReconcileResponse(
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
    result = verify_flight.verify_and_capture(
        db, payment.customer_booking_payment_id,
    )

    if result.captured_now or result.booking_confirmed_now:
        # Audited only when something actually MOVED. A poller calling this
        # every two seconds must not write an audit row every two seconds.
        customer_audit_service.log(
            db, customer, "Payment reconciled", module="Bookings",
            description=(
                f"{booking.booking_ref}: {result.code} "
                f"(payment {payment.customer_booking_payment_id}, "
                f"captured={result.captured_now}, "
                f"confirmed={result.booking_confirmed_now})"
            ),
            meta=activity_service.request_context(request),
        )

    db.commit()
    db.refresh(booking)
    db.refresh(payment)

    return FlightReconcileResponse(
        booking_ref=booking.booking_ref,
        booking_status=booking.status,
        payment_status=payment.status,
        captured=result.captured_now,
        code=result.code,
        retryable=result.disposition == verify_flight.RETRYABLE,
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
    "/bookings/{booking_ref}/resend-confirmation",
    summary="Resend my flight booking confirmation (email/SMS)",
    description=(
        "Requires a customer session. Re-queues the confirmation for a flight booking the caller "
        "OWNS and that is confirmed; the existing best-effort sweep delivers it, recomposed from "
        "the booking's current state and the customer's current contact details. Rate-limited. "
        "404 for a reference that is not this customer's; 409 if the booking is not confirmed yet."
    ),
    responses={404: {"description": "Booking not found."},
               409: {"description": "Booking is not confirmed."}},
)
@limiter.limit("5/hour")
def resend_flight_confirmation(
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
    rows = booking_confirmation_service.resend(db, booking, "flight")
    customer_audit_service.log(
        db, customer, "Booking confirmation resend requested", module="Bookings",
        description=f"{booking.booking_ref} confirmation re-queued ({len(rows)} channel(s))",
        meta=activity_service.request_context(request),
    )
    db.commit()
    return {"booking_ref": booking.booking_ref, "queued": len(rows),
            "channels": sorted({r.channel for r in rows})}


# ===========================================================================
# Internal Price Hold (Phase 5 Product A)
# "Hold this price for N hours" — an internal price hold, NEVER a guaranteed
# fare lock. Quote/create/convert/cancel over ``price_lock_service``; expiry is
# derived on read. In demo mode a hold is a demo hold and no real money moves.
# ===========================================================================
from pydantic import BaseModel, Field  # noqa: E402


class PriceHoldQuoteRequest(BaseModel):
    from_: str | None = Field(default=None, alias="from")
    to: str | None = None
    date: str | None = None
    return_date: str | None = None
    trip_type: str = "one_way"
    cabin: str | None = None
    airline: str | None = None
    flight_number: str | None = None
    flight_key: str | None = None
    adults: int = 1
    children: int = 0
    infants: int = 0
    price_minor: int | None = None
    model_config = {"populate_by_name": True}


class PriceHoldCreateRequest(PriceHoldQuoteRequest):
    price_minor: int
    idempotency_key: str | None = None


class PriceHoldConvertRequest(BaseModel):
    booking: BookingCreate
    confirm_price_change: bool = False


class PriceHoldCancelRequest(BaseModel):
    reason: str | None = None


def _price_hold_view(lock) -> dict:
    return {
        "lock_ref": lock.lock_ref,
        "label": price_lock_service.LABEL,
        "status": lock.status,
        "expired": price_lock_service.is_expired(lock),
        "from": lock.origin_code,
        "to": lock.destination_code,
        "travel_date": lock.travel_date.isoformat() if lock.travel_date else None,
        "return_date": lock.return_date.isoformat() if lock.return_date else None,
        "journey_type": lock.journey_type,
        "cabin": lock.cabin,
        "airline": lock.airline,
        "flight_number": lock.flight_number,
        "passengers": {"adults": lock.adults, "children": lock.children, "infants": lock.infants},
        "locked_price_minor": lock.locked_price_minor,
        "currency": lock.currency,
        "fee_minor": lock.fee_minor,
        "fee_mode": lock.fee_mode,
        "fee_status": lock.fee_status,
        "locked_at": lock.locked_at.isoformat() if lock.locked_at else None,
        "expires_at": lock.expires_at.isoformat() if lock.expires_at else None,
        "converted_booking_ref": lock.converted_booking_ref,
        "credited_minor": lock.credited_minor,
        "terms_version": lock.terms_version,
    }


@router.post(
    "/flights/price-lock/quote",
    summary="Preview an Internal Price Hold",
    description=(
        "Requires a customer session. Returns the hold fee, duration, expiry preview "
        "and the honest terms. Capability-gated: in demo mode a hold can be created to "
        "try the flow but no real payment is taken."
    ),
)
@limiter.limit("30/minute")
def price_hold_quote(
    request: Request,
    payload: PriceHoldQuoteRequest,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    return price_lock_service.quote(db, payload.model_dump(by_alias=True))


@router.post(
    "/flights/price-lock",
    status_code=status.HTTP_201_CREATED,
    summary="Open an Internal Price Hold",
    description=(
        "Requires a customer session. Holds the shown price for the configured duration. "
        "Idempotent: a repeat with the same `idempotency_key`, or a second attempt for the "
        "same quote, reuses the live hold rather than opening a second."
    ),
    responses={409: {"description": "Not available, or a hold cannot be opened right now."}},
)
@limiter.limit("10/minute")
def price_hold_create(
    request: Request,
    payload: PriceHoldCreateRequest,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        lock = price_lock_service.create(
            db, customer, payload.model_dump(by_alias=True),
            idempotency_key=payload.idempotency_key,
        )
    except price_lock_service.PriceLockError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    customer_audit_service.log(
        db, customer, "Price hold created", module="Bookings",
        description=f"{lock.lock_ref} — {lock.origin_code}->{lock.destination_code}",
        meta=activity_service.request_context(request),
    )
    acct.notify(
        db, customer.customer_id, "general",
        title="Price held",
        message=(
            f"We've held your {lock.origin_code}->{lock.destination_code} fare. "
            f"Reference {lock.lock_ref}."
        ),
        related_ref=lock.lock_ref,
    )
    db.commit()
    db.refresh(lock)
    return _price_hold_view(lock)


@router.get(
    "/flights/price-lock",
    summary="List my price holds",
    description="Requires a customer session. The customer's price holds, newest first. Expiry is derived on read.",
)
def price_hold_list(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    locks = price_lock_service.list_for(db, customer)
    changed = False
    for lk in locks:
        before = lk.status
        price_lock_service.settle_if_expired(db, lk)
        changed = changed or (lk.status != before)
    if changed:
        db.commit()
    return {"locks": [_price_hold_view(lk) for lk in locks]}


@router.get(
    "/flights/price-lock/{lock_ref}",
    summary="Get one price hold",
    description="Requires a customer session. Scoped to the owner; expiry is settled on read.",
    responses={404: {"description": "No such hold on this account."}},
)
def price_hold_get(
    lock_ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    lock = price_lock_service.get_owned(db, customer, lock_ref)
    if lock is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such price hold on your account.")
    before = lock.status
    price_lock_service.settle_if_expired(db, lock)
    if lock.status != before:
        db.commit()
    return _price_hold_view(lock)


@router.post(
    "/flights/price-lock/{lock_ref}/convert",
    dependencies=[Depends(registry.require_service_available("flights"))],
    summary="Convert a price hold into a booking",
    description=(
        "Requires a customer session. Re-checks the live fare, then creates the booking "
        "and credits the hold fee toward it. If the fare changed, returns 409 with the new "
        "amount; resend with `confirm_price_change: true` to proceed at the new price."
    ),
    responses={409: {"description": "Expired, not convertible, or the fare changed and needs confirmation."}},
)
def price_hold_convert(
    request: Request,
    lock_ref: str,
    payload: PriceHoldConvertRequest,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    lock = price_lock_service.get_owned(db, customer, lock_ref)
    try:
        result = price_lock_service.convert(
            db, customer, lock, payload.booking.model_dump(),
            confirm_price_change=payload.confirm_price_change,
        )
    except price_lock_service.PriceLockError as exc:
        detail = {"code": exc.code, "message": exc.message}
        detail.update(exc.extra)
        raise HTTPException(status_code=exc.status_code, detail=detail) from exc
    except bookings.BookingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    booking = result["booking"]
    # A duplicate/retried convert that replays the SAME booking must not log a
    # second activity row or send a second "Booking confirmed" notification.
    if not result.get("replay"):
        customer_audit_service.log(
            db, customer, "Price hold converted", module="Bookings",
            description=f"{lock.lock_ref} -> {result['booking_ref']}",
            meta=activity_service.request_context(request),
        )
        acct.notify(
            db, customer.customer_id, "booking_created",
            title="Booking confirmed",
            message=(
                f"Your held fare was booked ({result['booking_ref']}); "
                f"the hold fee was credited toward it."
            ),
            related_ref=result["booking_ref"],
        )
    db.commit()
    db.refresh(lock)
    return {
        "lock": _price_hold_view(lock),
        "booking_ref": result["booking_ref"],
        "credited_minor": result["credited_minor"],
        "server_total_minor": result["server_total_minor"],
        "net_payable_minor": result["net_payable_minor"],
        "price_changed": result["price_changed"],
    }


@router.post(
    "/flights/price-lock/{lock_ref}/revalidate",
    summary="Re-check the held fare before converting",
    description=(
        "Requires a customer session. Re-checks the live fare for a held hold and reports "
        "whether it changed and the new amount, so the customer can confirm before converting. "
        "Does not create a booking or move money."
    ),
    responses={404: {"description": "No such hold."}, 409: {"description": "The hold is not convertible."}},
)
def price_hold_revalidate(
    lock_ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    lock = price_lock_service.get_owned(db, customer, lock_ref)
    if lock is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such price hold on your account.")
    before = lock.status
    price_lock_service.settle_if_expired(db, lock)
    if lock.status != "held":
        if lock.status != before:
            db.commit()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"This hold is {lock.status} and cannot be converted.")
    reval = price_lock_service.revalidate(db, lock)
    return {
        "lock_ref": lock.lock_ref,
        "changed": bool(reval.get("changed")),
        "held_price_minor": lock.locked_price_minor,
        "new_price_minor": int(reval.get("new_price_minor", lock.locked_price_minor)),
        "currency": lock.currency,
    }


@router.post(
    "/flights/price-lock/{lock_ref}/cancel",
    summary="Cancel a price hold",
    description="Requires a customer session. Cancels a held hold; the fee is forfeited per the terms shown at purchase.",
    responses={409: {"description": "The hold is not in a cancellable state."}},
)
def price_hold_cancel(
    request: Request,
    lock_ref: str,
    payload: PriceHoldCancelRequest,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    lock = price_lock_service.get_owned(db, customer, lock_ref)
    try:
        lock = price_lock_service.cancel(db, customer, lock, payload.reason)
    except price_lock_service.PriceLockError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    customer_audit_service.log(
        db, customer, "Price hold cancelled", module="Bookings",
        description=f"{lock.lock_ref}",
        meta=activity_service.request_context(request),
    )
    db.commit()
    db.refresh(lock)
    return _price_hold_view(lock)
