"""Holiday Packages AS THE CODE DRAWS THEM TODAY, in the approved look (run: python docs/web-redesign/build/build_pkg_today.py).

The P1-P8 boards (build_packages.py) are a proposal: tabs, counters, a visa card and more that the code does not
have. These eight boards redraw only what the code renders, so they can be built by restyling it:

  PkgToday              packages.html + package-listing.js: hero, the collapsed "Edit" search strip, the three
                        shelves, the facet rail (radios + budget slider), sort select, the coupon strip, the cards
  PkgTodayDetails       package.html + package.js (Dubai, id 1): hero with price and Book now, Overview + facts,
                        What's included, Departure dates, Policies, the "Your trip" folio; the sections the code
                        draws only when a package has them are shown with placeholders and labelled so
  PkgTodayDeparture ... PkgTodayConfirmed
                        booking-flow.js (the shared full-screen booking layer) with booking-flows.js pkg():
                        Departure, Travellers, Add-ons, Review, Payment, Confirmation

Content is the real catalogue (build/packages_catalogue.json, read from the local API on 7 Dec 2026): names,
destinations, days, inclusions, departure dates and seats, add-ons, coupons. Prices stay [PLACEHOLDERS]: they
come from the database, and the boards never show a figure as if it were final.
"""
import json
import os
from datetime import date

from board_kit import *  # noqa: F401,F403

HERE = os.path.dirname(os.path.abspath(__file__))
CAT = json.load(open(os.path.join(HERE, 'packages_catalogue.json'), encoding='utf-8'))
TODAY = '2026-12-07'
EYEBROW = 'font-size: 12px; font-weight: 800; letter-spacing: .14em; text-transform: uppercase; color: var(--link)'
DIRECTORY = ['Flights', 'Hotels', 'Villas & Homestays', 'Holiday Packages', 'Trains', 'Buses', 'Cabs', 'Tours & Attractions', 'Visa', 'Forex Card & Currency', 'Travel Insurance']
STEPS = ['Departure', 'Travellers', 'Add-ons', 'Review', 'Payment', 'Confirmation']


def H(name):
    return '{{ ' + name + ' }}'


def art(key):
    return ('locations/' if '__' in key else 'destinations/') + key + '-480.webp'


def pkg_rows():
    out = []
    for p in CAT['list']:
        ticks = (p['highlights'] or p['inclusions'] or [])[:3]
        shelf, nxt = float(p['priceFrom']), p['price_next']
        out.append({'id': p['id'], 'name': p['name'], 'dest': p['destination'], 'where': ', '.join(x for x in [p['destination'], p['country']] if x),
                    'trip': p['trip_type'], 'days': p['days'], 'nights': p['nights'], 'ticks': ticks, 'months': p['departure_months'],
                    'next': p['next_departure'], 'img': art(p['image']),
                    # real numbers are used only to sort and filter, as the code does; the card shows ₹[PRICE]
                    'sortPrice': float(nxt) if nxt is not None else shelf, 'otherDates': nxt is not None and abs(shelf - float(nxt)) > 0.5})
    return out


def tabs(active):
    return ''.join(f'<a href="#" style="font-size: 12px; font-weight: 800; padding: 7px 11px; border-radius: 999px; white-space: nowrap; '
                   f'{"background: var(--pill); color: var(--pilltext)" if d == active else "color: var(--muted)"}">{d}</a>' for d in DIRECTORY)


def crumbs(items):
    sep = '<span aria-hidden="true" style="opacity: .6">/</span>'
    return ('<nav aria-label="Breadcrumb" class="sg-rise" style="display: flex; gap: 8px; font-size: 13px; color: rgba(255,255,255,.85); margin-bottom: 6px">'
            + sep.join(items) + '</nav>')


def with_crumbs(hero_html, cr):
    k = '<p class="sg-rise" style="font-size: 13px; font-weight: 700; letter-spacing: 0.16em'
    return hero_html.replace(k, cr + k, 1)


def radio_group(title, hole, extra=''):
    return (f'<div style="border-bottom: 1px solid var(--border); padding: 16px 20px; display: flex; flex-direction: column; gap: 9px"><p style="font-size: 14px; font-weight: 800">{title}</p>'
            f'<sc-for list="{{{{ {hole} }}}}" as="o"><button onClick="{{{{ o.pick }}}}" style="display: flex; align-items: center; gap: 10px; border: 0; background: none; color: var(--text); font-size: 14px; padding: 0; cursor: pointer; text-align: left; font-weight: {{{{ o.fw }}}}">'
            '<span style="width: 18px; height: 18px; border-radius: 50%; flex: none; border: 1.5px solid {{ o.bd }}; display: grid; place-items: center"><span style="width: 8px; height: 8px; border-radius: 50%; background: {{ o.dot }}"></span></span>'
            '<span style="flex: 1">{{ o.label }}</span><em style="font-style: normal; font-size: 12px; color: var(--muted)">{{ o.count }}</em></button></sc-for>'
            f'{extra}</div>')


