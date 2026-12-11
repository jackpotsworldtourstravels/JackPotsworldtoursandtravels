"""Ticketed detection and duplicate-booking recovery, against REAL TBO UAT answers.

Fixtures (``tests/fixtures/tbo_uat``) are TBO's own UAT responses from the
9 Dec 2026 certification run (``backend/tbo_cert_logs/sample_full*``), with
names, contact details, date of birth, passport, PAN, GSTIN, login and token
redacted:

  * ``ticket_response_lcc_issued.json`` / ``getbookingdetails_response_issued.json``
    - a genuinely issued LCC ticket: ``FlightItinerary.Status`` **5**,
    ``TicketStatus`` 1, every ``Passenger[].Ticket.Status`` **"OK"** with a
    ticket number. The old check accepted only Status 1 and "Ticketed", so it
    read this as NOT ticketed: the sweep would have kept a paid, ticketed
    booking pending and re-sent Ticket every pass.
  * ``ticket_response_duplicate_booking.json`` - ErrorCode 2, "Booking already
    exists for the same criteria (PNR: ...)".
  * ``ticket_response_supplier_refused.json`` - ErrorCode 23, "Unable to book
    from supplier side."

No network, no credentials, no Book/Ticket call.
"""
from __future__ import annotations

import decimal
import json
from pathlib import Path

import pytest

from app.integrations.tbo import schemas
from app.integrations.tbo.exceptions import TBOAPIError
from app.models_customer import CustomerBooking, CustomerBookingStatus
from app.services import flight_supplier_service as flight_supplier
from app.services import tbo_flight_booking_service as svc
from app.services import tbo_reservation_service as resolver
from tests.test_flight_supplier_guard import _flight, _pay, _reload
from tests.test_hdfc_products import pdb, provider  # noqa: F401  (fixtures by name)
from tests.test_tbo_flight_booking_service import FakeTBOClient, _quote

FIX = Path(__file__).parent / "fixtures" / "tbo_uat"
HANDLE = "TRACE123|RESULT7"
LEAD = [{"first_name": "TESTFIRST", "last_name": "TESTLAST", "type": "adult", "is_lead": True}]


