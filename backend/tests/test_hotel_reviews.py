"""Public hotel reviews — list + aggregate (Phase H1, P4 / HV-06, HV-07).

Covers the display side wired for the hotel Details page:

  * ``review_summary_for_item`` — the real count, average (1 dp) and 1–5 star
    distribution, from APPROVED reviews ONLY, for the correct hotel id;
  * ``list_reviews_for_item`` — approved reviews only, newest first, optionally
    paged (``limit``/``offset``), omitting them unchanged (the flight default);
  * the public HTTP endpoints ``GET /api/customer/reviews`` and
    ``/reviews/summary``.

Moderation/eligibility are NOT changed by P4: a new review is still ``pending``
and invisible publicly until the admin approves it, and only a completed booking
can review. Those are asserted here against the unchanged services so a future
regression is caught, and the dedicated suites (test_review_eligibility,
test_customer_review_admin / moderation) still own them.
"""
from __future__ import annotations

import datetime as dt

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import tests.conftest  # noqa: F401 — installs the SQLite type shim
from app.database.session import Base, get_db
from app.models_customer import Customer, CustomerReview
from app.routers import customer_account
from app.services import customer_account_service as acct

HOTEL = 501
OTHER_HOTEL = 777
_ids = iter(range(900000, 999999))


@pytest.fixture()
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[Customer.__table__, CustomerReview.__table__])
    s = sessionmaker(bind=engine)()
    s._engine_for_client = engine
    try:
        yield s
    finally:
        s.close()


def _cust(s):
    cid = next(_ids)
    c = Customer(customer_id=cid, customer_code=f"C{cid}", full_name=f"Guest {cid}",
                 email=f"{cid}@x.test", mobile="9000000000")
    s.add(c); s.flush()
    return c


def _review(s, *, item_id=HOTEL, item_type="hotel", rating=5, status="approved",
            comment="Nice", when=None, cust=None):
    c = cust or _cust(s)
    r = CustomerReview(
        customer_review_id=next(_ids), customer_id=c.customer_id,
        item_type=item_type, item_id=item_id, rating=rating, comment=comment,
        status=status, created_at=when or dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc),
    )
    s.add(r); s.flush()
    return r


# ----------------------------------------------------------------- summary
def test_summary_counts_and_averages_approved_only(session):
    _review(session, rating=5, status="approved")
    _review(session, rating=4, status="approved")
    _review(session, rating=3, status="approved")
    _review(session, rating=1, status="pending")     # excluded
    _review(session, rating=1, status="rejected")    # excluded
    _review(session, rating=1, item_id=OTHER_HOTEL)  # excluded (other hotel)
    out = acct.review_summary_for_item(session, "hotel", HOTEL)
    assert out["count"] == 3
    assert out["average"] == 4.0                      # (5+4+3)/3
    assert out["distribution"] == {1: 0, 2: 0, 3: 1, 4: 1, 5: 1}


def test_summary_is_empty_when_no_approved_reviews(session):
    _review(session, status="pending")
    _review(session, status="rejected")
    out = acct.review_summary_for_item(session, "hotel", HOTEL)
    assert out["count"] == 0
    assert out["average"] is None                     # never a borrowed/seed number
    assert out["distribution"] == {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}


def test_summary_is_scoped_to_the_hotel(session):
    _review(session, item_id=HOTEL, rating=5)
    _review(session, item_id=OTHER_HOTEL, rating=2)
    assert acct.review_summary_for_item(session, "hotel", HOTEL)["count"] == 1
    assert acct.review_summary_for_item(session, "hotel", OTHER_HOTEL)["average"] == 2.0


# ----------------------------------------------------------------- list
def test_list_returns_approved_for_the_hotel_newest_first(session):
    a = _review(session, rating=5, status="approved", comment="A",
                when=dt.datetime(2026, 2, 1, tzinfo=dt.timezone.utc))
    b = _review(session, rating=4, status="approved", comment="B",
                when=dt.datetime(2026, 3, 1, tzinfo=dt.timezone.utc))
    _review(session, status="pending", comment="hidden")
    _review(session, status="rejected", comment="hidden")
    _review(session, item_id=OTHER_HOTEL, comment="other")
    rows = acct.list_reviews_for_item(session, "hotel", HOTEL)
    assert [r["comment"] for r in rows] == ["B", "A"]      # newest first
    assert all(r["status"] == "approved" for r in rows)
    assert all(r["item_id"] == HOTEL for r in rows)
    assert all(r.get("user_name") for r in rows)           # reviewer attributed


def test_list_paginates_with_limit_and_offset(session):
    for i in range(5):
        _review(session, rating=5, comment=f"r{i}",
                when=dt.datetime(2026, 1, i + 1, tzinfo=dt.timezone.utc))
    page1 = acct.list_reviews_for_item(session, "hotel", HOTEL, limit=2, offset=0)
    page2 = acct.list_reviews_for_item(session, "hotel", HOTEL, limit=2, offset=2)
    assert [r["comment"] for r in page1] == ["r4", "r3"]
    assert [r["comment"] for r in page2] == ["r2", "r1"]
    # No limit → the whole (unchanged default used by the flight page).
    assert len(acct.list_reviews_for_item(session, "hotel", HOTEL)) == 5


def test_list_is_empty_when_none_approved(session):
    _review(session, status="pending")
    assert acct.list_reviews_for_item(session, "hotel", HOTEL) == []


# ----------------------------------------------------------------- moderation preserved
def test_a_pending_review_is_invisible_until_approved(session):
    r = _review(session, status="pending", rating=5)
    assert acct.list_reviews_for_item(session, "hotel", HOTEL) == []
    assert acct.review_summary_for_item(session, "hotel", HOTEL)["count"] == 0
    # The admin desk approving it (the only way it becomes public) — modelled by
    # the status move the moderation service makes — reveals it.
    r.status = "approved"; session.flush()
    assert acct.review_summary_for_item(session, "hotel", HOTEL)["count"] == 1
    assert len(acct.list_reviews_for_item(session, "hotel", HOTEL)) == 1


# ----------------------------------------------------------------- HTTP
@pytest.fixture()
def client(session):
    app = FastAPI()
    app.include_router(customer_account.router)
    Session = sessionmaker(bind=session._engine_for_client)

    def _db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _db
    return TestClient(app, raise_server_exceptions=True)


def test_http_summary_and_list_expose_only_approved(client, session):
    _review(session, rating=5, status="approved", comment="great")
    _review(session, rating=3, status="approved", comment="ok")
    _review(session, rating=1, status="pending", comment="spam")
    session.commit()

    s = client.get("/api/customer/reviews/summary", params={"item_type": "hotel", "item_id": HOTEL})
    assert s.status_code == 200
    body = s.json()
    assert body["count"] == 2 and body["average"] == 4.0
    assert body["distribution"]["5"] == 1 and body["distribution"]["3"] == 1

    lst = client.get("/api/customer/reviews", params={"item_type": "hotel", "item_id": HOTEL, "limit": 1})
    assert lst.status_code == 200
    rows = lst.json()
    assert len(rows) == 1 and rows[0]["status"] == "approved"
    assert "spam" not in [r.get("comment") for r in rows]
