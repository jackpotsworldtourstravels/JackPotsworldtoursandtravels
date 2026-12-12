# Flight Product C — Zero Cancellation — Architecture Audit & Design

**Increment 1: architecture inspection, requirements analysis, design documentation. No code written.**

> **Workspace note.** The task names `.claude/worktrees/flights-audit-ui-330cac` as the
> mandatory workspace and deliverable location. **This audit session was launched by the
> harness in a *separate* worktree** (`zero-cancellation-audit-7f440b`, branch
> `claude/zero-cancellation-audit-7f440b`, clean at `6052062`), and the harness **forbids
> writing files into another worktree** from here. The architecture audit below read the
> **real source in `flights-audit-ui-330cac`** (reads are permitted, and that branch is
> where Products A & B actually live); this document is therefore written in the
> `zero-cancellation-audit-7f440b` worktree instead. A side effect is that
> `flights-audit-ui-330cac`'s 87 dirty files are **provably untouched** — nothing at all
> was written there. If the doc must physically sit beside the other `PHASE5-*` docs in
> `330cac`, it can be moved/copied there by a session running in that worktree.

Source branch inspected: `claude/flights-audit-ui-330cac` @ `940088c`. Migration head at
audit time: **`0111_pd_notifications`**. No reset / stash / clean / commit / push / merge
/ deploy was performed in any worktree.

This document follows the house convention of the existing Phase-5 design docs
(`docs/flights-review/PHASE5-AUDIT-AND-DESIGN.md`,
`docs/flights-review/PHASE5-PRODUCTB-PRICEDROP-AUDIT-AND-ARCHITECTURE.md`, both in the
`330cac` worktree). Zero Cancellation (Product C) is the third Phase-5 flight product;
Product A (Price Lock) and Product B (Price Drop Protection) are **already implemented**
on that branch and are the concrete templates this design reuses.

### Evidence & status legend

Every claim about existing behaviour is tagged and cites a source file. Throughout:

- **[CONFIRMED]** — verified in source on `claude/flights-audit-ui-330cac` (file + symbol cited).
- **[PROPOSED]** — new functionality this design introduces (not built).
- **[UNVERIFIED]** — stated in an existing design doc but not confirmed in code, or not exercised live.
- **[BUSINESS]** — a commercial/policy decision that must be approved before build; no final value is invented here.

---

## 0. Preservation check — working-tree state

Verified on `claude/flights-audit-ui-330cac` (via read-only `git -C`):

- HEAD `940088c` ("feat(flights): Phase 3B — B2C flight rescheduling (demo mode)"),
  over `12bac25` (Phase 3A cancellation+refund), `0ad15fe` (Phase 2 My Trips + GST),
  merge-base `6052062`.
- `git status --short`: **24 modified, 63 untracked = 87 entries** — the live Phase-5
  Product A + Product B implementation (migrations `0106`–`0111`, `price_lock_service`,
  `price_drop_service`, `price_drop_claim_service`, `price_drop_monitor_service`,
  `price_drop_notification_service`, admin/customer price-drop routers, the
  `flights-review/PHASE5-*` design docs, and their tests).
- **Dirty-file count on `330cac`: 87 before this audit, 87 after** — nothing was written,
  reset, stashed, cleaned, committed, switched, pushed, merged or deployed there. (The
  harness blocked an attempt to write the deliverable into that worktree; this file was
  written in `zero-cancellation-audit-7f440b` instead — the only change this session made
  anywhere.)

---

## 1. Existing architecture findings (the reuse contract)

**Rule (inherited from Products A & B): do not create a second cancellation, refund,
payment, notification, config, RBAC or audit system.** Each row names the existing
component and how Zero Cancellation consumes it. Every file path is **[CONFIRMED]** on
`claude/flights-audit-ui-330cac`.

| Area | Existing component (file · symbol) | Zero Cancellation reuses it by… |
|---|---|---|
| Phase-5 product config (on/off + settings) | `backend/app/services/flight_products_service.py` · `FlightProductConfig`, `get_config`/`set_config`/`capability`/`mode`; `PRODUCTS` already contains **`zero_cancellation`** with label **"Zero Cancellation"**, and it is **absent from `IMPLEMENTED`** | Adding `zero_cancellation` to `IMPLEMENTED`; storing all tunables in its `settings` JSON. **No new config table.** |
| Demo/live capability gate | `flight_products_service.mode()` = `live` only when `supplier.active_provider() != DEMO` **and** `supplier_guard.live_payments_environment()` | Same `capability()` contract gates the offer, premium charge and benefit payout. In demo nothing real moves. |
| Flight booking + fare components | `backend/app/models_customer.py` · `CustomerBooking` (`base_fare`, `taxes`, `seat_charges`, `baggage_total`, `meal_total`, `service_total`, `discount`, `total_amount`, `currency`, `travel_date`, `cabin_class`, `journey_type`, `status`, `supplier_*`) + `CustomerBookingSegment` | Eligibility, the premium base, and the covered-loss base are read from here, server-side. |
| Captured payment (benefit ceiling) | `models_customer.py` · `CustomerBookingPayment`; `CustomerPaymentStatus.CAPTURED` is the only terminal success (no "paid"); `idempotency_key`, `provider_payment_id` unique | Benefit can never exceed the remaining refundable captured amount; premium charge reuses this row + idempotency conventions. |
| Base cancellation request/desk | `models_customer.py` · `CustomerCancellationRequest` (0089; polymorphic `product`+`booking_ref`, `status`, `refund_amount`, no `decided_by`); `services/customer_cancellation_admin_service.py` (`create_request`, `decide`, `list_requests`); `routers/customer_cancellations.py`, `routers/admin_cancellations.py` | **The ZC claim is anchored to a real cancellation request.** The base airline/supplier refund rides this existing flow unchanged; ZC layers a *separate* benefit on top. |
| Base cancellation charge (demo) | `services/flight_cancellation_policy.py` · `quote(booking)` → `cancellation_charge`, `refundable_total`, per-component breakdown; configurable far/mid/near slabs; **"never runs for a live booking"** | Supplies the *covered loss* baseline in demo: the ZC benefit targets the `cancellation_charge` (what the airline keeps), subject to covered reasons/limits. |
| Refund maker-checker (the ONLY money-out path) | `services/customer_refund_service.py` + `models_customer.py` · `CustomerRefundAttempt` (0094). `initiate_refund` (maker) / `authorize_refund` (checker); `remaining_refundable_minor` = captured − (`succeeded`+`processing`); `approval_required`; in-flight partial-unique index; per-attempt idempotency key; `dispatch_attempt`/`apply_provider_refund`; provider success/failure + `manual_required` | **The only payout path.** A checker-approved ZC claim creates a `CustomerRefundAttempt`. **No second refund executor.** |
| Refund-anchor discriminator (precedent) | `CustomerRefundAttempt.source_type` with `CHECK source_type IN ('cancellation','price_drop_benefit')`; nullable `cancellation_ref` **and** `price_drop_claim_ref`; `ck_refund_source_valid`; per-source in-flight + attempt-number indexes (migration `0107`); `customer_refund_service.initiate_benefit_refund(db, claim_ref, …)` | **Exact pattern to extend**: add `'zero_cancellation_benefit'` + a `zero_cancellation_claim_ref` column + sibling entry point (see §6/§7). |
| Payment reconciliation | `services/customer_reconciliation_service.py`; `customer_refund_service.reconcile_pending_refunds`; `b2c.refunds.reconcile` | ZC benefit payouts are `CustomerRefundAttempt` rows → already reconcilable; **no new reconciliation surface.** |
| Customer notification + outbox | `models_customer.py` · `CustomerNotification` (in-app, always kept), `CustomerNotificationPreferences` (`booking_channels_allowed`), and the **general-purpose `CustomerEventNotification` outbox** (migration `0111`, per-`(idempotency_key, channel)` dedup, demo rows `suppressed`, `process_outbox()`); `services/price_drop_notification_service.py` as the template | ZC claim/refund events enqueue through the same outbox; **no new outbox.** |
| Admin alerts | `services/notification_service.py` · `notify_admins()` | ZC admin alerts (new claim, manual intervention) reuse it. |
| Admin RBAC | `backend/app/auth/rbac.py` · `b2c.flight_products.view`/`.manage` (config + desks); `refund.view`/`.execute`/`.authorize`/`.reconcile` and `b2c.refunds.*` (payout maker-checker); `require`, `require_b2c_access`, `has_permission`; super-admin short-circuit; `b2c.*` absent from role defaults by design | Reuse verbatim — **no new scope.** Maker-checker uses `refund.execute`/`refund.authorize` exactly as `price_drop_claim_service` does. |
| B2C admin audit | `services/customer_admin_audit_service.py` · `record_independently`, `success_hook`; `CustomerAdminAuditLog` (0095, append-only, owner-proof) | Every config/claim write records a B2C admin-audit row, as `admin_price_drop_claims.py` already does. |
| Admin config endpoint | `routers/admin_flight_products.py` · `GET /api/admin/flight-products`, `PUT /api/admin/flight-products/{code}` (generic config + settings), config-audit desk | Reuse the **generic** PUT for `zero_cancellation` settings — **no new config endpoint.** |
| Customer/admin claim service + routers (shape) | `services/price_drop_claim_service.py`; `routers/admin_price_drop_claims.py`; `routers/customer_price_drop_protections.py` | Copy the service + router shape for ZC (quote/terms/purchase/list/get; submit-review/approve/reject/payout). |
| Product service template | `services/price_drop_service.py` · `DEFAULT_SETTINGS`, `settings(db)` (config-over-defaults merge), `TERMS_VERSION`, sequence refs, `is_eligible`, `quote`, `terms`, `create` (idempotent, demo/live) | Copy the shape for `zero_cancellation_service`. |
| Reschedule sibling (pattern only) | `models_customer.py` · `CustomerRescheduleRequest` (0105); `routers/customer_reschedules.py`, `admin_reschedules.py` | Not a dependency; confirms the "sibling request table, polymorphic, actor in audit log, one-open-per-booking index" pattern a ZC claim table follows. |

**Net-new infrastructure Product C must add** (all [PROPOSED]): one or two tables
(protection record + claim; see §7), migration **`0112`** with an **additive refund-anchor
extension** (new `source_type` value + `zero_cancellation_claim_ref` column + indexes),
one service module, one claim service, customer + admin routers, notification templates,
and UI touchpoints. It adds **no** new config system, refund executor, notification
outbox, reconciliation surface, or RBAC scope.

### Confirmed vs. superseded prior design

- The earlier sketch in `PHASE5-AUDIT-AND-DESIGN.md §3.C` proposed migration **`0108`**
  and a single table `customer_cancel_protection`. **That number is now taken**
  (`0108`–`0111` are Product B). **[Correction]** ZC's first migration is **`0112`**,
  `down_revision = "0111_pd_notifications"`.
- The sketch said the benefit is "recorded as an additional, separately-audited refund
  component (not a second refund path)." Product B has since **concretely implemented**
  that idea as a `source_type` discriminator + dedicated claim-ref column on
  `CustomerRefundAttempt`. **[CONFIRMED]** This design adopts that proven mechanism rather
  than the vaguer sketch.

---

## 2. Reusable services & tables (summary)

**Reuse directly, no change:** `flight_products_service`, `FlightProductConfig`,
`supplier_guard`, `CustomerBooking`/`Segment`/`Payment`, `CustomerCancellationRequest`
+ `customer_cancellation_admin_service` + the two cancellation routers,
`flight_cancellation_policy.quote`, `customer_refund_service` (dispatch/authorize/
reconcile pipeline), `remaining_refundable_minor`, `CustomerEventNotification` outbox +
`process_outbox`, `CustomerNotificationPreferences`, `notify_admins`,
`customer_admin_audit_service`, `CustomerAdminAuditLog`, RBAC
(`b2c.flight_products.*`, `refund.*`, `b2c.refunds.*`), `admin_flight_products` config PUT.

**Reuse by additive extension (needs sign-off):** `CustomerRefundAttempt` /
`customer_refund_service` — one new `source_type`, one new nullable FK column, one sibling
`initiate_*` entry point, mirroring the Product B `0107` generalisation.

**New (copied shape):** `zero_cancellation_service`, `zero_cancellation_claim_service`,
customer + admin routers, notification templates, migration `0112`, UI.

---

## 3. Product behaviour & customer journey

Zero Cancellation is an **optional, paid, capped cash-benefit** add-on on an eligible
flight booking. When a covered cancellation occurs, the customer receives — **in addition
to** the normal airline/supplier refund — a capped benefit that offsets part or all of the
cancellation charge the airline would otherwise keep. It is **not** an unlimited refund,
**not** a waiver of the airline's fare rules, and **never** bypasses the refund
maker-checker. (Honesty framing inherited from Products A & B.)

### 3.1 Journey and where the offer appears

1. Customer searches and selects a flight + fare. *(existing flights flow)*
2. **Eligibility check** at **booking review / payment** — `zero_cancellation_service.is_eligible(booking)` (capability available + captured-payment-capable + no active ZC protection). **[PROPOSED]**
3. Eligible customers see an **opt-in** offer (never preselected) with **price** (`Protection Fee = Eligible Booking Value × Protection Rate`, server-computed), a **benefit summary**, **covered reasons**, **exclusions**, **cap**, **deadline**, and full **terms** with a stored `terms_version`.
4. Customer **explicitly accepts** the terms (a required, unticked checkbox) → protection purchased; premium charged idempotently via `CustomerBookingPayment` (demo = no real money). **[SUPERSEDED BY R1.2 — the premium is columns on the ZC protection row, NOT a `CustomerBookingPayment`.]**
5. Confirmation + status in **My Trips** (reuses `my-bookings.html` / `my-bookings.js`).
6. Later, the customer **requests cancellation** through the existing cancellation flow (`POST /api/customer/cancellation-requests`) and flags the ZC claim; the system validates eligibility & evidence.
7. Claim enters **admin review** (maker-checker); admin **approves or rejects**.
8. An approved claim's benefit is paid through the **existing refund infrastructure**; the customer **tracks** the claim + payout in My Trips.

