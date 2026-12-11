# TBO Flights — Phase 1 final review, questions for TBO, local QA checklist (9 Dec 2026)

Review of the current working tree (uncommitted). No code was changed by this review. No Book, Ticket,
GetBookingDetails or cancellation call has ever been made: the UAT capture folder contains only
Authenticate (5), Search (27), FareRule (4), FareQuote (4) and SSR (4).

Evidence sources, in order of authority:

1. **Real TBO UAT captures**, 5 Dec 2026 — `backend/tbo_cert_logs/sample/` (copied byte-for-byte, SHA-1 verified,
   into `backend/tests/fixtures/tbo_uat/`): SSR for SG 603 DEL–BOM (LCC), FareQuote for 2 adults + 1 child +
   1 infant, FareRule for fare basis USAV. Plus 27 Search request/response pairs in `tbo_cert_logs/`.
2. **The audit's reading of TBO's own API web pages** — `docs/TBO_LIVE_GAP_AUDIT_2026-12-08.md`.
3. **`docs/TEKTRAVELS_FLIGHT_API_SPEC.pdf`** — an *internal* reference "Prepared for JackpotsWorld Tours &
   Travels", v1.0, 16 Sep 2026. Examples are placeholders and large responses are shortened. Useful, but
   secondary: where it conflicts with (1) or (2) it is not relied on.

---

## 0. Update — later on 9 Dec (UAT Ticket run + ticketed-detection fix)

- **Real UAT Ticket / GetBookingDetails now exist** (`backend/tbo_cert_logs/sample_full*`, ~07:11–07:17 UTC),
  made by the sample-case script with `--book --ticket` (not by this review). Two attempts issued tickets
  (PNR + 4 ticket numbers); two were refused: ErrorCode 23 "Unable to book from supplier side" and ErrorCode 2
  "Booking already exists for the same criteria (PNR: …)".
