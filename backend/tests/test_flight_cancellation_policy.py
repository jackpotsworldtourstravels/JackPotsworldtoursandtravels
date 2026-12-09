"""Demo flight cancellation POLICY — flight_cancellation_policy.quote().

Pure rules, no database: the cancellation-charge slabs, the per-component refund
breakdown, eligibility, and the never-more-than-paid invariant.
"""
from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from app.services import flight_cancellation_policy as policy

TODAY = dt.date(2026, 12, 1)


def _booking(**kw):
    base = dict(
        status="Pending", travel_date=dt.date(2026, 12, 2), currency="INR",
        base_fare=3550, taxes=640, seat_charges=1000, baggage_total=0,
        meal_total=0, service_total=0, total_amount=5190,
    )
    base.update(kw)
    return SimpleNamespace(**base)


def _comp(q, label):
    return next(c for c in q["components"] if c["label"] == label)


def test_far_slab_keeps_25pct_of_base():
    q = policy.quote(_booking(travel_date=dt.date(2026, 12, 20)), today=TODAY)  # 19 days -> far
    base = _comp(q, "Base fare")
    assert base["non_refundable"] == round(3550 * 0.25, 2)
    assert base["refundable"] == round(3550 * 0.75, 2)


def test_mid_slab_keeps_50pct_of_base():
    q = policy.quote(_booking(travel_date=dt.date(2026, 12, 5)), today=TODAY)  # 4 days -> mid
    base = _comp(q, "Base fare")
    assert base["non_refundable"] == round(3550 * 0.50, 2)


def test_near_slab_forfeits_base():
    q = policy.quote(_booking(travel_date=dt.date(2026, 12, 2)), today=TODAY)  # 1 day -> near
    base = _comp(q, "Base fare")
    assert base["refundable"] == 0.0
    assert base["non_refundable"] == 3550.0


def test_taxes_refundable_seat_meal_not():
    q = policy.quote(_booking(travel_date=dt.date(2026, 12, 20), meal_total=300), today=TODAY)
    assert _comp(q, "Taxes & surcharges")["refundable"] == 640.0
    assert _comp(q, "Taxes & surcharges")["non_refundable"] == 0.0
    assert _comp(q, "Seat charges")["non_refundable"] == 1000.0
    assert _comp(q, "Meals")["non_refundable"] == 300.0


def test_refund_never_exceeds_total_and_is_complement_of_charge():
    q = policy.quote(_booking(travel_date=dt.date(2026, 12, 20)), today=TODAY)
    assert q["refundable_total"] <= q["paid_total"]
    assert round(q["refundable_total"] + q["cancellation_charge"], 2) == round(q["paid_total"], 2)


def test_zero_amount_components_dropped():
    q = policy.quote(_booking(seat_charges=0), today=TODAY)
    assert "Seat charges" not in [c["label"] for c in q["components"]]


def test_cancelled_booking_not_eligible():
    q = policy.quote(_booking(status="cancelled"), today=TODAY)
    assert q["eligible"] is False
    assert "cancelled" in (q["reason"] or "").lower()


def test_completed_booking_not_eligible():
    assert policy.quote(_booking(status="completed"), today=TODAY)["eligible"] is False


def test_past_travel_date_not_eligible():
    q = policy.quote(_booking(travel_date=dt.date(2026, 11, 1)), today=TODAY)
    assert q["eligible"] is False


def test_service_fee_reduces_refund(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "flight_cancel_service_fee", 100, raising=False)
    q = policy.quote(_booking(travel_date=dt.date(2026, 12, 20)), today=TODAY)
    assert q["service_fee"] == 100.0
    # far slab: base refund 2662.5 + taxes 640 - fee 100 = 3202.5
    assert q["refundable_total"] == 3202.5


def test_unknown_travel_date_uses_mid_slab():
    q = policy.quote(_booking(travel_date=None), today=TODAY)
    assert _comp(q, "Base fare")["non_refundable"] == round(3550 * 0.50, 2)
