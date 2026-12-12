"""What a hotel stay costs. The only place that answers that question.

Same discipline as ``customer_pricing_service.py``: the browser names the
stay — the room, the dates, the party, the add-on codes, a coupon — and never
the price. ``P.hotelPrice()`` in ``booking-products.js`` still exists as the
offline fallback and the first paint; this is a verified port of it, so the
number the customer reviews and the number written to the booking agree.

TAX IS 12%, PORTED UNCHANGED. ``P.hotelPrice()`` has always rounded the room
subtotal to the nearest rupee and taken 12% of it as "Taxes & service" — the
same figure a GST-registered Indian property would actually charge on a room
tariff. Moving the arithmetic server-side is not a reason to invent a new one.
"""
from __future__ import annotations

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from app.models_customer import CustomerHotelRoom
from app.services import customer_hotel_catalog_service as catalog
from app.services import customer_markup_service as markup
from app.services import customer_pricing_service as flight_pricing

TWO_DP = Decimal("0.01")


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


class HotelPricingError(ValueError):
    """A chosen room or add-on does not exist, or a coupon does not apply."""


def nights_between(check_in: dt.date, check_out: dt.date) -> int:
    return max(1, (check_out - check_in).days)


def price_addons(addon_selections: list[dict]) -> tuple[Decimal, list[dict]]:
    """Every hotel add-on is billed once per booking — see the catalogue
    module docstring on why there is no per-guest multiplier here."""
    total = Decimal("0")
    rows: list[dict] = []
    seen = set()

    for sel in addon_selections:
        code = (sel.get("code") or "").strip()
        if not code or code in seen:
            continue
        item = catalog.find_addon(code)
        if item is None:
            raise HotelPricingError(f"'{code}' is not an add-on available on this stay.")
        seen.add(code)
        unit = _money(item["price"])
        total += unit
        rows.append({
            "addon_type": item["addon_type"], "code": item["code"], "name": item["name"],
            "description": item.get("description"), "unit_price": unit, "quantity": 1,
        })

    return _money(total), rows


