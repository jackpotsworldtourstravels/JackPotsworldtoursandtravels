"""Zero Cancellation — Product C, Increment 3C: ADMIN claim review & approval.

NO REAL SUPPLIER, PROVIDER OR PAYMENT IS EVER CALLED, AND NO REFUND ATTEMPT IS
EVER CREATED. SQLite in memory. These tests pin the admin-side maker-checker
state machine, RBAC (real ``has_permission`` semantics — refund.execute vs
refund.authorize), the stale-benefit guard, financial-safety invariants and the
append-only decision history. Concurrency under real row locks is proved on
PostgreSQL in tests/zc_admin_review_concurrency_check.py (SQLite's FOR UPDATE is
a no-op).
"""
from __future__ import annotations

import datetime as dt
import decimal
import inspect
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    Base,
    Customer,
    CustomerBooking,
    CustomerBookingPayment,
    CustomerCancellationRequest,
    CustomerHotelBooking,
    CustomerHotelBookingPayment,
    CustomerPackageBooking,
    CustomerPackageBookingPayment,
    CustomerPaymentStatus,
    CustomerRefundAttempt,
    CustomerZeroCancellationClaim,
    CustomerZeroCancellationProtection,
)
from app.services import zero_cancellation_admin_service as admin_svc
from app.services import zero_cancellation_claim_service as claim_svc
from app.services.zero_cancellation_claim_service import ZeroCancellationClaimError
from tests.conftest import _next_id


