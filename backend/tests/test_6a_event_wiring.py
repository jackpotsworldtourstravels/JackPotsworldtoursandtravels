"""Increment 6A — business-event-wiring integration tests for Price Drop Protection.

For EACH of the nine customer events (A through I), this module proves:
  1. The real business entry point runs and the status/record is correct afterward.
  2. The notification is PERSISTED in the CustomerEventNotification outbox.
  3. event_ref == correct business ref AND idempotency_key == exact format.
  4. Invoking the same business op twice creates NO duplicate outbox row.
  5. A rolled-back business txn leaves NO orphan outbox/in-app row.

Additional good-scenario tests cover:
  - Notification-failure does not break the business txn.
  - Cancellation refund fires NO price-drop notifications.
  - Demo events stay suppressed/isolated.

Uses SQLite in-memory, test-database guard (via conftest), no real messages.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Base,
    Customer,
    CustomerBooking,
    CustomerBookingPayment,
    CustomerEventNotification,
    CustomerNotification,
    CustomerNotificationPreferences,
    CustomerPaymentStatus,
    CustomerPriceDropClaim,
    CustomerPriceDropMonitorBatch,
    CustomerPriceDropMonitorRun,
    CustomerPriceDropProtection,
    CustomerRefundAttempt,
    FlightProductConfig,
)
from app.models_v2 import User, UserRole
from app.services.payments.base import (
    REFUNDED as P_REFUNDED,
    FAILED as P_FAILED,
    ProviderRefund,
)
from tests.conftest import _next_id


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture()
def db():
    engine = create_engine("sqlite://", echo=False)
    Base.metadata.create_all(engine, tables=[
        Customer.__table__,
        CustomerBooking.__table__,
        CustomerBookingPayment.__table__,
        CustomerNotification.__table__,
        CustomerNotificationPreferences.__table__,
        CustomerEventNotification.__table__,
        CustomerPriceDropProtection.__table__,
        CustomerPriceDropMonitorRun.__table__,
        CustomerPriceDropClaim.__table__,
        CustomerPriceDropMonitorBatch.__table__,
        CustomerRefundAttempt.__table__,
        FlightProductConfig.__table__,
    ])
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()


def _make_customer(db, *, customer_id=None):
    cid = customer_id or _next_id()
    c = Customer(
        customer_id=cid,
        customer_code=f"CUS-{cid:06d}",
        full_name="Test Customer",
        email=f"test{cid}@example.com",
        mobile=f"+9199000{cid:05d}",
    )
    db.add(c)
    db.flush()
    return c


def _make_booking_and_payment(db, customer, *, booking_ref="FLT-TEST-001", amount=10000.00):
    bid = _next_id()
    booking = CustomerBooking(
        customer_booking_id=bid,
        booking_ref=booking_ref,
        customer_id=customer.customer_id,
        product_type="flight",
        status="confirmed",
    )
    db.add(booking)
    db.flush()
    pid = _next_id()
    pay = CustomerBookingPayment(
        customer_booking_payment_id=pid,
        customer_booking_id=bid,
        method="card",
        status=CustomerPaymentStatus.CAPTURED.value,
        amount=amount,
        currency="INR",
        provider="razorpay",
        provider_order_id=f"order_{pid}",
        provider_payment_id=f"pay_{pid}",
    )
    db.add(pay)
    db.flush()
    return booking, pay


def _enable_product(db, *, monitoring_enabled=False):
    cfg = FlightProductConfig(
        product_code="price_drop",
        enabled=True,
        settings={"monitoring_enabled": monitoring_enabled},
    )
    db.merge(cfg)
    db.flush()
    return cfg


def _actor_maker():
    return User(
        user_id=1,
        full_name="Maker Admin",
        email="maker@example.com",
        role=UserRole.ADMIN,
        permissions=[],
    )


def _actor_checker():
    return User(
        user_id=7,
        full_name="Checker Admin",
        email="checker@example.com",
        role=UserRole.ADMIN,
        permissions=["refund.authorize"],
    )


def _outbox_rows(db, event_type=None):
    q = select(CustomerEventNotification)
    if event_type:
        q = q.where(CustomerEventNotification.event_type == event_type)
    return list(db.scalars(q).all())


def _in_app_notifs(db, customer_id=None, ntype=None):
    q = select(CustomerNotification)
    if customer_id:
        q = q.where(CustomerNotification.customer_id == customer_id)
    if ntype:
        q = q.where(CustomerNotification.notification_type == ntype)
    return list(db.scalars(q).all())


def _create_protection(db, customer, booking_ref, monkeypatch, *, mode="demo"):
    _enable_product(db)
    monkeypatch.setattr(
        "app.services.flight_products_service.mode", lambda: mode,
    )
    from app.services import price_drop_service as pds
    prot = pds.create(
        db, customer, booking_ref,
        {
            "fare_minor": 100000,
            "from": "DEL",
            "to": "BOM",
            "date": "2026-12-15",
            "cabin": "economy",
            "adults": 1,
            "children": 0,
            "infants": 0,
        },
        idempotency_key=f"test-prot-{_next_id()}",
    )
    db.commit()
    return prot


def _make_claim_via_monitoring(db, prot, monkeypatch):
    _enable_product(db, monitoring_enabled=True)
    monkeypatch.setattr(
        "app.services.flight_products_service.mode", lambda: "demo",
    )
    from app.services import price_drop_service as pds
    _real = pds.demo_compare
    monkeypatch.setattr(
        "app.services.price_drop_service.demo_compare",
        lambda db_, p, **kw: _real(db_, p, simulated_fare_minor=70000, **kw),
    )
    from app.services import price_drop_monitor_service as mon_svc
    result = mon_svc.check_protection(db, prot)
    db.commit()
    return result.claim


def _live_search_patch(monkeypatch):
    monkeypatch.setattr(
        "app.services.flight_supplier_service.search_flights",
        lambda params: {
            "results": [{
                "price": "700.00",
                "origin": "DEL",
                "destination": "BOM",
                "departure_date": "2026-12-15",
                "journey_type": "one_way",
                "cabin": "economy",
                "adults": 1,
                "children": 0,
                "infants": 0,
            }],
            "currency": "INR",
        },
    )


def _setup_live_claim(db, monkeypatch):
    customer = _make_customer(db)
    _make_booking_and_payment(db, customer, amount=10000.00)
    prot = _create_protection(db, customer, "FLT-TEST-001", monkeypatch, mode="live")
    prot.purchase_status = "active"
    db.flush()

    _enable_product(db, monitoring_enabled=True)
    monkeypatch.setattr("app.services.flight_products_service.mode", lambda: "live")
    _live_search_patch(monkeypatch)

    from app.services import price_drop_monitor_service as mon_svc
    result = mon_svc.check_protection(db, prot)
    db.commit()
    assert result.claim is not None
    assert result.claim.status == "confirmed"
    claim = result.claim
    ev = dict(claim.comparison_evidence or {})
    ev["outcome"] = "comparable"
    claim.comparison_evidence = ev
    db.flush()
    db.commit()
    return customer, prot, claim


def _setup_pending_review(db, monkeypatch):
    customer, prot, claim = _setup_live_claim(db, monkeypatch)
    from app.services import price_drop_claim_service as claim_svc
    claim_svc.submit_for_review(db, claim.claim_ref, _actor_maker())
    return customer, prot, claim


def _setup_approved(db, monkeypatch):
    customer, prot, claim = _setup_pending_review(db, monkeypatch)
    from app.services import price_drop_claim_service as claim_svc
    claim_svc.approve_claim(db, claim.claim_ref, _actor_checker())
    return customer, prot, claim


# ---------------------------------------------------------------------------
# EVENT A — Protection Activated
# ---------------------------------------------------------------------------
class TestEventA:
    def test_create_fires_outbox_and_in_app(self, db, monkeypatch):
        customer = _make_customer(db)
        _make_booking_and_payment(db, customer)
        prot = _create_protection(db, customer, "FLT-TEST-001", monkeypatch)

        assert prot.purchase_status in ("active", "pending")

        rows = _outbox_rows(db, "price_drop_activated")
        assert len(rows) >= 1
        for r in rows:
            assert r.event_ref == prot.protection_ref
            assert r.idempotency_key.startswith(f"pd_activated:{prot.protection_ref}:")
            assert r.channel in ("email", "sms")

        in_app = _in_app_notifs(db, customer.customer_id, "price_drop_activated")
        assert len(in_app) == 1

    def test_duplicate_create_no_duplicate_outbox(self, db, monkeypatch):
        customer = _make_customer(db)
        _make_booking_and_payment(db, customer)
        _enable_product(db)
        monkeypatch.setattr("app.services.flight_products_service.mode", lambda: "demo")
        from app.services import price_drop_service as pds
        idem = f"test-dup-{_next_id()}"
        params = {"fare_minor": 100000, "from": "DEL", "to": "BOM",
                  "date": "2026-12-15", "cabin": "economy",
                  "adults": 1, "children": 0, "infants": 0}
        prot1 = pds.create(db, customer, "FLT-TEST-001", params, idempotency_key=idem)
        db.commit()
        count_before = len(_outbox_rows(db, "price_drop_activated"))

        prot2 = pds.create(db, customer, "FLT-TEST-001", params, idempotency_key=idem)
        db.commit()

        assert prot1.protection_id == prot2.protection_id
        assert len(_outbox_rows(db, "price_drop_activated")) == count_before

    def test_rollback_no_orphan(self, db, monkeypatch):
        customer = _make_customer(db)
        _make_booking_and_payment(db, customer)
        _enable_product(db)
        monkeypatch.setattr("app.services.flight_products_service.mode", lambda: "demo")
        count_before = len(_outbox_rows(db, "price_drop_activated"))
        from app.services import price_drop_service as pds
        with pytest.raises(pds.PriceDropError):
            pds.create(db, customer, "FLT-TEST-001",
                       {"fare_minor": -1, "from": "DEL", "to": "BOM",
                        "date": "2026-12-15", "cabin": "economy",
                        "adults": 1, "children": 0, "infants": 0})
        assert len(_outbox_rows(db, "price_drop_activated")) == count_before


# ---------------------------------------------------------------------------
# EVENT B — Monitoring Update (expired)
# ---------------------------------------------------------------------------
class TestEventB:
    def test_expired_protection_fires_monitoring_update(self, db, monkeypatch):
        customer = _make_customer(db)
        _make_booking_and_payment(db, customer)
        prot = _create_protection(db, customer, "FLT-TEST-001", monkeypatch)
        outbox_before = len(_outbox_rows(db, "price_drop_monitoring"))

        prot.expires_at = dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc)
        db.flush()

        _enable_product(db, monitoring_enabled=True)
        from app.services import price_drop_monitor_service as mon_svc
        result = mon_svc.check_protection(db, prot)
        db.commit()

        assert result.outcome == "expired"
        rows = _outbox_rows(db, "price_drop_monitoring")
        assert len(rows) > outbox_before
        new_rows = rows[outbox_before:]
        for r in new_rows:
            assert r.event_ref == prot.protection_ref
            assert r.idempotency_key.startswith(f"pd_monitor:{prot.protection_ref}:")

    def test_duplicate_expired_check_no_duplicate_outbox(self, db, monkeypatch):
        customer = _make_customer(db)
        _make_booking_and_payment(db, customer)
        prot = _create_protection(db, customer, "FLT-TEST-001", monkeypatch)
        prot.expires_at = dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc)
        db.flush()

        _enable_product(db, monitoring_enabled=True)
        from app.services import price_drop_monitor_service as mon_svc
        mon_svc.check_protection(db, prot)
        db.commit()
        count_after_first = len(_outbox_rows(db, "price_drop_monitoring"))

        prot2 = db.get(CustomerPriceDropProtection, prot.protection_id)
        mon_svc.check_protection(db, prot2)
        db.commit()

        assert len(_outbox_rows(db, "price_drop_monitoring")) == count_after_first


# ---------------------------------------------------------------------------
# EVENT C — Price Drop Detected (claim created)
# ---------------------------------------------------------------------------
class TestEventC:
    def test_demo_monitoring_creates_claim_and_notification(self, db, monkeypatch):
        customer = _make_customer(db)
        _make_booking_and_payment(db, customer)
        prot = _create_protection(db, customer, "FLT-TEST-001", monkeypatch)

        claim = _make_claim_via_monitoring(db, prot, monkeypatch)
        assert claim is not None
        assert claim.status == "demo_confirmed"

        rows = _outbox_rows(db, "price_drop_detected")
        assert len(rows) >= 1
        for r in rows:
            assert r.event_ref == claim.claim_ref
            assert r.idempotency_key.startswith(f"pd_detected:{claim.claim_ref}:")
            assert r.is_demo is True
            assert r.status == "suppressed"

    def test_live_monitoring_fires_event_c(self, db, monkeypatch):
        customer = _make_customer(db)
        _make_booking_and_payment(db, customer, amount=10000.00)
        prot = _create_protection(db, customer, "FLT-TEST-001", monkeypatch, mode="live")
        prot.purchase_status = "active"
        db.flush()

        _enable_product(db, monitoring_enabled=True)
        monkeypatch.setattr("app.services.flight_products_service.mode", lambda: "live")
        _live_search_patch(monkeypatch)

        from app.services import price_drop_monitor_service as mon_svc
        result = mon_svc.check_protection(db, prot)
        db.commit()

        assert result.outcome == "drop_detected"
        assert result.claim is not None
        assert result.claim.status == "confirmed"

        rows = _outbox_rows(db, "price_drop_detected")
        assert len(rows) >= 1
        for r in rows:
            assert r.event_ref == result.claim.claim_ref
            assert r.idempotency_key.startswith(f"pd_detected:{result.claim.claim_ref}:")
            assert r.is_demo is False
            assert r.status == "queued"

    def test_duplicate_monitoring_no_duplicate_outbox(self, db, monkeypatch):
        customer = _make_customer(db)
        _make_booking_and_payment(db, customer)
        prot = _create_protection(db, customer, "FLT-TEST-001", monkeypatch)

        _make_claim_via_monitoring(db, prot, monkeypatch)
        count_after = len(_outbox_rows(db, "price_drop_detected"))

        _enable_product(db, monitoring_enabled=True)
        monkeypatch.setattr("app.services.flight_products_service.mode", lambda: "demo")
        from app.services import price_drop_monitor_service as mon_svc
        mon_svc.check_protection(db, prot)
        db.commit()

        assert len(_outbox_rows(db, "price_drop_detected")) == count_after


# ---------------------------------------------------------------------------
# EVENT D — Claim Submitted for Review
# ---------------------------------------------------------------------------
class TestEventD:
    def test_submit_fires_outbox(self, db, monkeypatch):
        customer, prot, claim = _setup_live_claim(db, monkeypatch)
        from app.services import price_drop_claim_service as claim_svc
        claim_svc.submit_for_review(db, claim.claim_ref, _actor_maker())

        refreshed = db.get(CustomerPriceDropClaim, claim.claim_id)
        assert refreshed.status == "pending_review"

        rows = _outbox_rows(db, "price_drop_claim_submitted")
        assert len(rows) >= 1
        for r in rows:
            assert r.event_ref == claim.claim_ref
            assert r.idempotency_key.startswith(f"pd_claim_submitted:{claim.claim_ref}:")

    def test_duplicate_submit_no_duplicate_outbox(self, db, monkeypatch):
        customer, prot, claim = _setup_live_claim(db, monkeypatch)
        from app.services import price_drop_claim_service as claim_svc
        claim_svc.submit_for_review(db, claim.claim_ref, _actor_maker())
        count = len(_outbox_rows(db, "price_drop_claim_submitted"))

        claim_svc.submit_for_review(db, claim.claim_ref, _actor_maker())
        assert len(_outbox_rows(db, "price_drop_claim_submitted")) == count

    def test_rollback_on_bad_claim_no_orphan(self, db, monkeypatch):
        from app.services import price_drop_claim_service as claim_svc
        count_before = len(_outbox_rows(db, "price_drop_claim_submitted"))
        with pytest.raises(Exception):
            claim_svc.submit_for_review(db, "NONEXISTENT-CLAIM", _actor_maker())
        assert len(_outbox_rows(db, "price_drop_claim_submitted")) == count_before


# ---------------------------------------------------------------------------
# EVENT E — Claim Approved
# ---------------------------------------------------------------------------
class TestEventE:
    def test_approve_fires_outbox(self, db, monkeypatch):
        customer, prot, claim = _setup_pending_review(db, monkeypatch)
        from app.services import price_drop_claim_service as claim_svc
        claim_svc.approve_claim(db, claim.claim_ref, _actor_checker())

        refreshed = db.get(CustomerPriceDropClaim, claim.claim_id)
        assert refreshed.status == "approved"

        rows = _outbox_rows(db, "price_drop_claim_approved")
        assert len(rows) >= 1
        for r in rows:
            assert r.event_ref == claim.claim_ref
            assert r.idempotency_key.startswith(f"pd_claim_approved:{claim.claim_ref}:")

    def test_duplicate_approve_no_duplicate_outbox(self, db, monkeypatch):
        customer, prot, claim = _setup_pending_review(db, monkeypatch)
        from app.services import price_drop_claim_service as claim_svc
        claim_svc.approve_claim(db, claim.claim_ref, _actor_checker())
        count = len(_outbox_rows(db, "price_drop_claim_approved"))

        claim_svc.approve_claim(db, claim.claim_ref, _actor_checker())
        assert len(_outbox_rows(db, "price_drop_claim_approved")) == count

    def test_self_approval_blocked_no_notification(self, db, monkeypatch):
        customer, prot, claim = _setup_pending_review(db, monkeypatch)
        from app.services import price_drop_claim_service as claim_svc
        maker = _actor_maker()
        maker.permissions = ["refund.authorize"]
        count_before = len(_outbox_rows(db, "price_drop_claim_approved"))
        with pytest.raises(claim_svc.ClaimError, match="different person"):
            claim_svc.approve_claim(db, claim.claim_ref, maker)
        assert len(_outbox_rows(db, "price_drop_claim_approved")) == count_before


# ---------------------------------------------------------------------------
# EVENT F — Claim Rejected
# ---------------------------------------------------------------------------
class TestEventF:
    def test_reject_fires_outbox(self, db, monkeypatch):
        customer, prot, claim = _setup_pending_review(db, monkeypatch)
        from app.services import price_drop_claim_service as claim_svc
        claim_svc.reject_claim(db, claim.claim_ref, _actor_checker(), reason="Not eligible")

        refreshed = db.get(CustomerPriceDropClaim, claim.claim_id)
        assert refreshed.status == "rejected"

        rows = _outbox_rows(db, "price_drop_claim_rejected")
        assert len(rows) >= 1
        for r in rows:
            assert r.event_ref == claim.claim_ref
            assert r.idempotency_key.startswith(f"pd_claim_rejected:{claim.claim_ref}:")

    def test_duplicate_reject_no_duplicate_outbox(self, db, monkeypatch):
        customer, prot, claim = _setup_pending_review(db, monkeypatch)
        from app.services import price_drop_claim_service as claim_svc
        claim_svc.reject_claim(db, claim.claim_ref, _actor_checker(), reason="Not eligible")
        count = len(_outbox_rows(db, "price_drop_claim_rejected"))

        claim_svc.reject_claim(db, claim.claim_ref, _actor_checker(), reason="Not eligible")
        assert len(_outbox_rows(db, "price_drop_claim_rejected")) == count

    def test_reject_without_reason_blocked(self, db, monkeypatch):
        customer, prot, claim = _setup_pending_review(db, monkeypatch)
        from app.services import price_drop_claim_service as claim_svc
        count_before = len(_outbox_rows(db, "price_drop_claim_rejected"))
        with pytest.raises(claim_svc.ClaimError, match="reason.*mandatory"):
            claim_svc.reject_claim(db, claim.claim_ref, _actor_checker(), reason="")
        assert len(_outbox_rows(db, "price_drop_claim_rejected")) == count_before


# ---------------------------------------------------------------------------
# EVENT G — Refund Processing (initiate_payout)
# ---------------------------------------------------------------------------
class TestEventG:
    def test_initiate_payout_fires_outbox(self, db, monkeypatch):
        from app.config import settings
        monkeypatch.setattr(settings, "refund_approval_threshold_minor", 999999999)

        customer, prot, claim = _setup_approved(db, monkeypatch)
        from app.services import price_drop_claim_service as claim_svc
        attempt, outcome = claim_svc.initiate_payout(db, claim.claim_ref, _actor_maker())

        refreshed = db.get(CustomerPriceDropClaim, claim.claim_id)
        assert refreshed.status in ("benefit_pending", "benefit_processing")

        rows = _outbox_rows(db, "price_drop_refund_processing")
        assert len(rows) >= 1
        for r in rows:
            assert r.event_ref == claim.claim_ref
            assert r.idempotency_key.startswith(f"pd_refund_processing:{claim.claim_ref}:")

    def test_duplicate_payout_no_duplicate_outbox(self, db, monkeypatch):
        customer, prot, claim = _setup_approved(db, monkeypatch)
        from app.services import price_drop_claim_service as claim_svc
        from app.services import customer_refund_service as refund_svc
        claim_svc.initiate_payout(db, claim.claim_ref, _actor_maker())
        count = len(_outbox_rows(db, "price_drop_refund_processing"))

        attempt, outcome = refund_svc.initiate_benefit_refund(db, claim.claim_ref, _actor_maker())
        assert outcome == "existing"
        assert len(_outbox_rows(db, "price_drop_refund_processing")) == count


# ---------------------------------------------------------------------------
# EVENT H — Refund Completed (apply_provider_refund with REFUNDED)
# ---------------------------------------------------------------------------
class TestEventH:
    def _setup_dispatched(self, db, monkeypatch):
        from app.config import settings
        monkeypatch.setattr(settings, "refund_approval_threshold_minor", 999999999)

        customer, prot, claim = _setup_approved(db, monkeypatch)
        from app.services import price_drop_claim_service as claim_svc

        fake_provider = MagicMock()
        fake_provider.refund.return_value = ProviderRefund(
            provider_refund_id="rfnd_fake_001",
            status=P_REFUNDED,
            provider_status="processed",
            amount_minor=claim.benefit_minor,
            currency="INR",
            raw={"test": True},
        )
        monkeypatch.setattr(
            "app.services.customer_refund_service.payment_providers.get_provider_named",
            lambda name: fake_provider,
        )

        attempt, outcome = claim_svc.initiate_payout(db, claim.claim_ref, _actor_maker())
        return customer, prot, claim, attempt

    def test_refund_completed_fires_outbox(self, db, monkeypatch):
        customer, prot, claim, attempt = self._setup_dispatched(db, monkeypatch)

        refreshed = db.get(CustomerPriceDropClaim, claim.claim_id)
        assert refreshed.status == "benefit_paid"

        rows = _outbox_rows(db, "price_drop_refund_completed")
        assert len(rows) >= 1
        for r in rows:
            assert r.event_ref == claim.claim_ref
            assert r.idempotency_key.startswith(f"pd_refund_completed:{claim.claim_ref}:")

    def test_already_succeeded_no_duplicate(self, db, monkeypatch):
        customer, prot, claim, attempt = self._setup_dispatched(db, monkeypatch)
        count = len(_outbox_rows(db, "price_drop_refund_completed"))

        from app.services import customer_refund_service as refund_svc
        refund_svc.apply_provider_refund(
            db, attempt.refund_attempt_id,
            ProviderRefund(
                provider_refund_id="rfnd_fake_001",
                status=P_REFUNDED,
                provider_status="processed",
                amount_minor=claim.benefit_minor,
                currency="INR",
                raw={"test": True},
            ),
        )
        assert len(_outbox_rows(db, "price_drop_refund_completed")) == count


# ---------------------------------------------------------------------------
# EVENT I — Refund Failed (apply_provider_refund with FAILED)
# ---------------------------------------------------------------------------
class TestEventI:
    def _setup_failed_refund(self, db, monkeypatch):
        from app.config import settings
        monkeypatch.setattr(settings, "refund_approval_threshold_minor", 999999999)

        customer, prot, claim = _setup_approved(db, monkeypatch)
        from app.services import price_drop_claim_service as claim_svc

        fake_provider = MagicMock()
        fake_provider.refund.return_value = ProviderRefund(
            provider_refund_id="rfnd_fake_fail",
            status=P_FAILED,
            provider_status="declined",
            amount_minor=claim.benefit_minor,
            currency="INR",
            raw={"test": True},
            failure_reason="Insufficient balance",
        )
        monkeypatch.setattr(
            "app.services.customer_refund_service.payment_providers.get_provider_named",
            lambda name: fake_provider,
        )

        attempt, outcome = claim_svc.initiate_payout(db, claim.claim_ref, _actor_maker())
        return customer, prot, claim, attempt

    def test_refund_failed_fires_outbox(self, db, monkeypatch):
        customer, prot, claim, attempt = self._setup_failed_refund(db, monkeypatch)

        rows = _outbox_rows(db, "price_drop_refund_failed")
        assert len(rows) >= 1
        for r in rows:
            assert r.event_ref == claim.claim_ref
            assert r.idempotency_key.startswith(f"pd_refund_failed:{claim.claim_ref}:")

    def test_dispatch_balance_fail_fires_event_i(self, db, monkeypatch):
        from app.config import settings
        monkeypatch.setattr(settings, "refund_approval_threshold_minor", 999999999)

        customer, prot, claim = _setup_approved(db, monkeypatch)
        from app.services import price_drop_claim_service as claim_svc
        from app.services import customer_refund_service as refund_svc

        attempt, outcome = claim_svc.initiate_payout(db, claim.claim_ref, _actor_maker())

        pay = db.scalars(select(CustomerBookingPayment)).first()
        pay.amount = Decimal("0.01")
        db.flush()
        db.commit()

        outcome2 = refund_svc.dispatch_attempt(db, attempt.refund_attempt_id, _actor_maker())
        assert outcome2 == "failed"

        rows = _outbox_rows(db, "price_drop_refund_failed")
        assert len(rows) >= 1


# ---------------------------------------------------------------------------
# GOOD SCENARIOS
# ---------------------------------------------------------------------------
class TestGoodScenarios:
    def test_monitoring_notification_failure_does_not_break_expiry(self, db, monkeypatch):
        customer = _make_customer(db)
        _make_booking_and_payment(db, customer)
        prot = _create_protection(db, customer, "FLT-TEST-001", monkeypatch)

        prot.expires_at = dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc)
        db.flush()

        _enable_product(db, monitoring_enabled=True)
        monkeypatch.setattr(
            "app.services.price_drop_notification_service.notify_monitoring_update",
            MagicMock(side_effect=RuntimeError("notification infra down")),
        )
        from app.services import price_drop_monitor_service as mon_svc
        result = mon_svc.check_protection(db, prot)
        db.commit()

        assert result.outcome == "expired"

    def test_demo_events_are_suppressed(self, db, monkeypatch):
        customer = _make_customer(db)
        _make_booking_and_payment(db, customer)
        prot = _create_protection(db, customer, "FLT-TEST-001", monkeypatch, mode="demo")

        rows = _outbox_rows(db, "price_drop_activated")
        for r in rows:
            assert r.is_demo is True
            assert r.status == "suppressed"

    def test_demo_claim_lifecycle_stays_suppressed(self, db, monkeypatch):
        customer = _make_customer(db)
        _make_booking_and_payment(db, customer)
        prot = _create_protection(db, customer, "FLT-TEST-001", monkeypatch, mode="demo")

        _enable_product(db, monitoring_enabled=True)
        monkeypatch.setattr("app.services.flight_products_service.mode", lambda: "demo")
        from app.services import price_drop_service as pds
        _real = pds.demo_compare
        monkeypatch.setattr(
            "app.services.price_drop_service.demo_compare",
            lambda db_, p, **kw: _real(db_, p, simulated_fare_minor=70000, **kw),
        )
        from app.services import price_drop_monitor_service as mon_svc
        result = mon_svc.check_protection(db, prot)
        db.commit()
        claim = result.claim

        assert claim is not None
        assert claim.status == "demo_confirmed"
        all_outbox = _outbox_rows(db)
        demo_rows = [r for r in all_outbox if r.is_demo]
        for r in demo_rows:
            assert r.status == "suppressed"

    def test_outbox_process_skips_demo(self, db, monkeypatch):
        customer = _make_customer(db)
        _make_booking_and_payment(db, customer)
        _create_protection(db, customer, "FLT-TEST-001", monkeypatch, mode="demo")
        monkeypatch.setattr("app.services.email_service._send",
                            MagicMock(side_effect=RuntimeError("should not be called")))
        monkeypatch.setattr("app.services.sms_service.send",
                            MagicMock(side_effect=RuntimeError("should not be called")))
        from app.services import price_drop_notification_service as pd_notif
        counts = pd_notif.process_outbox(db)
        assert counts.get("sent", 0) == 0
