"""Price Drop Claim lifecycle tests — Increment 4.

NO REAL PROVIDER IS EVER CALLED. The database is SQLite in memory.
Tests cover the complete claim lifecycle, maker-checker, refund safety,
and provider outcomes via the existing refund service.
"""
from __future__ import annotations

import datetime as dt
from types import SimpleNamespace
from unittest.mock import patch, MagicMock

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.models_customer import (
    Base,
    Customer,
    CustomerAdminAuditLog,
    CustomerBooking,
    CustomerBookingPayment,
    CustomerCancellationRequest,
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
)
from app.models_v2 import UserRole
from app.services import price_drop_claim_service as svc
from app.services import customer_refund_service as refund_svc
from app.services import price_drop_service as pds
from app.services.payments import base as P
from tests.conftest import _next_id, make_booking, make_payment


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
def _tables():
    return [
        Customer.__table__, CustomerHotelBooking.__table__, CustomerHotelBookingPayment.__table__,
        CustomerBooking.__table__, CustomerBookingPayment.__table__,
        CustomerPackageBooking.__table__, CustomerPackageBookingPayment.__table__,
        CustomerCancellationRequest.__table__, CustomerRefundAttempt.__table__,
        CustomerAdminAuditLog.__table__,
        CustomerPriceDropProtection.__table__,
        CustomerPriceDropMonitorRun.__table__,
        CustomerPriceDropClaim.__table__,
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
def _default_settings(monkeypatch):
    monkeypatch.setattr(settings, "refund_approval_threshold_minor", 0)
    monkeypatch.setattr(settings, "refund_reconcile_min_age_seconds", 0)
    monkeypatch.setattr(settings, "refund_stale_hours", 24)


def _make_customer(db) -> Customer:
    c = Customer(
        customer_id=_next_id(),
        customer_code=f"CUS-{_next_id():06d}",
        full_name="Test Customer",
        email="test@example.com",
        mobile="9000000001",
    )
    db.add(c)
    db.flush()
    return c


def _make_protection(db, customer, *, mode="live", status_val="claimed",
                     fare=100000, max_benefit=500000, booking_ref=None) -> CustomerPriceDropProtection:
    bref = booking_ref or f"JWB-{_next_id():06d}"
    p = CustomerPriceDropProtection(
        protection_id=_next_id(),
        protection_ref=f"JPD-{_next_id():06d}",
        customer_id=customer.customer_id,
        booking_ref=bref,
        product="flight",
        purchase_mode=mode,
        purchase_fee_minor=29900,
        currency="INR",
        purchase_status=status_val,
        max_benefit_minor=max_benefit,
        monitoring_window_hours=72,
        original_fare_minor=fare,
        original_journey_type="one_way",
        original_adults=1,
        original_children=0,
        original_infants=0,
        expires_at=dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=72),
    )
    db.add(p)
    db.flush()
    return p


def _make_claim(db, protection, customer, *, status_val="confirmed",
                drop=20000, benefit=20000) -> CustomerPriceDropClaim:
    now = dt.datetime.now(dt.timezone.utc)
    c = CustomerPriceDropClaim(
        claim_id=_next_id(),
        claim_ref=f"JPC-{_next_id():06d}",
        protection_id=protection.protection_id,
        customer_id=customer.customer_id,
        status=status_val,
        comparison_fare_minor=protection.original_fare_minor - drop,
        drop_amount_minor=drop,
        benefit_minor=benefit,
        comparison_evidence={
            "outcome": "comparable",
            "comparison": {
                "origin": "DEL", "destination": "BOM",
                "departure_date": "2026-12-15",
                "journey_type": "one_way", "cabin": "economy",
                "adults": 1, "children": 0, "infants": 0,
                "currency": "INR",
            },
        },
        comparison_at=now,
        comparison_route="DEL-BOM",
        comparison_travel_date=dt.date(2026, 12, 15),
        comparison_journey_type="one_way",
        comparison_cabin="economy",
        comparison_adults=1,
        comparison_children=0,
        comparison_infants=0,
    )
    db.add(c)
    db.flush()
    return c


