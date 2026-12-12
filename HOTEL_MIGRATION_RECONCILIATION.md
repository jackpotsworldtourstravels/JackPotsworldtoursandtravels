# Hotel-Platform Migration Reconciliation Proposal

**Phase:** 1 (write-phase, bounded) — **analysis only, no migration files modified.**
**Date:** 2026-12-09
**Integration worktree:** `C:/Users/Admin/OneDrive/Desktop/workspace/jackpotsworld-hotel-integration`
**Integration branch:** `integration/hotel-platform-main-0109` @ base `085a6b1` (= `main`, prod head `0109_visa_callbacks`)
**Hotel stack analysed:** `claude/hotels-demo-enhancement-pack` @ `190d3a5`
**Reference:** `HOTEL_PLATFORM_AUDIT.md`

> Status of strict stops: no push, no PR, no merge, no deploy, no production DB access, no feature-branch or dirty-worktree modification, no file deletion, **no migration files created/edited/renumbered.** This document is a proposal to be approved before any of that happens.

---

## 1. Headline conclusions

1. **The two lineages are schema-DISJOINT.** No table, index, or `add_column` target is created by both `main` (0105–0109) and the hotel stack. Verified by op-parsing every migration *and* independently asserted by the stack's own `0116` docstring.
2. **No duplicate revision IDs** across the combined 133-revision graph → alembic will **not** crash on merge.
3. **Exactly two heads** after merge: `0109_visa_callbacks` (main/prod) and `0126_ad_banners` (stack). → **Exactly one** `merge heads` migration is required.
4. **Renumbering is NOT strictly necessary.** Filename-prefix collisions (`0105–0109`) are cosmetic; alembic keys on revision IDs, which are unique. The repo **already** contains a duplicate prefix (`0042` ×2) and operates fine — precedent.
5. **A production DB at `0109` can be safely upgraded** to the merged head: the stack's 22 unapplied revisions create only new, disjoint objects; the only pre-existing tables they touch (`customer_hotels`, `customer_hotel_rooms`, `customer_refund_attempts`) exist from pre-`0105` migrations and are untouched by main's `0105–0109`.
6. **`0107_price_drop_protection` divergence is safety-relevant** — keep the stack's committed version (fail-closed), discard the Phase-3 worktree's destructive copy.

---

## 2. Existing migration DAG (after a naive merge — current state)

```
… 0100_supplier_markup_festival
   └─ 0101_customer_notif_prefs
      └─ 0102_service_registry
         └─ 0103_hotel_supplier_references
            └─ 0104_flight_booking_gst   ◀── SHARED, byte-identical, divergence point
               │
   MAIN ───────┼─ 0105_supplier_api_calls
               │     └─ 0106_visa_service
               │        └─ 0107_travel_insurance
               │           └─ 0108_insurance_plans
               │              └─ 0109_visa_callbacks            ◀── HEAD #1 (prod is here)
               │
   STACK ──────┼─ 0105_hotel_structured_attributes ───────────────┐
               │                                                   │
               └─ 0105_customer_reschedules                        │
                     └─ 0106_flight_products_price_lock            │
                        └─ 0107_price_drop_protection              │
                           └─ 0108 (price_drop_snapshot_hardening) │
                              └─ 0109_price_drop_monitoring        │
                                 └─ 0110_claim_lifecycle           │
                                    └─ 0111_pd_notifications       │
                                       └─ 0112_zero_cancellation   │
                                          └─ 0113_special_fares_snapshot
                                             └─ 0114_fare_alerts   │
                                                └─ 0115_fare_alert_obs_dedup ─┐
                                                                              │
                        0116_merge_hotels_flights  down=(0105_hotel_structured_attributes, 0115_fare_alert_obs_dedup)  ◀─┘ (NO-OP merge, repo precedent 0057)
                           └─ 0117_hotel_booking_gst
                              └─ 0118_hotel_date_inventory
                                 └─ 0119_hotel_rate_plans
                                    └─ 0120_hotel_seed_coordinates (data)
                                       └─ 0121_hotel_experiences
                                          └─ 0122_hotel_videos
                                             └─ 0123_loyalty_rewards
                                                └─ 0124_curated_demo_hotels (data)
                                                   └─ 0125_travel_tips
                                                      └─ 0126_ad_banners    ◀── HEAD #2
```

