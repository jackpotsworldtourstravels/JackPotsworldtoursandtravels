# -*- coding: utf-8 -*-
"""
Generator for the JackpotsWorld CAB BOOKING UI mockups (design phase only).

B2C screens reproduce the live customer site (navy header, cream canvas, gold
CTA, Playfair + Montserrat) with assets/site.css (copied from the visa mockups)
plus assets/cab.css. Admin screens reuse the B2C Admin mockup kit
(docs/b2c-mockups/assets/mockup.css) with a new "Cab Management" sidebar group.

No application code is touched. All names, fares and vehicles are sample data.
Run:  python build.py   then  python ../b2c-mockups/shoot.py <abs pages> <abs images>   then  python make_doc.py
"""
import os, io

ROOT = os.path.dirname(os.path.abspath(__file__))
PAGES = os.path.join(ROOT, "pages")
os.makedirs(PAGES, exist_ok=True)
FE = "../../../frontend/assets"
LOGO = f"{FE}/images/jackpots-logo-full.png"
with io.open(os.path.join(ROOT, "..", "b2c-mockups", "assets", "mockup.css"), encoding="utf-8") as f:
    ADMIN_CSS = f.read()

def dimg(slug, size="480"): return f"{FE}/destinations/{slug}-{size}.webp"
def loc(name): return f"{FE}/locations/{name}.webp"

# ------------------------------------------------------------------ icons
IC = {
 "car":'<path d="M5 17h14M3 17v-4l2.2-5.2A2 2 0 0 1 7 6.5h10a2 2 0 0 1 1.8 1.3L21 13v4"/><path d="M3 13h18"/><circle cx="7" cy="17" r="2"/><circle cx="17" cy="17" r="2"/>',
 "plane":'<path d="M17.8 19.2 16 11l3.5-3.5a2.1 2.1 0 0 0-3-3L13 8 4.8 6.2a.5.5 0 0 0-.5.8l3.5 4-2 2-2.4-.6a.5.5 0 0 0-.5.8L5 16l1.8 2.6a.5.5 0 0 0 .8-.5l-.6-2.4 2-2 4 3.5a.5.5 0 0 0 .8-.5Z"/>',
 "hotel":'<path d="M2 21V7a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v14"/><path d="M22 21V11a2 2 0 0 0-2-2h-4"/><line x1="2" y1="21" x2="22" y2="21"/>',
 "palm":'<path d="M12 22V11"/><path d="M12 11c-1-3-4-5-8-4 2 0 4 1 5 3"/><path d="M12 11c1-3 4-5 8-4-2 0-4 1-5 3"/><path d="M8 22h8"/>',
 "passport":'<rect x="4" y="2.5" width="16" height="19" rx="2.5"/><circle cx="12" cy="10" r="3.6"/><path d="M8.5 17.5h7"/>',
 "search":'<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
 "pin":'<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
 "flag":'<path d="M4 22V4M4 4h12l-2 4 2 4H4"/>',
 "users":'<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/>',
 "user":'<circle cx="12" cy="8" r="4"/><path d="M4 21v-1a8 8 0 0 1 16 0v1"/>',
 "arrow":'<path d="M5 12h14M13 6l6 6-6 6"/>',
 "chev":'<path d="m6 9 6 6 6-6"/>',
 "chevr":'<path d="m9 6 6 6-6 6"/>',
 "chevl":'<path d="m15 6-6 6 6 6"/>',
 "check":'<path d="M20 6 9 17l-5-5"/>',
 "cal":'<rect x="3" y="4" width="18" height="17" rx="2.5"/><path d="M3 9h18M8 2v4M16 2v4"/>',
 "clock":'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
 "swap":'<path d="M7 4 3 8l4 4"/><path d="M3 8h14"/><path d="m17 20 4-4-4-4"/><path d="M21 16H7"/>',
 "repeat":'<path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/>',
 "oneway":'<path d="M3 12h15M13 6l6 6-6 6"/>',
 "hour":'<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2M9 2h6"/>',
 "seat":'<path d="M6 3v10a2 2 0 0 0 2 2h8"/><path d="M6 13h9a2 2 0 0 1 2 2v6"/><path d="M6 21v-6"/>',
 "bag":'<rect x="5" y="7" width="14" height="13" rx="2"/><path d="M9 7V4h6v3M9 20v1M15 20v1"/>',
 "snow":'<path d="M12 2v20M4.9 4.9l14.2 14.2M2 12h20M4.9 19.1 19.1 4.9"/>',
 "fuel":'<path d="M3 22V5a2 2 0 0 1 2-2h7a2 2 0 0 1 2 2v17M3 22h11M3 10h11"/><path d="M14 8h2a2 2 0 0 1 2 2v7a1.5 1.5 0 0 0 3 0V9l-3-3"/>',
 "bolt":'<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
 "star":'<path d="M12 2l2.9 6.6 7.1.6-5.4 4.7 1.7 7-6.3-3.9L5.7 21l1.7-7-5.4-4.7 7.1-.6z"/>',
 "shield":'<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/><path d="m9 12 2 2 4-4"/>',
 "phone":'<path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6 19.8 19.8 0 0 1-3.1-8.7A2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.3 1.8.6 2.6a2 2 0 0 1-.5 2.1L8 9.6a16 16 0 0 0 6 6l1.2-1.2a2 2 0 0 1 2.1-.5c.8.3 1.7.5 2.6.6a2 2 0 0 1 1.7 2Z"/>',
 "mail":'<path d="M3 8l7.89 5.26a2 2 0 0 0 2.22 0L21 8M5 19h14a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2Z"/>',
 "whatsapp":'<path d="M21 11.5a8.4 8.4 0 0 1-12.4 7.4L3 21l2.1-5.4A8.4 8.4 0 1 1 21 11.5Z"/>',
 "x":'<path d="M18 6 6 18M6 6l12 12"/>',
 "info":'<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
 "alert":'<circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/>',
 "tag":'<path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8Z"/><circle cx="7.5" cy="7.5" r="1.5"/>',
 "wallet":'<path d="M3 7a2 2 0 0 1 2-2h14v4"/><path d="M3 7v12a2 2 0 0 0 2 2h16V9H5a2 2 0 0 1-2-2Z"/><circle cx="16" cy="15" r="1"/>',
 "steer":'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2"/><path d="M12 14v7M10 12H3M14 12h7"/>',
 "route":'<circle cx="6" cy="19" r="3"/><circle cx="18" cy="5" r="3"/><path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15"/>',
 "doc":'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M9 13h6M9 17h6"/>',
 "download":'<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M7 10l5 5 5-5"/><path d="M12 15V3"/>',
 "plus":'<path d="M12 5v14M5 12h14"/>',
 "edit":'<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/>',
 "eye":'<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
 "send":'<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
 "filter":'<path d="M22 3H2l8 9.46V19l4 2v-8.54L22 3z"/>',
 "bell":'<path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
 "headset":'<path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1v-6h3zM3 19a2 2 0 0 0 2 2h1v-6H3z"/>',
 "refund":'<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/>',
 "dash":'<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
 "enq":'<path d="M4 4h16v12H5.2L4 17.2z"/><path d="M8 9h8M8 12h5"/>',
 "chat":'<path d="M21 11.5a8.4 8.4 0 0 1-9 8.4 9 9 0 0 1-3.9-.9L3 21l1.9-5A8.4 8.4 0 0 1 12 3.1a8.4 8.4 0 0 1 9 8.4z"/>',
 "card":'<rect x="2" y="5" width="20" height="14" rx="2"/><line x1="2" y1="10" x2="22" y2="10"/>',
 "recon":'<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
 "activity":'<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
 "pkg":'<path d="M20.9 19.8 17 13V5h1a1 1 0 0 0 0-2H6a1 1 0 0 0 0 2h1v8l-3.9 6.8A1.5 1.5 0 0 0 4.4 22h15.2a1.5 1.5 0 0 0 1.3-2.2Z"/>',
 "report":'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/><line x1="9" y1="13" x2="15" y2="13"/>',
 "bars":'<line x1="3" y1="21" x2="21" y2="21"/><rect x="5" y="11" width="4" height="8" rx="1"/><rect x="11" y="6" width="4" height="13" rx="1"/><rect x="17" y="14" width="4" height="5" rx="1"/>',
 "supplier":'<path d="M3 21V8l9-5 9 5v13"/><path d="M3 21h18M9 21v-6h6v6"/>',
 "logout":'<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5"/><path d="M21 12H9"/>',
 "rupee":'<path d="M6 3h12M6 8h12M6 13l8.5 8M6 13h3a5 5 0 0 0 0-10"/>',
 "listcheck":'<path d="M11 6h10M11 12h10M11 18h10"/><path d="m3 6 1.5 1.5L7 5M3 12l1.5 1.5L7 11M3 18l1.5 1.5L7 17"/>',
 "hourglass":'<path d="M5 22h14M5 2h14M17 22v-4.2a2 2 0 0 0-.6-1.4L12 12l-4.4 4.4a2 2 0 0 0-.6 1.4V22M7 2v4.2a2 2 0 0 0 .6 1.4L12 12l4.4-4.4a2 2 0 0 0 .6-1.4V2"/>',
 "id":'<rect x="2" y="5" width="20" height="14" rx="2"/><circle cx="8" cy="12" r="2.5"/><path d="M14 10h5M14 14h3"/>',
 "star2":'<path d="M12 2l2.9 6.6 7.1.6-5.4 4.7 1.7 7-6.3-3.9L5.7 21l1.7-7-5.4-4.7 7.1-.6z"/>',
 "moon":'<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/>',
}
def ic(name, cls="ic"): return f'<svg class="{cls}" viewBox="0 0 24 24">{IC[name]}</svg>'
def aic(name, cls="icon"): return ic(name, cls)
def star(): return '<svg class="ic" viewBox="0 0 24 24"><path d="M12 2l2.9 6.6 7.1.6-5.4 4.7 1.7 7-6.3-3.9L5.7 21l1.7-7-5.4-4.7 7.1-.6z"/></svg>'

# ------------------------------------------------------------------ original car silhouettes (side view)
CAR = {
 "hatch":('M14 54 L18 40 Q22 33 32 31 L52 22 Q60 18 72 18 L100 18 Q112 18 120 28 L134 34 Q146 36 146 46 L146 54 Z',
          'M56 26 L72 22 L84 22 L84 32 L50 32 Z M88 22 L100 22 Q108 22 114 30 L88 32 Z', 40, 120),
 "sedan":('M8 54 L12 42 Q16 34 28 32 L50 24 Q60 18 76 18 L100 18 Q114 18 124 28 L144 32 Q154 34 154 44 L154 54 Z',
          'M54 28 L74 22 L88 22 L88 32 L48 33 Z M92 22 L102 22 Q112 22 118 30 L92 32 Z', 38, 128),
 "suv":('M8 56 L10 38 Q12 31 22 29 L40 27 L52 15 Q56 12 64 12 L124 12 Q132 12 136 18 L146 30 Q154 32 154 42 L154 56 Z',
        'M48 28 L58 17 L82 17 L82 28 Z M86 17 L110 17 L110 28 L86 28 Z M114 17 L126 17 Q130 17 132 21 L138 28 L114 28 Z', 38, 128),
 "van":('M6 56 L6 22 Q6 10 18 10 L130 10 Q140 10 146 18 L156 34 Q160 38 160 44 L160 56 Z',
        'M14 16 L36 16 L36 30 L14 30 Z M40 16 L62 16 L62 30 L40 30 Z M66 16 L88 16 L88 30 L66 30 Z M92 16 L114 16 L114 30 L92 30 Z M118 16 L132 16 Q138 16 142 22 L148 30 L118 30 Z', 36, 132),
}
def car(kind="sedan", w=150, color=None):
    b, wn, x1, x2 = CAR[kind]
    fill = f' style="fill:{color}"' if color else ""
    return f'''<svg class="car" width="{w}" viewBox="0 0 164 72"><path class="body"{fill} d="{b}"/><path class="win" d="{wn}"/>
<rect class="lt" x="146" y="40" width="8" height="5" rx="2"/>
<circle class="wh" cx="{x1}" cy="56" r="11"/><circle class="hub" cx="{x1}" cy="56" r="4.5"/><circle class="wh" cx="{x2}" cy="56" r="11"/><circle class="hub" cx="{x2}" cy="56" r="4.5"/></svg>'''

# ------------------------------------------------------------------ B2C shell
def b2c_header(active="cabs"):
    items = [("flights","Flights"),("hotels","Hotels"),("villas","Villas &amp;<br>Homestays"),("packages","Holiday<br>Packages"),
             ("trains","Trains"),("buses","Buses"),("cabs","Cabs"),("activities","Tours &amp;<br>Attractions"),
             ("visa","Visa"),("forex","Forex Card &amp;<br>Currency"),("insurance","Travel Insurance")]
    lis = "".join(f'<li class="{"on" if k==active else ""}">{t}</li>' for k,t in items)
    return f'''<header class="hdr"><div class="wrap">
  <img class="hdr-logo" src="{LOGO}" alt="JackPots World Tours &amp; Travels">
  <nav class="hdr-nav"><span>FLIGHTS</span><span>HOTELS</span><span>TOUR PACKAGES</span><span>CONTACT</span></nav>
  <div class="hdr-right"><span class="hdr-pill ghost">{ic("shield")} MY PARTNER</span><span class="hdr-pill solid">{ic("user")} LOGIN / CREATE {ic("arrow")}</span></div>
</div></header>
<nav class="svc-dir"><ul>{lis}</ul></nav>'''

def b2c_footer():
    return f'''<footer class="ftr"><div class="wrap"><div class="cols">
  <div><img src="{LOGO}" style="height:74px"><p style="font-size:12.5px;max-width:240px">Book flights, hotels, cabs and tour packages with confidence. Your trusted travel partner for memorable journeys.</p></div>
  <div><h5>Company</h5><ul><li>About Us</li><li>Contact Us</li><li>Customer Support</li><li>FAQs</li></ul></div>
  <div><h5>Travel</h5><ul><li>Flights</li><li>Hotels</li><li>Holiday Packages</li><li class="on">Cabs</li><li>Visa</li><li>Travel Insurance</li></ul></div>
  <div><h5>Legal</h5><ul><li>Privacy Policy</li><li>Terms &amp; Conditions</li><li>Cancellation &amp; Refund</li><li>Disclaimer</li></ul></div>
  <div><h5>Contact</h5><ul><li>Hyderabad, Telangana, India</li><li>24/7 Support</li></ul></div>
</div><div class="base"><span>© 2026 JackpotsWorld Tours &amp; Travels. All Rights Reserved.</span><span>SSL Secured · Privacy Protected · Secure Payments</span></div></div></footer>'''

