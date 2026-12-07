"""Visa, V1-V6 (run: python docs/web-redesign/build/build_visa.py).

Visa is a manual enquiry service (visa.js + visa-data.js): landing -> "Talk to an expert" call-back ->
country page with visa types -> the 8-section enquiry form -> enquiry received -> track. Countries, taglines,
processing times, visa types and document lists are the live catalogue (/api/visa/catalogue); fees stay
placeholders, as on every board.
"""
import json

from board_kit import *  # noqa: F401,F403

STEPS = ['Search', 'Visa type', 'Enquiry', 'Received']
HERO = 'destinations/uk-1600.webp'
DUBAI = 'destinations/dubai-1600.webp'
# slug, short, code, region, tagline, processing, types, image, popular
COUNTRIES = [
    ('singapore', 'Singapore', 'SG', 'Asia', 'Marina Bay, Sentosa & Gardens by the Bay', '3–5 working days', 3, 'singapore', True),
    ('uae', 'Dubai (UAE)', 'AE', 'Middle East', 'Skylines, desert safaris & world-class shopping', '3–4 working days', 4, 'dubai', True),
    ('thailand', 'Thailand', 'TH', 'Asia', 'Temples, island hopping & street food', '5–7 working days', 2, 'thailand', True),
    ('indonesia', 'Bali', 'ID', 'Asia', 'Rice terraces, cliff temples & beaches', '3–5 working days', 1, 'bali', True),
    ('maldives', 'Maldives', 'MV', 'Asia', 'Overwater villas & coral lagoons', '2–3 working days', 1, 'maldives', True),
    ('malaysia', 'Malaysia', 'MY', 'Asia', 'Kuala Lumpur, Langkawi & Penang', '3–5 working days', 1, 'malaysia', True),
    ('sri-lanka', 'Sri Lanka', 'LK', 'Asia', 'Tea country, safaris & south-coast beaches', '2–3 working days', 1, 'sri-lanka', False),
    ('uk', 'United Kingdom', 'GB', 'Europe', 'London, the Highlands & historic cities', '15–20 working days', 2, 'uk', True),
    ('france', 'France', 'FR', 'Europe', 'Paris, the Riviera & wine country', '15–20 working days', 1, 'france', False),
    ('usa', 'United States', 'US', 'Americas', 'New York, national parks & road trips', 'Varies — interview based', 1, 'usa', False),
    ('australia', 'Australia', 'AU', 'Oceania', 'Sydney, the reef & the outback', '20–30 working days', 2, 'australia', True),
]
DOCS = {'passport_front': ('Passport front page', 'Bio-data page, clear colour scan', 'PDF, JPG, JPEG, PNG · max 5 MB'),
        'passport_back': ('Passport back page', 'Last page with address', 'PDF, JPG, JPEG, PNG · max 5 MB'),
        'photo': ('Applicant photograph', 'Recent, white background', 'JPG, JPEG, PNG · max 2 MB'),
        'ticket': ('Flight ticket / itinerary', 'Return or onward ticket', 'PDF, JPG, JPEG, PNG · max 5 MB'),
        'hotel': ('Hotel booking', 'All nights of stay', 'PDF, JPG, JPEG, PNG · max 5 MB'),
        'bank': ('Bank statement', 'Last 3–6 months, bank-stamped', 'PDF · max 10 MB'),
        'employment': ('Employment proof', 'Salary slip or employer letter', 'PDF, JPG, JPEG, PNG · max 5 MB'),
        'additional': ('Additional supporting documents', 'Anything else that helps your application', 'PDF, JPG, JPEG, PNG · max 5 MB')}
# name, entry, stay, processing, tag, description, docs (* = required), fee on request?
UAE_TYPES = [
    ('30 Days Tourist Visa', 'Single Entry', 'Up to 30 days', '3–4 working days', 'Most chosen', 'Single-entry tourist visa for a short break.', ['passport_front*', 'passport_back*', 'photo*', 'ticket', 'hotel', 'additional'], False),
    ('60 Days Tourist Visa', 'Single Entry', 'Up to 60 days', '3–4 working days', '', 'Longer single-entry stay for family visits.', ['passport_front*', 'passport_back*', 'photo*', 'ticket', 'hotel', 'additional'], False),
    ('90 Days Tourist Visa', 'Multiple Entry', 'Up to 90 days', '5–7 working days', '', 'Multiple entries over a longer stay.', ['passport_front*', 'passport_back*', 'photo*', 'bank*', 'additional'], True),
    ('1 Year Multiple Entry Visa', 'Multiple Entry', 'Up to 90 days per visit', '7–10 working days', 'Frequent visitors', 'For travellers who visit the UAE several times a year.', ['passport_front*', 'passport_back*', 'photo*', 'bank*', 'employment*', 'additional'], True),
]
DISCLAIMER = ('JackPots World Tours &amp; Travels helps you prepare and submit your application. We do not issue visas and cannot guarantee approval. '
              'Durations, processing times, fees and document lists shown here are indicative and can change.')


def img(slug, big=False):
    return f'destinations/{slug}-{"1600" if big else "480"}.webp'


