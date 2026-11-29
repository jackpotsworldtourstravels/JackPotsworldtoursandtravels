# Flights Phase 3 — Complete Booking Management: Implementation Report

**Branch:** `claude/flights-audit-ui-330cac` (continues Phase 2; those improvements preserved).
**Mode:** Demo Supplier Mode only (`FLIGHT_SUPPLIER=demo`, `PAYMENT_PROVIDER=mock`). **No live
TBO calls, no real payments/refunds.** Schema head: `0104_flight_booking_gst`.

This is the STEP 1 inspection report: what exists, what is partial, what is missing, what to
reuse, which migrations are needed, and the integration risks — followed by the implementation
plan actually being executed.

---

## 1. Already implemented (reuse as-is)

| Area | Where | Notes |
|---|---|---|
| **Refund engine (maker-checker)** | `services/customer_refund_service.py` | Statuses `pending → processing → succeeded/failed` (+ `uncertain`, `manual_required`). Never refunds more than the captured amount (captured − succeeded − processing). Idempotency (`uq_refund_attempt_idempotency`), one-in-flight lock (`uq_refund_attempt_one_in_flight`), provider dispatch + reconciliation. |
| **Refund data model** | `models_customer.py::CustomerRefundAttempt` (migration 0094) | Per-attempt log, polymorphic payment ref, positive-amount + unique constraints. The only place refunded money is counted. |
| **Cancellation request model** | `models_customer.py::CustomerCancellationRequest` (migration 0089) | Polymorphic (`product` + `booking_ref`), `cancellation_ref`, `status`, `refund_amount`, `admin_notes`. Statuses `requested → approved/rejected → refund_processing → refunded`. |
| **Customer create-cancellation-request** | `routers/customer_cancellations.py` | `POST /api/customer/cancellation-requests` — raises a desk-review request; refuses terminal/duplicate. |
| **Admin cancellation + refund management** | `routers/admin_cancellations.py` (`/api/admin/cancellations`) | `list`, `get`, `decide` (approve/reject), `start_refund`, `authorize_refund` (checker), `record_manual_refund`, `resolve_failed`, `reconcile_refunds`, `get_refund`. RBAC: `refund.execute` / `refund.authorize`. |
| **Instant self-cancel** | `routers/customer_bookings.py` `POST /bookings/{ref}/cancel` | Status flip + audit + notification. No refund computed. |
| **Multi-segment booking** | `POST /bookings/multi-segment` | Round-trip/multi-city as one booking (supersedes the single-flight model). |
| **E-ticket (payment-gated)** | `routers/eticket.py`, `booking-ticket.js` | `eligible:false` until confirmed; never fabricates a PNR. |
| **Invoice generation** | `services/invoice_service.py` | GST-aware invoice; honesty-by-schema (blank legal IDs). |
| **Booking audit** | `CustomerAuditLog`, `activity_service` | Portal-wide audit; every admin action lands here. |
| **My Trips detail (Phase 2)** | `my-bookings.js` | Itinerary, payment, GST, cancellation/refund summary, history panels. |

## 2. Partially implemented

| Area | Gap |
|---|---|
| Customer cancellation | Create exists, but **no customer READ/track** endpoint — My Trips cannot list a customer's cancellation requests or their status. The My Trips "Cancel" button still calls the *instant* self-cancel, not the review-request flow, so no `cancellation_ref`, charges or status are shown. |
| Refund visibility to customer | The refund attempts/status live only on the admin side; **no customer endpoint** surfaces refund progress. |
| Booking history | Derived client-side (created/payment/cancelled). No per-event store, so rescheduling can't record "original itinerary" as an event yet. |

## 3. Missing (to build)

| Feature | Scope |
|---|---|
| **Demo cancellation/refund policy** | A configurable, pure rules module: eligibility + cancellation charge + refundable amount with a **component breakdown** (base fare / taxes / seat / meals / other). Demo rules keyed off time-to-departure and refundability. |
| **Customer cancellation quote** | `GET /bookings/{ref}/cancellation-quote` — eligibility, charges, refundable + non-refundable components, before submission. |
| **Customer cancellation/refund tracking** | `GET /api/customer/cancellation-requests` (+ per-booking) with status + refund progress. |
| **My Trips cancellation UX** | "Request cancellation" dialog showing the quote + confirmation; status/refund tracking in the detail overlay; cancellation reference + history. |
| **Rescheduling (B2C)** | New `CustomerRescheduleRequest` model + migration; customer request (alternative demo flights, fare diff, change fee, confirm); itinerary update preserving the original; admin review. (Net-new; largest item.) |
| **Demo supplier adapter for cancel/refund/reschedule** | A supplier-adapter interface method set that returns *simulated* supplier responses for cancel/refund/reschedule, behind the adapter — never hardcoded in the production path. |
| **Manage-booking actions** | Download invoice, Request cancellation, Request reschedule, Refund status, Contact support — surfaced on the customer booking view. |
| **Admin rescheduling** | List/approve/reject reschedule requests + fare-diff audit (cancellation/refund admin already exists). |

