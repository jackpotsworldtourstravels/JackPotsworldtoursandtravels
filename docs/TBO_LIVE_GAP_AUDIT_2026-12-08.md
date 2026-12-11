# TBO Flights & Hotels — live gap audit (8 Dec 2026)

Read-only audit. No code or configuration was changed. This file is the only thing written.

## 0. The headline: TBO is not running in production

| Check | Result |
|---|---|
| `GET https://jackpotsworldtours.com/api/customer/suppliers` (public, 8 Dec 2026) | `{"flights":"demo","hotels":"catalogue"}` |
| `render.yaml`, `deploy/docker-compose.yml`, staging compose | Do not set `FLIGHT_SUPPLIER` / `HOTEL_SUPPLIER`; the value comes from the host's `backend/.env` (not read — it holds secrets). The live endpoint above is the authoritative answer. |
| Code defaults (`app/config.py`) | `flight_supplier = "demo"`, `hotel_supplier = "catalogue"` |

So in live production today:

- **Flights**: every search result, fare, seat map, add-on and price is the demo board (`demo_flight_board.py`, `customer_pricing_service.flight_fare`). No TBO call is made.
- **Hotels**: every hotel, room, rate and policy is the database catalogue (`customer_hotel_catalog_service`). No TBO call is made.
- **Every TBO field below is therefore "not live" in production.** The tables grade what happens *if the switch is flipped to `tbo`*, which is what must be complete before go-live.

Legend for the "Status if switched to TBO" column:

| Grade | Meaning |
|---|---|
| WORKS | Implemented and wired end to end (still not live, see §0) |
| PARTIAL | Some of the data or flow is handled, some is dropped or wrong |
| BUILT, NOT WIRED | Adapter/service code exists and is unit-tested with mocks, but nothing calls it |
| DROPPED | TBO returns it; our parser/mapper discards it |
| WRONG | Mapped, but to the wrong value or meaning |
| MISSING | No code at all |

Where a field should go:

| Audience | Meaning |
|---|---|
| Customer | Shown on cards, details, fare summary, ticket/voucher |
| Booking | Collected from, or validated against, the customer during booking; not displayed as such |
| Backend | Needed to call TBO correctly; never shown |
| Admin/Finance | Ops desk, reconciliation, invoices, margin |
| Compliance | Legal/regulatory (PAN, GST, passport, TCS/TDS) |

## 1. Sources used

- TBO Air docs, read 8 Dec 2026: `https://apidoc.tektravels.com/flight/` → Search, Authentication, FareRule, FareQuote, SSR, Book, Ticket, GetBookingDetails, ReleasePnrRequest, SendChangeRequest, GetChangeRequestStatus, GetCancellationCharges, Certification (`.aspx`). Not read: Search V11, FareRule V11, Upsell, Calendar Fare, Price RBD, Advance Search, Air Amendment, SampleVerification, the CheckList archive.
- TBO Hotel docs, read 8 Dec 2026: `https://apidoc.tektravels.com/hotelnew/` → Authentication, HotelSearch, HotelPreBook, HotelBook, HotelGetbookingdetail, HotelGenerateVoucher, HotelSendChange, HotelGetChangeRequestStatus, hoteldetails, tbohotelcodelist. Not read: CountryList, CityList, HotelCodes, Certification, HOTEL VALIDATION, de-dupe variants.
- Real UAT responses captured on 5 Dec 2026: `backend/tbo_cert_logs/sample/` (Search, FareRule, FareQuote, SSR). These contain fields that the v10 doc pages do not list (e.g. `MiniFareRules`, `FareClassification`, `NoOfSeatAvailable`, `IsPanRequiredAtBook`, `SpecialServices`). Where a field is only evidenced by the UAT JSON it is marked "(UAT)".
- Code: `backend/app/integrations/tbo/*`, `backend/app/integrations/tbo_hotel/*`, `services/flight_supplier_service.py`, `services/tbo_flight_booking_service.py`, `services/tbo_reservation_service.py`, `services/supplier_guard.py`, `services/hotel_supplier_service.py`, `services/tbo_hotel_booking_service.py`, `services/customer_booking_service.py`, `services/customer_pricing_service.py`, `services/customer_hotel_booking_service.py`, `routers/customer_bookings.py`, `routers/customer_hotel_bookings.py`, `models_customer.py`, `schemas/customer_booking.py`, `frontend/assets/js/{travel-data,travel-explore,booking-api,hotel-*}.js`.

---

# FLIGHTS

## 2. Flight flow, stage by stage

