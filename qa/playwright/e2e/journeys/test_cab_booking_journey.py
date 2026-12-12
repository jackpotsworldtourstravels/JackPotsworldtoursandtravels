"""Cab booking P1 journey — the sign-in gate on Search in cabs.js.

Per spec: a logged-out customer who submits a VALID cab search is sent to
sign in (preserving the validated trip), not straight to results. After
signing in they land back on the search FORM with their trip restored --
not auto-searched -- and click Search again, which now goes straight to
Cab Selection (#/results). An EMPTY search never reaches the sign-in check
at all: it is rejected by client-side validation first, same as before.

Mechanism (see cabs.js bindSearch's submit handler + applyResume):
a validated, logged-out submit puts the trip in the address bar as
`/cabs?t=&from=&to=&at=&pax=…` (critToQuery's own shape) via
history.replaceState, then calls openSignIn(), which reads that address bar
state to build `/?signin=1&next=/cabs?...`. On return, applyResume() reads
those same keys back into the form once, then strips them from the URL.

Constraints honored: local seeded data only; the existing demo customer
account (tests/payfix.py's DEMO_CUSTOMER_EMAIL) via OTP dev-echo -- no new
account is created by this file. No payment provider calls (HDFC/Razorpay)
are driven from here; that phase is covered separately by the mock-provider
fixtures in tests/payfix.py, never from Playwright.
"""
from __future__ import annotations

from urllib.parse import unquote

import pytest

pytestmark = [pytest.mark.e2e, pytest.mark.journey]

DEMO_EMAIL = "demo.customer@example.com"


def _fill_route(page, pickup: str, drop: str):
    page.locator("#cb-from").click()
    page.locator("#cb-from").fill(pickup)
    page.locator("#cb-from-list .cb-ac-opt").first.click()
    page.locator("#cb-to").click()
    page.locator("#cb-to").fill(drop)
    page.locator("#cb-to-list .cb-ac-opt").first.click()


def _strip_slash(url: str) -> str:
    return url.rstrip("/")


def _sign_in_as_demo_customer(page):
    """Drives the home page's real OTP modal, already open, as the demo
    customer. Relies on OTP_DEV_ECHO (local/CI only) to read the code back
    off the page instead of an inbox."""
    email = page.get_by_placeholder("Enter your email address")
    email.wait_for(state="visible", timeout=10000)
    email.fill(DEMO_EMAIL)
    page.wait_for_timeout(200)
    # force=True: this sandbox's font/network fetches can stall Playwright's
    # animation-stability wait on the modal indefinitely even once it is
    # visually settled and clickable (confirmed via getBoundingClientRect +
    # elementFromPoint); the app itself is not what is slow here.
    page.get_by_role("button", name="Continue", exact=True).click(force=True)
    code = page.locator("text=Development mode").locator("xpath=..").inner_text()
    otp = "".join(ch for ch in code if ch.isdigit())[-6:]
    otp_boxes = page.locator("#otpBoxes .otp-box")
    otp_boxes.first.wait_for(state="visible", timeout=10000)
    for i, ch in enumerate(otp):
        otp_boxes.nth(i).fill(ch)
    page.wait_for_function("!document.getElementById('liVerifyBtn').disabled", timeout=5000)
    page.locator("#liVerifyBtn").click(force=True)


# ---------------------------------------------------------------------------
# 1. Empty search stays on the form with inline validation -- never reaches
#    the sign-in gate at all.
# ---------------------------------------------------------------------------
def test_cab_empty_search_shows_inline_validation(require_server, page, qa_base_url):
    page.goto(qa_base_url + "/cabs", wait_until="domcontentloaded")
    page.evaluate("sessionStorage.clear()")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(500)

    before_url = page.url
    page.get_by_role("button", name="Search cabs").click()
    page.wait_for_timeout(300)

    assert page.url == before_url, f"empty search navigated away: {page.url}"
    assert page.locator("#cbErr").is_visible()
    assert "drop location" in page.locator("#cbErr").inner_text().lower()


# ---------------------------------------------------------------------------
# 2. THE FIX: a VALID search while logged out goes to the sign-in gate, not
#    to results -- with the validated trip preserved in next=.
# ---------------------------------------------------------------------------
def test_cab_valid_search_logged_out_goes_to_sign_in(require_server, page, qa_base_url):
    page.goto(qa_base_url + "/cabs", wait_until="domcontentloaded")
    page.evaluate("sessionStorage.clear(); localStorage.clear();")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(500)

    _fill_route(page, "Hyderabad", "Vijayawada")

    with page.expect_navigation():
        page.get_by_role("button", name="Search cabs").click()

    assert "/api/customer/cabs/search" not in page.url  # sanity: never a results nav
    assert _strip_slash(page.url.split("?")[0]) == _strip_slash(qa_base_url), \
        f"a valid, logged-out search did not land on the home page: {page.url}"
    assert "next=" in page.url
    nxt = unquote(page.url)
    assert "/cabs?t=oneway" in nxt and "from=hyd-city" in nxt and "to=ap-vijayawada" in nxt, (
        f"next= did not preserve the validated trip: {page.url}")

    page.wait_for_timeout(300)
    assert page.get_by_text("Welcome Back").is_visible(), "the sign-in modal did not open"


# ---------------------------------------------------------------------------
# 3. After signing in, the customer returns to the search FORM (not results)
#    with the trip restored; clicking Search again goes straight to Cab
#    Selection with real, server-priced results.
# ---------------------------------------------------------------------------
def test_cab_resumes_search_after_login_then_reaches_results(require_server, page, qa_base_url):
    page.goto(qa_base_url + "/cabs", wait_until="domcontentloaded")
    page.evaluate("sessionStorage.clear(); localStorage.clear();")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(500)

    _fill_route(page, "Hyderabad", "Vijayawada")
    with page.expect_navigation():
        page.get_by_role("button", name="Search cabs").click()
    page.wait_for_timeout(300)

    _sign_in_as_demo_customer(page)
    page.wait_for_timeout(1000)

    # Back on the plain /cabs form -- not auto-searched -- with the trip restored.
    assert page.url.rstrip("/").endswith("/cabs"), f"did not return to the search form: {page.url}"
    assert page.locator("#cb-from").input_value() == "Hyderabad (City Centre)"
    assert page.locator("#cb-to").input_value() == "Vijayawada"

    with page.expect_response(lambda r: "/api/customer/cabs/search" in r.url) as rinfo:
        page.get_by_role("button", name="Search cabs").click()
    resp = rinfo.value
    assert resp.status == 200, f"cab search {resp.status}"
    body = resp.json()
    assert body.get("results"), "no cab results returned for the resumed search"
    assert all(r["fare"]["total"] > 0 for r in body["results"]), "a cab fare was not server-priced"
    assert "#/results" in page.url
