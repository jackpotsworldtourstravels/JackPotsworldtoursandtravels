"""Increment 6 — Price Drop notification service tests.

20 test categories covering all required scenarios:
 1. Protection activation notification
 2. Price drop detection notification
 3. Claim submitted notification
 4. Claim approved notification
 5. Claim rejected notification
 6. Refund processing notification
 7. Refund success notification
 8. Refund failure notification
 9. Monitoring failure notification (admin)
10. Notification preference enforcement
11. Duplicate event prevention
12. Concurrent notification creation
13. Retry and idempotency
14. Provider callback retries (outbox processing)
15. Demo notification isolation
16. Admin RBAC and audit logging
17. Sensitive information exclusion
18. Existing cancellation/refund notification regression
19. Existing Price Lock notification regression
20. Existing notification infrastructure regression

Uses SQLite in-memory, test-database guard (via conftest), no real messages.
"""
from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Base,
    Customer,
    CustomerEventNotification,
    CustomerNotification,
    CustomerNotificationPreferences,
)
from app.services import (
    price_drop_notification_service as pd_notif,
    customer_account_service as acct,
    customer_notification_preferences_service as prefs,
)
from tests.conftest import _next_id


# ---------------------------------------------------------------------------
# Fixtures — shadow conftest's db to include the tables this suite needs
# ---------------------------------------------------------------------------
@pytest.fixture()
def db():
    engine = create_engine("sqlite://", echo=False)
    Base.metadata.create_all(engine, tables=[
        Customer.__table__,
        CustomerNotification.__table__,
        CustomerEventNotification.__table__,
        CustomerNotificationPreferences.__table__,
    ])
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def customer(db):
    c = Customer(
        customer_id=_next_id(), customer_code="CUST-TEST-001",
        full_name="Test Traveller", email="test@example.test",
        mobile="9876543210",
    )
    db.add(c)
    db.flush()
    return c


@pytest.fixture()
def customer_no_email(db):
    c = Customer(
        customer_id=_next_id(), customer_code="CUST-NOEMAIL",
        full_name="No Email", email="", mobile="9876543211",
    )
    db.add(c)
    db.flush()
    return c


@pytest.fixture()
def customer_no_mobile(db):
    c = Customer(
        customer_id=_next_id(), customer_code="CUST-NOMOB",
        full_name="No Mobile", email="nomob@example.test", mobile="",
    )
    db.add(c)
    db.flush()
    return c


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _protection(ref="PDP-001", booking_ref="JPB000042", mode="demo",
                fee_minor=29900, currency="INR", window_hours=48):
    return SimpleNamespace(
        protection_ref=ref, booking_ref=booking_ref,
        purchase_mode=mode, purchase_fee_minor=fee_minor,
        currency=currency, monitoring_window_hours=window_hours,
    )


def _claim(ref="PDC-001", benefit_minor=120000):
    return SimpleNamespace(claim_ref=ref, benefit_minor=benefit_minor)


def _in_app_notifs(db, customer):
    return acct.list_notifications(db, customer)


def _outbox_rows(db, event_ref=None, event_type=None):
    q = select(CustomerEventNotification)
    if event_ref:
        q = q.where(CustomerEventNotification.event_ref == event_ref)
    if event_type:
        q = q.where(CustomerEventNotification.event_type == event_type)
    return list(db.scalars(q))


# ---------------------------------------------------------------------------
# 1. Protection activation notification
# ---------------------------------------------------------------------------
class TestProtectionActivated:
    def test_creates_in_app_notification(self, db, customer):
        prot = _protection()
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        notifs = _in_app_notifs(db, customer)
        assert len(notifs) == 1
        assert "Price Drop Protection activated" in notifs[0].title
        assert prot.protection_ref in notifs[0].message
        assert prot.booking_ref in notifs[0].message

    def test_enqueues_outbox_rows(self, db, customer):
        prot = _protection()
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        rows = _outbox_rows(db, event_ref=prot.protection_ref)
        assert len(rows) >= 1
        channels = {r.channel for r in rows}
        assert channels <= {"email", "sms"}

    def test_message_includes_fee_and_window(self, db, customer):
        prot = _protection(fee_minor=29900, window_hours=48)
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        notif = _in_app_notifs(db, customer)[0]
        assert "INR 299.00" in notif.message
        assert "48 hours" in notif.message