- **Defect found and fixed:** on every issued ticket TBO returns `FlightItinerary.Status` **5**,
  `TicketStatus` **1** and `Passenger[].Ticket.Status` **"OK"**. Our check accepted only Status 1 and
  "Ticketed", so a really ticketed booking read as *not* ticketed — after payment the sweep would have kept it
  pending forever and re-sent Ticket every pass. Fixed (`_is_ticketed`: status 1 or 5, TicketStatus 1 when
  present, PNR + BookingId, ticket number with an issued status on every passenger); status 5 relabelled
  "Ticketed" (was "Flown"). A Ticket refused as "already exists" is now resolved through GetBookingDetails
  (TraceId, then the PNR in TBO's message + lead name) instead of being re-sent. Tests:
  `backend/tests/test_tbo_ticketing_uat.py` on scrubbed copies of those real responses.
- **B2 is now switched ON** (edit made outside this review, 12:25): `passengers_to_book` splits each per-type
  total by `PassengerCount`, citing TBO's **Sample Verification** page ("1000 for 2 passengers = 500 each").
  The strict expected-failure test was turned into a normal test, so a full run no longer shows "1 xfailed".
  Rounding of uneven splits is still a question (Q3).
- **Q4/Q5 partly answered by evidence:** Status 5 = ticketed; `Ticket.Status` "OK"; `TicketStatus` 1 = success.
  **Q17 partly answered:** the real responses carry a passenger field named **`PAN`** (not yet sent by us).
- Also added outside this review (12:25): child/infant titles sent as `Mstr`/`Miss`; a price change at Ticket
  is re-sent once with `IsPriceChangeAccepted` unless the new fare is higher than what was shown;
  `IsPriceChanged` / `IsTimeChanged` / `SSRDenied` are parsed (`SSRDenied`, `IsTimeChanged` not acted on yet).

## 1. What is verified, and how

| Feature | Real UAT capture | Mock / unit tests only | Not verified end to end |
|---|---|---|---|
| Offer handle fits storage (B1) | ✅ real handle is 1,221 chars; column is 2,000 | | |
| SSR parsing: placeholders removed, labels, prices, availability | ✅ SSR fixture (189 seats, 19 meals, 9 bags) | | |
| Seat map / meals / baggage shown to the customer | ✅ frontend conversion run on the SSR fixture | | Not clicked through in a browser against live data |
| SSR pricing and validation (taken / unknown / duplicate seat, unknown or placeholder code) | ✅ priced from the SSR fixture (2A ₹300, 2B ₹99, EB03 ₹1,800) | | |
| Chosen extras placed in the LCC Ticket passenger (`SeatDynamic` / `MealDynamic` / `Baggage`, verbatim) | ✅ objects taken from the SSR fixture | Ticket call itself is a fake client | ❌ never sent to TBO |
| Non-LCC extras (`Meal` / `Seat` from `Meal` / `SeatPreference`) | ❌ no non-LCC SSR capture exists | unit test only | ❌ |
| FareQuote requirement flags parsed (PAN, passport, full passport, GST, GSTAllowed) | ✅ FareQuote fixture (all false in this fare) | true-flag paths unit-tested | |
| Booking refused when a flag's requirement is missing; lead address required | | ✅ unit tests | ❌ never tried against a fare with a true flag |
| Fare rules text (HTML breaks removed) | ✅ FareRule fixture | | |
| Fare-confirmed / price-changed strip | flag seen true in the real FareQuote (`IsPriceChanged: true`) | ✅ frontend test | |
| B2 per-passenger fare | ✅ evidence (see §2.1) | prepared split unit-tested, **switched off** | ❌ |
| Search (one-way) mapping, duration incl. layover, seats left, terminals | ✅ Search captures (adapter tests use captured shape) | | |
| Search filters non-stop / preferred airlines | | ✅ request-body unit test | ❌ not captured |
| Return / international return | domestic return only (§2.4) | | ❌ international never captured |
| Book / Ticket / GetBookingDetails / ticket numbers / TicketIds / invoice no. | ❌ no capture | ✅ fake client | ❌ |
| Payment → held → sweep → ticketed → e-ticket | ❌ | ✅ fake client + test DB | ❌ |
| Cancellation (TicketIds, change-request status labels) | ❌ | ✅ fake client | ❌ |
| Migration 0111 (was 0110) | — | ✅ offline Postgres DDL generated; single head; models match | ❌ not applied to a real database |
| Asset versions | — | ✅ `verify_asset_versions.py`: 991 references, 0 stale | |

Test totals on this tree (last full runs): backend **3206 passed, 33 skipped, 1 expected failure (B2), 0 failed**;
`frontend/tests` **30/30**; `tests/js` **157/157**. Re-run for this review: 117 targeted backend tests + the
frontend Phase-1 test, all passing.

---

## 2. Open items investigated

### 2.1 B2 — per-passenger fare in Book/Ticket  (NOT activated)

- **Current behaviour (production default):** each passenger's `Fare` is the whole `FareBreakdown` entry for
  their passenger type.
- **UAT evidence:** for 2 adults + 1 child + 1 infant, the adult entry is `PassengerCount 2, BaseFare 5816,
  Tax 1998, YQTax 1198`. Per-type BaseFares sum to the offer BaseFare (5816 + 2326 + 1666 = **9808**), taxes to
  the offer Tax (1998 + 969 + 713 = **3680**). So each entry is a **total for all passengers of that type**.
  With today's mapping two adults would each declare ₹5,816 (₹11,632) instead of ₹2,908 each.
- **Conflicting guidance:** the internal spec says "Copy the matching entry into each passenger object", but
  every example in it has `PassengerCount: 1`, where copying and dividing are identical.
- **Prepared, off:** `mapper.per_passenger_fare()` divides BaseFare, Tax, YQTax, TransactionFee,
  AdditionalTxnFeeOfrd/Pub, AirTransFee by `PassengerCount` (2 dp). A strict expected-failure test flags the day
  it is switched on.
- **Not covered either way:** the offer-level `OtherCharges` (₹5.31 here, `ChargeBU OTHERCHARGE`) is in
  `OfferedFare` but in no breakdown entry; `PGCharge`; rounding remainders. → Questions Q1–Q3.

### 2.2 B4 — booking status codes

- **Sources disagree on the labels:** internal spec and our table: `0 Failed, 1 Successful, 2 Not saved,
  3 Not created, 4 Not allowed, 5 Flown, 6 Partially cancelled, 7 Cancelled`. Audit's reading of TBO's Book
  page: `0 NotSet, 1 Successful, 2 Failed, 3 OtherFare, 4 OtherClass, 5 BookedOther, 6 NotConfirmed`.
- **Impact today is limited:** the "ticketed" decision uses only `Status == 1` (agreed by both) plus a ticket
  number and `Ticket.Status` on every passenger. Other codes only change the admin label.
- **No capture exists** of Book, Ticket or GetBookingDetails. → Q4–Q6.

### 2.3 B5 / B8 — what the customer pays  (held by business decision)

- **Today:** the customer pays the demo-formula base fare + taxes, plus SSR extras priced from TBO. TBO's
  `OfferedFare` is stored as `supplier_total_amount` and only used to detect a price change at checkout.
- **UAT evidence:** in this fare `PublishedFare = OfferedFare = ₹13,493.31` and Commission / PLB / Incentive /
  TDS are all 0; `OfferedFare` = BaseFare + Tax + OtherCharges. So this capture cannot show how the two fares
  differ when commission is earned.
- **Consequence while held:** the amount charged and the amount TBO debits differ, and TBO's `OfferedFare` after
  Ticket includes the extras ("final net amount debited, including extras" — internal spec). → Q7–Q9 (for TBO)
  plus the business decision on selling price and markup.

### 2.4 Return and international return

- **Site today:** a round trip is two separate `JourneyType 1` searches (two TraceIds).
- **UAT evidence:** all 27 Search captures are domestic DEL–BOM. A `JourneyType 2` (domestic return) search
  returned **two legs: 111 outbound offers (`OB…`) and 60 return offers (`IB…`)**, each with its own ResultIndex.
  No international search was ever captured.
- **Code gap:** `parse_search` flattens all legs into one list; if the site ever sent `JourneyType 2`, outbound
  and return offers would be mixed. Not activated. → Q10–Q12.

### 2.5 Multi-leg (round trip / multi-city) booking

- The booking stores **only the first leg's** offer handle, so the sweep would ticket **only the outbound** leg.
- Each leg's extras are priced from that leg's own SSR, but ticketing attaches all extras against the first
  leg's SSR: a code that exists only on leg 2 makes the booking stay held (safe); a code that exists on both
  legs would be attached to leg 1 only.
- The test "every journey type reaches ticketed" passes only because it uses a single handle and a fake client.
- **Not activated. Needs the answers to Q10–Q12 first.**

### 2.6 Payment → ticketing

- **Only automatic Book/Ticket path:** the payment sweep → `resolve_held_tbo_bookings` → `reserve()`.
- **Runs only when:** `FLIGHT_SUPPLIER=tbo` with credentials, `PAYMENT_SWEEP_ENABLED` on (default), and a booking
  holds a captured payment. It never runs under `demo` or `mock`.
- **Not handled yet** in the Ticket response: `IsPriceChanged` (nothing is issued unless
  `IsPriceChangeAccepted`), `IsTimeChanged`, `SSRDenied` (an extra refused on an otherwise issued ticket), and
  `Ticket.Status` / in-progress handling. An unticketed response safely stays held; an issued ticket with a
  refused extra would not be noticed.
- **Not wired:** `GetAgencyBalance` check before taking payment (the internal spec recommends it).
- → Q13–Q16.

### 2.7 New gaps found in this review (not fixed — awaiting approval)

Per the internal spec's Book passenger table (to be confirmed by TBO, Q17–Q19):

1. **`CountryName` "required"** — never collected or sent.
2. **`Nationality` "two-letter code, required on international"** — the form sends a country name ("India").
3. **Lead `ContactNo` and `Email` "required"** — the form leaves the lead's mobile and email optional and
   bookings don't enforce them for a supplier offer.
4. **PAN** — the field name for PAN in the Air Book request is not given anywhere we have, including the
   internal spec's passenger table. PAN is collected and enforced but **not sent**.
5. **Hosts:** `backend/.env` has UAT-era TBO credentials set but no `TBO_*_BASE_URL`, so it uses the defaults
   `api.tektravels.com` / `Sharedapi.tektravels.com` — the hosts the UAT captures were made on, but which
   `config.py` labels "documented production hosts". → Q20.

---

## 3. Questions for TBO's API team

Evidence files referenced are in `backend/tests/fixtures/tbo_uat/` (no credentials or personal data in them).
Please do not forward the TraceId / ResultIndex values.

**Fares (B2, B8)**

- **Q1.** In FareQuote `FareBreakdown[]`, are `BaseFare`, `Tax`, `YQTax` and the fee fields the **total for
  `PassengerCount` passengers** of that type? *Evidence:* `farequote_response_2adt_1chd_1inf.json` — adult entry
  `PassengerCount 2, BaseFare 5816`; per-type BaseFares sum to the offer BaseFare 9808 and taxes to 3680.
- **Q2.** In the **Book (non-LCC)** and **Ticket (LCC)** request, what must each passenger's `Fare` object
  contain for 2 adults: the per-passenger share (₹2,908 each) or the per-type entry as returned (₹5,816 each)?
  Exactly which keys are required, and should `PassengerCount` be included? Please send a sample request for
  2 adults + 1 child.
- **Q3.** If a per-type amount does not divide evenly, how should the remainder be allocated? Where should the
  offer-level `OtherCharges` (₹5.31 here, `ChargeBU OTHERCHARGE`) and `PGCharge` go in the per-passenger Fare?
- **Q7.** For a B2C seller, which figure is TBO's selling basis: `PublishedFare` or `OfferedFare` (plus our
  markup)? Is there a minimum selling price for air, like hotels' `RecommendedSellingRate`? *Evidence:* in this
  fare both are ₹13,493.31 and commission/PLB/incentive are 0 — when do they differ?
