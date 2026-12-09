"""Price Drop Protection service — Increment 2 tests.

NO REAL SUPPLIER OR PAYMENT IS EVER CALLED. The database is SQLite in memory.
Tests cover:
  - Eligibility and ineligibility
  - Protection quote calculations
  - Idempotent protection creation
  - Duplicate active protection prevention
  - Fare equivalence and mismatch cases
  - Passenger, route, date, cabin, baggage, fare-condition mismatches
  - Currency and tax handling
  - Minimum drop threshold
  - Fixed and percentage benefit calculations
  - Maximum benefit and refundable-balance caps
  - Missing supplier evidence
  - Demo/live separation
  - Concurrent operations and duplicate processing
  - Claim creation from comparison
  - Monitor run recording
"""
from __future__ import annotations

import datetime as dt
import decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.models_customer import (
    Base,
    Customer,
    CustomerAdminAuditLog,
    CustomerBooking,
    CustomerBookingPayment,
    CustomerEventNotification,
    CustomerHotelBooking,
    CustomerHotelBookingPayment,
    CustomerNotification,
    CustomerNotificationPreferences,
    CustomerPackageBooking,
    CustomerPackageBookingPayment,
    CustomerPaymentStatus,
    CustomerPriceDropClaim,
    CustomerPriceDropMonitorRun,
    CustomerPriceDropProtection,
    CustomerRefundAttempt,
    FlightProductConfig,
)
from app.services import price_drop_service as svc
from app.services import flight_products_service as products
from app.services import flight_supplier_service as supplier
from tests.conftest import _next_id, make_booking, make_payment


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
def _tables():
    return [
        Customer.__table__, CustomerHotelBooking.__table__, CustomerHotelBookingPayment.__table__,
        CustomerBooking.__table__, CustomerBookingPayment.__table__,
        CustomerPackageBooking.__table__, CustomerPackageBookingPayment.__table__,
        CustomerRefundAttempt.__table__, CustomerAdminAuditLog.__table__,
        CustomerPriceDropProtection.__table__,
        CustomerPriceDropMonitorRun.__table__,
        CustomerPriceDropClaim.__table__,
        FlightProductConfig.__table__,
        CustomerNotification.__table__,
        CustomerNotificationPreferences.__table__,
        CustomerEventNotification.__table__,
    ]


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=_tables())
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture(autouse=True)
def _demo_mode(monkeypatch):
    monkeypatch.setattr(supplier, "active_provider", lambda: "demo")
    monkeypatch.setattr("app.services.supplier_guard.live_payments_environment", lambda: False)


@pytest.fixture()
def customer(db):
    c = Customer(customer_id=_next_id(), customer_code="CUST-PD-SVC-1",
                 full_name="PriceDrop Svc Traveller",
                 email="pd-svc@example.test", mobile="9000000003")
    db.add(c)
    db.flush()
    return c


def _make_booking(db, customer, *, ref="JPH-PD-001", total="10000.00", status="confirmed"):
    return make_booking(db, customer, ref=ref, total=total, status=status)


def _make_payment(db, booking, *, amount="10000.00", status=CustomerPaymentStatus.CAPTURED.value,
                  provider="razorpay", order_id="order_PD1", payment_id="pay_PD1"):
    return make_payment(db, booking, amount=amount, status=status,
                        provider=provider, order_id=order_id, payment_id=payment_id)


def _enable_product(db):
    """Enable price_drop in the product config."""
    cfg = FlightProductConfig(product_code="price_drop", enabled=True, settings=None)
    db.add(cfg)
    db.flush()
    return cfg


FARE_PARAMS = {
    "fare_minor": 1000000,  # INR 10,000
    "from": "BOM",
    "to": "DEL",
    "date": "2026-12-15",
    "trip_type": "one_way",
    "cabin": "economy",
    "adults": 1,
    "children": 0,
    "infants": 0,
}


def _make_protection(db, customer, booking, *, fare=1000000, mode="demo", status="active",
                     max_benefit=500000, window_hours=72):
    prot = CustomerPriceDropProtection(
        protection_id=_next_id(),
        protection_ref=f"JPD-TEST-{_next_id():06d}",
        customer_id=customer.customer_id,
        booking_ref=booking.booking_ref,
        product="flight",
        purchase_mode=mode,
        purchase_fee_minor=29900,
        currency="INR",
        purchase_status=status,
        max_benefit_minor=max_benefit,
        monitoring_window_hours=window_hours,
        original_fare_minor=fare,
        original_route="BOM-DEL",
        original_travel_date=dt.date(2026, 12, 15),
        original_journey_type="one_way",
        original_cabin="economy",
        original_adults=1,
        original_children=0,
        original_infants=0,
        original_fare_conditions_hash=None,
        expires_at=dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=window_hours),
    )
    db.add(prot)
    db.flush()
    return prot


