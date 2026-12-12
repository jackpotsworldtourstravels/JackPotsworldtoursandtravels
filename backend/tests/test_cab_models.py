"""Cab Booking, Stage 1: the models' constraints and migration 0110's shape.

Runs on the shared SQLite harness (see conftest.py). The models mirror every
CHECK, unique and partial-unique index migration 0110 creates, so a row the
database would reject in production is rejected here too. Postgres-only parts
(the coupon trip_types regex, the shared CHECK swap, the seed and the
downgrade guard) are exercised by the temporary-Postgres migration run, and
their declared values are checked statically below.
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import pathlib
import re

import pytest
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models_customer import (
    CAB_BOOKING_STATUSES,
    CAB_CATEGORIES,
    CAB_TRIP_TYPES,
    CAB_TRIPJACK_ATTEMPT_OPERATIONS,
    CAB_TRIPJACK_ATTEMPT_OUTCOMES,
    CAB_TRIPJACK_BOOKING_STATUSES,
    CAB_TRIPJACK_CANCELLATION_STATUSES,
    Base,
    Customer,
    CustomerBookingNotification,
    CustomerCabBooking,
    CustomerCabBookingEvent,
    CustomerCabBookingPayment,
    CustomerCabDriver,
    CustomerCabFareRule,
    CustomerCabModel,
    CustomerCabPricingSettings,
    CustomerCabRentalPackage,
    CustomerCabSupplier,
    CustomerCabTripJackAttempt,
    CustomerCabVehicle,
    CustomerCoupon,
)
from tests.conftest import _next_id

CAB_TABLES = [
    CustomerCabSupplier.__table__,
    CustomerCabModel.__table__,
    CustomerCabVehicle.__table__,
    CustomerCabDriver.__table__,
    CustomerCabFareRule.__table__,
    CustomerCabPricingSettings.__table__,
    CustomerCabRentalPackage.__table__,
    CustomerCabBooking.__table__,
    CustomerCabBookingPayment.__table__,
    CustomerCabBookingEvent.__table__,
    CustomerCabTripJackAttempt.__table__,
]

MIGRATION = pathlib.Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0110_cab_booking.py"
#: 0113 is the first of these follow-ups to create a NEW table
#: (customer_cab_tripjack_attempts), not just add columns to an 0110 one — so
#: it is excluded from the 0110-vs-CAB_TABLES table-name comparison below,
#: the same way 0112 never needed to be: that comparison is about what 0110
#: itself creates in one transaction, not everything the cab product has
#: grown since.
MIGRATION_0113 = (
    pathlib.Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0113_tripjack_cab_state_machine.py"
)
FRONTEND_JS = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "assets" / "js"


def _load_migration():
    spec = importlib.util.spec_from_file_location("mig_0110_cab_booking", MIGRATION)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def cab_db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):  # SQLite ignores FKs unless asked.
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(
        engine, tables=[Customer.__table__, CustomerBookingNotification.__table__, *CAB_TABLES],
    )
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def cab_customer(cab_db):
    n = _next_id()
    c = Customer(
        customer_id=n, customer_code=f"CUST{n}", full_name="Cab Rider",
        email=f"rider{n}@example.test", mobile=f"9{n:09d}"[:10],
    )
    cab_db.add(c)
    cab_db.commit()  # committed, so a test's rollback after an expected error keeps it
    return c


def _supplier(db, code="own", **kw):
    s = CustomerCabSupplier(customer_cab_supplier_id=_next_id(), code=code, name="Own Fleet", **kw)
    db.add(s)
    db.flush()
    return s


def _vehicle(db, supplier, reg="AP39TA1234", **kw):
    v = CustomerCabVehicle(
        customer_cab_vehicle_id=_next_id(), supplier_id=supplier.customer_cab_supplier_id,
        registration_no=reg, registration_norm=reg.replace(" ", "").upper(),
        category=kw.pop("category", "sedan"), seats=kw.pop("seats", 4), **kw,
    )
    db.add(v)
    db.flush()
    return v


def _driver(db, supplier, licence="TS0920180041127", **kw):
    d = CustomerCabDriver(
        customer_cab_driver_id=_next_id(), supplier_id=supplier.customer_cab_supplier_id,
        full_name="Ramesh Goud", phone="+91 9849031125",
        licence_no=licence, licence_norm=licence.replace(" ", "").upper(), **kw,
    )
    db.add(d)
    db.flush()
    return d


def _booking(db, customer, *, ref=None, **kw):
    fields = dict(
        customer_cab_booking_id=_next_id(),
        booking_ref=ref or f"JPC{_next_id():06d}",
        customer_id=customer.customer_id,
        trip_type="oneway",
        pickup_name="Hyderabad", drop_name="Vijayawada",
        pickup_at=dt.datetime(2026, 12, 20, 9, 0, tzinfo=dt.timezone.utc),
        model_code="dzire", model_name="Maruti Suzuki Swift Dzire", category="sedan", seats=4,
        contact_name="Cab Rider", contact_phone="+91 9123456780",
        distance_km=275, base_fare=300, km_charge=3575, subtotal=3875, gst_pct=5, gst=194,
        total_amount=4069,
    )
    fields.update(kw)
    b = CustomerCabBooking(**fields)
    db.add(b)
    db.flush()
    return b


def _rejects(db, fn):
    with pytest.raises(IntegrityError):
        fn()
    db.rollback()


# ---------------------------------------------------------------------------
# Schema shape
# ---------------------------------------------------------------------------
def test_all_eleven_cab_tables_create(cab_db):
    names = set(inspect(cab_db.get_bind()).get_table_names())
    assert {t.name for t in CAB_TABLES} <= names
    assert len(CAB_TABLES) == 11


def test_coupon_has_nullable_trip_types():
    col = CustomerCoupon.__table__.c.trip_types
    assert col.nullable is True


# ---------------------------------------------------------------------------
# Bookings
# ---------------------------------------------------------------------------
def test_valid_booking_round_trips(cab_db, cab_customer):
    b = _booking(cab_db, cab_customer, ref="JPC000123", fare_breakdown={"gst": 194})
    cab_db.commit()
    got = cab_db.get(CustomerCabBooking, b.customer_cab_booking_id)
    assert got.status == "pending" and got.product_type == "cab" and got.currency == "INR"


@pytest.mark.parametrize("bad", [
    dict(status="paid"),
    dict(trip_type="shuttle"),
    dict(category="bus"),
    dict(passengers=0),
    dict(passengers=8),
    dict(airport_direction="sideways"),
    dict(cancelled_by="driver"),
    dict(total_amount=-1),
    dict(discount=-5),
    dict(drop_name=None),                                    # one-way needs a drop
    dict(trip_type="rental", drop_name=None),                # rental needs a package
    dict(trip_type="airport"),                               # airport needs a direction
    dict(return_date=dt.date(2026, 12, 22)),                 # return only on round trips
])
def test_booking_checks_reject(cab_db, cab_customer, bad):
    _rejects(cab_db, lambda: _booking(cab_db, cab_customer, **bad))


@pytest.mark.parametrize("ok", [
    dict(trip_type="rental", drop_name=None, rental_package_code="8h80"),
    dict(trip_type="airport", airport_direction="to_airport"),
    dict(trip_type="round", return_date=dt.date(2026, 12, 22)),
    dict(passengers=7, seats=7, model_code="innova", model_name="Toyota Innova", category="suv",
         status="no_show"),
])
def test_booking_checks_accept_valid_variants(cab_db, cab_customer, ok):
    _booking(cab_db, cab_customer, **ok)


@pytest.mark.parametrize("status", CAB_BOOKING_STATUSES)
def test_every_booking_status_is_allowed(cab_db, cab_customer, status):
    _booking(cab_db, cab_customer, status=status)


def test_booking_ref_is_unique(cab_db, cab_customer):
    _booking(cab_db, cab_customer, ref="JPC000001")
    _rejects(cab_db, lambda: _booking(cab_db, cab_customer, ref="JPC000001"))


def test_booking_idempotency_unique_per_customer_only_when_set(cab_db, cab_customer):
    _booking(cab_db, cab_customer, idempotency_key="k1")
    _booking(cab_db, cab_customer, idempotency_key=None)
    _booking(cab_db, cab_customer, idempotency_key=None)       # NULLs never collide
    _rejects(cab_db, lambda: _booking(cab_db, cab_customer, idempotency_key="k1"))


def test_same_idempotency_key_allowed_for_another_customer(cab_db, cab_customer):
    other = Customer(customer_id=_next_id(), customer_code="CUSTX", full_name="Other",
                     email="other@example.test", mobile="9111111111")
    cab_db.add(other)
    cab_db.flush()
    _booking(cab_db, cab_customer, idempotency_key="same")
    _booking(cab_db, other, idempotency_key="same")


def test_booking_needs_a_real_customer(cab_db):
    ghost = Customer(customer_id=999_999)  # never inserted
    _rejects(cab_db, lambda: _booking(cab_db, ghost))


# ---------------------------------------------------------------------------
# Payments
# ---------------------------------------------------------------------------
def _payment(db, booking, **kw):
    p = CustomerCabBookingPayment(
        customer_cab_booking_payment_id=_next_id(), cab_booking_id=booking.customer_cab_booking_id,
        method=kw.pop("method", "upi"), amount=kw.pop("amount", 4069), **kw,
    )
    db.add(p)
    db.flush()
    return p


def test_payment_defaults_to_pending(cab_db, cab_customer):
    p = _payment(cab_db, _booking(cab_db, cab_customer))
    assert p.status == "pending"


def test_payment_partial_unique_indexes(cab_db, cab_customer):
    b = _booking(cab_db, cab_customer)
    _payment(cab_db, b, provider="hdfc", provider_order_id="O1", provider_payment_id="P1", idempotency_key="i1")
    _payment(cab_db, b, provider="hdfc")                                   # all NULL: fine
    _payment(cab_db, b, provider="hdfc")
    _rejects(cab_db, lambda: _payment(cab_db, b, provider="hdfc", provider_payment_id="P1"))
    b = _booking(cab_db, cab_customer)
    _payment(cab_db, b, provider="hdfc", provider_order_id="O1x")
    _rejects(cab_db, lambda: _payment(cab_db, b, provider="hdfc", provider_order_id="O1x"))
    b = _booking(cab_db, cab_customer)
    _payment(cab_db, b, idempotency_key="i1")
    _rejects(cab_db, lambda: _payment(cab_db, b, idempotency_key="i1"))


def test_payment_amount_non_negative(cab_db, cab_customer):
    b = _booking(cab_db, cab_customer)
    _rejects(cab_db, lambda: _payment(cab_db, b, amount=-1))


def test_deleting_booking_cascades_payments_and_events(cab_db, cab_customer):
    b = _booking(cab_db, cab_customer)
    _payment(cab_db, b)
    cab_db.add(CustomerCabBookingEvent(
        customer_cab_booking_event_id=_next_id(), cab_booking_id=b.customer_cab_booking_id,
        event_type="created", to_status="pending", actor_type="customer",
    ))
    cab_db.commit()
    cab_db.delete(b)
    cab_db.commit()
    assert cab_db.query(CustomerCabBookingPayment).count() == 0
    assert cab_db.query(CustomerCabBookingEvent).count() == 0


def test_event_actor_check(cab_db, cab_customer):
    b = _booking(cab_db, cab_customer)

    def bad():
        cab_db.add(CustomerCabBookingEvent(
            customer_cab_booking_event_id=_next_id(), cab_booking_id=b.customer_cab_booking_id,
            event_type="note", actor_type="driver",
        ))
        cab_db.flush()
    _rejects(cab_db, bad)


# ---------------------------------------------------------------------------
# Fleet
# ---------------------------------------------------------------------------
def test_supplier_checks(cab_db):
    _supplier(cab_db, code="a", gstin="37AAHFG6612L1Z4", commission_pct=10)
    _rejects(cab_db, lambda: _supplier(cab_db, code="a"))                       # duplicate code
    _rejects(cab_db, lambda: _supplier(cab_db, code="b", status="paused"))
    _rejects(cab_db, lambda: _supplier(cab_db, code="c", gstin="SHORT"))
    _rejects(cab_db, lambda: _supplier(cab_db, code="d", commission_pct=101))


def test_vehicle_registration_unique_after_normalising(cab_db):
    s = _supplier(cab_db)
    _vehicle(cab_db, s, reg="AP 39 TA 1234")
    _rejects(cab_db, lambda: _vehicle(cab_db, s, reg="ap39ta1234"))


@pytest.mark.parametrize("bad", [
    dict(category="bus"), dict(availability="sold"), dict(seats=0), dict(year=1980), dict(luggage=-1),
])
def test_vehicle_checks(cab_db, bad):
    s = _supplier(cab_db)
    _rejects(cab_db, lambda: _vehicle(cab_db, s, **bad))


def test_driver_licence_unique_and_checks(cab_db):
    s = _supplier(cab_db)
    _driver(cab_db, s, licence="TS09 2018 0041127")
    _rejects(cab_db, lambda: _driver(cab_db, s, licence="ts0920180041127"))
    _rejects(cab_db, lambda: _driver(cab_db, s, licence="X1", availability="asleep"))
    _rejects(cab_db, lambda: _driver(cab_db, s, licence="X2", rating=6))


def test_supplier_with_fleet_cannot_be_deleted(cab_db):
    s = _supplier(cab_db)
    _vehicle(cab_db, s)
    cab_db.commit()
    cab_db.delete(s)
    _rejects(cab_db, cab_db.commit)


def test_assignment_cleared_when_driver_or_vehicle_removed(cab_db, cab_customer):
    s = _supplier(cab_db)
    v = _vehicle(cab_db, s)
    d = _driver(cab_db, s, vehicle_id=v.customer_cab_vehicle_id)
    b = _booking(cab_db, cab_customer, status="driver_assigned", supplier_id=s.customer_cab_supplier_id,
                 vehicle_id=v.customer_cab_vehicle_id, driver_id=d.customer_cab_driver_id)
    cab_db.commit()
    bind = cab_db.get_bind()
    with bind.begin() as conn:  # raw deletes, so the DB's ON DELETE SET NULL acts
        conn.exec_driver_sql("DELETE FROM customer_cab_drivers")
        conn.exec_driver_sql("DELETE FROM customer_cab_vehicles")
    cab_db.expire_all()
    got = cab_db.get(CustomerCabBooking, b.customer_cab_booking_id)
    assert got.driver_id is None and got.vehicle_id is None
    assert got.supplier_id == s.customer_cab_supplier_id
    assert got.model_name == "Maruti Suzuki Swift Dzire"   # the snapshot survives


# ---------------------------------------------------------------------------
# Pricing reference data
# ---------------------------------------------------------------------------
def test_one_fare_rule_per_category(cab_db):
    def add(cat, **kw):
        cab_db.add(CustomerCabFareRule(
            customer_cab_fare_rule_id=_next_id(), category=cat,
            base_fare=kw.get("base_fare", 300), per_km=13,
        ))
        cab_db.flush()
    add("sedan")
    _rejects(cab_db, lambda: add("sedan"))
    _rejects(cab_db, lambda: add("bus"))
    _rejects(cab_db, lambda: add("suv", base_fare=-1))


def test_pricing_settings_is_a_single_valid_row(cab_db):
    cab_db.add(CustomerCabPricingSettings())
    cab_db.flush()

    def second():
        cab_db.add(CustomerCabPricingSettings(customer_cab_pricing_settings_id=2))
        cab_db.flush()
    _rejects(cab_db, second)

    def bad_window():
        row = CustomerCabPricingSettings(free_cancel_hours=1, no_refund_hours=2)
        cab_db.add(row)
        cab_db.flush()
    _rejects(cab_db, bad_window)


def test_model_and_rental_package_checks(cab_db):
    def model(**kw):
        cab_db.add(CustomerCabModel(
            customer_cab_model_id=_next_id(), code=kw.pop("code", "x"), name="X",
            category=kw.pop("category", "sedan"), seats=kw.pop("seats", 4), **kw,
        ))
        cab_db.flush()
    model(code="ok")
    _rejects(cab_db, lambda: model(code="ok"))
    _rejects(cab_db, lambda: model(code="m1", fare_multiplier=0))
    _rejects(cab_db, lambda: model(code="m2", category="van"))

    def pkg(code, hours=4, km=40):
        cab_db.add(CustomerCabRentalPackage(
            customer_cab_rental_package_id=_next_id(), code=code, hours=hours, included_km=km,
        ))
        cab_db.flush()
    pkg("4h40")
    _rejects(cab_db, lambda: pkg("4h40"))
    _rejects(cab_db, lambda: pkg("0h0", hours=0))


# ---------------------------------------------------------------------------
# Migration 0110, statically
# ---------------------------------------------------------------------------
def test_migration_chain_and_vocabulary_match_models():
    mig = _load_migration()
    assert mig.revision == "0110_cab_booking"
    assert mig.down_revision == "0109_visa_callbacks"
    assert mig.CATEGORIES == CAB_CATEGORIES
    assert mig.TRIP_TYPES == CAB_TRIP_TYPES
    assert mig.BOOKING_STATUSES == CAB_BOOKING_STATUSES
    assert set(mig.TABLES_IN_CREATE_ORDER) == {
        t.name for t in CAB_TABLES
    } - {CustomerCabTripJackAttempt.__tablename__}


def test_migration_0113_chain_and_tripjack_state_vocabulary_match_models():
    spec = importlib.util.spec_from_file_location("mig_0113_tripjack_cab_state_machine", MIGRATION_0113)
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    assert mig.revision == "0113_tripjack_cab_state_machine"
    assert mig.down_revision == "0112_tripjack_cab_supplier"
    assert mig.TRIPJACK_BOOKING_STATUSES == CAB_TRIPJACK_BOOKING_STATUSES
    assert mig.TRIPJACK_CANCELLATION_STATUSES == CAB_TRIPJACK_CANCELLATION_STATUSES
    assert mig.TRIPJACK_ATTEMPT_OPERATIONS == CAB_TRIPJACK_ATTEMPT_OPERATIONS
    assert mig.TRIPJACK_ATTEMPT_OUTCOMES == CAB_TRIPJACK_ATTEMPT_OUTCOMES


def test_migration_widens_shared_checks_and_reuses_payment_enum():
    mig = _load_migration()
    assert mig.NEW_PRODUCTS == ("flight", "hotel", "package", "cab")
    assert mig.NEW_PAYMENT_TABLES[-1] == "customer_cab_booking_payments"
    assert mig.OLD_PAYMENT_TABLES == mig.NEW_PAYMENT_TABLES[:-1]
    assert mig.PAYMENT_STATUS.name == "customer_payment_status_enum"
    assert mig.PAYMENT_STATUS.create_type is False


def test_every_model_constraint_name_appears_in_the_migration():
    """0110 plus the two later, purely-additive TripJack migrations (0112:
    source_supplier + vendor columns, 0113: the booking/payment state machine
    + attempt log) — together these account for every constraint
    ``CustomerCabBooking``'s table carries now."""
    src = MIGRATION.read_text(encoding="utf-8")
    for extra in ("0112_tripjack_cab_supplier.py", "0113_tripjack_cab_state_machine.py"):
        src += (MIGRATION.parent / extra).read_text(encoding="utf-8")
    missing = []
    for table in CAB_TABLES:
        names = [c.name for c in table.constraints if c.name] + [i.name for i in table.indexes]
        missing += [n for n in names if f'"{n}"' not in src]
    assert not missing, missing