def sec_head(eyebrow, title, sub=''):
    s = f'<p style="font-size: 15px; color: var(--muted); max-width: 640px">{sub}</p>' if sub else ''
    return (f'<div style="display: flex; flex-direction: column; gap: 8px"><p style="font-size: 13px; font-weight: 800; letter-spacing: .14em; text-transform: uppercase; color: var(--link)">{eyebrow}</p>'
            f'<h2 style="{SERIF}; font-size: 40px; font-weight: 600; line-height: 1">{title}</h2>{s}</div>')


def disclaimer():
    return note(DISCLAIMER, 'field', 'info', 'Visa decisions are made by the destination country')


def expert_band(compact=False):
    return (f'<div class="sg-surf" style="background: var(--band); color: var(--bandtext); border-radius: 22px; padding: {"22px 24px" if compact else "30px 34px"}; display: flex; align-items: center; gap: 22px; flex-wrap: wrap">'
            f'<span style="width: 58px; height: 58px; border-radius: 50%; background: rgba(233,207,142,.16); color: #E9CF8E; display: grid; place-items: center; flex: none">{svg("headset", 26)}</span>'
            f'<div style="flex: 1; min-width: 260px"><p style="font-size: 13px; font-weight: 800; letter-spacing: .12em; text-transform: uppercase; color: #E9CF8E">Not sure which visa you need?</p>'
            f'<p style="{SERIF}; font-size: {"26px" if compact else "34px"}; font-weight: 600; line-height: 1.05; margin-top: 4px">Talk to a visa expert</p>'
            f'<p style="font-size: 14px; color: var(--bandmuted); margin-top: 6px">Tell us where you are going and we will call you back. No forms to fill in, no documents needed yet.</p></div>'
            f'<button class="fl-btn" style="display: inline-flex; align-items: center; gap: 10px; border: 0; border-radius: 14px; padding: 15px 22px; background: #E9CF8E; color: #0B1D35; font-size: 15px; font-weight: 800; cursor: pointer">Talk to an expert{svg("arrowR", 17)}</button></div>')


def code_badge(code):
    return f'<span style="font-size: 11px; font-weight: 800; letter-spacing: .06em; padding: 3px 7px; border-radius: 6px; background: rgba(11,29,53,0.78); color: #FFFFFF">{code}</span>'


