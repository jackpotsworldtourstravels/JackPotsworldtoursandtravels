"""Security + correctness tests for the DEMO Loyalty & Rewards programme (Feature 3).

These pin the seven security properties the review required:

* simulate-earn is a DEMO-ONLY surface — unauthorised callers are refused, and a
  deployed/production host returns 404 so a customer can never award themselves
  points there;
* amounts are bounded (negative rejected, excessive clamped) at both the API
  boundary and the service;
* a customer cannot inject a balance — only an earn can move points, and the
  balance can never go negative;
* the welcome bonus is awarded exactly once, even under a provisioning race;
* simulated earning is idempotent on its reference — a retried/duplicated
  request does not earn twice — backed by a database-level unique index.

SQLite runs the real router, schema validation, service maths and the partial
unique index (the conftest @compiles shims make the PostgreSQL column types and
the ``sqlite_where`` partial index render on SQLite). PostgreSQL-specific
time-zone/array behaviour is not involved here; the migration 0121-0123 chain is
exercised separately on a disposable PostgreSQL run.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth.customer_deps import get_current_customer
from app.config import settings
from app.database.session import get_db
from app.models_customer import Base, Customer, LoyaltyLedgerEntry, LoyaltyMember
from app.routers import customer_loyalty
from app.services import loyalty_service as loyalty

URL = "/api/customer/loyalty/simulate-earn"

# welcome(500) + demo stay(625) + demo flight(410) — the three rows provision()
# seeds on a member's first visit.
SEED_TOTAL = loyalty.WELCOME_BONUS + 625 + 410  # 1535


# --------------------------------------------------------------------------- #
# Fixtures — an isolated in-memory SQLite with only the loyalty tables.
# --------------------------------------------------------------------------- #
def _new_session():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )
    Base.metadata.create_all(engine, tables=[
        Customer.__table__,
        LoyaltyMember.__table__,
        LoyaltyLedgerEntry.__table__,
    ])
    return sessionmaker(bind=engine, expire_on_commit=False)(), engine


@pytest.fixture()
def db():
    session, engine = _new_session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


_IDS = {"n": 70000}


def _mk_customer(db) -> Customer:
    _IDS["n"] += 1
    c = Customer(
        customer_id=_IDS["n"],
        customer_code=f"CUST{_IDS['n']}",
        full_name="Loyal Tester",
        email=f"loyal{_IDS['n']}@example.test",
        mobile="9000000001",
    )
    db.add(c)
    db.flush()
    return c


@pytest.fixture()
def customer(db) -> Customer:
    return _mk_customer(db)


def _client(db, *, customer=None) -> TestClient:
    """A TestClient mounting only the loyalty router, wired to `db`.

    If `customer` is given, authentication is bypassed to that customer; omit it
    to exercise the real auth dependency (the unauthorised case).
    """
    app = FastAPI()
    app.include_router(customer_loyalty.router)

    def _db_override():
        yield db

    app.dependency_overrides[get_db] = _db_override
    if customer is not None:
        app.dependency_overrides[get_current_customer] = lambda: customer
    return TestClient(app)


def _welcome_count(db, member_id: int) -> int:
    return db.execute(
        select(func.count()).select_from(LoyaltyLedgerEntry).where(
            LoyaltyLedgerEntry.member_id == member_id,
            LoyaltyLedgerEntry.kind == "welcome",
        )
    ).scalar_one()


# --------------------------------------------------------------------------- #
# 1. Welcome bonus is idempotent — awarded exactly once.
# --------------------------------------------------------------------------- #
def test_welcome_bonus_awarded_once_on_repeated_provision(db, customer):
    m1 = loyalty.provision(db, customer)
    balance_after_first = m1.points_balance
    m2 = loyalty.provision(db, customer)

    assert m1.member_id == m2.member_id
    assert _welcome_count(db, m1.member_id) == 1
    assert m2.points_balance == balance_after_first == SEED_TOTAL
    # A second provision must not add any ledger rows at all.
    total_entries = db.execute(
        select(func.count()).select_from(LoyaltyLedgerEntry).where(
            LoyaltyLedgerEntry.member_id == m1.member_id
        )
    ).scalar_one()
    assert total_entries == 3


# --------------------------------------------------------------------------- #
# 2. Concurrent provisioning — the losing request's IntegrityError is handled
#    by rollback + re-fetch, leaving exactly one membership and one welcome.
# --------------------------------------------------------------------------- #
def test_concurrent_provision_returns_existing_without_duplicating_welcome(db, customer, monkeypatch):
    existing = loyalty.provision(db, customer)  # the "winner" creates the member

    # Simulate the race: the losing request's first get_member() miss makes it
    # try to insert a second membership, which the unique constraint rejects.
    original = loyalty.get_member
    calls = {"n": 0}

    def flaky_get_member(session, customer_id):
        calls["n"] += 1
        if calls["n"] == 1:
            return None  # the race window — the member is not visible yet
        return original(session, customer_id)

    monkeypatch.setattr(loyalty, "get_member", flaky_get_member)

    resolved = loyalty.provision(db, customer)

    assert resolved.member_id == existing.member_id
    assert _welcome_count(db, existing.member_id) == 1
    assert resolved.points_balance == SEED_TOTAL


# --------------------------------------------------------------------------- #
# 3. Earn maths + bounds at the service layer.
# --------------------------------------------------------------------------- #
def test_simulate_earn_points_math(db, customer):
    member = loyalty.provision(db, customer)
    loyalty.simulate_earn(db, member, 2000, "BK-MATH")
    # 2000 // 100 * 5 = 100
    assert member.points_balance == SEED_TOTAL + 100


def test_simulate_earn_negative_amount_earns_nothing(db, customer):
    member = loyalty.provision(db, customer)
    before = member.points_balance
    entry = loyalty.simulate_earn(db, member, -5000, "BK-NEG")
    assert entry.delta == 0
    assert member.points_balance == before  # unchanged


def test_simulate_earn_excessive_amount_is_clamped(db, customer):
    member = loyalty.provision(db, customer)
    before = member.points_balance
    loyalty.simulate_earn(db, member, 99_999_999, "BK-BIG")
    # clamped to 10_000_000 -> 10_000_000 // 100 * 5 = 500_000
    assert member.points_balance == before + 500_000


# --------------------------------------------------------------------------- #
# 4. Idempotency of earning — same reference never earns twice (service layer).
# --------------------------------------------------------------------------- #
def test_simulate_earn_idempotent_on_reference(db, customer):
    member = loyalty.provision(db, customer)
    e1 = loyalty.simulate_earn(db, member, 2000, "DUP-REF")
    balance_once = member.points_balance
    e2 = loyalty.simulate_earn(db, member, 2000, "DUP-REF")

    assert e1.entry_id == e2.entry_id          # same row returned
    assert member.points_balance == balance_once  # not earned twice
    earns_with_ref = db.execute(
        select(func.count()).select_from(LoyaltyLedgerEntry).where(
            LoyaltyLedgerEntry.member_id == member.member_id,
            LoyaltyLedgerEntry.reference == "DUP-REF",
        )
    ).scalar_one()
    assert earns_with_ref == 1


def test_reference_less_earns_are_allowed_to_repeat(db, customer):
    member = loyalty.provision(db, customer)
    before = member.points_balance
    loyalty.simulate_earn(db, member, 1000, None)
    loyalty.simulate_earn(db, member, 1000, None)
    assert member.points_balance == before + 100  # two reference-less earns both count


# --------------------------------------------------------------------------- #
# 5. Database-level guard — the partial unique index blocks a duplicate
#    (member, reference), but allows many NULL references.
# --------------------------------------------------------------------------- #
def test_unique_index_blocks_duplicate_reference(db, customer):
    member = loyalty.provision(db, customer)
    db.add(LoyaltyLedgerEntry(member_id=member.member_id, delta=10, kind="earn",
                              description="a", reference="SAME", balance_after=10))
    db.flush()
    db.add(LoyaltyLedgerEntry(member_id=member.member_id, delta=10, kind="earn",
                              description="b", reference="SAME", balance_after=20))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_unique_index_allows_many_null_references(db, customer):
    member = loyalty.provision(db, customer)
    db.add(LoyaltyLedgerEntry(member_id=member.member_id, delta=1, kind="earn",
                              description="x", reference=None, balance_after=1))
    db.add(LoyaltyLedgerEntry(member_id=member.member_id, delta=1, kind="earn",
                              description="y", reference=None, balance_after=2))
    db.flush()  # must not raise


# --------------------------------------------------------------------------- #
# 6. Balance can never go negative (ledger mechanics).
# --------------------------------------------------------------------------- #
def test_balance_never_goes_negative(db, customer):
    member = loyalty.provision(db, customer)
    loyalty._append(db, member, -10_000_000, "adjust", "huge debit", None)
    assert member.points_balance == 0            # clamped, not negative
    assert member.lifetime_points == SEED_TOTAL  # a debit never raises lifetime


# --------------------------------------------------------------------------- #
# 7. Tier derivation + redemption preview is a preview only.
# --------------------------------------------------------------------------- #
def test_tier_for_thresholds():
    assert loyalty.tier_for(0)["tier"] == "Silver"
    assert loyalty.tier_for(9_999)["tier"] == "Silver"
    assert loyalty.tier_for(10_000)["tier"] == "Gold"
    assert loyalty.tier_for(30_000)["tier"] == "Platinum"
    top = loyalty.tier_for(30_000)
    assert top["next_tier"] is None and top["points_to_next"] == 0


def test_redemption_preview_reflects_balance_without_mutation():
    preview = loyalty.redemption_preview(650)
    by_title = {r["title"]: r for r in preview}
    # Cheapest reward (300) affordable, dearest (1500) not — pure read.
    assert by_title["Late checkout until 2 PM"]["can_redeem"] is True
    assert by_title["Room upgrade (subject to availability)"]["can_redeem"] is False
    assert all("points" in r and "can_redeem" in r for r in preview)


# --------------------------------------------------------------------------- #
# 8. API: unauthorised earning is refused.
# --------------------------------------------------------------------------- #
def test_simulate_earn_requires_authentication(db):
    client = _client(db)  # no customer override -> real auth dependency
    # No credentials -> the HTTPBearer scheme refuses. Whether that is 401 or 403
    # depends on the installed FastAPI version (a known env skew), so assert the
    # security property — the request is refused — rather than the exact code.
    assert client.post(URL, json={"amount_inr": 1000}).status_code in (401, 403)
    # A present-but-invalid token is always 401 from the customer auth resolver.
    r = client.post(URL, json={"amount_inr": 1000}, headers={"Authorization": "Bearer not-a-real-token"})
    assert r.status_code == 401


# --------------------------------------------------------------------------- #
# 9. API: production-mode earning is rejected with 404.
# --------------------------------------------------------------------------- #
def test_simulate_earn_404_on_deployed_host(db, customer, monkeypatch):
    monkeypatch.setattr(settings, "deployed", True)  # a real deployment
    client = _client(db, customer=customer)
    r = client.post(URL, json={"amount_inr": 1000})
    assert r.status_code == 404
    # Nothing was created — the gate runs before provisioning.
    assert loyalty.get_member(db, customer.customer_id) is None


def test_simulate_earn_404_when_flag_disabled(db, customer, monkeypatch):
    monkeypatch.setattr(settings, "deployed", False)
    monkeypatch.setattr(settings, "loyalty_demo_earn", False)
    client = _client(db, customer=customer)
    assert client.post(URL, json={"amount_inr": 1000}).status_code == 404


# --------------------------------------------------------------------------- #
# 10. API: amount validation (negative + excessive) rejected with 422.
# --------------------------------------------------------------------------- #
def test_simulate_earn_api_rejects_negative_and_excessive(db, customer, monkeypatch):
    monkeypatch.setattr(settings, "deployed", False)
    monkeypatch.setattr(settings, "loyalty_demo_earn", True)
    client = _client(db, customer=customer)
    assert client.post(URL, json={"amount_inr": -1}).status_code == 422
    assert client.post(URL, json={"amount_inr": 10_000_001}).status_code == 422


# --------------------------------------------------------------------------- #
# 11. API: happy path, no balance injection, and retry idempotency.
# --------------------------------------------------------------------------- #
def test_simulate_earn_api_happy_path_ignores_injected_balance(db, customer, monkeypatch):
    monkeypatch.setattr(settings, "deployed", False)
    monkeypatch.setattr(settings, "loyalty_demo_earn", True)
    client = _client(db, customer=customer)
    # A caller tries to inject a balance; the schema ignores unknown fields.
    r = client.post(URL, json={"amount_inr": 2000, "points_balance": 999999,
                               "lifetime_points": 999999, "reference": "API-1"})
    assert r.status_code == 200
    body = r.json()
    assert body["is_demo"] is True
    assert body["points_balance"] == SEED_TOTAL + 100   # only the legitimate earn
    assert body["lifetime_points"] == SEED_TOTAL + 100


def test_simulate_earn_api_retry_same_reference_is_idempotent(db, customer, monkeypatch):
    monkeypatch.setattr(settings, "deployed", False)
    monkeypatch.setattr(settings, "loyalty_demo_earn", True)
    client = _client(db, customer=customer)
    first = client.post(URL, json={"amount_inr": 2000, "reference": "RETRY-1"}).json()
    second = client.post(URL, json={"amount_inr": 2000, "reference": "RETRY-1"}).json()
    assert first["points_balance"] == second["points_balance"] == SEED_TOTAL + 100
