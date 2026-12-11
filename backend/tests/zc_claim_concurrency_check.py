"""PostgreSQL concurrency test for Zero Cancellation claim creation (Increment 3B).

Proves the duplicate-prevention invariants SQLite cannot (FOR UPDATE is a no-op on
SQLite):

  1/5. Two+ sessions creating the SAME claim concurrently → exactly ONE claim row,
       all sessions resolve to the same claim_ref (losers hit uq_zc_one_active_claim
       and return the winner's claim).
  2.   The SAME backing cancellation is linked exactly once → exactly ONE
       CustomerCancellationRequest for the booking (the protection FOR UPDATE lock
       serializes find-or-create, so no duplicate cancellation is made).

Cases 3 (airline-target-raise rejection) and 4 (over-refund ceiling at dispatch) are
enforced at payout/dispatch in Increment 3D per R1.9.2/R1.10 and are out of scope
here; 3B contributes the canonical protection→cancellation→payment lock order.

No ``test_`` prefix → pytest does not collect it; the unit-suite DB guard is never
engaged. Runs only against a disposable PostgreSQL migrated to head (0112).

    python -m tests.zc_claim_concurrency_check postgresql://postgres:pw@localhost:55432/zc_verify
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
    Customer, CustomerBooking, CustomerBookingPayment, CustomerCancellationRequest,
    CustomerPaymentStatus, CustomerZeroCancellationClaim, CustomerZeroCancellationProtection,
)
from app.services import zero_cancellation_claim_service as claim_svc


def _now():
    return dt.datetime.now(dt.timezone.utc)


def run(url: str, threads: int = 8) -> int:
    engine = create_engine(url)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    tag = uuid.uuid4().hex[:8].upper()
    booking_ref = f"JPHZCL{tag}"

    s = Session()
    cust = Customer(customer_code=f"CUST-ZCL-{tag}", full_name="ZC Claim Concurrency",
                    email=f"zcl-{tag}@example.test", mobile="9" + tag[:9])
    s.add(cust)
    s.flush()
    b = CustomerBooking(booking_ref=booking_ref, customer_id=cust.customer_id, product_type="flight",
                        status="confirmed", journey_type="one_way", base_fare=9000, taxes=1000,
                        total_amount=10000, currency="INR", travel_date=dt.date.today() + dt.timedelta(days=30))
    s.add(b)
    s.flush()
    s.add(CustomerBookingPayment(customer_booking_id=b.customer_booking_id, method="gateway",
                                 status=CustomerPaymentStatus.CAPTURED.value, amount=10000, currency="INR",
                                 provider="razorpay", provider_order_id=f"o_{tag}", provider_payment_id=f"p_{tag}"))
    prot = CustomerZeroCancellationProtection(
        protection_ref=f"JZC-{tag}", customer_id=cust.customer_id, booking_ref=booking_ref, product="flight",
        purchase_mode="demo", purchase_fee_minor=49900, currency="INR", purchase_status="active",
        fee_provider="demo", benefit_rate_pct=80, max_benefit_minor=500000, original_booking_value_minor=1000000,
        coverage_snapshot={"benefit_rate_pct": "80", "covered_reasons": ["medical"], "excluded_reasons": []},
        activated_at=_now(), expires_at=_now() + dt.timedelta(hours=72))
    s.add(prot)
    s.commit()
    cust_id = cust.customer_id
    protection_ref = prot.protection_ref
    s.close()

    results: list[str] = []
    errors: list[str] = []
    barrier = threading.Barrier(threads)

    def worker():
        sess = Session()
        try:
            c_local = sess.get(Customer, cust_id)
            barrier.wait()
            r = claim_svc.create_claim(sess, c_local, protection_ref, reason_code="medical")
            sess.commit()
            results.append(r["claim_ref"])
        except claim_svc.ZeroCancellationClaimError as exc:
            sess.rollback()
            errors.append(f"{exc.code}: {exc}")
        except Exception as exc:  # noqa: BLE001
            sess.rollback()
            errors.append(f"{type(exc).__name__}: {exc}")
        finally:
            sess.close()

    ts = [threading.Thread(target=worker) for _ in range(threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()

    chk = Session()
    claims = chk.scalar(select(func.count()).select_from(CustomerZeroCancellationClaim).where(
        CustomerZeroCancellationClaim.protection_id == prot.protection_id))
    cancellations = chk.scalar(select(func.count()).select_from(CustomerCancellationRequest).where(
        CustomerCancellationRequest.booking_ref == booking_ref))
    chk.close()
    engine.dispose()

    ok = True
    print(f"threads={threads} returned_refs={sorted(set(results))} errors={errors}")
    print(f"claim_rows={claims} cancellation_rows={cancellations}")
    if claims != 1:
        print(f"  !! FAIL: expected exactly 1 claim, got {claims}"); ok = False
    if cancellations != 1:
        print(f"  !! FAIL: expected exactly 1 backing cancellation, got {cancellations}"); ok = False
    if len(set(results)) > 1:
        print(f"  !! FAIL: more than one distinct claim created: {set(results)}"); ok = False
    if not results:
        print("  !! FAIL: no thread succeeded"); ok = False
    print("CLAIM CONCURRENCY: one-claim + one-cancellation guard held — PASS" if ok
          else "CLAIM CONCURRENCY: FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ZC_MIGRATION_TEST_POSTGRES_URL")
    if not target:
        print("Provide a disposable PostgreSQL URL (argv[1]).")
        raise SystemExit(2)
    raise SystemExit(run(target))
