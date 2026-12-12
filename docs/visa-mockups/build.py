# -*- coding: utf-8 -*-
"""
Generator for the JackpotsWorld VISA SERVICE UI mockups (design phase only).

B2C screens reproduce the live customer site (navy header, cream canvas, gold
CTA, Playfair + Montserrat) using assets/site.css and the site's own destination
photos from frontend/assets. Admin screens reuse the B2C Admin mockup kit
(docs/b2c-mockups/assets/mockup.css) with a new "Visa Management" sidebar group.

No application code is touched. All data shown is illustrative sample data.
Run:  python build.py      then  python ../b2c-mockups/shoot.py <abs pages> <abs images>
"""
import os, io

ROOT = os.path.dirname(os.path.abspath(__file__))
PAGES = os.path.join(ROOT, "pages")
os.makedirs(PAGES, exist_ok=True)
FE = "../../../frontend/assets"          # from docs/visa-mockups/pages/
LOGO = f"{FE}/images/jackpots-logo-full.png"
with io.open(os.path.join(ROOT, "..", "b2c-mockups", "assets", "mockup.css"), encoding="utf-8") as f:
    ADMIN_CSS = f.read()

def img(slug, size="1600"):
    return f"{FE}/destinations/{slug}-{size}.webp"
def loc(name):
    return f"{FE}/locations/{name}.webp"
def flag(cc, w=80):
    return f"https://flagcdn.com/w{w}/{cc}.png"

# ------------------------------------------------------------------ icons
IC = {
 "passport":'<rect x="4" y="2.5" width="16" height="19" rx="2.5"/><circle cx="12" cy="10" r="3.6"/><path d="M8.4 10h7.2M12 6.4c1.2 1 1.2 6.2 0 7.2M12 6.4c-1.2 1-1.2 6.2 0 7.2"/><path d="M8.5 17.5h7"/>',
 "plane":'<path d="M17.8 19.2 16 11l3.5-3.5a2.1 2.1 0 0 0-3-3L13 8 4.8 6.2a.5.5 0 0 0-.5.8l3.5 4-2 2-2.4-.6a.5.5 0 0 0-.5.8L5 16l1.8 2.6a.5.5 0 0 0 .8-.5l-.6-2.4 2-2 4 3.5a.5.5 0 0 0 .8-.5Z"/>',
 "hotel":'<path d="M2 21V7a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v14"/><path d="M22 21V11a2 2 0 0 0-2-2h-4"/><line x1="2" y1="21" x2="22" y2="21"/><path d="M6 9h.01M6 13h.01M10 9h.01M10 13h.01"/>',
 "palm":'<path d="M12 22V11"/><path d="M12 11c-1-3-4-5-8-4 2 0 4 1 5 3"/><path d="M12 11c1-3 4-5 8-4-2 0-4 1-5 3"/><path d="M12 11c-2-1-5-1-7 1M12 11c2-1 5-1 7 1"/><path d="M8 22h8"/>',
 "search":'<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
 "pin":'<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
 "users":'<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/>',
 "user":'<circle cx="12" cy="8" r="4"/><path d="M4 21v-1a8 8 0 0 1 16 0v1"/>',
 "arrow":'<path d="M5 12h14M13 6l6 6-6 6"/>',
 "back":'<path d="M19 12H5M11 18l-6-6 6-6"/>',
 "chev":'<path d="m6 9 6 6 6-6"/>',
 "chevr":'<path d="m9 6 6 6-6 6"/>',
 "check":'<path d="M20 6 9 17l-5-5"/>',
 "cal":'<rect x="3" y="4" width="18" height="17" rx="2.5"/><path d="M3 9h18M8 2v4M16 2v4"/>',
 "clock":'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
 "doc":'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M9 13h6M9 17h6"/>',
 "upload":'<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5"/><path d="M12 3v12"/>',
 "img":'<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-5-5L5 21"/>',
 "alert":'<circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/>',
 "info":'<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
 "shield":'<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/><path d="m9 12 2 2 4-4"/>',
 "phone":'<path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6 19.8 19.8 0 0 1-3.1-8.7A2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.3 1.8.6 2.6a2 2 0 0 1-.5 2.1L8 9.6a16 16 0 0 0 6 6l1.2-1.2a2 2 0 0 1 2.1-.5c.8.3 1.7.5 2.6.6a2 2 0 0 1 1.7 2Z"/>',
 "mail":'<path d="M3 8l7.89 5.26a2 2 0 0 0 2.22 0L21 8M5 19h14a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2Z"/>',
 "x":'<path d="M18 6 6 18M6 6l12 12"/>',
 "repeat":'<path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/>',
 "brief":'<rect x="2" y="7" width="20" height="14" rx="2"/><path d="M16 7V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v2"/>',
 "download":'<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M7 10l5 5 5-5"/><path d="M12 15V3"/>',
 "print":'<path d="M6 9V2h12v7"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/>',
 "whatsapp":'<path d="M21 11.5a8.4 8.4 0 0 1-12.4 7.4L3 21l2.1-5.4A8.4 8.4 0 1 1 21 11.5Z"/>',
 # admin
 "dash":'<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
 "enq":'<path d="M4 4h16v12H5.2L4 17.2z"/><path d="M8 9h8M8 12h5"/>',
 "refund":'<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/>',
 "star":'<path d="M12 2l2.9 6.6 7.1.6-5.4 4.7 1.7 7-6.3-3.9L5.7 21l1.7-7-5.4-4.7 7.1-.6z"/>',
 "chat":'<path d="M21 11.5a8.4 8.4 0 0 1-9 8.4 9 9 0 0 1-3.9-.9L3 21l1.9-5A8.4 8.4 0 0 1 12 3.1a8.4 8.4 0 0 1 9 8.4z"/>',
 "card":'<rect x="2" y="5" width="20" height="14" rx="2"/><line x1="2" y1="10" x2="22" y2="10"/>',
 "recon":'<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
 "activity":'<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
 "pkg":'<path d="M20.9 19.8 17 13V5h1a1 1 0 0 0 0-2H6a1 1 0 0 0 0 2h1v8l-3.9 6.8A1.5 1.5 0 0 0 4.4 22h15.2a1.5 1.5 0 0 0 1.3-2.2Z"/>',
 "report":'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/><line x1="9" y1="13" x2="15" y2="13"/><line x1="9" y1="17" x2="15" y2="17"/>',
 "bars":'<line x1="3" y1="21" x2="21" y2="21"/><rect x="5" y="11" width="4" height="8" rx="1"/><rect x="11" y="6" width="4" height="13" rx="1"/><rect x="17" y="14" width="4" height="5" rx="1"/>',
 "coupon":'<path d="M3 9a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2 2 2 0 0 0 0 4 2 2 0 0 1-2 2H5a2 2 0 0 1-2-2 2 2 0 0 0 0-4Z"/><path d="M13 7v10"/>',
 "supplier":'<path d="M3 21V8l9-5 9 5v13"/><path d="M3 21h18M9 21v-6h6v6"/>',
 "logout":'<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5"/><path d="M21 12H9"/>',
 "bell":'<path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
 "world":'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a15 15 0 0 1 0 18 15 15 0 0 1 0-18Z"/>',
 "layers":'<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5M2 12l10 5 10-5"/>',
 "listcheck":'<path d="M11 6h10M11 12h10M11 18h10"/><path d="m3 6 1.5 1.5L7 5M3 12l1.5 1.5L7 11M3 18l1.5 1.5L7 17"/>',
 "eye":'<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
 "edit":'<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/>',
 "plus":'<path d="M12 5v14M5 12h14"/>',
 "note":'<path d="M4 4h16v16H4z"/><path d="M8 9h8M8 13h8M8 17h4"/>',
 "send":'<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
 "filter":'<path d="M22 3H2l8 9.46V19l4 2v-8.54L22 3z"/>',
 "grip":'<circle cx="9" cy="6" r="1"/><circle cx="15" cy="6" r="1"/><circle cx="9" cy="12" r="1"/><circle cx="15" cy="12" r="1"/><circle cx="9" cy="18" r="1"/><circle cx="15" cy="18" r="1"/>',
 "hourglass":'<path d="M5 22h14M5 2h14M17 22v-4.2a2 2 0 0 0-.6-1.4L12 12l-4.4 4.4a2 2 0 0 0-.6 1.4V22M7 2v4.2a2 2 0 0 0 .6 1.4L12 12l4.4-4.4a2 2 0 0 0 .6-1.4V2"/>',
}
def ic(name, cls="ic"):
    return f'<svg class="{cls}" viewBox="0 0 24 24">{IC[name]}</svg>'
def aic(name, cls="icon"):
    return ic(name, cls)

# ------------------------------------------------------------------ sample data
DEST = [  # code, name, cc, tagline, image(or None), visa types count, from-price or None
 ("singapore","Singapore","sg","Marina Bay, Sentosa & Gardens by the Bay","singapore",3,"₹ 3,499"),
 ("uae","Dubai (UAE)","ae","Skylines, desert safaris & world-class shopping","dubai",4,"₹ 6,999"),
 ("thailand","Thailand","th","Temples, island hopping & street food","thailand",2,None),
 ("indonesia","Bali (Indonesia)","id","Rice terraces, cliff temples & beaches","bali",1,None),
 ("maldives","Maldives","mv","Overwater villas & coral lagoons","maldives",1,None),
 ("malaysia","Malaysia","my","Kuala Lumpur, Langkawi & Penang",None,2,None),
 ("uk","United Kingdom","gb","London, the Highlands & historic cities",None,2,None),
 ("australia","Australia","au","Sydney, the reef & the outback",None,2,None),
]

# ------------------------------------------------------------------ B2C shell
def b2c_header(active="visa"):
    items = [("flights","Flights"),("hotels","Hotels"),("villas","Villas &amp;<br>Homestays"),("packages","Holiday<br>Packages"),
             ("trains","Trains"),("buses","Buses"),("cabs","Cabs"),("activities","Tours &amp;<br>Attractions"),
             ("visa","Visa"),("forex","Forex Card &amp;<br>Currency"),("insurance","Travel Insurance")]
    lis = "".join(f'<li class="{"on" if k==active else ""}">{t}</li>' for k,t in items)
    return f'''<header class="hdr"><div class="wrap">
  <img class="hdr-logo" src="{LOGO}" alt="JackPots World Tours &amp; Travels">
  <nav class="hdr-nav"><span>FLIGHTS</span><span>HOTELS</span><span>TOUR PACKAGES</span><span>CONTACT</span></nav>
  <div class="hdr-right"><span class="hdr-pill ghost">{ic("shield")} PARTNERS</span><span class="hdr-pill solid">{ic("user")} LOGIN / CREATE {ic("arrow")}</span></div>
</div></header>
<nav class="svc-dir"><ul>{lis}</ul></nav>'''

def b2c_footer():
    return f'''<footer class="ftr"><div class="wrap"><div class="cols">
  <div><img src="{LOGO}" style="height:74px"><p style="font-size:12.5px;max-width:240px">Book flights, hotels and tour packages with confidence. Your trusted travel partner for memorable journeys.</p></div>
  <div><h5>Company</h5><ul><li>About Us</li><li>Contact Us</li><li>Customer Support</li><li>FAQs</li></ul></div>
  <div><h5>Travel</h5><ul><li>Flights</li><li>Hotels</li><li>Holiday Packages</li><li class="on">Visa</li><li>Forex Card &amp; Currency</li><li>Travel Insurance</li></ul></div>
  <div><h5>Legal</h5><ul><li>Privacy Policy</li><li>Terms &amp; Conditions</li><li>Cancellation &amp; Refund</li><li>Disclaimer</li></ul></div>
  <div><h5>Contact</h5><ul><li>Hyderabad, Telangana, India</li><li>24/7 Support</li></ul></div>
</div><div class="base"><span>© 2026 JackpotsWorld Tours &amp; Travels. All Rights Reserved.</span><span>SSL Secured · Privacy Protected · Secure Payments</span></div></div></footer>'''

def b2c_page(title, body, width=1440):
    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} — Visa Service Mockup</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600;700;800;900&family=Playfair+Display:ital,wght@0,400;0,500;0,600;1,500&display=swap" rel="stylesheet">