def b2c_page(title, body):
    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} — Cab Booking Mockup</title>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600;700;800;900&family=Playfair+Display:ital,wght@0,400;0,500;0,600;1,500&display=swap" rel="stylesheet">
<link rel="stylesheet" href="../assets/site.css"><link rel="stylesheet" href="../assets/cab.css">
</head><body>
{body}
</body></html>'''

SCREENS = []
def add(fn, html): SCREENS.append((fn, html))

# ------------------------------------------------------------------ search widget (shared)
TT = [("oneway","oneway","Outstation One-Way"),("round","repeat","Outstation Round Trip"),("air","plane","Airport Transfer"),("hour","hour","Hourly Rental")]
def trip_types(on):
    return '<div class="trip-types">' + "".join(f'<span class="{"on" if k==on else ""}">{ic(i)}{t}</span>' for k,i,t in TT) + '</div>'

def search_oneway(focus=None, pop="", rt=False):
    def f(key, lab, icn, val, sub, cls=""):
        fc = " focus" if focus == key else ""
        p = pop if focus == key else ""
        return f'<div class="cs-f{fc} {cls}"><small>{ic(icn)}{lab}</small><b>{val}</b><em>{sub}</em>{p}</div>'
    ret = f("ret","Return","cal","10 Jan","Saturday · 8:00 PM") if rt else '<div class="cs-f muted"><small>' + ic("cal") + 'Return</small><b>Add return date<br>for a round trip</b></div>'
    return f'''{trip_types("round" if rt else "oneway")}
<div class="cs-row">
  {f("from","Pickup city","pin","Hyderabad","Telangana, India")}
  <span class="cs-swap">{ic("swap")}</span>
  {f("to","Drop city","flag","Vijayawada","Andhra Pradesh, India")}
  {f("date","Pickup date","cal","08 Jan","Thursday, 2027")}
  {ret}
  {f("time","Pickup time","clock","06:00","AM")}
  <span class="cs-go">{ic("search")} Search</span>
</div>
<div class="cs-extra"><span>{ic("plus")} Add a stop</span><span class="mutedtxt">Popular: Tirupati · Srisailam · Warangal · Bengaluru</span><span class="sp mutedtxt">{ic("shield")} All-inclusive fares · verified drivers</span></div>'''

# ================================================================== 01 HOMEPAGE CAB TAB
home = f'''{b2c_header(active="")}
<section class="home-hero" style="background-image:url('{FE}/images/hero-dubai-1600.webp')"><div class="inner">
  <h1>The World<br><i>Awaits</i> You.</h1>
  <div class="hs-card">
    <div class="hs-tabs">
      <span class="hs-tab">{ic("plane")} Flights</span><span class="hs-tab">{ic("hotel")} Hotels</span>
      <span class="hs-tab">{ic("palm")} Tour Packages</span><span class="hs-tab">{ic("passport")} Visa</span>
      <span class="hs-tab on">{ic("car")} Cabs<span class="new">NEW</span></span>
    </div>
    <div class="hs-body">{search_oneway()}</div>
  </div>
</div></section>'''
add("01-home-cab-tab.html", b2c_page("Homepage — Cabs tab", home))

# ================================================================== 02 CAB LANDING
routes = [("vijayawada","Hyderabad → Vijayawada","275 km · approx 5 h","₹ 3,890"),("tirupati","Hyderabad → Tirupati","560 km · approx 10 h","₹ 7,450"),
          ("bengaluru","Hyderabad → Bengaluru","570 km · approx 10 h","₹ 7,690"),("hyderabad","Hyderabad local · 8 h / 80 km","City sightseeing · Ramoji, Golconda","₹ 2,199")]
route_html = "".join(f'<div class="route"><div class="rimg" style="background-image:url(\'{dimg(s)}\')"></div><div class="rb"><b>{t}</b><small>{d}</small><div class="rf"><span>Sedan from</span><span class="pr">{p}</span></div></div></div>' for s,t,d,p in routes)
fleet = [("hatch","Hatchback","4 seats · 2 bags","Indica, WagonR or similar","₹ 11 / km"),("sedan","Sedan","4 seats · 3 bags","Dzire, Etios or similar","₹ 12 / km"),
         ("suv","SUV","6–7 seats · 4 bags","Ertiga, Innova or similar","₹ 17 / km"),("van","Tempo Traveller","12–17 seats · 8 bags","Force Traveller","₹ 26 / km")]
fleet_html = "".join(f'<div>{car(k,150)}<b>{n}</b><small>{s}<br>{m}</small><div class="fr">from {p}</div></div>' for k,n,s,m,p in fleet)
why = [("shield","Verified drivers","Background-checked, licensed chauffeurs with local route knowledge."),("rupee","All-inclusive fares","Tolls, state tax, driver allowance and fuel shown upfront — no surprises."),
       ("refund","Free cancellation","Cancel free up to 6 hours before pickup on most cabs."),("headset","24/7 trip support","Our desk tracks every trip and is one call away.")]
why_html = "".join(f'<div><span class="wi">{ic(i)}</span><b>{t}</b><span>{d}</span></div>' for i,t,d in why)
landing = f'''{b2c_header()}
<section class="band"><div class="wrap">
  <div class="crumbs">Home {ic("chevr")} <b>Cabs</b></div>
  <div class="eyebrow light" style="margin-top:22px">Outstation · Airport · Local rentals</div>
  <h1>Cab Booking</h1>
  <p class="lead">Book a chauffeur-driven cab for a one-way drop, a round trip, an airport transfer or a full day in the city. Clear fares, verified drivers.</p>
</div></section>
<div class="wrap">
  <div class="search-card"><div class="eyebrow">JackPots World · Cabs</div><h2>Where are you going?</h2>{search_oneway()}</div>
  <section class="sec"><div class="sec-head"><div><div class="eyebrow">Special offers</div><h2>Ride for less</h2></div><span class="link">All offers {ic("arrow")}</span></div>
    <div class="offer-row">
      <div class="offer"><div class="eyebrow light">Outstation</div><b>Flat ₹ 300 off one-way drops</b><span>On fares above ₹ 3,000.</span><br><span class="code">JPWCAB300</span></div>
      <div class="offer"><div class="eyebrow light">Airport</div><b>Airport pickup from ₹ 899</b><span>RGIA Hyderabad · 30 min free waiting.</span><br><span class="code">AIRPORT99</span></div>
      <div class="offer"><div class="eyebrow light">Round trip</div><b>10% off weekend getaways</b><span>Friday–Sunday round trips.</span><br><span class="code">WEEKEND10</span></div></div></section>
  <section class="sec"><div class="sec-head"><div><div class="eyebrow">Popular routes</div><h2>Top cab routes from Hyderabad</h2><p>One-click search with the route pre-filled. Fares shown are starting sedan fares, all-inclusive.</p></div><span class="link">View all routes {ic("arrow")}</span></div>
    <div class="route-grid">{route_html}</div></section>
  <section class="sec"><div class="sec-head"><div><div class="eyebrow">Our fleet</div><h2>Choose the right cab</h2></div></div><div class="fleet">{fleet_html}</div></section>
  <section class="sec"><div class="sec-head"><div><div class="eyebrow">Why JackPots cabs</div><h2>Travel with confidence</h2></div></div><div class="why">{why_html}</div></section>
  <section class="sec"><div class="sec-head"><div><div class="eyebrow">How it works</div><h2>Book in four steps</h2></div></div>
    <div class="steps">
      <div class="step"><div class="n">1</div><b>Search your trip</b><span>Pickup, drop, date and time.</span></div>
      <div class="step"><div class="n">2</div><b>Compare cabs</b><span>See car type, seats, inclusions and the full fare.</span></div>
      <div class="step"><div class="n">3</div><b>Submit your request</b><span>Add pickup address and traveller details.</span></div>
      <div class="step"><div class="n">4</div><b>Get driver details</b><span>We confirm and share the driver and car before pickup.</span></div></div></section>
</div>
{b2c_footer()}'''
add("02-cab-landing.html", b2c_page("Cab landing", landing))

# ================================================================== 03 LOCATION AUTOCOMPLETE + DATE/TIME
loc_pop = f'''<div class="loc-pop"><div class="inp focus">{ic("search")}<span>Vija</span><span class="caret">{ic("x")}</span></div>
  <div class="ac-head">Cities</div>
  <div class="loc-i hl"><span class="li">{ic("pin")}</span><div><b><mark>Vija</mark>yawada</b><small>Andhra Pradesh · 275 km from Hyderabad</small></div><span class="tag">Popular</span></div>
  <div class="loc-i"><span class="li">{ic("pin")}</span><div><b><mark>Vija</mark>yapura</b><small>Karnataka · 510 km</small></div></div>
  <div class="ac-head">Airports &amp; stations</div>
  <div class="loc-i"><span class="li">{ic("plane")}</span><div><b><mark>Vija</mark>yawada Airport (VGA)</b><small>Gannavaram, Andhra Pradesh</small></div></div>
  <div class="loc-i"><span class="li">{ic("route")}</span><div><b><mark>Vija</mark>yawada Junction Railway Station</b><small>Vijayawada, Andhra Pradesh</small></div></div>
  <div class="ac-foot">{ic("clock")} Recent: Tirupati · Srisailam</div></div>'''
def month(name, start, days, sel=None, rng=(), ret=None, past=0):
    h = "".join(f'<span class="h">{d}</span>' for d in "MTWTFSS")
    cells = "".join("<span></span>" for _ in range(start))
    for d in range(1, days+1):
        c = "x" if d <= past else ("on" if d == sel else ("rt" if d == ret else ("rng" if d in rng else "")))
        cells += f'<span class="{c}">{d}</span>'
    return f'<div class="cal"><h6><span>{name}</span><span style="display:flex;gap:10px;color:var(--muted)">{ic("chevl")}{ic("chevr")}</span></h6><div class="g">{h}{cells}</div></div>'
cal_pop = f'<div class="cal-pop" style="left:-470px">{month("January 2027",4,31,sel=8,rng=range(9,10),ret=10)}{month("February 2027",0,28)}</div>'
time_pop = '<div class="time-pop"><div class="ac-head" style="padding:0 0 8px">Pickup time</div><div class="tg">' + "".join(f'<span class="{"on" if t=="06:00" else ""}">{t}</span>' for t in ["05:00","05:30","06:00","06:30","07:00","07:30","08:00","08:30","09:00"]) + '</div><div style="font-size:11px;color:var(--muted);margin-top:10px">Bookings open from 2 hours ahead.</div></div>'

def search_card_states():
    a = search_oneway(focus="to", pop=loc_pop)
    b = search_oneway(focus="date", pop=cal_pop, rt=True)
    b = b.replace('<em>AM</em></div>', '<em>AM</em>' + time_pop.replace('right:0', 'right:0;top:calc(100% + 8px)') + '</div>', 1)
    return a, b
a, b = search_card_states()
ac_page = f'''{b2c_header()}
<section class="band" style="padding-bottom:110px"><div class="wrap"><div class="crumbs">Home {ic("chevr")} <b>Cabs</b></div><h1 style="font-size:48px;margin-top:18px">Cab Booking</h1></div></section>
<div class="wrap">
  <div class="search-card" style="margin-bottom:470px"><div class="eyebrow">State A · Drop city autocomplete</div><h2>Type a city, airport, station or landmark</h2>{a}</div>
  <div class="search-card" style="margin-top:0;margin-bottom:420px"><div class="eyebrow">State B · Round trip date range + time</div><h2>Pick dates and pickup time</h2>{b}</div>
</div>'''
add("03-location-and-dates.html", b2c_page("Location autocomplete + date picker", ac_page))

# ================================================================== 04 AIRPORT & HOURLY variants
pk_pop = '<div class="pk-pop">' + "".join(f'<div class="pk {"on" if p[0]=="8 hrs · 80 km" else ""}"><div><b>{p[0]}</b><small>{p[1]}</small></div><span class="p">{p[2]}</span></div>' for p in [("4 hrs · 40 km","Short city errands","from ₹ 1,199"),("6 hrs · 60 km","Half-day sightseeing","from ₹ 1,699"),("8 hrs · 80 km","Full-day city tour","from ₹ 2,199"),("12 hrs · 120 km","Long day / events","from ₹ 3,099")]) + '</div>'
air = f'''{trip_types("air")}
<div class="cs-row air">
  <div class="cs-f"><small>{ic("plane")}Transfer type</small><div class="seg-ctl" style="margin-top:8px"><span class="on">From airport</span><span>To airport</span></div></div>
  <div class="cs-f"><small>{ic("plane")}Pickup airport</small><b class="sm">Rajiv Gandhi Intl. (HYD)</b><em>Shamshabad, Hyderabad</em></div>
  <div class="cs-f"><small>{ic("pin")}Drop address</small><b class="sm">HITEC City, Madhapur</b><em>Cyber Towers, Hyderabad</em></div>
  <div class="cs-f"><small>{ic("cal")}Pickup date</small><b>14 Jan</b><em>Thursday</em></div>
  <div class="cs-f"><small>{ic("clock")}Flight lands</small><b>23:40</b><em>Flight no. (optional)</em></div>
  <span class="cs-go">{ic("search")} Search</span>
</div>
<div class="cs-extra"><span class="mutedtxt">{ic("info")} Driver tracks your flight and waits 45 minutes free after landing. Night charges apply 11 PM – 5 AM.</span></div>'''
hr = f'''{trip_types("hour")}
<div class="cs-row hr">
  <div class="cs-f"><small>{ic("pin")}Pickup location</small><b class="sm">Taj Krishna, Banjara Hills</b><em>Road No. 1, Hyderabad</em></div>
  <div class="cs-f focus"><small>{ic("hour")}Rental package</small><b class="sm">8 hrs · 80 km</b><em>Extra: ₹ 13/km · ₹ 150/hr</em>{pk_pop}</div>
  <div class="cs-f"><small>{ic("cal")}Pickup date</small><b>16 Jan</b><em>Saturday</em></div>
  <div class="cs-f"><small>{ic("clock")}Pickup time</small><b>09:00</b><em>AM</em></div>
  <span class="cs-go">{ic("search")} Search</span>
