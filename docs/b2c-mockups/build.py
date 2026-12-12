# -*- coding: utf-8 -*-
"""
Generator for the JackpotsWorld B2C Admin Portal UI mockups.
Writes one standalone HTML file per B2C sidebar section (+ key popup/workflow
screens) into ./pages/, all sharing assets/mockup.css. Static, no JS.
Run:  python build.py
"""
import os, io, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
PAGES = os.path.join(ROOT, "pages")
os.makedirs(PAGES, exist_ok=True)
with io.open(os.path.join(ROOT, "assets", "mockup.css"), "r", encoding="utf-8") as _f:
    CSS = _f.read()

# ---------------------------------------------------------------- icons (24x24 path bodies)
IC = {
  "dash":'<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
  "users":'<path d="M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="8.5" cy="7" r="4"/><path d="M20 8v6M23 11h-6"/>',
  "doc":'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/><path d="M9 15h6"/><path d="M9 11h2"/>',
  "refund":'<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/>',
  "star":'<path d="M12 2l2.9 6.6 7.1.6-5.4 4.7 1.7 7-6.3-3.9L5.7 21l1.7-7-5.4-4.7 7.1-.6z"/>',
  "enq":'<path d="M4 4h16v12H5.2L4 17.2z"/><path d="M8 9h8M8 12h5"/>',
  "chat":'<path d="M21 11.5a8.4 8.4 0 0 1-9 8.4 9 9 0 0 1-3.9-.9L3 21l1.9-5A8.4 8.4 0 0 1 12 3.1a8.4 8.4 0 0 1 9 8.4z"/>',
  "mail":'<path d="M3 8l7.89 5.26a2 2 0 0 0 2.22 0L21 8M5 19h14a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2Z"/>',
  "card":'<rect x="2" y="5" width="20" height="14" rx="2"/><line x1="2" y1="10" x2="22" y2="10"/><line x1="6" y1="15" x2="10" y2="15"/>',
  "recon":'<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
  "activity":'<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  "plane":'<path d="M17.8 19.2 16 11l3.5-3.5a2.1 2.1 0 0 0-3-3L13 8 4.8 6.2a.5.5 0 0 0-.5.8l3.5 4-2 2-2.4-.6a.5.5 0 0 0-.5.8L5 16l1.8 2.6a.5.5 0 0 0 .8-.5l-.6-2.4 2-2 4 3.5a.5.5 0 0 0 .8-.5Z"/>',
  "hotel":'<path d="M2 21V7a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v14"/><path d="M22 21V11a2 2 0 0 0-2-2h-4"/><line x1="2" y1="21" x2="22" y2="21"/><line x1="6" y1="9" x2="6" y2="9.01"/><line x1="6" y1="13" x2="6" y2="13.01"/><line x1="10" y1="9" x2="10" y2="9.01"/>',
  "pkg":'<path d="M20.9 19.8 17 13V5h1a1 1 0 0 0 0-2H6a1 1 0 0 0 0 2h1v8l-3.9 6.8A1.5 1.5 0 0 0 4.4 22h15.2a1.5 1.5 0 0 0 1.3-2.2Z"/>',
  "pin":'<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
  "report":'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/><line x1="9" y1="13" x2="15" y2="13"/><line x1="9" y1="17" x2="15" y2="17"/>',
  "bars":'<line x1="3" y1="21" x2="21" y2="21"/><rect x="5" y="11" width="4" height="8" rx="1"/><rect x="11" y="6" width="4" height="13" rx="1"/><rect x="17" y="14" width="4" height="5" rx="1"/>',
  "coupon":'<path d="M3 9a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2 2 2 0 0 0 0 4 2 2 0 0 1-2 2H5a2 2 0 0 1-2-2 2 2 0 0 0 0-4Z"/><path d="M13 7v10"/>',
  "supplier":'<path d="M3 21V8l9-5 9 5v13"/><path d="M3 21h18M9 21v-6h6v6"/>',
  "profile":'<circle cx="12" cy="8" r="4"/><path d="M4 21v-1a8 8 0 0 1 16 0v1"/>',
  "logout":'<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5"/><path d="M21 12H9"/>',
  "bell":'<path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
  "cal":'<rect x="3" y="4" width="18" height="17" rx="2.5"/><path d="M3 9h18M8 2v4M16 2v4"/>',
  "refresh":'<path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 4v5h-5"/>',
  "coins":'<ellipse cx="9" cy="6" rx="6" ry="3"/><path d="M3 6v6c0 1.7 2.7 3 6 3s6-1.3 6-3V6"/><path d="M21 10v4c0 1.7-2.7 3-6 3-1 0-2-.1-2.8-.3"/><path d="M15 10c2.9 0 6-1 6-3"/>',
  "check":'<path d="M22 11.1V12a10 10 0 1 1-5.9-9.1"/><path d="m9 11 3 3L22 4"/>',
  "ledger":'<path d="M5 4h11a2 2 0 0 1 2 2v14H7a2 2 0 0 1-2-2Z"/><path d="M9 4v16M12.5 9h3M12.5 13h3"/>',
  "wand":'<path d="M15 4V2M15 16v-2M8 9h2M20 9h2M17.8 11.8 19 13M15 9h0M17.8 6.2 19 5M3 21l9-9M12.2 6.2 11 5"/>',
  "share":'<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.6 13.5 6.8 4M15.4 6.5l-6.8 4"/>',
  "world":'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a15 15 0 0 1 0 18 15 15 0 0 1 0-18Z"/>',
  "shield":'<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/><path d="m9 12 2 2 4-4"/>',
  "clock":'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  "search":'<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  "phone":'<path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6 19.8 19.8 0 0 1-3.1-8.7A2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.3 1.8.6 2.6a2 2 0 0 1-.5 2.1L8 9.6a16 16 0 0 0 6 6l1.2-1.2a2 2 0 0 1 2.1-.5c.8.3 1.7.5 2.6.6a2 2 0 0 1 1.7 2Z"/>',
  "download":'<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M7 10l5 5 5-5"/><path d="M12 15V3"/>',
}
def icon(name, cls="icon"):
    return f'<svg class="{cls}" viewBox="0 0 24 24">{IC.get(name,"")}</svg>'

# ---------------------------------------------------------------- sidebar nav
NAV = [
  ("B2C Overview", [("b2c-dashboard","dash","B2C Dashboard",None)]),
  ("Customer Management", [
      ("b2c-customers","users","Customers",None),
      ("b2c-bookings","doc","Bookings",None),
      ("b2c-refunds","refund","Cancellations & Refunds",None),
      ("b2c-reviews","star","Reviews & Ratings",None),
      ("tour-package-enquiries","enq","Tour Package Enquiries","3"),
  ]),
  ("Support", [
      ("live-support","chat","Live Support","2"),
      ("b2c-communication","mail","Communication",None),
  ]),
  ("Payments & Finance", [
      ("customer-payments","card","Customer Payments",None),
      ("b2c-reconciliation","recon","Payment Reconciliation",None),
  ]),
  ("User Operations", [("b2c-activity","activity","User Activity",None)]),
  ("Catalogue Management", [
      ("b2c-cat-flights","plane","Flights",None),
      ("b2c-cat-hotels","hotel","Hotels",None),
      ("b2c-cat-packages","pkg","Tour Packages",None),
      ("b2c-cat-destinations","pin","Destinations",None),
  ]),
  ("Reports & Analytics", [
      ("b2c-reports","report","Reports",None),
      ("b2c-analytics","bars","Analytics",None),
  ]),
  ("Offers & Pricing", [
      ("b2c-coupons","coupon","Offers & Coupons",None),
      ("b2c-suppliers","supplier","Suppliers",None),
  ]),
]

def sidebar(active):
    out = ['<nav class="sidebar">']
    out.append('<div class="brand"><div class="brand-logo">JW</div>'
               '<div class="brand-name">JackpotsWorld<small>Tours &amp; Travels</small></div>'
               '<span class="brand-badge">Admin</span></div>')
    out.append('<div class="nav-mode"><button class="nav-mode-toggle">'
               + icon("users") + '<span>B2C Management</span>'
               + icon("plane","icon chev") + '</button></div>')
    for label, items in NAV:
        out.append(f'<div class="nav-group-label">{label}</div>')
        for sid, ic, text, badge in items:
            cls = "nav-item active" if sid == active else "nav-item"
            b = f'<span class="nav-badge">{badge}</span>' if badge else ''
            out.append(f'<a class="{cls}">{icon(ic)}<span>{text}</span>{b}</a>')
    out.append('<div class="nav-spacer"></div>')
    out.append('<div class="nav-group-label">Account</div>')
    out.append(f'<a class="nav-item">{icon("profile")}<span>Profile</span></a>')
    out.append(f'<a class="nav-item logout">{icon("logout")}<span>Sign Out</span></a>')
    out.append('</nav>')
    return "\n".join(out)

def topbar(title, crumb):
    return f'''<div class="topbar">
  <div><div class="crumb">{crumb}</div><h1>{title}</h1></div>
  <div class="topbar-right">
    <span class="pill-ctl">{icon("cal")} 27 Nov 2026</span>
    <span class="icon-btn">{icon("bell")}<span class="dot"></span></span>
    <span class="admin-chip"><span class="admin-avatar">RS</span>
      <span><span class="admin-chip-name">Rahul Sharma</span><br><span class="admin-chip-role">Operations Admin</span></span></span>
  </div>
</div>'''

def page(active, title, crumb, content, overlay="", h=1150):
    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=1440">