**Why the offer belongs at booking review / payment.** The premium must be collected with
the booking payment, *before* the covered risk exists, and the covered amount is derived
from the fare the customer is about to pay. This is the same step Products A & B attach to
(`PHASE5-AUDIT-AND-DESIGN §1 / §3`), so it reuses the same review-page seam and keeps
flight-results density unchanged. Offering it only post-booking would let a customer buy
cover after forming an intent to cancel (adverse selection). **[PROPOSED]**

---

## 4. Coverage policy, pricing, and benefit calculation

All commercial values are **[BUSINESS]** and stored in
`flight_product_configs['zero_cancellation'].settings` (money in **minor-unit integers**),
merged over code defaults the way `price_drop_service.settings()` does. **No final
percentages or limits are invented here.**

### 4.1 Configurable coverage (proposed keys)

| Key | Meaning | Decision owner |
|---|---|---|
| `protection_rate_pct` | Premium = eligible booking value × rate | **[BUSINESS]** |
| `benefit_rate_pct` | Benefit = eligible covered amount × rate | **[BUSINESS]** |
| `max_benefit_minor` | Hard cap on benefit | **[BUSINESS]** |
| `min_booking_value_minor` / `max_booking_value_minor` | Eligible booking-value band | **[BUSINESS]** |
| `cancellation_deadline_hours` | How long before departure a covered cancellation may be made | **[BUSINESS]** |
| `purchase_deadline` | Offer available only up to this point relative to booking/departure | **[BUSINESS]** |
| `covered_reasons` | Allow-list of covered cancellation reasons (NOT "all reasons covered") | **[BUSINESS]** |
| `excluded_reasons` | Explicit exclusions | **[BUSINESS]** |
| `covered_passenger_categories` | e.g. adult/child/infant coverage | **[BUSINESS]** |
| `covers_taxes` / `covers_fees` | Whether statutory taxes / convenience fees are in the covered base | **[BUSINESS]** |
| `voluntary_covered` / `involuntary_covered` | Which cancellation types are covered | **[BUSINESS]** |
| `partial_passenger` / `partial_itinerary` | Whether partial coverage is offered (see §4.4 gap) | **[BUSINESS]** |
| `eligible_fare_types` | Refundable / non-refundable fare eligibility | **[BUSINESS]** |
| `currency` | Settlement currency | config |

Default `enabled = FALSE` (`FlightProductConfig.enabled server_default false()` —
**[CONFIRMED]**), so nothing is live until an admin turns it on with funded backing.

### 4.2 Pricing (configurable formula)

```
Protection Fee = Eligible Booking Value × protection_rate_pct
```

Displayed **separately** from the fare and taxes on the review page. The fee is a
`CustomerBookingPayment` charge (demo = `purchase_mode='demo'`, no real money), reusing
idempotency. **[PROPOSED]** **[SUPERSEDED BY R1.2 — the premium is stored as columns on the ZC protection row (`purchase_fee_minor`/`purchase_mode`/`purchase_status`/`fee_provider*`), never a `CustomerBookingPayment`; a second captured payment row would trip `ambiguous_payment` and block all refunds.]**

### 4.3 Benefit (configurable, capped, never exceeds remaining captured)

```
Gross Benefit  = Eligible Covered Amount × benefit_rate_pct
Final Benefit  = MIN(Gross Benefit, max_benefit_minor, Remaining Eligible Refundable Amount)
```

Where, grounded in the confirmed refund model:

- **Eligible Covered Amount** = the cancellation charge the airline/supplier keeps on
  **covered** components for a **covered reason**. In demo this is the `cancellation_charge`
  from `flight_cancellation_policy.quote()` **[CONFIRMED]**; live, it is the supplier's own
  cancellation charge from the adapter **[UNVERIFIED — live adapter path not exercised]**.
- **Remaining Eligible Refundable Amount** = `remaining_refundable_minor(payment)` =
  captured − (`succeeded` + `processing` refund attempts) **[CONFIRMED
  `customer_refund_service.remaining_refundable_minor`]**. This is the hard ceiling the
  refund service re-enforces in `_check_against_payment`, so the benefit can never push
  total refunds (airline refund + ZC benefit, which share the payment row) above the
  captured amount — **this is the structural "no double-count" guarantee.**

The design must also net out, at approval time (`recalculate_benefit`, mirroring
`price_drop_claim_service.recalculate_benefit` **[CONFIRMED]**): supplier refunds already
received, existing `succeeded` refunds, `processing` refunds, and any previously paid ZC
benefit on the same claim. The benefit amount is **always recomputed server-side from
stored data**, never trusted from the caller.

### 4.4 Distinguishing the two money flows (critical)

Two refund attempts are created against the **same** captured payment:

1. **Airline/supplier refund** — `source_type='cancellation'`, anchored on
   `cancellation_ref`, via the existing `initiate_refund`. The customer's normal
   entitlement (taxes refundable, base minus charge, etc.). **[CONFIRMED]**
2. **Zero Cancellation benefit** — `source_type='zero_cancellation_benefit'`, anchored on
   the ZC claim, via a new sibling entry point. The *extra* funded cover. **[PROPOSED]**

Because both carry distinct `source_type` + anchor columns and are separately audited, the
desk and the customer see them as two lines; because both sum against the same payment in
`remaining_refundable_minor`, they can never collectively over-refund. This satisfies both
"clearly distinguish supplier refund from the ZC benefit" and "do not double-count."

### 4.4-note — Partial passenger / itinerary cancellation (**gap to flag**)

The current cancellation flow cancels the **whole booking**:
`customer_cancellation_admin_service.decide(action="approve")` runs
`customer_booking_admin_service.admin_cancel(...)` on the booking as a whole
**[CONFIRMED]**, and per the single-flight booking model each `customer_bookings` row is
one flight. There is **no per-passenger or per-segment cancellation** record today.
Therefore:

- **v1 (recommended):** ZC covers **whole-booking** cancellation, with a *partial benefit*
  (a capped percentage of the covered loss). The refund amount itself can be partial
  (`CustomerCancellationRequest.refund_amount` is explicit and need not equal the total —
  **[CONFIRMED]**).
- **True partial-passenger / partial-itinerary coverage** requires extending the
  cancellation infrastructure (passenger/segment-scoped cancellation + refund
  apportionment). That is **out of scope for this product** and is a **[BUSINESS] +
  engineering dependency**, not something ZC should bolt on privately.

---

## 5. Financial & policy safeguards

Mapped to confirmed mechanisms; "[reuse]" means the guarantee already exists and ZC
inherits it.

1. **Benefit ≤ configured coverage** — `recalculate_benefit` caps by `max_benefit_minor`; claim-table CHECK `benefit_minor <= <covered base>` (mirrors `ck_price_drop_benefit_capped`). **[PROPOSED, pattern CONFIRMED]**
2. **Benefit ≤ remaining captured** — `_check_against_payment` + `remaining_refundable_minor`. **[reuse — CONFIRMED]**
3. **No duplicate claims** — partial-unique "one open claim per protection/cancellation" index (mirrors `uq_price_drop_one_active_claim`). **[PROPOSED, pattern CONFIRMED]**
4. **No duplicate refunds** — one-in-flight partial-unique index on the benefit anchor (mirrors `uq_refund_attempt_one_claim_in_flight`). **[PROPOSED, pattern CONFIRMED]**
5. **No claim after the deadline** — `cancellation_deadline_hours` checked in `validate_claim` against `travel_date`. **[PROPOSED]**
6. **No claim for excluded reasons** — reason validated against `covered_reasons` / `excluded_reasons`. **[PROPOSED]**
7. **No claim on already-cancelled/refunded amount** — `remaining_refundable_minor <= 0` refuses; `validate_claim` checks already-paid sum. **[reuse + PROPOSED]**
8. **No payout before authorised approval** — payout only from `approved`; maker-checker in `authorize_refund`. **[reuse — CONFIRMED]**
9. **No self-approval** — approver ≠ reviewer (claim service) and authoriser ≠ initiator (`authorize_refund` raises `self_approval`). **[reuse — CONFIRMED]**
10. **Demo claims generate no real refund** — demo protection → `demo_confirmed` terminal; `validate_claim` refuses demo payout (mirrors `price_drop_claim_service`). **[PROPOSED, pattern CONFIRMED]**
11. **One payout per covered cancellation** — one-open-claim + one-in-flight indexes + benefit-already-paid cap. **[PROPOSED, pattern CONFIRMED]**
12. **No unauthorised post-purchase policy change** — `terms_version` + coverage snapshot stored immutably on the protection at purchase; benefit computed against the *stored* snapshot, not current config. **[PROPOSED, pattern CONFIRMED (`terms_version` on `CustomerPriceLock`/`CustomerPriceDropProtection`)]**

**Evidence required per covered reason, and the stored record** (all [PROPOSED] columns
unless noted): policy `terms_version` at purchase; coverage snapshot (covered reasons,
cap, deadline, rates); customer acceptance timestamp; the cancellation reason + any
required evidence (claim-evidence JSONB / upload ref); admin review record
(`reviewed_by_user_id`, `reviewed_at`); approval/rejection + reason
(`approved_by_user_id`, `approved_at`, `rejection_reason`); payout reference
(`CustomerRefundAttempt` + `provider_refund_id`); refund status history (refund attempts +
claim status columns); full audit trail (`CustomerAdminAuditLog` rows per action —
**[reuse]**).

**Approval and payout initiation are separate operations** — confirmed by Product B:
`approve_claim` (checker) is a distinct endpoint from `initiate_payout`
(maker → `initiate_benefit_refund`), and the refund itself still needs the checker's
`authorize_refund`. **[CONFIRMED pattern]**

---

## 6. Refund integration decision (the one non-trivial change)

A ZC benefit payout must ride `customer_refund_service`, not a new executor. The claim is
tied to a cancellation, but the benefit is **not** the airline refund, so it must not
reuse the `cancellation` source or share its `cancellation_ref` attempt-numbering.

- **Option A (rejected):** record the benefit as extra amount on the existing
  `source_type='cancellation'` attempts. Rejected — makes the benefit indistinguishable
  from the airline refund and violates "clearly distinguish the two."
- **Option B (rejected):** a second refund executor for benefits. Explicitly forbidden.
- **Option C (recommended):** **mirror Product B's `0107` generalisation.** Migration
  `0112` extends `customer_refund_attempts`:
  - `source_type` CHECK vocabulary → `('cancellation','price_drop_benefit','zero_cancellation_benefit')`.
  - add nullable FK `zero_cancellation_claim_ref` → `customer_zero_cancellation_claims.claim_ref` (`ondelete RESTRICT`).
  - extend `ck_refund_source_valid` so each `source_type` requires exactly its own anchor and NULLs the others.
  - add per-source indexes: `uq_refund_attempt_zc_number (zero_cancellation_claim_ref, attempt_number)` and `uq_refund_attempt_one_zc_in_flight` (partial unique on open status).
  - add a thin sibling `initiate_zero_cancellation_benefit_refund(db, claim_ref, …)` (a near-copy of `initiate_benefit_refund`) that resolves the payment from the claim's booking and reuses **all** downstream machinery (`dispatch_attempt`, `authorize_refund`, reconciliation, `remaining_refundable_minor`, `_check_against_payment`).

**Risk & gate.** Option C touches the audited refund core, so it **requires explicit
sign-off** and a **full re-run of the refund suite** (`test_customer_refunds*` and the
Product B benefit-refund tests) plus new ZC benefit-refund tests. The payment-level guards
already key on `payment_table`+`payment_row_id`, so a cancellation refund, a price-drop
benefit, and a ZC benefit on the *same* payment still cannot collectively over-refund —
but this invariant must be re-asserted by test. This is the single place Product C is not
purely additive-by-new-table. **[PROPOSED — sign-off required]**

> Alternative worth a decision: whether to generalise the two `*_claim_ref` columns into
> one `benefit_claim_ref` + the `source_type` discriminator (less column sprawl) vs. keep a
> dedicated column per product (consistent with the existing shape, simpler CHECKs).
> Default recommendation: **dedicated column**, to match the proven `0107` shape and avoid
> refactoring Product B. **[BUSINESS/ENG decision]**

---

## 7. Database design (additive; migration `0112`, down_revision `0111_pd_notifications`)

Money in **minor-unit integers**; ownership, `FOR UPDATE` concurrency, and server-side
eligibility enforced in the service, mirroring Products A & B. `__table_args__` mirror the
migration so the SQLite test schema enforces the same CHECKs/indexes (the house rule —
**[CONFIRMED convention]**). Do **not** create migrations in this increment.

