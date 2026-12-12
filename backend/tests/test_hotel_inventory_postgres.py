"""Hotel inventory CONCURRENCY against a real PostgreSQL — the part SQLite cannot
show. SQLite ignores ``SELECT ... FOR UPDATE``, so the SQLite suite proves the
availability logic but not the lock that makes concurrent reserves safe.

Runs only when ``HOTEL_INVENTORY_PG_URL`` points at a database migrated to head.
The sanctioned way to get one past the test-DB guard is the disposable Phase-13
mode::

    # a throwaway postgres on 127.0.0.1:55434 as phase13_admin / jackpots_phase13_test
    DATABASE_URL=postgresql+psycopg2://phase13_admin:pw@127.0.0.1:55434/jackpots_phase13_test \
    HOTEL_INVENTORY_PG_URL=$DATABASE_URL PHASE13_PG=1 JWT_SECRET_KEY=... \
    python -m pytest tests/test_hotel_inventory_postgres.py

Each thread gets its OWN session/connection to the same database; no provider and
no payment gateway is touched — only the catalogue and the reservation ledger.
"""
from __future__ import annotations

import datetime as dt
import os
import threading
import time

import pytest

URL = os.environ.get("HOTEL_INVENTORY_PG_URL")
pytestmark = pytest.mark.skipif(
    not URL, reason="HOTEL_INVENTORY_PG_URL not set (needs a migrated PostgreSQL)"
)

if URL:
    from sqlalchemy import create_engine, func, select
    from sqlalchemy.orm import sessionmaker

    from app.models_customer import (
        Customer,
        CustomerBookingStatus,
        CustomerHotel,
        CustomerHotelBooking,
        CustomerHotelBookingReservation,
        CustomerHotelRatePlan,
        CustomerHotelRoom,
    )
    from app.services import customer_hotel_booking_service as bookings
    from app.services import customer_hotel_inventory_service as inventory

    _ENGINE = create_engine(URL, pool_size=20, max_overflow=20, future=True)
    Session = sessionmaker(bind=_ENGINE, expire_on_commit=False)

    # Time-seeded so re-runs against the same persistent database never collide
    # with rows a previous run left behind (ids and the unique mobile/email).
    _SEQ = {"n": 7_000_000_000 + (int(time.time() * 1000) % 1_000_000_000)}

    def _next() -> int:
        _SEQ["n"] += 1
        return _SEQ["n"]

    CHECK_IN = dt.date.today() + dt.timedelta(days=30)
    CHECK_OUT = CHECK_IN + dt.timedelta(days=1)   # one night
    GUEST = {"guest_type": "adult", "first_name": "Asha", "last_name": "Rao", "is_contact": True}


def _seed_room(allotment: int) -> tuple[int, int, int]:
    """A fresh customer + hotel + room with ``total_inventory = allotment`` and no
    inventory override (so the night's allotment defaults to that). Returns
    (customer_id, hotel_id, room_id)."""
    s = Session()
    try:
        cid, hid, rid = _next(), _next(), _next()
        s.add(Customer(customer_id=cid, customer_code=f"C{cid}", full_name="QA Race",
                       email=f"race{cid}@tt-qa.com", mobile=f"9{cid % 1000000000:09d}"))
        s.add(CustomerHotel(customer_hotel_id=hid, name="Race Hotel",
                            location="Test, Hyderabad", star_rating=3, amenities=[],
                            images=[], is_active=True, price_per_night=1000))
        s.add(CustomerHotelRoom(
            customer_hotel_room_id=rid, hotel_id=hid, code=f"R{rid}", name="Deluxe",
            base_price_per_night=1000, meal_plan="Room only", max_guests=3, perks=[],
            total_inventory=allotment, is_active=True,
        ))
        s.commit()
        return cid, hid, rid
    finally:
        s.close()


def _stay(hid: int, rid: int) -> dict:
    return {"hotel_id": hid, "room_id": rid, "check_in": CHECK_IN, "check_out": CHECK_OUT,
            "rooms_count": 1, "adults": 2, "children": 0, "child_ages": [], "room_ids": []}


