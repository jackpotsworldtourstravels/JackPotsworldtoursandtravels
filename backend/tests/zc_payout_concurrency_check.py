"""PostgreSQL concurrency test for Zero Cancellation PAYOUT (Increment 3D).

Proves, under REAL ``SELECT ... FOR UPDATE`` + the partial-unique in-flight index
(SQLite cannot), the financial-safety concurrency invariants:

  A. Concurrent payout initiation on the SAME approved claim → EXACTLY ONE ZC
     reservation (``CustomerRefundAttempt``); every other caller resolves to it
     (uq_refund_attempt_one_zc_in_flight + the claim/payment row locks). No
     duplicate reservation, no over-reservation.
  B. While a ZC benefit is reserved, concurrent attempts to RAISE the airline
     cancellation refund target are all refused (``reservation_locked``, R1.9.2)
     — the airline target cannot consume the reserved ZC headroom — and the
     target is left unchanged.

No ``test_`` prefix → pytest never collects it. Runs only against a disposable
PostgreSQL migrated to head (0112):

    python -m tests.zc_payout_concurrency_check postgresql://postgres:pw@localhost:55441/zc_verify
"""
from __future__ import annotations

import datetime as dt
import os
import sys
import threading
import uuid

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.models_customer import (
    Customer, CustomerBooking, CustomerBookingPayment, CustomerCancellationRequest,
    CustomerPaymentStatus, CustomerRefundAttempt, CustomerZeroCancellationClaim,
    CustomerZeroCancellationProtection,
)
from app.services import customer_refund_service as svc
from app.services import zero_cancellation_admin_service as admin_svc
from app.services import zero_cancellation_claim_service as claim_svc


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _force(attr, value):
    try:
        setattr(settings, attr, value)
    except Exception:  # noqa: BLE001
        object.__setattr__(settings, attr, value)


class _Admin:
    def __init__(self, user_id, *perms):
        self.user_id = user_id
        self.role = None
        self.merchant_role = None
        self.permissions = list(perms)


def _seed(Session, tag, *, benefit=240000, refund_amount=7000):
    s = Session()
    cust = Customer(customer_code=f"CUST-ZCPAY-{tag}", full_name="ZC Payout Conc",
                    email=f"zcpay-{tag}@example.test", mobile="9" + tag[:9])
    s.add(cust)
    s.flush()
    bref = f"JPHZCPAY{tag}"
    b = CustomerBooking(booking_ref=bref, customer_id=cust.customer_id, product_type="flight",
                        status="confirmed", journey_type="one_way", base_fare=9000, taxes=1000,
                        total_amount=10000, currency="INR", travel_date=dt.date.today() + dt.timedelta(days=30))
    s.add(b)
    s.flush()
    s.add(CustomerBookingPayment(customer_booking_id=b.customer_booking_id, method="gateway",
                                 status=CustomerPaymentStatus.CAPTURED.value, amount=10000, currency="INR",
                                 provider="razorpay", provider_order_id=f"o_{tag}", provider_payment_id=f"p_{tag}"))
    prot = CustomerZeroCancellationProtection(
        protection_ref=f"JZC-{tag}", customer_id=cust.customer_id, booking_ref=bref, product="flight",
        purchase_mode="live", purchase_fee_minor=49900, currency="INR", purchase_status="active",
        fee_provider="live", benefit_rate_pct=80, max_benefit_minor=500000, original_booking_value_minor=1000000,
        coverage_snapshot={"covered_reasons": ["medical"], "excluded_reasons": []},
        activated_at=_now(), expires_at=_now() + dt.timedelta(hours=72))
    s.add(prot)
    s.flush()
    cxl = CustomerCancellationRequest(cancellation_ref=f"CXL-{tag}", customer_id=cust.customer_id,
                                      product="flight", booking_ref=bref, status="approved",
                                      refund_amount=refund_amount)
    s.add(cxl)
    s.flush()
    claim = CustomerZeroCancellationClaim(
        claim_ref=f"JZCC-{tag}", protection_id=prot.protection_id, customer_id=cust.customer_id,
        cancellation_ref=cxl.cancellation_ref, status="approved", cancellation_reason="medical",
        covered_loss_minor=300000, requested_benefit_minor=benefit, benefit_minor=benefit,
        cap_minor=500000, currency="INR", reviewed_by_user_id=1, reviewed_at=_now(),
        approved_by_user_id=2, approved_at=_now(), evidence={"demo": False})
    s.add(claim)
    s.commit()
    out = (claim.claim_ref, cxl.cancellation_ref, prot.protection_id)
    s.close()
    return out


