"""Cab Booking, Stage 3: the admin desk over REAL HTTP with real JWT auth and RBAC.

In-memory SQLite (one shared connection), seeded with migration 0110's own
reference data. Admins, customers, suppliers, drivers, vehicles and bookings are
synthetic and exist only in this test database. The admin activity log is
captured in memory; the B2C admin audit log is the real table. Every external
channel (SMTP) raises if reached. SQLite ignores ``FOR UPDATE``, so the
concurrent-assignment guarantee is NOT proven here; it was verified against a
throwaway PostgreSQL database (two threads assigning one driver at once: exactly
one wins), outside this suite.
"""
from __future__ import annotations

import datetime as dt
import os
import pathlib
import tempfile
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, MetaData, create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app import models_customer as m
from app.auth.rbac import P
from app.auth.security import create_access_token
from app.database.session import get_db
from app.models_v2 import User, UserRole, UserStatus
from app.routers import admin_cab, admin_cancellations, customer_payment_admin
from app.services import activity_service
from app.services import customer_admin_audit_service as b2c_audit
from app.services import customer_cab_pricing_service as cab_pricing
from app.services import customer_cancellation_admin_service as cancellations
from tests._v2_harness import _sqlite_default
from tests.conftest import _next_id
from tests.test_customer_cab_api import _TABLES as _CAB_TABLES
from tests.test_customer_cab_api import _seed_reference_data
from tests.test_hdfc_flow import _EVENTS_DDL

A = "/api/admin/cabs"
IST = cab_pricing.IST
NOW = dt.datetime.now(dt.timezone.utc)


# ===========================================================================
# Harness
# ===========================================================================
class Env:
    pass


@pytest.fixture()
def env(monkeypatch):
    # A FILE database, not StaticPool in-memory: the audit-readiness check opens
    # and returns its own connection, and on a single shared connection that
    # return would roll back the request's uncommitted writes.
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False, "timeout": 30})
    m.Base.metadata.create_all(engine, tables=[t.__table__ for t in _CAB_TABLES])
    # users lives on another metadata with Postgres-only defaults: copy it bare.
    md = MetaData()
    users = User.__table__.to_metadata(md)
    for con in list(users.constraints):
        if isinstance(con, (ForeignKeyConstraint, CheckConstraint)):
            users.constraints.discard(con)
    for idx in list(users.indexes):
        users.indexes.discard(idx)
    for col in users.columns:
        col.foreign_keys.clear()
        col.server_default = _sqlite_default(col)
        if not col.primary_key:
            col.nullable = True
    users.create(engine)
    with engine.begin() as conn:
        conn.execute(text(_EVENTS_DDL))
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as s:
        _seed_reference_data(s)
        s.commit()

    e = Env()
    e.Session = Session
    e.activity = []
    monkeypatch.setattr(activity_service, "log_activity",
                        lambda db, user_id, action, ip=None, **kw: e.activity.append({"user_id": user_id, "action": action}))
    monkeypatch.setattr(b2c_audit, "SessionLocal", Session)
    cxl = iter(range(1, 9999))
    monkeypatch.setattr(cancellations, "next_reference", lambda _db: f"CXL-TEST-{next(cxl):06d}")
    import smtplib

    def _boom(*a, **k):
        raise AssertionError("an external channel was reached")

    monkeypatch.setattr(smtplib, "SMTP", _boom)
    monkeypatch.setattr(smtplib, "SMTP_SSL", _boom)

    app = FastAPI()
    for r in (admin_cab, admin_cancellations, customer_payment_admin):
        app.include_router(r.router)

    def _db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _db
    e.client = TestClient(app, raise_server_exceptions=True)
    e.users = {}
    for key, role, perms in (
        ("super", UserRole.SUPER_ADMIN, []),
        ("manager", UserRole.ADMIN, [P.B2C_CABS_MANAGE]),
        ("pricer", UserRole.ADMIN, [P.B2C_CABS_MANAGE, P.B2C_PRICING_MANAGE]),
        ("pricing_only", UserRole.ADMIN, [P.B2C_PRICING_MANAGE]),
        ("viewer", UserRole.ADMIN, [P.B2C_CABS_VIEW]),
        ("b2b_admin", UserRole.ADMIN, []),
        ("other_b2c", UserRole.ADMIN, [P.B2C_CUSTOMERS_VIEW, P.B2C_CUSTOMERS_MANAGE]),
    ):
        e.users[key] = _user(e, role, perms, key)
    e.as_ = lambda who: e.users[who]["headers"]
    yield e
    engine.dispose()
    try:
        os.unlink(path)
    except OSError:
        pass


def _user(e, role, perms, name):
    with e.Session() as s:
        u = User(user_id=_next_id(), full_name=f"Desk {name}", email=f"{name}{_next_id()}@tt-qa.com",
                 password_hash="x", role=role, status=UserStatus.ACTIVE, permissions=list(perms), created_at=NOW)
        s.add(u)
        s.commit()
        return {"id": u.user_id, "headers": {"Authorization": f"Bearer {create_access_token(u.user_id)}"}}


def _audit_actions(e, action_prefix="cab."):
    with e.Session() as s:
        return [(r.action, str(getattr(r.outcome, "value", r.outcome)), r.entity_id)
                for r in s.scalars(select(m.CustomerAdminAuditLog).order_by(m.CustomerAdminAuditLog.customer_admin_audit_log_id)).all()
                if r.action.startswith(action_prefix)]


# ------------------------------------------------------------------ builders
def _future_year(n=5):
    return dt.date.today() + dt.timedelta(days=365 * n)


def _supplier(e, code="FLEET1", **kw):
    r = e.client.post(f"{A}/suppliers", json={"code": code, "name": f"{code} Travels", **kw}, headers=e.as_("manager"))
    assert r.status_code == 201, r.text
    return r.json()


_REG = iter(range(1000, 9999))
_LIC = iter(range(1000000, 9999999))


def _vehicle(e, supplier_id, category="sedan", seats=4, **kw):
    body = {"supplier_id": supplier_id, "registration_no": f"TS09AB{next(_REG)}", "category": category,
            "seats": seats, **kw}
    r = e.client.post(f"{A}/vehicles", json=body, headers=e.as_("manager"))
    assert r.status_code == 201, r.text
    return r.json()


def _driver(e, supplier_id, **kw):
    body = {"supplier_id": supplier_id, "full_name": "Ravi Kumar", "phone": "9876543210",
            "licence_no": f"TS092015{next(_LIC)}", "licence_expiry": _future_year().isoformat(), **kw}
    r = e.client.post(f"{A}/drivers", json=body, headers=e.as_("manager"))
    assert r.status_code == 201, r.text
    return r.json()


def _customer(e):
    with e.Session() as s:
        n = _next_id()
        c = m.Customer(customer_id=n, customer_code=f"CUST{n}", full_name=f"Rider {n}",
                       email=f"rider{n}@example.test", mobile=f"9{n % 1000000000:09d}")
        s.add(c)
        s.commit()
        return c


_REF = iter(range(500000, 599999))


def _booking(e, customer=None, *, status="confirmed", pickup_in=dt.timedelta(days=3), category="sedan",
             model_code="dzire", model_name="Swift Dzire", passengers=2, trip_type="oneway", duration_min=120,
             total=Decimal("1050"), paid=None, provider="mock", return_date=None, rental="8h80",
             source_supplier=None, tripjack_booking_status=None, tripjack_booking_id=None):
    customer = customer or _customer(e)
    subtotal = total - (total * Decimal("5") / Decimal("105")).quantize(Decimal("1"))
    gst = total - subtotal
    with e.Session() as s:
        b = m.CustomerCabBooking(
            booking_ref=f"JPC{next(_REF)}", customer_id=customer.customer_id, status=status, trip_type=trip_type,
            source_supplier=source_supplier, tripjack_booking_status=tripjack_booking_status,
            tripjack_booking_id=tripjack_booking_id,
            pickup_code="hyd-city", pickup_name="Hyderabad",
            drop_code=None if trip_type == "rental" else "tg-warangal",
            drop_name=None if trip_type == "rental" else "Warangal",
            airport_direction="to_airport" if trip_type == "airport" else None,
            rental_package_code=rental if trip_type == "rental" else None, return_date=return_date,
            pickup_at=NOW + pickup_in, passengers=passengers, model_code=model_code, model_name=model_name,
            category=category, seats=4, contact_name="Rider", contact_phone="9000000001", distance_km=160,
            duration_min=duration_min, base_fare=subtotal, km_charge=0, driver_allowance=0, night_charge=0,
            toll_charge=0, airport_fee=0, subtotal=subtotal, gst_pct=5, gst=gst, discount=0, total_amount=total,
            currency="INR", cancellation_policy={"free_cancel_hours": 6, "partial_charge_pct": 25,
                                                 "no_refund_hours": 2, "pricing_version": 1},
        )
        s.add(b)
        s.flush()
        if paid:
            s.add(m.CustomerCabBookingPayment(
                cab_booking_id=b.customer_cab_booking_id, method="card", amount=total if paid is True else paid,
                currency="INR", status="captured", provider=provider, provider_order_id=f"order_{b.booking_ref}",
                provider_payment_id=f"pay_{b.booking_ref}", paid_at=NOW - dt.timedelta(minutes=5),
            ))
        s.commit()
        return b


# ===========================================================================
# 1. RBAC
# ===========================================================================
READS = ["/dashboard", "/bookings", "/suppliers", "/vehicles", "/drivers", "/pricing"]