<title>{title} — B2C Admin Mockup</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<style>{CSS}</style>
<style>body{{min-height:{h}px;}}</style>
</head><body>
<div class="layout">
{sidebar(active)}
<div class="main">
{topbar(title, crumb)}
<div class="content">
{content}
</div></div></div>
{overlay}
</body></html>'''

# ---------------------------------------------------------------- component helpers
def badge(text, cls=""):
    return f'<span class="badge {cls}">{text}</span>'

def stars(n):
    return '<span class="stars">' + '★'*n + f'<span class="off">{"★"*(5-n)}</span></span>'

def kpi(ic, tone, label, val, money=False, delta=None):
    d = f'<span class="kpi-delta {delta[0]}">{delta[1]}</span>' if delta else ''
    mv = ' is-money' if money else ''
    return f'''<div class="kpi"><span class="kpi-ic {tone}">{icon(ic)}</span>
      <span class="kpi-label">{label}</span><span class="kpi-val{mv}">{val}</span>{d}</div>'''

def minikpi(ic, tone, label, val):
    ib = f'<span class="mk-ic {tone}">{icon(ic)}</span>' if ic else ''
    return f'<div class="mini-kpi">{ib}<span class="mk-lab">{label}</span><span class="mk-val">{val}</span></div>'

def pager(info, pages=5, cur=1):
    btns = ''.join(f'<span class="pg {"active" if i==cur else ""}">{i}</span>' for i in range(1,pages+1))
    return f'<div class="pagination"><span class="pg-info">{info}</span><span class="pg">‹</span>{btns}<span class="pg">›</span></div>'

def tabs(items):  # items: list of (label, count_or_None, active_bool)
    out=['<div class="ops-tabs">']
    for lab,cnt,act in items:
        c=f'<span class="cnt">{cnt}</span>' if cnt is not None else ''
        out.append(f'<span class="ops-tab {"active" if act else ""}">{lab}{c}</span>')
    out.append('</div>')
    return "\n".join(out)

def table(heads, rows):
    th=''.join(f'<th class="{c}">{h}</th>' for h,c in heads)
    tb=''.join('<tr>'+''.join(f'<td class="{c}">{v}</td>' for v,c in r)+'</tr>' for r in rows)
    return f'<div class="table-wrap"><table><thead><tr>{th}</tr></thead><tbody>{tb}</tbody></table></div>'

def filterbar(*controls):
    return '<div class="filter-bar">' + "".join(controls) + '</div>'
def f_search(ph):
    return f'<input type="text" placeholder="{ph}">'
def f_select(label, *opts):
    o=''.join(f'<option>{x}</option>' for x in opts)
    return f'<select class="status-select">{o}</select>'
def f_date():
    return '<input type="date" value="2026-11-01">'
def btn(text, cls="btn-ghost", ic=None):
    i=icon(ic)+' ' if ic else ''
    return f'<span class="btn {cls}">{i}{text}</span>'

RA = 'row-actions'  # right align action cell helper class via num? we'll just use inline
def actions(*bs):
    return '<div class="row-actions">'+"".join(bs)+'</div>'

SCREENS = []   # (filename, html)
def add(fn, html): SCREENS.append((fn, html))

# ============================================================ 01 Dashboard
donut = '''<div class="donut">
  <svg viewBox="0 0 160 160">
    <circle r="54" cx="80" cy="80" fill="none" stroke="var(--border)" stroke-width="20"/>
    <g transform="rotate(-90 80 80)">
      <circle r="54" cx="80" cy="80" fill="none" stroke="var(--success)" stroke-width="20" stroke-dasharray="214.6 124.7" stroke-dashoffset="0"/>
      <circle r="54" cx="80" cy="80" fill="none" stroke="var(--warning)" stroke-width="20" stroke-dasharray="51.8 287.5" stroke-dashoffset="-214.6"/>
      <circle r="54" cx="80" cy="80" fill="none" stroke="var(--info)" stroke-width="20" stroke-dasharray="56.6 282.7" stroke-dashoffset="-266.4"/>
      <circle r="54" cx="80" cy="80" fill="none" stroke="var(--danger)" stroke-width="20" stroke-dasharray="16.4 322.9" stroke-dashoffset="-323.0"/>
    </g>
    <text x="80" y="76" class="donut-num">1,284</text>
    <text x="80" y="96" class="donut-cap">bookings</text>
  </svg>
  <ul class="legend">
    <li><span class="dot bg-green"></span><span class="lab">Confirmed</span><span class="val">812</span><span class="shr">63%</span></li>
    <li><span class="dot bg-amber"></span><span class="lab">Pending</span><span class="val">196</span><span class="shr">15%</span></li>
    <li><span class="dot bg-blue"></span><span class="lab">Completed</span><span class="val">214</span><span class="shr">17%</span></li>
    <li><span class="dot bg-red"></span><span class="lab">Cancelled</span><span class="val">62</span><span class="shr">5%</span></li>
  </ul>
</div>'''
dash = f'''<div class="panel">
  <div class="panel-head"><h2>B2C Dashboard</h2><div class="spacer"></div>
    <span class="ops-sub" style="margin-right:4px;">As of 27 Nov 2026, 10:42</span>
    <select class="status-select" style="min-width:150px;"><option>Last 1 week</option></select>
    <span class="btn btn-ghost btn-sm">{icon("cal")}</span>
    <span class="btn btn-ghost btn-sm">{icon("refresh")} Refresh</span></div>
  <div class="kpis">
    {kpi("doc","blue","Total bookings","1,284")}
    {kpi("check","green","Service level","96%")}
    {kpi("coins","teal","Payments collected","₹1.24 Cr",money=True,delta=("up","▲ 8.4% vs prev"))}
    {kpi("ledger","indigo","Booked value","₹1.31 Cr",money=True)}
  </div>
  <div class="cards">
    <div class="card"><div class="card-head"><span class="card-ic blue">{icon("doc")}</span><h3>Bookings by status</h3></div>{donut}</div>
    <div class="card"><div class="card-head"><span class="card-ic teal">{icon("chat")}</span><h3>Customer Support</h3>
      <a class="card-link">Open Live Support →</a></div>
      <div class="tiles">
        <div class="tile blue"><div class="tile-val">9</div><div class="tile-label">Open conversations</div></div>
        <div class="tile amber"><div class="tile-val">3</div><div class="tile-label">Waiting unassigned</div></div>
        <div class="tile red"><div class="tile-val">5</div><div class="tile-label">Unread messages</div></div>
      </div>
      <p class="card-note">The support queue is always “right now”; the figures above are scoped to the selected period.</p>
    </div>
  </div>
</div>'''
add("01-dashboard.html", page("b2c-dashboard","B2C Dashboard","B2C Management / Overview", dash, h=980))

# ============================================================ 02 Customers
cust_rows = [
  [('<strong>JPW-C-10427</strong>','') ,('Ananya Iyer',''),('ananya.iyer@gmail.com',''),('+91 98200 14325',''),('12 Aug 2025',''),(badge('Active','active'),''),('7','num'),(actions(btn('View','btn-ghost btn-sm')),'')],
  [('<strong>JPW-C-10391</strong>','') ,('Vikram Desai',''),('vikram.desai@outlook.com',''),('+91 99302 55110',''),('28 Jul 2025',''),(badge('Active','active'),''),('3','num'),(actions(btn('View','btn-ghost btn-sm')),'')],
  [('<strong>JPW-G-20884</strong>','') ,('Meera Nair <span class="cell-sub">(guest)</span>',''),('meera.nair@yahoo.com',''),('+91 98451 70029',''),('03 Nov 2026',''),(badge('Active','active'),''),('1','num'),(actions(btn('View','btn-ghost btn-sm')),'')],
  [('<strong>JPW-C-10342</strong>','') ,('Rohit Khanna',''),('rohit.khanna@gmail.com',''),('+91 90045 88213',''),('14 Jun 2025',''),(badge('Blocked','blocked'),''),('11','num'),(actions(btn('View','btn-ghost btn-sm')),'')],
  [('<strong>JPW-C-10466</strong>','') ,('Fatima Shaikh',''),('fatima.shaikh@gmail.com',''),('+91 91670 33281',''),('21 Nov 2026',''),(badge('Active','active'),''),('0','num'),(actions(btn('View','btn-ghost btn-sm')),'')],
  [('<strong>JPW-C-10208</strong>','') ,('Arjun Reddy',''),('arjun.reddy@gmail.com',''),('+91 95552 90017',''),('09 Mar 2025',''),(badge('Active','active'),''),('19','num'),(actions(btn('View','btn-ghost btn-sm')),'')],
]
cust_heads=[('Customer ID',''),('Name',''),('Email',''),('Mobile',''),('Registered',''),('Status',''),('Bookings','num'),('Actions','')]
cust = f'''<div class="panel">
  <div class="panel-head"><h2>Customers</h2><span class="ops-sub">1,284 customers</span></div>
  {tabs([("All",None,True),("Active",None,False),("Blocked",None,False),("New (30 days)",None,False)])}
  <div class="type-toggle">{btn("Customer ID","btn-navy btn-sm")}{btn("My Guest","btn-ghost btn-sm")}</div>
  {filterbar(f_search("Search name, email, mobile or customer code…"))}
  {table(cust_heads, cust_rows)}
  {pager("Showing 1–6 of 1,284", 6, 1)}
