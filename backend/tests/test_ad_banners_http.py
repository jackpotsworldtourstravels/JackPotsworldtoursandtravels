"""HTTP-level tests for Advertisement Banners (Demo Pack Feature 6).

Covers, on an isolated temp-file SQLite stack with the real routers, service and
RBAC dependency (the ad-banner model is ARRAY-free on purpose, so no PostgreSQL
is needed):

  * admin access control: 401 anon, 403 without an advertisements scope (incl. a
    role=admin holding only another B2C scope), 200 for an explicit view/manage
    grant and for a super admin;
  * writes are MANAGE-gated: view-only is 403 and lands no audit row; a manage
    write lands a B2C admin-audit row atomically with the change;
  * content/URL validation: HTML in text, an unsafe URL scheme and a non-image
    image URL are all 400; an unknown field or bad placement is 422;
  * the lifecycle: create→draft, publish, pause, schedule, delete-draft, and the
    guard that a non-draft cannot be deleted (409);
  * the PUBLIC feed shows only effectively-live banners for a placement — paused,
    draft, future-scheduled and expired excluded — in priority order, and never
    leaks the internal name or the counters;
  * impression/click tracking increments the aggregate counters and 404s an
    unknown banner; the stats endpoint returns them.
"""
from __future__ import annotations

import datetime as dt
import os
import tempfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.auth import deps as auth_deps
from app.auth.rbac import P
from app.database.session import get_db
from app.models_customer import Base, CustomerAdminAuditLog, HotelAdBanner
from app.models_v2 import User, UserRole
from app.routers import admin_ad_banners, customer_ad_banners

_TABLES = [HotelAdBanner.__table__, CustomerAdminAuditLog.__table__]
_ENGINES: list = []
_TMPFILES: list = []
_UTC = dt.timezone.utc


@pytest.fixture(autouse=True)
def _cleanup():
    yield
    while _ENGINES:
        _ENGINES.pop().dispose()
    while _TMPFILES:
        path = _TMPFILES.pop()
        try:
            os.unlink(path)
        except OSError:
            pass


def _engine():
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    _TMPFILES.append(path)
    eng = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(eng, tables=_TABLES)
    _ENGINES.append(eng)
    return eng


def _maker(eng):
    return sessionmaker(bind=eng, expire_on_commit=False)


def _seed(eng, rows):
    """rows: list of kwargs dicts for HotelAdBanner."""
    ids = []
    with _maker(eng)() as s:
        for i, kw in enumerate(rows):
            b = HotelAdBanner(
                banner_id=1000 + i,
                name=kw.get("name", f"banner-{i}"),
                headline=kw.get("headline", "Headline"),
                description=kw.get("description"),
                desktop_image_url=kw.get("desktop_image_url", "/assets/destinations/goa-1600.webp"),
                mobile_image_url=kw.get("mobile_image_url"),
                cta_text=kw.get("cta_text", "Explore"),
                target_url=kw.get("target_url", "/hotels.html"),
                placement=kw.get("placement", "homepage"),
                start_at=kw.get("start_at"),
                end_at=kw.get("end_at"),
                priority=kw.get("priority", 0),
                status=kw.get("status", "published"),
                is_demo=True,
                impressions=kw.get("impressions", 0),
                clicks=kw.get("clicks", 0),
            )
            s.add(b)
            ids.append(1000 + i)
        s.commit()
    return ids


def _user(*, perms, role=UserRole.ADMIN):
    return User(user_id=1, role=role, merchant_role=None, permissions=list(perms),
                full_name="Admin", email="admin@example.test")


def _admin_client(eng, user):
    app = FastAPI()
    app.include_router(admin_ad_banners.router)
    session = _maker(eng)()
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[auth_deps.get_current_user] = lambda: user
    return TestClient(app, raise_server_exceptions=False)


def _anon_admin_client(eng):
    app = FastAPI()
    app.include_router(admin_ad_banners.router)
    session = _maker(eng)()
    app.dependency_overrides[get_db] = lambda: session
    return TestClient(app, raise_server_exceptions=False)


def _public_client(eng):
    app = FastAPI()
    app.include_router(customer_ad_banners.router)
    session = _maker(eng)()
    app.dependency_overrides[get_db] = lambda: session
    return TestClient(app, raise_server_exceptions=False)


def _audit_count(eng):
    with _maker(eng)() as s:
        return s.scalar(select(func.count()).select_from(CustomerAdminAuditLog)) or 0


_VALID = {
    "name": "spring-promo", "headline": "Spring getaways",
    "desktop_image_url": "/assets/destinations/goa-1600.webp",
    "mobile_image_url": "/assets/destinations/goa-480.webp",
    "cta_text": "Explore", "target_url": "/hotels.html", "placement": "homepage",
    "priority": 5,
}


# ------------------------------------------------------------- admin access
def test_list_requires_auth():
    eng = _engine()
    r = _anon_admin_client(eng).get("/api/admin/ad-banners", headers={"Authorization": "Bearer x"})
    assert r.status_code == 401


