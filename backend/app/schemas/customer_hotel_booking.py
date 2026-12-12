"""Request/response schemas for the customer hotel booking flow.

Same rule as ``customer_booking.py``: request schemas never carry money. The
client names a hotel, a room, a stay and a party; the server prices it in
``customer_hotel_pricing_service``.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    computed_field,
    field_validator,
    model_validator,
)

from app.services.stored_hotel_photos import image_url
from app.person_names import GIVEN_NAME_MAX, compose_given_name
# GST business-invoice input/output is identical to flights (same 15-char GSTIN
# rule, same fields), so reuse the flight schemas rather than re-deriving them.
from app.schemas.customer_booking import GstInput, GstResponse

GUEST_TYPES = ("adult", "child")


class ProviderImage(BaseModel):
    """One property photograph from a content provider, as complete CDN URLs.

    THE FRONTEND RECEIVES READY URLS, NEVER A RAW PROVIDER PATH. The hotel row
    stores Hotelbeds' relative GIATA path (e.g. ``00/000112/000112a_hb_a_001.jpg``);
    this turns it into displayable URLs at three sizes through the integration's
    own :func:`image_url`, so the size decision lives in one place and nothing
    below the API has to know the photo host. It carries no credential and is
    built by pure string work — see :func:`_provider_images`.
    """

    model_config = ConfigDict(from_attributes=True)

    url: str            #: ~800px — the results card and the 960w srcset slot.
    thumb: str          #: ~320px — booking-summary thumbnails and the 480w slot.
    large: str          #: ~1024px — the details hero/gallery and the 1600w slot.
    is_primary: bool = False
    #: The provider room code this photo belongs to, when the provider tags it
    #: to a room. ``None`` is a property-level photo. The sync does not yet
    #: capture this tag, so it is ``None`` today; the field exists so room-level
    #: imagery lights up without a schema change once the sync records it.
    room_code: str | None = None
    source: str = "hotelbeds"


def _provider_images(
    source: str | None, hotelbeds_code: int | None, paths: list[str] | None,
) -> list[ProviderImage]:
    """Complete provider image URLs for a provider-identified hotel; ``[]`` else.

    A stored path only becomes a URL when the row carries a STABLE SUPPLIER
    IDENTITY — ``source == 'hotelbeds'`` or a ``hotelbeds_code``. A seed row's
    ``images`` hold a curated slug, never a supplier path, so returning ``[]``
    for it is what stops a seed hotel from ever being dressed in supplier
    imagery. Pure string building: it makes NO network call and so is safe on
    every render — the catalogue sync is the only thing that talks to the
    provider, and this reads what that already stored.
    """
    if source != "hotelbeds" and not hotelbeds_code:
        return []
    out: list[ProviderImage] = []
    for raw in paths or []:
        path = str(raw or "").strip()
        if not path:
            continue
        out.append(ProviderImage(
            url=image_url(path, "large"),
            thumb=image_url(path, "standard"),
            large=image_url(path, "xl"),
            is_primary=(len(out) == 0),
            room_code=None,
        ))
    return out


class RatePlanOption(BaseModel):
    """One bookable rate plan on a room type, as Room Selection lists it (H2
    Phase 2). ``free_cancellation_until_hours`` is shown as "free cancellation
    until N h before check-in"; the absolute deadline is computed and frozen at
    booking time, not here."""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(validation_alias="customer_hotel_rate_plan_id")
    code: str
    name: str
    description: str | None
    meal_plan: str
    is_refundable: bool
    free_cancellation_until_hours: int | None
    cancellation_policy: str | None
    min_guests: int | None
    max_guests: int | None
    price: Decimal = Field(validation_alias="price_per_night")
    valid_from: dt.date | None
    valid_to: dt.date | None


class RoomOption(BaseModel):
    """One room type at a property, as the Room Selection step lists it."""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(validation_alias="customer_hotel_room_id")
    code: str
    name: str
    description: str | None
    bed_type: str | None
    size_label: str | None
    max_guests: int
    price: Decimal = Field(validation_alias="base_price_per_night")
    meal_plan: str
    cancellation_policy: str | None
    perks: list[str]
    left: int = Field(validation_alias="total_inventory")
    #: Structured room attributes (0105). ``room_view`` is one of
    #: ``hotel_attributes.ROOM_VIEWS`` or null; ``room_amenities`` a subset of
    #: ``hotel_attributes.ROOM_AMENITIES``. Both default empty so a room that
    #: predates them serialises unchanged.
    room_view: str | None = None
    room_amenities: list[str] = []
    #: Bookable rate plans on this room (H2 Phase 2), active ones only. EMPTY for
    #: a room that has none — the client then books the implicit default using the
    #: room-level ``price``/``meal_plan``/``cancellation_policy`` above, exactly as
    #: before. When non-empty, one plan must be chosen.
    rate_plans: list[RatePlanOption] = Field(default_factory=list, validation_alias="active_rate_plans")


class NearestAirport(BaseModel):
    """The closest sold airport to a hotel, for the H3 "distance from the airport"
    line. Computed from verified coordinates (``airport_coordinates``), never from a
    city name, so it is absent — not guessed — when the hotel has no coordinates or
    no sold airport is near. ``distanceKm`` is the great-circle distance, rounded to
    one decimal, and is explicitly approximate because the hotel point is an area
    centroid."""

    model_config = ConfigDict(from_attributes=True)

    code: str
    city: str
    distanceKm: float


class HotelSearchResult(BaseModel):
    """A row on the Hotel Results grid — the shape ``normaliseHotel()`` reads."""

    model_config = ConfigDict(from_attributes=True)

    id: str = Field(validation_alias="customer_hotel_id")
    name: str
    image: str | None = Field(validation_alias="image_key")
    stars: int = Field(validation_alias="star_rating")
    guest_rating: Decimal | None
    location: str
    distanceKm: Decimal | None = Field(validation_alias="distance_km")
    pricePerNight: Decimal = Field(validation_alias="price_per_night")
    amenities: list[str]
    cancellation_policy: str | None
    #: Derived from the property's rooms and its policy text — see the
    #: properties of the same names on ``CustomerHotel``. Sent so the results
    #: card can show a meal plan and a free-cancellation badge, and so the
    #: filter rail can offer those facets, without the browser having to fetch
    #: every property's rooms to find out.
    meal_plans: list[str] = []
    free_cancellation: bool = False
    # -- Geography for Smart Search & Maps (H3) ------------------------------
    # Coordinates are floats (not the Numeric money fields' Decimal) so they reach
    # the browser as plain JSON numbers the map can use without parsing. Both are
    # null on a property whose location is unknown — the H3 map keeps such a hotel
    # in the LIST and simply omits it from the markers, never placing it at 0,0.
    latitude: float | None = None
    longitude: float | None = None
    #: City the property sits in (from the catalogue, filled for seeded rows by
    #: migration 0120). Lets Smart Search match a city query server-side.
    city: str | None = None
    #: The destination this property is filed under (migration 0072), so a map or
    #: a destination chip can group by it without re-parsing ``location``.
    destination_id: int | None = None
    #: Distance to the nearest sold airport, or null when not computable — set on
    #: the row by the catalogue service, computed from ``latitude``/``longitude``.
    nearest_airport: NearestAirport | None = None
    # -- Structured attributes (0105, Phase 2.1) -----------------------------
    # Sent on the results row so the advanced filter rail (hotel-filters.js)
    # can offer these facets without fetching every property's rooms. Scalars
    # are null and arrays empty when not recorded — the filter engine treats
    # those rows as "cannot answer this filter" and never counts them.
    #: One of hotel_attributes.PROPERTY_TYPES, or null.
    property_type: str | None = None
    house_rules: list[str] = []
    booking_preferences: list[str] = []
    #: Derived from the property's active rooms — see the CustomerHotel
    #: properties of the same names.
    room_views: list[str] = []
    room_amenities: list[str] = []
    #: Also derived from the active rooms (existing columns, no migration):
    #: ``room_types`` are the room display names, ``bed_types`` the recorded
    #: bed types. Both power a search facet (hotel-filters.js) without the
    #: browser fetching every property's rooms.
    room_types: list[str] = []
    bed_types: list[str] = []
    # -- Provider identity + imagery (0072 fields; dormant until a sync runs) --
    #: 'seed' | 'hotelbeds'. The frontend trusts provider imagery only when this
    #: (or ``hotelbeds_code``) proves the row has a real supplier identity.
    source: str = "seed"
    hotelbeds_code: int | None = None
    #: The raw stored paths, read but NEVER serialised (``exclude=True``), so a
    #: GIATA path never reaches the browser — ``provider_images`` carries the
    #: complete URLs instead.
    images_raw: list[str] = Field(default=[], validation_alias="images", exclude=True)

    @field_validator("id", mode="before")
    @classmethod
    def _stringify(cls, v):
        return str(v)

    @computed_field
    @property
    def provider_images(self) -> list[ProviderImage]:
        return _provider_images(self.source, self.hotelbeds_code, self.images_raw)


class HotelDetail(BaseModel):
    """Everything the Hotel Details step shows: images, policies, rooms."""

    model_config = ConfigDict(from_attributes=True)

    id: str = Field(validation_alias="customer_hotel_id")
    name: str
    description: str | None
    image: str | None = Field(validation_alias="image_key")
    stars: int = Field(validation_alias="star_rating")
    guest_rating: Decimal | None
    location: str
    distanceKm: Decimal | None = Field(validation_alias="distance_km")
    amenities: list[str]
    cancellation_policy: str | None
    rooms: list[RoomOption]
    # -- Structured attributes (0105, Phase 2.1). ``highlights`` is editorial
    #    copy for the details page, kept separate from ``description``. --------
    property_type: str | None = None
    house_rules: list[str] = []
    booking_preferences: list[str] = []
    highlights: list[str] = []
    # -- Provider identity + imagery: see HotelSearchResult above. ``images``
    #    (raw paths) is deliberately no longer serialised; the gallery reads
    #    ``provider_images`` (complete URLs) and the curated tier on the client.
    source: str = "seed"
    hotelbeds_code: int | None = None
    images_raw: list[str] = Field(default=[], validation_alias="images", exclude=True)

    @field_validator("id", mode="before")
    @classmethod
    def _stringify(cls, v):
        return str(v)

    @computed_field
    @property
    def provider_images(self) -> list[ProviderImage]:
        return _provider_images(self.source, self.hotelbeds_code, self.images_raw)


class HotelAddonItem(BaseModel):
    code: str
    name: str
    price: Decimal
    description: str | None = None
    per: str = "booking"
    group: str


class HotelAddonCatalogue(BaseModel):
    meal: list[HotelAddonItem]
    service: list[HotelAddonItem]


# ---------------------------------------------------------------------------
# Guests, rooms, requests
# ---------------------------------------------------------------------------
class GuestInput(BaseModel):
    """A person staying. Passport is never asked for — a hotel checks an
    ID at the desk, not a document this portal collects."""

    guest_type: str = "adult"
    #: Which room this guest is staying in, 0-based, matching the order of
    #: ``StayInput.room_ids``. Optional: a single-room booking has only one
    #: answer, and callers that predate multi-room do not send it.
    room_index: int | None = Field(default=None, ge=0, le=3)
    title: str | None = Field(default=None, max_length=10)
    first_name: str = Field(min_length=1, max_length=100)
    middle_name: str | None = Field(default=None, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    gender: str | None = Field(default=None, max_length=20)
    date_of_birth: dt.date | None = None
    nationality: str | None = Field(default=None, max_length=100)
    is_contact: bool = False
    mobile: str | None = None
    email: EmailStr | None = None

    @field_validator("guest_type")
    @classmethod
    def _kind(cls, v: str) -> str:
        v = (v or "adult").lower()
        if v not in GUEST_TYPES:
            raise ValueError(f"Guest type must be one of {', '.join(GUEST_TYPES)}")
        return v

    @model_validator(mode="after")
    def _given_name_fits(self):
        if len(compose_given_name(self.first_name, self.middle_name)) > GIVEN_NAME_MAX:
            raise ValueError(f"First and middle name together can be at most {GIVEN_NAME_MAX} characters")
        return self


class HotelAddonSelection(BaseModel):
    code: str = Field(min_length=1, max_length=40)


class RoomSelection(BaseModel):
    """One booked physical room and the rate plan chosen for it (H2 Phase 2).

    This is the EXPLICIT room→plan mapping — one object per room, so there are no
    fragile parallel arrays to keep aligned. ``rate_plan_id`` is optional: null
    means the room's implicit default plan (its own meal/policy/price), which is
    exactly how a pre-Phase-2 booking behaves.
    """

    room_id: int = Field(gt=0)
    rate_plan_id: int | None = Field(default=None, gt=0)


class StayInput(BaseModel):
    """The stay being booked — what a hotel_id/room_id pair, dates and party
    size fully describe. No price is carried; the server re-reads the room."""

    hotel_id: int = Field(gt=0)
    room_id: int = Field(gt=0)
    check_in: dt.date
    check_out: dt.date
    rooms_count: int = Field(default=1, ge=1, le=4)
    adults: int = Field(default=1, ge=1, le=32)
    children: int = Field(default=0, ge=0, le=16)
    child_ages: list[int] = Field(default_factory=list)
    #: One room id per room booked, in the order the traveller configured them
    #: — this is what lets a stay mix room types (see migration 0058). Optional
    #: and empty by default, so every caller that predates it keeps describing
    #: "``rooms_count`` of ``room_id``" and behaves exactly as before.
    room_ids: list[int] = Field(default_factory=list, max_length=4)
    #: EXPLICIT room→rate-plan mapping (H2 Phase 2), one object per booked room.
    #: When present it is authoritative and supersedes ``room_ids``; its length
    #: must equal ``rooms_count``. Empty by default, so pre-Phase-2 callers (and
    #: rooms with no rate plans) are unchanged.
    room_selections: list[RoomSelection] = Field(default_factory=list, max_length=4)

    @field_validator("room_ids")
    @classmethod
    def _positive(cls, v: list[int]) -> list[int]:
        if any(r <= 0 for r in v):
            raise ValueError("Every room id must be a positive number.")
        return v

    @field_validator("check_in")
    @classmethod
    def _checkin_not_past(cls, v: dt.date) -> dt.date:
        """A new stay cannot start in the past (server guard mirroring the
        date picker's ``min``; existing bookings are read through response
        schemas, not this input, so history is unaffected)."""
        if v < dt.date.today():
            raise ValueError("Check-in date cannot be in the past.")
        return v

    @model_validator(mode="after")
    def _rooms_agree(self) -> "StayInput":
        """``room_ids`` and ``rooms_count`` must describe the same stay.

        Rather than let one silently win, a mismatch is refused: booking three
        rooms while naming two of them is a client bug, and quietly picking
        either interpretation would charge for a stay nobody asked for.
        """
        if self.room_ids and len(self.room_ids) != self.rooms_count:
            raise ValueError(
                f"{len(self.room_ids)} rooms were chosen but {self.rooms_count} were asked for."
            )
        if self.room_selections and len(self.room_selections) != self.rooms_count:
            raise ValueError(
                f"{len(self.room_selections)} rooms were selected but {self.rooms_count} were asked for."
            )
        return self

    @field_validator("check_out")
    @classmethod
    def _after_checkin(cls, v: dt.date, info) -> dt.date:
        ci = info.data.get("check_in")
        if ci and v <= ci:
            raise ValueError("Check-out must be at least one night after check-in.")
        return v


class HotelQuoteRequest(BaseModel):
    stay: StayInput
    addons: list[HotelAddonSelection] = Field(default_factory=list)
    coupon_code: str | None = Field(default=None, max_length=40)


class FareLine(BaseModel):
    label: str
    amount: Decimal


class HotelQuoteResponse(BaseModel):
    currency: str
    nights: int
    room_subtotal: Decimal
    taxes: Decimal
    addon_total: Decimal
    discount: Decimal
    total_amount: Decimal
    coupon_code: str | None = None
    coupon_title: str | None = None
    coupon_error: str | None = None
    lines: list[FareLine]


class HotelBookingCreate(BaseModel):
    #: Identifies ONE submission. Send the same key when retrying and the
    #: server returns the booking it already made rather than making another
    #: (migration 0060). Optional, so existing callers are unaffected.
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=64)
    stay: StayInput
    guests: list[GuestInput] = Field(min_length=1, max_length=32)
    addons: list[HotelAddonSelection] = Field(default_factory=list)
    special_requests: list[str] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=500)
    coupon_code: str | None = Field(default=None, max_length=40)
    #: Optional GST business-invoice details (null for a personal booking). It
    #: records who the tax invoice is billed to and does NOT change the price.
    gst: GstInput | None = None


class HotelBookingRoomResponse(BaseModel):
    """One room on the stay. Present for every booking made after migration
    0058; older bookings have none and are still fully described by the
    parent's own ``room_name``/``rooms_count``."""

    model_config = ConfigDict(from_attributes=True)

    room_index: int
    room_id: int
    room_name: str
    meal_plan: str | None
    price_per_night: Decimal
    #: Rate-plan snapshot frozen at booking (H2 Phase 2). NULL on rooms booked
    #: under the implicit default or before this existed.
    rate_plan_id: int | None = None
    rate_plan_code: str | None = None
    rate_plan_name: str | None = None
    rate_is_refundable: bool | None = None
    rate_free_cancellation_deadline: dt.datetime | None = None
    rate_cancellation_policy: str | None = None
    rate_price_per_night: Decimal | None = None
    rate_currency: str | None = None


class HotelBookingGuestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    guest_index: int
    room_index: int | None
    guest_type: str
    title: str | None
    first_name: str
    last_name: str
    gender: str | None
    date_of_birth: dt.date | None
    nationality: str | None
    is_contact: bool
    mobile: str | None
    email: str | None


class HotelBookingAddonResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    addon_type: str
    code: str
    name: str
    description: str | None
    unit_price: Decimal
    quantity: int


class HotelBookingPaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    method: str
    status: str
    amount: Decimal
    currency: str
    provider: str | None
    provider_reference: str | None
    created_at: dt.datetime


class HotelBookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    booking_ref: str
    product_type: str = "hotel"
    status: str

    hotel_id: int
    hotel_name: str
    hotel_location: str | None
    room_id: int
    room_name: str
    meal_plan: str | None
    check_in_date: dt.date
    check_out_date: dt.date
    nights: int
    rooms_count: int
    adults: int
    children: int
    child_ages: list[int] | None
    special_requests: list[str] | None
    notes: str | None

    room_subtotal: Decimal
    taxes: Decimal
    addon_total: Decimal
    discount: Decimal
    total_amount: Decimal
    currency: str
    coupon_code: str | None

    cancelled_at: dt.datetime | None
    created_at: dt.datetime

    #: Business-invoice (GST) details, present only when the customer supplied
    #: them; null for a personal booking. Read from the booking's ``gst`` model
    #: property so the confirmation / My-Trips view can show the invoice party.
    gst: GstResponse | None = None

    rooms: list[HotelBookingRoomResponse] = []
    guests: list[HotelBookingGuestResponse] = []
    addons: list[HotelBookingAddonResponse] = []
    payments: list[HotelBookingPaymentResponse] = []


class HotelPaymentRequest(BaseModel):
    method: str = Field(min_length=1, max_length=30)


class HotelCheckoutRequest(BaseModel):
    """What the browser sends to start a payment.

    NOTE WHAT IS NOT HERE: no amount, no currency, no customer id, no room rate, no
    payment status. There is deliberately no field for any of them, so a client
    cannot send one and no handler can accidentally read one. The booking
    reference in the URL plus the session identify everything else, and every
    rupee comes off the booking row the server priced.

    THE KEY IS THE CLIENT'S, ON PURPOSE. It identifies one submission, so a
    double-click, a reload or a retried request after a timeout all carry the
    same value and resolve to the same order.
    """

    idempotency_key: str = Field(min_length=8, max_length=64)


class HotelCheckoutResponse(BaseModel):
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


class HotelReconcileRequest(BaseModel):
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


class HotelReconcileResponse(BaseModel):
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