# ---------------------------------------------------------------- V1 LANDING
def v1():
    hero_html = hero(HERO, 'Visa Services', 'Visa assistance, <em style="color: #E9CF8E">handled by people.</em>', 440,
                     'Tell us where you are going. Our visa desk checks your documents, prepares your application and keeps you updated — every enquiry is reviewed by a member of our team.')
    trending = ''.join(f'<span style="display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px; border-radius: 999px; border: 1px solid var(--fieldbd); font-size: 13px; font-weight: 700">{n}</span>'
                       for n in ['Singapore', 'Dubai (UAE)', 'Thailand', 'Bali', 'Maldives', 'United Kingdom'])
    search = ('<div style="display: flex; flex-direction: column; gap: 14px">'
              '<div style="display: flex; align-items: baseline; justify-content: space-between"><p style="font-size: 20px; font-weight: 800">Where do you need a visa for?</p>'
              '<a href="#" style="font-size: 13px; font-weight: 800; color: var(--link)">Manual visa enquiry</a></div>'
              '<div style="display: grid; grid-template-columns: 1.6fr 1fr auto; gap: 14px; align-items: end">'
              + grid12(field('Destination country', 'Dubai (UAE)', 12, icon='globe', select=True)).replace('repeat(12, 1fr)', '1fr')
              + grid12(field('Travellers', '2 Adults', 12, icon='users', select=True)).replace('repeat(12, 1fr)', '1fr')
              + btn('Check visa options', 'search', big=True) + '</div>'
              f'<div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap">{caps("Trending searches")}{trending}'
              '<span style="margin-left: auto; font-size: 13px; color: var(--muted)">Already sent an enquiry? <a href="#" style="font-weight: 800; color: var(--link)">Track it here</a></span></div></div>')
    top = topcard(search, cols='1fr', margin=-110)
    trust_pts = '<div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px">' + ''.join(
        f'<div class="sg-surf" style="display: flex; gap: 14px; align-items: flex-start; padding: 18px 20px; border-radius: 18px; background: var(--surface); border: 1px solid var(--border)">{tile(i, 44, 20)}<div><b style="font-size: 16px">{t}</b><p style="font-size: 13px; color: var(--muted); margin-top: 3px">{s}</p></div></div>'
        for i, t, s in [('users', 'Every file checked by a person', 'A visa specialist reviews each document before submission.'),
                        ('clock', 'Track your enquiry anytime', 'One reference number, live status and document requests.'),
                        ('lock', 'Documents kept secure', 'Uploads are stored privately and seen only by our visa desk.')]) + '</div>'

    def by_time(title, sub, items):
        rows = ''.join(f'<div style="display: flex; align-items: center; gap: 12px; padding: 10px 0; border-top: 1px solid var(--border)"><img src="{ASSET}{img(s)}" alt="" style="width: 44px; height: 34px; border-radius: 8px; object-fit: cover">'
                       f'<b style="flex: 1; font-size: 14px">{n}</b><span style="font-size: 13px; color: var(--muted)">{p}</span></div>' for s, n, p in items)
        return (f'<div class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 18px 20px">'
                f'<div style="display: flex; align-items: center; gap: 10px; margin-bottom: 8px">{tile("clock", 36, 18, radius=10)}<div><b style="font-size: 17px">{title}</b><p style="font-size: 12px; color: var(--muted)">{sub}</p></div></div>{rows}</div>')
    dates = ('<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 16px">'
             + by_time('Ready within a week', 'E-visas and fast processing', [('maldives', 'Maldives', '2–3 working days'), ('sri-lanka', 'Sri Lanka', '2–3 working days'), ('dubai', 'Dubai (UAE)', '3–4 working days'), ('singapore', 'Singapore', '3–5 working days'), ('bali', 'Bali', '3–5 working days'), ('thailand', 'Thailand', '5–7 working days')])
             + by_time('Allow 3–6 weeks', 'Embassy visas with appointments', [('uk', 'United Kingdom', '15–20 working days'), ('france', 'France', '15–20 working days'), ('australia', 'Australia', '20–30 working days'), ('usa', 'United States', 'Varies — interview based')])
             + '</div>')
    regions = ('<div style="display: flex; gap: 8px; flex-wrap: wrap"><sc-for list="{{ regions }}" as="r"><button onClick="{{ r.pick }}" style="border: 1px solid {{ r.bd }}; background: {{ r.bg }}; color: {{ r.fg }}; border-radius: 999px; padding: 9px 16px; font-size: 14px; font-weight: 800; cursor: pointer">{{ r.label }}</button></sc-for></div>')
    cards = ('<div style="display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px"><sc-for list="{{ countries }}" as="c"><article class="sg-surf sg-lift" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden; display: flex; flex-direction: column">'
             '<div style="position: relative; height: 140px"><img src="{{ c.img }}" alt="" style="width: 100%; height: 100%; object-fit: cover">'
             '<span style="position: absolute; left: 12px; top: 12px; font-size: 11px; font-weight: 800; letter-spacing: .06em; padding: 3px 7px; border-radius: 6px; background: rgba(11,29,53,0.78); color: #FFFFFF">{{ c.code }}</span>'
             '<span style="position: absolute; right: 12px; top: 12px; display: {{ c.pop }}; font-size: 11px; font-weight: 800; padding: 4px 9px; border-radius: 999px; background: #E9CF8E; color: #0B1D35">Popular</span></div>'
             '<div style="padding: 14px 16px; display: flex; flex-direction: column; gap: 6px; flex: 1"><b style="font-size: 17px">{{ c.name }}</b><p style="font-size: 13px; color: var(--muted)">{{ c.tag }}</p>'
             '<div style="margin-top: auto; padding-top: 10px; border-top: 1px dashed var(--border); display: flex; justify-content: space-between; font-size: 12px"><span><span style="color: var(--muted)">Visa in</span><br><b style="font-size: 13px">{{ c.proc }}</b></span>'
             '<span style="text-align: right"><span style="color: var(--muted)">From</span><br><b style="font-size: 13px">₹[FEE]</b></span></div></div></article></sc-for></div>')
    how = '<ol style="list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px">' + ''.join(
        f'<li class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 20px"><p style="{SERIF}; font-size: 40px; font-weight: 600; color: var(--link); line-height: 1">0{n + 1}</p><b style="display: block; font-size: 16px; margin-top: 10px">{t}</b><p style="font-size: 13px; color: var(--muted); margin-top: 4px">{s}</p></li>'
        for n, (t, s) in enumerate([('Choose your visa', 'Pick the country and the visa type that fits your trip.'), ('Send your enquiry', 'Share traveller and trip details and upload your documents.'),
                                    ('We review it', 'A visa specialist checks everything and tells you if anything is missing.'), ('Application & updates', 'We guide the submission and keep you posted until the decision.')])) + '</ol>'
    below = (f'<section style="max-width: 1240px; margin: 30px auto 0; padding: 0 24px; display: flex; flex-direction: column; gap: 50px">{trust_pts}'
             + '<div style="display: flex; flex-direction: column; gap: 18px">' + sec_head('Plan by your dates', 'Find a visa by <em style="color: var(--link)">when you travel</em>', 'Typical processing times from our visa desk. Tap a country to see its visa types.') + dates + '</div>'
             + '<div style="display: flex; flex-direction: column; gap: 18px">' + sec_head('Explore', 'Browse by <em style="color: var(--link)">region</em>', 'From quick Asian getaways to long-haul trips.') + regions + cards + '</div>'
             + expert_band()
             + '<div style="display: flex; flex-direction: column; gap: 18px">' + sec_head('How it works', 'Four steps, <em style="color: var(--link)">one visa desk</em>') + how + '</div>'
             + disclaimer() + '</section>')
    cj = json.dumps([[s, n, c, r, t, p, img(i), pop] for s, n, c, r, t, p, _, i, pop in COUNTRIES], ensure_ascii=False)
    logic = f"""
    const C = {cj};
    const R = ['All', 'Asia', 'Middle East', 'Europe', 'Americas', 'Oceania'];
    const A = '../../../frontend/assets/';
    const rg = S.rg || 0;
    return Object.assign(base, {{
      regions: R.map((l, k) => ({{ label: l, bd: rg === k ? th.pill : th.fieldbd, bg: rg === k ? th.pill : 'transparent', fg: rg === k ? th.pilltext : th.text, pick: () => this.setState({{ rg: k }}) }})),
      countries: C.filter((c) => !rg || c[3] === R[rg]).map(([s, name, code, r, tag, proc, im, pop]) => ({{ name, code, tag, proc: proc.replace(' working days', ' days'), img: A + im, pop: pop ? 'inline-flex' : 'none' }}))
    }});
"""
    return page('V1 · Visa: landing (try the region chips)', hero_html + top + below, logic)


