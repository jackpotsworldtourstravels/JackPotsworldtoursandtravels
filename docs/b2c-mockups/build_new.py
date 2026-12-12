# -*- coding: utf-8 -*-
"""Generator for the NEW / MISSING-feature B2C Admin mockups (design phase 2).
Reuses the existing design system + helpers from build.py; adds the updated
sidebar (new items badged NEW) and extra components. Writes to ./pages_new/.
Run:  python build_new.py
"""
import os, io
import build as B   # primitives + CSS (guarded; no side effects on import)
from build import (icon, IC, kpi, minikpi, badge, stars, table, filterbar,
                   f_search, f_select, f_date, btn, actions, tabs, pager, topbar, CSS)

ROOT = os.path.dirname(os.path.abspath(__file__))
PAGES = os.path.join(ROOT, "pages_new")
os.makedirs(PAGES, exist_ok=True)

# extra icons (merged into the shared IC dict)
IC.update({
 "journey":'<path d="M3 4h18l-7 8v6l-4 2v-8L3 4Z"/>',
 "sla":'<path d="M4 20a8 8 0 1 1 16 0"/><path d="M12 14 16 9"/>',
 "alert":'<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4M12 17h.01"/>',
 "mega":'<path d="M3 11v2a1 1 0 0 0 1 1h3l5 4V6L7 10H4a1 1 0 0 0-1 1Z"/><path d="M16 9a3 3 0 0 1 0 6"/>',
 "target":'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.5"/>',
 "link":'<path d="M10 13a5 5 0 0 0 7 0l2-2a5 5 0 0 0-7-7l-1 1"/><path d="M14 11a5 5 0 0 0-7 0l-2 2a5 5 0 0 0 7 7l1-1"/>',
 "image":'<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.8"/><path d="m21 15-5-5L4 21"/>',
 "code":'<path d="m8 6-6 6 6 6M16 6l6 6-6 6"/>',
 "layout":'<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M9 21V9"/>',
 "paint":'<path d="M19 3H5a2 2 0 0 0-2 2v6h18V5a2 2 0 0 0-2-2Z"/><path d="M3 11v2a2 2 0 0 0 2 2h7v3a2 2 0 0 0 4 0v-5H3Z"/>',
 "page":'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M8 13h8M8 17h5"/>',
 "gauge":'<path d="M12 15l4-4"/><path d="M4 18a8 8 0 1 1 16 0"/>',
})

# ---------------------------------------------------------------- updated nav
N = lambda sid, ic, text, flag=None: (sid, ic, text, flag)
NAV2 = [
 ("B2C Overview", False, [N("b2c-dashboard","dash","B2C Dashboard")]),
 ("Customer Management", False, [
     N("b2c-customers","users","Customers"), N("b2c-bookings","doc","Bookings"),
     N("b2c-refunds","refund","Cancellations & Refunds"), N("b2c-reviews","star","Reviews & Ratings"),
     N("tpe","enq","Tour Package Enquiries"), N("cx-journeys","journey","Customer Journeys","NEW")]),
 ("Support", False, [N("live-support","chat","Live Support"), N("b2c-communication","mail","Communication")]),
 ("Payments & Finance", False, [N("customer-payments","card","Customer Payments"), N("b2c-reconciliation","recon","Payment Reconciliation")]),
 ("User Operations", False, [
     N("b2c-activity","activity","User Activity"), N("ex-bookings","alert","Booking Exceptions","NEW"),
     N("sla","sla","SLA Monitor","NEW")]),
 ("Catalogue Management", False, [
     N("b2c-cat-flights","plane","Flights"), N("airline-controls","plane","Airline Controls","NEW"),
     N("b2c-cat-hotels","hotel","Hotels"), N("b2c-cat-packages","pkg","Tour Packages"),
     N("b2c-cat-destinations","pin","Destinations")]),
 ("Offers, Pricing & Marketing", False, [
     N("b2c-coupons","coupon","Offers & Coupons"), N("b2c-suppliers","supplier","Suppliers & Pricing"),
     N("campaigns","mega","Campaigns","NEW"), N("targeted","target","Targeted Promotions","NEW"),
     N("mkt-analytics","bars","Marketing Analytics","NEW")]),
 ("Suppliers & Integrations", True, [
     N("sup-performance","gauge","Supplier Performance","NEW"), N("sup-health","link","API & Integration Health","NEW"),
     N("sup-errors","alert","Errors & Availability","NEW")]),
 ("Reports & Analytics", False, [
     N("b2c-reports","report","Reports"), N("b2c-analytics","bars","Analytics"),
     N("bi","gauge","Business Intelligence","NEW")]),
 ("Website & Content", True, [
     N("cms-banners","image","Homepage Banners","NEW"), N("cms-themes","paint","Festival Themes","NEW"),
     N("cms-popups","bell","Popup Announcements","NEW"), N("cms-sections","layout","Homepage Sections","NEW"),
     N("cms-pages","page","Website Pages","NEW"), N("cms-seo","code","SEO Manager","NEW")]),
]

def sidebar2(active):
    out=['<nav class="sidebar">',
      '<div class="brand"><div class="brand-logo">JW</div>'
      '<div class="brand-name">JackpotsWorld<small>Tours &amp; Travels</small></div>'
      '<span class="brand-badge">Admin</span></div>',
      '<div class="nav-mode"><button class="nav-mode-toggle">'+icon("users")+'<span>B2C Management</span>'+icon("plane","icon chev")+'</button></div>']
    for label, isnew, items in NAV2:
        nb = ' <span class="grp-new">NEW</span>' if isnew else ''
        out.append(f'<div class="nav-group-label">{label}{nb}</div>')
        for sid, ic, text, flag in items:
            cls="nav-item active" if sid==active else "nav-item"
            chip = f'<span class="nav-new">{flag}</span>' if flag else ''
            out.append(f'<a class="{cls}">{icon(ic)}<span>{text}</span>{chip}</a>')
    out.append('<div class="nav-spacer"></div>')
    out.append('<div class="nav-group-label">Account</div>')
    out.append(f'<a class="nav-item">{icon("profile")}<span>Profile</span></a>')
    out.append(f'<a class="nav-item logout">{icon("logout")}<span>Sign Out</span></a>')
    out.append('</nav>')
    return "\n".join(out)

