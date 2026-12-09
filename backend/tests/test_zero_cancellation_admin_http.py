"""Admin Zero Cancellation claim endpoints over HTTP — /api/admin/zero-cancellation-claims.

RBAC (require_b2c_access + refund.view/execute/authorize), maker-checker across
two authenticated admins, authenticated-actor identity (never a body-supplied id),
and the immutable-audit CALL for each write. Isolated SQLite + TestClient through
the genuine auth/RBAC path; no network, no real DB. ``record_independently`` is
captured (it otherwise commits on its own real-engine session); the append-only /
owner-proof DB guarantee itself is migration 0095, not an app-writable path.
"""
from __future__ import annotations

import datetime as dt
import os
import tempfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, MetaData, create_engine
from sqlalchemy.orm import sessionmaker

from app.auth.rbac import P
from app.auth.security import create_access_token
from app.database.session import get_db
from app.models_customer import (
    Customer,
    CustomerBooking,
    CustomerBookingPayment,
    CustomerCancellationRequest,
    CustomerRefundAttempt,
    CustomerZeroCancellationClaim,
    CustomerZeroCancellationProtection,
)
from app.models_v2 import User, UserRole, UserStatus
from app.routers import admin_zero_cancellation_claims as rtr
from app.services import customer_admin_audit_service as b2c_audit
from app.services import zero_cancellation_claim_service as claim_svc
from tests._v2_harness import _sqlite_default

BASE = "/api/admin/zero-cancellation-claims"
_MODELS = (Customer, CustomerBooking, CustomerBookingPayment, CustomerCancellationRequest,
           CustomerRefundAttempt, CustomerZeroCancellationProtection, CustomerZeroCancellationClaim, User)
_N = {"n": 70000}


def _id():
    _N["n"] += 1
    return _N["n"]


class Env:
    def __init__(self, engine):
        self.Session = sessionmaker(bind=engine, expire_on_commit=False)
        app = FastAPI()
        app.include_router(rtr.router)
        app.dependency_overrides[get_db] = self._db
        self.client = TestClient(app, raise_server_exceptions=False)

    def _db(self):
        s = self.Session()
        try:
            yield s
        finally:
            s.close()

    def db(self):
        return self.Session()


@pytest.fixture()
def audit_log(monkeypatch):
    events = []
    monkeypatch.setattr(b2c_audit, "record_independently",
                        lambda **kw: events.append(kw))
    return events


@pytest.fixture()
def valid_benefit(monkeypatch):
    monkeypatch.setattr(claim_svc, "calculate_benefit", lambda db, prot, cxl, reason_code=None: {
        "outcome": "valid", "reason": None, "currency": "INR", "covered_loss_minor": 300000,
        "gross_benefit_minor": 240000, "max_benefit_minor": 500000, "remaining_refundable_minor": 1000000,
        "airline_committed_minor": 0, "airline_outstanding_minor": 700000, "zc_headroom_minor": 300000,
        "final_benefit_minor": 240000})


@pytest.fixture()
def env(audit_log):
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    md = MetaData()
    for model in _MODELS:
        t = model.__table__.to_metadata(md)
        for con in list(t.constraints):
            if isinstance(con, (ForeignKeyConstraint, CheckConstraint)):
                t.constraints.discard(con)
        for idx in list(t.indexes):
            t.indexes.discard(idx)
        for col in t.columns:
            col.foreign_keys.clear()
            col.server_default = _sqlite_default(col)
            if not col.primary_key:
                col.nullable = True
        t.create(engine)
    e = Env(engine)
    yield e
    engine.dispose()
    try:
        os.unlink(path)
    except OSError:
        pass


def _user(env, *perms):
    # MANAGER carries NO refund.* role defaults, so require(refund.*) is decided
    # purely by the EXPLICIT grants under test (ADMIN would grant view/execute for
    # free and defeat the negative RBAC cases). require_b2c_access is role-agnostic.
    db = env.db()
    u = User(user_id=_id(), full_name="Desk", email=f"d{_N['n']}@tt-qa.com", password_hash="x",
             role=UserRole.MANAGER, status=UserStatus.ACTIVE, permissions=list(perms),
             created_at=dt.datetime.now(dt.timezone.utc))
    db.add(u)
    db.commit()
    return {"Authorization": f"Bearer {create_access_token(u.user_id)}"}, u.user_id


VIEW = (P.REFUND_VIEW, P.B2C_REFUNDS_VIEW)
MAKER = (P.REFUND_EXECUTE, P.B2C_REFUNDS_VIEW)
CHECKER = (P.REFUND_AUTHORIZE, P.B2C_REFUNDS_VIEW)