def _make_booking_and_payment(db, customer, booking_ref, *, amount="1000.00", provider="razorpay"):
    bk = make_booking(db, customer, ref=booking_ref, total=amount, status="confirmed")
    pay = make_payment(db, bk, amount=amount, status=CustomerPaymentStatus.CAPTURED.value,
                       provider=provider, payment_id=f"pay_{_next_id()}")
    return bk, pay


def _actor(user_id, role=UserRole.SUPER_ADMIN, perms=None):
    a = SimpleNamespace(user_id=user_id, role=role, _permissions=perms or set())
    return a


# ---------------------------------------------------------------------------
# Claim lifecycle — submit for review
# ---------------------------------------------------------------------------
class TestSubmitForReview:
    def test_confirmed_claim_moves_to_pending_review(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer)
        db.commit()

        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True), \
             patch("app.services.price_drop_claim_service.pds.settle_if_expired"), \
             patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
            result = svc.submit_for_review(db, claim.claim_ref, actor)

        assert result.status == "pending_review"
        assert result.reviewed_by_user_id == 1
        assert result.reviewed_at is not None

    def test_already_pending_review_is_idempotent(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer, status_val="pending_review")
        db.commit()

        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            result = svc.submit_for_review(db, claim.claim_ref, actor)
        assert result.status == "pending_review"

    def test_wrong_state_raises(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer, status_val="rejected")
        db.commit()

        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with pytest.raises(svc.ClaimError, match="can only be|cannot|An already|Only a"):
                svc.submit_for_review(db, claim.claim_ref, actor)

    def test_requires_refund_execute(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer)
        db.commit()

        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=False):
            with pytest.raises(svc.ClaimError, match="Missing required permission"):
                svc.submit_for_review(db, claim.claim_ref, actor)


# ---------------------------------------------------------------------------
# Claim lifecycle — approval
# ---------------------------------------------------------------------------
class TestApproval:
    def test_pending_review_to_approved(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer, status_val="pending_review")
        claim.reviewed_by_user_id = 1
        claim.reviewed_at = dt.datetime.now(dt.timezone.utc)
        db.commit()

        actor = _actor(2)  # Different person
        with patch("app.services.price_drop_claim_service._has", return_value=True), \
             patch("app.services.price_drop_claim_service.pds.settle_if_expired"), \
             patch("app.services.price_drop_claim_service.pds.settings", return_value=pds.DEFAULT_SETTINGS), \
             patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
            result = svc.approve_claim(db, claim.claim_ref, actor)

        assert result.status == "approved"
        assert result.approved_by_user_id == 2
        assert result.approved_at is not None

    def test_already_approved_is_idempotent(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer, status_val="approved")
        db.commit()

        actor = _actor(2)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            result = svc.approve_claim(db, claim.claim_ref, actor)
        assert result.status == "approved"

    def test_wrong_state_raises(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer, status_val="confirmed")
        db.commit()

        actor = _actor(2)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with pytest.raises(svc.ClaimError, match="can only be|cannot|An already|Only a"):
                svc.approve_claim(db, claim.claim_ref, actor)

    def test_requires_refund_authorize(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer, status_val="pending_review")
        db.commit()

        actor = _actor(2)
        with patch("app.services.price_drop_claim_service._has", return_value=False):
            with pytest.raises(svc.ClaimError, match="Missing required permission"):
                svc.approve_claim(db, claim.claim_ref, actor)


