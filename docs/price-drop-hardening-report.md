# Product B Increment 2 — Hardening Review Report

**Date:** 2026-11-27  
**Branch:** `claude/flights-audit-ui-330cac` (HEAD `940088c`, unchanged)  
**Status:** All work UNCOMMITTED. No commits, pushes, merges, or deploys made.

---

## A. Strict Fare Equivalence — 12-Dimension, 3-State Outcome

### Changes (`price_drop_service.py`)

Replaced the boolean `equivalent` field with a **3-state `outcome`** on `ComparisonResult`:

| Outcome | Meaning |
|---|---|
| `comparable` | All 12 dimensions match — the fares describe the same product |
| `not_comparable` | At least one dimension has a confirmed mismatch (different values present on both sides) |
| `inconclusive` | No mismatches found, but mandatory evidence is missing on one or both sides |

Backward compatibility: `result.equivalent` is now a read-only property returning `outcome == "comparable"`.

### 12 validated dimensions

| # | Dimension | Mismatch → | Missing → |
|---|---|---|---|
| 1 | Origin | not_comparable | inconclusive |
| 2 | Destination | not_comparable | inconclusive |
| 3 | Departure date | not_comparable | inconclusive |
| 4 | Return date (round-trip only) | not_comparable | inconclusive |
| 5 | Journey type | not_comparable | inconclusive |
| 6 | Adults count | not_comparable | inconclusive |
| 7 | Children count | not_comparable | inconclusive |
| 8 | Infants count | not_comparable | inconclusive |
| 9 | Cabin class | not_comparable | inconclusive |
| 10 | Fare conditions hash | not_comparable | (skipped if original not captured) |
| 11 | Currency | not_comparable | inconclusive |
| 12 | Fare amount (fare_minor) | — (used for drop calculation, not equivalence) | inconclusive |

### Drop detection logic

- When both sides have `total_minor`: the drop is `original_total - comparison_total`.
- **A headline fare drop (`fare_minor` lower) with an equal or higher `total_minor` is NOT a qualifying drop.** The comparison is flagged with `"headline_fare_drop_but_total_unchanged"`.
- When `total_minor` is absent on either side: falls back to `fare_minor` as the drop metric.

---

## B. Round-Trip Snapshot — 8 New Columns

### Model changes (`models_customer.py`)

Added 8 nullable columns to `CustomerPriceDropProtection`:

```
original_return_date              Date        (round-trip return date)
original_fare_family              String(80)  (fare family / brand)
original_baggage_allowance        String(200) (baggage included)
original_cancellation_conditions  String(200) (cancellation policy)
original_change_conditions        String(200) (change/rebooking policy)
original_taxes_minor              BigInteger  (taxes in minor units)
original_fees_minor               BigInteger  (fees in minor units)
original_total_minor              BigInteger  (total payable in minor units)
```

### Migration (`0108_price_drop_snapshot_hardening.py`)

- **Upgrade:** adds the 8 columns + alters the `ck_price_drop_claim_status` CHECK to include `demo_confirmed`.
- **Downgrade:** reverses both — removes `demo_confirmed` from CHECK, drops the 8 columns.
- All columns nullable → existing protections remain valid.
- **Proposed, not yet applied.** Must be run on the database before the code goes live.

### Snapshot capture (`_original_fare_snapshot()`)

Now captures all 8 new fields from the original fare at protection creation time.

---

## C. Financial Calculation Hardening

### Payment remaining — DB-sourced, not customer-supplied

| Before | After |
|---|---|
| `payment_remaining_minor` was a parameter on `compare_fares()` and `calculate_benefit()` | Removed from both public signatures |
| Caller could supply any value | `_resolve_payment_remaining_minor(db, protection)` queries the DB at **claim time only** |

The resolver:
1. Calls `booking_payment_rows(db, booking_ref)` to find the captured payment.
2. Sums all committed refund attempts (`succeeded` + `processing` status) using `_sum_minor()`.
3. Returns `captured_minor - committed_refund_minor`.

Comparison-time calls (`compare_fares`, `demo_compare`) do NOT query payment — the cap is applied only when creating a real claim via `create_claim()`.

### Immutable benefit parameters

The following are **never** supplied by the customer — they come from the product configuration stored in the database:

- `premium_minor`
- `benefit_percentage`
- `fixed_benefit_minor`
- `max_benefit_minor`

### Benefit currency

Benefit currency = payment currency = `original_currency` on the protection. The service never mixes currencies.

### Integer minor units