def _active_consumption(rid: int, on: dt.date) -> int:
    s = Session()
    try:
        now = dt.datetime.now(dt.timezone.utc)
        return int(s.execute(
            select(func.coalesce(func.sum(CustomerHotelBookingReservation.quantity), 0)).where(
                CustomerHotelBookingReservation.room_id == rid,
                CustomerHotelBookingReservation.stay_date == on,
                CustomerHotelBookingReservation.status.in_(("held", "confirmed")),
                # expired holds do not count
                (CustomerHotelBookingReservation.status == "confirmed")
                | (CustomerHotelBookingReservation.expires_at > now),
            )
        ).scalar_one())
    finally:
        s.close()


def _run_parallel(fn, n: int) -> list:
    """Run ``fn(i)`` on ``n`` threads released together for maximum contention."""
    barrier = threading.Barrier(n)
    out: list = [None] * n

    def _worker(i):
        barrier.wait()
        out[i] = fn(i)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


# ---------------------------------------------------------------------------
def test_last_room_exactly_one_winner():
    """N bookings race for the ONLY room on the night. Exactly one succeeds; the
    rest get a controlled unavailable; inventory never goes negative."""
    cid, hid, rid = _seed_room(allotment=1)

    def attempt(_i):
        s = Session()
        try:
            b = bookings.create_booking(s, s.get(Customer, cid),
                                        {"stay": _stay(hid, rid), "guests": [dict(GUEST)]})
            s.commit()
            return ("ok", b.booking_ref)
        except bookings.HotelBookingError:
            s.rollback()
            return ("unavailable", None)
        except Exception as exc:  # pragma: no cover - surfaced in the assert
            s.rollback()
            return ("error", repr(exc))
        finally:
            s.close()

    results = _run_parallel(attempt, 8)
    kinds = [r[0] for r in results]
    assert kinds.count("ok") == 1, results
    assert kinds.count("error") == 0, results
    assert kinds.count("unavailable") == 7, results
    # The ledger shows exactly one room taken for the night — never two, never -1.
    assert _active_consumption(rid, CHECK_IN) == 1


def test_concurrent_multi_room_requests_do_not_oversell():
    """Two rooms exist; two bookings each want BOTH. Only one can get both; the
    other must fail as a whole (no partial single-room booking left behind)."""
    cid, hid, rid = _seed_room(allotment=2)

    def attempt(_i):
        s = Session()
        try:
            stay = dict(_stay(hid, rid), rooms_count=2, room_ids=[rid, rid])
            b = bookings.create_booking(s, s.get(Customer, cid), {"stay": stay, "guests": [dict(GUEST)]})
            s.commit()
            return "ok"
        except bookings.HotelBookingError:
            s.rollback()
            return "unavailable"
        except Exception as exc:  # pragma: no cover
            s.rollback()
            return f"error:{exc!r}"
        finally:
            s.close()

    results = _run_parallel(attempt, 6)
    assert results.count("ok") == 1, results
    assert all(r in ("ok", "unavailable") for r in results), results
    # Exactly two rooms taken (the one winner's pair); never 3 or 4.
    assert _active_consumption(rid, CHECK_IN) == 2


def test_concurrent_cancellation_restores_once():
    """One booking holds the only room; two threads cancel it at once. The night
    is restored EXACTLY once (available back to 1, never 2), no negative, no
    lingering active reservation."""
    cid, hid, rid = _seed_room(allotment=1)
    # Make one booking that holds the room.
    s0 = Session()
    booking = bookings.create_booking(s0, s0.get(Customer, cid),
                                      {"stay": _stay(hid, rid), "guests": [dict(GUEST)]})
    s0.commit()
    ref = booking.booking_ref
    s0.close()
    assert _active_consumption(rid, CHECK_IN) == 1

    def cancel(_i):
        s = Session()
        try:
            b = s.execute(select(CustomerHotelBooking).where(
                CustomerHotelBooking.booking_ref == ref)).scalar_one()
            bookings.cancel(s, b)
            s.commit()
            return "ok"
        except bookings.HotelBookingError:
            s.rollback()
            return "already"
        except Exception as exc:  # pragma: no cover
            s.rollback()
            return f"error:{exc!r}"
        finally:
            s.close()

    results = _run_parallel(cancel, 5)
    assert all(r in ("ok", "already") for r in results), results
    # Restored exactly once: the night is free again and nothing is still held.
    assert _active_consumption(rid, CHECK_IN) == 0


