# Cab Stage 4 — Frontend ↔ Backend Integration Audit

Branch `feat/b2c-admin-v2-modules`. Baseline: `615b9e9` (Stage 3 admin APIs) and `0038a88` (test fix). Audited 2026-12-07.

## State before Stage 4, in one line

The whole cab frontend — the customer SPA (`cabs.js`), the admin desk (`admin-cab.js`) and the cab rows in My Bookings (`my-bookings.js`) — reads and writes `window.CabStore` (`cab-data.js`). That store is **browser localStorage**: demo fares, sample fleet, sample bookings and a simulated payment. **None of the 13 customer endpoints or 29 admin endpoints is called anywhere in the frontend.**

## Integration mapping

| Frontend screen | Backend API | Status before Stage 4 | Action taken |
|---|---|---|---|
| Customer search — locations | `GET /api/customer/cabs/locations?q=&kind=` | Not connected. Autocomplete filters the hardcoded `LOCATIONS` array in cab-data.js. | Call the API, debounced. |
| Search — trip types, rental packages, policy, lead time | `GET /api/customer/cabs/options` | Not connected. Hardcoded `TRIP_TYPES`, `RENTAL_PACKAGES`, `DEFAULT_PRICING.cancellation`. | Load once and cache per page. |
| Vehicle results | `POST /api/customer/cabs/search` | Not connected. `S.quote()` prices in the browser. | Use server results and fares as they are. |
| Fare quotation / review | `POST /api/customer/cabs/quote` | Not connected. `S.priceFor()` in the browser. | Fetch the quote; re-quote when the coupon changes; show the server breakdown. |
| Coupons | `GET /api/customer/cabs/coupons?trip_type=`, `POST /api/customer/cabs/coupons/validate` | Not connected. Hardcoded `COUPONS`; the discount is computed in the browser. | List the live offers; validate on the server; show the server's discount and total. |
| Booking | `POST /api/customer/cab-bookings` (customer auth, `idempotency_key`) | Not connected. `S.createBooking()` writes to localStorage with a browser-computed fare. | Require sign-in; one idempotency key per review session; disable while in flight. |
| Payment | `POST …/{ref}/checkout`, `POST …/{ref}/reconcile`, `GET /api/customer/payments/config` | Not connected. A simulated UPI/card/net-banking screen with "Simulate failure"; `recordPayment()` marks it paid in the browser. | Reuse `BookingPay.open` / `JPay`. Add `cab` to `BookingApi` and `BookingPay.API`. |
| Hosted-payment return (HDFC) | `payment_returns` → `/my-bookings.html?payment_return=…&kind=cab&ref=…` | The backend already supports `kind=cab` (Stage 2). The frontend `BookingPay.resume` refuses `cab` because it is not in `API`. | Fixed by the same `BookingPay.API.cab` entry. |
| Confirmation | `GET /api/customer/cab-bookings/{ref}` | Not connected. "Confirmed" when the localStorage `paymentStatus` is `demo_paid`. | Show the status and payment state as the server reports them. |
| My Cab Bookings (/cabs) | `GET /api/customer/cab-bookings` | Not connected. `listBookings().filter(mine)`, including sample rows. | Load from the server; sign-in required. |
| Booking detail / cancellation | `GET …/{ref}`, `GET …/{ref}/cancellation-quote`, `POST …/{ref}/cancel` | Not connected. The refund policy is computed in the browser, and `cancelBooking()` writes locally. | Quote from the server; cancel through the API. |
| My Bookings (all products) | `GET /api/customer/cab-bookings` | `cabRows()` reads CabStore (`source:'customer'`), shown even when signed out, marked "Demo booking". | Fetch from the server when signed in; drop the demo rows. |
| Admin dashboard | `GET /api/admin/cabs/dashboard?from=&to=` | Not connected. KPIs computed from localStorage. | Connect. |
| Admin bookings list / detail | `GET /api/admin/cabs/bookings`, `GET …/{ref}` | Not connected. | Connect with filters and pagination. |
| Assign / unassign | `GET …/{ref}/assignable`, `POST …/assign`, `POST …/unassign` | Not connected. `S.assign()` has no overlap checks. | Connect; show the server's ineligibility reasons. |
| Status / cancel / notes | `PATCH …/status`, `POST …/cancel`, `POST …/notes` | Not connected. | Connect. |
| Refund status (demo "refund" modal) | Existing refunds/cancellation desk, two-person approval | The demo modal sets the refund status directly, which bypasses maker-checker. | **Remove.** Show the refund state read-only and link to the existing Refunds desk. |
| Drivers | `GET/POST/PATCH /drivers`, `/availability`, `/deactivate`, `/reactivate` | Not connected. | Connect. |
| Vehicles | `GET/POST/PATCH /vehicles`, `/maintenance`, `/deactivate`, `/reactivate` | Not connected. | Connect. |
| Suppliers | `GET/POST/PATCH /suppliers`, `/status`; vehicles `?supplier_id=` | Not connected. | Connect; the detail screen lists the supplier's vehicles. |
| Pricing | `GET /pricing`, `POST /pricing/preview`, `PUT /fare-rules/{cat}`, `PATCH /settings`, `POST/PATCH /rental-packages`, `PATCH /models/{code}` | Not connected. `S.savePricing()` writes localStorage. | Connect, carrying `expected_version`; a 409 reloads with a message. |
| Permission management UI | `super-admin-admin-management.js` `SA_B2C_SCOPES` | `b2c.cabs.view` and `b2c.cabs.manage` are missing, so a super admin cannot grant them in the UI. | Add both. They are not granted automatically. |

