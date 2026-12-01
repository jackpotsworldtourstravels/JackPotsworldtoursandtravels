"""A MOCK TBO flight supplier — real adapter shape, no network, no credentials.

WHY THIS EXISTS. ``FLIGHT_SUPPLIER=tbo`` cannot return live results until TBO
issues credentials AND whitelists the server's egress IP AND the integration is
certified — all of which are external, ops-owned steps. Until then there is no
way to exercise the full customer -> API -> adapter -> frontend path end to end.

``FLIGHT_SUPPLIER=mock`` fills exactly that gap. This client is a drop-in for
:class:`app.integrations.tbo.client.TBOFlightClient` on the SEARCH path: it
builds responses in TBO's own wire shape and returns them through the SAME
``schemas.parse_search`` and ``mapper.results_to_flights`` the live client uses,
so the only thing replaced is the HTTP transport. Flip the env var to ``tbo``
with real credentials later and the identical code path serves live results.

IT IS CLEARLY MOCK. Every envelope the service builds from this carries
``provider="mock"``, and the search wrapper stamps a ``_mock`` marker onto each
result so the UI can label it and nothing is ever mistaken for a real sale.
It takes no money, holds no inventory, and MUST NOT be selected in production.
"""
from __future__ import annotations

import datetime as dt
import hashlib
from typing import Any, Mapping, Sequence

from app.integrations.tbo import schemas
from app.services import supplier_log_service

# A small IATA -> city map so mock routes read naturally. Unknown codes fall
# back to the code itself — never a fabricated city name.
_CITY = {
    "HYD": "Hyderabad", "DEL": "Delhi", "BOM": "Mumbai", "BLR": "Bengaluru",
    "MAA": "Chennai", "CCU": "Kolkata", "GOI": "Goa", "COK": "Kochi",
    "PNQ": "Pune", "AMD": "Ahmedabad", "JAI": "Jaipur", "DXB": "Dubai",
    "SIN": "Singapore", "AUH": "Abu Dhabi", "DOH": "Doha", "MCT": "Muscat",
}

# The carriers a mock board draws from. (code, name, is_lcc, cabin_baggage,
# check_in_baggage). Deliberately a mix of LCC and full-service so refundable
# and baggage vary across rows the way a real board does.
_CARRIERS = (
    ("AI", "Air India", False, "7 KG", "25 KG"),
    ("6E", "IndiGo", True, "7 KG", "15 KG"),
    ("UK", "Vistara", False, "7 KG", "20 KG"),
    ("SG", "SpiceJet", True, "7 KG", "15 KG"),
    ("QP", "Akasa Air", True, "7 KG", "15 KG"),
)


def _city(code: str | None) -> str | None:
    if not code:
        return None
    return _CITY.get(code.upper(), code.upper())