**New table 1 — `customer_zero_cancellation_protections`** (mirrors
`CustomerPriceDropProtection`): `protection_id` PK, `protection_ref` unique, `customer_id`
FK CASCADE, `booking_ref`, `product` CHECK `IN ('flight','hotel','package')`
**[SUPERSEDED BY R1.5 — v1 is flight-only: `product` fixed `'flight'`, CHECK `(product = 'flight')`]**,
`purchase_mode` CHECK `('demo','live')`, `purchase_fee_minor >= 0`, `currency`,
`purchase_status` CHECK `('pending','active','claimed','expired','cancelled')`,
`max_benefit_minor >= 0`, `protection_rate_pct`/`benefit_rate_pct` snapshot, **coverage
snapshot** (covered/excluded reasons, deadline, covers_taxes/fees — JSONB),
`original_booking_value_minor`, `terms_version`, `idempotency_key`, `purchase_payment_id`
(the premium `CustomerBookingPayment` row), timestamps.
**[SUPERSEDED BY R1.2 — drop `purchase_payment_id`; the premium lives in `fee_provider`/`fee_provider_order_id`/`fee_paid_at` columns on THIS row, not a `CustomerBookingPayment`.]** Partial-unique: one active
protection per booking (`uq_zc_one_active`); unique premium idempotency (`uq_zc_idem`);
CHECK money `>= 0`.

**New table 2 — `customer_zero_cancellation_claims`** (mirrors `CustomerPriceDropClaim`):
`claim_id` PK, `claim_ref` unique, `protection_id` FK RESTRICT, `customer_id` FK CASCADE,
`cancellation_ref` **FK → `customer_cancellation_requests.cancellation_ref`** (the backing
cancellation — this is the ZC-specific link, where Product B instead linked a monitor
run), `status` CHECK `('detected','confirmed','demo_confirmed','pending_review','approved',
'benefit_pending','benefit_processing','benefit_paid','rejected','expired')`,
`cancellation_reason`, `covered_loss_minor >= 0`, `benefit_minor >= 0` with CHECK
`benefit_minor <= covered_loss_minor`, `evidence` JSONB (+ optional evidence upload ref),
`reviewed_by_user_id`/`reviewed_at`, `approved_by_user_id`/`approved_at`,
`rejection_reason`, `refund_initiated_at`, `paid_at`, timestamps. Partial-unique: at most
one **open** claim per protection (`uq_zc_one_active_claim`).

**Decision — evidence & status-history tables.** Product B stored evidence inline
(`comparison_evidence` JSONB) and derived history from refund attempts + status columns,
with **no** separate evidence or status-history tables. **Recommendation: follow Product
B** — inline `evidence` JSONB + claim status columns, deriving history from audit log +
refund attempts — **unless** business requires document uploads (passport, death
certificate, medical note) for certain covered reasons, in which case add a minimal
`customer_zero_cancellation_claim_evidence` table (claim FK, doc type, storage ref,
verification status). **[BUSINESS decision — see §15]**

**`customer_refund_attempts`** — extended, not duplicated (see §6). **No new product config
table** (`FlightProductConfig` row `zero_cancellation`). **No new notification table**
(`CustomerEventNotification`).

---

## 8. Customer API design (additive)

All under existing auth (`get_current_customer`), ownership-scoped, idempotent where they
create. Mirrors `customer_price_drop_protections.py`. Prefix
`/api/customer/zero-cancellation-protections`. **[PROPOSED]**

| Method · Route | Body / params | Response | Auth · RBAC | Validation · idempotency | Tables · service |
|---|---|---|---|---|---|
| `GET /eligibility` | `booking_ref` | `{eligible, reason, quote?}` | customer session | capability available + captured payment + no active ZC | `zero_cancellation_service.is_eligible` |
| `GET /quote` | — | fee, rates, cap, deadline, covered/excluded | customer session | server-authoritative from config | `…_service.quote` |
| `GET /terms` | — | `{terms, version}` | customer session | — | `…_service.terms` + `TERMS_VERSION` |
| `POST ""` | `booking_ref`, `accepted_terms_version`, `idempotency_key?` | protection summary | customer session | explicit terms acceptance required; one-active-per-booking + idem key; premium charge | protections table + `CustomerBookingPayment` |
| `GET ""` | — | my protections | customer session | ownership | protections table |
| `GET /{protection_ref}` | — | one protection | customer session | ownership (404 otherwise) | protections table |
| `POST /{protection_ref}/cancel` | — | protection summary | customer session | only before any claim | protections table |
| **Claim submission** | reuse `POST /api/customer/cancellation-requests` **[CONFIRMED]** + a ZC flag/field, or a thin `POST /api/customer/zero-cancellation-protections/{ref}/claim` that creates the cancellation request and the ZC claim together | claim summary | customer session | covered reason + deadline + evidence; one-open-claim | cancellation table + claims table |
| `GET /claims` / `GET /claims/{ref}` | — | claim status + benefit + payout | customer session | ownership; customer-safe fields only (no provider ids/actors — as `customer_cancellations._refund_view` already does **[CONFIRMED]**) | claims table |

Error handling mirrors the house pattern: a service `*Error(code, message, http_status)`
mapped to `HTTPException(detail={code,message})` (as in `admin_price_drop_claims._claim_http`
**[CONFIRMED]**).

---

## 9. Admin API design (additive)

Mirrors `admin_price_drop_claims.py` and `admin_flight_products.py`. **No new RBAC scope.**
**[PROPOSED]**

| Method · Route | RBAC | Purpose |
|---|---|---|
| `GET /api/admin/flight-products` / `PUT /api/admin/flight-products/zero_cancellation` | `b2c.flight_products.view` / `.manage` | Enable/disable + settings (rates, cap, eligibility band, deadlines, covered/excluded reasons). **Reuses the existing generic endpoint — CONFIRMED.** |
| `GET /api/admin/zero-cancellation-protections` | `b2c.flight_products.view` | Read-only protections desk |
| `GET /api/admin/zero-cancellation-claims` (filter status/customer) | `refund.view` | Claims queue |
| `GET /…/claims/{ref}` (detail + evidence + attempts) | `refund.view` | Claim detail |
| `GET /…/claims/{ref}/history` | `refund.view` | Refund-attempt history |
| `POST /…/claims/{ref}/submit-review` | `refund.execute` | Maker submits for review (validate → `pending_review`) |
| `POST /…/claims/{ref}/approve` | `refund.authorize` | Checker approves (approver ≠ reviewer; recompute benefit) |
| `POST /…/claims/{ref}/reject` (reason mandatory) | `refund.execute` or `refund.authorize` | Reject |
| `POST /…/claims/{ref}/payout` | `refund.execute` | Maker initiates benefit refund → `initiate_zero_cancellation_benefit_refund` |
| (checker release of the benefit refund) | `refund.authorize` | Reuses existing `authorize_refund` on the attempt — **CONFIRMED** |

Every admin write records a `CustomerAdminAuditLog` entry via
`customer_admin_audit_service.record_independently` / `success_hook`, with
`entity_type="customer_zero_cancellation_claim"` — exactly as the price-drop admin router
does. **[CONFIRMED pattern]**

---

## 10. Customer UI requirements

Reuse the existing JackpotsWorld black / metallic-gold / cream design system and the
Product A/B component shape (`frontend/assets/js/flight-price-drop.js`,
`flight-price-hold.js`, `frontend/assets/css/flight-price-drop.css`). **Do not invent a new
visual identity.** **[PROPOSED]**

1. **Offer on booking review / payment** — opt-in card (never preselected), fee, cap, covered reasons, exclusions, deadline, honest demo banner in demo mode.
2. **Coverage summary** + **price breakdown** (fee shown separately from fare/taxes).
3. **Terms & exclusions** panel (server-authoritative copy; one source).
4. **Explicit acceptance** — required, unticked checkbox tied to `terms_version`.
5. **Purchase confirmation**.
6. **My Trips protection status** (reuse `my-bookings.html` / `my-bookings.js`; the Phase-2 detail overlay already renders per-booking panels — **[CONFIRMED]**).
7. **Claim submission** from the existing cancel flow, with reason selection.
8. **Evidence upload** where a covered reason requires it (only if §7 evidence table is adopted).
9. **Claim tracking** + approval/rejection info + **benefit/refund status** (customer-safe fields only).

All honest-demo labelling and auth-gated bootstrap follow the price-drop panel.

---

## 11. Admin UI requirements

On the existing B2C admin portal (`frontend/admin/index.html`;
`frontend/assets/js/admin-b2c-flight-products.js`, `admin-price-drop-claims-panel.js` as
templates). **Reuse RBAC + maker-checker + audit.** **[PROPOSED]**

1. **Product config** (`b2c.flight_products.manage`): enable/disable, protection & benefit rates, cap, eligible booking-value band, deadlines, covered/excluded reasons, covers-taxes/fees toggles, eligible fare types.
2. **Policy version management** (the `terms_version` the customer is shown).
3. **Protections desk** (`b2c.flight_products.view`, read-only).
4. **Claims list + detail + evidence review** (`refund.view`).
5. **Approve / reject** (`refund.authorize` / `refund.execute`) with reason.
6. **Payout initiation** (`refund.execute`) — separate from approval; benefit broken out from the airline refund on the refund desk.
7. **Refund status + reconciliation** (existing refund/reconciliation desks).
8. **Customer communication** (`b2c.communication.send`) + **audit history** (`b2c.audit.view`).

Permissions per action are exactly the codes above — **no new scope**; super-admin
short-circuits; `b2c.*`/`refund.*` are explicit per-user grants (**[CONFIRMED]**: prod
`refund.authorize` is hand-granted to a checker user).

---

## 12. Notification events

Reuse the `CustomerEventNotification` outbox (dedup per `(idempotency_key, channel)`, demo
suppression, `process_outbox`), `CustomerNotification` (in-app, always kept),
`CustomerNotificationPreferences.booking_channels_allowed` (transactional, fail-open), and
`notify_admins`. A new `zero_cancellation_notification_service` mirrors
`price_drop_notification_service`. **No new outbox.** **[PROPOSED, infra CONFIRMED]**

**Customer:** protection purchased · protection activated · claim submitted · claim under
review · claim approved · claim rejected · benefit/refund processing · refund completed ·
refund failed.

**Admin alerts (`notify_admins`):** new claim awaiting review · claim approaching review
deadline (SLA — **[BUSINESS]**) · evidence missing · claim requiring manual intervention
(e.g. `manual_required` provider; price-drop already fires
`notify_admin_refund_manual_intervention` — **[CONFIRMED pattern]**) · refund failure ·
repeated processing failure.

---

## 13. Test strategy

Service + HTTP + admin + route-contract layers, mirroring Product B's coverage; backend on
SQLite (`__table_args__` mirrored), both frontend suites, plus regression. **[PROPOSED]**

- **Eligibility & pricing:** eligible vs ineligible booking; min/max booking-value band; protection-fee math; benefit math; `max_benefit` cap; missing supplier/payment data (no captured payment → ineligible).
- **Purchase:** explicit terms acceptance required; `terms_version` + coverage snapshot recorded; duplicate purchase blocked (one-active index); premium charged; transaction rollback on failure.
- **Cancellation & claims:** covered vs excluded reason; cancellation deadline; partial-benefit on whole-booking cancel (and the partial-passenger **gap** asserted as not-yet-supported); previously cancelled / previously refunded booking; duplicate claim (one-open index); missing evidence.
- **Financial safeguards:** `remaining_refundable_minor` ceiling; **airline refund + ZC benefit on the same payment never over-refund** (the key new invariant); benefit cap; duplicate-payout prevention (one-in-flight index); maker-checker; self-approval prevention (reviewer≠approver, initiator≠authoriser); approval separate from payout; provider-confirmed success; failed-refund handling (`manual_required`, uncertain).
- **Shared systems:** notifications (outbox dedup, demo suppression); RBAC (403/200 on `flight_products.*` and `refund.*`); customer ownership scoping; audit-log rows; demo/live isolation (demo never pays); idempotency (purchase + payout); transaction rollback.
- **Regression (must stay green):** Phase 2–4, Product A, Product B, and the **full refund suite** (because §6 touches the refund core).

---

## 14. Implementation roadmap (not started)