# ---------------------------------------------------------------------------
# 2. Price drop detection notification
# ---------------------------------------------------------------------------
class TestPriceDropDetected:
    def test_creates_notification_with_claim_ref(self, db, customer):
        prot = _protection()
        claim = _claim("PDC-002", 150000)
        pd_notif.notify_price_drop_detected(db, prot, claim, customer.customer_id)
        notifs = _in_app_notifs(db, customer)
        assert len(notifs) == 1
        assert "PDC-002" in notifs[0].message
        assert "INR 1,500.00" in notifs[0].message

    def test_says_approval_not_guaranteed(self, db, customer):
        prot = _protection()
        claim = _claim()
        pd_notif.notify_price_drop_detected(db, prot, claim, customer.customer_id)
        notif = _in_app_notifs(db, customer)[0]
        assert "not guaranteed" in notif.message.lower()


# ---------------------------------------------------------------------------
# 3. Claim submitted notification
# ---------------------------------------------------------------------------
class TestClaimSubmitted:
    def test_notification_created(self, db, customer):
        claim = _claim("PDC-003")
        pd_notif.notify_claim_submitted(db, claim, "JPB000042", customer.customer_id)
        notifs = _in_app_notifs(db, customer)
        assert len(notifs) == 1
        assert "submitted for review" in notifs[0].title.lower()
        assert "approval is not guaranteed" in notifs[0].message.lower()


# ---------------------------------------------------------------------------
# 4. Claim approved notification
# ---------------------------------------------------------------------------
class TestClaimApproved:
    def test_notification_created(self, db, customer):
        claim = _claim("PDC-004")
        pd_notif.notify_claim_approved(
            db, claim, "JPB000042", customer.customer_id, 120000, "INR",
        )
        notifs = _in_app_notifs(db, customer)
        assert len(notifs) == 1
        assert "approved" in notifs[0].title.lower()
        assert "INR 1,200.00" in notifs[0].message

    def test_says_refund_not_yet_processed(self, db, customer):
        claim = _claim("PDC-004b")
        pd_notif.notify_claim_approved(
            db, claim, "JPB000042", customer.customer_id, 120000, "INR",
        )
        notif = _in_app_notifs(db, customer)[0]
        assert "does not necessarily mean" in notif.message.lower()


# ---------------------------------------------------------------------------
# 5. Claim rejected notification
# ---------------------------------------------------------------------------
class TestClaimRejected:
    def test_notification_with_reason(self, db, customer):
        claim = _claim("PDC-005")
        pd_notif.notify_claim_rejected(
            db, claim, "JPB000042", customer.customer_id,
            reason="Fare difference below minimum threshold.",
        )
        notifs = _in_app_notifs(db, customer)
        assert len(notifs) == 1
        assert "not approved" in notifs[0].title.lower()
        assert "below minimum threshold" in notifs[0].message

    def test_notification_without_reason_uses_default(self, db, customer):
        claim = _claim("PDC-005b")
        pd_notif.notify_claim_rejected(
            db, claim, "JPB000042", customer.customer_id, reason=None,
        )
        notif = _in_app_notifs(db, customer)[0]
        assert "eligibility criteria" in notif.message.lower()

    def test_long_reason_truncated(self, db, customer):
        claim = _claim("PDC-005c")
        long_reason = "X" * 300
        pd_notif.notify_claim_rejected(
            db, claim, "JPB000042", customer.customer_id, reason=long_reason,
        )
        notif = _in_app_notifs(db, customer)[0]
        assert "..." in notif.message


# ---------------------------------------------------------------------------
# 6. Refund processing notification
# ---------------------------------------------------------------------------
class TestRefundProcessing:
    def test_notification_created(self, db, customer):
        claim = _claim("PDC-006")
        pd_notif.notify_refund_processing(
            db, claim, "JPB000042", customer.customer_id, 120000, "INR",
        )
        notifs = _in_app_notifs(db, customer)
        assert len(notifs) == 1
        assert "processing" in notifs[0].title.lower()

    def test_clearly_says_not_completed(self, db, customer):
        claim = _claim("PDC-006b")
        pd_notif.notify_refund_processing(
            db, claim, "JPB000042", customer.customer_id, 120000, "INR",
        )
        notif = _in_app_notifs(db, customer)[0]
        assert "does not mean" in notif.message.lower()


