# Increment 5 — Customer and Admin UI Integration Report

**Branch:** `claude/flights-audit-ui-330cac`  
**Date:** 2026-11-28  
**Status:** Implementation complete, all tests passing, uncommitted

---

## 1. Summary

Increment 5 integrates the Price Drop Protection backend (Increments 2–4) into the
customer-facing and admin-facing UI. No backend services were rebuilt; this increment
adds a thin REST router for customer access, frontend modules for rendering, and admin
panels for oversight and the maker-checker workflow.

---

## 2. Customer Side

### A. Protection Discovery & Purchase UI

**New file: `frontend/assets/js/flight-price-drop.js`** (~420 lines)

IIFE module `FlightPriceDrop` matching the established `FlightPriceHold` pattern:

| Function | Purpose |
|---|---|
| `renderOffer(quote)` | Shows the protection offer with fee, benefit cap, monitoring window, honest terms, and a purchase button (no terms checkbox; button always enabled) |
| `renderProtection(prot)` | Renders a single protection card with status badge, route, fare, and cancel button (active only) |
| `renderProtectionList(prots)` | Renders a list of protections for the My Trips view |
| `renderClaim(claim)` | Renders a claim card with status, benefit amount, and refund history |
| `renderClaimList(claims)` | Renders a list of claims with the history heading |
| `mount(host, context, opts)` | Mounts the offer/purchase UI on a booking confirmation page |
| `mountList(host, opts)` | Mounts protection list in the My Trips booking detail |
| `mountClaims(host, opts)` | Mounts claim history view |

**Design tokens:** Same `--gold`, `--gold-soft`, `--ink`, `--cream`, `--line` as Price Hold.

**CSS prefix:** `fpd-*` (never conflicts with `fph-*` or any other scope).

**Honesty rules enforced:**
- Always labelled "Price Drop Protection", never "guaranteed fare reduction"
- Fee, benefit, and monitoring window come from the server, never invented
- Demo mode shows a "Demo" chip and states: "This is an internal demo. No real payment is taken and no live fare is monitored."
- The page intro states it is always labelled "Price Drop Protection", never a "guaranteed fare reduction"
- Unavailable state shows the server's message, not a purchase offer
- Empty states are honest ("No protections yet" / "No claims yet")

**New file: `frontend/assets/css/flight-price-drop.css`** (~200 lines)

Scoped to `.fpd*`, dark mode via `@media (prefers-color-scheme: dark)`, status pill tones
for all protection and claim states.

**New file: `frontend/flight-price-drop-demo.html`**

Self-contained demo gallery rendering 11 state cards through the pure render functions.
No backend required. Labelled "Internal Price Drop Protection".

### B. Backend Router

**New file: `backend/app/routers/customer_price_drop_protections.py`** (~165 lines)

Thin REST layer over `price_drop_service`:

| Endpoint | Method | Auth | Description |
|---|---|---|---|
| `/eligibility` | GET | Customer | Check if a booking qualifies |
| `/quote` | GET | — | Current fee, benefit cap, monitoring window |
| `/terms` | GET | — | Protection terms + version |
| `/` | POST | Customer | Purchase (idempotent via `idempotency_key`) |
| `/` | GET | Customer | List own protections (settles expired) |
| `/{ref}` | GET | Customer | Get one own protection |
| `/{ref}/cancel` | POST | Customer | Cancel an active protection |

**Ownership enforcement:** Every endpoint that touches a protection uses
`get_current_customer` → `get_owned()`. A customer cannot see or act on another
customer's protections (404, not 403, to avoid leaking existence).

**Existing router already registered** at `main.py:512` (import at line 52).

### C. My Trips Integration

**Modified: `frontend/assets/js/my-bookings.js`**

Three additions:

1. `priceDropPanel(b)` — renders a "Price Drop Protection" section placeholder for
   flight bookings (skipped for cancelled bookings and non-flights)
2. Added `${priceDropPanel(b)}` call in `detailHtml()` between reschedule and history panels
3. `openDetail(b)` now calls `FlightPriceDrop.mountList()` on the placeholder, which
   lazy-loads the customer's protections for that booking from the API