**Two heads → `alembic upgrade head` would error ("Multiple head revisions").** This is the only blocking issue, and it is routine.

---

## 3. Proposed final DAG (single head)

Add **one** new merge migration and change **nothing** else:

```
0109_visa_callbacks ─┐
                     ├─► 0127_merge_platform_heads   down=("0109_visa_callbacks", "0126_ad_banners")   [NO-OP]
0126_ad_banners ─────┘
```

- `upgrade()` / `downgrade()` empty (same pattern as `0116_merge_hotels_flights` and `0057_merge_ocr_customer_heads`).
- Result: single head `0127_merge_platform_heads`; `alembic upgrade head` resolves again.
- **No renumbering. No edits to any existing migration.**

> Optional (NOT recommended for Phase 1): renumber the stack's `0105–0126` → `0110+` and re-point the two roots' `down_revision` from `0104` to `0109`, collapsing the graph to one linear chain. This is cosmetic, high-touch (rewrites ~22 `down_revision` links + the `0116` tuple), and risk-for-no-functional-gain given unique revision IDs. Defer unless there is a documentation mandate.

---

## 4. Per-migration record

### 4.1 MAIN lineage `0105–0109` (ALREADY APPLIED on production)

| File | revision | down_revision | Creates | Indexes | Data |
|---|---|---|---|---|---|
| 0105_supplier_api_calls | `0105_supplier_api_calls` | `0104_flight_booking_gst` | `supplier_api_calls` | 3 | — |
| 0106_visa_service | `0106_visa_service` | `0105_supplier_api_calls` | `visa_destinations, visa_document_kinds, visa_enquiries, visa_enquiry_documents, visa_enquiry_events, visa_types` | 4 | 3 |
| 0107_travel_insurance | `0107_travel_insurance` | `0106_visa_service` | `insurance_activity, insurance_enquiries, insurance_quotes, insurance_travellers` | 7 | 1 |
| 0108_insurance_plans | `0108_insurance_plans` | `0107_travel_insurance` | `insurance_plans` | — | 1 |
| 0109_visa_callbacks | `0109_visa_callbacks` | `0108_insurance_plans` | `visa_callback_events, visa_callbacks` | 2 | — |

### 4.2 STACK lineage `0105–0126` (NEVER applied anywhere)