<link rel="stylesheet" href="../assets/site.css">
</head><body>
{body}
</body></html>'''

def anno(n, text, style):
    return ""   # explanations live in the PDF captions, not on the screens

SCREENS = []
def add(fn, html): SCREENS.append((fn, html))

# ================================================================== 01 HOMEPAGE
home = f'''{b2c_header(active="")}
<section class="home-hero" style="background-image:url('{FE}/images/hero-dubai-1600.webp')"><div class="inner">
  <h1>The World<br><i>Awaits</i> You.</h1>
  <div class="hs-card">
    <div class="hs-tabs">
      <span class="hs-tab">{ic("plane")} Flights</span>
      <span class="hs-tab">{ic("hotel")} Hotels</span>
      <span class="hs-tab">{ic("palm")} Tour Packages</span>
      <span class="hs-tab on">{ic("passport")} Visa<span class="new">NEW</span></span>
    </div>
    <div class="hs-body">
      <div class="hs-intro"><span class="vt-ic">{ic("passport")}</span><div><b>Visa</b><span>Explore visa services for your international travel — our visa desk reviews every enquiry personally.</span></div></div>
      <div class="hs-row">
        <div class="hs-f">{ic("pin")}<div><small>Destination country</small><b>Singapore</b><em>Tourist &amp; business visas</em></div></div>
        <div class="hs-f">{ic("users")}<div><small>Travellers</small><b>2 Adults</b><em>Each applicant fills a form</em></div></div>
        <div class="hs-f">{ic("cal")}<div><small>Travel month</small><b>Jan 2027</b><em>Optional</em></div></div>
        <div class="hs-go">{ic("search")} Explore Visa {ic("arrow")}</div>
      </div>
      <div class="hs-quick">Trending: <span class="chip">Dubai</span><span class="chip">Singapore</span><span class="chip">Thailand</span><span class="chip">Bali</span><span class="chip">Maldives</span></div>
    </div>
  </div>
</div>
{anno(1,"New 4th tab beside Flights / Hotels / Tour Packages — same size, same tab style; whole tab clickable.","left:1040px;top:470px")}
{anno(2,"Explore Visa opens the Visa landing page (/visa) with destination + travellers pre-filled.","left:1130px;top:808px")}
</section>'''
add("01-home-visa-tab.html", b2c_page("Homepage — Visa tab", home))

# ================================================================== 02 LANDING + AUTOCOMPLETE
def dest_card(d, hover=False, show_meta=True):
    code,name,cc,tag,im,n,price = d
    if im:
        top = f'<div class="dest-img" style="background-image:url(\'{img(im,"480")}\')"><img class="flag" src="{flag(cc)}"><span class="badge-t">{n} visa type{"s" if n>1 else ""}</span></div>'
    else:
        top = f'<div class="dest-img ph"><img class="phflag" src="{flag(cc,160)}"><span class="badge-t">{n} visa types</span><span class="phnote">Destination photo to be added</span></div>'
    fr = f'<span class="from">from {price}</span>' if price else '<span class="from">Price on request</span>'
    return f'''<article class="dest{" hover" if hover else ""}">{top}<div class="dest-body"><h3>{name}</h3><p>{tag}</p>
      <div class="dest-cta">{fr}<span style="display:flex;gap:6px;align-items:center">Explore Visa {ic("arrow")}</span></div></div></article>'''

ac_html = f'''<div class="ac-item hl"><img class="flag" src="{flag("sg")}"><div><b><mark>Si</mark>ngapore</b><small>Tourist · Business · 3 visa types</small></div><span class="tag">Popular</span></div>
<div class="ac-item"><img class="flag" src="{flag("lk")}"><div><b>Sri Lanka</b><small>Tourist ETA · 1 visa type</small></div></div>
<div class="ac-item"><img class="flag" src="{flag("kr")}"><div><b>South Korea</b><small>Not offered yet — ask our visa desk</small></div></div>'''

landing = f'''{b2c_header()}
<section class="band"><div class="wrap">
  <div class="crumbs">Home {ic("chevr")} <b>Visa</b></div>
  <div class="eyebrow light" style="margin-top:22px">Prepare for your next destination</div>
  <h1>Visa Services</h1>
  <p class="lead">Tell us where you are going. Pick a visa type, share your details and our visa desk will review your enquiry and call you back.</p>
</div></section>
<div class="wrap">
  <div class="search-card">
    <div class="eyebrow">JackPots World · Visa desk</div>
    <h2>Where are you travelling?</h2>
    <div class="sc-row">
      <div class="fl"><span class="lab">Destination country</span>
        <div class="inp focus">{ic("search")}<span>Si</span><span style="border-left:1.5px solid var(--ink);height:18px;margin-left:-8px"></span><span class="caret">{ic("x")}</span></div>
        <div class="ac"><div class="ac-head">Countries we serve</div>{ac_html}
          <div class="ac-foot">Can't find your country? <b style="color:var(--gold-ink)">Send a general visa enquiry →</b></div></div>
      </div>
      <div class="fl"><span class="lab">Travellers</span><div class="inp">{ic("users")}<span>2 Adults</span><span class="caret">{ic("chev")}</span></div></div>
      <div class="fl"><span class="lab">&nbsp;</span><span class="btn-gold">{ic("search")} Search</span></div>
    </div>
  </div>

  <section class="sec" style="padding-top:110px">
    <div class="sec-head"><div><div class="eyebrow">Trending visa destinations</div><h2>Where our travellers are heading</h2><p>Hand-picked by our visa desk. Each destination lists only the visa types we currently handle.</p></div>
      <span class="link">View all destinations {ic("arrow")}</span></div>
    <div class="chips"><span class="chip on">All</span><span class="chip">Asia</span><span class="chip">Middle East</span><span class="chip">Europe</span><span class="chip">Oceania</span><span class="chip">Americas</span></div>
    <div class="dest-grid">{"".join(dest_card(d, hover=(i==0)) for i,d in enumerate(DEST))}</div>
  </section>

  <section class="sec">
    <div class="sec-head"><div><div class="eyebrow">How it works</div><h2>Four simple steps</h2></div></div>
    <div class="steps">
      <div class="step"><div class="n">1</div><b>Choose a destination</b><span>Search or pick a trending country.</span></div>
      <div class="step"><div class="n">2</div><b>Pick a visa type</b><span>30 days, 60 days, single or multiple entry — as offered.</span></div>
      <div class="step"><div class="n">3</div><b>Submit your enquiry</b><span>Fill the form and upload documents you already have.</span></div>
      <div class="step"><div class="n">4</div><b>Our team calls you</b><span>We verify, guide you on gaps and share next steps.</span></div>
    </div>
  </section>
  <section class="sec"><div class="notice">{ic("info")}<div><b>An enquiry, not a government application</b>JackPots helps you prepare and submit your visa through the right channel. Submitting this form does not apply for, or guarantee, a visa. Approval is always decided by the destination country's authorities.</div></div></section>
</div>
{anno(1,"Autocomplete from locally configured destinations — flag, name, short line. Keyboard ↑ ↓ Enter supported.","left:1000px;top:360px")}
{anno(2,"Card hover: lifts 4px with gold border. Whole card is clickable → destination page.","left:440px;top:1610px")}
{b2c_footer()}'''
add("02-visa-landing.html", b2c_page("Visa landing", landing))

# ================================================================== 03 DESTINATION DETAIL
def vtype(title, sub, dur, entry, stay, proc, docs, opt, price, tag=None, sel=False, icn="passport"):
    pr = f'<div class="price">{price}<small>per traveller · incl. service fee</small></div>' if price else '<div class="price req">Price on request<small style="font-family:var(--sans);font-size:10.5px;color:var(--muted);font-weight:600;display:block">Shared after review</small></div>'
    t = f'<span class="vt-tag">{tag}</span>' if tag else ''
    dp = "".join(f'<span class="doc-pill">{ic("check")}{x}</span>' for x in docs) + "".join(f'<span class="doc-pill opt">{x} (optional)</span>' for x in opt)
    return f'''<div class="vt{" sel" if sel else ""}">
  <div class="vt-top"><span class="vt-ic">{ic(icn)}</span><div><h3>{title}</h3><span class="sub">{sub}</span></div>{t}</div>
  <div class="vt-specs"><div><small>Visa validity</small><b>{dur}</b></div><div><small>Entry</small><b>{entry}</b></div>
    <div><small>Stay duration</small><b>{stay}</b></div><div><small>Processing (indicative)</small><b>{proc}</b></div></div>
  <div class="vt-docs"><b>Documents you'll need</b><div class="doc-pills">{dp}</div></div>
  <div class="vt-foot">{pr}<span class="btn-gold">Apply Now {ic("arrow")}</span></div>
  <span class="vt-note">Processing time is indicative and subject to manual verification.</span>
</div>'''

detail = f'''{b2c_header()}
<section class="d-banner" style="background-image:url('{img("singapore")}')"><div class="wrap">
  <div class="crumbs">Home {ic("chevr")} Visa {ic("chevr")} <b>Singapore</b></div>
  <h1><img src="{flag("sg",160)}">Singapore</h1>
  <p>A compact city-state of gardens, food and skyline. Indian passport holders need a visa arranged before travel — our visa desk prepares your file and guides you end-to-end.</p>
  <div class="facts">
    <div class="fact"><small>Visa types offered</small><b>3 options</b></div>
    <div class="fact"><small>Indicative processing</small><b>3–5 working days</b></div>
    <div class="fact"><small>Passport validity</small><b>6+ months recommended</b></div>
    <div class="fact"><small>Handled by</small><b>JackPots visa desk</b></div>
  </div>
</div></section>
<div class="wrap">
  <div class="d-bar">
    <div class="seg"><small>Destination</small><b>Singapore</b></div>
    <div class="seg"><small>Travellers</small><b>2 Adults</b></div>
    <div class="seg"><small>Purpose</small><b>Tourism</b></div>
    <span class="btn-line" style="margin-left:auto">{ic("edit") if "edit" in IC else ""} Change</span>
  </div>
  <section class="sec">
    <div class="layout-2">
      <div>
        <div class="sec-head"><div><div class="eyebrow">Visa types</div><h2>Choose your Singapore visa</h2><p>Only the visa types our team currently handles for Singapore are shown.</p></div></div>
        <div class="chips"><span class="chip on">All (3)</span><span class="chip">Tourist</span><span class="chip">Business</span><span class="chip">Single entry</span><span class="chip">Multiple entry</span></div>
        <div class="vt-grid">
          {vtype("30 Days Tourist Visa","Tourist · e-Visa","30 Days","Single Entry","Up to 30 days","3–5 working days",["Passport front &amp; back","Photograph","Bank statement (3 mo)"],["Flight itinerary","Hotel booking"],"₹ 3,499","Most chosen",sel=True)}
          {vtype("30 Days Tourist Visa","Tourist · e-Visa","Up to 2 years","Multiple Entry","Up to 30 days per visit","5–7 working days",["Passport front &amp; back","Photograph","Bank statement (6 mo)","Employment proof"],["Previous visas"],None, icn="repeat")}
          {vtype("Business Visa","Business · e-Visa","30 Days","Single Entry","Up to 30 days","5–7 working days",["Passport front &amp; back","Photograph","Company cover letter","Invitation letter"],["Visiting card"],None, icn="brief")}
        </div>
      </div>
      <aside>
        <div class="side-card"><h4>Before you apply</h4>
          <div class="chk">{ic("check")}Passport valid for at least 6 months from your return date</div>
          <div class="chk">{ic("check")}Recent passport-size photo on a white background</div>
          <div class="chk">{ic("check")}Clear scans (PDF / JPG / PNG, up to 5 MB each)</div>
          <div class="chk">{ic("check")}Confirmed or tentative travel dates</div>
        </div>
        <div class="side-card dark"><h4 style="color:#fff">Talk to our visa desk</h4><p>Not sure which visa fits? Our team will help you choose before you fill the form.</p>
          <div style="display:flex;gap:8px;margin-top:10px"><span class="btn-gold" style="padding:11px 14px">{ic("phone")} Call us</span><span class="btn-line" style="padding:11px 14px">{ic("whatsapp")} WhatsApp</span></div></div>
        <div class="notice">{ic("info")}<div><b>Sample configuration</b>Durations, fees and documents here are set by the admin per destination in <i>Visa Types</i>. Not every country offers every duration.</div></div>
      </aside>
    </div>
  </section>
  <section class="sec">
    <div class="sec-head"><div><div class="eyebrow">Discover Singapore</div><h2>Plan the rest of your trip</h2></div><span class="link">Singapore hotels &amp; packages {ic("arrow")}</span></div>
    <div class="gallery">
      <div style="background-image:url('{loc("singapore__gardens-by-the-bay")}')"></div><div style="background-image:url('{loc("singapore__marina-bay-sands")}')"></div>
      <div style="background-image:url('{loc("singapore__merlion-park")}')"></div><div style="background-image:url('{loc("singapore__universal-studios-singapore")}')"></div>
    </div>
  </section>
  <section class="sec"><div class="sec-head"><div><div class="eyebrow">FAQs</div><h2>Singapore visa — common questions</h2></div></div>
    <div class="faq">Does JackPots issue the visa? <span>{ic("chev")}</span></div>
    <div class="faq">Can I apply for my whole family in one enquiry? <span>{ic("chev")}</span></div>
    <div class="faq">What happens after I submit the enquiry? <span>{ic("chev")}</span></div>
  </section>
