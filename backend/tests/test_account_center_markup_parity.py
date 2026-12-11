"""Guard: the Account Center markup must not drift between its two copies.

The Account Center markup exists twice: a static copy in `frontend/index.html`
and the `MARKUP` constant inside `frontend/assets/js/account-center.js` that every
other page builds from. A tab or a form field added to one copy and not the other
would make the panel differ by page. These tests fail if the two disagree.

History: this file used to guard the Payment History table (Bug 10). The owner
removed Payment History from the Account Center on 11 Dec 2026 (payments stay on
each booking in My Bookings; the /api/customer/payments/history endpoint is
unchanged), so the guard now checks the tabs and the Saved Travelers form.

Pure text inspection: no browser, no server.
"""
from __future__ import annotations

import re

from app.main import FRONTEND_DIR

INDEX_HTML = FRONTEND_DIR / "index.html"
ACCOUNT_CENTER_JS = FRONTEND_DIR / "assets" / "js" / "account-center.js"

_TAB_RE = re.compile(r'class="acct-tab"[^>]*data-tab="([a-z]+)"')
#: The Saved Travelers panel, from its opening div to the list that ends it.
_TRAVELLERS_RE = re.compile(r'id="acctPanel-travellers".*?id="acctTravellersList"', re.S)
_ID_RE = re.compile(r'\bid="([A-Za-z0-9_-]+)"')
_TYPE_RE = re.compile(r'name="acctTravellerTypeOpt" value="([a-z]+)"')


def _read(path) -> str:
    return path.read_text(encoding="utf-8")


def _travellers_panel(text: str) -> str:
    block = _TRAVELLERS_RE.search(text)
    assert block, "Saved Travelers panel not found"
    return block.group(0)


def test_both_copies_list_the_same_tabs_in_the_same_order():
    html_tabs = _TAB_RE.findall(_read(INDEX_HTML))
    js_tabs = _TAB_RE.findall(_read(ACCOUNT_CENTER_JS))
    assert html_tabs, "no Account Center tabs found in index.html"
    assert html_tabs == js_tabs


def test_payment_history_is_gone_from_both_copies():
    for path in (INDEX_HTML, ACCOUNT_CENTER_JS):
        text = _read(path)
        assert 'data-tab="payments"' not in text, path.name
        assert 'id="acctPanel-payments"' not in text, path.name
        assert 'id="acctPaymentsTable"' not in text, path.name
    assert "loadAcctPayments" not in _read(ACCOUNT_CENTER_JS)


def test_saved_travelers_form_matches_between_copies():
    html_panel = _travellers_panel(_read(INDEX_HTML))
    js_panel = _travellers_panel(_read(ACCOUNT_CENTER_JS))
    assert _ID_RE.findall(html_panel) == _ID_RE.findall(js_panel)
    # Step 1 of Add Traveler: the type comes first, in this order, in both copies.
    assert _TYPE_RE.findall(html_panel) == ["adult", "child", "infant"]
    assert _TYPE_RE.findall(js_panel) == ["adult", "child", "infant"]