- **Q8.** Is the post-Ticket `FlightItinerary.Fare.OfferedFare` the amount debited from our deposit, including
  SSR extras?
- **Q9.** Must we call `GetAgencyBalance` before every Ticket, and what happens to a Ticket call when the
  balance is short?

**Booking status (B4)**

- **Q4.** Please confirm the exact enum for `Response.Status` (Book, Ticket) and `FlightItinerary.Status`
  (GetBookingDetails). We have two versions: `0 Failed, 1 Successful, 2 Not saved, 3 Not created, 4 Not
  allowed, 5 Flown, 6 Partially cancelled, 7 Cancelled` and `0 NotSet, 1 Successful, 2 Failed, 3 OtherFare,
  4 OtherClass, 5 BookedOther, 6 NotConfirmed`.
- **Q5.** The values of `Passenger[].Ticket.Status` (we accept "Ticketed"), and the `TicketStatus` values on
  Ticket — in particular how to recognise "in progress" so we keep polling instead of failing.
- **Q6.** Please send a sample UAT Book, Ticket and GetBookingDetails response (LCC and non-LCC).

**Return, international, multi-leg**

- **Q10.** Domestic return: our `JourneyType 2` search returned two legs (`OB…` and `IB…` ResultIndexes). To
  book it, do we FareQuote / SSR / Ticket each ResultIndex separately (two PNRs) or can they be combined?