EXTRA = '''
.nav-new{margin-left:auto;font-size:8px;font-weight:800;letter-spacing:.07em;color:#fff;background:var(--violet-500);padding:2px 6px;border-radius:999px;}
.nav-item.active .nav-new{background:var(--violet-300);color:var(--rail);}
.grp-new{font-size:8px;font-weight:800;color:var(--violet-300);background:var(--rail-active);padding:1px 5px;border-radius:999px;letter-spacing:.06em;}
.grid-3{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;}
.grid-2{display:grid;grid-template-columns:1fr 1fr;gap:16px;}
.thumb{height:120px;border-radius:12px;display:flex;align-items:center;justify-content:center;color:#fff;font-weight:800;font-size:13px;}
.banner-card{background:var(--surface);border:1px solid var(--border);border-radius:var(--r-lg);overflow:hidden;box-shadow:var(--shadow-card);}
.banner-card .body{padding:14px;}
.banner-card h4{margin:0 0 4px;font-size:14px;}
.row-toggle{display:flex;align-items:center;gap:12px;padding:13px 14px;border:1px solid var(--border);border-radius:var(--r-md);margin-bottom:10px;background:var(--surface);}
.row-toggle .grip{color:var(--muted);cursor:grab;}
.row-toggle h4{margin:0;font-size:13.5px;} .row-toggle .cell-sub{margin:2px 0 0;}
.health-row{display:grid;grid-template-columns:1.4fr .8fr 1.4fr .9fr auto;gap:14px;align-items:center;padding:13px 14px;border-top:1px solid var(--border);}
.lat-bar{height:8px;border-radius:5px;background:var(--surface-3);overflow:hidden;}
.lat-bar span{display:block;height:100%;border-radius:5px;}
.funnel{display:flex;flex-direction:column;gap:8px;}
.funnel .step{display:flex;align-items:center;gap:12px;}
.funnel .fbar{height:38px;border-radius:9px;background:linear-gradient(90deg,var(--violet-500),var(--violet-400));display:flex;align-items:center;padding:0 14px;color:#fff;font-weight:800;font-size:13px;}
.funnel .flab{width:150px;font-size:12.5px;font-weight:600;color:var(--text-2);}
.funnel .fval{margin-left:auto;font-size:12px;color:var(--muted);width:90px;text-align:right;}
.swatch{display:flex;gap:6px;margin:10px 0;}
.swatch span{width:26px;height:26px;border-radius:7px;border:1px solid var(--border);}
.cal{display:grid;grid-template-columns:repeat(7,1fr);gap:5px;}
.cal .d{aspect-ratio:1;border:1px solid var(--border);border-radius:8px;font-size:11px;padding:5px;color:var(--muted);position:relative;}
.cal .d.on{background:var(--accent-soft);border-color:var(--accent-line);color:var(--accent-ink);font-weight:700;}
.cal .d .ev{position:absolute;left:4px;right:4px;bottom:4px;height:5px;border-radius:3px;background:var(--violet-500);}
.seg{display:inline-flex;align-items:center;gap:6px;background:var(--surface-3);border:1px solid var(--border);border-radius:999px;padding:5px 11px;font-size:12px;font-weight:700;color:var(--text-2);}
.snippet{border:1px solid var(--border);border-radius:var(--r-md);padding:14px;background:var(--surface-2);}
.snippet .u{color:#15803D;font-size:12px;} .snippet .t{color:#1a0dab;font-size:17px;font-weight:600;margin:2px 0;} .snippet .d{color:#4d5156;font-size:12.5px;}
.legend-chip{display:inline-flex;align-items:center;gap:7px;font-size:12.5px;font-weight:600;color:var(--text-2);margin-right:16px;}
.legend-chip .sq{width:12px;height:12px;border-radius:4px;}
'''

def page2(active, title, crumb, content, overlay="", h=1150):
    return f'''<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=1440">
<title>{title}</title>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<style>{CSS}</style><style>{EXTRA}</style><style>body{{min-height:{h}px;}}</style>
</head><body><div class="layout">{sidebar2(active)}<div class="main">{topbar(title,crumb)}
<div class="content">{content}</div></div></div>{overlay}</body></html>'''

SCREENS=[]
def add(fn, html): SCREENS.append((fn, html))
def thumb(grad, label):
    return f'<div class="thumb" style="background:{grad};">{label}</div>'

# ================================================= N00 Recommended sidebar + legend
leg = ('<div style="margin-bottom:18px;">'
  '<span class="legend-chip"><span class="sq" style="background:var(--success);"></span>Existing</span>'
  '<span class="legend-chip"><span class="sq" style="background:var(--warning);"></span>Partially implemented</span>'
  '<span class="legend-chip"><span class="sq" style="background:var(--danger);"></span>Missing</span>'
  '<span class="legend-chip"><span class="sq" style="background:var(--violet-500);"></span>New recommendation</span></div>')
cls_rows=[
 [('Website &amp; Content (whole group)',''),(badge('Missing','danger'),''),('Banners, themes, popups, homepage sections, pages, SEO — no admin exists',''),],
 [('Airline controls',''),(badge('Missing','danger'),''),('Flights screen is read-only supplier status; no per-airline visibility/markup/offers',''),],
 [('Supplier performance / API health / errors',''),(badge('Missing','danger'),''),('Suppliers screen does pricing only; no monitoring',''),],
 [('Campaigns &amp; marketing analytics',''),(badge('Partial','pending'),''),('Coupons + festival discounts exist; no campaign grouping, scheduling or ROI',''),],
 [('Targeted promotions (segments)',''),(badge('Missing','danger'),''),('Coupons target product/airline, not customer segments',''),],
 [('Booking exceptions &amp; SLA',''),(badge('Missing','danger'),''),('No stuck/failed-booking desk or SLA tracking on the B2C side',''),],
 [('Business intelligence / profit',''),(badge('Partial','pending'),''),('5 export reports + analytics; no profit, airline/hotel/supplier performance, coupon usage',''),],
 [('Customer journeys',''),(badge('Partial','pending'),''),('Activity log + sessions exist; no funnel / per-customer journey',''),],
]
n00=f'''<div class="panel">
  <div class="panel-head"><h2>Recommended B2C sidebar &amp; gap map</h2><span class="ops-sub">New items are badged NEW in the sidebar on the left</span></div>
  {leg}
  <p class="ops-sub" style="margin:0 0 14px;">Existing sections are kept as-is. The sidebar on the left shows where each new feature slots in (two new groups: <strong>Suppliers &amp; Integrations</strong> and <strong>Website &amp; Content</strong>, plus new items inside existing groups).</p>
  {table([('Area',''),('Status',''),('Why',''),], cls_rows)}
</div>'''
add("N00-sidebar-map.html", page2("cx-journeys","Recommended Sidebar & Gap Map","B2C Management / Overview", n00, h=900))

# ================================================= Website & Content
# N01 Homepage Banners
cards=''.join(f'<div class="banner-card">{thumb(g,l)}<div class="body"><h4>{t}</h4>'
  f'<div class="cell-sub">{slot}</div><div style="display:flex;align-items:center;gap:8px;margin-top:10px;">'
  f'{badge(st,stc)}<span class="cell-sub" style="margin:0;">{sch}</span>'
  f'<span class="toggle{"" if on else " off"}" style="margin-left:auto;transform:scale(.8);"></span></div>'
  f'<div style="display:flex;gap:6px;margin-top:10px;">{btn("Edit","btn-ghost btn-sm")}{btn("Preview","btn-ghost btn-sm")}</div></div></div>'
  for g,l,t,slot,st,stc,sch,on in [
    ("linear-gradient(135deg,#6D5DF6,#A78BFA)","HERO","Year-End Sale — 15% off","Hero slot · Desktop + Mobile","Live","active","01–31 Dec",True),
    ("linear-gradient(135deg,#F59E0B,#FB7185)","DIWALI","Diwali Dhamaka Getaways","Hero slot · Desktop","Scheduled","pending","20 Oct–05 Nov",True),
    ("linear-gradient(135deg,#0EA5A5,#38BDF8)","DUBAI","Dubai Packages from ₹76k","Secondary strip","Live","active","No end",True),
  ])
