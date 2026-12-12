# -*- coding: utf-8 -*-
"""Build Visa_Service_Mockups.pdf (one captioned page per screen) and index.html (gallery)."""
import os, io
from PIL import Image, ImageDraw, ImageFont
ROOT = os.path.dirname(os.path.abspath(__file__)); IMAGES = os.path.join(ROOT, "images")
CAPS = [
 ("01-home-visa-tab","Customer","Homepage — Visa service","Visa is added as a 4th service beside Flights, Hotels and Tour Packages in the homepage search card, with the same size and style. It has a passport icon, the heading “Visa”, a one-line description, and fields for destination, travellers and travel month. Explore Visa opens the Visa page with these filled in. Existing tabs are unchanged."),
 ("02-visa-landing","Customer","Visa landing — search & travellers","A dedicated Visa page with the site's usual header and footer. The search has a destination field, a travellers selector (shown open: adults, children, infants) and a Search button. Below it: trending destination cards with photo, flag, number of visa types, short description and an Explore Visa link. Every card is clickable. A how-it-works strip and an “enquiry, not a government application” notice follow."),
 ("03-visa-autocomplete","Customer","Visa landing — destination autocomplete","Typing filters the countries configured by the admin. Each suggestion shows the flag, country name and a short line. Countries not offered yet are labelled, and there is a general-enquiry fallback. The first card shows the hover state: it lifts slightly and gets a gold border. Works from local data only; no external API."),
 ("04-destination-singapore","Customer","Destination page — Singapore","Photo banner with flag, introduction and key facts. A summary bar shows the chosen destination, travellers and purpose. The Visa Types section has one card per visa the admin configured for this country. Each card shows validity, entry type, stay, indicative processing time, required and optional documents, and the price only when one is set (otherwise “Price on request”), plus Apply Now. Side panels: checklist and contact the visa desk."),
 ("05-destination-dubai","Customer","Destination page — Dubai (different visa set)","The same page for a second country, showing that each destination has its own durations. Dubai offers 30, 60 and 90 days and 1 year, with duration filter chips. This is why durations are configured per destination, not assumed for every country."),
 ("06-application-form","Customer","Visa enquiry form","A multi-section form in the site's style: 1 selected visa (pre-filled), 2 personal, 3 passport, 4 travel, 5 contact, 6 employment and finance, 7 document upload, 8 declaration. A section list on the left shows done, error and current. Each traveller has a tab. Shown with validation errors (passport expiry vs return date, phone format), an error summary, and upload states (uploaded, wrong file type, uploading, empty). Document slots come from Document Requirements. Back / Submit enquiry."),
 ("07-confirmation","Customer","Enquiry confirmation","After submission: an enquiry reference number, a summary, what happens next, and download / track / home actions. It clearly says the reference is not a visa, a visa application number or an approval."),
 ("08-mobile","Customer","Mobile views (390 px)","The customer journey at phone width: homepage tab, landing with travellers selector, destination with visa cards, stacked form sections and confirmation."),
 ("09-admin-visa-dashboard","Admin","Visa Dashboard","New Visa Management group in the B2C Admin sidebar. Count cards for Total, New, Under review, Documents pending, Processing, Approved and Rejected. Recent enquiries, a status overview chart, enquiries by destination and recent activity. Uses the existing admin dashboard card design."),
 ("10-admin-visa-enquiries","Admin","Visa Enquiries","The enquiry table with columns Enquiry ID, Applicant, Destination, Visa type, Travellers, Travel date, Submitted, Contact, Status and Actions (View / Edit / Status). Status tabs with counts; search by ID, name, email or mobile; filters for destination, visa type, status, submission date and travel date; export and pagination."),
 ("11-admin-enquiry-detail","Admin","Enquiry detail","Everything the customer submitted, in sections: visa, personal, passport, travel, contact, employment and uploaded documents (each with View, Download and a verification badge). The right column has the status steps with a quick status change and customer message, internal admin notes, and status history. Actions: Request documents, Update status."),
 ("12-admin-view-documents","Admin","View documents","A document viewer opened from the enquiry: list of files, large preview, and a check panel to mark each file Verified or Re-upload with a reason shown to the customer."),
 ("13-admin-update-status","Admin","Update status","All 8 statuses (New, Under Review, Documents Pending, Documents Received, Processing, Approved, Rejected, Cancelled), each with its own colour. Includes a note for the history, a customer notification choice, and a reminder that JackPots never approves visas itself."),
 ("14-admin-request-documents","Admin","Request additional documents","Choose missing items from this visa type's requirements or type your own, write a message, choose Email / WhatsApp / SMS and set a reply-by date. The enquiry moves to Documents Pending."),
 ("15-admin-edit-enquiry","Admin","Edit enquiry","Admins can correct visa, travel, applicant, passport and contact details, and set who it is assigned to and its priority. A reason is required, and the customer's original submission is kept in history."),
 ("16-admin-visa-destinations","Admin","Visa Destinations","Country list with flag, image, description, availability, number of visa types and trending flag. Shown with the edit drawer: region, image, short description, banner introduction and facts, Available on website, Show in trending, and order. Countries without a photo are flagged."),
 ("17-admin-visa-types","Admin","Visa Types","All visa types across countries, with filters. The edit window has destination, name, category, duration (30/60/90 days, 6 months, 1 year, custom), entry type, stay, indicative processing, an optional price (blank shows “Price on request”), description, required documents, Active, and a Most chosen tag."),
 ("18-admin-document-requirements","Admin","Document Requirements","Choose a destination and visa type on the left, then manage its document list: mandatory or optional, allowed formats, maximum size, enable or disable, and drag to reorder. These become the upload slots in section 7 of the customer form. Includes Copy from another visa type."),
 ("19-admin-add-requirement","Admin","Add document requirement","Add a document with name, help text, mandatory or optional, formats (PDF, JPG, JPEG, PNG), size limit and scope: this visa only, all visas for the country, or all destinations."),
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
d.text((90,300),"JACKPOTSWORLD TOURS & TRAVELS · DESIGN REVIEW · 4 DEC 2026",font=font(24,True),fill=(226,196,143))
d.text((90,350),"Visa Service — UI Mockups",font=font(76,True),fill=(255,255,255))
y=470
for ln in wrap("19 screens: the customer visa journey (homepage → landing → destination → enquiry form → confirmation, plus mobile) and the new Visa Management section of the B2C Admin Portal. Design only — no application code has been changed. All names, prices, durations and documents are sample data, not verified visa rules.",font(30),1400):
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
out=os.path.join(ROOT,"Visa_Service_Mockups.pdf")
pages[0].save(out,save_all=True,append_images=pages[1:],resolution=150.0)
print("PDF",round(os.path.getsize(out)/1e6,1),"MB,",len(pages),"pages")
cards="".join(f'<section class="card" id="{s}"><div class="meta"><span class="n" style="color:{"#A97936" if g=="Customer" else "#6D5DF6"}">{i:02d} · {g.upper()}</span><h2>{n}</h2><p>{e}</p><a href="pages/{s}.html">Open HTML screen →</a></div><a href="images/{s}.png" target="_blank"><img src="images/{s}.png" alt="{n}" loading="lazy"></a></section>' for i,(s,g,n,e) in enumerate(CAPS,1))
toc=" · ".join(f'<a href="#{s}">{i:02d} {n}</a>' for i,(s,g,n,e) in enumerate(CAPS,1))
html=f'''<!DOCTYPE html><html><head><meta charset="utf-8"><title>Visa Service — UI Mockups</title>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;600;700;800&family=Playfair+Display:wght@500&display=swap" rel="stylesheet">
<style>body{{margin:0;font-family:Montserrat,sans-serif;background:#F5F0E8;color:#151B27}}header{{background:#0A1120;color:#fff;padding:42px 48px}}
header .e{{color:#E2C48F;font-size:11px;font-weight:800;letter-spacing:.2em}}h1{{font-family:"Playfair Display",serif;font-weight:500;font-size:44px;margin:8px 0}}header p{{color:#c8ced8;margin:0;max-width:820px;line-height:1.6}}
.toc{{background:#fff;padding:14px 48px;font-size:12.5px;line-height:2.1;border-bottom:1px solid #E6E1D8}}.toc a{{color:#8A6226;text-decoration:none;font-weight:600}}
.wrap{{max-width:1240px;margin:0 auto;padding:32px 24px 80px}}.card{{background:#fff;border:1px solid #E6E1D8;border-radius:18px;overflow:hidden;margin-bottom:34px;box-shadow:0 8px 30px rgba(10,17,32,.06)}}
.meta{{padding:22px 26px;border-bottom:1px solid #E6E1D8}}.n{{font-size:12px;font-weight:800;letter-spacing:.1em}}.meta h2{{margin:4px 0 8px;font-size:22px}}.meta p{{margin:0 0 8px;color:#657080;font-size:14px;line-height:1.6}}
.meta a{{font-size:12.5px;font-weight:700;color:#8A6226}}.card img{{display:block;width:100%}}</style></head><body>
<header><div class="e">JACKPOTSWORLD TOURS &amp; TRAVELS · DESIGN REVIEW · 4 DEC 2026</div><h1>Visa Service — UI Mockups</h1>
<p>19 screens: the customer visa journey and the new Visa Management section of the B2C Admin Portal. Design only — no application code changed. All data is sample data. The same set is in <b>Visa_Service_Mockups.pdf</b>.</p></header>
<nav class="toc">{toc}</nav><div class="wrap">{cards}</div></body></html>'''
io.open(os.path.join(ROOT,"index.html"),"w",encoding="utf-8").write(html); print("index ok")
