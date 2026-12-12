"""Pure-logic tests for the Advertisement Banner service (Demo Pack Feature 6).

No database: effective-status reconciliation, content/URL validation and the CTR
helper are all pure functions over a detached model instance, so they run
everywhere (the DB-backed CRUD / lifecycle / feed paths are covered end-to-end in
test_ad_banners_http.py on the SQLite stack).
"""
from __future__ import annotations

import datetime as dt

import pytest

from app.models_customer import HotelAdBanner
from app.services import admin_ad_banner_service as svc

_UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 1, 12, 0, tzinfo=_UTC)
PAST = NOW - dt.timedelta(days=2)
FUTURE = NOW + dt.timedelta(days=2)


def _banner(**kw):
    return HotelAdBanner(
        banner_id=1, name="n", headline="h",
        desktop_image_url="/assets/destinations/goa-1600.webp",
        target_url="/hotels.html", placement="homepage",
        status=kw.get("status", "published"),
        start_at=kw.get("start_at"), end_at=kw.get("end_at"),
        priority=0, is_demo=True,
        impressions=kw.get("impressions", 0), clicks=kw.get("clicks", 0),
    )


@pytest.mark.parametrize("status,start,end,expected", [
    ("draft", None, None, "draft"),
    ("paused", None, None, "paused"),
    ("expired", None, None, "expired"),
    ("published", None, None, "published"),
    ("published", PAST, FUTURE, "published"),       # inside window
    ("published", None, PAST, "expired"),           # window ended
    ("published", FUTURE, None, "scheduled"),        # start not reached
    ("scheduled", PAST, None, "published"),          # window opened
    ("scheduled", FUTURE, None, "scheduled"),        # still waiting
    ("scheduled", PAST, PAST, "expired"),            # opened then ended
])
def test_effective_status(status, start, end, expected):
    b = _banner(status=status, start_at=start, end_at=end)
    assert svc.effective_status(b, NOW) == expected
    assert svc.is_live(b, NOW) is (expected == "published")


def test_text_validation_rejects_html():
    with pytest.raises(svc.BannerValidationError):
        svc._check_text("<b>hi</b>", "headline")
    assert svc._check_text("  Clean headline  ", "headline") == "Clean headline"
    assert svc._check_text(None, "description") is None


def test_url_validation():
    assert svc._check_url("https://example.com/x", "target_url").startswith("https://")
    assert svc._check_url("/hotels.html", "target_url") == "/hotels.html"
    for bad in ("javascript:alert(1)", "data:text/html,x", "mailto:a@b.c", "ftp://x/y", "has space"):
        with pytest.raises(svc.BannerValidationError):
            svc._check_url(bad, "target_url")


def test_image_url_validation():
    assert svc._check_image_url("/assets/x-1600.webp", "desktop_image_url").endswith(".webp")
    assert svc._check_image_url("https://cdn.example.com/a.jpg?v=2", "desktop_image_url")
    for bad in ("/assets/x.svg", "/assets/x.txt", "/assets/noext"):
        with pytest.raises(svc.BannerValidationError):
            svc._check_image_url(bad, "desktop_image_url")


def test_placement_validation():
    for ok in ("homepage", "hotels_listing", "hotel_detail"):
        assert svc._check_placement(ok) == ok
    with pytest.raises(svc.BannerValidationError):
        svc._check_placement("checkout")


def test_ctr():
    assert svc.ctr(_banner(impressions=0, clicks=0)) == 0.0
    assert svc.ctr(_banner(impressions=200, clicks=50)) == 0.25
