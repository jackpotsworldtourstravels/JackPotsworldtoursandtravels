# Flights Module — Walkthrough, Audit & UI Improvement

**Branch:** `claude/flights-audit-ui-330cac` · **Date:** 2026-11-26
**Environment:** local app on `http://127.0.0.1:8000`, served from this worktree against the
shared local dev Postgres (`jackpotsworldtours`, schema head `0104_flight_booking_gst`).
**Safety flags used for the whole session:** `FLIGHT_SUPPLIER=demo` (the seeded "Sample
schedule" — **no live TBO / airline call was ever made**), `PAYMENT_PROVIDER=mock`
(no money moved), `OTP_DEV_ECHO=true` (dev sign-in). Signed in as the existing demo
customer **`demo.customer@example.com`** (Demo Customer), who already had 3 flight bookings
and 9 tour packages.

> This continues exactly where the previous one-way **booking** walkthrough stopped: it does
> **not** repeat that flow. It covers My Trips, cancellation/refund, the remaining
> round-trip / multi-city functionality, a code-level investigation, and then the UI fixes.

---

## 1. My Trips / My Bookings walkthrough

Signed in → **My Bookings** (`/my-bookings`). Hero shows real counts from the server only
(Upcoming 0 · Awaiting payment 0 · Past 10 · Cancelled 2). Product filter → **Flights (3)**:

| Ref | Flight | Route | Travel date | Status | Total |
|-----|--------|-------|-------------|--------|-------|
| JPB000017 | Akasa Air QP 1405 | HYD → DEL | 02 Sept 2026 | Pending (payment window closed) | ₹5,190 |
| JPB000002 | Air India AI 1806 | HYD → DEL | 26 Aug 2026 | Pending (payment window closed) | ₹6,020 |
| JPB000001 | Air India AI 1806 | HYD → DEL | 26 Aug 2026 | Pending → **Cancelled** (demo) | ₹6,520 |

Opening **Details** (JPB000017) showed: passenger (VALIKAR HARSHA VARDHAN · Adult · Seat 1F),
fare breakdown (Base ₹3,550 + Taxes ₹640 + Seat ₹1,000 = ₹5,190), and — correctly — **no
PNR / ticket number** (none has been issued). `GET /api/customer/bookings/JPB000017/ticket`
returns `200 {eligible:false, reason:"not_confirmed"}` with **no QR** — the payment gate
means no valid-looking ticket can be drawn for an unpaid booking.

Screenshots: `screenshots/01..03*`.

## 2. Cancellation & refund walkthrough

Cancelled **JPB000001** from the card → confirm dialog (`Cancel booking JPB000001? This
cannot be undone.`) → toast **"JPB000001 is cancelled."** → the card flips to **CANCELLED**
and drops its Pay/Cancel actions.

- **What is implemented:** the customer instant self-cancel (`POST
  /api/customer/bookings/{ref}/cancel`) — marks the booking cancelled, stamps `cancelled_at`,
  writes an audit row and a `booking_cancelled` notification. It is explicitly **cancellation
  only and computes no refund** ("there is no payment to refund until a gateway is integrated").
- **What requires supplier / gateway confirmation:** a *refund* only moves against a
  **captured** payment, through the admin **maker-checker** refund service
  (`customer_refund_service.py`: never more back than came in, a second approver above the
  threshold, provider dispatch, reconciliation). Because no flight payment is ever captured in
  demo mode, no customer refund is ever executed here — which is the honest state, not a bug.

Screenshots: `screenshots/04`, `05`, `05b`.

## 3. Why round-trip & multi-city were not demonstrated before — and their current state

They were not part of the earlier one-way walkthrough, **not because they are blocked**. The
old single-flight limitation (`customer_bookings` = one flight per row) has been
**superseded**: there is now a multi-segment path.

- **Backend:** `POST /api/customer/bookings/multi-segment` (round trip = 2 segments,
  multi-city = 3+). It reads **no prices from the request** — every segment is repriced
  server-side and `total_amount` is the sum; payment later confirms all segments through the
  same verifier the one-way flow uses. Stored in `customer_booking_segments`.
- **Frontend:** the search card has **One Way / Round Trip / Multi City** tabs; `round-trip.js`
  pairs an onward + return and prices the pair; `booking-products.js` routes a round-trip /
  multi-city draft to `createMultiSegmentBooking`; the pre-payment `checkoutHold()` now returns
  `null` for all three. My Trips renders a per-leg panel for 2+ segments.

Verified live: a HYD⇄DEL round trip (02 Dec → 06 Dec) rendered a premium **round-trip pair
card** (ONWARD QP 1405 + RETURN QP 1406, ₹9,260/traveller) with onward/return filters and an
honest "Sample flight … bookable in demo mode" banner. Screenshot: `screenshots/13`.

---

## 4. Feature matrix (implemented / demo / pending)

Legend: **Full** = fully implemented · **Demo** = implemented, runs on seeded sample data ·
**BE-only** = backend done, frontend thin/absent · **Mock-tested** · **Pending supplier** ·
**Not impl.**

| Feature | State | Notes / code |
|---|---|---|
| One-way search & results | Demo | `travel-explore.js`, demo provider (`FLIGHT_SUPPLIER=demo`); labelled "Sample schedule" |
| Round-trip search & booking | Demo | `round-trip.js` + `/bookings/multi-segment`; one booking, 2 segments |
| Multi-city search & booking | Demo | same multi-segment path, 3+ segments |
| Airport autocomplete / swap / dates / pax / cabin / special-fare chips | Full | `booking-card.js`, `search-widgets.js`, `airports.js` |
| Flight cards, times, duration, stops, price | Demo | real fields from demo itinerary; honest, no fabricated date-fares |
| Airline logos | Demo | `airline-logos.js` (placeholder glyphs for sample carriers) |
| Baggage info on card/details | Demo | from the itinerary; renders nothing when a fare omits it |
| Filters: time, price, stops, airlines, duration, fare category, baggage | Full | `flight-filters.js` + `filter-engine.js`, facets derived from results |
| "Refundable" filter | Full (honest) | shows **"Refund terms are not provided for sample flights"** rather than a false value |
| Sorting + quick-sort chips | Full | `#txSort` + `renderSortChips()` kept in sync |
| View Details (itinerary, airports, baggage, fare rules, cancellation policy) | Demo | tri-state refund text; `fareRuleText()` |
| Fare families / tiers | Pending supplier | seam in `fareOptions()`; demo has a single published fare |
| FareQuote / price revalidation | Full (server) / Pending supplier | checkout reprices every segment server-side; live revalidation needs the live supplier |
| Seat selection + seat map | Demo | Seats step; persisted (e.g. 1F, 2D) |
| Meals / baggage / other add-ons | Demo | Add-ons step (`addonsStep`: baggage, meal, service) |
| Passenger forms (adult/child/infant), validation, saved travellers, contact | Full | `booking-products.js` traveller step; saved-traveller picker |
| GST toggle + GSTIN/company/address/email/contact | Full | captured into `ctx.gst`; migration `0104_flight_booking_gst` |
| GSTIN **validation** | BE-only | server validates GSTIN + company; **client only gathers** (no format check/feedback) |
| GST on e-ticket | Full | `gstBlockHtml()` in `booking-ticket.js` |
| GST on booking **Review** | **Fixed this pass** | was captured & sent but **not echoed on Review**; now shown (see §6) |
| Coupons | Full | real `GET /api/customer/coupons`; applied pill + discount line |
| Payment | Built, none default | `hdfc`/`razorpay`/`trustbrick`/`mock` providers; prod default `none`; **no card details collected** (hosted) |
| Confirmation + e-ticket | Full (gated) | `/bookings/{ref}/ticket` returns `eligible:false` until confirmed; PNR shows "Pending" — never fabricated |
| My Trips list + detail overlay | Full | improved this pass (see §6) |
| Cancellation (customer instant) | Full | `/bookings/{ref}/cancel` — status flip + audit + notification |
| Cancellation request (desk review) | BE-only | `/api/customer/cancellation-requests` exists; **no flights frontend entry point** |
| Refund (maker-checker) | Full (admin) / Pending capture | `customer_refund_service.py`; only acts on captured payments |
| TBO live supplier (flights) | Mock-tested / Pending supplier | adapter behind `FLIGHT_SUPPLIER=tbo`; needs sandbox hosts + IP whitelist + certification |

---

## 5. UI defects discovered

| # | Area | Defect | Severity | Status |
|---|---|---|---|---|
| 1 | My Trips detail overlay | Header pinned to the viewport and overlapping the refs row (the overlay used a `<header>` element, which matched the global `main.css` rule `header{position:fixed}` for the site nav) | High | **Fixed** |
| 2 | My Trips detail overlay | One-way bookings showed **no flight itinerary** (departure/arrival times, duration, stops, cabin) although the data is on the booking | Medium | **Fixed** |
| 3 | My Trips detail overlay | **No payment status / transaction** section | Medium | **Fixed** |
| 4 | My Trips detail overlay | **No GST** section for business bookings | Low | **Fixed** |
| 5 | My Trips detail overlay | A **cancelled** booking showed no cancellation date and no refund information, and still presented **"Download ticket" as the primary CTA** | Medium | **Fixed** |
| 6 | My Trips detail overlay | **No booking history** / status trail | Low | **Fixed** |
| 7 | Flight **Review** screen | GST details were captured and sent (and shown on the e-ticket) but **not echoed on Review**, so a business traveller couldn't confirm their invoice party before paying | Medium | **Fixed** |
| 8 | Flights results deep-link | `?trip=roundtrip` is normalized to one-way; only `?trip=round` loads round-trip results | Low | Noted (not changed) |
| 9 | Code comments | Several stale comments still claim "one flight per row, no segments table" although the multi-segment path shipped | Low | Noted |
| 10 | Traveller form | Native date input renders `mm/dd/yyyy` on some locales for an India-first OTA | Low | Noted |

**Honesty review (all pass):** sample schedule is labelled; refund terms for sample fares are
labelled; no PNR/ticket is fabricated (pending shown instead); the e-ticket is payment-gated;
demo payments take no money. No change weakened any of these.

---

## 6. UI fixes implemented

All changes are frontend-only and preserve the existing APIs, payment lifecycle and booking logic.

**A. My Trips booking-detail overlay (`my-bookings.js`, `booking.css`)**
- Replaced the overlay `<header>` with a `<div class="mb-dhead">` so it can no longer match the
  global `header{position:fixed}` rule — **fixes the overlap**; added a status pill in the header.
- Added a **Flight itinerary** panel for one-way flights (times, carrier, duration · stops · cabin, date).
- Added a **Payment** panel (status pill + each transaction + an honest "not yet confirmed"/"no
  payment captured" note).
- Added a **GST details** panel (shown only when the booking carries a GSTIN).
- Added a **Cancellation & refund** panel for cancelled bookings (cancelled-on date, refund state,
  and an honest "no payment was captured, so no refund is due" line).
- Added a **Booking history** trail (created → payment → cancelled).
- For cancelled bookings, the primary CTA becomes a ghost **"View cancelled ticket"** instead of a
  primary "Download ticket".
- The PNR row now reads **"Pending — issued on ticketing"** instead of being omitted — never a number.

**B. Flight Review screen (`booking-products.js`, `booking-ref.css`)**
- Added `bkfRvGstHtml()` — a **GST details** card on the flight Review screen (shown only when
  `ctx.gst` is present), with an Edit link back to Traveller Details and a note that these values
  print on the tax invoice.

Before/after: `screenshots/03*` (overlay), `05*` (cancelled), `14` (mobile 375px after).

---

## 7. Files changed

```
frontend/assets/js/my-bookings.js       (+173/-22)  itinerary/payment/GST/cancellation/history + header fix
frontend/assets/css/booking.css         (+51)       overlay header, status pills, itinerary, history
frontend/assets/js/booking-products.js  (+28)       bkfRvGstHtml() + wired into the flight Review
frontend/assets/css/booking-ref.css     (+7)        .bkf-gstrv review GST card styles
frontend/my-bookings.html               (±4)        cache-bust booking.css + my-bookings.js
frontend/flights.html                   (±4)        cache-bust booking-ref.css + booking-products.js
frontend/tests/gst-booking.test.js      (+22)       covers the new Review GST card
frontend/tests/my-bookings-detail.test.js (new)     renders the improved detail overlay
docs/flights-review/**                  (new)       this report + screenshots
```

## 8. Test results

- **Frontend suite:** 29 test files pass (28 existing + 1 new `my-bookings-detail.test.js`),
  Node v24.13.0. `gst-booking.test.js` extended to assert the Review GST card renders the GSTIN,
  company, the tax-invoice note and an Edit control — and nothing for a personal booking.
- **Live verification (browser pane, 1440px + 375px):** overlay header is now `position:static`
  (no overlap); itinerary/payment/GST/cancellation/history render on real bookings; cancelled
  booking shows the refund state and the relabelled CTA. Screenshots saved.
- No backend changes were made, so no backend tests were required for this pass.

## 9. Remaining TBO integration requirements (flights)

The TBO flight adapter is built and mock-tested behind `FLIGHT_SUPPLIER=tbo`. To go live it needs,
operationally (not code):
1. **Sandbox host bases** from the TBO Postman collection (Authenticate / Search / FareQuote /
   Book / Ticket / GetBookingDetails), set in `backend/.env` (`TBO_*_BASE_URL`).
2. **Credentials** — `TBO_CLIENT_ID`, `TBO_USERNAME`, `TBO_PASSWORD` (present in the dev `.env`).
3. **IP whitelist** — the calling server's public `TBO_END_USER_IP` must be whitelisted by TBO;
   this is the last step, not the blocker.
4. **Certification** — run and submit TBO's flight test cases on staging, then production ClientId.

## 10. Remaining blockers

- **Live payments:** every provider is built but prod default is `none`; HDFC/Razorpay/TrustBrick
  need real credentials and a public HTTPS host before a real charge can be taken.
- **Refund demonstration end-to-end:** needs a *captured* payment, which needs a live gateway.
- **Live airline inventory, real PNRs and fare families:** pending the TBO items in §9. Until then
  everything is the honestly-labelled demo "Sample schedule".
- `trip=roundtrip` deep-link and the stale "single-flight" code comments (defects #8/#9) are left
  as noted, low-priority follow-ups.

## 11. Screenshot index

See `screenshots/`. Key before/after pairs:
`03-mytrips-detail-overlay-1440-before.jpg` → `03b/03c/03d-*after*` ·
`05-mytrips-cancelled-detail-1440-before.jpg` → `05b-*after*` ·
`14-mytrips-detail-overlay-390-after.jpg` (mobile).
Flights search/results/details/fare/traveller/GST/round-trip "before" state: `06`–`13`.
