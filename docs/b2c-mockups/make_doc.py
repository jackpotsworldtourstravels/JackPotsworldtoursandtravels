# -*- coding: utf-8 -*-
"""Assemble the mockup review deliverables:
   1. B2C_Admin_Portal_Mockups.pdf  — one captioned page per screen
   2. index.html                    — browsable gallery (open in a browser)
"""
import os, io, textwrap
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.abspath(__file__))
IMAGES = os.path.join(ROOT, "images")

# (file stem, Section name, explanation)
CAPS = [
 ("01-dashboard","B2C Dashboard","Operational landing snapshot: count-first KPI cards (Total bookings, Service level, Payments collected, Booked value), a Bookings-by-status donut with a clickable legend, and a live Customer-Support queue. Date-range filter (1 day / 1 week / 1 month / custom) and Refresh."),
 ("02-customers","Customers","Paged customer directory. Status tabs (All / Active / Blocked / New), a Customer ID vs My Guest account-type toggle, and search. Columns: Customer ID, Name, Email, Mobile, Registered, Status, Bookings, with a View action per row."),
 ("03-bookings","Bookings","All direct bookings across services. Service tabs (Flights / Hotels / Tour Packages), search and status filter. Columns: Booking ID, Customer, Service, Destination, Travel Date, Amount, Status, View."),
 ("04-refunds","Cancellations & Refunds","Cancellation queue with workflow tabs (Pending / Approved / Refunded / Rejected). Columns: Cancellation ID, Booking ID, Customer, Service, Reason, Requested, Status, Refund Amount. Row action opens Review / Settle refund."),
 ("05-reviews","Reviews & Ratings","Moderation desk. Summary tiles (avg rating, totals, pending, published), status tabs, product and rating filters. Reviews are approved (published) or rejected (hidden); customer words and ratings are never editable."),
 ("06-tour-package-enquiries","Tour Package Enquiries","Public 'Enquire about dates' queue from Contact Us. Status filter + search. Columns: Enquiry ID, Customer, Package, Preferred Date, Status, Assigned, Created, Open."),
 ("07-live-support","Live Support","Three-pane live chat console: queue (Waiting / Active / Resolved / Closed) · conversation thread with composer, Accept/Resolve and Call controls · customer context with recent booking. Incoming voice-call card floats above any screen."),
 ("08-communication","Communication","Read-only record of what customers were sent and said. Tabs (Notifications / Tickets history / Chat history), send-notification and send-email actions, delivery summary, and a searchable message log."),
 ("09-customer-payments","Customer Payments","Read-only record of truth for customer payments. Tabs (All / Captured / Pending / Refunded), product filter. Columns: Booking, Customer, Amount, Payment, Method, Provider, Booking status, When."),
 ("10-reconciliation","Payment Reconciliation","On-demand verification of a captured payment against its gateway. Columns: Transaction ID, Booking ID, Customer, Service, Expected vs Gateway amount, Payment status, Reconciliation status (Matched / Awaiting / Mismatch), Verify."),
 ("11-user-activity","User Activity","Customer activity audit. Summary tiles, tabs (Activity log / Sessions), module/outcome/date filters. Columns: When, Customer, Module, Action, Outcome, IP, Device."),
 ("12-flights","Flights","Read-only supplier-status screen (flights are searched live, never stocked). Shows TBO integration state (Not connected yet), environment, health-check and API-log actions, and search-activity metrics."),
 ("13-hotels","Hotels","Hotel catalogue with search and status filter. Columns: Hotel, Location, Stars, From/night, Rooms active, Status. Row actions Edit / Enable-Disable; New hotel button. (Add/Edit via the shared catalogue modal — screen 23.)"),
 ("14-packages","Tour Packages","Tour-package catalogue with trip-type and status filters and a New package action. Columns: Package, Trip type, Days, From price, Departures, Status, Edit/Disable."),
 ("15-destinations","Destinations","Destination catalogue with homepage ordering (arrows reorder; first ones are 'Popular'). Columns: Order, Destination, Homepage, Locations, Active hotels, Status, Edit. Add destination action."),
 ("16-reports","Reports","Report builder: choose report (Bookings / Payments / Refunds / Reviews / Customers), narrow by date/status/service, preview, then download CSV / Excel / PDF."),
 ("17-analytics","Analytics","Aggregated B2C analytics over a selectable period: revenue & booking KPIs, revenue-by-month bar chart, and revenue-by-service breakdown."),
 ("18-coupons","Offers & Coupons","Single-page coupon desk: KPI row; Create/Edit form with code generator, percent/flat discount, validity, usage & minimum, product targeting and airline-specific flight rules; Share & promote (code + social links); Show-on-website toggle; checkout-validation checklist; and the Active-coupons table."),
 ("19-suppliers","Suppliers & Pricing","TBO supplier markup per service, a live price-preview breakdown (base → markup → selling → festival discount → final), and a Festival & seasonal discounts table. (New/Edit discount via modal — screen 24.)"),
 ("20-customer-detail","Customers — View popup","Customer detail modal: profile grid, account actions (Block / Unblock / Send password-reset), and three clickable tabs — Booking History, Payment History, Reviews. Read-only except the gated account actions."),
 ("21-booking-detail","Bookings — View popup","Booking detail modal: Customer, Trip (route, airline, PNR, ticket status) and Payment sections. Manual actions (update status, resend e-ticket) now; supplier API actions (reschedule/cancel) activate once TBO is connected."),
 ("22-refund-workflow","Cancellations & Refunds — Settle","Refund settlement modal: refund breakdown (paid − fees = refund to customer), refund method, gateway/UTR reference and internal note. Start refund or record a manual refund."),
 ("23-catalogue-edit","Catalogue — Add / Edit (shared modal)","The shared Hotels / Packages / Destinations editor: details form, pricing, status, facilities and image uploads. Shown here for a hotel."),
 ("24-festival-discount","Suppliers — New festival discount","Festival/seasonal discount modal: offer name, percent/flat value, applicability, start/end dates, and the show-original-vs-discounted-price toggle."),
]

