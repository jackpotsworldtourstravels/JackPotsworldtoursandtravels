# TBO Flight & Hotel — Certification Readiness Report

_Read-only inspection of the merged TBO integration; no live calls._
_Prepared 2026-12-03. Branch: `claude/tbo-uat-credentials-c277ca`._

> **Source caveat.** The authoritative contracts the code cites —
> `TEKTRAVELS_FLIGHT_API_INTEGRATION_GUIDE.docx` (19 APIs) and
> `TEKTRAVELS_HOTEL_API_INTEGRATION_GUIDE.docx` (14 methods) — are **not in this
> repo** (only `docs/TEKTRAVELS_FLIGHT_API_SPEC.pdf`, the `.xlsx`, and this status
> family are). The Hotel Kick-Off MOM is also absent. Hotel enums are
> self-described as "web-sourced, confirm against live Swagger." Items that hinge
> on those are flagged **Needs TBO confirmation**.

**Verdict:** **Flights are certification-ready end-to-end** (implemented,
reconciled, mock-tested; blocked only on sandbox access). **Hotels are not yet**
— search / PreBook / auth / PAN classification are solid, but the
**Book → GetBookingDetail → Voucher → Cancellation** lifecycle was
adapter-complete but **unwired** at the time of this report, so the MOM-mandated
reconciliation did not execute. (The hotel booking-orchestration phase that
closes this is tracked separately.)

---

## A. Flight certification checklist

| TBO API | Implemented | Tested (mock) | Cert-ready | Where |
|---|---|---|---|---|
| Authenticate / TokenId (shared, day-cached) | ✅ | ✅ | ✅* | `tbo/shared.py` |
| Search | ✅ | ✅ | ✅* | `client.search`, `mapper.result_to_flight` |
| FareRule | ✅ | ✅ | ✅* | `tbo_flight_booking_service.fare_rules` |
| FareQuote (IsLCC + flags + price-change guard) | ✅ | ✅ | ✅* | `tbo_flight_booking_service.fare_quote` |
| SSR (seats/meals/baggage, names unsupported) | ✅ | ✅ | ✅* | `tbo_flight_booking_service.ancillaries` |
| Book (Non-LCC hold; **never retried**) | ✅ | ✅ | ✅* | `client.book`, `reserve` |
| Ticket (LCC one-shot + Non-LCC issue) | ✅ | ✅ | ✅* | `ticket_lcc` / `ticket_non_lcc` |
| **GetBookingDetails after success & timeout** | ✅ | ✅ | ✅* | `reserve` (timeout → `get_booking_details(TraceId)`), `reconcile_booking` |
| GetCancellationCharges (quote only) | ✅ | ⚠️ not directly tested | ⚠️ | `cancellation_charges` |
| SendChangeRequest (cancel) | ✅ | ✅ | ✅* | `request_cancellation` |
| GetChangeRequestStatus (refund settle on status 4) | ✅ | ✅ | ✅* | `reconcile_cancellation` |
| GetAgencyBalance | ✅ (client) | ❌ | ⚠️ **not enforced** pre-ticket | `client.get_agency_balance` |
| ReleasePNRRequest (release unpaid hold) | ✅ (client) | ❌ | ⚠️ unwired | `client.release_pnr` |
| **PAN at Book** (`IsPanRequiredAtBook`) | flag surfaced only | ❌ | ❌ not collected/enforced; `passengers_to_book` emits no PAN | `tbo/mapper.passengers_to_book` |
| **GST at Book** (`IsGSTMandatory`) | ❌ "forwarded separately" — unimplemented | ❌ | ❌ | `tbo_reservation_service._passenger_dicts` |
| Passport at Book/Ticket | ✅ passed to Ticket | partial | ⚠️ not enforced vs flag | `reserve(passport=…)` |

`*` = ready pending sandbox hosts + whitelisted IP + UAT creds. **Money-safety is
proven**: fail-closed guard (`supplier_guard`), held-booking reconciliation,
idempotent reserve, "never confirm unticketed" — all tested
(`test_tbo_payment_to_ticketing.py`, `test_tbo_reservation_service.py`).

## B. Hotel certification checklist