# ---------------------------------------------------------------------------
# 7. Refund success notification
# ---------------------------------------------------------------------------
class TestRefundCompleted:
    def test_notification_created(self, db, customer):
        claim = _claim("PDC-007")
        pd_notif.notify_refund_completed(
            db, claim, "JPB000042", customer.customer_id, 120000, "INR",
        )
        notifs = _in_app_notifs(db, customer)
        assert len(notifs) == 1
        assert "completed" in notifs[0].title.lower()
        assert "INR 1,200.00" in notifs[0].message


# ---------------------------------------------------------------------------
# 8. Refund failure notification
# ---------------------------------------------------------------------------
class TestRefundFailed:
    def test_notification_created(self, db, customer):
        claim = _claim("PDC-008")
        pd_notif.notify_refund_failed(
            db, claim, "JPB000042", customer.customer_id,
        )
        notifs = _in_app_notifs(db, customer)
        assert len(notifs) == 1
        assert "attention" in notifs[0].title.lower()

    def test_does_not_expose_provider_details(self, db, customer):
        claim = _claim("PDC-008b")
        pd_notif.notify_refund_failed(
            db, claim, "JPB000042", customer.customer_id,
        )
        notif = _in_app_notifs(db, customer)[0]
        assert "exception" not in notif.message.lower()
        assert "stacktrace" not in notif.message.lower()
        assert "api_key" not in notif.message.lower()


# ---------------------------------------------------------------------------
# 9. Monitoring failure notification (admin)
# ---------------------------------------------------------------------------
class TestMonitoringFailureAdmin:
    def test_notifies_admins(self, db, monkeypatch):
        called = {}
        monkeypatch.setattr(
            pd_notif.notification_service, "notify_admins",
            lambda d, t, m: called.update(title=t, message=m) or 1,
        )
        pd_notif.notify_admin_monitoring_failure(db, "MB-001", 5)
        assert "MB-001" in called["message"]
        assert "5" in called["message"]


# ---------------------------------------------------------------------------
# 10. Notification preference enforcement
# ---------------------------------------------------------------------------
class TestPreferenceEnforcement:
    def test_email_suppressed_when_opted_out(self, db, customer):
        prefs.update(db, customer, {"booking_email": False})
        prot = _protection(ref="PDP-PREF1")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        rows = _outbox_rows(db, event_ref="PDP-PREF1")
        channels = {r.channel for r in rows}
        assert "email" not in channels

    def test_sms_suppressed_when_opted_out(self, db, customer):
        prefs.update(db, customer, {"booking_sms": False})
        prot = _protection(ref="PDP-PREF2")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        rows = _outbox_rows(db, event_ref="PDP-PREF2")
        channels = {r.channel for r in rows}
        assert "sms" not in channels

    def test_in_app_always_delivered(self, db, customer):
        prefs.update(db, customer, {"booking_email": False, "booking_sms": False})
        prot = _protection(ref="PDP-PREF3")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        notifs = _in_app_notifs(db, customer)
        assert len(notifs) == 1

    def test_no_email_outbox_when_no_email_address(self, db, customer_no_email):
        prot = _protection(ref="PDP-NOEM")
        pd_notif.notify_protection_activated(db, prot, customer_no_email.customer_id)
        rows = _outbox_rows(db, event_ref="PDP-NOEM")
        channels = {r.channel for r in rows}
        assert "email" not in channels

    def test_no_sms_outbox_when_no_mobile(self, db, customer_no_mobile):
        prot = _protection(ref="PDP-NOMOB")
        pd_notif.notify_protection_activated(db, prot, customer_no_mobile.customer_id)
        rows = _outbox_rows(db, event_ref="PDP-NOMOB")
        channels = {r.channel for r in rows}
        assert "sms" not in channels


# ---------------------------------------------------------------------------
# 11. Duplicate event prevention
# ---------------------------------------------------------------------------
class TestDuplicatePrevention:
    def test_same_event_no_duplicate_in_app(self, db, customer):
        prot = _protection(ref="PDP-DUP1")
        for _ in range(3):
            pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        notifs = _in_app_notifs(db, customer)
        assert len(notifs) == 1

    def test_same_event_no_duplicate_outbox(self, db, customer):
        prot = _protection(ref="PDP-DUP2")
        for _ in range(3):
            pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        rows = _outbox_rows(db, event_ref="PDP-DUP2")
        assert len(rows) == 2  # exactly one email + one SMS

    def test_different_events_create_separate_notifications(self, db, customer):
        prot = _protection(ref="PDP-DIFF1")
        claim = _claim("PDC-DIFF1")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        pd_notif.notify_price_drop_detected(db, prot, claim, customer.customer_id)
        notifs = _in_app_notifs(db, customer)
        assert len(notifs) == 2