# ---------------------------------------------------------------------------- PkgToday: the listing
def listing():
    f = CAT['facets']
    hero_html = with_crumbs(hero('destinations/bali-1600.webp', 'Tour packages', 'Journeys, <em style="color: #E9CF8E">already planned.</em>', 430,
                                 'Hotels, transfers and sightseeing arranged as one price. Choose a shelf, then a trip &mdash; every filter below is applied to what we actually sell.'),
                            crumbs(['<a href="#" style="color: inherit">Home</a>', '<span aria-current="page">Tour packages</span>']))
    sel = lambda lab, hole, ic: (f'<label style="display: flex; flex-direction: column; gap: 6px; min-width: 0"><span style="font-size: 12px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--muted)">{lab}</span>'
                                 f'<span style="display: flex; align-items: center; gap: 8px; border: 1px solid var(--fieldbd); border-radius: 12px; padding: 13px 14px; background: var(--surface)"><span style="color: var(--link); display: flex">{svg(ic, 16)}</span>'
                                 f'<input value="{{{{ {hole} }}}}" readonly style="font-size: 15px; font-weight: 600; min-width: 0; flex: 1"><span style="color: var(--muted); display: flex">{svg("chevD", 16)}</span></span></label>')
    search = f'''<section style="max-width: 1240px; margin: -110px auto 0; padding: 0 24px; position: relative; z-index: 2">
    <div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 22px; box-shadow: 0 24px 60px rgba(0,0,0,0.22); overflow: hidden; animation-delay: .15s">
      <nav aria-label="Travel services" style="display: flex; flex-wrap: wrap; gap: 2px; padding: 10px 16px; border-bottom: 1px solid var(--border); background: var(--field)">{tabs("Holiday Packages")}</nav>
      <button onClick="{H('stripToggle')}" aria-label="Your search — tap to change" style="width: 100%; display: flex; align-items: center; gap: 16px; padding: 18px 28px; border: 0; background: none; color: var(--text); cursor: pointer; text-align: left">
        <span style="color: var(--link); display: flex">{svg("search", 20)}</span>
        <span style="flex: 1"><b style="display: block; font-size: 18px">{H('stripMain')}</b><span style="font-size: 14px; color: var(--muted)">{H('stripSub')}</span></span>
        <span style="display: flex; align-items: center; gap: 6px; font-size: 14px; font-weight: 800; color: var(--link)">Edit<span style="display: flex; transform: rotate({H('stripRot')}deg)">{svg("chevD", 16)}</span></span></button>
      <div style="display: {H('bodyShow')}; flex-direction: column; gap: 14px; padding: 0 28px 24px">
        <div style="display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px">{sel("Destination", "cDest", "pin")}{sel("Travel month", "cMonth", "calendar")}{sel("Package category", "cCat", "compass")}</div>
        <div style="display: flex; justify-content: flex-end">{btn("Search Packages", "search", big=True, click="go")}</div>
      </div>
    </div>
  </section>'''
    tiles = ('<section style="max-width: 1240px; margin: 26px auto 0; padding: 0 24px"><div role="group" aria-label="Package categories" style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px">'
             '<sc-for list="{{ tiles }}" as="t"><button onClick="{{ t.pick }}" class="sg-surf sg-lift" style="display: flex; align-items: center; gap: 14px; padding: 18px 20px; border-radius: 18px; border: 1.5px solid {{ t.bd }}; background: {{ t.bg }}; color: var(--text); cursor: {{ t.cur }}; opacity: {{ t.op }}; text-align: left">'
             '<span style="width: 44px; height: 44px; border-radius: 12px; background: var(--chip); color: var(--link); display: grid; place-items: center; flex: none; font-size: 0">'
             f'<span style="display: {H("t.i0")}">{svg("pin", 20)}</span><span style="display: {H("t.i1")}">{svg("star", 20)}</span><span style="display: {H("t.i2")}">{svg("globe", 20)}</span></span>'
             '<span style="flex: 1; min-width: 0"><b style="display: block; font-size: 17px">{{ t.label }}</b><span style="font-size: 13px; color: var(--muted)">{{ t.line }}</span></span>'
             '<span style="font-size: 12px; font-weight: 800; white-space: nowrap; padding: 4px 10px; border-radius: 999px; background: var(--field); color: {{ t.cfg }}">{{ t.count }}</span></button></sc-for></div></section>')
    budget = ('<div style="padding: 16px 20px; display: flex; flex-direction: column; gap: 10px"><p style="font-size: 14px; font-weight: 800">Budget</p>'
              '<div style="height: 6px; border-radius: 3px; background: var(--accent); position: relative; margin: 8px 4px"><span style="position: absolute; right: -9px; top: -6px; width: 18px; height: 18px; border-radius: 50%; background: var(--surface); border: 2px solid var(--accent)"></span></div>'
              '<p style="font-size: 13px">Up to <b>₹[MAX]</b> per person</p><p style="display: flex; justify-content: space-between; font-size: 12px; color: var(--muted)"><span>₹[MIN]</span><span>₹[MAX]</span></p></div>')
    rail = (f'<aside aria-label="Filters" style="position: sticky; top: 20px"><div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden; animation-delay: .25s">'
            f'<div style="padding: 16px 20px; border-bottom: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between"><p style="font-size: 18px; font-weight: 800; display: flex; gap: 8px; align-items: center"><span style="color: var(--link)">{svg("sliders", 18)}</span>Filters</p>'
            '<button onClick="{{ clear }}" style="display: {{ clearShow }}; border: 0; background: none; font-size: 13px; font-weight: 800; color: var(--link); cursor: pointer; padding: 0">Clear all</button></div>'
            '<div style="display: {{ destShow }}">' + radio_group('Destination', 'gDest') + '</div>'
            + radio_group('Travel month', 'gMonth')
            + '<div style="display: {{ durShow }}">' + radio_group('Duration', 'gDur') + '</div>' + budget + '</div></aside>')
    sorter = ('<div style="position: relative; display: flex; align-items: center; gap: 10px"><span style="font-size: 13px; color: var(--muted)">Sort</span>'
              '<button onClick="{{ sortToggle }}" style="display: flex; align-items: center; justify-content: space-between; gap: 12px; min-width: 230px; border: 1px solid var(--fieldbd); border-radius: 12px; padding: 11px 14px; background: var(--surface); color: var(--text); font-size: 14px; font-weight: 700; cursor: pointer">{{ sortName }}'
              f'<span style="color: var(--muted); display: flex">{svg("chevD", 16)}</span></button>'
              '<div style="display: {{ sortShow }}; position: absolute; right: 0; top: calc(100% + 6px); z-index: 6; min-width: 230px; background: var(--surface); border: 1px solid var(--border); border-radius: 14px; box-shadow: 0 18px 40px rgba(0,0,0,.18); padding: 6px; flex-direction: column">'
              '<sc-for list="{{ sorts }}" as="s"><button onClick="{{ s.pick }}" style="text-align: left; border: 0; border-radius: 10px; padding: 10px 12px; background: {{ s.bg }}; color: var(--text); font-size: 14px; font-weight: {{ s.fw }}; cursor: pointer">{{ s.label }}</button></sc-for></div></div>')
    offers = ('<div style="display: flex; align-items: center; gap: 12px; padding: 12px 16px; border-radius: 16px; background: var(--band); color: var(--bandtext)">'
              f'<span style="font-size: 12px; font-weight: 800; letter-spacing: .12em; text-transform: uppercase; color: #E9CF8E; display: flex; gap: 6px; align-items: center">{svg("tag", 15)}Offers</span>'
              + ''.join(f'<span style="padding: 7px 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px"><b style="color: #E9CF8E">{c["code"]}</b> · {c["title"]}</span>' for c in CAT['coupons'])
              + '</div>')
    card = ('<sc-for list="{{ cards }}" as="c"><article class="sg-surf sg-lift" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden; display: flex; flex-direction: column">'
            '<div style="position: relative; height: 170px"><img src="{{ c.img }}" alt="" style="width: 100%; height: 100%; object-fit: cover; display: block">'
            '<span style="position: absolute; left: 12px; top: 12px; padding: 5px 10px; border-radius: 999px; background: rgba(7,17,31,.62); color: #FFFFFF; font-size: 12px; font-weight: 800">{{ c.tag }}</span>'
            f'<span aria-label="Save" style="position: absolute; right: 12px; top: 12px; width: 34px; height: 34px; border-radius: 50%; background: rgba(255,255,255,.92); color: #0B1D35; display: grid; place-items: center">{svg("heart", 16)}</span></div>'
            '<div style="padding: 16px 18px 18px; display: flex; flex-direction: column; gap: 8px; flex: 1">'
            '<h3 style="font-size: 18px; font-weight: 800; line-height: 1.2">{{ c.name }}</h3>'
            f'<p style="display: flex; gap: 6px; align-items: center; font-size: 13px; color: var(--muted)"><span style="color: var(--link); display: flex">{svg("pin", 13)}</span>{H("c.where")}</p>'
            '<p style="font-size: 13px; font-weight: 700">{{ c.days }}</p>'
            '<ul style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px">'
            + ''.join(f'<li style="display: {H(f"c.d{n}")}; gap: 6px; align-items: center; font-size: 13px; color: var(--muted)"><span style="color: var(--good); display: flex">{svg("check", 13, 3)}</span>{H(f"c.k{n}")}</li>' for n in range(3)) + '</ul>'
            '<div style="display: flex; justify-content: space-between; align-items: flex-end; gap: 10px; margin-top: auto; padding-top: 10px; border-top: 1px solid var(--border)">'
            '<div><p style="font-size: 20px; font-weight: 800">₹[PRICE] <small style="font-size: 12px; font-weight: 600; color: var(--muted)">per person</small></p><p style="display: {{ c.fromShow }}; font-size: 12px; color: var(--muted)">from ₹[PRICE] on other dates</p></div>'
            '<span style="display: flex; gap: 6px; align-items: center; font-size: 12px; font-weight: 800; padding: 5px 10px; border-radius: 999px; background: {{ c.nbg }}; color: {{ c.nfg }}; white-space: nowrap">{{ c.next }}</span></div>'
            f'<a href="#" style="display: inline-flex; align-items: center; justify-content: center; gap: 8px; border-radius: 12px; padding: 12px 16px; background: var(--accent); color: var(--onaccent); font-size: 14px; font-weight: 800">View details{svg("arrowR", 15)}</a>'
            '</div></article></sc-for>')
    empty = ('<div class="sg-surf" style="display: {{ emptyShow }}; background: var(--surface); border: 1px dashed var(--fieldbd); border-radius: 18px; padding: 30px; flex-direction: column; gap: 8px; align-items: flex-start">'
             '<b style="font-size: 17px">{{ emptyTitle }}</b><span style="font-size: 14px; color: var(--muted)">Every filter here is applied to what we really sell, so a combination can come back empty. Widen one and the list fills again.</span>'
             + btn('Clear the filters', None, 'ghost', click='clear') + '</div>')
    results = ('<div style="display: flex; align-items: center; justify-content: space-between; gap: 16px"><p style="font-size: 15px; font-weight: 800">{{ countText }}</p>' + sorter + '</div>'
                + offers + '<div style="display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px">' + card + '</div>' + empty)
    body = '<div style="position: relative">' + hero_html + search + tiles + main(results, rail, '290px 1fr').replace(
        '<div style="display: flex; flex-direction: column; gap: 20px; min-width: 0">' + results + '</div>\n    ' + rail,
        rail + '\n    <div style="display: flex; flex-direction: column; gap: 20px; min-width: 0">' + results + '</div>') + '</div>'
    logic = f"""
    const ROWS = {json.dumps(pkg_rows(), ensure_ascii=False)};
    const A = '../../../frontend/assets/';
    const TRIPS = [['domestic', 'Domestic', 'Trips inside India — beaches, hills and cities.'], ['pilgrimage', 'Pilgrimage', 'Temple towns and holy circuits, planned end to end.'], ['international', 'International', 'Visas, flights and hotels, arranged as one trip.']];
    const SORTS = [['Price: low to high', (a, b) => a.sortPrice - b.sortPrice], ['Price: high to low', (a, b) => b.sortPrice - a.sortPrice], ['Duration: shortest first', (a, b) => a.days - b.days], ['Duration: longest first', (a, b) => b.days - a.days], ['Departing soonest', (a, b) => (a.next || '9999').localeCompare(b.next || '9999')]];
    const BANDS = [['1-4', 'Up to 4 days', 1, 4], ['5-7', '5 to 7 days', 5, 7], ['8-99', '8 days or more', 8, 99]];
    const MONTH = m => new Date(m + '-01T00:00:00').toLocaleDateString('en-IN', {{ month: 'long', year: 'numeric' }});
    const SHORT = d => new Date(d + 'T00:00:00').toLocaleDateString('en-IN', {{ day: 'numeric', month: 'short' }});
    const trip = S.trip || '', dest = S.dest || '', month = S.month || '', dur = S.dur || '', so = S.so || 0;
    const shelfRows = ROWS.filter(r => !trip || r.trip === trip);
    const count = (rows, key) => {{ const m = {{}}; rows.forEach(r => [].concat(key(r)).forEach(v => {{ m[v] = (m[v] || 0) + 1; }})); return m; }};
    const dests = count(shelfRows, r => r.dest), months = count(shelfRows, r => r.months);
    const bands = BANDS.map(([v, l, a, b]) => [v, l, shelfRows.filter(r => r.days >= a && r.days <= b).length]).filter(b => b[2] > 0);
    const radio = (cur, key, rows, all) => [{{ v: '', label: all, count: '' }}].concat(rows).map(o => ({{ label: o.label, count: o.count, fw: cur === o.v ? 800 : 500,
      bd: cur === o.v ? th.accent : th.fieldbd, dot: cur === o.v ? th.accent : 'transparent', pick: () => this.setState({{ [key]: o.v }}) }}));
    let rows = shelfRows.filter(r => (!dest || r.dest === dest) && (!month || r.months.indexOf(month) > -1));
    if (dur) {{ const b = BANDS.find(x => x[0] === dur); rows = rows.filter(r => r.days >= b[2] && r.days <= b[3]); }}
    rows = rows.slice().sort(SORTS[so][1]);
    const shelf = trip ? TRIPS.find(t => t[0] === trip)[1] : '';
    const named = [dest && 'destination ' + dest, month && MONTH(month), dur && BANDS.find(x => x[0] === dur)[1].toLowerCase()].filter(Boolean);
    const open = !!S.open;
    const allCount = count(ROWS, r => r.trip);
    return Object.assign(base, {{
      stripMain: [trip && shelf, dest].filter(Boolean).join(' · ') || 'All destinations', stripSub: month ? MONTH(month) : 'Any month',
      stripRot: open ? 180 : 0, bodyShow: open ? 'flex' : 'none', stripToggle: () => this.setState({{ open: !open }}),
      cDest: dest || 'All destinations', cMonth: month ? MONTH(month) : 'Any month', cCat: shelf || 'All categories',
      go: () => this.setState({{ open: false }}),
      tiles: TRIPS.map(([k, l, line], i) => {{ const n = allCount[k] || 0, on = trip === k;
        return {{ label: l, line, count: n ? n + ' package' + (n === 1 ? '' : 's') : 'None on sale yet', cfg: n ? th.text : th.muted,
          bd: on ? th.accent : th.border, bg: on ? th.chip : th.surface, cur: n ? 'pointer' : 'not-allowed', op: n ? 1 : 0.55,
          i0: i === 0 ? 'flex' : 'none', i1: i === 1 ? 'flex' : 'none', i2: i === 2 ? 'flex' : 'none',
          pick: () => {{ if (n) this.setState({{ trip: on ? '' : k, dest: '', month: '', dur: '' }}); }} }}; }}),
      destShow: Object.keys(dests).length > 1 ? 'block' : 'none', durShow: bands.length > 1 ? 'block' : 'none',
      gDest: radio(dest, 'dest', Object.keys(dests).sort().map(d => ({{ v: d, label: d, count: dests[d] }})), 'All destinations'),
      gMonth: radio(month, 'month', Object.keys(months).sort().map(m => ({{ v: m, label: MONTH(m), count: months[m] }})), 'Any month'),
      gDur: radio(dur, 'dur', bands.map(([v, l, n]) => ({{ v, label: l, count: n }})), 'Any length'),
      clearShow: dest || month || dur ? 'block' : 'none', clear: () => this.setState({{ dest: '', month: '', dur: '' }}),
      sortName: SORTS[so][0], sortShow: S.sortOpen ? 'flex' : 'none', sortToggle: () => this.setState({{ sortOpen: !S.sortOpen }}),
      sorts: SORTS.map(([l], k) => ({{ label: l, bg: so === k ? th.chip : 'transparent', fw: so === k ? 800 : 600, pick: () => this.setState({{ so: k, sortOpen: false }}) }})),
      countText: rows.length ? rows.length + ' ' + (shelf ? shelf.toLowerCase() + ' ' : '') + 'package' + (rows.length === 1 ? '' : 's') : 'No packages match',
      emptyShow: rows.length ? 'none' : 'flex', emptyTitle: 'Nothing on this shelf matches' + (named.length ? ' ' + named.join(', ') : '') + '.',
      cards: rows.map(r => ({{ name: r.name, where: r.where, img: A + r.img, tag: r.trip.replace(/^\\w/, c => c.toUpperCase()),
        days: r.days + ' Days' + (r.nights != null ? ' / ' + r.nights + ' Nights' : ''), k0: r.ticks[0] || '', k1: r.ticks[1] || '', k2: r.ticks[2] || '', d0: r.ticks[0] ? 'flex' : 'none', d1: r.ticks[1] ? 'flex' : 'none', d2: r.ticks[2] ? 'flex' : 'none',
        fromShow: r.otherDates ? 'block' : 'none', next: r.next ? 'Next ' + SHORT(r.next) : 'Dates on request',
        nbg: r.next ? th.goodbg : th.warnbg, nfg: r.next ? th.good : th.warn }}))
    }});
"""
    return page('Holiday Packages today 1 · as in the code: list (try the shelves, the filters, Sort and Edit on the search strip)', body, logic)