</div>
{anno(1,"One card per configured visa type. Price shows only when a confirmed price is set; otherwise “Price on request”.","left:560px;top:1440px")}
{anno(2,"Apply Now → application form with destination, visa type and travellers pre-filled.","left:560px;top:1560px")}
{b2c_footer()}'''
add("03-destination-singapore.html", b2c_page("Singapore visa", detail))

# ================================================================== 04 APPLICATION FORM
def fld(label, val=None, ph=None, req=True, opt=False, cls="", icon=None, state="", msg=None, hint=None, sel=False, ro=False):
    l = f'{label}{" <em>*</em>" if req and not opt else ""}{" <span class=o>(optional)</span>" if opt else ""}'
    inner = (ic(icon) if icon else "") + (f'<span>{val}</span>' if val else f'<span class="ph">{ph or ""}</span>') + (f'<span class="caret">{ic("chev")}</span>' if sel else "") + (f'<span class="caret">{ic("cal")}</span>' if icon is None and state=="date" else "")
    st = {"err":" err","ok":" ok"}.get(state,"") + (" ro" if ro else "")
    m = f'<span class="msg">{ic("alert")}{msg}</span>' if msg else ""
    h = f'<span class="hint">{hint}</span>' if hint else ""
    return f'<div class="f {cls}"><label>{l}</label><div class="inp{st}">{inner}</div>{m}{h}</div>'

def fsec(n, title, body, opt=None, sid=""):
    o = f'<span class="opt">{opt}</span>' if opt else ''
    return f'<section class="fsec" id="{sid}"><div class="fsec-h"><span class="num">{n}</span><h3>{title}</h3>{o}</div><div class="fsec-b">{body}</div></section>'

nav_items = [("Selected visa","done"),("Personal details","done"),("Passport details","err"),("Travel information","cur"),("Contact details",""),("Employment &amp; finance",""),("Documents",""),("Declaration","")]
form_nav = "".join(f'<div class="fn {s}"><i>{"✓" if s=="done" else ("!" if s=="err" else i+1)}</i>{t}</div>' for i,(t,s) in enumerate(nav_items))

form = f'''{b2c_header()}
<section class="band" style="padding-bottom:40px"><div class="wrap">
  <div class="crumbs">Home {ic("chevr")} Visa {ic("chevr")} Singapore {ic("chevr")} <b>Visa enquiry</b></div>
  <h1 style="font-size:48px;margin-top:16px">Singapore visa enquiry</h1>
  <p class="lead">Fill one form per traveller. Fields marked <span style="color:var(--gold-text)">*</span> are required. You can save and return within 7 days.</p>
</div></section>
<div class="wrap" style="padding-top:28px">
<div class="form-shell">
  <aside class="form-nav">
    <div class="eyebrow" style="padding:4px 6px">Your progress</div>
    <div class="progress"><span style="width:42%"></span></div>
    {form_nav}
    <div style="border-top:1px solid var(--line);margin-top:10px;padding:12px 6px 2px;font-size:11.5px;color:var(--muted)">{ic("shield")} Your documents are encrypted and seen only by our visa desk.</div>
  </aside>
  <div>
    <div class="err-sum">{ic("alert")}<div><b>Please fix 2 fields before submitting</b><ul><li>Passport expiry — must be at least 6 months after your return date</li><li>Mobile number — enter a 10-digit Indian mobile number</li></ul></div></div>

    {fsec(1,"Selected visa details",f"""<div class="sel-sum">
      <div><small>Destination</small><b><img src="{flag('sg')}"> Singapore</b></div>
      <div><small>Visa type</small><b>Tourist e-Visa</b></div>
      <div><small>Duration</small><b>30 Days</b></div>
      <div><small>Travellers</small><b>2 Adults</b></div>
      <div><small>Category</small><b>Single Entry</b></div></div>
      <div style="display:flex;justify-content:space-between;align-items:center;margin:14px 0 12px"><div class="trav-tabs" style="margin:0">
        <span class="on"><i class="dot"></i>Traveller 1 · Priya Sharma</span><span><i class="dot p"></i>Traveller 2</span></div>
        <span style="font-size:12px;font-weight:800;color:var(--gold-ink);letter-spacing:.08em;text-transform:uppercase">Change visa</span></div>""", sid="s1")}

    {fsec(2,"Applicant personal details",f"""<div class="g3">
      {fld("Full name (as on passport)","Priya Sharma",cls="span2",state="ok")}
      {fld("Date of birth","14 / 03 / 1992",state="date")}
      <div class="f"><label>Gender <em>*</em></label><div class="seg-ctl"><span class="on">Female</span><span>Male</span><span>Other</span></div></div>
      {fld("Nationality","Indian",sel=True)}
      {fld("Country of residence","India",sel=True)}
      {fld("Place of birth","Hyderabad, Telangana")}
      {fld("Marital status","Married",sel=True)}
      </div>""", sid="s2")}

    {fsec(3,"Passport details",f"""<div class="g3">
      {fld("Passport number","Z4821937",state="ok",hint="1 letter + 7 digits")}
      {fld("Passport type","Ordinary",sel=True)}
      {fld("Issuing country","India",sel=True)}
      {fld("Issue date","22 / 07 / 2017",state="date")}
      {fld("Expiry date","21 / 04 / 2027",state="err",msg="Must be valid 6 months beyond your return (18 Jan 2027).")}
      {fld("Place of issue","Hyderabad")}
      {fld("Previous passport details","",ph="Old passport no., issue &amp; expiry",opt=True,cls="span3")}
      </div>""", sid="s3")}

    {fsec(4,"Travel information",f"""<div class="g3">
      {fld("Intended arrival","12 / 01 / 2027",state="date")}
      {fld("Intended departure","18 / 01 / 2027",state="date")}
      {fld("Expected stay","7 days",ro=True,hint="Calculated from your dates")}
      {fld("Purpose of visit","Tourism / holiday",sel=True)}
      {fld("Accommodation details","",ph="Hotel name or host address",opt=True,cls="span2")}
      <div class="f span3"><label>Previous visa / travel history <span class="o">(optional)</span></label><div class="inp ta"><span class="ph">e.g. Thailand 2024 (tourist), UAE 2023 (tourist). Mention any past visa refusals.</span></div></div>
      </div>""", sid="s4")}

    {fsec(5,"Applicant contact details",f"""<div class="g3">
      {fld("Email address","priya.sharma@example.com",icon="mail",state="ok")}
      {fld("Mobile number","+91 98480 2231",icon="phone",state="err",msg="Enter a 10-digit mobile number.")}
      {fld("WhatsApp number","",ph="Same as mobile",opt=True,icon="whatsapp",hint="☐ Same as mobile")}
      {fld("Residential address","Flat 402, Lotus Residency, Road No. 12, Banjara Hills",cls="span3")}
      {fld("City","Hyderabad")}
      {fld("State","Telangana",sel=True)}
      {fld("Postal code","500034")}
      {fld("Country","India",sel=True)}
      </div>""", sid="s5")}

    {fsec(6,"Employment &amp; financial details",f"""<div class="f"><label>Employment type <em>*</em></label><div class="seg-ctl"><span class="on">Salaried</span><span>Self-employed</span><span>Business owner</span><span>Student</span><span>Retired</span><span>Homemaker</span></div></div>
      <div class="g4">
      {fld("Company","Infosys Ltd.",opt=True)}
      {fld("Designation","Senior Analyst",opt=True)}
      {fld("Monthly income","₹ 1–2 lakh",opt=True,sel=True)}
      {fld("Sponsor details","",ph="If someone else funds the trip",opt=True)}
      </div>""", opt="Helps us check document needs early", sid="s6")}

    {fsec(7,"Document upload",f"""<div class="notice" style="margin-bottom:14px">{ic("info")}<div><b>Required for Singapore · Tourist 30 Days (Single)</b>PDF, JPG, JPEG or PNG · up to 5 MB each. Not ready yet? Submit anyway — our team will request missing documents.</div></div>
      <div class="up-grid">
        <div class="up done"><span class="ui">{ic("check")}</span><div><b>Passport front page<span class="req">Required</span></b><small>passport_front.pdf · 1.2 MB</small></div><span class="act">Replace</span></div>
        <div class="up done"><span class="ui">{ic("check")}</span><div><b>Passport back page<span class="req">Required</span></b><small>passport_back.jpg · 860 KB</small></div><span class="act">Replace</span></div>
        <div class="up bad"><span class="ui">{ic("alert")}</span><div><b>Applicant photograph<span class="req">Required</span></b><small style="color:var(--err);font-weight:600">photo.heic — only PDF, JPG, JPEG, PNG allowed</small></div><span class="act">Choose file</span></div>
        <div class="up"><span class="ui">{ic("upload")}</span><div><b>Bank statement (3 months)<span class="req">Required</span></b><small>Uploading statement_sep-nov.pdf…</small><div class="bar"><span></span></div></div><span class="act">Cancel</span></div>
        <div class="up"><span class="ui">{ic("plane")}</span><div><b>Flight ticket / itinerary<span class="optl">Optional</span></b><small>Drag &amp; drop or browse</small></div><span class="act">Upload</span></div>
        <div class="up"><span class="ui">{ic("hotel")}</span><div><b>Hotel booking<span class="optl">Optional</span></b><small>Drag &amp; drop or browse</small></div><span class="act">Upload</span></div>
        <div class="up"><span class="ui">{ic("brief")}</span><div><b>Employment proof<span class="optl">Optional</span></b><small>Salary slip or employer letter</small></div><span class="act">Upload</span></div>
        <div class="up"><span class="ui">{ic("plus")}</span><div><b>Additional documents<span class="optl">Optional</span></b><small>Up to 5 more files</small></div><span class="act">Add file</span></div>
      </div>""", sid="s7")}

    {fsec(8,"Declaration",f"""
      <div class="declare"><span class="cb on">{ic("check")}</span><span>I confirm the information I have given is true and matches my passport. I understand incorrect details can delay or affect my application.</span></div>
      <div class="declare"><span class="cb on">{ic("check")}</span><span>I agree to be contacted by JackPots World Tours &amp; Travels by phone, email or WhatsApp about this enquiry.</span></div>
      <div class="declare"><span class="cb">&nbsp;</span><span>I have read and accept the <a>Privacy Policy</a> and <a>Terms &amp; Conditions</a>. <span style="color:var(--err);font-weight:600"> — required</span></span></div>
      """, sid="s8")}

    <div class="form-actions">
      <span class="btn-line">{ic("back")} Back</span>
      <span style="font-size:12px;color:var(--muted)">Saved as draft · 2 min ago</span>
      <span style="margin-left:auto;font-size:12px;color:var(--muted);max-width:330px;text-align:right">This is an enquiry to JackPots, not an official government visa application.</span>
      <span class="btn-gold">Submit enquiry {ic("arrow")}</span>
    </div>
  </div>
</div></div>
{anno(1,"Sticky section navigator: ✓ complete, ! has errors, highlighted = current.","left:150px;top:960px")}
{anno(2,"Inline validation: passport expiry vs return date, phone format, file type &amp; size.","left:150px;top:1330px")}
{anno(3,"Document slots come from Document Requirements for this destination + visa type.","left:150px;top:2790px")}
{b2c_footer()}'''
add("04-application-form.html", b2c_page("Visa enquiry form", form))

# ================================================================== 05 CONFIRMATION
conf = f'''{b2c_header()}
<section class="band" style="padding-bottom:130px"><div class="wrap" style="text-align:center">
  <div class="crumbs" style="justify-content:center">Home {ic("chevr")} Visa {ic("chevr")} Singapore {ic("chevr")} <b>Enquiry received</b></div>
</div></section>
<div class="wrap"><div class="conf"><div class="conf-card">
  <div class="conf-top">
    <div class="conf-tick">{ic("check")}</div>
    <div class="eyebrow">Enquiry received</div>
    <h2>Thank you, Priya.</h2>
    <p>Your Singapore visa enquiry for 2 travellers has reached our visa desk. A visa specialist will review it and contact you within 1 working day.</p>
    <div class="ref"><small>Your enquiry reference</small><b>JPW-VISA-261204-0142</b></div>
    <div style="font-size:12px;color:var(--muted);margin-top:10px">We've also emailed this to priya.sharma@example.com</div>
  </div>
  <div class="conf-body">
    <div><div class="eyebrow" style="margin-bottom:10px">Enquiry summary</div>
      <div class="kv"><span>Destination</span><b>Singapore</b></div>
      <div class="kv"><span>Visa</span><b>30 Days Tourist · Single Entry</b></div>
      <div class="kv"><span>Travellers</span><b>2 Adults</b></div>
      <div class="kv"><span>Travel dates</span><b>12 – 18 Jan 2027</b></div>
      <div class="kv"><span>Documents uploaded</span><b>7 of 8 · 1 pending</b></div>
      <div class="kv"><span>Indicative fee</span><b>₹ 3,499 × 2 · pay after review</b></div>
    </div>
    <div><div class="eyebrow" style="margin-bottom:12px">What happens next</div>
      <div class="tl">
        <div class="tl-i on"><b>Enquiry submitted</b><span>4 Dec 2026, 11:42 AM</span></div>
        <div class="tl-i"><b>Visa desk review</b><span>We check your details and documents</span></div>
        <div class="tl-i"><b>We contact you</b><span>To confirm fees and any missing documents</span></div>
        <div class="tl-i"><b>Processing</b><span>Your file is submitted through the correct channel</span></div>
        <div class="tl-i" style="padding-bottom:0"><b>Decision</b><span>By the destination country's authorities</span></div>
      </div>
    </div>
  </div>
  <div class="conf-foot"><span class="btn-line">{ic("download")} Download summary</span><span class="btn-line">{ic("doc")} Track in My Bookings</span><span class="btn-gold">Back to home {ic("arrow")}</span></div>