# ---------------------------------------------------------------- V2 CALL-BACK DIALOG
def v2():
    hero_html = hero(HERO, 'Visa Services', 'Visa assistance, <em style="color: #E9CF8E">handled by people.</em>', 900,
                     'Tell us where you are going. Our visa desk checks your documents, prepares your application and keeps you updated — every enquiry is reviewed by a member of our team.')
    pts = ''.join(f'<li style="display: flex; gap: 10px; align-items: flex-start; font-size: 14px"><span style="color: #E9CF8E; flex: none">{svg("check", 16, 2.6)}</span>{t}</li>'
                  for t in ['Which visa fits your trip', 'What to prepare, document by document', 'How long it takes, and the fee'])
    form = (f'<div style="display: {{{{ showForm }}}}; flex-direction: column; gap: 14px"><div><p style="font-size: 22px; font-weight: 800">Request a call back</p><p style="font-size: 14px; color: var(--muted)">Our visa desk will call you during working hours.</p></div>'
            + grid12(field('Country you are travelling to', 'Dubai (UAE)', 12, True, 'Select a country', select=True, icon='globe'), field('Full name', 'Ravi Kumar', 12, True, icon='user'), field('Mobile number', '+91 98765 43210', 12, True, icon='phone'))
            + btn('Submit', 'arrowR', big=True, extra='width: 100%', click='submit')
            + '<p style="font-size: 12px; color: var(--muted); text-align: center">We use these details only to call you about your visa.</p></div>'
            f'<div style="display: {{{{ showDone }}}}; flex-direction: column; align-items: center; text-align: center; gap: 12px; padding: 30px 0">'
            f'<span style="width: 76px; height: 76px; border-radius: 50%; border: 3px solid var(--good); background: var(--goodbg); color: var(--good); display: grid; place-items: center">{svg("check", 34, 2.8)}</span>'
            f'<p style="{SERIF}; font-size: 40px; font-weight: 600">Thank you!</p><p style="font-size: 15px; color: var(--muted)">Our visa expert will get in touch with you soon.</p>{btn("Done", None, "navy", click="reset")}</div>')
    dialog = (f'<div style="position: absolute; inset: 0; z-index: 10; background: rgba(7,17,31,0.62); display: grid; place-items: center; padding: 40px">'
              f'<div role="dialog" aria-label="Talk to an expert" class="sg-rise" style="width: 860px; max-width: 100%; display: grid; grid-template-columns: 1fr 1.1fr; border-radius: 24px; overflow: hidden; box-shadow: 0 40px 90px rgba(0,0,0,0.4)">'
              f'<div style="background: var(--band); color: var(--bandtext); padding: 34px 32px; display: flex; flex-direction: column; gap: 16px">'
              f'<span style="width: 58px; height: 58px; border-radius: 50%; background: rgba(233,207,142,.16); color: #E9CF8E; display: grid; place-items: center">{svg("headset", 26)}</span>'
              f'<p style="font-size: 13px; font-weight: 800; letter-spacing: .12em; text-transform: uppercase; color: #E9CF8E">Have questions?</p>'
              f'<p style="{SERIF}; font-size: 40px; font-weight: 600; line-height: 1">Get expert <em style="color: #E9CF8E">visa help</em></p>'
              f'<p style="font-size: 14px; color: var(--bandmuted)">Speak with our visa desk. A specialist will look at your trip, answer your questions and tell you exactly what to prepare.</p>'
              f'<ul style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px">{pts}</ul></div>'
              f'<div style="position: relative; background: var(--surface); padding: 30px 30px 26px">'
              f'<button aria-label="Close" style="position: absolute; right: 16px; top: 16px; width: 36px; height: 36px; border-radius: 50%; border: 1px solid var(--border); background: var(--surface); color: var(--text); display: grid; place-items: center; cursor: pointer">{svg("x", 16)}</button>{form}</div></div></div>')
    body = f'<div style="position: relative">{hero_html}{dialog}</div>'
    logic = """
    const d = !!S.done;
    return Object.assign(base, { showForm: d ? 'none' : 'flex', showDone: d ? 'flex' : 'none', submit: () => this.setState({ done: true }), reset: () => this.setState({ done: false }) });
"""
    return page('V2 · Visa: Talk to an expert call-back (press Submit)', body, logic)