- **Q11.** International return: does `JourneyType 2` return a single combined ResultIndex covering both
  directions? Is a combined fare required for some carriers (certification case 5)?
- **Q12.** Multi-city (`JourneyType 3`): one ResultIndex for the whole journey, or one per sector?

**SSR**

- **Q13.** What do the SSR `Description` values mean (UAT shows `2` on every seat, meal and bag)? Several real
  meals have `Price 0` and are not `NoMeal` (e.g. VGS1, VGML) — are they free/included, or unpriced?
- **Q14.** Ticket (LCC): is it correct to send the selected SSR objects **verbatim** in `SeatDynamic`,
  `MealDynamic` and `Baggage` on each passenger? Can infants carry meals or baggage? For a connection, one entry
  per segment?
- **Q15.** Non-LCC: what is the SSR response shape (we have no capture), and what goes in `Meal` / `Seat` on
  Book?
- **Q16.** How should we handle `SSRDenied`, `IsPriceChanged` and `IsTimeChanged` on the Ticket response, and
  is `IsPriceChangeAccepted` a retry of the same Ticket call?

**Passengers**

- **Q17.** What is the **field name for PAN** in the Air Book / Ticket passenger object, and is it required for
  every passenger (including children / infants) when `IsPanRequiredAtBook` / `IsPanRequiredAtTicket` is true?