</div>
<div class="notice" style="margin-top:22px">{ic("info")}<div><b>Important</b>This reference confirms that JackPots received your enquiry. It is not a visa, a visa application number, or a guarantee of approval.</div></div>
</div></div>
{b2c_footer()}'''
add("05-confirmation.html", b2c_page("Enquiry confirmation", conf))

# ================================================================== 06 MOBILE
mobile = f'''<div style="background:#E9E3D8;min-height:1000px;padding:40px 30px;font-family:var(--sans)">
  <div style="text-align:center;margin-bottom:26px"><div class="eyebrow">Responsive check · 390 × 844</div>
  <h2 class="serif" style="font-size:34px;margin:6px 0 0">Visa journey on mobile</h2></div>
  <div style="display:flex;gap:34px;justify-content:center">
    {"".join(f'''<div style="text-align:center"><div style="width:410px;height:864px;border-radius:46px;background:#0b0f19;padding:10px;box-shadow:0 30px 60px rgba(0,0,0,.25)">
      <iframe src="{p}" style="width:390px;height:844px;border:0;border-radius:36px;background:#fff" scrolling="no"></iframe></div>
      <div style="margin-top:14px;font-weight:800;font-size:13px">{c}</div></div>''' for p,c in [("02-visa-landing.html","Landing — search &amp; trending"),("03-destination-singapore.html","Destination — visa type cards"),("04-application-form.html","Form — stacked sections")])}
  </div></div>'''
add("06-mobile.html", b2c_page("Mobile", mobile))

# ================================================================== ADMIN SHELL
NAV = [
  ("B2C Overview", [("b2c-dashboard","dash","B2C Dashboard",None)]),
  ("Customer Management", [("x","users","Customers",None),("x","doc","Bookings",None),("x","refund","Cancellations &amp; Refunds",None),
      ("x","star","Reviews &amp; Ratings",None),("x","enq","Tour Package Enquiries","3")]),
  ("Visa Management", [("visa-dash","passport","Visa Dashboard",None),("visa-enq","enq","Visa Enquiries","14"),
      ("visa-dest","world","Visa Destinations",None),("visa-types","layers","Visa Types",None),("visa-docs","listcheck","Document Requirements",None)]),
  ("Support", [("x","chat","Live Support","2"),("x","mail","Communication",None)]),
  ("Payments &amp; Finance", [("x","card","Customer Payments",None),("x","recon","Payment Reconciliation",None)]),
  ("Catalogue Management", [("x","plane","Flights",None),("x","hotel","Hotels",None),("x","pkg","Tour Packages",None),("x","pin","Destinations",None)]),
  ("Reports &amp; Analytics", [("x","report","Reports",None),("x","bars","Analytics",None)]),
]
def sidebar(active):
    o = ['<nav class="sidebar">','<div class="brand"><div class="brand-logo">JW</div><div class="brand-name">JackpotsWorld<small>Tours &amp; Travels</small></div><span class="brand-badge">Admin</span></div>',
         f'<div class="nav-mode"><button class="nav-mode-toggle">{aic("users")}<span>B2C Management</span>{aic("chev","icon chev")}</button></div>']
    for label, items in NAV:
        new = label.startswith("Visa")
        lab = label + (' <span style="background:#C9482F;color:#fff;border-radius:999px;padding:1px 6px;font-size:8.5px;margin-left:4px">NEW</span>' if new else '')
        o.append(f'<div class="nav-group-label">{lab}</div>')
        for sid, i, text, b in items:
            cls = "nav-item active" if sid == active else "nav-item"
            bb = f'<span class="nav-badge">{b}</span>' if b else ''
            o.append(f'<a class="{cls}">{aic(i)}<span>{text}</span>{bb}</a>')
    o.append('<div class="nav-spacer"></div><div class="nav-group-label">Account</div>')
    o.append(f'<a class="nav-item">{aic("user")}<span>Profile</span></a><a class="nav-item logout">{aic("logout")}<span>Sign Out</span></a></nav>')
    return "\n".join(o)

def topbar(title, crumb, right=""):
    return f'''<div class="topbar"><div><div class="crumb">{crumb}</div><h1>{title}</h1></div>
  <div class="topbar-right">{right}<span class="pill-ctl">{aic("cal")} 4 Dec 2026</span><span class="icon-btn">{aic("bell")}<span class="dot"></span></span>
  <span class="admin-chip"><span class="admin-avatar">RS</span><span><span class="admin-chip-name">Rahul Sharma</span><br><span class="admin-chip-role">Operations Admin</span></span></span></div></div>'''

EXTRA_CSS = """
.badge.new{background:var(--info-bg);color:var(--info-ink)}
.badge.review{background:var(--indigo-bg);color:var(--indigo)}
.badge.docs{background:var(--warning-bg);color:var(--warning-ink)}
.badge.recv{background:var(--teal-bg);color:var(--teal)}
.badge.proc{background:var(--accent-soft);color:var(--accent-ink)}
.badge.ok{background:var(--success-bg);color:var(--success-ink)}
.badge.rej{background:var(--danger-bg);color:var(--danger-ink)}
.badge.can{background:var(--surface-3);color:var(--muted)}
.kpis.k7{grid-template-columns:repeat(7,1fr);gap:12px}
.kpis.k7 .kpi{padding:14px}.kpis.k7 .kpi-val{font-size:24px}
.flag{width:22px;height:15px;border-radius:3px;object-fit:cover;vertical-align:-3px;margin-right:7px;box-shadow:0 0 0 1px rgba(0,0,0,.08)}
.bar-row{display:flex;align-items:center;gap:12px;padding:7px 0;font-size:12.5px}
.bar-row .nm{width:150px;font-weight:600;color:var(--text-2);display:flex;align-items:center}
.bar-row .tr{flex:1;height:10px;border-radius:6px;background:var(--surface-3);overflow:hidden}
.bar-row .tr span{display:block;height:100%;border-radius:6px;background:linear-gradient(90deg,var(--violet-400),var(--violet-600))}
.bar-row .n{width:34px;text-align:right;font-weight:800}
.feed{display:flex;flex-direction:column}
.feed-i{display:flex;gap:11px;padding:10px 0;border-bottom:1px solid var(--border);font-size:12.5px;color:var(--text-2)}
.feed-i:last-child{border-bottom:0}
.feed-i .av{width:30px;height:30px;border-radius:50%;flex:0 0 auto;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:11px}
.feed-i b{color:var(--text)} .feed-i small{display:block;color:var(--muted);font-size:11px;margin-top:2px}
.cards.c3{grid-template-columns:1.65fr 1fr 1fr}
.sidebar{height:auto!important;min-height:100vh;position:relative!important;align-self:stretch}
.thumb{width:58px;height:38px;border-radius:8px;object-fit:cover;background:var(--surface-3)}
.thumb.ph{display:inline-flex;align-items:center;justify-content:center;font-size:9px;color:var(--muted);font-weight:700;border:1px dashed var(--border-strong)}
.d-layout{display:grid;grid-template-columns:1fr 360px;gap:20px;align-items:start}
.sec-panel{background:var(--surface);border:1px solid var(--border);border-radius:var(--r-lg);box-shadow:var(--shadow-card);margin-bottom:16px;overflow:hidden}
.sec-panel .sh{display:flex;align-items:center;gap:10px;padding:13px 18px;border-bottom:1px solid var(--border);background:var(--surface-2)}
.sec-panel .sh .no{width:24px;height:24px;border-radius:7px;background:var(--accent-soft);color:var(--accent-ink);font-weight:800;font-size:11.5px;display:flex;align-items:center;justify-content:center}
.sec-panel .sh h3{margin:0;font-size:14px;font-weight:800}
.sec-panel .sh .r{margin-left:auto}
.sec-panel .sb{padding:16px 18px}
.detail-grid.g4{grid-template-columns:repeat(4,1fr);margin-bottom:0}
.docrow{display:flex;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid var(--border);font-size:12.8px}
.docrow:last-child{border-bottom:0}
.docrow .fi{width:34px;height:34px;border-radius:9px;display:flex;align-items:center;justify-content:center;background:var(--accent-soft);color:var(--accent-ink);font-size:10px;font-weight:800}
.docrow b{color:var(--text)} .docrow small{display:block;color:var(--muted);font-size:11px}
.docrow .rr{margin-left:auto;display:flex;gap:6px;align-items:center}
.status-card{background:var(--surface);border:1px solid var(--border);border-radius:var(--r-lg);box-shadow:var(--shadow-card);padding:18px;margin-bottom:16px}
.status-card h3{margin:0 0 12px;font-size:14px;font-weight:800}
.pipe{display:flex;flex-direction:column;gap:2px;margin-bottom:12px}
.pipe .p{display:flex;align-items:center;gap:10px;padding:7px 10px;border-radius:10px;font-size:12.5px;font-weight:600;color:var(--muted)}
.pipe .p i{width:18px;height:18px;border-radius:50%;border:2px solid var(--border-strong);flex:0 0 auto;font-style:normal;display:flex;align-items:center;justify-content:center;font-size:10px;color:#fff}
.pipe .p.done{color:var(--text-2)} .pipe .p.done i{background:var(--success);border-color:var(--success)}
.pipe .p.cur{background:var(--warning-bg);color:var(--warning-ink);font-weight:800} .pipe .p.cur i{border-color:var(--warning);background:var(--warning)}
.hist{position:relative;padding-left:20px}
.hist::before{content:"";position:absolute;left:6px;top:4px;bottom:4px;width:2px;background:var(--border)}
.hist .h{position:relative;padding-bottom:12px;font-size:12.3px;color:var(--text-2)}
.hist .h::before{content:"";position:absolute;left:-19px;top:4px;width:10px;height:10px;border-radius:50%;background:var(--surface);border:2px solid var(--violet-400)}
.hist .h b{color:var(--text)} .hist .h small{display:block;color:var(--muted);font-size:11px}
.notebox{border:1px solid var(--border);border-radius:var(--r-md);padding:11px 13px;margin-bottom:10px;background:var(--surface-2);font-size:12.5px;color:var(--text-2)}
.notebox .who{font-size:11px;color:var(--muted);font-weight:700;margin-bottom:4px;display:flex;gap:6px;align-items:center}
.notebox.internal{border-left:3px solid var(--violet-400)}
.notebox.customer{border-left:3px solid var(--warning)}
textarea.na{width:100%;min-height:74px;border:1px solid var(--border-strong);border-radius:var(--r-md);padding:10px 12px;font-family:inherit;font-size:12.5px;resize:none}
.req-grid{display:grid;grid-template-columns:260px 1fr;gap:18px;align-items:start}
.tree{background:var(--surface);border:1px solid var(--border);border-radius:var(--r-lg);box-shadow:var(--shadow-card);padding:12px}
.tree .t{display:flex;align-items:center;gap:8px;padding:8px 10px;border-radius:10px;font-size:12.8px;font-weight:600;color:var(--text-2)}
.tree .t.sub{padding-left:34px;font-weight:500;font-size:12.3px}
.tree .t.on{background:var(--accent-soft);color:var(--accent-ink);font-weight:800}
.tree .t .c{margin-left:auto;font-size:11px;color:var(--muted);font-weight:700}
.drawer{position:fixed;top:0;right:0;bottom:0;width:520px;background:var(--surface);box-shadow:-20px 0 60px rgba(11,16,32,.25);z-index:60;display:flex;flex-direction:column}
.drawer .modal-body{overflow:auto;flex:1}
.mand{display:inline-flex;border:1px solid var(--border-strong);border-radius:9px;overflow:hidden;font-size:11px;font-weight:800}
.mand span{padding:5px 10px;color:var(--muted)} .mand span.on{background:var(--accent);color:#fff}
.mand.opt span.on{background:var(--surface-3);color:var(--text-2)}
body{position:relative}.overlay{position:absolute!important}.drawer{position:absolute!important}
"""

def admin_page(active, title, crumb, content, overlay="", h=1150, right=""):
    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=1440">
<title>{title} — Visa Admin Mockup</title>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<style>{ADMIN_CSS}{EXTRA_CSS}body{{min-height:{h}px}}.ic{{width:18px;height:18px;stroke:currentColor;stroke-width:2;fill:none;stroke-linecap:round;stroke-linejoin:round}}</style>
</head><body><div class="layout">{sidebar(active)}<div class="main">{topbar(title, crumb, right)}<div class="content">{content}</div></div></div>{overlay}</body></html>'''