n01=f'''<div class="panel">
  <div class="panel-head"><h2>Homepage Banners</h2><span class="ops-sub">3 of 6 slots in use</span><div class="spacer"></div>{btn("+ Add banner","btn-navy btn-sm")}</div>
  <div class="note-box">{icon("image")} Banners here render in the public homepage hero &amp; promo strips. Toggling a banner shows/hides it live; scheduling controls when it appears.</div>
  {filterbar(f_select("Placement","All placements","Hero","Secondary strip","Deals"), f_select("Status","All","Live","Scheduled","Hidden"))}
  <div class="grid-3">{cards}</div>
</div>'''
add("N01-homepage-banners.html", page2("cms-banners","Homepage Banners","B2C Management / Website & Content", n01, h=820))

# N02 Festival Themes
def theme_card(name, sws, status, stc, active):
    sw=''.join(f'<span style="background:{c};"></span>' for c in sws)
    return f'''<div class="card">
      <div class="card-head"><span class="card-ic amber">{icon("paint")}</span><h3>{name}</h3><span style="margin-left:auto;">{badge(status,stc)}</span></div>
      <div class="swatch">{sw}</div>
      <p class="card-note" style="margin:0 0 12px;">Festive logo, hero overlay, accent &amp; greeting banner across the site.</p>
      <div style="display:flex;gap:7px;">{btn("Apply now" if not active else "Applied","btn-navy btn-sm" if not active else "btn-soft btn-sm")}{btn("Edit","btn-ghost btn-sm")}{btn("Schedule","btn-ghost btn-sm")}</div>
    </div>'''
n02=f'''<div class="panel">
  <div class="panel-head"><h2>Festival Themes</h2><span class="ops-sub">One theme applies site-wide at a time</span><div class="spacer"></div>{btn("+ New theme","btn-navy btn-sm")}</div>
  <div class="note-box">{icon("paint")} Applying a theme restyles the public site (logo, hero, accent colours, greeting). Schedule a theme to auto-apply for the festival window.</div>
  <div class="grid-3">
    {theme_card("Default (always on)",["#6D5DF6","#0B1020","#F6F7FB"],"Active","active",True)}
    {theme_card("Diwali",["#F59E0B","#EF4444","#FDE68A"],"Scheduled 20 Oct","pending",False)}
    {theme_card("Christmas &amp; New Year",["#DC2626","#15803D","#FFFFFF"],"Draft","inactive",False)}
  </div>
</div>'''
add("N02-festival-themes.html", page2("cms-themes","Festival Themes","B2C Management / Website & Content", n02, h=760))

# N03 Popup Announcements
pop_rows=[
 [('<strong>Year-End Sale is live</strong>',''),(badge('Promo','accent'),''),('All visitors',''),('Homepage, once/session',''),('01–31 Dec 2026',''),(badge('Live','active'),''),(actions(btn('Edit','btn-ghost btn-sm'),btn('Disable','btn-ghost btn-sm')),'')],
 [('<strong>App download offer</strong>',''),(badge('Info','info'),''),('Mobile web',''),('After 10s',''),('No end',''),(badge('Live','active'),''),(actions(btn('Edit','btn-ghost btn-sm'),btn('Disable','btn-ghost btn-sm')),'')],
 [('<strong>Diwali greetings</strong>',''),(badge('Seasonal','pending'),''),('All visitors',''),('On arrival',''),('20 Oct–05 Nov',''),(badge('Scheduled','pending'),''),(actions(btn('Edit','btn-ghost btn-sm'),btn('Enable','btn-ghost btn-sm')),'')],
]
n03=f'''<div class="panel">
  <div class="panel-head"><h2>Popup Announcements</h2><div class="spacer"></div>{btn("+ New announcement","btn-navy btn-sm")}</div>
  <div class="grid-2" style="grid-template-columns:1.6fr 1fr;align-items:start;">
    <div>{filterbar(f_search("Search announcements…"), f_select("Status","All","Live","Scheduled","Hidden"))}
      {table([('Title',''),('Type',''),('Audience',''),('Trigger',''),('Schedule',''),('Status',''),('Actions','')], pop_rows)}</div>
    <div class="card"><div class="card-head"><span class="card-ic blue">{icon("bell")}</span><h3>Live preview</h3></div>
      <div style="border:1px solid var(--border);border-radius:12px;padding:18px;text-align:center;background:var(--surface-2);">
        <div style="font-size:30px;">🎉</div><h4 style="margin:8px 0 4px;">Year-End Sale is live!</h4>
        <p class="cell-sub" style="margin:0 0 12px;">Flat 15% off international packages. Use code YEAREND15.</p>
        {btn("Explore offers","btn-navy btn-sm")}</div>
      <p class="card-note">Shows exactly how the popup appears to customers.</p></div>
  </div>
</div>'''
add("N03-popup-announcements.html", page2("cms-popups","Popup Announcements","B2C Management / Website & Content", n03, h=760))

# N04 Homepage Sections
rows=''.join(f'<div class="row-toggle"><span class="grip">⠿</span><div><h4>{t}</h4><div class="cell-sub">{d}</div></div>'
  f'<span class="btn btn-ghost btn-sm" style="margin-left:auto;">Edit</span><span class="btn btn-ghost btn-sm">↑</span><span class="btn btn-ghost btn-sm">↓</span>'
  f'<span class="toggle{"" if on else " off"}"></span></div>'
  for t,d,on in [
    ("Hero search","Flights · Hotels · Packages search widget",True),
    ("Popular destinations","Pulled from Destinations (homepage-flagged)",True),
    ("Featured tour packages","Curated package carousel",True),
    ("Offers &amp; deals strip","Shows website-enabled coupons",True),
    ("Why choose us / Testimonials","Trust section + reviews",True),
    ("Gaming tour banner","Disabled — Gaming is off unless re-enabled",False),
    ("Newsletter signup","Footer email capture",True),
  ])
n04=f'''<div class="panel">
  <div class="panel-head"><h2>Homepage Sections</h2><span class="ops-sub">Toggle visibility &amp; drag to reorder</span></div>
  <div class="note-box">{icon("layout")} Each row is a block on the public homepage. The toggle shows/hides it live; arrows change its order.</div>
  {rows}
</div>'''
add("N04-homepage-sections.html", page2("cms-sections","Homepage Sections","B2C Management / Website & Content", n04, h=760))