# ---------------------------------------------------------------------------- PkgTodayDetails: Dubai
def long_date(iso):
    d = date.fromisoformat(iso)
    return f'{d.day} {d.strftime("%b")} {d.year}'


def sec(title, inner, sub=''):
    s = f'<p style="font-size: 14px; color: var(--muted); margin-top: 4px">{sub}</p>' if sub else ''
    return (f'<section style="display: flex; flex-direction: column; gap: 14px"><div><h2 style="{SERIF}; font-size: 34px; font-weight: 600; line-height: 1">{title}</h2>{s}</div>{inner}</section>')


def boxc(inner, pad='20px 22px'):
    return f'<div class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: {pad}">{inner}</div>'


def details():
    p = CAT['detail']
    dep_up = [d for d in p['departures'] if d['date'] >= TODAY]
    nights = p['nights']
    hero_html = with_crumbs(hero('destinations/dubai-1600.webp', f'{svg("pin", 15)} {p["destination"]}', p['name'], 470, p['blurb']),
                            crumbs(['<a href="#" style="color: inherit">Home</a>', '<a href="#" style="color: inherit">Tour packages</a>', '<a href="#" style="color: inherit">International package</a>', f'<span aria-current="page">{p["name"]}</span>']))
    chipw = lambda ic, t: f'<span style="display: inline-flex; gap: 6px; align-items: center; padding: 7px 12px; border-radius: 999px; background: rgba(255,255,255,.14); border: 1px solid rgba(255,255,255,.28); color: #FFFFFF; font-size: 13px; font-weight: 700">{svg(ic, 14)}{t}</span>'
    meta = f'<div class="sg-rise" style="display: flex; gap: 8px; flex-wrap: wrap; animation-delay: .2s">{chipw("calendar", f"{p["days"]} Days / {nights} Nights")}{chipw("plane", "Next departure " + long_date(p["next_departure"]))}</div>'
    cta = (f'<div class="sg-rise" style="display: flex; align-items: center; gap: 18px; margin-top: 8px; animation-delay: .25s"><div style="color: #FFFFFF"><p style="font-size: 12px; font-weight: 700; letter-spacing: .1em; text-transform: uppercase; color: #E9CF8E">Starting from</p>'
           f'<p style="font-size: 30px; font-weight: 800; line-height: 1.1">₹[PRICE] <small style="font-size: 13px; font-weight: 600; opacity: .85">per person</small></p></div>{btn("Book now", "arrowR", big=True)}</div>')
    anchor = f'<p class="sg-rise" style="font-size: 16px; color: rgba(255,255,255,0.9)'
    hero_html = hero_html.replace(anchor, meta + anchor, 1)
    hero_html = hero_html.replace('</p>\n    </div>\n  </section>', '</p>' + cta + '\n    </div>\n  </section>', 1)
    back = f'<div style="max-width: 1240px; margin: 18px auto 0; padding: 0 24px"><a href="#" style="display: inline-flex; gap: 8px; align-items: center; font-size: 14px; font-weight: 800; color: var(--link)">{svg("arrowL", 16)}Back to tour packages</a></div>'
    facts = [('Destination', p['destination']), ('Duration', f'{p["days"]} Days / {nights} Nights'), ('Package type', 'International package'), ('Departures listed', str(len(p['departures'])))]
    overview = sec('Overview', '<div style="display: grid; grid-template-columns: 1fr 300px; gap: 16px; align-items: start">'
                   + boxc(f'<p style="font-size: 15px; line-height: 1.7">{p["description"]}</p>')
                   + boxc('<p style="font-size: 14px; font-weight: 800; margin-bottom: 10px">At a glance</p><dl style="margin: 0; display: flex; flex-direction: column; gap: 10px">'
                          + ''.join(f'<div style="display: flex; justify-content: space-between; gap: 10px; font-size: 14px"><dt style="color: var(--muted)">{a}</dt><dd style="margin: 0; font-weight: 800; text-align: right">{b}</dd></div>' for a, b in facts) + '</dl>') + '</div>')
    only = lambda t: f'<span style="font-size: 11px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; padding: 4px 10px; border-radius: 999px; background: var(--warnbg); color: var(--warn)">{t}</span>'
    cond = (f'<section style="border: 1.5px dashed var(--fieldbd); border-radius: 20px; padding: 20px; display: flex; flex-direction: column; gap: 18px">'
            f'<div style="display: flex; gap: 10px; align-items: center; flex-wrap: wrap">{only("Drawn only when the package has them")}<span style="font-size: 13px; color: var(--muted)">Dubai has none today, so its page skips these. Placeholder content.</span></div>'
            + sec('Highlights', boxc('<ul style="list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px">' + ''.join(
                f'<li style="display: flex; gap: 10px; align-items: center; font-size: 14px; font-weight: 700"><span style="width: 36px; height: 36px; border-radius: 10px; background: var(--chip); color: var(--link); display: grid; place-items: center">{svg("star", 18)}</span>[HIGHLIGHT]</li>' for _ in range(3)) + '</ul>'))
            + sec('Day-wise itinerary', '<ol style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px">' + ''.join(
                f'<li style="display: grid; grid-template-columns: 64px 1fr; gap: 12px; align-items: start"><div style="text-align: center; padding: 8px 0; border-radius: 12px; background: var(--chip); color: var(--link)"><span style="font-size: 11px; font-weight: 800; text-transform: uppercase">Day</span><b style="display: block; font-size: 22px">{n}</b></div>'
                + boxc(f'<p style="display: flex; justify-content: space-between; gap: 10px"><b style="font-size: 16px">[DAY TITLE]</b><span style="font-size: 13px; color: var(--muted); display: flex; gap: 6px; align-items: center">{svg("pin", 13)}[LOCATION]</span></p><p style="font-size: 14px; color: var(--muted); margin-top: 6px">[DESCRIPTION]</p><p style="font-size: 13px; margin-top: 6px; display: flex; gap: 6px; align-items: center">{svg("coffee", 13)}[MEALS]</p>', '14px 18px') + '</li>' for n in (1, 2)) + '</ol>',
                '[N] days planned out, in order.')
            + sec('Hotels included', '<div style="display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px">' + ''.join(boxc(f'<p style="display: flex; gap: 10px; align-items: center"><span style="color: var(--link)">{svg("bed", 18)}</span><b>[HOTEL NAME]</b></p><p style="font-size: 13px; color: var(--muted); margin-top: 4px">[CITY] · [N] nights</p>') for _ in range(2)) + '</div>', '[N] properties, [N] nights in total.')
            + sec('Not included', boxc(f'<p style="display: flex; gap: 8px; align-items: center; font-size: 14px"><span style="color: var(--muted)">{svg("minus", 15)}</span>[EXCLUSION]</p>'))
            + sec(f'Top {p["destination"]} tour packages', boxc('<p style="font-size: 14px; color: var(--muted)">The same cards as the listing, for the other trips to this destination, with "View all".</p>'), f'[N] more trips to {p["destination"]}, from the same catalogue.')
            + '</section>')
    incl = sec("What's included", boxc('<ul style="list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px">' + ''.join(
        f'<li style="display: flex; gap: 8px; align-items: center; font-size: 14px"><span style="color: var(--good); display: flex">{svg("check", 15, 3)}</span>{i}</li>' for i in p['inclusions']) + '</ul>'))
    dates = sec('Departure dates', '<div role="list" style="display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px">' + ''.join(
        f'<button role="listitem" class="sg-surf sg-lift" style="text-align: left; border: 1px solid var(--border); border-radius: 14px; padding: 14px; background: var(--surface); color: var(--text); cursor: pointer; display: flex; flex-direction: column; gap: 4px">'
        f'<b style="font-size: 15px">{long_date(d["date"])}</b><span style="font-size: 16px; font-weight: 800">₹[PRICE] <small style="font-size: 12px; color: var(--muted); font-weight: 600">per person</small></span>'
        f'<span style="font-size: 12px; font-weight: 800; color: {"var(--warn)" if d["seats_left"] <= 4 else "var(--good)"}">{d["seats_left"]} seats left</span></button>' for d in p['departures']) + '</div>',
        'Group departures currently on sale. Seats shown are what is left.')
    pol = lambda ic, t, x: boxc(f'<p style="display: flex; gap: 8px; align-items: center; font-size: 16px; font-weight: 800"><span style="color: var(--link)">{svg(ic, 17)}</span>{t}</p><p style="font-size: 14px; color: var(--muted); margin-top: 6px">{x}</p>')
    policies = sec('Policies', '<div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px">'
                   + pol('edit', 'Cancellation', p['cancellation_policy'])
                   + pol('card', 'Payment', 'The full amount is paid at the time of booking, through the secure gateway. Your seats are held only once payment succeeds.')
                   + pol('file', 'Passports', 'Every traveller on an international package needs a passport valid for at least six months beyond the return date. The booking form asks for those details and checks the expiry before it will continue.') + '</div>')
    folio = (f'<aside aria-label="Book this trip" style="position: sticky; top: 20px"><div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 20px; display: flex; flex-direction: column; gap: 14px; animation-delay: .3s">'
             f'<p style="{EYEBROW}">Your trip</p><div><p style="font-size: 13px; color: var(--muted)">Next departure from</p><p style="font-size: 28px; font-weight: 800; line-height: 1.1">₹[PRICE]</p><p style="font-size: 13px; color: var(--muted)">per person</p></div>'
             '<dl style="margin: 0; display: flex; flex-direction: column; gap: 9px; padding-top: 12px; border-top: 1px solid var(--border)">'
             + ''.join(f'<div style="display: flex; justify-content: space-between; gap: 10px; font-size: 14px"><dt style="color: var(--muted)">{a}</dt><dd style="margin: 0; font-weight: 800">{b}</dd></div>'
                       for a, b in [('Duration', f'{p["days"]} days · {nights} nights'), ('Destination', p['destination']), ('Next departure', long_date(p['next_departure'])), ('Scheduled dates', str(len(dep_up)))])
             + '</dl>' + btn('Book now', 'arrowR', big=True, extra='width: 100%')
             + '<p style="font-size: 12px; color: var(--muted)">You choose the departure and travellers on the next step. Nothing is charged until payment.</p></div></aside>')
    left = overview + incl + dates + policies + cond
    body = (hero_html + back + f'<main style="max-width: 1240px; margin: 22px auto 0; padding: 0 24px; display: grid; grid-template-columns: 1fr 320px; gap: 26px; align-items: start">'
            f'<div style="display: flex; flex-direction: column; gap: 30px; min-width: 0">{left}</div>{folio}</main>')
    return page('Holiday Packages today 2 · as in the code: package details (Dubai)', body)