# ---------------------------------------------------------------- V3 COUNTRY
def v3():
    hero_html = hero(DUBAI, 'Middle East · Visa', 'Dubai (UAE) <em style="color: #E9CF8E">Visa</em>', 400,
                     'Skyline, desert and shopping capital of the UAE. Tourist visas for short breaks and longer family stays.')
    info = (thumb('destinations/dubai-480.webp', 'Dubai (UAE)', ['AE · Middle East', 'Skylines, desert safaris & world-class shopping'])
            + fact('Visa types', '4') + fact('Typical processing', '3–4 working days') + fact('Passport validity', '6+ months', 'recommended') + change_link('Change country'))
    top = topcard(info, STEPS, 1, cols='1.6fr .6fr 1fr 1fr auto')
    types = ''
    for n, (name, entry, stay, proc, tag, desc, docs, on_req) in enumerate(UAE_TYPES):
        tg = chip(tag) if tag else ''
        price = ('<p style="font-size: 18px; font-weight: 800">Price on request</p><p style="font-size: 12px; color: var(--muted)">quoted by our visa desk</p>' if on_req
                 else '<p style="font-size: 26px; font-weight: 800; line-height: 1">₹[FEE]</p><p style="font-size: 12px; color: var(--muted)">per traveller</p>')
        dl = ''.join(f'<div style="display: flex; gap: 12px; align-items: center; padding: 10px 12px; border-radius: 10px; background: var(--surface)">{tile("file", 32, 16, radius=8)}'
                     f'<div style="flex: 1"><b style="font-size: 13px">{DOCS[d.rstrip("*")][0]}</b><p style="font-size: 12px; color: var(--muted)">{DOCS[d.rstrip("*")][1]}</p></div>{chip("Required" if d.endswith("*") else "Optional", "warn" if d.endswith("*") else "field")}</div>'
                     for d in docs)
        facts = ''.join(f'<div>{caps(l)}<p style="font-size: 14px; font-weight: 800; margin-top: 3px">{v}</p></div>' for l, v in [('Validity', name.split(' Tourist')[0].replace(' Multiple Entry Visa', '')), ('Entry', entry), ('Stay', stay), ('Processing', proc)])
        types += (f'<article class="sg-surf sg-rise" style="background: var(--surface); border: 1.5px solid {"var(--accent)" if n == 0 else "var(--border)"}; border-radius: 20px; overflow: hidden">'
                  f'<div style="display: grid; grid-template-columns: 1fr auto; gap: 22px; padding: 22px 24px; align-items: center">'
                  f'<div style="display: flex; flex-direction: column; gap: 10px"><div style="display: flex; gap: 10px; align-items: center">{tg}</div>'
                  f'<h3 style="{SERIF}; font-size: 30px; font-weight: 600; line-height: 1">{name}</h3><p style="font-size: 14px; color: var(--muted)">{desc}</p>'
                  f'<div style="display: grid; grid-template-columns: repeat(4, auto); gap: 26px; justify-content: start">{facts}</div></div>'
                  f'<div style="display: flex; flex-direction: column; align-items: flex-end; gap: 8px; padding-left: 24px; border-left: 1px dashed var(--border)">{price}{btn("Enquire now", "arrowR")}'
                  f'<button onClick="{{{{ d{n} }}}}" style="border: 0; background: none; font-size: 13px; font-weight: 800; color: var(--link); cursor: pointer; padding: 0">{{{{ d{n}Label }}}}</button></div></div>'
                  f'<div style="display: {{{{ d{n}Show }}}}; border-top: 1px solid var(--border); background: var(--field); padding: 16px 24px">{caps("Documents required", "margin-bottom: 10px")}'
                  f'<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px">{dl}</div></div></article>')
    left = (f'<div style="display: flex; align-items: baseline; justify-content: space-between"><h2 style="font-size: 24px; font-weight: 800">Choose your Dubai (UAE) visa</h2>'
            f'<a href="#" style="font-size: 13px; font-weight: 800; color: var(--link)">Change country</a></div>'
            '<p style="font-size: 14px; color: var(--muted); margin-top: -8px">Prices are per traveller and indicative. Our visa desk confirms the final amount before anything is charged.</p>' + types + disclaimer())
    rail = aside(expert_band(True).replace('flex-wrap: wrap', 'flex-direction: column; align-items: flex-start'),
                 side_note('Call us', '+91 91778 47799 · visa@jackpotsworldtours.com', 'plain', 'phone'),
                 side_note('Passport validity', 'Your passport should be valid for 6+ months beyond your return, with two blank pages.', 'warn', 'alert'), trust(), label='Help')
    body = hero_html + top + main(left, rail)
    logic = """
    const o = S.o === undefined ? 0 : S.o;
    const v = {};
    [0, 1, 2, 3].forEach((k) => { v['d' + k] = () => this.setState({ o: o === k ? -1 : k }); v['d' + k + 'Show'] = o === k ? 'block' : 'none'; v['d' + k + 'Label'] = o === k ? 'Hide documents' : 'Documents required'; });
    return Object.assign(base, v);
"""
    return page('V3 · Visa: Dubai (UAE) visa types (open Documents required)', body, logic)


# ---------------------------------------------------------------- V4 ENQUIRY FORM
SECTIONS = ['Trip details', 'Applicant details', 'Contact details', 'Passport details', 'Travel history', 'Employment & finances', 'Documents', 'Declaration']


