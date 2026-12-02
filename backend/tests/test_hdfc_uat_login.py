"""The dedicated HDFC UAT audit login — POST /api/customer/auth/uat-login.

HDFC's security audit needs to sign into ONE dedicated test account with an
email/mobile and a password, because that auditor cannot receive the one-time
code the normal passwordless sign-in emails. This endpoint verifies a password
with the SAME customer_auth_service.authenticate the password /login uses and
issues the SAME customer session — skipping only the OTP step — for exactly the
customer id named by HDFC_UAT_LOGIN_CUSTOMER_ID, and nobody else.

These tests pin, over HTTP against a throw-away SQLite database:

* the configured audit account signs in with no OTP and gets a real session;
* any other account — even with the correct password — is refused, generically;
* with the setting unset the endpoint is disabled (404) for everyone;
* a production-looking host refuses it (live env, or a production gateway host),
  while a recognised UAT host allows it;
* the session it mints is a plain customer token and is refused by the admin API;
* every attempt, success or failure, is written to the customer audit trail;
* the ordinary passwordless OTP login is completely unaffected.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models_customer as m
from app.auth.rate_limit import limiter
from app.config import settings
from app.database.session import get_db
from app.main import app
from app.services import customer_auth_service
from tests.conftest import _next_id

UAT_LOGIN = "/api/customer/auth/uat-login"

AUDIT = dict(full_name="HDFC Auditor", email="hdfc.audit@example.com", mobile="+919812345678")
OTHER = dict(full_name="Asha Rao", email="asha.rao@example.com", mobile="+919900001234")
PW = "Aud1t-Pass-9x"

#: HDFC's documented gateway hosts (see app/services/payments/hdfc_provider.py).
UAT_GATEWAY = "https://smartgateway.hdfcuat.bank.in"
PROD_GATEWAY = "https://smartgateway.hdfc.bank.in"


# --------------------------------------------------------------------------- #
# Fixtures: a throw-away database, the real routes, a non-production baseline
# --------------------------------------------------------------------------- #

@pytest.fixture()
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    m.Base.metadata.create_all(engine, tables=[t.__table__ for t in (
        m.Customer, m.CustomerAuth, m.CustomerProfile, m.CustomerSession, m.CustomerOtp,
        m.CustomerAuditLog, m.CustomerNotification, m.CustomerActivity)])

    def assign(mapper, _conn, target):                      # SQLite runs no identity sequences
        key = mapper.get_property_by_column(mapper.primary_key[0]).key
        if getattr(target, key) is None:
            setattr(target, key, _next_id())

    event.listen(m.Base, "before_insert", assign, propagate=True)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    event.remove(m.Base, "before_insert", assign)
    session.close()
    engine.dispose()


@pytest.fixture(autouse=True)
def _codes(monkeypatch):
    n = {"i": 0}

    def _next(_db):                                          # SQLite has no seq_customer_code
        n["i"] += 1
        return f"CUST-H{n['i']:04d}"
    monkeypatch.setattr(customer_auth_service, "next_customer_code", _next)


@pytest.fixture(autouse=True)
def _nonprod_baseline(monkeypatch):
    """A safe, NON-production host with the feature OFF by default.

    Every test overrides what it needs; this makes the starting point
    deterministic regardless of the worktree's backend/.env.
    """
    s = settings
    monkeypatch.setattr(s, "deployed", False, raising=False)
    monkeypatch.setattr(s, "payment_environment", "test", raising=False)
    monkeypatch.setattr(s, "hdfc_sg_base_url", None, raising=False)
    monkeypatch.setattr(s, "hdfc_uat_login_customer_id", None, raising=False)
    # The TestClient sends Host: testserver; allow it so the host gate (which
    # defaults to the real UAT domain) does not turn every case into a 404. The
    # two tests below exercise the hostname restriction itself.
    monkeypatch.setattr(s, "uat_login_allowed_hosts", "testserver", raising=False)


@pytest.fixture()
def http(db):
    def _db():
        yield db
    limiter.reset()
    app.dependency_overrides[get_db] = _db
    client = TestClient(app, raise_server_exceptions=True)
    yield client
    app.dependency_overrides.pop(get_db, None)
    limiter.reset()


def _make(db, base, password=PW):
    """Create a customer WITH a password (a CustomerAuth row)."""
    return customer_auth_service.signup(db, **base, password=password)


def _enable_for(monkeypatch, customer):
    monkeypatch.setattr(settings, "hdfc_uat_login_customer_id", str(customer.customer_id))


# --------------------------------------------------------------------------- #
# The configured audit account logs in with NO OTP
# --------------------------------------------------------------------------- #

def test_authorized_hdfc_account_logs_in_without_otp(http, db, monkeypatch):
    audit = _make(db, AUDIT)
    _enable_for(monkeypatch, audit)

    r = http.post(UAT_LOGIN, json={"identifier": AUDIT["email"], "password": PW})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["access_token"] and data["refresh_token"]
    assert data["customer"]["id"] == audit.customer_id

    # A real customer session was started, and NOT a single OTP was issued.
    assert db.query(m.CustomerSession).count() == 1
    assert db.query(m.CustomerOtp).count() == 0

    # The token is a working customer session.
    me = http.get("/api/customer/auth/me", headers={"Authorization": "Bearer " + data["access_token"]})
    assert me.status_code == 200 and me.json()["id"] == audit.customer_id


def test_login_by_mobile_also_works(http, db, monkeypatch):
    audit = _make(db, AUDIT)
    _enable_for(monkeypatch, audit)
    r = http.post(UAT_LOGIN, json={"identifier": AUDIT["mobile"], "password": PW})
    assert r.status_code == 200, r.text


# --------------------------------------------------------------------------- #
# Only the ONE configured account may use it
# --------------------------------------------------------------------------- #

def test_other_customer_cannot_use_endpoint(http, db, monkeypatch):
    audit = _make(db, AUDIT)
    _make(db, OTHER)                                 # a real account with the right password
    _enable_for(monkeypatch, audit)                  # but only the audit id is allowed

    r = http.post(UAT_LOGIN, json={"identifier": OTHER["email"], "password": PW})
    assert r.status_code == 401
    # Generic: it never confirms the other account exists or that its password was right.
    assert "Invalid credentials" in r.json()["detail"]
    assert db.query(m.CustomerSession).count() == 0


def test_wrong_password_for_audit_account_is_refused(http, db, monkeypatch):
    audit = _make(db, AUDIT)
    _enable_for(monkeypatch, audit)
    r = http.post(UAT_LOGIN, json={"identifier": AUDIT["email"], "password": "not-the-password"})
    assert r.status_code == 401
    assert db.query(m.CustomerSession).count() == 0


# --------------------------------------------------------------------------- #
# Disabled configuration rejects everyone (404 — as if the route did not exist)
# --------------------------------------------------------------------------- #

def test_disabled_configuration_rejects_everyone(http, db, monkeypatch):
    _make(db, AUDIT)                                 # setting left UNSET by the baseline
    r = http.post(UAT_LOGIN, json={"identifier": AUDIT["email"], "password": PW})
    assert r.status_code == 404
    assert db.query(m.CustomerSession).count() == 0
    # Not even a password was checked, so nothing was audited.
    assert db.query(m.CustomerAuditLog).count() == 0


def test_non_integer_configuration_is_treated_as_disabled(http, db, monkeypatch):
    _make(db, AUDIT)
    monkeypatch.setattr(settings, "hdfc_uat_login_customer_id", "not-a-number")
    r = http.post(UAT_LOGIN, json={"identifier": AUDIT["email"], "password": PW})
    assert r.status_code == 404


# --------------------------------------------------------------------------- #
# Production hosts refuse it; a recognised UAT host allows it
# --------------------------------------------------------------------------- #

def test_production_live_environment_rejects(http, db, monkeypatch):
    audit = _make(db, AUDIT)
    _enable_for(monkeypatch, audit)
    monkeypatch.setattr(settings, "payment_environment", "live")
    r = http.post(UAT_LOGIN, json={"identifier": AUDIT["email"], "password": PW})
    assert r.status_code == 404
    assert db.query(m.CustomerSession).count() == 0


def test_production_gateway_host_rejects(http, db, monkeypatch):
    audit = _make(db, AUDIT)
    _enable_for(monkeypatch, audit)
    monkeypatch.setattr(settings, "hdfc_sg_base_url", PROD_GATEWAY)
    r = http.post(UAT_LOGIN, json={"identifier": AUDIT["email"], "password": PW})
    assert r.status_code == 404
    assert db.query(m.CustomerSession).count() == 0


def test_recognised_uat_gateway_host_allows(http, db, monkeypatch):
    audit = _make(db, AUDIT)
    _enable_for(monkeypatch, audit)
    monkeypatch.setattr(settings, "hdfc_sg_base_url", UAT_GATEWAY)
    r = http.post(UAT_LOGIN, json={"identifier": AUDIT["email"], "password": PW})
    assert r.status_code == 200, r.text


# --------------------------------------------------------------------------- #
# Explicit site-hostname allowlist (UAT_LOGIN_ALLOWED_HOSTS)
# --------------------------------------------------------------------------- #

def test_request_hostname_outside_allowlist_is_rejected(http, db, monkeypatch):
    audit = _make(db, AUDIT)
    _enable_for(monkeypatch, audit)
    # Only the real UAT domain is allowed; the TestClient's Host is "testserver".
    monkeypatch.setattr(settings, "uat_login_allowed_hosts", "uat.jackpotsworldtours.com")
    r = http.post(UAT_LOGIN, json={"identifier": AUDIT["email"], "password": PW})
    assert r.status_code == 404
    assert db.query(m.CustomerSession).count() == 0


def test_configured_uat_hostname_is_allowed(http, db, monkeypatch):
    audit = _make(db, AUDIT)
    _enable_for(monkeypatch, audit)
    monkeypatch.setattr(settings, "uat_login_allowed_hosts", "uat.jackpotsworldtours.com")
    # The request arrives on the allowed UAT host (as it does behind Caddy).
    r = http.post(
        UAT_LOGIN,
        json={"identifier": AUDIT["email"], "password": PW},
        headers={"host": "uat.jackpotsworldtours.com"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["customer"]["id"] == audit.customer_id


def test_empty_hostname_allowlist_rejects_everyone(http, db, monkeypatch):
    audit = _make(db, AUDIT)
    _enable_for(monkeypatch, audit)
    monkeypatch.setattr(settings, "uat_login_allowed_hosts", "")
    r = http.post(
        UAT_LOGIN,
        json={"identifier": AUDIT["email"], "password": PW},
        headers={"host": "uat.jackpotsworldtours.com"},
    )
    assert r.status_code == 404


# --------------------------------------------------------------------------- #
# Customer-role isolation: the minted token cannot reach the admin API
# --------------------------------------------------------------------------- #

def test_customer_token_cannot_access_admin(http, db, monkeypatch):
    audit = _make(db, AUDIT)
    _enable_for(monkeypatch, audit)
    data = http.post(UAT_LOGIN, json={"identifier": AUDIT["email"], "password": PW}).json()
    token = data["access_token"]
    # /api/auth/me is the merchant/admin "current user" and rejects any scoped
    # token before it touches the users table — see app/auth/deps.py.
    r = http.get("/api/auth/me", headers={"Authorization": "Bearer " + token})
    assert r.status_code == 401


# --------------------------------------------------------------------------- #
# Every attempt is audited
# --------------------------------------------------------------------------- #

def test_failed_login_attempts_are_logged(http, db, monkeypatch):
    audit = _make(db, AUDIT)
    _enable_for(monkeypatch, audit)

    http.post(UAT_LOGIN, json={"identifier": AUDIT["email"], "password": "wrong"})
    failed = (
        db.query(m.CustomerAuditLog)
        .filter(m.CustomerAuditLog.status == m.CustomerAuditStatus.FAILED)
        .all()
    )
    assert failed, "a failed UAT login must be written to the audit trail"
    assert any("HDFC UAT password login failed" in (row.description or "") for row in failed)


def test_successful_login_is_audited(http, db, monkeypatch):
    audit = _make(db, AUDIT)
    _enable_for(monkeypatch, audit)
    http.post(UAT_LOGIN, json={"identifier": AUDIT["email"], "password": PW})
    ok = (
        db.query(m.CustomerAuditLog)
        .filter(m.CustomerAuditLog.action == "Login")
        .all()
    )
    assert ok and any("HDFC UAT password login" in (row.description or "") for row in ok)


def test_other_account_attempt_is_audited_as_failed(http, db, monkeypatch):
    audit = _make(db, AUDIT)
    _make(db, OTHER)
    _enable_for(monkeypatch, audit)
    http.post(UAT_LOGIN, json={"identifier": OTHER["email"], "password": PW})
    failed = (
        db.query(m.CustomerAuditLog)
        .filter(m.CustomerAuditLog.status == m.CustomerAuditStatus.FAILED)
        .all()
    )
    assert any("not the configured audit account" in (row.description or "") for row in failed)


# --------------------------------------------------------------------------- #
# The ordinary passwordless OTP login is untouched
# --------------------------------------------------------------------------- #

def test_existing_otp_login_continues_working(http, db, monkeypatch):
    # Force dev OTP delivery so the code is returned, independent of SMTP/.env.
    monkeypatch.setattr(settings, "otp_dev_echo", True, raising=False)
    customer_auth_service.signup(db, **OTHER)        # a passwordless account

    r = http.post("/api/customer/auth/request-otp", json={"identifier": OTHER["email"]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["challenge_token"] and body["dev_otp"]

    ok = http.post(
        "/api/customer/auth/verify-otp",
        json={"challenge_token": body["challenge_token"], "code": body["dev_otp"]},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["access_token"]
