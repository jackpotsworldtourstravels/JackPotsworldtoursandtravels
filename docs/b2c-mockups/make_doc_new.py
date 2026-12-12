# -*- coding: utf-8 -*-
"""Assemble the MISSING-feature deliverables:
   1. B2C_Admin_MISSING_Features.pdf  — summary covers + one captioned page per new screen
   2. missing-features.html           — browsable gallery
"""
import os, io
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.abspath(__file__))
IMAGES = os.path.join(ROOT, "images_new")

def font(sz, bold=False):
    for name in (("arialbd.ttf" if bold else "arial.ttf"), "segoeui.ttf"):
        try: return ImageFont.truetype(name, sz)
        except Exception: pass
    return ImageFont.load_default()

F_H1=font(66,True); F_H2=font(40,True); F_BODY=font(32); F_SMALL=font(28)
PURPLE=(109,93,246); INK=(11,16,32); MUT=(100,116,139)
RED=(220,38,38); AMBER=(180,83,9); GREEN=(21,128,61)

CAPS=[
 ("N00-sidebar-map","Recommended Sidebar & Gap Map","Where every new feature slots into the existing B2C sidebar (two new groups — Suppliers & Integrations and Website & Content — plus new items inside existing groups), with the Existing / Partial / Missing / New classification."),
 ("N01-homepage-banners","Homepage Banners — Website & Content (NEW)","Manage the public homepage hero & promo-strip banners: image, headline, CTA link, placement, device targeting and schedule. The toggle shows/hides a banner live on the site; Add banner opens the editor (screen N18)."),
 ("N02-festival-themes","Festival Themes — Website & Content (NEW)","Apply a seasonal theme (logo, hero overlay, accent colours, greeting) across the whole public site. Apply now switches the live theme; Schedule auto-applies it for the festival window."),
 ("N03-popup-announcements","Popup Announcements — Website & Content (NEW)","Create site popups (promo/info/seasonal) with audience, trigger and schedule, plus a live preview of exactly what the customer sees. Enable/Disable controls whether it shows."),
 ("N04-homepage-sections","Homepage Sections — Website & Content (NEW)","Toggle visibility and reorder every block of the public homepage (hero search, popular destinations, featured packages, offers strip, testimonials, newsletter). Gaming stays off unless re-enabled."),
 ("N05-website-pages","Website Pages (CMS) — Website & Content (NEW)","Edit content pages (About, Terms, Privacy, FAQ, Contact) without code: rich-text editor, Draft → Review → Publish, version history and rollback."),
 ("N06-seo-manager","SEO Manager — Website & Content (NEW)","Per-page title tag, meta description, OG image and index flag, with a live Google-snippet preview and length warnings. Flags pages missing SEO."),
 ("N07-airline-controls","Airline Controls — Catalogue (NEW)","Per-airline visibility on flight results, per-airline markup override, and airline-specific offers. Builds on the existing flight markup — no schema change. Hiding an airline removes it from public search."),
 ("N08-campaigns","Campaigns — Offers, Pricing & Marketing (NEW)","Group coupons, banners and a theme into a dated, budgeted campaign across channels, with a promotion calendar that flags overlapping discounts. New campaign opens the builder (screen N19)."),
 ("N09-marketing-analytics","Marketing Analytics — Offers, Pricing & Marketing (NEW)","Campaign & coupon performance: revenue from offers, redemptions, blended ROI, conversion-with-coupon, redemptions-by-campaign chart and a top-coupons table."),
 ("N10-targeted-promotions","Targeted Promotions — Offers, Pricing & Marketing (NEW)","Build customer segments (high-value, lapsed, first-time, birthday) and send a chosen coupon to them by email/WhatsApp/push. Delivery logs to Communication; redemptions roll up to Marketing Analytics."),
 ("N11-supplier-performance","Supplier Performance — Suppliers & Integrations (NEW)","Per-supplier, per-service bookings, success rate, average response time and revenue, with overall KPIs and incident count."),
 ("N12-api-health","API & Integration Health — Suppliers & Integrations (NEW)","Live status of every integration (TBO flights/hotels, Razorpay, HDFC, SMTP, SMS) — operational/degraded/down, latency, uptime and last check. The toggle enables/disables a supplier with an audit reason."),
 ("N13-errors-availability","Errors & Availability — Suppliers & Integrations (NEW)","Sanitized supplier error log with correlation IDs and status, plus per-service availability switches to take a product off-sale during an outage instead of failing at checkout."),
 ("N14-booking-exceptions","Booking Exceptions — User Operations (NEW)","The desk for stuck/failed bookings where payment and supplier state disagree (paid-but-failed, supplier timeout, ticket-not-issued). Resolve confirms/credits, Refund reverses, Retry re-attempts the supplier."),
 ("N15-sla-monitor","SLA Monitor — User Operations (NEW)","Response/resolution targets across every B2C queue (enquiries, refunds, support, exceptions) with within-SLA %, breach counts and oldest-waiting; breaches highlight and can notify the owner."),
 ("N16-customer-journeys","Customer Journeys — Customer Management (NEW)","Conversion funnel (visited → searched → cart → booking → paid → repeat) with drop-off, plus a per-customer journey timeline. Click a stage to see those customers."),
 ("N17-business-intelligence","Business Intelligence — Reports & Analytics (NEW)","Revenue vs profit and margin, airline & hotel performance, coupon usage and customer-growth metrics in one exportable board — the profit/performance reporting the current 5 reports lack."),
 ("N18-banner-edit-modal","Homepage Banner — Add / Edit (workflow)","The banner editor: headline, placement, CTA target, schedule, device targeting and image upload. Save as draft or Publish straight to the live homepage."),
 ("N19-campaign-create-modal","New Campaign (workflow)","The campaign builder: name, dates, budget, goal and channels, then attach coupons, a theme, a homepage banner and a target segment so one campaign drives them all."),
]