def yesno(label, yes=False):
    on = 'background: var(--pill); color: var(--pilltext); border-color: var(--pill)'
    off = 'background: transparent; color: var(--text)'
    b = 'border: 1px solid var(--fieldbd); border-radius: 999px; padding: 7px 16px; font-size: 13px; font-weight: 800'
    return (f'<div style="grid-column: span 12; display: flex; align-items: center; gap: 14px; justify-content: space-between; padding: 12px 14px; border: 1px solid var(--border); border-radius: 12px">'
            f'<span style="font-size: 14px; font-weight: 700">{label}</span><span style="display: flex; gap: 6px"><span style="{b}; {off if yes else on}">No</span><span style="{b}; {on if yes else off}">Yes</span></span></div>')


def numbered(n, title, sub, body):
    s = f'<p style="font-size: 14px; color: var(--muted); margin-top: 3px">{sub}</p>' if sub else ''
    return (f'<section id="s{n}" class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 20px">'
            f'<div style="display: flex; align-items: center; gap: 14px; padding: 20px 26px; border-bottom: 1px solid var(--border)">'
            f'<span style="width: 38px; height: 38px; border-radius: 50%; background: var(--chip); color: var(--link); display: grid; place-items: center; font-weight: 800">{n}</span>'
            f'<div><h2 style="font-size: 20px; font-weight: 800">{title}</h2>{s}</div></div><div style="padding: 20px 26px 24px; display: flex; flex-direction: column; gap: 14px">{body}</div></section>')


def tickline(text, on=True):
    return (f'<div style="display: flex; gap: 10px; align-items: flex-start; font-size: 14px"><span style="width: 18px; height: 18px; flex: none; margin-top: 2px; border-radius: 5px; '
            f'border: 1.5px solid {"var(--accent)" if on else "var(--fieldbd)"}; background: {"var(--accent)" if on else "transparent"}; color: {"var(--onaccent)" if on else "transparent"}; display: grid; place-items: center">{svg("check", 12, 3)}</span><span>{text}</span></div>')


def v4():
    hero_html = hero(DUBAI, 'Dubai (UAE) — 30 Days Tourist Visa', 'Visa <em style="color: #E9CF8E">enquiry</em>', 360)
    info = (thumb('destinations/dubai-480.webp', 'Dubai (UAE)', ['30 Days Tourist Visa', 'Single Entry · Up to 30 days']) + fact('Processing', '3–4 working days')
            + fact('Fee', '₹[FEE]', 'per traveller, indicative') + change_link('Change visa type'))
    top = topcard(info, STEPS, 2, cols='1.6fr 1fr 1fr auto')
    s1 = numbered(1, 'Trip details', '', grid12(field('Destination', 'Dubai (UAE)', 4, note='To change country, go back to the Visa page.'), field('Visa type', '30 Days Tourist Visa', 4, select=True),
                  field('Number of travellers', '2', 4, True, select=True, note='Details below are for the main applicant. We collect the others’ details after review.'),
                  field('Purpose of travel', 'Tourism / holiday', 4, True, select=True), field('Intended arrival date', '12 Dec 2026', 4, True, icon='calendar'), field('Intended departure date', '16 Dec 2026', 4, True, icon='calendar')))
    s2 = numbered(2, 'Applicant details', 'Exactly as printed on the passport, including middle names.', grid12(
        field('Full name (as on passport)', 'Ravi Kumar', 6, True), field('Gender', 'Male', 3, True, select=True), field('Date of birth', '12 Apr 1988', 3, True, icon='calendar'),
        field('Nationality', 'India', 3, True, select=True), field('Country of residence', 'India', 3, True, select=True), field('Place of birth', 'Hyderabad', 3, True), field('Marital status', 'Married', 3, True, select=True)))
    s3 = numbered(3, 'Contact details', '', grid12(
        field('Email address', 'ravi.kumar@example.com', 6, True, icon='mail'), field('Mobile number', '+91 98765 43210', 3, True, icon='phone'), field('WhatsApp number', '+91 98765 43210', 3, note='Same as mobile'),
        field('Address', 'Plot 12, Road 4, Banjara Hills', 12, True), field('City', 'Hyderabad', 3, True), field('State', 'Telangana', 3, True, select=True), field('PIN code', '500034', 3, True), field('Country', 'India', 3, True, select=True)))
    s4 = numbered(4, 'Passport details', 'Passport must be valid for at least 6 months after your departure date.', grid12(
        field('Passport number', 'Z1234567', 4, True, note='One letter followed by 7 digits'), field('Passport type', 'Ordinary', 4, True, select=True), field('Issuing country', 'India', 4, True, select=True),
        field('Date of issue', '19 Mar 2021', 6, True, icon='calendar'), field('Date of expiry', '18 Mar 2031', 6, True, icon='calendar')))
    s5 = numbered(5, 'Travel history', 'It helps us prepare your file.', grid12(yesno('Have you travelled abroad in the last 5 years?', True),
                  field('Countries visited', 'Singapore, Thailand', 12, True), yesno('Have you ever been refused a visa?', False)))
    s6 = numbered(6, 'Employment &amp; finances', '', grid12(field('Occupation', 'Salaried', 4, True, select=True), field('Company name', 'Example Technologies Pvt Ltd', 5, True), field('Who is paying', 'Self', 3, True, select=True)))
    rows = ''.join(f'<div style="display: flex; align-items: center; gap: 14px; padding: 12px 14px; border: 1px solid var(--border); border-radius: 14px">{tile("upload", 38, 18)}'
                   f'<div style="flex: 1"><b style="font-size: 14px">{DOCS[k][0]}</b> <span style="font-size: 12px; color: var(--muted)">{"" if req else "(optional)"}</span><p style="font-size: 12px; color: var(--muted)">{DOCS[k][1]} · {DOCS[k][2]}</p></div>'
                   + (f'<span style="display: flex; gap: 8px; align-items: center; font-size: 13px; font-weight: 700; color: var(--good)">{svg("check", 16, 2.6)}{fname}</span><a href="#" style="font-size: 13px; font-weight: 800; color: var(--link)">Remove</a>' if fname
                      else btn('Choose file', 'upload', 'ghost')) + '</div>'
                   for k, req, fname in [('passport_front', True, 'passport-front.pdf'), ('passport_back', True, 'passport-back.pdf'), ('photo', True, ''), ('ticket', False, ''), ('hotel', False, ''), ('additional', False, '')])
    s7 = numbered(7, 'Documents', 'Upload what you have now; our visa desk asks for anything missing.', rows)
    s8 = numbered(8, 'Declaration', '', tickline('The information I have given is true and complete.') + tickline('I understand the visa decision is made by the destination country’s authorities, not JackPots World Tours &amp; Travels.')
                  + tickline('I agree to be contacted by phone, email or WhatsApp about this enquiry.', False))
    nav = ('<nav aria-label="Form sections" class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 14px; display: flex; flex-direction: column; gap: 4px">'
           f'<p style="font-size: 15px; font-weight: 800; padding: 4px 8px 8px">Visa enquiry</p>'
           + ''.join(f'<a href="#s{i + 1}" style="display: flex; align-items: center; gap: 10px; padding: 9px 10px; border-radius: 10px; font-size: 14px; font-weight: {800 if i < 4 else 600}; {"background: var(--chip)" if i == 4 else ""}">'
                     f'<span style="width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; font-size: 12px; font-weight: 800; {"background: var(--accent); color: var(--onaccent)" if i < 4 else "border: 1.5px solid var(--fieldbd); color: var(--muted)"}">'
                     f'{svg("check", 12, 3) if i < 4 else i + 1}</span>{t}</a>' for i, t in enumerate(SECTIONS)) + '</nav>')
    lead = '<p style="font-size: 14px; color: var(--muted)">Fill in the details below. Fields marked <b style="color: #C0392B">*</b> are required. Our visa desk reviews every enquiry by hand.</p>'
    left = lead + s1 + s2 + s3 + s4 + s5 + s6 + s7 + s8 + disclaimer()
    body = (hero_html + top + main(left, aside(nav, side_note('Saved as you go', 'You can leave and come back: the form keeps what you have typed on this device.', 'plain', 'clock'), trust(), label='Form sections'), '1fr 300px')
            + bar('Back to visa types', [('globe', 'Dubai (UAE)', '30 Days Tourist Visa · 2 travellers'), ('file', '2 of 6 documents', 'More can follow after review')], 'Submit enquiry', 'Nothing is charged now', total=''))
    return page('V4 · Visa: enquiry form, 8 sections', body)