# ---------------------------------------------------------------------------
# Maker-checker enforcement
# ---------------------------------------------------------------------------
class TestMakerChecker:
    def test_initiator_cannot_approve(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer, status_val="pending_review")
        claim.reviewed_by_user_id = 1
        db.commit()

        actor = _actor(1)  # Same person
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with pytest.raises(svc.ClaimError, match="submitted this claim"):
                svc.approve_claim(db, claim.claim_ref, actor)

    def test_different_person_can_approve(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer, status_val="pending_review")
        claim.reviewed_by_user_id = 1
        claim.reviewed_at = dt.datetime.now(dt.timezone.utc)
        db.commit()

        actor = _actor(2)
        with patch("app.services.price_drop_claim_service._has", return_value=True), \
             patch("app.services.price_drop_claim_service.pds.settle_if_expired"), \
             patch("app.services.price_drop_claim_service.pds.settings", return_value=pds.DEFAULT_SETTINGS), \
             patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
            result = svc.approve_claim(db, claim.claim_ref, actor)
        assert result.status == "approved"

    def test_repeated_approval_is_idempotent(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer, status_val="approved")
        claim.approved_by_user_id = 2
        db.commit()

        actor = _actor(2)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            result = svc.approve_claim(db, claim.claim_ref, actor)
        assert result.status == "approved"


# ---------------------------------------------------------------------------
# Rejection
# ---------------------------------------------------------------------------
class TestRejection:
    def test_reject_with_reason(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer)
        db.commit()

        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            result = svc.reject_claim(db, claim.claim_ref, actor, reason="Evidence insufficient")
        assert result.status == "rejected"
        assert result.rejection_reason == "Evidence insufficient"

    def test_reject_without_reason_raises(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer)
        db.commit()

        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with pytest.raises(svc.ClaimError, match="rejection reason is mandatory"):
                svc.reject_claim(db, claim.claim_ref, actor, reason="")

    def test_already_rejected_is_idempotent(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer, status_val="rejected")
        db.commit()

        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            result = svc.reject_claim(db, claim.claim_ref, actor, reason="duplicate")
        assert result.status == "rejected"

    def test_already_paid_cannot_reject(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer, status_val="benefit_paid")
        db.commit()

        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with pytest.raises(svc.ClaimError, match="can only be|cannot|An already|Only a"):
                svc.reject_claim(db, claim.claim_ref, actor, reason="mistake")

    def test_processing_refund_cannot_reject(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer, status_val="benefit_processing")
        db.commit()

        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with pytest.raises(svc.ClaimError, match="can only be|cannot|An already|Only a"):
                svc.reject_claim(db, claim.claim_ref, actor, reason="too late")

    def test_rejected_claim_cannot_enter_refund_pipeline(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer, status_val="rejected")
        db.commit()

        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with pytest.raises(svc.ClaimError, match="can only be|cannot|An already|Only a"):
                svc.initiate_payout(db, claim.claim_ref, actor)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