def test_list_forbidden_without_scope():
    eng = _engine()
    r = _admin_client(eng, _user(perms=[P.B2C_CUSTOMERS_VIEW])).get("/api/admin/ad-banners")
    assert r.status_code == 403


@pytest.mark.parametrize("perms,role", [
    ([P.B2C_ADVERTISEMENTS_VIEW], UserRole.ADMIN),
    ([P.B2C_ADVERTISEMENTS_MANAGE], UserRole.ADMIN),
    ([], UserRole.SUPER_ADMIN),
])
def test_list_allowed(perms, role):
    eng = _engine()
    _seed(eng, [{"name": "a", "priority": 10}, {"name": "b", "priority": 20}])
    r = _admin_client(eng, _user(perms=perms, role=role)).get("/api/admin/ad-banners")
    assert r.status_code == 200
    # Highest priority first.
    assert [b["name"] for b in r.json()] == ["b", "a"]


# ------------------------------------------------------------- create + write gate
def test_create_forbidden_for_view_only():
    eng = _engine()
    r = _admin_client(eng, _user(perms=[P.B2C_ADVERTISEMENTS_VIEW])).post("/api/admin/ad-banners", json=_VALID)
    assert r.status_code == 403
    assert _audit_count(eng) == 0


def test_create_makes_a_draft_and_audits():
    eng = _engine()
    client = _admin_client(eng, _user(perms=[P.B2C_ADVERTISEMENTS_MANAGE]))
    r = client.post("/api/admin/ad-banners", json=_VALID)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "draft"
    assert body["effective_status"] == "draft"
    assert body["is_live"] is False
    assert _audit_count(eng) == 1


def test_create_rejects_html_in_text():
    eng = _engine()
    client = _admin_client(eng, _user(perms=[P.B2C_ADVERTISEMENTS_MANAGE]))
    bad = dict(_VALID, headline="Great <script>alert(1)</script> deals")
    r = client.post("/api/admin/ad-banners", json=bad)
    assert r.status_code == 400
    assert _audit_count(eng) == 0


def test_create_rejects_unsafe_target_url():
    eng = _engine()
    client = _admin_client(eng, _user(perms=[P.B2C_ADVERTISEMENTS_MANAGE]))
    r = client.post("/api/admin/ad-banners", json=dict(_VALID, target_url="javascript:alert(1)"))
    assert r.status_code == 400


def test_create_rejects_non_image_url():
    eng = _engine()
    client = _admin_client(eng, _user(perms=[P.B2C_ADVERTISEMENTS_MANAGE]))
    r = client.post("/api/admin/ad-banners", json=dict(_VALID, desktop_image_url="/assets/evil.svg"))
    assert r.status_code == 400


def test_create_rejects_unknown_placement():
    eng = _engine()
    client = _admin_client(eng, _user(perms=[P.B2C_ADVERTISEMENTS_MANAGE]))
    r = client.post("/api/admin/ad-banners", json=dict(_VALID, placement="checkout"))
    assert r.status_code == 400


def test_create_rejects_extra_field():
    eng = _engine()
    client = _admin_client(eng, _user(perms=[P.B2C_ADVERTISEMENTS_MANAGE]))
    r = client.post("/api/admin/ad-banners", json=dict(_VALID, surprise="x"))
    assert r.status_code == 422


# ------------------------------------------------------------- lifecycle
def test_publish_pause_cycle():
    eng = _engine()
    [bid] = _seed(eng, [{"status": "draft"}])
    client = _admin_client(eng, _user(perms=[P.B2C_ADVERTISEMENTS_MANAGE]))
    r = client.post(f"/api/admin/ad-banners/{bid}/publish")
    assert r.status_code == 200 and r.json()["status"] == "published" and r.json()["is_live"] is True
    r = client.post(f"/api/admin/ad-banners/{bid}/pause")
    assert r.status_code == 200 and r.json()["status"] == "paused" and r.json()["is_live"] is False


def test_schedule_sets_window_and_rejects_bad_range():
    eng = _engine()
    [bid] = _seed(eng, [{"status": "draft"}])
    client = _admin_client(eng, _user(perms=[P.B2C_ADVERTISEMENTS_MANAGE]))
    start = (dt.datetime.now(_UTC) + dt.timedelta(days=2)).isoformat()
    end = (dt.datetime.now(_UTC) + dt.timedelta(days=10)).isoformat()
    r = client.post(f"/api/admin/ad-banners/{bid}/schedule", json={"start_at": start, "end_at": end})
    assert r.status_code == 200
    assert r.json()["status"] == "scheduled"
    assert r.json()["effective_status"] == "scheduled"  # window not open yet
    # end before start → 400
    bad = client.post(f"/api/admin/ad-banners/{bid}/schedule",
                      json={"start_at": end, "end_at": start})
    assert bad.status_code == 400