| Stage | TBO method | Our code | Status if switched to TBO | Customer sees it? | What's needed |
|---|---|---|---|---|---|
| Auth | Authenticate | `tbo/shared.py` (day token cache) | WORKS (verified on UAT 5 Dec) | — | — |
| Search | Search | `flight_supplier_service._search_tbo` → `/api/customer/flights/search` | WORKS for one-way; PARTIAL overall (see §3) | Yes, cards | Return/multi-city/special fares, filters (§3) |
| Results/filters | — | `travel-explore.js` | PARTIAL: filters run client-side on mapped fields only | Yes | Non-stop/airline/special-fare filters must go to TBO or use real fields |
| Details | (FareRule) | Card "View details" uses `refundable` boolean only | DROPPED | Generic text only | Route + UI for FareRule / MiniFareRules |
| Fare rules | FareRule | `client.fare_rule`, `tbo_flight_booking_service.fare_rules`, `flight_supplier_service.fare_rules` | BUILT, NOT WIRED (no route) | No | `GET /flights/fare-rules` + UI panel |
| Revalidation | FareQuote | Called only inside `supplier_guard.assert_supplier_ready` when the payment checkout opens | PARTIAL | No (only a generic "not available" refusal) | Call at flight selection; show new price; read FareQuote flags |
| Booking page | — | `booking-api.js` → `/bookings/quote`, `/bookings` | **BROKEN**: `FlightInput.flight_key` max 80 chars; TBO handle is ~1,300 chars → HTTP 422 | Error | Store handle server-side or widen column/field |
| Pricing | — | `customer_pricing_service.quote()` uses the demo fare formula from the flight number | **WRONG** for TBO: price ≠ TBO fare | Wrong ₹ | Price from FareQuote (+ markup) |
| Passengers | (Book/Ticket fields) | `PassengerInput`, `CustomerBookingPassenger` | PARTIAL (§5) | Form | Address, PAN, passport issue date, GST pass-through, name rules |
| Add-ons | SSR | `tbo_flight_booking_service.ancillaries`, `flight_supplier_service.seat_map` | BUILT, NOT WIRED; site uses demo seat map + demo add-on catalogue | Demo data | Route SSR to seat/meal/baggage UI; send choices in Ticket |
| Booking record | — | `create_booking` | **MISSING**: never stores `supplier`, `supplier_offer_id`, `supplier_total_amount` | — | Persist offer handle + TBO price |
| Payment | — | `/bookings/{ref}/checkout` | Refused for TBO (`supplier_offer_missing`) because of the row above | Error | Follows from the two fixes above |
| Book/Ticket | Book, Ticket | `tbo_reservation_service.resolve_reservation` → `tbo_flight_booking_service.reserve` | BUILT, NOT WIRED (nothing calls `resolve_reservation`) | — | Call after payment capture |
| Ticket record | GetBookingDetails | `reserve()` reads it | PARTIAL: PNR saved; ticket numbers, invoice no. not stored | PNR only | Store per-passenger ticket numbers, invoice no. |
| E-ticket | — | `eticket_service.py` (own QR token) | PARTIAL: shows our booking + PNR only | Partial | Add ticket numbers, terminals, baggage, fare rules |
| Cancel | GetCancellationCharges, SendChangeRequest | `cancellation_charges`, `request_cancellation` | BUILT, NOT WIRED; customer cancel only changes our DB row | No charge shown | Wire + fix request body (§6) |
| Refund status | GetChangeRequestStatus | `reconcile_cancellation` | BUILT, NOT WIRED; status labels partly WRONG (§6) | No | Wire + fix enum |
| Hold release | ReleasePNRRequest | `client.release_pnr` | BUILT, NOT WIRED | — | Only needed if we hold non-LCC before payment |
| Reissue / date change | SendChangeRequest `RequestType=3`, Air Amendment | — | MISSING | No | Decide scope; read Air Amendment docs |
| Agency balance | GetAgencyBalance | `client.get_agency_balance` | BUILT, NOT WIRED | — | Admin dashboard / low-balance alert |
| Calendar fare, Price RBD, Upsell | Calendar Fare, PriceRBD, Upsell | — | MISSING | No | Optional (cert cases 9–10) |

## 3. Search request parameters

| TBO parameter | Our implementation | Status | Note / action |
|---|---|---|---|
| `AdultCount`, `ChildCount`, `InfantCount` | Sent from `adults/children/infants` | WORKS | Doc limit: 9 pax total — not validated server-side |
| `JourneyType` | Always `1` from the site; round trip = two separate one-way searches | PARTIAL | `2` (Return) needed for international return fares (cert case 5); `3` multi-stop, `5` special return not used |
| `Segments[].Origin/Destination` | Sent | WORKS | — |
| `Segments[].FlightCabinClass` | `schemas.cabin_code` | WORKS | — |
| `Segments[].PreferredDepartureTime` / `PreferredArrivalTime` | Date + `T00:00:00` | WORKS (UAT accepted) | Doc page spells these differently; UAT accepted ours |
| `DirectFlight`, `OneStopFlight` | Builder supports them; `flight_supplier_service` never passes them | BUILT, NOT WIRED | UI "non-stop" filter is client-side only |
| `PreferredAirlines` | Builder supports; not passed | BUILT, NOT WIRED | GDS-only per doc |
| `Sources` | Builder supports; not passed (all sources) | OK by default | Admin may want to exclude sources |
| `ResultFareType` (2 Regular, 3 Student, 4 Armed Forces, 5 Senior Citizen) | Not in builder | MISSING | UI special-fare chips are not wired; these fares also need extra passenger IDs (e.g. student ID for SG) |

