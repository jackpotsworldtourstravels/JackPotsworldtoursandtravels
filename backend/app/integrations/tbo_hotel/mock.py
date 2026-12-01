"""A MOCK TBO hotel supplier — real adapter shape, no network, no credentials.

The hotel analogue of :mod:`app.integrations.tbo.mock`. ``HOTEL_SUPPLIER=mock``
exercises the full customer -> API -> adapter -> frontend path for hotels while
TBO stays credential- and IP-whitelist-blocked. It is a drop-in for
:class:`app.integrations.tbo_hotel.client.TBOHotelClient` on the search +
static-content path: it returns Search results through the SAME
``schemas.parse_search`` the live client uses, and HotelDetails in TBO Holidays'
own wire shape for ``mapper.static_content`` to parse.

A real TBO hotel Search is keyed by HotelCode and needs a city -> codes
resolution step first (CityList -> TBOHotelCodeList). The mock skips that: a
customer searches by CITY, so this synthesizes a deterministic set of hotels for
the destination and returns both their availability and their static content.

IT IS CLEARLY MOCK. The service stamps ``provider="mock"`` on every result; no
real hotel is named, no real image is served (the UI shows its professional
fallback), and it MUST NOT be selected in production.
"""
from __future__ import annotations

import hashlib
from typing import Any, Mapping, Sequence

from app.integrations.tbo_hotel import schemas
from app.services import supplier_log_service

# Neutral, fictional property-name parts so nothing resembles a real hotel.
_PREFIX = ("Grand", "Royal", "Imperial", "Signature", "Harbour", "Garden")
_MIDDLE = ("Orchid", "Palm", "Lotus", "Pearl", "Sapphire", "Cedar")
_SUFFIX = ("Residency", "Suites", "Hotel & Spa", "Grand", "Inn", "Boutique")
_MEALS = ("Room_Only", "Breakfast", "Breakfast_And_Dinner", "All_Inclusive")
_AMENITIES = (
    "Free Wi-Fi", "Swimming Pool", "Fitness Centre", "Restaurant", "Bar",
    "Room Service", "Air Conditioning", "Parking", "Airport Shuttle", "Spa",
)


def _seed(city: str) -> int:
    return int(hashlib.sha256(city.lower().encode()).hexdigest()[:8], 16)


def _code(city: str, i: int) -> str:
    return f"MOCK-{_seed(city) % 100000:05d}-{i}"


def _rooms_raw(code: str, rng: int, i: int, base: float) -> list[dict]:
    """Two or three rate plans per hotel, varied meal/refundable/price."""
    plans = 2 + ((rng >> i) % 2)
    rooms = []
    for p in range(plans):
        meal = _MEALS[(rng + i + p) % len(_MEALS)]
        refundable = ((rng >> (i + p)) & 1) == 1
        total = round(base + p * 1500 + (p * base * 0.12), 2)
        tax = round(total * 0.12, 2)
        rooms.append({
            "BookingCode": f"{code}!{p}",
            "Name": [f"{'Deluxe' if p == 0 else 'Premier' if p == 1 else 'Suite'} Room"],
            "MealType": meal,
            "IsRefundable": refundable,
            "TotalFare": total,
            "TotalTax": tax,
            "BasePrice": round(total - tax, 2),
            "NetAmount": total,
            "CancelPolicies": [
                {"FromDate": "", "ChargeType": "Percentage",
                 "CancellationCharge": 0 if refundable else 100}
            ],
        })
    return rooms


def _hotels(city: str, count: int = 6) -> list[dict]:
    rng = _seed(city)
    out = []
    for i in range(count):
        base = float(3500 + ((rng >> (i + 2)) % 60) * 150)
        code = _code(city, i)
        out.append({
            "HotelCode": code,
            "Currency": "INR",
            "Rooms": _rooms_raw(code, rng, i, base),
        })
    return out


def _name(city: str, i: int) -> str:
    rng = _seed(city)
    return f"{_PREFIX[(rng + i) % len(_PREFIX)]} {_MIDDLE[(rng >> i) % len(_MIDDLE)]} {_SUFFIX[(rng >> (i + 1)) % len(_SUFFIX)]}"


class MockTBOHotelClient:
    """A stand-in for :class:`TBOHotelClient` on the search + static path."""

    @staticmethod
    def is_configured() -> bool:
        return True

    def search(self, *, city: str, **_: Any) -> tuple[schemas.TBOHotelOption, ...]:
        payload = {"Status": {"Code": 200}, "HotelResult": _hotels(city)}
        supplier_log_service.record(
            supplier="mock", operation="/Search", status="200",
            duration_ms=0, correlation_id=f"MOCK-HOTEL-{_seed(city):08x}",
            detail=f"{city} ({len(payload['HotelResult'])} hotels)",
        )
        return schemas.parse_search(payload)

    def hotel_details(self, hotel_codes: str | Sequence[Any], *, city: str = "", **_: Any) -> dict:
        codes = hotel_codes.split(",") if isinstance(hotel_codes, str) else [str(c) for c in hotel_codes]
        rng = _seed(city or "x")
        details = []
        for i, code in enumerate(codes):
            details.append({
                "HotelCode": code,
                "HotelName": _name(city or "City", i),
                "HotelRating": ("ThreeStar", "FourStar", "FiveStar")[(rng + i) % 3],
                "Address": f"{100 + i} Marine Drive, {city}" if city else f"Central {code}",
                "CityName": city or None,
                "CountryName": "India",
                "Description": "A comfortable stay with modern amenities. (Sample supplier data.)",
                # No image URLs: the frontend shows its professional fallback
                # rather than any fabricated photo of a real property.
                "Images": [],
                "HotelFacilities": list(_AMENITIES[: 5 + (rng + i) % 5]),
                "Latitude": None,
                "Longitude": None,
            })
        supplier_log_service.record(
            supplier="mock", operation="/Hoteldetails", status="200",
            duration_ms=0, correlation_id=f"MOCK-HOTEL-{rng:08x}",
            detail=f"{len(details)} hotel content records",
        )
        return {"Status": {"Code": 200}, "HotelDetails": details}