# ---------------------------------------------------------------------------- the booking layer (booking-flow.js)
def bk_steps(cur):
    out = []
    for i, lab in enumerate(STEPS):
        if i:
            out.append(f'<li aria-hidden="true" style="flex: 1; min-width: 14px; height: 2px; border-radius: 2px; background: {"var(--accent)" if i <= cur else "var(--border)"}"></li>')
        if i < cur:
            dot = f'<span style="width: 26px; height: 26px; border-radius: 50%; background: var(--accent); color: var(--onaccent); display: grid; place-items: center">{svg("check", 14, 3)}</span>'
            out.append(f'<li style="display: flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 700; white-space: nowrap">{dot}{lab}</li>')
        elif i == cur:
            dot = f'<span style="width: 26px; height: 26px; border-radius: 50%; border: 2px solid var(--accent); background: var(--chip); color: var(--link); display: grid; place-items: center; font-size: 12px; font-weight: 800; box-shadow: 0 0 0 5px var(--chip)">{i + 1}</span>'
            out.append(f'<li aria-current="step" style="display: flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 800; white-space: nowrap">{dot}{lab}</li>')
        else:
            dot = f'<span style="width: 26px; height: 26px; border-radius: 50%; border: 1.5px solid var(--fieldbd); color: var(--muted); display: grid; place-items: center; font-size: 12px; font-weight: 700">{i + 1}</span>'
            out.append(f'<li style="display: flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 600; color: var(--muted); white-space: nowrap">{dot}{lab}</li>')
    return f'<ol aria-label="Booking progress" style="list-style: none; margin: 0; padding: 0; display: flex; align-items: center; gap: 10px">{"".join(out)}</ol>'