# ---------------------------------------------------------------------------
# H2 Phase 1 safety fix — a lapsed hold cannot be confirmed into an oversell,
# proved under the REAL FOR UPDATE lock.
# ---------------------------------------------------------------------------
def _lapse_hold(booking_id: int) -> None:
    s = Session()
    try:
        r = s.execute(select(CustomerHotelBookingReservation).where(
            CustomerHotelBookingReservation.hotel_booking_id == booking_id)).scalars().all()
        for row in r:
            row.expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
        s.commit()
    finally:
        s.close()


def test_late_confirm_cannot_oversell_under_lock():
    """A holds the only room and its hold lapses; B takes and confirms the freed
    room; A's late confirmation is refused under the real row lock — the ledger
    never shows two confirmed rows on the one room."""
    cid, hid, rid = _seed_room(allotment=1)
    s = Session()
    a = bookings.create_booking(s, s.get(Customer, cid),
                                {"stay": _stay(hid, rid), "guests": [dict(GUEST)]})
    s.commit()
    aid = a.customer_hotel_booking_id
    s.close()
    _lapse_hold(aid)

    # B legitimately takes the freed room and confirms it.
    s2 = Session()
    b = bookings.create_booking(s2, s2.get(Customer, cid),
                                {"stay": _stay(hid, rid), "guests": [dict(GUEST)]})
    inventory.confirm_reservations(s2, b.customer_hotel_booking_id)
    s2.commit()
    s2.close()

    # A's late confirmation must raise and promote nothing.
    s3 = Session()
    try:
        raised = False
        try:
            inventory.confirm_reservations(s3, aid)
            s3.commit()
        except inventory.HotelReservationUnfulfillable:
            raised = True
            s3.rollback()
        assert raised, "expired, lost hold was wrongly confirmable"
    finally:
        s3.close()
    assert _active_consumption(rid, CHECK_IN) == 1


def test_concurrent_confirm_and_new_booking_never_oversell():
    """A's hold on the only room has lapsed. One thread confirms A's expired hold;
    another books B and confirms it. Under the lock exactly ONE can win — never
    both — and the ledger shows exactly one room taken."""
    cid, hid, rid = _seed_room(allotment=1)
    s = Session()
    a = bookings.create_booking(s, s.get(Customer, cid),
                                {"stay": _stay(hid, rid), "guests": [dict(GUEST)]})
    s.commit()
    aid = a.customer_hotel_booking_id
    s.close()
    _lapse_hold(aid)

    def confirm_a(_i):
        s = Session()
        try:
            inventory.confirm_reservations(s, aid)
            s.commit()
            return "a_won"
        except inventory.HotelReservationUnfulfillable:
            s.rollback()
            return "a_refused"
        except Exception as exc:  # pragma: no cover
            s.rollback()
            return f"error:{exc!r}"
        finally:
            s.close()

    def book_b(_i):
        s = Session()
        try:
            b = bookings.create_booking(s, s.get(Customer, cid),
                                        {"stay": _stay(hid, rid), "guests": [dict(GUEST)]})
            inventory.confirm_reservations(s, b.customer_hotel_booking_id)
            s.commit()
            return "b_won"
        except (bookings.HotelBookingError, inventory.HotelReservationUnfulfillable):
            s.rollback()
            return "b_refused"
        except Exception as exc:  # pragma: no cover
            s.rollback()
            return f"error:{exc!r}"
        finally:
            s.close()

    results = _run_parallel(lambda i: confirm_a(i) if i == 0 else book_b(i), 2)
    assert all(not str(r).startswith("error") for r in results), results
    assert "a_won" in results or "b_won" in results, results
    # Whoever won, the room is taken exactly once — never two confirmed rows.
    assert _active_consumption(rid, CHECK_IN) == 1, results