# ---------------------------------------------------------------------------
# Review additions: fare arithmetic, capacity, shared outbox, RESTRICT paths
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bad", [
    dict(subtotal=3874),                                 # components don't add up
    dict(total_amount=4070),                             # total != subtotal + gst - discount
    dict(discount=100),                                  # discount not taken off the total
    dict(discount=4070, total_amount=-1),                # discount larger than the fare
    dict(gst_pct=101),
    dict(passengers=5),                                  # 5 people in a 4-seat car
])
def test_fare_and_capacity_checks_reject(cab_db, cab_customer, bad):
    _rejects(cab_db, lambda: _booking(cab_db, cab_customer, **bad))


def test_fare_with_coupon_and_every_component_is_accepted(cab_db, cab_customer):
    # A round trip priced the way cab-data.js priceFor() + withCoupon() would.
    parts = dict(base_fare=300, km_charge=6500, driver_allowance=700, night_charge=250,
                 toll_charge=750, airport_fee=0)
    subtotal = sum(parts.values())
    gst = round(subtotal * 5 / 100)
    _booking(cab_db, cab_customer, trip_type="round", return_date=dt.date(2026, 12, 21),
             subtotal=subtotal, gst=gst, discount=600, total_amount=subtotal + gst - 600,
             coupon_code="JPWOUTSTATION", **parts)


