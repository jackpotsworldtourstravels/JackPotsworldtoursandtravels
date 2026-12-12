"""Cab search and fares — the server-side half of ``cab-data.js`` ``priceFor``.

THE SERVER OWNS EVERY RUPEE. A search, a quote and a booking all recompute the
fare from three things only: the trip the customer describes (which places,
when, how many people), the car model they chose, and the rate card in the
database (``customer_cab_fare_rules`` + ``customer_cab_pricing_settings``). No
request carries a price, a distance or a coordinate. A client that sends
``"total": 1`` changes nothing, because nothing here reads one.

WHY THE PLACES ARE A SERVER LIST. Distance drives the fare, so whoever supplies
the coordinates sets the price. ``LOCATIONS`` below is the same Telangana /
Andhra Pradesh gazetteer the frontend demo shipped with (``cab-data.js``); the
customer picks a place by its code and the server looks up where it is. When a
maps API arrives it replaces :func:`distance` and nothing else.

THE ALGORITHM IS THE FRONTEND'S, ROUNDING INCLUDED. ``Math.round`` is
half-up for the non-negative figures a fare is made of, so ``ROUND_HALF_UP``
here gives the same rupee the customer saw in the demo for the same inputs.
"""
from __future__ import annotations

import datetime as dt
import math
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models_customer import (
    CAB_TRIP_TYPES,
    CustomerCabFareRule,
    CustomerCabModel,
    CustomerCabPricingSettings,
    CustomerCabRentalPackage,
    CustomerCoupon,
)
from app.services import customer_pricing_service as coupon_pricing

#: India keeps one offset all year (no DST), so a fixed offset is exact and
#: needs no tz database on the host. Night charges and "days" are IST facts.
IST = dt.timezone(dt.timedelta(hours=5, minutes=30), "IST")

CURRENCY = "INR"
MAX_PASSENGERS = 7
MAX_ROUND_TRIP_DAYS = 30
DEFAULT_RENTAL_PACKAGE = "8h80"

