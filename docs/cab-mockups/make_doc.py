# -*- coding: utf-8 -*-
"""Build Cab_Booking_Mockups.pdf (one captioned page per screen) and index.html (gallery)."""
import os, io
from PIL import Image, ImageDraw, ImageFont
ROOT = os.path.dirname(os.path.abspath(__file__)); IMAGES = os.path.join(ROOT, "images")
CAPS = [
 ("01-home-cab-tab","Customer","Homepage — Cabs tab","Cabs becomes a 5th tab in the homepage search card, next to Flights, Hotels, Tour Packages and Visa, in the same style. Four trip types sit on top as pills: Outstation One-Way, Outstation Round Trip, Airport Transfer and Hourly Rental. The fields are pickup city, drop city (with a swap button), pickup date, return date and pickup time, then Search. “Add a stop” supports multi-city drives."),
 ("02-cab-landing","Customer","Cab landing page (/cabs)","The dedicated Cabs page uses the site's dark band, the overlapping white search card, gold eyebrows and serif headings. Below the search: offer cards with coupon codes, popular routes from Hyderabad with starting fares (one click runs the search), the fleet (hatchback, sedan, SUV, tempo traveller with seats, bags and per-km rate), why book with JackPots, and a four-step how-it-works strip."),
 ("03-location-and-dates","Customer","Choosing locations, dates and time","State A: typing in a city field opens suggestions grouped into cities and airports or stations, with distance from the pickup city, a Popular tag and recent searches. State B: picking Round Trip turns on the return date. The calendar shows two months with the trip range highlighted and past dates greyed out. Pickup time is a grid of 30-minute slots, and bookings open from 2 hours ahead."),
 ("04-airport-and-hourly","Customer","Airport transfer and hourly rental forms","The form changes with the trip type. Airport Transfer: choose from or to the airport, pick the airport and the address, add landing time and an optional flight number (the driver tracks the flight, 45 minutes free waiting). Hourly Rental: pickup location plus a package list (4 h / 40 km to 12 h / 120 km) with extra km and extra hour rates shown upfront."),
 ("05-search-results","Customer","Search results — compare cabs","A navy bar keeps the search editable. The left column has filters for cab type, seats, fuel, price range, free cancellation and rating. A route strip shows distance, travel time and the km included. Each cab card shows the car class, model (“or similar” vs “exact model”), rating, seats, bags, AC, driver, inclusion chips, discount, all-inclusive price and Select Cab. “View fare details” opens the fare breakup, inclusions, exclusions and policies, so customers know the full price before choosing."),
 ("06-review-booking","Customer","Review booking and traveller details","The trip summary shows pickup and drop, distance, the chosen cab, the free-cancellation deadline and when driver details will arrive. Next: what's included and not included, then the pickup address, optional drop address, name, number of travellers, mobile and email (with inline validation) and special requests. The right column has the fare summary, coupons and the payment choice. Pay after confirmation is the default; the 25% advance and full payment options are open decisions. The button says Submit booking request."),
 ("07-request-confirmation","Customer","Booking request confirmation","Shows reference JPW-CAB-YYMMDD-NNNN and a five-step tracker: Requested → Confirmed → Driver assigned → On trip → Completed. It also shows the trip summary and what happens next: the desk confirms within 30 minutes, then sends a payment link, then shares driver details 2 hours before pickup. Actions: View in My Bookings, Download summary, Home."),
 ("08-my-booking-detail","Customer","My Bookings — cab booking detail","Upcoming, Completed and Cancelled tabs. The open booking shows the live status tracker and the driver and cab card (name, rating, languages, number plate, car colour and fuel) with Call and WhatsApp buttons. It also shows the pickup OTP, pickup details and payment. Manage booking: change pickup time or address, download the voucher, contact the cab desk, cancel. A free-cancellation reminder stays visible."),
 ("09-customer-cancel","Customer","Customer cancels a booking","The cancel window says whether the customer is inside the free window, asks for a reason, and shows the refund before they confirm: amount paid, charge, refund and where it goes. It also states the policy after the free window. “Keep booking” is the safe default button."),
 ("10-mobile","Customer","Mobile views (390 px)","The same flow on a phone: a stacked search card with trip-type pills, compact cab cards with a Select button, and a review page with a sticky bar showing the total and Submit request."),
 ("11-admin-cab-dashboard","Admin","Cab Dashboard","A new Cab Management group in the B2C Admin sidebar. Cards: trips today, new requests, bookings needing a driver, completed, cancelled and revenue. “Needs action” lists new requests to confirm, pickups with no driver, change requests and pending refunds. Also shown: bookings by trip type, today's dispatch board by pickup time with status and driver, and supplier performance (trips, on-time %, rating)."),
 ("12-admin-cab-bookings","Admin","Cab Bookings","All cab bookings with status tabs and counts: Requested, Confirmed, Driver Assigned, On Trip, Completed, Cancelled and No Show. Search by ID, customer, mobile or car number. Filters for trip type, cab type, supplier, pickup date and “unassigned only”. Unassigned rows show an Assign button in the Driver column. Other actions: export, and New phone booking for bookings taken over the phone."),
 ("13-admin-booking-detail","Admin","Booking detail","Everything about one booking: trip details and the customer's request, customer contact, the assigned driver and vehicle (with Change), and fare and payment including supplier cost and margin. The right column has the status steps with the next action (Mark trip started), internal notes and a full history. Top actions: Message customer, Edit booking, Cancel booking, Update status."),
 ("14-admin-assign-driver","Admin","Assign driver & vehicle","Choose the supplier, then a driver from the list of drivers free at pickup time. Each row shows rating, distance, languages and number plate; busy drivers are greyed out. Pick the vehicle (only the right cab class is listed) and enter the supplier cost, which shows the margin. Then choose how to send the details to the customer: now by SMS, WhatsApp or email, or automatically 2 hours before pickup. Drivers or vehicles with expired documents are hidden."),
 ("15-admin-update-status","Admin","Update status","The seven booking statuses, each with its own colour and meaning. When closing a trip the admin enters start and end odometer readings, extra km (worked out from the rate card), and tolls or parking the driver paid. There is a note for the history and a choice of how to notify the customer (email invoice or WhatsApp)."),
 ("16-admin-cancel-refund","Admin","Cancel booking & refund","Record who cancelled (customer, desk or supplier) and why. The policy check works out the charge from how many hours remain before pickup; the admin can override it but must give a reason. The refund amount and method are shown, the supplier and driver are released, and the customer is notified. The refund then goes to the existing Cancellations & Refunds queue for finance approval."),
 ("17-admin-message-customer","Admin","Message customer","A side panel with ready templates: confirmation and payment link, driver details, driver running late, change of vehicle, cancellation, or a custom message. Choose WhatsApp, SMS or email, preview the filled-in message, and see the conversation for this booking. “Save as note only” records a phone call without sending anything."),
 ("18-admin-drivers","Admin","Drivers","Counts: total drivers, available, on trip, and documents expiring or expired. The list shows supplier, vehicle, rating, trips, licence expiry (highlighted when close to expiry or expired) and status (Available, On Trip, Off duty, Blocked). The Add driver panel takes personal details, licence, languages and a default vehicle, plus document uploads (licence, police verification, ID, photo) with a verified or missing badge for each."),
 ("19-admin-vehicles","Admin","Vehicles","Fleet counts by category, then each vehicle's registration, model, category, fuel, seats, supplier, insurance and permit expiry, and status. A vehicle whose insurance has expired is flagged and automatically left out of driver assignment."),
 ("20-admin-suppliers","Admin","Cab Suppliers","The partner operators who supply cars and drivers: cities, number of vehicles and drivers, payout model (per trip, per km or commission), rating and status (including Pending KYC). The supplier panel has profile and GSTIN, service cities and trip types, the supplier's own rate card (what JackPots pays), and 30-day performance."),
 ("21-admin-pricing","Admin","Cab Pricing","What customers are charged. Outstation rules per cab category and city: rate per km, minimum km per day, driver allowance per day, night charge and waiting charge. A live fare preview shows exactly what the customer will see for a route. Also: hourly rental packages, airport fixed fares by zone, night and festive-season surcharges, and cancellation rules (tab). “Publish fares” makes changes live."),
]
def font(sz,b=False):
    for n in (("arialbd.ttf" if b else "arial.ttf"),"segoeui.ttf"):
        try: return ImageFont.truetype(n,sz)
        except Exception: pass
    return ImageFont.load_default()
