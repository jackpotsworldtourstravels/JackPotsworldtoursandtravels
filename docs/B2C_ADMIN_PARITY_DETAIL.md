# B2C Website → Admin Portal: Detailed Parity Analysis (necessary items only)

**Status: analysis only — no code changed.** Written 2026-11-26. Companion to
`B2C_ADMIN_MAPPING.md`, going deeper on your two questions:
1. Does **everything a customer sees/does** on each B2C page have a matching
   control in B2C Admin Management?
2. Specifically — are the **hotel images/videos** the customer sees managed in
   the admin catalogue?

I have deliberately kept this to **necessary** controls and called out, at the
end, what I judged **unnecessary** so you can see what was filtered out.

---

## 0. Direct answer on media (images & videos)

**Videos:** the only video on the whole B2C site is the **homepage hero** cinematic
background (`home-cinema.js` / `hero-shell.js`, used in `frontend/index.html`).
Hotels, packages and destinations show **photos, not videos**. So there is **no
hotel/package "video" feature to manage** — adding video management would be
building something the site doesn't have. *(Not necessary.)*

**Hotel photos — real gap (code-confirmed):** the admin Hotels screen HAS an
**Images** tab (primary image + gallery), **but the customer site ignores it.**
The hotel admin module says so itself:

> *"HOTEL PHOTOS: the customer site currently picks a hotel's photograph by
> matching the property NAME (`hotel-image-map.js`), not from the row's image key.
> The keys chosen here are stored on the row, but the site does not read them yet."*
> — `admin-b2c-hotels.js`, lines 14–17; the modal repeats this to the admin.

`hotel-details.js` confirms it: the customer gallery resolves images by
**name-matching** (`hotelImageMatchLevel()`), which can even show "a Hyatt in
London for a Hyatt in Hyderabad." **So an admin cannot actually control the photos
a customer sees for a hotel.** This is the single most important parity fix.

**Packages & destinations:** better off — the customer pages read an `image` field
from the API (`package.js` uses `p.image` → `destArt()`; destinations resolve
through art helpers), so admin image choices are at least partially reflected.
Worth a short verification pass, but not broken the way hotels are.

---

## 1. Page-by-page parity (what the customer does → can the admin manage it?)

Legend: ✅ managed · 🟡 partial · ❌ not managed · ⚪ not needed (explained in §3)

### Homepage (`index.html`)
| Customer sees / does | Admin control | Status |
|---|---|---|
| Hero search (flights/hotels/packages) | Catalogue + supplier markup | ✅ |
| Popular destinations shelf + order | Destinations (reorder) | ✅ |
| "For You" recommendations | — | ❌ (necessary-medium) |
| Offers teaser | Offers & Coupons | ✅ |
| Hero cinematic video | fixed brand asset | ⚪ |

### Flights (`flights.html`)
| Customer sees / does | Admin control | Status |
|---|---|---|
| Live search / filters / results (TBO supplier) | Flights = supplier-driven, no stock (correct) | ✅ (by design) |
| Airline/price markup | Suppliers & Pricing | ✅ |
| Make a flight booking | Bookings (view only) | 🟡 — no status actions / resend e-ticket |
| Pay | Customer Payments · Reconciliation | ✅ |
| Airline-specific offers | Offers & Coupons (airline targeting) | ✅ |

### Hotels (`hotels.html`, `destination-hotels.html`, hotel detail)
| Customer sees / does | Admin control | Status |
|---|---|---|
| **Hotel photos / gallery** | Images tab exists but **site ignores it (name-matched)** | ❌ **top gap** |
| Name, location, star rating | Hotels → Details | ✅ |
| Rooms, meal plans, price, inventory | Hotels → Rooms | ✅ |
| Amenities list | Hotels → Amenities | ✅ |
| Cancellation policy / free-cancel badge | Hotels → Details | ✅ |
| Guest rating | shown, not editable (by design) | ✅ |
| Book a room / pay | Bookings (view) · Payments | 🟡 / ✅ |
| Map / location pin | derived from address | ⚪ |

### Tour Packages (`packages.html`, `package.html`)
| Customer sees / does | Admin control | Status |
|---|---|---|
| Package image | Packages → Image (site reads `p.image`) | ✅ (verify) |
| Itinerary (day-by-day) | Packages → Itinerary | ✅ |
| Price + departures/dates | Packages → Pricing & Departures | ✅ |
| Trip type, days, description | Packages → Details | ✅ |
| Book / pay | Bookings (view) · Payments | 🟡 / ✅ |