# N05 Website Pages (CMS)
pg_rows=[
 [('<strong>About Us</strong>',''),('/about',''),(badge('Published','approved'),''),('18 Nov 2026',''),(actions(btn('Edit','btn-ghost btn-sm'),btn('View','btn-ghost btn-sm')),'')],
 [('<strong>Terms &amp; Conditions</strong>',''),('/terms',''),(badge('Published','approved'),''),('02 Oct 2026',''),(actions(btn('Edit','btn-ghost btn-sm'),btn('View','btn-ghost btn-sm')),'')],
 [('<strong>Privacy Policy</strong>',''),('/privacy',''),(badge('Published','approved'),''),('02 Oct 2026',''),(actions(btn('Edit','btn-ghost btn-sm'),btn('View','btn-ghost btn-sm')),'')],
 [('<strong>FAQ</strong>',''),('/faq',''),(badge('Draft','pending'),''),('26 Nov 2026',''),(actions(btn('Edit','btn-ghost btn-sm'),btn('View','btn-ghost btn-sm')),'')],
 [('<strong>Contact Us</strong>',''),('/contact',''),(badge('Published','approved'),''),('14 Sep 2026',''),(actions(btn('Edit','btn-ghost btn-sm'),btn('View','btn-ghost btn-sm')),'')],
]
n05=f'''<div class="panel">
  <div class="panel-head"><h2>Website Pages</h2><span class="ops-sub">Content pages — edit without code</span><div class="spacer"></div>{btn("+ New page","btn-navy btn-sm")}</div>
  <div class="note-box">{icon("page")} Edit static/content pages (About, Terms, FAQ…) with a rich-text editor; Draft → Review → Publish, with version history &amp; rollback.</div>
  {filterbar(f_search("Search pages…"), f_select("Status","All","Published","Draft"))}
  {table([('Page',''),('URL',''),('Status',''),('Updated',''),('Actions','')], pg_rows)}
</div>'''
add("N05-website-pages.html", page2("cms-pages","Website Pages","B2C Management / Website & Content", n05, h=720))

# N06 SEO Manager
seo_rows=[
 [('Homepage',''),('/',''),('JackpotsWorld Tours & Travels — Flights, Hotels…',''),('Good (148)',badge('','')),('Yes',''),(actions(btn('Edit','btn-ghost btn-sm')),'')],
 [('Tour Packages',''),('/packages',''),('Best Tour Packages — Bali, Dubai, Kerala',''),('Short (72)',''),('Yes',''),(actions(btn('Edit','btn-ghost btn-sm')),'')],
 [('Dubai destination',''),('/destination/dubai',''),('Dubai Holiday Packages | JackpotsWorld',''),('Good (155)',''),('Yes',''),(actions(btn('Edit','btn-ghost btn-sm')),'')],
 [('FAQ',''),('/faq',''),('— missing —',''),('Missing',''),('No',''),(actions(btn('Edit','btn-navy btn-sm')),'')],
]
# patch tone on description-length cells manually
seo_rows[0][3]=(badge('Good · 148','approved'),'')
seo_rows[1][3]=(badge('Short · 72','pending'),'')
seo_rows[2][3]=(badge('Good · 155','approved'),'')
seo_rows[3][3]=(badge('Missing','danger'),'')
n06=f'''<div class="panel">
  <div class="panel-head"><h2>SEO Manager</h2><span class="ops-sub">Per-page title, meta &amp; social tags</span></div>
  <div class="grid-2" style="grid-template-columns:1.5fr 1fr;align-items:start;">
    <div>{table([('Page',''),('URL',''),('Title tag',''),('Meta description',''),('Index?',''),('',''),], seo_rows)}</div>
    <div class="card"><div class="card-head"><span class="card-ic green">{icon("code")}</span><h3>Search preview</h3></div>
      <div class="snippet"><div class="u">jackpotsworldtours.com › packages</div>
        <div class="t">Best Tour Packages — Bali, Dubai, Kerala</div>
        <div class="d">Book handpicked domestic &amp; international holiday packages with JackpotsWorld. Flights, hotels &amp; transfers included…</div></div>
      <div class="field" style="margin-top:14px;"><label>Meta description</label><textarea rows="3">Book handpicked domestic &amp; international holiday packages…</textarea><span class="hint">72 / 160 characters</span></div>
      {btn("Save SEO","btn-navy btn-sm")}</div>
  </div>
</div>'''
add("N06-seo-manager.html", page2("cms-seo","SEO Manager","B2C Management / Website & Content", n06, h=760))

# ================================================= Flights / Airlines
air_rows=[
 [('<strong>IndiGo</strong>',''),('6E',''),('Visible',''),('8%','num'),(badge('FLYHIGH25','accent'),''),('1,204','num'),(actions(btn('Edit','btn-ghost btn-sm')),'')],
 [('<strong>Air India</strong>',''),('AI',''),('Visible',''),('9%','num'),('—',''),('842','num'),(actions(btn('Edit','btn-ghost btn-sm')),'')],
 [('<strong>Vistara</strong>',''),('UK',''),('Visible',''),('10%','num'),('—',''),('516','num'),(actions(btn('Edit','btn-ghost btn-sm')),'')],
 [('<strong>SpiceJet</strong>',''),('SG',''),('Hidden',''),('8%','num'),('—',''),('203','num'),(actions(btn('Edit','btn-ghost btn-sm')),'')],
 [('<strong>Emirates</strong>',''),('EK',''),('Visible',''),('12%','num'),(badge('DUBAI10','accent'),''),('388','num'),(actions(btn('Edit','btn-ghost btn-sm')),'')],
]
# visible/hidden -> toggles
for r in air_rows:
    on = r[2][0]=='Visible'
    r[2]=(f'<span class="toggle{"" if on else " off"}" style="transform:scale(.8);"></span> {"Visible" if on else "Hidden"}','')
n07=f'''<div class="panel">
  <div class="panel-head"><h2>Airline Controls</h2><span class="ops-sub">Per-airline visibility, markup &amp; offers on flight search</span></div>
  <div class="mini-kpis" style="margin-bottom:16px;">
    {minikpi("plane","blue","Airlines visible","4 / 5")}{minikpi("coins","teal","Avg airline markup","9.4%")}
    {minikpi("coupon","amber","Airline offers live","2")}{minikpi("doc","green","Flight bookings (30d)","3,153")}
  </div>
  <div class="note-box">{icon("plane")} Hiding an airline removes it from public flight results. Per-airline markup overrides the default flight markup. “Edit” opens airline markup + offer rules.</div>
  {filterbar(f_search("Search airline or code…"), f_select("Visibility","All","Visible","Hidden"))}
  {table([('Airline',''),('Code',''),('Visibility',''),('Markup','num'),('Active offer',''),('Bookings (30d)','num'),('Actions','')], air_rows)}
  <p class="card-note">Builds on the existing per-service flight markup in Suppliers &amp; Pricing — no schema change needed.</p>
</div>'''
add("N07-airline-controls.html", page2("airline-controls","Airline Controls","B2C Management / Catalogue Management", n07, h=820))