#: (code, name, sub, kind, lat, lng) — mirrors ``LOCATIONS`` in cab-data.js.
_LOCATION_ROWS: tuple[tuple[str, str, str, str, float, float], ...] = (
    ("hyd-city", "Hyderabad (City Centre)", "Hyderabad, Telangana", "city", 17.3850, 78.4867),
    ("hyd-rgia", "Rajiv Gandhi International Airport (HYD)", "Shamshabad, Hyderabad", "airport", 17.2403, 78.4294),
    ("hyd-secbad", "Secunderabad Railway Station", "Secunderabad, Hyderabad", "station", 17.4337, 78.5016),
    ("hyd-nampally", "Hyderabad Deccan (Nampally) Station", "Nampally, Hyderabad", "station", 17.3924, 78.4675),
    ("hyd-hitec", "HITEC City", "Madhapur, Hyderabad", "area", 17.4474, 78.3762),
    ("hyd-gachi", "Gachibowli", "Hyderabad, Telangana", "area", 17.4401, 78.3489),
    ("hyd-banjara", "Banjara Hills", "Hyderabad, Telangana", "area", 17.4156, 78.4347),
    ("hyd-jubilee", "Jubilee Hills", "Hyderabad, Telangana", "area", 17.4325, 78.4071),
    ("hyd-kukat", "Kukatpally", "Hyderabad, Telangana", "area", 17.4948, 78.3996),
    ("hyd-ameer", "Ameerpet", "Hyderabad, Telangana", "area", 17.4375, 78.4482),
    ("hyd-charminar", "Charminar", "Old City, Hyderabad", "landmark", 17.3616, 78.4747),
    ("hyd-lbnagar", "LB Nagar", "Hyderabad, Telangana", "area", 17.3457, 78.5522),
    ("hyd-ramoji", "Ramoji Film City", "Abdullapurmet, Telangana", "landmark", 17.2543, 78.6808),
    ("tg-warangal", "Warangal", "Telangana", "city", 17.9689, 79.5941),
    ("tg-karimnagar", "Karimnagar", "Telangana", "city", 18.4386, 79.1288),
    ("tg-nizamabad", "Nizamabad", "Telangana", "city", 18.6725, 78.0941),
    ("tg-khammam", "Khammam", "Telangana", "city", 17.2473, 80.1514),
    ("tg-nalgonda", "Nalgonda", "Telangana", "city", 17.0575, 79.2671),
    ("tg-mahbub", "Mahabubnagar", "Telangana", "city", 16.7488, 77.9855),
    ("tg-adilabad", "Adilabad", "Telangana", "city", 19.6641, 78.5320),
    ("tg-siddipet", "Siddipet", "Telangana", "city", 18.1018, 78.8520),
    ("tg-yadadri", "Yadagirigutta (Yadadri Temple)", "Yadadri Bhuvanagiri, Telangana", "landmark", 17.5850, 78.9450),
    ("tg-bhadra", "Bhadrachalam", "Bhadradri Kothagudem, Telangana", "landmark", 17.6688, 80.8936),
    ("tg-basar", "Basar (Gnana Saraswati Temple)", "Nirmal, Telangana", "landmark", 18.8810, 77.9530),
    ("ap-vijayawada", "Vijayawada", "Andhra Pradesh", "city", 16.5062, 80.6480),
    ("ap-vga", "Vijayawada Airport (VGA)", "Gannavaram, Andhra Pradesh", "airport", 16.5304, 80.7968),
    ("ap-amaravati", "Amaravati", "Guntur district, Andhra Pradesh", "city", 16.5131, 80.5165),
    ("ap-guntur", "Guntur", "Andhra Pradesh", "city", 16.3067, 80.4365),
    ("ap-vizag", "Visakhapatnam", "Andhra Pradesh", "city", 17.6868, 83.2185),
    ("ap-vtz", "Visakhapatnam Airport (VTZ)", "Visakhapatnam, Andhra Pradesh", "airport", 17.7212, 83.2245),
    ("ap-araku", "Araku Valley", "Alluri Sitharama Raju, Andhra Pradesh", "landmark", 18.3273, 82.8775),
    ("ap-tirupati", "Tirupati", "Andhra Pradesh", "city", 13.6288, 79.4192),
    ("ap-tir", "Tirupati Airport (TIR)", "Renigunta, Andhra Pradesh", "airport", 13.6325, 79.5433),
    ("ap-tirumala", "Tirumala (Sri Venkateswara Temple)", "Tirupati, Andhra Pradesh", "landmark", 13.6833, 79.3474),
    ("ap-kalahasti", "Srikalahasti", "Tirupati district, Andhra Pradesh", "landmark", 13.7490, 79.6984),
    ("ap-srisailam", "Srisailam", "Nandyal, Andhra Pradesh", "landmark", 16.0730, 78.8680),
    ("ap-nellore", "Nellore", "Andhra Pradesh", "city", 14.4426, 79.9865),
    ("ap-kurnool", "Kurnool", "Andhra Pradesh", "city", 15.8281, 78.0373),
    ("ap-rajahmundry", "Rajahmundry", "East Godavari, Andhra Pradesh", "city", 17.0005, 81.8040),
    ("ap-rja", "Rajahmundry Airport (RJA)", "Madhurapudi, Andhra Pradesh", "airport", 17.1104, 81.8182),
    ("ap-kakinada", "Kakinada", "Andhra Pradesh", "city", 16.9891, 82.2475),
    ("ap-anantapur", "Anantapur", "Andhra Pradesh", "city", 14.6819, 77.6006),
    ("ap-puttaparthi", "Puttaparthi", "Sri Sathya Sai, Andhra Pradesh", "landmark", 14.1652, 77.8117),
)
LOCATIONS: tuple[dict[str, Any], ...] = tuple(
    {"code": r[0], "name": r[1], "sub": r[2], "kind": r[3], "lat": r[4], "lng": r[5]} for r in _LOCATION_ROWS
)
LOCATION_BY_CODE: dict[str, dict[str, Any]] = {loc["code"]: loc for loc in LOCATIONS}
LOCATION_KINDS = ("city", "airport", "station", "area", "landmark")
#: Roads wind more in the hills; cab-data.js adds 0.25 to the road factor.
HILLY = frozenset({"ap-araku", "ap-srisailam", "ap-tirumala"})

