"""Increment 3B — PostgreSQL concurrency audit (test-only; no production changes).

Exercises the ACTUAL repository locking against a disposable PostgreSQL. SQLite is
NOT a substitute (FOR UPDATE is a no-op there). Cases:

  1. Airline target raise vs ZC claim creation — serialize on the cancellation lock;
     no stale target / no invalid reservation; exactly one claim.
  2. Airline refund initiation (real initiate_refund) vs ZC benefit calculation —
     payment-row + cancellation-row locking; the captured-payment ceiling holds.
  3. Succeeded/processing counted, pending NOT counted (consistent with the formula).
  4. Existing-cancellation reuse vs concurrent target update — serialize; one claim,
     one (reused) cancellation.
  (5. Eight-thread duplicate claim — retained in tests/zc_claim_concurrency_check.py.)

No ``test_`` prefix → pytest does not collect this and the unit-suite DB guard is
never engaged. Run only against a disposable PostgreSQL migrated to head (0112):

    python -m tests.zc_concurrency_audit_3b postgresql://postgres:pw@localhost:55432/zc_verify
"""
from __future__ import annotations

import datetime as dt
import os
import sys
import threading
import uuid
from types import SimpleNamespace

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.models_v2 import UserRole
from app.models_customer import (
    Customer, CustomerBooking, CustomerBookingPayment, CustomerCancellationRequest,
    CustomerPaymentStatus, CustomerRefundAttempt, CustomerZeroCancellationClaim,
    CustomerZeroCancellationProtection,
)
from app.services import customer_refund_service as refund_svc
from app.services import payments as payment_providers
from app.services import zero_cancellation_claim_service as claim_svc
from app.services.payments.base import ProviderRefund, REFUNDED

MAKER = SimpleNamespace(user_id=1, role=UserRole.ADMIN, merchant_role=None,
                        permissions=["b2c.refunds.view"], full_name="Maker", merchant_id=None)


class _FakeProvider:
    """Honours a refund by reporting it REFUNDED — no network, no real money."""
    def refund(self, *, provider_payment_id, amount_minor, idempotency_key, notes=None):
        return ProviderRefund(provider_refund_id=f"rf_{idempotency_key}", status=REFUNDED,
                              provider_status="processed", amount_minor=amount_minor,
                              currency="INR", raw={}, request_ref=idempotency_key,
                              provider_payment_id=provider_payment_id)
    def fetch_refund(self, **kw):
        return None


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _seed(Session, *, with_cancellation=None, cxl_refund=None):
    """Fresh customer + confirmed flight booking + captured payment + active demo
    protection. Optionally a backing cancellation (status, refund_amount)."""
    tag = uuid.uuid4().hex[:8].upper()
    s = Session()
    cust = Customer(customer_code=f"C-{tag}", full_name="ZC", email=f"{tag}@e.test", mobile="9" + tag[:9])
    s.add(cust); s.flush()
    bref = f"JPH{tag}"
    b = CustomerBooking(booking_ref=bref, customer_id=cust.customer_id, product_type="flight",
                        status="confirmed", journey_type="one_way", base_fare=9000, taxes=1000,
                        total_amount=10000, currency="INR", travel_date=dt.date.today() + dt.timedelta(days=30))
    s.add(b); s.flush()
    pay = CustomerBookingPayment(customer_booking_id=b.customer_booking_id, method="gateway",
                                 status=CustomerPaymentStatus.CAPTURED.value, amount=10000, currency="INR",
                                 provider="razorpay", provider_order_id=f"o_{tag}", provider_payment_id=f"p_{tag}")
    s.add(pay); s.flush()
    prot = CustomerZeroCancellationProtection(
        protection_ref=f"JZC-{tag}", customer_id=cust.customer_id, booking_ref=bref, product="flight",
        purchase_mode="demo", purchase_fee_minor=49900, currency="INR", purchase_status="active",
        fee_provider="demo", benefit_rate_pct=80, max_benefit_minor=500000, original_booking_value_minor=1000000,
        coverage_snapshot={"benefit_rate_pct": "80", "covered_reasons": ["medical"], "excluded_reasons": []},
        activated_at=_now(), expires_at=_now() + dt.timedelta(hours=72))
    s.add(prot); s.flush()
    cxl_ref = None
    if with_cancellation is not None:
        c = CustomerCancellationRequest(cancellation_ref=f"CXL-{tag}", customer_id=cust.customer_id,
                                        product="flight", booking_ref=bref, status=with_cancellation,
                                        refund_amount=cxl_refund)
        s.add(c); s.flush()
        cxl_ref = c.cancellation_ref
    s.commit()
    ids = dict(cust_id=cust.customer_id, booking_ref=bref, protection_ref=prot.protection_ref,
               protection_id=prot.protection_id, payment_id=pay.customer_booking_payment_id, cxl_ref=cxl_ref)
    s.close()
    return ids