- **Q18.** Are `AddressLine1`, `City`, `CountryCode`, `CountryName`, `ContactNo` and `Email` required on every
  passenger or only the lead? Is `CountryName` checked against a list?
- **Q19.** `Nationality`: two-letter ISO code on all flights, or only international? Same for
  `PassportIssueDate` format.

**Environment**

- **Q20.** Please confirm the UAT and production hosts. Our UAT calls used `api.tektravels.com` and
  `Sharedapi.tektravels.com`, which our configuration labels "production". Is the environment decided by the
  ClientId/UserName on shared hosts?

---

## 4. Local QA checklist (mock supplier — no real Book or Ticket)

### 4.0 Safety preconditions — check before every session

- [ ] `backend/.env` has **`FLIGHT_SUPPLIER=mock`** (or unset = demo). **Never `tbo`** without written approval:
      the TBO credentials in `.env` are set, the default hosts are used, and the payment sweep would Book/Ticket
      any paid held booking automatically.
- [ ] `DEPLOYED` is unset (mock is refused on a deployed host by design).
- [ ] Payments stay `PAYMENT_ENVIRONMENT=test`. Under `mock` the checkout is refused anyway
      (`supplier_unsupported`), so no payment can be taken.
- [ ] If anyone ever tests `FLIGHT_SUPPLIER=tbo` locally (with approval), also set `PAYMENT_SWEEP_ENABLED=false`.
- [ ] Database is local/disposable and `alembic upgrade head` has run (single head `0111_flight_tbo_fields`, after `0110_cab_booking`).

### 4.1 Automated gates (run first)

```powershell
cd C:\Users\ADMIN\JackPots-Fresh\backend; $env:JWT_SECRET_KEY="test-secret"; .\venv\Scripts\python.exe -m pytest -q -rxX
```
```powershell
cd C:\Users\ADMIN\JackPots-Fresh; node --test frontend/tests/*.test.js; node --test tests/js/*.test.mjs
```
```powershell
cd C:\Users\ADMIN\JackPots-Fresh; backend\venv\Scripts\python.exe tests\verify_asset_versions.py
```
Expect: backend 0 failed (run with `FLIGHT_SUPPLIER=demo` if your `.env` sets `tbo`); frontend 30/30 and 157/157; "0 stale".

### 4.2 Search