# ================================================= Campaigns
def camp_card(name, chan, sch, budget, red, status, stc):
    return f'''<div class="card">
      <div class="card-head"><span class="card-ic indigo">{icon("mega")}</span><h3>{name}</h3><span style="margin-left:auto;">{badge(status,stc)}</span></div>
      <div class="detail-grid" style="grid-template-columns:1fr 1fr;gap:10px 16px;margin-bottom:12px;">
        <div class="info-item"><label>Channels</label><div class="v">{chan}</div></div>
        <div class="info-item"><label>Schedule</label><div class="v">{sch}</div></div>
        <div class="info-item"><label>Budget</label><div class="v">{budget}</div></div>
        <div class="info-item"><label>Redemptions</label><div class="v">{red}</div></div>
      </div>
      <div style="display:flex;gap:7px;">{btn("Open","btn-navy btn-sm")}{btn("Coupons","btn-ghost btn-sm")}{btn("Analytics","btn-ghost btn-sm")}</div>
    </div>'''
n08=f'''<div class="panel">
  <div class="panel-head"><h2>Campaigns</h2><span class="ops-sub">Group coupons, banners &amp; themes into a dated campaign</span><div class="spacer"></div>{btn("+ New campaign","btn-navy btn-sm")}</div>
  <div class="mini-kpis" style="margin-bottom:16px;">
    {minikpi("mega","blue","Active campaigns","2")}{minikpi("coins","teal","Revenue from offers","₹41.2 L")}
    {minikpi("coupon","amber","Coupon redemptions","2,106")}{minikpi("gauge","green","Best ROI","Diwali · 6.4×")}
  </div>
  <div class="grid-2">
    {camp_card("Diwali Dhamaka","Email · WhatsApp · Banner","20 Oct–05 Nov","₹2,00,000","1,284","Ended","inactive")}
    {camp_card("Year-End Getaway","Email · Popup · Theme","15 Dec–02 Jan","₹3,50,000","— (scheduled)","Scheduled","pending")}
  </div>
  <div class="card" style="margin-top:16px;"><div class="card-head"><span class="card-ic amber">{icon("cal")}</span><h3>Promotion calendar — December 2026</h3></div>
    <div class="cal">''' + ''.join(
      f'<div class="d{" on" if d in (15,16,17,18,19,20,25,26,31) else ""}">{d}{("<span class=ev></span>") if d in (15,25,31) else ""}</div>' for d in range(1,32)
    ) + '''</div>
    <p class="card-note">Overlapping discounts are flagged so two offers never stack unintentionally.</p></div>
</div>'''
add("N08-campaigns.html", page2("campaigns","Campaigns","B2C Management / Offers, Pricing & Marketing", n08, h=1050))

# ================================================= Marketing Analytics
def mbar(h,label,val):
    return f'<div style="display:flex;flex-direction:column;align-items:center;gap:6px;flex:1;"><div style="font-size:10.5px;font-weight:700;color:var(--muted);">{val}</div><div style="width:64%;height:{h}px;background:linear-gradient(180deg,var(--violet-400),var(--violet-600));border-radius:7px 7px 0 0;"></div><div style="font-size:10.5px;color:var(--muted);text-align:center;">{label}</div></div>'
mbars=''.join([mbar(120,"Diwali","1,284"),mbar(74,"Welcome","1,204"),mbar(52,"Bali15","640"),mbar(40,"FlyHigh","182"),mbar(30,"Dubai10","96")])
top_rows=[
 [('FLYHIGH25',''),('25% IndiGo flights',''),('182','num'),('₹5.2 L','num'),('6.1×','num')],
 [('BALI15',''),('15% Bali packages',''),('640','num'),('₹9.8 L','num'),('4.7×','num')],
 [('WELCOME500',''),('₹500 first booking',''),('1,204','num'),('₹6.0 L','num'),('3.2×','num')],
]
n09=f'''<div class="panel">
  <div class="panel-head"><h2>Marketing Analytics</h2><span class="ops-sub">Campaign &amp; coupon performance</span><div class="spacer"></div>{f_select("Period","Last 6 months","Last 3 months","Last 12 months")}</div>
  <div class="mini-kpis" style="margin-bottom:18px;">
    {minikpi("coins","teal","Revenue from offers","₹41.2 L")}{minikpi("coupon","blue","Total redemptions","2,106")}
    {minikpi("gauge","green","Blended ROI","4.6×")}{minikpi("target","amber","Conversion w/ coupon","7.8%")}
  </div>
  <div class="grid-2" style="grid-template-columns:1.3fr 1fr;">
    <div class="card"><div class="card-head"><span class="card-ic blue">{icon("bars")}</span><h3>Redemptions by campaign</h3></div>
      <div style="display:flex;align-items:flex-end;gap:12px;height:160px;padding-top:8px;">{mbars}</div></div>
    <div class="card"><div class="card-head"><span class="card-ic teal">{icon("coupon")}</span><h3>Top coupons</h3></div>
      {table([('Code',''),('Offer',''),('Used','num'),('Revenue','num'),('ROI','num')], top_rows)}</div>
  </div>
</div>'''
add("N09-marketing-analytics.html", page2("mkt-analytics","Marketing Analytics","B2C Management / Offers, Pricing & Marketing", n09, h=820))

# ================================================= Targeted Promotions
seg_rows=[
 [('<strong>High-value customers</strong>',''),('Lifetime spend ≥ ₹2L',''),('312','num'),(badge('Active','active'),''),(actions(btn('Send offer','btn-navy btn-sm'),btn('Edit','btn-ghost btn-sm')),'')],
 [('<strong>Lapsed (90 days)</strong>',''),('No booking in 90 days',''),('1,480','num'),(badge('Active','active'),''),(actions(btn('Send offer','btn-navy btn-sm'),btn('Edit','btn-ghost btn-sm')),'')],
 [('<strong>First-time visitors</strong>',''),('Registered, 0 bookings',''),('2,905','num'),(badge('Active','active'),''),(actions(btn('Send offer','btn-navy btn-sm'),btn('Edit','btn-ghost btn-sm')),'')],
 [('<strong>Birthday this month</strong>',''),('DOB in current month',''),('88','num'),(badge('Active','active'),''),(actions(btn('Send offer','btn-navy btn-sm'),btn('Edit','btn-ghost btn-sm')),'')],
]
n10=f'''<div class="panel">
  <div class="panel-head"><h2>Targeted Promotions</h2><span class="ops-sub">Send the right coupon to the right customers</span><div class="spacer"></div>{btn("+ New segment","btn-navy btn-sm")}</div>
  <div class="grid-2" style="grid-template-columns:1.5fr 1fr;align-items:start;">
    <div>{table([('Segment',''),('Rule',''),('Customers','num'),('Status',''),('Actions','')], seg_rows)}</div>
    <div class="card"><div class="card-head"><span class="card-ic indigo">{icon("target")}</span><h3>Send targeted offer</h3></div>
      <div class="field"><label>Segment</label><select><option>Lapsed (90 days) · 1,480</option></select></div>
      <div class="field"><label>Coupon</label><select><option>WELCOME500 — ₹500 off</option><option>BALI15 — 15% off</option></select></div>
      <div class="field"><label>Channel</label><div class="pill-group"><span class="pill on">Email</span><span class="pill on">WhatsApp</span><span class="pill">Push</span></div></div>
      <div class="field"><label>Message</label><textarea rows="3">We miss you! Here's ₹500 off your next trip with JackpotsWorld.</textarea></div>
      {btn("Send to 1,480 customers","btn-navy")}
      <p class="card-note">Delivery is logged in Communication; redemptions roll up to Marketing Analytics.</p></div>
  </div>
</div>'''
add("N10-targeted-promotions.html", page2("targeted","Targeted Promotions","B2C Management / Offers, Pricing & Marketing", n10, h=820))