| File | revision | down_revision | Creates / Alters | Idx | Data |
|---|---|---|---|---|---|
| 0105_customer_reschedule_requests | `0105_customer_reschedules` | `0104_flight_booking_gst` | CREATE `customer_reschedule_requests` | 5 | 1 |
| 0105_hotel_structured_attributes | `0105_hotel_structured_attributes` | `0104_flight_booking_gst` | ALTER `customer_hotels`, `customer_hotel_rooms` (add cols) | — | — |
| 0106_flight_products_price_lock | `0106_flight_products_price_lock` | `0105_customer_reschedules` | CREATE `customer_price_locks`, `flight_product_configs` | 3 | 1 |
| 0107_price_drop_protection | `0107_price_drop_protection` | `0106_flight_products_price_lock` | CREATE `customer_price_drop_claims/_monitor_runs/_protections`; ALTER `customer_refund_attempts` | 11 | 2 |
| 0108_price_drop_snapshot_hardening | `0108` | `0107_price_drop_protection` | (logic only / no DDL detected) | — | — |
| 0109_price_drop_monitoring | `0109_price_drop_monitoring` | `0108` | CREATE `customer_price_drop_monitor_batches` | — | — |
| 0110_claim_lifecycle | `0110_claim_lifecycle` | `0109_price_drop_monitoring` | (logic only) | — | — |
| 0111_pd_notifications | `0111_pd_notifications` | `0110_claim_lifecycle` | CREATE `customer_event_notifications` | — | 1 |
| 0112_zero_cancellation | `0112_zero_cancellation` | `0111_pd_notifications` | CREATE `customer_zero_cancellation_claims/_protections`; ALTER `customer_refund_attempts` | 12 | 2 |
| 0113_special_fares_passenger_snapshot | `0113_special_fares_snapshot` | `0112_zero_cancellation` | (logic only) | — | — |
| 0114_fare_alerts | `0114_fare_alerts` | `0113_special_fares_snapshot` | CREATE `customer_fare_alerts/_observations/_triggers` | 9 | 1 |
| 0115_fare_alert_obs_dedup | `0115_fare_alert_obs_dedup` | `0114_fare_alerts` | index only | 1 | — |
| 0116_merge_hotels_flights | `0116_merge_hotels_flights` | `("0105_hotel_structured_attributes","0115_fare_alert_obs_dedup")` | **NO-OP merge** | — | — |
| 0117_hotel_booking_gst | `0117_hotel_booking_gst` | `0116_merge_hotels_flights` | (logic only / column add on hotel booking) | — | — |
| 0118_hotel_date_inventory | `0118_hotel_date_inventory` | `0117_hotel_booking_gst` | CREATE `customer_hotel_booking_reservations, customer_hotel_room_inventory` | 3 | 2 |
| 0119_hotel_rate_plans | `0119_hotel_rate_plans` | `0118_hotel_date_inventory` | CREATE `customer_hotel_rate_plans` | 1 | — |
| 0120_hotel_seed_coordinates | `0120_hotel_seed_coordinates` | `0119_hotel_rate_plans` | DATA (coordinate seed) | — | — |
| 0121_hotel_experiences | `0121_hotel_experiences` | `0120_hotel_seed_coordinates` | CREATE `hotel_experiences` | 1 | 1 |
| 0122_hotel_videos | `0122_hotel_videos` | `0121_hotel_experiences` | CREATE `hotel_videos` | 1 | 1 |
| 0123_loyalty_rewards | `0123_loyalty_rewards` | `0122_hotel_videos` | CREATE `loyalty_ledger, loyalty_members` | 2 | — |
| 0124_curated_demo_hotels | `0124_curated_demo_hotels` | `0123_loyalty_rewards` | DATA (3 seeds) | — | 3 |
| 0125_travel_tips | `0125_travel_tips` | `0124_curated_demo_hotels` | CREATE `hotel_travel_tips` | — | 1 |
| 0126_ad_banners | `0126_ad_banners` | `0125_travel_tips` | CREATE `hotel_ad_banners` | 1 | 1 |

### 4.3 Phase-3 flight worktrees `0106–0115` (UNCOMMITTED)

Byte-identical to the stack's committed copies **except `0107_price_drop_protection`** — see §6. All other flight migrations (`0106, 0112, 0113, 0114`) are identical. The stack is the source of truth; the worktrees are superseded working copies (do not use their migrations).

---

## 5. Duplicate schema-object analysis (the gating safety check)

| Check | Result |
|---|---|
| Tables created by BOTH main 0105–0109 and stack | **NONE (disjoint)** |
| Indexes created by BOTH | **NONE (disjoint)** |
| `add_column` target tables touched by BOTH | **NONE (disjoint)** |
| Duplicate revision IDs across the 133-rev combined graph | **NONE** |

Main `0105–0109` creates only `supplier_api_calls`, `visa_*`, `insurance_*`, `visa_callback*`.
Stack creates only `customer_reschedule_requests`, `customer_price_*`, `flight_product_configs`, `customer_zero_cancellation_*`, `customer_fare_alert*`, `customer_event_notifications`, `customer_hotel_*`, `hotel_experiences/videos/travel_tips/ad_banners`, `loyalty_*`.
**No name overlaps.** The stack only *alters* pre-`0105` base tables (`customer_hotels`, `customer_hotel_rooms`, `customer_refund_attempts`), which main's new migrations never touch.

**Intra-stack note (not a main-vs-stack conflict):** both `0107` and `0112` add columns to `customer_refund_attempts`. They run sequentially (0107 then 0112) and `0107` adds price-drop columns (`protection_id`, `protection_ref`, `original_*`, …). Confirm `0112` adds only zero-cancellation columns (no name reuse) during implementation — low risk, already co-tested per project history.

---

## 6. The `0107_price_drop_protection` difference