</div>'''
add("02-customers.html", page("b2c-customers","Customers","B2C Management / Customer Management", cust, h=980))

# ============================================================ 03 Bookings
bk_rows=[
  [('<strong>JPW-BK-55120</strong>','')  ,('Ananya Iyer<span class="cell-sub">ananya.iyer@gmail.com</span>',''),(badge("Flight","accent"),''),('Mumbai → Dubai',''),('18 Dec 2026',''),('₹42,600','num'),(badge('Confirmed','confirmed'),''),(actions(btn('View','btn-ghost btn-sm')),'')],
  [('<strong>JPW-BK-55098</strong>','')  ,('Arjun Reddy<span class="cell-sub">arjun.reddy@gmail.com</span>',''),(badge("Package","accent"),''),('Bali 6N/7D',''),('05 Jan 2027',''),('₹1,86,400','num'),(badge('Pending','pending'),''),(actions(btn('View','btn-ghost btn-sm')),'')],
  [('<strong>JPW-BK-55071</strong>','')  ,('Meera Nair<span class="cell-sub">guest</span>',''),(badge("Hotel","accent"),''),('Taj Resort, Goa',''),('24 Dec 2026',''),('₹58,000','num'),(badge('Confirmed','confirmed'),''),(actions(btn('View','btn-ghost btn-sm')),'')],
  [('<strong>JPW-BK-55040</strong>','')  ,('Vikram Desai<span class="cell-sub">vikram.desai@outlook.com</span>',''),(badge("Flight","accent"),''),('Delhi → Singapore',''),('02 Dec 2026',''),('₹37,900','num'),(badge('Completed','completed'),''),(actions(btn('View','btn-ghost btn-sm')),'')],
  [('<strong>JPW-BK-54998</strong>','')  ,('Rohit Khanna<span class="cell-sub">rohit.khanna@gmail.com</span>',''),(badge("Package","accent"),''),('Kerala Backwaters',''),('15 Nov 2026',''),('₹94,200','num'),(badge('Cancelled','cancelled'),''),(actions(btn('View','btn-ghost btn-sm')),'')],
]
bk_heads=[('Booking ID',''),('Customer',''),('Service',''),('Destination',''),('Travel Date',''),('Amount','num'),('Status',''),('Actions','')]
bkg=f'''<div class="panel">
  <div class="panel-head"><h2>Bookings</h2><span class="ops-sub">892 bookings</span></div>
  {tabs([("All",None,True),("Flights",None,False),("Hotels",None,False),("Tour Packages",None,False)])}
  {filterbar(f_search("Search booking ID, customer, email or destination…"), f_select("Status","All statuses","Pending","Confirmed","Cancelled","Completed"))}
  {table(bk_heads, bk_rows)}
  {pager("Showing 1–5 of 892", 6, 1)}
</div>'''
add("03-bookings.html", page("b2c-bookings","Bookings","B2C Management / Customer Management", bkg, h=900))

# ============================================================ 04 Cancellations & Refunds
cx_rows=[
  [('<strong>JPW-CX-3042</strong>',''),('JPW-BK-54998',''),('Rohit Khanna',''),(badge('Package','accent'),''),('Change of plans',''),('14 Nov 2026',''),(badge('Pending','pending'),''),('₹84,780','num'),(actions(btn('Review','btn-navy btn-sm')),'')],
  [('<strong>JPW-CX-3038</strong>',''),('JPW-BK-54873',''),('Sanjay Mehta',''),(badge('Flight','accent'),''),('Medical emergency',''),('12 Nov 2026',''),(badge('Approved','approved'),''),('₹18,200','num'),(actions(btn('Settle refund','btn-navy btn-sm')),'')],
  [('<strong>JPW-CX-3031</strong>',''),('JPW-BK-54790',''),('Priya Menon',''),(badge('Hotel','accent'),''),('Duplicate booking',''),('09 Nov 2026',''),(badge('Refunded','approved'),''),('₹26,500','num'),(actions(btn('View','btn-ghost btn-sm')),'')],
  [('<strong>JPW-CX-3022</strong>',''),('JPW-BK-54651',''),('Kabir Singh',''),(badge('Flight','accent'),''),('Found cheaper fare',''),('05 Nov 2026',''),(badge('Rejected','rejected'),''),('—','num'),(actions(btn('View','btn-ghost btn-sm')),'')],
]
cx_heads=[('Cancellation ID',''),('Booking ID',''),('Customer',''),('Service',''),('Reason',''),('Requested',''),('Status',''),('Refund Amount','num'),('Actions','')]
refunds=f'''<div class="panel">
  <div class="panel-head"><h2>Cancellations &amp; Refunds</h2><span class="ops-sub">7 pending requests</span></div>
  {tabs([("Pending",4,True),("Approved",3,False),("Refunded",12,False),("Rejected",2,False)])}
  {filterbar(f_search("Search request ID, booking ID, customer or email…"))}
  {table(cx_heads, cx_rows)}
  {pager("Showing 1–4 of 7", 3, 1)}
</div>'''
add("04-refunds.html", page("b2c-refunds","Cancellations & Refunds","B2C Management / Customer Management", refunds, h=820))

# ============================================================ 05 Reviews & Ratings
rv_analytics=f'''<div class="mini-kpis" style="margin-bottom:20px;">
  {minikpi("star","amber","Average rating","4.6 ★")}
  {minikpi("star","blue","Total reviews","1,042")}
  {minikpi("clock","amber","Pending moderation","8")}
  {minikpi("check","green","Published","1,016")}
</div>'''
rv_rows=[
  [('Ananya Iyer<span class="cell-sub">ananya.iyer@gmail.com</span>',''),(badge('Package','accent'),''),('Bali 6N/7D',''),(stars(5),''),('Flawless trip, our guide was superb and the hotel was beyond expectations.',''),(badge('Pending','pending'),''),('26 Nov 2026',''),(actions(btn('Approve','btn-success btn-sm'),btn('Reject','btn-ghost btn-sm')),'')],
  [('Vikram Desai',''),(badge('Flight','accent'),''),('DEL → SIN',''),(stars(4),''),('Smooth booking, fare was competitive. Check-in support was quick.',''),(badge('Published','approved'),''),('22 Nov 2026',''),(actions(btn('Hide','btn-ghost btn-sm')),'')],
  [('Rohit Khanna',''),(badge('Hotel','accent'),''),('Taj Resort, Goa',''),(stars(2),''),('Room was not ready on arrival; took two hours to sort out.',''),(badge('Pending','pending'),''),('21 Nov 2026',''),(actions(btn('Approve','btn-success btn-sm'),btn('Reject','btn-ghost btn-sm')),'')],
  [('Priya Menon',''),(badge('Package','accent'),''),('Kerala Backwaters',''),(stars(5),''),('Beautiful houseboat stay. Would book again through JackpotsWorld.',''),(badge('Published','approved'),''),('18 Nov 2026',''),(actions(btn('Hide','btn-ghost btn-sm')),'')],
]
rv_heads=[('Customer',''),('Product',''),('Item',''),('Rating',''),('Review',''),('Status',''),('Date',''),('Actions','')]
reviews=f'''<div class="panel">
  <div class="panel-head"><h2>Reviews &amp; Ratings</h2></div>
  <p class="ops-sub" style="margin:-8px 0 16px;">Approving publishes a review; rejecting hides it. Customers’ words and ratings are never editable.</p>
  {rv_analytics}
  {tabs([("All",None,True),("Pending",8,False),("Published",None,False),("Hidden",None,False)])}
  {filterbar(f_search("Search customer, email or review text…"), f_select("Product","All products","Flights","Hotels","Tour Packages"), f_select("Rating","All ratings","5 stars","4 stars","3 stars","2 stars","1 star"))}
  {table(rv_heads, rv_rows)}
  {pager("Showing 1–4 of 1,042", 6, 1)}
</div>'''
add("05-reviews.html", page("b2c-reviews","Reviews & Ratings","B2C Management / Customer Management", reviews, h=1000))

# ============================================================ 06 Tour Package Enquiries
tpe_rows=[
  [('<strong>JPW-TPE-781</strong>',''),('Neha Kapoor<span class="cell-sub">+91 98100 22114</span>',''),('Maldives Honeymoon',''),('12 Feb 2027',''),(badge('New','new'),''),('—',''),('26 Nov 2026',''),(actions(btn('Open','btn-navy btn-sm')),'')],
  [('<strong>JPW-TPE-779</strong>',''),('Suresh Patel<span class="cell-sub">+91 99250 71830</span>',''),('Europe 10N (3 countries)',''),('05 Apr 2027',''),(badge('Assigned','accent'),''),('Priya M.',''),('25 Nov 2026',''),(actions(btn('Open','btn-navy btn-sm')),'')],
  [('<strong>JPW-TPE-776</strong>',''),('Divya Rao<span class="cell-sub">+91 90084 55012</span>',''),('Andaman 5N/6D',''),('20 Dec 2026',''),(badge('Quote Sent','pending'),''),('Rahul S.',''),('23 Nov 2026',''),(actions(btn('Open','btn-navy btn-sm')),'')],
  [('<strong>JPW-TPE-770</strong>',''),('Imran Qureshi',''),('Thailand Group (8 pax)',''),('14 Jan 2027',''),(badge('Converted','approved'),''),('Rahul S.',''),('19 Nov 2026',''),(actions(btn('Open','btn-ghost btn-sm')),'')],
]
tpe_heads=[('Enquiry ID',''),('Customer',''),('Package',''),('Preferred Date',''),('Status',''),('Assigned',''),('Created',''),('Actions','')]
tpe=f'''<div class="panel">
  <div class="panel-head"><h2>Tour Package Enquiries</h2><span class="ops-sub">3 new · 11 open</span></div>
  {filterbar(f_select("Status","All","New","Assigned","Contacted","Quote Sent","Converted","Closed","Cancelled"), f_search("Reference, name, email, mobile or package"), btn("Refresh","btn-ghost btn-sm","refresh"))}
  {table(tpe_heads, tpe_rows)}
  {pager("Showing 1–4 of 34", 5, 1)}
