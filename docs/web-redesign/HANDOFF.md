# JackPots World: website redesign handoff

Written 6 Dec 2026, at the end of the design session (the session ran 1–6 Dec 2026). This file holds everything that was decided in that session, so the work can continue in a new Claude Code session or account. **Read all of it before changing any UI.**

> **Progress so far:** the landing page (mock 31), the flight flow **F1–F8 is built**, with a shared Signature layer. The hotel flow **H1–H7 is built** (shared chrome and every screen's body). Nothing is committed. Mockups for all nine other services are done (design only, section 7b): the Holiday Packages pilot P1–P8 was approved as the look, then Insurance, Visa, Villas, Trains, Buses, Cabs, Tours & Attractions and Forex followed. All of them are also on the Design canvas, one page per service. For Villas, Trains, Buses, Cabs, Tours & Attractions and Forex, **build from the as-in-the-code boards (section 7d)**; their 7c flows are for later. See **section 10**, last entry ("part 9"), for where the work stopped and what comes next.

> **Starting message for the new session:**
> "Read `docs/web-redesign/HANDOFF.md` in full, then open the mockups in `docs/web-redesign/` and implement the website redesign as described there."

---

## 1. What has been decided

1. **Landing page: build mock 31, "Signature".** You approved it, first with "Now this is perfect", and later asked for one change: 11 service tabs on the search card. The final version is `boards/Signature.html`.
2. **Flight booking flow: build F1–F8 in the same styling.** These are eight screens, from picking a flight to "Booking confirmed".
3. **Hotel booking flow: build H1–H7 in the same styling.** These are seven screens, from hotel results to "Payment received / booking confirmed".
4. **Now we implement.** Until now the rule was "ONLY generate mockups, don't change code". That phase is over. The next step is to **build these designs into the real website**.

---

## 2. Where everything is

| What | Where |
|---|---|
| This handoff | `docs/web-redesign/HANDOFF.md` |
| Gallery of the 16 approved boards | `docs/web-redesign/index.html` |
| The boards, one clickable HTML page each | `docs/web-redesign/boards/*.html` |
| The original design canvas (all 46 boards, including rejected directions) | https://claude.ai/artifact/CA69pfVKLX9EDc9isG7Q2h (only visible to the **old** claude.ai account) |

**How to view the boards.** Serve the **repo root** and open the gallery. The boards load photos and logos straight from `frontend/assets/`, so they need the repo root as the base:

```powershell
python -m http.server 8471 --bind 127.0.0.1
```

Then open http://127.0.0.1:8471/docs/web-redesign/index.html.

- **Width:** the boards were designed at **1440px wide**, so view them at desktop width.
- **Dark mode:** add `?dark=1` to any board's address, or use the board's own Light/Dark switch.
- **Clicking:** everything on the canvas that could be clicked still works, such as tabs, fare cards, seats and payment methods.

**The boards are the source of truth for exact values.** Each board page contains the original markup, with every colour, size, spacing and line of copy, in a `<script type="text/plain" id="dc-template">` block. Its logic and data are in the `class Component extends DCLogic` script. The `{{ holes }}` in the markup are filled by `renderVals()`. When this file and a board disagree, **the board wins**.

The small runtime at the top of each board page is not part of the design. It only stands in for the claude.ai canvas so the page runs on its own. Don't copy it into the site.

---

## 3. How we got here

These numbers match the boards on the canvas.

| Round | What you asked for | Boards |
|---|---|---|
| 1 | 4–5 different landing-page styles, plus my opinion of the current page (see §4) | 1 Search-first Marketplace (`Main`), 2 Postcards, 3 Concierge, 4 Cinematic Luxury Brighter, 5 Bento |
| 2 | "i like the first one more", plus 3–4 more that are "cool, astonishing, captivating" and still professional | 6–9 |
| 3 | 5 more | 10–14 |
| 4 | 8 more, all of them **simple, easy to navigate, cool, with only the booking card in the hero, some animations but not too many, professional enough for business travellers as well as young people** | 15–22 |
| 5 | 8 more on the same brief | 23–30 |
| 6 | **Combine mocks 1, 4 and 21.** The main card must be the one from mock 1. Make it a full page, with animations but not too many, and add a Light/Dark switch. **Dark mode uses the colours of mock 22.** | **31 Signature** |

Mock 1 is "Search-first Marketplace" (`Main.dc.html`), mock 4 is "Cinematic Luxury, Brighter" (`Cinematic`), mock 21 is "Tile Navigator" (`Tiles`) and mock 22 is "Business & Leisure" (`BizLeisure`).

**Your follow-up changes to Signature, in order. All of them are already in the final board.**

1. **Top bar:**
   - Remove the Flights, Hotels, Holidays, Villas, Visa and Offers links.
   - Make the bar's background **transparent** over the hero photo.
   - Make the bar taller and the logo bigger.
   - Add a **"My Partner"** button to the left of the phone number.
2. **Dark mode and fades:**
   - The background behind the logo didn't change in dark mode.
   - The **bottom of the hero photo must fade** into the page.
3. **The logo looked odd on its own background chip.** The fix: drop the chip and **fade the top of the hero photo** instead. The logo now sits on that fade with a soft drop-shadow.
4. **Move "The world, arranged for you." up**, just under the top bar, and **move the search card up**. Don't move the background photo. Make the **special-fare chips bigger**, as in your reference image, and make the **whole card a bit bigger**.
5. "The special fare cards are too big, can you reduce a bit". They were reduced, and the result is the current size.
6. → **"Now this is perfect"**
7. **(6 Dec) The search card now has the site's real 11 services**, matching the live site's service strip (see §5.4).

---

## 4. My review of the old landing page (what the redesign fixes)

These problems were found on the current `frontend/index.html`. Don't bring them back.

1. **The hero photo is almost black.** The Dubai photo is darkened until it reads as black. → Signature uses a bright Maldives photo with fades only at the top and bottom.
2. **The headline is generic.** "The World Awaits You." could belong to any travel company, and the footer repeats it. → "The world, *arranged* for you." with the eyebrow "Hyderabad's 24×7 travel desk".
3. **The navigation is duplicated.** There's a main menu plus an 11-item services strip, so Flights and Hotels appear twice. → The top bar has no service links. The search card's tabs are the only service navigation.
4. **No prices anywhere.** → Offers, popular fares and packages are shown with prices. (In the mockups the prices are placeholders; see §8.)
5. **The destinations section is very tall** (nine big cards). → Sections are compact.
6. **The "why us" copy works against itself.** It has eight items, including disclaimer-like ones such as "Cancellation options vary by booking". → A four-item trust strip.
7. **No proof.** There are no reviews or ratings.
8. **Too much animation.** The hero starts hidden and fades in over up to 4 seconds, and 15+ stylesheets are layered on top of each other. → A few short entrance animations and one slow photo zoom, all switched off under `prefers-reduced-motion`.
9. **The ending tries to do too much.** It has a call to action, a contact form and a newsletter, plus a coral button outside the palette. → One closing scene in the brand palette.

---

## 5. Landing page spec: 31 Signature (`boards/Signature.html`)

### 5.1 Brand and type

- **Fonts:**
  - **Plus Jakarta Sans** (400/500/600/700/800) for the interface.
  - **Cormorant Garamond** (500/600, italic 500) for display headlines.
  - Both load from Google Fonts.
- **Container:** 1240px max width with 24px side padding.
- **Colour tokens:** set as CSS variables on the page root, and switched by the Light/Dark switch. Dark mode uses the colours of mock 22.

| Token | Light | Dark |
|---|---|---|
| bg | `#F4F6FA` | `#15171C` |
| surface | `#FFFFFF` | `#1D2027` |
| field | `#F4F6FA` | `#15171C` |
| text | `#0B1D35` | `#ECE7DC` |
| muted | `#5A6478` | `#B8B2A5` |
| border | `#E3E7EF` | `#2E323B` |
| fieldbd | `#D5DBE6` | `#2E323B` |
| accent (gold) | `#D4AF5A` | `#CDB88A` |
| link | `#8A6A1F` | `#CDB88A` |
| onaccent | `#0B1D35` | `#15171C` |
| band | `#0B1D35` | `#1D2027` |
| bandtext / bandmuted | `#F7F3EA` / `#C9CFDA` | `#ECE7DC` / `#B8B2A5` |
| chip / chiptext | `#FBF3DF` / `#6B5114` | `rgba(205,184,138,0.14)` / `#CDB88A` |
| pill / pilltext | `#0B1D35` / `#FFFFFF` | `#CDB88A` / `#15171C` |
| top (hero top fade) | `#0B1D35` | `#15171C` |

- **Hero gold** for the eyebrow, the italic word and the phone icon: `#E9CF8E`.
- **Theme changes** animate colours over about 0.35s.

### 5.2 Top bar (over the hero)

- **Background:** transparent, absolutely positioned over the hero, 22px vertical padding.
- **Logo:**
  - Left side: `assets/images/jackpots-logo-full.png` at **84px tall**.
  - It has **no background chip**; it sits on the hero's top fade.
  - It has `drop-shadow(0 4px 14px rgba(0,0,0,.45))`.
- **Right side, in this order:**
  1. **My Partner:** a glass button (white 14% fill, white 45% border, 10px blur, person-plus icon). It should link to `partner-login.html`, which is where the live site's partner link goes.
  2. **Phone:** `24×7 · +91 91778 47799` (tel:+919177847799), white text with a gold phone icon. This is the number the live site uses.
  3. **Light / Dark** segmented switch: a glass pill. The active side is white in light mode and gold in dark mode.
  4. **Sign in:** a gold button.

### 5.3 Hero

- **Photo:** `assets/destinations/maldives-1600.webp`.
  - The section is at least 700px tall.
  - The photo uses `object-fit: cover` and a slow Ken Burns zoom: a 28s scale and drift loop.
- **Overlays, top to bottom:**
  1. A light overall gradient, darker towards the bottom.
  2. **A top fade:** 260px, from the `top` token to transparent at 94% opacity, so the logo reads.
  3. **A bottom fade:** 200px, from transparent to `bg`.
- **Text block:** starts 150px from the top, just under the bar.
  - **Eyebrow:** "HYDERABAD'S 24×7 TRAVEL DESK", 13px, letter-spacing 0.16em, gold.
  - **H1:** "The world, *arranged* for you." in Cormorant Garamond 500, `clamp(56px, 7vw, 108px)`, line-height 0.94. "arranged" is italic and gold.

### 5.4 Search card (the card from mock 1, now with 11 tabs)

- **Position and size:** it overlaps the hero with `margin-top: -292px`. Radius 24px, a large soft shadow, and it rises in on load.
- **Tab strip:**
  - A **grid of 11 equal columns** (`repeat(11, minmax(92px, 1fr))`), scrolling sideways only on narrow screens.
  - Each tab is a 24px line icon with a 13.5px label underneath. Long labels wrap onto two lines.
  - **Selected tab:** a 3px gold underline, bold label, darker colour, and a 2px lift.
  - The tabs pop in one after another on load.
- **Tab order** is the live site's service-strip order. The fields come from the live forms in `frontend/assets/js/marketplace-services.js` and the new `visa.html` / `insurance.html` pages.

| # | Tab | Pills above the fields | Fields (example value · small line) | Button |
|---|---|---|---|---|
| 1 | Flights | Trip type: One way / Round trip / Multi city | From (Hyderabad (HYD) · Rajiv Gandhi International) · To (Dubai (DXB) · Dubai International) · Departure (Tue, 15 Dec) · Travellers & class (1 Adult, Economy) | Search flights |
| 2 | Hotels | — | City or hotel (Dubai) · Check-in · Check-out (3 nights) · Rooms & guests (1 Room, 2 Adults) | Search hotels |
| 3 | Villas & Homestays | — | City, area or property (Goa) · Check-in · Check-out · Guests (6 Adults) | Search stays |
| 4 | Holiday Packages | — | Destination (Kashmir) · Month (January · Flexible dates) · Starting from (Hyderabad) · Travellers (2 Adults) | Find packages |
| 5 | Trains | Quota: General / Tatkal / Ladies / Senior Citizen | From station or city (Hyderabad · Secunderabad Jn (SC)) · To (Bengaluru · KSR Bengaluru (SBC)) · Journey date · Travel class (AC 3 Tier (3A)) | Search trains |
| 6 | Buses | — | From (Hyderabad) · To (Vijayawada) · Travel date · Passengers (1 Passenger) | Search buses |
| 7 | Cabs | Trip type: Airport transfer / One way / Round trip / Hourly rental / Outstation | Pickup location (HYD Airport · Rajiv Gandhi International) · Drop location (HITEC City) · Pickup date · Pickup time (10:30 AM · 1 Passenger) | Search cabs |
| 8 | Tours & Attractions | — | Destination (Dubai) · Activity date · Experience type (Sightseeing) · Travellers (2 Adults) | Explore experiences |
| 9 | Visa | — | Destination country (Dubai (UAE) · United Arab Emirates) · Travel purpose (Tourism) · Expected travel date · Applicants (2 Adults) | Check visa options |
| 10 | Forex Card & Currency | Product type: Forex card / Currency notes / Multi-currency card | Your city (Hyderabad) · Currency (AED · UAE Dirham) · Amount required (AED 2,000) · Travel date | Get a quote |
| 11 | Travel Insurance | Plan duration: Single trip / Annual multi-trip | Travelling to (Thailand · Asia · 1 country) · Start date (Sun, 13 Dec) · End date (Thu, 17 Dec · 5 days) · Travellers (1 Traveller · Age 6 months to 70 years) | Explore plans |

- **Fields:** an auto-fit grid of boxes at least 200px wide.
  - **Label:** 12px uppercase, muted.
  - **Value:** 21px, weight 800.
  - **Small line:** 13px, muted.
  - The gold button sits at the end of the row, at least 94px tall, with 19px/800 text.
  - **Values must fit their box.** That's why two values are shortened: "HYD Airport", and "Dubai (UAE)" with the country name on the small line.
- **Flights only:** a **"Select a special fare"** row.
  - **Chips:** Regular (Regular fares), Student (Extra discounts/baggage), Armed Forces, Senior Citizen and Marine Fare (each "Up to ₹ 600 off").
  - **Plus** a chip "Have a GST number? [new]" with the line "Get a GST invoice for this booking".
  - The selected chip has a gold border and a pale gold fill.
  - Chip text is 14px/800 with a 12px note. These are the sizes you settled on after asking for them "bigger, then reduce a bit".
- **Other tabs:** the special-fare row is replaced by the note "24×7 help from our Hyderabad team if you get stuck."
- **Switching tabs** resets the pills to the first option.

### 5.5 Sections below the card, in order

1. **Trust strip** (from mock 1). Four cards: Real people, 24×7 · GST invoices · Special fares · Everything in one place.
2. **"What kind of trip?" tiles** (from mock 21). Beach, Mountains, Heritage, Honeymoon, Family, Business, each with an icon tile.
3. **Offers** (from 1). Photo cards labelled International flights, Hotels and Holiday packages, with an "All offers →" link. Codes and prices are placeholders.
4. **Popular flights from Hyderabad** (from 1).
5. **Signature journeys** (from 4). Three packages with prices.
6. **Concierge split** (from 4). The human team: GST invoice on flights, visa and forex alongside, and so on.
7. **Hotels in top destinations** (cards from 21).
8. **Closing scene** (from 4).
9. **Footer** (from 1). Includes Book (Flights, Hotels, Holiday packages, Villas) and More (Visa, Forex, Business travel, Offers).

Open the board to see each section's exact copy.

### 5.6 Motion (some, not a lot)

- **Rise-in:** eyebrow, H1 and card. A 0.9s rise, slightly staggered.
- **Tab pop-in:** a 0.05s stagger between tabs.
- **Slow Ken Burns zoom** on the hero photo.
- **Hover lifts:** cards rise 5px and tiles 4px, and the tile border turns gold.
- **Theme colour transitions.**
- **Reduced motion:** **all of it switches off** under `prefers-reduced-motion: reduce`.

---

## 6. Flight booking flow: F1–F8 (`boards/Flow*.html`)

**Shared chrome on every step:**
- The same header and footer as Signature.
- A slim photo hero with the flight line ("Akasa Air QP1405 · Hyderabad → New Delhi").
- A **stepper**.
- A **right-hand summary rail** (fare, add-ons and total).
- A **sticky bottom action bar** (Back / Continue).
- Airline logos are real files: `assets/images/airlines/QP.png`, `6E.png` and `AI.png`.

| Board | Screen | What's on it |
|---|---|---|
| F1 `FlowResults` | Pick a flight | Search summary (From / Departure / Travellers & class). A filter sidebar: stops, departure and arrival times, airlines, price, fare type, refundability, duration, layover, airports, cabin, baggage, aircraft. Sort chips (Best and others), departure-time tiles, and result cards with **View details** (flight, baggage per traveller, fare rules). |
| F2 `FlowFare` | Choose your fare | Fare cards, each listing "Included in this fare" and "Chosen later in this booking". Click to select. |
| F3 `FlowTravellers` | Traveller details + GST | Per-traveller form: title, names, frequent flyer (airline and number), passport number, expiry and issuing country. An **Upload Passport** action, an Adult 1 / Adult 2 switcher, and optional GST details behind a tick box. |
| F4 `FlowSeats` | Pick your seats | Passenger picker, a clickable seat map and a seat legend. |
| F5 `FlowAddons` | Add-ons | Tabs for Baggage / Meals / Other, per passenger, with a "Best Value" badge. |
| F6 `FlowReview` | Review your booking | Flight, travellers, seats, add-ons, contact (email and mobile), GST invoice and important information. A **coupon** in the rail (Apply / Remove). |
| F7 `FlowPayment` | Complete your payment | Payment method switcher (with a UPI QR code) and a **Pay ₹[TOTAL] securely** button. |
| F8 `FlowConfirmed` | Booking confirmed | Booking ID and PNR, e-ticket, and booking details: booking ID, ticket number, airline, route, date, times, seats, booked on, payment method, total and status. Also the travellers. |

**The current code these screens restyle:**
- **Pages:** the flight flow runs inside `frontend/flights.html`.
- **Logic:** `frontend/assets/js/booking-flows.js` (about 1,060 lines), with `booking-products.js` and `travel-data.js`.
- **Keep the logic.** The mockups were drawn from what this code does, so keep its step order, validation, API calls and data. **Change the presentation only.**

## 7. Hotel booking flow: H1–H7 (`boards/Hotel*.html`)

**Shared chrome:** same as the flights flow. The stepper reads **Search · Hotel · Room · Guests · Review · Payment · Confirmation**.

**Data:**
- **Hotels:** Taj Palace (Banjara Hills), Hyatt Regency, Marriott (Tank Bund), Novotel Hyderabad (HITEC City) and Radisson (Gachibowli). They come from the seed in `backend/alembic/versions/0055_customer_hotel_system.py`.
- **Photos:** in `frontend/assets/hotels/`.

| Board | Screen | What's on it |
|---|---|---|
| H1 `HotelResults` | Stays in Hyderabad | A search bar (destination / check-in / check-out / rooms / guests). A large filter sidebar: price per night, star rating, guest rating, cancellation, meal plan, amenities, distance from airport, business essentials, room type, bed type, views, payment options, deals. Sort, a star filter, **Select**, and a save (heart) button. |
| H2 `HotelDetails` | Hotel details | Tabs for Overview / Rooms / Amenities / Policies / Location, plus a price rail. |
| H3 `HotelRooms` | Choose your rooms | **One room choice per room**, with a Room 1 / Room 2 switcher. Superior, Deluxe and Executive Suite cards. The total shows "—" until every room is chosen. |
| H4 `HotelGuests` | Who's staying? | Guest details **by room**: title, gender, nationality, first and last name, lead guest. Plus special requests. |
| H5 `HotelReview` | One last look | Hotel, rooms and guests, optional extras, and an offers or coupon box (the **STAYMORE** example). |
| H6 `HotelPayment` | Complete your payment | Payment method switcher and a **Pay ₹[TOTAL] securely** button. |
| H7 `HotelConfirmed` | Payment received | Booking reference **JPH[######]**. Booking, room, guest and payment details, extras, special requests and "What happens next". |

**The current code these screens restyle:**
- **Pages:** `frontend/hotels.html`.
- **Logic:**
  - `assets/js/hotel-results.js` and `hotel-filters.js`
  - `hotel-details.js` and `hotel-rooms.js`
  - `hotel-guests.js` and `hotel-review.js`
  - `hotel-payment.js` and `hotel-confirm.js`
- **Keep the logic. Change the presentation only.**

---

## 7b. Other services: Holiday Packages P1–P8 (`boards/Pkg*.html`), the pilot. **Approved as the look (6 Dec 2026).**

The user asked on 6 Dec 2026 for mockups of every other service, with their flows. Cruises and Gaming Packages are removed from the site and are left out.

**Agreed plan:**
- Full booking flows, like Flights and Hotels, even for the six "preview" services that today only show a supplier preview. Those six are Villas, Trains, Buses, Cabs, Tours & Attractions and Forex.
- Build one service first (Holiday Packages), let the user review the look, then do the other eight in batches:
  - Insurance and Visa, which have real flows.
  - Then Villas, Trains, Buses, Cabs, Activities and Forex.

**How the boards are made:** the boards are generated, not hand-written.
- `build/board_kit.py` lifts the head, runtime, header and footer from `boards/HotelGuests.html`. It provides the shared pieces:
  - the hero, the top card with its stepper, and cards
  - the summary rail and the action bar
  - the payment methods with their QR/card/net-banking/wallet panels
  - the done banner and the facts grid
- `build/build_packages.py` writes the eight boards. Run `python docs/web-redesign/build/build_packages.py`.
- One script per other service: `build_insurance.py`, `build_visa.py`, `build_villas.py`, `build_trains.py`, `build_buses.py`, `build_cabs.py`, `build_activities.py`, `build_forex.py`. The last six share `build/svc_common.py` (search card, filter rail, sort chips, pills, live ticks, folds, payment section, done layout).
- **Edit the scripts, not the HTML.**
- **On the claude.ai Design canvas:** https://claude.ai/artifact/Hwep4yUXBK6VdUVzYmjwGx (this account; private until shared). The eight screens are clickable artboards joined by links (Play on P1, then Book now / Continue / Back).
  - `build/to_canvas.py <out_root>` converts the boards into `project/*.dc.html` plus `project/canvas.json`.
  - `build/canvas_assets.json` maps each photo to the canvas upload.
  - Send the canvas files with `publish_files` (patch), one file per call.
  - Usage: `python docs/web-redesign/build/to_canvas.py <out_root> <service...> --index <live canvas.json>`. Services: packages, insurance, visa, villas, trains, buses, cabs, activities, forex. Read the live `project/canvas.json` first and pass it as `--index`, so edits made on the canvas are kept. A new photo must be uploaded (`upload_asset`) and added to `canvas_assets.json` first.

**Content:** the screens use the real catalogue (Dubai, id 1): description, inclusions, weekly Saturday departures, places left, the cancellation policy and the four real add-ons. Prices stay placeholders.

**The stepper on P3–P8:** Search · Package · Departure · Travellers · Add-ons · Review · Payment · Confirmation.

| Board | What it shows |
|---|---|
| **P1 List** `/packages` | Hero and a search card (Destination, Travel month, Trip type). Trip-type tiles (Domestic 6, International 5, Pilgrimage "Coming soon"). A filter rail (Destination ticks, month chips, duration chips, budget slider, "Can't find your trip?"). Sort chips, an offer strip, and a 2-up grid of package cards (photo, trip type, next departure or "Dates on request", duration, blurb, inclusion icons, "Starting from ₹[PRICE] per person, twin sharing", View details, Book now). |
| **P2 Details** `/package-details/{id}` | Hero and a facts card (duration, next departure and places left, trip type, from ₹[PRICE], Book now). Tabs. Cards: Overview with highlights, a day-by-day itinerary (marked "Sample plan"), Included / Not included, Dates & prices (departure cards with places left or Sold out), Policies (cancellation, documents). Rail: price card (departure, travellers, Book now, "Enquire about other dates"), "Plan it your way" help, trust. |
| **P3 Departure** | Month pills and departure cards (radio, back date, ₹[PRICE]/person; green for places left, amber at 5 or fewer, faded when sold out). Adults/Children counters (6 at most, as in the code). Summary rail and a cancellation note. Bar: "Continue to Travellers". |
| **P4 Travellers** | Saved-traveller chips. The lead traveller (Upload passport, title, names, DOB, gender, nationality, passport number and expiry). Adult 2 folded. Contact card (with WhatsApp tick). Optional GST card. |
| **P5 Add-ons** | The four real add-ons as tick cards (Hotel upgrade, Private guide, Airport transfer per booking; Travel insurance per traveller). A "Visa for the UAE" card that hands off to the visa desk. |
| **P6 Review** | Package, Travellers table and Add-ons cards, each with Edit. A "Before you pay" card with the policy and an agree tick. Coupon card in the rail. |
| **P7 Payment** | The dark amount band, plus the same method list and panels as F7/H6. |
| **P8 Confirmed** | "You're going to *Dubai*" hero, the done banner with JPP[REF], booking-details facts, "What happens next" (documents, UAE visa, pre-departure call), the actions card and help. |

**The code these screens would restyle:**
- **Pages:** `packages.html` and `package.html`.
- **Logic:** `package-listing.js`, `package.js` and `booking-flows.js` (`pkg()`).
- **Keep the logic.** Two board ideas aren't in the code: the day-by-day itinerary and the visa hand-off card. Ask before building either.

### 7c. The other eight services (all approved look, design only)

Every board below follows P1–P8: hero, overlapping top card with the stepper, summary rail, sticky action bar, review with coupon, the shared payment screen, and a done screen. Prices, fares, seat counts, times not in the code, PNRs and references are placeholders. **Keep the logic** of the pages they would restyle.

| Service | Boards | Stepper | Source of the content | What is special |
|---|---|---|---|---|
| **Travel Insurance** I1–I5 (`Ins*`) | Search · Plans · Traveller details · Payment · Policy issued | Search, Choose plan, Traveller details, Payment, Policy issued | `insurance-flow.js` (the four plans, insurers, cover, benefits, JPSAFE25/FIRSTTRIP, GST 18%) | Plans filter by insurer/cover/Schengen; "View all benefits" expands; pre-existing condition tick; UPI collect; declaration tick. |
| **Visa** V1–V6 (`Visa*`) | Landing · Talk to an expert · Dubai visa types · Enquiry form · Received · Track | Search, Visa type, Enquiry, Received | the visa catalogue (11 countries, UAE types, documents, statuses, disclaimer) | An enquiry, not a payment. Region chips filter countries; call-back dialog; 8-section form; status timeline with document uploads. |
| **Villas & Homestays** VL1–VL6 (`Villa*`) | Results · Property · Guest details · Review · Payment · Booked | Search, Property, Guest details, Review, Payment, Booked | `marketplace-services.js` villas (filters, sort, the three sample stays) | Property-type pills filter the list; guest counters; "booking for someone else"; house rules as [YES / NO] placeholders. Photos show the area. |
| **Trains** T1–T6 (`Train*`) | Results · Passengers · IRCTC & options · Review · Payment · Booked | Search, Passengers, IRCTC & options, Review, Payment, Booked | marketplace trains (classes, quotas, the three sample trains with times, classes and availability type) | Quota pills, a 7-day date strip, class tiles per train (Available / RAC / Waitlist). The ticket is booked on the traveller's IRCTC account: IRCTC asks for its own password after payment, we never see it. PNR [PNR]. |
| **Buses** B1–B6 (`Bus*`) | Results · Seat map · Boarding & drop · Passengers · Payment · Booked | Search, Seats, Boarding & drop, Passengers, Payment, Booked | marketplace buses (the three sample buses, times, facilities, cancellation types) | Bus-type pills filter; a sample 2+1 sleeper map (lower/upper deck, booked and women-only berths, pick 2); boarding and drop points as radios. |
| **Cabs** C1–C5 (`Cab*`) | Results · Ride details · Review · Payment · Booked | Search, Ride details, Review, Payment, Booked | marketplace cabs (trip types, the three fleet categories, seats/bags, cancellation) | Trip-type pills change the search fields; flight number for airport pickup; extras ticks (child seat, luggage, wheelchair); tolls and parking "as per actuals". |
| **Tours & Attractions** A1–A5 (`Act*`) | Results · Experience · Travellers · Payment · Booked | Search, Experience, Travellers, Payment, Booked | marketplace activities (types, filters, the three sample experiences) | Type pills filter (empty state for types with no sample); date strip, slots and counters in the booking card; meeting point and inclusions are placeholders. Photos show Dubai. |
| **Forex** FX1–FX5 (`Fx*`) | Options · Your order · Traveller & KYC · Delivery & review · Request sent | Search, Your order, Traveller & KYC, Delivery & review, Request sent | marketplace forex (currencies, products, filters, the provider rules) | **No payment on our site**: the code says rates, fees, KYC, issue and delivery are confirmed only by an authorised provider, so the flow ends in a quote request. Add/remove currencies, purpose pills, KYC uploads (PAN, passport, visa, ticket), home delivery or branch pickup, the LRS declaration. |

**Ask before building** anything the code does not have yet, for example: the train IRCTC hand-off, the bus seat map and points, the cab extras, the activity slots, and the forex quote request. These six services today only show a supplier preview (`marketplace-services.js`).

### 7d. Build these first: the six preview services as the code draws them today (`boards/*Today*.html`)

The user asked (7 Dec 2026) to keep the 7c flows for later and to build from boards that match the code **as it is now**. `build/build_preview.py` redraws the one page `marketplace-services.js` mounts into `#mktRoot` of villas, trains, buses, cabs, activities and forex, in the approved look, and nothing more:

- hero (kicker, title, description) · the service directory as tabs · search card (eyebrow, searchTitle, "Search · Compare · Plan", the config's fields, Search)
- the "Supplier integration preview" note · toolbar (YOUR SEARCH, title, meta, Sort by) · Filters (Clear all, Search options, every group as checkboxes) · results (count, Search results, cards) · empty state · "Every step of your journey, in one place" · the Preview details popup

Words, fields, options, filters, sorts, sample cards and their illustrative prices are read from `build/marketplace_config.json` (dumped from `marketplace-services.js`). Search, the filters, Clear all, Sort by and View details behave as the code does (same filter and sort rules, `en-IN` prices, "Quote required" for null). The only presentation additions: a destination photo behind the hero (the code draws a gradient) and the directory drawn as tabs on the search card.

| Service | Board 1: search, filters, results | Board 2: Preview details popup | Hero photo |
|---|---|---|---|
| Villas & Homestays | `VillaToday` | `VillaTodayDetails` | goa |
| Trains | `TrainToday` | `TrainTodayDetails` | bengaluru |
| Buses | `BusToday` | `BusTodayDetails` | mumbai |
| Cabs & Transfers | `CabToday` | `CabTodayDetails` | hyderabad |
| Tours & Attractions | `ActToday` | `ActTodayDetails` | dubai |
| Forex Card & Currency | `FxToday` | `FxTodayDetails` | usa |

On the canvas each is the top row of its service page ("Build this"); the 7c flow sits below it, titled "Later · proposal, not in the code yet". `to_canvas.py ... --today` places them. **Holiday Packages note:** P1–P8 follow the real packages flow, but P2's day-by-day itinerary and P5's visa-assistance card are additions the code does not have; ask before building them.

---

## 8. Content rules for the mockups (keep them when building)

- **Never invent facts.** Where real data wasn't available, the mockups use **placeholders**: `₹[PRICE]`, `₹[TOTAL]`, `₹[NET TOTAL]`, `[PNR]`, `[BOOKING ID]`, `JPH[######]`, `[CODE]`, `[OFFER]` and `[DATE]`.
  - In the live build, fill them from real API data.
  - Don't hard-code made-up prices, ratings, reviews or offer codes.
- **Removed as made up:** a fake "I have paid · check status" button. The pay button always reads "Pay ₹[TOTAL] securely".
- **Real assets only:**
  - **Every photo and logo** on the boards is an existing file in `frontend/assets/`. They were checked against the originals by checksum.
  - **Phone number and links:** the real ones from the live site.
- **Text must fit.** Long values were shortened rather than allowed to overflow.

---

## 9. Implementation notes for the next session

- **How the site is built:**
  - **Frontend:** plain HTML/CSS/JS in `frontend/`, served by the FastAPI backend.
  - **Pages and API share one address:** `app.main` mounts `frontend/` at `/`.
  - **The old landing page is heavy:** `index.html` loads 13 stylesheets and 47 scripts, with many overlapping layers (`home-cinema.css`, `home-ref.css`, `jw-*.css` and others). Expect to retire or replace much of that rather than layer more on top.
- **Run it locally:**
  - **Launch config:** the `backend` entry in `.claude/launch.json`. It runs `backend/scripts/devserver.py` from `backend/venv`, on port 8000.
  - **No auto-reload:** the server doesn't reload on code changes, so restart it after backend edits.
- **Database (this machine):**
  - **Port:** PostgreSQL 18 runs on **port 5433**, not 5432.
  - **Migrations:** the database is at **0109_visa_callbacks**, the latest as of 6 Dec 2026.
  - **Running migrations:** `backend\venv\Scripts\python.exe -m alembic upgrade head` from `backend/`. Never autogenerate migrations; `alembic check` is misleading in this repo.
- **Git state at handoff:**
  - **Branch:** `feature/mobile-ui-overhaul`, level with `origin/main` at `2c42126`.
  - **Unsaved mobile work:** 111 uncommitted changes to the **mobile app** (`mobile-app/`).
  - **Overruled on 6 Dec 2026:** the landing page was built on this branch anyway (see section 10).
  - **Before starting web work:** decide what happens to those mobile changes (commit them on their branch, or stash them). Start the website work on a **new branch from `main`**, for example `feature/web-redesign`, so the two don't mix.
  - **This folder is uncommitted too:** `docs/web-redesign/` is untracked. Commit it with the web work, or keep a copy, so it isn't lost.
- **Editing on Windows:** don't do bulk find-and-replace with PowerShell `Get-Content`/`Set-Content`, because it corrupts UTF-8 (₹, ×, curly quotes). Use the Edit tool, or sed/Python.
- **Not designed yet (ask before guessing):**
  - **Mobile and tablet layouts** of Signature and the flows. All boards are desktop, 1440px. The mobile app has its own separate redesign in `mobile-app/docs/redesign/HANDOFF.md`.
  - **Flows for the other services** (trains, buses, cabs, tours, villas, packages, visa, forex, insurance) beyond their search tab.
  - **Sign-in, account, My Bookings and the other inner pages.**
- **What you want overall:** simple and easy to navigate. Cool and dashing but **professional**, because business travellers use it as well as younger travellers. Some animation, never a lot. Navy and gold brand.

---

## 10. Progress log: where the build stopped

### 6 Dec 2026: the Signature landing page is built (uncommitted)

**Status:** the landing page (`/`, `frontend/index.html`) now uses the Signature design, mock 31, in light and dark. Nothing is committed. **Start here:** run the site and open http://localhost:8000/.

**Branch decision:** the work stayed on `feature/mobile-ui-overhaul`, alongside the 111 uncommitted mobile-app changes. Section 9 suggested a new branch, but that was overruled. The web changes are all under `frontend/` and don't overlap `mobile-app/`. When committing, split them: the web files below go in their own commit or branch.

**Files changed:**

| File | What changed |
|---|---|
| `frontend/index.html` | Rewritten to the Signature structure (details below). |
| `frontend/assets/css/home-signature.css` | **New.** The whole look. Every rule is scoped to `body.home-sig`. Light tokens sit on the body; dark tokens are under `html[data-sig-theme="dark"]`. |
| `frontend/assets/js/home-signature.js` | **New.** The theme switch, route buttons, live offers and live journeys. |
| `frontend/assets/js/booking-card.js` | `BookingCard.render(host, { services: true })` draws all 11 tabs (`SERVICE_TABS`). Only the landing page asks for it; the Flights page and the Modify editor still get the old 4 tabs. The 7 new tabs are `SERVICE_FORMS` panels, whose button opens that service's page with the typed values in the address. The Visa tab opens its enquiry panel in place on the landing card. |
| `frontend/assets/js/marketplace-services.js` | Reads those values from the address into `#mkt-<id>` fields and runs the search (villas, trains, buses, cabs, activities, forex). |
| `frontend/assets/js/insurance-flow.js` | Reads `plan`, `destination`, `start`, `end` and `travellers` from the address. Travellers are capped at 9. |
| `frontend/assets/js/jw-header.js` | The header's "Partners" is now **"My Partner"** on every page, as in the mock. |
| `frontend/assets/js/hero-shell.js`, `booking-card.js` (`revealHero`) | A header product link (in the drawer, or from another page through `/?tab=`) brings the whole Signature hero into view, headline and card together. Before this, the card scrolled up under the header and pushed the headline off screen. Both now know `.sg-hero` / `.sg-hero__copy` as well as the old `.cine-*` hero. |
| `tests/js/browser/hero-stability.ui.test.mjs`, `service-nav.ui.test.mjs` | **Rewritten for the Signature page** (see the note below). |
| About 38 other `frontend/*.html` | Only their `?v=` cache tags changed, from `python scripts/stamp_asset_versions.py`. Run it after every CSS or JS edit, or the browser keeps the old file. |

**What is on the page now:**

- **Header:**
  - The shared `jw-header` bar, 128px tall with the 84px logo, over the hero.
  - On the right: the glass "My Partner" button, `24×7 · +91 91778 47799`, a Light/Dark switch and a gold "Login / Create".
    - "Login / Create" is profile-menu.js's real label; the mock said "Sign in".
  - **The primary nav links are hidden on the landing page.** The card carries every service, and the burger and drawer still appear below 1100px.
  - The theme choice is saved in `localStorage` under `jw-home-theme` and applied before first paint by the inline script in `<head>`.
- **Hero:** the `maldives-1600` photo with Ken Burns, the top and bottom fades, the eyebrow, and "The world, *arranged* for you."
- **Card:** the existing premium BookingCard, re-skinned.
  - **Tabs:** an 11-column tab strip with a gold underline.
  - **Fields:** label plus value (21px/800).
  - **Flights row:** five boxes, because travellers and class are separate fields in the real card. Its values step down to 19px so "Hyderabad (HYD)" and "Wed, 30 Sep" fit. The decorative field icons are hidden to make room.
  - **Search button:** gold.
  - **Special fares:** the row keeps the real chips (Regular, Student, Armed Forces, Senior Citizen, Marine Fare). The "Up to ₹600 off" lines stay hidden because no fare rule produces them.
- **Sections, in order:**
  1. **Trust strip.**
  2. **Upcoming journey and Recommended for you:** existing markup and ids, shown only when they have data.
  3. **"What kind of trip?" tiles.** These are real links:

     | Tile | Link |
     |---|---|
     | Beach | `/packages?destination=Goa` |
     | Mountains | `?destination=Kashmir` |
     | Heritage | `/destination/hyderabad` |
     | Honeymoon | `?destination=Maldives` |
     | Family | `?destination=Singapore` |
     | Business | `/flights` |

  4. **Offers for you:** live from `/api/customer/coupons?product_type=flight|hotel|package`, one card per product. Hidden when there are none.
  5. **Popular flights from Hyderabad:** DXB, DEL, BOM, SIN, GOI, BKK, SXR and DPS.
     - A button fills the card's Flights tab (`BookingCard.seedFlights`), scrolls to it and focuses Departure.
     - No prices, because there is no fare source.
  6. **Signature journeys:** 3 live packages from `/api/customer/packages`.
     - Preferred order: Kashmir, Bali, Maldives, then the others.
     - Each shows "N nights · Country" and "From ₹X per person", and links to `/package-details/{id}`.
     - The price is a `jpw-price` span, so the admin's markup and festival discount (`jpw-pricing.js`) apply exactly as on the Tour Packages page.
  7. **Concierge split:** Dubai photo. The GST copy is honest: "Add your GST number when you book a flight…"
  8. **Hotels in top destinations:** home-destinations.js's live shelf (`#jwDestGrid`), restyled as small photo cards.
  9. **Closing scene:** "Ready *to go?*", with "Plan your trip" (links to `#contact`) and "Call +91 91778 47799".
  10. **Contact form and newsletter:** every id app.js binds is unchanged.
  - The footer is the existing `jw-footer`, unchanged.
- **Removed from the landing page:**
  - The cinematic layer: `home-cinema.css`/`.js`, gsap and ScrollTrigger.
  - The "Why us" panel.
  - The service-directory strip (`#jwServiceDirectory`), because the card's tabs now do that job.
  - The files themselves still exist, because other pages may use them; `service-directory.js` is still loaded by other pages.
- **Decisions taken while building:**
  - **No GST chip on the card.** Nothing in the card is wired to it; the GST field lives in the flight booking form.
  - **No product pills on the Forex tab.** The forex page has no product field to receive them.
  - **Card copy:** "Search Stays", "Explore Experiences" and the like come from `SERVICE_FORMS`.

**Checked in the browser (local, 6 Dec 2026):**

- **Light and dark.**
- **Widths:** 1280, 1024 and 375 (phone). No horizontal scroll at 375.
- **Values fit their boxes** on all 11 tabs.
- **Hand-offs:**
  - A route button fills Hyderabad → Dubai.
  - Trains opens `/trains?quota=Tatkal&from=…` with every field filled.
  - `/insurance?…` fills destination, dates and travellers.
- **Live data:** offers and journeys load from the APIs.
- **Login / Create** opens the sign-in dialog.
- **Console:** no errors from this page.
- **Tests passing:**
  - `node --test tests/js/header-icons.test.mjs`
  - `python tests/verify_footer.py`
  - `python scripts/stamp_asset_versions.py --check`
  - `verify_canonical`, `verify_open_graph` and `verify_structured_data`

**Known gaps and next steps:**

1. **Done (6 Dec 2026, later the same day): the two browser UI tests were rewritten** for the Signature page. Run them with the server up: `JPW_BASE=http://127.0.0.1:8000 node --test tests/js/browser/service-nav.ui.test.mjs` (likewise `hero-stability.ui.test.mjs`).
   - **`service-nav`, 27 tests, all passing:**
     - The plain visit: the headline "The world, arranged for you." and the 11 tabs in order.
     - Desktop: there are no header nav links on the landing page, and every card tab opens its panel.
     - Drawer links on tablet and phone.
     - Links from another page through `/?tab=`.
     - Repeated navigation, validation after a link, and clicks while scrolled far down.
     - **New:** a popular route fills the Flights tab, the Trains hand-off prefills `/trains`, and the Gaming enquiry page still loads.
     - The Gaming header-link tests were dropped: that link had already left the header and the card before this redesign.
   - **`hero-stability`, 16 viewports × 11 tabs, passing (about 4.5 minutes):**
     - The headline sits below the header and above the card; the card starts on the first screen and overlaps the hero.
     - The card's box and the photo frame don't change between tabs; each tab's first field is inside the card.
     - Nothing scales or moves with scroll, and there is no sideways scroll.
2. **Done (6 Dec 2026): the card's popups now have dark styles.** The rules are in `home-signature.css`, in the block "the card's own popups in dark". They are scoped to `html[data-sig-theme="dark"] body.home-sig`; the popups are children of `<body>`, not of `.sg-dock`.
   - **Airport list** (`.tx-ap-list`): surface `#1D2027`, names `#ECE7DC`, sub-lines and group labels `#B8B2A5`, gold-tinted hover and active row.
   - **Travellers and Rooms & guests** (`.pax-pop`, `.rooms-pop`): dark surface; number blocks, steppers and age selects on `#15171C`; the chosen block and the Done button in gold `#CDB88A` with dark text; the "Add another room" button gets a dashed gold outline.
   - **Dropdown lists** (`.jw-sel-pop`, e.g. Cabin): the `--jws-*` variables are overridden on the popup.
   - **Calendar:** the dates open the browser's own picker, which already follows `color-scheme: dark`. Nothing was added for it.
   - **Checked in the browser** at 1280×800: each popup in dark, with computed colours and screenshots. In light mode all of them are unchanged (white surface, navy text).
3. **"Recommended for you" and "Your upcoming journey"** keep their older card styling under the new headings. Restyle them when there is data to see them with: they only show for returning or signed-in visitors.
4. **Hero photo:** `maldives-1600.webp` is used as the mock specifies. `packages.html` has a comment saying that file shows one resort (Anantara Kihavah), and that the site avoids using a specific property as generic scenery. Confirm with the owner, or swap in another destination photo.
5. **Then the booking flows:** flight F1–F8 (section 6) and hotel H1–H7 (section 7), in the same tokens. **In progress:** the tokens were lifted into a shared sheet and F1 is built; see the next entry.
6. **Mobile layouts were not designed.** The 375px layout is a sensible stack (tabs scroll sideways; fields go one or two per row), not an approved design. Show it to the owner.

### 6 Dec 2026: the flight flow, part 1 (F1 and the shared layer; uncommitted)

**Status:** F1 (pick a flight, `/flights`) uses the Signature design in light and dark. **F2–F8 are not started**: the booking sheet that opens on Select (booking-flows.js, booking-ref.css) still has its old look. **Start here:** run the site and open http://localhost:8000/flights?trip=oneway&from=HYD&to=DEL&depart=2026-12-18&adults=2&cabin=economy (note: the date parameter is `depart`, not `date`).

**The shared layer.** The landing page's tokens, header, card dressing and dark popups moved out of `home-signature.css` into a new `signature-base.css`, scoped to `body.sig`. Both pages load it. Nothing about the landing page changed (checked in the browser).

| File | What changed |
|---|---|
| `frontend/assets/css/signature-base.css` | **New.** The shared layer, scoped to `body.sig`: light and dark tokens, the header, the motion utilities (`.sg-ken`, `.sg-rise`, `.sg-stagger`), the card dressing (`.sg-dock`) and the popups in dark. |
| `frontend/assets/css/home-signature.css` | Now holds only the landing page's own hero and sections (`body.home-sig`). |
| `frontend/assets/js/signature-base.js` | **New.** The Light/Dark switch (moved out of `home-signature.js`), and it adds the phone line and the switch to headers that `hero-shell.js` builds. |
| `frontend/index.html` | Body class `sig` added; loads `signature-base.css` and `signature-base.js`. |
| `frontend/flights.html` | The theme script and the Signature fonts in `<head>`; `signature-base.css` and `flow-signature.css` last; body classes `sig sig-flow` and `data-card-open`; scripts `signature-base.js` and `flow-signature.js` last. **The services strip under the header was removed** (`nav#jwServiceDirectory`, `service-directory.css/js`): the approved boards show the Signature header only. |
| `frontend/assets/css/flow-signature.css` | **New.** The flow's look. Every rule starts `body.sig.sig-flow.jw-prod[data-sp-service]`, which outweighs `flights-ref.css`'s `body.jw-prod[data-sp-service="flights"]` rules; being the last sheet, it wins ties without `!important`. F2–F8 rules go in this file too. |
| `frontend/assets/js/flow-signature.js` | **New.** Presentation only: puts the header in its over-the-photo state (`jw-header.js` decides before the hero exists), adds `.sg-dock` to the card, sets the headline's "to" in gold italic, and moves the date strip and the search/sort bar into the results column under a "Departures" heading with the Sample schedule badge (ids intact). |
| `frontend/assets/js/booking-card.js` | `setCollapsed(true)` does nothing when `<body data-card-open>` is set, so the results card stays open as the board's "Modify search". **Changed in part 2:** it may fold while the dock is pinned (`.is-stuck`). |
| `.claude/launch.json` | A `web-boards` entry serves the repo root on port 8471, for viewing the boards. |

**F1 as built, against the board:**
- **Hero:** the destination photo (`jw-products.js` picks it from the route), 380px with the board's top and bottom fades; the eyebrow is the renderer's own sub-line ("Flights · Fri, 18 Dec · 2 Adults"); the headline is Cormorant 62px. The route drawing is hidden.
- **Modify search:** the real flights card (trip pills, From/To/Departure/Passengers/Cabin, gold Search, the special-fare chips), not the board's simplified four-field row, so nothing the card can do is lost.
- **Results:** filters panel at 290px; date tiles; the search bar with Sort by; navy sort pills; the offers band (live coupons only); flight cards on the board's three-column grid with the facts row and View details opening in place.
- **Kept from the live page, not the board:** the card's price reads "incl. taxes" (what the code knows) rather than "per adult", and its button says "Select" rather than "Book Now". There is no "Best" ribbon on the first card: nothing in the data says which flight is best, only the chosen sort.

**Checks:** light and dark at 1440×900, each part compared with `boards/FlowResults.html`; the landing page is unchanged after the split. The browser test results are in part 2 below.

### 6 Dec 2026: the flight flow, part 2 (F1 finished, F2–F8 started; uncommitted)

**Where it stopped.** F1 is finished for all three trip types. F2–F8 has its **JavaScript done but no CSS yet**, so if you open a booking now (Select on a flight) you see the **old** booking sheet plus a few half-arranged pieces: the stepper is visible again in the old styling, "Back to flight results" sits in the bottom bar, and the hero eyebrow/title paragraphs exist but are unstyled. **The first job is writing the F2–F8 CSS** (spec below). The local server had stopped answering on port 8000 at the end of the session: start it again with the `backend` entry in `.claude/launch.json`.

**F1, finished in this part:**
- **Multi-city result cards** (`.jf-leg-card`, `.jfl-*`) are laid out on the one-way card's grid: the wrappers `.jfl-main`, `.jfl-body`, `.jfl-price` and `.jf-acts` are `display: contents`. The sample note is a pale-gold strip across the card's top. Select and View Details share the one-way rules through `:is(.jf, .jf-leg-card)`. A picked leg's Select turns navy.
- **Round-trip cards** (`.jf-trip`, `.jft-*`): both legs stacked on the left (each with a gold Onward/Return tag), the price and "Select This Trip" on the right behind a dashed rule, and the three fact cells in a row.
- **Leg selector** (`.fx-legs`, in `#fxDates`): white cards; the one on screen is pale gold with a navy number badge.
- **Multi-city hero:** the itinerary line sits under the headline. The photo grows with the headline: `flow-signature.js` sets `--fs-media-h` to (card top + 138px), never below 380px. On phones the itinerary is one wrapping line of codes.
- **The pinned Edit Search bar is back.** With the card open in the hero, `flights-sticky-search.js` now pins it only once the page has scrolled past all of it; it folds to the one-line bar as it pins, and opens again when you scroll back up. Edit on the bar releases it and scrolls to the open card. The bar is restyled in Signature tokens (accent "Edit Search" button).
- **New tokens** in `flow-signature.css` (light/dark): `--good`, `--goodbg`, `--warn`, `--warnbg`.

**Browser tests** (run one file at a time: running them in parallel on this machine gives load failures). `JPW_BASE=http://127.0.0.1:8000 node --test --test-concurrency=1 --test-reporter=spec tests/js/browser/<file>`:

| File | Result | What fails and why |
|---|---|---|
| `results-layout` | 3/3 | — (the card-width floor is now 870px: the board's 290px rail leaves 876px cards) |
| `service-nav` | 27/27 | — |
| `multi-city` | 38/41 | (1) and (2): the sample badge reads "Sample schedule", not "Sample schedule — demonstration data". `travel-explore.js` `markSupplierMode()` calls `applySupplierBadge()` without the multi/round text and resets it; this looks like a race that predates the redesign, but check it. (3) View Details is 60px tall on the multi-city card and 48px on one-way: both stretch to their grid row. Fix: `align-self: start` on `:is(.jf, .jf-leg-card) .jf-more`. |
| `round-trip` | 3/5 | (1) "the card folds back" after submitting from the editor: on the Signature page the card stays open by design, so update that assertion (expect it open, or check the bar only once pinned). (2) `clipped: jft-city @1024`: let `.jft-city` wrap (`white-space: normal`). |
| `flight-filters` | 18/20 | The filter-section order now includes `fareCategory` (added in commit `efd40e7`, before the redesign). The test's expected lists are out of date. Not caused by the redesign. |

**Tests updated to the Signature design** (old night-band/orange/"Fare Summary wash" values replaced): `multi-city.ui.test.mjs` (leg cards, page/filter colours, the computed-style comparison no longer opens the booking sheet, the picked Select is navy, photo opacity is 1, the sample banner is the pale-gold chip) and `results-layout.ui.test.mjs` (card-width floor).

**F2–F8: what is already in place (JavaScript):**
- **`booking-flow.js` `renderSteps()`:** the stepper is shown again, only when `body.sig-flow`. Elsewhere it stays hidden as before. The live steps are numbered from 1, Search shows only its tick, and the line under it reads "Step 1 of N · **Fare**", where N is the flow's own step count. The labels are the flow's own (Fare, Traveller Details, Seats, Add-ons, Review, Payment…). The board's "Travellers"/"Confirmed" wording was not copied into the code. **Not yet seen in the browser:** the server went down first.
- **`flow-signature.js` §6** (it watches the page for `.bk-sheet.is-flight`):
  - wraps `#bkItin` and `#bkSteps` in a new `div.fs-bkcard`;
  - moves `#bkExit` ("Back to flight results") to the start of `#bkFoot`;
  - adds `p.fs-bk-eyebrow` ("IndiGo 6E 413 · HYD → BLR", from the sheet's own h1 and kicker) and `p.fs-bk-title` (`aria-hidden`; the step's own heading from `#bkMain`, with its last word in `<em>`) to `.bk-pagehead`, and repaints both on every step;
  - sets `--fs-bk-photo` on `.bk-pagehead` to the results hero's photograph.
  - The sheet's real h1 (the flight) is meant to stay for assistive tech, visually hidden.

**F2–F8: the CSS still to write** (in `flow-signature.css`, before "THE BOOKING FOOTER"; prefix `body.sig.sig-flow.jw-prod[data-sp-service] .bk-sheet.is-flight`). Measured from `boards/FlowFare.html` at 1440px:
- **Page:** `#bkRoot` background `var(--bg)`, `overflow-x: clip`. The sheet is `width: min(1240px, 100% - 48px)`, no padding. The fixed header stays solid navy above (bk-inpage).
- **Hero** (`.bk-pagehead`, currently `display: none` in booking-ref.css): flex column, gap 8, padding `34px 24px 132px`, white text. A full-bleed `::before` (100vw) holds the navy top fade over `var(--fs-bk-photo)`, fading to `var(--bg)` at the foot. Eyebrow: 13px/700, .16em, uppercase, `--hero-gold`. Title: Cormorant 62px/500, white; the `em` is italic `--hero-gold`. Hide `.bk-kicker` and `.bk-title` visually (sr-only).
- **Card** (`.fs-bkcard`): margin `-104px 0 44px`, radius 22, surface, 1px border, shadow `0 24px 60px rgba(0,0,0,.16)`.
  - Flight line (`.bkf-itin`): grid `1fr auto`, padding 16/24. `.bkf-itin-head` on the right, with a left rule: the "One Way Trip" title in 13px muted, the chip, and "Modify Flights" as a gold link.
  - Each `.bkf-seg`: grid `92px 150px 1fr auto`, with `.bkf-seg-head` as `display: contents`: a white logo box 92×44, the carrier, the times as one-way cards (26px/800, codes hidden, a dashed line with the plane), and the date on the right.
  - Stepper (`#bkSteps`): field background, top rule, bottom radius 21, padding 14/24; it carries an inline `display` from the JS. Dots 26px: done = accent with tick, current = chip with accent ring and a 4px halo, upcoming = outlined. Lines between steps 1.5px, accent once done. Labels 13px, current 800. Put `.bk-steps-now` absolutely under the card (`top: calc(100% + 14px)`).
- **Body** (`.bk-body`): grid `1fr 370px`, gap 26.
  - Step panel `.bkf-card`: radius 20, 1px border, surface. Head padding 22/26 with a rule under it; `.bkf-h2` 21px/800 sans; `.bkf-sub` 13px muted.
  - `.bkf-strip.is-warn`: `--warnbg`, radius 12.
- **F2 fare cards** (`.bkf-ff-grid`: 3 columns, gap 14; `.bkf-ff`: radius 16, 1.5px border, padding 18; `.is-on` is chip background with an accent border):
  - the radio `.bkf-radio` 20px, with an accent dot when on;
  - `.bkf-ff-tag` an outlined pill;
  - price 26px/800;
  - `.bkf-ff-grp` 11px uppercase muted;
  - `.bkf-ff-line` with mask icons (is-yes a green tick, is-no a muted ×, is-later a gold dot with its `b` on a second line, muted);
  - `.bkf-ff-cta` a full-width button, accent when `.is-on`.
- **Rail:**
  - `.bk-price.bkf-fare` radius 18; title 18px/800; lines 14px with the value in 800; the `.bk-price-total` and `.bkf-incl` rows on a chip band.
  - `.bkf-assure` on `--goodbg` (`.is-plain` on surface).
  - `.bkf-benefits` as a card with chip icon tiles.
- **Bottom bar** (`#bkFoot`): sticky bottom, surface; full bleed via `box-shadow: 0 0 0 100vmax var(--surface); clip-path: inset(-40px -100vmax 0)`; top border.
  - `#bkExit` an outlined button.
  - `.bkf-foot-total` amount 26px/800.
  - `#bkNext` accent, 15px/800, padding 14/26, radius 14, no uppercase.
- **Narrower:**
  - 1100px: rail 320px, fare grid 2 columns, step labels hidden except the current one.
  - 900px: one column; the itin head goes under the line.
  - 760px: 40px title; the card at -90px; the fare grid is 1 column; the bar wraps and hides the trust and legs blocks.

**Then:** check F2 in light and dark against the board, and do F3 Travellers, F4 Seats, F5 Add-ons, F6 Review, F7 Payment (`payment-screen.js`) and F8 Confirmed (`booking-ticket.js`) the same way, each against its board. To read a board's real values, open it via the `web-boards` preview (port 8471, `/docs/web-redesign/boards/<Board>.html`) and read computed styles in the browser. After that, fix the 4 test items above that are ours, then H1–H7. Run `python scripts/stamp_asset_versions.py` after every CSS/JS edit.

### 6 Dec 2026: part 3 (F2 finished; hotel flow started; uncommitted)

**Where it stopped.** F2 (Choose your fare) is built and checked. The hotel flow has H1 built and the H2–H7 chrome in place; the **next job is each hotel screen's own body**, H2 to H7, then F3–F8's bodies (see "Next" below). Previews used: the `backend` entry on port 8000 and `web-boards` on 8471.

**F2, built** (`flow-signature.css`, block "F2–F8 · THE BOOKING SHEET", before "THE BOOKING FOOTER"):
- **Page and hero:**
  - The sheet is `min(1192px, 100% - 48px)`, the same content width as the results.
  - The hero is a full-bleed photo with fades: the eyebrow (flight · route) and the step heading in Cormorant, with a gold italic last word.
- **Card:**
  - The flight line is a grid: a 92×44 logo, the carrier, the leg as `140px 1fr 140px`, and the date.
  - Round trips get a dashed rule between legs, via `.bkf-seg ~ .bkf-seg`; `.bkf-seg-link` sits between them.
  - The stepper has 26px dots (done = accent with a tick, current = chip with a halo). "Step N of 7 · X" sits under the card.
- **Body:**
  - Fare cards: 3 columns, the radio, the tag pill, a 26px price, and mask-icon lines (tick, ×, a gold dot for "later").
  - The rail is a white Fare Summary with the total on a `--chip` band.
- **Bottom bar:** Back (`#bkExit`, moved there by `flow-signature.js`) | trust | route | total | accent Continue.
  - **Phones:** nothing is hidden. The rows are trust + total, then the route, then Back (arrow only, `font-size: 0`, so the text stays as its accessible name) beside a wide Continue.
- **Narrower widths:**
  - At 1100px the date goes under the carrier.
  - At 900px it is one column.
  - At 760px the leg is a compact grid and the step labels are hidden.
- **Fixes found while checking:**
  - `booking-ref.css` at ≤980px sets `.bkf-seg { flex: 1 1 250px }`, which made 250px-tall rows. Fixed with `flex: none`.
  - At ≤560px the same sheet stacks `.bkf-card-head`. The fare head is now forced back to a row.
  - The sheet was briefly 1240px wide while the results were 1192px. Now matched.
- **Kept on purpose:**
  - A single published fare keeps the full-width card.
  - The flight line's right side is the live "One Way Trip · 1 Flight / Modify Flights".
- **Console:** the three `400` errors on `POST /api/customer/bookings/quote` read "That flight is not on the current schedule." They come from the return leg of a sample round trip. This is backend schedule data, not the redesign.

**Hotel flow** (`hotels.html` now carries `body.sig.sig-flow.sig-stay` and `data-card-open`):
- **Wiring in `hotels.html`:**
  - the theme script before first paint and the Signature fonts;
  - then `signature-base.css`, `flow-signature.css` and the new **`stay-signature.css`**, loaded last;
  - then `signature-base.js`, `flow-signature.js` and the new **`stay-signature.js`**.
  - The hotel hero is the same journey hero flights uses, so `flow-signature.*` already does the header over the photo, the open Modify search card, the photo height, the filters (`.ff-scope`) and the booking footer.
- **`stay-signature.css` §0 is a palette bridge.** It points the `--hr-*` and `--ds-*` tokens at the Signature tokens inside `.hr-scope`. Every hotel screen takes the palette and dark mode from it before any per-screen rule.
- **The service strip (`#jwServiceDirectory`) is hidden.** The board has none, and flights.html has none.
- **H1, built:**
  - **Hero:** the stay drawing is hidden. The stay line is the eyebrow ("Hotels · …"), and `#hrHeading` is the serif headline with a gold last word (`stay-signature.js` §1). "Sample rates" is an outlined pill. The honest photo caption sits under the card.
  - **Modify search:** the hotel row is a flex row. It now has the board's 18px values, a 170px button and minimum widths so "2 Nights" and "2 Rooms • 3 Adults" are not cut off.
  - **Results:** filters 250px | results at the 1240px measure. Sort chips are pills (pressed = navy), offers sit on the dark band with a dashed code, and the cards are `210px 1fr 196px`: serif name, Instant booking pill, rating chip, facts, amenity pills, and the rate column on `--field` behind a dashed rule. Selected = gold border and a "Selected" chip. The heart is navy, red when saved.
  - **Action bar:** surface, accent Continue, a 24px/800 total.
- **H2–H7, the shared chrome** (CSS under `body.hr-booking`; `stay-signature.js` §2):
  - **Hero:** the photo comes back under the booking screens. A display copy of the screen's own first heading is the headline (gold last word, except when it is the hotel's name, as on H2). The eyebrow is "Hotel · area, city", taken from the Booking Summary.
  - **Stepper:** the stepper slot is the card overlapping the photo (-118px). It holds the numbered steps and a "Step 2 of 6 · Room" line.
  - **Grid:** `1fr 370px`.
  - **Booking Summary:** a white card with the total on the `--chip` band, a green free-cancellation callout and the trust rows in chip tiles.
- **The stepper is back on hotels, Signature page only.** `hotel-results.js` `stepperHtml()` had `SHOW_JOURNEY = false` (an owner request of 2026-10-04). It now draws when `body.sig-stay`, the same call part 2 made for the flight stepper. The approved boards and §7 show it on every step.

**Decided 6 Dec 2026: no rail on H1.** Board H1 has a **Booking Summary rail on the results screen**. The owner chose to keep it out, as the 2026-10 decision in `hotels.html` already said. The board is overruled on this point, and `results-layout` tests that the rail stays out. The background: `hotels.html` records an owner decision (2026-10) to have none there, so it is left out, and H1 uses the 1240px measure instead of the board's 1320px three-column one. If the rail should come back, add `<aside id="hrSummary">` to `#hrRoot` (`hotel-results.js` already paints it when present) and widen H1 to 1320px.

**Tests** (one file at a time, `JPW_BASE=http://127.0.0.1:8000 node --test --test-concurrency=1 --test-reporter=spec tests/js/browser/<file>`):

| File | Result | Notes |
|---|---|---|
| `booking-footer` | 2/2 | Test updated: `#bkExit` (Back) now counts as a bar section, so the side padding is measured from it. |
| `summary-card` | 3/3 | Test updated: on a `body.sig` page the total must sit on the `--chip` band. The old gold-wash check still applies elsewhere. |
| `booking-width` | 2/3, then fixed | Flights and hotels both measure 1192px now. The test's hard-coded reference changed from 1296 to 1192. **Re-run it** to confirm 3/3. |
| `round-trip` | 3/5 | Same two failures as part 2 ("card folds back", `.jft-city` clipped at 1024). |

`stamp_asset_versions.py --check` is clean.

**Next, in order:**
1. **H2 body.**
   - The board uses the hotel's own photo as the hero and has no photo card in the column. Live, `.hd-hero` repeats the photo and the name under the hero: decide how to fold it in (for example the hotel photo into `#siteHero .jp-jh__media`, and `.hd-hero` visually reduced). This needs `HotelPhoto.resolve` for a verified photo; otherwise keep the city photo.
   - Then the glance tiles (5 columns), the tabs and the panels against `boards/HotelDetails.html`.
2. **H3 rooms.** The Room 1/Room 2 switcher and the room cards still have hard-coded white backgrounds (visible in dark mode).
3. **H4 to H7:** guests, review, payment (`hotel-payment.js`) and confirmation (`hotel-confirm.js`), each against its board. The board templates are easiest to read extracted from each board's `dc-template` block.
4. **F3–F8 bodies** against their boards.
5. **Narrower widths for the hotel screens.** Only the desktop is designed; ask before inventing.
6. **The test fixes still ours:** round-trip × 2, multi-city × 3 (see part 2).

### 6 Dec 2026: part 4 (hotel bodies H2–H7 dressed; uncommitted)

Everything is presentation: `stay-signature.css` (one section per screen, in order H2 … H7) and two small additions to `stay-signature.js`. No hotel-*.js logic or markup changed. Every screen was checked at 1440×900 in light and dark mode.

- **H2 details:**
  - The live `.hd-hero` is visually hidden (it stays for screen readers). The hero shows the name plain, with the stars and the "4.6 Excellent" rating copied under it (`.ss-bkhead__meta`).
  - The glance list is 5 pale tiles. The tab strip is the top of one card with the panel under it.
  - Amenities are a 3-column grid, and the room rows have pill perks.
  - A verified photo of this hotel becomes the hero (`.ss-hotel-photo`). Otherwise the city photo stays. No hotel has a verified photo locally yet.
- **H3 rooms:** `#hrmMain` is the board's single card.
  - **Shared screen head**, also used by H4: a 40px icon tile, 21px/800 heading, and the hotel under it. jw-hotels' gold kicker is removed.
  - Room 1/Room 2 switcher tiles; serif room names; the rate column on `--field`. Selected = accent border on chip.
- **H4 guests:**
  - **One card:** the head and the room groups are drawn as one card. Each room has "Room 1" in the serif and "Superior Room · 2 adults · Room only" beside it.
  - **Guest blocks:** each guest is a 16px-round block. The lead guest's block has an accent border, a chip head and an accent avatar disc.
  - **Fields:** a 12-column grid (title 2, names 5, then 4s, the last pair 6). Labels are 12px uppercase, and inputs have the 12px radius on the surface.
  - Special requests are a card of their own.
- **H5 review:** one card per subject, each with an icon tile, a 21px/800 title and an "Edit …" link.
  - **Hotel:** a 120px photo, serif name, and the 5 stay facts in pale tiles across the full width (`.hr-rv-hotel-body` is `display: contents`).
  - **Rooms:** pale fact tiles, pill perks, and a dashed price rule.
  - **Guests:** table-style rows (name · who · contact). A room with no named guest reads "Guest details not added", as on the board (CSS text).
  - **Extras:** two across, accent on chip when ticked.
  - **Coupon:** the dashed STAYMORE ticket, a field-ground input, and a navy Apply. The coupon stays in the column where `hotel-review.js` draws it (the board has it in the rail).
  - **Page heading:** the "Review your booking" heading is visually hidden, since the hero already says it.
- **H6 payment:**
  - **Methods:** two across, each with its radio and an icon tile (UPI phone, card, bank, wallet). The chosen method is accent on chip.
  - **Notices:** tinted notes (sign-in = warn, demo = field, done = good).
  - **Not built:** `hotel-payment.js` draws no amount band or method panel (QR/card brands), so neither is invented. The board's band and panel wait for the gateway work.
- **H7 confirmation:**
  - **Hero:** "Booking reference JPH…" over "See you at *Taj Palace*" (`stay-signature.js` reads both from the confirmation). The banner title gets its italic last word ("Payment *Received*").
  - **Result card:** the banner and the status row form one card. It has an 84px tick ring (a calendar on warn when the booking is pending), the 28px reference on the right, and status pills (1em radius, so a long pending line wraps as a soft box).
  - **Below it:** numbered next steps on chip discs, and the actions card (My Trips in the accent, voucher dashed and disabled, Done in navy).
  - **How it was checked:** in the browser only, by stubbing `BookingApi` with a placeholder booking (₹0, JPH000000). No real booking was created. Seeing it end to end needs the sign-in and a demo payment.

**Tests** (run one file at a time against :8000, after part 5's changes too):

| File | Result | Notes |
|---|---|---|
| booking-width | 3/3 pass | The hotel phone action bar keeps 24px sides, on the content edges. |
| booking-footer | 2/2 pass | The hotel bar was 217px tall on phones against 196px clearance. A compact ≤720px block in `stay-signature.css` fixes it. |
| summary-card | 3/3 pass | The hotel test now accepts the Signature design (`sigBand`), whose total sits on the pale-gold `--chip` band, as the flight test already did. |

**Next, in order:**
1. **Owner decision, still open:** the Booking Summary rail on H1 (see part 3).
2. **F3–F8 bodies** against their boards.
3. **Narrower widths** for the hotel and flight screens. Only the desktop is designed, so ask before inventing.
4. **Our test fixes:** round-trip × 2, multi-city × 3 (see part 2).
5. **Later, with a gateway:** H6's amount band and method panel, and H7's "Your booking" actions in the rail as on the board.

### 6 Dec 2026: part 5 (flight bodies F3–F8 dressed; uncommitted)

Everything is presentation: one new section in `flow-signature.css` ("-- 9. F3–F8", just before "-- 8. narrower") plus phone rules inside §8, and one addition to `flow-signature.js`. No booking-*.js or payment logic changed. Every step was walked end to end with a demo booking (HYD → VGA, test.customer) and checked at 1440×900 in light and dark, and at 390×844.

- **Token bridge:** at the top of §9 the old `--bkf-*` and `--ds-*` tokens that `booking-ref.css` and `jw-products.css` paint with are mapped to Signature tokens, so the later steps lose their red/navy/purple. `--bkf-red` is left alone (it marks required fields and errors). F2 was rechecked afterwards: unchanged.
- **Step heads:** every card head (except F2's, which has its own) gets the board's 40px icon tile. People for travellers, a receipt for GST, a seat, a bag for add-ons. A card picks its icon with `--fs-card-icon`.
- **F3 travellers:** the lead traveller's block has an accent border and chip head. Fields sit on a 12-column grid (title 2, first name 4, the rest 3, wide ones 6). Labels are 12px uppercase, and "(optional)" is added in CSS to optional fields. Inputs are 48px with the 12px radius.
- **F4 seats:** passenger and legend cards on the left, the fuselage on the right (field ground, round nose, the cockpit bubble). Seats are 40px with a back-rest radius. Occupied seats are grey with ×, preferred are chip/accent, extra legroom is good-green, and the selected seat is accent. The fuselage fits its column (it was 44px too wide).
- **F5 add-ons:** underlined tabs, the sector as a navy pill, options three across with the picture first on a pale panel. The radio sits bottom right, level with the price, and "Best value" rides the card's top edge. The bag pictures are recoloured gold as on the board (No extra baggage stays grey).
- **F6 review:** one card per subject with an icon tile, a 21px/800 sans title (it was serif), and "✎ Edit" on the right. Contact facts are three across with labels, and the coupon sits in the rail as the logic draws it.
- **F7 payment:** the amount is its own navy card above the payment card, as on the board. The step is one element, so the white card is painted behind the rows after the band, and the band is a fixed 136px tall. Methods are two across, the chosen one accent on chip. The `.jpay` success card is restyled.
- **F8 confirmed:**
  - **Hero:** "Booking ID JWFL…" over "You're going to *Vijayawada*" (`flow-signature.js`, `paintHead`).
  - **Result card:** an 84px tick ring and "Booking *confirmed*" in the serif. The references are in pale tiles three across, then the travellers card and the actions card.
  - **Width:** the result now fills the content width (`booking-ref.css` held it to 640px).
- **Not built (nothing invented):** F7's QR/method panel and the "JackPots World Tours & Travels" line in its band, F6's flight-facts strip in the review head, and F8's e-ticket band, "Your ticket" rail and "Need a change?" card. The logic draws none of them. They wait for the gateway and ticketing work.
- **Phones (no board):** the same sensible stack as F1–F2.
  - **Under 760px:** fields two up, the seat panel above the map, payment methods one per row, and smaller F8 type.
  - **Under 560px:** one field per row, 32px seats so the whole map fits a 390px screen, and add-ons one per row.

**Tests:** booking-width 3/3, booking-footer 2/2 and summary-card 3/3 all pass (see the table in part 4). `stamp_asset_versions.py --check`: 0 stale. Round-trip and multi-city were not re-run, and their known failures from part 2 remain.

**Next, in order:**
1. **Owner decision, still open:** the Booking Summary rail on H1 (see part 3).
2. **Narrower widths** for the hotel screens and a proper phone design for both flows. Only the desktop is designed, so ask before inventing.
3. **Our test fixes:** round-trip × 2, multi-city × 3 (see part 2).
4. **Later, with a gateway:** the F7/H6 method panels, and the F8/H7 ticket band and rail actions.

### 6 Dec 2026: part 6 (the known test failures fixed; uncommitted)

Every flight and hotel browser test now passes. Some fixes are in the pages and some in the tests:

- **Multi-city/round-trip sample badge** (`travel-explore.js`): a real race, older than the redesign. The search set "Sample schedule — demonstration data", then `markSupplierMode()` relabelled every badge without a text and reset it to "Sample schedule". The hero now remembers its text on the badge (`data-sample`), and `applySupplierBadge()` falls back to it.
- **View Details** on a multi-city card stretched to its 60px grid row. It now sits at the top of the row with a 48px minimum, the same as one-way.
- **Round-trip cards at 1024px:**
  - The airport name was cut by a two-line clamp in the base CSS. The clamp is lifted.
  - Below 1100px the carrier column is now 156px (it was 190px), so the times, the "1h 20m / Non-stop" middle and both airport names no longer overlap.
- **Hotel results below 901px:** `stay-signature.css` set the 250px filter column at every width. The filters are a drawer there, so the cards were squeezed to 250px. That rule is now desktop-only.
- **Hotel action bar on phones:** 24px sides, on the content edges (part 5's compact block had 20px).
- **Tests updated, not the pages:**
  - `round-trip`: on the Signature page the search card stays open in the hero after a search and folds as the bar pins, so the test checks that.
  - `flight-filters`: the expected section order now has the Fare type section (`fareCategory`), which the code gained before the redesign.
  - `results-layout` and `booking-width`: they open tomorrow's flights (`flightsPath()`), because today's sample schedule is empty late in the evening.

**Tests** (one file at a time, :8000):

| File | Result |
|---|---|
| round-trip | 5/5 |
| multi-city | 41/41 |
| flight-filters | 20/20 |
| results-layout | 3/3 |
| booking-width | 3/3 |
| booking-footer | 2/2 |
| summary-card | 3/3 |

`stamp_asset_versions.py --check`: 0 stale.

**Next, in order:**
1. **A phone design for both flows.** Only the desktop is designed, and the phone layouts are a sensible stack, so ask before designing them properly.
2. **Later, with a gateway:** the F7/H6 method panels, and the F8/H7 ticket band and rail actions.

**Decided after part 6:** the H1 Booking Summary rail stays out (see part 3).

### 6 Dec 2026: part 7 (mockups for the other services, the Holiday Packages pilot; design only)

- The user asked for mockups of every other service and its flow. Cruises and Gaming Packages are removed from the site and are left out.
- **The plan the user chose:** full booking flows. Holiday Packages comes first as the pilot; the user reviews it, then the remaining eight follow in batches.
- **Built:**
  - `build/board_kit.py`, the shared board pieces.
  - `build/build_packages.py`.
  - Eight boards, `boards/PkgList.html` to `PkgConfirmed.html`, listed in `index.html` and specced in **section 7b**.
- **Checked** at 1440px in light and dark, in the web-boards preview (:8471):
  - No console errors.
  - The filters, sort, tabs, departure months/dates, counters, Adult 2, GST, add-on ticks, agree tick and payment methods all respond.
- No site code was changed.

**Next:**
1. The user reviews the P1–P8 look.
2. Then the remaining boards, built with the same kit, in batches:
   - Insurance and Visa, which have real flows.
   - Then Villas, Trains, Buses, Cabs, Tours & Attractions and Forex, each as a full flow (results → details/seats → travellers → review → payment → confirmed).

**Later in part 7:** the user asked for the boards on the canvas. P1–P8 are now on https://claude.ai/artifact/Hwep4yUXBK6VdUVzYmjwGx (made with `build/to_canvas.py`; the photos are uploaded to the canvas). Put the other services on the same canvas, or on one canvas per service, the same way.

### 7 Dec 2026: part 8 (all other services mocked up and on the canvas; design only)

- The user approved the P1–P8 look ("Looks good, continue"). The other eight services were built with the same kit; section **7c** lists them.
- **Built:**
  - `build/build_insurance.py` (I1–I5) and `build/build_visa.py` (V1–V6), from the real flows.
  - `build/svc_common.py` and one script each for Villas (VL1–VL6), Trains (T1–T6), Buses (B1–B6), Cabs (C1–C5), Tours & Attractions (A1–A5) and Forex (FX1–FX5), from `marketplace-services.js`.
  - 52 boards in total in `boards/`, all listed in `index.html`.
- **Checked** at 1440px, light and dark, in the web-boards preview: no unfilled holes, no console errors, and the pills, filters, sort, date strips, class tiles, seat map, points, counters, folds, ticks, uploads and payment methods respond.
- **Canvas:** https://claude.ai/artifact/Hwep4yUXBK6VdUVzYmjwGx now has nine pages, one per service, each a clickable flow (Play on the first screen). The orange note on the Holiday Packages page explains how to use it.
- No site code was changed. Nothing is committed.

**Next:** the user reviews the services on the canvas. Then the build: restyle each service's pages in the order the user picks, keeping their logic (section 7c says what to ask first).

### 7 Dec 2026: part 9 (as-in-the-code boards for the six preview services; design only)

- The user kept the 7c flows ("these are good") but wants to implement from boards that match the code today. Built `build/build_preview.py`: 12 boards (`VillaToday`, `VillaTodayDetails`, `TrainToday`, ... `FxTodayDetails`), section **7d**.
- **Checked** at 1440px, light and dark: no unfilled text, no undefined/NaN; Search fills the sample search and the code's title and meta; filters, Clear all, Sort by (Price: low to high reorders ₹999 / ₹1,399 / ₹1,699 on buses) and the popup work.
- **Canvas:** each of the six service pages now has a "Build this" row on top; the proposal flow moved down under a "Later" title.
- No site code was changed. Nothing is committed.

**Next:** the user reviews the "Build this" rows. Then restyle `marketplace-services.js` / its CSS to match them (presentation only), then the other services.

### 7 Dec 2026: part 10 (as-in-the-code Packages boards, Insurance fixes; design only, on the canvas)

- Checked P1–P8, I1–I5 and V1–V6 against the code. Visa matches. Insurance matched except premiums and the demo note. Packages differed a lot (P1 Book now / tick filters / sort chips, P2 tabs, P3 month pills and counters, P5 visa card, P8 "What happens next").
- **Built `build/build_pkg_today.py`**: 8 boards, `PkgToday` (list), `PkgTodayDetails` (Dubai), `PkgTodayDeparture`, `PkgTodayTravellers`, `PkgTodayAddons`, `PkgTodayReview`, `PkgTodayPayment`, `PkgTodayConfirmed`, from package-listing.js, package.js, booking-flow.js and booking-flows.js pkg(). Data from `build/packages_catalogue.json` (local API, 7 Dec). Prices stay `₹[PRICE]`. Sections Dubai lacks (highlights, itinerary, hotels, exclusions, more packages) are drawn with placeholders inside a dashed box labelled "Drawn only when the package has them". These replace P1–P8 as what to build; P1–P8 become "later".
- **Insurance fixed** in `build_insurance.py`: premiums from insPremium() for the boards' trip (Thailand, 12–18 Dec, 2 travellers: Essential ₹1,126, Plus ₹1,736, Gold ₹2,206, Elite Max ₹2,808; with JPSAFE25 ₹1,302 + GST ₹234 = ₹1,536), Price sort works, and the code's "Demo mode: no money is taken…" line on I4.
- Checked at 1440px, light and dark: no unfilled holes, no undefined/NaN; list shelves, filters, sort and the Edit strip respond.
- **Done (7 Dec):** the 3 photos are uploaded and in `canvas_assets.json`. `to_canvas.py` has `PKG_TODAY` + `add_pkg_today()`: on the Holiday Packages page the 8 `PkgToday*` boards are the top two rows, P1–P8 moved down under a "Later · proposal, not in the code yet" title, plus a note `packages-today`. The 5 Insurance boards are republished (canvas version 1796610801-1a8b; the user's own page `page-om2ney` is kept). `index.html` has a "Build these: Holiday Packages as the code draws them today" section; Insurance and Visa are marked as following the code. Booking boards 3–8 were screenshot-checked (light, plus Payment and Confirmed in dark).
- **What to build, all services:** Packages = `PkgToday*`; Insurance = I1–I5; Visa = V1–V6; Villas/Trains/Buses/Cabs/Tours/Forex = the `*Today` boards (§7d). Flights F1–F8 and hotels H1–H7 are already built. Everything else (P1–P8, VL, T, B, C, A, FX) is a proposal for later.

### 7 Dec 2026: part 11 (Holiday Packages built from the `PkgToday*` boards; uncommitted)

The user chose Holiday Packages as the first service to build. Presentation only: no markup, id, handler or data changed in package-listing.js, package.js or booking-flows.js.

- **Pages:** `packages.html` and `package.html` load the Signature fonts, the theme script (`jw-home-theme`), `signature-base.css/.js` and the new `pkg-signature.css/.js`; body gets `sig sig-pkg`. Every rule is prefixed `body.sig.sig-pkg.jw-prod.pk[data-sp-service]`.
- **`pkg-signature.js`** (moves and marks nodes only): 1 header over the photo (`is-over`, `.jw-hero-over`); 2 the service directory `<nav>` moved onto the search card as tabs (id kept); 3 the list photo sized to run 110px under the card's top (min 430px); 4 the booking sheet: `#bkExit` + `#bkSteps` wrapped in `.pk-bkcard`, the package photo handed to `.bk-pagehead` as `--pk-bk-photo`, the confirmation's mark/headline/line/facts gathered into `.pk-done-card`.
- **`pkg-signature.css`** sections: 1 tokens, 2 list hero, 3 search card + tabs, 4 shelves + filter rail, 5 toolbar/sort/offers, 6 cards, 7 empty/failed, 9 details page (full-bleed hero, overview + glance, highlights, days, hotels, included, dates, policies, folio, "Top … packages"), 10 booking steps (head, card with Back + "Step N of 6" + rail, Departure cards, traveller cards, add-on rows, review panels, payment cards + amount band, the shared demo-payment card, confirmation card + facts, fare summary + coupon, the bar), 8 narrower widths (1100/1000/999/900/760).
- **`booking-flow.js` renderSteps:** the progress rail is drawn under `sig-pkg` as well as `sig-flow` (it stays hidden on every other page).
- **Decisions:** during a booking the site bar stays solid and the photo starts under it, as on the flight steps (the boards draw the bar over the photo). The bar's Total stays the phone-only echo booking.css shows at ≤900px: on desktop booking-flow.js never refreshes it, so showing it would read ₹0. The confirmation's Back keeps the code's "Back to tour packages" (`hideBack`), not the board's "Back to Payment".
- **Fixed on the way:** main.css fixes every `<header>` to the window top, which pinned the traveller cards' heads (`.bk-pax-head`, `.bk-review-pax header`) over the page; main.css's `section { padding: 110px 0 }` on `.bk-addon-group`; jw-products.css's gold/uppercase non-flight fare total; phone shelf tiles squeezed by packages.css's indented count.
- **Checked** at 1440px light and dark: list, details (Dubai, Kashmir, Goa Beach Escape for highlights and "Top Goa tour packages"), every booking step Departure → Confirmation (confirmation via a stubbed `BookingStore.create`, no booking written), coupon list + applied coupon; at 390px the list, details and booking have no sideways scroll. **Not checked with real data:** itinerary days and hotels (no package in the local DB has any).
- **Bug fixed (user asked, 7 Dec):** `BookingFlow.refreshPrice()` never updated `#bkFootTotal`, so on phones the bar read ₹0 after picking a departure or changing travellers until the next step. It now repaints that echo with the same markup `paintParts()` uses (booking-flow.js). Checked at 390px: ₹0 → ₹1,24,740 on picking a date → ₹1,87,110 at 3 travellers, matching the fare summary.
- **Phone fixes (from responsive-states):** the list hero is `overflow-x: clip` (the scroll parallax scales its photo a little past the edge) and the offers strip wraps on phones.

### 7 Dec 2026: part 12 (Travel Insurance built from boards I1–I5; uncommitted)

Presentation only: insurance-flow.js (markup, data-act hooks, pricing, the purchase call) is unchanged.

- **insurance.html** loads the Signature fonts, the theme script (`jw-home-theme`), `signature-base.css/.js` and the new `ins-signature.css/.js`; body gets `sig sig-ins`.
- **`ins-signature.js`** (re-runs after every render, since the script replaces `#mktRoot` on each click): 1 the bar over the photo; 2 the hero photo is the chosen destination's when the site has one (`--ins-photo`: Thailand, UAE→Dubai, Singapore, Malaysia, Bali, Maldives, Sri Lanka, Schengen→France, UK, USA, Australia), otherwise the dark ground; 3 on plans / traveller details / payment / policy issued it builds `.ins-sg-hero` with an eyebrow from what the page shows (destination; insurer · plan; Booking ID) and moves the step's `<h1>` into it (last word gold italic, focus restored), then puts the search bar (plans) and the stepper in `.ins-sg-card` over the photo's foot.
- **`ins-signature.css`** is generated: edit `ins_src.css` (prefix written `P`) and build with `build_ins_css.py`; both live in the session scratchpad, so if they are gone edit the CSS directly. Icon tiles are SVG tokens per theme (`--ins-ic-*`, `--ins-mk-*` for masks) from the boards' icon paths. insurance-flow.css's `--ins-*` tokens point at the Signature ones. Sections: tokens/header (services strip hidden, as on /flights), photo hero, I1 card (two-part pills, four field boxes, Explore plans on the plan-type row), trust bar/cover tiles/claim steps/FAQ (heading left, one card of folds right), step card + rail, plans (filter rail, Sort select, plan cards with the dashed price column and the benefits grid), traveller cards (12-column fields as the board spans them, gold primary traveller, contact card head), the actions as a bar along the window's foot, "Your plan" summary + promo, payment (method cards with tile + radio, the panel beside), policy issued (result card, facts tiles, actions column, emergency band), narrower widths.
- **Checked** with headless screenshots at 1440px (light, dark for I3/I4/I5) and 390px (I1, I3, I5; no sideways scroll); the purchase was stubbed in the page (`axios.post`), so nothing was written. The step title is focus-restored after moving.
- **Not built, because insurance-flow.js does not draw them (waiting on the user):** I1 trip note ("A single trip can be at most 180 days"), section eyebrows, "Still unsure?" line; I2 destination thumbnail in the card, "Going to Europe?" note, sort chips (the code has a select), "Search" as a done first step and "Step N of 4"; I3 folding Traveller 2, the promo as its own card, the insurer and trust cards, Total + "Secure booking" in the bar; I4 the amount band, the method sub-lines (GPay, PhonePe…), the bank grid (the code has a select); I5 "You're covered" headline, policy number on the banner, the emergency three-step list, Email policy / Print actions, the help card.

### 7 Dec 2026: part 13 (Visa built from boards V1–V6; uncommitted)

Presentation only: visa.js / visa-data.js (catalogue, form, validation, uploads, submit, track, the call-back dialog) are unchanged.

- **visa.html** loads the Signature fonts, the theme script, `signature-base.css/.js` and the new `visa-signature.css/.js`; body gets `sig sig-visa`. The services strip is hidden (as on /flights and /insurance). The passport intro is kept.
- **`visa-signature.js`**: the bar over the photo; the enquiry form's hero shows the country's photo (its summary picture at 1600px) and the confirmation keeps it; the country page uses its own `--vz-bg`; landing and track show the board's London photo (CSS). Each screen's headline gets its last word in gold italic (the landing one has its own).
- **`visa-signature.css`** (built from `visa_src.css` with `R`/`X` prefixes by `build_visa_css.py` in the session scratchpad; edit the CSS directly if those are gone): photo hero with fades; search card (Manual visa enquiry as a link, 12px-round fields, gold button, trending chips); open landing sections with the board's eyebrow + serif headings; the rails' tabs as chips and the photo cards; the three promises as cards with icon tiles; the expert band dark; how-it-works tiles with serif numbers (01–04); all-countries chips; the disclaimer as a tinted note; visa-type cards (serif names, tag above, facts without boxes, document grid with Required/Optional chips, dashed price column); the help band; the form (section list, numbered section cards, Yes/No as two-part pills, upload rows, summary card with the Estimated band, help band); enquiry received (84px tick ring, reference, facts panel, numbered next steps); track; the call-back dialog; narrower widths.
- **Fixed on the way:** main.css's fixed `<header>` rule pinned the form sections' numbered heads to the top of the window, and its `section` padding — both reset inside #mktRoot.
- **Checked** with headless screenshots at 1440px (light; dark for the country page, form, landing and enquiry received) and 390px (landing, form; no sideways scroll). The enquiry was filled in the page and `VisaService.submitEnquiry` stubbed, so nothing was sent.
- **Board pieces not built (visa.js does not draw them):** the V3/V4 step card (Search · Visa type · Enquiry · Received), the V3 side rail (call-us note, passport-validity note, trust card), the V4 bottom bar, the V2 two-column dialog (the code's dialog is a three-step single card with its illustration), the V5 actions/help aside, the V6 status rail and document request card (the code's track card is kept, restyled).

### 7 Dec 2026: tests after parts 11–13

- **Fixed from the test run:** /packages layout shift 0.26 → 0.07 (1440) / 0.01 (820) / 0 (375): the services strip's 88px top margin held the page down until pkg-signature.js moved it onto the card. It now stays out of the flow until then, and the card keeps its 53px row free; the tabs stay one row at every width. Touch screens: the shared Signature header's Light/Dark buttons and phone link (signature-base.css, `pointer: coarse`), the package tabs, filter rows, card titles, Back and Read more, the insurance traveller counter and the visa trending chips are all 32px+ targets. The list hero is `overflow-x: clip` and the offers wrap on phones.
- **Pass:** responsive-states 5/5, service-nav 27/27, hero-stability, packages-filters 2/2, booking-width 3/3 (a hotels run failed once on a missing element and passed on its own), booking-footer 2/2, summary-card 3/3. The suite's own MEASURE at 320/375/390/768 (touch) finds nothing on /packages, /package-details/1, /insurance and /visa.
- **Still failing, not from these pages:** layout-stability on /flights (0.30–0.86) and /hotels (0.17–1.4); clean-urls on gaming-packages (the page was removed and redirects home); responsive-interactions (landing header links, landing card controls, flight filters, hotel Booking Summary on phones); responsive-viewports on other pages (hdfc-uat-login, dashboard, cruises, cabs, activities, buses, login, gaming-packages, villas, forex, trains, hotels, flights: small targets and overflow).

### 7 Dec 2026: part 14 (Villas, Trains, Buses, Cabs, Tours & Attractions, Forex built from the `*Today` boards; uncommitted)

Presentation only: marketplace-services.js (the one page all six share: fields, filters, sorts, sample cards, Search, Clear all, Sort by, the Preview details dialog) is unchanged. The insurance and visa board pieces the code does not draw were left out (the user said "continue" without choosing; that list is still in parts 12 and 13).

- **villas.html, trains.html, buses.html, cabs.html, activities.html, forex.html** load the Signature fonts, the theme script, `signature-base.css/.js` and the new `mkt-signature.css/.js`; body gets `sig sig-mkt`.
- **`mkt-signature.js`**: the bar over the photo; the services strip moved onto the search card as tabs (id kept, as on /packages); the headline's last word in gold italic.
- **`mkt-signature.css`** (built from `mkt_src.css` with an `R` prefix by `build_mkt_css.py` in the session scratchpad; edit the CSS directly if those are gone): the board's photo per service (villas Goa, trains Bengaluru, buses Mumbai, cabs Hyderabad, activities Dubai, forex USA) with the fades; the search card with the tabs row (kept free until the strip arrives, strip out of the flow until then, so no jump), serif title, the "Search · Compare · Plan" chip, fields in one row, gold Search; the preview note; the toolbar with the serif title and the Sort select; the filter rail; the preview cards (art panel kept, serif names, pill tags, ghost View details, gold Request live availability); the six journey steps with serif numbers; the Preview details dialog centred (another sheet zeroed its margin); narrower widths; 32px+ filter rows on touch screens.
- **Layout shift fix, also on /insurance and /visa:** these pages are drawn by script after the first paint, so the footer first sat under the header and was then pushed off the screen (a whole-screen shift, CLS 1.0). `#spMain` now holds a screen's height from the start: CLS 0.007–0.01 on /villas, /trains, /insurance, /visa.
- **Checked** with headless screenshots: villas (searched, 1440 light), trains, forex (dark), buses' details popup, cabs at 390px. The suite's MEASURE at 320/375/390/768 (touch) finds nothing on any of the six (several were on the responsive-viewports failure list before).

### 7 Dec 2026: part 15 (earlier pages' test failures: flights, hotels, landing)

- **Layout shift, flights and hotels** (flow-signature.css §F1): the Signature hero rule reset jw-products.css's 560–620px reservation, so the first paint showed a 132px hero and the results were thrown down when it finished. The unfinished hero (`#siteHero:empty` / `.is-compact:not(.jp-jh)`) now holds the finished Signature height, measured at 360–1920px (flights 511/617/642/794/806/846, hotels 488/592/515/304). The card waits unseen until the band is in (it painted at the top of the hero, then dropped ~110px). Hotels on a phone keeps the card out of the unfinished hero (it finishes folded at 304px). The pinned Edit Search bar fades in from an unseen first frame, so its jump from the slot to the top is not drawn. Result: flights 0.08 / 0.02 / 0 and hotels 0.05 / 0.04 / 0.02 at 1440 / 820 / 375 with the audit's scrolling; **layout-stability passes**.
- **Flight filters on phones/tablets** (flow-signature.css): under 980px the rail column was hidden, and the filter sheet lives in it; the column shows while the sheet is open (`:has(.tx-filters.tx-open)`).
- **Hotel Booking Summary on phones** (stay-signature.css): the details grid was held at content + 370px at every width; it stacks under 1024px again, as hotel.css has it.
- **Landing card on phones** (signature-base.css): the special-fare chips' row could not scroll because its flex parents grew to the chips' width; the group and row are held to the card's width.
- **Tests now:** layout-stability, multi-city 41/41, round-trip 5/5, results-layout 3/3, flight-filters 20/20, booking-width, booking-footer, summary-card, service-nav 27/27 pass; responsive-interactions 9/10.
- **Two failures left are design questions, waiting on the user:** (1) responsive-interactions wants either the Flights / Hotels / Tour Packages links or a menu button in the header at 1280px; the Signature header removed the links (§5.2) and shows the menu button only on small screens. (2) hero-alignment wants the Flights and Hotels heroes identical (card top, card height, hero height); in the Signature build the hotels card is shorter (212 vs 270px, fewer fields) and its hero is 488 vs 511px.
- **Decided 7 Dec 2026 (owner):** the PC top bar (wider than 1100px) needs **no menu button and no service links**; the Signature bar stays as it is. `tests/js/browser/responsive-interactions.ui.test.mjs` now accepts a Signature page (`body.sig`) with neither above 1100px; below 1100px the menu button is still required and tested. responsive-interactions passes. Still open: hero-alignment (Flights vs Hotels heroes).
- **Decided 7 Dec 2026 (owner):** Flights and Hotels heroes stay different (card top/height, hero height; on phones Hotels' folded summary and higher heading). `hero-alignment.ui.test.mjs` accepts that for `body.sig` and still checks no overlap, a heading-to-card gap, no sideways scroll and a card that does not move (plus width, inset, corners and heading above 700px). The Hotels phone summary got a 14px gap under the "Sample rates" tag. hero-alignment passes.

### 7 Dec 2026: part 16 (owner's changes)

- **No services row on the six preview pages** (villas, trains, buses, cabs, activities, forex): the tabs the `*Today` boards draw on the search card are removed. `mkt-signature.js` no longer moves `#jwServiceDirectory`; `mkt-signature.css` hides it (as on /insurance and /visa). Holiday Packages keeps its tabs (not asked).
- **Landing search card raised:** `.sg-dock-wrap` margin-top −292px → −372px (−200 → −240 under 760px), in signature-base.css. The card now starts ~70px under the headline (it was ~150px) at 1280–1920px, ~80px on a phone.
- service-nav 27/27 and hero-stability pass after both.
- **Holiday Packages list: services row removed too** (owner, 7 Dec): `pkg-signature.js` no longer moves `#jwServiceDirectory` onto the card; `pkg-signature.css` hides it and drops the tabs styling and the reserved row. With the shorter card the photo's foot showed two lines (the shade's last 35% navy, and the parallax-scaled photo layer's edge); the shade now clears at the foot and ends 6px past the photo in the page colour. packages-filters 2/2, responsive-states 5/5, the phone measure clean; layout shift 0.07 at 1440, 0 at 375.