Each increment = backend rules + customer workflow + admin controls + tests + honest
demo/live behaviour; a Phase 2–5 + Product A/B + refund-suite regression run before moving
on. Structure follows the task's suggested sequence, adjusted where source findings justify
(notably: **no monitoring engine** — ZC claims are user-initiated on cancellation, so
Product B's Increment-3 monitoring has no ZC analogue).

| # | Objective | Files likely to change | DB | APIs | UI | Tests | Depends on | Done when |
|---|---|---|---|---|---|---|---|---|
| **1** | **Architecture audit & design (this doc)** | this file | — | — | — | — | Products A/B present | **This document; no code changed.** |
| 2 | DB + product config | migration `0112`; `models_customer.py` (2 tables + refund-attempt extension); `flight_products_service.IMPLEMENTED += zero_cancellation` | 2 new tables + refund-anchor extension (§6) | — | — | migration up/down on disposable PG18; model `__table_args__` parity | 1 | tables + CHECKs/indexes verified up/down |
| 3 | Eligibility & pricing engine | `zero_cancellation_service.py` (settings/capability/quote/terms/is_eligible) | — | `GET eligibility/quote/terms` | — | pure unit + service tests | 2 | server-authoritative quote, demo/live gated |
| 4 | Purchase + terms acceptance | `zero_cancellation_service.create`; customer router; premium via `CustomerBookingPayment` | — | `POST ""`, `GET ""/{ref}`, `cancel` | review-page offer card | idempotent purchase, duplicate/terms tests | 3 | protection recorded, demo/live, idempotent |
| 5 | Claim lifecycle | `zero_cancellation_claim_service.py`; link to `CustomerCancellationRequest` | — | claim create/list/get | claim submission + tracking | validate/submit/approve/reject, state machine | 4, base cancellation flow | claim transitions enforced server-side |
| 6 | Admin review & approval | `admin_zero_cancellation_claims.py`; audit hooks | — | submit-review/approve/reject | admin claims desk | maker-checker, self-approval, RBAC 403/200 | 5 | approval ≠ payout; audited |
| 7 | Refund integration (§6) | `customer_refund_service.initiate_zero_cancellation_benefit_refund`; refund-attempt `source_type`/anchor | refund-anchor extension (if not in Inc 2) | payout + authorize | benefit vs airline-refund breakout | **full refund-suite re-run** + ZC benefit tests | 6 | benefit paid via maker-checker, no double-count |
| 8 | Notifications | `zero_cancellation_notification_service.py` | — | — | status copy | outbox dedup, demo suppression | 5–7 | events enqueue idempotently |
| 9 | Customer + admin UI completion | `flight-zero-cancellation.js`/`.css`; `my-bookings.js`; admin panel | — | — | all §10/§11 touchpoints | frontend suites | 3–8 | design-system consistent, honest demo |
| 10 | End-to-end verification & regression | tests only | — | — | — | Phase 2–5 + A + B + refunds | 2–9 | all suites green; report |

**Do not begin any implementation increment now.**

---

## 15. Risks & unresolved policy decisions

**[BUSINESS] — must be approved before build (no values invented):** final protection-fee
%, final benefit %, maximum benefit amount, the exact "eligible booking value" base (fare
only vs fare+taxes+fees), covered cancellation reasons, excluded reasons, cancellation
deadline, purchase deadline, required supporting evidence per reason, whether partial
passenger/itinerary coverage is offered (see §4.4 gap), whether supplier cancellation
charges are the covered base, whether taxes & convenience fees are covered, claim
submission deadline, claim review SLA, refund settlement timeline, and whether the product
is funded as cash (via the existing refund maker-checker — default assumed) or as travel
credit (would need a new credit ledger — **not** in this design).

**Engineering / sign-off risks:**

1. **Refund-core extension (§6)** — the one non-additive change; needs explicit sign-off and a full refund-suite re-run.
2. **Partial-passenger/itinerary cancellation is unsupported today** (§4.4) — true partial coverage needs the cancellation infra extended first.
3. **Live supplier cancellation charges [UNVERIFIED]** — `flight_cancellation_policy` is demo-only and "never runs for a live booking"; the live covered-loss base depends on the supplier adapter (TBO/Duffel) path, which is not exercised. In demo, no premium is charged and no real benefit is paid.
4. **Funded cover** — the benefit is real money the business must fund; the payout path is gated by `capability.mode == 'live'`.
5. **No scheduler** — ZC needs none (claims are user-initiated), but the deadline-SLA admin alert would ride an external cron if wanted, like Product B's monitoring trigger.
6. **Admin/customer surfaces** to be click-through-verified once the authenticated stack is stood up (same limitation Products A & B carry).
7. **Workspace split (this increment)** — the deliverable could not be written into `flights-audit-ui-330cac` (harness blocks cross-worktree writes); it lives in `zero-cancellation-audit-7f440b`. Implementation Increment 2 should run **in `flights-audit-ui-330cac`** so it builds on the real Product A/B code, and this doc should be copied there first.

---

## 16. Deliverable summary & stop condition

This is the Increment-1 architecture-and-design deliverable. **Confirmed existing
functionality**, **proposed new functionality**, **unverified functionality**, and
**decisions awaiting business approval** are tagged inline throughout (§legend).

**No code, migration, service, router, UI or database change was made in any worktree.**
Nothing was committed, pushed, merged or deployed. Implementation Increment 2 has not
begun. Stop and wait for review and approval.

---

# Revision R1 (2026-11-28) — design hardening before Increment 2

**Design-only.** No code, migration `0112`, service, model, router, UI or test was
written or changed. This revision re-verified every claim below against the **actual**
source on `claude/flights-audit-ui-330cac` @ `940088c` and resolves the open design
questions the review raised. Where §1–§16 above now conflict with a finding here, **the
R1 section wins**; the three most important inline contradictions are tagged
`[SUPERSEDED BY R1 …]` at their original location.

The agreed, unchanged requirements are honoured throughout: (1) partial financial benefit,
(2) percentage-based protection pricing, (3) mandatory admin approval for every claim
before payout, (4) v1 is **whole-booking** cancellation only, (5) **flight-only** scope.

## R1.0 Summary of changes, decisions and corrections

| # | Area | What §1–§16 said | R1 decision | Status |
|---|---|---|---|---|
| 1 | **Premium collection** | "premium is a `CustomerBookingPayment` charge", protection carries `purchase_payment_id` → the premium payment row (§3.1.4, §4.2, §7) | **CORRECTION.** The premium is **columns on the ZC protection row** (`purchase_fee_minor`, `purchase_mode`, `purchase_status`, `fee_provider*`, `fee_paid_at`, `idempotency_key`), exactly as Products A & B do. **No** `CustomerBookingPayment` premium row; **no** `purchase_payment_id`. See §R1.2. | [CONFIRMED against source] |
| 2 | **Refund sequencing** | benefit ≤ `remaining_refundable_minor` "can never over-refund" (§4.3, §5.2) | **REFINED.** True for over-refund, but it does **not** reserve the airline refund (a `pending` attempt isn't counted; the one-in-flight index is per-anchor, not per-payment). Add a service-level **reservation** guard so the benefit can't starve the airline refund. See §R1.1. | [PROPOSED — service layer, no migration] |
| 3 | **Claim API** | two alternatives left open (§8 "Claim submission") | **DECISION.** One definitive endpoint: `POST …/zero-cancellation-protections/{ref}/claim`, which finds-or-creates the backing cancellation and the claim in one transaction. See §R1.3. | [PROPOSED] |
| 4 | **Approval vs payout** | described but not fully separated (§5.8–§5.9, §9) | **CONFIRMED + specified** as two independent maker-checker gates with actor separation. See §R1.4. | [CONFIRMED pattern] |
| 5 | **DB scope** | protection `product CHECK IN ('flight','hotel','package')` (§7) | **CORRECTION.** v1 is flight-only: `product` fixed to `'flight'`, `CHECK (product = 'flight')`. See §R1.5. | [PROPOSED] |
| 6 | **Operational policies** | scattered / implicit | **ADDED** explicit handling for 10 named cases. See §R1.6. | [PROPOSED / BUSINESS] |

**Source re-verification (file · symbol), all [CONFIRMED] on `940088c`:**

- `services/customer_refund_service.py`: `COMMITTED = (SUCCEEDED, PROCESSING)`; `remaining_refundable_minor = captured − Σ(succeeded+processing)` — **`pending` is NOT counted**; `_lock_payment` = `SELECT … FOR UPDATE`; `_check_against_payment` runs at **both** initiate and dispatch; `initiate_benefit_refund` is the Product-B sibling of `initiate_refund`; `authorize_refund` blocks `self_approval`.
- `models_customer.py`: `CustomerRefundAttempt` — `source_type` **CHECK `IN ('cancellation','price_drop_benefit')`** (`ck_refund_source_type`), `ck_refund_source_valid`, FK `cancellation_ref`/`price_drop_claim_ref` (RESTRICT), in-flight indexes `uq_refund_attempt_one_in_flight` (per `cancellation_ref`) and `uq_refund_attempt_one_claim_in_flight` (per `price_drop_claim_ref`) — **per-anchor, not per-payment**. `CustomerBookingPayment` — a generic payment-attempt row with **no "premium/fee" discriminator**. `CustomerCancellationRequest` — polymorphic `product`+`booking_ref`, nullable `refund_amount` (may be a partial refund), **no `decided_by`**. `CustomerPriceLock` — fee on the row (`fee_minor/fee_mode/fee_status∈{pending,captured,credited,forfeited,refunded}/fee_provider/fee_paid_at`). `CustomerPriceDropProtection` — fee on the row (`purchase_fee_minor/purchase_mode/purchase_status`), `product CHECK IN ('flight','hotel','package')`, **no payment-row FK**. `CustomerPriceDropClaim` — `reviewed_by/approved_by` columns, one-open-claim partial index, `benefit_minor <= drop_amount_minor` CHECK.
- `services/customer_refund_service.py::_resolve_payment` — **requires exactly one CAPTURED `CustomerBookingPayment` per booking**; a second captured row raises `ambiguous_payment` (409) and **blocks every refund on that booking**. This is why the premium must not be a second payment row (item 1).
- `services/flight_products_service.py`: `PRODUCTS` contains `zero_cancellation`; `IMPLEMENTED = {price_lock, price_drop}` (ZC absent); `mode()` live only off a non-DEMO supplier.
- `services/price_drop_claim_service.py`: `submit_for_review` (`refund.execute`) → `approve_claim` (`refund.authorize`, approver≠reviewer) → `initiate_payout` (`refund.execute`); `recalculate_benefit` nets `succeeded+processing` (not `pending`).
- `services/customer_cancellation_admin_service.py`: `create_request` refuses a second open request (`requested/approved/refund_processing`); `decide('approve')` runs whole-booking `admin_cancel` and sets `refund_amount`.
- `auth/rbac.py`: `refund.{view,execute,authorize,reconcile}`, `b2c.refunds.*`, `b2c.flight_products.{view,manage}`, `b2c.audit.view`, `b2c.communication.send` — all exist; `b2c.*`/`refund.*` carried by no role by default (per-user grant).

---

## R1.1 Refund sequencing & financial protection (reserving the airline entitlement)

**The shared ceiling (confirmed).** Both the airline/supplier refund
(`source_type='cancellation'`) and the ZC benefit (`source_type='zero_cancellation_benefit'`)
are `CustomerRefundAttempt` rows against the **same** captured `CustomerBookingPayment`.
`remaining_refundable_minor(payment) = captured − Σ(succeeded+processing across ALL
attempts on that payment)`, read under `SELECT … FOR UPDATE` and re-checked by
`_check_against_payment` at **initiate and again at dispatch**. Therefore the **sum** of
airline refund + ZC benefit can **never exceed the captured amount** — the over-refund
guarantee already holds for free, across sources, because the guard keys on
`payment_table`+`payment_row_id`, not on the source. **[CONFIRMED]**

**The gap this revision closes.** That guarantee prevents *over*-refunding but does **not**
prevent the ZC benefit from **starving** the airline refund, because:

1. A `pending` attempt (awaiting the checker) is **not** counted in
   `remaining_refundable_minor` — only `succeeded`/`processing` are. So a reserved-but-not-yet-dispatched
   airline refund does not hold its money. **[CONFIRMED]**
2. The one-in-flight unique index is **per anchor** (`uq_refund_attempt_one_in_flight`
   keyed on `cancellation_ref`; `uq_refund_attempt_one_claim_in_flight` on
   `price_drop_claim_ref`), **not per payment** — so an airline refund and a ZC benefit can
   each be in flight on the same payment simultaneously. **[CONFIRMED]**

Consequence: if the ZC benefit is dispatched **first** and consumes the remaining balance,
a later airline refund attempt fails cleanly at `_check_against_payment` (`exceeds_remaining`).
Money is never double-paid, but the airline refund could be *blocked* — the customer's
primary entitlement must come first.

**Decision — reserve the airline entitlement before the benefit (smallest safe additive
change, service layer only, NO migration):**

- **R1.1-a — Sequencing precondition.** A ZC benefit payout
  (`initiate_zero_cancellation_benefit_refund`) may be initiated only when the backing
  `CustomerCancellationRequest` has its **`refund_amount` set** (i.e. the airline refund has
  been *decided* by the cancellation desk). An unset `refund_amount` → refuse
  (`airline_refund_undecided`, 409). This guarantees the airline's slice is a known figure
  before any benefit money moves. **[PROPOSED]**
- **R1.1-b — Reserved ceiling.** Compute the benefit ceiling, under the same
  `_lock_payment` `FOR UPDATE` on the shared payment, as:

  ```
  airline_committed   = Σ(succeeded+processing) on attempts with this cancellation_ref
  airline_outstanding = max(cancellation.refund_amount_minor − airline_committed, 0)   # the RESERVED slice
  zc_headroom         = remaining_refundable_minor(payment) − airline_outstanding
  Final Benefit       = MIN(Gross Benefit, max_benefit_minor, Covered Loss, zc_headroom)
  ```

  `airline_outstanding` reserves the airline refund's **not-yet-committed** entitlement
  (including a `pending`/decided-but-unsent airline attempt) so the benefit can only consume
  headroom the airline does not need. This makes the benefit calculation account for
  **succeeded, processing *and* reserved** refund attempts, which the requirement asks for
  and which Product B's `recalculate_benefit` (succeeded+processing only) does **not** do on
  its own. **[PROPOSED]**
- **R1.1-c — Transaction-safety & idempotency (reuse, confirmed).** The computation and the
  attempt insert happen inside `initiate_zero_cancellation_benefit_refund` while the payment
  row is locked `FOR UPDATE`; the per-claim `uq_refund_attempt_one_zc_in_flight` partial
  index + the persisted idempotency key (`rfnd-zc-{claim_ref}-{row}-{n}`) make a
  double-submit resolve to the existing attempt, exactly as `initiate_benefit_refund` does
  today. No new concurrency primitive is introduced. **[reuse — CONFIRMED]**

**Why this is the smallest change.** It adds **no** schema and **no** new refund executor —
only (i) a precondition check and (ii) a ceiling arithmetic refinement inside the ZC sibling
initiator, plus the §6 additive anchor columns that Product C needs anyway. The airline
refund path is untouched.

---

## R1.2 Protection premium (fee) collection architecture

**Verified model reality (this corrects §3.1.4, §4.2 and §7).** Neither Product A nor
Product B charges its premium as a `CustomerBookingPayment`. The only two
`CustomerBookingPayment(...)` constructions in the codebase are the **fare** booking flow
(`services/customer_booking_service.py`). Instead the fee is **columns on the product's own
row**: `CustomerPriceLock.{fee_minor,fee_mode,fee_status,fee_provider,fee_provider_order_id,fee_paid_at,idempotency_key}`
and `CustomerPriceDropProtection.{purchase_fee_minor,purchase_mode,purchase_status,currency,idempotency_key}`.
**[CONFIRMED]**

**Why a separate `CustomerBookingPayment` premium row is forbidden.** `_resolve_payment`
(and `_resolve_payment_for_claim`) require **exactly one** captured `CustomerBookingPayment`
per booking and raise `ambiguous_payment` (409) otherwise — which would block **every**
refund on that booking, including the airline refund and the ZC benefit. A premium as a
second captured payment row would therefore break the very refund path the benefit depends
on. **[CONFIRMED]** The earlier `purchase_payment_id` idea is withdrawn.

**Decision — ZC premium is columns on `customer_zero_cancellation_protections`:**
`purchase_fee_minor` (minor units, server-computed = eligible value × `protection_rate_pct`),
`purchase_mode CHECK IN ('demo','live')`, `purchase_status CHECK IN
('pending','active','claimed','expired','cancelled')`, `currency`, `fee_provider`,
`fee_provider_order_id`, `fee_paid_at`, `idempotency_key`, `terms_version`. **[PROPOSED,
pattern CONFIRMED]**

- **Separate from the fare?** Yes — conceptually and in storage it is a distinct charge on
  its own row, **displayed separately** on the review page, and it is **not** part of
  `CustomerBooking.total_amount` or any `CustomerBookingPayment`. **[PROPOSED]**
- **Separately identified & reconciled?** By `protection_ref` + its own
  `fee_provider`/`fee_provider_order_id`/`provider id`, independent of the fare payment's
  provider ids. The fare payment and the premium reconcile on **different** provider
  records; the ZC premium is **not** visible to `customer_refund_service`
  (which only sees `CustomerBookingPayment` rows). **[PROPOSED]**
- **Duplicate premium prevented?** `uq_zc_idem` (unique `customer_id`+`idempotency_key`) and
  `uq_zc_one_active` (one `pending`/`active` protection per booking) — the same two guards
  Products A & B use. A retried purchase resolves to the existing protection. **[PROPOSED,
  pattern CONFIRMED]**
- **Live vs demo capture.** Demo: `purchase_status='active'`, no money (mirrors Price Drop).
  Live: `purchase_status='pending'` until the fee is captured, then `'active'`. **Honest
  gap:** *neither Product A nor Product B actually implements the live fee-capture step* —
  both leave the fee `pending`/row-`pending` in live with no demonstrated capture path. ZC
  live premium capture is therefore **[UNVERIFIED — not built in the templates either]** and
  must be designed/funded as part of going live, not assumed. **[CONFIRMED gap]**
- **Booking failure *after* premium collection.** The premium is bound to `booking_ref`.
  If the booking is later voided/failed, the protection is moved to `cancelled` and the
  premium must be returned (see premium-refund gap below). The cover never attaches to a
  booking that did not complete. **[PROPOSED / BUSINESS]**
- **Premium collection failure.** The protection stays `pending` and **never becomes
  `active`**; no cover exists and no claim can be filed (`validate_claim` requires
  `active`/`claimed`, mirroring Product B). **[PROPOSED, pattern CONFIRMED]**
- **Premium refund rules & an honest gap.** Default **[BUSINESS]**: the premium is
  **non-refundable once cover has begun** and on normal expiry (as Price Drop states),
  **refundable only on a platform fault** (as Price Lock states). **Gap:** a premium refund
  **cannot** ride `CustomerRefundAttempt`, because that mechanism only refunds
  `CustomerBookingPayment` rows and the premium is not one. A real premium refund would be a
  reversal on the premium's **own** provider charge — a path **neither A nor B has built**
  (Price Lock's "refunded through the existing refund process" is **[UNVERIFIED]** for a fee
  that is not a `CustomerBookingPayment`). v1 should treat premium refunds as a manual,
  audited operator action until a fee-charge/refund path is designed. **[CONFIRMED gap]**

---

## R1.3 Definitive customer cancellation & claim workflow (one design, not alternatives)

**Decision — a single dedicated endpoint, no flag on the generic cancellation route:**

```
POST /api/customer/zero-cancellation-protections/{protection_ref}/claim
body: { cancellation_reason, evidence?, idempotency_key? }
```

In **one transaction** this:

1. Loads the owned, `active` protection (404/409 otherwise).
2. **Finds-or-creates** the backing `CustomerCancellationRequest` by calling the existing
   `customer_cancellation_admin_service.create_request(db, customer, booking_ref, reason)`
   — reusing its one-open-request guard (`requested/approved/refund_processing`) verbatim,
   so a cancellation the customer already filed is **reused**, not duplicated. **[CONFIRMED
   reuse]**
3. Creates the `customer_zero_cancellation_claims` row linked by
   `cancellation_ref` (FK RESTRICT), validating covered reason + deadline + evidence.

**Rejected alternative:** adding a `zero_cancellation` flag to
`POST /api/customer/cancellation-requests`. Rejected because it couples the generic
cancellation endpoint (used by every product) to ZC, and splits claim validation across two
routers. The dedicated endpoint keeps ZC self-contained while still routing the airline
refund through the one existing cancellation flow. **[DECISION]**

**Required invariants (how each is met):**

- **Normal cancellation is never blocked by an ineligible ZC claim.** The cancellation
  request and the airline refund run through the existing flow **independently**; claim
  creation failing (ineligible reason, past deadline, missing evidence) raises a ZC error but
  the caller may still cancel via `POST /cancellation-requests` directly. An ineligible or
  rejected claim **never** cancels, reverses or blocks the cancellation or the airline
  refund — they are separate rows with no back-reference from cancellation → claim.
  **[PROPOSED]**
- **Records cannot become inconsistent.** The claim's `cancellation_ref` is an FK
  (`ondelete RESTRICT`) to a row that must already exist (created in the same txn, step 2).
  If claim creation fails, the transaction rolls back; a cancellation request that
  **pre-existed** the call is left intact (it was committed by the customer earlier), and one
  **created** in this call is rolled back with the claim — so there is never a dangling claim
  nor a half-made pair. **[PROPOSED]**
- **Duplicate submissions are idempotent.** `uq_zc_one_active_claim` (one open claim per
  protection) + optional `idempotency_key`; a repeat resolves to the existing claim, exactly
  as Product B's claim create does. **[PROPOSED, pattern CONFIRMED]**
- **Admin claim review is separate from the airline refund decision.** The cancellation
  desk's `decide('approve', refund_amount=…)` (the **airline** refund decision) and the ZC
  claim's `submit_for_review`/`approve_claim` (the **benefit** decision) are distinct actions
  on distinct rows, with distinct permissions (desk vs `refund.*`). One can be approved and
  the other rejected without contradiction. **[CONFIRMED separation]**

---

## R1.4 Admin approval, payout initiation & refund authorization (actor separation)

Three **distinct, separately-permissioned** operations, confirmed against
`price_drop_claim_service` + `customer_refund_service`:

| Step | Operation | Permission | Actor-separation rule |
|---|---|---|---|
| 1. Claim approval — maker | `submit_for_review` (claim → `pending_review`) | `refund.execute` | records `reviewed_by_user_id` |
| 1. Claim approval — checker | `approve_claim` (claim → `approved`; benefit recomputed per §R1.1-b) | `refund.authorize` | **approver ≠ reviewer** → `self_approval` (403) |
| 2. Payout initiation — maker | `initiate_zero_cancellation_benefit_refund` (creates `pending` refund attempt) | `refund.execute` | records `initiated_by_user_id` |
| 3. Refund authorization — checker | `authorize_refund` (releases the attempt to the provider) | `refund.authorize` | **authoriser ≠ initiator** → `self_approval` (403) |

So there are **two independent maker-checker gates** — one on the *claim decision*, one on
the *money movement* — each enforcing a different-person rule, and payout can never begin
from anything but an `approved` claim. Rejection requires `refund.execute` **or**
`refund.authorize` and a mandatory reason. No new RBAC scope; `refund.*` are per-user grants
carried by no role by default (prod grants `refund.authorize` to a named checker — memory
[[refund-prod-permission-grants]]). **[CONFIRMED pattern]**

---

## R1.5 Flight-only database scope (v1)

Product C v1 is **flight-only**. This **narrows** the Product-B precedent (which allows
`product IN ('flight','hotel','package')`):

- `customer_zero_cancellation_protections.product`: `server_default 'flight'`, **CHECK
  `(product = 'flight')`** (not the 3-value IN). No hotel/package rows can be created.
- `customer_zero_cancellation_claims`: inherits flight scope through the protection FK; no
  product column of its own.
- The service rejects any non-flight `booking_ref` at eligibility time. No hotel/package
  coverage, columns, routers or UI are introduced in Product C. A later version may widen the
  CHECK additively (a cheap migration) if the business decides to extend. **[PROPOSED]**

---

## R1.6 Operational policies (explicit handling)

All mechanisms below are **[PROPOSED]** unless tagged; commercial figures remain **[BUSINESS]**.

1. **Failed booking after premium collection** — protection → `cancelled`; cover never
   attaches; premium returned per the premium-refund rule (§R1.2, manual/audited in v1). A
   claim cannot be filed against a non-completed booking (no captured fare payment →
   `no_captured_payment`). **[CONFIRMED guard + PROPOSED policy]**
2. **Failed premium payment** — protection stays `pending`, never `active`; no cover, no
   claim (`validate_claim` requires active/claimed). **[PROPOSED, pattern CONFIRMED]**
3. **Duplicate purchase** — blocked by `uq_zc_idem` + `uq_zc_one_active`; a repeat returns
   the existing protection. **[PROPOSED, pattern CONFIRMED]**
4. **Protection expiry** — a protection past its coverage window reads as `expired`
   (derived-expiry sweep, like Price Lock/Price Drop); premium non-refundable on expiry by
   default. No claim may be filed after expiry. **[PROPOSED, pattern CONFIRMED]**
5. **Cancellation-request withdrawal** — if the customer withdraws the backing cancellation
   before the airline refund is decided, any `detected`/`pending_review` ZC claim is moved to
   `expired`/`cancelled` and no benefit is paid; because benefit payout requires
   `refund_amount` set (§R1.1-a), a withdrawn (undecided) cancellation cannot trigger a
   payout. **[PROPOSED]**
6. **Rejected claim & resubmission** — a `rejected` claim frees the one-open-claim index, so
   the customer may resubmit with corrected reason/evidence while the protection is still
   `active` and before the deadline; each submission is a new claim row with its own audit.
   Repeated frivolous resubmission is an admin/SLA concern. **[PROPOSED]**
7. **Evidence security & retention** — evidence stored as `evidence` JSONB on the claim;
   where a covered reason needs documents (medical note, death certificate), add the minimal
   `customer_zero_cancellation_claim_evidence` table (claim FK, doc type, storage ref,
   verification status) — documents held in the existing customer-document store, access
   gated to `refund.view`, retained per the data-retention policy and purged on the schedule
   the business sets. Customer-safe claim views **never** expose provider ids, actor ids or
   raw evidence (as `customer_cancellations._refund_view` already enforces). **[PROPOSED /
   BUSINESS]**
8. **Currency rounding** — all money in **minor-unit integers** end-to-end (`to_minor`/
   `from_minor`), the house rule; the benefit is floored to whole minor units and capped so
   rounding can only ever reduce, never inflate, a payout. Single settlement `currency` per
   protection snapshot; no cross-currency conversion in v1. **[PROPOSED, convention CONFIRMED]**
9. **Missing supplier cancellation information** — in demo the covered loss is the
   `flight_cancellation_policy.quote()` charge. If, live, the supplier cancellation charge
   cannot be determined, the claim is held in `pending_review` and an admin alert fires
   (`notify_admins`); the benefit is **not** auto-computed from an unknown base — an operator
   must supply/confirm the covered loss before approval. Never guess the covered base.
   **[PROPOSED]**
10. **Business funding & reconciliation** — the benefit is real money the business funds;
    payout is gated by `capability.mode == 'live'` and rides the audited
    `CustomerRefundAttempt` pipeline, so every ZC benefit is already reconcilable through the
    existing refund reconciliation surface (no new reconciliation system). The **premium**
    income reconciles separately on its own provider record (§R1.2). A funding/float ledger,
    if the business wants one, is **out of scope** for Product C. **[BUSINESS]**

---

## R1.7 Unresolved questions carried forward

- **[BUSINESS]** all commercial values (§4.1, §15) remain pending approval: protection %,
  benefit %, max benefit, eligible-value base, covered/excluded reasons, deadlines, evidence
  per reason, claim SLA, settlement timeline.
- **[UNVERIFIED]** live premium capture (not built in A or B) and live supplier
  cancellation-charge base (`flight_cancellation_policy` is demo-only) — both must be
  designed/exercised before go-live; in demo nothing real moves.
- **[CONFIRMED gap]** premium **refund** has no `CustomerRefundAttempt` path (premium is not
  a `CustomerBookingPayment`); v1 handles it as a manual, audited operator reversal until a
  fee-charge/refund path is designed.
- **[DECISION PENDING]** separate evidence table vs inline `evidence` JSONB (§7, §R1.6-7) —
  depends on whether document uploads are required for any covered reason.
- **[SIGN-OFF]** the §6 refund-core extension (new `source_type` + `zero_cancellation_claim_ref`
  column + indexes in migration `0112`) still needs explicit approval and a full refund-suite
  re-run before Increment 2 builds it.

---

## R1.8 Refund reservation concurrency guarantees

Documentation-only. The claims below were re-verified against the **actual** refund
initiation and dispatch paths in `backend/app/services/customer_refund_service.py` and
`backend/app/services/customer_cancellation_admin_service.py` on
`claude/flights-audit-ui-330cac` @ `940088c`. This section states the six required
guarantees, the exact source evidence for each, and — per property — whether the **existing**
`_lock_payment` / `_check_against_payment` / `dispatch_attempt` logic already provides it or
an **additive** change is required. No code is changed here.

### R1.8.1 The two refund flows and the one lock (source map)

- **Airline/supplier refund** — maker `initiate_refund` → checker `authorize_refund` →
  `dispatch_attempt`. Anchored on `cancellation_ref`. **[CONFIRMED]**
- **ZC benefit refund** — maker `initiate_zero_cancellation_benefit_refund` (**[PROPOSED]**,
  a near-copy of the Product-B `initiate_benefit_refund`) → checker `authorize_refund` →
  `dispatch_attempt`. Anchored on `zero_cancellation_claim_ref`.
- **The lock.** `_lock_payment(db, ctx)` does `select(model).where(pk == ctx.row_id).with_for_update()`
  and re-reads `captured_minor` from the **locked** row. `initiate_refund`,
  `initiate_benefit_refund`, `dispatch_attempt`, `record_manual_refund` and
  `_finalise_*success` all acquire it. **[CONFIRMED]**
- **The ceiling.** `remaining_refundable_minor = ctx.captured_minor − _sum_minor(COMMITTED)`
  where `COMMITTED = (SUCCEEDED, PROCESSING)`; `_sum_minor` sums **all** attempts on the
  payment keyed by `payment_table`+`payment_row_id`, regardless of `source_type`.
  `_check_against_payment` enforces `amount ≤ remaining_refundable_minor` and runs **twice** —
  at initiate (under the lock) and again inside `dispatch_attempt` (under the lock, with
  `exclude_id=self`). **[CONFIRMED]**

### R1.8.2 The six required properties — evidence and verdict

**Property 1 — both flows serialize against the same captured-payment row lock.**
`_resolve_payment(cancellation)` and `_resolve_payment_for_claim(claim)` each resolve to the
booking's **single CAPTURED `CustomerBookingPayment`** (both raise `ambiguous_payment` on a
second captured row), so both flows resolve the **same** `ctx.row_id` and both call
`_lock_payment` on it — Postgres `SELECT … FOR UPDATE` serialises them: the second initiate
blocks until the first commits. **Verdict: GUARANTEED by existing logic** for airline +
Product-B; ZC inherits it **only if** the proposed `initiate_zero_cancellation_benefit_refund`
and the ZC branch of `dispatch_attempt` call `_lock_payment` on the claim-resolved payment
exactly as the siblings do (a copy obligation, not new infra). **[CONFIRMED pattern]**

**Property 2 — the airline refund entitlement is finalized before ZC payout initiation.**
No ordering exists today (there is no ZC code). The airline target lives in
`CustomerCancellationRequest.refund_amount`, set on the `approve` transition of
`customer_cancellation_admin_service.decide` (line ~219–220) and nowhere counted until a
`CustomerRefundAttempt` for it reaches succeeded/processing. **Verdict: ADDITIVE.** Enforce
(R1.1-a) in the ZC initiator: refuse `initiate_zero_cancellation_benefit_refund` unless the
backing cancellation has `refund_amount` set (→ `airline_refund_undecided`, 409). "Finalized"
here means **decided** (amount set by the desk), which is the figure the reservation protects.
**[PROPOSED]**

**Property 3 — the reserved airline amount stays protected while ZC attempts are pending,
processing or being retried.** Because `remaining_refundable_minor` counts only
succeeded/processing, a ZC attempt that is still `pending` does **not** reduce the balance,
so the airline refund always retains first access to its slice; once the ZC attempt reaches
`processing` it counts for everyone. A **retry** after a clean failure is a *new* attempt
with a new idempotency key (`attempt_number`+1), so it re-enters `initiate → _check` and the
reservation is re-derived each time. **Verdict: GUARANTEED for the pending/processing
*counting*, but the *reservation* (airline slice carved out of ZC headroom) is ADDITIVE** —
it exists only if R1.1-b arithmetic (`zc_headroom = remaining_refundable − airline_outstanding`)
is computed in the ZC initiator **and** re-checked at ZC dispatch (Property 4). Without
Property 4 the reservation can lapse between ZC-approve and ZC-dispatch. **[PROPOSED]**

**Property 4 — ZC dispatch revalidates its reserved headroom before provider dispatch, in
addition to the generic ceiling.** `dispatch_attempt` currently re-runs only
`_check_against_payment` (the generic `captured − Σ(succeeded+processing)` ceiling); it does
**not** subtract the airline's outstanding entitlement. **Verdict: ADDITIVE.** The ZC branch
of `dispatch_attempt` (or a ZC-specific pre-dispatch guard) must, under `_lock_payment`,
recompute `airline_outstanding = max(cancellation.refund_amount_minor −
Σ(succeeded+processing on the airline cancellation_ref), 0)` and fail closed
(`zc_headroom_exhausted`, leaving the attempt `failed`, nothing sent) if
`attempt.amount_minor > remaining_refundable_minor − airline_outstanding`. This is the
fail-closed backstop that makes Property 3 and Property 5 hold even under a late change.
**[PROPOSED]**

**Property 5 — a change to the cancellation refund amount after ZC approval or payout
initiation must not silently invalidate the reservation.** Two mutation paths exist:

- **Desk path (`decide`)** — sets `refund_amount` **only** on `approve` (`requested →
  approved`); there is no transition that re-approves an already-`approved` request
  (`_TRANSITIONS` has only `approve`/`reject` from `requested`), so via the desk the airline
  target is **effectively immutable after approval**. **[CONFIRMED safe]**
- **Refund-form path (`initiate_refund(target_minor=…)`)** — sets `c.refund_amount` but is
  guarded by `target_locked`, which only fires once `_cancellation_committed_minor > 0` (an
  airline attempt already succeeded/processing). **Gap:** while the airline refund is
  *approved but not yet dispatched* (committed = 0), the target can still be **raised**, which
  would shrink the headroom the ZC payout reserved — a silent invalidation. **[CONFIRMED gap]**

**Decision (to define):** **prohibit raising** `cancellation.refund_amount` while a ZC claim
on that cancellation is `approved` or has a ZC benefit attempt `pending`/`processing`
(add the guard to the `target_minor` change path, raising `reservation_locked`); **lowering**
is permitted but must trigger ZC benefit recalculation. Regardless of the guard, the
Property-4 pre-dispatch re-check is the authoritative fail-closed guarantee: even if an amount
change slips through, the ZC attempt fails cleanly at dispatch rather than over-committing.
**Verdict: ADDITIVE** (new guard + Property-4 re-check). **[PROPOSED]**

**Property 6 — identify, per mechanism, confirmed vs additive.** See the table in R1.8.4.

### R1.8.3 Concurrency test scenarios (to be written in Increment 2, not now)

All run on SQLite with the mirrored `__table_args__` (and a Postgres pass for the
`FOR UPDATE` semantics the house rule requires). Each asserts money conservation
(airline + ZC ≤ captured) **and** airline priority (airline never starved of its decided
entitlement).

1. **Airline refund initiated first, then ZC.** Airline attempt reaches processing; ZC
   initiate sees it counted in `remaining_refundable_minor` and reserves nothing extra against
   it; ZC benefit = `MIN(…, remaining − 0)`. Expect: both succeed within captured.
2. **ZC benefit initiated first, then airline.** ZC reserves `airline_outstanding` out of its
   headroom (Property 4); airline initiate then finds its full decided slice available. Expect:
   airline not starved; ZC capped to headroom.
3. **Both initiated concurrently.** The payment-row `FOR UPDATE` serialises them; the loser
   blocks until the winner commits, then recomputes against the updated balance/reservation.
   Expect: no interleaving, no over-refund, deterministic final balance.
4. **ZC refund pending while airline refund is initiated.** ZC `pending` is uncounted, so the
   airline initiate sees full remaining and proceeds; when ZC is later authorised, its
   pre-dispatch re-check (Property 4) re-validates headroom against the now-committed airline
   amount. Expect: airline unaffected; ZC fails closed if headroom gone.
5. **Airline refund processing while ZC refund is dispatched.** The airline `processing`
   amount is counted in `remaining_refundable_minor`; ZC `dispatch_attempt` re-checks under the
   lock and, with Property 4, also re-subtracts `airline_outstanding`. Expect: ZC dispatches
   only within true headroom, else `zc_headroom_exhausted`, nothing sent.
6. **Duplicate concurrent ZC payout attempts.** The per-claim partial-unique
   `uq_refund_attempt_one_zc_in_flight` (status ∈ pending/processing) + the persisted
   idempotency key make the second initiate resolve to the existing attempt (the
   `IntegrityError → winner` path, mirroring `initiate_benefit_refund`). Expect: exactly one
   in-flight ZC attempt; the duplicate returns `("existing")`.

### R1.8.4 Property → mechanism → verdict

| Property | Existing mechanism relied on | Verdict |
|---|---|---|
| 1. Same-payment serialization | `_lock_payment` `FOR UPDATE`; single-captured-payment resolution | **Confirmed** (ZC must copy the `_lock_payment` call) |
| 2. Airline entitlement finalized before ZC payout | `decide` sets `refund_amount`; nothing sequences ZC today | **Additive** (R1.1-a precondition) |
| 3. Reservation protected while ZC pending/processing/retried | `remaining_refundable_minor` counts succeeded+processing only; retry = new attempt | **Confirmed for counting; additive for the reservation** (needs 4) |
| 4. ZC dispatch re-validates reserved headroom | `dispatch_attempt` re-runs only the generic `_check_against_payment` | **Additive** (ZC pre-dispatch headroom re-check, fail-closed) |
| 5. Amount change after ZC approval can't silently invalidate | desk `decide` immutable after approve **[confirmed]**; `initiate_refund(target_minor)` `target_locked` only after commit **[gap]** | **Additive** (raise-prohibition guard + the 4 re-check) |
| 6. Concurrency coverage | one-in-flight indexes + idempotency key + `IntegrityError→winner` | **Confirmed** for duplicate-payout; new ZC tests to be written |

### R1.8.5 Unresolved engineering decisions

> **→ RESOLVED in §R1.9 (2026-11-28).** The five items below were open when R1.8 was
> written; §R1.9 resolves each against re-verified source. They are kept here unchanged to
> preserve the decision history.

1. **Where the ZC pre-dispatch headroom re-check lives** — a ZC branch inside
   `dispatch_attempt` vs a thin guard in `initiate_zero_cancellation_benefit_refund`'s
   dispatch wrapper. Touching `dispatch_attempt` means re-running the full refund suite
   (§6 sign-off). **[SIGN-OFF]**
2. **Raise-prohibition vs safe-recalc on airline-amount change** — prohibit raising the
   airline target while a ZC benefit is approved/in-flight (simpler, stricter) vs allow and
   recompute the ZC benefit (more flexible, more surface). Default recommendation: **prohibit
   raise, permit lower-with-recalc**, with Property-4 as the fail-closed backstop either way.
   **[ENG decision]**
3. **Definition of "finalized"** — is the desk's `approve` (amount set) sufficient, or must
   the airline refund be at least `processing` before ZC payout? Stricter (processing-first)
   fully removes the reservation window but delays the benefit. **[BUSINESS/ENG]**
4. **Lock ordering with the cancellation row** — the ZC initiator reads
   `cancellation.refund_amount`; it must take the cancellation `FOR UPDATE`
   (`_lock_cancellation`) and the payment `FOR UPDATE` in a **fixed order** (cancellation then
   payment, matching `initiate_refund`) to avoid a deadlock between the airline and ZC flows.
   **[ENG decision]**
5. **No new concurrency primitive** — all of the above reuse the existing `FOR UPDATE` +
   partial-unique-index + idempotency-key machinery; no advisory locks or queues are proposed.
   Confirm this holds under the Postgres isolation level in use. **[VERIFY]**

---

## R1.9 Resolution of the five outstanding engineering decisions (R1.8.5)

Documentation-only. Re-verified against the **actual** source @ `940088c` — not R1.8's
descriptions. The functions and conditions cited were re-read this pass:
`initiate_refund` (`customer_refund_service.py:383–485`), `dispatch_attempt`
(`:642–718`), `_lock_payment` (`:210–221`), `_check_against_payment` (`:488–502`),
`_cancellation_committed_minor` (`:262–268`), `remaining_refundable_minor` (`:235–240`),
`authorize_refund` (`:614–639`), `apply_provider_refund`/`_finalise_success`
(`:766–880`), `record_manual_refund` (`:927–1001`), `initiate_benefit_refund`
(`:507–608`), `decide` (`customer_cancellation_admin_service.py:168–228`), and the
`CustomerRefundAttempt` constraints/indexes (`models_customer.py:947–981`).

**Isolation baseline (needed by R1.9.5).** The engine is built with **no `isolation_level`**
(`backend/app/database/session.py:45–54`; `create_engine(settings.database_url,
pool_pre_ping=True, …)`, `sessionmaker(autocommit=False, autoflush=False)`), so the
application runs at the **PostgreSQL default, READ COMMITTED**. No `SERIALIZABLE` or
`REPEATABLE READ` is set anywhere.

### R1.9.1 Dispatch revalidation location (resolves R1.8.5-1)

- **Chosen rule.** The ZC reserved-headroom re-check lives **inside `dispatch_attempt`**, in
  the `source_type == 'zero_cancellation_benefit'` branch, **under the existing
  `_lock_payment` lock and immediately after the existing `_check_against_payment`**, before
  the attempt is committed `PROCESSING` and before any provider call.
- **Why safe.** `dispatch_attempt` is the **only** path to `PROCESSING` — both
  `authorize_refund` (checker, `:639`) and the no-approval branch of the initiators
  (`:485`, `:608`) end by calling it. A check placed in the initiator (or a wrapper around
  it) would **not** cover the authorised path and would go stale while the attempt sat
  `pending`. `dispatch_attempt` already re-resolves the source (`:655–666`), takes
  `_lock_payment` (`:672`) and re-runs `_check_against_payment(exclude_id=self)` (`:673`) —
  the ZC guard belongs in that same locked region (between `:672` and the `PROCESSING`
  commit at `:692`).
- **Same payment-row lock: required — YES.** `airline_outstanding` and
  `remaining_refundable_minor` must be read atomically w.r.t. concurrent airline attempts;
  the lock at `:672` already serialises that, so the ZC subtraction must execute while it is
  held (not before, not after).
- **Failure handling (`zc_headroom_exhausted`).** The guard raises
  `RefundError("zc_headroom_exhausted", …, 409)` when
  `attempt.amount_minor > remaining_refundable_minor − airline_outstanding`. This reuses the
  **existing** `except RefundError` arm in `dispatch_attempt` (`:674–684`) verbatim: the
  attempt is set `FAILED`, `failure_reason` recorded, `_notify_benefit_failure` fired, the
  transaction committed, and **nothing is sent to the provider**. A later retry is a *new*
  attempt (`attempt_number+1`, new idempotency key) that re-runs the guard — idempotent and
  fail-closed.
- **Required implementation location.** `customer_refund_service.py::dispatch_attempt`, ZC
  branch, after `:673`. `airline_outstanding` is computed with the already-present helpers
  (`_cancellation_committed_minor(cancellation_ref, COMMITTED)` and the backing
  cancellation's `refund_amount`).
- **Affected tests / regression.** Because `dispatch_attempt` is shared by airline +
  price-drop + ZC, editing it forces a **full re-run of the refund suite**
  (`backend/tests/test_customer_refund*`, the Product-B benefit-refund tests) plus new
  ZC-dispatch tests (headroom-exhausted fail-closed; headroom-OK success). This is the §6
  sign-off gate.
- **Remaining business policy:** none — engineering only.

### R1.9.2 Cancellation refund-target changes (resolves R1.8.5-2)

- **Verified writers of `CustomerCancellationRequest.refund_amount` — exactly two:**
  `decide()` at `customer_cancellation_admin_service.py:220` (only on the `approve`
  transition) and `initiate_refund()` at `customer_refund_service.py:424` (the `target_minor`
  path). The other two `.refund_amount =` hits in the tree
  (`finance_service.py:661`, `ticket_service.py:1313`) write a **different** model
  (B2B payment objects), not the customer cancellation — so they are **out of scope**.
- **Chosen state-based rules.**
  - **Raising is PROHIBITED** whenever a ZC benefit on the backing cancellation is in
    `approved`, `benefit_pending`, `benefit_processing`, or `benefit_paid`, **or** an
    associated ZC `CustomerRefundAttempt` is `pending`/`processing`/`succeeded`. The guard is
    added to the **only** mutable raise-path — `initiate_refund`'s `target_minor` branch
    (`:413–424`) — extending the existing `target_locked` guard with a ZC check that raises
    `reservation_locked` (409). `decide()` needs **no** change: it sets `refund_amount` only
    on `approve` and `_TRANSITIONS` has no transition back into `requested`, so an
    already-`approved` request cannot be re-approved to a higher amount (`:199–201`,
    `:203–222`). This immutability is relied upon and documented.
  - **Lowering is ALLOWED.** A lower airline target only **increases** `zc_headroom`
    (`airline_outstanding` shrinks), so it can never starve or invalidate a ZC benefit. A
    lower target should trigger a ZC benefit **recalculation** (the `recalculate_benefit`
    analogue) so the customer is not under-paid; whether the recalculated (higher) benefit
    needs re-approval is a business call.
  - **Backstop.** Even if a raise reached `refund_amount` by some future path, the R1.9.1
    pre-dispatch re-check fails the ZC attempt **closed** rather than over-committing — so
    "no silent invalidation" holds **structurally**, not just by the guard.
- **Why safe.** The window identified in R1.8.2-Property-5 exists only in
  `initiate_refund(target_minor=…)` (its `target_locked` fires only once
  `_cancellation_committed_minor > 0`, i.e. after airline money is in flight). Adding
  `reservation_locked` there closes the window at the source; the dispatch backstop closes it
  everywhere else.
- **Required implementation location.** `customer_refund_service.py::initiate_refund`,
  `:413–424` (new `reservation_locked` branch). No change to `decide()`.
- **Regression tests.** Existing target-change tests; new: raise-while-ZC-approved → rejected
  (`reservation_locked`); lower-while-ZC-approved → benefit recomputed; a raise that bypasses
  the guard → ZC dispatch fails closed (`zc_headroom_exhausted`).
- **Remaining business policy:** whether a lowered airline target auto-raises the ZC benefit
  or requires re-approval. **[BUSINESS]**

### R1.9.3 Meaning of "finalized" (resolves R1.8.5-3)

The airline refund has **four** distinct points; ZC must reserve against the earliest:

| Point | Transition | Source | Effect on the reserved figure |
|---|---|---|---|
| 1. **Approval (DECIDED)** | `decide('approve')` sets `refund_amount`, `requested→approved` | `customer_cancellation_admin_service.py:203–222` | **Establishes the amount ZC reserves.** |
| 2. Initiation | `initiate_refund` creates a `pending`/`manual_required` attempt, `approved→refund_processing` | `customer_refund_service.py:461–462` | begins committing the decided amount |
| 3. Processing | `dispatch_attempt` commits `PROCESSING` (money may be in transit; now counted) | `:687–692` | moves part from "outstanding" to "committed" |
| 4. Success | `apply_provider_refund` → `SUCCEEDED`; `_finalise_success` may set `refunded` | `:809–823`, `:865–869` | fully committed |

- **Definition.** "Finalized", **for the ZC reservation**, means the airline entitlement is
  **DECIDED** — `refund_amount` set at point 1. That is the figure ZC protects, because
  `airline_outstanding = max(refund_amount_minor − Σ(succeeded+processing on the airline
  anchor), 0)` is derived from `refund_amount`, **not** from how far the attempts have
  progressed.
- **Which transition establishes the reserved amount: the `approve` transition (point 1).**
  ZC payout initiation requires `refund_amount IS NOT NULL` (R1.1-a). Points 2–4 only move
  money from "outstanding" to "committed"; the invariant
  `outstanding + committed == refund_amount` holds throughout, so **ZC's protected total is
  stable regardless of the airline refund's progress** — which is exactly why "decided" is
  the correct, earliest-safe definition.
- **Remaining eng decision:** whether to additionally require the airline refund to be at
  least `processing` (point 3) before ZC payout — stricter, removes the window entirely but
  delays the benefit. **Default: "decided" (point 1) is sufficient**, given the R1.9.1
  dispatch backstop. **[ENG]**

### R1.9.4 Lock ordering & deadlock prevention (resolves R1.8.5-4)

**Actual lock acquisition, as read this pass:**

| Operation | Locks, in order | Source |
|---|---|---|
| `initiate_refund` | cancellation `FOR UPDATE` → payment `FOR UPDATE` | `:396` (`_lock_cancellation`) then `:426` (`_lock_payment`) |
| `initiate_benefit_refund` (PD) | claim `FOR UPDATE` → payment `FOR UPDATE` | `:523` (`_lock_claim`) then `:538` |
| `dispatch_attempt` | payment `FOR UPDATE` only (source read **unlocked**) | `:662–666` read, `:672` lock |
| `authorize_refund` | attempt `FOR UPDATE` → (dispatch) payment | `:621` then `:639` |
| `apply_provider_refund`/`_finalise_success` | attempt → cancellation/claim → payment | `:770`, then `:856`/`:888`, then `:861`/`:893` |
| `record_manual_refund` | cancellation `FOR UPDATE` → payment `FOR UPDATE` | `:950` then `:969` |

- **One canonical order for ZC (and the documented invariant): `attempt (if held) → anchor
  (cancellation and/or claim) → payment`, with the payment row ALWAYS acquired LAST.** This
  matches every existing path (payment is last everywhere; the anchor precedes the payment
  wherever both are taken).
- **ZC specifics.** A ZC payout/dispatch that must read `cancellation.refund_amount` *and*
  the claim acquires them **claim `FOR UPDATE` → cancellation `FOR UPDATE` → payment
  `FOR UPDATE`**. The airline flow never locks the claim and takes cancellation → payment;
  the price-drop flow never touches the cancellation. Because **every** path takes the
  **payment last** and no path holds the payment while waiting for another lock, no wait-for
  cycle can form → **no deadlock**. ZC taking claim before cancellation does not conflict
  with airline (which never takes the claim).
- **Target-update coordination.** `refund_amount` is written at
  `initiate_refund:424` **before** `_lock_payment:426`, i.e. it is serialised by the
  **cancellation** lock (`_lock_cancellation:396`), **not** the payment lock. Therefore the
  ZC reservation must read `refund_amount` **under the cancellation `FOR UPDATE`** (per the
  order above) — reading it under the payment lock alone is **not** sufficient to exclude a
  concurrent `decide`/`initiate_refund` writer. The `reservation_locked` guard (R1.9.2) plus
  this cancellation-lock read plus the dispatch backstop (R1.9.1) together make the read
  consistent.
- **Existing conflicts / risks:** **none** in the current airline+PD code (payment always
  last; PD never touches the cancellation). The only *new* risk is ZC touching both claim and
  cancellation; the fixed `claim→cancellation→payment` order removes it.
- **Remaining eng decision:** confirm whether ZC *dispatch* truly needs the cancellation lock
  or can rely on `reservation_locked` + the payment-lock read; **default: take
  `_lock_cancellation` in the ZC path** and read `refund_amount` under it, to be safe. **[ENG]**
  **→ RESOLVED in §R1.10: ZC dispatch MUST take `_lock_cancellation` before `_lock_payment`.**

### R1.9.5 Database isolation & concurrency (resolves R1.8.5-5)

- **Verified isolation:** **READ COMMITTED** (Postgres default; no `isolation_level` set —
  `database/session.py:45–54`). `autocommit=False, autoflush=False`.
- **Is `SELECT FOR UPDATE` sufficient?** For the **over-refund** and **headroom** invariants,
  **yes.** Under READ COMMITTED, a row read after acquiring `FOR UPDATE` returns the latest
  committed version and blocks concurrent writers of that row. The ceiling
  (`captured − Σ(succeeded+processing)`, `remaining_refundable_minor:235–240`) is correct
  **provided every attempt-mutating path locks the payment row first** — verified for
  `initiate_refund` (`:426` before the `_check` `:440` and insert `:460`),
  `initiate_benefit_refund` (`:538` before `:555`/`:577`), `dispatch_attempt` (`:672` before
  the `PROCESSING` commit `:692`), and `record_manual_refund` (`:969` before `:981`). The
  payment row is thus the single serialization point; concurrent initiates on the same
  payment serialize and the loser re-reads the winner's committed attempt in `_sum_minor`.
- **Where more than `FOR UPDATE` is needed:** **`refund_amount` consistency only.** It is
  guarded by the **cancellation** lock, and is even written *before* the payment lock in
  `initiate_refund` (`:424` vs `:426`). So the ZC reservation must (a) hold the cancellation
  `FOR UPDATE` while reading `refund_amount` (R1.9.4) **and** (b) rely on the
  `reservation_locked` guard (R1.9.2) to forbid raises during the ZC window, **and** (c)
  re-validate at dispatch (R1.9.1). All three are **uses of the existing `FOR UPDATE` +
  partial-unique-index + idempotency-key machinery** — not new primitives.
- **Duplicate concurrent ZC payouts** are handled by the per-claim partial-unique in-flight
  index + the provider/idempotency-key uniqueness, resolved via the `IntegrityError → winner`
  path (`initiate_benefit_refund:592–602`; `models_customer.py:947–981`). ZC mirrors it with
  `zero_cancellation_claim_ref`.
- **No new concurrency primitive required — CONFIRMED.** Every invariant is satisfiable with
  the existing mechanisms given the lock-ordering (R1.9.4) and dispatch-revalidation (R1.9.1)
  rules. No advisory locks, no `SERIALIZABLE`, no queue.
- **Remaining VERIFY:** a two-session Postgres concurrency test proving the payment-lock
  serialization under READ COMMITTED for the airline+ZC pair (the house rule already requires
  a Postgres pass for `FOR UPDATE` semantics). **[VERIFY]**

### R1.9.6 Remaining blockers after R1.9

- **[SIGN-OFF]** Editing the shared `dispatch_attempt` (R1.9.1) mandates a full refund-suite
  re-run — the §6 gate — before Increment 2.
- **[BUSINESS]** Whether a lowered airline target auto-raises the ZC benefit or needs
  re-approval (R1.9.2); plus all commercial values still pending (§4.1, §15, §R1.7).
- **[ENG, low-risk]** "Decided vs processing-first" definition of finalized (R1.9.3)
  remains a defaulted choice. The question of whether ZC dispatch must take the cancellation
  lock (R1.9.4) is now **resolved in §R1.10 (YES)**.
- **[VERIFY]** The Postgres two-session concurrency test (R1.9.5).
- **[UNVERIFIED — carried]** live premium capture and live supplier cancellation-charge base
  (§R1.2, §R1.7) remain out of scope until go-live design.

---

## R1.10 Reservation staleness — concurrency walk-through & the one hardening (review of R1.9)

Documentation-only. Re-verified against source @ `940088c`. The review question: *can the
cancellation-lock + payment-lock strategy guarantee that a ZC reservation cannot become stale
between (a) reading `cancellation.refund_amount`, (b) creating the refund attempt, and (c)
dispatching it?* Answer: **yes — with one hardening to R1.9.1 that makes the dispatch
re-check lock-based rather than relying on incidental coupling.** The pivotal verified facts:

- **Writers of `CustomerCancellationRequest.refund_amount` — exactly two:**
  `customer_cancellation_admin_service.decide:220` (only on the `requested→approved`
  transition; `_TRANSITIONS` has no path back, so it cannot fire on an already-approved
  cancellation — `:189–201`) and `customer_refund_service.initiate_refund:424` (the
  `target_minor` path, under the cancellation lock taken at `:396`, guarded by `target_locked`
  at `:419`).
- **`dispatch_attempt` locks ONLY the payment row** (`_lock_payment:672`); it reads the
  cancellation/claim **unlocked** (`:656–666`) and never takes `_lock_cancellation`. So a ZC
  dispatch re-check that reads `refund_amount` does so **without** the cancellation lock in the
  current structure.
- Isolation is **READ COMMITTED** (`database/session.py:45–54`): each statement sees its own
  snapshot of committed data; `FOR UPDATE` both blocks concurrent writers of the locked row
  and forces a fresh read of its latest committed version.

### R1.10.1 The staleness theorem

A reservation can only be invalidated if the airline target it reserved against **grows**
(an *upward* change). Upward staleness is **impossible** during the ZC in-flight window
because: (1) the only post-approval writer is `initiate_refund(target_minor)`, which holds the
cancellation `FOR UPDATE` lock and is gated by `reservation_locked` (R1.9.2) — which rejects a
raise while the ZC claim/attempt is `approved`/`pending`/`processing`/`succeeded`; (2) ZC
initiation holds the **same** cancellation lock while it reads the target and creates the
attempt (R1.9.4, claim→cancellation→payment), so "raise" and "reserve" are mutually exclusive
on that lock — whichever commits first, the other reads the post-commit value, never a stale
one; (3) a *downward* change (lowering, permitted) only **increases** headroom, so it is
always conservative. Therefore the reserved figure the customer is owed can never be silently
eroded, and the dispatch re-check is always correct and fail-closed.

### R1.10.2 Per-case analysis

| # | Case | Rows locked · order | Competitor blocks? | What each reads after the other commits | Can it breach the captured ceiling / invalidate the airline reservation? | Verdict |
|---|---|---|---|---|---|---|
| 1 | ZC **claim creation** reads the approved target under the cancellation lock | claim (insert) · **cancellation `FOR UPDATE`** (no payment lock needed) | a concurrent `initiate_refund` raise blocks on the cancellation lock | claim-create sees the committed `refund_amount`; a later raise sees the committed claim | No — claim creation moves no money; the authoritative reservation is computed at payout init (case 2) | **R1.9 sufficient** |
| 2 | ZC **payout initiation** reads target + computes reserved headroom | **claim → cancellation → payment**, all `FOR UPDATE` | airline `initiate_refund` blocks on cancellation then payment | within one txn: `refund_amount` (under cancel lock) + attempt sums (under payment lock) read atomically | No — `_check_against_payment` + `remaining_refundable − airline_outstanding`, all under the payment lock | **R1.9 sufficient** |
| 3 | Airline `initiate_refund(target_minor)` **raises** target while ZC payout init runs | both take cancellation `FOR UPDATE` | **Yes** — serialized on the cancellation lock | ZC-first ⇒ raise then sees pending ZC ⇒ `reservation_locked` rejects it; airline-first ⇒ ZC reads the *new* target under the lock and reserves against it | No — raise is rejected, or ZC reserves against the current value; never stale upward | **R1.9 sufficient** (needs `reservation_locked` under the cancel lock — R1.9.2) |
| 4 | Airline target **lowering** while a ZC benefit is pending | `initiate_refund`: cancellation → payment `FOR UPDATE` | blocks on the payment lock if ZC dispatch holds it | lowering only shrinks `airline_outstanding` ⇒ **more** headroom | No — strictly conservative; ZC re-check still passes; benefit may be recomputed higher (business call) | **R1.9 sufficient** |
| 5 | ZC **dispatch** revalidates the reservation holding the payment lock | **payment `FOR UPDATE` only** (`:672`); reads `refund_amount` **unlocked** | raises are already blocked by `reservation_locked`; a lowering blocks on the payment lock | reads the latest committed `refund_amount`; while it holds the payment lock, `initiate_refund` cannot commit (blocked at `:426`), and `decide` is state-gated out | No over-refund (generic + reserved re-check, fail-closed) — **but** correctness of the `refund_amount` read rests on `reservation_locked` + incidental coupling + `decide`'s state gate, **not** on a lock | **Hardening recommended — see R1.10.3** |
| 6 | Two sessions **concurrently initiate** airline + ZC refunds | both: cancellation + payment `FOR UPDATE` (ZC also claim) | **Yes** — serialized on the shared payment (and cancellation) lock | the loser re-reads the winner's committed attempt via `_sum_minor` under the payment lock | No — `airline + ZC ≤ captured` enforced for whichever dispatches; ZC subtracts `airline_outstanding` | **R1.9 sufficient** |
| 7 | Two sessions **duplicate ZC payout** attempts | both: claim `FOR UPDATE` (`_lock_claim`) | **Yes** — serialized on the claim lock | second sees the first's OPEN attempt ⇒ returns `existing`; or the partial-unique `uq_refund_attempt_one_zc_in_flight` ⇒ `IntegrityError → winner` | No — exactly one in-flight ZC attempt | **R1.9 sufficient** (mirrors `initiate_benefit_refund:527–535,592–602`) |

### R1.10.3 The one hardening (smallest safe change, existing primitives only)

**Case 5 is the only gap**, and it is a *robustness* gap, not a current-code defect:
`dispatch_attempt` holds only the payment lock, so the R1.9.1 ZC re-check reads
`refund_amount` **without** the cancellation lock. Today that read is still correct, but only
because (i) `reservation_locked` blocks raises, (ii) `initiate_refund` happens to take the
payment lock *before* committing its `refund_amount` change (so it cannot commit while dispatch
holds the payment lock), and (iii) `decide` is state-gated out. Reason (ii) is **incidental** —
the payment lock does **not** protect the cancellation row, and a future writer that changes
`refund_amount` without taking the payment lock (as `decide` already does, holding only the
booking lock) would break the implicit guarantee.

**Resolution (resolves the open R1.9.4 question): the ZC branch of `dispatch_attempt` MUST
acquire `_lock_cancellation(backing cancellation_ref)` BEFORE `_lock_payment`**, preserving the
canonical `claim → cancellation → payment` order (no new deadlock: the payment is still taken
last, and the airline flow never locks the claim). It recomputes `airline_outstanding` from the
`refund_amount` read **under that cancellation lock**, then applies the reserved-headroom check
under the payment lock. This converts the guarantee from state-plus-coupling to a **lock-based**
one, so the invariant holds even against future `refund_amount` writers. It uses only the
existing `_lock_cancellation` / `_lock_payment` helpers — no new concurrency primitive, no
isolation-level change, no advisory lock.

- **Implementation location (for Increment 2, not now):** `customer_refund_service.py`, the
  `source_type == 'zero_cancellation_benefit'` branch of `dispatch_attempt` — add
  `_lock_cancellation` of the claim's backing cancellation before `:672`, in
  `claim → cancellation → payment` order.
- **Regression:** this touches the shared `dispatch_attempt`, so it rides the same §6
  full-refund-suite sign-off as R1.9.1, plus a two-session Postgres test asserting that a raise
  is blocked and a lowering is conservative across the initiation→dispatch boundary (R1.9.5).
- **Business policy:** none new; this is engineering-only.

### R1.10.4 Verdict

R1.9 is **sufficient for cases 1–4, 6 and 7** exactly as written. For **case 5**, R1.9 is
*safe but fragile*; R1.10.3 adds the one lock-based hardening (ZC dispatch takes the
cancellation lock) that makes the no-stale-reservation guarantee robust and resolves the
R1.9.4 open item. No stronger atomicity mechanism (SERIALIZABLE, advisory locks, a queue) is
needed. The captured-payment ceiling and the airline reservation are preserved in every case.

---

**Stop condition (unchanged).** This is a design-only revision. Migration `0112` is **not**
written; no application code, service, model, router, UI or test was modified; Increment 2
has **not** begun. Report and wait for approval.

---

# Revision R1.11 (2026-11-28) — R1.9.6 benefit-change policy CONFIRMED (Option B)

Records the business decision that was left open in R1.9.2 / R1.9.6 ("whether a lowered
airline target auto-raises the ZC benefit or requires re-approval … **[BUSINESS]**"). The
earlier revisions are preserved above unchanged; this section is the authoritative ruling and
supersedes any wording that implied an auto-adjust was permissible.

## R1.11.1 The decision

**Option B is confirmed.** Whenever the recalculated Zero Cancellation benefit **differs** from
the previously approved amount — whether it **decreased or increased**, and whatever caused the
change (a lowered/raised airline refund target, a changed covered loss, changed captured balance,
or any other authoritative evidence) — the payout is **blocked** and a **fresh, independent admin
review and approval must be obtained** before any money can move. The system **never silently
adjusts** the authorized payout amount, up or down. An amount different from the one a checker
authorized is **never** dispatched.

## R1.11.2 Where it is enforced (already implemented — Increment 3C/3D)

The policy is enforced fail-closed at **three** independent points, each recomputing the benefit
server-side from current authoritative evidence (`zero_cancellation_claim_service.calculate_benefit`)
and raising `benefit_changed` (HTTP 409) on any mismatch — never auto-adjusting:

| # | Point | Function | Compared against |
|---|---|---|---|
| 1 | Approval | `zero_cancellation_admin_service.approve_claim` | the reviewed figure (`claim.benefit_minor`) |
| 2 | Reservation (payout init) | `customer_refund_service.initiate_zero_cancellation_benefit_refund` | the approved `claim.benefit_minor` |
| 3 | Dispatch (pre-provider, under locks) | `customer_refund_service._zc_predispatch_guard` | the authorized `attempt.amount_minor` |

Because the reservation attempt is created **only** at the approved amount and the dispatch guard
re-checks against that same authorized amount, **an old approval can never authorize a changed
amount**: a stale approval produces no payout at the new amount (reservation refused) and none at
the old amount either (recompute differs → refused).

## R1.11.3 How a fresh review + independent approval is obtained

A stale `approved` claim is **not** silently returned to review and is **not** mutated in place
(so the original approval record — `approved_by_user_id` / `approved_at` — and the append-only
decision history are **preserved**). To obtain a payout after a change, an authorised admin:

1. **Reverses** the approval — `reverse_approval` (`refund.authorize`, mandatory reason). The
   claim moves to `rejected`; the original approval columns are **kept** and a distinct
   `reverse_approval` event is appended. This frees the one-open-claim slot.
2. A **fresh claim** is created, which recomputes the benefit at the current amount and enters
   `pending_review`.
3. A reviewer submits it (`submit_for_review`, `refund.execute`) and a **different** admin
   approves it (`approve_claim`, `refund.authorize`, approver ≠ reviewer — `self_approval`
   otherwise). This is the fresh, independent review+approval the policy requires.

Payout then runs against the newly authorized amount. The existing reservation, if any, is handled
safely throughout: a `benefit_changed` at dispatch fails the pending attempt **closed** (status
`failed`, nothing sent), releasing the one-in-flight slot; no partial or stale payout can occur.

## R1.11.4 Remaining business policy: none

R1.9.6's sole open `[BUSINESS]` item (auto-raise vs re-approval on a lowered target) is now
resolved to **re-approval always (Option B)**. No further business decision is outstanding for the
Product C payout path. The live-go-live items (supplier covered-loss, live premium capture) remain
engineering/ops prerequisites, unchanged by this ruling.

**Stop condition (unchanged).** Design/policy record only in this revision; implementation already
satisfies it (Increment 3C/3D). No migration, commit, push, merge or deployment.