</div>'''
add("06-tour-package-enquiries.html", page("tour-package-enquiries","Tour Package Enquiries","B2C Management / Customer Management", tpe, h=760))

# ============================================================ 07 Live Support (3 pane)
ls_queue_items=[
  ("AI","Ananya Iyer","Refund for JPW-BK-54998…","2m","waiting",True),
  ("VD","Vikram Desai","Is my e-ticket issued?","6m","active",False),
  ("MN","Meera Nair","Change hotel dates","14m","waiting",False),
  ("RK","Rohit Khanna","Payment failed twice","22m","active",False),
]
def ls_item(av,name,msg,t,st,active):
    cls="als-item active" if active else "als-item"
    dot={"waiting":"bg-amber","active":"bg-green"}[st]
    return f'''<div class="{cls}" style="display:flex;gap:11px;padding:12px;border-radius:12px;{'background:var(--accent-soft);' if active else ''}border:1px solid {'var(--accent-line)' if active else 'transparent'};margin-bottom:6px;">
      <span class="admin-avatar" style="background:linear-gradient(135deg,var(--violet-400),var(--violet-600));">{av}</span>
      <div style="min-width:0;flex:1;"><div style="display:flex;align-items:center;gap:6px;"><strong style="font-size:13px;">{name}</strong><span class="dot {dot}" style="width:7px;height:7px;border-radius:50%;margin-left:auto;"></span><span class="cell-sub" style="margin:0;">{t}</span></div>
      <div class="cell-sub" style="margin:2px 0 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{msg}</div></div></div>'''
ls_queue="".join(ls_item(*x) for x in ls_queue_items)
def bubble(side,text,time):
    if side=="in":
        return f'<div style="max-width:72%;align-self:flex-start;background:var(--surface-3);padding:10px 13px;border-radius:14px 14px 14px 4px;font-size:13px;margin-bottom:10px;">{text}<div class="cell-sub" style="margin-top:4px;">{time}</div></div>'
    return f'<div style="max-width:72%;align-self:flex-end;background:var(--accent);color:#fff;padding:10px 13px;border-radius:14px 14px 4px 14px;font-size:13px;margin-bottom:10px;">{text}<div style="font-size:11px;opacity:.8;margin-top:4px;">{time}</div></div>'
ls_thread = (bubble("in","Hi, I cancelled my Kerala package (JPW-BK-54998) but haven’t seen the refund yet.","10:31")
  + bubble("out","Hello Ananya! I can see the cancellation was approved. The refund of ₹84,780 is being processed to your original card.","10:33")
  + bubble("in","Great, how long will it take?","10:34")
  + bubble("out","Typically 5–7 business days. I’ll stay on this chat until it’s confirmed. 🙂","10:34"))
livesupport=f'''<div style="display:grid;grid-template-columns:300px 1fr 280px;gap:16px;height:720px;">
  <aside class="panel" style="padding:14px;display:flex;flex-direction:column;overflow:hidden;">
    {filterbar(f_search("Name, email, booking ref…"))}
    {tabs([("Waiting",2,True),("Active",2,False),("Resolved",0,False),("Closed",0,False)])}
    <div style="overflow:auto;margin-top:10px;flex:1;">{ls_queue}</div>
  </aside>
  <main class="panel" style="padding:0;display:flex;flex-direction:column;overflow:hidden;">
    <div style="display:flex;align-items:center;gap:10px;padding:14px 18px;border-bottom:1px solid var(--border);">
      <span class="admin-avatar" style="background:linear-gradient(135deg,var(--violet-400),var(--violet-600));">AI</span>
      <div><strong>Ananya Iyer</strong><div class="cell-sub" style="margin:0;">Conversation #CHT-20514 · Waiting</div></div>
      <div class="spacer" style="flex:1;"></div>
      {btn("Call","btn-ghost btn-sm","phone")}{btn("Accept chat","btn-navy btn-sm")}{btn("Resolve","btn-ghost btn-sm")}
    </div>
    <div style="flex:1;overflow:auto;padding:18px;display:flex;flex-direction:column;background:var(--surface-2);">{ls_thread}</div>
    <div style="display:flex;gap:9px;padding:13px 16px;border-top:1px solid var(--border);">
      <input class="input" style="max-width:none;flex:1;background-image:none;padding-left:13px;" placeholder="Type a reply…">
      {btn("Attach","btn-ghost btn-sm")}{btn("Internal note","btn-ghost btn-sm")}{btn("Send","btn-navy btn-sm")}
    </div>
  </main>
  <aside class="panel" style="padding:16px;">
    <div class="section-title">Customer</div>
    <div class="info-item" style="margin-bottom:12px;"><label>Name</label><div class="v">Ananya Iyer</div></div>
    <div class="info-item" style="margin-bottom:12px;"><label>Customer ID</label><div class="v">JPW-C-10427</div></div>
    <div class="info-item" style="margin-bottom:12px;"><label>Email</label><div class="v">ananya.iyer@gmail.com</div></div>
    <div class="info-item" style="margin-bottom:12px;"><label>Phone</label><div class="v">+91 98200 14325</div></div>
    <div class="section-title" style="margin-top:18px;">Recent booking</div>
    <div class="info-item" style="margin-bottom:8px;"><label>JPW-BK-54998 · Kerala</label><div class="v">{badge("Cancelled","cancelled")}</div></div>
    <div class="info-item"><label>Refund</label><div class="v">₹84,780 · {badge("Processing","pending")}</div></div>
  </aside>
</div>'''
add("07-live-support.html", page("live-support","Live Support","B2C Management / Support", livesupport, h=820))

# ============================================================ 08 Communication
com_rows=[
  [('26 Nov 2026, 14:02',''),('Ananya Iyer',''),(badge('Booking','accent'),''),('Your Dubai flight is confirmed — e-ticket attached.',''),('JPW-BK-55120',''),(badge('Read','approved'),'')],
  [('26 Nov 2026, 09:40',''),('Arjun Reddy',''),(badge('Payment','accent'),''),('Payment received for Bali package.',''),('JPW-BK-55098',''),(badge('Unread','pending'),'')],
  [('25 Nov 2026, 18:15',''),('Rohit Khanna',''),(badge('Refund','accent'),''),('Your refund of ₹84,780 has been initiated.',''),('JPW-CX-3042',''),(badge('Read','approved'),'')],
  [('25 Nov 2026, 11:20',''),('All active customers',''),(badge('Promotion','info'),''),('Year-end sale — flat 15% off international packages.',''),('—',''),(badge('Sent','approved'),'')],
]
com_heads=[('Sent',''),('Customer',''),('Type',''),('Message',''),('Reference',''),('Status','')]
comm=f'''<div class="panel">
  <div class="panel-head"><h2>Communication</h2></div>
  <p class="ops-sub" style="margin:-8px 0 14px;">A read-only record of what customers have been sent and have said. Chats are answered on Live Support.</p>
  {tabs([("Notifications",None,True),("Tickets (history)",None,False),("Chat history",None,False)])}
  <div style="display:flex;gap:10px;margin:14px 0;">{btn("Send a notification","btn-navy","bell")}{btn("Send an email","btn-ghost","mail")}</div>
  <div class="mini-kpis" style="grid-template-columns:repeat(3,1fr);margin-bottom:16px;">
    {minikpi(None,"","Sent (30 days)","4,128")}{minikpi(None,"","Delivered","4,061")}{minikpi(None,"","Failed","67")}
  </div>
  {filterbar(f_search("Search customer, title, message or reference…"), f_select("Type","All types","Booking","Payment","Refund","Promotion"), f_select("Read","Read & unread","Read","Unread"))}
  {table(com_heads, com_rows)}
  {pager("Showing 1–4 of 4,128", 6, 1)}
</div>'''
add("08-communication.html", page("b2c-communication","Communication","B2C Management / Support", comm, h=960))

# ============================================================ 09 Customer Payments
cp_rows=[
  [('JPW-BK-55120',''),('Ananya Iyer',''),('₹42,600','num'),(badge('Captured','paid'),''),('Card',''),('Razorpay',''),(badge('Confirmed','confirmed'),''),('18 Nov 2026',''),(actions(btn('View','btn-ghost btn-sm')),'')],
  [('JPW-BK-55098',''),('Arjun Reddy',''),('₹1,86,400','num'),(badge('Pending','pending'),''),('UPI',''),('Razorpay',''),(badge('Pending','pending'),''),('26 Nov 2026',''),(actions(btn('View','btn-ghost btn-sm')),'')],
  [('JPW-BK-54998',''),('Rohit Khanna',''),('₹94,200','num'),(badge('Refunded','accent'),''),('Card',''),('HDFC',''),(badge('Cancelled','cancelled'),''),('02 Nov 2026',''),(actions(btn('View','btn-ghost btn-sm')),'')],
  [('JPW-BK-55040',''),('Vikram Desai',''),('₹37,900','num'),(badge('Captured','paid'),''),('Net Banking',''),('Razorpay',''),(badge('Completed','completed'),''),('28 Oct 2026',''),(actions(btn('View','btn-ghost btn-sm')),'')],
]
cp_heads=[('Booking',''),('Customer',''),('Amount','num'),('Payment',''),('Method',''),('Provider',''),('Booking status',''),('When',''),('Actions','')]
custpay=f'''<div class="panel">
  <div class="panel-head"><h2>Customer Payments</h2></div>
  <p class="ops-sub" style="margin:-8px 0 14px;">Payments made by customers for their own bookings. Read-only — this is the record of truth.</p>
  {tabs([("All",None,True),("Captured",None,False),("Pending",None,False),("Refunded",None,False)])}
  {filterbar(f_search("Search booking reference, customer or provider ID…"), f_select("Product","All products","Packages","Hotels","Flights"))}
  {table(cp_heads, cp_rows)}
  {pager("Showing 1–4 of 2,310", 6, 1)}
</div>'''
add("09-customer-payments.html", page("customer-payments","Customer Payments","B2C Management / Payments & Finance", custpay, h=820))