# ================================================= Supplier Performance
sp_rows=[
 [('<strong>TBO</strong>',''),('Flights',''),('3,153','num'),('98.6%','num'),('1.2s','num'),('₹1.7 Cr','num')],
 [('<strong>TBO</strong>',''),('Hotels',''),('1,842','num'),('97.1%','num'),('1.8s','num'),('₹1.2 Cr','num')],
 [('<strong>Razorpay</strong>',''),('Payments',''),('4,061','num'),('99.4%','num'),('0.6s','num'),('—','num')],
 [('<strong>HDFC</strong>',''),('Payments',''),('612','num'),('96.2%','num'),('1.1s','num'),('—','num')],
]
# tone success-rate cells
for r in sp_rows:
    r[3]=(badge(r[3][0], 'approved' if float(r[3][0].strip('%'))>=97 else 'pending'),'num')
n11=f'''<div class="panel">
  <div class="panel-head"><h2>Supplier Performance</h2><span class="ops-sub">How each supplier &amp; service is performing</span><div class="spacer"></div>{f_select("Period","Last 30 days","Last 7 days","Last 90 days")}</div>
  <div class="mini-kpis" style="margin-bottom:16px;">
    {minikpi("gauge","green","Overall success","98.1%")}{minikpi("link","blue","Suppliers live","2 / 4")}
    {minikpi("clock","amber","Avg response","1.2s")}{minikpi("alert","red","Incidents (7d)","3")}
  </div>
  {table([('Supplier',''),('Service',''),('Bookings','num'),('Success rate','num'),('Avg response','num'),('Revenue','num')], sp_rows)}
  <p class="card-note">Success rate = confirmed ÷ attempted supplier calls. Revenue is booked value routed through that supplier.</p>
</div>'''
add("N11-supplier-performance.html", page2("sup-performance","Supplier Performance","B2C Management / Suppliers & Integrations", n11, h=760))

# ================================================= API & Integration Health
def health(name, svc, up, lat, pct, col, last, on):
    return f'''<div class="health-row">
      <div><strong>{name}</strong><div class="cell-sub">{svc}</div></div>
      <div>{badge(up, "approved" if up=="Operational" else ("pending" if up=="Degraded" else "danger"))}</div>
      <div><div class="lat-bar"><span style="width:{pct}%;background:{col};"></span></div><div class="cell-sub">{lat} avg latency</div></div>
      <div class="cell-sub">Checked {last}</div>
      <div><span class="toggle{"" if on else " off"}" style="transform:scale(.8);"></span></div>
    </div>'''
n12=f'''<div class="panel">
  <div class="panel-head"><h2>API &amp; Integration Health</h2><span class="ops-sub">Live status of every external integration</span><div class="spacer"></div>{btn("Run all health checks","btn-ghost btn-sm","refresh")}</div>
  <div class="mini-kpis" style="margin-bottom:8px;">
    {minikpi("check","green","Operational","4")}{minikpi("alert","amber","Degraded","1")}
    {minikpi("alert","red","Down","1")}{minikpi("clock","blue","Avg uptime (30d)","99.2%")}
  </div>
  <div style="border:1px solid var(--border);border-radius:var(--r-md);overflow:hidden;margin-top:10px;">
    {health("TBO — Flights","Flight search &amp; booking","Down","—","8","var(--danger)","2m ago","")[0:]}
    {health("TBO — Hotels","Hotel search &amp; booking","Operational","1.8s","62","var(--success)","1m ago",True)}
    {health("Razorpay","Payment gateway","Operational","0.6s","30","var(--success)","30s ago",True)}
    {health("HDFC SmartGateway","Payment gateway","Degraded","2.4s","85","var(--warning)","1m ago",True)}
    {health("SMTP (email)","Transactional email","Operational","0.9s","40","var(--success)","2m ago",True)}
    {health("SMS / WhatsApp","OTP &amp; notifications","Operational","1.1s","48","var(--success)","1m ago",True)}
  </div>
  <p class="card-note">The toggle enables/disables a supplier with an audit reason. TBO Flights is not connected yet — flight search stays off until it is.</p>
</div>'''
add("N12-api-health.html", page2("sup-health","API & Integration Health","B2C Management / Suppliers & Integrations", n12, h=820))

# ================================================= Errors & Availability
err_rows=[
 [('27 Nov, 10:38',''),('TBO Flights',''),('/flight/search',''),('Timeout after 10s',''),('Open',''),('COR-9f2a71',''),(actions(btn('Retry','btn-ghost btn-sm'),btn('View','btn-ghost btn-sm')),'')],
 [('27 Nov, 09:14',''),('HDFC',''),('/pay/verify',''),('Signature mismatch',''),('Investigating',''),('COR-7c10d8',''),(actions(btn('View','btn-ghost btn-sm')),'')],
 [('26 Nov, 22:02',''),('TBO Hotels',''),('/hotel/book',''),('Rate changed on confirm',''),('Resolved',''),('COR-3bb0a5',''),(actions(btn('View','btn-ghost btn-sm')),'')],
]
# tone status
for r in err_rows:
    s=r[4][0]; r[4]=(badge(s,'danger' if s=='Open' else 'pending' if s=='Investigating' else 'approved'),'')
avail=''.join(f'<div class="row-toggle"><div><h4>{t}</h4><div class="cell-sub">{d}</div></div><span class="toggle{"" if on else " off"}" style="margin-left:auto;"></span></div>'
  for t,d,on in [("Flights (TBO)","Supplier not connected — forced off",False),("Hotels (TBO)","Available",True),("Tour Packages","Available (internal)",True),("Payments — Razorpay","Available",True),("Payments — HDFC","Degraded, monitor",True)])
n13=f'''<div class="panel">
  <div class="panel-head"><h2>Errors &amp; Availability</h2><span class="ops-sub">Sanitized supplier error log + service switches</span></div>
  <div class="grid-2" style="grid-template-columns:1.6fr 1fr;align-items:start;">
    <div>{filterbar(f_search("Search error, endpoint or correlation ID…"), f_select("Supplier","All","TBO Flights","TBO Hotels","Razorpay","HDFC"), f_select("Status","All","Open","Investigating","Resolved"))}
      {table([('When',''),('Supplier',''),('Endpoint',''),('Error',''),('Status',''),('Correlation ID',''),('Actions','')], err_rows)}</div>
    <div class="card"><div class="card-head"><span class="card-ic amber">{icon("link")}</span><h3>Service availability</h3></div>
      <p class="card-note" style="margin:0 0 10px;">Turn a service off during an outage; customers see it as unavailable rather than failing at checkout.</p>
      {avail}</div>
  </div>
</div>'''
add("N13-errors-availability.html", page2("sup-errors","Errors & Availability","B2C Management / Suppliers & Integrations", n13, h=780))