## 4. Search / FareQuote result fields

"API" = returned by `/api/customer/flights/search`. "Card"/"Details" = shown in `travel-explore.js`.

| TBO field | Parsed? | Our field | Reaches UI? | Audience | Gap / action |
|---|---|---|---|---|---|
| `TraceId` + `ResultIndex` | Yes | `id` / `flight_key` / `supplier_offer_id` | API only | Backend | Too long for booking schema/DB (80 chars) → **breaks booking** |
| `Source` | Yes | `supplier_source` | No | Backend | OK |
| `IsLCC` | Yes | `supplier_is_lcc` | No | Backend | OK; FareQuote value is the authority |
| `IsRefundable` | Yes | `refundable` | Details only | Customer | Show badge on card |
| `ResultFareType` | Yes | `fareType` | Card, raw string (e.g. "RegularFare") | Customer | Translate to friendly label |
| `LastTicketDate` | Yes | `supplier_last_ticket_date` | No, not stored | Backend/Admin | Store; use for ops deadlines |
| `Fare.BaseFare`, `Fare.Tax` | Yes | `fare`, `taxes` | Card | Customer | Not used at checkout (demo formula) |
| `Fare.OfferedFare` | Yes | `total` | Card | Customer/Finance | **Decision needed:** we show OfferedFare (agency net) as the customer price. Doc: `PublishedFare` is the gross; commission/PLB/incentive explain the difference. Confirm the selling basis with TBO/finance |
| `Fare.PublishedFare` | Yes | Fallback for `total` only | No | Finance | Store for margin/reconciliation |
| `Fare.YQTax`, `TaxBreakup[]`, `OtherCharges`, `ChargeBU[]`, `ServiceFee`, `Discount`, `PGCharge` (UAT), `CFARAmount` (UAT), `Total*Charges` (UAT) | No | — | No | Customer (tax split) / Finance | Parse; show a tax breakdown in the fare summary; keep the rest for finance |
| `CommissionEarned`, `PLBEarned`, `IncentiveEarned`, `TdsOnCommission`, `TdsOnPLB`, `TdsOnIncentive` | No | — | No | Admin/Finance/Compliance | Store per booking for margin + TDS reconciliation |
| `FareBreakdown[]` (per pax type) | Search: no; FareQuote: yes | Used only to build Book passengers | No | Customer (per-traveller price) / Backend | Show per-pax-type split; see §7 bug B2 |
| `FareBreakdown[].SegmentDetails[].CabinBaggage/CheckedInBaggage` (UAT) | No | — | No | Customer | Per-pax-type baggage (infants get none) |
| `Segments[].Airline.AirlineCode/Name/FlightNumber` | First segment only | `airline`, `flightNumber` | Card | Customer | Connecting flights show only the first flight number |
| `Segments[].Airline.FareClass` | No | — | No | Backend/Admin | Store (booking class) |
| `Segments[].Airline.OperatingCarrier` | No | — | No | Customer | "Operated by" for codeshares |
| `Segments[].Origin/Destination.Airport.Terminal` | Parsed, not returned | — | No | Customer | Show terminal on card/ticket |
| `AirportName`, `CountryCode` | Parsed partly | — | No | Customer / Backend | Airport name on details; country for intl detection |
| `Segments[].DepTime` / `ArrTime` | Yes (first/last) | `departure`, `arrival`, `date` | Card | Customer | No "+1 day" indicator |
| `Segments[].Duration` | Yes | `durationMinutes` = **sum of segment durations** | Card | Customer | **WRONG for connections:** excludes layover. Use `AccumulatedDuration` or first dep → last arr (§7 B3) |
| `GroundTime`, `StopOver`, `StopPoint`, `StopPointArrivalTime/DepartureTime` | No | — | No | Customer | Layover city/time and technical stops are missing |
| `Craft` | No | — | No | Customer (nice-to-have) | Aircraft type |
| `NoOfSeatAvailable` (UAT) | No | `seatsLeft: None` (deliberate) | Card prints an empty "seats left" line | Customer | Use min across segments, or hide the line |
| `Baggage`, `CabinBaggage` | First segment only | `baggage.checkIn/cabin` | Card | Customer | Per-segment for connections |
| `FareClassification.Type` / `Color` (UAT) | No | — | No | Customer | Fare-family name ("Value", "Saver"...) → explains duplicate cards |
| `SupplierFareClass` (UAT) | No | — | No | Customer | Same as above |
| `FareInclusions`, `FareInclusionsList` (UAT) | No | — | No | Customer | What the fare includes |
| `FareRules[].MiniFareRules` (UAT), `Penalty.CancellationCharge/ReissueCharge` (doc) | No | — | No | Customer | Cancellation/change fees before booking |
| `AirlineRemark` / `AirlineRemarks`, `TicketAdvisory` | No | — | No | Customer (if present) | Show as airline notes |
| `IsPanRequiredAtBook` | FareQuote only | `pan_required_at_book` | No | Booking/Compliance | PAN field doesn't exist in flight form |
| `IsPanRequiredAtTicket` (UAT) | No | — | No | Booking/Compliance | Parse + enforce |
| `IsPassportRequiredAtBook/AtTicket` | FareQuote only | parsed | No | Booking | Not enforced; we use our own "international" rule |
| `IsPassportFullDetailRequiredAtBook` | No | — | No | Booking | Needs passport issue date (not collected) |
| `GSTAllowed` (UAT) | No | — | No | Booking/Compliance | Show GST section only when allowed |
| `IsGSTMandatory` | FareQuote only | parsed | No | Booking/Compliance | Enforce GST section |
| `FirstNameFormat`, `LastNameFormat` (UAT) | No | — | No | Booking | Name-entry rules / help text |
| `IsHoldAllowedWithSSR`, `IsHoldMandatoryWithSSR`, `IsBookableIfSeatNotAvailable`, `IsFreeMealAvailable`, `IsCouponAppilcable`, `IsExclusiveFare` (UAT) | No | — | No | Backend | Confirm meaning with TBO; drive SSR/hold logic |
| `ValidatingAirline` | No | — | No | Backend/Ticket | Store |
| `ResultRecommendationType`, `SmartChoiceRanking`, `NonStopFirstRanking`, `FareCombinationId` (UAT) | No | — | No | Unknown | Not in v10 docs — confirm with TBO |
| FareQuote `IsPriceChanged` | Parsed, not used (we compare amounts ourselves) | — | No | Customer | Show "price changed" step |
| FareQuote `FlightDetailChangeInfo`, `ItineraryChangeList` (UAT) | No | — | No | Customer | Schedule change after search |