- **`upgrade()` is identical** on both copies (same tables/columns) — which is why only this file's hash differed while `0106/0112/0113/0114` matched exactly.
- **`downgrade()` differs:**
  - **Stack (committed):** FAIL-CLOSED guard — counts `customer_price_drop_protections/_claims` and price-drop benefit refund rows *before* any DDL and **raises** if any exist, refusing to destroy financial history (mirrors `0112`).
  - **Phase-3 worktree (uncommitted):** destructive `DELETE FROM customer_refund_attempts WHERE source_type='price_drop_benefit'` ("dev data only").
- **Decision: keep the stack's committed `0107`.** It is the newer, safer, data-integrity-preserving version. The worktree copy is superseded.

---

## 7. Production upgrade implications (DB currently at `0109_visa_callbacks`)

1. Add `0127_merge_platform_heads` (NO-OP) so there is a single head.
2. On `alembic upgrade head`, alembic walks from the current single head (`0109`) and applies the **22 unapplied stack revisions** (the `0105_customer_reschedules`/`0105_hotel_structured_attributes` roots down to `0126`) plus the merge.
3. Because `0104` is already applied and the stack objects are disjoint, **every CREATE/ALTER targets either a brand-new object or a pre-existing base table main never touched** → no "already exists" / duplicate-column failures expected.
4. Data migrations run: visa/insurance seeds already applied (main side); stack adds coordinate/curated-hotel/experience/video/tips/banner seeds and price-drop/fare-alert/zero-cancellation config rows.
5. **Mandatory pre-apply RDS snapshot** (as done for the `0109` deploy). Backup retention is 7 days.
6. **This combined upgrade has not been executed live** — it requires the merge migration (gated). Validate on a disposable Postgres (Docker is available; §9) as the first step of the approved phase.

---

## 8. Downgrade / rollback implications

- Several stack migrations create tables; their `downgrade()` drops them → **downgrades are destructive**. Prefer **snapshot restore** over `alembic downgrade` for rollback on prod.
- `0107` (kept version) and `0112` **intentionally refuse to downgrade** when financial records exist — by design. A rollback that must pass them requires archiving those records first, or a snapshot restore instead.
- Recommended rollback = restore the pre-apply RDS snapshot + redeploy the previous image (`fb736d5c` style), **downgrade-first is not advised** once financial product tables carry data.

---

## 9. Recommended implementation approach (for the APPROVED phase — not done here)

1. In this integration worktree, merge/rebase the stack code (Strategy-C first) — layered per `HOTEL_PLATFORM_AUDIT.md` §8.
2. **Add exactly one** migration `0127_merge_platform_heads` with `down_revision=("0109_visa_callbacks","0126_ad_banners")`, empty up/down. **Do not renumber.**
3. Keep stack `0107`; delete nothing in the Phase-3 worktrees (leave them intact).
4. **Disposable-Postgres validation** (Docker 29.5.3 present, alembic 1.13.2 / SQLAlchemy 2.0.31):
   - `docker run` a throwaway `postgres:18-alpine`.
   - `alembic upgrade 0109_visa_callbacks` (reproduce prod), then `alembic upgrade head` (apply stack + merge) → assert single head, zero errors.
   - Run the backend + frontend suites against it (stack adds ~81 backend + ~24 frontend test files).
   - Test the fail-closed downgrades (`0107`, `0112`) refuse as designed.
5. Resolve the 38-file code conflict surface (`HOTEL_PLATFORM_AUDIT.md` §5).
6. Only then: PR(s), review, snapshot, deploy.

---

## 10. Static DAG validation evidence (STEP 6, no DB, no file changes)

- Combined graph (main ∪ stack) = **133 unique revisions**, **0 duplicate revision IDs**.
- Heads = **2** (`0109_visa_callbacks`, `0126_ad_banners`) → one merge migration collapses to **1**.
- Duplicate filename prefixes: `0105`×3, `0106`×2, `0107`×2, `0108`×2, `0109`×2 — **cosmetic**; `0042`×2 already exists in main's history as living precedent.
- Object-collision scan: **disjoint** on tables, indexes, and altered-table targets.
