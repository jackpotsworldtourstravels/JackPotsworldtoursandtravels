# Flight Product D — Special Fares — Technical Design & Repository Audit

**Phase 1: discovery and design only. No application code, migration, or test was written or changed.**

Worktree `.claude/worktrees/flights-audit-ui-330cac`, branch `claude/flights-audit-ui-330cac`,
HEAD `940088c`. Dirty state at audit: **26 modified, 82 untracked** (Products A/B/C + Phase
2–5 flight work) — all preserved, nothing reset/stashed/cleaned/reverted. Products A (Price
Lock), B (Price Drop) and C (Zero Cancellation) are present and development-complete.

This document follows the house convention of the Phase-5 design docs
(`FLIGHT-PRODUCT-C-ZERO-CANCELLATION-DESIGN.md`, `docs/flights-review/PHASE5-*.md`).

### Evidence legend
- **[CONFIRMED]** — verified in source on this branch (file + symbol cited).
- **[PROPOSED]** — new functionality this design introduces (not built).
- **[UNVERIFIED]** — stated in a doc/spec but not proven in code or exercised live.
- **[BUSINESS]** — a commercial/policy decision that must be approved before build.

---

## 1. Existing implementation audit

Every path below is **[CONFIRMED]** on `940088c`.

### 1.1 Flight search → quote → book → ticket lifecycle
- **Customer search** — `routers/customer_bookings.py::search_flights` (GET `/api/customer/search-flights`)
  is a thin wrapper over `flight_supplier_service.search_flights(params)`. Also: `flight_fare_calendar`,
  `get_addons`, `quote_booking` (POST, takes `passenger_types`), `list_coupons`, `create_booking`,
  `create_multi_segment_booking`, `list_bookings`, `get_booking`.
- **Supplier abstraction** — `services/flight_supplier_service.py`: `active_provider()` returns one of
  `demo` / `duffel` / `tbo` (default `demo`, from `settings.flight_supplier`); `search_flights`,
  `revalidate_offer` (+ `revalidate_offer_tbo` = FareQuote re-price + price-change guard), `seat_map`,
  `fare_rules`. `tbo_available()` is True only with a live provider **and** configured credentials.
- **Demo supplier** — `services/demo_flight_board.py`: a fare is a deterministic formula of flight
  number + duration ("goes away with the demo supplier; a live supplier prices"). This is where a demo
  special-fare discount would be synthesised.
- **Pricing/markup** — `services/customer_pricing_service.py`, `flight_slots.py`,
  `catalogue_flight_admin_service.py` (supplier integration/admin status).
- **Booking model** — `CustomerBooking` (single-flight per row), `CustomerBookingSegment`,
  `CustomerBookingPassenger` (per-pax), `CustomerBookingAddon`, `CustomerBookingPayment`.
- **Refund / cancellation / reschedule** — `customer_refund_service.py` (maker-checker money-out),
  `customer_cancellation_admin_service.py`, `customer_reschedules.py` — **not changed by Product D**.

### 1.2 Passenger types & passenger storage
- `CustomerTravellerType` enum + `PaxType` (TBO: ADULT=1, CHILD=2, INFANT=3). **No** student / senior /
  armed-forces / corporate pax type exists.
- `CustomerBookingPassenger` (`customer_booking_passengers`): `passenger_index`, `traveller_type`,
  name, `gender`, `date_of_birth`, `nationality`, `passport_number`/`expiry`/`issuing_country`,
  frequent-flyer, `seat_*`, `supplier_passenger_id`. **No special-fare category and no eligibility /
  document fields.** This is the natural anchor for a per-passenger special-fare category + eligibility
  snapshot.
- `CustomerTraveller` (`customer_travellers`) — the saved traveller profile, same identity fields.

### 1.3 Phase-5 flight-product configuration + RBAC (the reuse foundation)
- `services/flight_products_service.py` — `PRODUCTS` **already contains `"special_fares"`** with
  `LABELS["special_fares"] = "Special Fares"`; `IMPLEMENTED = {price_lock, price_drop}` — so
  `special_fares` is a known, switchable product that reports `built: false` until it ships.
  `capability()` is the single honest offer gate (`available = built AND enabled`; `mode` is `live`
  only with a live supplier **and** a live payments environment, else `demo`).