COVERS=[
 ("Missing functionalities", RED, [
   "Website & Content Management — ENTIRE GROUP (no admin exists today):",
   "   • Homepage banners · Festival themes · Popup announcements",
   "   • Homepage section visibility/order · Website pages (CMS) · SEO manager",
   "Airline Controls — per-airline visibility, markup override and airline offers (Flights today is read-only supplier status).",
   "Supplier Performance monitoring — success rate / response time / revenue per supplier.",
   "API & Integration Health — live status, latency and uptime for TBO/Razorpay/HDFC/SMTP/SMS.",
   "Supplier Errors & Service Availability — error log + take-a-service-off-sale switches.",
   "Targeted Promotions — customer segments + send-a-coupon-to-a-segment.",
   "Booking Exceptions — desk for paid-but-failed / timed-out / ticket-not-issued bookings.",
   "SLA Monitor — response/resolution targets and breaches across B2C queues.",
 ]),
 ("Partially implemented (UI exists, capability incomplete)", AMBER, [
   "Flights — supplier-status screen only; no controls, pricing or exception handling.",
   "Suppliers & Pricing — per-service markup only; no per-airline/per-hotel rules, no monitoring.",
   "Offers & Coupons — product/airline targeting + sharing; no campaign grouping, scheduling or ROI.",
   "Reports — only 5 exports (bookings, payments, refunds, customers, reviews); no profit, airline/hotel/supplier performance, or coupon-usage reports.",
   "Analytics — revenue & booked value, bookings by product; explicitly NO profit/margin, no airline/hotel/supplier breakdown.",
   "User Activity — logs + sessions; no conversion funnel / per-customer journey.",
   "Communication — read-only history + manual send; no segment targeting or campaign link.",
 ]),
 ("New recommendations (proposed additions)", PURPLE, [
   "Campaigns — unify coupons + banner + theme + segment into one dated, budgeted campaign, with a promotion calendar that prevents unintended discount stacking.",
   "Marketing Analytics — campaign/coupon ROI and conversion uplift.",
   "Business Intelligence — one board for revenue, profit, margin and airline/hotel/supplier performance.",
   "Customer Journeys — funnel + individual journey timeline to find drop-off.",
   "Two new sidebar groups: 'Suppliers & Integrations' and 'Website & Content'. Existing sections unchanged; Gaming stays disabled.",
 ]),
]

W=1600
def wrap(draw,text,fnt,maxw):
    words=text.split(" "); lines=[]; cur=""
    for w in words:
        t=(cur+" "+w).strip()
        if draw.textlength(t,font=fnt)<=maxw: cur=t
        else: lines.append(cur); cur=w
    if cur: lines.append(cur)
    return lines

pages=[]
# intro page
intro=Image.new("RGB",(W,980),(255,255,255)); d=ImageDraw.Draw(intro)
d.rectangle([0,0,W,14],fill=PURPLE)
d.text((60,70),"B2C Admin Portal",font=F_H1,fill=INK)
d.text((60,160),"Missing Features & New Mockups",font=F_H2,fill=PURPLE)
sub=("Design phase 2 for JackpotsWorld Tours & Travels. A grounded gap analysis of the live B2C "
     "Admin Portal against the architecture document and discussed requirements, with new mockups "
     "for every missing / incomplete / recommended capability. No code was changed. 27 Nov 2026.")
y=240
for ln in wrap(d,sub,F_BODY,W-120): d.text((60,y),ln,font=F_BODY,fill=MUT); y+=46
y+=30
for title,col,_ in COVERS:
    d.rectangle([60,y+8,84,y+32],fill=col); d.text((100,y),title,font=F_H2,fill=INK); y+=70