| TBO method | Implemented | Tested | Cert-ready | Where / gap |
|---|---|---|---|---|
| Authenticate / TokenId (same shared token) | ✅ | ✅ | ✅* | `tbo/shared.py` |
| CountryList | ✅ transport | ❌ | ⚠️ | `tbo_hotel/client.country_list` — **static-host auth unconfirmed**, unwired |
| CityList | ✅ transport | ❌ | ⚠️ | `client.city_list` — same |
| TBOHotelCodeList | ✅ transport | ❌ | ⚠️ | `client.hotel_code_list` — same; city→codes resolution not wired |
| HotelDetails (static content) | ✅ + `mapper.static_content` | ⚠️ via mock only | ⚠️ | no cache/refresh; static-host auth unconfirmed |
| Search (rooms + BookingCode; 200/201/refusal) | ✅ | ✅ | ✅* | `client.search` |
| PreBook (NetAmount + requirement flags) | ✅ parse | ✅ | ⚠️ flags **parsed, not enforced** (pre-orchestration) | `schemas.parse_prebook` |
| **Corporate PAN classification** | ✅ (Phase 1) | ✅ 35 tests | ⚠️ **not wired to Book — IsCorporate field unconfirmed** | `tbo_hotel/pan.py` |
| Book (hold vs voucher; **never retried**) | ✅ client | ✅ no-retry timeout | ⚠️ orchestration added separately | `client.book` |
| **GetBookingDetail after success & timeout** | ✅ client | ⚠️ orchestration added separately | ⚠️ | `client.get_booking_detail` |
| GenerateVoucher (before Last Cancellation Date) | ✅ client | ⚠️ | ⚠️ deadline guard added separately | `client.generate_voucher` |
| SendChangeRequest (cancel, async) | ✅ client | ⚠️ | ⚠️ | `client.send_change_request` |
| GetChangeRequestStatus (poll to Processed=3) | ✅ parse | ⚠️ | ⚠️ | `client.get_change_request_status` |
| Cancellation deadline (`LastCancellationDate`) | ✅ parsed | ⚠️ | ⚠️ | `schemas._rooms_last_cxl` |

## C. Implementation gap report

**Missing (must build for hotel certification):**
1. **Hotel booking orchestration service** — the hotel analogue of
   `tbo_flight_booking_service` + `tbo_reservation_service`. Without it,
   Book/Voucher/GetBookingDetail/Cancellation never run. **Primary blocker.**
2. **GetBookingDetail reconciliation** after successful **and** timed-out hotel
   Book/Voucher — transport is no-retry-safe, but no caller performs it.
3. **Corporate PAN → Book wiring** — classifier ready; `IsCorporate` payload
   field unconfirmed (see F).

**Partial (present but not enforced/wired):**
4. PreBook flag enforcement (PanMandatory/PassportMandatory/name rules) before Book.
5. NetAmount-from-PreBook enforcement at Book (snapshot + block on `IsPriceChanged`).
6. Voucher-before-`LastCancellationDate` guard; cancellation polling to Processed.
7. City→HotelCode resolution feeding Search; static-content refresh/cache.
8. Flight **PAN & GST at Book**; GetAgencyBalance pre-ticket check; ReleasePNR.

**Untested (feature exists, no coverage before this phase):** hotel
static-content calls; hotel reconciliation; voucher; change-request; cancellation
deadline; VerifyPrice (Status 3); flight GetCancellationCharges / GetAgencyBalance
/ ReleasePNR; hotel payment→voucher money-safety.

## D. UAT test execution plan (once sandbox hosts + IP + creds are live)

**Pre-flight:** set `TBO_*` in `backend/.env` (never committed) → confirm
`Authenticate` returns a TokenId (mask password) → verify `EndUserIp` accepted.

**Flights** (per LCC and Non-LCC): Search → FareRule → FareQuote (record IsLCC,
flags, OfferedFare) → SSR → Book/Ticket → GetBookingDetails; a **write-timeout
drill** (no retry, resolve via `GetBookingDetails(TraceId)`); a **price-change
drill** (refuse at new price); cancellation GetCancellationCharges →
SendChangeRequest (store ChangeRequestId) → GetChangeRequestStatus → refund from
`RefundedAmount`.

