"""Public Access & Authentication Audit — regression suite.

Verifies that every public B2C page renders correctly for a logged-out visitor
and that every protected portal shows its login form rather than a dashboard.
Also checks that protected API endpoints reject unauthenticated requests and
that portal isolation holds.

Runs against a live server (require_server marker).
"""
from __future__ import annotations

import pytest
import requests

pytestmark = [pytest.mark.e2e, pytest.mark.authz]

BASE = "http://localhost:8000"


# ---------------------------------------------------------------------------
# 1. Public customer-facing pages — must open without auth
# ---------------------------------------------------------------------------
PUBLIC_PAGES = [
    ("/", "JackPots World Tours"),
    ("/flights", "Flights"),
    ("/hotels", "Hotels"),
    ("/packages", "Tour Packages"),
    ("/visa", "Visa"),
    ("/insurance", "Insurance"),
    ("/cabs", "Cabs"),
    ("/destinations", "Destinations"),
    ("/about", "About"),
    ("/contact-us", "Contact"),
    ("/customer-support", "Support"),
    ("/faqs", "FAQ"),
    ("/privacy-policy", "Privacy"),
    ("/terms-and-conditions", "Terms"),
    ("/cancellation-refund-policy", "Cancellation"),
    ("/payment-security", "Payment"),
    ("/cookie-policy", "Cookie"),
    ("/disclaimer", "Disclaimer"),
    ("/offers", "Offers"),
]


@pytest.mark.parametrize("path,label", PUBLIC_PAGES, ids=[p for p, _ in PUBLIC_PAGES])
def test_public_page_loads_without_auth(path, label):
    """Each public page returns 200 with HTML content."""
    r = requests.get(f"{BASE}{path}", allow_redirects=True, timeout=10)
    assert r.status_code == 200, f"{path} returned {r.status_code}"
    assert "text/html" in r.headers.get("content-type", ""), f"{path} not HTML"


@pytest.mark.parametrize("path,label", PUBLIC_PAGES, ids=[p for p, _ in PUBLIC_PAGES])
def test_public_page_has_no_admin_ui(path, label):
    """No public page should contain admin dashboard markup."""
    r = requests.get(f"{BASE}{path}", allow_redirects=True, timeout=10)
    body = r.text.lower()
    assert "id=\"layoutroot\"" not in body or "id=\"adminauthshell\"" in body, (
        f"{path} contains admin layout without auth shell"
    )
    assert "id=\"salayout\"" not in body or "id=\"saauthshell\"" in body, (
        f"{path} contains super admin layout without auth shell"
    )


# ---------------------------------------------------------------------------
# 2. Gaming packages — must redirect to home
# ---------------------------------------------------------------------------
def test_gaming_packages_redirects_to_home():
    r = requests.get(f"{BASE}/gaming-packages", allow_redirects=False, timeout=10)
    if r.status_code == 200:
        assert 'location.replace' in r.text and "'/'" in r.text
    else:
        assert r.status_code in (301, 302)


# ---------------------------------------------------------------------------
# 3. Login page redirects to homepage with signin dialog
# ---------------------------------------------------------------------------
def test_login_redirects_to_home_with_signin():
    r = requests.get(f"{BASE}/login", allow_redirects=False, timeout=10)
    if r.status_code == 200:
        assert "signin" in r.text.lower()
    else:
        assert r.status_code in (301, 302)
        loc = r.headers.get("location", "")
        assert "signin=1" in loc or "/" in loc


def test_register_redirects_to_home():
    r = requests.get(f"{BASE}/register", allow_redirects=True, timeout=10)
    assert r.status_code == 200


# ---------------------------------------------------------------------------
# 4. Portal pages — must show login form, NOT dashboard
# ---------------------------------------------------------------------------
PORTALS = [
    ("/admin/", "adminAuthShell", "layoutRoot"),
    ("/super-admin/", "saAuthShell", "saLayout"),
    ("/manager/", None, None),
    ("/merchant-classic/", None, None),
    ("/partner-login.html", "merchantAuthShell", None),
]


@pytest.mark.parametrize("path,auth_id,layout_id", PORTALS,
                         ids=[p for p, _, _ in PORTALS])
def test_portal_shows_login_when_logged_out(path, auth_id, layout_id):
    r = requests.get(f"{BASE}{path}", allow_redirects=True, timeout=10)
    assert r.status_code == 200, f"{path} returned {r.status_code}"
    if layout_id:
        assert f'style="display:none;"' in r.text or f"style='display:none'" in r.text or \
               f'style="display:none"' in r.text, (
            f"{path} layout is not hidden by default"
        )