def btn(t, cls="btn-ghost", i=None, sm=False):
    return f'<span class="btn {cls}{" btn-sm" if sm else ""}">{aic(i) if i else ""}{t}</span>'
def badge(t, c): return f'<span class="badge {c}"><span class="b-dot"></span>{t}</span>'
STATUS = {"New":"new","Under Review":"review","Documents Pending":"docs","Documents Received":"recv","Processing":"proc","Approved":"ok","Rejected":"rej","Cancelled":"can"}
def st(s): return badge(s, STATUS[s])
def table(heads, rows):
    th = "".join(f'<th class="{c}">{h}</th>' for h,c in heads)
    tb = "".join("<tr>"+"".join(f'<td class="{c}">{v}</td>' for v,c in r)+"</tr>" for r in rows)
    return f'<div class="table-wrap"><table><thead><tr>{th}</tr></thead><tbody>{tb}</tbody></table></div>'
def kpi(i, tone, label, val, delta=None):
    d = f'<span class="kpi-delta {delta[0]}">{delta[1]}</span>' if delta else ''
    return f'<div class="kpi"><span class="kpi-ic {tone}">{aic(i)}</span><span class="kpi-label">{label}</span><span class="kpi-val">{val}</span>{d}</div>'
def fl(cc): return f'<img class="flag" src="{flag(cc,40)}">'

ENQ = [
 ("JPW-VISA-261204-0142","Priya Sharma","priya.sharma@example.com","sg","Singapore","Tourist 30D · Single",2,"12 Jan 2027","04 Dec 2026","+91 98480 22310","New"),
 ("JPW-VISA-261203-0139","Mohammed Irfan","irfan.m@example.com","ae","Dubai (UAE)","Tourist 60D · Single",4,"20 Dec 2026","03 Dec 2026","+91 99592 41108","Under Review"),
 ("JPW-VISA-261203-0137","Ananya Reddy","ananya.r@example.com","th","Thailand","Tourist 30D · Single",2,"28 Dec 2026","03 Dec 2026","+91 90003 77812","Documents Pending"),
 ("JPW-VISA-261202-0131","Karthik Rao","karthik.rao@example.com","gb","United Kingdom","Standard Visitor 6M",1,"15 Feb 2027","02 Dec 2026","+91 98661 30045","Documents Received"),
 ("JPW-VISA-261201-0126","Sneha Kulkarni","sneha.k@example.com","sg","Singapore","Business 30D · Single",1,"09 Dec 2026","01 Dec 2026","+91 97010 55219","Processing"),
 ("JPW-VISA-261130-0119","Vikram Singh","vikram.s@example.com","ae","Dubai (UAE)","Tourist 30D · Single",3,"05 Dec 2026","30 Nov 2026","+91 98490 11872","Approved"),
 ("JPW-VISA-261129-0114","Fatima Begum","fatima.b@example.com","my","Malaysia","Tourist 30D · Single",2,"18 Dec 2026","29 Nov 2026","+91 94400 62301","Approved"),
 ("JPW-VISA-261128-0108","Rohan Mehta","rohan.m@example.com","au","Australia","Visitor 1 Year · Multiple",2,"10 Mar 2027","28 Nov 2026","+91 99080 27716","Rejected"),
 ("JPW-VISA-261127-0102","Lakshmi Iyer","lakshmi.i@example.com","id","Bali (Indonesia)","e-VOA 30D",2,"22 Dec 2026","27 Nov 2026","+91 98855 40920","Cancelled"),
]

# ================================================================== 07 VISA DASHBOARD
recent = table([("Enquiry",""),("Applicant",""),("Destination",""),("Status",""),("Submitted","")],
  [((f'<strong>…{e[0][-4:]}</strong>',""),(f'<strong>{e[1]}</strong>',""),(fl(e[3])+e[4],""),(st(e[10]),""),(e[8],"")) for e in ENQ[:6]])
bars = [("ae","Dubai (UAE)",38),("sg","Singapore",31),("th","Thailand",22),("my","Malaysia",14),("gb","United Kingdom",9),("au","Australia",7),("id","Bali (Indonesia)",5)]
bar_html = "".join(f'<div class="bar-row"><span class="nm">{fl(c)}{n}</span><span class="tr"><span style="width:{v/38*100:.0f}%"></span></span><span class="n">{v}</span></div>' for c,n,v in bars)
donut_parts = [("New",14,"#38BDF8"),("Under Review",19,"#6366F1"),("Documents Pending",12,"#F59E0B"),("Documents Received",8,"#0EA5A5"),("Processing",16,"#6D5DF6"),("Approved",42,"#22C55E"),("Rejected",9,"#EF4444"),("Cancelled",6,"#94A3B8")]
tot = sum(p[1] for p in donut_parts); acc = 0; segs = ""
for n,v,c in donut_parts:
    L = 2*3.14159*58; dash = v/tot*L
    segs += f'<circle cx="80" cy="80" r="58" fill="none" stroke="{c}" stroke-width="20" stroke-dasharray="{dash:.1f} {L-dash:.1f}" stroke-dashoffset="{-acc:.1f}" transform="rotate(-90 80 80)"/>'
    acc += dash
legend = "".join(f'<li><span class="dot" style="background:{c}"></span><span class="lab">{n}</span><span class="val">{v}</span><span class="shr">{v/tot*100:.0f}%</span></li>' for n,v,c in donut_parts)
feed = [("PS","#E0F2FE","#0369A1","<b>Priya Sharma</b> submitted a Singapore enquiry (2 travellers)","2 min ago"),
        ("RS","#EDE9FE","#5B4AE3","<b>Rahul S.</b> moved <b>…0139</b> to Under Review","25 min ago"),
        ("AN","#FEF3C7","#B45309","<b>Anita N.</b> requested 2 documents on <b>…0137</b>","1 h ago"),
        ("KR","#CCFBF1","#0F766E","<b>Karthik Rao</b> uploaded bank statement for <b>…0131</b>","3 h ago"),
        ("RS","#DCFCE7","#15803D","<b>Rahul S.</b> marked <b>…0119</b> Approved","Yesterday")]
feed_html = "".join(f'<div class="feed-i"><span class="av" style="background:{b};color:{c}">{a}</span><div>{t}<small>{w}</small></div></div>' for a,b,c,t,w in feed)

dash = f'''<div class="kpis k7">
  {kpi("enq","indigo","Total enquiries","126",("up","▲ 18% vs Nov"))}
  {kpi("bell","blue","New","14",("up","5 today"))}
  {kpi("eye","indigo","Under review","19")}
  {kpi("hourglass","amber","Documents pending","12",("down","3 overdue"))}
  {kpi("refund","teal","Processing","16")}
  {kpi("check","green","Approved","42")}
  {kpi("x","red","Rejected","9")}
</div>
<div class="cards c3">
  <div class="card"><div class="card-head"><span class="card-ic indigo">{aic("enq")}</span><h3>Recent visa enquiries</h3><span class="card-link">View all →</span></div>{recent}</div>
  <div class="card"><div class="card-head"><span class="card-ic blue">{aic("bars")}</span><h3>Enquiry status overview</h3></div>
    <div class="donut" style="flex-direction:column;gap:14px"><svg viewBox="0 0 160 160">{segs}<text x="80" y="82" class="donut-num">{tot}</text><text x="80" y="100" class="donut-cap">enquiries</text></svg><ul class="legend" style="width:100%">{legend}</ul></div></div>
  <div><div class="card" style="margin-bottom:16px"><div class="card-head"><span class="card-ic teal">{aic("world")}</span><h3>By destination</h3><span class="card-link">Last 30 days</span></div>{bar_html}</div>
    <div class="card"><div class="card-head"><span class="card-ic amber">{aic("activity")}</span><h3>Recent activity</h3></div><div class="feed">{feed_html}</div></div></div>
</div>'''
add("07-admin-visa-dashboard.html", admin_page("visa-dash","Visa Dashboard","B2C Management › Visa Management", dash, h=1100,
    right=f'<span class="pill-ctl">{aic("filter")} Last 30 days</span>'))

# ================================================================== 08 ENQUIRIES TABLE
rows = []
for e in ENQ:
    rows.append(((f'<strong>{e[0]}</strong>',""),(f'<strong>{e[1]}</strong><span class="cell-sub">{e[2]}</span>',""),(fl(e[3])+e[4],""),(e[5],""),(str(e[6]),"num"),
                 (e[7],""),(e[8],""),(e[9],""),(st(e[10]),""),
                 (f'<div class="row-actions">{btn("View","btn-soft","eye",True)}{btn("","btn-ghost","edit",True)}{btn("Status","btn-ghost",None,True)}</div>',"")))
tabs = '<div class="ops-tabs">' + "".join(f'<span class="ops-tab {"active" if i==0 else ""}">{t}<span class="cnt">{c}</span></span>' for i,(t,c) in enumerate([("All",126),("New",14),("Under Review",19),("Documents Pending",12),("Documents Received",8),("Processing",16),("Approved",42),("Rejected",9),("Cancelled",6)])) + '</div>'
enq = f'''<div class="panel">
  <div class="panel-head"><h2>Visa enquiries</h2><span class="panel-sub">Manual enquiries submitted from the website · no external visa API</span><span class="spacer"></span>{btn("Export CSV","btn-ghost","download")}{btn("New enquiry","btn-primary","plus")}</div>
  {tabs}
  <div class="filter-bar" style="margin-top:14px">
    <input type="text" placeholder="Search enquiry ID, applicant, email or mobile">
    <select class="status-select"><option>All destinations</option></select>
    <select class="status-select"><option>All visa types</option></select>
    <select class="status-select"><option>Any status</option></select>
    <span class="pill-ctl">{aic("cal")} Submitted: 1 Nov – 4 Dec</span>
    <span class="pill-ctl">{aic("plane")} Travel: any date</span>
    <span style="margin-left:auto;font-size:12px;font-weight:700;color:var(--accent-ink)">Clear filters</span>
  </div>
  {table([("Enquiry ID",""),("Applicant",""),("Destination",""),("Visa type",""),("Trav.","num"),("Travel date",""),("Submitted",""),("Contact",""),("Status",""),("Actions","num")], rows)}
  <div class="pagination"><span class="pg-info">Showing 1–9 of 126 enquiries</span><span class="pg">‹</span><span class="pg active">1</span><span class="pg">2</span><span class="pg">3</span><span class="pg">…</span><span class="pg">14</span><span class="pg">›</span></div>
</div>'''
add("08-admin-visa-enquiries.html", admin_page("visa-enq","Visa Enquiries","B2C Management › Visa Management", enq, h=1000))

# ================================================================== 09 ENQUIRY DETAIL
def info(lbl, v): return f'<div class="info-item"><label>{lbl}</label><div class="v">{v}</div></div>'
def secp(n, t, body, r=""): return f'<div class="sec-panel"><div class="sh"><span class="no">{n}</span><h3>{t}</h3><span class="r">{r}</span></div><div class="sb">{body}</div></div>'
docs = [("PDF","Passport front page","passport_front.pdf · 1.2 MB",badge("Verified","ok")),
        ("JPG","Passport back page","passport_back.jpg · 860 KB",badge("Verified","ok")),
        ("PNG","Applicant photograph","photo.png · 420 KB",badge("Re-upload requested","docs")),
        ("PDF","Bank statement (3 months)","statement_sep-nov.pdf · 3.4 MB",badge("Pending review","new")),
        ("—","Flight itinerary (optional)","Not uploaded",badge("Optional","can"))]