def _seed_claim(env, *, status="pending_review", reviewed_by=None):
    db = env.db()
    cid = _id()
    db.add(Customer(customer_id=cid, customer_code=f"C{cid}", full_name="Trav",
                    email=f"t{cid}@x.test", mobile="9000000000"))
    bref = f"JPB{cid}"
    db.add(CustomerBooking(customer_booking_id=_id(), booking_ref=bref, customer_id=cid,
                           product_type="flight", status="confirmed", journey_type="one_way",
                           base_fare=9000, taxes=1000, total_amount=10000, currency="INR",
                           travel_date=dt.date.today() + dt.timedelta(days=30)))
    pid = _id()
    db.add(CustomerZeroCancellationProtection(
        protection_id=pid, protection_ref=f"JZC{pid}", customer_id=cid, booking_ref=bref,
        product="flight", purchase_mode="live", purchase_fee_minor=49900, currency="INR",
        purchase_status="active", benefit_rate_pct=80, max_benefit_minor=500000,
        coverage_snapshot={"covered_reasons": ["medical"], "excluded_reasons": []},
        activated_at=dt.datetime.now(dt.timezone.utc),
        expires_at=dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=72)))
    cxl = f"CXL{cid}"
    db.add(CustomerCancellationRequest(cancellation_id=_id(), cancellation_ref=cxl, customer_id=cid,
                                       product="flight", booking_ref=bref, status="approved", refund_amount=7000))
    ref = f"JZCC{cid}"
    db.add(CustomerZeroCancellationClaim(
        claim_id=_id(), claim_ref=ref, protection_id=pid, customer_id=cid, cancellation_ref=cxl,
        status=status, cancellation_reason="medical", covered_loss_minor=300000,
        requested_benefit_minor=240000, benefit_minor=240000, cap_minor=500000, currency="INR",
        reviewed_by_user_id=reviewed_by, evidence={"demo": False}))
    db.commit()
    return ref


# ═══ RBAC gates ══════════════════════════════════════════════════════════════
def test_list_requires_b2c_access(env):
    hdr, _ = _user(env, P.REFUND_VIEW)   # capability but NO b2c scope
    assert env.client.get(BASE, headers=hdr).status_code == 403


def test_list_requires_refund_view(env):
    hdr, _ = _user(env, P.B2C_REFUNDS_VIEW)   # b2c access but no refund.view
    assert env.client.get(BASE, headers=hdr).status_code == 403


def test_list_ok_with_view(env):
    hdr, _ = _user(env, *VIEW)
    r = env.client.get(BASE, headers=hdr)
    assert r.status_code == 200 and r.json()["total"] == 0


def test_submit_requires_execute(env):
    ref = _seed_claim(env)
    hdr, _ = _user(env, *VIEW)   # view only
    assert env.client.post(f"{BASE}/{ref}/submit-review", headers=hdr).status_code == 403


def test_approve_requires_authorize(env):
    ref = _seed_claim(env, reviewed_by=1)
    hdr, _ = _user(env, *MAKER)   # execute, not authorize
    assert env.client.post(f"{BASE}/{ref}/approve", headers=hdr).status_code == 403


def test_reverse_requires_authorize(env):
    ref = _seed_claim(env, status="approved", reviewed_by=1)
    hdr, _ = _user(env, *MAKER)
    assert env.client.post(f"{BASE}/{ref}/reverse", headers=hdr, json={"reason": "x"}).status_code == 403


def test_payout_requires_execute(env):
    ref = _seed_claim(env, status="approved", reviewed_by=1)
    hdr, _ = _user(env, *CHECKER)   # authorize, not execute
    assert env.client.post(f"{BASE}/{ref}/payout", headers=hdr).status_code == 403


# ═══ Maker-checker + authenticated actor identity + audit ════════════════════
def test_submit_then_approve_distinct_admins(env, valid_benefit, audit_log):
    ref = _seed_claim(env)
    maker_hdr, maker_id = _user(env, *MAKER)
    checker_hdr, checker_id = _user(env, *CHECKER)

    r1 = env.client.post(f"{BASE}/{ref}/submit-review", headers=maker_hdr)
    assert r1.status_code == 200 and r1.json()["status"] == "pending_review"

    # Checker approves — a DIFFERENT authenticated admin. A body-supplied actor_id
    # is ignored: identity comes only from the token.
    r2 = env.client.post(f"{BASE}/{ref}/approve", headers=checker_hdr, json={"actor_id": 999999})
    assert r2.status_code == 200 and r2.json()["status"] == "approved"

    db = env.db()
    claim = db.query(CustomerZeroCancellationClaim).filter_by(claim_ref=ref).one()
    assert claim.reviewed_by_user_id == maker_id        # from the maker's token
    assert claim.approved_by_user_id == checker_id       # from the checker's token, not 999999
    actions = [(e["action"], e["outcome"].value if hasattr(e["outcome"], "value") else e["outcome"])
               for e in audit_log]
    assert ("zero_cancellation_claim.submit_review", "success") in [(a, str(o).lower().split(".")[-1]) for a, o in actions]
    assert any(a == "zero_cancellation_claim.approve" for a, _ in actions)


def test_same_admin_cannot_review_and_approve(env, valid_benefit, audit_log):
    ref = _seed_claim(env)
    hdr, _uid = _user(env, P.REFUND_EXECUTE, P.REFUND_AUTHORIZE, P.B2C_REFUNDS_VIEW)  # both caps
    assert env.client.post(f"{BASE}/{ref}/submit-review", headers=hdr).status_code == 200
    r = env.client.post(f"{BASE}/{ref}/approve", headers=hdr)   # same person -> self_approval
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "self_approval"


def test_reject_reason_required_and_audited(env, audit_log):
    ref = _seed_claim(env)
    hdr, _ = _user(env, *MAKER)
    assert env.client.post(f"{BASE}/{ref}/reject", headers=hdr, json={"reason": ""}).status_code == 422
    r = env.client.post(f"{BASE}/{ref}/reject", headers=hdr, json={"reason": "duplicate"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert any(e["action"] == "zero_cancellation_claim.reject" for e in audit_log)


def test_no_audit_mutation_route_exists(env):
    """The app exposes no endpoint that rewrites the admin audit trail; the
    append-only / owner-proof guarantee is migration 0095, not app-writable."""
    paths = {r.path for r in rtr.router.routes}
    assert not any("audit" in p for p in paths)