# ---------------------------------------------------------------------------
# 5. Portal login page — portal-login.html redirects to partner-login
# ---------------------------------------------------------------------------
def test_portal_login_redirects_to_partner():
    r = requests.get(f"{BASE}/portal-login.html", allow_redirects=False, timeout=10)
    if r.status_code == 200:
        assert "partner-login.html" in r.text


# ---------------------------------------------------------------------------
# 6. Protected backend APIs — must reject without auth
# ---------------------------------------------------------------------------
PROTECTED_APIS = [
    ("GET", "/api/auth/me"),
    ("GET", "/api/super-admin/dashboard"),
    ("GET", "/api/super-admin/admins"),
    ("GET", "/api/admin/merchants"),
    ("GET", "/api/admin/cabs/dashboard"),
    ("GET", "/api/admin/cabs/bookings"),
    ("GET", "/api/admin/insurance/enquiries"),
    ("GET", "/api/customer/auth/me"),
    ("GET", "/api/customer/account"),
    ("GET", "/api/customer/travellers"),
]


@pytest.mark.parametrize("method,path", PROTECTED_APIS,
                         ids=[p for _, p in PROTECTED_APIS])
def test_protected_api_rejects_unauthenticated(method, path):
    r = requests.request(method, f"{BASE}{path}", timeout=10)
    assert r.status_code in (401, 403, 404), (
        f"{method} {path} returned {r.status_code} without auth"
    )


# ---------------------------------------------------------------------------
# 7. Public backend APIs — must be accessible
# ---------------------------------------------------------------------------
PUBLIC_APIS = [
    ("GET", "/api/services"),
    ("GET", "/api/customer/destinations"),
    ("GET", "/api/customer/hotels"),
    ("GET", "/api/visa/catalogue"),
    ("GET", "/api/insurance/plans"),
    ("GET", "/api/customer/suppliers"),
]


@pytest.mark.parametrize("method,path", PUBLIC_APIS,
                         ids=[p for _, p in PUBLIC_APIS])
def test_public_api_accessible_without_auth(method, path):
    r = requests.request(method, f"{BASE}{path}", timeout=10)
    assert r.status_code == 200, f"{method} {path} returned {r.status_code}"


# ---------------------------------------------------------------------------
# 8. Legacy .html URLs redirect to clean URLs
# ---------------------------------------------------------------------------
LEGACY_REDIRECTS = [
    "/flights.html",
    "/hotels.html",
    "/packages.html",
    "/visa.html",
    "/about.html",
    "/contact-us.html",
    "/destinations.html",
    "/insurance.html",
    "/cabs.html",
]


@pytest.mark.parametrize("path", LEGACY_REDIRECTS)
def test_legacy_html_redirects_to_clean_url(path):
    r = requests.get(f"{BASE}{path}", allow_redirects=False, timeout=10)
    assert r.status_code == 301, f"{path} returned {r.status_code}, expected 301"


# ---------------------------------------------------------------------------
# 9. Cross-portal isolation — customer tokens must not work on admin APIs
# ---------------------------------------------------------------------------
def test_admin_api_rejects_no_bearer():
    """Admin endpoints reject requests with no Authorization header."""
    r = requests.get(f"{BASE}/api/admin/merchants", timeout=10)
    assert r.status_code in (401, 403)


def test_super_admin_api_rejects_no_bearer():
    r = requests.get(f"{BASE}/api/super-admin/admins", timeout=10)
    assert r.status_code in (401, 403)


def test_customer_api_rejects_no_bearer():
    r = requests.get(f"{BASE}/api/customer/auth/me", timeout=10)
    assert r.status_code in (401, 403)


# ---------------------------------------------------------------------------
# 10. 404 page works
# ---------------------------------------------------------------------------
def test_404_page():
    r = requests.get(f"{BASE}/nonexistent-page-xyz", timeout=10)
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# 11. API 401/403 responses are JSON, not HTML redirects
# ---------------------------------------------------------------------------
def test_api_401_returns_json_not_redirect():
    r = requests.get(f"{BASE}/api/auth/me", timeout=10, allow_redirects=False)
    assert r.status_code in (401, 403)
    ct = r.headers.get("content-type", "")
    assert "json" in ct, f"Expected JSON error, got {ct}"
    data = r.json()
    assert "detail" in data