- `models_customer.py::FlightProductConfig` — one row per `product_code` (PK), `enabled` default FALSE
  (`server_default false()`), `settings` JSONB (nullable, read as `{}`), `updated_by_user_id`. **No new
  config table is needed for Special Fares.**
- `routers/admin_flight_products.py` — generic `GET /api/admin/flight-products` and the per-code config
  PUT, gated by `require_scope(P.B2C_FLIGHT_PRODUCTS_VIEW / _MANAGE)`, every write audited via
  `customer_admin_audit_service`. RBAC codes `b2c.flight_products.view` / `.manage` already exist in
  `auth/rbac.py` and are carried by **no** role default (explicit per-user grant; super-admin implicit).
- B2C admin audit — `CustomerAdminAuditLog` (migration 0095, append-only, owner-proof) +
  `customer_admin_audit_service.record_independently` / `success_hook`.

### 1.4 Supplier adapters & TBO/TekTravels reality
- `integrations/tbo/` (`shared`, `schemas`, `client`, `mapper`, `exceptions`) — the Air spine:
  Authenticate, Search, FareRule, FareQuote, SSR, Book, Ticket, GetBookingDetails, ReleasePNR,
  SendChangeRequest, GetChangeRequestStatus, GetCancellationCharges, GetAgencyBalance. LCC/Non-LCC from
  FareQuote `IsLCC`.
- **Status (`docs/TEKTRAVELS_INTEGRATION_STATUS.md`, [CONFIRMED]):** adapter-complete but **dormant** —
  default `FLIGHT_SUPPLIER=demo`; with no credentials TBO is unavailable; **booking-path wiring is not
  done, so selecting `tbo` FAILS CLOSED at checkout**; blocked on sandbox host URLs + IP whitelisting.
  27 adapter tests pass against mocked payloads; no live call has ever been made.
- **Special-fare request support — [CONFIRMED ABSENT]:** `integrations/tbo/schemas.py` builds the Search
  request with `AdultCount/ChildCount/InfantCount`, `JourneyType`, `Sources`, cabin, `PreferredAirlines`
  — **there is no `FareType` / special-fare request parameter.** The only fare-type signal is
  `ResultFareType` **read from results** (`schemas.py:274`, `mapper.py:130` → `fareType`). So the repo
  today cannot *request* a student/senior/armed/corporate/SME fare from TBO, and cannot prove TBO returns
  one. Any claim of live special-fare support is **[UNVERIFIED]**.

---

## 2. Product D functional scope

**Special Fares = a per-passenger fare *category* that, when the passenger is eligible and the supplier
offers it, surfaces a supplier-confirmed special fare instead of the regular fare.** It is **not** a
platform-invented discount, **not** a coupon (coupons already exist separately), and it never moves money
or books on its own — it rides the existing flight search → quote → book → ticket lifecycle.

### 2.1 Candidate categories (investigation result)
| Category | Supplier reality (evidence) | v1 disposition |
|---|---|---|
| **Regular** | default today | baseline (unchanged) |
| **Student** | no TBO request field in repo adapter **[UNVERIFIED]** | config-gated, **demo-only** in v1 |
| **Senior citizen** | same | config-gated, **demo-only** |
| **Armed forces** | same; also most sensitive eligibility docs | config-gated, **demo-only**, OFF by default |
| **Corporate / negotiated** | TBO exposes corporate/SME fares on some sources via `ResultFareType`, not a request flag in the adapter **[UNVERIFIED]** | config-gated, **demo-only** |
| **SME / business-traveller** | same | config-gated, **demo-only** |
| **Airline promotional** | surfaces naturally as a result fare type today; no eligibility | may be shown as a label only, no eligibility gate |

**Honest v1 boundary:** because no live supplier special-fare *request* path exists and TBO is dormant,
**Product D v1 is demo-only and fail-closed for live.** The categories offered are whatever an admin
enables in config; each is a *demonstration* until the TBO adapter is extended and go-live is unblocked
(see §5/§14). No category is shown to customers unless (a) built, (b) admin-enabled, and (c) the active
supplier actually returns an eligible special fare for it.

