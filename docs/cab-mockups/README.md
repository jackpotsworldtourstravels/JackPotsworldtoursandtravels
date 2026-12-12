# Cab Booking — UI Mockups (design phase)

**JackpotsWorld Tours & Travels · 5 Dec 2026 · for review before any build**

This is design only. **No application code was changed.** There are 21 screens:
- `Cab_Booking_Mockups.pdf` is the review document, with one captioned page per screen.
- `index.html` is a gallery you can browse in a browser.
- `images/` holds the 2× PNGs, and `pages/` holds the HTML of each screen.

To regenerate: run `python build.py`, then `python ../b2c-mockups/shoot.py <abs pages> <abs images>`, then `python make_doc.py`.

## Reference study (MakeMyTrip cabs, 5 Dec 2026)
We looked at MakeMyTrip only for the flow and the information it shows. The layout, colours and car illustrations here are our own.
- **Search:** there are four trip types: Outstation One-Way, Outstation Round Trip, Airport Transfers and Hourly Rentals. The fields are From, To, Add stops, Departure, Return ("add a return date for bigger discounts") and Pickup time.
- **Results:** filters for cab type, cab model and fuel type. A line says the rates are for about N km and N hours. Each card shows the car, "exact model" or "or similar", rating, AC, seats, a discount with the old price struck through, "+Tax & Fee", Select Cab, and a roof-carrier add-on.
- **Review:** trip summary, free-cancellation deadline, and "operator assigned on booking; driver details shared before departure". Then inclusions (km, tolls and taxes, driver allowance, waiting, fuel), the cancellation policy, reviews, pickup address and contact details. The right column has coupons, a part-pay or full-pay choice and the fare breakup.
- **Admin:** MakeMyTrip's admin portal is not public. The admin screens here are designed on our existing B2C Admin kit.

## How these map to the existing site
- **Homepage:** Cabs is mocked as a **5th tab** in the hero search card, after Visa.
- **Customer styling:** reuses the live tokens (`assets/site.css`, copied from the visa mockups): navy header, cream background, gold call-to-action, Playfair Display and Montserrat. `assets/cab.css` adds the cab-only parts.
- **Admin:** reuses `../b2c-mockups/assets/mockup.css` and adds a **Cab Management** sidebar group with six pages: Dashboard, Bookings, Drivers, Vehicles, Suppliers and Pricing.
- **Statuses:** Requested → Confirmed → Driver Assigned → On Trip → Completed, plus Cancelled and No Show.
- **Reference format:** `JPW-CAB-YYMMDD-NNNN`, the same pattern as visa.

## Open decisions for the owner
1. **Payment:** the mockup defaults to *Pay after confirmation*, sent as a request plus a payment link. Should we also offer a 25% advance and full prepayment? Checkout is currently closed in production.
2. **Supply:** cars and drivers can come from partner operators (Cab Suppliers), our own fleet, or both. A cab API was not assumed.
3. **Cancellation policy:** the sample is free up to 6 hours before pickup, then 25% up to 2 hours before, then no refund.
4. **Sidebar position** of *Cab Management*. It is mocked after Customer Management.
5. **Sample values:** all fares, km rules, zones, drivers and suppliers are sample values.