# ---------------------------------------------------------------------------
# H2 Phase 2 — rate plans share the room's inventory, under the REAL lock.
# A plan holds no stock of its own (reservations key on room_id), so two
# bookings on DIFFERENT plans of the SAME room must contend for the one night.
# ---------------------------------------------------------------------------
def _seed_room_with_two_plans(allotment: int) -> tuple[int, int, int, int, int]:
    """A customer + hotel + room (``total_inventory = allotment``) carrying two
    distinct rate plans. Returns (customer_id, hotel_id, room_id, plan_a, plan_b)."""
    s = Session()
    try:
        cid, hid, rid = _next(), _next(), _next()
        pa, pb = _next(), _next()
        s.add(Customer(customer_id=cid, customer_code=f"C{cid}", full_name="QA RP Race",
                       email=f"rprace{cid}@tt-qa.com", mobile=f"9{cid % 1000000000:09d}"))
        s.add(CustomerHotel(customer_hotel_id=hid, name="RP Race Hotel",
                            location="Test, Hyderabad", star_rating=3, amenities=[],
                            images=[], is_active=True, price_per_night=1000))
        s.add(CustomerHotelRoom(
            customer_hotel_room_id=rid, hotel_id=hid, code=f"R{rid}", name="Deluxe",
            base_price_per_night=1000, meal_plan="Room only", max_guests=3, perks=[],
            total_inventory=allotment, is_active=True,
        ))
        s.add(CustomerHotelRatePlan(
            customer_hotel_rate_plan_id=pa, room_id=rid, code="RO", name="Room Only",
            meal_plan="Room only", price_per_night=1000, is_active=True))
        s.add(CustomerHotelRatePlan(
            customer_hotel_rate_plan_id=pb, room_id=rid, code="BB", name="Breakfast",
            meal_plan="Breakfast", price_per_night=1400, is_active=True))
        s.commit()
        return cid, hid, rid, pa, pb
    finally:
        s.close()


def test_cross_rate_plan_bookings_share_one_room_and_exactly_one_wins():
    """Eight bookings race for the ONLY room on the night, split across two rate
    plans of that same room. Exactly one wins regardless of which plan it chose;
    the room's single night is never oversold to two plans."""
    cid, hid, rid, pa, pb = _seed_room_with_two_plans(allotment=1)

    def attempt(i):
        plan = pa if i % 2 == 0 else pb
        s = Session()
        try:
            stay = dict(_stay(hid, rid),
                        room_selections=[{"room_id": rid, "rate_plan_id": plan}])
            b = bookings.create_booking(s, s.get(Customer, cid),
                                        {"stay": stay, "guests": [dict(GUEST)]})
            s.commit()
            return ("ok", b.customer_hotel_booking_id)
        except bookings.HotelBookingError:
            s.rollback()
            return ("unavailable", None)
        except Exception as exc:  # pragma: no cover - surfaced in the assert
            s.rollback()
            return ("error", repr(exc))
        finally:
            s.close()

    results = _run_parallel(attempt, 8)
    kinds = [r[0] for r in results]
    assert kinds.count("error") == 0, results
    assert kinds.count("ok") == 1, results
    assert kinds.count("unavailable") == 7, results
    # The ledger shows the single night taken exactly once across BOTH plans.
    assert _active_consumption(rid, CHECK_IN) == 1


def test_two_plans_on_two_room_stock_both_win_and_snapshot_their_own_terms():
    """With two rooms of stock, two concurrent bookings on different plans both
    succeed (the stock covers both) and each freezes its OWN plan's snapshot —
    proving plans share inventory without sharing terms."""
    cid, hid, rid, pa, pb = _seed_room_with_two_plans(allotment=2)

    def attempt(i):
        plan = pa if i == 0 else pb
        s = Session()
        try:
            stay = dict(_stay(hid, rid),
                        room_selections=[{"room_id": rid, "rate_plan_id": plan}])
            b = bookings.create_booking(s, s.get(Customer, cid),
                                        {"stay": stay, "guests": [dict(GUEST)]})
            s.commit()
            return b.customer_hotel_booking_id
        except Exception as exc:  # pragma: no cover
            s.rollback()
            return f"error:{exc!r}"
        finally:
            s.close()

    results = _run_parallel(attempt, 2)
    assert all(isinstance(r, int) for r in results), results
    assert _active_consumption(rid, CHECK_IN) == 2
    # Each booking kept its own plan's meal snapshot.
    s = Session()
    try:
        from app.models_customer import CustomerHotelBookingRoom
        codes = set()
        for bid in results:
            row = s.execute(select(CustomerHotelBookingRoom).where(
                CustomerHotelBookingRoom.hotel_booking_id == bid)).scalar_one()
            codes.add(row.rate_plan_code)
        assert codes == {"RO", "BB"}
    finally:
        s.close()
