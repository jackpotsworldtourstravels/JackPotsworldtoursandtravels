"""The six preview services AS THEY ARE IN THE CODE TODAY, in the approved look (run: python docs/web-redesign/build/build_preview.py).

Villas, Trains, Buses, Cabs, Tours & Attractions and Forex are one shared page today: marketplace-services.js
draws it into #mktRoot of villas.html, trains.html, buses.html, cabs.html, activities.html and forex.html.
These boards redraw exactly that page and nothing more, so they can be built by restyling it:

  hero (kicker, title, description) · service directory nav (#jwServiceDirectory)
  search card (eyebrow, searchTitle, "Search · Compare · Plan", the config's fields, Search)
  "Supplier integration preview" note · toolbar (YOUR SEARCH, title, meta, Sort by)
  filters (Clear all, Search options, every group as checkboxes) · results (count, Search results, cards)
  card (art panel with PREVIEW stamp, brand, name, time · duration, price or "Quote required", 5 tags,
        meta, View details, Request live availability) · empty state · "Every step of your journey" · details popup

The words, fields, options, filters, sort names, sample cards and their illustrative prices are read from
marketplace-services.js (build/marketplace_config.json, dumped from it). Filtering, sorting, Search, Clear all
and the popup behave as the code does. The only additions are presentation: the photo behind the hero
(the code draws a gradient there) and the service directory drawn as tabs on the search card.

The full booking flows built earlier (build_villas.py ... build_forex.py) are a proposal for later.
"""
import json
import os

from svc_common import *  # noqa: F401,F403

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, 'marketplace_config.json'), encoding='utf-8'))

SERVICES = [  # key, board prefix, page title, hero photo, active directory tab, sample search (what a traveller types)
    ('villas', 'Villa', 'Villas', 'destinations/goa-1600.webp', 'Villas & Homestays',
     {'destination': 'Goa', 'checkin': '2026-12-18', 'checkout': '2026-12-21', 'guests': '4'}),
    ('trains', 'Train', 'Trains', 'destinations/bengaluru-1600.webp', 'Trains',
     {'from': 'Hyderabad', 'to': 'Bengaluru', 'date': '2026-12-18'}),
    ('buses', 'Bus', 'Buses', 'destinations/mumbai-1600.webp', 'Buses',
     {'from': 'Hyderabad', 'to': 'Mumbai', 'date': '2026-12-18', 'travellers': '2'}),
    ('cabs', 'Cab', 'Cabs', 'destinations/hyderabad-1600.webp', 'Cabs',
     {'pickup': 'Rajiv Gandhi International Airport', 'drop': 'Banjara Hills', 'date': '2026-12-18', 'time': '07:30', 'riders': '2'}),
    ('activities', 'Act', 'Tours & Attractions', 'destinations/dubai-1600.webp', 'Tours & Attractions',
     {'destination': 'Dubai', 'date': '2026-12-19', 'travellers': '2'}),
    ('forex', 'Fx', 'Forex', 'destinations/usa-1600.webp', 'Forex Card & Currency',
     {'city': 'Hyderabad', 'amount': '1500', 'date': '2026-12-18'}),
]
DIRECTORY = ['Flights', 'Hotels', 'Villas & Homestays', 'Holiday Packages', 'Trains', 'Buses', 'Cabs', 'Tours & Attractions', 'Visa', 'Forex Card & Currency', 'Travel Insurance']
ART = {  # marketplace-services.css .mkt-card-art and .mkt-art-<key>
    'villas': 'linear-gradient(145deg,#38645d,#122c2e)', 'activities': 'linear-gradient(145deg,#7b573d,#272033)',
    'forex': 'linear-gradient(145deg,#6b5832,#142333)',
}
ART_DEFAULT = 'radial-gradient(circle at 72% 20%,rgba(217,178,111,.3),transparent 36%),linear-gradient(145deg,#243854,#0a1120)'
ALERT = ('These layouts and example options are for interface development only. They are not live inventory, live prices or confirmed availability. '
         'A real quote or booking will only appear after an authorised supplier integration is connected.')