docs_html = "".join(f'<div class="docrow"><span class="fi">{a}</span><div><b>{b}</b><small>{c}</small></div><div class="rr">{d}{btn("View","btn-ghost","eye",True) if a!="—" else ""}{btn("","btn-ghost","download",True) if a!="—" else ""}</div></div>' for a,b,c,d in docs)
pipe = [("New","done"),("Under Review","done"),("Documents Pending","cur"),("Documents Received",""),("Processing",""),("Approved / Rejected","")]
pipe_html = "".join(f'<div class="p {s}"><i>{"✓" if s=="done" else ""}</i>{t}</div>' for t,s in pipe)
detail_admin = f'''<div style="display:flex;align-items:center;gap:12px;margin-bottom:16px">
  {btn("Back to enquiries","btn-ghost","back")}
  <div><div style="font-size:18px;font-weight:800">JPW-VISA-261203-0137 · Ananya Reddy</div><div style="font-size:12px;color:var(--muted)">{fl("th")}Thailand · Tourist 30 Days · Single Entry · 2 travellers · submitted 03 Dec 2026, 6:14 PM</div></div>
  <span style="margin-left:auto;display:flex;gap:8px">{st("Documents Pending")}{btn("Request documents","btn-soft","send")}{btn("Update status","btn-primary","refund")}</span>
</div>
<div class="ops-tabs" style="margin-bottom:16px"><span class="ops-tab active">Traveller 1 · Ananya Reddy</span><span class="ops-tab">Traveller 2 · Suresh Reddy</span></div>
<div class="d-layout"><div>
  {secp(1,"Visa details",f'<div class="detail-grid g4">{info("Destination",fl("th")+"Thailand")}{info("Visa type","Tourist")}{info("Duration","30 Days")}{info("Entry","Single")}{info("Travellers","2 Adults")}{info("Indicative fee","Price on request")}{info("Processing","5–7 working days")}{info("Source","Website · /visa/thailand")}</div>')}
  {secp(2,"Personal information",f'<div class="detail-grid g4">{info("Full name","Ananya Reddy")}{info("Date of birth","09 Aug 1994 (32)")}{info("Gender","Female")}{info("Marital status","Married")}{info("Nationality","Indian")}{info("Residence","India")}{info("Place of birth","Vijayawada")}</div>')}
  {secp(3,"Passport information",f'<div class="detail-grid g4">{info("Passport no.","T7720418")}{info("Type","Ordinary")}{info("Issued","14 Jan 2019 · India")}{info("Expiry",f"13 Jan 2029 {badge(chr(10003)+' valid','ok')}")}{info("Previous passport","—")}</div>')}
  {secp(4,"Travel information",f'<div class="detail-grid g4">{info("Arrival","28 Dec 2026")}{info("Departure","04 Jan 2027")}{info("Stay","8 days")}{info("Purpose","Tourism / holiday")}{info("Accommodation","Hilton Patong, Phuket")}{info("Travel history","UAE 2023 · Singapore 2024")}</div>')}
  {secp(5,"Contact information",f'<div class="detail-grid g4">{info("Email","ananya.r@example.com")}{info("Mobile","+91 90003 77812")}{info("WhatsApp","Same as mobile")}{info("City / State","Hyderabad, Telangana")}{info("Address","H.No 8-2-293, Jubilee Hills")}{info("Postal code","500033")}{info("Country","India")}</div>', btn("Call","btn-ghost","phone",True)+" "+btn("WhatsApp","btn-ghost","whatsapp",True))}
  {secp(6,"Employment information",f'<div class="detail-grid g4">{info("Type","Salaried")}{info("Company","Deloitte India")}{info("Designation","Consultant")}{info("Monthly income","₹ 1–2 lakh")}{info("Sponsor","—")}</div>')}
  {secp(7,"Uploaded documents",docs_html, btn("Download all (ZIP)","btn-ghost","download",True))}
</div>
<div>
  <div class="status-card"><h3>Enquiry status</h3><div class="pipe">{pipe_html}</div>
    <div class="field"><label>Change status to</label><select class="select" style="width:100%"><option>Documents Received</option></select></div>
    <div class="field"><label>Message to customer <span class="hint">(optional · sent by email &amp; WhatsApp)</span></label><textarea class="na">Thanks Ananya, we have received your documents and will begin processing.</textarea></div>
    <div style="display:flex;gap:8px">{btn("Save status","btn-primary","check")}{btn("Reject","btn-danger",None)}</div></div>
  <div class="status-card"><h3 style="display:flex">Admin notes <span style="margin-left:auto;font-size:11px;color:var(--muted);font-weight:600">Internal · not visible to customer</span></h3>
    <div class="notebox internal"><div class="who">{aic("note")} Rahul S. · 03 Dec, 7:02 PM</div>Photo has a coloured background — asked for re-upload. Bank statement balance looks fine.</div>
    <div class="notebox customer"><div class="who">{aic("send")} Documents requested · 03 Dec, 7:05 PM</div>Applicant photograph (white background) · Hotel booking for 2 travellers</div>
    <textarea class="na" placeholder="Add an internal note…"></textarea><div style="margin-top:8px">{btn("Add note","btn-soft","plus",True)}</div></div>
  <div class="status-card"><h3>Status history</h3><div class="hist">
    <div class="h"><b>Documents Pending</b> · Rahul S.<small>03 Dec 2026, 7:05 PM — 2 documents requested</small></div>
    <div class="h"><b>Under Review</b> · Rahul S.<small>03 Dec 2026, 6:40 PM — assigned to self</small></div>
    <div class="h"><b>New</b> · Website<small>03 Dec 2026, 6:14 PM — enquiry submitted</small></div></div></div>
</div></div>'''
add("09-admin-enquiry-detail.html", admin_page("visa-enq","Visa Enquiry","B2C Management › Visa Enquiries › JPW-VISA-261203-0137", detail_admin, h=1700))

# ================================================================== 10 REQUEST DOCS / STATUS MODAL
modal = f'''<div class="overlay"><div class="modal md">
  <div class="modal-head"><span class="card-ic amber">{aic("send")}</span><div><h3>Request additional documents</h3><div class="panel-sub">JPW-VISA-261203-0137 · Ananya Reddy · Thailand</div></div><span class="modal-close">×</span></div>
  <div class="modal-body">
    <div class="section-title">Pick from this visa type's requirements</div>
    <div class="checklist" style="margin-bottom:14px">
      <div class="ck"><span class="cb" style="width:18px;height:18px;border-radius:5px;background:var(--accent);display:inline-flex;align-items:center;justify-content:center;color:#fff">{aic("check")}</span>Applicant photograph — white background, 35×45 mm</div>
      <div class="ck"><span style="width:18px;height:18px;border-radius:5px;background:var(--accent);display:inline-flex;align-items:center;justify-content:center;color:#fff">{aic("check")}</span>Hotel booking — all nights, both travellers</div>
      <div class="ck"><span style="width:18px;height:18px;border-radius:5px;border:1.5px solid var(--border-strong);display:inline-block"></span>Return flight ticket</div>
      <div class="ck"><span style="width:18px;height:18px;border-radius:5px;border:1.5px solid var(--border-strong);display:inline-block"></span>Employment proof</div>
    </div>
    <div class="field"><label>Other document <span class="hint">(free text)</span></label><input value="" placeholder="e.g. Marriage certificate"></div>
    <div class="field"><label>Message to customer</label><textarea style="min-height:90px">Hi Ananya, to continue with your Thailand visa please upload the items below from the link in this message. Reply here if you need help.</textarea></div>
    <div class="form-grid"><div class="field"><label>Send via</label><div class="pill-group"><span class="pill on">Email</span><span class="pill on">WhatsApp</span><span class="pill">SMS</span></div></div>
      <div class="field"><label>Reply-by date</label><input value="07 Dec 2026"></div></div>
    <div class="note-box">{aic("info")}<span>Status will move to <b>Documents Pending</b> and the request is logged in status history.</span></div>
  </div>
  <div class="modal-foot">{btn("Cancel")}{btn("Send request","btn-primary","send")}</div>
</div></div>'''
add("10-admin-request-documents.html", admin_page("visa-enq","Visa Enquiries","B2C Management › Visa Management", enq, overlay=modal, h=1000))

# ================================================================== 11 DESTINATIONS
drows = []
for code,name,cc,tag,im,n,price in DEST + [("saudi","Saudi Arabia","sa","Umrah &amp; tourist e-visas",None,0,None)]:
    th = f'<img class="thumb" src="{img(im,"480")}">' if im else '<span class="thumb ph">No image</span>'
    on = n > 0
    drows.append(((f'<img src="{flag(cc,40)}" style="width:30px;height:20px;border-radius:3px;object-fit:cover">',""),(f'<strong>{name}</strong><span class="cell-sub">/visa/{code}</span>',""),(th,""),
                  (tag,""),(str(n),"num"),(f'<span class="toggle{"" if on else " off"}" style="display:inline-block;vertical-align:middle"></span> <span style="font-size:12px;font-weight:700;margin-left:6px">{"Live" if on else "Hidden"}</span>',""),
                  ("★ Trending" if code in ("singapore","uae","thailand","indonesia") else "—",""),
                  (f'<div class="row-actions">{btn("Edit","btn-ghost","edit",True)}{btn("Visa types","btn-soft","layers",True)}</div>',"")))
dest_page = f'''<div class="mini-kpis" style="margin-bottom:18px">
  <div class="mini-kpi"><span class="mk-lab">Destinations</span><span class="mk-val">9</span></div>
  <div class="mini-kpi"><span class="mk-lab">Live on website</span><span class="mk-val">8</span></div>
  <div class="mini-kpi"><span class="mk-lab">Trending (homepage)</span><span class="mk-val">4</span></div>
  <div class="mini-kpi"><span class="mk-lab">Missing images</span><span class="mk-val" style="color:var(--warning-ink)">4</span></div></div>
<div class="panel"><div class="panel-head"><h2>Visa destinations</h2><span class="panel-sub">Countries shown in search, trending cards and destination pages</span><span class="spacer"></span>{btn("Add destination","btn-primary","plus")}</div>
  <div class="filter-bar"><input type="text" placeholder="Search country"><select class="status-select"><option>All regions</option></select><select class="status-select"><option>Any availability</option></select></div>
  {table([("Flag",""),("Country",""),("Image",""),("Description",""),("Visa types","num"),("Availability",""),("Trending",""),("Actions","num")], drows)}</div>'''
dmodal = f'''<div class="drawer"><div class="modal-head"><span class="card-ic teal">{aic("world")}</span><h3>Edit destination · Singapore</h3><span class="modal-close">×</span></div>
  <div class="modal-body">
    <div class="form-grid"><div class="field"><label>Country</label><select><option>Singapore</option></select></div><div class="field"><label>URL slug</label><input value="singapore"></div></div>
    <div class="field"><label>Region</label><div class="pill-group"><span class="pill on">Asia</span><span class="pill">Middle East</span><span class="pill">Europe</span><span class="pill">Oceania</span><span class="pill">Americas</span></div></div>
    <div class="field"><label>Destination image</label><div style="display:flex;gap:12px;align-items:center"><img src="{img("singapore","480")}" style="width:150px;height:92px;border-radius:12px;object-fit:cover">{btn("Replace","btn-ghost","upload",True)}<span class="hint">JPG/WEBP · 1600 px wide</span></div></div>
    <div class="field"><label>Short description <span class="hint">(cards &amp; autocomplete)</span></label><input value="Marina Bay, Sentosa &amp; Gardens by the Bay"></div>
    <div class="field"><label>Introduction <span class="hint">(destination banner)</span></label><textarea style="min-height:84px">A compact city-state of gardens, food and skyline. Indian passport holders need a visa arranged before travel — our visa desk prepares your file and guides you end-to-end.</textarea></div>
    <div class="form-grid"><div class="field"><label>Banner fact · processing</label><input value="3–5 working days"></div><div class="field"><label>Banner fact · passport</label><input value="6+ months recommended"></div></div>
    <div style="display:flex;flex-direction:column;gap:12px;margin-top:6px">
      <div style="display:flex;align-items:center;gap:10px"><span class="toggle"></span><b style="font-size:13px">Available on website</b></div>
      <div style="display:flex;align-items:center;gap:10px"><span class="toggle"></span><b style="font-size:13px">Show in Trending destinations</b><span class="hint" style="margin-left:auto">Order: 2</span></div></div>
  </div><div class="modal-foot">{btn("Cancel")}{btn("Save destination","btn-primary","check")}</div></div>
<div class="overlay" style="z-index:55;background:rgba(11,16,32,.35)"></div>'''
add("11-admin-visa-destinations.html", admin_page("visa-dest","Visa Destinations","B2C Management › Visa Management", dest_page, overlay=dmodal, h=1050))

# ================================================================== 12 VISA TYPES
VT = [("sg","Singapore","30 Days Tourist Visa","30 Days","Single","Up to 30 days","3–5 working days","₹ 3,499",6,True),
      ("sg","Singapore","30 Days Tourist Visa","Up to 2 years","Multiple","30 days / visit","5–7 working days","On request",7,True),
      ("sg","Singapore","Business Visa","30 Days","Single","Up to 30 days","5–7 working days","On request",6,True),
      ("ae","Dubai (UAE)","30 Days Tourist Visa","30 Days","Single","Up to 30 days","3–4 working days","₹ 6,999",5,True),
      ("ae","Dubai (UAE)","60 Days Tourist Visa","60 Days","Single","Up to 60 days","3–4 working days","₹ 11,499",5,True),
      ("ae","Dubai (UAE)","90 Days Tourist Visa","90 Days","Multiple","Up to 90 days","5–7 working days","On request",6,False),
      ("th","Thailand","30 Days Tourist Visa","30 Days","Single","Up to 30 days","5–7 working days","On request",6,True),
      ("gb","United Kingdom","Standard Visitor Visa","6 Months","Multiple","Up to 6 months","15–20 working days","On request",9,True),
      ("au","Australia","Visitor Visa (subclass 600)","1 Year","Multiple","Up to 3 months / visit","20–30 working days","On request",9,True)]
