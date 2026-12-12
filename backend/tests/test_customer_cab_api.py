"""Cab Booking, Stage 2: the customer API over REAL HTTP (FastAPI TestClient).

In-memory SQLite, seeded with migration 0110's own reference data (models, rate
cards, settings, rental packages) so the fares are the ones production prices
with. Customers and coupons are synthetic and exist only in this test database.

Payments run through the real ``MockProvider``: a checkout opens a mock order,
a SIGNED webhook is posted to ``/api/webhooks/payments/mock``, and the real cab
verifier decides. No money, no network.
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import pathlib
from decimal import Decimal

import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models_customer as m
from app.auth.customer_deps import get_current_customer
from app.auth.rate_limit import limiter
from app.database.session import get_db
from app.main import app
from app.services import customer_cab_booking_service as cab_bookings
from app.services import customer_cab_pricing_service as cab_pricing
from app.services import customer_cancellation_admin_service as cancellations
from app.services import payments as payment_providers
from app.services.payments.base import CAPTURED
from app.services.payments.mock_provider import MockPaymentProvider
from tests.conftest import _next_id
from tests.test_hdfc_flow import _EVENTS_DDL

BASE = "/api/customer"
MIGRATION = pathlib.Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0110_cab_booking.py"
IST = cab_pricing.IST


#: Every table the cab customer flow reads or writes, and nothing else. (The
#: full metadata has Postgres-only server defaults SQLite cannot parse.)
_TABLES = (
    m.Customer, m.CustomerAuditLog, m.CustomerNotification, m.CustomerNotificationPreferences,
    m.CustomerAdminAuditLog, m.CustomerBookingNotification, m.CustomerCoupon, m.ServiceRegistry,
    m.CustomerCancellationRequest, m.CustomerRefundAttempt,
    m.CustomerBookingPayment, m.CustomerHotelBookingPayment, m.CustomerPackageBookingPayment,
    m.CustomerBooking, m.CustomerHotelBooking, m.CustomerPackageBooking,
    m.CustomerCabSupplier, m.CustomerCabModel, m.CustomerCabVehicle, m.CustomerCabDriver,
    m.CustomerCabFareRule, m.CustomerCabPricingSettings, m.CustomerCabRentalPackage,
    m.CustomerCabBooking, m.CustomerCabBookingPayment, m.CustomerCabBookingEvent,
    m.CustomerCabTripJackAttempt,
)


def _migration():
    spec = importlib.util.spec_from_file_location("mig_0110_for_api_tests", MIGRATION)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _seed_reference_data(s):
    mig = _migration()
    for i, (code, name, cat, seats, lug, ac, fuel, exact, mult, rating) in enumerate(mig.SEED_MODELS):
        s.add(m.CustomerCabModel(code=code, name=name, category=cat, seats=seats, luggage=lug, has_ac=ac,
                                 fuel=fuel, is_exact_model=exact, fare_multiplier=mult, rating=rating,
                                 sort_order=(i + 1) * 10, is_active=True))
    for cat, (base, per_km, da, night, toll) in mig.SEED_FARES.items():
        s.add(m.CustomerCabFareRule(category=cat, base_fare=base, per_km=per_km, driver_allowance=da,
                                    night_charge=night, toll_per_100km=toll))
    s.add(m.CustomerCabPricingSettings(customer_cab_pricing_settings_id=1, **mig.SEED_SETTINGS))
    for i, (code, (hours, km)) in enumerate(mig.SEED_RENTALS.items()):
        s.add(m.CustomerCabRentalPackage(code=code, hours=hours, included_km=km, sort_order=i, is_active=True))


@pytest.fixture()
def http(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    m.Base.metadata.create_all(engine, tables=[t.__table__ for t in _TABLES])
    with engine.begin() as conn:
        # The webhook event log's Postgres-only '{}'::jsonb default: created by
        # hand, exactly as test_hdfc_flow does.
        conn.execute(text(_EVENTS_DDL))
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    setup = Session()
    _seed_reference_data(setup)
    people = {}
    for name in ("a", "b"):
        n = _next_id()
        c = m.Customer(customer_id=n, customer_code=f"CUST{n}", full_name=f"Rider {name.upper()}",
                       email=f"{name}{n}@example.test", mobile="9000000000")
        setup.add(c)
        people[name] = c
    setup.commit()

    def _db():
        with Session() as s:
            yield s

    def _current(request: Request):
        who = request.headers.get("x-test-customer")
        if who not in people:
            raise HTTPException(status_code=401, detail="not signed in")
        return people[who]

    # Postgres sequences: SQLite has none, so the two references are stubbed.
    refs = iter(range(1, 999))
    monkeypatch.setattr(cab_bookings, "next_booking_ref", lambda _db: f"JPC{next(refs):06d}")
    cxl = iter(range(1, 999))
    monkeypatch.setattr(cancellations, "next_reference", lambda _db: f"CXL-TEST-{next(cxl):06d}")
    monkeypatch.setattr(limiter, "enabled", False)
    mock = MockPaymentProvider()
    monkeypatch.setattr(payment_providers, "_cached", mock)

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_customer] = _current
    client = TestClient(app, raise_server_exceptions=True)
    client.as_ = lambda who="a": {"x-test-customer": who}
    client.Session = Session
    client.people = people
    client.mock = mock
    yield client
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_current_customer, None)
    setup.close()
    engine.dispose()


def _when(days=10, hour=9, minute=0) -> str:
    d = dt.datetime.now(IST).date() + dt.timedelta(days=days)
    return f"{d.isoformat()}T{hour:02d}:{minute:02d}"


def _trip(**kw):
    body = {"trip_type": "oneway", "pickup_code": "hyd-city", "drop_code": "tg-warangal",
            "pickup_at": _when(), "passengers": 2}
    body.update(kw)
    return body


def _create(http, who="a", key=None, **kw):
    body = {**_trip(), "model_code": "dzire", "idempotency_key": key or f"cab-key-{_next_id()}"}
    body.update(kw)
    return http.post(f"{BASE}/cab-bookings", json=body, headers=http.as_(who))


def _coupon(http, code, **kw):
    with http.Session() as s:
        row = m.CustomerCoupon(code=code, title=code, discount_type=kw.pop("discount_type", "flat"),
                               discount_value=kw.pop("discount_value", 100), min_amount=kw.pop("min_amount", 0),
                               is_active=True, show_on_website=True, times_used=0, **kw)
        s.add(row)
        s.commit()


# ===========================================================================
# Pricing parity with the frontend demo (cab-data.js priceFor)
# ===========================================================================
#: Generated 2026-12-07 by running cab-data.js `priceFor` under Node with the
#: default pricing — the same figures 0110 seeds. Any drift here means the
#: server would charge a different rupee than the customer was shown.
PARITY = [
    ('oneway', 'hyd-city', 'tg-warangal', '2026-12-20T09:00', None, None, 'dzire',
     {'distanceKm': 160, 'durationMin': 195, 'billableKm': 160, 'days': 1, 'perKm': 13, 'baseFare': 300, 'kmCharge': 2080, 'driverAllowance': 350, 'nightCharge': 0, 'tollCharge': 240, 'airportFee': 0, 'subtotal': 2970, 'gst': 149, 'total': 3119, 'extraKmRate': 13, 'extraHourRate': 130}),
    ('oneway', 'hyd-hitec', 'hyd-gachi', '2026-12-20T23:30', None, None, 'swift',
     {'distanceKm': 5, 'durationMin': 19, 'billableKm': 5, 'days': 1, 'perKm': 11, 'baseFare': 250, 'kmCharge': 55, 'driverAllowance': 0, 'nightCharge': 200, 'tollCharge': 8, 'airportFee': 0, 'subtotal': 513, 'gst': 26, 'total': 539, 'extraKmRate': 11, 'extraHourRate': 110}),
    ('round', 'hyd-city', 'ap-srisailam', '2026-12-20T07:00', '2026-12-22', None, 'innova',
     {'distanceKm': 220, 'durationMin': 350, 'billableKm': 750, 'days': 3, 'perKm': 17, 'baseFare': 400, 'kmCharge': 12750, 'driverAllowance': 1200, 'nightCharge': 0, 'tollCharge': 770, 'airportFee': 0, 'subtotal': 15120, 'gst': 756, 'total': 15876, 'extraKmRate': 17, 'extraHourRate': 170}),
    ('rental', 'hyd-city', None, '2026-12-20T10:00', None, '12h120', 'eclass',
     {'distanceKm': 120, 'durationMin': 720, 'billableKm': 120, 'days': 1, 'perKm': 40.6, 'baseFare': 1160, 'kmCharge': 4872, 'driverAllowance': 500, 'nightCharge': 0, 'tollCharge': 0, 'airportFee': 0, 'subtotal': 6532, 'gst': 327, 'total': 6859, 'extraKmRate': 41, 'extraHourRate': 410}),
    ('rental', 'hyd-city', None, '2026-12-20T05:00', None, '4h40', 'wagonr',
     {'distanceKm': 40, 'durationMin': 240, 'billableKm': 40, 'days': 1, 'perKm': 9.4, 'baseFare': 213, 'kmCharge': 376, 'driverAllowance': 0, 'nightCharge': 200, 'tollCharge': 0, 'airportFee': 0, 'subtotal': 789, 'gst': 39, 'total': 828, 'extraKmRate': 10, 'extraHourRate': 90}),
    # ONE DELIBERATE DIVERGENCE. Crysta: per-km is 17 x 1.15 = 19.55, rounded
    # half-up to 19.6. The demo computed 17*1.15*10 in binary floating point
    # (195.49999999999997) and showed 19.5 -> 585 km / 1195 / 1255. The server
    # rounds the exact decimal; the expected figures below are the server's.
    ('airport', 'hyd-rgia', 'hyd-hitec', '2026-12-20T14:00', None, None, 'crysta',
     {'distanceKm': 30, 'durationMin': 66, 'billableKm': 30, 'days': 1, 'perKm': 19.6, 'baseFare': 460, 'kmCharge': 588, 'driverAllowance': 0, 'nightCharge': 0, 'tollCharge': 0, 'airportFee': 150, 'subtotal': 1198, 'gst': 60, 'total': 1258, 'extraKmRate': 20, 'extraHourRate': 200}),
    ('airport', 'ap-vizag', 'ap-vtz', '2026-12-20T21:59', None, None, 'ertiga',
     {'distanceKm': 5, 'durationMin': 19, 'billableKm': 5, 'days': 1, 'perKm': 15.6, 'baseFare': 368, 'kmCharge': 78, 'driverAllowance': 0, 'nightCharge': 0, 'tollCharge': 0, 'airportFee': 150, 'subtotal': 596, 'gst': 30, 'total': 626, 'extraKmRate': 16, 'extraHourRate': 160}),
    ('oneway', 'ap-vizag', 'ap-araku', '2026-12-20T06:00', None, None, 'hycross',
     {'distanceKm': 115, 'durationMin': 193, 'billableKm': 115, 'days': 1, 'perKm': 25.2, 'baseFare': 720, 'kmCharge': 2898, 'driverAllowance': 500, 'nightCharge': 0, 'tollCharge': 230, 'airportFee': 0, 'subtotal': 4348, 'gst': 217, 'total': 4565, 'extraKmRate': 26, 'extraHourRate': 250}),
]
_JS_TO_PY = {"distanceKm": "distance_km", "durationMin": "duration_min", "billableKm": "billable_km",
             "days": "days", "perKm": "per_km", "baseFare": "base_fare", "kmCharge": "km_charge",
             "driverAllowance": "driver_allowance", "nightCharge": "night_charge", "tollCharge": "toll_charge",
             "airportFee": "airport_fee", "subtotal": "subtotal", "gst": "gst", "total": "total",
             "extraKmRate": "extra_km_rate", "extraHourRate": "extra_hour_rate"}


@pytest.mark.parametrize("case", PARITY, ids=[f"{c[0]}-{c[1]}-{c[6]}" for c in PARITY])
def test_server_fare_matches_the_frontend_demo_to_the_rupee(http, case):
    trip_type, pickup, drop, at, ret, pkg, model_code, expected = case
    criteria = {"trip_type": trip_type, "pickup_code": pickup, "drop_code": drop,
                "pickup_at": dt.datetime.fromisoformat(at),
                "return_date": dt.date.fromisoformat(ret) if ret else None,
                "rental_package_code": pkg, "passengers": 1}
    with http.Session() as s:
        trip = cab_pricing.resolve_trip(s, criteria, now=dt.datetime(2026, 12, 7, 9, 0, tzinfo=IST))
        model = cab_pricing.get_active_model(s, model_code)
        fare = cab_pricing.price_model(trip, model, cab_pricing.fare_rules(s)[model.category])
    got = {js: float(fare[py]) for js, py in _JS_TO_PY.items()}
    assert got == {k: float(v) for k, v in expected.items()}


# ===========================================================================
# Public search, options, locations
# ===========================================================================
def test_locations_search_ranks_like_the_frontend_and_hides_coordinates(http):
    r = http.get(f"{BASE}/cabs/locations", params={"q": "vija"})
    assert r.status_code == 200
    rows = r.json()
    assert [x["code"] for x in rows][:2] == ["ap-vijayawada", "ap-vga"]
    assert all(set(x) == {"code", "name", "sub", "kind"} for x in rows)
    airports = http.get(f"{BASE}/cabs/locations", params={"kind": "airport"}).json()
    assert airports and all(x["kind"] == "airport" for x in airports)


def test_options_come_from_the_database_settings(http):
    body = http.get(f"{BASE}/cabs/options").json()
    assert [p["code"] for p in body["rental_packages"]] == ["4h40", "8h80", "12h120"]
    assert body["cancellation_policy"] == {"free_cancel_hours": 6, "partial_charge_pct": 25,
                                           "no_refund_hours": 2, "pricing_version": 1}
    assert body["min_lead_minutes"] == 60


def test_search_returns_only_cars_that_seat_the_party_priced(http):
    r = http.post(f"{BASE}/cabs/search", json=_trip(passengers=6))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["trip"]["distance_km"] == 160
    codes = [x["code"] for x in body["results"]]
    assert codes and all(x["seats"] >= 6 for x in body["results"])
    assert set(codes) == {"ertiga", "innova", "crysta", "hycross"}
    assert all(x["fare"]["total"] == x["fare"]["subtotal"] + x["fare"]["gst"] for x in body["results"])


def test_search_omits_an_inactive_model(http):
    with http.Session() as s:
        s.execute(m.CustomerCabModel.__table__.update().where(m.CustomerCabModel.code == "swift").values(is_active=False))
        s.commit()
    codes = [x["code"] for x in http.post(f"{BASE}/cabs/search", json=_trip()).json()["results"]]
    assert "swift" not in codes and "dzire" in codes


@pytest.mark.parametrize("change, message", [
    ({"pickup_code": "nowhere"}, "pickup location"),
    ({"drop_code": "hyd-city"}, "different places"),
    ({"pickup_at": None}, None),
    ({"trip_type": "round"}, "return date"),
    ({"trip_type": "rental"}, "no drop location"),
    ({"trip_type": "airport"}, "airport"),
    ({"return_date": "2030-01-01"}, "Only a round trip"),
])
def test_search_rejects_an_impossible_trip(http, change, message):
    body = _trip(**change)
    if change.get("pickup_at", "x") is None:
        body["pickup_at"] = (dt.datetime.now(IST) + dt.timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M")
        message = "at least 60 minutes"
    r = http.post(f"{BASE}/cabs/search", json=body)
    assert r.status_code == 400, r.text
    assert message.lower() in r.json()["detail"].lower()


def test_search_refuses_a_pickup_beyond_the_advance_window(http):
    r = http.post(f"{BASE}/cabs/search", json=_trip(pickup_at=_when(days=120)))
    assert r.status_code == 400 and "90 days" in r.json()["detail"]


def test_quote_ignores_any_price_the_client_sends(http):
    body = {**_trip(), "model_code": "dzire", "total": 1, "subtotal": 1, "distance_km": 1}
    fare = http.post(f"{BASE}/cabs/quote", json=body).json()["fare"]
    assert fare["distance_km"] == 160 and fare["total"] == 3119


# ===========================================================================
# Service registry
# ===========================================================================
def _registry(http, **values):
    with http.Session() as s:
        row = s.execute(select(m.ServiceRegistry).where(m.ServiceRegistry.code == "cabs")).scalar_one_or_none()
        if row is None:
            row = m.ServiceRegistry(code="cabs", name="Cabs", href="/cabs")
            s.add(row)
        for k, v in values.items():
            setattr(row, k, v)
        s.commit()


def test_disabled_service_blocks_search_and_new_bookings_but_not_existing_ones(http):
    ref = _create(http).json()["booking_ref"]
    _registry(http, enabled=False, maintenance_mode=False)
    assert http.post(f"{BASE}/cabs/search", json=_trip()).status_code == 403
    assert _create(http).status_code == 403
    assert http.get(f"{BASE}/cab-bookings/{ref}", headers=http.as_()).status_code == 200
    assert http.post(f"{BASE}/cab-bookings/{ref}/cancel", json={}, headers=http.as_()).status_code == 200


def test_maintenance_mode_answers_503(http):
    _registry(http, enabled=True, maintenance_mode=True)
    assert http.post(f"{BASE}/cabs/search", json=_trip()).status_code == 503
    assert _create(http).status_code == 503


# ===========================================================================
# Creating a booking
# ===========================================================================
def test_booking_requires_a_signed_in_customer(http):
    body = {**_trip(), "model_code": "dzire", "idempotency_key": "cab-key-anon-1"}
    assert http.post(f"{BASE}/cab-bookings", json=body).status_code == 401


def test_booking_snapshots_the_server_fare_and_policy(http):
    r = _create(http, total=1, contact_phone="+919876543210")
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["booking_ref"] == "JPC000001" and b["status"] == "pending"
    assert b["fare"]["total"] == 3119 and b["fare"]["subtotal"] == 2970
    assert b["cancellation_policy"]["free_cancel_hours"] == 6
    assert b["fare_breakdown"]["extra_km_rate"] == 13
    assert b["contact"]["phone"] == "+919876543210"
    assert b["contact"]["name"] == "Rider A"            # defaulted from the account
    assert [e["event_type"] for e in b["timeline"]] == ["created"]
    assert b["refund"]["code"] == "not_applicable"
    with http.Session() as s:
        row = s.execute(select(m.CustomerCabBooking)).scalar_one()
        assert row.pickup_lat is not None and row.pricing_version == 1
        assert row.pickup_at.hour in (3, 9)            # 09:00 IST, stored aware


def test_same_idempotency_key_makes_one_booking_and_redeems_the_coupon_once(http):
    _coupon(http, "CABONCE", discount_value=100, product_type="cab")
    first = _create(http, key="cab-same-key-001", coupon_code="CABONCE")
    second = _create(http, key="cab-same-key-001", coupon_code="CABONCE")
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["booking_ref"] == second.json()["booking_ref"]
    with http.Session() as s:
        assert s.scalar(select(func.count()).select_from(m.CustomerCabBooking)) == 1
        assert s.execute(select(m.CustomerCoupon.times_used).where(m.CustomerCoupon.code == "CABONCE")).scalar() == 1


def test_a_replayed_key_notifies_and_audits_once(http):
    ref = _create(http, key="cab-replay-key-01").json()["booking_ref"]
    _create(http, key="cab-replay-key-01")
    _create(http, key="cab-replay-key-01")
    with http.Session() as s:
        notes = s.scalar(select(func.count()).select_from(m.CustomerNotification).where(
            m.CustomerNotification.related_ref == ref))
        audits = s.scalar(select(func.count()).select_from(m.CustomerAuditLog).where(
            m.CustomerAuditLog.action == "Cab booking created"))
    assert (notes, audits) == (1, 1)


def test_another_customers_key_never_returns_their_booking(http):
    a = _create(http, who="a", key="cab-shared-key-9").json()["booking_ref"]
    b = _create(http, who="b", key="cab-shared-key-9").json()["booking_ref"]
    assert a != b


def test_booking_refuses_more_passengers_than_the_car_seats(http):
    r = _create(http, passengers=6, model_code="dzire")
    assert r.status_code == 400 and "seats 4" in r.json()["detail"]


def test_booking_refuses_a_short_idempotency_key(http):
    assert _create(http, key="short").status_code == 422


def test_booking_refuses_an_inactive_model(http):
    with http.Session() as s:
        s.execute(m.CustomerCabModel.__table__.update().where(m.CustomerCabModel.code == "dzire").values(is_active=False))
        s.commit()
    r = _create(http)
    assert r.status_code == 400 and "not available" in r.json()["detail"]


def test_round_trip_and_rental_and_airport_bookings_satisfy_the_db_rules(http):
    rt = _create(http, trip_type="round", drop_code="ap-srisailam", model_code="innova",
                 return_date=(dt.date.fromisoformat(_when()[:10]) + dt.timedelta(days=2)).isoformat())
    rn = _create(http, trip_type="rental", drop_code=None, rental_package_code="4h40", model_code="swift")
    ap = _create(http, trip_type="airport", pickup_code="hyd-hitec", drop_code="hyd-rgia", model_code="dzire")
    assert [x.status_code for x in (rt, rn, ap)] == [201, 201, 201], [x.text for x in (rt, rn, ap)]
    assert rt.json()["fare_breakdown"]["days"] == 3
    assert rn.json()["drop"] is None and rn.json()["rental_package_code"] == "4h40"
    assert ap.json()["airport_direction"] == "to_airport"


# ===========================================================================
# Coupons
# ===========================================================================
def _validate(http, code, **kw):
    return http.post(f"{BASE}/cabs/coupons/validate", json={**_trip(**kw), "model_code": "dzire",
                                                             "coupon_code": code}).json()


def test_cab_coupon_applies_and_the_server_computes_the_discount(http):
    _coupon(http, "CABPCT", discount_type="percent", discount_value=10, max_discount=250, product_type="cab")
    v = _validate(http, "cabpct")
    assert v["valid"] is True and v["discount"] == 250            # 10% of 3119 = 312 -> capped at 250
    assert v["fare"]["total"] == 3119 - 250
    b = _create(http, coupon_code="CABPCT").json()
    assert b["fare"]["discount"] == 250 and b["fare"]["total"] == 2869 and b["fare"]["coupon_code"] == "CABPCT"


def test_percent_discount_rounds_to_whole_rupees(http):
    _coupon(http, "CAB7", discount_type="percent", discount_value=7, product_type="cab")
    assert _validate(http, "CAB7")["discount"] == 218              # 7% of 3119 = 218.33


def test_coupon_for_another_product_is_refused_with_a_cab_message(http):
    _coupon(http, "FLY100", product_type="flight")
    v = _validate(http, "FLY100")
    assert v["valid"] is False and "does not apply to cab bookings" in v["message"]


def test_coupon_with_no_product_applies_to_cabs(http):
    _coupon(http, "ANY50", discount_value=50)
    assert _validate(http, "ANY50")["discount"] == 50


def test_coupon_trip_types_are_enforced(http):
    _coupon(http, "AIRONLY", product_type="cab", trip_types="airport")
    v = _validate(http, "AIRONLY")
    assert v["valid"] is False and "Airport Transfer" in v["message"]
    ok = _validate(http, "AIRONLY", trip_type="airport", pickup_code="hyd-rgia", drop_code="hyd-hitec")
    assert ok["valid"] is True


@pytest.mark.parametrize("kw, message", [
    ({"valid_to": dt.date.today() - dt.timedelta(days=1)}, "expired"),
    ({"valid_from": dt.date.today() + dt.timedelta(days=3)}, "not active yet"),
    ({"usage_limit": 1, "times_used": 1}, "fully claimed"),
    ({"min_amount": 5000}, "at least"),
])
def test_coupon_rules_from_the_shared_validator(http, kw, message):
    times_used = kw.pop("times_used", None)
    _coupon(http, "CABRULE", product_type="cab", **kw)
    if times_used is not None:
        with http.Session() as s:
            s.execute(m.CustomerCoupon.__table__.update().values(times_used=times_used))
            s.commit()
    v = _validate(http, "CABRULE")
    assert v["valid"] is False and message in v["message"]


def test_invalid_coupon_on_create_makes_no_booking(http):
    r = _create(http, coupon_code="NOPE")
    assert r.status_code == 400 and "not a valid coupon" in r.json()["detail"]
    with http.Session() as s:
        assert s.scalar(select(func.count()).select_from(m.CustomerCabBooking)) == 0


def test_discount_always_leaves_something_to_pay(http):
    _coupon(http, "HUGE", discount_value=99999, product_type="cab")
    assert _validate(http, "HUGE")["fare"]["total"] == 1


def test_available_coupons_lists_cab_and_generic_offers_only(http):
    _coupon(http, "CABX", product_type="cab")
    _coupon(http, "GEN", product_type=None)
    _coupon(http, "HOTELX", product_type="hotel")
    codes = {c["code"] for c in http.get(f"{BASE}/cabs/coupons").json()}
    assert codes == {"CABX", "GEN"}


# ===========================================================================
# Ownership
# ===========================================================================
def test_customers_see_only_their_own_bookings(http):
    ref_a = _create(http, who="a").json()["booking_ref"]
    _create(http, who="b")
    assert [b["booking_ref"] for b in http.get(f"{BASE}/cab-bookings", headers=http.as_("a")).json()] == [ref_a]
    for path in ("", "/cancellation-quote"):
        assert http.get(f"{BASE}/cab-bookings/{ref_a}{path}", headers=http.as_("b")).status_code == 404
    for path, body in (("/cancel", {}), ("/checkout", {"idempotency_key": "pay-key-0001"}),
                       ("/reconcile", {}), ("/resend-confirmation", None)):
        r = http.post(f"{BASE}/cab-bookings/{ref_a}{path}", json=body, headers=http.as_("b"))
        assert r.status_code == 404, (path, r.text)
    assert http.get(f"{BASE}/cab-bookings/{ref_a}", headers=http.as_("a")).json()["status"] == "pending"


def test_unknown_reference_is_404(http):
    assert http.get(f"{BASE}/cab-bookings/JPC999999", headers=http.as_()).status_code == 404


# ===========================================================================
# Payment: checkout -> signed webhook -> verifier -> confirmed
# ===========================================================================
def _checkout(http, ref, who="a", key="pay-key-0001"):
    return http.post(f"{BASE}/cab-bookings/{ref}/checkout", json={"idempotency_key": key}, headers=http.as_(who))


def _webhook(http, order_id, **kw):
    raw, headers = http.mock.build_event(order_id=order_id, **kw)
    return http.post("/api/webhooks/payments/mock", content=raw, headers=headers)


def test_checkout_opens_one_order_for_the_booking_amount(http):
    ref = _create(http).json()["booking_ref"]
    first = _checkout(http, ref)
    assert first.status_code == 201, first.text
    assert first.json()["amount"] == 311900 and first.json()["provider"] == "mock"
    again = _checkout(http, ref)
    assert again.json()["order_id"] == first.json()["order_id"]
    with http.Session() as s:
        assert s.scalar(select(func.count()).select_from(m.CustomerCabBookingPayment)) == 1


def test_signed_webhook_captures_and_confirms_and_queues_the_confirmation(http):
    ref = _create(http).json()["booking_ref"]
    order = _checkout(http, ref).json()["order_id"]
    r = _webhook(http, order, status=CAPTURED)
    assert r.status_code == 200, r.text
    b = http.get(f"{BASE}/cab-bookings/{ref}", headers=http.as_()).json()
    assert b["status"] == "confirmed" and b["payment"]["status"] == "captured"
    assert b["confirmed_at"] is not None
    assert [e["event_type"] for e in b["timeline"]] == ["created", "payment_captured"]
    with http.Session() as s:
        outbox = s.execute(select(m.CustomerBookingNotification).where(
            m.CustomerBookingNotification.booking_ref == ref)).scalars().all()
        assert outbox and {o.product for o in outbox} == {"cab"}
        assert "Hyderabad (City Centre) → Warangal" in outbox[0].body
    rec = http.post(f"{BASE}/cab-bookings/{ref}/reconcile", json={}, headers=http.as_()).json()
    assert rec["code"] == "already_captured" and rec["booking_status"] == "confirmed"
    assert _checkout(http, ref, key="pay-key-0002").status_code == 400      # already paid
    resend = http.post(f"{BASE}/cab-bookings/{ref}/resend-confirmation", headers=http.as_())
    assert resend.status_code == 200 and resend.json()["queued"] >= 1


def test_under_payment_does_not_confirm(http):
    ref = _create(http).json()["booking_ref"]
    order = _checkout(http, ref).json()["order_id"]
    _webhook(http, order, status=CAPTURED, amount_minor=100)
    b = http.get(f"{BASE}/cab-bookings/{ref}", headers=http.as_()).json()
    assert b["status"] == "pending" and b["payment"]["status"] != "captured"


def test_a_forged_webhook_is_refused(http):
    ref = _create(http).json()["booking_ref"]
    order = _checkout(http, ref).json()["order_id"]
    raw, headers = http.mock.build_event(order_id=order, status=CAPTURED)
    headers = {**headers, "x-mock-signature": "0" * 64}
    assert http.post("/api/webhooks/payments/mock", content=raw, headers=headers).status_code == 401
    assert http.get(f"{BASE}/cab-bookings/{ref}", headers=http.as_()).json()["status"] == "pending"


def test_reconcile_with_no_checkout_reports_no_payment(http):
    ref = _create(http).json()["booking_ref"]
    rec = http.post(f"{BASE}/cab-bookings/{ref}/reconcile", json={}, headers=http.as_()).json()
    assert rec["code"] == "no_payment" and rec["booking_status"] == "pending"


def test_resend_confirmation_is_409_until_confirmed(http):
    ref = _create(http).json()["booking_ref"]
    assert http.post(f"{BASE}/cab-bookings/{ref}/resend-confirmation", headers=http.as_()).status_code == 409


def test_checkout_refused_after_the_payment_window(http):
    ref = _create(http).json()["booking_ref"]
    with http.Session() as s:
        s.execute(m.CustomerCabBooking.__table__.update().values(
            created_at=dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2)))
        s.commit()
    r = _checkout(http, ref)
    assert r.status_code == 400


# ===========================================================================
# Cancellation and refunds
# ===========================================================================
def test_cancelling_an_unpaid_booking(http):
    ref = _create(http).json()["booking_ref"]
    quote = http.get(f"{BASE}/cab-bookings/{ref}/cancellation-quote", headers=http.as_()).json()
    assert quote["can_cancel"] is True and quote["paid"] == 0 and quote["refund"] == 0
    r = http.post(f"{BASE}/cab-bookings/{ref}/cancel", json={"reason": "Plans changed"}, headers=http.as_())
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "cancelled" and b["cancellation"]["by"] == "customer"
    assert b["cancellation"]["reason"] == "Plans changed" and b["refund"]["code"] == "not_applicable"
    assert b["timeline"][-1]["event_type"] == "cancelled"
    with http.Session() as s:
        assert s.scalar(select(func.count()).select_from(m.CustomerCancellationRequest)) == 0
    again = http.post(f"{BASE}/cab-bookings/{ref}/cancel", json={}, headers=http.as_())
    assert again.status_code == 400 and "already cancelled" in again.json()["detail"]
    assert _checkout(http, ref).status_code == 400


def _paid_booking(http):
    ref = _create(http).json()["booking_ref"]
    order = _checkout(http, ref).json()["order_id"]
    _webhook(http, order, status=CAPTURED)
    return ref


def _move_pickup(http, ref, hours_from_now):
    with http.Session() as s:
        s.execute(m.CustomerCabBooking.__table__.update().where(m.CustomerCabBooking.booking_ref == ref).values(
            pickup_at=dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=hours_from_now)))
        s.commit()


@pytest.mark.parametrize("hours, refund, code", [(48, 3119, "initiated"), (4, 2339, "initiated"),
                                                 (1, 0, "no_refund")])
def test_cancelling_a_paid_booking_hands_the_policy_refund_to_the_shared_desk(http, hours, refund, code):
    ref = _paid_booking(http)
    _move_pickup(http, ref, hours)
    r = http.post(f"{BASE}/cab-bookings/{ref}/cancel", json={"reason": "Flight moved"}, headers=http.as_())
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "cancelled"
    assert b["refund"]["code"] == code and b["refund"]["refund_amount"] == refund
    with http.Session() as s:
        req = s.execute(select(m.CustomerCancellationRequest)).scalar_one()
        assert (req.product, req.booking_ref, req.status) == ("cab", ref, "approved")
        assert Decimal(str(req.refund_amount)) == refund
        # No money moved: the payment is still captured until the desk refunds it.
        pay = s.execute(select(m.CustomerCabBookingPayment)).scalar_one()
        assert pay.status == "captured"


def test_a_completed_trip_cannot_be_cancelled_online(http):
    ref = _create(http).json()["booking_ref"]
    with http.Session() as s:
        s.execute(m.CustomerCabBooking.__table__.update().values(status="completed"))
        s.commit()
    r = http.post(f"{BASE}/cab-bookings/{ref}/cancel", json={}, headers=http.as_())
    assert r.status_code == 400 and "cannot be cancelled online" in r.json()["detail"]


def test_driver_details_appear_only_once_assigned(http):
    ref = _create(http).json()["booking_ref"]
    with http.Session() as s:
        sup = m.CustomerCabSupplier(code="own", name="Own Fleet")
        s.add(sup)
        s.flush()
        drv = m.CustomerCabDriver(supplier_id=sup.customer_cab_supplier_id, full_name="Test Driver",
                                  phone="+910000000000", licence_no="TS00TEST0001", licence_norm="TS00TEST0001")
        s.add(drv)
        s.flush()
        s.execute(m.CustomerCabBooking.__table__.update().values(driver_id=drv.customer_cab_driver_id))
        s.commit()
    assert http.get(f"{BASE}/cab-bookings/{ref}", headers=http.as_()).json()["driver"] is None
    with http.Session() as s:
        s.execute(m.CustomerCabBooking.__table__.update().values(status="driver_assigned"))
        s.commit()
    assert http.get(f"{BASE}/cab-bookings/{ref}", headers=http.as_()).json()["driver"]["name"] == "Test Driver"


# ---------------------------------------------------------------------------
# TripJack search/quotes routes — public reads over the second cab supplier.
# Booking creation for a TripJack-sourced trip is intentionally not wired up
# yet (see tripjack_cab_booking_lifecycle.py's remediation plan).
# ---------------------------------------------------------------------------
def test_cab_options_reports_tripjack_enabled_flag(http, monkeypatch):
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "fleet")
    assert http.get(f"{BASE}/cabs/options").json()["tripjack_enabled"] is False
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    assert http.get(f"{BASE}/cabs/options").json()["tripjack_enabled"] is True


def test_tripjack_routes_503_when_supplier_is_fleet(http, monkeypatch):
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "fleet")
    assert http.get(f"{BASE}/cabs/tripjack/locations", params={"q": "hyderabad"}).status_code == 503
    assert http.post(f"{BASE}/cabs/tripjack/quotes", json={}).status_code == 503


def test_tripjack_locations_and_quotes_over_the_mock_supplier(http, monkeypatch):
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")

    places = http.get(f"{BASE}/cabs/tripjack/locations", params={"q": "hyderabad"}).json()
    assert places and all({"place_id", "label", "name"} <= p.keys() for p in places)
    origin, destination = places[0], http.get(f"{BASE}/cabs/tripjack/locations", params={"q": "vijayawada"}).json()[0]

    quote_req = {
        "origin": {"place_id": origin["place_id"], "display_address": origin["label"]},
        "destination": {"place_id": destination["place_id"], "display_address": destination["label"]},
        "trip_type": "oneway", "journey_type": "outstation",
        "pickup_at": _when(days=5), "passengers": 2,
    }
    r = http.post(f"{BASE}/cabs/tripjack/quotes", json=quote_req)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["provider"] == "tripjack"
    assert body["results"], "the mock supplier should always return at least one vehicle group"
    first = body["results"][0]
    assert first["provider"] == "tripjack"
    assert {"vendor_id", "quotation_id", "quote_child_id"} <= first["quote_key"].keys()
    assert first["fare"]["total"] > 0

    # No API key, anywhere near the response the browser sees.
    assert "TRIPJACK_CAB_API_KEY" not in r.text and "api_key" not in r.text.lower()


def test_tripjack_quotes_rejects_a_bad_trip_or_journey_type(http, monkeypatch):
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    places = http.get(f"{BASE}/cabs/tripjack/locations", params={"q": "hyderabad"}).json()
    bad = {
        "origin": {"place_id": places[0]["place_id"], "display_address": places[0]["label"]},
        "destination": {"place_id": "nowhere", "display_address": "Nowhere"},
        "trip_type": "return-ish", "journey_type": "outstation",
        "pickup_at": _when(days=5), "passengers": 2,
    }
    assert http.post(f"{BASE}/cabs/tripjack/quotes", json=bad).status_code == 422


# ---------------------------------------------------------------------------
# TripJack booking creation — the customer's side only (a local `pending`
# row). The vendor itself is booked later, by an admin action, through the
# state machine in tripjack_cab_booking_lifecycle.py — never from here.
# ---------------------------------------------------------------------------
def _tj_quote(http, who="a"):
    """Search -> quotes -> the first vehicle group's selection fields, the
    same three-step flow the review screen performs."""
    origin = http.get(f"{BASE}/cabs/tripjack/locations", params={"q": "hyderabad"},
                      headers=http.as_(who)).json()[0]
    destination = http.get(f"{BASE}/cabs/tripjack/locations", params={"q": "vijayawada"},
                           headers=http.as_(who)).json()[0]
    quote_req = {
        "origin": {"place_id": origin["place_id"], "display_address": origin["label"]},
        "destination": {"place_id": destination["place_id"], "display_address": destination["label"]},
        "trip_type": "oneway", "journey_type": "outstation",
        "pickup_at": _when(days=5), "passengers": 2,
    }
    body = http.post(f"{BASE}/cabs/tripjack/quotes", json=quote_req, headers=http.as_(who)).json()
    first = body["results"][0]
    return quote_req, first


def _tj_create(http, who="a", key=None, **kw):
    quote_req, first = _tj_quote(http, who)
    payload = {
        **quote_req,
        "vendor_id": first["quote_key"]["vendor_id"],
        "quotation_id": first["quote_key"]["quotation_id"],
        "quote_child_id": first["quote_key"]["quote_child_id"],
        "contact_phone": "9000000001", "pickup_address": "Plot 12, Road 4",
        "idempotency_key": key or f"tj-key-{_next_id()}",
    }
    payload.update(kw)
    return http.post(f"{BASE}/cab-bookings/tripjack", json=payload, headers=http.as_(who))


def test_tripjack_booking_creation_writes_a_pending_row_tagged_for_the_vendor(http, monkeypatch):
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    r = _tj_create(http)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "pending"
    with http.Session() as s:
        row = s.query(m.CustomerCabBooking).filter_by(booking_ref=body["booking_ref"]).one()
        assert row.source_supplier == "tripjack"
        assert row.tripjack_booking_status == "not_started"
        assert row.vendor_total_fare == row.total_amount
        assert row.fare_breakdown["vendor_id"] and row.fare_breakdown["quotation_id"]


def test_tripjack_booking_creation_is_idempotent(http, monkeypatch):
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    key = f"tj-key-{_next_id()}"
    first = _tj_create(http, key=key)
    second = _tj_create(http, key=key)
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["booking_ref"] == second.json()["booking_ref"]
    with http.Session() as s:
        assert s.query(m.CustomerCabBooking).filter_by(source_supplier="tripjack").count() == 1


def test_tripjack_booking_creation_refuses_airport_transfer_and_local(http, monkeypatch):
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    for journey_type in ("airport_transfer", "local"):
        r = _tj_create(http, journey_type=journey_type)
        assert r.status_code == 400, r.text
        assert "outstation" in r.json()["detail"].lower()


def test_tripjack_booking_creation_rejects_a_stale_or_unmatched_quote(http, monkeypatch):
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    r = _tj_create(http, quote_child_id="not-a-real-child-id")
    assert r.status_code == 400, r.text


def test_tripjack_booking_creation_caps_passengers_at_seven(http, monkeypatch):
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    r = _tj_create(http, passengers=9)
    assert r.status_code == 400
    assert "1 to 7" in r.json()["detail"]


# ---------------------------------------------------------------------------
# Customer-facing supplier status + DEMO labelling, and the HDFC checkout
# path for a TripJack-sourced (mock) booking.
# ---------------------------------------------------------------------------
def test_tripjack_booking_shows_awaiting_confirmation_and_demo_flag(http, monkeypatch):
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    r = _tj_create(http)
    body = r.json()
    assert body["supplier_status"] == {"status": "awaiting supplier confirmation", "demo": True}


def test_tripjack_booking_shows_payment_verified_once_paid_and_not_demo_when_not_mock(http, monkeypatch):
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    r = _tj_create(http)
    ref = r.json()["booking_ref"]
    with http.Session() as s:
        row = s.query(m.CustomerCabBooking).filter_by(booking_ref=ref).one()
        row.tripjack_booking_status = "paid"
        s.commit()
    monkeypatch.setattr(app.config.settings, "cab_supplier", "tripjack")
    body = http.get(f"{BASE}/cab-bookings/{ref}", headers=http.as_("a")).json()
    assert body["supplier_status"] == {"status": "Supplier payment verified", "demo": False}
    # Must never read as a ride/booking confirmation — only a payment claim.
    assert "confirm" not in body["supplier_status"]["status"].lower()
    assert "ride" not in body["supplier_status"]["status"].lower()


def test_fleet_booking_has_no_supplier_status(http):
    from app.services.customer_cab_booking_service import to_customer_dict
    r = http.post(f"{BASE}/cab-bookings", json={
        "trip_type": "oneway", "pickup_code": "hyd-city", "drop_code": "tg-warangal",
        "pickup_at": _when(days=5), "passengers": 2, "model_code": "dzire",
        "contact_phone": "9000000001", "idempotency_key": f"fleet-key-{_next_id()}",
    }, headers=http.as_("a"))
    assert r.status_code == 201, r.text
    assert r.json()["supplier_status"] is None
    with http.Session() as s:
        row = s.query(m.CustomerCabBooking).filter_by(booking_ref=r.json()["booking_ref"]).one()
        assert to_customer_dict(s, row)["supplier_status"] is None


def test_tripjack_mock_booking_hdfc_checkout_end_to_end(http, monkeypatch):
    """The full demo path: TripJack mock booking -> existing HDFC checkout ->
    customer-visible status, through the SAME shared checkout route a fleet
    booking uses — proving the shared path takes a TripJack row with no
    special-casing and no regression."""
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    r = _tj_create(http)
    assert r.status_code == 201, r.text
    created = r.json()
    ref = created["booking_ref"]
    assert created["status"] == "pending"
    assert created["supplier_status"]["status"] == "awaiting supplier confirmation"

    checkout = http.post(f"{BASE}/cab-bookings/{ref}/checkout",
                         json={"idempotency_key": f"tj-checkout-{_next_id()}"}, headers=http.as_("a"))
    assert checkout.status_code == 201, checkout.text
    pay_body = checkout.json()
    assert pay_body["amount"] == int(round(created["fare"]["total"] * 100)), "amount is in paise"
    assert pay_body["booking_ref"] == ref

    status_body = http.get(f"{BASE}/cab-bookings/{ref}", headers=http.as_("a")).json()
    assert status_body["booking_ref"] == ref
    assert status_body["status"] == "pending", "payment is only opened, not captured, in this test"
    assert status_body["supplier_status"]["status"] == "awaiting supplier confirmation"
    assert status_body["supplier_status"]["demo"] is True


def test_tripjack_booking_payment_verified_label_never_implies_ride_confirmation(http, monkeypatch):
    """Customer-status accuracy correction (post-Phase-3 audit): 'paid' means
    a human verified the SUPPLIER PAYMENT only — nothing in this lifecycle
    (mock or real) ever establishes that TripJack confirmed/assigned the
    ride itself, so the customer-facing text must never claim that, and the
    payment-pending / payment-verification-pending / payment-verified
    phrases must all read as distinct from one another."""
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    r = _tj_create(http)
    ref = r.json()["booking_ref"]

    with http.Session() as s:
        row = s.query(m.CustomerCabBooking).filter_by(booking_ref=ref).one()
        row.tripjack_booking_status = "payment_pending"
        s.commit()
    pending = http.get(f"{BASE}/cab-bookings/{ref}", headers=http.as_("a")).json()["supplier_status"]["status"]

    with http.Session() as s:
        row = s.query(m.CustomerCabBooking).filter_by(booking_ref=ref).one()
        row.tripjack_booking_status = "payment_awaiting_manual_verification"
        s.commit()
    awaiting_verification = http.get(f"{BASE}/cab-bookings/{ref}", headers=http.as_("a")).json()["supplier_status"]["status"]
    assert awaiting_verification == "Supplier payment received – verification pending"

    with http.Session() as s:
        row = s.query(m.CustomerCabBooking).filter_by(booking_ref=ref).one()
        row.tripjack_booking_status = "paid"
        s.commit()
    verified = http.get(f"{BASE}/cab-bookings/{ref}", headers=http.as_("a")).json()["supplier_status"]["status"]
    assert verified == "Supplier payment verified"

    # All three distinct from each other.
    assert len({pending, awaiting_verification, verified}) == 3
    # None of the three ever claims a ride/booking confirmation.
    for label in (pending, awaiting_verification, verified):
        assert "confirm" not in label.lower()
        assert "ride" not in label.lower()


def test_tripjack_booking_failed_never_shown_as_payment_verified(http, monkeypatch):
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    r = _tj_create(http)
    ref = r.json()["booking_ref"]
    with http.Session() as s:
        row = s.query(m.CustomerCabBooking).filter_by(booking_ref=ref).one()
        row.tripjack_booking_status = "failed_permanent"
        s.commit()
    body = http.get(f"{BASE}/cab-bookings/{ref}", headers=http.as_("a")).json()
    assert body["supplier_status"]["status"] != "Supplier payment verified"


def test_tripjack_booking_unknown_payment_never_shown_as_payment_verified(http, monkeypatch):
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    r = _tj_create(http)
    ref = r.json()["booking_ref"]
    with http.Session() as s:
        row = s.query(m.CustomerCabBooking).filter_by(booking_ref=ref).one()
        row.tripjack_booking_status = "payment_unknown"
        s.commit()
    body = http.get(f"{BASE}/cab-bookings/{ref}", headers=http.as_("a")).json()
    assert body["supplier_status"]["status"] != "Supplier payment verified"