</div>'''
variants = f'''{b2c_header()}
<section class="band" style="padding-bottom:110px"><div class="wrap"><div class="crumbs">Home {ic("chevr")} <b>Cabs</b></div><h1 style="font-size:48px;margin-top:18px">Cab Booking</h1></div></section>
<div class="wrap">
  <div class="search-card" style="margin-bottom:28px"><div class="eyebrow">Airport transfer</div><h2>Airport pickups and drops</h2>{air}</div>
  <div class="search-card" style="margin-top:0;margin-bottom:300px"><div class="eyebrow">Hourly rental</div><h2>Keep a cab with driver for the day</h2>{hr}</div>
</div>'''
add("04-airport-and-hourly.html", b2c_page("Airport transfer + hourly rental", variants))

# ================================================================== 05 RESULTS
CABS = [
 ("sedan","Dzire, Etios","or similar","Sedan",4,3,"CNG","c","4.5","3,890","4,190","7% off","₹ 12/km after 290 km","Free cancellation till 6 h before",True),
 ("sedan","Honda City","exact model","Premium Sedan",4,3,"Petrol","d","4.7","4,690",None,None,"₹ 15/km after 290 km","Free cancellation till 6 h before",False),
 ("suv","Ertiga, Kia Carens","or similar","SUV",6,4,"Diesel","d","4.4","4,990","5,520","10% off","₹ 17/km after 290 km","Free cancellation till 6 h before",False),
 ("suv","Toyota Innova Crysta","exact model","Premium SUV",7,5,"Diesel","d","4.8","6,290",None,None,"₹ 20/km after 290 km","Free cancellation till 12 h before",False),
 ("van","Force Tempo Traveller","12 seater","Traveller",12,8,"Diesel","d","4.3","8,950",None,None,"₹ 26/km after 290 km","Free cancellation till 24 h before",False),
]
def cab_card(c, expanded=False, sel=False):
    k,name,os_,cat,seats,bags,fuel,fc,rt,price,was,off,extra,canc,rec = c
    tag = '<span class="vt-tag" style="position:static;margin-left:6px">Best value</span>' if rec else ''
    offl = f'<div><span class="off">{off}</span><s>₹ {was}</s></div>' if was else '<div style="height:18px"></div>'
    x = ''
    if expanded:
        x = f'''<div class="fare-x">
  <div><h6>Fare breakup</h6><div class="kv"><span>Base fare (290 km × ₹ 12)</span><b>₹ 3,480</b></div><div class="kv"><span>Driver allowance</span><b>₹ 300</b></div><div class="kv"><span>Tolls &amp; state tax</span><b>₹ 410</b></div><div class="kv"><span>Offer discount</span><b style="color:var(--ok)">− ₹ 300</b></div><div class="kv"><span>GST (5%)</span><b>Included</b></div><div class="kv"><span><b style="color:var(--ink)">Total</b></span><b>₹ 3,890</b></div></div>
  <div><h6>Included</h6><div class="li-ok">{ic("check")}290 km for this route</div><div class="li-ok">{ic("check")}Fuel, tolls &amp; state tax</div><div class="li-ok">{ic("check")}Driver allowance</div><div class="li-ok">{ic("check")}30 min free waiting at pickup</div>
    <h6 style="margin-top:12px">Not included</h6><div class="li-no">{ic("x")}Parking fees at venues</div><div class="li-no">{ic("x")}Extra km beyond 290 (₹ 12/km)</div></div>
  <div><h6>Policies</h6><div class="li-ok">{ic("check")}{canc} — full refund</div><div class="li-ok">{ic("check")}Night charge ₹ 250 (10 PM – 6 AM driving)</div><div class="li-ok">{ic("check")}Waiting ₹ 2/min after 30 min</div><div class="li-ok">{ic("check")}Car &amp; driver details shared 2 h before pickup</div></div>
</div>'''
    return f'''<div class="cab{" sel" if sel else ""}"><div class="cab-main">
  <div class="cab-img">{car(k,150)}<span class="ft {fc}">{fuel}</span></div>
  <div><div style="font-size:10.5px;font-weight:800;letter-spacing:.14em;text-transform:uppercase;color:var(--gold-ink)">{cat}{tag}</div>
    <h3>{name} <span class="os">{os_}</span> <span class="rate">{star()} {rt}</span></h3>
    <div class="specs"><span>{ic("seat")}{seats} seats</span><span>{ic("bag")}{bags} bags</span><span>{ic("snow")}AC</span><span>{ic("steer")}Driver included</span></div>
    <div class="incl"><span>{ic("check")}Tolls &amp; taxes</span><span>{ic("check")}Driver allowance</span><span>{ic("check")}290 km included</span><span>{ic("check")}{canc}</span></div></div>
  <div class="cab-price">{offl}<div class="p">₹ {price}</div><small>All-inclusive · {extra}</small><span class="btn-gold">Select cab</span></div>
</div><div class="cab-foot"><span class="lk">{"Hide" if expanded else "View"} fare details &amp; policies {ic("chev")}</span><span>{ic("star")} Rated by 120+ travellers on this route</span><span class="sp">Add luggage carrier +₹ 250</span></div>{x}</div>'''

res = f'''{b2c_header()}
<div class="mod-bar"><div class="wrap">
  <div class="mb-f"><small>Trip type</small><b>One-Way</b></div><div class="mb-f grow"><small>From</small><b>Hyderabad, Telangana</b></div>
  <div class="mb-f grow"><small>To</small><b>Vijayawada, Andhra Pradesh</b></div><div class="mb-f"><small>Pickup</small><b>Thu, 08 Jan · 06:00 AM</b></div>
  <span class="btn-gold mb-go">{ic("search")} Modify search</span></div></div>
<div class="wrap"><div class="res-layout">
  <aside class="filt"><div class="fh"><h4>Filters</h4><span>CLEAR ALL</span></div>
    <div class="fg"><h5>Cab type</h5>
      {"".join(f'<div class="fo"><span class="cb{" on" if on else ""}">{ic("check") if on else ""}</span>{t}<span class="n">{n}</span></div>' for t,n,on in [("Hatchback",2,False),("Sedan",4,True),("SUV",5,True),("Tempo Traveller",2,False)])}</div>
    <div class="fg"><h5>Seats</h5><div class="seg-ctl"><span>4</span><span class="on">6+</span><span>12+</span></div></div>
    <div class="fg"><h5>Fuel type</h5>{"".join(f'<div class="fo"><span class="cb">{""}</span>{t}<span class="n">{n}</span></div>' for t,n in [("CNG",3),("Diesel",7),("Petrol",2),("Electric",1)])}</div>
    <div class="fg"><h5>Price range</h5><div class="range"><i></i><b style="left:6%"></b><b style="left:68%"></b></div><div class="rl"><span>₹ 3,200</span><span>₹ 9,500</span></div></div>
    <div class="fg"><h5>Policies</h5><div class="fo"><span class="cb on">{ic("check")}</span>Free cancellation</div><div class="fo"><span class="cb">{""}</span>Rated 4.5 &amp; above</div></div>
  </aside>
  <div>
    <div class="trip-strip"><div class="rt">Hyderabad <span class="dash"></span>{ic("car")}<span class="dash"></span> Vijayawada</div>
      <div class="meta"><span>Distance <b>~275 km</b></span><span>Travel time <b>~5 h</b></span><span>Fares include <b>290 km</b></span></div></div>
    <div class="sort">Sort by <span class="s on">Recommended</span><span class="s">Price: low to high</span><span class="s">Rating</span><span class="s">Seats</span><span class="cnt">13 cabs available</span></div>
    {cab_card(CABS[0], expanded=True, sel=True)}{"".join(cab_card(c) for c in CABS[1:])}
  </div></div></div>
{b2c_footer()}'''
add("05-search-results.html", b2c_page("Cab search results", res))

# ================================================================== 06 REVIEW & TRAVELLER DETAILS
def fld(label, val=None, ph=None, req=True, opt=False, icon=None, state="", msg=None, hint=None, sel=False, cls=""):
    l = f'{label}{" <em>*</em>" if req and not opt else ""}{" <span class=o>(optional)</span>" if opt else ""}'
    inner = (ic(icon) if icon else "") + (f'<span>{val}</span>' if val else f'<span class="ph">{ph or ""}</span>') + (f'<span class="caret">{ic("chev")}</span>' if sel else "")
    st = {"err":" err","ok":" ok"}.get(state,"")
    m = f'<span class="msg">{ic("alert")}{msg}</span>' if msg else ""
    h = f'<span class="hint">{hint}</span>' if hint else ""
    return f'<div class="f {cls}" style="display:flex;flex-direction:column;gap:6px;margin-bottom:14px"><label>{l}</label><div class="inp{st}">{inner}</div>{m}{h}</div>'

review = f'''{b2c_header()}
<section class="band" style="padding:36px 0 120px"><div class="wrap"><div class="crumbs">Home {ic("chevr")} Cabs {ic("chevr")} Hyderabad → Vijayawada {ic("chevr")} <b>Review booking</b></div>
  <h1 style="font-size:46px;margin-top:14px">Review your cab</h1><p class="lead">Check the trip, add pickup and traveller details, then send your booking request.</p></div></section>
<div class="wrap"><div class="rv-layout"><div>
  <div class="card-w"><div class="ch"><h3>Trip summary</h3><span class="r">EDIT TRIP</span></div><div class="cb2">
    <div class="trip-sum"><div class="pt"><small>Pickup</small><b>Hyderabad</b><span>Thu, 08 Jan 2027 · 06:00 AM</span></div>
      <div class="mid">Outstation One-Way<div class="ln"></div>~275 km · ~5 h</div>
      <div class="pt" style="text-align:right"><small>Drop</small><b>Vijayawada</b><span>Estimated arrival 11:00 AM</span></div></div>
    <div style="display:grid;grid-template-columns:170px 1fr;gap:18px;align-items:center;margin-top:18px;border-top:1px solid var(--line);padding-top:16px">
      <div class="cab-img" style="height:96px">{car("sedan",140)}<span class="ft c">CNG</span></div>
      <div><b style="font-size:17px">Dzire, Etios <span style="font-size:12px;color:var(--muted);font-weight:600">or similar</span></b> <span class="rate">{star()} 4.5</span>
        <div class="specs" style="margin:6px 0 0"><span>{ic("seat")}4 seats</span><span>{ic("bag")}3 bags</span><span>{ic("snow")}AC</span><span>{ic("steer")}Driver included</span></div></div></div>
    <div class="pill-note ok">{ic("check")}Free cancellation until 12:00 AM, Thu 08 Jan (6 hours before pickup)</div>
    <div class="pill-note info">{ic("info")}Driver name, phone and car number will be shared by SMS, email and WhatsApp 2 hours before pickup.</div>
  </div></div>

  <div class="card-w"><div class="ch"><h3>What's included</h3><span class="r">FULL POLICY</span></div><div class="cb2" style="display:grid;grid-template-columns:1fr 1fr;gap:6px 30px">
    <div class="li-ok">{ic("check")}290 km included · ₹ 12/km after that</div><div class="li-ok">{ic("check")}Fuel, tolls &amp; state entry tax</div>
    <div class="li-ok">{ic("check")}Driver allowance (food &amp; stay)</div><div class="li-ok">{ic("check")}30 min free waiting, then ₹ 2/min</div>
    <div class="li-no">{ic("x")}Parking at hotels or temples</div><div class="li-no">{ic("x")}Night charge ₹ 250 if driving 10 PM – 6 AM</div></div></div>

  <div class="card-w"><div class="ch"><h3>Pickup &amp; traveller details</h3><span class="r">OR LOG IN TO AUTO-FILL</span></div><div class="cb2">
    {fld("Exact pickup address", "Plot 42, Road No. 12, Banjara Hills, Hyderabad 500034", icon="pin", hint="Start typing — we suggest addresses. The driver will see this exactly.")}
    {fld("Drop address", None, "Hotel, landmark or full address in Vijayawada", opt=True, icon="flag", hint="Helps the driver plan; you can also share it on the day.")}
    <div class="g2">
      {fld("Full name", "Ravi Kumar")}
      {fld("Number of travellers", "3 adults", sel=True)}
      {fld("Mobile number", "+91 98480 1234", state="err", msg="Enter a valid 10-digit mobile number")}
      {fld("Email", "ravi.kumar@example.com", state="ok")}
    </div>
    {fld("Special requests", None, "e.g. child seat, extra luggage, stop for breakfast at Suryapet", opt=True, icon="edit")}
    <div style="display:flex;gap:10px;align-items:flex-start;font-size:12.5px;color:var(--muted)"><span class="cb on">{ic("check")}</span>Send booking updates on WhatsApp</div>
  </div></div>
</div>