### 2.2 Flight-only, single-passenger-category scope
Consistent with the single-flight booking model, v1 attaches a special-fare category **per passenger per
booking**; mixed categories within one booking are allowed only if the supplier prices them together
(demo: yes; live: per supplier). No multi-city/round-trip special-fare coupling beyond what the base
booking model already supports.

---

## 3. Customer booking flow (text)

```
1. Search flights (existing). If special_fares is available (built+enabled), the search form shows an
   optional "Special fare" chooser with the admin-enabled categories + a one-line eligibility note.
2. Customer picks a category (or leaves Regular). The search request carries the category only as a HINT;
   the server never trusts it for pricing.
3. Results: a special fare is shown ONLY for results the supplier returns as that special category
   (demo board synthesises it; live = supplier result fare type). Each shows the regular vs special price
   and the key restrictions. If the supplier returns nothing special, only regular fares show — no
   fabricated discount.
4. Passenger details: for each passenger the customer confirms the category and enters the required
   eligibility info/documents configured for THAT category (e.g. student id, DOB for senior, service id).
   Eligibility is validated server-side per passenger; one passenger's eligibility never applies to another.
5. Price revalidation (FareQuote / revalidate_offer): the special fare is re-priced and re-checked for
   eligibility before payment. If the category/passenger changed since the last validation, or the fare
   moved, the customer must re-confirm the revalidated price — booking at a stale fare is refused.
6. Payment + booking + ticket (existing rails). The confirmed special-fare category, the supplier-quoted
   price, and an eligibility snapshot are stored immutably on the booking passenger.
7. My Trips shows the special fare, its category and its restrictions (customer-safe fields only — never
   raw identity-document numbers).
```

## 4. Admin management flow (text)

```
1. Admin → Flight Products → Special Fares (reuses /api/admin/flight-products).
   Requires b2c.flight_products.view to read, b2c.flight_products.manage to change.
2. Enable/disable the product (default OFF) and, per category: enable/disable, eligibility rule,
   required documents, fare restrictions, optional markup/pricing policy, and display copy + version.
3. Supplier capability: per category, which active supplier is declared to support it (demo always;
   tbo/duffel only when evidence exists). A category with no supporting live supplier stays demo-only.
4. Every change writes a CustomerAdminAuditLog row atomically (actor, before/after, reason).
5. Monitoring: a read view of special-fare search/booking volume and of supplier
   "unsupported category / eligibility rejected" errors, for the ops desk.
```

---

## 5. Supplier integration requirements

- **Demo (v1, [PROPOSED]):** extend `demo_flight_board` to synthesise a special-fare price (a configured
  % off the regular demo fare) for an enabled category, and mark the result's category. Nothing real.
- **Live TBO (future, [UNVERIFIED], out of v1):** requires, in order — (1) TBO go-live itself (sandbox
  hosts, IP whitelist, credentials, and the booking-path wiring that is currently fail-closed); (2)
  extending `integrations/tbo/schemas.py` Search/FareQuote to **carry a special-fare request** and to read
  the per-category eligibility/document requirements and restrictions the supplier returns; (3) mapping
  TBO "unsupported category" / "eligibility invalid" responses to stable refusal codes. None of this
  exists today; the design must not assume it.
- **Duffel:** no evidence of special-fare support; treated as unsupported.
- **Fail-closed rule:** for any (supplier, category) pair without proven support, the category is
  unavailable in that mode — never a silent fallback to a regular price dressed as a discount.

---

## 6. Proposed database schema (no migration this phase)

Distinguishing the four data kinds the task calls out:

**(a) Configuration data — REUSE, no new table.** `FlightProductConfig` row `special_fares`, `settings`
JSONB holds the category catalogue: per category `{enabled, label, eligibility_rule, required_documents[],
restrictions, supplier_support{demo,tbo,duffel}, markup_policy?, terms_version}`. **[PROPOSED keys;
table CONFIRMED]**

**(b) Search data — none persisted.** The category is a request hint only; results are supplier-priced and
not stored until booking.

**(c) Passenger eligibility + confirmed booking snapshot — EXTEND `customer_booking_passengers`.**
New **nullable, additive** columns (a later migration, not now): `special_fare_category` (nullable; CHECK
in the configured vocabulary), `special_fare_terms_version`, `special_fare_eligibility` JSONB (the snapshot
the supplier/validator accepted: rule id, verified flags, document *type* presence — **never** raw
document numbers in the clear), `special_fare_price_minor` / `regular_price_minor` (the supplier-quoted
special vs regular fare at booking), `special_fare_supplier_ref`. One row already exists per passenger, so
no new table is required for the confirmed snapshot. **[PROPOSED]**