### Destinations (`destinations.html`, `destination.html`, `location.html`)
| Customer sees / does | Admin control | Status |
|---|---|---|
| Destination/location browse + descriptions | Destinations (CRUD + locations + descriptions) | ✅ |
| Destination/location images | Destinations → images (site resolves via art helper) | ✅ (verify) |
| Which show on homepage + order | Destinations (reorder) | ✅ |
| Hotels under a destination | Hotels (destination link) | ✅ |

### Offers (`offers.html`)
| Customer sees / does | Admin control | Status |
|---|---|---|
| Browse coupon codes, copy, apply at checkout | Offers & Coupons (full CRUD + share) | ✅ |

### My Bookings / account post-booking (`my-bookings.html`)
| Customer sees / does | Admin control | Status |
|---|---|---|
| Booking history | Bookings | 🟡 (view only) |
| Download / resend e-ticket | — | ❌ (necessary) |
| Request cancellation / refund | Cancellations & Refunds | ✅ |

### Account center (`customer/dashboard.html`)
| Customer sees / does | Admin control | Status |
|---|---|---|
| Profile (name, email, mobile) | Customers → View (+ block/unblock/reset) | ✅ (view; profile edit not exposed) |
| **Saved travellers / passengers** | — | ❌ (necessary-cheap: add popup tab) |
| **Wishlist / saved items** | — | ❌ (necessary-cheap: add popup tab) |
| **Notification preferences** | — | ❌ (necessary-cheap: add popup tab) |

### Engagement
| Customer sees / does | Admin control | Status |
|---|---|---|
| Reviews & ratings | Reviews & Ratings (moderate) | ✅ |
| Live chat | Live Support | ✅ |
| In-app notifications | Communication (send) | ✅ (prefs not visible 🟡) |
| Travel assistant (AI chat) | — | ⚪ (see §3) |

### Enquiries
| Customer form | Admin queue | Status |
|---|---|---|
| Tour package enquiry | Tour Package Enquiries | ✅ |
| Gaming enquiry | Gaming (sub-tree) | ✅ |
| **Hotel enquiry** | router exists, **not in B2C sidebar** | ❌ (necessary-quick) |
| **Group booking enquiry** | router exists, **not surfaced** | ❌ (necessary-quick) |
| **Contact-us enquiry** | router exists, **not surfaced** | ❌ (necessary-quick) |

---

## 2. The necessary work, in priority order

1. **Hotels: make the customer gallery use the admin's photos.**
   Point `hotel-details.js` / results cards at the hotel's `image_key` + `images`
   (what the Images tab already saves) instead of name-matching in
   `hotel-image-map.js`, with the name-match kept only as a fallback for hotels
   that have no image set. This is the fix that makes "what admin sets = what the
   customer sees" true for hotel photos. *(Backend already stores the keys; this
   is mostly a frontend wiring + an upload/pick check.)*

2. **Surface the enquiry queues that already exist** (Hotel, Group, Contact) in
   the B2C sidebar. The routers are built; they just aren't linked. Quick win.

3. **Customer 360 in the View popup** — add **Saved Travellers**, **Wishlist**,
   **Notification Preferences** as read-only tabs next to Bookings/Payments/
   Reviews. Cheap (API reads) and completes the customer record.

4. **Booking operations** — on the Bookings screen: booking status actions,
   **resend / download e-ticket**, and **manual booking** for phone/offline
   customers; plus **manual payment capture / refund** on the payment screens.
   This is the main "manual management without depending on automation" piece.

5. *(Medium)* **Recommendations curation** — let admins pin/suppress the
   homepage "For You" items.

---

## 3. What I judged UNNECESSARY (filtered out, so you know)

- **Hotel/package video management** — the site has no such feature; only the
  homepage hero uses video and it's a fixed brand asset.
- **Travel-assistant (AI) admin console/logs** — nice oversight, not operational;
  skip unless you specifically want to audit AI chats.
- **CMS for FAQs, policies, About, legal** — these change rarely and a normal
  deploy handles them; a content system is overkill.
- **Cruises / Activities / Visa management** — not live products today
  (activities are "booked with your package"; visa is "not online yet"). Nothing
  to manage until they become real booking flows.
- **Map/location-pin editing, guest-rating editing** — derived or source-of-truth
  values; not the desk's to type (the catalogue already treats them that way).

---

## 4. Bottom line

The catalogue, coupons, pricing, reviews, refunds, payments-monitoring, chat and
most enquiries are already managed. To make the admin a true mirror of the B2C
site, the **necessary** additions are, in order: **(1) real hotel-photo control,
(2) surface the Hotel/Group/Contact enquiry queues, (3) customer-360 popup tabs
(travellers/wishlist/notification prefs), (4) booking operations + manual
booking/payment.** Everything else the site shows is either already managed or is
not worth a dedicated admin control.