def _raw(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def _itin(name: str) -> schemas.TBOItinerary:
    d = _raw(name)
    return schemas.parse_itinerary(d.get("Response", d))


def _api_error(name: str) -> TBOAPIError:
    """The exception the client's check_response raises for this answer."""
    r = _raw(name)["Response"]
    err = r.get("Error") or {}
    return TBOAPIError(err.get("ErrorMessage") or "", code=err.get("ErrorCode"),
                       response_status=r.get("ResponseStatus"))


# ------------------------------------------------------- ticketed detection
@pytest.mark.parametrize("name", ["ticket_response_lcc_issued.json",
                                  "getbookingdetails_response_issued.json"])
def test_a_real_issued_ticket_reads_as_ticketed(name):
    itin = _itin(name)
    assert itin.status == 5 and {t.status for t in itin.tickets} == {"OK"}   # the evidence
    res = svc._reservation_from(itin)
    assert res.ticketed is True
    assert res.order_id and res.pnr
    assert len(res.ticket_numbers) == len(itin.tickets) == 4
    assert len(res.ticket_ids) == 4
    assert res.supplier_status == "Ticketed"                  # status 5, no longer "Flown"


def test_the_real_ticket_answer_carries_ticket_status_1():
    assert _itin("ticket_response_lcc_issued.json").ticket_status == 1


def test_a_failed_ticket_status_or_missing_numbers_is_not_ticketed():
    import dataclasses

    issued = _itin("ticket_response_lcc_issued.json")
    assert not svc._is_ticketed(dataclasses.replace(issued, ticket_status=5))   # in progress
    assert not svc._is_ticketed(dataclasses.replace(issued, status=2))
    assert not svc._is_ticketed(dataclasses.replace(issued, pnr=None))
    no_number = dataclasses.replace(issued.tickets[0], ticket_number=None)
    assert not svc._is_ticketed(dataclasses.replace(issued, tickets=(no_number,) + issued.tickets[1:]))


# ------------------------------------------- duplicate / refused Ticket answers
def test_duplicate_booking_refusal_is_recognised_and_other_refusals_are_not():
    assert svc._is_duplicate_booking(_api_error("ticket_response_duplicate_booking.json"))
    assert not svc._is_duplicate_booking(_api_error("ticket_response_supplier_refused.json"))


def test_reserve_recovers_an_existing_booking_instead_of_reticketing():
    gbd = _itin("getbookingdetails_response_issued.json")
    c = FakeTBOClient(fare_quote=_quote(is_lcc=True),
                      ticket_lcc=_api_error("ticket_response_duplicate_booking.json"),
                      get_booking_details=gbd)
    res = svc.reserve(offer_handle=HANDLE, passengers=LEAD, client=c)
    assert res.ticketed is True and res.order_id == str(gbd.booking_id)
    assert c.calls.count("ticket_lcc") == 1                  # never re-sent


def test_reserve_falls_back_to_the_pnr_in_tbos_message():
    gbd = _itin("getbookingdetails_response_issued.json")
    lookups = []

    class ByPnrOnly(FakeTBOClient):
        def get_booking_details(self, **k):
            lookups.append(k)
            if "trace_id" in k:
                return schemas.parse_itinerary({})              # TraceId finds nothing
            return gbd

    c = ByPnrOnly(fare_quote=_quote(is_lcc=True),
                  ticket_lcc=_api_error("ticket_response_duplicate_booking.json"))
    res = svc.reserve(offer_handle=HANDLE, passengers=LEAD, client=c)
    assert res.ticketed is True
    pnr_lookup = next(k for k in lookups if "pnr" in k)
    assert pnr_lookup["pnr"] and pnr_lookup["first_name"] == "TESTFIRST"


def test_an_unidentifiable_duplicate_or_a_supplier_refusal_still_raises():
    nothing = schemas.parse_itinerary({})
    c = FakeTBOClient(fare_quote=_quote(is_lcc=True),
                      ticket_lcc=_api_error("ticket_response_duplicate_booking.json"),
                      get_booking_details=nothing)
    with pytest.raises(TBOAPIError):
        svc.reserve(offer_handle=HANDLE, passengers=LEAD, client=c)
    c2 = FakeTBOClient(fare_quote=_quote(is_lcc=True),
                       ticket_lcc=_api_error("ticket_response_supplier_refused.json"))
    with pytest.raises(TBOAPIError):
        svc.reserve(offer_handle=HANDLE, passengers=LEAD, client=c2)


# ------------------------------------- end to end: paid, held -> confirmed
def test_a_paid_held_booking_is_confirmed_on_a_real_issued_ticket(pdb, monkeypatch, provider):
    import app.config
    from app.models_customer import CustomerBookingAddon, CustomerBookingPassenger
    from app.services import payments as P

    s = app.config.settings
    monkeypatch.setattr(s, "flight_supplier", "demo")
    monkeypatch.setattr(s, "payment_environment", "test")
    monkeypatch.setattr(s, "deployed", False)
    monkeypatch.setattr(s, "payment_provider", "hdfc")
    P.reset_provider_cache()
    monkeypatch.setattr(flight_supplier, "tbo_available", lambda: True)
    CustomerBookingPassenger.__table__.create(pdb.get_bind(), checkfirst=True)
    CustomerBookingAddon.__table__.create(pdb.get_bind(), checkfirst=True)

    _, b, pay, oid = _flight(pdb, supplier="tbo", offer_id=HANDLE,
                             supplier_total=decimal.Decimal("56.00"), ref="JPF000960")
    _pay(monkeypatch, pdb, provider, oid)
    b, pay = _reload(pdb, b, pay)
    assert b.supplier_status == "reservation_missing"

    client = FakeTBOClient(fare_quote=_quote(offered=56.0),
                           ticket_lcc=_itin("ticket_response_lcc_issued.json"),
                           get_booking_details=_itin("getbookingdetails_response_issued.json"))
    code = resolver.resolve_reservation(pdb, b, client=client)
    pdb.commit()
    pdb.expire_all()
    b = pdb.get(CustomerBooking, b.customer_booking_id)
    assert code == "confirmed"                                # was "held" before the fix
    assert b.status == CustomerBookingStatus.CONFIRMED.value
    assert b.supplier_order_id and b.pnr
    assert b.supplier_status == "Ticketed"
    P.reset_provider_cache()