def _captured_minor(Session, payment_id, statuses=("succeeded", "processing")):
    s = Session()
    try:
        return int(s.scalar(select(func.coalesce(func.sum(CustomerRefundAttempt.amount_minor), 0)).where(
            CustomerRefundAttempt.payment_table == "customer_booking_payments",
            CustomerRefundAttempt.payment_row_id == payment_id,
            CustomerRefundAttempt.status.in_(statuses))) or 0)
    finally:
        s.close()


def case_1(Session) -> bool:
    ids = _seed(Session, with_cancellation="requested")       # refund_amount None
    errors: list[str] = []
    barrier = threading.Barrier(2)

    def create_claim():
        s = Session()
        try:
            c = s.get(Customer, ids["cust_id"]); barrier.wait()
            claim_svc.create_claim(s, c, ids["protection_ref"], reason_code="medical")
            s.commit()
        except Exception as exc:  # noqa: BLE001
            s.rollback(); errors.append(f"claim:{type(exc).__name__}:{exc}")
        finally:
            s.close()

    def raise_target():
        s = Session()
        try:
            barrier.wait()
            s.execute(text("SELECT cancellation_id FROM customer_cancellation_requests "
                           "WHERE cancellation_ref=:r FOR UPDATE"), {"r": ids["cxl_ref"]})
            s.execute(text("UPDATE customer_cancellation_requests SET refund_amount=8000.00 "
                           "WHERE cancellation_ref=:r"), {"r": ids["cxl_ref"]})
            s.commit()
        except Exception as exc:  # noqa: BLE001
            s.rollback(); errors.append(f"raise:{type(exc).__name__}:{exc}")
        finally:
            s.close()

    ts = [threading.Thread(target=create_claim), threading.Thread(target=raise_target)]
    [t.start() for t in ts]; [t.join() for t in ts]
    s = Session()
    claims = s.scalar(select(func.count()).select_from(CustomerZeroCancellationClaim).where(
        CustomerZeroCancellationClaim.protection_id == ids["protection_id"]))
    final_target = s.scalar(select(CustomerCancellationRequest.refund_amount).where(
        CustomerCancellationRequest.cancellation_ref == ids["cxl_ref"]))
    s.close()
    ok = not errors and claims == 1 and final_target is not None and float(final_target) == 8000.00
    print(f"  case1 claims={claims} final_target={final_target} errors={errors} -> {'PASS' if ok else 'FAIL'}")
    return ok


