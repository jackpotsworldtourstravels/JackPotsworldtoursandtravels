"""Run TripJack's cab certification test cases and save per-call JSON evidence.

TripJack's own certification process (see the spec's ``certificationProcess``)
wants: every listed test case, logs in JSON, one file per request/response,
the apiKey attached, and a proper passenger name (not "Test"/"TBA"). This
mirrors ``tbo_hotel_certification.py``'s shape for that reason — same
evidence-folder layout, same dry-run-by-default posture.

DRY RUN BY DEFAULT: only Quotes is captured. ``--execute`` additionally calls
Booking, Payment and Get Booking Details — those are REAL TripJack writes
(real vendor bookings, a real wallet debit on UAT) and are never retried on a
timeout; an ambiguous outcome is resolved with ``get_booking_details``, not a
second attempt. ``--cancel`` additionally runs the amendment (cancellation)
charge check and the cancellation write.

Runs against whichever supplier ``CAB_SUPPLIER`` names (``mock`` for a
credential-free dry run of the evidence pipeline itself; ``tripjack`` for the
real UAT host once ``TRIPJACK_CAB_API_KEY`` is set).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from app.integrations.tripjack_cab import mock as tripjack_mock, schemas
from app.integrations.tripjack_cab.client import TripJackCabClient
from app.integrations.tripjack_cab.exceptions import TripJackError
from app.services import cab_supplier_service as cab_supplier

logger = logging.getLogger(__name__)

#: The UAT test cases from the spec's ``uatTestCases`` block.
CERT_CASES: tuple[dict[str, Any], ...] = (
    {"id": "AT-01", "journey_type": "airport_transfer", "trip_type": "oneway", "passengers": 3,
     "pickup_offset_days": 2, "scenario": "One Way Airport Transfer, 3 travellers, start +2 days"},
    {"id": "AT-02", "journey_type": "airport_transfer", "trip_type": "roundtrip", "passengers": 2,
     "pickup_offset_days": 2, "return_offset_days": 1, "scenario": "Roundtrip Airport Transfer, 2 travellers"},
    {"id": "OS-01", "journey_type": "outstation", "trip_type": "oneway", "passengers": 3,
     "pickup_offset_days": 2, "scenario": "One Way Outstation, 3 travellers, start +2 days"},
    {"id": "OS-02", "journey_type": "outstation", "trip_type": "roundtrip", "passengers": 2,
     "pickup_offset_days": 2, "return_offset_days": 1, "scenario": "Roundtrip Outstation, 2 travellers"},
    {"id": "LC-01", "journey_type": "local", "trip_type": "oneway", "passengers": 3,
     "pickup_offset_days": 2, "scenario": "One Way Local, 3 travellers, start +2 days"},
    {"id": "LC-02", "journey_type": "local", "trip_type": "roundtrip", "passengers": 2,
     "pickup_offset_days": 2, "return_offset_days": 1, "scenario": "Roundtrip Local, 2 travellers"},
    {"id": "EM-01", "journey_type": "airport_transfer", "trip_type": "oneway", "passengers": 1,
     "pickup_offset_days": 0, "scenario": "Embedded: one traveller, pickup = flight arrival (optional)"},
)

#: Default origin/destination per journey type — the spec's own examples
#: (IGI Terminal 3 <-> Connaught Place, Delhi). Override with --origin-*/
#: --destination-* for a route that matches the operator's real corridor.
_DEFAULT_ORIGIN = schemas.LocationDto(
    display_address="IGI Airport Terminal 3 Metro Station, Delhi", lat="28.5550838", long="77.0844015",
    address=schemas.LocationAddress(city="Delhi Division", country="India", postal_code="110037"),
)
_DEFAULT_DESTINATION = schemas.LocationDto(
    display_address="CP, New Delhi, Delhi, India", lat="28.6304203", long="77.21772159999999",
    address=schemas.LocationAddress(sub_locality="Connaught Place", city="New Delhi", country="India", postal_code="110001"),
)


@dataclass
class CertConfig:
    out_dir: Path
    lead_name: str
    lead_email: str
    lead_phone: str
    origin: schemas.LocationDto = field(default_factory=lambda: _DEFAULT_ORIGIN)
    destination: schemas.LocationDto = field(default_factory=lambda: _DEFAULT_DESTINATION)
    execute: bool = False
    cancel: bool = False
    agent_email: str | None = None
    agent_phone: str | None = None
    agent_id: int | str | None = None
    pay_user_id: str | None = None


@dataclass
class CaseResult:
    case_id: str
    outcome: str  # "quoted" | "booked" | "paid" | "cancelled" | "no_availability" | "error"
    detail: str = ""
    booking_id: str | None = None


def _mask(body: Mapping[str, Any]) -> dict:
    """A JSON-safe copy with nothing we would not want in a shared evidence
    bundle — there is no secret IN the body (apiKey travels as a header,
    never logged here), so this only guards against a future field change."""
    return json.loads(json.dumps(dict(body), default=str))


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def _raw_quotes(cfg: CertConfig, case: dict, now: dt.date) -> tuple[dict, dict]:
    pickup = dt.datetime.combine(now + dt.timedelta(days=case["pickup_offset_days"]), dt.time(9, 0))
    return_dt = None
    if case.get("return_offset_days") is not None:
        return_dt = dt.datetime.combine(
            now + dt.timedelta(days=case["pickup_offset_days"] + case["return_offset_days"]), dt.time(18, 0)
        )
    body = schemas.quotes_body(
        origin=cfg.origin, destination=cfg.destination, trip_type=case["trip_type"],
        journey_type=case["journey_type"], pickup_date=pickup.strftime("%Y-%m-%d %H:%M"),
        return_date=return_dt.strftime("%Y-%m-%d %H:%M") if return_dt else None, passengers=case["passengers"],
    )
    provider = cab_supplier.active_provider()
    if provider == cab_supplier.MOCK:
        response = tripjack_mock.quotes(body)
    elif provider == cab_supplier.TRIPJACK:
        response = TripJackCabClient().raw_post("/cabs/v2/quotes", body)
    else:
        raise RuntimeError("CAB_SUPPLIER must be 'tripjack' or 'mock' to run certification.")
    return body, response


def run_case(cfg: CertConfig, case: dict, *, now: dt.date) -> CaseResult:
    case_dir = cfg.out_dir / f"case-{case['id'].lower()}"
    req, res = _raw_quotes(cfg, case, now)
    _write(case_dir / "01-Quotes-Request.json", _mask(req))
    _write(case_dir / "01-Quotes-Response.json", res)

    if res.get("success") is not True:
        detail = (res.get("error") or {}).get("message") or res.get("message") or "refused"
        return CaseResult(case["id"], "error", detail)

    groups = (res.get("data") or {}).get("quotesInfo") or []
    quotes_flat = [(g, q) for g in groups for q in (g.get("quotes") or [])]
    if not quotes_flat:
        return CaseResult(case["id"], "no_availability", "TripJack returned no plans for this trip.")

    if not cfg.execute:
        return CaseResult(case["id"], "quoted", f"{len(quotes_flat)} plan(s) returned; dry run, nothing booked.")

    group, quote_raw = quotes_flat[0]
    booking_req, booking_res = _book(cfg, case, group, quote_raw, now)
    _write(case_dir / "02-Booking-Request.json", _mask(booking_req))
    _write(case_dir / "02-Booking-Response.json", booking_res)
    if booking_res.get("success") is not True:
        detail = (booking_res.get("error") or {}).get("message") or booking_res.get("message") or "refused"
        return CaseResult(case["id"], "error", detail)
    booking_id = (booking_res.get("data") or {}).get("id") or ""
    gross = float((booking_res.get("data") or {}).get("totalPrice") or 0)

    pay_req, pay_res = _pay(cfg, booking_id, gross)
    _write(case_dir / "03-Payment-Request.json", _mask(pay_req))
    _write(case_dir / "03-Payment-Response.json", pay_res)

    detail_req, detail_res = _booking_details(booking_id)
    _write(case_dir / "04-GetBookingDetails-Request.json", detail_req)
    _write(case_dir / "04-GetBookingDetails-Response.json", detail_res)

    outcome, note = "booked", f"booking {booking_id}; payment attempted."
    if pay_res.get("success") is True:
        outcome, note = "paid", f"booking {booking_id}; payment confirmed."

    if cfg.cancel:
        charge_req, charge_res = _amendment_charges(booking_id)
        _write(case_dir / "05-AmendmentCharges-Response.json", charge_res)
        cancel_req, cancel_res = _amendment_cancel(booking_id)
        _write(case_dir / "06-Amendment-Request.json", _mask(cancel_req))
        _write(case_dir / "06-Amendment-Response.json", cancel_res)
        if cancel_res.get("success") is True:
            outcome, note = "cancelled", f"booking {booking_id}; cancelled."

    _write(case_dir / "summary.json", {"case": case, "outcome": outcome, "detail": note, "booking_id": booking_id})
    return CaseResult(case["id"], outcome, note, booking_id)


def _book(cfg: CertConfig, case: dict, group: dict, quote_raw: dict, now: dt.date) -> tuple[dict, dict]:
    quote = schemas.CabQuote(
        vendor_id=int(quote_raw.get("vendorId") or 0),
        vehicle_category_id=quote_raw.get("vehicleCategoryId") or "",
        vehicle_type_id=quote_raw.get("vehicleTypeId") or "",
        quotation_id=quote_raw.get("quotationId") or "", quote_child_id=quote_raw.get("quoteChildId") or "",
        fare=schemas.FareBreakup(
            onward_fare=(quote_raw.get("fareBreakup") or {}).get("onwardFare", 0),
            backward_fare=(quote_raw.get("fareBreakup") or {}).get("backwardFare", 0),
            total_fare=(quote_raw.get("fareBreakup") or {}).get("totalFare", 0),
            onward_tax=(quote_raw.get("fareBreakup") or {}).get("onwardTax", 0),
            backward_tax=(quote_raw.get("fareBreakup") or {}).get("backwardTax", 0),
            total_tax=(quote_raw.get("fareBreakup") or {}).get("totalTax", 0),
        ),
        pax_count=quote_raw.get("paxCount") or case["passengers"], luggage_count=quote_raw.get("luggageCount") or 1,
    )
    first, *rest = cfg.lead_name.split(" ", 1)
    last = rest[0] if rest else first
    pickup = dt.datetime.combine(now + dt.timedelta(days=case["pickup_offset_days"]), dt.time(9, 0))
    body = schemas.booking_body(
        journey_info={"journeyType": case["journey_type"], "tripType": case["trip_type"],
                      "pickupDateTime": pickup.isoformat(), "distance": "", "duration": 0},
        route_detail={"isDomestic": True, "origin": cfg.origin.to_body(), "destination": cfg.destination.to_body()},
        quote=quote,
        pricing_info={
            "netAmount": f"{quote.fare.onward_fare + quote.fare.backward_fare:.2f}",
            "addonsPrice": "0.00", "agentMarkup": 0,
            "agentMarkupSplitup": {"onwardJourneyMarkup": 0, "returnJourneyMarkup": 0},
            "grossAmount": f"{quote.fare.total_fare:.2f}",
        },
        passenger={"firstName": first, "lastName": last, "email": cfg.lead_email, "phone": cfg.lead_phone},
        agent_email=cfg.agent_email or cfg.lead_email, agent_phone=cfg.agent_phone or cfg.lead_phone,
        agent_id=cfg.agent_id or 0,
    )
    provider = cab_supplier.active_provider()
    response = tripjack_mock.create_booking(body) if provider == cab_supplier.MOCK \
        else TripJackCabClient().raw_post("/cabs/v2/booking", body)
    return body, response


def _pay(cfg: CertConfig, booking_id: str, amount: float) -> tuple[dict, dict]:
    body = schemas.payment_body(amount=amount, pay_user_id=cfg.pay_user_id or "", booking_id=booking_id)
    provider = cab_supplier.active_provider()
    response = tripjack_mock.create_payment(body) if provider == cab_supplier.MOCK \
        else TripJackCabClient().raw_post("/cabs/v1/payment/create", body)
    return body, response


def _booking_details(booking_id: str) -> tuple[dict, dict]:
    params = {"bookingIds": booking_id}
    provider = cab_supplier.active_provider()
    response = {"success": True, "message": "mock: details not separately simulated", "data": []} \
        if provider == cab_supplier.MOCK else TripJackCabClient().raw_get("/cabs/v1/booking/details", params)
    return params, response


def _amendment_charges(booking_id: str) -> tuple[dict, dict]:
    params = {"bookingId": booking_id, "type": "CANCELLATION"}
    provider = cab_supplier.active_provider()
    response = tripjack_mock.get_amendment_charges(booking_id) if provider == cab_supplier.MOCK \
        else TripJackCabClient().raw_get("/cabs/v1/amendment", params)
    return params, response


def _amendment_cancel(booking_id: str) -> tuple[dict, dict]:
    body = schemas.amendment_cancel_body(booking_id)
    provider = cab_supplier.active_provider()
    response = tripjack_mock.amendment_cancellation(booking_id) if provider == cab_supplier.MOCK \
        else TripJackCabClient().raw_post("/cabs/v1/amendment", body)
    return body, response


def run(cfg: CertConfig, case_ids: list[str] | None = None) -> list[CaseResult]:
    now = dt.date.today()
    cases = [c for c in CERT_CASES if not case_ids or c["id"] in case_ids]
    results = []
    for case in cases:
        try:
            results.append(run_case(cfg, case, now=now))
        except TripJackError as exc:
            logger.warning("Certification case %s failed: %s", case["id"], exc)
            results.append(CaseResult(case["id"], "error", str(exc)))
    _write(cfg.out_dir / "summary.json", [r.__dict__ for r in results])
    (cfg.out_dir / "INDEX.md").write_text(render_index(cfg, results), encoding="utf-8")
    return results


def render_index(cfg: CertConfig, results: list[CaseResult]) -> str:
    lines = [f"# TripJack cab certification — {cfg.out_dir.name}", "",
              f"Provider: `{cab_supplier.active_provider()}` · Execute: {cfg.execute} · Cancel: {cfg.cancel}", ""]
    for r in results:
        lines.append(f"- **{r.case_id}**: {r.outcome} — {r.detail}")
    return "\n".join(lines) + "\n"