# ============================================================ 10 Payment Reconciliation
rc_rows=[
  [('TXN-9A41C2',''),('JPW-BK-55120',''),('Ananya Iyer',''),(badge('Flight','accent'),''),('₹42,600','num'),('₹42,600','num'),(badge('Captured','paid'),''),(badge('Matched','approved'),''),(actions(btn('Verify','btn-ghost btn-sm')),'')],
  [('TXN-9A38F0',''),('JPW-BK-55098',''),('Arjun Reddy',''),(badge('Package','accent'),''),('₹1,86,400','num'),('₹1,86,400','num'),(badge('Pending','pending'),''),(badge('Awaiting','pending'),''),(actions(btn('Verify','btn-navy btn-sm')),'')],
  [('TXN-9A1177',''),('JPW-BK-54873',''),('Sanjay Mehta',''),(badge('Flight','accent'),''),('₹18,200','num'),('₹16,500','num'),(badge('Captured','paid'),''),(badge('Mismatch','danger'),''),(actions(btn('Verify','btn-navy btn-sm')),'')],
]
rc_heads=[('Transaction ID',''),('Booking ID',''),('Customer',''),('Service',''),('Expected','num'),('Gateway','num'),('Payment Status',''),('Reconciliation',''),('Action','')]
recon=f'''<div class="panel">
  <div class="panel-head"><h2>Payment Reconciliation</h2><span class="ops-sub">Read-only — Customer Payments is the record of truth.</span></div>
  <div class="note-box">{icon("recon")} Verifies a captured payment against its own gateway, on demand. Mismatches are flagged for Finance.</div>
  {filterbar(f_search("Search booking reference, customer or provider ID…"), f_select("Product","All products","Packages","Hotels","Flights"))}
  {table(rc_heads, rc_rows)}
  {pager("Showing 1–3 of 2,310", 6, 1)}
</div>'''
add("10-reconciliation.html", page("b2c-reconciliation","Payment Reconciliation","B2C Management / Payments & Finance", recon, h=760))

# ============================================================ 11 User Activity
act_summary=f'''<div class="mini-kpis" style="margin-bottom:18px;">
  {minikpi("activity","blue","Events today","3,914")}{minikpi("users","green","Active sessions","142")}
  {minikpi("check","teal","Successful logins","1,205")}{minikpi("shield","red","Failed logins","37")}
</div>'''
act_rows=[
  [('27 Nov 2026, 10:38',''),('Ananya Iyer',''),(badge('Booking','accent'),''),('Viewed booking JPW-BK-55120',''),(badge('Success','approved'),''),('49.36.x.x',''),('Chrome · Windows','')],
  [('27 Nov 2026, 10:31',''),('Vikram Desai',''),(badge('Auth','accent'),''),('Signed in',''),(badge('Success','approved'),''),('106.51.x.x',''),('Safari · iPhone','')],
  [('27 Nov 2026, 10:22',''),('— (unknown)',''),(badge('Auth','accent'),''),('Failed login (wrong OTP)',''),(badge('Failed','danger'),''),('14.98.x.x',''),('Chrome · Android','')],
  [('27 Nov 2026, 09:58',''),('Arjun Reddy',''),(badge('Payment','accent'),''),('Initiated payment for JPW-BK-55098',''),(badge('Success','approved'),''),('223.185.x.x',''),('Edge · Windows','')],
]
act_heads=[('When',''),('Customer',''),('Module',''),('Action',''),('Outcome',''),('IP',''),('Device','')]
activity=f'''<div class="panel">
  <div class="panel-head"><h2>User Activity</h2><span class="ops-sub">3,914 events today</span></div>
  {act_summary}
  {tabs([("Activity log",None,True),("Sessions",None,False)])}
  {filterbar(f_search("Search customer, action, description or IP…"), f_select("Module","All modules","Auth","Booking","Payment","Profile"), f_select("Outcome","Any outcome","Success","Failed"), f_date(), f_date())}
  {table(act_heads, act_rows)}
  {pager("Showing 1–4 of 3,914", 6, 1)}
</div>'''
add("11-user-activity.html", page("b2c-activity","User Activity","B2C Management / User Operations", activity, h=940))

# ============================================================ 12 Flights (supplier status)
flights=f'''<div class="panel">
  <div class="panel-head"><h2>Flights</h2><span class="ops-sub">Supplier-driven. Flights are searched live and never stocked, so there is nothing to create or edit here.</span></div>
  <div class="cards" style="grid-template-columns:1fr 1fr;">
    <div class="card"><div class="card-head"><span class="card-ic indigo">TBO</span><h3>TBO (TekTravels)</h3>
      <span style="margin-left:auto;">{badge("Not connected","pending")}</span></div>
      <div class="detail-grid" style="grid-template-columns:1fr 1fr;">
        <div class="info-item"><label>Supplier</label><div class="v">TBO — TekTravels</div></div>
        <div class="info-item"><label>Service</label><div class="v">Flights (live search)</div></div>
        <div class="info-item"><label>Environment</label><div class="v">Sandbox</div></div>
        <div class="info-item"><label>Adapter</label><div class="v">Not yet integrated</div></div>
      </div>
      <div class="note-box warn">{icon("plane")} TBO is the chosen flight supplier. No adapter is live yet — flight search is disabled on the public site until the integration ships.</div>
      <div style="display:flex;gap:9px;">{btn("Run health check","btn-ghost btn-sm","refresh")}{btn("View API logs","btn-ghost btn-sm","doc")}</div>
    </div>
    <div class="card"><div class="card-head"><span class="card-ic blue">{icon("bars")}</span><h3>Search activity (30 days)</h3></div>
      <div class="mini-kpis" style="grid-template-columns:1fr 1fr;gap:12px;">
        {minikpi(None,"","Searches","—")}{minikpi(None,"","Avg response","—")}
        {minikpi(None,"","Errors","—")}{minikpi(None,"","Last success","—")}
      </div>
      <p class="card-note">Metrics populate once the supplier adapter is connected.</p>
    </div>
  </div>
</div>'''
add("12-flights.html", page("b2c-cat-flights","Flights","B2C Management / Catalogue Management", flights, h=720))

# ============================================================ 13 Hotels
htl_rows=[
  [('<strong>Taj Resort &amp; Spa</strong>',''),('Candolim, Goa',''),('★★★★★',''),('₹12,500','num'),('18','num'),(badge('Active','active'),''),(actions(btn('Edit','btn-ghost btn-sm'),btn('Disable','btn-ghost btn-sm')),'')],
  [('<strong>Lemon Tree Premier</strong>',''),('Kochi, Kerala',''),('★★★★',''),('₹6,900','num'),('12','num'),(badge('Active','active'),''),(actions(btn('Edit','btn-ghost btn-sm'),btn('Disable','btn-ghost btn-sm')),'')],
  [('<strong>Atlantis The Palm</strong>',''),('Dubai, UAE',''),('★★★★★',''),('₹48,200','num'),('24','num'),(badge('Active','active'),''),(actions(btn('Edit','btn-ghost btn-sm'),btn('Disable','btn-ghost btn-sm')),'')],
  [('<strong>Hotel Sea Breeze</strong>',''),('Port Blair, Andaman',''),('★★★',''),('₹4,300','num'),('0','num'),(badge('Disabled','inactive'),''),(actions(btn('Edit','btn-ghost btn-sm'),btn('Enable','btn-ghost btn-sm')),'')],
]
htl_heads=[('Hotel',''),('Location',''),('Stars',''),('From / night','num'),('Rooms active','num'),('Status',''),('Actions','')]
hotels=f'''<div class="panel">
  <div class="panel-head"><h2>Hotels</h2><span class="ops-sub">48 hotels · 44 active</span></div>
  {filterbar(f_search("Search hotel name, location or city…"), f_select("Status","All hotels","Active","Disabled"), btn("+ New hotel","btn-navy btn-sm"))}
  {table(htl_heads, htl_rows)}
  {pager("Showing 1–4 of 48", 6, 1)}
</div>'''
add("13-hotels.html", page("b2c-cat-hotels","Hotels","B2C Management / Catalogue Management", hotels, h=760))