**(d) Eligibility *documents* — decision, likely a minimal new table.** If a category requires an uploaded
document (e.g. student id card, service id), store it in the existing customer-document store and record a
row in a minimal `customer_special_fare_eligibility_documents` (`passenger FK`, `category`, `doc_type`,
`storage_ref`, `verification_status`, `verified_by_user_id`, `verified_at`, retention columns) — gated to
`b2c.flight_products.view` / a verification permission, retained per policy, purged on schedule. Mirrors
the Product C "inline-vs-table evidence" decision; adopt the table **only** if any enabled category needs a
document. **[PROPOSED / BUSINESS]**

For each proposed object: audit via `CustomerAdminAuditLog` (admin config) + the booking passenger snapshot
(immutable at ticketing) + the document table's verification columns. Unique/index: the passenger columns
inherit the passenger PK; the document table gets `(passenger_id, category, doc_type)` unique and an index
on `passenger_id`. **No migration is written in this phase.**

---

## 7. API endpoint design (additive; [PROPOSED])

Customer (under `get_current_customer`), ownership-scoped:
| Method · Route | Purpose |
|---|---|
| `GET /api/customer/special-fares/categories` | Admin-enabled categories + eligibility/doc requirements + honest demo banner |
| `GET /api/customer/search-flights?special_fare=<cat>` | Existing search; category is a non-authoritative hint |
| `POST /api/customer/special-fares/eligibility` | Validate a passenger's eligibility for a category (server-side), returns pass/fail + what is missing |
| `POST .../quote` (reuse `quote_booking`) | Re-price with the special category; returns revalidated special vs regular price |

Admin (reuse `admin_flight_products`): the generic `PUT /api/admin/flight-products/special_fares` for
enable + category settings; a read-only `GET /api/admin/special-fares/monitoring` for volume + supplier
rejections. **No new admin module.**

---

## 8. RBAC permissions (reuse, no new scope)
- Config read/write: `b2c.flight_products.view` / `b2c.flight_products.manage` (existing).
- Eligibility-document verification (if the §6(d) table is adopted): reuse `b2c.flight_products.manage`
  for the write, `.view` for the read; raw documents never exposed to a view-only role.
- Audit read: `b2c.audit.view`. Customer endpoints: the existing customer session.
- Actor identity always from the authenticated context; no caller-supplied id trusted.

---

## 9. Pricing & fare-revalidation rules
- The special price is **always** the supplier's (demo board in demo; TBO FareQuote in live) — never
  computed by the platform. A configured markup, if any, is applied by the existing pricing service, the
  same way regular fares are marked up, and shown transparently.
- **Revalidate before booking:** the special fare must be re-priced (FareQuote / `revalidate_offer`) within
  the offer's validity; booking at an outdated fare is refused (reuse the existing price-change guard).
- **Category change forces revalidation:** changing a passenger's category after a quote invalidates the
  prior quote; the customer re-validates eligibility and re-prices before payment.
- Never dispatch/charge a special price the supplier did not confirm at revalidation.

---