<aside>
  <div class="card-w"><div class="ch"><h3>Fare summary</h3></div><div class="cb2">
    <div class="kv"><span>Base fare (290 km × ₹ 12)</span><b>₹ 3,480</b></div><div class="kv"><span>Driver allowance</span><b>₹ 300</b></div>
    <div class="kv"><span>Tolls &amp; state tax</span><b>₹ 410</b></div><div class="kv"><span>Offer discount</span><b style="color:var(--ok)">− ₹ 300</b></div>
    <div class="kv"><span>Coupon JPWCAB300</span><b style="color:var(--ok)">− ₹ 300</b></div><div class="kv"><span>GST (5%)</span><b>Included</b></div>
    <div class="total"><span>Total payable</span><b>₹ 3,290</b></div>
    <div style="font-size:11px;color:var(--muted);margin-top:4px">Extra km, waiting or night charges (if any) are settled with the driver and shown on your final invoice.</div></div></div>
  <div class="card-w"><div class="ch"><h3>Coupons</h3></div><div class="cb2">
    <div class="cpn on"><span class="c">JPWCAB300</span><span>₹ 300 off applied</span><span style="margin-left:auto;font-weight:800;color:var(--err)">Remove</span></div>
    <div class="cpn"><span class="c">WEEKEND10</span><span>10% off Fri–Sun round trips</span></div>
    <div class="inp" style="min-height:42px;margin-top:6px"><span class="ph">Enter coupon code</span><span class="caret" style="font-size:11px;font-weight:800;color:var(--gold-ink)">APPLY</span></div></div></div>
  <div class="card-w"><div class="ch"><h3>How would you like to pay?</h3></div><div class="cb2">
    <div class="rad on"><i></i><div><b>Pay after confirmation</b><small>We confirm availability first, then send a secure payment link.</small></div><span class="amt">₹ 0 now</span></div>
    <div class="rad"><i></i><div><b>Pay 25% advance now</b><small>Rest paid to the driver or online after the trip.</small></div><span class="amt">₹ 823</span></div>
    <div class="rad"><i></i><div><b>Pay full amount now</b><small>Card, UPI or net banking.</small></div><span class="amt">₹ 3,290</span></div>
    <span class="btn-gold" style="width:100%;margin-top:6px;padding:16px">Submit booking request {ic("arrow")}</span>
    <div style="font-size:11px;color:var(--muted);margin-top:10px;text-align:center">By continuing you agree to the Terms and the Cancellation &amp; Refund policy.</div></div></div>
</aside></div></div>
{b2c_footer()}'''
add("06-review-booking.html", b2c_page("Review booking", review))

# ================================================================== 07 CONFIRMATION
conf = f'''{b2c_header()}
<section class="band" style="padding-bottom:140px"><div class="wrap" style="text-align:center"><div class="eyebrow light">Booking request received</div><h1 style="font-size:46px">Thank you, Ravi!</h1></div></section>
<div class="wrap"><div class="conf"><div class="conf-card">
  <div class="conf-top"><div class="conf-tick">{ic("check")}</div><h2>Your cab request is in</h2>
    <p>Our cab desk is checking availability with our partner operators. You will get a confirmation within 30 minutes (7 AM – 11 PM).</p>
    <div class="ref"><small>Booking reference</small><b>JPW-CAB-270105-0218</b></div></div>
  <div style="padding:24px 34px;border-bottom:1px solid var(--line)">
    <div class="track"><span class="bar" style="width:0%"></span>
      <div class="cur"><i>1</i>Requested<small>Just now</small></div><div><i>2</i>Confirmed<small>within 30 min</small></div><div><i>3</i>Driver assigned<small>2 h before pickup</small></div><div><i>4</i>On trip<small>08 Jan</small></div><div><i>5</i>Completed<small>Invoice emailed</small></div></div></div>
  <div class="conf-body"><div><div class="eyebrow" style="margin-bottom:8px">Trip</div>
      <div class="kv"><span>Route</span><b>Hyderabad → Vijayawada</b></div><div class="kv"><span>Trip type</span><b>Outstation One-Way</b></div>
      <div class="kv"><span>Pickup</span><b>Thu 08 Jan · 06:00 AM</b></div><div class="kv"><span>Cab</span><b>Sedan · Dzire or similar</b></div><div class="kv"><span>Travellers</span><b>3 adults</b></div></div>
    <div><div class="eyebrow" style="margin-bottom:8px">What happens next</div><div class="tl">
      <div class="tl-i on"><b>Request received</b><span>Confirmation sent to ravi.kumar@example.com</span></div>
      <div class="tl-i"><b>We confirm &amp; send payment link</b><span>Fare ₹ 3,290 locked for 24 hours</span></div>
      <div class="tl-i"><b>Driver &amp; car details</b><span>Shared 2 hours before pickup</span></div>
      <div class="tl-i"><b>Enjoy your ride</b><span>24/7 support on +91 40 0000 0000</span></div></div></div></div>
  <div class="conf-foot"><span class="btn-gold">View in My Bookings</span><span class="btn-line">{ic("download")} Download summary</span><span class="btn-line">Back to home</span></div>
</div></div></div>
{b2c_footer()}'''
add("07-request-confirmation.html", b2c_page("Booking request confirmation", conf))

# ================================================================== 08 MY BOOKINGS — DETAIL
mybk = f'''{b2c_header(active="")}
<section class="band" style="padding:36px 0 110px"><div class="wrap"><div class="crumbs">Home {ic("chevr")} My Bookings {ic("chevr")} <b>JPW-CAB-270105-0218</b></div><h1 style="font-size:44px;margin-top:14px">My Bookings</h1></div></section>
<div class="wrap"><div class="rv-layout"><div>
  <div class="card-w"><div class="cb2" style="padding-top:8px">
    <div class="bk-tabs"><span class="on">Upcoming (2)</span><span>Completed (6)</span><span>Cancelled (1)</span></div>
    <div class="bk-row" style="border-color:var(--gold-1)"><span class="ii">{ic("car")}</span><div><b>Hyderabad → Vijayawada</b><small>JPW-CAB-270105-0218 · Thu 08 Jan, 06:00 AM · Sedan</small></div><span class="sbadge ok">Driver assigned</span><span style="font-weight:800">₹ 3,290</span></div>
    <div class="bk-row"><span class="ii">{ic("plane")}</span><div><b>RGIA Airport → HITEC City</b><small>JPW-CAB-270108-0233 · Thu 14 Jan, 11:40 PM · Sedan</small></div><span class="sbadge wait">Awaiting confirmation</span><span style="font-weight:800">₹ 1,099</span></div>
  </div></div>
  <div class="card-w"><div class="ch"><h3>Hyderabad → Vijayawada</h3><span class="sbadge ok" style="margin-left:auto">Driver assigned</span></div><div class="cb2">
    <div class="track"><span class="bar" style="width:40%"></span>
      <div class="done"><i>✓</i>Requested<small>05 Jan, 4:12 PM</small></div><div class="done"><i>✓</i>Confirmed<small>05 Jan, 4:31 PM</small></div><div class="cur"><i>3</i>Driver assigned<small>08 Jan, 4:00 AM</small></div><div><i>4</i>On trip</div><div><i>5</i>Completed</div></div>
    <div class="eyebrow" style="margin:22px 0 10px">Your driver &amp; cab</div>
    <div class="drv"><span class="av">SR</span><div><b>Srinivas Rao <span class="rate">{star()} 4.8</span></b><small>8 years driving · Telugu, Hindi, English</small><br><span class="plate">TS 09 EX 4521</span> <small style="margin-left:8px">White Swift Dzire · CNG</small></div>
      <div style="display:flex;gap:8px"><span class="btn-gold" style="padding:11px 14px">{ic("phone")} Call driver</span><span class="btn-line" style="padding:11px 14px">{ic("whatsapp")} WhatsApp</span></div></div>
    <div class="pill-note info">{ic("info")}Pickup OTP <b style="letter-spacing:.2em;margin:0 6px">4 7 1 9</b> — share it with the driver when the trip starts.</div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:0 30px;margin-top:16px">
      <div class="kv"><span>Pickup</span><b>Plot 42, Road No. 12, Banjara Hills</b></div><div class="kv"><span>Pickup time</span><b>Thu 08 Jan · 06:00 AM</b></div>
      <div class="kv"><span>Travellers</span><b>3 adults</b></div><div class="kv"><span>Payment</span><b style="color:var(--ok)">Paid ₹ 3,290 · UPI</b></div></div>
  </div></div>
</div>
<aside>
  <div class="card-w"><div class="ch"><h3>Manage booking</h3></div><div class="cb2" style="display:flex;flex-direction:column;gap:10px">
    <span class="btn-line" style="justify-content:flex-start">{ic("edit")} Change pickup time or address</span>
    <span class="btn-line" style="justify-content:flex-start">{ic("download")} Download booking voucher</span>
    <span class="btn-line" style="justify-content:flex-start">{ic("headset")} Contact cab desk</span>
    <span class="btn-line" style="justify-content:flex-start;color:var(--err);border-color:#F2C9C0">{ic("x")} Cancel booking</span>
    <div class="pill-note ok" style="margin-top:4px">{ic("check")}Free cancellation until 12:00 AM, Thu 08 Jan</div></div></div>
  <div class="side-card dark"><h4 style="color:#fff">Need help on the road?</h4><p>Our cab desk monitors every trip. Call any time — day or night.</p><span class="btn-gold" style="padding:11px 14px;margin-top:8px">{ic("phone")} +91 40 0000 0000</span></div>
</aside></div></div>
{b2c_footer()}'''
add("08-my-booking-detail.html", b2c_page("My Bookings — cab detail", mybk))

# ================================================================== 09 CUSTOMER CANCEL MODAL
cancel_modal = f'''<div class="b-ov"><div class="b-modal">
  <div class="mh"><span class="vt-ic" style="width:40px;height:40px">{ic("x")}</span><div><h3>Cancel this cab?</h3><div style="font-size:12px;color:var(--muted)">JPW-CAB-270105-0218 · Hyderabad → Vijayawada · 08 Jan, 06:00 AM</div></div><span class="x">{ic("x")}</span></div>
  <div class="mb">
    <div class="pill-note ok" style="margin-top:0">{ic("check")}You are within the free-cancellation window (ends 12:00 AM, 08 Jan).</div>
    <div class="eyebrow" style="margin:16px 0 8px">Reason for cancelling</div>
    <div class="rad on"><i></i><div><b>My plans changed</b></div></div>
    <div class="rad"><i></i><div><b>I booked another cab</b></div></div>
    <div class="rad"><i></i><div><b>Fare or timing issue</b></div></div>
    <div class="rad"><i></i><div><b>Other</b><small>Tell us more (optional)</small></div></div>
    <div class="eyebrow" style="margin:16px 0 6px">Refund summary</div>
    <div class="kv"><span>Amount paid</span><b>₹ 3,290</b></div><div class="kv"><span>Cancellation charge</span><b>₹ 0</b></div>
    <div class="kv"><span><b style="color:var(--ink)">Refund to UPI</b></span><b style="color:var(--ok)">₹ 3,290</b></div>
    <div style="font-size:11.5px;color:var(--muted);margin-top:8px">Refunds reach your original payment method in 5–7 working days. After the free window: 25% charge up to 2 h before pickup, then no refund.</div>
  </div>
  <div class="mf"><span class="btn-line">Keep booking</span><span class="btn-gold" style="background:linear-gradient(135deg,#d9604a,#C2341D);color:#fff">Cancel booking</span></div>