# ============================================================ 14 Tour Packages
pkg_rows=[
  [('<strong>Bali Bliss 6N/7D</strong>',''),(badge('International','accent'),''),('7','num'),('₹1,24,900','num'),('Weekly',''),(badge('Active','active'),''),(actions(btn('Edit','btn-ghost btn-sm'),btn('Disable','btn-ghost btn-sm')),'')],
  [('<strong>Kerala Backwaters 5N/6D</strong>',''),(badge('Domestic','accent'),''),('6','num'),('₹54,500','num'),('Daily',''),(badge('Active','active'),''),(actions(btn('Edit','btn-ghost btn-sm'),btn('Disable','btn-ghost btn-sm')),'')],
  [('<strong>Char Dham Yatra</strong>',''),(badge('Pilgrimage','accent'),''),('11','num'),('₹89,000','num'),('Seasonal',''),(badge('Active','active'),''),(actions(btn('Edit','btn-ghost btn-sm'),btn('Disable','btn-ghost btn-sm')),'')],
  [('<strong>Dubai Extravaganza 4N/5D</strong>',''),(badge('International','accent'),''),('5','num'),('₹76,400','num'),('Weekly',''),(badge('Disabled','inactive'),''),(actions(btn('Edit','btn-ghost btn-sm'),btn('Enable','btn-ghost btn-sm')),'')],
]
pkg_heads=[('Package',''),('Trip type',''),('Days','num'),('From price','num'),('Departures',''),('Status',''),('Actions','')]
packages=f'''<div class="panel">
  <div class="panel-head"><h2>Tour Packages</h2><span class="ops-sub">26 packages</span></div>
  {filterbar(f_search("Search package or destination…"), f_select("Trip type","All trip types","Domestic","Pilgrimage","International"), f_select("Status","All packages","Active","Disabled"), btn("New package","btn-navy btn-sm"))}
  {table(pkg_heads, pkg_rows)}
  {pager("Showing 1–4 of 26", 4, 1)}
</div>'''
add("14-packages.html", page("b2c-cat-packages","Tour Packages","B2C Management / Catalogue Management", packages, h=760))

# ============================================================ 15 Destinations
dst_rows=[
  [('1','num'),('<strong>Goa</strong>',''),(badge('On homepage','accent'),''),('6','num'),('11','num'),(badge('Active','active'),''),(actions('<span class="btn btn-ghost btn-sm">↑</span>','<span class="btn btn-ghost btn-sm">↓</span>',btn('Edit','btn-ghost btn-sm')),'')],
  [('2','num'),('<strong>Dubai</strong>',''),(badge('On homepage','accent'),''),('3','num'),('9','num'),(badge('Active','active'),''),(actions('<span class="btn btn-ghost btn-sm">↑</span>','<span class="btn btn-ghost btn-sm">↓</span>',btn('Edit','btn-ghost btn-sm')),'')],
  [('3','num'),('<strong>Kerala</strong>',''),(badge('On homepage','accent'),''),('5','num'),('7','num'),(badge('Active','active'),''),(actions('<span class="btn btn-ghost btn-sm">↑</span>','<span class="btn btn-ghost btn-sm">↓</span>',btn('Edit','btn-ghost btn-sm')),'')],
  [('4','num'),('<strong>Bali</strong>',''),('—',''),('2','num'),('6','num'),(badge('Active','active'),''),(actions('<span class="btn btn-ghost btn-sm">↑</span>','<span class="btn btn-ghost btn-sm">↓</span>',btn('Edit','btn-ghost btn-sm')),'')],
]
dst_heads=[('Order','num'),('Destination',''),('Homepage',''),('Locations','num'),('Active hotels','num'),('Status',''),('Actions','')]
dest=f'''<div class="panel">
  <div class="panel-head"><h2>Destinations</h2><span class="ops-sub">18 destinations</span></div>
  <p class="ops-sub" style="margin:-8px 0 14px;">“Popular” destinations are the first ones in this order — shown on the homepage. Use the arrows to reorder.</p>
  {filterbar(f_search("Search destination, country or address…"), btn("Add destination","btn-navy btn-sm"))}
  {table(dst_heads, dst_rows)}
</div>'''
add("15-destinations.html", page("b2c-cat-destinations","Destinations","B2C Management / Catalogue Management", dest, h=700))

# ============================================================ 16 Reports
rep_rows=[
  [('18 Nov 2026',''),('JPW-BK-55120',''),('Ananya Iyer',''),(badge('Flight','accent'),''),('₹42,600','num'),(badge('Confirmed','confirmed'),'')],
  [('26 Nov 2026',''),('JPW-BK-55098',''),('Arjun Reddy',''),(badge('Package','accent'),''),('₹1,86,400','num'),(badge('Pending','pending'),'')],
  [('24 Nov 2026',''),('JPW-BK-55071',''),('Meera Nair',''),(badge('Hotel','accent'),''),('₹58,000','num'),(badge('Confirmed','confirmed'),'')],
]
rep_heads=[('Date',''),('Booking ID',''),('Customer',''),('Service',''),('Amount','num'),('Status','')]
reports=f'''<div class="panel">
  <div class="panel-head"><h2>B2C Reports</h2><span class="ops-sub">Choose a report, narrow it, preview, then download.</span></div>
  {filterbar(f_select("Report","Bookings","Payments","Refunds","Reviews","Customers"), f_date(), f_date(), f_select("Status","All","Confirmed","Pending","Cancelled","Completed"), f_select("Service","All services","Flights","Hotels","Packages"))}
  <p class="cell-sub" style="margin:4px 0 12px;">Bookings · 01 Nov 2026 – 27 Nov 2026 · 412 records</p>
  <div style="display:flex;gap:9px;margin-bottom:16px;">{btn("Download CSV","btn-ghost btn-sm","download")}{btn("Download Excel","btn-ghost btn-sm","download")}{btn("Download PDF","btn-ghost btn-sm","download")}</div>
  <div class="section-title">Preview</div>
  {table(rep_heads, rep_rows)}
</div>'''
add("16-reports.html", page("b2c-reports","Reports","B2C Management / Reports & Analytics", reports, h=720))

# ============================================================ 17 Analytics
def bar(h,label,val):
    return f'<div style="display:flex;flex-direction:column;align-items:center;gap:6px;flex:1;"><div style="font-size:10.5px;font-weight:700;color:var(--muted);">{val}</div><div style="width:70%;height:{h}px;background:linear-gradient(180deg,var(--violet-400),var(--violet-600));border-radius:7px 7px 0 0;"></div><div style="font-size:11px;color:var(--muted);">{label}</div></div>'
bars=''.join([bar(72,"Jun","₹71L"),bar(96,"Jul","₹94L"),bar(84,"Aug","₹82L"),bar(120,"Sep","₹1.18Cr"),bar(108,"Oct","₹1.06Cr"),bar(134,"Nov","₹1.31Cr")])
analytics=f'''<div class="panel">
  <div class="panel-head"><h2>B2C Analytics</h2></div>
  {filterbar(f_select("Period","Last 6 months","Last 3 months","Last 12 months","Last 24 months"))}
  <div class="mini-kpis" style="margin:8px 0 20px;">
    {minikpi("coins","teal","Revenue (6 mo)","₹6.02 Cr")}{minikpi("doc","blue","Bookings","4,912")}
    {minikpi("users","green","New customers","1,844")}{minikpi("refund","amber","Cancellation rate","4.8%")}
  </div>
  <div class="cards" style="grid-template-columns:1.4fr 1fr;">
    <div class="card"><div class="card-head"><span class="card-ic teal">{icon("bars")}</span><h3>Revenue by month</h3></div>
      <div style="display:flex;align-items:flex-end;gap:10px;height:170px;padding-top:8px;">{bars}</div></div>
    <div class="card"><div class="card-head"><span class="card-ic indigo">{icon("pkg")}</span><h3>Revenue by service</h3></div>
      <ul class="legend">
        <li><span class="dot bg-blue"></span><span class="lab">Tour Packages</span><span class="val">₹3.1 Cr</span><span class="shr">52%</span></li>
        <li><span class="dot" style="background:var(--violet-500);"></span><span class="lab">Flights</span><span class="val">₹1.7 Cr</span><span class="shr">28%</span></li>
        <li><span class="dot bg-green"></span><span class="lab">Hotels</span><span class="val">₹1.2 Cr</span><span class="shr">20%</span></li>
      </ul></div>
  </div>
</div>'''
add("17-analytics.html", page("b2c-analytics","Analytics","B2C Management / Reports & Analytics", analytics, h=820))