def shell(cur, main_html, side_html, cta, show_total=True):
    """The booking layer: page head (Back to <previous step>, kicker, title), the display-only progress rail, main + side, footer."""
    prev = STEPS[cur - 1] if cur else 'tour packages'
    p = CAT['detail']
    hero_html = hero('destinations/dubai-1600.webp', f'{p["days"]} days', p['name'], 300, '', 120)
    head = (f'<div style="display: flex; align-items: center; gap: 18px; padding: 18px 28px"><a href="#" style="display: inline-flex; gap: 8px; align-items: center; padding: 10px 14px; border-radius: 12px; border: 1px solid var(--fieldbd); font-size: 14px; font-weight: 700">{svg("arrowL", 16)}Back to {prev}</a>'
            f'<span style="margin-left: auto; font-size: 13px; color: var(--muted)">Step {cur + 1} of {len(STEPS)} · <b style="color: var(--text)">{STEPS[cur]}</b></span></div>')
    top = f'''<section style="max-width: 1240px; margin: -96px auto 0; padding: 0 24px; position: relative; z-index: 2">
    <div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 22px; box-shadow: 0 24px 60px rgba(0,0,0,0.22); overflow: hidden; animation-delay: .15s">
      {head}<div style="border-top: 1px solid var(--border); background: var(--field); padding: 16px 28px">{bk_steps(cur)}</div>
    </div></section>'''
    tot = (f'<div style="text-align: right"><p style="font-size: 12px; color: var(--muted)">Total</p><p style="font-size: 24px; font-weight: 800; line-height: 1.1">{H("total")}</p></div>') if show_total else ''
    foot = f'''<div style="position: sticky; bottom: 0; z-index: 5; margin-top: 36px; background: var(--surface); border-top: 1px solid var(--border); box-shadow: 0 -14px 40px rgba(0,0,0,0.10)">
    <div style="max-width: 1240px; margin: 0 auto; padding: 16px 24px; display: flex; align-items: center; justify-content: flex-end; gap: 22px">{tot}{btn(cta, None, big=True)}</div></div>'''
    if side_html:
        body_html = f'<main style="max-width: 1240px; margin: 26px auto 0; padding: 0 24px; display: grid; grid-template-columns: 1fr 370px; gap: 26px; align-items: start"><div style="display: flex; flex-direction: column; gap: 20px; min-width: 0">{main_html}</div>{side_html}</main>'
    else:
        body_html = f'<main style="max-width: 900px; margin: 26px auto 0; padding: 0 24px; display: flex; flex-direction: column; gap: 20px">{main_html}</main>'
    return '<div style="position: relative">' + hero_html + top + body_html + foot + '</div>'


def step_head(title, sub=''):
    s = f'<p style="font-size: 15px; color: var(--muted); margin-top: 6px">{sub}</p>' if sub else ''
    return f'<div><h2 style="{SERIF}; font-size: 40px; font-weight: 600; line-height: 1">{title}</h2>{s}</div>'


def fare_side(coupon=True):
    """booking-flow.js sideHtml(): Fare summary, the lines, Total amount, the coupon control, the gateway note."""
    lines = ('<sc-for list="{{ lines }}" as="l"><div style="display: flex; justify-content: space-between; gap: 12px; font-size: 14px"><span style="color: var(--muted)">{{ l.label }}</span><b>{{ l.amt }}</b></div></sc-for>')
    cp = ''
    if coupon:
        cp = ('<div style="padding: 16px 20px; border-top: 1px solid var(--border); display: flex; flex-direction: column; gap: 10px">'
              '<div style="display: {{ cpOff }}; flex-direction: column; gap: 10px"><label style="font-size: 14px; font-weight: 800">Have a coupon?</label>'
              f'<div style="display: flex; gap: 8px"><span style="flex: 1; display: flex; align-items: center; border: 1px solid var(--fieldbd); border-radius: 12px; padding: 10px 12px; background: var(--field)"><input placeholder="Enter coupon code" readonly style="font-size: 14px"></span>{btn("Apply", None, "accent")}</div>'
              '<button onClick="{{ cpList }}" style="align-self: flex-start; border: 0; background: none; padding: 0; color: var(--link); font-size: 13px; font-weight: 800; cursor: pointer">View available coupons</button>'
              '<div style="display: {{ cpListShow }}; flex-direction: column; gap: 8px"><sc-for list="{{ coupons }}" as="c"><button onClick="{{ c.pick }}" style="text-align: left; border: 1.5px dashed var(--fieldbd); border-radius: 12px; padding: 10px 12px; background: var(--field); color: var(--text); cursor: pointer; font-size: 13px"><b style="color: var(--link)">{{ c.code }}</b><br><span style="color: var(--muted)">{{ c.title }}</span></button></sc-for></div></div>'
              '<div style="display: {{ cpOn }}; flex-direction: column; gap: 6px"><div style="display: flex; align-items: center; gap: 10px"><span style="font-size: 11px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; padding: 3px 8px; border-radius: 6px; background: var(--goodbg); color: var(--good)">Coupon</span><b>{{ cpCode }}</b>'
              '<button onClick="{{ cpRemove }}" style="margin-left: auto; border: 0; background: none; padding: 0; color: var(--link); font-size: 13px; font-weight: 800; cursor: pointer">Remove</button></div><p style="font-size: 13px; color: var(--muted)">{{ cpTitle }}</p></div></div>')
    return (f'<aside aria-label="Fare summary" style="position: sticky; top: 20px"><div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden; animation-delay: .3s">'
            f'<div style="padding: 18px 20px; border-bottom: 1px solid var(--border)"><p style="font-size: 18px; font-weight: 800">Fare summary</p></div>'
            f'<div style="padding: 16px 20px; display: flex; flex-direction: column; gap: 9px">{lines}</div>'
            f'<div style="padding: 16px 20px; background: var(--chip); display: flex; justify-content: space-between; align-items: center"><b style="font-size: 15px">Total amount</b><b style="font-size: 24px">{H("total")}</b></div>'
            f'{cp}<p style="padding: 0 20px 16px; font-size: 12px; color: var(--muted)">Paid securely at the next step. Nothing is charged until you approve it.</p></div></aside>')