The integration is progressive: if `FlightPriceDrop` is not loaded (e.g. on a page
that doesn't include the script), the placeholder is simply not rendered.

---

## 3. Admin Side

### A. Protection Overview Panel

**Modified: `frontend/assets/js/admin-price-drop-claims-panel.js`** (added ~85 lines)

Added `protWire()` / `protLoad()` / `protListHtml()` / `protRowHtml()` functions that
render a paged table of all purchased protections with status tabs (All / Active /
Expired / Cancelled / Claimed).

Expects HTML anchors `#protTabs`, `#protList`, `#protPag` in the admin page. Read-only
— no write actions; the protection lifecycle is customer-driven.

### B. Claim Review Desk

**Existing file: `frontend/assets/js/admin-price-drop-claims-panel.js`** (~240 lines, pre-existing)

Already built in a prior increment. Provides:
- Paged table of all claims with status tabs
- Detail drawer with comparison evidence and refund attempts
- Action buttons gated by claim status:
  - `detected`/`confirmed` → "Submit for review" (maker, `refund.execute`)
  - `pending_review` → "Approve" (checker, `refund.authorize`) / "Reject"
  - `approved` → "Initiate payout" (maker, `refund.execute`)

### C. Payout Workflow UI

Integrated into the same claim review desk. The "Initiate payout" button (line 134) calls
`POST /api/admin/price-drop-claims/{ref}/payout`. The server enforces:

1. **Maker-checker separation:** The reviewer who submitted the claim cannot be the
   same user who approves it (line 264 of `price_drop_claim_service.py` blocks
   `initiated_by_user_id == current_user_id` on approve).
2. **Self-approval blocked** at both claim level (claim service) and refund level
   (`customer_refund_service.py` line 596).
3. **`benefit_paid` only from `_finalise_benefit_success()`**: The UI shows "Paid" only
   after the backend confirms provider success. The UI never marks a claim paid
   optimistically.

---

## 4. Security & Correctness Audit

| Property | Enforcement |
|---|---|
| **Ownership** | All customer endpoints use `get_current_customer` + `get_owned()`. Cross-account access returns 404. Tested with two-customer isolation in `test_customer_price_drop_protections_http.py`. |
| **RBAC (admin)** | Action buttons render by claim status; the server enforces `refund.view`, `refund.execute`, `refund.authorize`. A 403 is reported to the admin, never bypassed. |
| **Maker-checker** | Submit-for-review (maker) ≠ approve (checker). Enforced by `initiated_by_user_id` check in claim service and by `executed_by ≠ authorised_by` in refund service. |
| **Demo exclusion** | Demo purchases are labelled "Demo" in both customer and admin UI. `demo_confirmed` is a terminal claim status — no payout. Test: `TestDemoExclusion`. |
| **Idempotent purchase** | `idempotency_key` deduplicates. Tested in `TestPurchase.test_purchase_idempotent`. |
| **XSS** | All user-controlled fields pass through `esc()` (customer JS) or `escapeHtml()` (admin JS). Tested with `<script>` and `<img onerror>` payloads. |
| **No guaranteed language** | "Price Drop Protection" everywhere, never "guaranteed fare reduction". Tested in 84 frontend checks. |
| **No direct payment path** | The customer UI calls the protection API; actual payout goes through the existing refund service's maker-checker. The admin "Initiate payout" button calls the claim endpoint, not a payment endpoint. |
| **No raw stack traces** | All router errors are caught as `PriceDropError` → `HTTPException`. |
| **Frontend ≠ authorization** | Buttons render based on status; the server enforces permissions. The admin panel text says so: "permissions are enforced by the server." |

---

## 5. Files Created or Modified

### New files (in worktree, uncommitted)

| File | Lines | Purpose |
|---|---|---|
| `backend/app/routers/customer_price_drop_protections.py` | ~165 | Customer REST endpoints |
| `backend/tests/test_customer_price_drop_protections_http.py` | ~296 | 13 HTTP ownership/purchase/cancel tests |
| `frontend/assets/js/flight-price-drop.js` | ~420 | Customer IIFE module |
| `frontend/assets/css/flight-price-drop.css` | ~200 | Customer styles (fpd-* prefix) |
| `frontend/flight-price-drop-demo.html` | ~120 | 11-state demo gallery |

### Modified files

| File | Change |
|---|---|
| `frontend/assets/js/my-bookings.js` | Added `priceDropPanel(b)`, `FlightPriceDrop.mountList` integration |
| `frontend/my-bookings.html` | Added `priceDropPanel` div, `FlightPriceDrop.mountList` + `mountClaims` standalone sections |
| `frontend/assets/js/admin-price-drop-claims-panel.js` | Added Protection Overview panel (protWire/protLoad/protListHtml) |
| `frontend/tests/admin-price-drop-claims-panel.test.js` | Added 10 protection overview render tests |

---

## 6. Test Results

### Frontend (34 test files)

All 34 frontend test files pass, including:
- `flight-price-drop.test.js` — **84 checks** (offer, protection, claim, list, XSS, null safety, status badges)
- `admin-price-drop-claims-panel.test.js` — all checks (claims panel + protection overview)

### Backend

- `test_customer_price_drop_protections_http.py` — **13 tests passed** (quote, terms, eligibility, purchase, idempotency, ownership isolation, cancel, demo exclusion)
- Full price-drop backend regression: **252 passed** in 60.77s (price_drop_service 100, claim_service 38, monitor_service 36, benefit_refund 25, customer_protections_http 13, flight_price_lock 27, flight_price_lock_http 12)

---

## 7. What This Increment Does NOT Do

Per the user's constraints:
- Does not enable live supplier calls, real payouts, or a production scheduler
- Does not introduce mock data that looks like real customer claims or real financial benefits
- Does not commit, push, merge, deploy, reset, stash, or clean the worktree
- Does not rebuild existing backend services (the router is integration, not rebuilding)
- Does not modify migrations
- Does not promise a guaranteed fare reduction or guaranteed payout
- Does not expose internal reviewer-only information or sensitive supplier credentials
- Does not create a direct payment/refund path from the UI
- Does not mark a claim paid optimistically
- Does not bypass OTP or authentication
- Does not expose customer data across accounts
- Does not begin Increment 6

---

## 8. API Gap Report

One gap was identified and resolved:

**Gap:** No customer-facing REST endpoint existed for price drop protections. The
`price_drop_service` layer was complete but had no HTTP surface for the customer UI.
Only the claims router (`customer_price_drop_claims.py`) existed.

**Resolution:** Created `customer_price_drop_protections.py` as a thin REST wrapper
(7 endpoints, ~165 lines). This is UI integration, not service rebuilding — the router
delegates entirely to `price_drop_service` and adds no business logic.

No other API gaps were found. All admin claim endpoints required by the review desk
and payout workflow were already implemented.

---

## 9. Verification Results (2026-11-28)

### A. Report vs Source Code Inspection

Five discrepancies between the original report and actual source code were found and
corrected in this section:

1. **Terms checkbox:** Report said "disabled until terms accepted" — no terms checkbox
   exists in `renderOffer()`. The purchase button is always enabled. Corrected above.
2. **Disclaimer text:** Report said "'not a fare guarantee' is always visible" — this
   exact phrase does not appear in `flight-price-drop.js`. The demo page intro carries
   the honesty note. Corrected above.
3. **Demo label:** Report said "Demonstration mode" — actual rendering uses a "Demo"
   chip + "This is an internal demo. No real payment is taken and no live fare is
   monitored." Corrected above.
4. **Test file size:** Report said ~230 lines — actual is ~296 lines. Corrected above.
5. **my-bookings.html:** Report listed only `my-bookings.js` as modified — `my-bookings.html`
   also has standalone sections with `FlightPriceDrop.mountList` and `mountClaims`. Added
   to the modified files table.

### B. Browser/UI Verification

**Demo gallery (`flight-price-drop-demo.html`):** Verified all 11 states via
`http://localhost:8460` static server pointed at the worktree's frontend directory:

| State | Result |
|---|---|
| Offer (demo mode) | PASS — "Demo" chip, 6 honest terms, demo disclaimer, ₹299 button |
| Unavailable | PASS — "not currently available" message, no purchase affordance |
| Active protection | PASS — "Demo" + "Active" pills, benefit cap, monitoring window, cancel button |
| Claimed (drop detected) | PASS — "Claimed" pill, check-your-claims message |
| Expired (no drop found) | PASS — "Expired" pill, honest message about no qualifying drop |
| Cancelled | PASS — "Demo" + "Cancelled" pills |
| Claim — benefit paid | PASS — "Paid" pill, ₹1,200 benefit, refund history with date |
| Claim — rejected | PASS — "Rejected" pill, rejection reason displayed |
| Claim — demo confirmed | PASS — "Demo Confirmed" pill, "no real benefit is paid" |
| My Trips — protections list | PASS — heading "Price Drop Protections", 3 cards rendered |
| Claims list | PASS — heading "Price Drop Claims", 2 claims (Paid + Under Review) |

**Mobile (375×812):** PASS — single-column layout, no horizontal overflow, pills
readable, cards stack cleanly.

**Dark mode:** PASS — the demo gallery renders in dark theme by default; CSS custom
properties and `@media (prefers-color-scheme: dark)` verified.

**Admin dashboard:** Nav item "Price Drop Claims" (`data-section="b2c-price-drop-claims"`)
present at line 296. Section with tabs (`pdcTabs`), list (`pdcList`), pagination (`pdcPag`),
detail drawer (`pdcDrawer`) at line 1406. Script tag at line 2196. Admin login flow
cannot be exercised via static server (requires backend API). Markup structure verified
correct.

**My Trips integration:** `my-bookings.html` line 175 checks
`typeof FlightPriceDrop === 'undefined'` for progressive degradation. `mountList` at
line 180, `mountClaims` at line 188. Cannot exercise live API calls without backend +
authenticated session.

**Blockers for live-flow testing:** Full admin claim review workflow and customer
purchase/cancel flows require the backend API server with authenticated sessions (OTP).
These are tested via backend HTTP tests (252 price-drop + 82 refund/RBAC tests), not
browser testing.

### C. Financial Safety Verification

All five safety properties confirmed by source code inspection:

| Property | Source | Verified |
|---|---|---|
| Demo claims cannot initiate real refunds | `price_drop_claim_service.py` line 98-99: "Demo claims cannot be approved for payout." | PASS |
| Approval does not auto-dispatch refund | `price_drop_claim_service.py` line 289: `approve_claim` only sets status to "approved" | PASS |
| Maker-checker enforced | `price_drop_claim_service.py` line 264: blocks `initiated_by_user_id == current_user_id` | PASS |
| Payout is separate authorized action | `price_drop_claim_service.py` lines 343-366: `initiate_payout` requires "approved" + `refund.execute` | PASS |
| Idempotent purchase | `customer_price_drop_protections.py`: `idempotency_key` on `PurchaseBody` | PASS |

### D. Regression Testing

| Suite | Tests | Result | Time |
|---|---|---|---|
| Frontend (all 34 test files) | 34 files | **34 passed** | 741ms |
| `flight-price-drop.test.js` | 84 checks | **84 passed** | 118ms |
| `admin-price-drop-claims-panel.test.js` | all checks | **passed** | 79ms |
| Price-drop backend (7 test files) | 252 tests | **252 passed** | 9.16s |
| Refund service + RBAC | 82 tests | **82 passed** | 4.14s |
| Admin permissions/reschedules/ticketing/reviews/ops | 131 tests | **131 passed** | 22.30s |
| Booking confirmation/composition | 39 tests | **39 passed** | 1.41s |
| **Total backend subset** | **504 tests** | **504 passed** | ~37s |

> **Note:** Full backend suite (~3,500+ tests) was not run. The 504-test subset covers
> all code paths touched or adjacent to Increment 5 (price-drop, price-lock, refund,
> RBAC, admin permissions, reschedules, ticketing, booking confirmation).

### E. Worktree Safety

| Check | Result |
|---|---|
| HEAD | `940088c` — unchanged from start |
| Modified files | 25 tracked files modified, all preserved |
| Untracked files | 53 new files (migrations, tests, routers, JS, CSS, demo HTML, reports) |
| Commits | None — `git log -1` matches expected `940088c` |
| Pushes | None — no remote operations performed |
| Merges | None — branch state unchanged |
| Deployments | None — no deployment commands executed |
| Live supplier calls | None — no real API credentials used |
| Real payouts | None — no refund dispatch initiated |

### F. Known Limitations

1. **Admin claim review desk live flow:** Cannot be browser-tested without a running
   backend with authenticated admin sessions. Covered by 131 admin HTTP tests.
2. **Customer purchase/cancel live flow:** Cannot be browser-tested without backend +
   OTP-authenticated customer session. Covered by 13 HTTP ownership/purchase/cancel tests.
3. **Full backend regression:** Only the 504-test subset relevant to Increment 5 was run,
   not the full ~3,500+ suite. No failures in any adjacent test area.
4. **Terms checkbox absent:** `renderOffer()` does not implement a terms acceptance
   checkbox. The purchase button is always enabled. If a pre-purchase terms acceptance
   gate is required, it should be added in a future increment.
5. **"Not a fare guarantee" disclaimer:** This exact phrase is not rendered in the customer
   JS module. The demo page intro and honest terms list serve this purpose. If a persistent
   inline disclaimer is required, it should be added in a future increment.
