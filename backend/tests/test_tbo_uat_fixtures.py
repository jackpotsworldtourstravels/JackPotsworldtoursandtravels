"""Phase 1 flights, checked against REAL TBO UAT responses (not our mock).

Fixtures are copied verbatim from the UAT certification capture
(``backend/tbo_cert_logs/sample/``, 5 Dec 2026) into ``tests/fixtures/tbo_uat``:

  * ``ssr_response_lcc_sg603.json`` - SSR for an SG (LCC) DEL-BOM offer: 190 seats
    incl. the NoSeat placeholder, 20 meals incl. NoMeal, 10 bags incl. NoBaggage.
  * ``farequote_response_2adt_1chd_1inf.json`` - FareQuote for 2 adults, 1 child,
    1 infant: the B2 evidence.

No network, no credentials, no Book/Ticket call. The QA review found our mock
diverged from these shapes, which is why every SSR assertion here reads TBO's
own response.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.integrations.tbo import mapper, schemas
from app.integrations.tbo import ssr as tbo_ssr
from app.integrations.tbo.exceptions import TBOError
from app.services import customer_booking_service as booking_svc
from app.services import customer_pricing_service as pricing
from app.services import tbo_flight_booking_service as tbo_svc
from app.services import tbo_reservation_service as resolver

FIX = Path(__file__).parent / "fixtures" / "tbo_uat"


def _response(name: str) -> dict:
    d = json.loads((FIX / name).read_text(encoding="utf-8"))
    return d.get("Response", d)


@pytest.fixture(scope="module")
def ssr() -> dict:
    return _response("ssr_response_lcc_sg603.json")


@pytest.fixture(scope="module")
def fq():
    return schemas.parse_fare_quote(_response("farequote_response_2adt_1chd_1inf.json"))


# ------------------------------------------------------------- SSR normaliser
def test_real_ssr_placeholders_are_removed(ssr):
    seats, meals, bags = tbo_ssr.seats(ssr), tbo_ssr.meals(ssr), tbo_ssr.baggage(ssr)
    assert len(seats) == 189 and len(meals) == 19 and len(bags) == 9
    assert not any(s["Code"] == "NoSeat" or s["RowNo"] == "0" for s in seats)
    assert not any(m["Code"] == "NoMeal" for m in meals)
    assert not any(b["Code"] == "NoBaggage" for b in bags)


def test_real_ssr_labels_never_use_the_integer_description(ssr):
    meals, bags = tbo_ssr.meals(ssr), tbo_ssr.baggage(ssr)
    # TBO's Description is an integer enum (2) on every UAT item - never a label.
    assert {m["Description"] for m in meals} == {2}
    assert tbo_ssr.meal_label(tbo_ssr.find(meals, "VGSW")) == \
        "Cucumber, tomato & cheese in multigrain bread"          # literal quotes stripped
    assert tbo_ssr.baggage_label(tbo_ssr.find(bags, "EB03")) == "3 kg extra baggage"
    assert all(tbo_ssr.meal_label(m) != "2" for m in meals)
    assert all(tbo_ssr.baggage_label(b) != "2" for b in bags)


def test_real_ssr_seat_availability_and_price(ssr):
    seats = tbo_ssr.seats(ssr)
    s2a, s1a = tbo_ssr.find(seats, "2A"), tbo_ssr.find(seats, "1A")
    assert tbo_ssr.seat_is_open(s2a) and tbo_ssr.price(s2a) == 300
    assert not tbo_ssr.seat_is_open(s1a) and tbo_ssr.price(s1a) == 999   # AvailablityType 3


# -------------------------------------------------- pricing from the SSR itself
def test_seats_are_priced_and_validated_from_the_ssr(ssr):
    total, rows = pricing.price_supplier_seats(
        ssr, [{"passenger_index": 0, "seat_number": "2a"}], ["adult"])
    assert total == Decimal("300.00") and rows[0]["seat_number"] == "2A"
    for bad, why in (("1A", "no longer available"), ("ZZ9", "not offered")):
        with pytest.raises(pricing.PricingError, match=why):
            pricing.price_supplier_seats(ssr, [{"passenger_index": 0, "seat_number": bad}], ["adult"])
    with pytest.raises(pricing.PricingError, match="twice"):
        pricing.price_supplier_seats(
            ssr, [{"passenger_index": 0, "seat_number": "2A"},
                  {"passenger_index": 1, "seat_number": "2A"}], ["adult", "adult"])


def test_meals_and_baggage_are_priced_from_the_ssr(ssr):
    totals, rows = pricing.price_supplier_addons(
        ssr, [{"code": "VGSW", "passenger_index": 0}, {"code": "EB03"}], pax_count=2)
    assert totals["meal"] == Decimal("290.00")
    assert totals["baggage"] == Decimal("3600.00")              # 1800 x 2 passengers
    meal = next(r for r in rows if r["code"] == "VGSW")
    assert meal["addon_type"] == "meal" and meal["name"].startswith("Cucumber")
    for bad in ("NoMeal", "NoBaggage", "XX99"):
        with pytest.raises(pricing.PricingError):
            pricing.price_supplier_addons(ssr, [{"code": bad}], pax_count=1)


def test_quote_uses_the_ssr_for_a_supplier_offer(ssr, monkeypatch):
    from app.services import customer_markup_service as markup
    from app.services import flight_supplier_service as fss

    monkeypatch.setattr(fss, "active_provider", lambda: fss.TBO)
    monkeypatch.setattr(fss, "cached_ssr", lambda key: ssr)
    monkeypatch.setattr(markup, "apply", lambda db, service, base: {
        "selling": base, "festival_amount": Decimal("0"), "final": base,
        "festival_name": None, "festival_percent": None})
    q = pricing.quote(
        None, flight_key="TRACE|RESULT", flight_number="SG 603", duration_minutes=130,
        cabin="economy", passenger_types=["adult"],
        seat_selections=[{"passenger_index": 0, "seat_number": "2B"}],
        addon_selections=[{"code": "EB05", "passenger_index": 0}],
    )
    assert q["seat_charges"] == Decimal("99.00")                 # SSR price, not demo
    assert q["baggage_total"] == Decimal("2250.00")


# ------------------------------------------------- SSR into the Ticket request
def test_attach_ssr_echoes_the_selected_objects_verbatim_lcc(ssr):
    pax = [{"FirstName": "A", "LastName": "B", "PaxType": 1}]
    ours = [{"seat_code": "2A", "ssr_codes": ["VGSW", "EB03"]}]
    out = mapper.attach_ssr(pax, ours, ssr, is_lcc=True)[0]
    assert out["SeatDynamic"][0]["Code"] == "2A" and out["SeatDynamic"][0]["Price"] == 300
    assert out["SeatDynamic"][0]["AirlineCode"] == "SG"          # TBO's own object, intact
    assert [m["Code"] for m in out["MealDynamic"]] == ["VGSW"]
    assert [b["Code"] for b in out["Baggage"]] == ["EB03"]


def test_attach_ssr_refuses_an_item_the_ssr_no_longer_offers(ssr):
    with pytest.raises(TBOError):
        mapper.attach_ssr([{}], [{"ssr_codes": ["GONE1"]}], ssr, is_lcc=True)
    # non-LCC SSR is a different shape (Meal / SeatPreference); this LCC capture
    # has neither, so a non-LCC selection is refused rather than guessed.
    with pytest.raises(TBOError):
        mapper.attach_ssr([{}], [{"ssr_codes": ["VGSW"]}], ssr, is_lcc=False)


def test_reserve_sends_the_chosen_ssr_in_the_lcc_ticket(ssr):
    from tests.test_tbo_flight_booking_service import FakeTBOClient, _quote

    sent = {}

    class Capturing(FakeTBOClient):
        def ticket_lcc(self, **k):
            sent.update(k)
            return super().ticket_lcc(**k)

    client = Capturing(fare_quote=_quote(is_lcc=True), ssr=ssr)
    tbo_svc.reserve(
        offer_handle="TRACE123|RESULT7",
        passengers=[{"first_name": "Asha", "last_name": "Rao", "type": "adult",
                     "gender": "female", "is_lead": True,
                     "seat_code": "2A", "ssr_codes": ["EB05"]}],
        client=client,
    )
    p = sent["passengers"][0]
    assert p["SeatDynamic"][0]["Code"] == "2A" and p["Baggage"][0]["Code"] == "EB05"
    assert "ssr" in client.calls


def test_passenger_dicts_carry_seat_ssr_codes_ff_and_gst():
    pax = lambda idx, contact, ff: SimpleNamespace(
        passenger_index=idx, title="Mr", first_name="A", last_name="B", traveller_type="adult",
        gender="male", date_of_birth=None, nationality="IN", passport_number=None,
        passport_expiry=None, mobile=None, email=None, is_contact=contact,
        seat_number="2A" if idx == 0 else None,
        frequent_flyer_airline=ff, frequent_flyer_number="123456")
    booking = SimpleNamespace(
        gst_number="29ABCDE1234F1Z5", gst_company_name="Acme", gst_company_address=None,
        gst_company_email=None, gst_company_contact=None,
        passengers=[pax(0, True, "6E"), pax(1, False, "IndiGo")],
        addons=[SimpleNamespace(code="VGSW", passenger_index=0),
                SimpleNamespace(code="EB03", passenger_index=None)],
    )
    a, b = resolver._passenger_dicts(booking)
    assert a["seat_code"] == "2A" and a["ssr_codes"] == ["VGSW", "EB03"]
    assert b["ssr_codes"] == ["EB03"]                            # party-wide item only
    assert a["ff_airline_code"] == "6E" and a["ff_number"] == "123456"
    assert b["ff_airline_code"] is None and b["ff_number"] is None   # a name is not a code
    assert a["gst"]["gst_number"] == "29ABCDE1234F1Z5" and b["gst"] is None


# ---------------------------------------------------------------------- B2
def test_b2_uat_evidence_fare_breakdown_entries_are_per_type_totals(fq):
    lines = fq.fare_breakdown
    adult = next(x for x in lines if x["PassengerType"] == 1)
    assert adult["PassengerCount"] == 2
    assert sum(x["BaseFare"] for x in lines) == fq.fare.base_fare == 9808
    assert sum(x["Tax"] for x in lines) == fq.fare.tax == 3680


def _two_adults_child_infant():
    return [
        {"first_name": "A", "last_name": "One", "type": "adult", "is_lead": True},
        {"first_name": "B", "last_name": "Two", "type": "adult"},
        {"first_name": "C", "last_name": "Kid", "type": "child"},
        {"first_name": "D", "last_name": "Baby", "type": "infant"},
    ]


def test_b2_production_mapping_declares_the_offer_fare_for_two_adults(fq):
    # B2 fixed: the default mapping now splits each per-type total by
    # PassengerCount (TBO Sample Verification rule), so the passengers' fares
    # add back up to the quoted offer.
    pax = mapper.passengers_to_book(_two_adults_child_infant(), fq.fare_breakdown)
    assert sum(p["Fare"]["BaseFare"] for p in pax) == fq.fare.base_fare


def test_b2_prepared_split_declares_the_offer_fare_for_two_adults(fq):
    pax = mapper.passengers_to_book(_two_adults_child_infant(), fq.fare_breakdown,
                                    split_fare_per_passenger=True)
    assert [p["Fare"]["BaseFare"] for p in pax] == [2908.0, 2908.0, 2326.0, 1666.0]
    assert sum(p["Fare"]["BaseFare"] for p in pax) == fq.fare.base_fare
    assert round(sum(p["Fare"]["Tax"] for p in pax), 2) == fq.fare.tax
    assert "PassengerCount" not in pax[0]["Fare"]


# --------------------------------------------------- requirement enforcement
def _pax(**kw):
    base = {"first_name": "Asha", "last_name": "Rao", "traveller_type": "adult",
            "is_contact": True, "address_line1": "1 MG Road", "city": "Hyderabad",
            "country_code": "IN"}
    base.update(kw)
    return base


def test_real_farequote_flags_parse_and_admit_a_complete_booking(fq):
    assert fq.is_pan_required_at_ticket is False
    assert fq.is_passport_full_detail_required_at_book is False and fq.gst_allowed is True
    booking_svc._enforce_supplier_requirements([_pax()], {}, fq)       # no raise


def test_lead_address_is_required_for_a_supplier_booking(fq):
    with pytest.raises(booking_svc.BookingError, match="address"):
        booking_svc._enforce_supplier_requirements([_pax(address_line1=None)], {}, fq)


def test_pan_and_passport_flags_are_enforced_and_infants_are_exempt_from_pan():
    q = SimpleNamespace(is_pan_required_at_book=True, is_pan_required_at_ticket=False,
                        is_passport_required_at_book=False, is_passport_required_at_ticket=False,
                        is_passport_full_detail_required_at_book=True, is_gst_mandatory=True)
    with pytest.raises(booking_svc.BookingError, match="PAN"):
        booking_svc._enforce_supplier_requirements([_pax()], {"gst": {}}, q)
    ok = _pax(pan="ABCDE1234F", passport_issue_date="2020-01-01")
    infant = _pax(traveller_type="infant", is_contact=False, passport_issue_date="2025-01-01")
    with pytest.raises(booking_svc.BookingError, match="GST"):
        booking_svc._enforce_supplier_requirements([ok, infant], {}, q)
    booking_svc._enforce_supplier_requirements([ok, infant], {"gst": {"gst_number": "x"}}, q)
    with pytest.raises(booking_svc.BookingError, match="issue date"):
        booking_svc._enforce_supplier_requirements([_pax(pan="ABCDE1234F")], {"gst": {"g": 1}}, q)