@pytest.mark.parametrize("path", READS)
def test_reads_need_a_cab_scope(env, path):
    for who in ("super", "viewer", "manager"):
        assert env.client.get(A + path, headers=env.as_(who)).status_code == 200, (who, path)
    for who in ("b2b_admin", "other_b2c", "pricing_only"):
        r = env.client.get(A + path, headers=env.as_(who))
        assert r.status_code == 403, (who, path, r.text)
    assert env.client.get(A + path).status_code == 401


def test_viewer_cannot_write_anything(env):
    sup = _supplier(env)
    for method, path, body in (
        ("post", "/suppliers", {"code": "NOPE", "name": "x"}),
        ("patch", f"/suppliers/{sup['id']}", {"name": "y"}),
        ("post", "/vehicles", {"supplier_id": sup["id"], "registration_no": "TS09AB1111", "category": "sedan",
                               "seats": 4}),
        ("post", "/bookings/JPC000001/cancel", {"reason": "because"}),
        ("patch", "/pricing/settings", {"expected_version": 1, "gst_pct": 12}),
    ):
        r = getattr(env.client, method)(A + path, json=body, headers=env.as_("viewer"))
        assert r.status_code == 403, (path, r.text)


def test_price_writes_need_both_cab_manage_and_pricing_manage(env):
    body = {"expected_version": 1, "airport_fee": 175}
    for who in ("manager", "pricing_only", "viewer", "b2b_admin"):
        r = env.client.patch(f"{A}/pricing/settings", json=body, headers=env.as_(who))
        assert r.status_code == 403, (who, r.text)
        assert "b2c.cabs.manage + b2c.pricing.manage" in r.json()["detail"]
    assert env.client.patch(f"{A}/pricing/settings", json=body, headers=env.as_("pricer")).status_code == 200
    body["expected_version"] = 2
    r = env.client.patch(f"{A}/pricing/settings", json=body | {"airport_fee": 180}, headers=env.as_("super"))
    assert r.status_code == 200, r.text


def test_new_scopes_are_b2c_scopes_and_in_no_role_default():
    from app.auth import rbac

    assert {P.B2C_CABS_VIEW, P.B2C_CABS_MANAGE} <= rbac.B2C_SCOPES
    for role, codes in rbac.ROLE_PERMISSIONS.items():
        assert P.B2C_CABS_VIEW not in codes and P.B2C_CABS_MANAGE not in codes, role


# ===========================================================================
# 2. Suppliers, vehicles, drivers
# ===========================================================================
def test_supplier_create_validates_and_audits(env):
    r = env.client.post(f"{A}/suppliers", json={"code": "ab", "name": "Bad", "gstin": "123"}, headers=env.as_("manager"))
    assert r.status_code == 400 and "GSTIN" in r.json()["detail"]
    r = env.client.post(f"{A}/suppliers", json={"code": "ab", "name": "Bad", "phone": "12345"}, headers=env.as_("manager"))
    assert r.status_code == 400 and "mobile" in r.json()["detail"]
    sup = _supplier(env, "deccan-cabs", gstin="36AABCU9603R1ZM", phone="+91 98765 43210", commission_pct=12.5)
    assert sup["code"] == "DECCAN-CABS" and sup["phone"] == "9876543210" and sup["commission_pct"] == 12.5
    dup = env.client.post(f"{A}/suppliers", json={"code": "DECCAN-CABS", "name": "Again"}, headers=env.as_("manager"))
    assert dup.status_code == 409
    r = env.client.post(f"{A}/suppliers", json={"code": "X1", "name": "Y", "commission_pct": 101},
                        headers=env.as_("manager"))
    assert r.status_code == 422
    actions = _audit_actions(env)
    assert ("cab.supplier.create", "success", str(sup["id"])) in actions
    assert any(a == "cab.supplier.create" and o == "failure" for a, o, _ in actions)
    assert any(x["action"].startswith("added cab supplier") for x in env.activity)


def test_supplier_update_records_only_real_changes(env):
    sup = _supplier(env)
    r = env.client.patch(f"{A}/suppliers/{sup['id']}", json={"commission_pct": 10, "city": "Hyderabad"},
                         headers=env.as_("manager"))
    assert r.status_code == 200 and r.json()["commission_pct"] == 10
    r = env.client.patch(f"{A}/suppliers/{sup['id']}", json={"commission_pct": "10.00"}, headers=env.as_("manager"))
    assert r.status_code == 200
    with env.Session() as s:
        rows = s.scalars(select(m.CustomerAdminAuditLog).where(m.CustomerAdminAuditLog.action == "cab.supplier.update")).all()
        assert len(rows) == 1
        assert rows[0].previous_value == {"commission_pct": "0.00"} or rows[0].previous_value["commission_pct"] in ("0", "0.00")
        assert rows[0].new_value["city"] == "Hyderabad"


@pytest.mark.parametrize("raw, norm, display", [
    ("ts09ab1234", "TS09AB1234", "TS 09 AB 1234"),
    ("KA-1-AB-1234", "KA01AB1234", "KA 01 AB 1234"),
    ("DL 3C AB 1234", "DL03CAB1234", "DL 03 CAB 1234"),
    ("22 BH 1234 AA", "22BH1234AA", "22 BH 1234 AA"),
])
def test_registration_numbers_are_normalised(raw, norm, display):
    from app.services import customer_cab_fleet_admin_service as fleet

    assert fleet.normalise_registration(raw) == (norm, display)


@pytest.mark.parametrize("raw", ["XX09AB1234", "TS00AB1234", "TS09AB0000", "TS09ABCD1234", "1234", ""])
def test_bad_registrations_are_refused(raw):
    from app.services import customer_cab_fleet_admin_service as fleet

    with pytest.raises(fleet.CabAdminError):
        fleet.normalise_registration(raw)


@pytest.mark.parametrize("raw, ok", [
    ("TS09 20150012345", True), ("ts-09-2015-0012345", True), ("MH1220110062821", True),
    ("TS0920150012", False),            # too short
    ("XX0920150012345", False),         # not a state
    ("TS0020150012345", False),         # RTO 00
    ("TS0918990012345", False),         # year 1899
    ("TS09-2015/0012345X", False),      # 16 characters
    ("DL-0420110149646", True),
])
def test_licence_format_is_the_strict_15_character_one(raw, ok):
    from app.services import customer_cab_fleet_admin_service as fleet

    if ok:
        norm, display = fleet.normalise_licence(raw)
        assert len(norm) == 15 and display == f"{norm[:4]} {norm[4:]}"
    else:
        with pytest.raises(fleet.CabAdminError):
            fleet.normalise_licence(raw)


def test_vehicle_rules(env):
    sup = _supplier(env)
    v = _vehicle(env, sup["id"])
    r = env.client.post(f"{A}/vehicles", json={"supplier_id": sup["id"], "registration_no": v["registration_no"].lower(),
                                               "category": "sedan", "seats": 4}, headers=env.as_("manager"))
    assert r.status_code == 409 and "already registered" in r.json()["detail"]
    # a model fills category/seats
    r = env.client.post(f"{A}/vehicles", json={"supplier_id": sup["id"], "registration_no": "AP39CD4321",
                                               "model_code": "innova"}, headers=env.as_("manager"))
    assert r.status_code == 201 and r.json()["category"] == "suv" and r.json()["model"]["code"] == "innova"
    r = env.client.post(f"{A}/vehicles", json={"supplier_id": sup["id"], "registration_no": "AP39CD4322",
                                               "category": "truck", "seats": 4}, headers=env.as_("manager"))
    assert r.status_code == 400
    # inactive supplier: no new vehicles
    env.client.post(f"{A}/suppliers/{sup['id']}/status", json={"status": "inactive"}, headers=env.as_("manager"))
    r = env.client.post(f"{A}/vehicles", json={"supplier_id": sup["id"], "registration_no": "AP39CD4323",
                                               "category": "sedan", "seats": 4}, headers=env.as_("manager"))
    assert r.status_code == 409


def test_vehicle_maintenance_and_deactivation_cycle(env):
    sup = _supplier(env)
    v = _vehicle(env, sup["id"])
    mt = lambda on: env.client.post(f"{A}/vehicles/{v['id']}/maintenance", json={"on": on}, headers=env.as_("manager"))  # noqa: E731
    assert mt(True).json()["availability"] == "maintenance"
    assert mt(True).status_code == 200  # idempotent
    assert mt(False).json()["availability"] == "available"
    assert mt(False).status_code == 409
    r = env.client.post(f"{A}/vehicles/{v['id']}/deactivate", headers=env.as_("manager"))
    assert r.json()["availability"] == "inactive"
    assert mt(True).status_code == 409
    assert env.client.post(f"{A}/vehicles/{v['id']}/reactivate", headers=env.as_("manager")).json()["availability"] == "available"


