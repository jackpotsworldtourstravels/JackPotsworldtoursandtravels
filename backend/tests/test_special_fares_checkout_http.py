"""Product D — the REAL POST /api/customer/bookings/{ref}/checkout HTTP route.

Isolated SQLite + TestClient through the genuine router → service path. Proves
the Special Fares revalidation gate runs on the /checkout route BEFORE any
payment-gateway session, fails closed, writes no pending payment on failure, and
leaves ordinary bookings unchanged. No real payment provider is contacted (in
the test env no gateway is configured, so a gate-passing checkout reaches the
provider stage and returns 503 — which itself proves the gate passed).
"""
from __future__ import annotations

import datetime as dt
import decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth.customer_deps import get_current_customer
from app.database.session import get_db
from app.models_customer import (
    Base, Customer, CustomerBooking, CustomerBookingAddon, CustomerBookingPassenger,
    CustomerBookingPayment, CustomerBookingSegment, FlightProductConfig,
)
from app.routers import customer_bookings as rtr

_N = {"n": 60000}


def _id():
    _N["n"] += 1
    return _N["n"]


def _dob(age):
    return dt.date.today() - dt.timedelta(days=age * 365 + 10)


@pytest.fixture()
def env():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[
        Customer.__table__, CustomerBooking.__table__, CustomerBookingPassenger.__table__,
        CustomerBookingSegment.__table__, CustomerBookingAddon.__table__,
        CustomerBookingPayment.__table__, FlightProductConfig.__table__,
    ])
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    s = Session()
    cust = Customer(customer_id=_id(), customer_code=f"C{_id()}", full_name="T",
                    email=f"t{_id()}@x.test", mobile="9000000000")
    s.add(cust)
    s.add(FlightProductConfig(product_code="special_fares", enabled=True, settings={"categories": {
        "senior": {"enabled": True, "min_age": 60, "demo_discount_pct": 20}}}))
    s.commit()
    cid = cust.customer_id
    s.close()

    def _db():
        g = Session()
        try:
            yield g
        finally:
            g.close()

    app = FastAPI()
    app.include_router(rtr.router)
    app.dependency_overrides[get_db] = _db
    state = {"customer_id": cid}
    app.dependency_overrides[get_current_customer] = lambda: Customer(customer_id=state["customer_id"])
    client = TestClient(app, raise_server_exceptions=False)
    yield client, Session, cid, state
    engine.dispose()


def _booking(Session, cid, *, sf_category=None, dob_age=65):
    s = Session()
    b = CustomerBooking(customer_booking_id=_id(), booking_ref=f"JPB{_id()}", customer_id=cid,
                        product_type="flight", status="pending", journey_type="one_way",
                        total_amount=decimal.Decimal("10000"), currency="INR",
                        created_at=dt.datetime.now(dt.timezone.utc))
    s.add(b)
    s.flush()
    p = CustomerBookingPassenger(customer_booking_passenger_id=_id(), customer_booking_id=b.customer_booking_id,
                                 passenger_index=0, traveller_type="adult", first_name="A", last_name="B",
                                 date_of_birth=_dob(dob_age), special_fare_category=sf_category)
    s.add(p)
    s.commit()
    ref = b.booking_ref
    s.close()
    return ref


def _payment_count(Session):
    s = Session()
    try:
        return s.scalar(select(func.count()).select_from(CustomerBookingPayment)) or 0
    finally:
        s.close()


def _detail(r):
    d = r.json().get("detail")
    return d if isinstance(d, str) else (d or {})


# ═══ Fail-closed on the real route ═══════════════════════════════════════════
def test_disabled_category_blocks_checkout_no_session(env):
    client, Session, cid, _ = env
    ref = _booking(Session, cid, sf_category="senior", dob_age=65)
    # Disable the category after booking.
    s = Session(); s.get(FlightProductConfig, "special_fares").settings = {
        "categories": {"senior": {"enabled": False, "min_age": 60, "demo_discount_pct": 20}}}; s.commit(); s.close()
    r = client.post(f"/api/customer/bookings/{ref}/checkout", json={"idempotency_key": "chk-00000001"})
    assert r.status_code == 400
    assert "no longer valid" in str(_detail(r)).lower() or "special fare" in str(_detail(r)).lower()
    assert _payment_count(Session) == 0        # no pending payment/session created


def test_ineligible_passenger_blocks_checkout(env):
    client, Session, cid, _ = env
    ref = _booking(Session, cid, sf_category="senior", dob_age=40)   # below min_age
    r = client.post(f"/api/customer/bookings/{ref}/checkout", json={"idempotency_key": "chk-00000002"})
    assert r.status_code == 400
    assert _payment_count(Session) == 0


def test_product_disabled_blocks_checkout(env):
    client, Session, cid, _ = env
    ref = _booking(Session, cid, sf_category="senior", dob_age=65)
    s = Session(); s.get(FlightProductConfig, "special_fares").enabled = False; s.commit(); s.close()
    r = client.post(f"/api/customer/bookings/{ref}/checkout", json={"idempotency_key": "chk-00000003"})
    assert r.status_code == 400
    assert _payment_count(Session) == 0


# ═══ Gate passes → reaches the provider stage (no gateway in test → 503) ═════
def test_valid_special_fare_passes_gate(env):
    client, Session, cid, _ = env
    ref = _booking(Session, cid, sf_category="senior", dob_age=65)   # eligible
    r = client.post(f"/api/customer/bookings/{ref}/checkout", json={"idempotency_key": "chk-00000004"})
    # The revalidation gate passed (not a 400 special-fares block); the provider
    # stage is reached and, with no gateway configured in the test env, returns 503.
    assert r.status_code in (201, 503)
    assert r.status_code != 400


def test_ordinary_booking_checkout_unchanged(env):
    client, Session, cid, _ = env
    ref = _booking(Session, cid, sf_category=None)   # no special fare
    r = client.post(f"/api/customer/bookings/{ref}/checkout", json={"idempotency_key": "chk-00000005"})
    assert r.status_code in (201, 503)               # same as before — gate is a no-op
    assert r.status_code != 400


# ═══ Ownership ═══════════════════════════════════════════════════════════════
def test_cannot_checkout_another_customers_booking(env):
    client, Session, cid, state = env
    ref = _booking(Session, cid, sf_category=None)
    state["customer_id"] = cid + 99999               # a different authenticated customer
    r = client.post(f"/api/customer/bookings/{ref}/checkout", json={"idempotency_key": "chk-00000006"})
    assert r.status_code == 404                       # not 403 — never confirm another's booking exists