# ---------------------------------------------------------------- V5 RECEIVED
def v5():
    hero_html = hero(DUBAI, 'Visa enquiry reference VE[REF]', 'Enquiry <em style="color: #E9CF8E">received</em>', 360)
    ban = done_banner('Enquiry <em style="color: var(--link)">received</em>', 'Dubai (UAE) · 30 Days Tourist Visa. Quote this reference when you call or write to us.', 'Your reference number', 'VE[REF]')
    ban = ban.replace('<p style="font-size: 28px; font-weight: 800; letter-spacing: .04em">VE[REF]</p>',
                      '<p style="font-size: 28px; font-weight: 800; letter-spacing: .04em">VE[REF]</p><a href="#" style="font-size: 13px; font-weight: 800; color: var(--link)">Copy reference</a>')
    details = card('file', 'Your enquiry', '', facts_grid([('Applicant', 'Ravi Kumar'), ('Destination', 'Dubai (United Arab Emirates)'), ('Visa type', '30 Days Tourist Visa · Single Entry'),
                                                         ('Travellers', '2'), ('Travel dates', '12 Dec – 16 Dec 2026'), ('Contact', 'ravi.kumar@example.com'),
                                                         ('Documents attached', '2'), ('Status', '● New'), ('Fee', 'Confirmed by our visa desk')]))
    nxt = card('compass', 'What happens next', '', next_steps([
        ('Review', 'A visa specialist checks your details and documents.'),
        ('We contact you', 'By phone, email or WhatsApp if anything is missing, and to confirm the fee.'),
        ('Application', 'We guide you through submission to the authority.'),
        ('Decision', 'Made by the Dubai (UAE) authorities. We keep you updated.')])
        + note('You can <b>track this enquiry</b> and upload any documents we ask for, using the email address you gave.', 'chip', 'eye'))
    body = (hero_html + '<section style="max-width: 1240px; margin: -90px auto 0; padding: 0 24px; position: relative; z-index: 2">' + ban + '</section>'
            + main(details + nxt + disclaimer(), aside(actions_card('Next', [('eye', 'Track enquiry', True), ('globe', 'Explore more visas', False), ('arrowL', 'Back to home', False)]),
                                                      help_card('Questions? <em style="color: #E9CF8E">Call us.</em>', 'Call +91 91778 47799 or email visa@jackpotsworldtours.com and quote the reference above.'), label='Next')))
    return page('V5 · Visa: enquiry received', body)