def fare_js(addons_expr="S.ad || ['insurance']", coupon_start="S.cp === undefined ? '' : S.cp"):
    """packagePrice(): Dubai × pax, GST, Add-ons (when any); the server adds the discount line. Amounts are placeholders."""
    cps = json.dumps([[c['code'], c['title']] for c in CAT['coupons']], ensure_ascii=False)
    return f"""
    const pax = 2, ad = {addons_expr}, cp = {coupon_start};
    const lines = [{{ label: 'Dubai × ' + pax, amt: '₹[PRICE]' }}, {{ label: 'GST', amt: '₹[PRICE]' }}];
    if (ad.length) lines.push({{ label: 'Add-ons', amt: '₹[PRICE]' }});
    if (cp) lines.push({{ label: 'Discount (' + cp + ')', amt: '− ₹[PRICE]' }});
    const CPS = {cps};
    const fare = {{ lines, total: '₹[TOTAL]', cpOff: cp ? 'none' : 'flex', cpOn: cp ? 'flex' : 'none', cpCode: cp, cpTitle: (CPS.find(c => c[0] === cp) || ['', ''])[1],
      cpListShow: S.cpl ? 'flex' : 'none', cpList: () => this.setState({{ cpl: !S.cpl }}), cpRemove: () => this.setState({{ cp: '' }}),
      coupons: CPS.map(([code, title]) => ({{ code, title, pick: () => this.setState({{ cp: code, cpl: false }}) }})) }};
"""


def departure():
    deps = [d for d in CAT['departures'] if d['date'] >= TODAY]
    from datetime import date as _d
    fmt = lambda iso: _d.fromisoformat(iso).strftime('%a, %d %b %Y')
    cards = ('<sc-for list="{{ deps }}" as="d"><button onClick="{{ d.pick }}" class="sg-surf" style="display: flex; align-items: center; gap: 14px; text-align: left; border: 1.5px solid {{ d.bd }}; border-radius: 16px; padding: 16px 18px; background: {{ d.bg }}; color: var(--text); cursor: pointer">'
             '<span style="width: 20px; height: 20px; border-radius: 50%; border: 2px solid {{ d.bd }}; display: grid; place-items: center; flex: none"><span style="width: 10px; height: 10px; border-radius: 50%; background: {{ d.dot }}"></span></span>'
             '<span style="flex: 1"><b style="font-size: 16px">{{ d.when }}</b><br><span style="font-size: 13px; color: var(--muted)">5 days · Dubai</span>'
             '<span style="display: {{ d.scarce }}; font-size: 12px; font-weight: 800; color: var(--warn)">Only {{ d.left }} places left</span></span>'
             '<span style="text-align: right"><b style="font-size: 18px">₹[PRICE]</b><br><span style="font-size: 12px; color: var(--muted)">per person</span></span></button></sc-for>')
    trav = (f'<label style="display: flex; flex-direction: column; gap: 6px; max-width: 220px"><span style="font-size: 12px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--muted)">Travellers <span style="color: #C0392B">*</span></span>'
            f'<span style="display: flex; align-items: center; gap: 8px; border: 1px solid var(--fieldbd); border-radius: 12px; padding: 12px 14px; background: var(--surface)"><span style="color: var(--link); display: flex">{svg("users", 16)}</span><input value="2" readonly style="font-size: 15px; font-weight: 600; flex: 1; min-width: 0"><span style="color: var(--muted); display: flex">{svg("chevD", 16)}</span></span></label>')
    main_html = (step_head('When would you like to travel?', 'Group departures leave on Saturdays.')
                 + f'<div style="display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px">{cards}</div>' + trav)
    logic = fare_js("[]") + f"""
    const DEPS = {json.dumps([[fmt(d['date']), d['seatsLeft']] for d in deps])};
    const pick = S.dep === undefined ? 0 : S.dep;
    return Object.assign(base, fare, {{ deps: DEPS.map(([when, left], i) => ({{ when, left, scarce: left <= 5 ? 'block' : 'none',
      bd: pick === i ? th.accent : th.border, bg: pick === i ? th.chip : th.surface, dot: pick === i ? th.accent : 'transparent', pick: () => this.setState({{ dep: i }}) }})) }});
"""
    return page('Holiday Packages today 3 · as in the code: booking, Departure (pick a date, try a coupon)', shell(0, main_html, fare_side(), 'Continue'), logic)


def fieldx(label, value='', req=False, ph='', select=False, hint='', span=1):
    star = ' <span style="color: #C0392B">*</span>' if req else ''
    tail = f'<span style="color: var(--muted); display: flex">{svg("chevD", 16)}</span>' if select else ''
    h = f'<span style="font-size: 12px; color: var(--muted)">{hint}</span>' if hint else ''
    return (f'<label style="grid-column: span {span}; display: flex; flex-direction: column; gap: 6px; min-width: 0"><span style="font-size: 12px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--muted)">{label}{star}</span>'
            f'<span style="display: flex; align-items: center; gap: 8px; border: 1px solid var(--fieldbd); border-radius: 12px; padding: 12px 14px; background: var(--surface)"><input value="{value}" placeholder="{ph}" readonly style="font-size: 15px; font-weight: 600; min-width: 0; flex: 1">{tail}</span>{h}</label>')