def test_booking_notification_outbox_accepts_cab(cab_db, cab_customer):
    def note(product, channel):
        cab_db.add(CustomerBookingNotification(
            customer_booking_notification_id=_next_id(), booking_ref="JPC000001", product=product,
            customer_id=cab_customer.customer_id, channel=channel, recipient="rider@example.test",
            body="Your cab is booked.",
        ))
        cab_db.flush()
    note("cab", "email")
    _rejects(cab_db, lambda: note("bus", "sms"))


def test_supplier_with_drivers_cannot_be_deleted(cab_db):
    s = _supplier(cab_db)
    _driver(cab_db, s)
    cab_db.commit()
    cab_db.delete(s)
    _rejects(cab_db, cab_db.commit)


def test_customer_with_cab_booking_cannot_be_deleted(cab_db, cab_customer):
    _booking(cab_db, cab_customer)
    cab_db.commit()
    with pytest.raises(IntegrityError):
        with cab_db.get_bind().begin() as conn:
            conn.exec_driver_sql(f"DELETE FROM customers WHERE customer_id = {cab_customer.customer_id}")


# ---------------------------------------------------------------------------
# Seed accuracy. Migration 0110 seeded the rate card the frontend demo shipped
# (cab-data.js, removed in Stage 4 when /cabs moved onto the API). The values
# are pinned here so the seed cannot drift silently.
# ---------------------------------------------------------------------------
FRONTEND_ROOT = FRONTEND_JS.parent.parent


