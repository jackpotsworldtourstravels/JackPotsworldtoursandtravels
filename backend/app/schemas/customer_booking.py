"""Request/response schemas for the customer flight booking flow.

NOTE WHAT THE REQUEST SCHEMAS DO NOT CONTAIN: prices. There is no ``amount``,
no ``total``, no ``seat_price`` on anything the client posts. The client names
what was chosen — a flight, a cabin, seat ids, add-on codes, a coupon — and the
server prices it. A schema that accepted a total would be a schema that could
be sent the wrong one.
"""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.person_names import GIVEN_NAME_MAX, compose_given_name

TRAVELLER_TYPES = ("adult", "child", "infant")

_MOBILE_RE = re.compile(r"^\+?\d{8,15}$")
#: Indian PAN: five letters, four digits, one letter (e.g. ABCDE1234F).
_PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")


def _clean_mobile(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    cleaned = value.strip().replace(" ", "").replace("-", "")
    if not _MOBILE_RE.match(cleaned):
        raise ValueError("Enter a valid mobile number — 8 to 15 digits, optionally starting with +")
    return cleaned


class TravellerBase(BaseModel):
    """A person, saved or travelling.

    Only the two names are required. Passport is optional here even for
    international travel — the requirement is enforced at booking time, where
    the itinerary is known, rather than by a schema that cannot see it.
    """

    traveller_type: str = "adult"
    title: str | None = Field(default=None, max_length=10)
    first_name: str = Field(min_length=1, max_length=100)
    #: Optional and independent of first_name. Never split out of it.
    middle_name: str | None = Field(default=None, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    gender: str | None = Field(default=None, max_length=20)
    date_of_birth: dt.date | None = None
    nationality: str | None = Field(default=None, max_length=100)
    passport_number: str | None = Field(default=None, max_length=40)
    passport_expiry: dt.date | None = None
    issuing_country: str | None = Field(default=None, max_length=100)
    frequent_flyer_airline: str | None = Field(default=None, max_length=100)
    frequent_flyer_number: str | None = Field(default=None, max_length=60)
    mobile: str | None = None
    email: EmailStr | None = None

    # ---- TBO compliance / address (collected only where TBO requires it) ---
    # Optional in this schema, which cannot see the fare. Presence is enforced
    # for a live-supplier offer by customer_booking_service.
    # _enforce_supplier_requirements, against THAT offer's FareQuote flags
    # (IsPanRequiredAtBook/AtTicket, IsPassportRequiredAtBook/AtTicket,
    # IsPassportFullDetailRequiredAtBook, IsGSTMandatory) plus the lead
    # passenger's address. PAN is stored but not yet sent to TBO (its Air Book
    # field name is unconfirmed).
    #: Indian PAN. Validated for shape only; uppercased.
    pan: str | None = Field(default=None, max_length=10)
    #: Passport issue date — needed when IsPassportFullDetailRequiredAtBook.
    passport_issue_date: dt.date | None = None
    #: Mandatory on the TBO Book request (taken from the lead passenger).
    address_line1: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=80)
    #: ISO 3166-1 alpha-2/3 country code for the TBO address block.
    country_code: str | None = Field(default=None, max_length=3)

    @field_validator("pan")
    @classmethod
    def _pan(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip().upper()
        if not _PAN_RE.match(v):
            raise ValueError("Enter a valid 10-character PAN (e.g. ABCDE1234F).")
        return v

    @field_validator("traveller_type")
    @classmethod
    def _kind(cls, v: str) -> str:
        v = (v or "adult").lower()
        if v not in TRAVELLER_TYPES:
            raise ValueError(f"Traveller type must be one of {', '.join(TRAVELLER_TYPES)}")
        return v

    @field_validator("mobile")
    @classmethod
    def _mobile(cls, v: str | None) -> str | None:
        return _clean_mobile(v)

    @model_validator(mode="after")
    def _given_name_fits(self):
        if len(compose_given_name(self.first_name, self.middle_name)) > GIVEN_NAME_MAX:
            raise ValueError(f"First and middle name together can be at most {GIVEN_NAME_MAX} characters")
        return self

    @field_validator("date_of_birth")
    @classmethod
    def _dob(cls, v: dt.date | None) -> dt.date | None:
        if v is not None and v > dt.date.today():
            raise ValueError("Date of birth cannot be in the future")
        return v


class TravellerCreate(TravellerBase):
    pass


class TravellerResponse(TravellerBase):
    model_config = ConfigDict(from_attributes=True)

    customer_traveller_id: int

    @model_validator(mode="after")
    def _given_name_fits(self):
        # The combined-length limit guards what a client may SEND. A stored row is only ever
        # read back here: a PATCH that changes first_name while middle_name is left alone can
        # legitimately leave a pair the request model never saw together, and reading it back
        # must not turn a saved record into a 500.
        return self


class PassengerInput(TravellerBase):
    """A traveller on a specific booking."""

    #: Exactly one passenger on a booking carries the contact details.
    is_contact: bool = False
    #: Product D (Special Fares) — the passenger's OPTIONAL special-fare category
    #: selection (e.g. "student", "senior"). Only the category name is accepted;
    #: the server derives eligibility, availability and price itself and never
    #: reads a client-supplied price, discount, supplier reference or eligibility
    #: decision. Omitted / null means an ordinary fare (unchanged behaviour).
    special_fare_category: str | None = Field(default=None, max_length=20)


class SeatSelection(BaseModel):
    passenger_index: int = Field(ge=0)
    seat_number: str = Field(min_length=2, max_length=10)


class AddonSelection(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    #: NULL means the whole party; an index means just that traveller.
    passenger_index: int | None = Field(default=None, ge=0)


class FlightInput(BaseModel):
    """The itinerary being bought.

    ``flight_key`` seeds the seat map and ``flight_number`` seeds the fare, so
    between them the server can re-derive every price without trusting one.
    """

    #: BUG B1: a TBO offer handle (``"<TraceId>|<ResultIndex>"``) is ~1,300
    #: chars; the old 80-char cap rejected a TBO booking with HTTP 422. Demo
    #: flight keys are short and unaffected.
    flight_key: str = Field(min_length=1, max_length=2000)
    flight_number: str = Field(min_length=1, max_length=20)
    airline: str | None = Field(default=None, max_length=100)
    origin_code: str | None = Field(default=None, max_length=10)
    origin_city: str | None = Field(default=None, max_length=100)
    destination_code: str | None = Field(default=None, max_length=10)
    destination_city: str | None = Field(default=None, max_length=100)
    travel_date: dt.date | None = None
    departure_time: str | None = Field(default=None, max_length=10)
    arrival_time: str | None = Field(default=None, max_length=10)
    duration_label: str | None = Field(default=None, max_length=40)
    duration_minutes: int | None = Field(default=None, ge=0, le=3000)
    stops: int = Field(default=0, ge=0, le=5)
    cabin_class: str | None = Field(default="economy", max_length=40)
    is_international: bool = False


    @field_validator("travel_date")
    @classmethod
    def _travel_not_past(cls, v: "dt.date | None") -> "dt.date | None":
        """A new flight cannot be booked for a past date (server guard
        mirroring the picker's ``min``). Optional, so None is left alone;
        historical bookings are read via response schemas, not this input."""
        if v is not None and v < dt.date.today():
            raise ValueError("Flight travel date cannot be in the past.")
        return v


class QuoteRequest(BaseModel):
    flight: FlightInput
    #: Only the types matter for pricing; names are not needed to quote.
    passenger_types: list[str] = Field(min_length=1)
    seats: list[SeatSelection] = Field(default_factory=list)
    addons: list[AddonSelection] = Field(default_factory=list)
    coupon_code: str | None = Field(default=None, max_length=40)

    @field_validator("passenger_types")
    @classmethod
    def _kinds(cls, v: list[str]) -> list[str]:
        out = []
        for k in v:
            k = (k or "adult").lower()
            if k not in TRAVELLER_TYPES:
                raise ValueError(f"Traveller type must be one of {', '.join(TRAVELLER_TYPES)}")
            out.append(k)
        return out


class FareLine(BaseModel):
    label: str
    amount: Decimal


class QuoteResponse(BaseModel):
    currency: str
    base_fare: Decimal
    taxes: Decimal
    seat_charges: Decimal
    baggage_total: Decimal
    meal_total: Decimal
    service_total: Decimal
    discount: Decimal
    total_amount: Decimal
    #: Markup + festival breakdown. ``original_base`` is the selling price before
    #: any festival discount (base_fare is after it); with no festival running
    #: they are equal and ``festival_discount`` is 0. Lets the Fare Summary show
    #: the original struck-through price and the saving.
    original_base: Decimal | None = None
    festival_discount: Decimal | None = None
    festival_percent: int | None = None
    festival_label: str | None = None
    coupon_code: str | None = None
    coupon_title: str | None = None
    #: Set when a coupon was sent but could not be applied. The quote still
    #: returns a fare — the customer needs to see it while they fix the code.
    coupon_error: str | None = None
    lines: list[FareLine]
    passengers_charged: int
    passengers_total: int


_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")


class GstInput(BaseModel):
    """Optional business-invoice (GST) details for a flight booking.

    Supplied only when the traveller wants a GST tax invoice. ``gst_number`` is a
    15-character GSTIN; when present, the company name is required so the invoice
    has a registered party. Maps onto the TBO Book request's GST fields.
    """

    gst_number: str = Field(min_length=15, max_length=15)
    company_name: str = Field(min_length=1, max_length=160)
    company_address: str | None = Field(default=None, max_length=300)
    company_email: EmailStr | None = None
    company_contact: str | None = None

    @field_validator("gst_number")
    @classmethod
    def _gstin(cls, v: str) -> str:
        v = (v or "").strip().upper()
        if not _GSTIN_RE.match(v):
            raise ValueError("Enter a valid 15-character GSTIN.")
        return v

    @field_validator("company_contact")
    @classmethod
    def _contact(cls, v: str | None) -> str | None:
        return _clean_mobile(v)


class BookingCreate(BaseModel):
    flight: FlightInput
    passengers: list[PassengerInput] = Field(min_length=1, max_length=9)
    seats: list[SeatSelection] = Field(default_factory=list)
    addons: list[AddonSelection] = Field(default_factory=list)
    coupon_code: str | None = Field(default=None, max_length=40)
    #: Optional GST business-invoice details (null for a personal booking).
    gst: GstInput | None = None
    #: "Add these travellers to My Traveller List" on the traveller step.
    save_travellers: bool = False
    #: Identifies ONE submission. Send the same key when retrying and the
    #: server returns the booking it already made rather than making another
    #: (migration 0061). Optional, so existing callers are unaffected.
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=64)


JOURNEY_TYPES = ("one_way", "round_trip", "multi_city")


class BookingSegmentInput(BaseModel):
    """One leg of a multi-segment journey: the flight plus that leg's own seats
    and add-ons. Prices are NEVER here — the server reprices every leg from
    ``flight_key`` / ``flight_number`` exactly as the one-way flow does."""

    flight: FlightInput
    seats: list[SeatSelection] = Field(default_factory=list)
    addons: list[AddonSelection] = Field(default_factory=list)


class MultiSegmentBookingCreate(BaseModel):
    """Create ONE booking spanning one or more flight segments.

    The one-way ``BookingCreate`` is the N=1 case of this; round-trip is N=2 and
    multi-city is N>=3. ``journey_type`` is optional — the server derives it from
    the number of legs when it is omitted, and rejects a value that disagrees
    with the leg count so the envelope's label can never lie about its shape.
    """

    segments: list[BookingSegmentInput] = Field(min_length=1, max_length=6)
    passengers: list[PassengerInput] = Field(min_length=1, max_length=9)
    journey_type: str | None = Field(default=None, max_length=16)
    coupon_code: str | None = Field(default=None, max_length=40)
    #: Optional GST business-invoice details, applied to the whole booking.
    gst: GstInput | None = None
    save_travellers: bool = False
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=64)

    @field_validator("journey_type")
    @classmethod
    def _known_journey(cls, v: str | None) -> str | None:
        if v is not None and v not in JOURNEY_TYPES:
            raise ValueError(f"journey_type must be one of {', '.join(JOURNEY_TYPES)}")
        return v

    @model_validator(mode="after")
    def _coherent_itinerary(self):
        n = len(self.segments)
        # A declared journey_type must match the leg count: 1 -> one_way,
        # 2 -> round_trip, >=3 -> multi_city. Otherwise the label on the booking
        # would contradict the segments it owns.
        expected = "one_way" if n == 1 else "round_trip" if n == 2 else "multi_city"
        if self.journey_type is not None and self.journey_type != expected:
            raise ValueError(
                f"journey_type {self.journey_type!r} does not match {n} segment(s) "
                f"(expected {expected!r})"
            )
        # Each leg must actually go somewhere, and the legs must be in time order
        # (a later leg may not depart before an earlier one). Gaps between a
        # destination and the next origin are allowed — multi-city surface
        # transfers are legitimate — but time must not run backwards.
        prev_date = None
        for i, seg in enumerate(self.segments):
            f = seg.flight
            if f.origin_code and f.destination_code and f.origin_code == f.destination_code:
                raise ValueError(f"Segment {i}: origin and destination are the same airport.")
            if f.travel_date is not None:
                if prev_date is not None and f.travel_date < prev_date:
                    raise ValueError(
                        f"Segment {i}: travel date {f.travel_date} is before the previous leg."
                    )
                prev_date = f.travel_date
        return self


class BookingSegmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    segment_index: int
    airline: str | None
    flight_number: str | None
    origin_code: str | None
    origin_city: str | None
    destination_code: str | None
    destination_city: str | None
    travel_date: dt.date | None
    departure_time: str | None
    arrival_time: str | None
    duration_label: str | None
    stops: int
    cabin_class: str | None
    is_international: bool
    base_fare: Decimal
    taxes: Decimal
    seat_charges: Decimal
    baggage_total: Decimal
    meal_total: Decimal
    service_total: Decimal
    discount: Decimal
    total_amount: Decimal
    #: NULL until a GDS issues one — never invented locally.
    pnr: str | None
    status: str


class BookingPassengerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    passenger_index: int
    traveller_type: str
    title: str | None
    first_name: str
    last_name: str
    gender: str | None
    date_of_birth: dt.date | None
    nationality: str | None
    passport_number: str | None
    passport_expiry: dt.date | None
    issuing_country: str | None
    frequent_flyer_airline: str | None
    frequent_flyer_number: str | None
    seat_number: str | None
    seat_price: Decimal
    is_contact: bool
    mobile: str | None
    email: str | None
    #: The airline ticket number, present only once TBO has ticketed the
    #: booking. NULL for a demo booking or before ticketing — never invented.
    supplier_ticket_number: str | None = None


class BookingAddonResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    addon_type: str
    code: str
    name: str
    description: str | None
    unit_price: Decimal
    quantity: int
    passenger_index: int | None


class GstResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    gst_number: str
    company_name: str | None = None
    company_address: str | None = None
    company_email: str | None = None
    company_contact: str | None = None


class BookingPaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    method: str
    status: str
    amount: Decimal
    currency: str
    provider: str | None
    provider_reference: str | None
    created_at: dt.datetime


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    booking_ref: str
    #: NULL until an airline issues one. See customer_booking_service.
    pnr: str | None
    product_type: str
    status: str
    #: one_way | round_trip | multi_city. Legacy rows default to one_way.
    journey_type: str = "one_way"

    airline: str | None
    flight_number: str | None
    origin_code: str | None
    origin_city: str | None
    destination_code: str | None
    destination_city: str | None
    travel_date: dt.date | None
    departure_time: str | None
    arrival_time: str | None
    duration_label: str | None
    stops: int
    cabin_class: str | None
    is_international: bool

    base_fare: Decimal
    taxes: Decimal
    seat_charges: Decimal
    baggage_total: Decimal
    meal_total: Decimal
    service_total: Decimal
    discount: Decimal
    total_amount: Decimal
    currency: str
    coupon_code: str | None

    #: Business-invoice (GST) details, present only when the traveller supplied
    #: them. Null for a personal booking.
    gst: GstResponse | None = None

    #: Whether a genuinely-paid e-ticket exists (eticket_service). The My
    #: Bookings view shows a Download-ticket action only when true; the ticket
    #: endpoint re-checks independently, so this is a display hint, not the gate.
    eticket_eligible: bool = False
    #: Whether a tax invoice can be downloaded — i.e. money was really captured.
    invoice_available: bool = False

    cancelled_at: dt.datetime | None
    created_at: dt.datetime

    passengers: list[BookingPassengerResponse] = []
    addons: list[BookingAddonResponse] = []
    payments: list[BookingPaymentResponse] = []
    #: Every leg of the journey in order; a one-way booking has exactly one. The
    #: My Bookings view reads this so a round-trip or multi-city booking shows
    #: all its flights, never only the first.
    segments: list[BookingSegmentResponse] = []


class PaymentRequest(BaseModel):
    method: str = Field(min_length=1, max_length=30)


class CouponValidateRequest(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    #: What the discount is taken off — the fare before extras.
    flight: FlightInput
    passenger_types: list[str] = Field(min_length=1)


class CouponValidateResponse(BaseModel):
    code: str
    title: str
    description: str | None = None
    discount: Decimal
    applies: bool
    message: str | None = None

class CouponOffer(BaseModel):
    """One coupon as the "view available coupons" panel lists it.

    Deliberately does not expose min_amount/max_discount arithmetic — the panel
    offers a code to try, and validate() is what says what it is worth on this
    particular fare.
    """

    model_config = ConfigDict(from_attributes=True)

    code: str
    title: str
    description: str | None = None
    discount_type: str
    discount_value: Decimal


class FlightCheckoutRequest(BaseModel):
    """What the browser sends to start a payment.

    NOTE WHAT IS NOT HERE: no amount, no currency, no customer id, no fare, no
    payment status. There is deliberately no field for any of them, so a client
    cannot send one and no handler can accidentally read one. The booking
    reference in the URL plus the session identify everything else, and every
    rupee comes off the booking row the server priced.

    THE KEY IS THE CLIENT'S, ON PURPOSE. It identifies one submission, so a
    double-click, a reload or a retried request after a timeout all carry the
    same value and resolve to the same order.
    """

    idempotency_key: str = Field(min_length=8, max_length=64)


class FlightCheckoutResponse(BaseModel):
    """Everything the browser needs to open the checkout, and nothing else.

    THERE IS NO FIELD HERE THAT COULD CARRY A SECRET. ``key_id`` is the
    publishable key the provider's own script requires and is meant to be
    public. The API key secret and the webhook secret are never serialised into
    this model, and the model is the only shape this endpoint can return.
    """

    provider: str
    order_id: str
    #: Minor units, as the PROVIDER reported them. Compared against our own
    #: figure server-side before this is returned, so a mismatch is an error
    #: rather than something the browser gets a chance to see.
    amount: int
    currency: str
    #: Publishable only. Never the secret.
    key_id: str
    booking_ref: str
    options: dict = Field(default_factory=dict)
    #: A hosted payment page to send the browser to (HDFC SmartGateway), or
    #: null when the provider needs no redirect. It comes from the provider's
    #: own API response and is checked server-side to be on the provider's
    #: https domain; the browser never chooses it.
    redirect_url: str | None = None
    #: Always "pending" from this endpoint: opening a checkout takes no money,
    #: and only the verified provider path may report anything else.
    payment_status: str


class FlightReconcileRequest(BaseModel):
    """What the browser may offer when its checkout handler fires.

    EVERY FIELD IS OPTIONAL, AND NONE OF THEM DECIDES ANYTHING. The endpoint
    re-reads the payment from the provider over an authenticated channel and
    compares it against the booking row; that read is what settles the payment.
    A request with none of them reconciles exactly the same way -- which is what
    makes the endpoint useful to a customer who reloaded and no longer has them.
    """

    provider_payment_id: str | None = Field(default=None, max_length=120)
    provider_order_id: str | None = Field(default=None, max_length=120)
    signature: str | None = Field(default=None, max_length=256)


class FlightReconcileResponse(BaseModel):
    """Where the payment and the booking actually stand, after asking."""

    booking_ref: str
    #: pending | confirmed | cancelled | completed -- the booking row's status.
    booking_status: str
    payment_status: str | None = None
    #: True only when THIS call moved the payment to captured.
    captured: bool = False
    code: str
    retryable: bool = False
    #: The verified payment amount in MAJOR units (e.g. 4480.00) and its ISO
    #: currency, read off the payment row this call reconciled -- the amount the
    #: success screen shows. None when no payment exists yet; never invented.
    amount: float | None = None
    currency: str | None = None
    #: The payment GATEWAY's own order id off the persisted payment row --
    #: our deterministic merchant order reference, which HDFC asks the success
    #: page to display. Populated ONLY when the payment is captured, i.e. only
    #: after the server-side verifier has confirmed the money against this
    #: booking; None otherwise. Never a secret and never read from the browser.
    gateway_order_id: str | None = None