- [ ] `GET /api/customer/suppliers` → `{"flights": "mock", ...}`.
- [ ] Search HYD → DEL, 1 adult: 6 results, each labelled sample/mock; the "Sample supplier data" bar shows.
- [ ] Connecting result shows duration including the layover (e.g. 3h 30m for the 210-minute row) and 1 stop.
- [ ] Seats-left, terminals (T1/T2) and fare family ("Value"/"Saver") are present in the API response.
- [ ] `&direct=1` and `&airlines=6E` are accepted (mock ignores them; no error).
- [ ] Missing destination → 400, not 500.
- [ ] Switch `FLIGHT_SUPPLIER` back to unset → the demo board returns, unchanged.

### 4.3 Flight selection and fare confirmation

- [ ] Open a result: the first booking step shows **"Fare confirmed with the airline — airline total ₹…"**.
- [ ] **Airline fare rules** expands to plain text (no `<br />`, no trailing "None").
- [ ] For an offer whose mock flags require PAN or GST, the strip says "This fare needs: PAN / GST details".
- [ ] `GET /api/customer/flights/revalidate?offer_id=<handle>&shown_amount=1` → **409** (price changed).
- [ ] Same fare-rules / revalidate / ancillaries URLs under the demo provider → **404**.

### 4.4 Passenger details

- [ ] A **"Supplier requirements (PAN / address)"** section appears for the mock offer and **not** for a demo
      flight.
- [ ] PAN `abcde1234f` is accepted and stored uppercase; `NOTAPAN` is rejected.
- [ ] Booking without the lead's address / city / country code → refused with a message naming them.
- [ ] For an offer requiring PAN, an adult without PAN → refused; an infant without PAN → allowed.
- [ ] GST block captures GSTIN + company; GST-mandatory offer without GST → refused.
- [ ] Frequent flyer: picking an airline name stores it, but it is **not** sent to TBO (only 2-letter codes are).

### 4.5 SSR (seats, meals, baggage)

- [ ] Seat map starts at **row 1**; no "NoSeat"; taken seats disabled; prices from the mock SSR.
- [ ] Meals show real names (e.g. "Cucumber, tomato & cheese sandwich"), never "2"; no "NoMeal".
- [ ] Baggage shows "5 kg extra baggage", "15 kg extra baggage"; no "NoBaggage".
- [ ] Picking a seat/meal/bag updates the fare summary with the SSR price (not the demo catalogue price).
- [ ] Two travellers on the same seat → refused ("selected twice").
- [ ] Infant has no seat selector.

### 4.6 Booking creation

- [ ] Create the booking: response 201, status **pending**, PNR **null**.
- [ ] In the database: passengers have `pan`, `passport_issue_date`, `address_line1`, `city`, `country_code`
      as entered; `seat_number` set; add-on rows carry the SSR codes and SSR prices.
- [ ] Under mock, `supplier` / `supplier_offer_id` are **empty** (only stored under `tbo`), and **checkout is
      refused** — expected; nothing beyond this point can run on the mock.
- [ ] Repeat the same submission (same idempotency key) → the same booking, not a second one.

### 4.7 Regression spot-checks (must be unchanged)

- [ ] Demo flight booking end to end (seat map, add-ons, coupon, checkout page) as before.
- [ ] Hotels, packages, visa, insurance customer flows load and quote.
- [ ] Admin booking views open a flight booking with the new nullable columns empty.
- [ ] B2B / merchant portal booking screens (they import none of the changed modules).

---

## 5. Not activated, pending TBO answers or your approval

| Item | Waiting on |
|---|---|
| B2 per-passenger split | Q1–Q3 |
| B4 label changes | Q4–Q6 |
| B5 / B8 selling price | Q7–Q9 + business decision |
| Return / international / multi-leg booking | Q10–Q12 |
| SSR edge cases, non-LCC extras, Ticket response flags | Q13–Q16 |
| Sending PAN; CountryName; Nationality code; lead contact enforcement | Q17–Q19 + approval |
| Base-URL labels / local safety | Q20 |
