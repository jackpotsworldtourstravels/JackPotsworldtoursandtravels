# B2C Admin Portal — Missing Features & New Mockups (Design Phase 2)

**JackpotsWorld Tours & Travels · 27 Nov 2026 · design & review only — no code changed.**

This is a grounded gap analysis: the live B2C Admin Portal was checked **inside** each
screen (not just by sidebar name) against the architecture document and the requirements
you discussed, then new mockups were designed for every gap.

### Deliverables
| File | What it is |
|---|---|
| **`B2C_Admin_MISSING_Features.pdf`** | Classification summary + one captioned page per new screen (24 pages) |
| **`missing-features.html`** | Browsable gallery of the 20 new screens |
| **`images_new/`** | 20 new PNG mockups (1440px @ 2×) |
| **`pages_new/`** | Self-contained HTML of each new screen |

---

## 1. Missing functionalities (do not exist today)

1. **Website & Content Management — the entire group is absent from the admin:**
   Homepage banners · Festival themes · Popup announcements · Homepage section visibility & order · Website pages (CMS) · SEO manager. *(Only the Destinations "homepage" flag exists.)*
2. **Airline Controls** — per-airline visibility, markup override, and airline-specific offers. (Flights today is a read-only supplier-status screen.)
3. **Supplier Performance monitoring** — success rate, response time, revenue per supplier/service.
4. **API & Integration Health** — live status / latency / uptime for TBO, Razorpay, HDFC, SMTP, SMS.
5. **Supplier Errors & Service Availability** — sanitized error log + per-service off-sale switches.
6. **Targeted Promotions** — customer segments + send-a-coupon-to-a-segment.
7. **Booking Exceptions** — desk for paid-but-failed / supplier-timeout / ticket-not-issued bookings.
8. **SLA Monitor** — response/resolution targets and breaches across B2C queues.

## 2. Partially implemented (UI exists, capability incomplete)

| Screen | What's there | What's missing |
|---|---|---|
| **Flights** | Supplier-status display | All controls, pricing, exception handling |
| **Suppliers & Pricing** | Per-service markup + festival discounts | Per-airline / per-hotel rules; any monitoring |
| **Offers & Coupons** | Product/airline targeting + sharing | Campaign grouping, scheduling, ROI |
| **Reports** | 5 exports (bookings, payments, refunds, customers, reviews) | Profit, airline/hotel/supplier performance, coupon-usage reports |
| **Analytics** | Revenue, booked value, bookings-by-product | Profit/margin, airline/hotel/supplier breakdown |
| **User Activity** | Logs + sessions | Conversion funnel / per-customer journey |
| **Communication** | Read-only history + manual send | Segment targeting, campaign link |

## 3. New recommendations (proposed)

- **Campaigns** — unify coupons + banner + theme + segment into one dated, budgeted campaign, with a promotion calendar that prevents unintended discount stacking.
- **Marketing Analytics** — campaign/coupon ROI and conversion uplift.
- **Business Intelligence** — one board for revenue, profit, margin and airline/hotel/supplier performance.
- **Customer Journeys** — funnel + individual journey timeline to find drop-off.

---

## 4. The 20 new mockups

**Website & Content (new group):** N01 Homepage Banners · N02 Festival Themes · N03 Popup Announcements · N04 Homepage Sections · N05 Website Pages (CMS) · N06 SEO Manager
**Catalogue:** N07 Airline Controls
**Offers, Pricing & Marketing:** N08 Campaigns · N09 Marketing Analytics · N10 Targeted Promotions
**Suppliers & Integrations (new group):** N11 Supplier Performance · N12 API & Integration Health · N13 Errors & Availability
**User Operations:** N14 Booking Exceptions · N15 SLA Monitor
**Customer Management:** N16 Customer Journeys
**Reports & Analytics:** N17 Business Intelligence
**Workflows/popups:** N18 Banner editor · N19 Campaign builder
**Map:** N00 Recommended sidebar & gap map

---

## 5. Recommended updated B2C sidebar (new items ✦)

```
B2C Overview
  B2C Dashboard
Customer Management
  Customers · Bookings · Cancellations & Refunds · Reviews & Ratings
  Tour Package Enquiries · ✦ Customer Journeys
Support
  Live Support · Communication
Payments & Finance
  Customer Payments · Payment Reconciliation
User Operations
  User Activity · ✦ Booking Exceptions · ✦ SLA Monitor
Catalogue Management
  Flights · ✦ Airline Controls · Hotels · Tour Packages · Destinations
Offers, Pricing & Marketing          (was "Offers & Pricing")
  Offers & Coupons · Suppliers & Pricing · ✦ Campaigns · ✦ Targeted Promotions · ✦ Marketing Analytics
✦ Suppliers & Integrations            (NEW GROUP)
  ✦ Supplier Performance · ✦ API & Integration Health · ✦ Errors & Availability
Reports & Analytics
  Reports · Analytics · ✦ Business Intelligence
✦ Website & Content                   (NEW GROUP)
  ✦ Homepage Banners · ✦ Festival Themes · ✦ Popup Announcements
  ✦ Homepage Sections · ✦ Website Pages · ✦ SEO Manager
```

Existing sections are untouched; **Gaming Tour Packages stays disabled** unless you re-enable it.

---

## 6. Constraints honoured (and for the future build)
Design only — no source changes, no DB tables/migrations, no API integrations. New screens are
designed to reuse existing APIs/data and add integration-ready buttons for anything external
(e.g. TBO). **Await your approval** before any implementation.