def travellers():
    grid = lambda *f: f'<div style="display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px">{"".join(f)}</div>'
    primary = grid(fieldx('First name', '', True, hint='Enter as mentioned on your passport'), fieldx('Middle name'), fieldx('Last name', '', True),
                   fieldx('Gender', '', True, 'Select', True), fieldx('Country code', '+91 India', select=True), fieldx('Mobile number'), fieldx('Email', span=3))
    passport = (f'<div style="display: flex; gap: 14px; align-items: center; padding: 14px 16px; border: 1.5px dashed var(--fieldbd); border-radius: 14px; background: var(--field)">'
                f'{btn("Upload Passport", "upload", "ghost")}<span style="font-size: 13px; color: var(--muted)">Upload a clear passport image to automatically fill your details.</span></div>'
                + grid(fieldx('Passport number', ph='e.g. M1234567'), fieldx('Passport expiry', ph='dd-mm-yyyy'), fieldx('Issuing country', 'India', select=True),
                       fieldx('Nationality', 'India', select=True), fieldx('Date of birth', ph='dd-mm-yyyy'), fieldx('Title', '', ph='Select', select=True)))
    other = (f'<div style="border: 1px solid var(--border); border-radius: 14px; overflow: hidden"><p style="padding: 10px 16px; background: var(--field); font-size: 12px; font-weight: 800; letter-spacing: .1em; color: var(--muted)">OTHER DETAILS</p>'
             f'<button onClick="{H("ppToggle")}" style="width: 100%; display: flex; align-items: center; gap: 10px; padding: 14px 16px; border: 0; background: none; color: var(--text); cursor: pointer; text-align: left">'
             f'<b style="width: 22px; height: 22px; border-radius: 6px; background: var(--chip); color: var(--link); display: grid; place-items: center">{H("ppSign")}</b><b style="font-size: 15px">Passport details</b><span style="font-size: 13px; color: var(--muted)">Required for international travel</span></button>'
             f'<div style="display: {H("ppShow")}; flex-direction: column; gap: 14px; padding: 0 16px 16px">{passport}</div></div>')
    head = lambda n, kind, open_hole, status, rem='': (f'<button onClick="{H(open_hole + "Toggle")}" style="width: 100%; display: flex; align-items: center; gap: 12px; padding: 16px 20px; border: 0; background: none; color: var(--text); cursor: pointer; text-align: left">'
                                                       f'<span style="display: flex; transform: rotate({H(open_hole + "Rot")}deg); color: var(--muted)">{svg("chevD", 18)}</span><b style="font-size: 17px">Traveller {n}</b>{chip(kind)}'
                                                       f'<span style="margin-left: auto; font-size: 13px; font-weight: 700; color: var(--warn)">{status}</span>{rem}</button>')
    t1 = (f'<section class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden">{head(1, "Adult", "t1", "Details required")}'
          f'<div style="display: {H("t1Show")}; flex-direction: column; gap: 16px; padding: 0 20px 20px"><p style="font-size: 13px; font-weight: 700; color: var(--muted)">Contact details for the whole booking</p>'
          f'<div style="display: flex; gap: 10px; align-items: center; padding: 12px 14px; border-radius: 12px; background: var(--field); font-size: 13px; color: var(--muted)">{svg("user", 16)}Sign in to pick from your saved travellers.</div>'
          f'{primary}{other}</div></section>')
    t2 = (f'<section class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden">{head(2, "Adult", "t2", "Details required", "<span style=&quot;font-size: 13px; font-weight: 800; color: var(--link)&quot;>Remove</span>".replace("&quot;", chr(39)))}'
          f'<div style="display: {H("t2Show")}; flex-direction: column; gap: 16px; padding: 0 20px 20px">{grid(fieldx("First name", "", True, hint="Enter as mentioned on your passport"), fieldx("Middle name"), fieldx("Last name", "", True), fieldx("Gender", "", True, "Select", True))}</div></section>')
    adds = '<div style="display: flex; gap: 10px">' + ''.join(btn(t, None, 'ghost') for t in ['+ Add Adult', '+ Add Child', '+ Add Infant']) + '</div>'
    save = (f'<button onClick="{H("saveT")}" style="display: flex; gap: 12px; align-items: flex-start; border: 0; background: none; color: var(--text); text-align: left; cursor: pointer; padding: 0">'
            f'<span style="width: 20px; height: 20px; border-radius: 6px; flex: none; border: 1.5px solid {H("svBd")}; background: {H("svBg")}; color: {H("svTk")}; display: grid; place-items: center">{svg("check", 13, 3)}</span>'
            '<span><b style="font-size: 14px">Add these travellers to My Traveller List</b><br><span style="font-size: 13px; color: var(--muted)">You won\'t have to fill traveller info on your next visit.</span></span></button>')
    main_html = (step_head('Who is travelling?', 'Please enter the traveller details as per the travel document.')
                 + note('This is an international itinerary, so passport details are required and must be valid for at least six months from the travel date.', 'chip', 'info')
                 + t1 + t2 + adds + save)
    logic = fare_js("[]") + """
    const o1 = S.t1 === undefined ? true : S.t1, o2 = !!S.t2, pp = S.pp === undefined ? true : S.pp, sv = !!S.sv;
    return Object.assign(base, fare, { t1Show: o1 ? 'flex' : 'none', t1Rot: o1 ? 0 : -90, t1Toggle: () => this.setState({ t1: !o1 }),
      t2Show: o2 ? 'flex' : 'none', t2Rot: o2 ? 0 : -90, t2Toggle: () => this.setState({ t2: !o2 }),
      ppShow: pp ? 'flex' : 'none', ppSign: pp ? '−' : '+', ppToggle: () => this.setState({ pp: !pp }),
      svBd: sv ? th.accent : th.fieldbd, svBg: sv ? th.accent : 'transparent', svTk: sv ? th.onaccent : 'transparent', saveT: () => this.setState({ sv: !sv }) });
"""
    return page('Holiday Packages today 4 · as in the code: booking, Travellers (open Traveller 2, passport details)', shell(1, main_html, fare_side(), 'Continue'), logic)


def addons():
    rows = [[a['code'], a['name'], a['description']] for a in CAT['addons']['service']]
    cards = ('<sc-for list="{{ ads }}" as="a"><button onClick="{{ a.pick }}" class="sg-surf" style="display: flex; align-items: center; gap: 14px; text-align: left; border: 1.5px solid {{ a.bd }}; border-radius: 16px; padding: 16px 18px; background: {{ a.bg }}; color: var(--text); cursor: pointer">'
             '<span style="width: 22px; height: 22px; border-radius: 7px; flex: none; border: 2px solid {{ a.bd }}; background: {{ a.mark }}; color: {{ a.tick }}; display: grid; place-items: center">' + svg('check', 13, 3) + '</span>'
             f'<span style="width: 40px; height: 40px; border-radius: 12px; background: var(--chip); color: var(--link); display: grid; place-items: center; flex: none">{svg("shield", 18)}</span>'
             '<span style="flex: 1"><b style="font-size: 16px">{{ a.name }}</b><br><span style="font-size: 13px; color: var(--muted)">{{ a.note }}</span></span><b style="font-size: 16px; white-space: nowrap">₹[PRICE]</b></button></sc-for>')
    main_html = (step_head('Anything else?', 'Every extra can be removed later — nothing here is final.')
                 + f'<section style="display: flex; flex-direction: column; gap: 12px"><h3 style="font-size: 13px; font-weight: 800; letter-spacing: .1em; text-transform: uppercase; color: var(--muted)">Other services</h3>{cards}</section>')
    logic = fare_js() + f"""
    const ROWS = {json.dumps(rows, ensure_ascii=False)};
    return Object.assign(base, fare, {{ ads: ROWS.map(([code, name, note]) => {{ const on = ad.indexOf(code) > -1;
      return Object.assign({{ name, note, pick: () => this.setState({{ ad: on ? ad.filter(x => x !== code) : ad.concat(code) }}) }}, soft(on)); }}) }});
"""
    return page('Holiday Packages today 5 · as in the code: booking, Add-ons (tick and untick)', shell(2, main_html, fare_side(), 'Continue'), logic)


def panel(title, inner, edit=''):
    e = f'<a href="#" style="font-size: 13px; font-weight: 800; color: var(--link)">Edit {edit}</a>' if edit else ''
    return (f'<section class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden"><div style="display: flex; justify-content: space-between; align-items: center; padding: 16px 20px; border-bottom: 1px solid var(--border)">'
            f'<h3 style="font-size: 17px; font-weight: 800">{title}</h3>{e}</div><div style="padding: 16px 20px; display: flex; flex-direction: column; gap: 12px">{inner}</div></section>')