FT,FB,FS=font(60,True),font(34),font(26,True)
GOLD=(169,121,54); VIO=(109,93,246); INK=(21,27,39); MUT=(101,112,128)
d0=ImageDraw.Draw(Image.new("RGB",(10,10)))
def wrap(t,f,w):
    out,cur=[],""
    for x in t.split():
        s=(cur+" "+x).strip()
        if d0.textlength(s,font=f)<=w: cur=s
        else: out.append(cur); cur=x
    return out+[cur]
pages=[]
# cover
cov=Image.new("RGB",(1600,1000),(10,17,32)); d=ImageDraw.Draw(cov)
d.text((90,300),"JACKPOTSWORLD TOURS & TRAVELS · DESIGN REVIEW · 5 DEC 2026",font=font(24,True),fill=(226,196,143))
d.text((90,350),"Cab Booking — UI Mockups",font=font(76,True),fill=(255,255,255))
y=470
for ln in wrap("21 screens: the customer cab booking journey (homepage tab → cab landing → search → compare cabs → review → request confirmation → My Bookings, plus mobile) and the new Cab Management section of the B2C Admin Portal (dashboard, bookings, driver assignment, status, cancellation, messaging, drivers, vehicles, suppliers, pricing). Design only — no application code has been changed. Names, fares, vehicles and suppliers are sample data.",font(30),1400):
    d.text((90,y),ln,font=font(30),fill=(200,206,216)); y+=46