</div></div>'''
add("09-customer-cancel.html", b2c_page("Cancel booking", mybk.replace("</footer>", "</footer>" + cancel_modal, 1)))

# ================================================================== 10 MOBILE
def phone(p, c):
    return f'''<div style="text-align:center"><div style="width:410px;height:864px;border-radius:46px;background:#0b0f19;padding:10px;box-shadow:0 30px 60px rgba(0,0,0,.25)">
      <iframe src="{p}" style="width:390px;height:844px;border:0;border-radius:36px;background:#fff" scrolling="no"></iframe></div>
      <div style="margin-top:14px;font-weight:800;font-size:13px">{c}</div></div>'''
# phone-width pages
m_css = '<style>body{width:390px;overflow:hidden}.m-h{background:var(--navy);padding:14px 18px;display:flex;align-items:center;gap:10px;color:#fff}.m-h img{height:34px}.m-h .sp{margin-left:auto}.m-b{padding:16px}.m-f{background:#fff;border:1px solid var(--line);border-radius:14px;padding:11px 14px;margin-bottom:10px}.m-f small{font-size:9.5px;font-weight:800;letter-spacing:.13em;text-transform:uppercase;color:var(--muted);display:block}.m-f b{font-size:16px}.m-2{display:grid;grid-template-columns:1fr 1fr;gap:10px}.m-cab{background:#fff;border:1px solid var(--line);border-radius:14px;padding:12px;margin-bottom:10px;display:grid;grid-template-columns:96px 1fr;gap:12px;align-items:center}.m-cab b{font-size:14px}.m-cab .p{font-family:var(--serif);font-size:21px}.m-cab small{color:var(--muted);font-size:11px;display:block}.m-bar{position:fixed;left:0;right:0;bottom:0;background:#fff;border-top:1px solid var(--line);padding:12px 16px;display:flex;align-items:center;gap:10px}.m-bar .btn-gold{margin-left:auto;padding:13px 18px}</style>'
mh = f'<div class="m-h"><img src="{LOGO}"><span class="sp">{ic("user")}</span></div>'
m1 = f'''{m_css}{mh}<div style="background:linear-gradient(120deg,#0A1120,#16223a);color:#fff;padding:18px 16px 70px"><div class="eyebrow light">Cabs</div><div class="serif" style="font-size:30px">Where to?</div></div>
<div class="m-b" style="margin-top:-60px"><div style="background:#fff;border-radius:18px;padding:14px;box-shadow:var(--sh-pop)">
<div class="trip-types" style="flex-wrap:nowrap;overflow:hidden;margin-bottom:12px"><span class="on">{ic("oneway")}One-Way</span><span>{ic("repeat")}Round</span><span>{ic("plane")}Airport</span></div>
<div class="m-f"><small>Pickup city</small><b>Hyderabad</b></div><div class="m-f"><small>Drop city</small><b>Vijayawada</b></div>
<div class="m-2"><div class="m-f"><small>Date</small><b>08 Jan</b></div><div class="m-f"><small>Time</small><b>06:00 AM</b></div></div>
<span class="cs-go" style="padding:15px;margin-top:4px">{ic("search")} Search cabs</span></div>
<div class="eyebrow" style="margin:20px 0 10px">Popular routes</div>
<div class="route" style="margin-bottom:10px"><div class="rimg" style="height:110px;background-image:url('{dimg("tirupati")}')"></div><div class="rb"><b>Hyderabad → Tirupati</b><div class="rf"><span>Sedan from</span><span class="pr">₹ 7,450</span></div></div></div></div>'''
m2 = f'''{m_css}{mh}<div style="background:var(--navy);color:#fff;padding:10px 16px 14px;font-size:12px"><b style="font-size:14px">Hyderabad → Vijayawada</b><br>Thu 08 Jan · 06:00 AM · One-Way <span style="float:right;color:var(--gold-text);font-weight:800">EDIT</span></div>
<div class="m-b"><div class="sort" style="overflow:hidden;flex-wrap:nowrap"><span class="s on">{ic("filter")} Filters</span><span class="s">Price ↑</span><span class="s">Sedan</span><span class="s">SUV</span></div>
{"".join(f'<div class="m-cab"><div class="cab-img" style="height:70px">{car(c[0],86)}</div><div><b>{c[1]}</b> <span class="rate">{star()} {c[8]}</span><small>{c[3]} · {c[4]} seats · {c[5]} bags · AC</small><div style="display:flex;align-items:center;justify-content:space-between;margin-top:6px"><span class="p">₹ {c[9]}</span><span class="btn-gold" style="padding:8px 12px;font-size:10.5px">Select</span></div></div></div>' for c in CABS)}</div>'''
m3 = f'''{m_css}{mh}<div class="m-b"><div class="serif" style="font-size:26px;margin-bottom:10px">Review your cab</div>
<div class="card-w"><div class="cb2" style="padding:14px"><b>Hyderabad → Vijayawada</b><div style="font-size:12px;color:var(--muted)">Thu 08 Jan · 06:00 AM · Sedan (Dzire or similar)</div><div class="pill-note ok" style="font-size:11.5px">{ic("check")}Free cancellation till 6 h before</div></div></div>
<div class="m-f"><small>Pickup address *</small><b style="font-size:13px">Plot 42, Road No. 12, Banjara Hills</b></div>
<div class="m-f"><small>Full name *</small><b style="font-size:13px">Ravi Kumar</b></div><div class="m-f"><small>Mobile *</small><b style="font-size:13px">+91 98480 12345</b></div>
<div class="m-f"><small>Email *</small><b style="font-size:13px">ravi.kumar@example.com</b></div>
<div class="rad on"><i></i><div><b>Pay after confirmation</b><small>We send a payment link</small></div></div></div>
<div class="m-bar"><div><small style="font-size:10px;color:var(--muted);display:block">Total</small><b class="serif" style="font-size:22px">₹ 3,290</b></div><span class="btn-gold">Submit request</span></div>'''
add("m1.html", b2c_page("m1", m1)); add("m2.html", b2c_page("m2", m2)); add("m3.html", b2c_page("m3", m3))
mobile = f'''<div style="background:#E9E3D8;padding:40px 30px 50px"><div style="text-align:center;margin-bottom:26px"><div class="eyebrow">Responsive check · 390 × 844</div><h2 class="serif" style="font-size:34px;margin:6px 0 0">Cab booking on mobile</h2></div>
<div style="display:flex;gap:34px;justify-content:center">{phone("m1.html","Search")}{phone("m2.html","Results — compare cabs")}{phone("m3.html","Review — sticky total &amp; submit")}</div></div>'''
add("10-mobile.html", b2c_page("Mobile", mobile))

# ================================================================== ADMIN SHELL
NAV = [
  ("B2C Overview", [("x","dash","B2C Dashboard",None)]),
  ("Customer Management", [("x","users","Customers",None),("x","doc","Bookings",None),("x","refund","Cancellations &amp; Refunds",None),("x","star","Reviews &amp; Ratings",None)]),
  ("Cab Management", [("cab-dash","dash","Cab Dashboard",None),("cab-bk","car","Cab Bookings","9"),("cab-drv","steer","Drivers",None),
      ("cab-veh","id","Vehicles",None),("cab-sup","supplier","Cab Suppliers",None),("cab-price","rupee","Cab Pricing",None)]),
  ("Visa Management", [("x","passport","Visa Enquiries",None)]),
  ("Support", [("x","chat","Live Support","2"),("x","mail","Communication",None)]),
  ("Payments &amp; Finance", [("x","card","Customer Payments",None),("x","recon","Payment Reconciliation",None)]),
  ("Reports &amp; Analytics", [("x","report","Reports",None),("x","bars","Analytics",None)]),
]
def sidebar(active):
    o = ['<nav class="sidebar">','<div class="brand"><div class="brand-logo">JW</div><div class="brand-name">JackpotsWorld<small>Tours &amp; Travels</small></div><span class="brand-badge">Admin</span></div>',
         f'<div class="nav-mode"><button class="nav-mode-toggle">{aic("users")}<span>B2C Management</span>{aic("chev","icon chev")}</button></div>']
    for label, items in NAV:
        lab = label + (' <span style="background:#C9482F;color:#fff;border-radius:999px;padding:1px 6px;font-size:8.5px;margin-left:4px">NEW</span>' if label.startswith("Cab") else '')
        o.append(f'<div class="nav-group-label">{lab}</div>')
        for sid, i, text, b in items:
            cls = "nav-item active" if sid == active else "nav-item"
            bb = f'<span class="nav-badge">{b}</span>' if b else ''
            o.append(f'<a class="{cls}">{aic(i)}<span>{text}</span>{bb}</a>')
    o.append(f'<div class="nav-spacer"></div><div class="nav-group-label">Account</div><a class="nav-item">{aic("user")}<span>Profile</span></a><a class="nav-item logout">{aic("logout")}<span>Sign Out</span></a></nav>')
    return "\n".join(o)
def topbar(title, crumb, right=""):
    return f'''<div class="topbar"><div><div class="crumb">{crumb}</div><h1>{title}</h1></div>
  <div class="topbar-right">{right}<span class="pill-ctl">{aic("cal")} 5 Jan 2027</span><span class="icon-btn">{aic("bell")}<span class="dot"></span></span>
  <span class="admin-chip"><span class="admin-avatar">AN</span><span><span class="admin-chip-name">Anita Nair</span><br><span class="admin-chip-role">Cab Desk Admin</span></span></span></div></div>'''

EXTRA_CSS = """
.badge.req{background:var(--info-bg);color:var(--info-ink)}
.badge.conf{background:var(--indigo-bg);color:var(--indigo)}
.badge.asg{background:var(--teal-bg);color:var(--teal)}
.badge.trip{background:var(--accent-soft);color:var(--accent-ink)}
.badge.done{background:var(--success-bg);color:var(--success-ink)}
.badge.can{background:var(--danger-bg);color:var(--danger-ink)}
.badge.ns{background:var(--warning-bg);color:var(--warning-ink)}
.badge.grey{background:var(--surface-3);color:var(--muted)}
.kpis.k6{grid-template-columns:repeat(6,1fr);gap:12px}.kpis.k6 .kpi{padding:14px}.kpis.k6 .kpi-val{font-size:24px}
.cards.c2{grid-template-columns:1.6fr 1fr}
.sidebar{height:auto!important;min-height:100vh;position:relative!important;align-self:stretch}
body{position:relative}.overlay{position:absolute!important}.drawer{position:absolute!important}
.drawer{top:0;right:0;bottom:0;width:540px;background:var(--surface);box-shadow:-20px 0 60px rgba(11,16,32,.25);z-index:60;display:flex;flex-direction:column}
.drawer .modal-body{overflow:auto;flex:1}
.d-layout{display:grid;grid-template-columns:1fr 360px;gap:20px;align-items:start}
.sec-panel{background:var(--surface);border:1px solid var(--border);border-radius:var(--r-lg);box-shadow:var(--shadow-card);margin-bottom:16px;overflow:hidden}
.sec-panel .sh{display:flex;align-items:center;gap:10px;padding:13px 18px;border-bottom:1px solid var(--border);background:var(--surface-2)}
.sec-panel .sh h3{margin:0;font-size:14px;font-weight:800}.sec-panel .sh .r{margin-left:auto;display:flex;gap:6px}
.sec-panel .sb{padding:16px 18px}
.detail-grid.g4{grid-template-columns:repeat(4,1fr);margin-bottom:0}
.detail-grid.g3{grid-template-columns:repeat(3,1fr);margin-bottom:0}
.pipe{display:flex;flex-direction:column;gap:2px;margin-bottom:12px}
.pipe .p{display:flex;align-items:center;gap:10px;padding:7px 10px;border-radius:10px;font-size:12.5px;font-weight:600;color:var(--muted)}
.pipe .p i{width:18px;height:18px;border-radius:50%;border:2px solid var(--border-strong);flex:0 0 auto;font-style:normal;display:flex;align-items:center;justify-content:center;font-size:10px;color:#fff}
.pipe .p.done{color:var(--text-2)}.pipe .p.done i{background:var(--success);border-color:var(--success)}
.pipe .p.cur{background:var(--warning-bg);color:var(--warning-ink);font-weight:800}.pipe .p.cur i{border-color:var(--warning);background:var(--warning)}
.hist{position:relative;padding-left:20px}
.hist::before{content:"";position:absolute;left:6px;top:4px;bottom:4px;width:2px;background:var(--border)}
.hist .h{position:relative;padding-bottom:12px;font-size:12.3px;color:var(--text-2)}
.hist .h::before{content:"";position:absolute;left:-19px;top:4px;width:10px;height:10px;border-radius:50%;background:var(--surface);border:2px solid var(--violet-400)}
.hist .h b{color:var(--text)}.hist .h small{display:block;color:var(--muted);font-size:11px}
.status-card{background:var(--surface);border:1px solid var(--border);border-radius:var(--r-lg);box-shadow:var(--shadow-card);padding:18px;margin-bottom:16px}
.status-card h3{margin:0 0 12px;font-size:14px;font-weight:800}
.notebox{border:1px solid var(--border);border-radius:var(--r-md);padding:11px 13px;margin-bottom:10px;background:var(--surface-2);font-size:12.5px;color:var(--text-2)}
.notebox .who{font-size:11px;color:var(--muted);font-weight:700;margin-bottom:4px}
.notebox.internal{border-left:3px solid var(--violet-400)}.notebox.customer{border-left:3px solid var(--warning)}
textarea.na{width:100%;min-height:70px;border:1px solid var(--border-strong);border-radius:var(--r-md);padding:10px 12px;font-family:inherit;font-size:12.5px;resize:none}
.asg{display:flex;align-items:center;gap:12px;border:1px solid var(--border);border-radius:var(--r-md);padding:12px 14px;background:var(--surface-2)}
.asg .av{width:42px;height:42px;border-radius:50%;background:var(--accent-soft);color:var(--accent-ink);display:flex;align-items:center;justify-content:center;font-weight:800}
.asg b{font-size:13.5px;display:block}.asg small{color:var(--muted);font-size:11.5px}
.plate{display:inline-block;border:1.5px solid var(--text);border-radius:5px;padding:1px 7px;font-weight:800;letter-spacing:.06em;font-size:11px;background:#fff}
.pick{display:grid;grid-template-columns:auto 1fr auto auto;gap:12px;align-items:center;border:1.5px solid var(--border);border-radius:12px;padding:10px 12px;margin-bottom:8px}
.pick.on{border-color:var(--accent);background:var(--accent-soft)}
.pick.off{opacity:.55}
.pick .rd{width:16px;height:16px;border-radius:50%;border:2px solid var(--border-strong)}
.pick.on .rd{border:5px solid var(--accent)}
.pick b{font-size:13px;display:block}.pick small{font-size:11px;color:var(--muted)}
.disp{display:grid;grid-template-columns:110px 1fr;gap:0;font-size:12px}
.disp .tm{color:var(--muted);font-weight:700;padding:10px 0;border-bottom:1px solid var(--border)}
.disp .ev{padding:8px 0;border-bottom:1px solid var(--border);display:flex;gap:10px;align-items:center}
.disp .ev b{color:var(--text)}
.exp{color:var(--danger-ink);font-weight:800}.soon{color:var(--warning-ink);font-weight:800}
.rate-tbl td input{width:80px;padding:6px 8px;border:1px solid var(--border-strong);border-radius:8px;font-family:inherit;font-size:12px;font-weight:700}
.tmpl{border:1.5px solid var(--border);border-radius:10px;padding:9px 12px;font-size:12px;font-weight:700;margin-bottom:6px}
.tmpl.on{border-color:var(--accent);background:var(--accent-soft);color:var(--accent-ink)}
.msg-prev{background:#E7F7EC;border-radius:12px 12px 12px 2px;padding:12px 14px;font-size:12.5px;line-height:1.55;color:#1d3b2a;max-width:92%}
.chatlog .m{font-size:12px;padding:8px 12px;border-radius:12px;margin-bottom:8px;max-width:85%}
.chatlog .m.out{background:var(--accent-soft);margin-left:auto}.chatlog .m.in{background:var(--surface-3)}
.chatlog .m small{display:block;color:var(--muted);font-size:10px;margin-top:3px}
"""
def admin_page(active, title, crumb, content, overlay="", h=1150, right=""):
    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=1440">
<title>{title} — Cab Admin Mockup</title>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<style>{ADMIN_CSS}{EXTRA_CSS}body{{min-height:{h}px}}.ic{{width:18px;height:18px;stroke:currentColor;stroke-width:2;fill:none;stroke-linecap:round;stroke-linejoin:round}}</style>
</head><body><div class="layout">{sidebar(active)}<div class="main">{topbar(title, crumb, right)}<div class="content">{content}</div></div></div>{overlay}</body></html>'''
def btn(t, cls="btn-ghost", i=None, sm=False): return f'<span class="btn {cls}{" btn-sm" if sm else ""}">{aic(i) if i else ""}{t}</span>'
def badge(t, c): return f'<span class="badge {c}"><span class="b-dot"></span>{t}</span>'
STATUS = {"Requested":"req","Confirmed":"conf","Driver Assigned":"asg","On Trip":"trip","Completed":"done","Cancelled":"can","No Show":"ns"}
def st(s): return badge(s, STATUS[s])
def table(heads, rows):
    th = "".join(f'<th class="{c}">{h}</th>' for h,c in heads)
    tb = "".join("<tr>"+"".join(f'<td class="{c}">{v}</td>' for v,c in r)+"</tr>" for r in rows)
    return f'<div class="table-wrap"><table><thead><tr>{th}</tr></thead><tbody>{tb}</tbody></table></div>'
def kpi(i, tone, label, val, delta=None):
    d = f'<span class="kpi-delta {delta[0]}">{delta[1]}</span>' if delta else ''
    return f'<div class="kpi"><span class="kpi-ic {tone}">{aic(i)}</span><span class="kpi-label">{label}</span><span class="kpi-val">{val}</span>{d}</div>'
def info(lbl, v): return f'<div class="info-item"><label>{lbl}</label><div class="v">{v}</div></div>'
def secp(t, body, r=""): return f'<div class="sec-panel"><div class="sh"><h3>{t}</h3><span class="r">{r}</span></div><div class="sb">{body}</div></div>'