**Hotels** (needs C.1 orchestration): CountryList → CityList(IN) →
TBOHotelCodeList → HotelDetails (confirm static-host auth first) → Search →
PreBook → **PAN cases** (personal + each corporate type + invalid; PanMandatory /
PanCountRequired before Book) → **Hold** (`IsVoucherBooking=false` → GetBookingDetail
→ GenerateVoucher before LastCancellationDate) and **Voucher** (`true`) →
**write-timeout drill** (no retry, resolve via GetBookingDetail) → cancellation
SendChangeRequest → poll GetChangeRequestStatus to Processed → refund from
`RefundAmount`.

## E. Certification evidence / log collection plan

> **Update 2026-12-10 — built.** `app/integrations/tbo/capture.py` records full
> request/response JSON (TokenId/Password masked) only inside an explicit
> recording, and `backend/scripts/tbo_hotel_certification.py` runs TBO's 8 hotel
> cases (Search → PreBook → Book → GetBookingDetail, 120 s Pending recheck) into
> `tbo-certification/<timestamp>/case-NN-<scope>/` with a summary per case and an
> `INDEX.md`. Dry run (no Book) unless `--execute`. Tested against mocks only
> (`tests/test_tbo_hotel_certification.py`); not yet run against TBO UAT.

**Available substrate:** every TBO HTTP call emits a structured line + a
`SupplierApiCall` DB row (migration 0105) via `supplier_log_service.record` —
supplier, operation, status, duration, **correlation id**, sanitized detail
(password redacted by `safe_detail`).

**Gap:** that telemetry **deliberately omits request/response bodies**
(PII/credential safety). TBO certification normally wants **full request +
response JSON per test case**. For the UAT window:
- a **certification capture mode** (toggle) that saves each call's full
  request/response JSON per case **with `TokenId`/`Password` masked**, or run the
  flows from TBO's **Postman collection** and export the transcripts;
- per case, collect: timestamped request JSON (secrets masked), response JSON,
  the key IDs (TraceId, ResultIndex, PNR, BookingId, ChangeRequestId), the
  correlation id, and the matching `SupplierApiCall` rows;
- index evidence by the A/B checklist IDs so each scenario maps to one bundle.

## F. Questions requiring TBO confirmation

1. **Hotel `IsCorporate` Book field:** exact **name and location** — booking-level,
   `HotelRoomsDetails`, or per-`HotelPassenger`? Boolean `IsCorporate`, or derived
   from PAN by TBO? *(Classifier is built and blocked on this.)*
2. **Static-content host auth** (`api.tbotechnology.in`: CountryList / CityList /
   TBOHotelCodeList / HotelDetails): HTTP Basic, TokenId in body, or none? Same
   credentials? Does it need a whitelisted `EndUserIp`?
3. **Sandbox/UAT base URLs** for all five hosts (the Postman collection).
4. **Whitelisted `EndUserIp`:** which server egress IP to register.
5. **UAT API password + B2B password** (23-Nov email) and which call uses which.
   Confirm `ApiIntegrationNew` / `Jackpot` apply to **both** flight and hotel;
   confirm `HYDJ389` is production-only.
6. **Hotel success `Status.Code` set** (we treat 200 OK, 201 empty) — confirm
   against live Swagger.
7. **TokenId validity window** — our cache is calendar-day; confirm TBO's expiry.
8. **PreBook `PanCountRequired` semantics** (integer count vs boolean) and the
   name-length/char rules to enforce.
9. **Flight PAN & GST at Book** — exact field names/placement
   (`IsPanRequiredAtBook`, `GSTCompany*`).
10. **Parallel-request limit** (hotel detail retrieval) and **static-data refresh
    cadence** — not inventing these.
11. **Required certification scenario list & evidence format** — flows, PNR count,
    LCC vs Non-LCC, hotel hold vs voucher, whether cancellation/refund must be
    exercised in sandbox and how refunds are simulated.
12. Share the **hotel API integration guide / Swagger** (absent here) so the hotel
    enums can be certified rather than assumed.

---

**Missing UAT inputs blocking live verification:** sandbox host URLs · whitelisted
egress IP · UAT API/B2B passwords · hotel static-host auth scheme · `IsCorporate`
field · hotel integration guide/Swagger.