# ============================================================ 18 Offers & Coupons
cpn_kpis=f'''<div class="mini-kpis">
  {minikpi("coupon","blue","Active coupons","14")}{minikpi("coins","green","Redemptions","2,106")}
  {minikpi("coins","teal","Discount given","₹8.4 L")}{minikpi("clock","amber","Expiring 7 days","3")}
</div>'''
cpn_form=f'''<div class="card">
  <div class="card-head"><span class="card-ic amber">{icon("wand")}</span><h3>Create coupon</h3></div>
  <div class="field"><label>Coupon code</label>
    <div style="display:flex;gap:8px;"><input value="FLYHIGH25" style="flex:1;text-transform:uppercase;"><span class="btn btn-ghost btn-sm">↻ Generate</span></div>
    <span class="hint">Letters and digits only.</span></div>
  <div class="field"><label>Title</label><input value="25% off IndiGo flights" placeholder="25% off IndiGo flights"></div>
  <div class="form-grid">
    <div class="field"><label>Discount type</label><div class="pill-group"><span class="pill on">Percent</span><span class="pill">Flat ₹</span></div></div>
    <div class="field"><label>Value</label><input value="25" type="number"></div>
  </div>
  <div class="form-grid">
    <div class="field"><label>Valid from</label><input type="date" value="2026-11-20"></div>
    <div class="field"><label>Valid till</label><input type="date" value="2026-12-31"></div>
  </div>
  <div class="form-grid">
    <div class="field"><label>Usage limit</label><input placeholder="blank = unlimited" value="500" type="number"></div>
    <div class="field"><label>Min booking ₹</label><input value="5000" type="number"></div>
  </div>
  <div class="field"><label>Applies to</label><div class="pill-group"><span class="pill">All</span><span class="pill on">Flights</span><span class="pill">Hotels</span><span class="pill">Tour Packages</span></div></div>
  <div style="border-left:2px solid var(--border);margin:0 0 12px 7px;padding:2px 0 2px 12px;">
    <div class="field"><label style="color:var(--violet-400);">Flight type</label><div class="pill-group"><span class="pill">Both</span><span class="pill on">Domestic</span><span class="pill">International</span></div></div>
    <div class="field"><label>Airline (IATA)</label><input value="6E" style="text-transform:uppercase;"><span class="hint">Shown only for this carrier. Leave empty for all airlines.</span></div>
  </div>
  <span class="btn btn-navy" style="width:100%;justify-content:center;">Create coupon</span>
</div>'''
cpn_side=f'''<div style="display:flex;flex-direction:column;gap:16px;">
  <div class="card"><div class="card-head"><span class="card-ic teal">{icon("share")}</span><h3>Share &amp; promote</h3></div>
    <div class="dashed-code"><div class="code">FLYHIGH25</div><div class="sub">25% off IndiGo flights</div></div>
    <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;"><span class="soc wa">WhatsApp</span><span class="soc fb">Facebook</span><span class="soc x">X</span><span class="btn btn-ghost btn-sm" style="margin-left:auto;">Copy link</span></div>
  </div>
  <div class="card" style="display:flex;align-items:center;gap:11px;"><span class="card-ic indigo" style="margin:0;">{icon("world")}</span>
    <div><div style="font-size:13px;font-weight:700;">Show on B2C website</div><div class="cell-sub" style="margin:0;">Listed on the public Offers page &amp; checkout panel.</div></div>
    <span class="toggle" style="margin-left:auto;"></span></div>
  <div class="card"><div class="card-head"><span class="card-ic green">{icon("shield")}</span><h3>Validated at checkout</h3></div>
    <div class="checklist">
      <span class="ck">{icon("check")} Domestic / international + airline match</span>
      <span class="ck">{icon("check")} Booking type and minimum value</span>
      <span class="ck">{icon("check")} Within the validity window</span>
      <span class="ck">{icon("check")} Usage limit not exceeded</span>
    </div></div>
</div>'''
cpn_tbl_rows=[
  [('<strong>FLYHIGH25</strong><div class="cell-sub">25% off IndiGo flights</div>',''),('25% (up to ₹3,000)',''),(badge('Flights','')+' '+badge('✈ 6E','')+' '+badge('Domestic',''),''),('20 Nov – 31 Dec 2026',''),('182 / 500','num'),(badge('Active','active'),''),(actions(btn('Share','btn-ghost btn-sm'),btn('Edit','btn-ghost btn-sm'),btn('Disable','btn-ghost btn-sm')),'')],
  [('<strong>BALI15</strong><div class="cell-sub">Flat 15% on Bali packages</div>',''),('15%',''),(badge('Tour Packages',''),''),('No expiry',''),('64 / ∞','num'),(badge('Active','active'),''),(actions(btn('Share','btn-ghost btn-sm'),btn('Edit','btn-ghost btn-sm'),btn('Disable','btn-ghost btn-sm')),'')],
  [('<strong>WELCOME500</strong><div class="cell-sub">₹500 off first booking</div>',''),('₹500 off',''),(badge('All products',''),''),('01 Nov – 30 Nov 2026',''),('1,204 / 2,000','num'),(badge('Active','active')+' '+badge('Hidden','hidden'),''),(actions(btn('Share','btn-ghost btn-sm'),btn('Edit','btn-ghost btn-sm'),btn('Disable','btn-ghost btn-sm')),'')],
]
cpn_tbl_heads=[('Code',''),('Discount',''),('Applies to',''),('Validity',''),('Used','num'),('Status',''),('Actions','')]
coupons=f'''{cpn_kpis}
<div class="cards" style="grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);margin-top:16px;align-items:start;">
  {cpn_form}{cpn_side}
</div>
<div class="panel" style="margin-top:16px;">
  <div class="panel-head"><h2 style="font-size:14px;">Active coupons</h2><div class="spacer"></div><input class="input" style="max-width:240px;" placeholder="Search code, title or airline…"><span class="ops-sub" style="margin-left:10px;">14 total</span></div>
  {table(cpn_tbl_heads, cpn_tbl_rows)}
</div>'''
add("18-coupons.html", page("b2c-coupons","Offers & Coupons","B2C Management / Offers & Pricing", coupons, h=1180))

# ============================================================ 19 Suppliers & Pricing
sup_kpis=f'''<div class="mini-kpis">
  {minikpi(None,"","Primary supplier","TBO")}{minikpi(None,"","Avg markup","9%")}
  {minikpi(None,"","Festival offers","2")}{minikpi(None,"","Services","4")}
</div>'''
def mkrow(label,val):
    return f'<div style="display:flex;align-items:center;gap:12px;padding:10px 0;border-top:1px solid var(--border);"><span style="flex:1;font-weight:600;font-size:13.5px;">{label}</span><div style="display:flex;align-items:center;gap:6px;"><input type="number" value="{val}" style="width:90px;text-align:right;padding:8px 10px;border:1px solid var(--border-strong);border-radius:10px;font-family:inherit;"><span class="cell-sub" style="margin:0;">%</span></div></div>'
sup_markup=f'''<div class="card"><div class="card-head"><span class="card-ic indigo">TBO</span><h3>Markup by service</h3></div>
  <p class="card-note" style="margin:0 0 6px;">Added to the TBO base price before the customer sees it. 0% leaves the base price unchanged.</p>
  {mkrow("Flights","8")}{mkrow("Hotels","12")}{mkrow("Tour Packages","10")}{mkrow("Other","6")}
  <span class="btn btn-navy" style="margin-top:12px;">Save markup</span></div>'''
sup_preview=f'''<div class="card"><div class="card-head"><span class="card-ic green">₹</span><h3>Live price preview</h3></div>
  <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:flex-end;margin-bottom:14px;">
    <label style="font-size:12px;color:var(--muted);">Service<br><select class="status-select"><option>Hotels</option></select></label>
    <label style="font-size:12px;color:var(--muted);">Base price ₹<br><input type="number" value="5000" style="width:120px;padding:9px 11px;border:1px solid var(--border-strong);border-radius:10px;font-family:inherit;"></label>
  </div>
  <div class="price-row"><span class="lab">Supplier base</span><span class="v">₹5,000</span></div>
  <div class="price-row"><span class="lab">Markup (12%)</span><span class="v t-green">+ ₹600</span></div>
  <div class="price-row"><span class="lab">Selling price</span><span class="v">₹5,600</span></div>
  <div class="price-row"><span class="lab">Diwali Dhamaka (10%)</span><span class="v t-red">− ₹560</span></div>
  <div class="price-row total"><span class="lab">Final customer price</span><span class="v">₹5,040</span></div></div>'''
fest_rows=[
  [('<strong>Diwali Dhamaka</strong>',''),('10% off',''),('All products',''),('20 Oct – 05 Nov 2026',''),(badge('Active','active'),''),(actions(btn('Edit','btn-ghost btn-sm'),btn('Disable','btn-ghost btn-sm')),'')],
  [('<strong>Year-End Getaway</strong>',''),('₹2,000 off',''),('Tour Packages',''),('15 Dec – 02 Jan 2027',''),(badge('Active','active'),''),(actions(btn('Edit','btn-ghost btn-sm'),btn('Disable','btn-ghost btn-sm')),'')],
  [('<strong>Monsoon Special</strong>',''),('8% off',''),('Hotels',''),('01 Jul – 31 Aug 2026',''),(badge('Disabled','inactive'),''),(actions(btn('Edit','btn-ghost btn-sm'),btn('Enable','btn-ghost btn-sm')),'')],
]
fest_heads=[('Name',''),('Discount',''),('Applies to',''),('Period',''),('Status',''),('Actions','')]
sup_fest=f'''<div class="card" style="grid-column:1 / -1;"><div class="card-head"><span class="card-ic amber">%</span><h3>Festival &amp; seasonal discounts</h3>
  <span class="btn btn-navy btn-sm" style="margin-left:auto;">+ New discount</span></div>
  {table(fest_heads, fest_rows)}
  <p class="card-note">Applied to the final selling price (after markup). The site shows the original price, the discounted price and the saving.</p></div>'''
suppliers=f'''<div class="panel">
  <div class="panel-head"><h2>Suppliers &amp; Pricing</h2></div>
  <p class="ops-sub" style="margin:-8px 0 16px;">Per-service markup on supplier base prices, and festival discounts on the selling price — applied before prices show on the B2C site.</p>
  {sup_kpis}
  <div class="cards" style="margin-top:16px;">{sup_markup}{sup_preview}{sup_fest}</div>
</div>'''
add("19-suppliers.html", page("b2c-suppliers","Suppliers & Pricing","B2C Management / Offers & Pricing", suppliers, h=980))