pages.append(cov)
for i,(stem,grp,name,expl) in enumerate(CAPS,1):
    shot=Image.open(os.path.join(IMAGES,stem+".png")).convert("RGB"); W=shot.width; pad=56
    lines=wrap(expl,FB,W-2*pad); hh=pad+40+74+18+len(lines)*46+pad
    pg=Image.new("RGB",(W,hh+shot.height),(245,240,232)); d=ImageDraw.Draw(pg)
    d.rectangle([0,0,W,hh],fill=(255,255,255)); acc=GOLD if grp=="Customer" else VIO
    d.rectangle([0,0,12,hh],fill=acc)
    d.text((pad,pad-6),f"{i:02d} · {grp.upper()} {'SITE' if grp=='Customer' else 'PORTAL'}",font=FS,fill=acc)
    d.text((pad,pad+34),name,font=FT,fill=INK); y=pad+40+74+18
    for ln in lines: d.text((pad,y),ln,font=FB,fill=MUT); y+=46
    pg.paste(shot,(0,hh)); s=1600/pg.width
    pages.append(pg.resize((1600,int(pg.height*s)),Image.LANCZOS))
out=os.path.join(ROOT,"Cab_Booking_Mockups.pdf")
pages[0].save(out,save_all=True,append_images=pages[1:],resolution=150.0)
print("PDF",round(os.path.getsize(out)/1e6,1),"MB,",len(pages),"pages")
cards="".join(f'<section class="card" id="{s}"><div class="meta"><span class="n" style="color:{"#A97936" if g=="Customer" else "#6D5DF6"}">{i:02d} · {g.upper()}</span><h2>{n}</h2><p>{e}</p><a href="pages/{s}.html">Open HTML screen →</a></div><a href="images/{s}.png" target="_blank"><img src="images/{s}.png" alt="{n}" loading="lazy"></a></section>' for i,(s,g,n,e) in enumerate(CAPS,1))
toc=" · ".join(f'<a href="#{s}">{i:02d} {n}</a>' for i,(s,g,n,e) in enumerate(CAPS,1))
html=f'''<!DOCTYPE html><html><head><meta charset="utf-8"><title>Cab Booking — UI Mockups</title>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;600;700;800&family=Playfair+Display:wght@500&display=swap" rel="stylesheet">
<style>body{{margin:0;font-family:Montserrat,sans-serif;background:#F5F0E8;color:#151B27}}header{{background:#0A1120;color:#fff;padding:42px 48px}}
header .e{{color:#E2C48F;font-size:11px;font-weight:800;letter-spacing:.2em}}h1{{font-family:"Playfair Display",serif;font-weight:500;font-size:44px;margin:8px 0}}header p{{color:#c8ced8;margin:0;max-width:820px;line-height:1.6}}
.toc{{background:#fff;padding:14px 48px;font-size:12.5px;line-height:2.1;border-bottom:1px solid #E6E1D8}}.toc a{{color:#8A6226;text-decoration:none;font-weight:600}}
.wrap{{max-width:1240px;margin:0 auto;padding:32px 24px 80px}}.card{{background:#fff;border:1px solid #E6E1D8;border-radius:18px;overflow:hidden;margin-bottom:34px;box-shadow:0 8px 30px rgba(10,17,32,.06)}}
.meta{{padding:22px 26px;border-bottom:1px solid #E6E1D8}}.n{{font-size:12px;font-weight:800;letter-spacing:.1em}}.meta h2{{margin:4px 0 8px;font-size:22px}}.meta p{{margin:0 0 8px;color:#657080;font-size:14px;line-height:1.6}}
.meta a{{font-size:12.5px;font-weight:700;color:#8A6226}}.card img{{display:block;width:100%}}</style></head><body>
<header><div class="e">JACKPOTSWORLD TOURS &amp; TRAVELS · DESIGN REVIEW · 5 DEC 2026</div><h1>Cab Booking — UI Mockups</h1>
<p>21 screens: the customer cab booking journey and the new Cab Management section of the B2C Admin Portal. Design only — no application code changed. All data is sample data. The same set is in <b>Cab_Booking_Mockups.pdf</b>.</p></header>
<nav class="toc">{toc}</nav><div class="wrap">{cards}</div></body></html>'''
io.open(os.path.join(ROOT,"index.html"),"w",encoding="utf-8").write(html); print("index ok")