def test_driver_rules(env):
    sup = _supplier(env)
    other = _supplier(env, "OTHER")
    v_other = _vehicle(env, other["id"])
    base = {"supplier_id": sup["id"], "full_name": "Anil", "phone": "9876500000",
            "licence_expiry": _future_year().isoformat()}
    bad = env.client.post(f"{A}/drivers", json=base | {"licence_no": "TS09 2015 001"}, headers=env.as_("manager"))
    assert bad.status_code in (400, 422)
    expired = env.client.post(f"{A}/drivers", json=base | {"licence_no": "TS0920150000001",
                                                           "licence_expiry": "2020-01-01"}, headers=env.as_("manager"))
    assert expired.status_code == 400 and "expired" in expired.json()["detail"]
    cross = env.client.post(f"{A}/drivers", json=base | {"licence_no": "TS0920150000001", "vehicle_id": v_other["id"]},
                            headers=env.as_("manager"))
    assert cross.status_code == 400 and "same supplier" in cross.json()["detail"]
    d = env.client.post(f"{A}/drivers", json=base | {"licence_no": "ts-09-2015-0000001"}, headers=env.as_("manager"))
    assert d.status_code == 201 and d.json()["licence_no"] == "TS09 20150000001"
    dup = env.client.post(f"{A}/drivers", json=base | {"licence_no": "TS0920150000001"}, headers=env.as_("manager"))
    assert dup.status_code == 409
    did = d.json()["id"]
    assert env.client.post(f"{A}/drivers/{did}/availability", json={"availability": "off_duty"},
                           headers=env.as_("manager")).json()["availability"] == "off_duty"
    assert env.client.post(f"{A}/drivers/{did}/availability", json={"availability": "on_trip"},
                           headers=env.as_("manager")).status_code == 422
    assert env.client.post(f"{A}/drivers/{did}/deactivate", headers=env.as_("manager")).json()["availability"] == "inactive"
    assert env.client.post(f"{A}/drivers/{did}/reactivate", headers=env.as_("manager")).json()["availability"] == "available"
    lst = env.client.get(f"{A}/drivers", params={"search": "TS09 2015 0000001"}, headers=env.as_("viewer")).json()
    assert [x["id"] for x in lst] == [did]


def test_licence_expiring_filter(env):
    sup = _supplier(env)
    soon = _driver(env, sup["id"], licence_expiry=(dt.date.today() + dt.timedelta(days=10)).isoformat())
    _driver(env, sup["id"])
    rows = env.client.get(f"{A}/drivers", params={"licence_expiring_within": 30}, headers=env.as_("viewer")).json()
    assert [r["id"] for r in rows] == [soon["id"]] and rows[0]["licence_state"] == "expiring"


# ===========================================================================
# 3. Pricing
# ===========================================================================
def test_pricing_overview_and_version_check(env):
    body = env.client.get(f"{A}/pricing", headers=env.as_("viewer")).json()
    assert body["settings"]["pricing_version"] == 1
    assert {r["category"] for r in body["fare_rules"]} == {"hatchback", "sedan", "suv", "premium"}
    r = env.client.put(f"{A}/pricing/fare-rules/sedan", json={"expected_version": 1, "per_km": 14},
                       headers=env.as_("pricer"))
    assert r.status_code == 200 and r.json()["settings"]["pricing_version"] == 2
    stale = env.client.put(f"{A}/pricing/fare-rules/sedan", json={"expected_version": 1, "per_km": 15},
                           headers=env.as_("pricer"))
    assert stale.status_code == 409 and "version" in stale.json()["detail"]
    noop = env.client.put(f"{A}/pricing/fare-rules/sedan", json={"expected_version": 2, "per_km": 14},
                          headers=env.as_("pricer"))
    assert noop.json()["settings"]["pricing_version"] == 2
    actions = _audit_actions(env, "cab.pricing")
    assert ("cab.pricing.fare_rule", "success", "sedan") in actions
    assert ("cab.pricing.fare_rule", "failure", "sedan") in actions


@pytest.mark.parametrize("change", [
    {"free_cancel_hours": 2, "no_refund_hours": 2},
    {"night_start_hour": 5, "night_end_hour": 5},
    {"gst_pct": 40},
    {"partial_charge_pct": 120},
    {"min_lead_minutes": 3000, "max_advance_days": 2},
    {"night_start_hour": 25},
])
def test_settings_cross_field_validation(env, change):
    r = env.client.patch(f"{A}/pricing/settings", json={"expected_version": 1, **change}, headers=env.as_("pricer"))
    assert r.status_code in (400, 422), r.text
    assert env.client.get(f"{A}/pricing", headers=env.as_("viewer")).json()["settings"]["pricing_version"] == 1


def test_preview_runs_the_live_pricing_and_follows_rate_changes(env):
    pickup = (dt.datetime.now(IST) + dt.timedelta(days=10)).replace(hour=9, minute=0, second=0, microsecond=0)
    trip = {"trip_type": "oneway", "pickup_code": "hyd-city", "drop_code": "tg-warangal",
            "pickup_at": pickup.strftime("%Y-%m-%dT%H:%M"), "passengers": 2, "model_code": "dzire"}
    before = env.client.post(f"{A}/pricing/preview", json=trip, headers=env.as_("viewer")).json()
    assert before["results"][0]["fare"]["total"] == 3119  # the Stage 2 parity figure
    env.client.put(f"{A}/pricing/fare-rules/sedan", json={"expected_version": 1, "base_fare": 400},
                   headers=env.as_("pricer"))
    after = env.client.post(f"{A}/pricing/preview", json=trip, headers=env.as_("viewer")).json()
    assert after["results"][0]["fare"]["base_fare"] == 400 and after["pricing_version"] == 2
    bad = env.client.post(f"{A}/pricing/preview", json=trip | {"pickup_code": "nowhere"}, headers=env.as_("viewer"))
    assert bad.status_code == 422


def test_rental_packages_and_models(env):
    r = env.client.post(f"{A}/pricing/rental-packages", json={"expected_version": 1, "code": "6h60", "hours": 6,
                                                              "included_km": 60}, headers=env.as_("pricer"))
    assert r.status_code == 201 and any(p["code"] == "6h60" for p in r.json()["rental_packages"])
    r = env.client.patch(f"{A}/pricing/rental-packages/8h80", json={"expected_version": 2, "is_active": False},
                         headers=env.as_("pricer"))
    assert r.status_code == 409  # the default package stays on sale
    r = env.client.patch(f"{A}/pricing/models/dzire", json={"expected_version": 2, "fare_multiplier": 9},
                         headers=env.as_("pricer"))
    assert r.status_code == 400
    r = env.client.patch(f"{A}/pricing/models/dzire", json={"expected_version": 2, "fare_multiplier": 1.1},
                         headers=env.as_("pricer"))
    assert r.status_code == 200 and r.json()["settings"]["pricing_version"] == 3


# ===========================================================================
# 4. Booking desk: list, detail, assignment, statuses
# ===========================================================================
def _fleet(e, category="sedan", seats=4, supplier=None):
    supplier = supplier or _supplier(e, f"S{_next_id()}")
    v = _vehicle(e, supplier["id"], category=category, seats=seats)
    d = _driver(e, supplier["id"])
    return supplier, v, d


def _assign(e, ref, d, v, who="manager"):
    return e.client.post(f"{A}/bookings/{ref}/assign", json={"driver_id": d["id"], "vehicle_id": v["id"]},
                         headers=e.as_(who))


def test_list_search_filters_and_detail(env):
    c = _customer(env)
    b1 = _booking(env, c, paid=True)
    b2 = _booking(env, status="pending", category="suv", model_code="innova", model_name="Innova")
    r = env.client.get(f"{A}/bookings", headers=env.as_("viewer")).json()
    assert r["total"] == 2
    one = env.client.get(f"{A}/bookings", params={"search": c.email}, headers=env.as_("viewer")).json()
    assert [x["booking_ref"] for x in one["items"]] == [b1.booking_ref]
    assert one["items"][0]["payment_status"] == "captured"
    assert [x["booking_ref"] for x in env.client.get(f"{A}/bookings", params={"category": "suv"},
            headers=env.as_("viewer")).json()["items"]] == [b2.booking_ref]
    assert [x["booking_ref"] for x in env.client.get(f"{A}/bookings", params={"payment_status": "unpaid"},
            headers=env.as_("viewer")).json()["items"]] == [b2.booking_ref]
    assert [x["booking_ref"] for x in env.client.get(f"{A}/bookings", params={"unassigned": True},
            headers=env.as_("viewer")).json()["items"]] == [b1.booking_ref]
    d = env.client.get(f"{A}/bookings/{b1.booking_ref.lower()}", headers=env.as_("viewer")).json()
    assert d["fare"]["total_amount"] == 1050 and d["payments"][0]["status"] == "captured"
    assert d["customer"]["email"] == c.email and d["timeline"] == []
    assert env.client.get(f"{A}/bookings/JPC999999", headers=env.as_("viewer")).status_code == 404


def test_assign_then_reassign_writes_events_notification_and_audit(env):
    b = _booking(env, paid=True)
    sup, v, d = _fleet(env)
    r = _assign(env, b.booking_ref, d, v)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "driver_assigned" and body["assignment"]["driver"]["id"] == d["id"]
    assert body["assignment"]["supplier"]["id"] == sup["id"]
    assert body["timeline"][-1]["type"] == "driver_assigned" and body["timeline"][-1]["visible_to_customer"]
    # same pair again: no-op, no second audit row
    assert _assign(env, b.booking_ref, d, v).status_code == 200
    v2 = _vehicle(env, sup["id"])
    d2 = _driver(env, sup["id"])
    r = _assign(env, b.booking_ref, d2, v2)
    assert r.json()["timeline"][-1]["type"] == "driver_reassigned"
    actions = [a for a, o, ent in _audit_actions(env, "cab.booking") if ent == b.booking_ref]
    assert actions == ["cab.booking.assign", "cab.booking.reassign"]
    with env.Session() as s:
        titles = [n.title for n in s.scalars(select(m.CustomerNotification).where(
            m.CustomerNotification.related_ref == b.booking_ref)).all()]
    assert titles == [f"Driver assigned: {v['registration_no']}", f"Driver changed: {v2['registration_no']}"]