def quote(
    db: Session,
    *,
    room: CustomerHotelRoom,
    nights: int,
    rooms_count: int,
    rooms: list[CustomerHotelRoom] | None = None,
    plans: list[dict] | None = None,
    addon_selections: list[dict] | None = None,
    coupon_code: str | None = None,
) -> dict:
    """The whole stay, priced from choices alone — used by both
    ``POST /hotel-bookings/quote`` and ``POST /hotel-bookings``.

    ``rooms`` is the per-room form: one entry per room booked, which may be
    different room types. When it is given it is authoritative and each room
    is priced at its own nightly rate. ``room``/``rooms_count`` remain the
    single-type form and are what every existing caller passes, so nothing
    that predates migration 0058 changes behaviour.

    ``plans`` is the per-room RESOLVED rate plan (H2 Phase 2), parallel to
    ``rooms``: each carries ``price_per_night`` (the plan's authoritative nightly
    rate), ``name``, ``meal_plan`` and ``code``. When given, each room is priced
    at its plan's rate and the fare line names the plan. When omitted (every
    pre-Phase-2 caller), each room is priced at its own ``base_price_per_night``
    and labelled exactly as before — byte-for-byte unchanged.
    """
    selected = list(rooms) if rooms else [room] * rooms_count
    if not selected:
        raise HotelPricingError("A stay needs at least one room.")

    # Effective per-room nightly price and (optional) plan, parallel to ``selected``.
    if plans is not None and len(plans) == len(selected):
        unit_prices = [Decimal(str(p["price_per_night"])) for p in plans]
        unit_plans: list[dict | None] = list(plans)
    else:
        unit_prices = [Decimal(str(r.base_price_per_night)) for r in selected]
        unit_plans = [None] * len(selected)

    # Supplier base for the rooms, before our markup.
    supplier_subtotal = _money(sum(unit_prices) * nights)
    # + markup = selling, - festival = the charged subtotal. Inert config
    # (no markup, no active festival) returns selling == supplier and festival 0,
    # so everything below is byte-for-byte what it was.
    pricing_mk = markup.apply(db, service="hotel", base=supplier_subtotal)
    selling_subtotal = pricing_mk["selling"]
    festival_amount = pricing_mk["festival_amount"]
    room_subtotal = pricing_mk["final"]  # charged
    # Taxes stay on the supplier base (markup is our margin, not a taxable fare).
    taxes = _money(supplier_subtotal * Decimal("0.12"))
    addon_total, addon_rows = price_addons(addon_selections or [])

    discount = Decimal("0")
    coupon = None
    coupon_error = None
    if coupon_code:
        try:
            discount, coupon = flight_pricing.validate_coupon(
                db, coupon_code, product_type="hotel",
                is_international=False, amount=room_subtotal,
            )
        except flight_pricing.PricingError as exc:
            coupon_error = str(exc)

    total = _money(room_subtotal + taxes + addon_total - discount)

    # One line per DISTINCT (room type, rate plan): a mixed booking reads
    # "Deluxe Room × 4 nights" / "Premium Room × 4 nights", and two plans on one
    # room type read "Deluxe Room — Breakfast Included" / "Deluxe Room — Room
    # Only" rather than collapsing different prices into one meaningless total.
    nightword = "night" if nights == 1 else "nights"
    grouped: list[dict] = []
    for r, up, pl in zip(selected, unit_prices, unit_plans):
        code = pl.get("code") if pl else None
        key = (r.customer_hotel_room_id, code)
        found = next((g for g in grouped if g["key"] == key), None)
        if found:
            found["count"] += 1
        else:
            grouped.append({"key": key, "room": r, "plan": pl, "unit": up, "count": 1})

    # Room lines are shown at the SELLING rate (markup baked in — it is never a
    # visible line). Scale each by the markup factor, then nudge the last line so
    # the lines sum EXACTLY to the authoritative selling subtotal despite rounding.
    factor = (selling_subtotal / supplier_subtotal) if supplier_subtotal > 0 else Decimal("1")
    lines = []
    for g in grouped:
        r, pl, count = g["room"], g["plan"], g["count"]
        label = r.name
        if pl and pl.get("name") and pl.get("code") not in (None, "DEFAULT"):
            label = f"{r.name} — {pl['name']}"
        label = f"{label} × {nights} {nightword}" + (f" × {count} rooms" if count > 1 else "")
        lines.append({"label": label, "amount": _money(g["unit"] * nights * count * factor)})
    if lines:
        drift = selling_subtotal - sum(l["amount"] for l in lines)
        lines[-1]["amount"] = _money(lines[-1]["amount"] + drift)
    if festival_amount:
        label = pricing_mk["festival_name"] or "Festival discount"
        lines.append({"label": f"{label} ({pricing_mk['festival_percent']}%)", "amount": -festival_amount})
    lines.append({"label": "Taxes & service", "amount": taxes})
    if addon_total:
        lines.append({"label": "Add-ons", "amount": addon_total})
    if discount:
        lines.append({"label": f"Discount ({coupon.code})", "amount": -discount})

    return {
        "currency": "INR",
        "nights": nights,
        "room_subtotal": room_subtotal,
        "supplier_subtotal": supplier_subtotal,
        "markup_detail": {
            "supplier_subtotal": str(supplier_subtotal),
            "selling_subtotal": str(selling_subtotal),
            "festival_percent": pricing_mk["festival_percent"],
            "festival_name": pricing_mk["festival_name"],
        },
        "taxes": taxes,
        "addon_total": addon_total,
        "discount": discount,
        "total_amount": total,
        "original_base": selling_subtotal,
        "festival_discount": festival_amount,
        "festival_percent": pricing_mk["festival_percent"],
        "festival_label": pricing_mk["festival_name"],
        "coupon_code": coupon.code if coupon else None,
        "coupon_title": coupon.title if coupon else None,
        "coupon_error": coupon_error,
        "lines": lines,
        "addon_rows": addon_rows,
    }