STEPS = [('Search', 'Enter destinations, dates and traveller details.'), ('Compare', 'Sort options and use detailed filters to narrow your choices.'),
         ('Details', 'Review facilities, inclusions, restrictions and supplier conditions.'), ('Traveller details', 'Provide the passenger, guest or applicant information required by the service.'),
         ('Review &amp; payment', 'Confirm the supplier quote, taxes, cancellation terms and payment route.'),
         ('My Trips', 'Find confirmations, tickets, application updates and support in your account when the integration is live.')]
EYEBROW = 'font-size: 12px; font-weight: 800; letter-spacing: .14em; text-transform: uppercase; color: var(--link)'


def title_html(t):
    words = t.split(' ')
    return ' '.join(words[:-1]) + f' <em style="color: #E9CF8E">{words[-1]}</em>' if len(words) > 1 else t


def field_html(n, f):
    star = ''  # the code marks required fields only with the HTML attribute
    t = f.get('type', 'text')
    icon = {'date': 'calendar', 'time': 'clock', 'number': 'users'}.get(t, 'pin' if t == 'text' else None)
    if t == 'select':
        icon = None
    ph = {'date': 'dd-mm-yyyy', 'time': '--:--'}.get(t, f.get('placeholder', ''))
    lead = f'<span style="color: var(--link); display: flex">{svg(icon, 16)}</span>' if icon else ''
    tail = f'<span style="color: var(--muted); display: flex">{svg("chevD", 16)}</span>' if t == 'select' else ''
    return (f'<label style="display: flex; flex-direction: column; gap: 6px; min-width: 0"><span style="font-size: 12px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis">{f["label"]}{star}</span>'
            f'<span style="display: flex; align-items: center; gap: 8px; border: 1px solid var(--fieldbd); border-radius: 12px; padding: 13px 14px; background: var(--surface)">'
            f'{lead}<input value="{{{{ f{n} }}}}" placeholder="{ph}" readonly style="font-size: 15px; font-weight: 600; min-width: 0; flex: 1">{tail}</span></label>')


