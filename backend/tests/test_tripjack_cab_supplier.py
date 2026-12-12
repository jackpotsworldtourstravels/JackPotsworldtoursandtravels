"""The MOCK TripJack cab supplier — the second cab supplier, alongside the fleet.

Nothing here touches a network or a credential: CAB_SUPPLIER=mock runs the
real schema parsers (``schemas.parse_quotes`` etc.) against ``mock.py``'s
synthetic payloads, which are in TripJack's OWN wire shape. What is pinned:

  * the fleet path (``customer_cab_pricing_service``) is completely untouched
    by this switch — it has no ``CAB_SUPPLIER`` dependency at all;
  * CAB_SUPPLIER=fleet (the default) refuses every TripJack call with
    CabSupplierError, never silently falling back to a provider;
  * the mock quotes/booking/payment responses parse through the SAME
    dataclasses the live client would produce, and are clearly tagged
    ``provider="tripjack"`` (mapper-level; the mock module itself names
    nothing real);
  * ``reprice`` re-matches a (vendor_id, quotation_id, quote_child_id) against
    a fresh quotes call and refuses when it is not found — a client-sent fare
    is never trusted;
  * the booking snapshot it produces satisfies the same arithmetic the
    ``customer_cab_bookings`` CHECK constraints enforce
    (subtotal = base_fare + ... ; total_amount = subtotal + gst - discount).
"""
from __future__ import annotations

from decimal import Decimal

import pytest

import app.config
from app.integrations.tripjack_cab import schemas
from app.services import cab_supplier_service as css

ORIGIN = schemas.LocationDto(
    display_address="IGI Airport Terminal 3, Delhi", lat="28.5550838", long="77.0844015",
    address=schemas.LocationAddress(city="Delhi", country="India"),
)
DESTINATION = schemas.LocationDto(
    display_address="CP, New Delhi, Delhi, India", lat="28.6304203", long="77.21772159999999",
    address=schemas.LocationAddress(city="New Delhi", country="India"),
)


def _criteria(**overrides):
    base = dict(
        origin=ORIGIN, destination=DESTINATION, trip_type="oneway", journey_type="airport_transfer",
        pickup_date="2026-12-20 09:00", return_date=None, passengers=2,
    )
    base.update(overrides)
    return base


def test_active_provider_defaults_to_fleet(monkeypatch):
    monkeypatch.setattr(app.config.settings, "cab_supplier", "")
    assert css.active_provider() == css.FLEET
    assert not css.tripjack_enabled()
    monkeypatch.setattr(app.config.settings, "cab_supplier", "nonsense")
    assert css.active_provider() == css.FLEET


def test_fleet_mode_refuses_every_tripjack_call(monkeypatch):
    monkeypatch.setattr(app.config.settings, "cab_supplier", "fleet")
    with pytest.raises(css.CabSupplierError):
        css.search(_criteria())


def test_mock_quotes_return_tripjack_shaped_results(monkeypatch):
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    assert css.active_provider() == css.MOCK
    assert css.tripjack_enabled()

    env = css.search(_criteria())
    assert env["provider"] == "tripjack"
    assert env["results"], "the mock supplier must return at least one plan"
    row = env["results"][0]
    for key in ("code", "name", "category", "seats", "fare", "quote_key"):
        assert key in row
    assert row["fare"]["currency"] == "INR"
    assert row["fare"]["total"] > 0
    qk = row["quote_key"]
    assert {"vendor_id", "quotation_id", "quote_child_id"} <= qk.keys()


def test_mock_quotes_are_deterministic_per_route(monkeypatch):
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    a = css.search(_criteria())
    b = css.search(_criteria())
    assert [r["quote_key"] for r in a["results"]] == [r["quote_key"] for r in b["results"]]
    assert [r["fare"]["total"] for r in a["results"]] == [r["fare"]["total"] for r in b["results"]]


def test_reprice_matches_a_chosen_quote_and_satisfies_booking_arithmetic(monkeypatch):
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    env = css.search(_criteria())
    chosen = env["results"][0]
    qk = chosen["quote_key"]

    snapshot = css.reprice(_criteria(), qk["vendor_id"], qk["quotation_id"], qk["quote_child_id"])

    # The CHECK constraints customer_cab_bookings enforces, replicated here so
    # a drift in the mapper is caught before it ever reaches the database.
    subtotal_sum = (
        Decimal(str(snapshot["base_fare"])) + Decimal(str(snapshot["km_charge"]))
        + Decimal(str(snapshot["driver_allowance"])) + Decimal(str(snapshot["night_charge"]))
        + Decimal(str(snapshot["toll_charge"])) + Decimal(str(snapshot["airport_fee"]))
    )
    assert subtotal_sum == Decimal(str(snapshot["subtotal"]))
    total_sum = Decimal(str(snapshot["subtotal"])) + Decimal(str(snapshot["gst"])) - Decimal(str(snapshot["discount"]))
    assert total_sum == Decimal(str(snapshot["total_amount"]))
    assert Decimal(str(snapshot["total_amount"])) == Decimal(str(chosen["fare"]["total"]))
    assert 0 <= snapshot["gst_pct"] <= 100
    assert snapshot["fare_breakdown"]["provider"] == "tripjack"
    assert snapshot["fare_breakdown"]["quotation_id"] == qk["quotation_id"]


def test_reprice_refuses_a_quote_that_no_longer_matches(monkeypatch):
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    css.search(_criteria())
    with pytest.raises(css.CabSupplierError):
        css.reprice(_criteria(), 999999, "not-a-real-quotation-id", "not-a-real-child-id")


def test_mock_booking_and_payment_round_trip(monkeypatch):
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    env = css.search(_criteria())
    chosen = env["results"][0]
    qk = chosen["quote_key"]
    snapshot = css.reprice(_criteria(), qk["vendor_id"], qk["quotation_id"], qk["quote_child_id"])

    booking, payment = css.confirm_vendor_booking(
        booking_snapshot=snapshot,
        journey_info={"journeyType": "airport_transfer", "tripType": "oneway", "pickupDateTime": "2026-12-20T09:00:00"},
        route_detail={"isDomestic": True, "origin": ORIGIN.to_body(), "destination": DESTINATION.to_body()},
        passenger={"firstName": "Jack", "lastName": "Jerry", "email": "jack@example.com", "phone": "+919999999999"},
        agent_email="agent@jackpotsworldtours.com", agent_phone="+919999999998", agent_id=1,
        pay_user_id="617306",
    )
    assert booking.booking_id
    assert booking.status == "PAYMENT_PENDING"
    assert payment["data"]["status"] == "SUCCESS"
