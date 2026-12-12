# B2C Frontend → Admin Portal: Functionality Map, Gaps & Recommendations

**Status: analysis only — no code changed.** This maps every customer-facing B2C
feature to how it is (or isn't) managed in the B2C Admin Portal, flags gaps, and
recommends an improved sidebar. Written 2026-11-26.

### How to read the status column
- ✅ **Full** — the admin section exists and gives real control of this feature.
- 🟡 **Partial** — some admin visibility/control, but incomplete (e.g. view-only where edit is wanted, or a sub-feature missing).
- ❌ **Missing** — the customer feature has no corresponding admin control.

### Confidence note
This is an **inventory-level** analysis: it is built from the actual files, routes
and sidebar sections in the repo plus the hands-on work done on Customers,
Dashboard, Coupons, Suppliers, Destinations and the View popup this month. Where a
status depends on a router's exact verbs (GET-only vs full CRUD) and I inferred it
from the route/section rather than reading every endpoint, it is marked *(verify)*.
Treat those as the first thing to confirm before building.

---

## 1. The customer-facing B2C surface (what exists)

**Product / booking pages**
- `index.html` — homepage: hero search, popular destinations shelf, "For You" recommendations, offers teaser, cinema/interest sections.
- `flights.html` — live flight search & booking (supplier-driven: TBO / TekTravels), filters, round-trip, pax selector → booking flow → payment.
- `hotels.html`, `destination-hotels.html`, `hotel-details` flow — hotel search, filters, rooms/guests, hotel confirm → payment.
- `packages.html`, `package.html` — tour packages: list, filters (trip type), detail, departures → booking → payment.
- `destinations.html`, `destination.html`, `location.html` — destination/location browse (homepage shelf + pages).
- `offers.html` — public offers & coupon codes.
- `cruises.html`, `activities.html`, `visa.html` — **ancillary, not live booking engines**: activities says "booked with your package"; visa says "not taking applications online yet"; cruises is informational. *(verify cruises intent)*
- `gaming-packages.html` — casino/gaming tour **enquiry** flow.

**Account & post-booking**
- `customer/register.html`, `login.html`, `forgot-password.html`, `reset-password.html` — customer auth (email + optional password; OTP; Google sign-in).
- `customer/dashboard.html`, `account-center.js` — account center: profile, saved travellers, wishlist, notification preferences.
- `my-bookings.html` — booking history, e-tickets, cancellation requests.
- `ticket-verify.html` — public e-ticket verification.

**Engagement & support**
- Live chat widget (customer side) ↔ agent (admin Live Support).
- Reviews & ratings submission (on products/bookings).
- Notification bell (in-app notifications).
- Travel assistant (AI chat) — `travel-assistant.js`, `assistant-results.js`.
- Enquiry forms — contact-us, hotel enquiry, group enquiry, tour-package enquiry, gaming enquiry.
- Static/legal pages — about, faqs, contact, privacy, terms, cookie, refund policy, disclaimer, payment-security, image-credits.

**Data sources (backend routers that feed the above)**
`customer_auth`, `customer_account` (profile, wishlist, notification prefs),
`customer_profile`, `customer_travellers`, `customer_bookings` (flights),
`customer_hotel_bookings`, `customer_package_bookings`, `customer_cancellations`,
`customer_chat`, `customer_destinations`, `customer_recommendations`,
`customer_assistant`, `eticket`/`ticket`, `public`, `payment_returns`,
`payment_webhooks`, `passport_ocr`, `notifications_v2`, and the enquiry routers
(`enquiries`, `hotel_enquiries`, `gaming_tour_enquiries`, `tour_package_enquiries`,
`group_bookings`).

---

## 2. Current B2C Admin Portal sidebar (what exists today)

| Group | Sections |
|---|---|
| **B2C Overview** | Dashboard |
| **Customer Management** | Customers · Bookings · Cancellations & Refunds · Reviews · Tour Package Enquiries |
| **Support** | Live Support · Communication |
| **Payments & Finance** | Customer Payments · Payment Reconciliation |
| **User Operations** | User Activity |
| **Catalogue Management** | Flights · Hotels · Tour Packages · Gaming (New/Requests/Converted/Closed) · Destinations |
| **Reports & Analytics** | Reports · Analytics |
| **Offers & Pricing** | Offers & Coupons · Suppliers & Pricing |

Backing admin routers: `admin_b2c_dashboard`, `customer_admin`,
`admin_customer_bookings`, `admin_cancellations`, `admin_reviews`,
`tour_package_enquiries`/`gaming_tour_enquiries`/`hotel_enquiries`, `admin_chat`,
`admin_communication`, `customer_payment_admin`, `admin_reconciliation`,
`admin_user_activity`, `admin_catalogue(_hotels/_packages/_destinations)`,
`admin_b2c_reports`, `admin_analytics`, `admin_coupons`, `admin_pricing`,
`b2c_audit`.

---

## 3. The map: frontend feature → admin control

| # | Customer-facing feature | Data source | Admin section (today) | Status | API vs manual |
|---|---|---|---|---|---|
| 1 | Customer accounts (register/login, block, reset) | `customer_auth`/`customer_admin` | Customers | ✅ Full | API (view, block/unblock, reset email). Profile **edit** is not exposed *(verify)* |
| 2 | Flight search & booking | TBO/TekTravels + `customer_bookings` | Bookings (view) · Flights (no stock) · Suppliers (markup) | 🟡 Partial | API view; **no booking status edit / manual booking on behalf of a customer** *(verify)* |
| 3 | Hotel catalogue & booking | `admin_catalogue_hotels` + `customer_hotel_bookings` | Hotels (CRUD) · Bookings | ✅ Full (catalogue) / 🟡 (booking ops) | API CRUD for catalogue; booking view API |
| 4 | Tour packages & booking | `admin_catalogue_packages` + `customer_package_bookings` | Tour Packages (CRUD) · Bookings | ✅ Full (catalogue) | API CRUD |
| 5 | Destinations & homepage shelf | `admin_catalogue_destinations` | Destinations (CRUD + order) | ✅ Full | API CRUD + manual reorder |
| 6 | Payments (HDFC/demo) | `customer_payment_admin` + `payment_returns` | Customer Payments · Reconciliation | ✅ Full (monitor/verify) | API; verify-on-demand. **No manual mark-paid / refund-initiate here** *(verify)* |
| 7 | Cancellations & refunds | `customer_cancellations`/`admin_cancellations` | Cancellations & Refunds | ✅ Full | API authorize/execute/reconcile refunds |
| 8 | Reviews & ratings | `admin_reviews` | Reviews & Ratings | ✅ Full | API moderate (approve/reject/reply) |
| 9 | Offers & coupons | `admin_coupons` | Offers & Coupons | ✅ Full | API CRUD + manual create/share |
| 10 | Supplier markup & festival pricing | `admin_pricing` | Suppliers & Pricing | ✅ Full | Manual config |
| 11 | Live chat / support | `customer_chat`/`admin_chat` | Live Support | ✅ Full | Realtime (WebRTC/socket) |
| 12 | Notifications & emails to customers | `admin_communication`/`notifications_v2` | Communication | ✅ Full (send) / 🟡 (prefs) | API send; **customer notification preferences not visible** |
| 13 | User activity & sessions | `admin_user_activity` | User Activity | ✅ Full | API read |
| 14 | Enquiries — tour package | `tour_package_enquiries` | Tour Package Enquiries | ✅ Full | API queue |
| 15 | Enquiries — gaming | `gaming_tour_enquiries` | Gaming (sub-tree) | ✅ Full | API queue |
| 16 | Reports & analytics | `admin_b2c_reports`/`admin_analytics` | Reports · Analytics | ✅ Full | API |
| 17 | Wishlist / saved items | `customer_account` (wishlist) | — | ❌ Missing | Would be API read (admin visibility) |
| 18 | Saved travellers / passengers | `customer_travellers` | — | ❌ Missing | API read/manage |
| 19 | Notification preferences | `customer_account` | — | ❌ Missing | API read |
| 20 | Travel assistant (AI chat) | `customer_assistant` | — | ❌ Missing | Logs/monitoring; config |
| 21 | Recommendations / "For You" | `customer_recommendations` | — | ❌ Missing | Partly manual (curation) |
| 22 | Hotel enquiry | `hotel_enquiries` | (queue exists, not in B2C nav) | 🟡 Partial | API queue — surface in B2C |
| 23 | Group booking enquiry | `group_bookings` | — | ❌ Missing *(verify)* | API queue |
| 24 | Contact-us enquiry | `enquiries` | — | ❌ Missing *(verify)* | API queue |
| 25 | Cruises / Activities / Visa | static pages | — | ❌ Missing (by design today) | Content/CMS or enquiry |
| 26 | Static/legal content, FAQs, banners | hardcoded HTML | — | ❌ Missing | CMS or leave as code |
| 27 | Account-deletion requests | (mobile interim; backend endpoint outstanding per project notes) | — | ❌ Missing | API queue |

---

## 4. Gaps worth closing (prioritised)

**High value — operational control admins will actually use**
1. **Booking operations for B2C** (#2): status transitions, resend confirmation/e-ticket, and *manual booking on behalf of a customer* (phone bookings). Today Bookings is largely view.
2. **Manual payment/refund actions** on the payments screens (#6): mark-paid for offline/manual payments, initiate refund — not only verify.
3. **Hotel / Group / Contact enquiries in the B2C sidebar** (#22–24): the routers exist; they just aren't surfaced as B2C queues.

**Medium value — customer 360**
4. **Wishlist, Saved travellers, Notification preferences** (#17–19) shown inside the existing Customer **View** popup as extra tabs — cheap, API-read-only, and makes the customer record complete.
5. **Account-deletion request queue** (#27) — compliance-relevant; currently has no admin home.

**Lower value / strategic**
6. **Travel-assistant monitoring** (#20): a read-only log of AI conversations + basic config (enabled intents).
7. **Recommendations curation** (#21): let admins pin/suppress "For You" items.
8. **Lightweight CMS** (#25–26): manage cruises/activities/visa copy, FAQs, policy text and homepage banners without a deploy. Biggest effort; optional.

---

## 5. API integration vs manual management (guidance)

- **API-driven (fetch/update/create/delete):** catalogue (hotels, packages, destinations), coupons, bookings, payments/refunds, reviews, cancellations, enquiries, customers, activity, reports. These have structured data and must stay in sync with the customer site.
- **Manual admin operations (no automation needed):** supplier markup/festival config, coupon creation & sharing, destination ordering, recommendation curation, CMS copy, and **manual booking / manual payment capture** for phone/offline customers. These are judgement calls or offline events the system can't observe on its own — exactly where the request asks for "manual management options."
- **Hybrid:** notifications (auto-generated by events + manual one-off sends — already the case), refunds (policy-driven amount + manual authorize).

---

## 6. Recommended B2C sidebar structure

Goal: group by *what the admin is doing*, surface the orphaned queues, and leave room for the new controls. Existing sections keep their code; this is mostly regrouping + a few additions.

```
B2C MANAGEMENT
├─ Overview
│   ├─ Dashboard
│   └─ Analytics
├─ Customers
│   ├─ Customers            (+ View popup tabs: Bookings · Payments · Reviews ·
│   │                         Wishlist* · Travellers* · Notification prefs*)
│   └─ User Activity
├─ Orders & Payments
│   ├─ Bookings             (+ status actions, resend, manual booking*)
│   ├─ Cancellations & Refunds
│   ├─ Customer Payments    (+ manual capture / refund*)
│   └─ Payment Reconciliation
├─ Catalogue
│   ├─ Flights (supplier + markup)
│   ├─ Hotels
│   ├─ Tour Packages
│   ├─ Destinations
│   └─ Cruises / Activities / Visa*   (content or "enquiry only")
├─ Marketing
│   ├─ Offers & Coupons
│   ├─ Suppliers & Pricing
│   └─ Recommendations / Homepage*
├─ Engagement
│   ├─ Live Support
│   ├─ Communication
│   ├─ Reviews & Ratings
│   └─ Assistant (AI) logs*
├─ Enquiries
│   ├─ Tour Package
│   ├─ Gaming
│   ├─ Hotel*               (surface existing queue)
│   ├─ Group*               (surface existing queue)
│   └─ Contact / Account deletion*
└─ Reports
```
`*` = new or newly-surfaced (the gaps in §4).

---

## 7. Suggested phasing (if/when you approve building)

- **Phase A (quick wins, mostly surfacing what exists):** add Hotel/Group/Contact enquiry queues to the B2C sidebar; add Wishlist/Travellers/Notification-prefs tabs to the Customer View popup; regroup the sidebar per §6.
- **Phase B (real operational control):** B2C booking status actions + resend + manual booking; manual payment capture/refund.
- **Phase C (strategic):** assistant logs, recommendation curation, account-deletion queue, lightweight CMS.

Each item should reuse the existing backend where a router already exists (most do) and keep the permission model (`b2c.*` scopes) and audit logging consistent with the current sections.