def board(key, prefix, short, photo, active, sample, start_open):
    cfg = CFG[key]
    hero_html = hero(photo, cfg['kicker'], title_html(cfg['title']), 400, cfg['description'])
    tabs = ''.join(f'<a href="#" style="font-size: 12px; font-weight: 800; padding: 7px 11px; border-radius: 999px; white-space: nowrap; '
                   f'{"background: var(--pill); color: var(--pilltext)" if d == active else "color: var(--muted)"}">{d}</a>' for d in DIRECTORY)
    n = len(cfg['fields'])
    search = f'''<section style="max-width: 1240px; margin: -110px auto 0; padding: 0 24px; position: relative; z-index: 2">
    <div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 22px; box-shadow: 0 24px 60px rgba(0,0,0,0.22); overflow: hidden; animation-delay: .15s">
      <nav aria-label="Travel services" style="display: flex; flex-wrap: wrap; gap: 2px; padding: 10px 16px; border-bottom: 1px solid var(--border); background: var(--field)">{tabs}</nav>
      <div style="padding: 22px 28px 26px; display: flex; flex-direction: column; gap: 18px">
        <div style="display: flex; justify-content: space-between; align-items: flex-end; gap: 16px"><div><p style="{EYEBROW}">JackPots World · Travel marketplace</p>
          <h2 style="{SERIF}; font-size: 34px; font-weight: 600; line-height: 1.05; margin-top: 4px">{cfg["searchTitle"]}</h2></div>{chip("Search · Compare · Plan", "field")}</div>
        <div style="display: grid; grid-template-columns: repeat({n}, minmax(0, 1fr)) auto; gap: 12px; align-items: end">{"".join(field_html(i, f) for i, f in enumerate(cfg["fields"]))}
          {btn("Search", "search", big=True, extra="height: 50px", click="search")}</div>
      </div>
    </div>
  </section>'''
    alert = f'<section style="max-width: 1240px; margin: 22px auto 0; padding: 0 24px">{note(ALERT, "chip", "info", "Supplier integration preview")}</section>'
    sorter = ('<div style="position: relative; display: flex; align-items: center; gap: 10px"><span style="font-size: 13px; color: var(--muted)">Sort by</span>'
              '<button onClick="{{ sortToggle }}" style="display: flex; align-items: center; justify-content: space-between; gap: 12px; min-width: 230px; border: 1px solid var(--fieldbd); border-radius: 12px; padding: 11px 14px; background: var(--surface); color: var(--text); font-size: 14px; font-weight: 700; cursor: pointer">{{ sortName }}'
              f'<span style="color: var(--muted); display: flex">{svg("chevD", 16)}</span></button>'
              '<div style="display: {{ sortShow }}; position: absolute; right: 0; top: calc(100% + 6px); z-index: 6; min-width: 230px; background: var(--surface); border: 1px solid var(--border); border-radius: 14px; box-shadow: 0 18px 40px rgba(0,0,0,.18); padding: 6px; flex-direction: column">'
              '<sc-for list="{{ sorts }}" as="s"><button onClick="{{ s.pick }}" style="text-align: left; border: 0; border-radius: 10px; padding: 10px 12px; background: {{ s.bg }}; color: var(--text); font-size: 14px; font-weight: {{ s.fw }}; cursor: pointer">{{ s.label }}</button></sc-for></div></div>')
    toolbar = (f'<section style="max-width: 1240px; margin: 30px auto 0; padding: 0 24px; display: flex; align-items: flex-end; justify-content: space-between; gap: 24px">'
               f'<div style="min-width: 0"><p style="{EYEBROW}">Your search</p><h2 style="{SERIF}; font-size: 38px; font-weight: 600; line-height: 1.05; margin-top: 4px">{{{{ resTitle }}}}</h2>'
               '<p style="font-size: 14px; color: var(--muted); margin-top: 6px">{{ resMeta }}</p></div>' + sorter + '</section>')
    groups = ''
    for g, (gname, _opts) in enumerate(cfg['filters']):
        bd = '' if g == len(cfg['filters']) - 1 else 'border-bottom: 1px solid var(--border); '
        groups += (f'<div style="{bd}padding: 16px 20px; display: flex; flex-direction: column; gap: 10px"><p style="font-size: 14px; font-weight: 800">{gname}</p>'
                   f'<sc-for list="{{{{ g{g} }}}}" as="o"><button onClick="{{{{ o.pick }}}}" style="display: flex; align-items: center; gap: 10px; border: 0; background: none; color: var(--text); font-size: 14px; padding: 0; cursor: pointer; text-align: left">'
                   '<span style="width: 18px; height: 18px; border-radius: 5px; flex: none; border: 1.5px solid {{ o.bd }}; background: {{ o.bg }}; color: {{ o.tk }}; display: grid; place-items: center">'
                   f'{svg("check", 12, 3)}</span>{{{{ o.label }}}}</button></sc-for></div>')
    rail = (f'<aside aria-label="Search filters" style="position: sticky; top: 20px"><div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden; animation-delay: .25s">'
            f'<div style="padding: 16px 20px; border-bottom: 1px solid var(--border); display: flex; flex-direction: column; gap: 12px"><div style="display: flex; align-items: center; justify-content: space-between">'
            f'<p style="font-size: 18px; font-weight: 800; display: flex; gap: 8px; align-items: center"><span style="color: var(--link)">{svg("sliders", 18)}</span>Filters</p>'
            '<button onClick="{{ clear }}" style="border: 0; background: none; font-size: 13px; font-weight: 800; color: var(--link); cursor: pointer; padding: 0">Clear all</button></div>'
            f'<label style="display: flex; flex-direction: column; gap: 6px"><span style="font-size: 12px; font-weight: 700; color: var(--muted)">Search options</span>'
            f'<span style="display: flex; align-items: center; gap: 8px; border: 1px solid var(--fieldbd); border-radius: 12px; padding: 10px 12px; background: var(--field)"><span style="color: var(--muted); display: flex">{svg("search", 15)}</span>'
            '<input placeholder="Find a filter option" readonly style="font-size: 14px; min-width: 0; flex: 1"></span></label></div>'
            f'{groups}</div></aside>')
    tag = '<span style="display: {{ c.d%d }}; font-size: 12px; font-weight: 700; padding: 4px 10px; border-radius: 999px; background: var(--field); color: var(--muted)">{{ c.t%d }}</span>'
    cards = ('<sc-for list="{{ cards }}" as="c"><article class="sg-surf sg-lift" style="display: grid; grid-template-columns: 220px minmax(0, 1fr); background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden">'
             '<div style="position: relative; overflow: hidden; min-height: 205px; display: flex; flex-direction: column; justify-content: flex-end; gap: 7px; padding: 19px; color: #FFFFFF; background: {{ c.art }}">'
             '<span aria-hidden="true" style="position: absolute; width: 170px; height: 170px; border: 1px solid rgba(240,217,166,.35); border-radius: 50%; right: -55px; top: -65px; box-shadow: 0 0 0 22px rgba(240,217,166,.06)"></span>'
             '<span style="position: absolute; top: 13px; left: 13px; padding: 5px 8px; border: 1px solid rgba(255,255,255,.4); border-radius: 999px; background: rgba(8,12,22,.38); font-size: 9px; font-weight: 800; letter-spacing: .14em">PREVIEW</span>'
             '<span style="position: relative; color: #E8D3AC; font-size: 9px; font-weight: 800; letter-spacing: .22em">JACKPOTS WORLD</span>'
             f'<span style="position: relative; max-width: 180px; {SERIF}; font-size: 25px; font-weight: 500; line-height: 1.05">{{{{ c.name }}}}</span></div>'
             '<div style="padding: 20px 22px; display: flex; flex-direction: column; gap: 12px; min-width: 0">'
             '<div style="display: flex; justify-content: space-between; gap: 16px; align-items: flex-start"><div style="min-width: 0"><p style="font-size: 12px; font-weight: 800; letter-spacing: .06em; text-transform: uppercase; color: var(--muted)">{{ c.brand }}</p>'
             f'<h3 style="{SERIF}; font-size: 28px; font-weight: 600; line-height: 1.05; margin-top: 2px">{{{{ c.name }}}}</h3><p style="font-size: 14px; color: var(--muted); margin-top: 4px">{{{{ c.sub }}}}</p></div>'
             '<div style="text-align: right; flex: none"><p style="font-size: 22px; font-weight: 800; white-space: nowrap">{{ c.price }}</p><p style="font-size: 12px; color: var(--muted)">{{ c.priceNote }}</p></div></div>'
             f'<div style="display: flex; gap: 6px; flex-wrap: wrap">{"".join(tag % (i, i) for i in range(5))}</div>'
             '<p style="font-size: 13px; color: var(--muted)">{{ c.meta }}</p>'
             '<div style="display: flex; gap: 10px; justify-content: flex-end; margin-top: auto">'
             + btn('View details', 'eye', 'ghost', click='c.open')
             + f'<a href="#" style="display: inline-flex; align-items: center; gap: 8px; border-radius: 12px; padding: 12px 18px; background: var(--accent); color: var(--onaccent); font-size: 14px; font-weight: 800">Request live availability{svg("arrowR", 16)}</a>'
             '</div></div></article></sc-for>')
    empty = ('<div class="sg-surf" style="display: {{ emptyShow }}; background: var(--surface); border: 1px dashed var(--fieldbd); border-radius: 18px; padding: 36px; text-align: center">'
             f'<h3 style="{SERIF}; font-size: 28px; font-weight: 600">No options match these filters</h3><p style="font-size: 14px; color: var(--muted); margin: 6px 0 16px">Remove one or more filters and search again.</p>'
             + btn('Clear filters', 'x', 'ghost', click='clear') + '</div>')
    results = (f'<div style="display: flex; justify-content: space-between; align-items: center; gap: 16px"><span style="font-size: 14px; font-weight: 700">{{{{ countText }}}}</span>'
               f'<label style="display: flex; gap: 10px; align-items: center; font-size: 13px; color: var(--muted)">Search results<span style="display: flex; align-items: center; gap: 8px; border: 1px solid var(--fieldbd); border-radius: 12px; padding: 9px 12px; background: var(--surface); width: 210px">'
               f'<span style="display: flex">{svg("search", 15)}</span><input placeholder="Search options" readonly style="font-size: 14px; min-width: 0; flex: 1"></span></label></div>' + cards + empty)
    steps = ('<div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px">' + ''.join(
        f'<article class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 20px"><p style="{SERIF}; font-size: 38px; font-weight: 600; color: var(--link); line-height: 1">0{i + 1}</p>'
        f'<h3 style="font-size: 17px; font-weight: 800; margin-top: 8px">{t}</h3><p style="font-size: 14px; color: var(--muted); margin-top: 4px">{d}</p></article>' for i, (t, d) in enumerate(STEPS)) + '</div>')
    journey = (f'<section style="max-width: 1240px; margin: 48px auto 0; padding: 0 24px; display: flex; flex-direction: column; gap: 18px">'
               f'{sec_title("Your journey", "Every step of your journey, in one place")}{steps}</section>')
    dialog = ('<div style="display: {{ dlgShow }}; position: absolute; inset: 0; z-index: 30; background: rgba(7,17,31,.55); align-items: flex-start; justify-content: center; padding-top: 150px">'
              '<div role="dialog" aria-label="Preview details" style="position: relative; width: 580px; max-width: calc(100% - 48px); background: var(--surface); color: var(--text); border-radius: 22px; padding: 30px; box-shadow: 0 30px 80px rgba(0,0,0,.35); display: flex; flex-direction: column; gap: 12px">'
              f'<button onClick="{{{{ closeDlg }}}}" aria-label="Close" style="position: absolute; right: 16px; top: 16px; width: 36px; height: 36px; border-radius: 50%; border: 1px solid var(--fieldbd); background: var(--surface); color: var(--text); display: grid; place-items: center; cursor: pointer">{svg("x", 16)}</button>'
              f'<p style="{EYEBROW}">Preview details</p><h2 style="{SERIF}; font-size: 36px; font-weight: 600; line-height: 1">{{{{ dName }}}}</h2>'
              '<p style="font-size: 14px; font-weight: 700; color: var(--muted)">{{ dBrand }}</p><p style="font-size: 14px">{{ dMeta }}</p>'
              '<div style="display: flex; gap: 6px; flex-wrap: wrap"><sc-for list="{{ dTags }}" as="t"><span style="font-size: 12px; font-weight: 700; padding: 4px 10px; border-radius: 999px; background: var(--field); color: var(--muted)">{{ t.label }}</span></sc-for></div>'
              + note('This is illustrative interface data. Supplier availability, policy and final price have not been verified.', 'warn', 'alert')
              + f'<a href="#" style="display: inline-flex; align-self: flex-start; align-items: center; gap: 8px; border-radius: 12px; padding: 13px 20px; background: var(--accent); color: var(--onaccent); font-size: 14px; font-weight: 800">Talk to our travel team{svg("arrowR", 16)}</a></div></div>')
    body = '<div style="position: relative">' + hero_html + search + alert + toolbar + rail_left(rail, results) + journey + dialog + '</div>'

    defaults = [('' if f.get('type') in ('date', 'time') else (f['options'][0] if f.get('type') == 'select' else str(f.get('value', '')))) for f in cfg['fields']]
    logic = f"""
    const CFG = {json.dumps({'title': cfg['title'], 'fields': cfg['fields'], 'filters': cfg['filters'], 'sort': cfg['sort'], 'items': cfg['items']}, ensure_ascii=False)};
    const SAMPLE = {json.dumps(sample, ensure_ascii=False)}, DEFAULTS = {json.dumps(defaults, ensure_ascii=False)};
    const ART = {json.dumps(ART.get(key, ART_DEFAULT))};
    const done = S.done === undefined ? {'true' if start_open is not None else 'false'} : S.done;
    const sel = S.sel || {{}}, so = S.so || 0, open = S.open === undefined ? {start_open if start_open is not None else -1} : S.open;
    // the values the form holds: what the traveller typed after Search, else the form's defaults (select = first option)
    const vals = CFG.fields.map((f, k) => done && SAMPLE[f.id] !== undefined ? SAMPLE[f.id] : DEFAULTS[k]);
    const shown = (f, v) => f.type === 'date' && v ? v.split('-').reverse().join('-') : v;
    const fv = {{}}; CFG.fields.forEach((f, k) => {{ fv['f' + k] = shown(f, vals[k]); }});
    // marketplace-services.js submit: title and meta
    const entries = CFG.fields.map((f, k) => [f.id, vals[k]]);
    const first = SAMPLE.from || SAMPLE.pickup || SAMPLE.destination || SAMPLE.city || 'Your search';
    const resTitle = done ? CFG.title + ' · ' + first : 'Explore ' + CFG.title.toLowerCase();
    const resMeta = done ? entries.filter(([, v]) => String(v).trim()).map(([k, v]) => k.replace(/([A-Z])/g, ' $1') + ': ' + v).join(' · ') : 'Enter your journey details to preview the search experience.';
    // filteredRows()
    const dur = (v) => {{ const m = /(?:(\\d+)\\s*h)?\\s*(?:(\\d+)\\s*m)?/i.exec(String(v || '')); return m && (m[1] || m[2]) ? Number(m[1] || 0) * 60 + Number(m[2] || 0) : Infinity; }};
    const start = (v) => {{ const m = /(?:^|\\s)(\\d{{1,2}}):(\\d{{2}})/.exec(String(v || '')); return m ? Number(m[1]) * 60 + Number(m[2]) : Infinity; }};
    let rows = CFG.items.filter(it => CFG.filters.every(([g]) => {{ const s = sel[g]; return !s || !s.length || it.tags.some(t => s.includes(t)); }}));
    const sn = CFG.sort[so] || '';
    if (/Price: low/.test(sn)) rows.sort((a, b) => (a.price ?? Infinity) - (b.price ?? Infinity));
    else if (/Departure: earliest/.test(sn)) rows.sort((a, b) => start(a.time) - start(b.time));
    else if (/Duration: shortest/.test(sn)) rows.sort((a, b) => dur(a.duration) - dur(b.duration));
    else if (/Rating: highest|Guest rating/.test(sn)) rows.sort((a, b) => String(b.tags).localeCompare(String(a.tags)));
    const toggle = (g, o) => {{ const cur = sel[g] || []; const next = Object.assign({{}}, sel, {{ [g]: cur.includes(o) ? cur.filter(x => x !== o) : cur.concat(o) }}); this.setState({{ sel: next }}); }};
    const gv = {{}};
    CFG.filters.forEach(([g, opts], k) => {{ gv['g' + k] = opts.map(o => {{ const on = (sel[g] || []).includes(o); return {{ label: o, bd: on ? th.accent : th.fieldbd, bg: on ? th.accent : 'transparent', tk: on ? th.onaccent : 'transparent', pick: () => toggle(g, o) }}; }}); }});
    const cards = rows.map(it => {{ const c = {{ name: it.name, brand: it.brand, sub: it.time + ' · ' + it.duration, meta: it.meta, art: ART,
        price: it.price == null ? 'Quote required' : '₹' + Number(it.price).toLocaleString('en-IN'), priceNote: it.price == null ? '' : 'illustrative preview',
        open: () => this.setState({{ open: CFG.items.indexOf(it) }}) }};
      for (let i = 0; i < 5; i++) {{ c['t' + i] = it.tags[i] || ''; c['d' + i] = it.tags[i] ? 'inline-flex' : 'none'; }}
      return c; }});
    const d = open >= 0 ? CFG.items[open] : CFG.items[0];
    return Object.assign(base, fv, gv, {{ resTitle, resMeta, cards, emptyShow: rows.length ? 'none' : 'block',
      countText: rows.length + ' preview option' + (rows.length === 1 ? '' : 's') + ' · not live inventory',
      search: () => this.setState({{ done: true }}), clear: () => this.setState({{ sel: {{}} }}),
      sortName: CFG.sort[so], sortShow: S.sortOpen ? 'flex' : 'none', sortToggle: () => this.setState({{ sortOpen: !S.sortOpen }}),
      sorts: CFG.sort.map((l, k) => ({{ label: l, bg: so === k ? th.chip : 'transparent', fw: so === k ? 800 : 600, pick: () => this.setState({{ so: k, sortOpen: false }}) }})),
      dlgShow: open >= 0 ? 'flex' : 'none', closeDlg: () => this.setState({{ open: -1 }}),
      dName: d.name, dBrand: d.brand, dMeta: d.meta, dTags: d.tags.map(t => ({{ label: t }})) }});
"""
    if start_open is None:
        t = f'{short} today 1 · as in the code: search, filters and results (try Search, the filters, Sort by, View details)'
    else:
        t = f'{short} today 2 · as in the code: Preview details popup (close it, or open another card)'
    return page(t, body, logic)


if __name__ == '__main__':
    for key, prefix, short, photo, active, sample in SERVICES:
        print('wrote', write(f'{prefix}Today.html', board(key, prefix, short, photo, active, sample, None)))
        print('wrote', write(f'{prefix}TodayDetails.html', board(key, prefix, short, photo, active, sample, 0)))