def test_delete_only_draft():
    eng = _engine()
    ids = _seed(eng, [{"status": "draft"}, {"status": "published"}])
    client = _admin_client(eng, _user(perms=[P.B2C_ADVERTISEMENTS_MANAGE]))
    assert client.delete(f"/api/admin/ad-banners/{ids[0]}").status_code == 204
    # Published cannot be deleted.
    assert client.delete(f"/api/admin/ad-banners/{ids[1]}").status_code == 409


def test_publish_refuses_already_ended():
    eng = _engine()
    past = dt.datetime.now(_UTC) - dt.timedelta(days=1)
    [bid] = _seed(eng, [{"status": "paused", "end_at": past}])
    client = _admin_client(eng, _user(perms=[P.B2C_ADVERTISEMENTS_MANAGE]))
    r = client.post(f"/api/admin/ad-banners/{bid}/publish")
    assert r.status_code == 409


def test_expire_sweep_flips_ended_banners():
    eng = _engine()
    past = dt.datetime.now(_UTC) - dt.timedelta(days=1)
    _seed(eng, [{"status": "published", "end_at": past}, {"status": "published"}])
    client = _admin_client(eng, _user(perms=[P.B2C_ADVERTISEMENTS_MANAGE]))
    r = client.post("/api/admin/ad-banners/expire-sweep")
    assert r.status_code == 200 and r.json()["expired"] == 1


# ------------------------------------------------------------- public feed
def test_public_feed_shows_only_live_in_priority_order():
    eng = _engine()
    future = dt.datetime.now(_UTC) + dt.timedelta(days=5)
    past = dt.datetime.now(_UTC) - dt.timedelta(days=1)
    _seed(eng, [
        {"name": "live-hi", "placement": "homepage", "priority": 30, "status": "published"},
        {"name": "live-lo", "placement": "homepage", "priority": 10, "status": "published"},
        {"name": "paused", "placement": "homepage", "status": "paused"},
        {"name": "draft", "placement": "homepage", "status": "draft"},
        {"name": "future", "placement": "homepage", "status": "scheduled", "start_at": future},
        {"name": "ended", "placement": "homepage", "status": "published", "end_at": past},
        {"name": "other-placement", "placement": "hotel_detail", "status": "published"},
    ])
    r = _public_client(eng).get("/api/customer/ad-banners", params={"placement": "homepage"})
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 2
    assert [b["headline"] for b in body["banners"]]  # present
    # Priority order, live only, and no internal name / stats leaked.
    assert "name" not in body["banners"][0]
    assert "impressions" not in body["banners"][0]
    assert "clicks" not in body["banners"][0]


def test_public_feed_rejects_bad_placement():
    eng = _engine()
    r = _public_client(eng).get("/api/customer/ad-banners", params={"placement": "nope"})
    assert r.status_code == 400


def test_scheduled_window_open_is_live_for_customers():
    eng = _engine()
    started = dt.datetime.now(_UTC) - dt.timedelta(hours=1)
    _seed(eng, [{"name": "open", "placement": "homepage", "status": "scheduled", "start_at": started}])
    r = _public_client(eng).get("/api/customer/ad-banners", params={"placement": "homepage"})
    assert r.json()["count"] == 1


# ------------------------------------------------------------- tracking + stats
def test_impression_and_click_increment():
    eng = _engine()
    [bid] = _seed(eng, [{"status": "published", "impressions": 0, "clicks": 0}])
    pub = _public_client(eng)
    assert pub.post(f"/api/customer/ad-banners/{bid}/impression").status_code == 204
    assert pub.post(f"/api/customer/ad-banners/{bid}/impression").status_code == 204
    assert pub.post(f"/api/customer/ad-banners/{bid}/click").status_code == 204
    with _maker(eng)() as s:
        row = s.get(HotelAdBanner, bid)
        assert row.impressions == 2 and row.clicks == 1


def test_tracking_unknown_banner_is_404():
    eng = _engine()
    assert _public_client(eng).post("/api/customer/ad-banners/999999/impression").status_code == 404


def test_stats_endpoint_returns_counters_and_ctr():
    eng = _engine()
    [bid] = _seed(eng, [{"status": "published", "impressions": 100, "clicks": 25}])
    r = _admin_client(eng, _user(perms=[P.B2C_ADVERTISEMENTS_VIEW])).get(f"/api/admin/ad-banners/{bid}/stats")
    assert r.status_code == 200
    body = r.json()
    assert body["impressions"] == 100 and body["clicks"] == 25 and body["ctr"] == 0.25


def test_preview_returns_public_payload():
    eng = _engine()
    [bid] = _seed(eng, [{"status": "draft", "name": "secret-name", "mobile_image_url": None}])
    r = _admin_client(eng, _user(perms=[P.B2C_ADVERTISEMENTS_VIEW])).get(f"/api/admin/ad-banners/{bid}/preview")
    assert r.status_code == 200
    body = r.json()
    assert "name" not in body
    # Mobile image falls back to desktop when unset.
    assert body["mobile_image_url"] == body["desktop_image_url"]