def _tables():
    return [
        Customer.__table__,
        CustomerBooking.__table__, CustomerBookingPayment.__table__,
        CustomerHotelBooking.__table__, CustomerHotelBookingPayment.__table__,
        CustomerPackageBooking.__table__, CustomerPackageBookingPayment.__table__,
        CustomerCancellationRequest.__table__, CustomerRefundAttempt.__table__,
        CustomerZeroCancellationProtection.__table__, CustomerZeroCancellationClaim.__table__,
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


@pytest.fixture()
def customer(db):
    c = Customer(customer_id=_next_id(), customer_code=f"CUST-ZCA-{_next_id()}",
                 full_name="ZC Admin", email=f"zca{_next_id()}@example.test", mobile="9000000444")
    db.add(c)
    db.flush()
    return c


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _admin(user_id, perms=()):
    """A real-RBAC-compatible actor: role=None so only explicit ``permissions``
    grants apply (effective_permissions folds in role defaults, which are empty
    for role None)."""
    return SimpleNamespace(user_id=user_id, role=None, merchant_role=None, permissions=list(perms))


EXECUTE = ("refund.execute",)
AUTHORIZE = ("refund.authorize",)


def _protection(db, customer, *, mode="live", status="active", currency="INR",
                booking_ref="JPH-ZCA-1", benefit_rate=80, max_benefit=500000, expires_in_hours=72):
    p = CustomerZeroCancellationProtection(
        protection_id=_next_id(), protection_ref=f"JZC-{_next_id():06d}",
        customer_id=customer.customer_id, booking_ref=booking_ref, product="flight",
        purchase_mode=mode, purchase_fee_minor=49900, currency=currency, purchase_status=status,
        fee_provider=mode, benefit_rate_pct=decimal.Decimal(str(benefit_rate)),
        max_benefit_minor=max_benefit, original_booking_value_minor=1000000,
        coverage_snapshot={"benefit_rate_pct": str(benefit_rate),
                           "covered_reasons": ["medical", "bereavement"], "excluded_reasons": []},
        activated_at=_now(), expires_at=_now() + dt.timedelta(hours=expires_in_hours))
    db.add(p)
    db.flush()
    return p


def _cancellation(db, customer, protection, *, status="approved",
                  refund_amount=decimal.Decimal("7000.00"), ref=None):
    c = CustomerCancellationRequest(
        cancellation_id=_next_id(), cancellation_ref=ref or f"CXL-{_next_id():06d}",
        customer_id=customer.customer_id, product="flight", booking_ref=protection.booking_ref,
        status=status, refund_amount=refund_amount)
    db.add(c)
    db.flush()
    return c


def _claim(db, customer, protection, cancellation, *, status="pending_review",
           covered_loss=300000, benefit=240000, reason="medical", reviewed_by=None, currency="INR"):
    c = CustomerZeroCancellationClaim(
        claim_id=_next_id(), claim_ref=f"JZCC-{_next_id():06d}",
        protection_id=protection.protection_id, customer_id=customer.customer_id,
        cancellation_ref=cancellation.cancellation_ref, status=status,
        cancellation_reason=reason, covered_loss_minor=covered_loss,
        requested_benefit_minor=benefit, benefit_minor=benefit, cap_minor=500000,
        currency=currency, reviewed_by_user_id=reviewed_by,
        evidence={"demo": protection.purchase_mode == "demo"})
    db.add(c)
    db.flush()
    return c


def _patch_valid(monkeypatch, *, covered=300000, benefit=240000):
    """Force calculate_benefit to a deterministic 'valid' outcome (a live claim is
    otherwise 'inconclusive' — no supplier charge exists in the codebase)."""
    def _calc(db, prot, cxl, reason_code=None):
        return {"outcome": "valid", "reason": None, "currency": prot.currency or "INR",
                "covered_loss_minor": covered, "gross_benefit_minor": benefit,
                "max_benefit_minor": int(prot.max_benefit_minor or 0),
                "remaining_refundable_minor": 1000000, "airline_committed_minor": 0,
                "airline_outstanding_minor": 700000, "zc_headroom_minor": 300000,
                "final_benefit_minor": benefit}
    monkeypatch.setattr(claim_svc, "calculate_benefit", _calc)


def _full(db, customer, *, mode="live", status="pending_review", reviewed_by=None, benefit=240000):
    prot = _protection(db, customer, mode=mode)
    cxl = _cancellation(db, customer, prot)
    claim = _claim(db, customer, prot, cxl, status=status, reviewed_by=reviewed_by, benefit=benefit)
    db.commit()
    return prot, cxl, claim


# ═══ RBAC / authorization ════════════════════════════════════════════════════
def test_submit_requires_refund_execute(db, customer):
    _prot, _cxl, claim = _full(db, customer)
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.submit_for_review(db, claim.claim_ref, _admin(1, perms=()))   # no perm
    assert e.value.code == "forbidden" and e.value.http_status == 403


def test_approve_requires_refund_authorize(db, customer):
    _prot, _cxl, claim = _full(db, customer, reviewed_by=1)
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.approve_claim(db, claim.claim_ref, _admin(2, perms=EXECUTE))   # execute != authorize
    assert e.value.code == "forbidden" and e.value.http_status == 403


def test_reject_requires_a_refund_permission(db, customer):
    _prot, _cxl, claim = _full(db, customer)
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.reject_claim(db, claim.claim_ref, _admin(1, perms=()), reason="x")
    assert e.value.code == "forbidden"


def test_execute_can_submit_authorize_cannot(db, customer, monkeypatch):
    """Exact permission semantics: refund.execute is the maker code; a pure
    refund.authorize holder cannot submit for review."""
    _patch_valid(monkeypatch)
    _prot, _cxl, claim = _full(db, customer)
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.submit_for_review(db, claim.claim_ref, _admin(9, perms=AUTHORIZE))
    assert e.value.code == "forbidden"
    out = admin_svc.submit_for_review(db, claim.claim_ref, _admin(1, perms=EXECUTE))
    assert out.status == "pending_review" and out.reviewed_by_user_id == 1


# ═══ Reviewer submission (maker) ═════════════════════════════════════════════
def test_submit_records_reviewer_and_timestamp_and_benefit(db, customer, monkeypatch):
    _patch_valid(monkeypatch, covered=300000, benefit=240000)
    _prot, _cxl, claim = _full(db, customer, benefit=0)   # stored 0 → refreshed on review
    out = admin_svc.submit_for_review(db, claim.claim_ref, _admin(1, perms=EXECUTE))
    assert out.status == "pending_review"
    assert out.reviewed_by_user_id == 1
    assert out.reviewed_at is not None
    assert out.benefit_minor == 240000                    # recomputed, not the stored 0
    assert out.covered_loss_minor == 300000
    decisions = (out.evidence or {}).get("decisions")
    assert decisions and decisions[-1]["action"] == "submit_review" and decisions[-1]["actor_id"] == 1


def test_submit_demo_claim_wrong_state(db, customer):
    prot = _protection(db, customer, mode="demo")
    cxl = _cancellation(db, customer, prot)
    claim = _claim(db, customer, prot, cxl, status="demo_confirmed")
    db.commit()
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.submit_for_review(db, claim.claim_ref, _admin(1, perms=EXECUTE))
    assert e.value.code == "wrong_state"


def test_submit_live_inconclusive_is_refused(db, customer):
    """Real engine: a live claim's covered loss is unavailable → inconclusive →
    the claim is NOT eligible for review (never auto-approved against an unknown base)."""
    prot = _protection(db, customer, mode="live")
    # booking + captured payment so calculate_benefit reaches the live branch
    b = CustomerBooking(customer_booking_id=_next_id(), booking_ref=prot.booking_ref,
                        customer_id=customer.customer_id, product_type="flight", status="confirmed",
                        journey_type="one_way", base_fare=decimal.Decimal("9000"),
                        taxes=decimal.Decimal("1000"), total_amount=decimal.Decimal("10000"),
                        currency="INR", travel_date=dt.date.today() + dt.timedelta(days=30))
    db.add(b)
    db.flush()
    db.add(CustomerBookingPayment(customer_booking_payment_id=_next_id(),
                                  customer_booking_id=b.customer_booking_id, method="gateway",
                                  status=CustomerPaymentStatus.CAPTURED.value,
                                  amount=decimal.Decimal("10000"), currency="INR", provider="razorpay",
                                  provider_order_id=f"o_{_next_id()}", provider_payment_id=f"p_{_next_id()}"))
    cxl = _cancellation(db, customer, prot)
    claim = _claim(db, customer, prot, cxl, status="pending_review", benefit=0)
    db.commit()
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.submit_for_review(db, claim.claim_ref, _admin(1, perms=EXECUTE))
    assert e.value.code == "ineligible"


# ═══ Approval (checker) + maker-checker ══════════════════════════════════════
def test_different_person_approval_success(db, customer, monkeypatch):
    _patch_valid(monkeypatch)
    _prot, _cxl, claim = _full(db, customer, reviewed_by=1)
    out = admin_svc.approve_claim(db, claim.claim_ref, _admin(2, perms=AUTHORIZE))
    assert out.status == "approved"
    assert out.approved_by_user_id == 2
    assert out.approved_at is not None
    decisions = (out.evidence or {}).get("decisions")
    assert decisions[-1]["action"] == "approve" and decisions[-1]["actor_id"] == 2


def test_same_person_cannot_approve(db, customer, monkeypatch):
    _patch_valid(monkeypatch)
    _prot, _cxl, claim = _full(db, customer, reviewed_by=1)
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.approve_claim(db, claim.claim_ref, _admin(1, perms=AUTHORIZE))   # reviewer == approver
    assert e.value.code == "self_approval" and e.value.http_status == 403


def test_approve_requires_a_recorded_reviewer(db, customer, monkeypatch):
    _patch_valid(monkeypatch)
    _prot, _cxl, claim = _full(db, customer, reviewed_by=None)   # never reviewed
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.approve_claim(db, claim.claim_ref, _admin(2, perms=AUTHORIZE))
    assert e.value.code == "review_required"


def test_submit_then_approve_full_maker_checker(db, customer, monkeypatch):
    _patch_valid(monkeypatch)
    _prot, _cxl, claim = _full(db, customer, benefit=0)
    admin_svc.submit_for_review(db, claim.claim_ref, _admin(1, perms=EXECUTE))
    out = admin_svc.approve_claim(db, claim.claim_ref, _admin(2, perms=AUTHORIZE))
    assert out.status == "approved" and out.reviewed_by_user_id == 1 and out.approved_by_user_id == 2


def test_approve_wrong_state(db, customer, monkeypatch):
    _patch_valid(monkeypatch)
    _prot, _cxl, claim = _full(db, customer, status="detected", reviewed_by=1)
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.approve_claim(db, claim.claim_ref, _admin(2, perms=AUTHORIZE))
    assert e.value.code == "wrong_state"


def test_duplicate_approval_is_idempotent(db, customer, monkeypatch):
    _patch_valid(monkeypatch)
    prot = _protection(db, customer, mode="live")
    cxl = _cancellation(db, customer, prot)
    claim = _claim(db, customer, prot, cxl, status="approved", reviewed_by=1)
    claim.approved_by_user_id = 2
    db.commit()
    out = admin_svc.approve_claim(db, claim.claim_ref, _admin(2, perms=AUTHORIZE))
    assert out.status == "approved" and out.approved_by_user_id == 2


# ═══ Stale-benefit / changed-amount guard ════════════════════════════════════
def test_stale_benefit_blocks_approval(db, customer, monkeypatch):
    _patch_valid(monkeypatch, benefit=240000)
    _prot, _cxl, claim = _full(db, customer, benefit=0)
    admin_svc.submit_for_review(db, claim.claim_ref, _admin(1, perms=EXECUTE))   # locks in 240000
    _patch_valid(monkeypatch, benefit=200000)                                    # recompute now differs
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.approve_claim(db, claim.claim_ref, _admin(2, perms=AUTHORIZE))
    assert e.value.code == "benefit_changed"
    assert admin_svc.get_claim(db, claim.claim_ref).status == "pending_review"   # not approved


def test_changed_cancellation_refund_amount_blocks_approval(db, customer, monkeypatch):
    """The benefit depends on the cancellation refund amount; if it moves between
    review and approval, the stale figure is not silently approved."""
    prot = _protection(db, customer, mode="live")
    cxl = _cancellation(db, customer, prot, refund_amount=decimal.Decimal("7000.00"))
    claim = _claim(db, customer, prot, cxl, status="pending_review", benefit=0)
    db.commit()

    def _calc(db_, prot_, cxl_, reason_code=None):
        # headroom shrinks as the airline reserves more → benefit falls
        reserved = int(decimal.Decimal(str(cxl_.refund_amount)) * 100)
        benefit = max(1000000 - reserved, 0)
        return {"outcome": "valid", "reason": None, "currency": "INR",
                "covered_loss_minor": 300000, "gross_benefit_minor": 300000,
                "max_benefit_minor": 500000, "remaining_refundable_minor": 1000000,
                "airline_committed_minor": 0, "airline_outstanding_minor": reserved,
                "zc_headroom_minor": benefit, "final_benefit_minor": min(benefit, 300000)}
    monkeypatch.setattr(claim_svc, "calculate_benefit", _calc)

    admin_svc.submit_for_review(db, claim.claim_ref, _admin(1, perms=EXECUTE))   # benefit at 7000 reserve
    cxl.refund_amount = decimal.Decimal("9000.00")                               # airline raises its slice
    db.commit()
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.approve_claim(db, claim.claim_ref, _admin(2, perms=AUTHORIZE))
    assert e.value.code == "benefit_changed"


# ═══ Rejection ═══════════════════════════════════════════════════════════════
def test_reject_with_reason(db, customer):
    _prot, _cxl, claim = _full(db, customer)
    out = admin_svc.reject_claim(db, claim.claim_ref, _admin(1, perms=EXECUTE), reason="Evidence insufficient")
    assert out.status == "rejected" and out.rejection_reason == "Evidence insufficient"
    decisions = (out.evidence or {}).get("decisions")
    assert decisions[-1]["action"] == "reject" and decisions[-1]["reason"] == "Evidence insufficient"


def test_reject_without_reason(db, customer):
    _prot, _cxl, claim = _full(db, customer)
    with pytest.raises(ZeroCancellationClaimError) as e:
        admin_svc.reject_claim(db, claim.claim_ref, _admin(1, perms=AUTHORIZE), reason="   ")
    assert e.value.code == "reason_required"


def test_reject_is_idempotent(db, customer):
    prot = _protection(db, customer, mode="live")
    cxl = _cancellation(db, customer, prot)
    claim = _claim(db, customer, prot, cxl, status="rejected")
    db.commit()
    out = admin_svc.reject_claim(db, claim.claim_ref, _admin(1, perms=EXECUTE), reason="again")
    assert out.status == "rejected"


def test_reject_refused_in_payout_pipeline(db, customer):
    for st in ("benefit_pending", "benefit_processing", "benefit_paid"):
        prot = _protection(db, customer, mode="live", booking_ref=f"JPH-{st}")
        cxl = _cancellation(db, customer, prot)
        claim = _claim(db, customer, prot, cxl, status=st)
        db.commit()
        with pytest.raises(ZeroCancellationClaimError) as e:
            admin_svc.reject_claim(db, claim.claim_ref, _admin(1, perms=EXECUTE), reason="too late")
        assert e.value.code == "wrong_state"


# ═══ Validation gates ════════════════════════════════════════════════════════
def test_validate_demo_ineligible(db, customer):
    prot = _protection(db, customer, mode="demo")
    cxl = _cancellation(db, customer, prot)
    claim = _claim(db, customer, prot, cxl, status="demo_confirmed")
    db.commit()
    v = admin_svc.validate_claim(db, claim)
    assert v["eligible"] is False and any("Demo" in r for r in v["reasons"])


def test_validate_expired_protection_ineligible(db, customer, monkeypatch):
    _patch_valid(monkeypatch)
    prot = _protection(db, customer, mode="live", expires_in_hours=-1)   # already past
    cxl = _cancellation(db, customer, prot)
    claim = _claim(db, customer, prot, cxl, status="pending_review")
    db.commit()
    v = admin_svc.validate_claim(db, claim)
    assert v["eligible"] is False
    assert any("not active" in r.lower() or "expired" in r.lower() for r in v["reasons"])


def test_validate_currency_mismatch_ineligible(db, customer, monkeypatch):
    _patch_valid(monkeypatch)
    prot = _protection(db, customer, mode="live", currency="USD")
    cxl = _cancellation(db, customer, prot)
    claim = _claim(db, customer, prot, cxl, status="pending_review", currency="INR")
    db.commit()
    v = admin_svc.validate_claim(db, claim)
    assert v["eligible"] is False and any("currenc" in r.lower() for r in v["reasons"])


def test_validate_missing_cancellation(db, customer, monkeypatch):
    _patch_valid(monkeypatch)
    prot = _protection(db, customer, mode="live")
    cxl = _cancellation(db, customer, prot)
    claim = _claim(db, customer, prot, cxl, status="pending_review")
    db.flush()
    db.delete(cxl)   # orphan the claim's backing cancellation (FK off on SQLite harness)
    db.commit()
    v = admin_svc.validate_claim(db, claim)
    assert v["eligible"] is False and any("cancellation" in r.lower() for r in v["reasons"])


# ═══ Queries ═════════════════════════════════════════════════════════════════
def test_list_and_filter(db, customer, monkeypatch):
    prot = _protection(db, customer, mode="live")
    cxl = _cancellation(db, customer, prot)
    c1 = _claim(db, customer, prot, cxl, status="pending_review")
    prot2 = _protection(db, customer, mode="live", booking_ref="JPH-ZCA-2")
    cxl2 = _cancellation(db, customer, prot2)
    _claim(db, customer, prot2, cxl2, status="rejected")
    db.commit()
    items, total = admin_svc.list_claims(db, customer_id=customer.customer_id, status="pending_review")
    assert total == 1 and items[0]["claim_ref"] == c1.claim_ref
    all_items, all_total = admin_svc.list_claims(db, customer_id=customer.customer_id)
    assert all_total == 2


def test_detail_includes_recompute_and_decisions(db, customer, monkeypatch):
    _patch_valid(monkeypatch)
    _prot, _cxl, claim = _full(db, customer, reviewed_by=1)
    admin_svc.approve_claim(db, claim.claim_ref, _admin(2, perms=AUTHORIZE))
    detail = admin_svc.get_claim_detail(db, claim.claim_ref)
    assert detail is not None
    assert detail["status"] == "approved"
    assert detail["validation"]["recomputed_benefit_minor"] == 240000
    assert detail["protection"] is not None
    assert detail["decisions"][-1]["action"] == "approve"
    assert detail["refund_attempts"] == []                 # no payout in 3C


def test_detail_and_history_missing(db):
    assert admin_svc.get_claim_detail(db, "NOPE") is None
    with pytest.raises(ZeroCancellationClaimError):
        admin_svc.claim_history(db, "NOPE")


def test_history_shows_append_only_decisions(db, customer, monkeypatch):
    _patch_valid(monkeypatch)
    _prot, _cxl, claim = _full(db, customer, benefit=0)
    admin_svc.submit_for_review(db, claim.claim_ref, _admin(1, perms=EXECUTE))
    admin_svc.approve_claim(db, claim.claim_ref, _admin(2, perms=AUTHORIZE))
    hist = admin_svc.claim_history(db, claim.claim_ref)
    actions = [d["action"] for d in hist["decisions"]]
    assert actions == ["submit_review", "approve"]         # ordered, append-only
    assert hist["refund_attempts"] == []


# ═══ Financial safety ════════════════════════════════════════════════════════
def test_approval_creates_no_refund_attempt(db, customer, monkeypatch):
    _patch_valid(monkeypatch)
    _prot, _cxl, claim = _full(db, customer, reviewed_by=1)
    admin_svc.approve_claim(db, claim.claim_ref, _admin(2, perms=AUTHORIZE))
    assert db.scalar(select(func.count()).select_from(CustomerRefundAttempt)) == 0
    c = admin_svc.get_claim(db, claim.claim_ref)
    assert c.refund_initiated_at is None and c.paid_at is None   # approval is not a payout


def test_review_service_never_moves_money_directly():
    """The admin service never moves money ITSELF: any payout rides the shared
    refund maker-checker (Increment 3D's initiate_payout delegates to
    customer_refund_service.initiate_zero_cancellation_benefit_refund). It still
    never constructs a refund attempt, never dispatches, never calls a provider,
    and never authorises a refund on its own."""
    src = inspect.getsource(admin_svc)
    assert "CustomerRefundAttempt(" not in src              # never constructs a refund attempt
    assert "refund_svc.dispatch_attempt" not in src         # never dispatches money itself
    assert "refund_svc.authorize_refund" not in src         # the checker release is the refunds router's job
    assert ".refund(" not in src                            # never calls a payment provider
    assert "apply_provider_refund" not in src               # never records a provider refund
    # The ONLY money path is delegation to the shared refund maker-checker.
    assert "refund_svc.initiate_zero_cancellation_benefit_refund" in src