def review():
    p = CAT['detail']
    journey = (f'<h3 style="font-size: 14px; font-weight: 800">Package</h3><div style="display: flex; gap: 18px; flex-wrap: wrap; font-size: 14px"><b>{p["name"]}</b><span>{p["days"]} days</span><span>Departs Sat, 12 Dec 2026</span><span>2 traveller(s)</span></div>'
               f'<p style="font-size: 14px; color: var(--muted)">{p["blurb"]}</p>')
    pax = lambda n, name: (f'<article style="border: 1px solid var(--border); border-radius: 14px; padding: 14px 16px"><header style="display: flex; justify-content: space-between; align-items: center"><div><b>Traveller {n}</b> <span style="color: var(--muted)">· {name}</span></div>{chip("Adult")}</header>'
                           f'<dl style="margin: 10px 0 0; display: flex; flex-direction: column; gap: 6px; font-size: 14px"><div style="display: flex; gap: 10px"><dt style="color: var(--muted); width: 90px">Service</dt><dd style="margin: 0">Travel insurance — ₹[PRICE]</dd></div>'
                           f'<div style="display: flex; gap: 10px"><dt style="color: var(--muted); width: 90px">Passport</dt><dd style="margin: 0">On file · expires [DATE]</dd></div></dl></article>')
    main_html = (step_head('Check everything over', 'Nothing is charged until you confirm on the next step.')
                 + panel('Journey details', journey)
                 + panel('2 travellers', pax(1, '[TRAVELLER NAME]') + pax(2, '[TRAVELLER NAME]'), 'travellers')
                 + panel('Add-ons', '<ul style="list-style: none; margin: 0; padding: 0; font-size: 14px"><li style="display: flex; justify-content: space-between"><span>Airport transfer</span><b>₹[PRICE]</b></li></ul>', 'add-ons')
                 + panel('Fare summary', '<sc-for list="{{ lines }}" as="l"><div style="display: flex; justify-content: space-between; font-size: 14px"><span style="color: var(--muted)">{{ l.label }}</span><b>{{ l.amt }}</b></div></sc-for>'
                         '<div style="display: flex; justify-content: space-between; padding-top: 10px; border-top: 1px solid var(--border)"><b>Total amount</b><b style="font-size: 18px">{{ total }}</b></div>'))
    logic = fare_js("['insurance', 'transfer']") + '    return Object.assign(base, fare);\n'
    return page('Holiday Packages today 6 · as in the code: booking, Review (try a coupon in the rail)', shell(3, main_html, fare_side(), 'Continue to Payment'), logic)


def payment():
    methods = [('card', 'Credit card', 'Visa, Mastercard, Amex, RuPay'), ('debit', 'Debit card', 'All major Indian banks'), ('upi', 'UPI', 'GPay, PhonePe, Paytm, BHIM'),
               ('netbank', 'Net banking', '50+ banks supported'), ('wallet', 'Wallet', 'Paytm, Amazon Pay, Mobikwik')]
    icon = {'card': 'card', 'debit': 'card', 'upi': 'phone', 'netbank': 'bank', 'wallet': 'wallet'}
    rows = ('<sc-for list="{{ pays }}" as="m"><button onClick="{{ m.pick }}" class="sg-surf" style="display: flex; align-items: center; gap: 14px; text-align: left; border: 1.5px solid {{ m.bd }}; border-radius: 16px; padding: 14px 18px; background: {{ m.bg }}; color: var(--text); cursor: pointer">'
            '<span style="width: 40px; height: 40px; border-radius: 12px; background: var(--chip); color: var(--link); display: grid; place-items: center; flex: none; font-size: 0">'
            + ''.join(f'<span style="display: {{{{ m.i_{k} }}}}">{svg(v, 18)}</span>' for k, v in [('card', 'card'), ('phone', 'phone'), ('bank', 'bank'), ('wallet', 'wallet')])
            + '</span><span style="flex: 1"><b style="font-size: 16px">{{ m.name }}</b><br><span style="font-size: 13px; color: var(--muted)">{{ m.note }}</span></span>'
            '<span style="width: 20px; height: 20px; border-radius: 50%; border: 2px solid {{ m.bd }}; display: grid; place-items: center"><span style="width: 10px; height: 10px; border-radius: 50%; background: {{ m.dot }}"></span></span></button></sc-for>')
    main_html = (step_head('Complete your booking')
                 + f'<p style="display: flex; gap: 10px; align-items: center; font-size: 14px; color: var(--muted)"><span style="color: var(--good); display: flex">{svg("shield", 18)}</span>Your payment information is securely processed — we never store your card details.</p>'
                 + note('Online payment is not available on this booking. Choose how you intend to pay and we will hold your booking — nothing is charged now, and no card details are collected.', 'warn', 'shield', 'No payment is taken yet')
                 + '<h3 style="font-size: 17px; font-weight: 800">Choose a payment method</h3><div style="display: flex; flex-direction: column; gap: 10px">' + rows + '</div>'
                 + '<div style="display: flex; justify-content: space-between; align-items: center; padding: 16px 20px; border-radius: 16px; background: var(--chip)"><b style="font-size: 15px">Amount payable</b><b style="font-size: 26px">₹[TOTAL]</b></div>'
                 + note('When a payment gateway is live, this step hands over to the shared payment screen instead (the one designed for flights and hotels, F7 / H6).', 'field', 'info', 'With a live gateway'))
    logic = fare_js("['insurance', 'transfer']") + f"""
    const M = {json.dumps([[a, b, c, icon[a]] for a, b, c in methods])};
    const pm = S.pm || 0;
    return Object.assign(base, fare, {{ pays: M.map(([id, name, note, ic], i) => ({{ name, note, bd: pm === i ? th.accent : th.border, bg: pm === i ? th.chip : th.surface, dot: pm === i ? th.accent : 'transparent',
      i_card: ic === 'card' ? 'flex' : 'none', i_phone: ic === 'phone' ? 'flex' : 'none', i_bank: ic === 'bank' ? 'flex' : 'none', i_wallet: ic === 'wallet' ? 'flex' : 'none', pick: () => this.setState({{ pm: i }}) }})) }});
"""
    return page('Holiday Packages today 7 · as in the code: booking, Payment (switch methods)', shell(4, main_html, fare_side(False), 'Pay now'), logic)


def confirmed():
    p = CAT['detail']
    refs = [('Booking ID', '[BOOKING ID]'), ('Package', p['name']), ('Duration', f'{p["days"]} days'), ('Departure date', 'Sat, 12 Dec 2026'),
            ('Booked on', '[DATE]'), ('Payment method', 'Credit card'), ('Total amount', '₹[TOTAL]'), ('Booking status', 'Pending')]
    main_html = (f'<section class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 22px; padding: 30px; display: flex; flex-direction: column; gap: 18px; align-items: center; text-align: center">'
                 f'<span style="width: 84px; height: 84px; border-radius: 50%; border: 3px solid var(--accent); background: var(--chip); color: var(--link); display: grid; place-items: center">{svg("shield", 38)}</span>'
                 f'<h2 style="{SERIF}; font-size: 48px; font-weight: 600; line-height: 1">Booking received</h2>'
                 f'<p style="font-size: 15px; color: var(--muted); max-width: 560px">{p["name"]} — held against your account. Your booking is <b style="color: var(--text)">pending</b> until payment is arranged; nothing has been charged.</p>'
                 + facts_grid(refs, 4) + '</section>'
                 + panel('Travellers', '<ul style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; font-size: 14px">'
                         + ''.join(f'<li style="display: flex; justify-content: space-between"><span>[TRAVELLER NAME]</span><span style="color: var(--muted)">Adult</span></li>' for _ in range(2)) + '</ul>')
                 + '<div style="display: flex; gap: 10px; justify-content: center; flex-wrap: wrap">' + btn('View booking', None) + btn('Download ticket', 'download', 'ghost') + btn('Email ticket', 'mail', 'ghost') + btn('Print', 'print', 'ghost') + '</div>'
                 + '<p style="text-align: center; font-size: 13px; color: var(--muted)">No payment gateway is connected, so nothing has been charged yet. Your booking reference above is real and can be quoted to support.</p>')
    return page('Holiday Packages today 8 · as in the code: booking, Confirmation (booking received, pending)', shell(5, main_html, '', 'Done', show_total=False), '    return Object.assign(base, { total: "" });\n')


BOARDS = [('PkgToday.html', listing), ('PkgTodayDetails.html', details), ('PkgTodayDeparture.html', departure), ('PkgTodayTravellers.html', travellers),
          ('PkgTodayAddons.html', addons), ('PkgTodayReview.html', review), ('PkgTodayPayment.html', payment), ('PkgTodayConfirmed.html', confirmed)]

if __name__ == '__main__':
    for name, fn in BOARDS:
        print('wrote', write(name, fn()))