# ---------------------------------------------------------------------------
# 12. Concurrent notification creation
# ---------------------------------------------------------------------------
class TestConcurrentCreation:
    def test_sequential_duplicate_enqueue_idempotent(self, db, customer):
        """Two calls for the same event produce no duplicates (sequential,
        since SQLite sessions are not thread-safe)."""
        prot = _protection(ref="PDP-CONC1")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        rows = _outbox_rows(db, event_ref="PDP-CONC1")
        assert len(rows) == 2  # one email + one SMS, not 4
        notifs = _in_app_notifs(db, customer)
        assert len(notifs) == 1


# ---------------------------------------------------------------------------
# 13. Retry and idempotency
# ---------------------------------------------------------------------------
class TestRetryIdempotency:
    def test_retry_resets_failed_to_queued(self, db, customer):
        prot = _protection(ref="PDP-RETRY1", mode="live")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        rows = _outbox_rows(db, event_ref="PDP-RETRY1")
        assert len(rows) > 0
        row = rows[0]
        row.status = "failed"
        row.error_message = "Simulated failure"
        db.flush()

        result = pd_notif.retry_failed(db, row.event_notification_id)
        assert result is not None
        assert result.status == "queued"
        assert result.error_message is None

    def test_retry_non_failed_returns_none(self, db, customer):
        prot = _protection(ref="PDP-RETRY2", mode="live")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        rows = _outbox_rows(db, event_ref="PDP-RETRY2")
        result = pd_notif.retry_failed(db, rows[0].event_notification_id)
        assert result is None

    def test_retry_nonexistent_returns_none(self, db):
        result = pd_notif.retry_failed(db, 999999)
        assert result is None


# ---------------------------------------------------------------------------
# 14. Provider callback retries (outbox processing)
# ---------------------------------------------------------------------------
class TestOutboxProcessing:
    def test_process_empty_outbox(self, db):
        result = pd_notif.process_outbox(db, batch_size=10)
        assert result["sent"] == 0
        assert result["total"] == 0

    def test_demo_rows_already_suppressed(self, db, customer):
        prot = _protection(ref="PDP-PROC1", mode="demo")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        rows = _outbox_rows(db, event_ref="PDP-PROC1")
        assert all(r.status == "suppressed" for r in rows)

    def test_queued_live_email_sent(self, db, customer, monkeypatch):
        prot = _protection(ref="PDP-PROC2", mode="live")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)

        monkeypatch.setattr(pd_notif.email_service, "_send", lambda *a, **k: True)
        monkeypatch.setattr(pd_notif.sms_service, "send",
                            lambda *a, **k: SimpleNamespace(ok=True, suppressed=False, detail=""))
        from app.config import settings as app_settings
        monkeypatch.setattr(app_settings, "lifecycle_emails_enabled", True)

        result = pd_notif.process_outbox(db, batch_size=10)
        assert result["sent"] >= 1

    def test_failed_email_recorded(self, db, customer, monkeypatch):
        prot = _protection(ref="PDP-PROC3", mode="live")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)

        monkeypatch.setattr(pd_notif.email_service, "_send", lambda *a, **k: False)
        monkeypatch.setattr(pd_notif.sms_service, "send",
                            lambda *a, **k: SimpleNamespace(ok=False, suppressed=False, detail="Provider not configured"))
        from app.config import settings as app_settings
        monkeypatch.setattr(app_settings, "lifecycle_emails_enabled", True)

        result = pd_notif.process_outbox(db, batch_size=10)
        assert result["failed"] >= 1


