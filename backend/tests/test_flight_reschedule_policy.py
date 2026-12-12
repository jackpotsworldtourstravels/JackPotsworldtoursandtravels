"""Demo flight RESCHEDULE policy — flight_reschedule_policy.

Pure rules, no database: priced alternatives on the booking's route, the
payable = max(0, fare_difference) + change_fee rule (a reschedule never refunds a
down-fare), eligibility, and the validation that rejects an off-route flight.
"""
from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from app.services import flight_reschedule_policy as rp

TODAY = dt.date(2026, 12, 1)


def _booking(**kw):
    base = dict(
        status="Pending", journey_type="one_way", origin_code="HYD", destination_code="DEL",
        flight_number="AI1806", travel_date=dt.date(2026, 12, 20), base_fare=5100, currency="INR",
    )
    base.update(kw)
    return SimpleNamespace(**base)


def test_alternatives_are_on_the_route_and_priced():
    alt = rp.alternatives(_booking(), dt.date(2026, 12, 25), today=TODAY)
    assert alt["eligible"] is True
    assert alt["options"], "expected alternative flights for HYD->DEL"
    keys = {o["flight_key"] for o in alt["options"]}
    assert keys <= {"AI1806", "AI2860", "QP1405", "6E707"}  # only HYD->DEL board flights
    for o in alt["options"]:
        assert o["base_fare"] > 0 and o["change_fee"] == 1500.0


def test_payable_is_fare_diff_up_plus_fee_never_refund():
    # Original base 2000 so some alternatives are pricier (positive diff).
    alt = rp.alternatives(_booking(base_fare=2000), dt.date(2026, 12, 25), today=TODAY)
    for o in alt["options"]:
        expected = max(o["fare_difference"], 0.0) + o["change_fee"]
        assert o["amount_payable"] == expected
        assert o["amount_payable"] >= o["change_fee"]  # never below the fee; never a refund


def test_cheaper_flight_still_pays_the_fee_no_refund():
    # Original base very high so every alternative is cheaper (negative diff).
    alt = rp.alternatives(_booking(base_fare=99999), dt.date(2026, 12, 25), today=TODAY)
    for o in alt["options"]:
        assert o["fare_difference"] < 0
        assert o["amount_payable"] == o["change_fee"]  # forfeits the difference, pays only the fee


def test_same_flight_same_date_excluded():
    alt = rp.alternatives(_booking(flight_number="AI1806", travel_date=dt.date(2026, 12, 25)),
                          dt.date(2026, 12, 25), today=TODAY)
    # AI1806 on the same date is not a reschedule; AI1806 on another date would be.
    assert not any(o["flight_key"] == "AI1806" for o in alt["options"])


def test_quote_validates_route_and_prices():
    q = rp.quote(_booking(), "QP1405", dt.date(2026, 12, 25), today=TODAY)
    assert q["flight_key"] == "QP1405" and q["change_fee"] == 1500.0


def test_quote_rejects_off_route_flight():
    try:
        rp.quote(_booking(), "6E815", dt.date(2026, 12, 25), today=TODAY)  # 6E815 is HYD->JAI
    except ValueError as e:
        assert "not available" in str(e).lower()
    else:
        raise AssertionError("expected an off-route flight to be rejected")


def test_quote_rejects_past_date():
    try:
        rp.quote(_booking(), "QP1405", dt.date(2026, 11, 1), today=TODAY)
    except ValueError as e:
        assert "future" in str(e).lower()
    else:
        raise AssertionError("expected a past date to be rejected")


def test_cancelled_booking_not_eligible():
    ok, reason = rp.eligibility(_booking(status="cancelled"), today=TODAY)
    assert ok is False and "cancelled" in reason.lower()


def test_round_trip_not_eligible():
    ok, reason = rp.eligibility(_booking(journey_type="round"), today=TODAY)
    assert ok is False and "one-way" in reason.lower()


def test_non_hyd_origin_not_eligible():
    ok, reason = rp.eligibility(_booking(origin_code="BLR"), today=TODAY)
    assert ok is False


def test_past_travel_date_not_eligible():
    ok, reason = rp.eligibility(_booking(travel_date=dt.date(2026, 11, 1)), today=TODAY)
    assert ok is False