## 4. Existing APIs & models to reuse

- `CustomerCancellationRequest`, `CustomerRefundAttempt` (do **not** duplicate).
- `customer_refund_service` for every refund money-move (maker-checker, idempotency).
- `customer_cancellation_admin_service` for the request lifecycle + status counts.
- `customer_booking_admin_service.find_booking()` to resolve polymorphic `product + booking_ref`.
- `activity_service` / `CustomerAuditLog` for audit; `acct.notify` for customer notifications.
- `pricing.quote` / fare recompute for fare-difference calculation on reschedule.
- `flight_supplier_service` + `supplier_guard` as the home for the demo adapter methods.

## 5. Required database migrations

- **Rescheduling:** one new migration adding `customer_reschedule_requests` (id, `reschedule_ref`,
  customer_id FK, product, booking_ref, original + new segment snapshot (JSON), fare_difference,
  change_fee, status, admin_notes, timestamps) — mirrored into the SQLite test schema like 0089/0094.
- **No new table needed** for cancellation/refund (0089 + 0094 already cover them).
- All migrations ship with a working downgrade (project convention; PG18 + SQLite parity).

## 6. Potential bugs & integration risks

1. **Two cancellation paths.** Instant self-cancel (`/bookings/{ref}/cancel`) vs desk-review
   request (`/cancellation-requests`) must not both be reachable in a way that double-cancels.
   The request service already refuses when a booking is terminal or a request is open.
2. **Refund only on captured payments.** In demo mode no flight payment is captured, so a real
   refund never moves — the UI must present this honestly (estimate/eligibility, not a promise).
3. **`app8000` has no `--reload`.** Backend changes aren't live until the server restarts; verify
   on a restarted server or a throwaway port, and with the pytest sqlite harness.
4. **Polymorphic refs, not FKs.** New tables must follow the same `product + booking_ref` pattern;
   a real FK would force one booking table.
5. **RBAC.** Reuse `refund.execute`/`refund.authorize` and the existing `servicerequest.*` only
   where they already mean this; do not invent parallel permissions or bypass `require`.
6. **Idempotency/duplicates.** Reschedule and cancellation requests need the same "one open per
   booking" guard the cancellation service already has.

---

## 7. Implementation plan (increments)

- **Increment A — Customer cancellation + refund visibility** (this turn): demo cancellation/refund
  policy (component breakdown) · `GET /bookings/{ref}/cancellation-quote` · `GET
  /cancellation-requests` · My Trips "Request cancellation" dialog + status/refund tracking · tests.
- **Increment B — Rescheduling (B2C)**: model + migration + customer/admin endpoints + demo
  alternative flights + fare-diff + UI.
- **Increment C — Manage-booking & admin polish**: invoice download, contact support, admin
  reschedule review, booking timeline.

Status of each is tracked in the "Progress" section appended below as increments land.

---

## Progress

- 2026-11-26: Inspection complete; this report produced. Phase 2 work checkpoint-committed (`0ad15fe`).

### Increment A — Customer cancellation + refund visibility ✅ (landed)

**What now works, end-to-end (demo mode, verified live):**
- A customer opens a flight booking in My Trips → **Request cancellation** → a dialog shows a
  **demo refund estimate**: eligibility, a per-component table (base / taxes / seat / meals /
  services) with paid vs refundable, the cancellation charge and the estimated refund, plus a
  reason box. Confirming raises a **desk-reviewed request** (a `cancellation_ref`, e.g.
  `CXL-20261126-000001`) — it does *not* instantly cancel the booking.
- The request and its refund progress are then tracked in the booking's detail overlay
  (**Cancellation request** panel: reference, status, refund status/amount).
- The admin desk already manages these (`/api/admin/cancellations`: approve/reject, start/authorize
  refund under maker-checker) — the new request lands in the same `customer_cancellation_requests`
  table it reads.

**New backend**
- `services/flight_cancellation_policy.py` — pure, configurable demo policy. Base-fare charge by
  time-to-departure slabs (far/mid/near), taxes refundable, seat/meal/baggage/service not; optional
  flat service fee. Component breakdown + eligibility. **Moves no money**; it's an estimate, and the
  real refund (`customer_refund_service`) is capped at the captured amount.