vrows = [((fl(c)+n,""),(f'<strong>{t}</strong>',""),(d,""),(badge(e,"accent" if e=="Multiple" else "can"),""),(s,""),(p,""),(f'<strong>{pr}</strong>' if pr.startswith("₹") else f'<span style="color:var(--muted)">{pr}</span>',""),
          (f'{dc} docs',""),(f'<span class="toggle{"" if a else " off"}" style="display:inline-block"></span>',""),(f'<div class="row-actions">{btn("Edit","btn-ghost","edit",True)}</div>',"")) for c,n,t,d,e,s,p,pr,dc,a in VT]
vt_page = f'''<div class="panel"><div class="panel-head"><h2>Visa types</h2><span class="panel-sub">Configure the visa cards shown on each destination page — durations differ by country</span><span class="spacer"></span>{btn("Add visa type","btn-primary","plus")}</div>
  <div class="filter-bar"><input type="text" placeholder="Search visa type"><select class="status-select"><option>All destinations</option></select><select class="status-select"><option>Any entry type</option></select><select class="status-select"><option>Active &amp; inactive</option></select></div>
  {table([("Destination",""),("Visa type",""),("Duration",""),("Entry",""),("Stay",""),("Processing (indicative)",""),("Price",""),("Documents",""),("Active",""),("","num")], vrows)}</div>'''
vmodal = f'''<div class="overlay"><div class="modal lg">
  <div class="modal-head"><span class="card-ic indigo">{aic("layers")}</span><div><h3>Edit visa type</h3><div class="panel-sub">Singapore · 30 Days Tourist Visa (Single Entry)</div></div><span class="modal-close">×</span></div>
  <div class="modal-body"><div class="form-grid">
    <div class="field"><label>Destination</label><select><option>Singapore</option></select></div>
    <div class="field"><label>Visa type name</label><input value="30 Days Tourist Visa"></div>
    <div class="field"><label>Category</label><div class="pill-group"><span class="pill on">Tourist</span><span class="pill">Business</span><span class="pill">Transit</span><span class="pill">Student</span><span class="pill">Family visit</span></div></div>
    <div class="field"><label>Duration</label><div class="pill-group"><span class="pill on">30 Days</span><span class="pill">60 Days</span><span class="pill">90 Days</span><span class="pill">6 Months</span><span class="pill">1 Year</span><span class="pill">Custom…</span></div></div>
    <div class="field"><label>Entry type</label><div class="pill-group"><span class="pill on">Single Entry</span><span class="pill">Multiple Entry</span><span class="pill">Not applicable</span></div></div>
    <div class="field"><label>Stay duration</label><input value="Up to 30 days"></div>
    <div class="field"><label>Indicative processing time</label><input value="3–5 working days"><span class="hint">Always shown to customers as “indicative”.</span></div>
    <div class="field"><label>Price per traveller <span class="hint">(optional — leave blank for “Price on request”)</span></label><input value="₹ 3,499"></div>
    <div class="field col-2"><label>Description</label><textarea style="min-height:64px">Single-entry tourist e-visa for short holidays. Our team prepares and submits your file.</textarea></div>
    <div class="field col-2"><label>Required documents <span class="hint">(from Document Requirements)</span></label><div class="pill-group">
      <span class="pill on">Passport front ✕</span><span class="pill on">Passport back ✕</span><span class="pill on">Photograph ✕</span><span class="pill on">Bank statement 3 mo ✕</span><span class="pill">Flight itinerary · optional ✕</span><span class="pill">Hotel booking · optional ✕</span><span class="pill" style="border-style:dashed;color:var(--accent-ink)">+ Add</span></div></div>
  </div>
  <div style="display:flex;align-items:center;gap:10px"><span class="toggle"></span><b style="font-size:13px">Active — show on Singapore page</b><span style="margin-left:auto;display:flex;align-items:center;gap:10px"><span class="toggle off"></span><span style="font-size:13px;font-weight:700">Mark “Most chosen”</span></span></div></div>
  <div class="modal-foot">{btn("Cancel")}{btn("Save visa type","btn-primary","check")}</div></div></div>'''
add("12-admin-visa-types.html", admin_page("visa-types","Visa Types","B2C Management › Visa Management", vt_page, overlay=vmodal, h=1100))

# ================================================================== 13 DOCUMENT REQUIREMENTS
tree = f'''<div class="tree"><div class="section-title" style="padding:6px 10px 4px">Destination › visa type</div>
  <div class="t on">{fl("sg")}Singapore<span class="c">3</span></div>
  <div class="t sub on" style="background:var(--violet-100)">Tourist 30D · Single</div><div class="t sub">Tourist 30D · Multiple</div><div class="t sub">Business 30D · Single</div>
  <div class="t">{fl("ae")}Dubai (UAE)<span class="c">3</span></div><div class="t">{fl("th")}Thailand<span class="c">1</span></div>
  <div class="t">{fl("gb")}United Kingdom<span class="c">1</span></div><div class="t">{fl("au")}Australia<span class="c">1</span></div>
  <div class="t">{fl("my")}Malaysia<span class="c">2</span></div><div class="t">{fl("id")}Bali (Indonesia)<span class="c">1</span></div>
  <div style="border-top:1px solid var(--border);margin-top:8px;padding:10px 10px 4px"><div class="t" style="padding:0">{aic("listcheck")}Default set (all visas)</div></div></div>'''
REQ = [("Passport front page","Bio-data page, colour scan","PDF, JPG, PNG","5 MB",True,True),
       ("Passport back page","Last page with address","PDF, JPG, PNG","5 MB",True,True),
       ("Applicant photograph","35×45 mm, white background","JPG, PNG","2 MB",True,True),
       ("Bank statement","Last 3 months, bank-stamped","PDF","10 MB",True,True),
       ("Flight ticket / itinerary","Return or onward ticket","PDF, JPG, PNG","5 MB",False,True),
       ("Hotel booking","All nights of stay","PDF, JPG, PNG","5 MB",False,True),
       ("Employment proof","Salary slip / employer letter","PDF","5 MB",False,False),
       ("Additional documents","Anything else that helps","PDF, JPG, PNG","5 MB",False,True)]
rrows = [((f'<span style="color:var(--muted)">{aic("grip")}</span>',""),(f'<strong>{n}</strong><span class="cell-sub">{d}</span>',""),
          (f'<span class="mand{"" if m else " opt"}"><span class="{"on" if m else ""}">Mandatory</span><span class="{"" if m else "on"}">Optional</span></span>',""),
          (f,""),(s,""),(f'<span class="toggle{"" if on else " off"}" style="display:inline-block"></span>',""),
          (f'<div class="row-actions">{btn("Edit","btn-ghost","edit",True)}</div>',"")) for n,d,f,s,m,on in REQ]
req_page = f'''<div class="req-grid">{tree}<div class="panel">
  <div class="panel-head"><div><h2>{fl("sg")}Singapore · Tourist 30 Days · Single Entry</h2><div class="panel-sub">These slots appear in Section 7 of the customer form, in this order.</div></div><span class="spacer"></span>{btn("Copy from…","btn-ghost","layers")}{btn("Add requirement","btn-primary","plus")}</div>
  <div class="note-box">{aic("info")}<span>Mandatory documents show a red “Required” tag; customers can still submit without them — the enquiry then lands in <b>Documents Pending</b>.</span></div>
  {table([("",""),("Document",""),("Requirement",""),("Formats",""),("Max size",""),("Enabled",""),("","num")], rrows)}
  <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px">{btn("Discard changes")}{btn("Save requirements","btn-primary","check")}</div></div></div>'''
add("13-admin-document-requirements.html", admin_page("visa-docs","Document Requirements","B2C Management › Visa Management", req_page, h=1000))

# ================================================================== EXTRA STATES / SCREENS
# Landing — default state (no autocomplete), travellers popover open
FOCUS_INPUT = f'<div class="inp focus">{ic("search")}<span>Si</span><span style="border-left:1.5px solid var(--ink);height:18px;margin-left:-8px"></span><span class="caret">{ic("x")}</span></div>'
AC_BLOCK = f'''<div class="ac"><div class="ac-head">Countries we serve</div>{ac_html}
          <div class="ac-foot">Can't find your country? <b style="color:var(--gold-ink)">Send a general visa enquiry →</b></div></div>'''
TRAV_CLOSED = f'<div class="fl"><span class="lab">Travellers</span><div class="inp">{ic("users")}<span>2 Adults</span><span class="caret">{ic("chev")}</span></div></div>'
TRAV_OPEN = f'''<div class="fl"><span class="lab">Travellers</span><div class="inp focus">{ic("users")}<span>2 Adults, 1 Child</span><span class="caret">{ic("chev")}</span></div>
  <div class="pop">
    <div class="stepper"><div><b>Adults</b><small>12 years +</small></div><div class="stp"><i>−</i>2<i>+</i></div></div>
    <div class="stepper"><div><b>Children</b><small>2 – 11 years</small></div><div class="stp"><i>−</i>1<i>+</i></div></div>
    <div class="stepper"><div><b>Infants</b><small>Under 2 years</small></div><div class="stp"><i>−</i>0<i>+</i></div></div>
    <div style="font-size:11px;color:var(--muted);margin:8px 0 10px">Every traveller, including children, needs their own visa and passport.</div>
    <span class="btn-gold" style="width:100%;min-height:40px;padding:11px">Done</span></div></div>'''
assert FOCUS_INPUT in landing and AC_BLOCK in landing and TRAV_CLOSED in landing
landing_default = (landing.replace(FOCUS_INPUT, f'<div class="inp">{ic("search")}<span class="ph">Search a country — e.g. Singapore, Dubai</span></div>')
                          .replace(AC_BLOCK, "").replace(TRAV_CLOSED, TRAV_OPEN)
                          .replace('<article class="dest hover">', '<article class="dest">'))

# Destination page builder (second example: Dubai, a different visa set)
def dest_detail(name, cc, banner, intro, facts, cards, chips, gallery, crumb):
    fct = "".join(f'<div class="fact"><small>{a}</small><b>{b}</b></div>' for a,b in facts)
    gal = "".join(f'<div style="background-image:url(\'{loc(g)}\')"></div>' for g in gallery)
    ch = "".join(f'<span class="chip{" on" if i==0 else ""}">{c}</span>' for i,c in enumerate(chips))
    return f'''{b2c_header()}
<section class="d-banner" style="background-image:url('{img(banner)}')"><div class="wrap">
  <div class="crumbs">Home {ic("chevr")} Visa {ic("chevr")} <b>{crumb}</b></div>
  <h1><img src="{flag(cc,160)}">{name}</h1><p>{intro}</p><div class="facts">{fct}</div></div></section>
<div class="wrap">
  <div class="d-bar"><div class="seg"><small>Destination</small><b>{crumb}</b></div><div class="seg"><small>Travellers</small><b>4 Adults</b></div>
    <div class="seg"><small>Purpose</small><b>Tourism</b></div><span class="btn-line" style="margin-left:auto">{ic("edit")} Change</span></div>
  <section class="sec"><div class="layout-2"><div>
    <div class="sec-head"><div><div class="eyebrow">Visa types</div><h2>Choose your {crumb} visa</h2><p>Only the visa types our team currently handles for {crumb} are shown.</p></div></div>
    <div class="chips">{ch}</div><div class="vt-grid">{cards}</div></div>
    <aside><div class="side-card"><h4>Before you apply</h4>
      <div class="chk">{ic("check")}Passport valid for at least 6 months from your return date</div>
      <div class="chk">{ic("check")}Recent passport-size photo on a white background</div>
      <div class="chk">{ic("check")}Confirmed return ticket and hotel booking help</div></div>
      <div class="side-card dark"><h4 style="color:#fff">Talk to our visa desk</h4><p>Travelling as a family or group? We prepare every traveller's file together.</p>
      <div style="display:flex;gap:8px;margin-top:10px"><span class="btn-gold" style="padding:11px 14px">{ic("phone")} Call us</span><span class="btn-line" style="padding:11px 14px">{ic("whatsapp")} WhatsApp</span></div></div></aside>
  </div></section>
  <section class="sec"><div class="sec-head"><div><div class="eyebrow">Discover {crumb}</div><h2>Plan the rest of your trip</h2></div><span class="link">{crumb} hotels &amp; packages {ic("arrow")}</span></div>
    <div class="gallery">{gal}</div></section>
</div>{b2c_footer()}'''