## 5. Passenger / Book / Ticket fields

Our data path: `PassengerInput` → `CustomerBookingPassenger` → `tbo_reservation_service._passenger_dicts` → `mapper.passengers_to_book`.

| TBO field (Book / Ticket LCC) | Doc | Collected? | Sent to TBO? | Gap |
|---|---|---|---|---|
| `Title`, `FirstName`, `LastName` | Mandatory | Yes | Yes | Middle name is merged into FirstName (OK). No length/character rules from `FirstNameFormat` |
| `PaxType` | Mandatory | Yes | Yes | — |
| `DateOfBirth` | Optional at Book; needed at Ticket for child/infant | Yes | Yes | — |
| `Gender` | Mandatory | Yes | Yes (unknown → omitted) | Omitting a mandatory field will fail |
| `AddressLine1`, `City`, `CountryCode`, `CountryName` | Mandatory | **No** (not in passenger table) | **No** | Collect lead-pax address or map from the customer's address book |
| `ContactNo`, `Email` | Mandatory | Contact passenger only | Only where present | Copy lead contact to every pax if TBO requires it (confirm) |
| `CellCountryCode` | Optional | No | No | Add with mobile |
| `Nationality` | Mandatory | Yes (free text, up to 100 chars) | Yes | TBO expects a code — confirm format |
| `PassportNo`, `PassportExpiry` | Conditional | Yes | Yes | — |
| `PassportIssueDate` | When `IsPassportFullDetailRequiredAtBook` | **No** | No | Add field |
| PAN | When `IsPanRequiredAtBook/AtTicket` | **No** | No | Add field (hotels already have `tbo_hotel/pan.py`) |
| `IsLeadPax` | Mandatory | Yes (`is_contact`) | Yes | — |
| `FFAirlineCode`, `FFNumber` | Optional | **Yes, stored** | **No** | Pass through |
| `GSTCompanyAddress/ContactNumber/Name/Email`, `GSTNumber` | Required when GST mandatory / allowed | **Yes, stored on booking** (`gst_*` columns) | **No** | Pass through to lead pax |
| `Fare{BaseFare,Tax,YQTax,TransactionFee,AdditionalTxnFee*,AirTransFee}` | Mandatory, per passenger | From FareQuote `FareBreakdown` | Yes | See §7 B2 — likely the pax-type total, not per passenger |
| `Baggage[]`, `MealDynamic[]`, `SeatDynamic[]` (LCC) | Optional; free baggage must be selected for FlyDubai/intl LCC | No (demo add-ons) | No | Wire SSR choices |
| `Meal`, `Seat` (non-LCC) | Optional | No | No | Wire SSR |
| `IsPriceChangeAccepted` (Ticket) | Optional | — | No | Handle `TicketStatus=8 PriceChanged` |

Responses:

| TBO response field | Parsed | Stored | Shown | Gap |
|---|---|---|---|---|
| `PNR` | Yes | `customer_bookings.pnr` (via `complete_reservation`) | Yes (My Bookings/e-ticket) | — |
| `BookingId` | Yes | `supplier_order_id` | Admin | — |
| `Passenger[].Ticket.TicketNumber/TicketId/Status` | Yes | **No column** | No | Add per-passenger ticket no. + TicketId (needed for cancellation) |
| `Segments[].AirlinePNR` | No | No | No | Store/show if different from PNR |
| `InvoiceNo`, `InvoiceCreatedOn` | InvoiceNo parsed | No | No | Admin/Finance |
| `SSRDenied`, `SSRMessage` | No | No | No | Tell the customer if a seat/meal was refused; refund it |
| `IsPriceChanged`, `IsTimeChanged` (Book/Ticket) | No | No | No | Must be handled before confirming |
| `TicketStatus` (Ticket) | No | No | No | `InProgress=5` must keep the booking pending, not fail |
| `SegmentAdditionalInfo{FareBasis,NVA,NVB,Baggage,Meal}` | No | No | No | Ticket validity + baggage on the e-ticket |

## 6. Cancellation, refund, amendment

| TBO | Doc requirement | Our code | Gap |
|---|---|---|---|
| `GetCancellationCharges` | `RequestType=1`, `BookingId`, `BookingMode=5` | `get_cancellation_charges_body` matches | BUILT, NOT WIRED — customer never sees a charge before cancelling |
| `SendChangeRequest` | `RequestType` (1 full, 2 partial, 3 reissue), `CancellationType` (1 no-show, 2 flight cancelled, 3 others), **`TicketId` mandatory, all TicketIds for full cancellation**, `Sectors` for partial | `request_cancellation()` sends no `TicketId` (we don't store them) | **WRONG** request (will likely be rejected) + not wired |
| `GetChangeRequestStatus` | `ChangeRequestStatus`: 0 NotSet, 1 Unassigned, 2 Assigned, 3 Acknowledged, 4 Completed, 5 Rejected, 6 Closed, 7 Pending, 8 Other | `reconcile_cancellation` labels: 1 requested, 2 in_progress, 3 pending, 4 completed, 5 rejected | **WRONG** labels for 1–3, missing 6–8; not wired |
| `RefundedAmount`, `CancellationCharge`, `ServiceTaxOnRAF` | Response | Only `RefundedAmount` read | Store all three for the refund ledger |
| Customer cancel | — | `/bookings/{ref}/cancel` only sets our row to cancelled | No TBO call, no refund amount from TBO |
| Partial cancellation (one passenger / one sector) | `RequestType=2` | — | MISSING |
| Reissue / date change | `RequestType=3`; Air Amendment page | — | MISSING (Amendment docs not read) |
| Cut-off | Doc: submit ≥2 h (domestic) / ≥4 h (intl) before airline cutoff | — | Block online cancel inside the cut-off |

## 7. Flight mapping errors found (not just missing)

| # | Where | What's wrong | Effect |
|---|---|---|---|
| B1 | `schemas/customer_booking.py:128`, `models_customer.py` `supplier_offer_id String(80)` | TBO offer handle is ~1,300 chars | Booking page quote/booking returns 422; DB would truncate |
| B2 | `mapper._fare_for_pax_type` | Copies the whole `FareBreakdown` entry for the pax type into each passenger. In UAT, adult entry = `PassengerCount 2, BaseFare 2002` (= 1,001 each) | Each adult would be sent 2× their fare. **Confirm with TBO**, but the numbers indicate per-type totals |
| B3 | `mapper.result_to_flight` | `durationMinutes` = sum of segment `Duration` | Connecting flights show a shorter journey than reality (layover left out) |
| B4 | `schemas.BOOKING_STATUS` | `{0 Failed, 1 Successful, 2 Not saved, 3 Not created, 4 Not allowed, 5 Flown, 6 Partially cancelled, 7 Cancelled}` vs doc Book Status `{0 NotSet, 1 Successful, 2 Failed, 3 OtherFare, 4 OtherClass, 5 BookedOther, 6 NotConfirmed}` | Status label shown to admin can be wrong. Confirm GetBookingDetails status enum with TBO (it may differ from Book) |
| B5 | `customer_pricing_service.quote()` | Prices any flight with the demo formula when supplier ≠ demo | Customer charged a made-up fare |
| B6 | `tbo_flight_booking_service.reconcile_cancellation` | ChangeRequestStatus labels (see §6) | Refund status wrong for 1–3, unknown for 6–8 |
| B7 | `request_cancellation` | No `TicketId` | Cancellation request invalid |
| B8 | Search fare shown = `OfferedFare` | B2C selling basis unclear | Possible under-pricing/compliance issue — business + TBO decision |

---

# HOTELS

## 8. Hotel flow, stage by stage

| Stage | TBO method | Our code | Status if switched to TBO | Gap |
|---|---|---|---|---|
| Static data | CountryList, CityList, TBOHotelCodeList, Hoteldetails | Client methods exist; `Hoteldetails` called per search | PARTIAL | No city → hotel-code resolution and no 15-day static cache (doc recommends) |
| Search | Search | `hotel_supplier_service.search_site_hotels` → `/api/customer/hotels/search` | **BROKEN**: requires `hotel_codes` + `guest_nationality`; the site sends only a destination → HTTP 400 | Resolve codes from city; take nationality from the form (no hardcoding) |
| Results | — | `mapper.option_to_search_result` | PARTIAL (§9) | — |
| Details page | Hoteldetails | `hotel-details.js` calls `GET /hotels/{id}` (DB catalogue); no branch for `tbo:` ids | MISSING for TBO | TBO detail + rooms endpoint |
| Room selection | Search rooms | `hotel-rooms.js` reads catalogue fields (`meal_plan`, `bed_type`, `size_label`, `price`) | MISSING for TBO | Render TBO rooms (BookingCode, Inclusion, policies) |
| Revalidation | PreBook | `tbo_hotel_booking_service.prebook` + `validate_booking` (PAN, passport, name length) | BUILT, NOT WIRED | Call on room select; show price/policy change |
| Guests | Book `HotelPassenger` | `hotel-guests.js`, `mapper.rooms_to_book` | PARTIAL (§10) | — |
| Pricing | — | `customer_hotel_booking_service._price_stay` from DB room | WRONG for TBO | Price from PreBook `NetAmount` (+ markup, not below `RecommendedSellingRate`) |
| Booking record | — | `create_booking` (catalogue room id) | MISSING supplier fields; migration-0101 columns exist but are never written | Persist BookingCode, NetAmount, policies |
| Book | Book | `tbo_hotel_booking_service.reserve` | BUILT, NOT WIRED | Call after payment |
| Voucher | GenerateVoucher | `generate_voucher`, `enforce_voucher_before_deadline` | BUILT, NOT WIRED | Needed only for hold bookings |
| Booking detail | Getbookingdetail | `reconcile_booking` | BUILT, NOT WIRED | Pending-status polling (doc: retry after ~120 s) |
| Cancel | SendChangeRequest (`RequestType=4`) | `request_cancellation` | BUILT, NOT WIRED | Customer cancel never reaches TBO |
| Refund | GetChangeRequestStatus | `reconcile_cancellation`; enum `{0 NotSet,1 Pending,2 InProgress,3 Processed,4 Rejected}` matches doc | BUILT, NOT WIRED | — |
| Amendment | — | — | MISSING | Not in the hotel pages read; confirm with TBO |
| De-dupe | De-dupe methods | — | MISSING | Doc says de-dupe is mandatory for certification |

## 9. Hotel Search / PreBook / static fields

| TBO field | Parsed? | Our field | Reaches UI? | Audience | Gap / action |
|---|---|---|---|---|---|
| `HotelCode` | Yes | `supplier_hotel_code`, `id = tbo:<code>` | API | Backend | Detail page can't resolve it |
| `Currency` | Yes | `currency` | API | Customer | — |
| `Rooms[].Name[]` | Yes | `rooms[].name` | Results API only | Customer | Not rendered (rooms page is catalogue-only) |
| `Rooms[].BookingCode` | Yes | `booking_code` | API | Backend | Not persisted on booking |
| `Rooms[].Inclusion` | No | — | No | Customer | What's included |
| `Rooms[].MealType` | Yes | `mealPlan`, `meal_plans` | Results | Customer | Map enum (`Breakfast_For_2`...) to friendly text |
| `Rooms[].IsRefundable` | Yes | `refundable`, `free_cancellation` | Results ("Free cancellation available") | Customer | Card claims free cancellation if *any* room is refundable — show per room |
| `Rooms[].CancelPolicies[]{Index,FromDate,ChargeType,CancellationCharge}` | Yes | `cancelPolicies` | **No** | Customer | Must be shown before booking |
| `Rooms[].DayRates` | No | — | No | Customer (night-by-night) | Optional |
| `Rooms[].BasePrice`, `TotalFare`, `TotalTax` | Yes | `baseFare`, `total`, `taxes`; `pricePerNight` = cheapest total ÷ nights | Card | Customer | — |
| `Rooms[].RecommendedSellingRate` | No | — | No | Compliance/Finance | Doc: B2C must not sell below this. Enforce in markup |
| `Rooms[].ExtraGuestCharges` | No | — | No | Customer | Show if non-zero |
| `Rooms[].RoomPromotion` | No | — | No | Customer | Deal badge |
| `Rooms[].Supplements[]{Type Included/AtProperty, Description, Price}` | No | — | No | Customer | Doc says some must be visible; "pay at hotel" charges especially |
| `Rooms[].WithTransfers` | No | — | No | Customer | Show "includes transfer" |
| `Rooms[].RoomID` | No | — | No | Backend | Links room to Hoteldetails room content |
| Search request `IsDetailedResponse` | Builder default `False` | — | — | Backend | Set `True` to get detailed policies/day rates |
| Search request `Filters.Refundable`, `Filters.MealType` | Builder supports; service passes `refundable_only`, `meal_type` if sent | PARTIAL | UI filters don't send them |
| Search request `ResponseTime`, `NoOfRooms` | Sent (23 s; = rooms count) | WORKS | — |
| Hoteldetails `HotelName`, `HotelRating`, `Address`, `CityName`, `CountryName`, `Description`, `Images`, `HotelFacilities` | Yes | `name`, `stars`, `location`, `description`, `images`, `amenities` (capped at 12) | Results card | Customer | Detail page doesn't use them (catalogue route) |
| Hoteldetails `Map` (lat/long string) | **No** — code reads `Latitude`/`Longitude` | `latitude/longitude` always `None` | No | Customer | **WRONG key** per doc; parse `Map` |
| Hoteldetails `CheckInTime`, `CheckOutTime` | No | — | No | Customer | Must show |
| Hoteldetails `Attractions`, `PhoneNumber`, `PinCode` | No | — | No | Customer | Nice-to-have / voucher |
| `TripAdvisorRating`/`GuestRating` | Read if present | `guest_rating` | Card | Customer | Not in doc tables — confirm field exists |
| PreBook `NetAmount`, `TaxBreakup[]` | Yes | `net_amount`, `tax_breakup` | No | Customer/Compliance | Tax split (CGST/SGST/IGST/TCS/TDS) for invoice |
| PreBook `CancelPolicies` | Yes | — | No | Customer | Show the confirmed policy |
| PreBook flags `PanMandatory`, `PassportMandatory`, `PanCountRequired`, `SamePaxNameAllowed`, `SpaceAllowed`, `SpecialCharAllowed`, `PaxNameMinLength`, `PaxNameMaxLength`, `PackageFare`, `PackageDetailsMandatory`, `GSTAllowed` | Yes | `requirement_flags` | No | Booking | `validate_booking` enforces PAN, passport, name length only; others unused |
| PreBook `CorporateBokingAllowed` (doc spelling), `CharLimit`, `DepartureDetailsMandatory` | **No** | — | No | Booking | Add to `_FLAG_KEYS` |
| PreBook `RoomRate`, `RoomTax`, `RoomExtraGuestCharges`, `RoomChildCharges`, `ServiceFee`, `AgentCommission` | No | — | No | Finance | Store for margin |

## 10. Hotel guest / Book fields

| TBO field | Collected? | Sent? | Gap |
|---|---|---|---|
| `Title`, `FirstName`, `MiddleName`, `LastName` | Yes (`hotel-guests.js`) | Yes | Doc: 2–50 chars, no special chars — enforce from flags |
| `PaxType`, `LeadPassenger` | Yes | Yes | — |
| `Age` (child, ≤12) | Check form | Yes if given | Verify the form collects child age per room |
| `Phoneno`, `Email` (lead per room) | Lead | Yes | — |
| `PassportNo` | Yes | Yes | `PassportIssueDate`, `PassportExpDate` not sent |
| `PAN` | `pan.py` validates | Yes | — |
| `GuestNationality` (Book + Search) | Lead nationality in form | Book: yes; Search: not sent by site | Search needs it |
| `IsVoucherBooking` | — | Yes | Decide hold vs voucher policy |
| `IsPackageFare`, `IsPackageDetailsMandatory`, `ArrivalTransport{Type,TransportInfoId,Time}` | No | No | Needed when PreBook says `PackageDetailsMandatory`/`DepartureDetailsMandatory` |
| GST details | Not in hotel flow | No | Doc: PreBook `GSTAllowed` — add if business invoices are needed |

Book / detail responses:

| TBO field | Parsed | Stored | Shown | Gap |
|---|---|---|---|---|
| `BookingId`, `ConfirmationNo`, `BookingRefNo` | Yes | Columns exist (0101) but not written | No | Persist + show confirmation no. |
| `Status` / `HotelBookingStatus` (0 BookFailed, 1 Confirmed, 3 VerifyPrice, 6 Cancelled; "Pending" in text) | Yes | No | No | Handle Pending + VerifyPrice re-send |
| `VoucherStatus` | Yes | No | No | Show "voucher issued" |
| `IsPriceChanged`, `IsCancellationPolicyChanged`, new `NetAmount` | Yes | No | No | Customer must re-confirm |
| `InvoiceNumber` (GenerateVoucher) | Yes | No | No | Finance |
| Getbookingdetail `CancellationPolicy` (text, mandatory), `LastCancellationDate`, `HotelPolicyDetails`, `HotelConfirmationNo`, `CheckInDate/CheckOutDate`, `AddressLine1/2` | Only `LastCancellationDate` | No | No | Voucher must show policy, hotel confirmation no., address, check-in/out |

---

# 11. What should be shown to the customer (and what shouldn't)

| Show to customer | Use in booking only | Backend / admin / compliance only |
|---|---|---|
| Flights: airline, flight no. per segment, operating carrier, terminals, dep/arr (+1), true duration, layover city + time, stops, fare family name, refundable badge, cabin + check-in baggage (per pax type), fare inclusions, cancellation/change fees (MiniFareRules), airline remarks, price change, per-traveller fare + tax split, seats/meals/baggage with prices, PNR, ticket numbers, SSR refusals | PAN / passport / GST requirement flags, name-format rules, address fields, FF numbers, GST details, nationality code | TraceId, ResultIndex, Source, IsLCC, FareClass, ValidatingAirline, LastTicketDate, Commission/PLB/Incentive/TDS, PublishedFare vs OfferedFare, ChargeBU, BookingId, TicketId, InvoiceNo, change-request ids, agency balance |
| Hotels: name, stars, images, address, map, check-in/out times, room names, meal plan, inclusions, refundable per room, cancellation policy with dates and charges, supplements (esp. pay-at-hotel), extra guest charges, promotions, transfers, total + taxes, confirmation no., voucher, hotel policies | PreBook flags (PAN, passport, name rules, package/arrival details, GST allowed) | HotelCode, BookingCode, RoomID, RecommendedSellingRate (enforced, not shown), AgentCommission, ServiceFee, TaxBreakup (invoice), InvoiceNumber, ChangeRequestId |

# 12. Needs confirmation from TBO

1. Flight `FareBreakdown` amounts: per pax-type total or per passenger? (affects B2.)
2. B2C selling price: `PublishedFare` or `OfferedFare` + our markup? Any rule like hotels' `RecommendedSellingRate` for air?
3. Flight booking status enum for `FlightItinerary.Status` in GetBookingDetails (our table differs from the Book doc).
4. Meaning of UAT-only fields: `ResultRecommendationType`, `SmartChoiceRanking`, `NonStopFirstRanking`, `FareCombinationId`, `IsExclusiveFare`, `IsCouponAppilcable`, `IsHoldMandatoryWithSSR`, `FareInclusionsList`, `SpecialServices`.
5. Whether `AddressLine1/City/CountryCode/ContactNo/Email` are required for every passenger or only the lead.
6. Expected `Nationality` format (ISO code vs name).
7. V11 Search/FareRule changes (menu says "New Releases 2026 (V11)"; this audit used the v10 pages + UAT JSON).
8. Air Amendment (reissue) scope and certification needs.
9. Hotel: `PaxNameMinLength/MaxLength` real type, `Map` format, existence of a TripAdvisor/guest rating field, `RateConditions`/hotel norms (not in PreBook table), de-dupe requirements, error code list.
10. Hotel `NetAmount` location in PreBook (room-level vs top-level) and Book `NetAmount` type (doc says Array).

# 13. Order to complete before calling Flights and Hotels "live-complete"

Flights:
1. Fix B1 (offer handle length) and persist `supplier`, `supplier_offer_id`, `supplier_total_amount` on the booking.
2. Price TBO bookings from FareQuote (B5); decide B8.
3. Call FareQuote on selection; show price change + FareRule/MiniFareRules; read all requirement flags.
4. Collect missing passenger data (address, PAN, passport issue date) and pass GST + FF fields; fix B2.
5. Wire SSR into seats/meals/baggage and Ticket; handle SSRDenied, IsPriceChanged/IsTimeChanged, TicketStatus.
6. Call `resolve_reservation` after payment capture; store ticket numbers, TicketIds, invoice no.
7. Wire cancellation (charges → change request with TicketIds → status), fix B6/B7, add cut-off rule.
8. Mapper fixes: B3, layovers, terminals, operating carrier, fare family, per-segment baggage, seats left.
9. Search: JourneyType 2 for international return, DirectFlight/PreferredAirlines, special fares (or hide chips).
10. Run the 5 mandatory certification cases (Book/Ticket on UAT only after TBO says OK), then switch `FLIGHT_SUPPLIER=tbo` in production.

Hotels:
1. City → hotel-code resolution + static-data cache; send nationality and room/children ages from the site.
2. TBO detail + rooms page (names, inclusions, meal, policies, supplements, check-in/out, map fix).
3. PreBook on room select, with all flags; price from `NetAmount`, never below `RecommendedSellingRate`.
4. Persist supplier fields (columns from migration 0101) at booking creation.
5. Call `reserve` after payment; handle Pending / VerifyPrice; voucher policy; store confirmation/voucher/invoice.
6. Wire cancellation + refund status; show policy and charges.
7. De-dupe (mandatory for certification), certification run, then switch `HOTEL_SUPPLIER=tbo`.