TRIP_LABELS = {"oneway": "One Way", "round": "Round Trip", "rental": "Local Rental", "airport": "Airport Transfer"}


class CabPricingError(ValueError):
    """The trip cannot be priced as described. The message is customer-safe."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _round(value) -> Decimal:
    """``Math.round`` for the non-negative figures a fare is made of."""
    return _d(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def _num(value: Decimal) -> int | float:
    """A Decimal as the plainest JSON number: whole rupees as int."""
    return int(value) if value == value.to_integral_value() else float(value)


def to_ist(value: dt.datetime) -> dt.datetime:
    """A pickup time as an aware IST datetime. A naive value — what an HTML
    date+time input produces — is read as IST, the only zone this service runs in."""
    if value.tzinfo is None:
        return value.replace(tzinfo=IST)
    return value.astimezone(IST)


def search_locations(q: str | None = None, *, kind: str | None = None, limit: int = 50) -> list[dict]:
    """Same ranking as ``searchLocations`` in cab-data.js: name prefix, then
    name substring, then the sub-line. Coordinates are not returned — the
    client never needs them, and not sending them keeps them off the wire."""
    rows = [loc for loc in LOCATIONS if not kind or loc["kind"] == kind]
    s = (q or "").strip().lower()
    if s:
        scored = []
        for loc in rows:
            name, sub = loc["name"].lower(), loc["sub"].lower()
            score = 0 if name.startswith(s) else 1 if s in name else 2 if s in sub else 9
            if score < 9:
                scored.append((score, loc))
        scored.sort(key=lambda x: x[0])
        rows = [loc for _, loc in scored]
    return [{k: loc[k] for k in ("code", "name", "sub", "kind")} for loc in rows[:limit]]


def _location(code: str | None, label: str) -> dict:
    loc = LOCATION_BY_CODE.get((code or "").strip())
    if loc is None:
        raise CabPricingError(f"Choose a {label} location from the list.")
    return loc


def distance(from_code: str, to_code: str) -> tuple[int, int]:
    """(road km, minutes) — ``distance()`` in cab-data.js, exactly."""
    a, b = LOCATION_BY_CODE.get(from_code), LOCATION_BY_CODE.get(to_code)
    if not a or not b or a is b:
        return 0, 0
    rad = math.radians
    d_lat, d_lng = rad(b["lat"] - a["lat"]), rad(b["lng"] - a["lng"])
    h = math.sin(d_lat / 2) ** 2 + math.cos(rad(a["lat"])) * math.cos(rad(b["lat"])) * math.sin(d_lng / 2) ** 2
    crow = 2 * 6371 * math.asin(math.sqrt(h))
    hilly = from_code in HILLY or to_code in HILLY
    factor = (1.35 if crow < 60 else 1.2) + (0.25 if hilly else 0)
    km = max(5, int(_round(Decimal(repr(crow * factor)) / 5)) * 5)
    speed = 32 if km <= 40 else (40 if hilly else 55)
    mins = int(_round(Decimal(repr(km / speed * 60 + (10 if km <= 40 else 20)))))
    return km, mins


# ---------------------------------------------------------------------------
# The rate card
# ---------------------------------------------------------------------------
def settings_row(db: Session) -> CustomerCabPricingSettings:
    row = db.get(CustomerCabPricingSettings, 1)
    if row is None:
        # Seeded by 0110; missing only if someone deleted it. Refuse rather
        # than invent a rate card.
        raise CabPricingError("Cab fares are not configured yet. Please try again later.")
    return row


def fare_rules(db: Session) -> dict[str, CustomerCabFareRule]:
    return {r.category: r for r in db.execute(select(CustomerCabFareRule)).scalars()}


def active_models(db: Session) -> list[CustomerCabModel]:
    return list(db.execute(
        select(CustomerCabModel).where(CustomerCabModel.is_active.is_(True))
        .order_by(CustomerCabModel.sort_order, CustomerCabModel.customer_cab_model_id)
    ).scalars())


def get_active_model(db: Session, code: str | None) -> CustomerCabModel:
    model = db.execute(
        select(CustomerCabModel).where(
            CustomerCabModel.code == (code or "").strip(), CustomerCabModel.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if model is None:
        raise CabPricingError("That car is not available. Please choose another.")
    return model


def rental_packages(db: Session) -> list[CustomerCabRentalPackage]:
    return list(db.execute(
        select(CustomerCabRentalPackage).where(CustomerCabRentalPackage.is_active.is_(True))
        .order_by(CustomerCabRentalPackage.sort_order, CustomerCabRentalPackage.hours)
    ).scalars())


def policy_snapshot(settings: CustomerCabPricingSettings) -> dict:
    """What is frozen onto a booking: the rules its cancellation is judged by."""
    return {
        "free_cancel_hours": int(settings.free_cancel_hours),
        "partial_charge_pct": _num(_d(settings.partial_charge_pct)),
        "no_refund_hours": int(settings.no_refund_hours),
        "pricing_version": int(settings.pricing_version),
    }


def options(db: Session) -> dict:
    from app.services import cab_supplier_service as _cab_supplier  # local: avoid a hard import cycle
    s = settings_row(db)
    return {
        "tripjack_enabled": _cab_supplier.tripjack_enabled(),
        "trip_types": [{"code": t, "label": TRIP_LABELS[t]} for t in CAB_TRIP_TYPES],
        "rental_packages": [
            {"code": p.code, "hours": p.hours, "included_km": p.included_km,
             "label": f"{p.hours} hrs · {p.included_km} km"}
            for p in rental_packages(db)
        ],
        "max_passengers": MAX_PASSENGERS,
        "min_lead_minutes": int(s.min_lead_minutes),
        "max_advance_days": int(s.max_advance_days),
        "max_round_trip_days": MAX_ROUND_TRIP_DAYS,
        "night_hours": {"start": int(s.night_start_hour), "end": int(s.night_end_hour)},
        "gst_pct": _num(_d(s.gst_pct)),
        "cancellation_policy": policy_snapshot(s),
        "currency": CURRENCY,
    }


# ---------------------------------------------------------------------------
# The trip
# ---------------------------------------------------------------------------
def resolve_trip(db: Session, criteria: dict, *, now: dt.datetime | None = None) -> dict:
    """Validate a described trip and resolve everything pricing needs.

    ``criteria`` keys: trip_type, pickup_code, drop_code, pickup_at, return_date,
    rental_package_code, passengers. Raises :class:`CabPricingError`.
    """
    settings = settings_row(db)
    trip_type = (criteria.get("trip_type") or "").strip()
    if trip_type not in CAB_TRIP_TYPES:
        raise CabPricingError("Choose a trip type: one way, round trip, rental or airport transfer.")

    passengers = int(criteria.get("passengers") or 1)
    if not 1 <= passengers <= MAX_PASSENGERS:
        raise CabPricingError(f"A cab carries 1 to {MAX_PASSENGERS} passengers.")

    pickup = _location(criteria.get("pickup_code"), "pickup")
    drop = None
    if trip_type != "rental":
        drop = _location(criteria.get("drop_code"), "drop")
        if drop["code"] == pickup["code"]:
            raise CabPricingError("Pickup and drop must be different places.")
    elif criteria.get("drop_code"):
        raise CabPricingError("A local rental has no drop location.")

    airport_direction = None
    if trip_type == "airport":
        if pickup["kind"] == "airport":
            airport_direction = "from_airport"
        elif drop["kind"] == "airport":
            airport_direction = "to_airport"
        else:
            raise CabPricingError("An airport transfer must start or end at an airport.")

    raw_at = criteria.get("pickup_at")
    if not isinstance(raw_at, dt.datetime):
        raise CabPricingError("Choose a pickup date and time.")
    pickup_at = to_ist(raw_at)
    now = to_ist(now or dt.datetime.now(dt.timezone.utc))
    if pickup_at < now + dt.timedelta(minutes=int(settings.min_lead_minutes)):
        mins = int(settings.min_lead_minutes)
        raise CabPricingError(f"Pickup must be at least {mins} minutes from now.")
    if pickup_at > now + dt.timedelta(days=int(settings.max_advance_days)):
        raise CabPricingError(f"Cabs can be booked up to {int(settings.max_advance_days)} days ahead.")

    return_date = criteria.get("return_date")
    days = 1
    if trip_type == "round":
        if not isinstance(return_date, dt.date):
            raise CabPricingError("Choose a return date for a round trip.")
        if return_date < pickup_at.date():
            raise CabPricingError("The return date cannot be before the pickup date.")
        days = (return_date - pickup_at.date()).days + 1
        if days > MAX_ROUND_TRIP_DAYS:
            raise CabPricingError(f"A round trip can last at most {MAX_ROUND_TRIP_DAYS} days.")
    elif return_date:
        raise CabPricingError("Only a round trip has a return date.")

    package = None
    if trip_type == "rental":
        code = (criteria.get("rental_package_code") or DEFAULT_RENTAL_PACKAGE).strip()
        package = next((p for p in rental_packages(db) if p.code == code), None)
        if package is None:
            raise CabPricingError("That rental package is not available.")
    elif criteria.get("rental_package_code"):
        raise CabPricingError("Only a local rental has a rental package.")

    if package is not None:
        km, mins = int(package.included_km), int(package.hours) * 60
    else:
        km, mins = distance(pickup["code"], drop["code"])

    return {
        "trip_type": trip_type, "pickup": pickup, "drop": drop, "pickup_at": pickup_at,
        "return_date": return_date if trip_type == "round" else None, "days": days,
        "airport_direction": airport_direction, "package": package, "passengers": passengers,
        "distance_km": km, "duration_min": mins, "settings": settings,
    }


def _is_night(pickup_at: dt.datetime, settings) -> bool:
    h = to_ist(pickup_at).hour
    return h >= int(settings.night_start_hour) or h < int(settings.night_end_hour)


def price_model(trip: dict, model: CustomerCabModel, rule: CustomerCabFareRule) -> dict:
    """``priceFor`` from cab-data.js. Every figure is a Decimal of whole rupees
    (``per_km`` keeps one decimal, as the frontend's did)."""
    s = trip["settings"]
    km = Decimal(trip["distance_km"])
    days = trip["days"]
    mult = _d(model.fare_multiplier)
    t = trip["trip_type"]

    billable = km
    driver_allowance = toll = airport_fee = Decimal(0)
    if t == "oneway":
        driver_allowance = _d(rule.driver_allowance) if km > 80 else Decimal(0)
        toll = _round(km / 100 * _d(rule.toll_per_100km))
    elif t == "round":
        billable = max(km * 2, Decimal(int(s.min_km_per_day) * days))
        driver_allowance = _d(rule.driver_allowance) * days
        toll = _round(km * 2 / 100 * _d(rule.toll_per_100km))
    elif t == "rental":
        driver_allowance = _d(rule.driver_allowance) if trip["package"].hours >= 8 else Decimal(0)
    elif t == "airport":
        airport_fee = _d(s.airport_fee)
        toll = _round(km / 100 * _d(rule.toll_per_100km)) if km > 30 else Decimal(0)

    base_fare = _round(_d(rule.base_fare) * mult)
    per_km = (_d(rule.per_km) * mult * 10).quantize(Decimal("1"), rounding=ROUND_HALF_UP) / 10
    km_charge = _round(per_km * billable)
    night = _round(rule.night_charge) if _is_night(trip["pickup_at"], s) else Decimal(0)
    driver_allowance, airport_fee = _round(driver_allowance), _round(airport_fee)
    subtotal = base_fare + km_charge + driver_allowance + night + toll + airport_fee
    gst_pct = _d(s.gst_pct)
    gst = _round(subtotal * gst_pct / 100)
    return {
        "distance_km": km, "duration_min": trip["duration_min"], "billable_km": billable,
        "days": days, "per_km": per_km, "base_fare": base_fare, "km_charge": km_charge,
        "driver_allowance": driver_allowance, "night_charge": night, "toll_charge": toll,
        "airport_fee": airport_fee, "subtotal": subtotal, "gst_pct": gst_pct, "gst": gst,
        "discount": Decimal(0), "coupon_code": None, "total": subtotal + gst,
        "extra_km_rate": per_km.to_integral_value(rounding=ROUND_CEILING),
        "extra_hour_rate": _round(_d(rule.per_km) * mult) * 10,
        "rental_package_code": trip["package"].code if trip["package"] is not None else None,
        "currency": CURRENCY, "pricing_version": int(s.pricing_version),
    }


def inclusions(trip: dict, model: CustomerCabModel, fare: dict) -> dict:
    """``inclusions()`` from cab-data.js — what the fare covers and what it does not."""
    inc: list[str] = []
    exc: list[str] = []
    s = trip["settings"]
    if trip["trip_type"] == "rental":
        pkg = trip["package"]
        inc += [f"{pkg.hours} hours and {pkg.included_km} km of usage", "Fuel charges"]
        if fare["driver_allowance"]:
            inc.append("Driver allowance")
        exc += [f"Extra km at ₹{fare['extra_km_rate']}/km", f"Extra hour at ₹{fare['extra_hour_rate']}/hr",
                "Tolls, parking and state permits"]
    else:
        km = _num(fare["billable_km"])
        inc += [f"{km} km" + (f" (minimum {int(s.min_km_per_day)} km/day)" if trip["trip_type"] == "round" else ""),
                "Fuel charges"]
        if fare["driver_allowance"]:
            inc.append("Driver allowance")
        if fare["toll_charge"]:
            inc.append("Tolls and state tax (estimated)")
        if fare["airport_fee"]:
            inc.append("Airport entry and parking")
        if fare["night_charge"]:
            inc.append(f"Night charges (pickup {int(s.night_start_hour)}:00 – {int(s.night_end_hour)}:00)")
        exc.append(f"Extra km beyond {km} km at ₹{fare['extra_km_rate']}/km")
        if not fare["toll_charge"]:
            exc.append("Tolls and state tax, if any")
        exc += ["Parking at the destination", "Waiting beyond 45 minutes at ₹100 per 30 min"]
    inc.append(f"GST ({_num(fare['gst_pct'])}%)")
    if not model.has_ac:
        exc.append("Air conditioning (this is a Non-AC car)")
    return {"inclusions": inc, "exclusions": exc}


# ---------------------------------------------------------------------------
# Coupons — the shared validator, plus the cab-only rules
# ---------------------------------------------------------------------------
def _trip_types(coupon: CustomerCoupon) -> list[str]:
    return [t.strip() for t in (coupon.trip_types or "").split(",") if t.strip()]


def apply_coupon(db: Session, code: str, fare: dict, trip_type: str) -> tuple[Decimal, CustomerCoupon]:
    """Resolve a coupon against a server-priced fare. Raises
    :class:`CabPricingError` with a customer-safe reason.

    The shared ``validate_coupon`` enforces active, usage cap, validity dates,
    minimum spend and the percent/flat/max rules. What it cannot know is
    checked here first: that the coupon is meant for cabs (its own message for a
    product mismatch names flights) and the coupon's ``trip_types``. The
    discount is taken off subtotal + GST, rounded to whole rupees, and always
    leaves at least ₹1 to pay — the frontend demo's rule.
    """
    cleaned = (code or "").strip().upper()
    if not cleaned:
        raise CabPricingError("Enter a coupon code.")
    base = fare["subtotal"] + fare["gst"]

    coupon = db.execute(
        select(CustomerCoupon).where(func.upper(CustomerCoupon.code) == cleaned)
    ).scalar_one_or_none()
    if coupon is not None and coupon.is_active:
        # Only for an ACTIVE code: an inactive one must read exactly like an
        # unknown one (the shared validator's anti-enumeration rule).
        if (coupon.product_type and coupon.product_type != "cab") or coupon.international_only or coupon.airline:
            raise CabPricingError(f"{cleaned} does not apply to cab bookings.")
        allowed = _trip_types(coupon)
        if allowed and trip_type not in allowed:
            names = " / ".join(TRIP_LABELS.get(t, t) for t in allowed)
            raise CabPricingError(f"{cleaned} applies only to {names} bookings.")

    try:
        discount, coupon = coupon_pricing.validate_coupon(
            db, cleaned, product_type="cab", is_international=False, amount=base,
        )
    except coupon_pricing.PricingError as exc:
        raise CabPricingError(str(exc)) from exc

    discount = min(_round(discount), base - 1)
    if discount <= 0:
        raise CabPricingError(f"{cleaned} does not reduce this fare.")
    return discount, coupon


def with_coupon(db: Session, fare: dict, code: str | None, trip_type: str) -> tuple[dict, str | None]:
    """The fare with a coupon applied, and the reason if it could not be.
    ``(fare, None)`` when no code was sent."""
    out = dict(fare)
    if not (code or "").strip():
        return out, None
    try:
        discount, coupon = apply_coupon(db, code, fare, trip_type)
    except CabPricingError as exc:
        return out, str(exc)
    out["discount"] = discount
    out["coupon_code"] = coupon.code.upper()
    out["total"] = fare["subtotal"] + fare["gst"] - discount
    return out, None


def available_coupons(db: Session, trip_type: str | None = None) -> list[dict]:
    rows = coupon_pricing.available_coupons(db, product_type="cab")
    out = []
    for c in rows:
        if c.international_only or c.airline:
            continue
        allowed = _trip_types(c)
        if trip_type and allowed and trip_type not in allowed:
            continue
        out.append({
            "code": c.code.upper(), "title": c.title, "description": c.description,
            "discount_type": c.discount_type, "discount_value": _num(_d(c.discount_value)),
            "max_discount": _num(_d(c.max_discount)) if c.max_discount is not None else None,
            "min_amount": _num(_d(c.min_amount)) if c.min_amount is not None else None,
            "trip_types": allowed or None, "valid_to": c.valid_to,
        })
    return out


# ---------------------------------------------------------------------------
# Search and quote
# ---------------------------------------------------------------------------
def fare_json(fare: dict) -> dict:
    """A fare as plain JSON numbers — for responses and the booking snapshot."""
    return {k: (_num(v) if isinstance(v, Decimal) else v) for k, v in fare.items()}


def model_json(model: CustomerCabModel) -> dict:
    return {
        "code": model.code, "name": model.name, "category": model.category, "seats": model.seats,
        "luggage": model.luggage, "has_ac": model.has_ac, "fuel": model.fuel,
        "is_exact_model": model.is_exact_model,
        "rating": float(model.rating) if model.rating is not None else None,
    }


def trip_json(trip: dict) -> dict:
    def place(loc):
        return {k: loc[k] for k in ("code", "name", "sub", "kind")} if loc else None

    return {
        "trip_type": trip["trip_type"], "pickup": place(trip["pickup"]), "drop": place(trip["drop"]),
        "pickup_at": trip["pickup_at"].isoformat(), "return_date": trip["return_date"],
        "days": trip["days"], "airport_direction": trip["airport_direction"],
        "rental_package_code": trip["package"].code if trip["package"] is not None else None,
        "passengers": trip["passengers"], "distance_km": trip["distance_km"],
        "duration_min": trip["duration_min"],
    }


def search(db: Session, criteria: dict) -> dict:
    """Every active car that seats the party, priced. Cheapest first within
    the admin's own model order is left to the client; this keeps sort_order."""
    trip = resolve_trip(db, criteria)
    rules = fare_rules(db)
    results = []
    for model in active_models(db):
        rule = rules.get(model.category)
        if rule is None or model.seats < trip["passengers"]:
            continue
        fare = price_model(trip, model, rule)
        results.append({**model_json(model), "fare": fare_json(fare), **inclusions(trip, model, fare)})
    return {"trip": trip_json(trip), "results": results}


def price_trip(db: Session, criteria: dict, model_code: str, coupon_code: str | None) -> dict:
    """One model, fully priced, with an optional coupon. The single function a
    quote, a coupon check and a booking all go through, so they cannot disagree."""
    trip = resolve_trip(db, criteria)
    model = get_active_model(db, model_code)
    if model.seats < trip["passengers"]:
        raise CabPricingError(
            f"The {model.name} seats {model.seats}; choose a bigger car for {trip['passengers']} passengers."
        )
    rule = fare_rules(db).get(model.category)
    if rule is None:
        raise CabPricingError("That car is not available. Please choose another.")
    fare = price_model(trip, model, rule)
    priced, coupon_error = with_coupon(db, fare, coupon_code, trip["trip_type"])
    return {"trip": trip, "model": model, "fare": priced, "coupon_error": coupon_error,
            "policy": policy_snapshot(trip["settings"]), **inclusions(trip, model, fare)}