class TestValidation:
    def test_valid_claim_eligible(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer)
        db.commit()

        with patch("app.services.price_drop_claim_service.pds.settle_if_expired"), \
             patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
            result = svc.validate_claim(db, claim)
        assert result["eligible"] is True
        assert result["reasons"] == []

    def test_demo_claim_ineligible(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer, mode="demo")
        claim = _make_claim(db, prot, customer, status_val="demo_confirmed")
        db.commit()

        result = svc.validate_claim(db, claim)
        assert result["eligible"] is False
        assert any("Demo" in r for r in result["reasons"])

    def test_expired_protection_ineligible(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer, status_val="expired")
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer)
        db.commit()

        with patch("app.services.price_drop_claim_service.pds.settle_if_expired"), \
             patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
            result = svc.validate_claim(db, claim)
        assert result["eligible"] is False
        assert any("expired" in r.lower() for r in result["reasons"])

    def test_missing_evidence_ineligible(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer)
        claim.comparison_evidence = None
        db.commit()

        with patch("app.services.price_drop_claim_service.pds.settle_if_expired"), \
             patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
            result = svc.validate_claim(db, claim)
        assert result["eligible"] is False
        assert any("evidence" in r.lower() for r in result["reasons"])

    def test_zero_benefit_ineligible(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer, benefit=0, drop=0)
        db.commit()

        with patch("app.services.price_drop_claim_service.pds.settle_if_expired"), \
             patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
            result = svc.validate_claim(db, claim)
        assert result["eligible"] is False

    def test_no_captured_payment_ineligible(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        # Create a booking with no captured payment
        bk = make_booking(db, customer, ref=prot.booking_ref, status="pending")
        pay = make_payment(db, bk, status=CustomerPaymentStatus.FAILED.value)
        claim = _make_claim(db, prot, customer)
        db.commit()

        with patch("app.services.price_drop_claim_service.pds.settle_if_expired"), \
             patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
            result = svc.validate_claim(db, claim)
        assert result["eligible"] is False
        assert any("captured payment" in r.lower() or "No captured" in r for r in result["reasons"])

    def test_incomparable_fare_ineligible(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer)
        claim.comparison_evidence = {
            "outcome": "not_comparable",
            "comparison": {"origin": "DEL", "destination": "BOM"},
        }
        db.commit()

        with patch("app.services.price_drop_claim_service.pds.settle_if_expired"), \
             patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
            result = svc.validate_claim(db, claim)
        assert result["eligible"] is False
        assert any("not comparable" in r.lower() or "comparable" in r for r in result["reasons"])

    def test_inconclusive_fare_ineligible(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer)
        claim.comparison_evidence = {
            "outcome": "inconclusive",
            "comparison": {"origin": "DEL", "destination": "BOM",
                           "departure_date": "2026-12-15"},
        }
        db.commit()

        with patch("app.services.price_drop_claim_service.pds.settle_if_expired"), \
             patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
            result = svc.validate_claim(db, claim)
        assert result["eligible"] is False
        assert any("inconclusive" in r.lower() or "comparable" in r for r in result["reasons"])

    def test_missing_outcome_key_ineligible(self, db):
        """Evidence without 'outcome' key (the old bug) must be rejected."""
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer)
        claim.comparison_evidence = {
            "equivalence": "passed",
            "comparison": {"origin": "DEL", "destination": "BOM",
                           "departure_date": "2026-12-15"},
        }
        db.commit()

        with patch("app.services.price_drop_claim_service.pds.settle_if_expired"), \
             patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
            result = svc.validate_claim(db, claim)
        assert result["eligible"] is False
        assert any("None" in r or "comparable" in r for r in result["reasons"])


# ---------------------------------------------------------------------------
# Benefit recalculation
# ---------------------------------------------------------------------------
class TestRecalculation:
    def test_recalculate_from_stored_data(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer, drop=20000, benefit=20000)
        db.commit()

        with patch("app.services.price_drop_claim_service.pds.settings", return_value=pds.DEFAULT_SETTINGS):
            with patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
                result = svc.recalculate_benefit(db, claim)
        assert result == 20000

    def test_recalculate_respects_max_cap(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer, max_benefit=10000)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer, drop=20000, benefit=20000)
        db.commit()

        cfg = dict(pds.DEFAULT_SETTINGS)
        cfg["max_benefit_minor"] = 10000
        with patch("app.services.price_drop_claim_service.pds.settings", return_value=cfg):
            with patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
                result = svc.recalculate_benefit(db, claim)
        assert result == 10000

    def test_recalculate_deducts_already_paid(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer, drop=20000, benefit=20000)
        # Add a succeeded refund attempt
        attempt = CustomerRefundAttempt(
            refund_attempt_id=_next_id(),
            source_type="price_drop_benefit",
            price_drop_claim_ref=claim.claim_ref,
            attempt_number=1,
            payment_table="customer_booking_payments",
            payment_row_id=pay.customer_hotel_booking_payment_id,
            provider="razorpay",
            amount_minor=10000,
            currency="INR",
            status="succeeded",
            idempotency_key=f"idem_{_next_id()}",
        )
        db.add(attempt)
        db.commit()

        with patch("app.services.price_drop_claim_service.pds.settings", return_value=pds.DEFAULT_SETTINGS):
            with patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
                result = svc.recalculate_benefit(db, claim)
        assert result == 10000  # 20000 - 10000 already paid