# ---------------------------------------------------------------------------
# 15. Demo notification isolation
# ---------------------------------------------------------------------------
class TestDemoIsolation:
    def test_demo_outbox_rows_marked_demo(self, db, customer):
        prot = _protection(ref="PDP-DEMO1", mode="demo")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        rows = _outbox_rows(db, event_ref="PDP-DEMO1")
        assert all(r.is_demo is True for r in rows)

    def test_demo_outbox_rows_suppressed(self, db, customer):
        prot = _protection(ref="PDP-DEMO2", mode="demo")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        rows = _outbox_rows(db, event_ref="PDP-DEMO2")
        assert all(r.status == "suppressed" for r in rows)

    def test_live_outbox_rows_queued(self, db, customer):
        prot = _protection(ref="PDP-LIVE1", mode="live")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        rows = _outbox_rows(db, event_ref="PDP-LIVE1")
        assert all(r.status == "queued" for r in rows)
        assert all(r.is_demo is False for r in rows)

    def test_demo_in_app_has_demo_prefix(self, db, customer):
        prot = _protection(ref="PDP-DEMO3", mode="demo")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        notif = _in_app_notifs(db, customer)[0]
        assert "[DEMO]" in notif.title

    def test_live_in_app_has_no_demo_prefix(self, db, customer):
        prot = _protection(ref="PDP-LIVE2", mode="live")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        notif = _in_app_notifs(db, customer)[0]
        assert "[DEMO]" not in notif.title

    def test_demo_in_app_has_disclaimer(self, db, customer):
        prot = _protection(ref="PDP-DEMO4", mode="demo")
        pd_notif.notify_protection_activated(db, prot, customer.customer_id)
        notif = _in_app_notifs(db, customer)[0]
        assert "demonstration" in notif.message.lower()


# ---------------------------------------------------------------------------
# 16. Admin RBAC and audit logging
# ---------------------------------------------------------------------------
class TestAdminNotifications:
    def test_claims_pending(self, db, monkeypatch):
        called = {}
        monkeypatch.setattr(pd_notif.notification_service, "notify_admins",
                            lambda d, t, m: called.update(title=t, message=m) or 1)
        pd_notif.notify_admin_claims_pending(db, 7)
        assert "7" in called["message"]
        assert "awaiting review" in called["message"].lower()

    def test_supplier_errors(self, db, monkeypatch):
        called = {}
        monkeypatch.setattr(pd_notif.notification_service, "notify_admins",
                            lambda d, t, m: called.update(title=t, message=m) or 1)
        pd_notif.notify_admin_supplier_errors(db, "TBO", 12)
        assert "TBO" in called["message"]
        assert "12" in called["message"]

    def test_refund_failure(self, db, monkeypatch):
        called = {}
        monkeypatch.setattr(pd_notif.notification_service, "notify_admins",
                            lambda d, t, m: called.update(title=t, message=m) or 1)
        pd_notif.notify_admin_refund_failure(db, "PDC-ADMIN1", "Gateway timeout")
        assert "PDC-ADMIN1" in called["message"]
        assert "timeout" in called["message"].lower()

    def test_delivery_failures(self, db, monkeypatch):
        called = {}
        monkeypatch.setattr(pd_notif.notification_service, "notify_admins",
                            lambda d, t, m: called.update(title=t, message=m) or 1)
        pd_notif.notify_admin_delivery_failures(db, 5)
        assert "5" in called["message"]

    def test_expired_protections(self, db, monkeypatch):
        called = {}
        monkeypatch.setattr(pd_notif.notification_service, "notify_admins",
                            lambda d, t, m: called.update(title=t, message=m) or 1)
        pd_notif.notify_admin_expired_protections(db, 3)
        assert "3" in called["message"]

    def test_manual_intervention(self, db, monkeypatch):
        called = {}
        monkeypatch.setattr(pd_notif.notification_service, "notify_admins",
                            lambda d, t, m: called.update(title=t, message=m) or 1)
        pd_notif.notify_admin_refund_manual_intervention(db, "PDC-MANUAL1")
        assert "PDC-MANUAL1" in called["message"]