d.text((60,y+20),"20 new mockup screens follow, grouped by area, each captioned.",font=F_SMALL,fill=MUT)
pages.append(intro)

# classification cover pages
for title,col,items in COVERS:
    pg=Image.new("RGB",(W,max(700, 220+sum(1 for _ in items)*2*52)),(255,255,255)); d=ImageDraw.Draw(pg)
    d.rectangle([0,0,W,14],fill=col)
    d.text((60,66),title,font=F_H2,fill=INK)
    y=170
    for it in items:
        indent = 96 if it.startswith("   ") else 60
        bullet = "" if it.startswith("   ") else "•  "
        txt = it.strip()
        lines=wrap(d,bullet+txt,F_SMALL,W-indent-60)
        for i,ln in enumerate(lines):
            d.text((indent if i==0 else indent+34, y),ln,font=F_SMALL,fill=INK if indent==60 else MUT); y+=46
        y+=10
    pages.append(pg.crop((0,0,W,min(pg.height,y+40))))

# captioned screen pages
for stem,name,expl in CAPS:
    shot=Image.open(os.path.join(IMAGES,stem+".png")).convert("RGB")
    sw=shot.width; pad=56
    d0=ImageDraw.Draw(Image.new("RGB",(10,10)))
    FT=font(54,True)
    lines=wrap(d0,expl,font(32),sw-2*pad)
    hh=pad+70+14+len(lines)*44+pad
    page=Image.new("RGB",(sw,hh+shot.height),(246,247,251)); d=ImageDraw.Draw(page)
    d.rectangle([0,0,sw,hh],fill=(255,255,255)); d.rectangle([0,0,12,hh],fill=PURPLE)
    d.text((pad,pad-8),name,font=FT,fill=INK)
    y=pad+70+8
    for ln in lines: d.text((pad,y),ln,font=font(32),fill=MUT); y+=44
    page.paste(shot,(0,hh))
    s=1600/page.width
    pages.append(page.resize((1600,int(page.height*s)),Image.LANCZOS))

out=os.path.join(ROOT,"B2C_Admin_MISSING_Features.pdf")
pages[0].save(out,save_all=True,append_images=pages[1:],resolution=150.0)
print("PDF:",out,round(os.path.getsize(out)/1e6,2),"MB",len(pages),"pages")

# gallery
cards=[]
for i,(stem,name,expl) in enumerate(CAPS):
    cards.append(f'''<section class="card" id="{stem}"><div class="meta"><span class="n">{stem.split("-")[0]}</span><h2>{name}</h2><p>{expl}</p></div>
    <a href="images_new/{stem}.png" target="_blank"><img src="images_new/{stem}.png" alt="{name}"></a></section>''')
html=f'''<!DOCTYPE html><html><head><meta charset="utf-8"><title>B2C Admin — Missing Features & New Mockups</title>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;600;700;800;900&display=swap" rel="stylesheet">
<style>:root{{--p:#6D5DF6;--ink:#0B1020;--mut:#64748B;--bg:#F6F7FB;--line:rgba(11,16,32,.1);}}
*{{box-sizing:border-box}}body{{margin:0;font-family:Montserrat,sans-serif;background:var(--bg);color:var(--ink);}}
header{{background:linear-gradient(135deg,#0B1020,#211A54);color:#fff;padding:40px 48px;}}
header h1{{margin:0 0 6px;font-size:30px;font-weight:900;}}header p{{margin:0;color:#C9C2FB;font-size:15px;}}
.wrap{{max-width:1240px;margin:0 auto;padding:32px 24px 80px;}}
.card{{background:#fff;border:1px solid var(--line);border-radius:18px;overflow:hidden;margin-bottom:34px;box-shadow:0 8px 30px rgba(11,16,32,.06);}}
.meta{{padding:22px 26px;border-bottom:1px solid var(--line);}}
.meta .n{{font-size:12px;font-weight:800;color:var(--p);letter-spacing:.1em;}}
.meta h2{{margin:4px 0 8px;font-size:21px;font-weight:800;}}.meta p{{margin:0;color:var(--mut);font-size:14px;line-height:1.55;}}
.card img{{display:block;width:100%;height:auto;}}</style></head><body>
<header><h1>B2C Admin Portal — Missing Features & New Mockups</h1>
<p>JackpotsWorld Tours &amp; Travels · gap analysis + 20 new screens · design phase · 27 Nov 2026</p></header>
<div class="wrap">{''.join(cards)}</div></body></html>'''
with io.open(os.path.join(ROOT,"missing-features.html"),"w",encoding="utf-8") as f: f.write(html)
print("missing-features.html written")
