# B2C Admin Portal — UI/UX Mockups (Design Phase)

**JackpotsWorld Tours & Travels · for review & approval · 27 Nov 2026**

Design-only. **No application code was changed.** These are visual mockups of the
B2C Management side of the existing Admin Portal, built to match the live design
system, for your review before any development begins.

---

## How to review

| Deliverable | What it is | How to open |
|---|---|---|
| **`B2C_Admin_Portal_Mockups.pdf`** | One captioned page per screen — the review document | Any PDF viewer |
| **`index.html`** | Browsable gallery of every screen | Open in a web browser |
| **`images/`** | 24 individual PNG mockups (1440px @ 2×), named per section | Image viewer |
| **`pages/`** | The self-contained HTML mockup of each screen (clickable layout) | Any web browser |

> Tip: open the PDF for a linear walkthrough, or `index.html` to jump around.

---

## Phase 1 — Existing B2C portal review (what's actually there)

The architecture document was **adapted to the real portal**, not copied. The live
Admin Portal splits into a **B2B Management** mode and a **B2C Management** mode
(mutually exclusive). These mockups cover **only B2C** — no B2B, no Super Admin.

The B2C sidebar, exactly as it exists today (`frontend/admin/index.html`):

| Group | Sections |
|---|---|
| **B2C Overview** | B2C Dashboard |
| **Customer Management** | Customers · Bookings · Cancellations & Refunds · Reviews & Ratings · Tour Package Enquiries |
| **Support** | Live Support · Communication |
| **Payments & Finance** | Customer Payments · Payment Reconciliation |
| **User Operations** | User Activity |
| **Catalogue Management** | Flights · Hotels · Tour Packages · Destinations |
| **Reports & Analytics** | Reports · Analytics |
| **Offers & Pricing** | Offers & Coupons · Suppliers & Pricing |
| **Account** | Profile · Sign Out |

### How the architecture doc maps to the real portal
- Doc's *Booking Management / Flight / Hotel / Other Services* → **Bookings** + the **Catalogue** screens (Flights/Hotels/Packages/Destinations).
- Doc's *Customer Management* → **Customers** (+ detail popup).
- Doc's *Payments & Finance* → **Customer Payments** + **Payment Reconciliation**.
- Doc's *Offers & Promotions* → **Offers & Coupons**.
- Doc's *Commission & Markup* + *Supplier & API Management* → **Suppliers & Pricing** (markup per service, TBO supplier status) + the **Flights** supplier-status screen.
- Doc's *Customer Support* / *Notifications* → **Live Support** + **Communication**.
- Doc's *Reports & Analytics* → **Reports** + **Analytics**.
- Doc's *System Monitoring & Audit* → covered under B2B (Audit/System Logs); **User Activity** is the B2C-side audit.
- Doc modules that are **B2B / Super-Admin or future scope and therefore excluded here**: Agent & Staff Management, System Settings & Security, Fraud & Risk, Disputes & Chargebacks, Availability/Inventory Controls, Supplier Contracts, Compliance/Privacy, Tax & Invoicing, Feature Flags.

### Two items that need your decision
1. **Gaming Tour Packages** — this B2C enquiry queue exists in code but is **currently hidden** in the live sidebar. Not mocked up here. *Do you want it included?*
2. **Flights** — flights are searched live from a supplier and never stocked, so this is a **read-only supplier-status screen** (TBO not yet connected), not a CRUD catalogue. Mock #12 reflects that.

---

## Phase 2/3 — The 24 mockups

**Sidebar sections (19):** 01 Dashboard · 02 Customers · 03 Bookings · 04 Cancellations & Refunds ·
05 Reviews & Ratings · 06 Tour Package Enquiries · 07 Live Support · 08 Communication ·
09 Customer Payments · 10 Payment Reconciliation · 11 User Activity · 12 Flights ·
13 Hotels · 14 Tour Packages · 15 Destinations · 16 Reports · 17 Analytics ·
18 Offers & Coupons · 19 Suppliers & Pricing

**Popups & workflows (5):** 20 Customer detail (3 tabs) · 21 Booking detail · 22 Refund settlement ·
23 Catalogue add/edit (shared modal) · 24 New festival discount

### Design system (matches the live portal)
- **Accent:** violet `#6D5DF6` · **Rail:** near-black navy `#0B1020` · **Canvas:** `#F6F7FB` · **Cards:** white, 18px radius
- **Type:** Montserrat · **Status pills:** green/amber/blue/red tinted
- Desktop-first, 1440px · consistent sidebar, topbar, tables, filters, tabs and modals across every screen

---

## Development restrictions (acknowledged for the build phase)
- No new database tables, no migrations, no schema changes.
- Reuse existing backend APIs and data structures.
- API-dependent actions are shown as integration-ready buttons/workflows; manual admin actions will be fully functional.
- External API integrations (e.g. TBO) to be discussed separately.

---

## Phase 4 — Your approval
Please review and mark up any sections you'd like changed. On approval, these designs
become the reference for implementation (Phase 5), within the restrictions above.

*Regenerate anytime: `python build.py` (pages) → `python shoot.py` (PNGs) → `python make_doc.py` (PDF + index).*