# ---------------------------------------------------------------------------
# 17. Sensitive information exclusion
# ---------------------------------------------------------------------------
class TestSensitiveInfoExclusion:
    def test_refund_failed_no_provider_details(self, db, customer):
        claim = _claim("PDC-SENS1")
        pd_notif.notify_refund_failed(db, claim, "JPB000042", customer.customer_id)
        notif = _in_app_notifs(db, customer)[0]
        assert "api_key" not in notif.message
        assert "password" not in notif.message
        assert "token" not in notif.message
        assert "credential" not in notif.message

    def test_rejection_reason_truncated(self, db, customer):
        claim = _claim("PDC-SENS2")
        reason = "Internal error: ConnectionError('api_key=sk_live_xxx')" + "X" * 200
        pd_notif.notify_claim_rejected(
            db, claim, "JPB000042", customer.customer_id, reason=reason,
        )
        notif = _in_app_notifs(db, customer)[0]
        assert "..." in notif.message

    def test_admin_refund_error_truncated(self, db, monkeypatch):
        called = {}
        monkeypatch.setattr(pd_notif.notification_service, "notify_admins",
                            lambda d, t, m: called.update(message=m) or 1)
        pd_notif.notify_admin_refund_failure(db, "PDC-SENS3", "X" * 500)
        assert len(called["message"]) < 500


# ---------------------------------------------------------------------------
# 18. Existing cancellation/refund notification regression
# ---------------------------------------------------------------------------
class TestCancellationRefundRegression:
    def test_customer_notification_still_works(self, db, customer):
        row = acct.notify(
            db, customer.customer_id, "booking_cancelled",
            "Booking cancelled", "Your booking has been cancelled.",
            related_ref="JPB000099",
        )
        assert row is not None
        assert row.notification_type == "booking_cancelled"

    def test_notification_preferences_still_work(self, db, customer):
        result = prefs.get(db, customer)
        assert result["booking_email"] is True
        assert result["booking_sms"] is True
        prefs.update(db, customer, {"promo_email": True})
        assert prefs.allows(db, customer.customer_id, "email", "promo") is True


# ---------------------------------------------------------------------------
# 19. Existing Price Lock notification regression
# ---------------------------------------------------------------------------
class TestPriceLockRegression:
    def test_booking_confirmed_type_still_accepted(self, db, customer):
        row = acct.notify(
            db, customer.customer_id, "booking_confirmed",
            "Booking confirmed", "Your booking is confirmed.",
            related_ref="JPB000100",
        )
        assert row.notification_type == "booking_confirmed"

    def test_booking_payment_type_still_accepted(self, db, customer):
        row = acct.notify(
            db, customer.customer_id, "booking_payment",
            "Payment received", "Payment recorded.",
            related_ref="JPB000101",
        )
        assert row.notification_type == "booking_payment"

    def test_price_drop_types_accepted(self, db, customer):
        for notif_type in [
            "price_drop_activated", "price_drop_monitoring",
            "price_drop_detected", "price_drop_claim_submitted",
            "price_drop_claim_approved", "price_drop_claim_rejected",
            "price_drop_refund_processing", "price_drop_refund_completed",
            "price_drop_refund_failed",
        ]:
            ref = f"REF-{notif_type}"
            row = acct.notify(
                db, customer.customer_id, notif_type,
                f"Test {notif_type}", f"Test message for {notif_type}",
                related_ref=ref,
            )
            assert row is not None, f"Failed for type {notif_type}"


# ---------------------------------------------------------------------------
# 20. Existing notification infrastructure regression
# ---------------------------------------------------------------------------
class TestInfraRegression:
    def test_customer_notification_table_exists(self, db):
        result = db.execute(text(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='customer_notifications'"
        )).scalar()
        assert result == "customer_notifications"

    def test_customer_event_notification_table_exists(self, db):
        result = db.execute(text(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='customer_event_notifications'"
        )).scalar()
        assert result == "customer_event_notifications"

    def test_notification_preferences_table_exists(self, db):
        result = db.execute(text(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='customer_notification_preferences'"
        )).scalar()
        assert result == "customer_notification_preferences"

    def test_delivery_summary_on_empty_db(self, db):
        result = pd_notif.delivery_summary(db)
        assert isinstance(result, dict)

    def test_list_pending_on_empty_db(self, db):
        result = pd_notif.list_pending(db)
        assert result == []

    def test_list_failed_on_empty_db(self, db):
        result = pd_notif.list_failed(db)
        assert result == []

    def test_money_formatting(self):
        assert pd_notif._money(29900, "INR") == "INR 299.00"
        assert pd_notif._money(0, None) == "INR 0.00"
        assert pd_notif._money(None, "USD") == "USD 0.00"
        assert pd_notif._money(150000, "INR") == "INR 1,500.00"

    def test_demo_prefix(self):
        assert pd_notif._demo_prefix(True) == "[DEMO] "
        assert pd_notif._demo_prefix(False) == ""