# ---------------------------------------------------------------------------
# Refund safety
# ---------------------------------------------------------------------------
class TestRefundSafety:
    def test_benefit_uses_existing_refund_service(self, db):
        """The payout delegates to customer_refund_service.initiate_benefit_refund."""
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer, status_val="approved")
        db.commit()

        mock_attempt = SimpleNamespace(
            refund_attempt_id=99, attempt_number=1, amount_minor=20000,
            status="processing", currency="INR",
        )
        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with patch("app.services.price_drop_claim_service.refund_svc.initiate_benefit_refund",
                       return_value=(mock_attempt, "processing")) as mock_ibr:
                attempt, outcome = svc.initiate_payout(db, claim.claim_ref, actor)
                mock_ibr.assert_called_once()
                assert outcome == "processing"

    def test_demo_claim_cannot_initiate_payout(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer, mode="demo")
        claim = _make_claim(db, prot, customer, status_val="demo_confirmed")
        db.commit()

        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with pytest.raises(svc.ClaimError, match="can only be|cannot|An already|Only a"):
                svc.initiate_payout(db, claim.claim_ref, actor)

    def test_duplicate_refund_prevented(self, db):
        """A claim with an already-paid benefit cannot initiate another payout."""
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer, status_val="benefit_paid")
        db.commit()

        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with pytest.raises(svc.ClaimError, match="can only be|cannot|An already|Only a"):
                svc.initiate_payout(db, claim.claim_ref, actor)

    def test_no_direct_provider_bypass(self):
        """The claim service does not import payment providers directly."""
        import app.services.price_drop_claim_service as mod
        import inspect
        source = inspect.getsource(mod)
        assert "import payments" not in source or "payment_providers" not in source
        assert "provider.refund(" not in source


# ---------------------------------------------------------------------------
# Provider outcomes (via existing refund service integration)
# ---------------------------------------------------------------------------
class TestProviderOutcomes:
    def _setup_approved_claim(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer, status_val="approved")
        db.commit()
        return customer, prot, bk, pay, claim

    def test_success_outcome(self, db):
        customer, prot, bk, pay, claim = self._setup_approved_claim(db)
        mock_attempt = SimpleNamespace(
            refund_attempt_id=99, attempt_number=1, amount_minor=20000,
            status="succeeded", currency="INR",
        )
        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with patch("app.services.price_drop_claim_service.refund_svc.initiate_benefit_refund",
                       return_value=(mock_attempt, "succeeded")):
                attempt, outcome = svc.initiate_payout(db, claim.claim_ref, actor)
        assert outcome == "succeeded"

    def test_failure_outcome(self, db):
        customer, prot, bk, pay, claim = self._setup_approved_claim(db)
        mock_attempt = SimpleNamespace(
            refund_attempt_id=99, attempt_number=1, amount_minor=20000,
            status="failed", currency="INR",
        )
        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with patch("app.services.price_drop_claim_service.refund_svc.initiate_benefit_refund",
                       return_value=(mock_attempt, "failed")):
                attempt, outcome = svc.initiate_payout(db, claim.claim_ref, actor)
        assert outcome == "failed"

    def test_timeout_outcome(self, db):
        customer, prot, bk, pay, claim = self._setup_approved_claim(db)
        mock_attempt = SimpleNamespace(
            refund_attempt_id=99, attempt_number=1, amount_minor=20000,
            status="processing", currency="INR",
        )
        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with patch("app.services.price_drop_claim_service.refund_svc.initiate_benefit_refund",
                       return_value=(mock_attempt, "uncertain")):
                attempt, outcome = svc.initiate_payout(db, claim.claim_ref, actor)
        assert outcome == "uncertain"

    def test_manual_required_outcome(self, db):
        customer, prot, bk, pay, claim = self._setup_approved_claim(db)
        mock_attempt = SimpleNamespace(
            refund_attempt_id=99, attempt_number=1, amount_minor=20000,
            status="manual_required", currency="INR",
        )
        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with patch("app.services.price_drop_claim_service.refund_svc.initiate_benefit_refund",
                       return_value=(mock_attempt, "manual_required")):
                attempt, outcome = svc.initiate_payout(db, claim.claim_ref, actor)
        assert outcome == "manual_required"

    def test_awaiting_approval_outcome(self, db):
        customer, prot, bk, pay, claim = self._setup_approved_claim(db)
        mock_attempt = SimpleNamespace(
            refund_attempt_id=99, attempt_number=1, amount_minor=20000,
            status="pending", currency="INR",
        )
        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=True):
            with patch("app.services.price_drop_claim_service.refund_svc.initiate_benefit_refund",
                       return_value=(mock_attempt, "awaiting_approval")):
                attempt, outcome = svc.initiate_payout(db, claim.claim_ref, actor)
        assert outcome == "awaiting_approval"