EQUIVALENT_FARE = {
    "fare_minor": 800000,  # INR 8,000 — a 2000 INR drop
    "origin": "BOM",
    "destination": "DEL",
    "departure_date": "2026-12-15",
    "journey_type": "one_way",
    "adults": 1,
    "children": 0,
    "infants": 0,
    "cabin": "economy",
    "currency": "INR",
}


# ===========================================================================
# ELIGIBILITY
# ===========================================================================
class TestEligibility:
    def test_eligible_booking(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        result = svc.is_eligible(db, customer, booking.booking_ref)
        assert result["eligible"] is True
        assert "quote" in result

    def test_ineligible_no_product(self, db, customer):
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        result = svc.is_eligible(db, customer, booking.booking_ref)
        assert result["eligible"] is False

    def test_ineligible_no_captured_payment(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking, status=CustomerPaymentStatus.FAILED.value)
        db.commit()
        result = svc.is_eligible(db, customer, booking.booking_ref)
        assert result["eligible"] is False
        assert "No captured payment" in result["reason"]

    def test_ineligible_booking_not_found(self, db, customer):
        _enable_product(db)
        result = svc.is_eligible(db, customer, "JPB-NONEXISTENT")
        assert result["eligible"] is False

    def test_ineligible_existing_active_protection(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        _make_protection(db, customer, booking)
        db.commit()
        result = svc.is_eligible(db, customer, booking.booking_ref)
        assert result["eligible"] is False
        assert "active protection already exists" in result["reason"]


# ===========================================================================
# QUOTE
# ===========================================================================
class TestQuote:
    def test_quote_returns_all_fields(self, db):
        _enable_product(db)
        q = svc.quote(db)
        assert q["product"] == "price_drop"
        assert q["purchase_fee_minor"] == 29900
        assert q["max_benefit_minor"] == 500000
        assert q["monitoring_window_hours"] == 72
        assert "terms" in q
        assert len(q["terms"]) > 0

    def test_quote_custom_settings(self, db):
        cfg = FlightProductConfig(product_code="price_drop", enabled=True,
                                  settings={"purchase_fee_minor": 50000, "max_benefit_minor": 1000000})
        db.add(cfg)
        db.flush()
        q = svc.quote(db)
        assert q["purchase_fee_minor"] == 50000
        assert q["max_benefit_minor"] == 1000000


# ===========================================================================
# PROTECTION CREATION
# ===========================================================================
class TestProtectionCreation:
    def test_create_happy_path(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = svc.create(db, customer, booking.booking_ref, FARE_PARAMS)
        assert prot.protection_ref.startswith("JPD-")
        assert prot.purchase_mode == "demo"
        assert prot.purchase_status == "active"
        assert prot.original_fare_minor == 1000000
        assert prot.original_route == "BOM-DEL"

    def test_create_idempotent_by_key(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        p1 = svc.create(db, customer, booking.booking_ref, FARE_PARAMS, idempotency_key="idem-1")
        p2 = svc.create(db, customer, booking.booking_ref, FARE_PARAMS, idempotency_key="idem-1")
        assert p1.protection_id == p2.protection_id

    def test_create_idempotent_by_active_booking(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        p1 = svc.create(db, customer, booking.booking_ref, FARE_PARAMS)
        p2 = svc.create(db, customer, booking.booking_ref, FARE_PARAMS)
        assert p1.protection_id == p2.protection_id

    def test_create_unavailable_product(self, db, customer):
        booking = _make_booking(db, customer)
        db.commit()
        with pytest.raises(svc.PriceDropError) as exc:
            svc.create(db, customer, booking.booking_ref, FARE_PARAMS)
        assert exc.value.code == "unavailable"

    def test_create_invalid_fare(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        db.commit()
        with pytest.raises(svc.PriceDropError) as exc:
            svc.create(db, customer, booking.booking_ref, {**FARE_PARAMS, "fare_minor": -100})
        assert exc.value.code == "invalid_fare"

    def test_create_missing_route(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        db.commit()
        with pytest.raises(svc.PriceDropError) as exc:
            svc.create(db, customer, booking.booking_ref, {**FARE_PARAMS, "from": "", "to": ""})
        assert exc.value.code == "invalid_route"

    def test_create_captures_snapshot(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        params = {**FARE_PARAMS, "cabin": "business", "adults": 2, "children": 1}
        prot = svc.create(db, customer, booking.booking_ref, params)
        assert prot.original_cabin == "business"
        assert prot.original_adults == 2
        assert prot.original_children == 1


# ===========================================================================
# PROTECTION LIFECYCLE
# ===========================================================================
class TestProtectionLifecycle:
    def test_get_owned(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = svc.create(db, customer, booking.booking_ref, FARE_PARAMS)
        found = svc.get_owned(db, customer, prot.protection_ref)
        assert found is not None
        assert found.protection_id == prot.protection_id

    def test_list_for_customer(self, db, customer):
        _enable_product(db)
        b1 = _make_booking(db, customer, ref="JPH-PD-L1")
        _make_payment(db, b1)
        db.commit()
        svc.create(db, customer, b1.booking_ref, FARE_PARAMS)
        lst = svc.list_for(db, customer)
        assert len(lst) == 1

    def test_cancel(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = svc.create(db, customer, booking.booking_ref, FARE_PARAMS)
        prot = svc.cancel(db, customer, prot)
        assert prot.purchase_status == "cancelled"

    def test_cancel_idempotent(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = svc.create(db, customer, booking.booking_ref, FARE_PARAMS)
        prot = svc.cancel(db, customer, prot)
        prot = svc.cancel(db, customer, prot)
        assert prot.purchase_status == "cancelled"

    def test_expire(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = svc.create(db, customer, booking.booking_ref, FARE_PARAMS)
        future = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=100)
        assert svc.is_expired(prot, future) is True
        svc.settle_if_expired(db, prot, future)
        assert prot.purchase_status == "expired"


# ===========================================================================
# FARE COMPARISON — EQUIVALENCE
# ===========================================================================
class TestFareEquivalence:
    def test_equivalent_fare_with_drop(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert result.equivalent is True
        assert result.drop_detected is True
        assert result.drop_amount_minor == 200000
        assert result.benefit_minor > 0

    def test_route_mismatch(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "origin": "CCU", "destination": "DEL"}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is False
        assert "route_mismatch" in result.rejection_reasons

    def test_missing_route(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "origin": "", "destination": ""}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is False
        assert "missing_route" in result.rejection_reasons

    def test_departure_date_mismatch(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "departure_date": "2026-12-20"}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is False
        assert "departure_date_mismatch" in result.rejection_reasons

    def test_missing_departure_date(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "departure_date": None}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is False
        assert "missing_departure_date" in result.rejection_reasons

    def test_journey_type_mismatch(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "journey_type": "round_trip"}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is False
        assert "journey_type_mismatch" in result.rejection_reasons

    def test_adults_mismatch(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "adults": 2}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is False
        assert "adults_mismatch" in result.rejection_reasons

    def test_children_mismatch(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "children": 1}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is False
        assert "children_mismatch" in result.rejection_reasons

    def test_infants_mismatch(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "infants": 1}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is False
        assert "infants_mismatch" in result.rejection_reasons

    def test_cabin_mismatch(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "cabin": "business"}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is False
        assert "cabin_mismatch" in result.rejection_reasons

    def test_missing_cabin(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "cabin": ""}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is False
        assert "missing_cabin" in result.rejection_reasons

    def test_currency_mismatch(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "currency": "USD"}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is False
        assert "currency_mismatch" in result.rejection_reasons

    def test_missing_currency(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "currency": ""}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is False
        assert "missing_currency" in result.rejection_reasons

    def test_no_drop_fare_equal(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "fare_minor": 1000000}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is True
        assert result.drop_detected is False

    def test_no_drop_fare_higher(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "fare_minor": 1200000}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is True
        assert result.drop_detected is False

    def test_missing_fare_minor(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {k: v for k, v in EQUIVALENT_FARE.items() if k != "fare_minor"}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is False
        assert "missing_fare" in result.rejection_reasons

    def test_multiple_mismatches(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "origin": "CCU", "adults": 3, "cabin": "first"}
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is False
        assert len(result.rejection_reasons) >= 3


# ===========================================================================
# MINIMUM DROP THRESHOLD
# ===========================================================================
class TestMinDrop:
    def test_below_minimum_drop(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=100050)
        fare = {**EQUIVALENT_FARE, "fare_minor": 100000}  # drop of 50, below default 100
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is True
        assert result.drop_detected is False
        assert "below_minimum_drop" in result.rejection_reasons

    def test_at_minimum_drop(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=100100)
        fare = {**EQUIVALENT_FARE, "fare_minor": 100000}  # drop of 100 = exactly min
        result = svc.compare_fares(db, prot, fare)
        assert result.equivalent is True
        assert result.drop_detected is True


# ===========================================================================
# BENEFIT CALCULATIONS
# ===========================================================================
class TestBenefitCalculation:
    def test_percentage_100(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000, max_benefit=500000)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert result.benefit_minor == 200000  # 100% of 200000 drop, under 500000 cap

    def test_percentage_50(self, db, customer, monkeypatch):
        cfg = FlightProductConfig(product_code="price_drop", enabled=True,
                                  settings={"benefit_percentage": 50})
        db.add(cfg)
        db.flush()
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000, max_benefit=500000)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert result.benefit_minor == 100000  # 50% of 200000

    def test_fixed_benefit_mode(self, db, customer):
        cfg = FlightProductConfig(product_code="price_drop", enabled=True,
                                  settings={"benefit_mode": "fixed", "benefit_fixed_minor": 150000})
        db.add(cfg)
        db.flush()
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000, max_benefit=500000)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert result.benefit_minor == 150000  # fixed 150000, under drop 200000 and max 500000

    def test_fixed_benefit_exceeds_drop(self, db, customer):
        cfg = FlightProductConfig(product_code="price_drop", enabled=True,
                                  settings={"benefit_mode": "fixed", "benefit_fixed_minor": 300000})
        db.add(cfg)
        db.flush()
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000, max_benefit=500000)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert result.benefit_minor == 200000  # capped at the drop

    def test_max_benefit_cap(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000, max_benefit=100000)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert result.benefit_minor == 100000  # capped at max_benefit

    def test_payment_remaining_cap_at_claim_time(self, db, customer):
        """Payment remaining cap is applied at claim time, not in compare_fares."""
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking, amount="500.00")  # captured = 50000 minor
        db.commit()
        prot = _make_protection(db, customer, booking, fare=1000000, max_benefit=500000)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        # compare_fares does NOT cap by payment remaining (200000 benefit)
        assert result.benefit_minor == 200000
        # create_claim DOES cap by payment remaining (50000)
        cl = svc.create_claim(db, prot, customer, result)
        assert cl.benefit_minor == 50000  # capped at captured 50000

    def test_benefit_public_api(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000, max_benefit=500000)
        b = svc.calculate_benefit(db, prot, 200000)
        assert b == 200000  # 100% of drop, under cap

    def test_benefit_zero_drop(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000, max_benefit=500000)
        b = svc.calculate_benefit(db, prot, 0)
        assert b == 0


# ===========================================================================
# DEMO / LIVE SEPARATION
# ===========================================================================
class TestDemoLive:
    def test_demo_compare_no_drop(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        result = svc.demo_compare(db, prot)
        assert result.equivalent is True
        assert result.drop_detected is False

    def test_demo_compare_simulated_drop(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000)
        result = svc.demo_compare(db, prot, simulated_fare_minor=800000)
        assert result.equivalent is True
        assert result.drop_detected is True
        assert result.drop_amount_minor == 200000

    def test_demo_compare_refuses_in_live_mode(self, db, customer, monkeypatch):
        monkeypatch.setattr(supplier, "active_provider", lambda: "tbo")
        monkeypatch.setattr("app.services.supplier_guard.live_payments_environment", lambda: True)
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        with pytest.raises(svc.PriceDropError) as exc:
            svc.demo_compare(db, prot)
        assert exc.value.code == "not_demo"

    def test_live_compare_refuses_in_demo_mode(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        with pytest.raises(svc.PriceDropError) as exc:
            svc.live_compare(db, prot, EQUIVALENT_FARE)
        assert exc.value.code == "not_live"

    def test_live_compare_with_live_supplier(self, db, customer, monkeypatch):
        monkeypatch.setattr(supplier, "active_provider", lambda: "tbo")
        monkeypatch.setattr("app.services.supplier_guard.live_payments_environment", lambda: True)
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        result = svc.live_compare(db, prot, EQUIVALENT_FARE)
        assert result.equivalent is True
        assert result.drop_detected is True

    def test_live_compare_missing_fare(self, db, customer, monkeypatch):
        monkeypatch.setattr(supplier, "active_provider", lambda: "tbo")
        monkeypatch.setattr("app.services.supplier_guard.live_payments_environment", lambda: True)
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        with pytest.raises(svc.PriceDropError) as exc:
            svc.live_compare(db, prot, {})
        assert exc.value.code == "missing_fare"

    def test_protection_mode_demo(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = svc.create(db, customer, booking.booking_ref, FARE_PARAMS)
        assert prot.purchase_mode == "demo"

    def test_protection_mode_live(self, db, customer, monkeypatch):
        monkeypatch.setattr(supplier, "active_provider", lambda: "tbo")
        monkeypatch.setattr("app.services.supplier_guard.live_payments_environment", lambda: True)
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = svc.create(db, customer, booking.booking_ref, FARE_PARAMS)
        assert prot.purchase_mode == "live"
        assert prot.purchase_status == "pending"


# ===========================================================================
# MONITOR RUN RECORDING
# ===========================================================================
class TestMonitorRun:
    def test_record_completed_run(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        run = svc.record_monitor_run(db, prot, supplier_queried="demo",
                                     fare_found_minor=800000, fare_equivalent=True,
                                     drop_detected=True)
        assert run.run_id is not None
        assert run.status == "completed"
        assert run.fare_found_minor == 800000
        assert run.fare_equivalent is True

    def test_record_failed_run(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        run = svc.record_monitor_run(db, prot, status="failed",
                                     error_detail="Supplier timeout")
        assert run.status == "failed"
        assert run.error_detail == "Supplier timeout"

    def test_record_skipped_run(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        run = svc.record_monitor_run(db, prot, status="skipped",
                                     error_detail="Protection expired")
        assert run.status == "skipped"


# ===========================================================================
# CLAIM CREATION
# ===========================================================================
class TestClaimCreation:
    def test_create_claim_happy_path(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = _make_protection(db, customer, booking)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        cl = svc.create_claim(db, prot, customer, result)
        assert cl.claim_ref.startswith("JPC-")
        assert cl.status == "demo_confirmed"  # demo mode => demo_confirmed
        assert cl.benefit_minor <= result.benefit_minor
        assert cl.drop_amount_minor == 200000
        assert prot.purchase_status == "claimed"

    def test_create_claim_idempotent(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = _make_protection(db, customer, booking)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        cl1 = svc.create_claim(db, prot, customer, result)
        cl2 = svc.create_claim(db, prot, customer, result)
        assert cl1.claim_id == cl2.claim_id

    def test_create_claim_no_drop(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = _make_protection(db, customer, booking)
        result = svc.compare_fares(db, prot, {**EQUIVALENT_FARE, "fare_minor": 1000000})
        with pytest.raises(svc.PriceDropError) as exc:
            svc.create_claim(db, prot, customer, result)
        assert exc.value.code == "no_qualifying_drop"

    def test_create_claim_expired_protection(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = _make_protection(db, customer, booking)
        future = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=100)
        svc.settle_if_expired(db, prot, future)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        with pytest.raises(svc.PriceDropError) as exc:
            svc.create_claim(db, prot, customer, result)
        assert exc.value.code == "wrong_state"

    def test_claim_stores_evidence(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = _make_protection(db, customer, booking)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        cl = svc.create_claim(db, prot, customer, result)
        assert cl.comparison_fare_minor == 800000
        assert cl.comparison_cabin == "economy"
        assert cl.comparison_journey_type == "one_way"

    def test_claim_with_monitor_run(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = _make_protection(db, customer, booking)
        run = svc.record_monitor_run(db, prot, supplier_queried="demo",
                                     fare_found_minor=800000, fare_equivalent=True,
                                     drop_detected=True)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        cl = svc.create_claim(db, prot, customer, result, monitor_run=run)
        assert cl.monitor_run_id == run.run_id


# ===========================================================================
# CONCURRENT OPERATIONS
# ===========================================================================
class TestConcurrency:
    def test_duplicate_protection_prevented(self, db, customer):
        _enable_product(db)
        b1 = _make_booking(db, customer, ref="JPH-CONC-1")
        _make_payment(db, b1)
        db.commit()
        p1 = svc.create(db, customer, b1.booking_ref, FARE_PARAMS)
        p2 = svc.create(db, customer, b1.booking_ref, FARE_PARAMS)
        assert p1.protection_id == p2.protection_id

    def test_duplicate_claim_prevented(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = _make_protection(db, customer, booking)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        cl1 = svc.create_claim(db, prot, customer, result)
        cl2 = svc.create_claim(db, prot, customer, result)
        assert cl1.claim_id == cl2.claim_id


# ===========================================================================
# EVIDENCE STORAGE
# ===========================================================================
class TestEvidenceStorage:
    def test_comparison_evidence_stored(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert "original" in result.evidence
        assert "comparison" in result.evidence
        assert result.evidence["drop"] == "detected"
        assert result.evidence["drop_amount_minor"] == 200000
        assert result.outcome == "comparable"

    def test_rejection_evidence_stored(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "origin": "CCU"}
        result = svc.compare_fares(db, prot, fare)
        assert "mismatches" in result.evidence

    def test_conditions_hash_computed(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        prot.original_fare_conditions_hash = "a344cfcc6ca6e0706b0e643ed8260049bd1f762bbafef959aa58ce7bb4d8b228"
        db.flush()
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert result.comparison_fare_conditions_hash != ""
        assert len(result.comparison_fare_conditions_hash) == 64  # sha256 hex


# ===========================================================================
# EVIDENCE OUTCOME CONTRACT (Increment 7A)
# ===========================================================================
class TestEvidenceOutcomeContract:
    """The evidence dict must carry ``outcome`` matching ``ComparisonResult.outcome``
    so that ``validate_claim`` can check it from the stored evidence alone."""

    def test_comparable_drop_evidence_has_outcome(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert result.outcome == "comparable"
        assert result.evidence["outcome"] == "comparable"

    def test_comparable_no_drop_evidence_has_outcome(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=800000)
        fare = {**EQUIVALENT_FARE}  # fare_minor=800000, same as original
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "comparable"
        assert result.evidence["outcome"] == "comparable"
        assert result.evidence["drop"] == "none"

    def test_not_comparable_evidence_has_outcome(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "origin": "CCU"}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "not_comparable"
        assert result.evidence["outcome"] == "not_comparable"

    def test_inconclusive_evidence_has_outcome(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "origin": "", "destination": ""}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "inconclusive"
        assert result.evidence["outcome"] == "inconclusive"

    def test_missing_fare_evidence_has_outcome(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE}
        del fare["fare_minor"]
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "not_comparable"
        assert result.evidence["outcome"] == "not_comparable"

    def test_below_minimum_drop_evidence_has_comparable_outcome(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000)
        fare = {**EQUIVALENT_FARE, "fare_minor": 999950}  # only 50 minor drop
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "comparable"
        assert result.evidence["outcome"] == "comparable"
        assert "below_minimum_drop" in result.rejection_reasons

    def test_evidence_outcome_matches_result_outcome_always(self, db, customer):
        """The evidence dict outcome must match the ComparisonResult outcome
        across all code paths."""
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        cases = [
            EQUIVALENT_FARE,                                       # comparable + drop
            {**EQUIVALENT_FARE, "fare_minor": 1000000},            # comparable + no drop
            {**EQUIVALENT_FARE, "origin": "CCU"},                  # not_comparable
            {**EQUIVALENT_FARE, "origin": "", "destination": ""},  # inconclusive
            {**EQUIVALENT_FARE, "fare_minor": 999950},             # comparable + below min
        ]
        for fare in cases:
            result = svc.compare_fares(db, prot, fare)
            assert result.evidence.get("outcome") == result.outcome, (
                f"Evidence outcome {result.evidence.get('outcome')!r} != "
                f"result.outcome {result.outcome!r} for fare {fare}"
            )


# ===========================================================================
# HARDENING: 3-STATE OUTCOME
# ===========================================================================
class TestThreeStateOutcome:
    """Requirement A: comparable / not_comparable / inconclusive."""

    def test_comparable(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert result.outcome == "comparable"
        assert result.equivalent is True

    def test_not_comparable_route_mismatch(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "origin": "CCU"}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "not_comparable"
        assert result.equivalent is False
        assert "route_mismatch" in result.rejection_reasons

    def test_inconclusive_missing_route(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "origin": "", "destination": ""}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "inconclusive"
        assert result.equivalent is False
        assert "missing_route" in result.rejection_reasons

    def test_inconclusive_missing_departure_date(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "departure_date": None}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "inconclusive"
        assert "missing_departure_date" in result.rejection_reasons

    def test_inconclusive_missing_cabin(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "cabin": ""}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "inconclusive"
        assert "missing_cabin" in result.rejection_reasons

    def test_inconclusive_missing_currency(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "currency": ""}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "inconclusive"
        assert "missing_currency" in result.rejection_reasons

    def test_not_comparable_beats_inconclusive(self, db, customer):
        """When both mismatches and missing evidence exist, outcome is not_comparable."""
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "origin": "CCU", "cabin": ""}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "not_comparable"


# ===========================================================================
# HARDENING: ROUND-TRIP RETURN DATE (Req B)
# ===========================================================================
class TestReturnDate:
    def test_round_trip_return_date_match(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        prot.original_journey_type = "round_trip"
        prot.original_return_date = dt.date(2026, 12, 20)
        db.flush()
        fare = {**EQUIVALENT_FARE, "journey_type": "round_trip",
                "return_date": "2026-12-20"}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "comparable"

    def test_round_trip_return_date_mismatch(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        prot.original_journey_type = "round_trip"
        prot.original_return_date = dt.date(2026, 12, 20)
        db.flush()
        fare = {**EQUIVALENT_FARE, "journey_type": "round_trip",
                "return_date": "2026-12-25"}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "not_comparable"
        assert "return_date_mismatch" in result.rejection_reasons

    def test_round_trip_missing_return_date(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        prot.original_journey_type = "round_trip"
        prot.original_return_date = dt.date(2026, 12, 20)
        db.flush()
        fare = {**EQUIVALENT_FARE, "journey_type": "round_trip"}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "inconclusive"
        assert "missing_return_date" in result.rejection_reasons

    def test_one_way_ignores_return_date(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert result.outcome == "comparable"


# ===========================================================================
# HARDENING: FARE CONDITIONS DIMENSIONS (Req A)
# ===========================================================================
class TestFareConditions:
    def test_fare_family_mismatch(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        prot.original_fare_family = "SAVER"
        db.flush()
        fare = {**EQUIVALENT_FARE, "fare_family": "FLEXI"}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "not_comparable"
        assert "fare_family_mismatch" in result.rejection_reasons

    def test_fare_family_missing_inconclusive(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        prot.original_fare_family = "SAVER"
        db.flush()
        fare = {**EQUIVALENT_FARE}  # no fare_family
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "inconclusive"
        assert "missing_fare_family" in result.rejection_reasons

    def test_baggage_mismatch(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        prot.original_baggage_allowance = "15kg"
        db.flush()
        fare = {**EQUIVALENT_FARE, "baggage_allowance": "7kg"}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "not_comparable"
        assert "baggage_mismatch" in result.rejection_reasons

    def test_cancellation_conditions_mismatch(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        prot.original_cancellation_conditions = "non-refundable"
        db.flush()
        fare = {**EQUIVALENT_FARE, "cancellation_conditions": "refundable"}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "not_comparable"
        assert "cancellation_conditions_mismatch" in result.rejection_reasons

    def test_change_conditions_mismatch(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        prot.original_change_conditions = "no-changes"
        db.flush()
        fare = {**EQUIVALENT_FARE, "change_conditions": "free-change"}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "not_comparable"
        assert "change_conditions_mismatch" in result.rejection_reasons


# ===========================================================================
# HARDENING: TOTAL PAYABLE DROP LOGIC (Req A)
# ===========================================================================
class TestTotalPayableDrop:
    def test_headline_drop_but_total_unchanged(self, db, customer):
        """Lower headline fare does NOT qualify when total payable didn't drop."""
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000)
        prot.original_total_minor = 1200000  # taxes included
        db.flush()
        fare = {**EQUIVALENT_FARE, "fare_minor": 800000, "total_minor": 1200000}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "comparable"
        assert result.drop_detected is False
        assert result.evidence.get("headline_fare_lower") is True

    def test_total_drop_qualifies(self, db, customer):
        """When total_minor drops, that's the qualifying drop metric."""
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000)
        prot.original_total_minor = 1200000
        db.flush()
        fare = {**EQUIVALENT_FARE, "fare_minor": 800000, "total_minor": 1000000}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "comparable"
        assert result.drop_detected is True
        assert result.drop_amount_minor == 200000  # 1200000 - 1000000
        assert result.evidence["metric"] == "total_minor"

    def test_no_total_falls_back_to_fare(self, db, customer):
        """Without total_minor, fare_minor is the drop metric (existing behaviour)."""
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert result.drop_detected is True
        assert result.drop_amount_minor == 200000
        assert result.evidence["metric"] == "fare_minor"


# ===========================================================================
# HARDENING: ADVERSARIAL INPUTS (Req C)
# ===========================================================================
class TestAdversarialInputs:
    def test_negative_fare_rejected(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {**EQUIVALENT_FARE, "fare_minor": -500000}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "not_comparable"
        assert "negative_fare" in result.rejection_reasons

    def test_missing_fare_minor_rejected(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking)
        fare = {k: v for k, v in EQUIVALENT_FARE.items() if k != "fare_minor"}
        result = svc.compare_fares(db, prot, fare)
        assert result.outcome == "not_comparable"
        assert "missing_fare" in result.rejection_reasons

    def test_cannot_supply_payment_remaining(self, db, customer):
        """Customer cannot inject payment_remaining_minor into compare_fares."""
        import inspect
        sig = inspect.signature(svc.compare_fares)
        assert "payment_remaining_minor" not in sig.parameters

    def test_cannot_supply_payment_remaining_to_calculate(self, db, customer):
        """Customer cannot inject payment_remaining_minor into calculate_benefit."""
        import inspect
        sig = inspect.signature(svc.calculate_benefit)
        assert "payment_remaining_minor" not in sig.parameters

    def test_benefit_never_exceeds_drop(self, db, customer):
        """Even with generous configuration, benefit <= drop."""
        cfg = FlightProductConfig(
            product_code="price_drop", enabled=True,
            settings={"benefit_mode": "fixed", "benefit_fixed_minor": 9999999},
        )
        db.add(cfg)
        db.flush()
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000, max_benefit=9999999)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert result.benefit_minor == 200000  # capped at the actual drop

    def test_benefit_never_exceeds_max_benefit(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000, max_benefit=50000)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert result.benefit_minor == 50000  # capped at max_benefit

    def test_benefit_never_negative(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000, max_benefit=500000)
        b = svc.calculate_benefit(db, prot, 0)
        assert b == 0

    def test_benefit_zero_drop(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        prot = _make_protection(db, customer, booking, fare=1000000, max_benefit=500000)
        b = svc.calculate_benefit(db, prot, -100)  # negative "drop"
        assert b == 0

    def test_claim_capped_by_payment_remaining(self, db, customer):
        """create_claim applies the payment-remaining cap from DB records."""
        _enable_product(db)
        booking = _make_booking(db, customer, total="200.00")
        _make_payment(db, booking, amount="200.00")  # captured = 20000 minor
        db.commit()
        prot = _make_protection(db, customer, booking, fare=1000000, max_benefit=500000)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        assert result.benefit_minor == 200000  # uncapped in compare
        cl = svc.create_claim(db, prot, customer, result)
        assert cl.benefit_minor == 20000  # capped at captured payment

    def test_claim_zero_remaining_produces_zero_benefit(self, db, customer):
        """When payment is fully refunded, claim benefit is zero."""
        _enable_product(db)
        booking = _make_booking(db, customer)
        # Payment with zero amount remaining
        pay = _make_payment(db, booking, amount="0.01")
        db.commit()
        prot = _make_protection(db, customer, booking, fare=1000000, max_benefit=500000)
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        # Even with a qualifying drop, the claim benefit is capped by payment
        cl = svc.create_claim(db, prot, customer, result)
        assert cl.benefit_minor <= 1  # at most 1 paisa


# ===========================================================================
# HARDENING: DEMO CLAIM STATUS (Req D)
# ===========================================================================
class TestDemoClaimStatus:
    def test_demo_protection_produces_demo_confirmed(self, db, customer):
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = _make_protection(db, customer, booking, mode="demo")
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        cl = svc.create_claim(db, prot, customer, result)
        assert cl.status == "demo_confirmed"

    def test_live_protection_produces_confirmed(self, db, customer, monkeypatch):
        monkeypatch.setattr(supplier, "active_provider", lambda: "tbo")
        monkeypatch.setattr("app.services.supplier_guard.live_payments_environment", lambda: True)
        _enable_product(db)
        booking = _make_booking(db, customer)
        _make_payment(db, booking)
        db.commit()
        prot = _make_protection(db, customer, booking, mode="live")
        result = svc.compare_fares(db, prot, EQUIVALENT_FARE)
        cl = svc.create_claim(db, prot, customer, result)
        assert cl.status == "confirmed"
