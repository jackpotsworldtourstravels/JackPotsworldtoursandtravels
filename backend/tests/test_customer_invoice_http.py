"""B2C customer invoice — ``GET /api/customer/bookings/{ref}/invoice``.

Service eligibility + the honesty of the GST block, then the endpoint over HTTP:
ownership (another customer's reference is a 404), the payment gate (no captured
payment -> 409, nothing to invoice), and a real invoice (200, a PDF). Isolated
temp-file SQLite + TestClient; no real DB, no network, no payment of any kind.
"""
from __future__ import annotations

import datetime as dt
import os
import tempfile
from decimal import Decimal
from types import SimpleNamespace as NS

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
from app.routers import customer_bookings
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, MetaData, create_engine
from sqlalchemy.orm import sessionmaker

import tests.conftest  # noqa: F401  (installs ARRAY/JSONB/BIGINT SQLite shims)
from tests._v2_harness import _sqlite_default
from app.services import customer_invoice_service as inv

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


# --------------------------------------------------------------------------
# Service level — eligibility and the GST honesty invariant
# --------------------------------------------------------------------------
def _fake(status="confirmed", total="6020.00", currency="INR", payments=None, gst=None):
    pay = NS(status="captured", amount=Decimal(total), currency=currency, method="upi",
             created_at=dt.datetime(2026, 8, 26, 16, 52), provider_reference="PAY1")
    return NS(
        booking_ref="JPB000002", pnr=None, status=status, created_at=dt.datetime(2026, 8, 26),
        total_amount=Decimal(total), currency=currency, base_fare=Decimal("5100"), taxes=Decimal("920"),
        seat_charges=Decimal("0"), baggage_total=Decimal("0"), meal_total=Decimal("0"),
        service_total=Decimal("0"), discount=Decimal("0"), airline="Air India", flight_number="AI 1806",
        origin_city="Hyderabad", origin_code="HYD", destination_city="Delhi", destination_code="DEL",
        travel_date=dt.date(2026, 12, 20), cabin_class="economy",
        payments=payments if payments is not None else [pay], gst=gst,
    )


def test_eligible_when_confirmed_and_captured_matches():
    assert inv.eligibility(_fake()) == (True, "eligible")


def test_pending_or_uncaptured_is_not_eligible():
    pend = NS(status="pending", amount=Decimal("6020"), currency="INR")
    assert inv.eligibility(_fake(status="pending", payments=[pend])) == (False, "unpaid")
    assert inv.eligibility(_fake(payments=[])) == (False, "unpaid")


def test_amount_mismatch_is_not_eligible():
    wrong = NS(status="captured", amount=Decimal("4000"), currency="INR")
    assert inv.eligibility(_fake(payments=[wrong])) == (False, "unpaid")


def test_bill_to_prints_gstin_only_when_supplied():
    gst = {"gst_number": "29ABCDE1234F1Z5", "company_name": "Acme Pvt Ltd",
           "company_address": "MG Rd", "company_email": "a@b.com", "company_contact": "999"}
    rows = dict(inv.bill_to_rows(_fake(gst=gst)))
    assert rows["GSTIN"] == "29ABCDE1234F1Z5"
    assert rows["Company"] == "Acme Pvt Ltd"


def test_bill_to_never_fabricates_a_gstin_when_absent():
    rows = inv.bill_to_rows(_fake(gst=None))
    labels = [k for k, _ in rows]
    assert "GSTIN" not in labels  # no label, so never a fabricated number
    assert dict(rows)["GST invoice"] == "Not requested for this booking"


def test_build_invoice_renders_a_pdf():
    pdf, filename = inv.build_invoice(_fake())
    assert pdf[:5] == b"%PDF-"
    assert filename == "invoice-JPB000002.pdf"


# --------------------------------------------------------------------------
# HTTP level — ownership + the payment gate
# --------------------------------------------------------------------------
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


def _seed(eng, cid, ref, *, status="confirmed", captured=True, total="6020.00"):
    Session = sessionmaker(bind=eng, expire_on_commit=False)
    with Session() as s:
        s.add(Customer(customer_id=cid, customer_code=f"CUST{cid:04d}",
                       full_name=f"Person{cid}", email=f"p{cid}@example.test", mobile=f"90000000{cid:02d}"))
        b = CustomerBooking(
            customer_booking_id=_nid(), booking_ref=ref, customer_id=cid, product_type="flight", status=status,
            airline="Air India", flight_number="AI 1806", origin_code="HYD", origin_city="Hyderabad",
            destination_code="DEL", destination_city="Delhi", travel_date=dt.date(2026, 12, 20),
            base_fare=Decimal("5100"), taxes=Decimal("920"), total_amount=Decimal(total), currency="INR",
        )
        s.add(b)
        s.flush()
        if captured:
            s.add(CustomerBookingPayment(customer_booking_payment_id=_nid(), customer_booking_id=b.customer_booking_id, method="upi",
                                         amount=Decimal(total), currency="INR", status="captured"))
        s.commit()


def _client(eng, cid):
    app = FastAPI()
    app.include_router(customer_bookings.router)
    session = sessionmaker(bind=eng, expire_on_commit=False)()
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[customer_deps.get_current_customer] = lambda: session.get(Customer, cid)
    return TestClient(app, raise_server_exceptions=False)


def test_owner_downloads_a_pdf_for_a_paid_booking():
    eng = _engine()
    _seed(eng, 1, "JPB000100", status="confirmed", captured=True)
    r = _client(eng, 1).get("/api/customer/bookings/JPB000100/invoice")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.content[:5] == b"%PDF-"
    assert "attachment" in r.headers.get("content-disposition", "")


def test_unpaid_booking_has_no_invoice_yet():
    eng = _engine()
    _seed(eng, 1, "JPB000101", status="pending", captured=False)
    r = _client(eng, 1).get("/api/customer/bookings/JPB000101/invoice")
    assert r.status_code == 409, r.text


def test_another_customers_booking_is_a_404_not_an_invoice():
    eng = _engine()
    _seed(eng, 1, "JPB000102", status="confirmed", captured=True)  # owner is customer 1
    _seed(eng, 2, "JPB000199", status="confirmed", captured=True)  # the caller
    # customer 2 asks for customer 1's reference
    r = _client(eng, 2).get("/api/customer/bookings/JPB000102/invoice")
    assert r.status_code == 404, r.text
