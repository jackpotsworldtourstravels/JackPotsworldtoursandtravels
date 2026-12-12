"""PostgreSQL concurrency test for Zero Cancellation ADMIN approval (Increment 3C).

Proves what SQLite cannot (``SELECT ... FOR UPDATE`` is a no-op there): when many
checkers approve the SAME ``pending_review`` claim at once, the per-claim row lock
(``_lock_claim``) serializes them, so exactly ONE approval transition happens and
every other caller resolves idempotently to the already-``approved`` claim — one
and only one ``approved_by_user_id`` wins, and NO refund attempt is ever created.

No ``test_`` prefix → pytest never collects it (the unit-suite DB guard stays off).
Runs only against a DISPOSABLE PostgreSQL migrated to head (0112):

    python -m tests.zc_admin_review_concurrency_check postgresql://postgres:pw@localhost:55432/zc_verify
"""
from __future__ import annotations

import datetime as dt
import os
import sys
import threading
import uuid

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Customer, CustomerCancellationRequest, CustomerRefundAttempt,
    CustomerZeroCancellationClaim, CustomerZeroCancellationProtection,
)
from app.services import zero_cancellation_admin_service as admin_svc
from app.services import zero_cancellation_claim_service as claim_svc


def _now():
    return dt.datetime.now(dt.timezone.utc)


class _Admin:
    """A refund.authorize holder (role None → only explicit grants apply)."""
    def __init__(self, user_id):
        self.user_id = user_id
        self.role = None
        self.merchant_role = None
        self.permissions = ["refund.authorize"]


def run(url: str, checkers: int = 8) -> int:
    # Force a deterministic 'valid' benefit (live covered loss is otherwise
    # unavailable in the codebase). Reassigning the module function is enough:
    # the admin service calls claim_svc.calculate_benefit by attribute.
    claim_svc.calculate_benefit = lambda db, prot, cxl, reason_code=None: {
        "outcome": "valid", "reason": None, "currency": "INR",
        "covered_loss_minor": 300000, "gross_benefit_minor": 240000,
        "max_benefit_minor": 500000, "remaining_refundable_minor": 1000000,
        "airline_committed_minor": 0, "airline_outstanding_minor": 700000,
        "zc_headroom_minor": 300000, "final_benefit_minor": 240000,
    }

    engine = create_engine(url)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    tag = uuid.uuid4().hex[:8].upper()

    s = Session()
    cust = Customer(customer_code=f"CUST-ZCA-{tag}", full_name="ZC Admin Concurrency",
                    email=f"zca-{tag}@example.test", mobile="9" + tag[:9])
    s.add(cust)
    s.flush()
    prot = CustomerZeroCancellationProtection(
        protection_ref=f"JZC-{tag}", customer_id=cust.customer_id, booking_ref=f"JPHZCA{tag}",
        product="flight", purchase_mode="live", purchase_fee_minor=49900, currency="INR",
        purchase_status="active", fee_provider="live", benefit_rate_pct=80, max_benefit_minor=500000,
        original_booking_value_minor=1000000,
        coverage_snapshot={"benefit_rate_pct": "80", "covered_reasons": ["medical"], "excluded_reasons": []},
        activated_at=_now(), expires_at=_now() + dt.timedelta(hours=72))
    s.add(prot)
    s.flush()
    cxl = CustomerCancellationRequest(
        cancellation_ref=f"CXL-{tag}", customer_id=cust.customer_id, product="flight",
        booking_ref=prot.booking_ref, status="approved", refund_amount=7000)
    s.add(cxl)
    s.flush()
    claim = CustomerZeroCancellationClaim(
        claim_ref=f"JZCC-{tag}", protection_id=prot.protection_id, customer_id=cust.customer_id,
        cancellation_ref=cxl.cancellation_ref, status="pending_review", cancellation_reason="medical",
        covered_loss_minor=300000, requested_benefit_minor=240000, benefit_minor=240000,
        cap_minor=500000, currency="INR", reviewed_by_user_id=1, reviewed_at=_now(),
        evidence={"demo": False})
    s.add(claim)
    s.commit()
    claim_ref = claim.claim_ref
    s.close()

    approved_by: list[int] = []
    errors: list[str] = []
    barrier = threading.Barrier(checkers)

    def worker(uid: int):
        sess = Session()
        try:
            barrier.wait()
            out = admin_svc.approve_claim(sess, claim_ref, _Admin(uid))   # commits inside
            if out.status == "approved":
                approved_by.append(out.approved_by_user_id)
        except admin_svc.ZeroCancellationClaimError as exc:
            sess.rollback()
            errors.append(f"{exc.code}: {exc}")
        except Exception as exc:  # noqa: BLE001
            sess.rollback()
            errors.append(f"{type(exc).__name__}: {exc}")
        finally:
            sess.close()

    ts = [threading.Thread(target=worker, args=(10 + i,)) for i in range(checkers)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()

    chk = Session()
    final = chk.get(CustomerZeroCancellationClaim, claim.claim_id)
    refunds = chk.scalar(select(func.count()).select_from(CustomerRefundAttempt))
    chk.close()
    engine.dispose()

    winners = sorted(set(approved_by))
    ok = True
    print(f"checkers={checkers} distinct_approved_by={winners} errors={errors}")
    print(f"final_status={final.status} final_approved_by={final.approved_by_user_id} refund_attempts={refunds}")
    if final.status != "approved":
        print("  !! FAIL: claim not approved"); ok = False
    if len(winners) != 1:
        print(f"  !! FAIL: expected exactly one approver, got {winners}"); ok = False
    if final.approved_by_user_id is None:
        print("  !! FAIL: no approver recorded"); ok = False
    if refunds != 0:
        print(f"  !! FAIL: approval must create NO refund attempt, got {refunds}"); ok = False
    print("ADMIN APPROVAL CONCURRENCY: single-approver row-lock guard held — PASS" if ok
          else "ADMIN APPROVAL CONCURRENCY: FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ZC_MIGRATION_TEST_POSTGRES_URL")
    if not target:
        print("Provide a disposable PostgreSQL URL (argv[1]).")
        raise SystemExit(2)
    raise SystemExit(run(target))