# ---------------------------------------------------------------- V6 TRACK
def v6():
    hero_html = hero(HERO, 'Visa enquiry', 'Track your <em style="color: #E9CF8E">enquiry</em>', 380,
                     'Enter your reference number and the email address you used. You can see where your enquiry is and upload any documents our visa desk asks for.')
    form = ('<div style="display: grid; grid-template-columns: 1fr 1.3fr auto; gap: 14px; align-items: end">'
            + grid12(field('Reference number', 'VE[REF]', 12, True, icon='file')).replace('repeat(12, 1fr)', '1fr')
            + grid12(field('Email address', 'ravi.kumar@example.com', 12, True, icon='mail')).replace('repeat(12, 1fr)', '1fr')
            + btn('Track enquiry', 'search', big=True) + '</div>')
    top = topcard(form, cols='1fr', margin=-96)
    st = [('New', 'Just submitted', 'done'), ('Under Review', 'Visa desk is checking', 'done'), ('Documents Pending', 'Waiting on you', 'now'),
          ('Documents Received', 'All files in', ''), ('Processing', 'Submitted for processing', ''), ('Decision', 'Approved or refused by the authority', '')]
    tl = '<ol style="list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(6, 1fr); gap: 0">' + ''.join(
        f'<li style="display: flex; flex-direction: column; gap: 8px; position: relative; padding-right: 10px">'
        f'<span style="display: flex; align-items: center"><span style="width: 30px; height: 30px; border-radius: 50%; flex: none; display: grid; place-items: center; font-size: 12px; font-weight: 800; '
        + ('background: var(--accent); color: var(--onaccent)' if s == 'done' else ('border: 2px solid var(--warn); background: var(--warnbg); color: var(--warn); box-shadow: 0 0 0 5px var(--warnbg)' if s == 'now' else 'border: 1.5px solid var(--fieldbd); color: var(--muted)'))
        + f'">{svg("check", 14, 3) if s == "done" else (svg("alert", 14) if s == "now" else i + 1)}</span>'
        + ('' if i == len(st) - 1 else f'<span style="flex: 1; height: 2px; margin-left: 8px; background: {"var(--accent)" if s == "done" else "var(--border)"}"></span>')
        + f'</span><b style="font-size: 14px; color: {"var(--text)" if s else "var(--muted)"}">{t}</b><span style="font-size: 12px; color: var(--muted)">{h}</span></li>'
        for i, (t, h, s) in enumerate(st)) + '</ol>'
    status = card('eye', 'Dubai (UAE) · 30 Days Tourist Visa', 'Reference VE[REF] · submitted 6 Dec 2026', tl + note('Our visa desk needs one more document before it can continue. Upload it below.', 'warn', 'alert', 'Documents Pending'),
                  right=chip('Documents Pending', 'warn'))
    req = (f'<div style="display: flex; align-items: center; gap: 14px; padding: 14px 16px; border: 1.5px dashed var(--warn); border-radius: 14px; background: var(--warnbg)">{tile("upload", 40, 18)}'
           f'<div style="flex: 1"><b style="font-size: 15px">{DOCS["photo"][0]}</b><p style="font-size: 13px; color: var(--muted)">{DOCS["photo"][1]} · {DOCS["photo"][2]}</p></div>{btn("Choose file", "upload")}</div>'
           + ''.join(f'<div style="display: flex; align-items: center; gap: 14px; padding: 12px 16px; border: 1px solid var(--border); border-radius: 14px">{tile("file", 36, 16)}<div style="flex: 1"><b style="font-size: 14px">{DOCS[k][0]}</b><p style="font-size: 12px; color: var(--muted)">{f}</p></div>{chip("Received", "good")}</div>'
                     for k, f in [('passport_front', 'passport-front.pdf'), ('passport_back', 'passport-back.pdf')]))
    docs = card('upload', 'Documents', 'What our visa desk has, and what it still needs', req)
    hist = card('clock', 'Updates', '', next_steps([('6 Dec, 11:20 · Documents Pending', 'Please upload a recent photograph on a white background.'),
                                                   ('6 Dec, 10:05 · Under Review', 'A visa specialist is checking your details.'), ('6 Dec, 09:41 · New', 'Enquiry received.')]))
    body = hero_html + top + main(status + docs + hist, aside(expert_band(True).replace('flex-wrap: wrap', 'flex-direction: column; align-items: flex-start'), trust(), label='Help'))
    return page('V6 · Visa: track an enquiry', body)


if __name__ == '__main__':
    for name, fn in [('VisaHome.html', v1), ('VisaExpert.html', v2), ('VisaCountry.html', v3), ('VisaForm.html', v4), ('VisaReceived.html', v5), ('VisaTrack.html', v6)]:
        print('wrote', write(name, fn()))