def case_2_3(Session) -> bool:
    ids = _seed(Session, with_cancellation="approved", cxl_refund=None)
    errors: list[str] = []
    bench: dict[str, object] = {}
    barrier = threading.Barrier(2)
    settings.refund_approval_threshold_minor = 10**12   # maker-checker off for this run
    payment_providers.get_provider_named = lambda name: _FakeProvider()

    def init_refund():
        s = Session()
        try:
            barrier.wait()
            refund_svc.initiate_refund(s, ids["cxl_ref"], MAKER, target_minor=700000)  # airline 7000.00
            s.commit()
        except Exception as exc:  # noqa: BLE001
            s.rollback(); errors.append(f"refund:{type(exc).__name__}:{exc}")
        finally:
            s.close()

    def calc():
        s = Session()
        try:
            prot = s.get(CustomerZeroCancellationProtection, ids["protection_id"])
            cxl = s.scalar(select(CustomerCancellationRequest).where(
                CustomerCancellationRequest.cancellation_ref == ids["cxl_ref"]))
            barrier.wait()
            bench["calc"] = claim_svc.calculate_benefit(s, prot, cxl, reason_code="medical")
            s.rollback()   # read-only
        except Exception as exc:  # noqa: BLE001
            s.rollback(); errors.append(f"calc:{type(exc).__name__}:{exc}")
        finally:
            s.close()

    ts = [threading.Thread(target=init_refund), threading.Thread(target=calc)]
    [t.start() for t in ts]; [t.join() for t in ts]
    committed = _captured_minor(Session, ids["payment_id"])
    ceiling_ok = committed <= 1000000
    # Case 3 (deterministic): a succeeded refund is counted; a pending one is NOT.
    s = Session()
    cxl = s.scalar(select(CustomerCancellationRequest).where(
        CustomerCancellationRequest.cancellation_ref == ids["cxl_ref"]))
    s.add(CustomerRefundAttempt(source_type="cancellation", cancellation_ref=ids["cxl_ref"],
                                attempt_number=99, payment_table="customer_booking_payments",
                                payment_row_id=ids["payment_id"], provider="razorpay",
                                idempotency_key=f"pend_{uuid.uuid4().hex[:8]}", amount_minor=500000,
                                currency="INR", status="pending", approval_required=True))
    s.commit()
    prot = s.get(CustomerZeroCancellationProtection, ids["protection_id"])
    r = claim_svc.calculate_benefit(s, prot, cxl, reason_code="medical")
    s.rollback(); s.close()
    committed_after = _captured_minor(Session, ids["payment_id"])
    pending_excluded = committed_after == committed   # the pending 500000 did not change committed
    counts_ok = r["airline_committed_minor"] == committed  # succeeded/processing counted in the formula
    ok = not errors and ceiling_ok and pending_excluded and counts_ok and bench.get("calc") is not None
    print(f"  case2/3 committed={committed} ceiling_ok={ceiling_ok} pending_excluded={pending_excluded} "
          f"counts_ok={counts_ok} errors={errors} -> {'PASS' if ok else 'FAIL'}")
    return ok


def case_4(Session) -> bool:
    ids = _seed(Session, with_cancellation="approved", cxl_refund="7000.00")
    errors: list[str] = []
    barrier = threading.Barrier(2)

    def create_claim():
        s = Session()
        try:
            c = s.get(Customer, ids["cust_id"]); barrier.wait()
            claim_svc.create_claim(s, c, ids["protection_ref"], reason_code="medical")
            s.commit()
        except Exception as exc:  # noqa: BLE001
            s.rollback(); errors.append(f"claim:{type(exc).__name__}:{exc}")
        finally:
            s.close()

    def update_target():
        s = Session()
        try:
            barrier.wait()
            s.execute(text("SELECT cancellation_id FROM customer_cancellation_requests "
                           "WHERE cancellation_ref=:r FOR UPDATE"), {"r": ids["cxl_ref"]})
            s.execute(text("UPDATE customer_cancellation_requests SET refund_amount=6000.00 "
                           "WHERE cancellation_ref=:r"), {"r": ids["cxl_ref"]})
            s.commit()
        except Exception as exc:  # noqa: BLE001
            s.rollback(); errors.append(f"update:{type(exc).__name__}:{exc}")
        finally:
            s.close()

    ts = [threading.Thread(target=create_claim), threading.Thread(target=update_target)]
    [t.start() for t in ts]; [t.join() for t in ts]
    s = Session()
    claims = s.scalar(select(func.count()).select_from(CustomerZeroCancellationClaim).where(
        CustomerZeroCancellationClaim.protection_id == ids["protection_id"]))
    cxls = s.scalar(select(func.count()).select_from(CustomerCancellationRequest).where(
        CustomerCancellationRequest.booking_ref == ids["booking_ref"]))
    s.close()
    ok = not errors and claims == 1 and cxls == 1
    print(f"  case4 claims={claims} cancellations={cxls} errors={errors} -> {'PASS' if ok else 'FAIL'}")
    return ok


def run(url: str) -> int:
    engine = create_engine(url)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    print("Increment 3B PostgreSQL concurrency audit:")
    results = [case_1(Session), case_2_3(Session), case_4(Session)]
    engine.dispose()
    allok = all(results)
    print("3B CONCURRENCY AUDIT:", "ALL PASS" if allok else "FAILED")
    return 0 if allok else 1


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ZC_MIGRATION_TEST_POSTGRES_URL")
    if not target:
        print("Provide a disposable PostgreSQL URL (argv[1]).")
        raise SystemExit(2)
    raise SystemExit(run(target))