UAE_DOCS = ["Passport front &amp; back","Photograph"]
dubai = dest_detail("Dubai","ae","dubai",
  "Skyline, desert and shopping capital of the UAE. Our visa desk arranges tourist visas for short breaks and longer family stays.",
  [("Visa types offered","4 options"),("Indicative processing","3–4 working days"),("Passport validity","6+ months recommended"),("Handled by","JackPots visa desk")],
  vtype("30 Days Tourist Visa","Tourist · e-Visa","30 Days","Single Entry","Up to 30 days","3–4 working days",UAE_DOCS,["Return ticket","Hotel booking"],"₹ 6,999","Most chosen",sel=True)
  + vtype("60 Days Tourist Visa","Tourist · e-Visa","60 Days","Single Entry","Up to 60 days","3–4 working days",UAE_DOCS,["Return ticket","Hotel booking"],"₹ 11,499")
  + vtype("90 Days Tourist Visa","Tourist · e-Visa","90 Days","Multiple Entry","Up to 90 days","5–7 working days",UAE_DOCS+["Bank statement (6 mo)"],["Sponsor letter"],None,icn="repeat")
  + vtype("1 Year Multiple Entry","Tourist · e-Visa","1 Year","Multiple Entry","Up to 90 days per visit","7–10 working days",UAE_DOCS+["Bank statement (6 mo)","Income proof"],[],None,"Frequent visitors",icn="repeat"),
  ["All (4)","30 Days","60 Days","90 Days","1 Year"],
  ["dubai__burj-khalifa","dubai__dubai-frame","dubai__al-fahidi-historical-district","dubai__atlantis-the-palm"], "Dubai (UAE)")

# Mobile — two rows of phone frames
def phone(p, c):
    return f'''<div style="text-align:center"><div style="width:410px;height:864px;border-radius:46px;background:#0b0f19;padding:10px;box-shadow:0 30px 60px rgba(0,0,0,.25)">
      <iframe src="{p}" style="width:390px;height:844px;border:0;border-radius:36px;background:#fff" scrolling="no"></iframe></div>
      <div style="margin-top:14px;font-weight:800;font-size:13px">{c}</div></div>'''
mobile2 = f'''<div style="background:#E9E3D8;padding:40px 30px 50px">
  <div style="text-align:center;margin-bottom:26px"><div class="eyebrow">Responsive check · 390 × 844</div><h2 class="serif" style="font-size:34px;margin:6px 0 0">Visa journey on mobile</h2></div>
  <div style="display:flex;gap:34px;justify-content:center;margin-bottom:40px">{phone("01-home-visa-tab.html","Homepage — Visa tab")}{phone("02-visa-landing.html","Landing — search &amp; travellers")}{phone("05-destination-dubai.html","Destination — visa cards")}</div>
  <div style="display:flex;gap:34px;justify-content:center">{phone("06-application-form.html","Form — stacked sections")}{phone("07-confirmation.html","Confirmation")}</div></div>'''

# ---------------- admin extra overlays
viewer = f'''<div class="overlay" style="background:rgba(11,16,32,.82)"><div style="width:100%;max-width:1080px">
  <div style="display:flex;align-items:center;gap:12px;color:#fff;margin-bottom:14px">
    <span style="font-weight:800;font-size:15px">Applicant photograph · photo.png</span><span style="color:#A5B4FC;font-size:12px">Ananya Reddy · JPW-VISA-261203-0137 · 3 of 4</span>
    <span style="margin-left:auto;display:flex;gap:8px">{btn("Download","btn-ghost","download",True)}<span class="modal-close" style="margin:0">×</span></span></div>
  <div style="display:grid;grid-template-columns:150px 1fr 300px;gap:16px">
    <div style="display:flex;flex-direction:column;gap:10px">
      {"".join(f'<div style="background:#fff;border-radius:12px;padding:8px;border:2px solid {c}"><div style="height:74px;border-radius:8px;background:#E2E8F0;display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:800;color:#64748B">{t}</div><div style="font-size:10.5px;font-weight:700;margin-top:6px">{n}</div></div>' for t,n,c in [("PDF","Passport front","transparent"),("JPG","Passport back","transparent"),("PNG","Photograph","#8B7BF8"),("PDF","Bank statement","transparent")])}</div>
    <div style="background:#1E293B;border-radius:16px;display:flex;align-items:center;justify-content:center;height:560px">
      <div style="width:300px;height:385px;border-radius:6px;background:linear-gradient(180deg,#DCEBFB,#C5DDF5);position:relative;overflow:hidden;box-shadow:0 10px 30px rgba(0,0,0,.4)">
        <div style="position:absolute;left:95px;top:70px;width:110px;height:130px;border-radius:50% 50% 46% 46%;background:#B9967B"></div>
        <div style="position:absolute;left:55px;top:205px;width:190px;height:200px;border-radius:90px 90px 0 0;background:#3F4A63"></div></div></div>
    <div class="modal" style="max-width:none;border-radius:16px"><div class="modal-body">
      <div class="section-title">Document check</div>
      <div class="checklist" style="margin-bottom:14px"><div class="ck">{aic("check")} Face clearly visible</div><div class="ck">{aic("check")} Recent (under 6 months)</div>
        <div class="ck" style="color:var(--danger-ink)">{aic("x")} Background must be white</div></div>
      <div class="field"><label>Decision</label><div class="pill-group"><span class="pill">Verified</span><span class="pill on" style="background:var(--warning);border-color:var(--warning)">Re-upload</span></div></div>
      <div class="field"><label>Reason shown to customer</label><textarea style="min-height:70px">Please upload a photo with a plain white background.</textarea></div>
      {btn("Save &amp; next document","btn-primary","check")}</div></div></div></div></div>'''

status_opts = [("New","new","Just submitted"),("Under Review","review","Admin is checking"),("Documents Pending","docs","Waiting on customer"),
               ("Documents Received","recv","All files in"),("Processing","proc","Submitted for processing"),("Approved","ok","Visa granted"),
               ("Rejected","rej","Visa refused"),("Cancelled","can","Customer withdrew")]
status_modal = f'''<div class="overlay"><div class="modal md">
  <div class="modal-head"><span class="card-ic indigo">{aic("refund")}</span><div><h3>Update enquiry status</h3><div class="panel-sub">JPW-VISA-261202-0131 · Karthik Rao · United Kingdom</div></div><span class="modal-close">×</span></div>
  <div class="modal-body"><div class="section-title">Current: {st("Documents Received")}</div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:16px">
    {"".join(f'<div style="border:1.5px solid {"var(--accent)" if n=="Processing" else "var(--border)"};background:{"var(--accent-soft)" if n=="Processing" else "var(--surface)"};border-radius:12px;padding:10px 12px;display:flex;flex-direction:column;gap:4px">{badge(n,c)}<span style="font-size:11px;color:var(--muted)">{d}</span></div>' for n,c,d in status_opts)}</div>
    <div class="field"><label>Note for status history</label><input value="File submitted; awaiting decision from the visa authority."></div>
    <div class="field"><label>Notify customer</label><div class="pill-group"><span class="pill on">Email</span><span class="pill on">WhatsApp</span><span class="pill">Don't notify</span></div></div>
    <div class="note-box warn">{aic("alert")}<span>Approved and Rejected must only be set after the authority's decision is received. JackPots never approves visas itself.</span></div></div>
  <div class="modal-foot">{btn("Cancel")}{btn("Update status","btn-primary","check")}</div></div></div>'''

edit_modal = f'''<div class="overlay"><div class="modal lg">
  <div class="modal-head"><span class="card-ic blue">{aic("edit")}</span><div><h3>Edit enquiry</h3><div class="panel-sub">JPW-VISA-261203-0139 · Mohammed Irfan · Dubai (UAE)</div></div><span class="modal-close">×</span></div>
  <div class="modal-body"><div class="ops-tabs" style="margin:-6px 0 16px"><span class="ops-tab active">Visa &amp; travel</span><span class="ops-tab">Applicant</span><span class="ops-tab">Passport</span><span class="ops-tab">Contact</span><span class="ops-tab">Assignment</span></div>
    <div class="form-grid">
      <div class="field"><label>Destination</label><select><option>Dubai (UAE)</option></select></div>
      <div class="field"><label>Visa type</label><select><option>60 Days Tourist Visa · Single</option></select></div>
      <div class="field"><label>Travellers</label><input value="4 (3 adults, 1 child)"></div>
      <div class="field"><label>Purpose</label><select><option>Tourism / holiday</option></select></div>
      <div class="field"><label>Arrival</label><input value="20 Dec 2026"></div><div class="field"><label>Departure</label><input value="04 Jan 2027"></div>
      <div class="field"><label>Assigned to</label><select><option>Rahul Sharma</option></select></div>
      <div class="field"><label>Priority</label><div class="pill-group"><span class="pill">Normal</span><span class="pill on">Urgent — travel in 16 days</span></div></div>
      <div class="field col-2"><label>Reason for change <span class="hint">(saved in status history)</span></label><input value="Customer called: changed from 30 to 60 days."></div></div>
    <div class="note-box">{aic("info")}<span>Admin edits never overwrite what the customer submitted — the original is kept in history.</span></div></div>
  <div class="modal-foot">{btn("Cancel")}{btn("Save changes","btn-primary","check")}</div></div></div>'''

req_modal = f'''<div class="overlay"><div class="modal md">
  <div class="modal-head"><span class="card-ic indigo">{aic("listcheck")}</span><div><h3>Add document requirement</h3><div class="panel-sub">Singapore · Tourist 30 Days · Single Entry</div></div><span class="modal-close">×</span></div>
  <div class="modal-body">
    <div class="field"><label>Document name</label><input value="Cover letter"></div>
    <div class="field"><label>Help text shown to customer</label><input value="Signed letter stating purpose and dates of travel"></div>
    <div class="field"><label>Requirement</label><div class="pill-group"><span class="pill on">Mandatory</span><span class="pill">Optional</span></div></div>
    <div class="form-grid"><div class="field"><label>Allowed formats</label><div class="pill-group"><span class="pill on">PDF</span><span class="pill on">JPG</span><span class="pill on">JPEG</span><span class="pill on">PNG</span></div></div>
      <div class="field"><label>Max file size</label><select><option>5 MB</option></select></div></div>
    <div class="field"><label>Apply to</label><div class="pill-group"><span class="pill on">This visa type only</span><span class="pill">All Singapore visas</span><span class="pill">All destinations</span></div></div>
    <div style="display:flex;align-items:center;gap:10px"><span class="toggle"></span><b style="font-size:13px">Enabled</b></div></div>
  <div class="modal-foot">{btn("Cancel")}{btn("Add requirement","btn-primary","plus")}</div></div></div>'''

# ------------------------------------------------------------------ final order
B = dict(SCREENS)
FINAL = [
 ("01-home-visa-tab.html", B["01-home-visa-tab.html"]),
 ("02-visa-landing.html", b2c_page("Visa landing", landing_default)),
 ("03-visa-autocomplete.html", B["02-visa-landing.html"]),
 ("04-destination-singapore.html", B["03-destination-singapore.html"]),
 ("05-destination-dubai.html", b2c_page("Dubai visa", dubai)),
 ("06-application-form.html", B["04-application-form.html"]),
 ("07-confirmation.html", B["05-confirmation.html"]),
 ("08-mobile.html", b2c_page("Mobile", mobile2)),
 ("09-admin-visa-dashboard.html", B["07-admin-visa-dashboard.html"]),
 ("10-admin-visa-enquiries.html", B["08-admin-visa-enquiries.html"]),
 ("11-admin-enquiry-detail.html", B["09-admin-enquiry-detail.html"]),
 ("12-admin-view-documents.html", admin_page("visa-enq","Visa Enquiry","B2C Management › Visa Enquiries › JPW-VISA-261203-0137", detail_admin, overlay=viewer, h=1700)),
 ("13-admin-update-status.html", admin_page("visa-enq","Visa Enquiries","B2C Management › Visa Management", enq, overlay=status_modal, h=1000)),
 ("14-admin-request-documents.html", B["10-admin-request-documents.html"]),
 ("15-admin-edit-enquiry.html", admin_page("visa-enq","Visa Enquiries","B2C Management › Visa Management", enq, overlay=edit_modal, h=1000)),
 ("16-admin-visa-destinations.html", B["11-admin-visa-destinations.html"]),
 ("17-admin-visa-types.html", B["12-admin-visa-types.html"]),
 ("18-admin-document-requirements.html", B["13-admin-document-requirements.html"]),
 ("19-admin-add-requirement.html", admin_page("visa-docs","Document Requirements","B2C Management › Visa Management", req_page, overlay=req_modal, h=1000)),
]
# ------------------------------------------------------------------ write
for old in os.listdir(PAGES):
    if old.endswith(".html"): os.remove(os.path.join(PAGES, old))
for fn, html in FINAL:
    with io.open(os.path.join(PAGES, fn), "w", encoding="utf-8") as f:
        f.write(html)
    print("wrote", fn)