## Gaps (none needs a new API)

1. **Landing page prices.** The demo showed "Sedan from ₹X" on the popular routes and "From ₹X/km" per category, computed in the browser. No endpoint returns per-category rates to customers. Rather than invent prices, the landing page will drop those figures; real fares appear after a search.
2. **Local payment.** The local `.env` uses provider `hdfc`, mode `real` (UAT). There is no local demo payment for cabs. Checkout opens the HDFC UAT hosted page, and capture happens only through the verified return/reconcile path. A capture cannot be completed in a browser here without entering payment details, which I will not do. The capture → confirm path is covered by backend tests with a fake gateway.
3. **Refund handling.** The admin cab desk never moves money. Refunds go through the existing cancellation/refund desk, with two-person approval and refund scopes.
4. **No supplier APIs.** Fleet, drivers and assignment are manual in the admin desk, which is by design.

## Demo / localStorage dependencies to remove

- `cab-data.js` (`window.CabStore`): hardcoded locations, models, fares, coupons, sample suppliers, vehicles, drivers and bookings, and the localStorage keys `jpw.cabs.*`.
- `cabs.js`: the demo banner, browser pricing, the simulated payment screen ("Simulate payment failure"), the `demo_paid` confirmation, and sample bookings in My Cab Bookings.
- `admin-cab.js`: localStorage KPIs, lists and edits, the refund-status override, and "reset samples".
- `my-bookings.js`: `cabRows()` from CabStore and the "Demo booking" label.
- `my-bookings.html`, `cabs.html` and `admin/index.html` load `cab-data.js`.

Kept: `sessionStorage` for the last search and the review draft, which hold no payment data or prices that are trusted.

## Outcome (Stage 4, 2026-12-07)

Every row above is connected; `cab-data.js` is deleted and no page loads it. Verified end to end on a
throwaway database (`jpw_cab_e2etest_*`, never `jackpots_v2`) with the MOCK payment provider, whose
capture arrives only as an HMAC-signed webhook — the frontend never marks anything paid:

- Customer: options, autocomplete, search (every fare = the server's), quote, coupon (valid and invalid),
  sign-in gate, one booking from a triple click (idempotency key), the expired-hold refusal, checkout,
  webhook capture → server-confirmed page, My Cab Bookings, detail with the server timeline, cancel of a
  paid booking (server quote → refund request) and of an unpaid one, another customer's booking → 404,
  signed out → 401. My Bookings lists cab rows from the API only when signed in.
- Admin: dashboard; bookings with filters and pagination; assign (server eligibility and reasons) →
  customer sees the driver; unassign; start → complete trip; admin cancel with a partial refund →
  request on the shared desk; staff notes hidden from the customer; supplier, vehicle and driver
  create/edit with server validation; pricing save, a concurrent edit → 409 → reload; live preview.
- RBAC: viewer read-only (no write controls; writes 403); manager cannot price (403); manager + pricing
  can; an admin with no cab scope gets an error screen. Cab scopes added to the super-admin grant list,
  not granted to anyone automatically.

Gap 2 above still holds for the HDFC provider: a real UAT capture has not been made in a browser.