def _frontend(rel):
    path = FRONTEND_ROOT / rel
    if not path.exists():
        pytest.skip(f"{rel} not in this checkout")
    return path.read_text(encoding="utf-8")


def test_seed_models_are_the_shipped_rate_card():
    mig = _load_migration()
    assert [(m[0], m[2], m[3], m[8]) for m in mig.SEED_MODELS] == [
        ("wagonr", "hatchback", 4, 0.85), ("swift", "hatchback", 4, 1.0), ("tiago", "hatchback", 4, 0.96),
        ("aura", "sedan", 4, 0.88), ("dzire", "sedan", 4, 1.0), ("etios", "sedan", 4, 1.04),
        ("ertiga", "suv", 6, 0.92), ("innova", "suv", 7, 1.0), ("crysta", "suv", 7, 1.15),
        ("hycross", "premium", 7, 0.9), ("camry", "premium", 4, 1.0), ("eclass", "premium", 4, 1.45),
    ]


def test_seed_pricing_is_the_shipped_rate_card():
    mig = _load_migration()
    assert mig.SEED_FARES == {
        "hatchback": (250, 11, 300, 200, 150), "sedan": (300, 13, 350, 250, 150),
        "suv": (400, 17, 400, 300, 175), "premium": (800, 28, 500, 400, 200),
    }
    s = mig.SEED_SETTINGS
    assert (s["airport_fee"], s["min_km_per_day"], s["gst_pct"]) == (150, 250, 5)
    assert (s["night_start_hour"], s["night_end_hour"]) == (22, 6)
    assert (s["free_cancel_hours"], s["partial_charge_pct"], s["no_refund_hours"]) == (6, 25, 2)
    assert s["min_lead_minutes"] == 60
    assert mig.SEED_RENTALS == {"4h40": (4, 40), "8h80": (8, 80), "12h120": (12, 120)}