BK = [  # ref, customer, phone, type, route, pickup, cab, driver/vehicle or None, amount, pay, status
 ("JPW-CAB-270105-0221","Meena Joshi","+91 99490 22118","One-Way","Hyderabad → Srisailam","06 Jan · 05:30 AM","SUV",None,"₹ 5,240","Pay later","Requested"),
 ("JPW-CAB-270105-0219","Arjun Patel","+91 98660 77120","Airport","RGIA → Gachibowli","05 Jan · 11:50 PM","Sedan",None,"₹ 1,099","Paid","Confirmed"),
 ("JPW-CAB-270105-0218","Ravi Kumar","+91 98480 12345","One-Way","Hyderabad → Vijayawada","08 Jan · 06:00 AM","Sedan",("Srinivas Rao","TS 09 EX 4521"),"₹ 3,290","Paid","Driver Assigned"),
 ("JPW-CAB-270104-0211","Farhan Ali","+91 90100 55432","Round Trip","Hyderabad ⇄ Tirupati","05 Jan · 04:00 AM","SUV",("Mahesh Goud","TS 08 UB 7710"),"₹ 14,980","Advance 25%","On Trip"),
 ("JPW-CAB-270104-0207","Sushma Reddy","+91 97040 33901","Hourly","Hyderabad · 8 h / 80 km","05 Jan · 09:00 AM","Sedan",("Imran Khan","TS 07 FK 2208"),"₹ 2,199","Paid","On Trip"),
 ("JPW-CAB-270103-0198","Kiran Varma","+91 99121 44120","One-Way","Hyderabad → Bengaluru","04 Jan · 07:00 AM","Premium SUV",("Venkat Naidu","TS 09 FA 1190"),"₹ 11,240","Paid","Completed"),
 ("JPW-CAB-270103-0195","Deepa Menon","+91 98850 20017","Airport","Ameerpet → RGIA","04 Jan · 03:30 AM","Sedan",("Rafiq Shaik","TS 10 EC 6612"),"₹ 949","Paid","Completed"),
 ("JPW-CAB-270102-0188","Naveen Chary","+91 96520 11873","One-Way","Hyderabad → Warangal","03 Jan · 08:00 AM","Hatchback",None,"₹ 2,450","Refunded","Cancelled"),
 ("JPW-CAB-270102-0184","Pooja Sinha","+91 90300 88721","Airport","RGIA → Kondapur","02 Jan · 02:10 AM","Sedan",("Ramesh B.","TS 07 UC 3390"),"₹ 1,099","Paid","No Show"),
]
def drvcell(d):
    return f'<strong>{d[0]}</strong><span class="cell-sub"><span class="plate">{d[1]}</span></span>' if d else btn("Assign","btn-primary","steer",True)

# ================================================================== 11 CAB DASHBOARD
needs = table([("Booking",""),("Customer",""),("Pickup",""),("Issue",""),("","num")],[
  [("<strong>…0221</strong>",""),("<strong>Meena Joshi</strong><span class='cell-sub'>Hyderabad → Srisailam · SUV</span>",""),("06 Jan · 05:30 AM",""),(badge("New request — confirm","req"),""),(btn("Open","btn-soft",None,True),"num")],
  [("<strong>…0219</strong>",""),("<strong>Arjun Patel</strong><span class='cell-sub'>RGIA → Gachibowli · Sedan</span>",""),("Today · 11:50 PM",""),(badge("No driver — pickup in 6 h","ns"),""),(btn("Assign","btn-primary",None,True),"num")],
  [("<strong>…0214</strong>",""),("<strong>Lalitha Rao</strong><span class='cell-sub'>Kukatpally → Yadadri · Sedan</span>",""),("06 Jan · 07:00 AM",""),(badge("Customer asked to change time","conf"),""),(btn("Open","btn-soft",None,True),"num")],
  [("<strong>…0202</strong>",""),("<strong>Harsha V.</strong><span class='cell-sub'>Refund pending · ₹ 2,450</span>",""),("—",""),(badge("Refund to process","can"),""),(btn("Open","btn-soft",None,True),"num")]])
disp = "".join(f'<div class="tm">{t}</div><div class="ev">{st(s)}<span><b>{c}</b> · {r}</span><span style="margin-left:auto;color:var(--muted)">{d}</span></div>' for t,s,c,r,d in [
  ("04:00 AM","On Trip","Farhan Ali","Hyderabad ⇄ Tirupati","Mahesh Goud · near Kurnool"),("09:00 AM","On Trip","Sushma Reddy","8 h city rental","Imran Khan · Golconda"),
  ("02:30 PM","Driver Assigned","Ajay Kumar","Banjara Hills → RGIA","Rafiq Shaik"),("06:00 PM","Confirmed","Neha Gupta","Secunderabad → Warangal","Not assigned yet"),
  ("11:50 PM","Confirmed","Arjun Patel","RGIA → Gachibowli","Not assigned yet")])
bars = [("Outstation One-Way",46),("Airport Transfer",38),("Round Trip",17),("Hourly Rental",11)]
bar_html = "".join(f'<div style="display:flex;align-items:center;gap:12px;padding:7px 0;font-size:12.5px"><span style="width:150px;font-weight:600">{n}</span><span style="flex:1;height:10px;border-radius:6px;background:var(--surface-3);overflow:hidden"><span style="display:block;height:100%;width:{v/46*100:.0f}%;background:linear-gradient(90deg,var(--violet-400),var(--violet-600));border-radius:6px"></span></span><b style="width:30px;text-align:right">{v}</b></div>' for n,v in bars)
sup = table([("Supplier",""),("Trips","num"),("On-time","num"),("Rating","num")],[[(f"<strong>{a}</strong>",""),(str(b),"num"),(c,"num"),(d,"num")] for a,b,c,d in [("Deccan Cabs Pvt Ltd",48,"97%","4.7"),("Charminar Travels",31,"92%","4.5"),("Sai Ram Tours",22,"88%","4.2"),("Own fleet",11,"99%","4.8")]])
dash = f'''<div class="kpis k6">
  {kpi("car","indigo","Trips today","14",("up","5 on trip now"))}
  {kpi("bell","blue","New requests","6",("up","2 in last hour"))}
  {kpi("steer","amber","Need a driver","3",("down","1 within 6 h"))}
  {kpi("check","green","Completed (Jan)","38")}
  {kpi("x","red","Cancelled (Jan)","4",("down","2 by customer"))}
  {kpi("rupee","teal","Revenue (Jan)","₹ 1.86 L",("up","▲ 22% vs Dec"))}
</div>
<div class="cards c2">
  <div class="card"><div class="card-head"><span class="card-ic amber">{aic("alert")}</span><h3>Needs action</h3><span class="card-link">All bookings →</span></div>{needs}</div>
  <div class="card"><div class="card-head"><span class="card-ic indigo">{aic("bars")}</span><h3>Bookings by trip type</h3><span class="card-link">This month</span></div>{bar_html}</div>
</div>
<div class="cards c2" style="margin-top:16px">
  <div class="card"><div class="card-head"><span class="card-ic blue">{aic("clock")}</span><h3>Today's dispatch board</h3><span class="card-link">Mon, 5 Jan</span></div><div class="disp">{disp}</div></div>
  <div class="card"><div class="card-head"><span class="card-ic teal">{aic("supplier")}</span><h3>Supplier performance</h3><span class="card-link">Last 30 days</span></div>{sup}</div>
</div>'''
add("11-admin-cab-dashboard.html", admin_page("cab-dash","Cab Dashboard","B2C Management › Cab Management", dash, h=1100, right=f'<span class="pill-ctl">{aic("filter")} Today</span>'))

# ================================================================== 12 CAB BOOKINGS LIST
rows = [[(f'<strong style="white-space:nowrap">{b[0]}</strong>',""),(f'<strong style="white-space:nowrap">{b[1]}</strong><span class="cell-sub" style="white-space:nowrap">{b[2]}</span>',""),(f'{badge(b[3],"grey")}<span class="cell-sub" style="margin-top:4px;white-space:nowrap"><b style="color:var(--text)">{b[4]}</b> · {b[6]}</span>',""),(f'<span style="white-space:nowrap">{b[5]}</span>',""),
         (drvcell(b[7]) if b[10] not in ("Cancelled",) else "—",""),(f'<strong style="white-space:nowrap">{b[8]}</strong><span class="cell-sub">{b[9]}</span>',""),(st(b[10]),""),
         (f'<div class="row-actions">{btn("View","btn-soft","eye",True)}</div>',"num")] for b in BK]
tabs = '<div class="ops-tabs">' + "".join(f'<span class="ops-tab {"active" if i==0 else ""}">{t}<span class="cnt">{c}</span></span>' for i,(t,c) in enumerate([("All",112),("Requested",6),("Confirmed",9),("Driver Assigned",7),("On Trip",2),("Completed",80),("Cancelled",6),("No Show",2)])) + '</div>'
bkl = f'''<div class="panel">
  <div class="panel-head"><h2>Cab bookings</h2><span class="panel-sub">Requests from the website, app and phone bookings</span><span class="spacer"></span>{btn("Export CSV","btn-ghost","download")}{btn("New phone booking","btn-primary","plus")}</div>
  {tabs}
  <div class="filter-bar" style="margin-top:14px">
    <input type="text" placeholder="Search booking ID, customer, mobile or car number">
    <select class="status-select"><option>All trip types</option></select><select class="status-select"><option>All cab types</option></select>
    <select class="status-select"><option>All suppliers</option></select><span class="pill-ctl">{aic("cal")} Pickup: 1 – 10 Jan</span>
    <span class="pill-ctl">{aic("steer")} Unassigned only</span><span style="margin-left:auto;font-size:12px;font-weight:700;color:var(--accent-ink)">Clear filters</span></div>
  {table([("Booking ID",""),("Customer",""),("Trip · route · cab",""),("Pickup",""),("Driver / vehicle",""),("Amount",""),("Status",""),("","num")], rows)}
  <div class="pagination"><span class="pg-info">Showing 1–9 of 112 bookings</span><span class="pg">‹</span><span class="pg active">1</span><span class="pg">2</span><span class="pg">3</span><span class="pg">…</span><span class="pg">13</span><span class="pg">›</span></div>
</div>'''
add("12-admin-cab-bookings.html", admin_page("cab-bk","Cab Bookings","B2C Management › Cab Management", bkl, h=1000))

# ================================================================== 13 BOOKING DETAIL
pipe = "".join(f'<div class="p {s}"><i>{"✓" if s=="done" else ""}</i>{t}</div>' for t,s in [("Requested","done"),("Confirmed","done"),("Driver Assigned","cur"),("On Trip",""),("Completed","")])
detail = f'''<div style="display:flex;align-items:center;gap:12px;margin-bottom:16px"><span style="font-size:20px;font-weight:800;white-space:nowrap">JPW-CAB-270105-0218</span>{st("Driver Assigned")}{badge("Paid · UPI","done")}
  <span class="spacer" style="flex:1"></span>{btn("Message customer","btn-ghost","chat")}{btn("Edit booking","btn-ghost","edit")}{btn("Cancel booking","btn-danger","x")}{btn("Update status","btn-primary","refund")}</div>
<div class="d-layout"><div>
  {secp("Trip details", f'<div class="detail-grid g4">{info("Trip type","Outstation One-Way")}{info("Route","Hyderabad → Vijayawada")}{info("Pickup","Thu 08 Jan 2027 · 06:00 AM")}{info("Est. distance","~275 km (290 km billed)")}{info("Pickup address","Plot 42, Road No. 12, Banjara Hills")}{info("Drop address","Hotel Fortune Murali Park, Vijayawada")}{info("Cab requested","Sedan · Dzire or similar")}{info("Travellers / bags","3 adults · 3 bags")}</div><div class="note-box" style="margin-top:12px">{aic("info")}<span>Customer request: “Stop for breakfast at Suryapet around 8 AM.”</span></div>', btn("Edit","btn-ghost","edit",True))}
  {secp("Customer", f'<div class="detail-grid g4">{info("Name","Ravi Kumar")}{info("Mobile","+91 98480 12345")}{info("Email","ravi.kumar@example.com")}{info("Source","Website · logged in")}</div>')}
  {secp("Driver &amp; vehicle", f'<div class="asg"><span class="av">SR</span><div><b>Srinivas Rao <span style="font-weight:600;color:var(--muted);font-size:11.5px">· ★ 4.8 · +91 98490 55120</span></b><small>Swift Dzire · White · CNG · <span class="plate">TS 09 EX 4521</span> · Supplier: Deccan Cabs Pvt Ltd</small></div><span class="spacer" style="flex:1"></span>{btn("Change","btn-ghost","repeat",True)}</div><div style="font-size:11.5px;color:var(--muted);margin-top:10px">{aic("check")} Details sent to customer by SMS + WhatsApp at 4:00 AM, 08 Jan · Pickup OTP 4719</div>', badge("Assigned 08 Jan 4:00 AM","asg"))}
  {secp("Fare &amp; payment", f'<div class="detail-grid g3">{info("Customer fare","₹ 3,290 (incl. GST)")}{info("Supplier cost","₹ 2,900")}{info("Margin","₹ 390 · 11.9%")}{info("Payment","Paid in full · UPI · 05 Jan 4:40 PM")}{info("Coupon","JPWCAB300 (− ₹ 300)")}{info("Extras on trip","None yet")}</div>', btn("Add extra charge","btn-ghost","plus",True))}
</div>
<div>
  <div class="status-card"><h3>Booking status</h3><div class="pipe">{pipe}</div>{btn("Mark trip started","btn-primary","car")}</div>
  <div class="status-card"><h3>Internal notes</h3>
    <div class="notebox internal"><div class="who">Anita N. · 05 Jan 4:31 PM</div>Fare confirmed with Deccan Cabs at ₹ 2,900. Driver to be assigned night before.</div>
    <textarea class="na" placeholder="Add a note for the team (not visible to customer)"></textarea></div>
  <div class="status-card"><h3>History</h3><div class="hist">
    <div class="h"><b>Driver assigned</b> — Srinivas Rao, TS 09 EX 4521<small>08 Jan, 4:00 AM · Anita N.</small></div>
    <div class="h"><b>Payment received</b> ₹ 3,290 via UPI<small>05 Jan, 4:40 PM · system</small></div>
    <div class="h"><b>Confirmed</b> — payment link sent<small>05 Jan, 4:31 PM · Anita N.</small></div>
    <div class="h"><b>Requested</b> on website<small>05 Jan, 4:12 PM · customer</small></div></div></div>
</div></div>'''
add("13-admin-booking-detail.html", admin_page("cab-bk","Booking Detail","Cab Management › Cab Bookings", detail, h=1180))