# ============================================================ 20 Customer detail popup
cust_detail_tbl=table([('Product',''),('Reference',''),('Details',''),('Travel Date',''),('Amount',''),('Status','')],[
  [(badge('Flight','accent'),''),('<strong>JPW-BK-55120</strong>',''),('Mumbai → Dubai',''),('18 Dec 2026',''),('₹42,600',''),(badge('Confirmed','confirmed'),'')],
  [(badge('Package','accent'),''),('<strong>JPW-BK-51002</strong>',''),('Bali 6N/7D',''),('02 Aug 2026',''),('₹1,24,900',''),(badge('Completed','completed'),'')],
  [(badge('Hotel','accent'),''),('<strong>JPW-BK-49880</strong>',''),('Taj Resort, Goa',''),('14 Mar 2026',''),('₹58,000',''),(badge('Completed','completed'),'')],
])
cust_modal=f'''<div class="overlay"><div class="modal lg">
  <div class="modal-head"><h3>Ananya Iyer <span class="ops-sub">(JPW-C-10427)</span></h3><span class="modal-close">×</span></div>
  <div class="modal-body">
    <div class="section-title">Profile Information</div>
    <div class="detail-grid">
      <div class="info-item"><label>Name</label><div class="v">Ananya Iyer</div></div>
      <div class="info-item"><label>Email</label><div class="v">ananya.iyer@gmail.com ✓</div></div>
      <div class="info-item"><label>Mobile</label><div class="v">+91 98200 14325 ✓</div></div>
      <div class="info-item"><label>Status</label><div class="v">{badge("Active","active")}</div></div>
      <div class="info-item"><label>Created</label><div class="v">12 Aug 2025</div></div>
      <div class="info-item"><label>Total bookings</label><div class="v">7</div></div>
      <div class="info-item"><label>Total spend</label><div class="v">₹4,86,300</div></div>
    </div>
    <div class="section-title">Account actions</div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px;">{btn("Block customer…","btn-ghost btn-sm")}{btn("Send password-reset email…","btn-ghost btn-sm")}</div>
    {tabs([("Booking History",None,True),("Payment History",None,False),("Reviews",None,False)])}
    <div style="margin-top:14px;">{cust_detail_tbl}</div>
  </div>
</div></div>'''
add("20-customer-detail.html", page("b2c-customers","Customers","B2C Management / Customer Management", cust, overlay=cust_modal, h=980))

# ============================================================ 21 Booking detail popup
bk_modal=f'''<div class="overlay"><div class="modal lg">
  <div class="modal-head"><h3>Booking JPW-BK-55120 <span class="ops-sub">· Flight</span></h3><span class="modal-close">×</span></div>
  <div class="modal-body">
    <div class="section-title">Customer</div>
    <div class="detail-grid" style="grid-template-columns:1fr 1fr;">
      <div class="info-item"><label>Name</label><div class="v">Ananya Iyer (JPW-C-10427)</div></div>
      <div class="info-item"><label>Contact</label><div class="v">ananya.iyer@gmail.com · +91 98200 14325</div></div>
    </div>
    <div class="section-title">Trip</div>
    <div class="detail-grid">
      <div class="info-item"><label>Route</label><div class="v">Mumbai (BOM) → Dubai (DXB)</div></div>
      <div class="info-item"><label>Airline</label><div class="v">IndiGo 6E-1471</div></div>
      <div class="info-item"><label>Travel date</label><div class="v">18 Dec 2026, 04:20</div></div>
      <div class="info-item"><label>Passengers</label><div class="v">2 adults</div></div>
      <div class="info-item"><label>PNR</label><div class="v">QX7F2K</div></div>
      <div class="info-item"><label>Ticket status</label><div class="v">{badge("Issued","approved")}</div></div>
    </div>
    <div class="section-title">Payment</div>
    <div class="detail-grid" style="grid-template-columns:1fr 1fr 1fr;">
      <div class="info-item"><label>Amount</label><div class="v">₹42,600</div></div>
      <div class="info-item"><label>Method</label><div class="v">Card · Razorpay</div></div>
      <div class="info-item"><label>Payment status</label><div class="v">{badge("Captured","paid")}</div></div>
    </div>
    <div class="note-box">{icon("doc")} Manual actions available: update status, resend e-ticket. API actions (reschedule / cancel via supplier) activate once TBO is connected.</div>
  </div>
  <div class="modal-foot">{btn("Resend e-ticket","btn-ghost")}<select class="status-select"><option>Confirmed</option><option>Pending</option><option>Cancelled</option><option>Completed</option></select>{btn("Update status","btn-navy")}</div>
</div></div>'''
add("21-booking-detail.html", page("b2c-bookings","Bookings","B2C Management / Customer Management", bkg, overlay=bk_modal, h=900))

# ============================================================ 22 Refund workflow modal
refund_modal=f'''<div class="overlay"><div class="modal">
  <div class="modal-head"><h3>Settle refund — JPW-CX-3038</h3><span class="modal-close">×</span></div>
  <div class="modal-body">
    <div class="detail-grid" style="grid-template-columns:1fr 1fr;">
      <div class="info-item"><label>Booking</label><div class="v">JPW-BK-54873 · Flight</div></div>
      <div class="info-item"><label>Customer</label><div class="v">Sanjay Mehta</div></div>
      <div class="info-item"><label>Reason</label><div class="v">Medical emergency</div></div>
      <div class="info-item"><label>Decision</label><div class="v">{badge("Approved","approved")}</div></div>
    </div>
    <div class="section-title" style="margin-top:4px;">Refund breakdown</div>
    <div class="price-row"><span class="lab">Amount paid</span><span class="v">₹21,400</span></div>
    <div class="price-row"><span class="lab">Supplier cancellation fee</span><span class="v t-red">− ₹2,200</span></div>
    <div class="price-row"><span class="lab">Service charge</span><span class="v t-red">− ₹1,000</span></div>
    <div class="price-row total"><span class="lab">Refund to customer</span><span class="v">₹18,200</span></div>
    <div class="form-grid" style="margin-top:16px;">
      <div class="field"><label>Refund method</label><select><option>Original payment method</option><option>Bank transfer (manual)</option></select></div>
      <div class="field"><label>Gateway / UTR reference</label><input placeholder="Enter once processed"></div>
    </div>
    <div class="field"><label>Internal note</label><input placeholder="Recorded in the audit trail"></div>
  </div>
  <div class="modal-foot">{btn("Cancel","btn-ghost")}{btn("Record manual refund","btn-ghost")}{btn("Start refund","btn-navy")}</div>
</div></div>'''
add("22-refund-workflow.html", page("b2c-refunds","Cancellations & Refunds","B2C Management / Customer Management", refunds, overlay=refund_modal, h=820))

# ============================================================ 23 Catalogue edit modal (hotel)
hotel_modal=f'''<div class="overlay"><div class="modal lg">
  <div class="modal-head"><h3>Edit hotel — Taj Resort &amp; Spa</h3><span class="modal-close">×</span></div>
  <div class="modal-body">
    <div class="form-grid">
      <div class="field col-2"><label>Hotel name</label><input value="Taj Resort &amp; Spa"></div>
      <div class="field"><label>City</label><input value="Candolim"></div>
      <div class="field"><label>State / region</label><input value="Goa"></div>
      <div class="field"><label>Star rating</label><select><option>5 stars</option><option>4 stars</option><option>3 stars</option></select></div>
      <div class="field"><label>From price / night (₹)</label><input value="12500" type="number"></div>
      <div class="field col-2"><label>Description</label><textarea rows="3">Beachfront luxury resort with a spa, three restaurants and sea-view rooms.</textarea></div>
      <div class="field"><label>Facilities</label><input value="Pool, Spa, Wi-Fi, Breakfast"></div>
      <div class="field"><label>Status</label><select><option>Active</option><option>Disabled</option></select></div>
    </div>
    <div class="section-title" style="margin-top:6px;">Images</div>
    <div style="display:flex;gap:10px;">
      <div style="width:110px;height:72px;border-radius:10px;background:var(--surface-3);border:1px solid var(--border);display:flex;align-items:center;justify-content:center;color:var(--muted);">{icon("hotel")}</div>
      <div style="width:110px;height:72px;border-radius:10px;background:var(--surface-3);border:1px solid var(--border);display:flex;align-items:center;justify-content:center;color:var(--muted);">{icon("hotel")}</div>
      <div style="width:110px;height:72px;border-radius:10px;border:1.5px dashed var(--border-strong);display:flex;align-items:center;justify-content:center;color:var(--muted);font-size:12px;">+ Upload</div>
    </div>
  </div>
  <div class="modal-foot">{btn("Cancel","btn-ghost")}{btn("Save hotel","btn-navy")}</div>
</div></div>'''
add("23-catalogue-edit.html", page("b2c-cat-hotels","Hotels","B2C Management / Catalogue Management", hotels, overlay=hotel_modal, h=760))

# ============================================================ 24 Festival discount modal
fest_modal=f'''<div class="overlay"><div class="modal md">
  <div class="modal-head"><h3>New festival discount</h3><span class="modal-close">×</span></div>
  <div class="modal-body">
    <div class="field"><label>Offer name</label><input placeholder="Diwali Dhamaka"></div>
    <div class="form-grid">
      <div class="field"><label>Discount type</label><select><option>Percentage</option><option>Flat amount (₹)</option></select></div>
      <div class="field"><label>Value</label><input type="number" placeholder="10"></div>
    </div>
    <div class="field"><label>Applies to</label><select><option>All products</option><option>Flights</option><option>Hotels</option><option>Tour Packages</option></select></div>
    <div class="form-grid">
      <div class="field"><label>Start date</label><input type="date" value="2026-10-20"></div>
      <div class="field"><label>End date</label><input type="date" value="2026-11-05"></div>
    </div>
    <label style="display:flex;gap:8px;align-items:center;font-size:12.5px;color:var(--text-2);margin:6px 0;"><span class="toggle" style="transform:scale(.85);"></span> Show original vs discounted price on the website</label>
  </div>
  <div class="modal-foot">{btn("Cancel","btn-ghost")}{btn("Create discount","btn-navy")}</div>
</div></div>'''
add("24-festival-discount.html", page("b2c-suppliers","Suppliers & Pricing","B2C Management / Offers & Pricing", suppliers, overlay=fest_modal, h=980))

# ---------------------------------------------------------------- write
if __name__ == "__main__":
    for fn, html in SCREENS:
        with io.open(os.path.join(PAGES, fn), "w", encoding="utf-8") as f:
            f.write(html)
    print(f"wrote {len(SCREENS)} pages to {PAGES}")
    for fn,_ in SCREENS: print("  ", fn)