def font(sz, bold=False):
    for name in (("arialbd.ttf" if bold else "arial.ttf"), "segoeui.ttf"):
        try: return ImageFont.truetype(name, sz)
        except Exception: pass
    return ImageFont.load_default()

F_TITLE = font(60, True)
F_BODY  = font(34)
PURPLE=(109,93,246); INK=(11,16,32); MUT=(100,116,139)

pages=[]
for stem, name, expl in CAPS:
    shot = Image.open(os.path.join(IMAGES, stem+".png")).convert("RGB")
    W = shot.width
    pad=56
    # wrap explanation to width
    draw0=ImageDraw.Draw(Image.new("RGB",(10,10)))
    def wrap(text,fnt,maxw):
        words=text.split(); lines=[]; cur=""
        for w in words:
            t=(cur+" "+w).strip()
            if draw0.textlength(t,font=fnt)<=maxw: cur=t
            else: lines.append(cur); cur=w
        if cur: lines.append(cur)
        return lines
    lines=wrap(expl,F_BODY,W-2*pad)
    head_h=pad + 74 + 18 + len(lines)*46 + pad
    page=Image.new("RGB",(W, head_h+shot.height),(246,247,251))
    d=ImageDraw.Draw(page)
    d.rectangle([0,0,W,head_h],fill=(255,255,255))
    d.rectangle([0,0,12,head_h],fill=PURPLE)
    d.text((pad,pad-6),name,font=F_TITLE,fill=INK)
    y=pad+74+10
    for ln in lines:
        d.text((pad,y),ln,font=F_BODY,fill=MUT); y+=46
    page.paste(shot,(0,head_h))
    # downscale to 1600 wide for a reasonable PDF
    scale=1600/page.width
    page=page.resize((1600,int(page.height*scale)), Image.LANCZOS)
    pages.append(page)

out_pdf=os.path.join(ROOT,"B2C_Admin_Portal_Mockups.pdf")
pages[0].save(out_pdf, save_all=True, append_images=pages[1:], resolution=150.0)
print("PDF:", out_pdf, round(os.path.getsize(out_pdf)/1e6,2),"MB")

# -------- index.html (browsable; open in a real browser) --------
cards=[]
for i,(stem,name,expl) in enumerate(CAPS,1):
    cards.append(f'''<section class="card" id="{stem}">
      <div class="meta"><span class="n">{i:02d}</span><h2>{name}</h2><p>{expl}</p></div>
      <a href="images/{stem}.png" target="_blank"><img src="images/{stem}.png" alt="{name}"></a>
    </section>''')
toc=" · ".join(f'<a href="#{s}">{n}</a>' for s,n,_ in CAPS)
html=f'''<!DOCTYPE html><html><head><meta charset="utf-8"><title>JackpotsWorld — B2C Admin Portal Mockups</title>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;600;700;800;900&display=swap" rel="stylesheet">
<style>
:root{{--p:#6D5DF6;--ink:#0B1020;--mut:#64748B;--bg:#F6F7FB;--line:rgba(11,16,32,.1);}}
*{{box-sizing:border-box}} body{{margin:0;font-family:Montserrat,sans-serif;background:var(--bg);color:var(--ink);}}
header{{background:linear-gradient(135deg,#0B1020,#211A54);color:#fff;padding:40px 48px;}}
header h1{{margin:0 0 6px;font-size:30px;font-weight:900;}} header p{{margin:0;color:#C9C2FB;font-size:15px;}}
.toc{{padding:16px 48px;font-size:12.5px;line-height:2;border-bottom:1px solid var(--line);background:#fff;}}
.toc a{{color:var(--p);text-decoration:none;font-weight:600;}}
.wrap{{max-width:1240px;margin:0 auto;padding:32px 24px 80px;}}
.card{{background:#fff;border:1px solid var(--line);border-radius:18px;overflow:hidden;margin-bottom:34px;box-shadow:0 8px 30px rgba(11,16,32,.06);}}
.meta{{padding:22px 26px;border-bottom:1px solid var(--line);}}
.meta .n{{font-size:12px;font-weight:800;color:var(--p);letter-spacing:.1em;}}
.meta h2{{margin:4px 0 8px;font-size:21px;font-weight:800;}} .meta p{{margin:0;color:var(--mut);font-size:14px;line-height:1.55;}}
.card img{{display:block;width:100%;height:auto;}}
</style></head><body>
<header><h1>B2C Admin Portal — UI/UX Mockups</h1>
<p>JackpotsWorld Tours &amp; Travels · Design phase for review &amp; approval · 24 screens · 27 Nov 2026</p></header>
<nav class="toc">{toc}</nav>
<div class="wrap">{''.join(cards)}</div>
</body></html>'''
with io.open(os.path.join(ROOT,"index.html"),"w",encoding="utf-8") as f: f.write(html)
print("index.html written")