@pytest.mark.parametrize("case", ["category", "seats", "maintenance", "off_duty", "licence", "supplier_mismatch",
                                  "inactive_supplier", "exact_model", "pending", "cancelled"])
def test_assignment_is_refused_when_unsafe(env, case):
    sup, v, d = _fleet(env)
    kw = {}
    if case == "seats":
        kw["passengers"] = 4
        kw["category"] = "sedan"
    b = _booking(env, paid=True, **kw)
    if case == "category":
        v = _vehicle(env, sup["id"], category="suv", seats=7)
    elif case == "seats":
        v = _vehicle(env, sup["id"], seats=3)
    elif case == "maintenance":
        env.client.post(f"{A}/vehicles/{v['id']}/maintenance", json={"on": True}, headers=env.as_("manager"))
    elif case == "off_duty":
        env.client.post(f"{A}/drivers/{d['id']}/availability", json={"availability": "off_duty"}, headers=env.as_("manager"))
    elif case == "licence":
        b = _booking(env, paid=True, pickup_in=dt.timedelta(days=40))
        d = _driver(env, sup["id"], licence_expiry=(dt.date.today() + dt.timedelta(days=20)).isoformat())
    elif case == "supplier_mismatch":
        other = _supplier(env, f"O{_next_id()}")
        d = _driver(env, other["id"])
    elif case == "inactive_supplier":
        with env.Session() as s:
            s.get(m.CustomerCabSupplier, sup["id"]).status = "inactive"
            s.commit()
    elif case == "exact_model":
        b = _booking(env, paid=True, category="suv", model_code="crysta", model_name="Innova Crysta")
        v = _vehicle(env, sup["id"], category="suv", seats=7, model_code="innova")
    elif case == "pending":
        b = _booking(env, status="pending")
    elif case == "cancelled":
        b = _booking(env, status="cancelled")
    r = _assign(env, b.booking_ref, d, v)
    assert r.status_code == 409, (case, r.text)
    with env.Session() as s:
        row = s.scalar(select(m.CustomerCabBooking).where(m.CustomerCabBooking.booking_ref == b.booking_ref))
        assert row.driver_id is None and row.vehicle_id is None
    assert ("cab.booking.assign", "failure", b.booking_ref) in _audit_actions(env)


def test_overlapping_trips_cannot_share_a_driver_or_vehicle(env):
    sup, v, d = _fleet(env)
    first = _booking(env, paid=True, pickup_in=dt.timedelta(days=3), duration_min=180)
    assert _assign(env, first.booking_ref, d, v).status_code == 200
    # 2h later: inside 3h trip + 1h turnaround -> clash on both
    clash = _booking(env, paid=True, pickup_in=dt.timedelta(days=3, hours=2))
    r = _assign(env, clash.booking_ref, d, v)
    assert r.status_code == 409 and first.booking_ref in r.json()["detail"]
    # the same driver with a different vehicle still clashes (driver), and vice versa
    v2 = _vehicle(env, sup["id"])
    d2 = _driver(env, sup["id"])
    assert "driver is already on" in _assign(env, clash.booking_ref, d, v2).json()["detail"]
    assert "vehicle is already on" in _assign(env, clash.booking_ref, d2, v).json()["detail"]
    assert _assign(env, clash.booking_ref, d2, v2).status_code == 200
    # 4h30 later: clear of trip + turnaround
    later = _booking(env, paid=True, pickup_in=dt.timedelta(days=3, hours=4, minutes=30))
    assert _assign(env, later.booking_ref, d, v).status_code == 200
    # assignable explains the clash
    again = _booking(env, paid=True, pickup_in=dt.timedelta(days=3, hours=1))
    opts = env.client.get(f"{A}/bookings/{again.booking_ref}/assignable", headers=env.as_("viewer")).json()
    mine = next(x for x in opts["drivers"] if x["id"] == d["id"])
    assert not mine["eligible"] and any(first.booking_ref in reason for reason in mine["reasons"])


def test_round_trip_and_rental_windows_block_the_whole_period(env):
    sup, v, d = _fleet(env)
    start = dt.timedelta(days=5)
    ret = (dt.datetime.now(IST) + dt.timedelta(days=7)).date()
    rnd = _booking(env, paid=True, trip_type="round", pickup_in=start, return_date=ret)
    assert _assign(env, rnd.booking_ref, d, v).status_code == 200
    mid = _booking(env, paid=True, pickup_in=dt.timedelta(days=6))
    assert _assign(env, mid.booking_ref, d, v).status_code == 409
    rental = _booking(env, paid=True, trip_type="rental", rental="12h120", pickup_in=dt.timedelta(days=20))
    other = _booking(env, paid=True, pickup_in=dt.timedelta(days=20, hours=10))
    sup2, v2, d2 = _fleet(env)
    assert _assign(env, rental.booking_ref, d2, v2).status_code == 200
    assert _assign(env, other.booking_ref, d2, v2).status_code == 409


def test_cancelled_or_completed_trips_free_the_driver(env):
    sup, v, d = _fleet(env)
    a = _booking(env, paid=True)
    assert _assign(env, a.booking_ref, d, v).status_code == 200
    b = _booking(env, paid=True, pickup_in=dt.timedelta(days=3, minutes=30))
    assert _assign(env, b.booking_ref, d, v).status_code == 409
    assert env.client.post(f"{A}/bookings/{a.booking_ref}/cancel", json={"reason": "Customer asked by phone"},
                           headers=env.as_("manager")).status_code == 200
    assert _assign(env, b.booking_ref, d, v).status_code == 200


def test_fleet_changes_are_refused_while_on_live_trips(env):
    sup, v, d = _fleet(env)
    b = _booking(env, paid=True)
    _assign(env, b.booking_ref, d, v)
    mg = env.as_("manager")
    for r in (
        env.client.post(f"{A}/vehicles/{v['id']}/maintenance", json={"on": True}, headers=mg),
        env.client.post(f"{A}/vehicles/{v['id']}/deactivate", headers=mg),
        env.client.patch(f"{A}/vehicles/{v['id']}", json={"category": "suv"}, headers=mg),
        env.client.post(f"{A}/drivers/{d['id']}/deactivate", headers=mg),
        env.client.post(f"{A}/drivers/{d['id']}/availability", json={"availability": "off_duty"}, headers=mg),
        env.client.patch(f"{A}/drivers/{d['id']}", json={"licence_expiry": (dt.date.today() + dt.timedelta(days=1)).isoformat()}, headers=mg),
        env.client.post(f"{A}/suppliers/{sup['id']}/status", json={"status": "inactive"}, headers=mg),
    ):
        assert r.status_code == 409, r.text
        assert b.booking_ref in r.json()["detail"] or "before a trip" in r.json()["detail"]
    # harmless edits still work
    assert env.client.patch(f"{A}/vehicles/{v['id']}", json={"colour": "White"}, headers=mg).status_code == 200
    # unassign frees them
    r = env.client.post(f"{A}/bookings/{b.booking_ref}/unassign", json={}, headers=mg)
    assert r.json()["status"] == "confirmed" and r.json()["assignment"]["driver"] is None
    assert env.client.post(f"{A}/drivers/{d['id']}/deactivate", headers=mg).status_code == 200


def test_trip_lifecycle_start_complete(env):
    sup, v, d = _fleet(env)
    b = _booking(env, paid=True, pickup_in=dt.timedelta(minutes=30))
    mg = env.as_("manager")
    st = lambda s: env.client.patch(f"{A}/bookings/{b.booking_ref}/status", json={"status": s}, headers=mg)  # noqa: E731
    assert st("on_trip").status_code == 409            # no driver yet
    assert st("completed").status_code == 409          # not on trip
    _assign(env, b.booking_ref, d, v)
    r = st("on_trip")
    assert r.status_code == 200 and r.json()["times"]["started_at"]
    assert env.client.get(f"{A}/drivers/{d['id']}", headers=mg).json()["availability"] == "on_trip"
    assert env.client.get(f"{A}/vehicles/{v['id']}", headers=mg).json()["availability"] == "on_trip"
    assert env.client.post(f"{A}/bookings/{b.booking_ref}/cancel", json={"reason": "mid trip"},
                           headers=mg).status_code == 409
    r = st("completed")
    assert r.status_code == 200 and r.json()["status"] == "completed"
    assert env.client.get(f"{A}/drivers/{d['id']}", headers=mg).json()["availability"] == "available"
    assert env.client.get(f"{A}/vehicles/{v['id']}", headers=mg).json()["availability"] == "available"
    assert st("no_show").status_code == 409
    types = [t["type"] for t in r.json()["timeline"]]
    assert types == ["driver_assigned", "trip_started", "trip_completed"]
    assert [a for a, o, ent in _audit_actions(env, "cab.booking.status") if o == "success"] == ["cab.booking.status"] * 2