# ================================================================== 14 ASSIGN DRIVER & VEHICLE
assign = f'''<div class="overlay"><div class="modal lg">
  <div class="modal-head"><span class="card-ic teal">{aic("steer")}</span><div><h3>Assign driver &amp; vehicle</h3><div class="panel-sub">JPW-CAB-270105-0219 · Arjun Patel · RGIA → Gachibowli · Today 11:50 PM · Sedan</div></div><span class="modal-close">×</span></div>
  <div class="modal-body">
    <div class="form-grid"><div class="field"><label>Supplier</label><select><option>Deccan Cabs Pvt Ltd (4 drivers free)</option></select></div>
      <div class="field"><label>Show</label><div class="pill-group"><span class="pill on">Free at pickup time</span><span class="pill">All drivers</span></div></div></div>
    <div class="section-title" style="margin-top:6px">Available drivers</div>
    <div class="pick on"><span class="rd"></span><div><b>Rafiq Shaik · ★ 4.7</b><small>Free from 9:30 PM · 6 km from RGIA · Telugu, Urdu, English</small></div><span class="plate">TS 10 EC 6612</span>{badge("Free","done")}</div>
    <div class="pick"><span class="rd"></span><div><b>Suresh Yadav · ★ 4.5</b><small>Free all evening · 18 km from RGIA</small></div><span class="plate">TS 09 UA 3307</span>{badge("Free","done")}</div>
    <div class="pick"><span class="rd"></span><div><b>Venkat Naidu · ★ 4.9</b><small>Returning from Bengaluru · free after 11:00 PM</small></div><span class="plate">TS 09 FA 1190</span>{badge("Tight","ns")}</div>
    <div class="pick off"><span class="rd"></span><div><b>Mahesh Goud · ★ 4.6</b><small>On trip to Tirupati until 06 Jan</small></div><span class="plate">TS 08 UB 7710</span>{badge("On trip","trip")}</div>
    <div class="form-grid" style="margin-top:12px">
      <div class="field"><label>Vehicle</label><select><option>TS 10 EC 6612 · Swift Dzire · White · CNG</option></select><span class="hint">Only Sedan-class vehicles of this supplier are listed.</span></div>
      <div class="field"><label>Supplier cost for this trip</label><input value="₹ 820"><span class="hint">Customer fare ₹ 1,099 · margin ₹ 279</span></div>
      <div class="field col-2"><label>Share details with customer</label><div class="pill-group"><span class="pill on">SMS</span><span class="pill on">WhatsApp</span><span class="pill on">Email</span><span class="pill">Send later (2 h before pickup)</span></div></div></div>
    <div class="note-box">{aic("info")}<span>Licence, permit and insurance are valid for this driver and vehicle. Drivers with expired documents are hidden.</span></div></div>
  <div class="modal-foot">{btn("Cancel")}{btn("Assign &amp; notify customer","btn-primary","check")}</div></div></div>'''
add("14-admin-assign-driver.html", admin_page("cab-bk","Cab Bookings","B2C Management › Cab Management", bkl, overlay=assign, h=1000))

# ================================================================== 15 UPDATE STATUS
opts = [("Requested","req","New from website / app"),("Confirmed","conf","Fare & availability OK"),("Driver Assigned","asg","Driver + car shared"),("On Trip","trip","Pickup OTP verified"),
        ("Completed","done","Trip closed, invoice sent"),("Cancelled","can","By customer or desk"),("No Show","ns","Customer not at pickup")]
status_modal = f'''<div class="overlay"><div class="modal md">
  <div class="modal-head"><span class="card-ic indigo">{aic("refund")}</span><div><h3>Update booking status</h3><div class="panel-sub">JPW-CAB-270104-0211 · Farhan Ali · Hyderabad ⇄ Tirupati</div></div><span class="modal-close">×</span></div>
  <div class="modal-body"><div class="section-title">Current: {st("On Trip")}</div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:16px">
    {"".join(f'<div style="border:1.5px solid {"var(--accent)" if n=="Completed" else "var(--border)"};background:{"var(--accent-soft)" if n=="Completed" else "var(--surface)"};border-radius:12px;padding:10px 12px;display:flex;flex-direction:column;gap:4px">{badge(n,c)}<span style="font-size:11px;color:var(--muted)">{d}</span></div>' for n,c,d in opts)}</div>
    <div class="section-title">Trip closing details</div>
    <div class="form-grid"><div class="field"><label>Start odometer</label><input value="48,210 km"></div><div class="field"><label>End odometer</label><input value="49,402 km"></div>
      <div class="field"><label>Extra km (beyond 1,150)</label><input value="42 km × ₹ 17 = ₹ 714"></div><div class="field"><label>Tolls / parking paid by driver</label><input value="₹ 0"></div>
      <div class="field col-2"><label>Note for history</label><input value="Trip completed. Extra 42 km collected online."></div></div>
    <div class="field"><label>Notify customer</label><div class="pill-group"><span class="pill on">Email invoice</span><span class="pill on">WhatsApp</span><span class="pill">Don't notify</span></div></div></div>
  <div class="modal-foot">{btn("Cancel")}{btn("Update status","btn-primary","check")}</div></div></div>'''
add("15-admin-update-status.html", admin_page("cab-bk","Booking Detail","Cab Management › Cab Bookings", detail, overlay=status_modal, h=1180))

# ================================================================== 16 CANCEL & REFUND
cancel_adm = f'''<div class="overlay"><div class="modal md">
  <div class="modal-head"><span class="card-ic red">{aic("x")}</span><div><h3>Cancel booking &amp; refund</h3><div class="panel-sub">JPW-CAB-270105-0218 · Ravi Kumar · pickup 08 Jan 06:00 AM (in 2 days)</div></div><span class="modal-close">×</span></div>
  <div class="modal-body">
    <div class="form-grid"><div class="field"><label>Cancelled by</label><div class="pill-group"><span class="pill on">Customer</span><span class="pill">Cab desk</span><span class="pill">Supplier / driver</span></div></div>
      <div class="field"><label>Reason</label><select><option>Customer's plans changed</option></select></div></div>
    <div class="section-title">Cancellation policy check</div>
    <div class="note-box">{aic("check")}<span>Cancelled <b>54 h</b> before pickup — inside the free window (6 h). Policy charge: <b>₹ 0</b>.</span></div>
    <div class="form-grid" style="margin-top:12px">
      <div class="field"><label>Amount paid</label><input value="₹ 3,290"></div><div class="field"><label>Cancellation charge</label><input value="₹ 0"><span class="hint">Override needs a reason</span></div>
      <div class="field"><label>Refund amount</label><input value="₹ 3,290" style="font-weight:800;color:var(--success-ink)"></div>
      <div class="field"><label>Refund to</label><select><option>Original payment · UPI</option></select></div>
      <div class="field col-2"><label>Supplier</label><div class="pill-group"><span class="pill on">Release driver &amp; notify Deccan Cabs</span><span class="pill">Supplier charge applies</span></div></div></div>
    <div class="field"><label>Notify customer</label><div class="pill-group"><span class="pill on">Email</span><span class="pill on">WhatsApp</span><span class="pill">SMS</span></div></div>
    <div class="note-box warn">{aic("alert")}<span>The refund is queued in <b>Cancellations &amp; Refunds</b> for finance approval; the booking is marked Cancelled straight away.</span></div></div>
  <div class="modal-foot">{btn("Keep booking")}{btn("Cancel &amp; start refund","btn-danger","x")}</div></div></div>'''
add("16-admin-cancel-refund.html", admin_page("cab-bk","Booking Detail","Cab Management › Cab Bookings", detail, overlay=cancel_adm, h=1180))

# ================================================================== 17 MESSAGE CUSTOMER
msg_drawer = f'''<div class="overlay" style="background:rgba(11,16,32,.35)"></div><div class="drawer">
  <div class="modal-head"><span class="card-ic blue">{aic("chat")}</span><div><h3>Message customer</h3><div class="panel-sub">Ravi Kumar · +91 98480 12345 · JPW-CAB-270105-0218</div></div><span class="modal-close">×</span></div>
  <div class="modal-body">
    <div class="section-title">Template</div>
    {"".join(f'<div class="tmpl{" on" if t=="Driver details" else ""}">{t}</div>' for t in ["Booking confirmed + payment link","Driver details","Driver running late","Change of vehicle","Trip cancelled","Custom message"])}
    <div class="field" style="margin-top:12px"><label>Send via</label><div class="pill-group"><span class="pill on">{aic("whatsapp")} WhatsApp</span><span class="pill on">SMS</span><span class="pill">Email</span></div></div>
    <div class="section-title">Preview</div>
    <div class="msg-prev">Hi Ravi, your JackPots cab for <b>Thu 08 Jan, 06:00 AM</b> is ready.<br>Driver: <b>Srinivas Rao</b> (+91 98490 55120)<br>Car: White Swift Dzire · <b>TS 09 EX 4521</b><br>Pickup OTP: <b>4719</b>. Have a safe trip! — JackPots World Tours &amp; Travels</div>
    <div class="section-title" style="margin-top:18px">Conversation</div>
    <div class="chatlog"><div class="m out">Your booking JPW-CAB-270105-0218 is confirmed. Pay securely: jpw.link/p/…<small>05 Jan 4:31 PM · WhatsApp · delivered</small></div>
      <div class="m in">Paid. Can the driver stop at Suryapet for breakfast?<small>05 Jan 4:44 PM</small></div>
      <div class="m out">Yes, noted for the driver 👍<small>05 Jan 4:50 PM · Anita N.</small></div></div></div>
  <div class="modal-foot">{btn("Save as note only")}{btn("Send message","btn-primary","send")}</div></div>'''
add("17-admin-message-customer.html", admin_page("cab-bk","Booking Detail","Cab Management › Cab Bookings", detail, overlay=msg_drawer, h=1180))

# ================================================================== 18 DRIVERS
DRV = [("Srinivas Rao","+91 98490 55120","Deccan Cabs","TS 09 EX 4521","4.8",412,"12 Mar 2029","On Trip" ,""),
       ("Rafiq Shaik","+91 99630 22814","Deccan Cabs","TS 10 EC 6612","4.7",288,"30 Jan 2027","Available","soon"),
       ("Mahesh Goud","+91 90590 44781","Charminar Travels","TS 08 UB 7710","4.6",196,"08 Aug 2028","On Trip",""),
       ("Imran Khan","+91 98852 11076","Own fleet","TS 07 FK 2208","4.9",530,"19 Nov 2030","On Trip",""),
       ("Venkat Naidu","+91 97011 63240","Sai Ram Tours","TS 09 FA 1190","4.9",344,"02 Jun 2028","Available",""),
       ("Suresh Yadav","+91 96660 30981","Deccan Cabs","TS 09 UA 3307","4.5",121,"21 Dec 2026","Blocked","exp"),
       ("Ramesh B.","+91 90145 77302","Charminar Travels","TS 07 UC 3390","4.3",88,"15 Apr 2029","Off duty","")]
dst = {"Available":"done","On Trip":"trip","Off duty":"grey","Blocked":"can"}
drows = [[(f'<strong>{d[0]}</strong><span class="cell-sub">{d[1]}</span>',""),(d[2],""),(f'<span class="plate">{d[3]}</span>',""),(f"★ {d[4]}","num"),(str(d[5]),"num"),
          (f'<span class="{d[8]}">{d[6]}{" · expired" if d[8]=="exp" else (" · 25 days" if d[8]=="soon" else "")}</span>',""),(badge(d[7],dst[d[7]]),""),
          (f'<div class="row-actions">{btn("View","btn-soft","eye",True)}{btn("","btn-ghost","edit",True)}</div>',"num")] for d in DRV]
drv_page = f'''<div class="mini-kpis" style="display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:16px">
  {kpi("steer","indigo","Total drivers","64")}{kpi("check","green","Available now","21")}{kpi("car","blue","On trip","9")}{kpi("alert","red","Documents expiring / expired","5")}</div>
<div class="panel"><div class="panel-head"><h2>Drivers</h2><span class="panel-sub">Own-fleet and supplier drivers</span><span class="spacer"></span>{btn("Export","btn-ghost","download")}{btn("Add driver","btn-primary","plus")}</div>
  <div class="filter-bar"><input type="text" placeholder="Search name, mobile or car number"><select class="status-select"><option>All suppliers</option></select><select class="status-select"><option>Any status</option></select><span class="pill-ctl">{aic("alert")} Licence expiring in 30 days</span></div>
  {table([("Driver",""),("Supplier",""),("Vehicle",""),("Rating","num"),("Trips","num"),("Licence valid till",""),("Status",""),("Actions","num")], drows)}</div>'''
drv_drawer = f'''<div class="overlay" style="background:rgba(11,16,32,.35)"></div><div class="drawer">
  <div class="modal-head"><span class="card-ic indigo">{aic("steer")}</span><div><h3>Add driver</h3><div class="panel-sub">Driver can only be assigned once documents are verified</div></div><span class="modal-close">×</span></div>
  <div class="modal-body"><div class="form-grid">
    <div class="field"><label>Full name</label><input value="Kalyan Reddy"></div><div class="field"><label>Mobile</label><input value="+91 98481 90233"></div>
    <div class="field"><label>Supplier</label><select><option>Deccan Cabs Pvt Ltd</option></select></div><div class="field"><label>Default vehicle</label><select><option>TS 09 UD 4410 · Ertiga</option></select></div>
    <div class="field"><label>Languages</label><input value="Telugu, Hindi"></div><div class="field"><label>Experience</label><input value="6 years"></div>
    <div class="field"><label>Driving licence no.</label><input value="TS09 2019 0045521"></div><div class="field"><label>Licence valid till</label><input value="14 Oct 2031"></div></div>
    <div class="section-title">Documents</div>
    {"".join(f'<div class="pick" style="grid-template-columns:auto 1fr auto"><span class="card-ic {c}" style="width:32px;height:32px">{aic("doc")}</span><div><b>{n}</b><small>{s}</small></div>{badge(b,bc)}</div>' for n,s,b,bc,c in [("Driving licence","DL_front_back.pdf · 1.2 MB","Verified","done","green"),("Police verification","PCC_2026.pdf · 640 KB","Verified","done","green"),("Aadhaar / ID proof","Not uploaded","Missing","ns","amber"),("Photo","kalyan.jpg · 210 KB","Verified","done","green")])}
    <div class="field" style="margin-top:10px"><label>Status</label><div class="pill-group"><span class="pill on">Active</span><span class="pill">Off duty</span><span class="pill">Blocked</span></div></div></div>
  <div class="modal-foot">{btn("Cancel")}{btn("Save driver","btn-primary","check")}</div></div>'''
