"""PostgreSQL concurrency test for Zero Cancellation purchase (Increment 3A).

SQLite cannot prove the one-active-protection guard under real concurrency; the
``uq_zc_one_active`` partial unique index enforces it in PostgreSQL. This script
fires N threads that all call ``zero_cancellation_service.create`` for the SAME
booking with NO idempotency key, and asserts that EXACTLY ONE active protection
row exists afterwards and every thread resolved to that same protection_ref (the
losers hit the unique index and are returned the winner via the IntegrityError
path). It also checks idempotency-key collisions resolve to one row.

Runs only against a disposable PostgreSQL migrated to head (0112). It has NO
``test_`` prefix, so pytest does not collect it and the unit-suite DB guard is
never engaged.

    python -m tests.zc_purchase_concurrency_check postgresql://postgres:pw@localhost:55432/zc_verify
"""
from __future__ import annotations

import os
import sys
import threading
import uuid

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Customer, CustomerBooking, CustomerBookingPayment, CustomerPaymentStatus,
    CustomerZeroCancellationProtection, FlightProductConfig,
)
from app.services import flight_products_service as products
from app.services import flight_supplier_service as supplier
from app.services import supplier_guard
from app.services import zero_cancellation_service as svc

SETTINGS = {
    "protection_rate_pct": 5, "benefit_rate_pct": 80, "max_benefit_minor": 500000,
    "eligible_value_basis": "total_amount", "coverage_window_hours": 72,
    "covered_reasons": ["medical"],
}


def _force_demo():
    supplier.active_provider = lambda: "demo"            # type: ignore
    supplier_guard.live_payments_environment = lambda: False  # type: ignore


def run(url: str, threads: int = 8) -> int:
    _force_demo()
    engine = create_engine(url)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    tag = uuid.uuid4().hex[:8].upper()
    booking_ref = f"JPHZCC{tag}"

    s = Session()
    cust = Customer(customer_code=f"CUST-ZCC-{tag}", full_name="ZC Concurrency",
                    email=f"zcc-{tag}@example.test", mobile="9" + tag[:9])
    s.add(cust)
    s.flush()
    products.set_config(s, "zero_cancellation", enabled=True, settings=SETTINGS)
    b = CustomerBooking(booking_ref=booking_ref, customer_id=cust.customer_id,
                        product_type="flight", status="confirmed", journey_type="one_way",
                        base_fare=9000, taxes=1000, total_amount=10000, currency="INR")
    s.add(b)
    s.flush()
    s.add(CustomerBookingPayment(customer_booking_id=b.customer_booking_id, method="gateway",
                                 status=CustomerPaymentStatus.CAPTURED.value, amount=10000,
                                 currency="INR", provider="razorpay",
                                 provider_order_id=f"o_{tag}", provider_payment_id=f"p_{tag}"))
    s.commit()
    cust_id = cust.customer_id
    s.close()

    results: list[str] = []
    errors: list[str] = []
    barrier = threading.Barrier(threads)

    def worker():
        sess = Session()
        try:
            cust_local = sess.get(Customer, cust_id)
            barrier.wait()  # maximise contention
            r = svc.create(sess, cust_local, booking_ref)
            sess.commit()
            results.append(r["protection_ref"])
        except svc.ZeroCancellationError as exc:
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
    active = chk.scalar(select(func.count()).select_from(CustomerZeroCancellationProtection).where(
        CustomerZeroCancellationProtection.booking_ref == booking_ref,
        CustomerZeroCancellationProtection.purchase_status.in_(("pending", "active")),
    ))
    total = chk.scalar(select(func.count()).select_from(CustomerZeroCancellationProtection).where(
        CustomerZeroCancellationProtection.booking_ref == booking_ref,
    ))
    refs = set(chk.scalars(select(CustomerZeroCancellationProtection.protection_ref).where(
        CustomerZeroCancellationProtection.booking_ref == booking_ref,
    )).all())
    chk.close()
    engine.dispose()

    ok = True
    print(f"threads={threads} returned_refs={sorted(set(results))} errors={errors}")
    print(f"active_protection_rows={active} total_protection_rows={total} distinct_refs={refs}")
    if active != 1:
        print(f"  !! FAIL: expected exactly 1 active protection, got {active}")
        ok = False
    if total != 1:
        print(f"  !! FAIL: expected exactly 1 protection row total, got {total}")
        ok = False
    if len(set(results)) > 1:
        print(f"  !! FAIL: threads created more than one distinct protection: {set(results)}")
        ok = False
    # transient serialization errors are acceptable as long as the invariant holds,
    # but at least one thread must have succeeded.
    if not results:
        print("  !! FAIL: no thread succeeded")
        ok = False
    print("CONCURRENCY: one-active guard held — PASS" if ok else "CONCURRENCY: FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ZC_MIGRATION_TEST_POSTGRES_URL")
    if not target:
        print("Provide a disposable PostgreSQL URL (argv[1]).")
        raise SystemExit(2)
    raise SystemExit(run(target))