def test_start_is_refused_too_early_and_no_show_needs_the_pickup_time_to_pass(env):
    sup, v, d = _fleet(env)
    b = _booking(env, paid=True, pickup_in=dt.timedelta(days=2))
    _assign(env, b.booking_ref, d, v)
    mg = env.as_("manager")
    r = env.client.patch(f"{A}/bookings/{b.booking_ref}/status", json={"status": "on_trip"}, headers=mg)
    assert r.status_code == 409 and "two hours" in r.json()["detail"]
    assert env.client.patch(f"{A}/bookings/{b.booking_ref}/status", json={"status": "no_show"},
                            headers=mg).status_code == 409
    past = _booking(env, paid=True, pickup_in=dt.timedelta(hours=-1))
    r = env.client.patch(f"{A}/bookings/{past.booking_ref}/status", json={"status": "no_show", "note": "Waited 45 min"},
                         headers=mg)
    assert r.status_code == 200 and r.json()["status"] == "no_show"
    assert r.json()["timeline"][-1] == r.json()["timeline"][-1] | {"type": "note", "visible_to_customer": False}


@pytest.mark.parametrize("target", ["pending", "cancelled", "driver_assigned", "teleported"])
def test_status_endpoint_refuses_moves_that_have_their_own_door(env, target):
    b = _booking(env, paid=True)
    r = env.client.patch(f"{A}/bookings/{b.booking_ref}/status", json={"status": target}, headers=env.as_("manager"))
    assert r.status_code in (400, 409)


def test_confirm_goes_through_payment_verification_only(env):
    mg = env.as_("manager")
    unpaid = _booking(env, status="pending")
    r = env.client.patch(f"{A}/bookings/{unpaid.booking_ref}/status", json={"status": "confirmed"}, headers=mg)
    assert r.status_code == 409 and "no captured payment" in r.json()["detail"]
    short = _booking(env, status="pending", paid=Decimal("500"))
    r = env.client.patch(f"{A}/bookings/{short.booking_ref}/status", json={"status": "confirmed"}, headers=mg)
    assert r.status_code == 409 and "does not match" in r.json()["detail"]
    ok = _booking(env, status="pending", paid=True)
    r = env.client.patch(f"{A}/bookings/{ok.booking_ref}/status", json={"status": "confirmed"}, headers=mg)
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    assert r.json()["timeline"][-1]["type"] == "payment_captured"


def test_staff_notes_are_hidden_from_the_customer(env):
    b = _booking(env, paid=True)
    r = env.client.post(f"{A}/bookings/{b.booking_ref}/notes", json={"note": "Rider asked for a child seat"},
                        headers=env.as_("manager"))
    assert r.status_code == 200
    ev = r.json()["timeline"][-1]
    assert ev["type"] == "note" and ev["visible_to_customer"] is False
    with env.Session() as s:
        from app.services import customer_cab_booking_service as cab_bookings

        row = s.scalar(select(m.CustomerCabBooking).where(m.CustomerCabBooking.booking_ref == b.booking_ref))
        public = cab_bookings.to_customer_dict(s, row, detail=True)
    assert "child seat" not in str(public)


# ===========================================================================
# 5. Admin cancel + the SHARED cancellation and refund desks
# ===========================================================================
CX = "/api/admin/cancellations"


@pytest.fixture()
def refund_desk(env, monkeypatch):
    """A maker, a separate checker, a cancellation-desk operator and a fake
    gateway. Maker-checker ON (threshold 0) -- the production default."""
    from app.config import settings
    from app.services import payments as payment_providers
    from tests.test_customer_refunds import Gateway

    monkeypatch.setattr(settings, "refund_approval_threshold_minor", 0)
    gw = Gateway(name="mock")
    monkeypatch.setattr(payment_providers, "get_provider_named", lambda name: gw)
    env.users["maker"] = _user(env, UserRole.ADMIN, [P.B2C_REFUNDS_VIEW], "maker")
    env.users["checker"] = _user(env, UserRole.ADMIN, ["refund.authorize", P.B2C_REFUNDS_VIEW], "checker")
    env.users["desk"] = _user(env, UserRole.ADMIN, [P.B2C_CUSTOMERS_VIEW, P.B2C_CUSTOMERS_MANAGE], "desk")
    env.gateway = gw
    return env


def _cab_requests(e, ref):
    with e.Session() as s:
        return s.scalars(select(m.CustomerCancellationRequest).where(
            m.CustomerCancellationRequest.booking_ref == ref)).all()