# ---------------------------------------------------------------------------
# Claim queries
# ---------------------------------------------------------------------------
class TestClaimQueries:
    def test_get_claim_detail(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer)
        db.commit()

        with patch("app.services.price_drop_claim_service.pds.settle_if_expired"), \
             patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
            detail = svc.get_claim_detail(db, claim.claim_ref)
        assert detail is not None
        assert detail["claim_ref"] == claim.claim_ref
        assert detail["protection"] is not None
        assert detail["validation"]["eligible"] is True

    def test_list_claims_filtered(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        c1 = _make_claim(db, prot, customer, status_val="confirmed")
        # Second claim on a different protection
        prot2 = _make_protection(db, customer, status_val="claimed")
        c2 = _make_claim(db, prot2, customer, status_val="rejected")
        db.commit()

        items, total = svc.list_claims(db, customer_id=customer.customer_id, status="confirmed")
        assert total == 1
        assert items[0]["claim_ref"] == c1.claim_ref

    def test_claim_history(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer)
        db.commit()

        history = svc.claim_history(db, claim.claim_ref)
        assert history == []  # No refund attempts yet

    def test_get_nonexistent_claim(self, db):
        result = svc.get_claim(db, "NONEXISTENT")
        assert result is None

    def test_get_nonexistent_detail(self, db):
        result = svc.get_claim_detail(db, "NONEXISTENT")
        assert result is None


# ---------------------------------------------------------------------------
# Already-paid claim
# ---------------------------------------------------------------------------
class TestAlreadyPaid:
    def test_already_paid_validation_flags(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        bk, pay = _make_booking_and_payment(db, customer, prot.booking_ref)
        claim = _make_claim(db, prot, customer, benefit=20000)
        attempt = CustomerRefundAttempt(
            refund_attempt_id=_next_id(),
            source_type="price_drop_benefit",
            price_drop_claim_ref=claim.claim_ref,
            attempt_number=1,
            payment_table="customer_booking_payments",
            payment_row_id=pay.customer_hotel_booking_payment_id,
            provider="razorpay",
            amount_minor=20000,
            currency="INR",
            status="succeeded",
            idempotency_key=f"idem_{_next_id()}",
        )
        db.add(attempt)
        db.commit()

        with patch("app.services.price_drop_claim_service.pds.settle_if_expired"), \
             patch("app.services.price_drop_claim_service.pds._resolve_payment_remaining_minor", return_value=1000000):
            result = svc.validate_claim(db, claim)
        assert result["eligible"] is False
        assert any("already been fully paid" in r for r in result["reasons"])


# ---------------------------------------------------------------------------
# Permission checks
# ---------------------------------------------------------------------------
class TestPermissions:
    def test_reject_requires_permission(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer)
        db.commit()

        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=False):
            with pytest.raises(svc.ClaimError, match="Missing required permission"):
                svc.reject_claim(db, claim.claim_ref, actor, reason="test")

    def test_payout_requires_refund_execute(self, db):
        customer = _make_customer(db)
        prot = _make_protection(db, customer)
        claim = _make_claim(db, prot, customer, status_val="approved")
        db.commit()

        actor = _actor(1)
        with patch("app.services.price_drop_claim_service._has", return_value=False):
            with pytest.raises(svc.ClaimError, match="Missing required permission"):
                svc.initiate_payout(db, claim.claim_ref, actor)