# ================================================= Booking Exceptions
ex_rows=[
 [('<strong>JPW-BK-55098</strong>',''),('Arjun Reddy',''),(badge('Package','accent'),''),(badge('Payment captured · booking failed','danger'),''),('₹1,86,400','num'),('18h','num'),('Unassigned',''),(actions(btn('Resolve','btn-navy btn-sm'),btn('Refund','btn-ghost btn-sm')),'')],
 [('<strong>JPW-BK-55077</strong>',''),('Neha Kapoor',''),(badge('Flight','accent'),''),(badge('Supplier timeout','pending'),''),('₹31,200','num'),('2h','num'),('Rahul S.',''),(actions(btn('Retry','btn-ghost btn-sm'),btn('Resolve','btn-navy btn-sm')),'')],
 [('<strong>JPW-BK-55061</strong>',''),('Imran Qureshi',''),(badge('Flight','accent'),''),(badge('Ticket not issued','pending'),''),('₹22,900','num'),('5h','num'),('Priya M.',''),(actions(btn('Issue ticket','btn-navy btn-sm'),btn('View','btn-ghost btn-sm')),'')],
]
n14=f'''<div class="panel">
  <div class="panel-head"><h2>Booking Exceptions</h2><span class="ops-sub">Stuck &amp; failed bookings needing manual action</span></div>
  <div class="mini-kpis" style="margin-bottom:16px;">
    {minikpi("alert","red","Open exceptions","7")}{minikpi("coins","amber","Money at risk","₹3.1 L")}
    {minikpi("clock","blue","Oldest waiting","18h")}{minikpi("check","green","Resolved (7d)","34")}
  </div>
  <div class="note-box warn">{icon("alert")} These are bookings where payment and supplier state disagree (paid but not confirmed, timed out, ticket not issued). “Resolve” confirms/credits; “Refund” reverses.</div>
  {filterbar(f_search("Search booking, customer or PNR…"), f_select("Issue","All issues","Payment captured · booking failed","Supplier timeout","Ticket not issued"), f_select("Assignment","All","Mine","Unassigned"))}
  {table([('Booking',''),('Customer',''),('Service',''),('Issue',''),('Amount','num'),('Age','num'),('Assigned',''),('Actions','')], ex_rows)}
</div>'''
add("N14-booking-exceptions.html", page2("ex-bookings","Booking Exceptions","B2C Management / User Operations", n14, h=800))

# ================================================= SLA Monitor
sla_rows=[
 [('Tour Package Enquiries',''),('First response',''),('4h',''),('28','num'),('3',badge('','')),('6h 12m',''),('90%','num')],
 [('Cancellations &amp; Refunds',''),('Settle refund',''),('48h',''),('12','num'),('1',''),('—',''),('94%','num')],
 [('Live Support',''),('First reply',''),('5m',''),('9','num'),('2',''),('11m',''),('86%','num')],
 [('Booking Exceptions',''),('Resolve',''),('12h',''),('7','num'),('2',''),('18h',''),('78%','num')],
]
for r in sla_rows:
    br=int(r[4][0]); r[4]=(badge(str(br),'danger' if br>1 else 'pending' if br==1 else 'approved'),'num')
    w=int(r[6][0].strip('%')); r[6]=(badge(r[6][0],'approved' if w>=90 else 'pending' if w>=80 else 'danger'),'num')
n15=f'''<div class="panel">
  <div class="panel-head"><h2>SLA Monitor</h2><span class="ops-sub">Response &amp; resolution targets across every B2C queue</span></div>
  <div class="mini-kpis" style="margin-bottom:16px;">
    {minikpi("gauge","green","Within SLA","88%")}{minikpi("alert","red","Breaches (today)","8")}
    {minikpi("clock","amber","Avg resolution","7h 20m")}{minikpi("sla","blue","Queues tracked","4")}
  </div>
  {table([('Queue',''),('SLA on',''),('Target',''),('Open','num'),('Breached','num'),('Oldest',''),('Within SLA','num')], sla_rows)}
  <p class="card-note">Breaches highlight in red and can notify the assigned operator. Targets are configurable per queue.</p>
</div>'''
add("N15-sla-monitor.html", page2("sla","SLA Monitor","B2C Management / User Operations", n15, h=760))

# ================================================= Customer Journeys
funnel=''.join(f'<div class="step"><span class="flab">{lab}</span><div class="fbar" style="width:{w}%;">{v}</div><span class="fval">{p}</span></div>'
  for lab,v,w,p in [("Visited site","48,210",100,"100%"),("Searched","19,540",62,"40.5%"),("Added to cart","6,120",34,"12.7%"),("Started booking","3,980",24,"8.3%"),("Paid","2,310",16,"4.8%"),("Repeat booking","640",8,"1.3%")])
jtimeline=''.join(f'<div style="display:flex;gap:12px;margin-bottom:12px;"><div style="width:10px;height:10px;border-radius:50%;background:var(--violet-500);margin-top:4px;flex:0 0 auto;"></div><div><strong style="font-size:13px;">{t}</strong><div class="cell-sub">{d}</div></div></div>'
  for t,d in [("Signed up","12 Aug 2025 · via Google"),("First search","12 Aug · Mumbai → Dubai"),("First booking","14 Aug · Bali package ₹1.24L"),("Used coupon","WELCOME500 on first booking"),("Repeat booking","18 Dec · Dubai flight ₹42.6k"),("Left a review","★★★★★ Bali package")])
n16=f'''<div class="panel">
  <div class="panel-head"><h2>Customer Journeys</h2><span class="ops-sub">Conversion funnel &amp; per-customer journey</span><div class="spacer"></div>{f_select("Period","Last 30 days","Last 7 days","Last 90 days")}</div>
  <div class="grid-2" style="grid-template-columns:1.4fr 1fr;align-items:start;">
    <div class="card"><div class="card-head"><span class="card-ic blue">{icon("journey")}</span><h3>Conversion funnel</h3></div>
      <div class="funnel">{funnel}</div>
      <p class="card-note">Biggest drop-off is search → cart. Click a stage to see those customers.</p></div>
    <div class="card"><div class="card-head"><span class="card-ic indigo">{icon("users")}</span><h3>Journey — Ananya Iyer</h3></div>
      {jtimeline}</div>
  </div>
</div>'''
add("N16-customer-journeys.html", page2("cx-journeys","Customer Journeys","B2C Management / Customer Management", n16, h=760))

# ================================================= Business Intelligence
def bbar(h,label,v1,v2):
    return f'<div style="display:flex;flex-direction:column;align-items:center;gap:5px;flex:1;"><div style="display:flex;gap:3px;align-items:flex-end;height:150px;"><div style="width:16px;height:{v1}px;background:var(--violet-500);border-radius:5px 5px 0 0;"></div><div style="width:16px;height:{v2}px;background:var(--success);border-radius:5px 5px 0 0;"></div></div><div style="font-size:10.5px;color:var(--muted);">{label}</div></div>'