def test_admin_cancel_opens_a_full_refund_that_still_needs_two_people(refund_desk):
    """The cab desk opens the refund; only the refund desk can make it, and only
    with two different people. Cab scopes alone do not admit anyone to the
    refund desk (B2C_SCOPES_WITHOUT_REFUND_DESK)."""
    e = refund_desk
    c = _customer(e)
    b = _booking(e, c, paid=True)
    r = e.client.post(f"{A}/bookings/{b.booking_ref}/cancel", json={"reason": "Vehicle breakdown, no spare car"},
                      headers=e.as_("manager"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "cancelled" and body["cancelled_by"] == "admin"
    cx = body["cancellations"][0]
    assert cx["status"] == "approved" and cx["refund_amount"] == 1050         # D5: full refund
    assert body["refund_status"]["code"] == "initiated"
    assert e.gateway.calls == []                                             # nothing moved yet
    cref = cx["cancellation_ref"]
    # the shared desk shows it, as a Cab, with a route
    lst = e.client.get(CX, params={"search": b.booking_ref}, headers=e.as_("desk")).json()
    assert lst["items"][0]["service_type"] == "Cab"
    one = e.client.get(f"{CX}/{cref}", headers=e.as_("desk")).json()
    assert one["destination"] == "Hyderabad → Warangal" and float(one["booking_amount"]) == 1050
    # no B2C scope, or ONLY cab scopes: refused at the refund desk's door
    for who in ("b2b_admin", "viewer", "manager"):
        assert e.client.post(f"{CX}/{cref}/refund", json={}, headers=e.as_(who)).status_code == 403, who
        assert e.client.get(f"{CX}/{cref}/refund", headers=e.as_(who)).status_code == 403, who
    # maker starts it -> waits for a second person
    r = e.client.post(f"{CX}/{cref}/refund", json={}, headers=e.as_("maker"))
    assert r.status_code == 200 and r.json()["outcome"] == "awaiting_approval", r.text
    assert e.gateway.calls == []
    again = e.client.post(f"{CX}/{cref}/refund", json={}, headers=e.as_("maker"))
    assert again.json()["outcome"] == "existing"                             # idempotent
    with e.Session() as s:
        attempt = s.scalar(select(m.CustomerRefundAttempt).where(m.CustomerRefundAttempt.cancellation_ref == cref))
        assert attempt.payment_table == "customer_cab_booking_payments" and attempt.approval_required
        aid = attempt.refund_attempt_id
    # neither the maker nor the cab manager can approve it
    assert e.client.post(f"{CX}/{cref}/refund/attempts/{aid}/authorize", headers=e.as_("maker")).status_code == 403
    assert e.client.post(f"{CX}/{cref}/refund/attempts/{aid}/authorize", headers=e.as_("manager")).status_code == 403
    assert e.gateway.calls == []
    r = e.client.post(f"{CX}/{cref}/refund/attempts/{aid}/authorize", headers=e.as_("checker"))
    assert r.status_code == 200 and r.json()["outcome"] == "succeeded", r.text
    assert len(e.gateway.calls) == 1 and e.gateway.calls[0]["amount"] == 105000
    assert e.gateway.calls[0]["payment"] == f"pay_{b.booking_ref}"
    detail = e.client.get(f"{A}/bookings/{b.booking_ref}", headers=e.as_("viewer")).json()
    assert detail["refund_status"]["code"] == "refunded"
    assert detail["payments"][0]["status"] == "refunded"
    assert detail["cancellations"][0]["status"] == "refunded"
    # a further refund is refused: fully refunded
    assert e.client.post(f"{CX}/{cref}/refund", json={}, headers=e.as_("maker")).status_code == 409
    assert len(e.gateway.calls) == 1


def test_admin_cancel_amounts(refund_desk):
    e = refund_desk
    mg = e.as_("manager")
    paid = _booking(e, paid=True)
    r = e.client.post(f"{A}/bookings/{paid.booking_ref}/cancel", json={"reason": "Driver strike", "refund_amount": 2000},
                      headers=mg)
    assert r.status_code == 400
    r = e.client.post(f"{A}/bookings/{paid.booking_ref}/cancel", json={"reason": "Driver strike", "refund_amount": 800},
                      headers=mg)
    assert r.json()["cancellations"][0]["refund_amount"] == 800
    assert e.client.post(f"{A}/bookings/{paid.booking_ref}/cancel", json={"reason": "again"},
                         headers=mg).status_code == 409
    unpaid = _booking(e, status="pending")
    assert e.client.post(f"{A}/bookings/{unpaid.booking_ref}/cancel", json={"reason": "dup", "refund_amount": 10},
                         headers=mg).status_code == 409
    r = e.client.post(f"{A}/bookings/{unpaid.booking_ref}/cancel", json={"reason": "Duplicate booking"}, headers=mg)
    assert r.status_code == 200 and r.json()["cancellations"] == []
    with e.Session() as s:
        n = s.scalars(select(m.CustomerNotification).where(
            m.CustomerNotification.related_ref == unpaid.booking_ref)).all()
        assert [x.title for x in n] == ["Booking cancelled"]
        logs = s.scalars(select(m.CustomerAuditLog).where(m.CustomerAuditLog.action == "Cab booking cancelled by support")).all()
        assert len(logs) == 2
    assert [a for a, o, ent in _audit_actions(e, "cab.booking.cancel")].count("cab.booking.cancel") == 5  # 2 ok + 3 refused


def test_customer_cancellation_now_refunds_through_the_shared_desk(refund_desk):
    """The Stage 2 gap: a customer's online cancellation wrote an approved
    request the refund desk could not resolve (JPC unknown). Now it can."""
    from app.services import customer_cab_booking_service as cab_bookings

    e = refund_desk
    c = _customer(e)
    b = _booking(e, c, paid=True, pickup_in=dt.timedelta(days=5))
    with e.Session() as s:
        row = s.scalar(select(m.CustomerCabBooking).where(m.CustomerCabBooking.booking_ref == b.booking_ref))
        out = cab_bookings.cancel(s, s.get(m.Customer, c.customer_id), row, "Plans changed")
        s.commit()
        cref = out["request"].cancellation_ref
    ov = e.client.get(f"{CX}/{cref}/refund", headers=e.as_("maker"))
    assert ov.status_code == 200, ov.text
    r = e.client.post(f"{CX}/{cref}/refund", json={}, headers=e.as_("maker"))
    aid = r.json()["overview"]["attempts"][0]["attempt_id"] if "attempt_id" in r.json()["overview"]["attempts"][0] \
        else r.json()["overview"]["attempts"][0]["id"]
    r = e.client.post(f"{CX}/{cref}/refund/attempts/{aid}/authorize", headers=e.as_("checker"))
    assert r.json()["outcome"] == "succeeded", r.text
    assert e.gateway.calls[0]["amount"] == 105000                           # free cancellation: everything back


def test_generic_request_for_a_cab_is_approved_through_the_cab_cancellation(refund_desk):
    e = refund_desk
    c = _customer(e)
    b = _booking(e, c, paid=True)
    with e.Session() as s:
        created = cancellations.create_request(s, s.get(m.Customer, c.customer_id), b.booking_ref, "Need to reschedule")
        assert created["service_type"] == "Cab"
        cref = created["cancellation_id"]
    r = e.client.patch(f"{CX}/{cref}", json={"action": "approve", "refund_amount": 900}, headers=e.as_("desk"))
    assert r.status_code == 200, r.text
    detail = e.client.get(f"{A}/bookings/{b.booking_ref}", headers=e.as_("viewer")).json()
    assert detail["status"] == "cancelled" and detail["cancelled_by"] == "admin"
    assert detail["timeline"][-1]["type"] == "cancelled"
    reqs = _cab_requests(e, b.booking_ref)
    assert len(reqs) == 1 and reqs[0].status == "approved" and Decimal(str(reqs[0].refund_amount)) == 900


def test_generic_approval_refuses_a_cab_trip_under_way(refund_desk):
    e = refund_desk
    c = _customer(e)
    b = _booking(e, c, paid=True, status="on_trip")
    with e.Session() as s:
        cref = cancellations.create_request(s, s.get(m.Customer, c.customer_id), b.booking_ref, "x")["cancellation_id"]
    r = e.client.patch(f"{CX}/{cref}", json={"action": "approve", "refund_amount": 0}, headers=e.as_("desk"))
    assert r.status_code == 409
    with e.Session() as s:
        assert s.scalar(select(m.CustomerCabBooking.status).where(
            m.CustomerCabBooking.booking_ref == b.booking_ref)) == "on_trip"


def test_payment_captured_after_cancellation_opens_one_full_refund(refund_desk):
    from app.services import payment_verification_cab_service as verify

    e = refund_desk
    c = _customer(e)
    b = _booking(e, c, status="cancelled", paid=True)
    for _ in range(2):  # a replayed verification must not duplicate anything
        with e.Session() as s:
            row = s.scalar(select(m.CustomerCabBooking).where(m.CustomerCabBooking.booking_ref == b.booking_ref))
            pay = s.scalar(select(m.CustomerCabBookingPayment).where(
                m.CustomerCabBookingPayment.cab_booking_id == row.customer_cab_booking_id))
            assert verify.confirm_booking(s, pay, row) is False
            s.commit()
    reqs = _cab_requests(e, b.booking_ref)
    assert len(reqs) == 1 and reqs[0].status == "approved" and Decimal(str(reqs[0].refund_amount)) == Decimal("1050")
    detail = e.client.get(f"{A}/bookings/{b.booking_ref}", headers=e.as_("viewer")).json()
    assert detail["status"] == "cancelled"                                  # never revived
    hidden = [t for t in detail["timeline"] if t["type"] == "payment_after_cancellation"]
    assert len(hidden) == 1 and not hidden[0]["visible_to_customer"]
    # and it refunds through the desk like any other
    cref = reqs[0].cancellation_ref
    r = e.client.post(f"{CX}/{cref}/refund", json={}, headers=e.as_("maker"))
    assert r.json()["outcome"] == "awaiting_approval"


def test_capture_on_a_cancelled_booking_reuses_an_open_request(refund_desk):
    from app.services import payment_verification_cab_service as verify

    e = refund_desk
    c = _customer(e)
    b = _booking(e, c, status="cancelled", paid=True)
    with e.Session() as s:
        s.add(m.CustomerCancellationRequest(cancellation_ref="CXL-PRE-1", customer_id=c.customer_id, product="cab",
                                            booking_ref=b.booking_ref, status="requested", reason="x"))
        s.commit()
    with e.Session() as s:
        row = s.scalar(select(m.CustomerCabBooking).where(m.CustomerCabBooking.booking_ref == b.booking_ref))
        pay = s.scalar(select(m.CustomerCabBookingPayment).where(
            m.CustomerCabBookingPayment.cab_booking_id == row.customer_cab_booking_id))
        verify.confirm_booking(s, pay, row)
        s.commit()
    reqs = _cab_requests(e, b.booking_ref)
    assert [(r.cancellation_ref, r.status) for r in reqs] == [("CXL-PRE-1", "approved")]
    assert Decimal(str(reqs[0].refund_amount)) == Decimal("1050")


# ===========================================================================
# 6. The existing payment desk and My Payments
# ===========================================================================
PAY = "/api/admin/customer-payments"


def test_cab_payments_appear_on_the_existing_payment_desk(env):
    env.users["payments"] = _user(env, UserRole.ADMIN, [P.B2C_PAYMENTS_VERIFY], "payments")
    b = _booking(env, paid=True, pickup_in=dt.timedelta(days=2))
    _booking(env, status="pending")
    h = env.as_("payments")
    lst = env.client.get(PAY, params={"product": "cab"}, headers=h)
    assert lst.status_code == 200, lst.text
    items = lst.json()["items"]
    assert len(items) == 1 and items[0]["product"] == "cab" and items[0]["booking_ref"] == b.booking_ref
    assert items[0]["package_name"] == "Hyderabad → Warangal"
    assert items[0]["travel_date"] == cab_pricing.to_ist(NOW + dt.timedelta(days=2)).date().isoformat()
    assert env.client.get(PAY, params={"search": b.booking_ref}, headers=h).json()["total"] == 1
    pid = items[0]["payment_id"]
    one = env.client.get(f"{PAY}/cab/{pid}", headers=h)
    assert one.status_code == 200 and one.json()["booking_ref"] == b.booking_ref
    counts = env.client.get(f"{PAY}/counts", headers=h).json()
    assert counts["by_status"]["captured"] == 1
    # the cab desk scopes alone do not open the payment desk
    assert env.client.get(PAY, headers=env.as_("manager")).status_code == 403


def test_my_payments_lists_only_my_cab_payments(env):
    from app.services import customer_account_service as acct

    me, other = _customer(env), _customer(env)
    mine = _booking(env, me, paid=True)
    _booking(env, other, paid=True)
    with env.Session() as s:
        page = acct.list_payments_for_customer(s, s.get(m.Customer, me.customer_id))
    assert [(x["service_type"], x["booking_ref"]) for x in page["items"]] == [("cab", mine.booking_ref)]
    assert page["total"] == 1 and page["items"][0]["status"] == "captured"


# ===========================================================================
# 7. Dashboard
# ===========================================================================
def test_dashboard_totals_revenue_and_review(env):
    sup, v, d = _fleet(env)
    soon = _booking(env, paid=True, pickup_in=dt.timedelta(hours=5))                 # unassigned within 24h
    _booking(env, paid=True, pickup_in=dt.timedelta(days=4))
    _booking(env, status="pending")
    stuck = _booking(env, status="pending", paid=Decimal("500"))                      # captured, not confirmed
    late = _booking(env, status="cancelled", paid=True)                               # refund owed, no request
    with env.Session() as s:
        row = s.scalar(select(m.CustomerCabBooking).where(m.CustomerCabBooking.booking_ref == late.booking_ref))
        row.cancelled_at = NOW - dt.timedelta(hours=1)
        row.cancelled_by = "customer"
        s.commit()
    _driver(env, sup["id"], full_name="Expiring Soon",
            licence_expiry=(dt.date.today() + dt.timedelta(days=7)).isoformat())
    body = env.client.get(f"{A}/dashboard", headers=env.as_("viewer")).json()
    assert body["totals"]["bookings"] == 5
    assert body["totals"]["by_status"] == {"confirmed": 2, "pending": 2, "cancelled": 1}
    assert [x["booking_ref"] for x in body["unassigned_within_24h"]] == [soon.booking_ref]
    assert body["revenue"]["captured"] == 1050 * 3 + 500 and body["revenue"]["refunded"] == 0
    assert body["payments"]["captured"]["count"] == 4
    assert body["cancellations"] == {"total": 1, "by": {"customer": 1}}
    kinds = {(r["kind"], r.get("booking_ref")) for r in body["needs_review"]}
    assert ("captured_not_confirmed", stuck.booking_ref) in kinds
    assert ("refund_owed_without_request", late.booking_ref) in kinds
    assert any(r["kind"] == "licence_expiring" and "Expiring Soon" in r["detail"] for r in body["needs_review"])
    assert len(body["trend"]) == 30 and sum(t["bookings"] for t in body["trend"]) == 5
    # range validation
    assert env.client.get(f"{A}/dashboard", params={"from": "2026-01-01", "to": "2026-12-31"},
                          headers=env.as_("viewer")).status_code == 400
    assert env.client.get(f"{A}/dashboard", params={"from": "2026-12-05", "to": "2026-12-01"},
                          headers=env.as_("viewer")).status_code == 400


def test_dashboard_counts_refunds_awaiting_a_second_approver(refund_desk):
    e = refund_desk
    b = _booking(e, paid=True)
    cx = e.client.post(f"{A}/bookings/{b.booking_ref}/cancel", json={"reason": "Operator cancelled"},
                       headers=e.as_("manager")).json()["cancellations"][0]["cancellation_ref"]
    e.client.post(f"{CX}/{cx}/refund", json={}, headers=e.as_("maker"))
    body = e.client.get(f"{A}/dashboard", headers=e.as_("viewer")).json()
    assert body["refunds"]["awaiting_second_approval"] == 1
    assert body["refunds"]["requests_by_status"] == {"refund_processing": 1}
    assert body["cancellations"]["by"] == {"admin": 1}


# ===========================================================================
# Review fixes: refund-desk admission and the generic-approval default
# ===========================================================================
def test_cab_scopes_never_make_a_refund_maker_but_refund_scopes_still_do(refund_desk):
    from app.auth import rbac

    e = refund_desk
    assert rbac.B2C_SCOPES_WITHOUT_REFUND_DESK == {P.B2C_CABS_VIEW, P.B2C_CABS_MANAGE}
    e.users["cab_and_refunds"] = _user(e, UserRole.ADMIN, [P.B2C_CABS_MANAGE, P.B2C_REFUNDS_VIEW], "cab_and_refunds")
    b = _booking(e, paid=True)
    cref = e.client.post(f"{A}/bookings/{b.booking_ref}/cancel", json={"reason": "Operator cancelled"},
                         headers=e.as_("manager")).json()["cancellations"][0]["cancellation_ref"]
    r = e.client.post(f"{CX}/{cref}/refund", json={}, headers=e.as_("cab_and_refunds"))
    assert r.status_code == 200 and r.json()["outcome"] == "awaiting_approval"
    assert e.gateway.calls == []
    # existing domain members are untouched (e.g. a customers-desk operator)
    assert e.client.get(CX, headers=e.as_("desk")).status_code == 200


def test_refund_desk_permission_matrix(refund_desk):
    """Who may see, start and approve a cab refund (Cab Stage 5, task 1).

    The cab booking's "Open refund desk" link 403'd for a super admin: the desk's
    list and detail need ``customer.view``, which super admin deliberately lacks.
    The fix is NOT to widen anyone's access: the refund position is shown
    read-only on the cab booking, and the desk link is offered only to users the
    desk admits. This pins the server-side matrix the UI mirrors."""
    e = refund_desk
    b = _booking(e, paid=True)
    cref = e.client.post(f"{A}/bookings/{b.booking_ref}/cancel", json={"reason": "No vehicle available"},
                         headers=e.as_("manager")).json()["cancellations"][0]["cancellation_ref"]

    def code(method, path, who, **kw):
        return e.client.request(method, path, headers=e.as_(who), **kw).status_code

    # super admin: refund position yes, customer records / money movement no
    assert code("GET", CX, "super") == 403
    assert code("GET", f"{CX}/{cref}", "super") == 403
    assert code("GET", f"{CX}/{cref}/refund", "super") == 200
    assert code("POST", f"{CX}/{cref}/refund", "super", json={}) == 403
    # cab-only and no-B2C admins: refused at the desk door for every route
    for who in ("viewer", "manager", "b2b_admin"):
        assert code("GET", CX, who) == 403, who
        assert code("GET", f"{CX}/{cref}", who) == 403, who
        assert code("GET", f"{CX}/{cref}/refund", who) == 403, who
        assert code("POST", f"{CX}/{cref}/refund", who, json={}) == 403, who
    # PRE-EXISTING rule, pinned so any change is deliberate: b2c.pricing.manage
    # is a shared (hotel + cab) B2C scope, so it -- not the cab scope beside it
    # -- puts the "pricer" in the refund domain, where the admin role's default
    # refund.execute makes it a maker. Narrowing that is an owner decision.
    assert code("GET", CX, "pricer") == 200
    # a refund-desk member sees the desk
    for who in ("maker", "checker", "desk"):
        assert code("GET", CX, who) == 200, who
        assert code("GET", f"{CX}/{cref}/refund", who) == 200, who
    # maker-checker: the maker starts, cannot approve its own; super admin and
    # the cab manager cannot approve; a different explicit authorizer can.
    r = e.client.post(f"{CX}/{cref}/refund", json={}, headers=e.as_("maker"))
    assert r.status_code == 200 and r.json()["outcome"] == "awaiting_approval", r.text
    with e.Session() as s:
        aid = s.scalar(select(m.CustomerRefundAttempt.refund_attempt_id).where(
            m.CustomerRefundAttempt.cancellation_ref == cref))
    auth = f"{CX}/{cref}/refund/attempts/{aid}/authorize"
    for who in ("maker", "super", "manager", "desk"):
        assert code("POST", auth, who) == 403, who
    assert e.gateway.calls == []
    # the cab booking itself shows every cab viewer the refund position read-only
    detail = e.client.get(f"{A}/bookings/{b.booking_ref}", headers=e.as_("viewer")).json()
    ov = detail["cancellations"][0]["refund"]
    assert float(ov["captured_amount"]) == 1050 and float(ov["previously_refunded"]) == 0
    (att,) = ov["attempts"]
    assert att["status_label"] == "Awaiting approval" and att["approval_required"]
    assert att["initiated_by"]["id"] == e.users["maker"]["id"] and att["approved_by"] is None
    r = e.client.post(auth, headers=e.as_("checker"))
    assert r.status_code == 200 and r.json()["outcome"] == "succeeded", r.text
    att = e.client.get(f"{A}/bookings/{b.booking_ref}", headers=e.as_("viewer")).json()["cancellations"][0]["refund"]["attempts"][0]
    assert att["approved_by"]["id"] == e.users["checker"]["id"] != att["initiated_by"]["id"]


def test_cab_admin_ui_only_links_the_refund_desk_for_users_it_admits():
    """The cab screen must not send a super admin (or a cab-only user) to a
    desk that 403s them, and must not grant anything client-side."""
    js = (pathlib.Path(__file__).resolve().parents[2] / "frontend/assets/js/admin-cab.js").read_text(encoding="utf-8")
    assert "function canUseRefundDesk" in js
    assert "indexOf('customer.view')" in js and "CAB_ONLY_SCOPES = ['b2c.cabs.view', 'b2c.cabs.manage']" in js
    assert "rs.cancellation_ref && P.desk ?" in js
    assert "refundPosition(b.cancellations" in js


@pytest.mark.parametrize("pickup_in, expected", [
    (dt.timedelta(days=3), Decimal("1050.00")),        # free-cancellation window -> everything back
    (dt.timedelta(hours=4), Decimal("787.00")),        # 25% charge window: 1050 - 263
    (dt.timedelta(hours=1), Decimal("0.00")),          # no-refund window
])
def test_generic_approval_of_a_cab_defaults_to_the_bookings_own_policy(refund_desk, pickup_in, expected):
    e = refund_desk
    c = _customer(e)
    b = _booking(e, c, paid=True, pickup_in=pickup_in)
    with e.Session() as s:
        cref = cancellations.create_request(s, s.get(m.Customer, c.customer_id), b.booking_ref, "x")["cancellation_id"]
    r = e.client.patch(f"{CX}/{cref}", json={"action": "approve"}, headers=e.as_("desk"))
    assert r.status_code == 200, r.text
    (req,) = _cab_requests(e, b.booking_ref)
    assert req.status == "approved" and Decimal(str(req.refund_amount)) == expected


def test_generic_approval_policy_is_judged_when_the_customer_asked(refund_desk):
    e = refund_desk
    c = _customer(e)
    b = _booking(e, c, paid=True, pickup_in=dt.timedelta(hours=4))
    with e.Session() as s:
        cref = cancellations.create_request(s, s.get(m.Customer, c.customer_id), b.booking_ref, "x")["cancellation_id"]
        req = s.scalar(select(m.CustomerCancellationRequest).where(m.CustomerCancellationRequest.cancellation_ref == cref))
        req.created_at = NOW - dt.timedelta(days=1)        # asked while it was still free to cancel
        s.commit()
    e.client.patch(f"{CX}/{cref}", json={"action": "approve"}, headers=e.as_("desk"))
    (req,) = _cab_requests(e, b.booking_ref)
    assert Decimal(str(req.refund_amount)) == Decimal("1050.00")


def test_generic_approval_keeps_an_amount_the_desk_entered_and_unpaid_stays_unset(refund_desk):
    e = refund_desk
    c = _customer(e)
    paid = _booking(e, c, paid=True)
    unpaid = _booking(e, c)
    with e.Session() as s:
        cust = s.get(m.Customer, c.customer_id)
        c1 = cancellations.create_request(s, cust, paid.booking_ref, "x")["cancellation_id"]
        c2 = cancellations.create_request(s, cust, unpaid.booking_ref, "x")["cancellation_id"]
    e.client.patch(f"{CX}/{c1}", json={"action": "approve", "refund_amount": 500}, headers=e.as_("desk"))
    e.client.patch(f"{CX}/{c2}", json={"action": "approve"}, headers=e.as_("desk"))
    assert Decimal(str(_cab_requests(e, paid.booking_ref)[0].refund_amount)) == 500
    assert _cab_requests(e, unpaid.booking_ref)[0].refund_amount is None


# ===========================================================================
# TripJack supplier visibility (demo) — admin list/detail, RBAC, no fleet regression
# ===========================================================================
def test_admin_list_shows_tripjack_supplier_fields_and_pending_flag(env, monkeypatch):
    e = env
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    fleet_row = _booking(e, source_supplier="fleet")
    pending = _booking(e, source_supplier="tripjack", tripjack_booking_status="not_started")
    confirmed = _booking(e, source_supplier="tripjack", tripjack_booking_status="paid",
                         tripjack_booking_id="TJ-DEMO-1")
    items = {i["booking_ref"]: i for i in e.client.get(f"{A}/bookings", headers=e.as_("viewer")).json()["items"]}

    fleet_item = items[fleet_row.booking_ref]
    assert fleet_item["source_supplier"] == "fleet"
    assert fleet_item["tripjack_booking_status"] is None
    assert fleet_item["pending_tripjack_confirmation"] is False
    assert fleet_item["tripjack_demo"] is False

    pending_item = items[pending.booking_ref]
    assert pending_item["source_supplier"] == "tripjack"
    assert pending_item["pending_tripjack_confirmation"] is True
    assert pending_item["tripjack_demo"] is True, "mock supplier -> must be flagged as demo"

    confirmed_item = items[confirmed.booking_ref]
    assert confirmed_item["tripjack_booking_status"] == "paid"
    assert confirmed_item["tripjack_booking_id"] == "TJ-DEMO-1"
    assert confirmed_item["pending_tripjack_confirmation"] is False
    assert confirmed_item["tripjack_demo"] is True


def test_admin_list_source_supplier_filter(env):
    e = env
    _booking(e, source_supplier="fleet")
    tj = _booking(e, source_supplier="tripjack", tripjack_booking_status="not_started")
    r = e.client.get(f"{A}/bookings", params={"source_supplier": "tripjack"}, headers=e.as_("viewer"))
    refs = [i["booking_ref"] for i in r.json()["items"]]
    assert refs == [tj.booking_ref]


def test_admin_detail_shows_tripjack_fields(env, monkeypatch):
    e = env
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    b = _booking(e, source_supplier="tripjack", tripjack_booking_status="not_started")
    body = e.client.get(f"{A}/bookings/{b.booking_ref}", headers=e.as_("viewer")).json()
    assert body["source_supplier"] == "tripjack"
    assert body["tripjack_booking_status"] == "not_started"
    assert body["pending_tripjack_confirmation"] is True
    assert body["tripjack_demo"] is True


def test_admin_detail_fleet_booking_unaffected(env):
    e = env
    b = _booking(e, source_supplier="fleet")
    body = e.client.get(f"{A}/bookings/{b.booking_ref}", headers=e.as_("viewer")).json()
    assert body["source_supplier"] == "fleet"
    assert body["pending_tripjack_confirmation"] is False
    assert body["tripjack_demo"] is False
    # Pre-existing fleet response shape unchanged — spot-check a few fields.
    assert body["status"] == "confirmed" and "assignment" in body and "fare" in body


def test_admin_tripjack_visibility_respects_existing_rbac(env):
    e = env
    b = _booking(e, source_supplier="tripjack", tripjack_booking_status="not_started")
    assert e.client.get(f"{A}/bookings/{b.booking_ref}").status_code in (401, 403)
    assert e.client.get(f"{A}/bookings/{b.booking_ref}", headers=e.as_("b2b_admin")).status_code == 403
    assert e.client.get(f"{A}/bookings/{b.booking_ref}", headers=e.as_("viewer")).status_code == 200


# ===========================================================================
# TripJack supplier LIFECYCLE admin actions (Phase 3) — HDFC payment gate,
# supplier-payment wiring, RBAC, idempotency, fleet non-interference.
# ===========================================================================
def _tj_book(e, *, source_supplier="tripjack", tripjack_booking_status="not_started", paid=None):
    return _booking(e, source_supplier=source_supplier, tripjack_booking_status=tripjack_booking_status, paid=paid)


def test_tripjack_lifecycle_actions_refused_until_customer_payment_captured(env, monkeypatch):
    e = env
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    unpaid = _tj_book(e)  # no CustomerCabBookingPayment row at all
    for action, body in (("book", {}), ("pay", {}), ("confirm", {"note": "x"})):
        r = e.client.post(f"{A}/bookings/{unpaid.booking_ref}/tripjack/{action}", json=body,
                          headers=e.as_("manager"))
        assert r.status_code == 409, (action, r.text)
        assert "payment" in r.json()["detail"].lower()


def test_tripjack_booking_creation_permitted_once_payment_captured(env, monkeypatch):
    e = env
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    b = _tj_book(e, paid=True)
    r = e.client.post(f"{A}/bookings/{b.booking_ref}/tripjack/book", json={}, headers=e.as_("manager"))
    assert r.status_code == 200, r.text
    assert r.json()["tripjack_booking_status"] == "payment_pending"
    assert r.json()["tripjack_booking_id"]


def test_tripjack_full_supplier_lifecycle_reaches_paid_and_is_idempotent(env, monkeypatch):
    e = env
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    b = _tj_book(e, paid=True)
    r1 = e.client.post(f"{A}/bookings/{b.booking_ref}/tripjack/book", json={}, headers=e.as_("manager"))
    assert r1.json()["tripjack_booking_status"] == "payment_pending"
    # Duplicate "book" — must not create a second vendor booking / change anything.
    r1b = e.client.post(f"{A}/bookings/{b.booking_ref}/tripjack/book", json={}, headers=e.as_("manager"))
    assert r1b.json()["tripjack_booking_id"] == r1.json()["tripjack_booking_id"]

    r2 = e.client.post(f"{A}/bookings/{b.booking_ref}/tripjack/pay", json={}, headers=e.as_("manager"))
    assert r2.json()["tripjack_booking_status"] == "payment_awaiting_manual_verification"
    # Duplicate "pay" — no-op, never a second wallet debit.
    r2b = e.client.post(f"{A}/bookings/{b.booking_ref}/tripjack/pay", json={}, headers=e.as_("manager"))
    assert r2b.json()["tripjack_booking_status"] == "payment_awaiting_manual_verification"

    r3 = e.client.post(f"{A}/bookings/{b.booking_ref}/tripjack/confirm", json={"note": "Verified via mock demo."},
                       headers=e.as_("manager"))
    assert r3.status_code == 200, r3.text
    assert r3.json()["tripjack_booking_status"] == "paid"
    # Duplicate "confirm" once already paid — safe no-op, not a 409.
    r3b = e.client.post(f"{A}/bookings/{b.booking_ref}/tripjack/confirm", json={"note": "again"},
                        headers=e.as_("manager"))
    assert r3b.status_code == 200
    assert r3b.json()["tripjack_booking_status"] == "paid"

    detail = e.client.get(f"{A}/bookings/{b.booking_ref}", headers=e.as_("viewer")).json()
    assert detail["tripjack_booking_status"] == "paid"
    assert detail["pending_tripjack_confirmation"] is False


def test_tripjack_confirm_before_pay_is_refused(env, monkeypatch):
    e = env
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    b = _tj_book(e, tripjack_booking_status="payment_pending", paid=True)
    with e.Session() as s:
        row = s.query(m.CustomerCabBooking).filter_by(customer_cab_booking_id=b.customer_cab_booking_id).one()
        row.tripjack_booking_id = "TJMOCK1"
        s.commit()
    r = e.client.post(f"{A}/bookings/{b.booking_ref}/tripjack/confirm", json={"note": "too early"},
                      headers=e.as_("manager"))
    assert r.status_code == 409, r.text


def test_tripjack_lifecycle_actions_require_manage_not_just_view(env, monkeypatch):
    e = env
    import app.config
    monkeypatch.setattr(app.config.settings, "cab_supplier", "mock")
    b = _tj_book(e, paid=True)
    for action, body in (("book", {}), ("pay", {}), ("confirm", {"note": "x"})):
        r = e.client.post(f"{A}/bookings/{b.booking_ref}/tripjack/{action}", json=body, headers=e.as_("viewer"))
        assert r.status_code == 403, (action, r.text)
    # MANAGE can execute the first permitted step.
    r = e.client.post(f"{A}/bookings/{b.booking_ref}/tripjack/book", json={}, headers=e.as_("manager"))
    assert r.status_code == 200


def test_tripjack_lifecycle_actions_refused_for_a_fleet_booking(env):
    e = env
    fleet_b = _booking(e, source_supplier="fleet", paid=True)
    for action, body in (("book", {}), ("pay", {}), ("confirm", {"note": "x"})):
        r = e.client.post(f"{A}/bookings/{fleet_b.booking_ref}/tripjack/{action}", json=body,
                          headers=e.as_("manager"))
        assert r.status_code == 400, (action, r.text)