def _hhmm(base: dt.datetime, minutes: int) -> str:
    return (base + dt.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%S")


def _seed(route: str, date: str) -> int:
    """A stable per-route/date seed so the same search always yields the same
    board (tests and the UI both depend on that determinism)."""
    digest = hashlib.sha256(f"{route}|{date}".encode()).hexdigest()
    return int(digest[:8], 16)


def _airport(code: str | None, when: str) -> dict:
    return {
        "Airport": {
            "AirportCode": (code or "").upper() or None,
            "AirportName": None,
            "Terminal": None,
            "CityCode": (code or "").upper() or None,
            "CityName": _city(code),
        },
        # DepTime/ArrTime are read off the Origin/Destination node, not Airport.
        "DepTime": when,
        "ArrTime": when,
    }


def _result(
    *, idx: int, origin: str, destination: str, dep: dt.datetime,
    carrier: tuple, dep_offset: int, duration: int, stops: int,
    base: float, tax: float, refundable: bool,
) -> dict:
    code, name, is_lcc, cabin_bag, checkin_bag = carrier
    dep_at = dep + dt.timedelta(minutes=dep_offset)
    segments: list[dict] = []
    if stops == 0:
        segments.append({
            "Airline": {"AirlineCode": code, "AirlineName": name, "FlightNumber": f"{100 + idx * 7}"},
            "CabinClass": 2,
            "Baggage": checkin_bag,
            "CabinBaggage": cabin_bag,
            "Duration": duration,
            "Origin": _airport(origin, _hhmm(dep_at, 0)),
            "Destination": _airport(destination, _hhmm(dep_at, duration)),
        })
    else:
        # One stop at a plausible hub; split the duration with a layover.
        hub = "DEL" if origin.upper() != "DEL" and destination.upper() != "DEL" else "BOM"
        leg1 = duration // 2 - 30
        layover = 60
        leg2 = duration - leg1 - layover
        segments.append({
            "Airline": {"AirlineCode": code, "AirlineName": name, "FlightNumber": f"{100 + idx * 7}"},
            "CabinClass": 2, "Baggage": checkin_bag, "CabinBaggage": cabin_bag, "Duration": leg1,
            "Origin": _airport(origin, _hhmm(dep_at, 0)),
            "Destination": _airport(hub, _hhmm(dep_at, leg1)),
        })
        segments.append({
            "Airline": {"AirlineCode": code, "AirlineName": name, "FlightNumber": f"{200 + idx * 7}"},
            "CabinClass": 2, "Baggage": checkin_bag, "CabinBaggage": cabin_bag, "Duration": leg2,
            "Origin": _airport(hub, _hhmm(dep_at, leg1 + layover)),
            "Destination": _airport(destination, _hhmm(dep_at, duration)),
        })
    published = round(base + tax + (base * 0.08), 2)  # a gross before the net
    offered = round(base + tax, 2)
    return {
        "ResultIndex": f"MOCK-{idx}",
        "Source": 99,  # a reserved mock source, never a real TBO source id
        "IsLCC": is_lcc,
        "IsRefundable": refundable,
        "ResultFareType": "RefundableFare" if refundable else "NonRefundableFare",
        "LastTicketDate": _hhmm(dep_at, -720),
        "Fare": {
            "Currency": "INR",
            "BaseFare": base,
            "Tax": tax,
            "PublishedFare": published,
            "OfferedFare": offered,
        },
        "Segments": [segments],  # TBO nests [leg][segment]
    }


class MockTBOFlightClient:
    """A stand-in for :class:`TBOFlightClient` on the search path."""

    @staticmethod
    def is_configured() -> bool:
        # Mock needs no credentials; it is available whenever selected.
        return True

    def search(
        self,
        *,
        segments: Sequence[Mapping[str, Any]],
        adults: int = 1,
        children: int = 0,
        infants: int = 0,
        **_: Any,
    ) -> schemas.TBOSearchResponse:
        seg = segments[0] if segments else {}
        origin = (seg.get("origin") or seg.get("from") or "").upper()
        destination = (seg.get("destination") or seg.get("to") or "").upper()
        date = str(seg.get("departure_date") or seg.get("date") or "")
        if not (origin and destination and date):
            raise ValueError("mock search requires origin, destination and date")

        try:
            dep = dt.datetime.strptime(date[:10], "%Y-%m-%d")
        except ValueError:
            dep = dt.datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

        rng = _seed(f"{origin}-{destination}", date)
        pax = max(1, adults) + children  # infants priced as lap, not added here
        rows: list[dict] = []
        # Six departures across the day, varied carriers / stops / fares.
        schedule = [
            # (dep_offset_minutes, duration_minutes, stops)
            (6 * 60 + 10, 95, 0),
            (8 * 60 + 40, 130, 0),
            (11 * 60 + 25, 210, 1),
            (14 * 60 + 5, 100, 0),
            (17 * 60 + 50, 175, 1),
            (20 * 60 + 15, 110, 0),
        ]
        for i, (off, dur, stops) in enumerate(schedule):
            carrier = _CARRIERS[(rng + i) % len(_CARRIERS)]
            base = float(3200 + ((rng >> (i + 1)) % 46) * 100 + stops * 900)
            tax = round(base * 0.12 + 350, 2)
            refundable = ((rng >> i) & 1) == 1 and not carrier[2]  # LCCs mostly non-refundable
            rows.append(_result(
                idx=i, origin=origin, destination=destination, dep=dep,
                carrier=carrier, dep_offset=off, duration=dur, stops=stops,
                base=round(base * pax, 2), tax=round(tax * pax, 2), refundable=refundable,
            ))

        payload = {"TraceId": f"MOCK-TRACE-{rng:08x}", "Results": [rows]}
        supplier_log_service.record(
            supplier="mock", operation="/Search", status="200",
            duration_ms=0, correlation_id=payload["TraceId"],
            detail=f"{origin}->{destination} {date} ({len(rows)} results)",
        )
        return schemas.parse_search(payload)