rpbars=''.join([bbar(0,"Jul",94,22),bbar(0,"Aug",82,19),bbar(0,"Sep",118,30),bbar(0,"Oct",106,26),bbar(0,"Nov",131,34)])
air_perf=[[('IndiGo (6E)',''),('1,204','num'),('₹5.1 Cr','num'),('₹46 L','num')],[('Air India (AI)',''),('842','num'),('₹3.8 Cr','num'),('₹34 L','num')],[('Emirates (EK)',''),('388','num'),('₹2.9 Cr','num'),('₹35 L','num')]]
htl_perf=[[('Atlantis, Dubai',''),('210','num'),('₹1.0 Cr','num'),('₹12 L','num')],[('Taj Resort, Goa',''),('318','num'),('₹62 L','num'),('₹7.4 L','num')]]
n17=f'''<div class="panel">
  <div class="panel-head"><h2>Business Intelligence</h2><span class="ops-sub">Revenue, profit &amp; performance in one place</span><div class="spacer"></div>{f_select("Period","Last 6 months","Last 12 months")}{btn("Export","btn-ghost btn-sm","download")}</div>
  <div class="mini-kpis" style="margin-bottom:18px;">
    {minikpi("coins","teal","Revenue","₹6.02 Cr")}{minikpi("gauge","green","Gross profit","₹58.4 L")}
    {minikpi("gauge","blue","Margin","9.7%")}{minikpi("refund","amber","Cancellation rate","4.8%")}
  </div>
  <div class="grid-2" style="grid-template-columns:1.3fr 1fr;">
    <div class="card"><div class="card-head"><span class="card-ic teal">{icon("bars")}</span><h3>Revenue vs Profit</h3>
      <span style="margin-left:auto;font-size:11px;color:var(--muted);"><span style="color:var(--violet-500);">■</span> Revenue &nbsp;<span style="color:var(--success);">■</span> Profit</span></div>
      <div style="display:flex;align-items:flex-end;gap:16px;height:170px;padding-top:8px;justify-content:space-around;">{rpbars}</div></div>
    <div class="card"><div class="card-head"><span class="card-ic indigo">{icon("plane")}</span><h3>Airline performance</h3></div>
      {table([('Airline',''),('Bookings','num'),('Revenue','num'),('Profit','num')], air_perf)}</div>
  </div>
  <div class="grid-2" style="margin-top:16px;">
    <div class="card"><div class="card-head"><span class="card-ic blue">{icon("hotel")}</span><h3>Hotel performance</h3></div>
      {table([('Hotel',''),('Bookings','num'),('Revenue','num'),('Profit','num')], htl_perf)}</div>
    <div class="card"><div class="card-head"><span class="card-ic amber">{icon("users")}</span><h3>Customer growth</h3></div>
      <div class="mini-kpis" style="grid-template-columns:1fr 1fr;gap:12px;">
        {minikpi(None,"","New (6 mo)","1,844")}{minikpi(None,"","Repeat rate","27%")}
        {minikpi(None,"","Avg order value","₹61,400")}{minikpi(None,"","Coupon uplift","+12%")}</div></div>
  </div>
</div>'''
add("N17-business-intelligence.html", page2("bi","Business Intelligence","B2C Management / Reports & Analytics", n17, h=1080))

# ================================================= Modals
banner_modal=f'''<div class="overlay"><div class="modal lg">
  <div class="modal-head"><h3>Edit banner — Year-End Sale</h3><span class="modal-close">×</span></div>
  <div class="modal-body">
    <div class="form-grid">
      <div class="field col-2"><label>Headline</label><input value="Year-End Sale — 15% off international packages"></div>
      <div class="field"><label>Placement</label><select><option>Hero slot</option><option>Secondary strip</option><option>Deals</option></select></div>
      <div class="field"><label>Link / CTA target</label><input value="/offers?code=YEAREND15"></div>
      <div class="field"><label>Start date</label><input type="date" value="2026-12-01"></div>
      <div class="field"><label>End date</label><input type="date" value="2026-12-31"></div>
      <div class="field col-2"><label>Devices</label><div class="pill-group"><span class="pill on">Desktop</span><span class="pill on">Mobile</span><span class="pill">Tablet</span></div></div>
    </div>
    <div class="section-title" style="margin-top:4px;">Banner image</div>
    <div style="display:flex;gap:12px;align-items:center;">
      {thumb("linear-gradient(135deg,#6D5DF6,#A78BFA)","HERO")}
      <div style="flex:1;border:1.5px dashed var(--border-strong);border-radius:12px;padding:20px;text-align:center;color:var(--muted);font-size:13px;">Drag an image here or <strong>browse</strong><div class="cell-sub">1600×500 recommended · JPG/PNG/WebP</div></div>
    </div>
  </div>
  <div class="modal-foot">{btn("Cancel","btn-ghost")}{btn("Save as draft","btn-ghost")}{btn("Publish","btn-navy")}</div>
</div></div>'''
add("N18-banner-edit-modal.html", page2("cms-banners","Homepage Banners","B2C Management / Website & Content", n01, overlay=banner_modal, h=820))

camp_modal=f'''<div class="overlay"><div class="modal lg">
  <div class="modal-head"><h3>New campaign</h3><span class="modal-close">×</span></div>
  <div class="modal-body">
    <div class="form-grid">
      <div class="field col-2"><label>Campaign name</label><input placeholder="Year-End Getaway"></div>
      <div class="field"><label>Start date</label><input type="date" value="2026-12-15"></div>
      <div class="field"><label>End date</label><input type="date" value="2027-01-02"></div>
      <div class="field"><label>Budget (₹)</label><input type="number" value="350000"></div>
      <div class="field"><label>Goal</label><select><option>Revenue</option><option>New customers</option><option>Reactivation</option></select></div>
      <div class="field col-2"><label>Channels</label><div class="pill-group"><span class="pill on">Email</span><span class="pill on">WhatsApp</span><span class="pill on">Popup</span><span class="pill">SMS</span><span class="pill">Banner</span></div></div>
    </div>
    <div class="section-title" style="margin-top:4px;">Attach to campaign</div>
    <div class="form-grid">
      <div class="field"><label>Coupons</label><select><option>YEAREND15, WELCOME500</option></select></div>
      <div class="field"><label>Theme</label><select><option>Christmas &amp; New Year</option><option>None</option></select></div>
      <div class="field"><label>Homepage banner</label><select><option>Year-End Sale</option><option>None</option></select></div>
      <div class="field"><label>Target segment</label><select><option>All customers</option><option>Lapsed (90 days)</option></select></div>
    </div>
  </div>
  <div class="modal-foot">{btn("Cancel","btn-ghost")}{btn("Create campaign","btn-navy")}</div>
</div></div>'''
add("N19-campaign-create-modal.html", page2("campaigns","Campaigns","B2C Management / Offers, Pricing & Marketing", n08, overlay=camp_modal, h=1050))

# ---------------------------------------------------------------- write
for fn, html in SCREENS:
    with io.open(os.path.join(PAGES, fn), "w", encoding="utf-8") as f:
        f.write(html)
print(f"wrote {len(SCREENS)} NEW pages to {PAGES}")
for fn,_ in SCREENS: print("  ", fn)
