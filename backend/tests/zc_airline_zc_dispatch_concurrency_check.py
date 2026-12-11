"""PostgreSQL concurrency test — simultaneous AIRLINE refund dispatch and ZERO
CANCELLATION benefit dispatch against the SAME captured payment (Increment 3D).

Proves the shared captured-payment balance can never be consumed twice, under
real ``SELECT ... FOR UPDATE`` (SQLite cannot), in BOTH dispatch orderings and
under a concurrent race, and records the final payment / cancellation / claim /
refund-attempt states.

  Scenario C  — over-subscription is refused at reservation (airline reserved +
                ZC requested would exceed captured ⇒ ZC ``zc_headroom_exhausted``).
  Scenario A1 — airline dispatched first, then ZC: ZC is bounded to the remaining
                balance (refused when it would exceed) — no double consume.
  Scenario A2 — ZC dispatched first, then airline: both fit; total == captured.
  Scenario B  — both reserved then dispatched CONCURRENTLY (captured == airline +
                ZC): the payment-row lock serialises them; both succeed; the sum
                never exceeds captured; payment ends REFUNDED.

No real provider is called (a fake gateway returns REFUNDED). No ``test_`` prefix
⇒ pytest never collects it. Runs only against a disposable PostgreSQL at head:

    python -m tests.zc_airline_zc_dispatch_concurrency_check postgresql://postgres:pw@localhost:55442/zc_verify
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
from app.services import payments as payment_providers
from app.services import zero_cancellation_admin_service as admin_svc
from app.services import zero_cancellation_claim_service as claim_svc
from app.services.payments import base as P


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _force(attr, value):
    try:
        setattr(settings, attr, value)
    except Exception:  # noqa: BLE001
        object.__setattr__(settings, attr, value)


class _Admin:
    def __init__(self, uid, *perms):
        self.user_id = uid
        self.role = None
        self.merchant_role = None
        self.permissions = list(perms)


class _Gateway:
    def __init__(self):
        self.by_key = {}
        self.lock = threading.Lock()

    def refund(self, *, provider_payment_id, amount_minor, idempotency_key, notes=None):
        with self.lock:
            r = P.ProviderRefund(provider_refund_id=f"rfnd_{len(self.by_key)+1}", status=P.REFUNDED,
                                 provider_status="processed", amount_minor=amount_minor, currency="INR",
                                 raw={"id": "x"}, request_ref=idempotency_key,
                                 provider_payment_id=provider_payment_id)
            self.by_key[idempotency_key] = r
            return r

    def fetch_refund(self, *, provider_payment_id, provider_refund_id=None, idempotency_key=None):
        return self.by_key.get(idempotency_key)


def _seed(Session, tag, *, captured, airline_target, benefit):
    s = Session()
    cust = Customer(customer_code=f"CUST-AZ-{tag}", full_name="Airline+ZC",
                    email=f"az-{tag}@example.test", mobile="9" + tag[:9])
    s.add(cust)
    s.flush()
    bref = f"JPHAZ{tag}"
    b = CustomerBooking(booking_ref=bref, customer_id=cust.customer_id, product_type="flight",
                        status="confirmed", journey_type="one_way", base_fare=1, taxes=1,
                        total_amount=captured / 100, currency="INR",
                        travel_date=dt.date.today() + dt.timedelta(days=30))
    s.add(b)
    s.flush()
    s.add(CustomerBookingPayment(customer_booking_id=b.customer_booking_id, method="gateway",
                                 status=CustomerPaymentStatus.CAPTURED.value, amount=captured / 100,
                                 currency="INR", provider="razorpay",
                                 provider_order_id=f"o_{tag}", provider_payment_id=f"p_{tag}"))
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
                                      refund_amount=airline_target / 100)
    s.add(cxl)
    s.flush()
    claim = CustomerZeroCancellationClaim(
        claim_ref=f"JZCC-{tag}", protection_id=prot.protection_id, customer_id=cust.customer_id,
        cancellation_ref=cxl.cancellation_ref, status="approved", cancellation_reason="medical",
        covered_loss_minor=max(benefit, 1), requested_benefit_minor=benefit, benefit_minor=benefit,
        cap_minor=500000, currency="INR", reviewed_by_user_id=1, reviewed_at=_now(),
        approved_by_user_id=2, approved_at=_now(), evidence={"demo": False})
    s.add(claim)
    s.commit()
    out = (bref, cxl.cancellation_ref, claim.claim_ref,
           b.customer_booking_id, captured)
    s.close()
    return out


def _payment_refunded(chk, booking_id):
    pay = chk.scalar(select(CustomerBookingPayment).where(
        CustomerBookingPayment.customer_booking_id == booking_id))
    return str(getattr(pay.status, "value", pay.status))


def _succeeded_total(chk, booking_id):
    pay = chk.scalar(select(CustomerBookingPayment).where(
        CustomerBookingPayment.customer_booking_id == booking_id))
    return chk.scalar(select(func.coalesce(func.sum(CustomerRefundAttempt.amount_minor), 0)).where(
        CustomerRefundAttempt.payment_row_id == pay.customer_booking_payment_id,
        CustomerRefundAttempt.status == "succeeded")) or 0


def run(url: str) -> int:
    _force("refund_approval_threshold_minor", 0)
    claim_svc.calculate_benefit = lambda db, prot, cxl, reason_code=None: {
        "outcome": "valid", "reason": None, "currency": "INR", "covered_loss_minor": 500000,
        "gross_benefit_minor": 999999, "max_benefit_minor": 500000, "remaining_refundable_minor": None,
        "airline_committed_minor": None, "airline_outstanding_minor": None, "zc_headroom_minor": None,
        "final_benefit_minor": _run.benefit}
    engine = create_engine(url)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    gw = _Gateway()
    payment_providers.get_provider_named = lambda name: gw
    ok = True

    # ── Scenario C: over-subscription refused at reservation ────────────────
    _run.benefit = 240000
    tag = uuid.uuid4().hex[:8].upper()
    bref, cxl, claim_ref, bid, captured = _seed(Session, tag, captured=800000, airline_target=600000, benefit=240000)
    s = Session()
    svc.initiate_refund(s, cxl, _Admin(5, "refund.execute"), target_minor=600000)  # airline reserved (pending)
    s.commit()
    s.close()
    s = Session()
    try:
        admin_svc.initiate_payout(s, claim_ref, _Admin(5, "refund.execute"))
        cres = "RESERVED(!)"
    except svc.RefundError as exc:
        s.rollback()
        cres = exc.code
    finally:
        s.close()
    print(f"[C] over-subscription ZC reservation result = {cres}")
    if cres != "zc_headroom_exhausted":
        print("  !! FAIL: ZC should be refused (headroom)"); ok = False

    # ── Scenario A1: airline first, then ZC bounded by remaining ────────────
    _run.benefit = 240000
    tag = uuid.uuid4().hex[:8].upper()
    bref, cxl, claim_ref, bid, captured = _seed(Session, tag, captured=800000, airline_target=600000, benefit=240000)
    s = Session()
    a, _ = svc.initiate_refund(s, cxl, _Admin(5, "refund.execute"), target_minor=600000)
    s.commit()
    aid = a.refund_attempt_id
    s.close()
    s = Session()
    svc.authorize_refund(s, aid, _Admin(6, "refund.authorize"))   # airline 600k succeeded
    s.close()
    s = Session()
    try:
        admin_svc.initiate_payout(s, claim_ref, _Admin(5, "refund.execute"))
        a1res = "RESERVED(!)"
    except svc.RefundError as exc:
        s.rollback()
        a1res = exc.code
    finally:
        s.close()
    chk = Session()
    tot = _succeeded_total(chk, bid)
    chk.close()
    print(f"[A1] airline-first: ZC result={a1res} succeeded_total={tot}")
    if a1res not in ("exceeds_remaining", "zc_headroom_exhausted") or tot != 600000:
        print("  !! FAIL: ZC not bounded by remaining balance"); ok = False

    # ── Scenario A2: ZC first (benefit fits), then airline; total == captured ─
    _run.benefit = 200000
    tag = uuid.uuid4().hex[:8].upper()
    bref, cxl, claim_ref, bid, captured = _seed(Session, tag, captured=800000, airline_target=600000, benefit=200000)
    s = Session()
    z, _ = admin_svc.initiate_payout(s, claim_ref, _Admin(5, "refund.execute"))
    zid = z.refund_attempt_id
    s.close()
    s = Session()
    svc.authorize_refund(s, zid, _Admin(6, "refund.authorize"))   # ZC 200k succeeded
    s.close()
    s = Session()
    a, _ = svc.initiate_refund(s, cxl, _Admin(5, "refund.execute"), target_minor=600000)
    s.commit()
    aid = a.refund_attempt_id
    s.close()
    s = Session()
    svc.authorize_refund(s, aid, _Admin(6, "refund.authorize"))   # airline 600k succeeded
    s.close()
    chk = Session()
    tot = _succeeded_total(chk, bid)
    claim = chk.scalar(select(CustomerZeroCancellationClaim).where(CustomerZeroCancellationClaim.claim_ref == claim_ref))
    cxl_row = chk.scalar(select(CustomerCancellationRequest).where(CustomerCancellationRequest.cancellation_ref == cxl))
    pstat = _payment_refunded(chk, bid)
    chk.close()
    print(f"[A2] ZC-first: total={tot} claim={claim.status} cxl={cxl_row.status} payment={pstat}")
    if tot != 800000 or tot > captured:
        print("  !! FAIL: total != captured"); ok = False
    if claim.status != "benefit_paid" or cxl_row.status != "refunded" or pstat != CustomerPaymentStatus.REFUNDED.value:
        print("  !! FAIL: end states wrong"); ok = False

    # ── Scenario B: concurrent dispatch, captured == airline + ZC ───────────
    _run.benefit = 240000
    tag = uuid.uuid4().hex[:8].upper()
    bref, cxl, claim_ref, bid, captured = _seed(Session, tag, captured=840000, airline_target=600000, benefit=240000)
    s = Session()
    a, _ = svc.initiate_refund(s, cxl, _Admin(5, "refund.execute"), target_minor=600000)
    s.commit()
    aid = a.refund_attempt_id
    s.close()
    s = Session()
    z, _ = admin_svc.initiate_payout(s, claim_ref, _Admin(5, "refund.execute"))
    zid = z.refund_attempt_id
    s.close()

    results = {}
    barrier = threading.Barrier(2)

    def dispatch(kind, attempt_id):
        sess = Session()
        try:
            barrier.wait()
            _a, outcome = svc.authorize_refund(sess, attempt_id, _Admin(6, "refund.authorize"))
            results[kind] = outcome
        except Exception as exc:  # noqa: BLE001
            sess.rollback()
            results[kind] = f"{type(exc).__name__}:{getattr(exc,'code','')}"
        finally:
            sess.close()

    t1 = threading.Thread(target=dispatch, args=("airline", aid))
    t2 = threading.Thread(target=dispatch, args=("zc", zid))
    t1.start(); t2.start(); t1.join(); t2.join()

    chk = Session()
    tot = _succeeded_total(chk, bid)
    pstat = _payment_refunded(chk, bid)
    chk.close()
    engine.dispose()
    print(f"[B] concurrent dispatch results={results} succeeded_total={tot} captured={captured} payment={pstat}")
    if tot > captured:
        print("  !! FAIL: OVER-REFUND — balance consumed twice"); ok = False
    if results.get("airline") != "succeeded" or results.get("zc") != "succeeded":
        print("  !! FAIL: both dispatches should succeed within captured"); ok = False
    if tot != 840000 or pstat != CustomerPaymentStatus.REFUNDED.value:
        print("  !! FAIL: total should equal captured and payment REFUNDED"); ok = False

    print("AIRLINE+ZC DISPATCH CONCURRENCY: shared balance never consumed twice — PASS" if ok
          else "AIRLINE+ZC DISPATCH CONCURRENCY: FAILED")
    return 0 if ok else 1


_run = run  # attribute holder for the per-scenario benefit the patched recompute reads


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ZC_MIGRATION_TEST_POSTGRES_URL")
    if not target:
        print("Provide a disposable PostgreSQL URL (argv[1]).")
        raise SystemExit(2)
    raise SystemExit(run(target))
