# Visa Service — UI Mockups (design phase)

**JackpotsWorld Tours & Travels · 4 Dec 2026 · for review before any build**

Design-only. **No application code was changed.** 19 screens.
- `Visa_Service_Mockups.pdf`: one captioned page per screen (the review document)
- `index.html`: browsable gallery · `images/`: 2× PNGs · `pages/`: HTML of each screen

Regenerate: `python build.py`, then `python ../b2c-mockups/shoot.py <abs pages> <abs images>`, then `python make_doc.py`.

## How these map to the existing site
- **Homepage**: the live hero has a *tabbed* search card (Flights · Hotels · Tour Packages), not separate cards,
  so Visa is mocked as a **4th tab** in that card. The service strip under the header already links to `/visa`.
- **B2C styling** copies the live tokens measured from `visa.html`: navy header, cream canvas, gold gradient CTA,
  Playfair Display headings + Montserrat. Destination photos come from `frontend/assets/destinations|locations`.
  Malaysia, UK and Australia have **no photo in the repo** yet, so they show a flag placeholder.
- **Admin** reuses the B2C Admin mockup kit (`../b2c-mockups/assets/mockup.css`) and adds a
  **Visa Management** sidebar group (Dashboard · Enquiries · Destinations · Types · Document Requirements).
- The site is plain HTML/CSS/JS, not React/Tailwind; a build would follow that.

## Open decisions for the owner
1. Homepage: 4th tab in the search card (as mocked), or a separate service-card row?
2. Sidebar position of *Visa Management* (mocked after Customer Management).
3. Reference format `JPW-VISA-YYMMDD-NNNN`, prices shown or always "on request", and the 5 MB upload limit.
4. Visa durations, fees, processing times and documents shown are **sample values**, not verified visa rules.

## Landing page v2 (5 Dec 2026, for review)
`pages/20-visa-landing-v2.html` is a proposed redesign of the live `/visa` landing. It has tighter spacing and large photo cards in white panels: a "by when you travel" row and a "by region" row, each with tabs. It also adds a strip of honest promises and a compact four-steps row.
The country data is the live catalogue as served on 5 Dec 2026. Layout idea borrowed from large OTA visa pages; the design, copy and photos are our own.
Preview from the repo root (photos load via `../../../frontend`), e.g. `python -m http.server 8450` → `/docs/visa-mockups/pages/20-visa-landing-v2.html`.
Added the same day:
- A "Talk to a visa expert" band on page 20. It opens a 3-step popup: intro → country, full name and mobile → a tick with "Our visa expert will get in touch with you soon."
- `pages/21-admin-visa-support.html`, a new **Visa Support** item under Visa Management. It lists those call-back requests and shows each one's Call / WhatsApp buttons, assignee, status, an internal note and a "Start a visa enquiry" button. The statuses are New, Contacted, Not reachable and Resolved.
- The calling hours "Mon–Sat, 10 am – 7 pm IST" are a placeholder for the owner to confirm.