- `config.py` — `flight_cancel_*` settings (the rule knobs; safe defaults).
- `GET /api/customer/bookings/{ref}/cancellation-quote` (customer_bookings.py).
- `GET /api/customer/cancellation-requests` (customer_cancellations.py) — the customer's requests
  with refund status (`schemas/customer_cancellation.py`, customer-safe allow-list).

**New frontend**
- `booking-api.js` — `cancellationQuote`, `requestCancellation`, `listCancellationRequests`.
- `my-bookings.js` — the Request-cancellation dialog, request/refund tracking panel, and the
  detail-overlay action; `attachCancellations()` loads tracking per refresh.
- `booking.css` — dialog + tracking styles. Asset `?v=` tags re-stamped with
  `scripts/stamp_asset_versions.py` (content hashes).

**Tests**
- `backend/tests/test_flight_cancellation_policy.py` — 11 cases (slabs, breakdown, eligibility,
  never-more-than-paid, service fee). Pass.
- `frontend/tests/my-bookings-detail.test.js` — extended for the Request-cancellation button gating
  and the request/refund tracking panel. Frontend suite 29/29 pass.

**No live TBO call and no real money** occurred: `FLIGHT_SUPPLIER=demo`, `PAYMENT_PROVIDER=mock`;
the quote is an estimate; the request is desk-reviewed; no payment is captured so no refund moves.

### Increment B — Flight rescheduling (B2C) ✅ (landed)

**What now works, end-to-end (demo mode, verified live at 1440px and 390px):**
- A customer opens a one-way flight in My Trips → **Request reschedule** → picks a new date →
  sees **priced demo alternatives** on the route (each with the fare difference, change fee and
  amount payable, computed server-side) → selects one → confirms → a **desk-reviewed request**
  (a `reschedule_ref`, e.g. `RSH-20261127-000003`) is raised; the booking is **not** changed yet.
- The request is tracked in the booking's detail (new flight/date, payable, original preserved).
- An **admin** approves or rejects it; **approving applies the date change** to the booking and its
  segment (itinerary + base/taxes fare recomputed), preserving the original on the request row as
  history. Verified: booking moved 28 Dec → 30 Dec, fare recomputed, segment updated.
- The money rule is honoured: a reschedule is **payable, never a refund** (a down-fare forfeits the
  difference and pays only the change fee).

**Migration:** `0105_customer_reschedules` → `customer_reschedule_requests` (sequence-backed
`RSH-…` refs; polymorphic `product`+`booking_ref`; status CHECK `requested/approved/rejected`;
non-negative fee/payable CHECKs; a **partial unique index** allowing one OPEN request per booking —
idempotency at the DB). Upgrade/downgrade/upgrade round-trip verified on Postgres 18; mirrored into
the SQLite test schema via the model's `__table_args__`.

**APIs added**
- `GET  /api/customer/bookings/{ref}/reschedule-options` — priced alternatives for a date.
- `POST /api/customer/reschedule-requests` — raise a request (server-priced, validated).
- `GET  /api/customer/reschedule-requests` — track.
- `GET  /api/admin/reschedules`, `GET /api/admin/reschedules/{ref}`, `PATCH /api/admin/reschedules/{ref}`
  (approve/reject) — same RBAC as the cancellation desk (`require_b2c_access` + `customer.view`),
  actor in the activity log.

**New code:** `services/flight_reschedule_policy.py` (pure, configurable: board alternatives +
`flight_fare` pricing + the payable rule), `services/customer_reschedule_service.py` (lifecycle +
apply-to-booking), `routers/customer_reschedules.py`, `routers/admin_reschedules.py`,
`schemas/customer_reschedule.py`, `models_customer.CustomerRescheduleRequest`,
`config.flight_reschedule_change_fee`. Frontend: `booking-api.js` (3 fns), `my-bookings.js`
(reschedule dialog + tracking), `booking.css`.

**Tests:** `test_flight_reschedule_policy.py` (11) + `test_customer_reschedule_service.py` (7),
and `my-bookings-detail.test.js` extended. Targeted backend suite (reschedule + cancellation +
refund + multi-segment HTTP): **93 passed**; frontend **29/29**.

**Fixed in passing:** the customer notification type must be a valid `customer_notification_type_enum`
value — used `general` (no dedicated reschedule type; not worth a migration in demo).

**Known limitations:** one-way bookings only (round-trip/multi-city rescheduling is refused with a
"contact support" message — the multi-segment case is out of scope here); demo board is HYD-origin;
the amount payable is an estimate and is **not collected** in demo mode (no payment of the difference).

### Increment C — Manage-booking extras & admin UI polish — pending (next).

Screenshots: Increment A — `screenshots/20..22`; Increment B — `screenshots/23-reschedule-options-1440`,
`24-reschedule-confirm-1440`, `25-reschedule-tracking-1440`, `26-reschedule-options-390`.