add("18-admin-drivers.html", admin_page("cab-drv","Drivers","B2C Management › Cab Management", drv_page, overlay=drv_drawer, h=1000))

# ================================================================== 19 VEHICLES
VEH = [("TS 09 EX 4521","Swift Dzire","Sedan","CNG",4,"Deccan Cabs","10 Jun 2027","30 Mar 2028","On Trip",""),
       ("TS 08 UB 7710","Toyota Innova Crysta","Premium SUV","Diesel",7,"Charminar Travels","02 Feb 2027","18 Jan 2027","On Trip","soon"),
       ("TS 07 FK 2208","Honda City","Premium Sedan","Petrol",4,"Own fleet","22 Sep 2027","11 Nov 2027","On Trip",""),
       ("TS 10 EC 6612","Swift Dzire","Sedan","CNG",4,"Deccan Cabs","14 May 2027","05 Aug 2027","Available",""),
       ("TS 09 UD 4410","Maruti Ertiga","SUV","CNG",6,"Deccan Cabs","28 Dec 2026","12 Jul 2027","Off road","exp"),
       ("TS 09 TT 8812","Force Traveller 12-seat","Traveller","Diesel",12,"Sai Ram Tours","30 Apr 2027","19 Feb 2028","Available",""),
       ("TS 09 EV 0071","Tata Nexon EV","SUV","Electric",5,"Own fleet","15 Aug 2027","01 Oct 2028","Available","")]
vst = {"Available":"done","On Trip":"trip","Off road":"can"}
vrows = [[(f'<span class="plate">{v[0]}</span>',""),(f'<strong>{v[1]}</strong>',""),(v[2],""),(v[3],""),(str(v[4]),"num"),(v[5],""),
          (f'<span class="{"exp" if v[9]=="exp" else ""}">{v[6]}</span>',""),(f'<span class="{"soon" if v[9]=="soon" else ""}">{v[7]}</span>',""),(badge(v[8],vst[v[8]]),""),
          (f'<div class="row-actions">{btn("View","btn-soft","eye",True)}{btn("","btn-ghost","edit",True)}</div>',"num")] for v in VEH]
veh_page = f'''<div style="display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin-bottom:16px">
  {"".join(f'<div class="kpi" style="align-items:center;text-align:center"><div style="margin:0 auto">{car(k,110)}</div><span class="kpi-label">{n}</span><span class="kpi-val">{c}</span></div>' for k,n,c in [("hatch","Hatchback",8),("sedan","Sedan",29),("suv","SUV",18),("suv","Premium SUV",7),("van","Tempo Traveller",4)])}</div>
<div class="panel"><div class="panel-head"><h2>Vehicles</h2><span class="panel-sub">66 vehicles across 4 suppliers · document expiry tracked</span><span class="spacer"></span>{btn("Add vehicle","btn-primary","plus")}</div>
  <div class="filter-bar"><input type="text" placeholder="Search registration or model"><select class="status-select"><option>All categories</option></select><select class="status-select"><option>All fuel types</option></select><select class="status-select"><option>All suppliers</option></select><span class="pill-ctl">{aic("alert")} Documents expiring</span></div>
  {table([("Registration",""),("Model",""),("Category",""),("Fuel",""),("Seats","num"),("Supplier",""),("Insurance till",""),("Permit till",""),("Status",""),("Actions","num")], vrows)}
  <div class="note-box warn" style="margin-top:14px">{aic("alert")}<span><b>TS 09 UD 4410</b> insurance expired on 28 Dec 2026 — it is automatically hidden from driver assignment until renewed.</span></div></div>'''
add("19-admin-vehicles.html", admin_page("cab-veh","Vehicles","B2C Management › Cab Management", veh_page, h=1000))

# ================================================================== 20 SUPPLIERS
SUP = [("Deccan Cabs Pvt Ltd","Hyderabad, Vijayawada","Ravi Teja · +91 98480 00112",24,26,"Per trip (rate card)","4.7","Active"),
       ("Charminar Travels","Hyderabad","Asif Khan · +91 99490 31122",14,15,"Per km","4.5","Active"),
       ("Sai Ram Tours","Hyderabad, Tirupati","Sai Kumar · +91 90002 66710",11,12,"Commission 12%","4.2","Active"),
       ("Own fleet","Hyderabad","JackPots cab desk",9,11,"—","4.8","Active"),
       ("Godavari Cabs","Rajahmundry","P. Rao · +91 94400 12890",6,6,"Per trip","—","Pending KYC")]
srows = [[(f'<strong>{s[0]}</strong><span class="cell-sub">{s[2]}</span>',""),(s[1],""),(str(s[3]),"num"),(str(s[4]),"num"),(s[5],""),(f"★ {s[6]}" if s[6]!="—" else "—","num"),
          (badge(s[7],"done" if s[7]=="Active" else "ns"),""),(f'<div class="row-actions">{btn("View","btn-soft","eye",True)}{btn("","btn-ghost","edit",True)}</div>',"num")] for s in SUP]
sup_page = f'''<div class="panel"><div class="panel-head"><h2>Cab suppliers</h2><span class="panel-sub">Partner operators who provide cars and drivers</span><span class="spacer"></span>{btn("Add supplier","btn-primary","plus")}</div>
  {table([("Supplier",""),("Cities",""),("Vehicles","num"),("Drivers","num"),("Payout model",""),("Rating","num"),("Status",""),("Actions","num")], srows)}</div>'''
sup_drawer = f'''<div class="overlay" style="background:rgba(11,16,32,.35)"></div><div class="drawer">
  <div class="modal-head"><span class="card-ic teal">{aic("supplier")}</span><div><h3>Deccan Cabs Pvt Ltd</h3><div class="panel-sub">Supplier since Mar 2025 · 24 vehicles · 26 drivers</div></div><span class="modal-close">×</span></div>
  <div class="modal-body"><div class="ops-tabs" style="margin:-6px 0 14px"><span class="ops-tab active">Profile</span><span class="ops-tab">Rate card</span><span class="ops-tab">Fleet</span><span class="ops-tab">Payouts</span></div>
    <div class="form-grid"><div class="field"><label>Contact person</label><input value="Ravi Teja"></div><div class="field"><label>Phone</label><input value="+91 98480 00112"></div>
      <div class="field"><label>Email</label><input value="ops@deccancabs.example"></div><div class="field"><label>GSTIN</label><input value="36ABCDE1234F1Z5"></div>
      <div class="field col-2"><label>Service cities</label><input value="Hyderabad, Vijayawada, Warangal"></div>
      <div class="field"><label>Trip types</label><div class="pill-group"><span class="pill on">One-way</span><span class="pill on">Round trip</span><span class="pill on">Airport</span><span class="pill">Hourly</span></div></div>
      <div class="field"><label>Payout model</label><select><option>Per trip — supplier rate card</option></select></div></div>
    <div class="section-title">Rate card (supplier cost)</div>
    {table([("Category",""),("Per km","num"),("Driver/day","num"),("Airport flat","num")],[[(a,""),(b,"num"),(c,"num"),(d,"num")] for a,b,c,d in [("Sedan","₹ 10.5","₹ 300","₹ 780"),("SUV","₹ 14","₹ 350","₹ 1,050"),("Premium SUV","₹ 17","₹ 400","₹ 1,400")]])}
    <div class="section-title" style="margin-top:14px">Performance · last 30 days</div>
    <div class="detail-grid g3">{info("Trips","48")}{info("On-time pickups","97%")}{info("Complaints","1")}</div>
    <div class="field" style="margin-top:10px"><label>Status</label><div class="pill-group"><span class="pill on">Active</span><span class="pill">Paused</span><span class="pill">Blocked</span></div></div></div>
  <div class="modal-foot">{btn("Cancel")}{btn("Save supplier","btn-primary","check")}</div></div>'''
add("20-admin-suppliers.html", admin_page("cab-sup","Cab Suppliers","B2C Management › Cab Management", sup_page, overlay=sup_drawer, h=1000))

# ================================================================== 21 PRICING
def ri(v): return f'<input value="{v}">'
pr_rows = [[(f"<strong>{c}</strong>",""),(ri(a),""),(ri(b),""),(ri(d),""),(ri(e),""),(ri(f),""),(badge("Live","done"),"")] for c,a,b,d,e,f in [
  ("Hatchback","₹ 11","250 km","₹ 250","₹ 200","₹ 1.5"),("Sedan","₹ 12","250 km","₹ 300","₹ 250","₹ 2"),("SUV","₹ 17","250 km","₹ 350","₹ 300","₹ 2.5"),("Premium SUV","₹ 20","250 km","₹ 400","₹ 300","₹ 3"),("Tempo Traveller","₹ 26","300 km","₹ 500","₹ 400","₹ 4")]]
hr_rows = [[(f"<strong>{p}</strong>",""),(ri(a),""),(ri(b),""),(ri(c),""),(ri(d),"")] for p,a,b,c,d in [("4 hrs · 40 km","₹ 1,199","₹ 1,699","₹ 13/km","₹ 150/hr"),("8 hrs · 80 km","₹ 2,199","₹ 2,999","₹ 13/km","₹ 150/hr"),("12 hrs · 120 km","₹ 3,099","₹ 4,199","₹ 15/km","₹ 180/hr")]]
air_rows = [[(f"<strong>{z}</strong>",""),(ri(a),""),(ri(b),"")] for z,a,b in [("Zone A · Gachibowli, HITEC City","₹ 949","₹ 1,349"),("Zone B · Banjara Hills, Ameerpet","₹ 1,099","₹ 1,549"),("Zone C · Secunderabad, Uppal","₹ 1,299","₹ 1,799")]]
pricing = f'''<div class="ops-tabs" style="margin-bottom:16px"><span class="ops-tab active">Outstation (per km)</span><span class="ops-tab">Hourly packages</span><span class="ops-tab">Airport fixed fares</span><span class="ops-tab">Surcharges &amp; seasons</span><span class="ops-tab">Cancellation rules</span></div>
<div class="cards c2">
  <div class="card"><div class="card-head"><span class="card-ic indigo">{aic("rupee")}</span><h3>Outstation fare rules · Hyderabad</h3><span class="card-link">Change city ▾</span></div>
    <div class="rate-tbl">{table([("Cab category",""),("Rate / km",""),("Min km / day",""),("Driver / day",""),("Night charge",""),("Waiting / min",""),("","")], pr_rows)}</div>
    <div style="font-size:11.5px;color:var(--muted);margin-top:10px">One-way fare = max(route km, min km) × rate + driver allowance + tolls &amp; state tax + GST. Round trip bills the min km for every day.</div></div>
  <div class="card"><div class="card-head"><span class="card-ic teal">{aic("activity")}</span><h3>Fare preview</h3></div>
    <div class="form-grid"><div class="field"><label>Route</label><input value="Hyderabad → Vijayawada (275 km)"></div><div class="field"><label>Cab</label><select><option>Sedan</option></select></div></div>
    <div class="price-row" style="display:flex;justify-content:space-between;padding:6px 0;font-size:12.5px"><span>290 km × ₹ 12</span><b>₹ 3,480</b></div>
    <div class="price-row" style="display:flex;justify-content:space-between;padding:6px 0;font-size:12.5px"><span>Driver allowance</span><b>₹ 300</b></div>
    <div class="price-row" style="display:flex;justify-content:space-between;padding:6px 0;font-size:12.5px"><span>Tolls &amp; AP state tax</span><b>₹ 410</b></div>
    <div class="price-row" style="display:flex;justify-content:space-between;padding:6px 0;font-size:12.5px"><span>GST 5%</span><b>Included</b></div>
    <div class="price-row" style="display:flex;justify-content:space-between;padding:10px 0;font-size:14px;border-top:2px solid var(--text);margin-top:6px"><b>Customer sees</b><b>₹ 4,190 before offers</b></div></div>
</div>
<div class="cards c2" style="margin-top:16px">
  <div class="card"><div class="card-head"><span class="card-ic amber">{aic("hour")}</span><h3>Hourly rental packages</h3>{btn("Add package","btn-ghost","plus",True)}</div>
    <div class="rate-tbl">{table([("Package",""),("Sedan",""),("SUV",""),("Extra km",""),("Extra hour","")], hr_rows)}</div></div>
  <div class="card"><div class="card-head"><span class="card-ic blue">{aic("plane")}</span><h3>Airport fixed fares · RGIA</h3>{btn("Add zone","btn-ghost","plus",True)}</div>
    <div class="rate-tbl">{table([("Zone",""),("Sedan",""),("SUV","")], air_rows)}</div>
    <div class="note-box" style="margin-top:12px">{aic("moon")}<span>Night surcharge 25% for pickups 11 PM – 5 AM · Festive season (Sankranti 12–16 Jan) +15%.</span></div></div>
</div>
<div style="display:flex;justify-content:flex-end;gap:10px;margin-top:16px">{btn("Discard changes")}{btn("Publish fares","btn-primary","check")}</div>'''
add("21-admin-pricing.html", admin_page("cab-price","Cab Pricing","B2C Management › Cab Management", pricing, h=1150))

# ------------------------------------------------------------------ write
for fn, html in SCREENS:
    with io.open(os.path.join(PAGES, fn), "w", encoding="utf-8") as f:
        f.write(html)
print("wrote", len(SCREENS), "pages")