def run(url: str, threads: int = 8) -> int:
    # Force maker-checker (approval always required) so initiate creates a PENDING
    # reservation and never dispatches — no provider is needed for this test.
    _force("refund_approval_threshold_minor", 0)
    # Deterministic 'valid' recompute (live covered loss is otherwise unavailable).
    claim_svc.calculate_benefit = lambda db, prot, cxl, reason_code=None: {
        "outcome": "valid", "reason": None, "currency": "INR", "covered_loss_minor": 300000,
        "gross_benefit_minor": 240000, "max_benefit_minor": 500000, "remaining_refundable_minor": 1000000,
        "airline_committed_minor": 0, "airline_outstanding_minor": 700000, "zc_headroom_minor": 300000,
        "final_benefit_minor": 240000}

    engine = create_engine(url)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    ok = True

    # ── Scenario A: concurrent duplicate payout initiation ──────────────────
    tagA = uuid.uuid4().hex[:8].upper()
    claim_ref, cancellation_ref, prot_id = _seed(Session, tagA)
    refs: list[str] = []
    errs: list[str] = []
    barrier = threading.Barrier(threads)

    def init_worker(uid):
        sess = Session()
        try:
            barrier.wait()
            attempt, _outcome = admin_svc.initiate_payout(sess, claim_ref, _Admin(uid, "refund.execute"))
            refs.append(attempt.refund_attempt_id)
        except Exception as exc:  # noqa: BLE001
            sess.rollback()
            errs.append(f"{type(exc).__name__}: {exc}")
        finally:
            sess.close()

    ts = [threading.Thread(target=init_worker, args=(10 + i,)) for i in range(threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()

    chk = Session()
    zc_attempts = chk.scalar(select(func.count()).select_from(CustomerRefundAttempt).where(
        CustomerRefundAttempt.zero_cancellation_claim_ref == claim_ref)) or 0
    chk.close()
    print(f"[A] threads={threads} distinct_attempt_ids={len(set(refs))} errors={len(errs)} zc_attempts={zc_attempts}")
    if zc_attempts != 1:
        print(f"  !! FAIL: expected exactly 1 ZC reservation, got {zc_attempts}"); ok = False
    if len(set(refs)) > 1:
        print(f"  !! FAIL: more than one distinct reservation returned: {set(refs)}"); ok = False

    # ── Scenario B: concurrent airline target raise vs ZC reservation ───────
    tagB = uuid.uuid4().hex[:8].upper()
    claim_ref2, cancellation_ref2, _ = _seed(Session, tagB, refund_amount=5000)
    # Reserve the ZC benefit first (sequential), then race N raise attempts.
    s0 = Session()
    admin_svc.initiate_payout(s0, claim_ref2, _Admin(99, "refund.execute"))
    s0.close()
    raise_results: list[str] = []
    barrier2 = threading.Barrier(threads)

    def raise_worker(uid):
        sess = Session()
        try:
            barrier2.wait()
            svc.initiate_refund(sess, cancellation_ref2, _Admin(uid, "refund.execute"), target_minor=900000)
            raise_results.append("RAISED")
        except svc.RefundError as exc:
            sess.rollback()
            raise_results.append(exc.code)
        except Exception as exc:  # noqa: BLE001
            sess.rollback()
            raise_results.append(f"{type(exc).__name__}")
        finally:
            sess.close()

    ts2 = [threading.Thread(target=raise_worker, args=(200 + i,)) for i in range(threads)]
    for t in ts2:
        t.start()
    for t in ts2:
        t.join()

    chk2 = Session()
    cxl_now = chk2.scalar(select(CustomerCancellationRequest.refund_amount).where(
        CustomerCancellationRequest.cancellation_ref == cancellation_ref2))
    chk2.close()
    engine.dispose()
    raised = [r for r in raise_results if r == "RAISED"]
    locked = [r for r in raise_results if r == "reservation_locked"]
    print(f"[B] raise_results={raise_results} target_now={cxl_now}")
    if raised:
        print(f"  !! FAIL: an airline target raise succeeded while ZC was reserved: {raised}"); ok = False
    if not locked:
        print("  !! FAIL: no raise was blocked by reservation_locked"); ok = False
    if cxl_now is not None and int(cxl_now) != 5000:
        print(f"  !! FAIL: airline target changed to {cxl_now} (expected 5000)"); ok = False

    print("ZC PAYOUT CONCURRENCY: reservation uniqueness + reservation_locked held — PASS" if ok
          else "ZC PAYOUT CONCURRENCY: FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ZC_MIGRATION_TEST_POSTGRES_URL")
    if not target:
        print("Provide a disposable PostgreSQL URL (argv[1]).")
        raise SystemExit(2)
    raise SystemExit(run(target))