All monetary values (`fare_minor`, `total_minor`, `taxes_minor`, `fees_minor`, `premium_minor`, `benefit_minor`, `drop_minor`) are `int` (BigInteger in DB). No floats in the financial path.

### Cap chain (in order)

1. `benefit ≤ drop` (can never exceed the qualifying price difference)
2. `benefit ≤ max_benefit_minor` (configured ceiling)
3. `benefit ≤ payment_remaining_minor` (at claim time, from DB)
4. `benefit ≥ 0` (floor)

---

## D. Demo / Live Safety

### Demo protections

- `demo_compare()` creates synthetic fare data for display/preview only.
- When a demo comparison leads to `create_claim()`, the claim gets status **`demo_confirmed`** (not `confirmed`).

### Refund service rejection

`initiate_benefit_refund()` in `customer_refund_service.py` checks:
```python
if claim.status not in ("confirmed", "benefit_pending"):
    raise ...
```
Since `demo_confirmed ∉ {"confirmed", "benefit_pending"}`, the refund service **automatically rejects** any attempt to pay out a demo claim. No code change was needed in the refund service.

### CHECK constraint

The model's CHECK constraint on `customer_price_drop_claims.status` now includes `demo_confirmed` in its vocabulary. Migration 0108 handles this for the database.

### Live comparisons

`live_compare()` requires `protection.mode == "live"` and an actual supplier fare response. The existing `_live_capable()` guard (from Increment 2) prevents live operations when no live supplier is configured.

---

## E. Regression Results

### Targeted Product B suites (final run)

| Suite | Tests | Result |
|---|---|---|
| `test_flight_price_lock.py` (Price Lock) | 27 | 27 passed |
| `test_price_drop_benefit_refund.py` (Benefit Refund) | 22 | 22 passed |
| `test_price_drop_service.py` (Price Drop Service) | 99 | 99 passed |
| **Total** | **148** | **148 passed** |

### New tests added in this hardening pass: 31

| Class | Count | Covers |
|---|---|---|
| `TestThreeStateOutcome` | 7 | comparable / not_comparable / inconclusive outcomes |
| `TestReturnDate` | 4 | round-trip return date match / mismatch / missing / one-way ignores |
| `TestFareConditions` | 5 | fare_family, baggage, cancellation, change conditions |
| `TestTotalPayableDrop` | 3 | headline drop without total, total drop qualifies, fallback to fare_minor |
| `TestAdversarialInputs` | 10 | negative fare, missing fare, payment_remaining not in public API (signature inspection), benefit caps, claim capped by DB payment remaining |
| `TestDemoClaimStatus` | 2 | demo → demo_confirmed, live → confirmed |

### Full backend suite

| Metric | Value |
|---|---|
| Total tests | 3320 |
| Passed | 3320 |
| Skipped | 33 |
| Failed | 0 |
| Duration | 318.47s |

**Zero regressions across the entire backend.**

---

## F. What Was NOT Changed

Per the hardening scope:

- **No monitoring scheduler/worker** — not implemented
- **No notifications** — not implemented
- **No UI** — not implemented
- **No commits/pushes/merges** — all work is uncommitted
- **Existing refund maker-checker** — untouched, remains the only payout mechanism
- **`customer_refund_service.py`** — not modified (demo rejection is automatic)
- **`flight_products_service.py`** — not modified in this hardening pass
- **Price Lock service** — not modified
- **No real payments or refunds** during development — all tests use SQLite in-memory with the DB isolation guard

---

## Files Modified

| File | Type | Changes |
|---|---|---|
| `backend/app/models_customer.py` | Model | +8 snapshot columns on `CustomerPriceDropProtection`, +`demo_confirmed` to claim CHECK |
| `backend/app/services/price_drop_service.py` | Service | 3-state equivalence (12 dims), DB-sourced payment remaining, demo_confirmed claim status, total_minor drop detection, headline-only drop rejection |
| `backend/tests/test_price_drop_service.py` | Tests | +31 new tests, fixture fixes for hash/payment |
| `backend/alembic/versions/0108_price_drop_snapshot_hardening.py` | Migration | NEW — 8 columns + CHECK constraint |

---

## Migration Required Before Deploy

Migration `0108` must be applied before deploying the hardened code:

```
alembic upgrade 0108
```

It is additive (nullable columns + CHECK vocabulary expansion) and safe to run while the application is serving traffic.

---

## Awaiting Approval

**Stopped.** Ready for your review before proceeding to Increment 3.
