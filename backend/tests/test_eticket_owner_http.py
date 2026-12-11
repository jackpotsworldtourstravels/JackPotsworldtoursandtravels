"""E-ticket owner endpoint — ``GET /api/customer/bookings/{ref}/ticket``.

The eligibility *logic* is unit-tested in ``test_eticket_payment_gate``. This
file proves the same gate holds **over HTTP, through the owner endpoint**, which
is what the task means by "apply the same checks to direct API access":

* ownership — another customer's reference is a 404, never a ticket;
* the gate — a pending/unpaid booking returns ``eligible: false`` with no token,
  no QR and no PNR, so nothing ticket-shaped crosses the wire;
* a genuinely paid, confirmed booking returns ``eligible: true``.

Isolated temp-file SQLite + TestClient; no real DB, no network, no payment.
"""
from __future__ import annotations

import datetime as dt
import os
import tempfile
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth import customer_deps
from app.database.session import get_db
from app.models_customer import (
    Base,
    Customer,
    CustomerBooking,
    CustomerBookingAddon,
    CustomerBookingPassenger,
    CustomerBookingPayment,
    CustomerBookingSegment,
)
from app.routers import eticket
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, MetaData, create_engine
from sqlalchemy.orm import sessionmaker

import tests.conftest  # noqa: F401  (installs ARRAY/JSONB/BIGINT SQLite shims)
from tests._v2_harness import _sqlite_default

_MODELS = (Customer, CustomerBooking, CustomerBookingPassenger, CustomerBookingAddon, CustomerBookingPayment, CustomerBookingSegment)
_ENGINES: list = []
_TMP: list = []
_NEXT_ID = [90000]


def _nid() -> int:
    _NEXT_ID[0] += 1
    return _NEXT_ID[0]


@pytest.fixture(autouse=True)
def _cleanup():
    yield
    while _ENGINES:
        _ENGINES.pop().dispose()
    while _TMP:
        try:
            os.unlink(_TMP.pop())
        except OSError:
            pass


def _engine():
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    _TMP.append(path)
    eng = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    md = MetaData()
    for model in _MODELS:
        t = model.__table__.to_metadata(md)
        for con in list(t.constraints):
            if isinstance(con, (ForeignKeyConstraint, CheckConstraint)):
                t.constraints.discard(con)
        for idx in list(t.indexes):
            t.indexes.discard(idx)
        for col in t.columns:
            col.server_default = _sqlite_default(col)
    md.create_all(eng)
    _ENGINES.append(eng)
    return eng


def _seed(eng, cid, ref, *, status="confirmed", captured=True, pnr=None, total="6020.00"):
    Session = sessionmaker(bind=eng, expire_on_commit=False)
    with Session() as s:
        s.add(Customer(customer_id=cid, customer_code=f"CUST{cid:04d}",
                       full_name=f"Person{cid}", email=f"p{cid}@example.test", mobile=f"90000000{cid:02d}"))
        b = CustomerBooking(
            customer_booking_id=_nid(), booking_ref=ref, customer_id=cid, product_type="flight", status=status, pnr=pnr,
            airline="Air India", flight_number="AI 1806", origin_code="HYD", origin_city="Hyderabad",
            destination_code="DEL", destination_city="Delhi", travel_date=dt.date(2026, 12, 20),
            stops=0, is_international=False, cabin_class="economy",
            base_fare=Decimal("5100"), taxes=Decimal("920"), seat_charges=Decimal("0"),
            baggage_total=Decimal("0"), meal_total=Decimal("0"), service_total=Decimal("0"),
            discount=Decimal("0"), total_amount=Decimal(total), currency="INR",
        )
        s.add(b)
        s.flush()
        if captured:
            s.add(CustomerBookingPayment(customer_booking_payment_id=_nid(), customer_booking_id=b.customer_booking_id, method="upi",
                                         amount=Decimal(total), currency="INR", status="captured"))
        s.commit()


def _client(eng, cid):
    app = FastAPI()
    app.include_router(eticket.owner_router)
    session = sessionmaker(bind=eng, expire_on_commit=False)()
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[customer_deps.get_current_customer] = lambda: session.get(Customer, cid)
    return TestClient(app, raise_server_exceptions=False)


def test_paid_confirmed_booking_is_ticketed_over_http():
    eng = _engine()
    _seed(eng, 1, "JPB000200", status="confirmed", captured=True, pnr="AB1234")
    r = _client(eng, 1).get("/api/customer/bookings/JPB000200/ticket")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["eligible"] is True
    assert body["booking"]["pnr"] == "AB1234"


def test_pending_booking_is_gated_over_http_with_nothing_ticket_shaped():
    eng = _engine()
    # Confirmed row carrying a PNR early, but NOT captured -> still gated.
    _seed(eng, 1, "JPB000201", status="pending", captured=False, pnr="SHOULDHIDE")
    r = _client(eng, 1).get("/api/customer/bookings/JPB000201/ticket")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["eligible"] is False
    assert body["reason"] in {"not_confirmed", "unpaid"}
    assert body["verify_url"] is None and body["qr_svg"] is None
    assert body["booking"]["pnr"] is None  # PNR withheld even if a row had one


def test_unpaid_confirmed_booking_is_gated_over_http():
    eng = _engine()
    _seed(eng, 1, "JPB000202", status="confirmed", captured=False)
    r = _client(eng, 1).get("/api/customer/bookings/JPB000202/ticket")
    assert r.status_code == 200 and r.json()["eligible"] is False
    assert r.json()["reason"] == "unpaid"


def test_cancelled_booking_is_gated_over_http():
    eng = _engine()
    _seed(eng, 1, "JPB000203", status="cancelled", captured=True)
    r = _client(eng, 1).get("/api/customer/bookings/JPB000203/ticket")
    assert r.status_code == 200 and r.json()["eligible"] is False
    assert r.json()["reason"] == "cancelled"


def test_another_customers_booking_is_a_404_not_a_ticket():
    eng = _engine()
    _seed(eng, 1, "JPB000210", status="confirmed", captured=True)  # owner
    _seed(eng, 2, "JPB000299", status="confirmed", captured=True)  # caller
    r = _client(eng, 2).get("/api/customer/bookings/JPB000210/ticket")
    assert r.status_code == 404, r.text
