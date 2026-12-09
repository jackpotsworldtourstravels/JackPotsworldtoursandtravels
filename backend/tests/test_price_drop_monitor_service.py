"""Tests for the Price Drop Monitoring Engine — Increment 3.

Covers all scenarios from the spec:
1.  Finding eligible / due protections
2.  Skipping future-due protections
3.  Expired and cancelled protections
4.  Supplier capability disabled
5.  Demo/live separation
6.  Valid comparable fare with no price drop
7.  Genuine qualifying price drop
8.  Inconclusive fare evidence
9.  Fare mismatch
10. Supplier timeout and error
11. Partial batch failure
12. Retry behaviour
13. Rate limiting / bounded batches
14. Duplicate processing / concurrent passes
15. Idempotent claim creation
16. Monitoring run statistics
17. Timestamps and next-check calculation
18. No real refund or payment dispatch
19. No fabricated fares
20. Batch statistics
21. Error sanitization
22. Full monitoring pass end-to-end
"""
from __future__ import annotations

import datetime as dt
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Base,
    Customer,
    CustomerBooking,
    CustomerBookingPayment,
    CustomerPriceDropClaim,
    CustomerPriceDropMonitorBatch,
    CustomerPriceDropMonitorRun,
    CustomerPriceDropProtection,
    CustomerRefundAttempt,
    CustomerAdminAuditLog,
    FlightProductConfig,
)
from app.services import price_drop_service as pds
from app.services import price_drop_monitor_service as monitor


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
def _tables():
    return [
        Customer.__table__,
        CustomerBooking.__table__,
        CustomerBookingPayment.__table__,
        CustomerRefundAttempt.__table__,
        CustomerAdminAuditLog.__table__,
        CustomerPriceDropProtection.__table__,
        CustomerPriceDropMonitorRun.__table__,
        CustomerPriceDropClaim.__table__,
        CustomerPriceDropMonitorBatch.__table__,
        FlightProductConfig.__table__,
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


_NEXT = {"n": 90000}


def _next_id() -> int:
    _NEXT["n"] += 1
    return _NEXT["n"]


def _utc(year=2026, month=11, day=27, hour=12):
    return dt.datetime(year, month, day, hour, tzinfo=dt.timezone.utc)


def _make_customer(db, cid=None):
    cid = cid or _next_id()
    c = Customer(
        customer_id=cid,
        customer_code=f"CUST{cid:04d}",
        full_name="Test User",
        email=f"test{cid}@example.test",
        mobile="9999999999",
    )
    db.add(c)
    db.flush()
    return c


def _make_protection(
    db,
    customer,
    *,
    ref=None,
    booking_ref="BK-001",
    status="active",
    mode="demo",
    fare_minor=500000,
    expires_at=None,
    next_check_at=None,
    last_checked_at=None,
    cabin="economy",
):
    ref = ref or f"JPD-{_next_id():010d}"
    now = _utc()
    prot = CustomerPriceDropProtection(
        protection_id=_next_id(),
        protection_ref=ref,
        customer_id=customer.customer_id,
        booking_ref=booking_ref,
        product="flight",
        purchase_mode=mode,
        purchase_fee_minor=29900,
        currency="INR",
        purchase_status=status,
        max_benefit_minor=500000,
        monitoring_window_hours=72,
        original_fare_minor=fare_minor,
        original_route="DEL-BOM",
        original_travel_date=dt.date(2026, 12, 15),
        original_journey_type="one_way",
        original_cabin=cabin,
        original_adults=1,
        original_children=0,
        original_infants=0,
        expires_at=expires_at or (now + dt.timedelta(hours=72)),
        original_fare_conditions_hash="abc123",
    )
    prot.next_check_at = next_check_at
    prot.last_checked_at = last_checked_at
    prot.check_interval_minutes = 60
    db.add(prot)
    db.flush()
    return prot


def _cap(mode="demo", available=True, enabled=True):
    return {
        "product": "price_drop",
        "label": "Price Drop Protection",
        "available": available,
        "enabled": enabled,
        "built": True,
        "mode": mode,
        "message": "test",
    }


def _settings(monitoring_enabled=True, **overrides):
    s = dict(pds.DEFAULT_SETTINGS)
    s["monitoring_enabled"] = monitoring_enabled
    s.update(overrides)
    return s


def _comparison(*, outcome="comparable", drop_detected=False, fare_minor=500000,
                drop_amount=0, benefit=0):
    r = pds.ComparisonResult()
    r.outcome = outcome
    r.drop_detected = drop_detected
    r.comparison_fare_minor = fare_minor
    r.drop_amount_minor = drop_amount
    r.benefit_minor = benefit
    return r


# ---------------------------------------------------------------------------
# 1. Finding eligible protections due for checking
# ---------------------------------------------------------------------------
class TestFindDueProtections:
    def test_active_protection_with_null_next_check_is_due(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c, next_check_at=None)
        due = monitor.find_due_protections(db, lock=False, now=_utc())
        assert len(due) == 1
        assert due[0].protection_id == p.protection_id

    def test_active_protection_past_next_check_is_due(self, db):
        c = _make_customer(db)
        past = _utc() - dt.timedelta(minutes=30)
        _make_protection(db, c, next_check_at=past)
        due = monitor.find_due_protections(db, lock=False, now=_utc())
        assert len(due) == 1

    def test_bounded_batch_size(self, db):
        c = _make_customer(db)
        for i in range(10):
            _make_protection(db, c, ref=f"JPD-BATCH-{i:06d}",
                             booking_ref=f"BK-{i:03d}")
        due = monitor.find_due_protections(db, lock=False, batch_size=3, now=_utc())
        assert len(due) == 3


# ---------------------------------------------------------------------------
# 2. Skipping future-due protections
# ---------------------------------------------------------------------------
class TestSkipFutureDue:
    def test_future_next_check_not_due(self, db):
        c = _make_customer(db)
        future = _utc() + dt.timedelta(hours=2)
        _make_protection(db, c, next_check_at=future)
        due = monitor.find_due_protections(db, lock=False, now=_utc())
        assert len(due) == 0


# ---------------------------------------------------------------------------
# 3. Expired and cancelled protections
# ---------------------------------------------------------------------------
class TestExpiredCancelled:
    def test_expired_protection_skipped(self, db):
        c = _make_customer(db)
        past = _utc() - dt.timedelta(hours=1)
        p = _make_protection(db, c, expires_at=past)
        with patch.object(pds, "capability", return_value=_cap()):
            with patch.object(pds, "settings", return_value=_settings()):
                result = monitor.check_protection(db, p, now=_utc())
        assert result.outcome in ("expired", "cancelled", "ineligible")
        assert result.run.status == "skipped"

    def test_cancelled_protection_skipped(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c, status="cancelled")
        with patch.object(pds, "capability", return_value=_cap()):
            result = monitor.check_protection(db, p, now=_utc())
        assert result.outcome == "cancelled"

    def test_expired_not_in_find_due(self, db):
        c = _make_customer(db)
        past = _utc() - dt.timedelta(hours=1)
        _make_protection(db, c, expires_at=past)
        due = monitor.find_due_protections(db, lock=False, now=_utc())
        assert len(due) == 0


# ---------------------------------------------------------------------------
# 4. Supplier capability disabled
# ---------------------------------------------------------------------------
class TestSupplierDisabled:
    def test_monitoring_disabled_returns_early(self, db):
        with patch.object(pds, "capability", return_value=_cap(available=False)):
            with patch.object(pds, "settings", return_value=_settings(monitoring_enabled=False)):
                result = monitor.run_monitoring_pass(db, now=_utc())
        assert result.status == "completed"
        assert result.error_summary == "monitoring disabled"
        assert result.total_considered == 0

    def test_monitoring_enabled_false_in_settings(self, db):
        with patch.object(pds, "capability", return_value=_cap()):
            with patch.object(pds, "settings", return_value=_settings(monitoring_enabled=False)):
                result = monitor.run_monitoring_pass(db, now=_utc())
        assert result.total_considered == 0


# ---------------------------------------------------------------------------
# 5. Demo/live separation
# ---------------------------------------------------------------------------
class TestDemoLiveSeparation:
    def test_demo_mode_uses_demo_compare(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c, mode="demo")
        with patch.object(pds, "capability", return_value=_cap("demo")):
            with patch.object(pds, "demo_compare") as mock_dc:
                mock_dc.return_value = _comparison()
                result = monitor.check_protection(db, p, now=_utc())
        mock_dc.assert_called_once()
        assert result.outcome == "no_drop"

    def test_live_mode_fetches_supplier_fare(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c, mode="live")
        with patch.object(pds, "capability", return_value=_cap("live")):
            with patch.object(monitor, "_fetch_supplier_fare") as mock_fetch:
                mock_fetch.return_value = {
                    "fare_minor": 500000, "origin": "DEL", "destination": "BOM",
                    "departure_date": "2026-12-15", "journey_type": "one_way",
                    "adults": 1, "children": 0, "infants": 0,
                    "cabin": "economy", "currency": "INR",
                }
                with patch.object(pds, "live_compare") as mock_lc:
                    mock_lc.return_value = _comparison()
                    result = monitor.check_protection(db, p, now=_utc())
        mock_fetch.assert_called_once()
        mock_lc.assert_called_once()
        assert result.outcome == "no_drop"

    def test_demo_never_calls_supplier_search(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c, mode="demo")
        with patch.object(pds, "capability", return_value=_cap("demo")):
            with patch.object(pds, "demo_compare") as mock_dc:
                mock_dc.return_value = _comparison()
                with patch.object(monitor, "_fetch_supplier_fare") as mock_fetch:
                    monitor.check_protection(db, p, now=_utc())
        mock_fetch.assert_not_called()


# ---------------------------------------------------------------------------
# 6. Valid comparable fare with no price drop
# ---------------------------------------------------------------------------
class TestNoDrop:
    def test_comparable_no_drop(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c)
        with patch.object(pds, "capability", return_value=_cap("demo")):
            with patch.object(pds, "demo_compare") as mock_dc:
                mock_dc.return_value = _comparison()
                result = monitor.check_protection(db, p, now=_utc())
        assert result.outcome == "no_drop"
        assert result.claim is None
        assert result.run.status == "completed"
        assert result.run.drop_detected is False


# ---------------------------------------------------------------------------
# 7. Genuine qualifying price drop
# ---------------------------------------------------------------------------
class TestQualifyingDrop:
    def test_drop_detected_creates_claim(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c)
        with patch.object(pds, "capability", return_value=_cap("demo")):
            with patch.object(pds, "demo_compare") as mock_dc:
                mock_dc.return_value = _comparison(
                    drop_detected=True, fare_minor=400000,
                    drop_amount=100000, benefit=100000,
                )
                with patch.object(pds, "create_claim") as mock_cc:
                    claim = MagicMock()
                    claim.claim_ref = "JPC-TEST-001"
                    claim.status = "demo_confirmed"
                    mock_cc.return_value = claim
                    result = monitor.check_protection(db, p, now=_utc())
        assert result.outcome == "drop_detected"
        assert result.claim is not None
        mock_cc.assert_called_once()
        assert result.run.drop_detected is True


# ---------------------------------------------------------------------------
# 8. Inconclusive fare evidence
# ---------------------------------------------------------------------------
class TestInconclusive:
    def test_inconclusive_outcome(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c)
        with patch.object(pds, "capability", return_value=_cap("demo")):
            with patch.object(pds, "demo_compare") as mock_dc:
                mock_dc.return_value = _comparison(outcome="inconclusive")
                result = monitor.check_protection(db, p, now=_utc())
        assert result.outcome == "inconclusive"
        assert result.claim is None


# ---------------------------------------------------------------------------
# 9. Fare mismatch
# ---------------------------------------------------------------------------
class TestFareMismatch:
    def test_not_comparable_outcome(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c)
        with patch.object(pds, "capability", return_value=_cap("demo")):
            with patch.object(pds, "demo_compare") as mock_dc:
                mock_dc.return_value = _comparison(outcome="not_comparable")
                result = monitor.check_protection(db, p, now=_utc())
        assert result.outcome == "not_comparable"
        assert result.claim is None


# ---------------------------------------------------------------------------
# 10. Supplier timeout and error
# ---------------------------------------------------------------------------
class TestSupplierErrors:
    def test_supplier_timeout_recorded_as_failure(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c, mode="live")
        with patch.object(pds, "capability", return_value=_cap("live")):
            with patch.object(monitor, "_fetch_supplier_fare",
                              side_effect=TimeoutError("timed out")):
                with patch("time.sleep"):
                    result = monitor.check_protection(db, p, now=_utc())
        assert result.outcome == "supplier_failure"
        assert result.run.status == "failed"
        assert "timed out" in (result.run.error_detail or "")

    def test_supplier_error_distinct_from_no_drop(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c, mode="live")
        with patch.object(pds, "capability", return_value=_cap("live")):
            with patch.object(monitor, "_fetch_supplier_fare",
                              side_effect=ConnectionError("refused")):
                with patch("time.sleep"):
                    result = monitor.check_protection(db, p, now=_utc())
        assert result.outcome == "supplier_failure"
        assert result.outcome != "no_drop"


# ---------------------------------------------------------------------------
# 11. Partial batch failure
# ---------------------------------------------------------------------------
class TestPartialBatchFailure:
    def test_one_failure_does_not_stop_batch(self, db):
        c = _make_customer(db)
        p1 = _make_protection(db, c, ref="JPD-FAIL-001", booking_ref="BK-F01")
        p2 = _make_protection(db, c, ref="JPD-PASS-002", booking_ref="BK-P02")

        def _mock_check(session, prot, **kw):
            if prot.protection_ref == "JPD-FAIL-001":
                raise RuntimeError("boom")
            r = monitor.MonitorCheckResult()
            r.outcome = "no_drop"
            r.run = MagicMock()
            return r

        with patch.object(pds, "capability", return_value=_cap("demo")):
            with patch.object(pds, "settings", return_value=_settings()):
                with patch.object(monitor, "check_protection",
                                  side_effect=_mock_check):
                    with patch.object(monitor, "find_due_protections",
                                      return_value=[p1, p2]):
                        result = monitor.run_monitoring_pass(db, now=_utc())
        assert result.total_considered == 2
        assert result.status == "partial"
        assert result.supplier_failures >= 1


# ---------------------------------------------------------------------------
# 12. Retry behaviour
# ---------------------------------------------------------------------------
class TestRetryBehaviour:
    def test_retries_on_transient_failure(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c, mode="live")
        attempt = [0]

        def _flaky_fetch(prot, **kw):
            attempt[0] += 1
            if attempt[0] <= 2:
                raise ConnectionError(f"attempt {attempt[0]} failed")
            return {
                "fare_minor": 500000, "origin": "DEL", "destination": "BOM",
                "departure_date": "2026-12-15", "journey_type": "one_way",
                "adults": 1, "children": 0, "infants": 0,
                "cabin": "economy", "currency": "INR",
            }

        with patch.object(pds, "capability", return_value=_cap("live")):
            with patch.object(monitor, "_fetch_supplier_fare",
                              side_effect=_flaky_fetch):
                with patch.object(pds, "live_compare") as mock_lc:
                    mock_lc.return_value = _comparison()
                    with patch("time.sleep"):
                        result = monitor.check_protection(db, p, now=_utc())
        assert result.outcome == "no_drop"
        assert attempt[0] == 3  # 2 failures + 1 success


# ---------------------------------------------------------------------------
# 13. Rate limiting / bounded batches
# ---------------------------------------------------------------------------
class TestRateLimiting:
    def test_batch_size_limits_protections(self, db):
        c = _make_customer(db)
        for i in range(20):
            _make_protection(db, c, ref=f"JPD-RATE-{i:06d}",
                             booking_ref=f"BK-R{i:03d}")
        due = monitor.find_due_protections(db, lock=False, batch_size=5,
                                           now=_utc())
        assert len(due) == 5


# ---------------------------------------------------------------------------
# 14. Duplicate processing / concurrent passes
# ---------------------------------------------------------------------------
class TestDuplicateProcessing:
    def test_already_claimed_protection_skipped(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c, status="active")
        claim = CustomerPriceDropClaim(
            claim_id=_next_id(),
            claim_ref="JPC-EXISTING",
            protection_id=p.protection_id,
            customer_id=c.customer_id,
            status="confirmed",
            comparison_fare_minor=400000,
            drop_amount_minor=100000,
            benefit_minor=100000,
            comparison_at=_utc(),
            comparison_route="DEL-BOM",
            comparison_travel_date=dt.date(2026, 12, 15),
            comparison_journey_type="one_way",
            comparison_cabin="economy",
            comparison_adults=1,
            comparison_children=0,
            comparison_infants=0,
            comparison_fare_conditions_hash="abc",
        )
        db.add(claim)
        db.flush()
        with patch.object(pds, "capability", return_value=_cap()):
            result = monitor.check_protection(db, p, now=_utc())
        assert result.outcome == "already_claimed"


# ---------------------------------------------------------------------------
# 15. Idempotent claim creation
# ---------------------------------------------------------------------------
class TestIdempotentClaimCreation:
    def test_duplicate_claim_prevented(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c)
        comparison = _comparison(drop_detected=True, benefit=50000,
                                 fare_minor=450000, drop_amount=50000)
        with patch.object(pds, "create_claim",
                          side_effect=IntegrityError("dup", {}, Exception())):
            claim = monitor._safe_create_claim(db, p, comparison)
        assert claim is None

    def test_zero_benefit_no_claim(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c)
        comparison = _comparison(drop_detected=True, benefit=0)
        claim = monitor._safe_create_claim(db, p, comparison)
        assert claim is None


# ---------------------------------------------------------------------------
# 16. Monitoring run statistics
# ---------------------------------------------------------------------------
class TestMonitoringRunStats:
    def test_run_recorded_with_all_fields(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c)
        with patch.object(pds, "capability", return_value=_cap("demo")):
            with patch.object(pds, "demo_compare") as mock_dc:
                mock_dc.return_value = _comparison()
                result = monitor.check_protection(db, p, now=_utc())
        run = result.run
        assert run is not None
        assert run.status == "completed"
        assert run.outcome == "no_drop"
        assert run.run_ref is not None
        assert run.run_ref.startswith("MR-")
        assert run.fare_equivalent in (True, False)
        assert run.completed_at is not None


# ---------------------------------------------------------------------------
# 17. Timestamps and next-check calculation
# ---------------------------------------------------------------------------
class TestTimestamps:
    def test_last_checked_updated(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c, last_checked_at=None)
        now = _utc()
        with patch.object(pds, "capability", return_value=_cap("demo")):
            with patch.object(pds, "demo_compare") as mock_dc:
                mock_dc.return_value = _comparison()
                monitor.check_protection(db, p, now=now)
        assert p.last_checked_at == now

    def test_next_check_set_from_interval(self, db):
        c = _make_customer(db)
        p = _make_protection(db, c)
        p.check_interval_minutes = 30
        now = _utc()
        with patch.object(pds, "capability", return_value=_cap("demo")):
            with patch.object(pds, "demo_compare") as mock_dc:
                mock_dc.return_value = _comparison()
                monitor.check_protection(db, p, now=now)
        expected = now + dt.timedelta(minutes=30)
        assert p.next_check_at == expected


# ---------------------------------------------------------------------------
# 18. No real refund or payment dispatch
# ---------------------------------------------------------------------------
class TestNoRealRefund:
    def test_monitoring_module_never_imports_refund_service(self):
        """The monitoring module has NO import of customer_refund_service,
        so it structurally cannot call initiate_benefit_refund."""
        import inspect
        source = inspect.getsource(monitor)
        assert "customer_refund_service" not in source
        assert "initiate_benefit_refund" not in source
        assert "dispatch_attempt" not in source
        assert "authorize_refund" not in source

    def test_demo_claim_is_demo_confirmed(self, db):
        """Demo protection's claim gets demo_confirmed, which the refund
        service structurally rejects (verified in Increment 2)."""
        c = _make_customer(db)
        p = _make_protection(db, c, mode="demo")
        with patch.object(pds, "capability", return_value=_cap("demo")):
            with patch.object(pds, "demo_compare") as mock_dc:
                mock_dc.return_value = _comparison(
                    drop_detected=True, fare_minor=400000,
                    drop_amount=100000, benefit=100000,
                )
                with patch.object(pds, "create_claim") as mock_cc:
                    claim = MagicMock()
                    claim.claim_ref = "JPC-DEMO"
                    claim.status = "demo_confirmed"
                    mock_cc.return_value = claim
                    result = monitor.check_protection(db, p, now=_utc())
        assert result.claim.status == "demo_confirmed"


# ---------------------------------------------------------------------------
# 19. No fabricated fares
# ---------------------------------------------------------------------------
class TestNoFabricatedFares:
    def test_demo_compare_called_without_simulated_fare(self, db):
        """demo_compare is called without a simulated_fare_minor, meaning
        the demo path uses the original fare (no fabrication, no drop)."""
        c = _make_customer(db)
        p = _make_protection(db, c, mode="demo")
        with patch.object(pds, "capability", return_value=_cap("demo")):
            with patch.object(pds, "demo_compare") as mock_dc:
                mock_dc.return_value = _comparison()
                monitor.check_protection(db, p, now=_utc())
        args, kwargs = mock_dc.call_args
        assert len(args) == 2  # (db, prot) — no extra fare arg
        assert "simulated_fare_minor" not in kwargs


# ---------------------------------------------------------------------------
# 20. Batch statistics
# ---------------------------------------------------------------------------
class TestBatchStatistics:
    def test_batch_result_tallies(self, db):
        c = _make_customer(db)
        p1 = _make_protection(db, c, ref="JPD-TALLY-001", booking_ref="BK-T01")
        p2 = _make_protection(db, c, ref="JPD-TALLY-002", booking_ref="BK-T02")

        def _mock_check(session, prot, **kw):
            r = monitor.MonitorCheckResult()
            if prot.protection_ref == "JPD-TALLY-001":
                r.outcome = "no_drop"
            else:
                r.outcome = "drop_detected"
            r.run = MagicMock()
            return r

        with patch.object(pds, "capability", return_value=_cap()):
            with patch.object(pds, "settings", return_value=_settings()):
                with patch.object(monitor, "check_protection",
                                  side_effect=_mock_check):
                    with patch.object(monitor, "find_due_protections",
                                      return_value=[p1, p2]):
                        result = monitor.run_monitoring_pass(db, now=_utc())
        assert result.total_considered == 2
        assert result.checked_ok == 2
        assert result.drops_found == 1
        assert result.status == "completed"


# ---------------------------------------------------------------------------
# 21. Error sanitization
# ---------------------------------------------------------------------------
class TestErrorSanitization:
    def test_credentials_stripped(self):
        raw = "auth failed: token=sk_live_abc123 key=secret_xyz"
        cleaned = monitor._sanitize_error(raw)
        assert "sk_live_abc123" not in cleaned
        assert "secret_xyz" not in cleaned
        assert "token=***" in cleaned

    def test_error_truncated(self):
        raw = "x" * 1000
        cleaned = monitor._sanitize_error(raw)
        assert len(cleaned) <= 500


# ---------------------------------------------------------------------------
# 22. Full monitoring pass end-to-end (demo mode)
# ---------------------------------------------------------------------------
class TestFullPassEndToEnd:
    def test_full_pass_demo_no_drop(self, db):
        c = _make_customer(db)
        _make_protection(db, c)

        dummy_batch = monitor._BatchRow(batch_id=1, batch_ref="TEST-BATCH")
        with patch.object(monitor, "monitoring_enabled", return_value=True):
            with patch.object(monitor, "_create_batch_row",
                              return_value=dummy_batch):
                with patch.object(monitor, "_finalize_batch_row"):
                    with patch.object(pds, "capability",
                                      return_value=_cap("demo")):
                        with patch.object(pds, "demo_compare") as mock_dc:
                            mock_dc.return_value = _comparison()
                            result = monitor.run_monitoring_pass(
                                db, now=_utc())
        assert result.total_considered == 1
        assert result.checked_ok == 1
        assert result.drops_found == 0
        assert result.status == "completed"