## 10. Error handling
Stable `*Error(code, message, http_status)` → `HTTPException(detail={code,message})`, mirroring
`admin_price_drop_claims._claim_http`. Named cases: `product_unavailable` (not built/enabled),
`category_unsupported` (supplier can't offer it in this mode), `not_eligible` (per-passenger rule failed),
`eligibility_document_required`, `fare_revalidation_required` (category/price changed), `fare_expired`
(stale offer), `supplier_error` (map TBO unsupported/eligibility errors). Fail-closed everywhere: an
unknown or unconfirmed category/price yields no offer, never a fabricated one.

---

## 11. Security & privacy controls (maps to task §8)
1. **No special fare without eligibility** — validated server-side per passenger before quote and again at
   revalidation; the category hint from the client is never trusted for pricing.
2. **No cross-passenger eligibility** — eligibility is bound to a single `customer_booking_passengers` row;
   each passenger validated independently.
3. **Category change after validation ⇒ revalidation** — enforced in the quote/revalidate guard (§9).
4. **No unsupported discounts** — fail-closed per (supplier, category); demo discounts are labelled demo.
5. **No booking at an outdated fare** — reuse the price-change/offer-validity guard.
6. **Minimise identity-document exposure** — store document *type* + verification status + a storage ref,
   not raw numbers in the clear; customer-safe views never return document numbers; retention + scheduled
   purge; access gated to the manage/verify permission.
7. **Demo ≠ real** — demo eligibility/fare never counts as supplier confirmation; every demo surface says so;
   the capability gate (`mode`) is the single source of that wording.
8. **Audit** — every admin config/verification write is a `CustomerAdminAuditLog` row; the booking snapshot
   is immutable at ticketing.

---

## 12. Test strategy
- **Config/capability:** special_fares built-flag, enable/disable, per-category config merge, `mode` gating.
- **Eligibility:** pass/fail per rule; per-passenger isolation (one pax eligible, another not); missing
  document; category change invalidates a prior quote.
- **Pricing/revalidation:** special vs regular price from the (demo) supplier only; no platform-invented
  discount; stale-fare refusal; markup transparency.
- **Supplier:** demo board special-fare synthesis; live path fail-closed (no creds / unsupported category →
  refused, never a silent regular price).
- **Security/privacy:** document number never returned to customer views; RBAC 403/200 on
  `b2c.flight_products.*`; audit rows; demo labelling.
- **Regression:** full flight search/quote/book/ticket, Products A/B/C, refund/cancellation suites must stay
  green. SQLite for logic; PostgreSQL for any row-lock/constraint behaviour if a table is added.

---

## 13. Implementation stages (proposed; each ends green + a regression run, nothing live by default)
1. **Config + capability:** add `special_fares` to `IMPLEMENTED` behind a built flag; category catalogue in
   `FlightProductConfig.settings`; admin PUT + audit; capability gate. (No migration.)
2. **Eligibility engine (service):** per-passenger, server-side rule evaluation + required-document check;
   pure unit + service tests.
3. **Demo supplier special fares:** `demo_flight_board` synthesises special prices for enabled categories;
   search surfaces them honestly.
4. **Customer flow:** category chooser, eligibility collection, special-vs-regular display, revalidation
   before payment; My Trips display.
5. **Booking snapshot (migration):** additive nullable columns on `customer_booking_passengers` (+ the
   optional documents table **only if** a category needs uploads) — a migration, written then, not now;
   up/down verified on PostgreSQL 18.
6. **Admin monitoring + privacy/retention** for eligibility documents.
7. **Live supplier (gated, future):** only after TBO go-live is unblocked and the adapter is extended to
   request/read special fares; fail-closed until proven on the sandbox.
8. **E2E + regression.**

---

## 14. External dependencies & blockers
- **[BLOCKER — live]** TBO go-live is not available: no sandbox hosts, no IP whitelist, no credentials, and
  the booking path fails closed (`docs/TEKTRAVELS_INTEGRATION_STATUS.md`). Live Special Fares cannot be
  built or verified until this is resolved — v1 is demo-only.
- **[BLOCKER — supplier contract]** The TBO adapter has **no special-fare request path** and no evidence it
  returns student/senior/armed/corporate/SME fares; extending the adapter + confirming per-category support
  on the sandbox is a prerequisite for any live category. **[UNVERIFIED]**
- **[BUSINESS]** Which categories to offer; eligibility rules and required documents per category; document
  retention period; whether a platform markup applies; whether armed-forces fares are offered at all.
- **[BUSINESS/ENG]** Whether any enabled category needs document uploads (decides the §6(d) table).
- **[DEPENDENCY]** Migration for the booking-passenger snapshot columns (Stage 5), after the schema is
  approved.

---

## 15. Deliverable summary & stop condition
This is the Phase-1 design-and-discovery deliverable. Confirmed existing functionality, proposed new
functionality, unverified supplier behaviour and business decisions are tagged inline. **No application
code, migration, service, router, UI or test was written or changed; Products A/B/C were not touched; no
shared refund/payment service was changed; nothing was committed, pushed, merged or deployed.** Implementation
has **not** begun. Stop and wait for explicit approval before Phase 2.