# ---------------------------------------------------------------------------
# Stage 4 guard: the cab screens are server-backed. No browser store, no
# client-side pricing, no demo payments -- the API is the only source.
# ---------------------------------------------------------------------------
CAB_SCREENS = ("assets/js/cabs.js", "assets/js/admin-cab.js", "assets/js/my-bookings.js")


def test_cab_demo_store_is_gone():
    assert not (FRONTEND_JS / "cab-data.js").exists()
    for page in ("cabs.html", "my-bookings.html", "admin/index.html"):
        assert "cab-data.js" not in _frontend(page), page


@pytest.mark.parametrize("rel", CAB_SCREENS)
def test_cab_screens_hold_no_store_prices_or_demo_payments(rel):
    js = _frontend(rel)
    for banned in ("CabStore", "priceFor", "demo_paid", "resetSamples", "DEFAULT_PRICING"):
        assert banned not in js, f"{rel} still references {banned}"
    assert not re.search(r"localStorage\.setItem\([^)]*cab", js, re.I), f"{rel} writes cab data to localStorage"


def test_cab_screens_call_the_cab_api():
    api = _frontend("assets/js/booking-api.js")
    for path in ("/api/customer/cabs/search", "/api/customer/cabs/quote", "/api/customer/cab-bookings"):
        assert path in api
    for call in ("searchCabs", "quoteCab", "createCabBooking", "getCabBooking", "cancelCabBooking"):
        assert "A." + call in _frontend("assets/js/cabs.js"), call
    assert "listCabBookings" in _frontend("assets/js/my-bookings.js")
    assert "/api/admin/cabs" in _frontend("assets/js/admin-cab.js")
    assert "expected_version" in _frontend("assets/js/admin-cab.js")
    pay = _frontend("assets/js/booking-pay.js")
    assert "/api/customer/cab-bookings/" in pay or "startCabCheckout" in pay


def test_migration_widens_the_notification_outbox_check():
    mig = _load_migration()
    assert mig.NEW_NOTIFICATION_PRODUCTS == ("flight", "hotel", "package", "cab")
    model_check = next(c for c in CustomerBookingNotification.__table__.constraints
                       if c.name == "ck_customer_booking_notification_product")
    assert "'cab'" in str(model_check.sqltext)
