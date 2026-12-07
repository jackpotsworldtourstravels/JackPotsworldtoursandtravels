"""Holiday Packages, P1-P8: the pilot service flow (run: python docs/web-redesign/build/build_packages.py).

The screens follow the live flow: /packages (package-listing.js) -> /package-details/{id} (package.js)
-> BookingFlows 'package' (booking-flows.js pkg()): departure, travellers, add-ons, summary, payment,
confirmation. Content is the real catalogue (Dubai, id 1: description, inclusions, departures, seats
left, cancellation policy, add-ons); amounts are placeholders, as on every board.
"""
from board_kit import *  # noqa: F401,F403

STEPS = ['Search', 'Package', 'Departure', 'Travellers', 'Add-ons', 'Review', 'Payment', 'Confirmation']
DUBAI = 'destinations/dubai-1600.webp'
DUBAI_T = 'destinations/dubai-480.webp'
DESC = ('Five days across old and new Dubai — an evening desert safari with dune bashing and a barbecue dinner, '
        'the observation deck of the Burj Khalifa, a stroll through the Gold and Spice Souks, and a dhow dinner cruise along Dubai Creek.')
INCL = ['Return flights', '4-night hotel stay', 'Daily breakfast', 'Desert safari with BBQ dinner', 'Burj Khalifa tickets', 'Airport transfers']
POLICY = 'Free cancellation up to 15 days before departure. 50% charge within 15 days, no refund within 3 days.'


def pkg_top(step):
    info = (thumb(DUBAI_T, 'Dubai', ['International · United Arab Emirates', '5 Days · 4 Nights']) +
            '<div style="display: grid; grid-template-columns: auto 1fr auto; gap: 16px; align-items: center">'
            + fact('Departure', 'Sat, 12 Dec') +
            f'<div style="text-align: center">{chip(svg("calendar", 13) + "5 days", "chip")}<div aria-hidden="true" style="border-top: 2px dashed var(--fieldbd); margin-top: -13px; position: relative; z-index: -1"></div></div>'
            + fact('Return', 'Wed, 16 Dec', align='right') + '</div>'
            '<div style="border-left: 1px solid var(--border); padding-left: 24px"><p style="font-size: 14px; font-weight: 800">2 Travellers</p>'
            '<p style="font-size: 13px; color: var(--muted)">Twin sharing · 1 room</p></div>' + change_link('Change package'))
    return topcard(info, STEPS, step)


def pkg_summary(addons=False, coupon=False):
    head = (f'<div style="display: flex; gap: 12px; align-items: center"><img src="{ASSET}{DUBAI_T}" alt="" style="width: 64px; height: 50px; border-radius: 10px; object-fit: cover">'
            '<div><p style="font-size: 14px; font-weight: 800">Dubai</p><p style="font-size: 12px; color: var(--muted)">5 Days · 4 Nights · International</p></div></div>'
            '<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px; font-size: 13px">'
            '<div style="padding: 10px 12px; border-radius: 10px; background: var(--field)"><p style="color: var(--muted)">Departs</p><b>Sat, 12 Dec</b></div>'
            '<div style="padding: 10px 12px; border-radius: 10px; background: var(--field)"><p style="color: var(--muted)">Returns</p><b>Wed, 16 Dec</b></div></div>'
            '<p style="font-size: 13px; color: var(--muted)">2 Travellers · Twin sharing</p>')
    groups = [('Price Details', [row('Package price', '₹[PRICE]', '2 travellers × ₹[PRICE]'), row('Taxes &amp; fees', '₹[PRICE]', '5% GST on the package')])]
    if addons:
        groups.append(('Add-ons', [row('Airport transfer', '₹[PRICE]', 'per booking'), row('Travel insurance', '₹[PRICE]', '2 travellers')]))
    if coupon:
        groups.append(('', [f'<div style="display: flex; justify-content: space-between; gap: 12px; font-size: 14px"><span style="color: var(--muted)">Discount {chip("[CODE] applied", "good")}</span><b style="color: var(--good)">− ₹[PRICE]</b></div>']))
    return summary(head=head, groups=groups)


def pkg_side_notes():
    return side_note('Cancellation policy', POLICY) + trust()


# ---------------------------------------------------------------- P1 LISTING
def p1():
    hero_html = hero('destinations/maldives-1600.webp', 'Handpicked trips · India and abroad', 'Holiday <em style="color: #E9CF8E">Packages</em>', 420,
                     'Flights, hotels, sightseeing and transfers in one booking, on fixed departures our team runs.')
    search = ('<div style="display: grid; grid-template-columns: 1.4fr 1fr 1fr auto; gap: 14px; align-items: end; padding: 4px 0">'
              + grid12(field('Destination', 'Dubai', 12, icon='pin')).replace('grid-template-columns: repeat(12, 1fr)', 'grid-template-columns: 1fr')
              + grid12(field('Travel month', 'December 2026', 12, icon='calendar', select=True)).replace('grid-template-columns: repeat(12, 1fr)', 'grid-template-columns: 1fr')
              + grid12(field('Trip type', 'All trips', 12, icon='compass', select=True)).replace('grid-template-columns: repeat(12, 1fr)', 'grid-template-columns: 1fr')
              + btn('Search packages', 'search', big=True) + '</div>')
    top = topcard(search, cols='1fr', margin=-96)
    tiles = ('<div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px">'
             '<sc-for list="{{ tiles }}" as="t"><button onClick="{{ t.pick }}" class="sg-lift" style="display: flex; align-items: center; gap: 14px; padding: 16px 18px; border-radius: 18px; border: 1.5px solid {{ t.bd }}; background: {{ t.bg }}; color: var(--text); text-align: left; cursor: pointer">'
             '<img src="{{ t.img }}" alt="" style="width: 64px; height: 52px; border-radius: 12px; object-fit: cover"><span style="flex: 1"><b style="font-size: 16px">{{ t.label }}</b><br><span style="font-size: 13px; color: var(--muted)">{{ t.count }}</span></span>'
             f'<span style="color: var(--link)">{svg("chevR", 18)}</span></button></sc-for></div>')

    def fgroup(title, body, last=False):
        bd = '' if last else 'border-bottom: 1px solid var(--border); '
        return (f'<div style="{bd}padding: 16px 20px; display: flex; flex-direction: column; gap: 10px">'
                f'<p style="font-size: 14px; font-weight: 800; display: flex; justify-content: space-between">{title}<span style="color: var(--muted)">{svg("chevD", 16)}</span></p>{body}</div>')
    checks = ('<sc-for list="{{ dests }}" as="d"><button onClick="{{ d.pick }}" style="display: flex; align-items: center; gap: 10px; border: 0; background: none; padding: 0; color: var(--text); font-size: 14px; cursor: pointer; text-align: left">'
              '<span style="width: 18px; height: 18px; border-radius: 5px; border: 1.5px solid {{ d.bd }}; background: {{ d.mark }}; color: {{ d.tick }}; display: grid; place-items: center">'
              f'{svg("check", 12, 3)}</span><span style="flex: 1">{{{{ d.label }}}}</span><span style="font-size: 12px; color: var(--muted)">{{{{ d.n }}}}</span></button></sc-for>')
    months = '<div style="display: flex; flex-wrap: wrap; gap: 8px">' + ''.join(chip(m, 'chip' if i == 0 else 'field') for i, m in enumerate(['Dec 2026', 'Jan 2027', 'Feb 2027'])) + '</div>'
    dur = '<div style="display: flex; flex-wrap: wrap; gap: 8px">' + ''.join(chip(m, 'field') for m in ['3–4 nights', '5–6 nights', '7+ nights']) + '</div>'
    budget = ('<div style="height: 6px; border-radius: 3px; background: var(--border); position: relative; margin: 8px 4px"><span style="position: absolute; left: 0; right: 30%; top: 0; bottom: 0; border-radius: 3px; background: var(--accent)"></span>'
              '<span style="position: absolute; left: -4px; top: -6px; width: 18px; height: 18px; border-radius: 50%; background: var(--surface); border: 2px solid var(--accent)"></span>'
              '<span style="position: absolute; left: calc(70% - 9px); top: -6px; width: 18px; height: 18px; border-radius: 50%; background: var(--surface); border: 2px solid var(--accent)"></span></div>'
              '<p style="font-size: 13px; color: var(--muted); display: flex; justify-content: space-between"><span>₹[MIN]</span><span>₹[MAX]</span></p>')
    rail = (f'<aside aria-label="Filters" style="display: flex; flex-direction: column; gap: 16px; position: sticky; top: 20px">'
            f'<div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden; animation-delay: .25s">'
            f'<div style="padding: 16px 20px; border-bottom: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between"><p style="font-size: 18px; font-weight: 800; display: flex; gap: 8px; align-items: center"><span style="color: var(--link)">{svg("sliders", 18)}</span>Filters</p><a href="#" style="font-size: 13px; font-weight: 800; color: var(--link)">Clear all</a></div>'
            + fgroup('Destination', checks) + fgroup('Travel month', months) + fgroup('Duration', dur) + fgroup('Budget per person', budget, True)
            + '</div>' + side_note('Can\'t find your trip?', 'Tell us where and when, and our team plans one around you. <a href="#" style="color: var(--link); font-weight: 800">Ask us to plan one</a>', 'plain', 'compass') + '</aside>')
    sort = ('<div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap"><p style="font-size: 15px">Showing <b>6</b> of <b>11</b> packages</p><span style="margin-left: auto; font-size: 13px; color: var(--muted)">Sort</span>'
            '<sc-for list="{{ sorts }}" as="s"><button onClick="{{ s.pick }}" style="border: 1px solid {{ s.bd }}; background: {{ s.bg }}; color: {{ s.fg }}; border-radius: 999px; padding: 8px 14px; font-size: 13px; font-weight: 700; cursor: pointer">{{ s.label }}</button></sc-for></div>')
    offer = (f'<div class="sg-rise" style="display: flex; align-items: center; gap: 14px; padding: 14px 18px; border-radius: 16px; background: var(--band); color: var(--bandtext)">'
             f'<span style="border: 1.5px dashed #E9CF8E; border-radius: 10px; padding: 6px 12px; font-weight: 800; letter-spacing: .08em; color: #E9CF8E">[CODE]</span>'
             f'<span style="font-size: 14px">[OFFER]: a live coupon for packages</span><a href="#" style="margin-left: auto; font-size: 13px; font-weight: 800; color: #E9CF8E">See all offers</a></div>')
    cardt = ('<sc-for list="{{ pkgs }}" as="p"><article class="sg-surf sg-lift sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 20px; overflow: hidden; display: flex; flex-direction: column">'
             '<div style="position: relative; height: 190px"><img src="{{ p.img }}" alt="" style="width: 100%; height: 100%; object-fit: cover">'
             '<span style="position: absolute; left: 14px; top: 14px; font-size: 12px; font-weight: 800; padding: 5px 10px; border-radius: 999px; background: rgba(11,29,53,0.78); color: #FFFFFF">{{ p.kind }}</span>'
             '<span style="position: absolute; right: 14px; top: 14px; font-size: 12px; font-weight: 800; padding: 5px 10px; border-radius: 999px; background: {{ p.depBg }}; color: {{ p.depFg }}">{{ p.dep }}</span></div>'
             '<div style="padding: 18px 20px; display: flex; flex-direction: column; gap: 10px; flex: 1">'
             '<div style="display: flex; justify-content: space-between; gap: 10px; align-items: baseline"><h3 style="font-family: \'Cormorant Garamond\', Georgia, serif; font-size: 28px; font-weight: 600; line-height: 1">{{ p.name }}</h3><span style="font-size: 13px; font-weight: 700; color: var(--muted); white-space: nowrap">{{ p.dur }}</span></div>'
             '<p style="font-size: 14px; color: var(--muted)">{{ p.blurb }}</p>'
             f'<div style="display: flex; gap: 14px; font-size: 12px; font-weight: 700; color: var(--muted)"><span style="display: flex; gap: 5px; align-items: center"><span style="color: var(--link)">{svg("hotel", 14)}</span>Hotel</span><span style="display: flex; gap: 5px; align-items: center"><span style="color: var(--link)">{svg("camera", 14)}</span>Sightseeing</span><span style="display: flex; gap: 5px; align-items: center"><span style="color: var(--link)">{svg("car", 14)}</span>Transfers</span><span style="display: flex; gap: 5px; align-items: center"><span style="color: var(--link)">{svg("coffee", 14)}</span>Breakfast</span></div>'
             '<div style="margin-top: auto; padding-top: 14px; border-top: 1px dashed var(--border); display: flex; align-items: flex-end; gap: 12px">'
             '<div style="flex: 1"><p style="font-size: 12px; color: var(--muted)">Starting from</p><p style="font-size: 24px; font-weight: 800; line-height: 1.1">₹[PRICE]</p><p style="font-size: 12px; color: var(--muted)">per person, twin sharing</p></div>'
             f'<a href="#" style="font-size: 13px; font-weight: 800; color: var(--link)">View details</a>{btn("Book now", None)}</div></div></article></sc-for>')
    results = (sort + offer + f'<div style="display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px">{cardt}</div>')
    body = (hero_html + top + '<section style="max-width: 1240px; margin: 26px auto 0; padding: 0 24px">' + tiles + '</section>'
            + main(results, rail, '290px 1fr').replace('<div style="display: flex; flex-direction: column; gap: 20px; min-width: 0">' + results + '</div>\n    ' + rail,
                                                     rail + '\n    <div style="display: flex; flex-direction: column; gap: 20px; min-width: 0">' + results + '</div>'))
    logic = """
    const T = [['domestic', 'Domestic', '6 trips', 'destinations/kashmir-480.webp'], ['international', 'International', '5 trips', 'destinations/dubai-480.webp'], ['pilgrimage', 'Pilgrimage', 'Coming soon', 'destinations/tirupati-480.webp']];
    const D = [['Dubai', 1], ['Thailand', 1], ['Kashmir', 1], ['Goa', 5], ['Singapore', 1], ['Bali', 1]];
    const SO = ['Recommended', 'Price: low to high', 'Duration', 'Departing soonest'];
    const P = [
      ['Dubai', '5 Days · 4 Nights', 'Desert safari, Burj Khalifa and a dhow dinner cruise.', 'destinations/dubai-480.webp', 'International', 'Next: 12 Dec'],
      ['Thailand', '6 Days · 5 Nights', 'Bangkok temples, Phi Phi islands and Krabi beaches.', 'destinations/thailand-480.webp', 'International', 'Next: 12 Dec'],
      ['Kashmir', '5 Days · 4 Nights', 'Dal Lake houseboat, Gulmarg gondola and Pahalgam valleys.', 'destinations/kashmir-480.webp', 'Domestic', 'Next: 12 Dec'],
      ['Goa Beach Escape', '5 Days · 4 Nights', 'Five days on the Goa coast with hotel, sightseeing and airport transfers.', 'locations/goa__palolem-beach-480.webp', 'Domestic', 'Dates on request'],
      ['North Goa Heritage Tour', '4 Days · 3 Nights', "Four days around North Goa's churches and forts, with a hotel stay.", 'locations/goa__fort-aguada-480.webp', 'Domestic', 'Dates on request'],
      ['Goa', '4 Days · 3 Nights', 'North and South Goa beaches, Old Goa churches, a river cruise.', 'destinations/goa-480.webp', 'Domestic', 'Next: 12 Dec']];
    const A = '../../../frontend/assets/';
    const tSel = S.tile || 'international', sSel = S.sort || 0, dSel = S.dest || ['Dubai'];
    return Object.assign(base, {
      tiles: T.map(([k, l, c, i]) => Object.assign({ label: l, count: c, img: A + i, pick: () => this.setState({ tile: k }) }, soft(tSel === k))),
      dests: D.map(([l, n]) => Object.assign({ label: l, n, pick: () => this.setState({ dest: dSel.indexOf(l) > -1 ? dSel.filter((x) => x !== l) : dSel.concat([l]) }) }, soft(dSel.indexOf(l) > -1))),
      sorts: SO.map((l, k) => ({ label: l, bd: sSel === k ? th.pill : th.fieldbd, bg: sSel === k ? th.pill : 'transparent', fg: sSel === k ? th.pilltext : th.text, pick: () => this.setState({ sort: k }) })),
      pkgs: P.map(([name, dur, blurb, img, kind, dep]) => ({ name, dur, blurb, img: A + img, kind, dep, depBg: dep.indexOf('Next') === 0 ? '#E8F6EE' : '#FFF4DC', depFg: dep.indexOf('Next') === 0 ? '#17703F' : '#8A5A00' }))
    });
"""
    return page('P1 · Holiday Packages: browse (try the trip types, destinations and sort)', body, logic)


# ---------------------------------------------------------------- P2 DETAIL
def p2():
    hero_html = hero(DUBAI, 'International · Dubai, United Arab Emirates', 'Dubai, <em style="color: #E9CF8E">five days</em>', 400,
                     'Desert safari, Burj Khalifa and a dhow dinner cruise.')
    info = (fact('Duration', '5 Days · 4 Nights') + fact('Next departure', 'Sat, 12 Dec', '12 places left') + fact('Trip type', 'International', 'Flights included')
            + f'<div style="text-align: right">{caps("Starting from")}<p style="font-size: 28px; font-weight: 800">₹[PRICE]</p><p style="font-size: 12px; color: var(--muted)">per person, twin sharing</p></div>'
            + btn('Book now', 'arrowR', big=True))
    top = topcard(info, cols='1fr 1fr 1fr auto auto', margin=-104)
    tabs = ('<div class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 0 12px; display: flex; gap: 4px; overflow: hidden">'
            '<sc-for list="{{ tabs }}" as="t"><button onClick="{{ t.pick }}" style="border: 0; background: none; padding: 16px 14px 13px; border-bottom: 3px solid {{ t.line }}; font-size: 14px; font-weight: {{ t.fw }}; color: {{ t.fg }}; cursor: pointer">{{ t.label }}</button></sc-for></div>')
    hl = ''.join(f'<div style="display: flex; gap: 12px; align-items: center; padding: 14px; border-radius: 14px; background: var(--field)">{tile(i, 38, 18)}<b style="font-size: 14px">{t}</b></div>'
                 for i, t in [('sun', 'Evening desert safari'), ('star', 'Burj Khalifa observation deck'), ('ticket', 'Gold and Spice Souks'), ('heart', 'Dhow dinner cruise on the Creek')])
    overview = card('compass', 'Overview', 'Why travellers pick this trip', f'<p style="font-size: 15px; line-height: 1.65">{DESC}</p><div style="display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px">{hl}</div>')
    days = [('Arrive in Dubai', 'Airport pick-up, hotel check-in, and an evening dhow dinner cruise along Dubai Creek.'),
            ('Old and new Dubai', 'The Gold and Spice Souks in the morning, the Burj Khalifa observation deck at sunset.'),
            ('Desert safari', 'A free morning, then dune bashing, a camp show and a barbecue dinner in the desert.'),
            ('Day at leisure', 'Shop, beach or theme park: the day is yours. Our team can book extras.'),
            ('Fly home', 'Breakfast, check-out and the transfer to the airport.')]
    itin = ('<ol style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column">' + ''.join(
        f'<li style="display: grid; grid-template-columns: 64px 1fr; gap: 16px; padding: 14px 0; {"border-top: 1px solid var(--border)" if i else ""}">'
        f'<span style="display: flex; flex-direction: column; align-items: center; justify-content: center; width: 58px; height: 58px; border-radius: 14px; background: {"var(--accent)" if i == 0 else "var(--chip)"}; color: {"var(--onaccent)" if i == 0 else "var(--link)"}"><span style="font-size: 11px; font-weight: 800; letter-spacing: .08em">DAY</span><b style="font-size: 20px; line-height: 1">{i + 1}</b></span>'
        f'<div><b style="font-size: 16px">{t}</b><p style="font-size: 14px; color: var(--muted); margin-top: 3px">{s}</p></div></li>' for i, (t, s) in enumerate(days)) + '</ol>')
    itinerary = card('map', 'Itinerary', 'Day by day; the final plan comes with your travel documents', itin, right=chip('Sample plan', 'warn'))
    inc = ''.join(f'<li style="display: flex; gap: 10px; align-items: center; font-size: 14px"><span style="color: var(--good)">{svg("check", 16, 2.6)}</span>{x}</li>' for x in INCL)
    exc = ''.join(f'<li style="display: flex; gap: 10px; align-items: center; font-size: 14px"><span style="color: var(--muted)">{svg("x", 16)}</span>{x}</li>'
                  for x in ['Visa fees (we can arrange it)', 'Lunches and dinners not listed', 'Personal expenses and tips', 'Travel insurance (add it at checkout)'])
    incl = card('check', 'What\'s included', '', f'<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 24px"><div>{caps("Included", "margin-bottom: 10px")}<ul style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px">{inc}</ul></div>'
                f'<div>{caps("Not included", "margin-bottom: 10px")}<ul style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px">{exc}</ul></div></div>')
    deps = ('<div style="display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px"><sc-for list="{{ deps }}" as="d"><button onClick="{{ d.pick }}" style="text-align: left; padding: 14px; border-radius: 14px; border: 1.5px solid {{ d.bd }}; background: {{ d.bg }}; color: var(--text); cursor: pointer">'
            '<p style="font-size: 12px; font-weight: 800; color: var(--muted)">{{ d.dow }}</p><p style="font-size: 18px; font-weight: 800">{{ d.date }}</p><p style="font-size: 14px; font-weight: 700; margin-top: 4px">₹[PRICE]</p>'
            '<p style="font-size: 12px; font-weight: 700; color: {{ d.sfg }}; margin-top: 2px">{{ d.seats }}</p></button></sc-for></div>')
    dates = card('calendar', 'Dates &amp; prices', 'Fixed departures; the price is per person, twin sharing', deps)
    pol = card('file', 'Policies', '', note(POLICY, 'good', 'shield', 'Cancellation') + note('A valid passport (6 months beyond return) and a UAE visa are needed. Our visa desk can apply for you.', 'field', 'globe', 'Documents'))
    left = tabs + overview + itinerary + incl + dates + pol
    rail_card = (f'<div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden; animation-delay: .3s">'
                 f'<div style="padding: 18px 20px; border-bottom: 1px solid var(--border)">{caps("Starting from")}<p style="font-size: 30px; font-weight: 800">₹[PRICE]</p><p style="font-size: 13px; color: var(--muted)">per person, twin sharing · taxes extra</p></div>'
                 f'<div style="padding: 16px 20px; display: flex; flex-direction: column; gap: 12px">'
                 + grid12(field('Departure', 'Sat, 12 Dec 2026', 12, icon='calendar', select=True), field('Travellers', '2 Adults', 12, icon='users', select=True))
                 + note('12 places left on this departure', 'field', 'users')
                 + btn('Book now', 'arrowR', big=True, extra='width: 100%')
                 + '<a href="#" style="text-align: center; font-size: 13px; font-weight: 800; color: var(--link)">Enquire about other dates</a></div></div>')
    body = hero_html + top + main(left, aside(rail_card, help_card('Plan it <em style="color: #E9CF8E">your way.</em>', 'Want a different hotel, an extra night or a private trip? Our Hyderabad team tailors this package for you.'), trust(), label='Book this package'))
    logic = """
    const TB = ['Overview', 'Itinerary', 'Included', 'Dates & prices', 'Policies'];
    const DP = [['Sat', '5 Dec', 6], ['Sat', '12 Dec', 12], ['Sat', '19 Dec', 6], ['Sat', '26 Dec', 9], ['Sat', '2 Jan', 9], ['Sat', '9 Jan', 12], ['Sat', '16 Jan', 4], ['Sat', '23 Jan', 0]];
    const tSel = S.tab || 0, dSel = S.dep === undefined ? 1 : S.dep;
    return Object.assign(base, {
      tabs: TB.map((l, k) => ({ label: l, line: tSel === k ? th.accent : 'transparent', fg: tSel === k ? th.text : th.muted, fw: tSel === k ? 800 : 600, pick: () => this.setState({ tab: k }) })),
      deps: DP.map(([dow, date, n], k) => Object.assign({ dow, date, seats: n === 0 ? 'Sold out' : (n <= 5 ? 'Only ' + n + ' places left' : n + ' places left'), sfg: n === 0 ? th.muted : (n <= 5 ? th.warn : th.good),
        pick: () => n && this.setState({ dep: k }) }, soft(dSel === k)))
    });
"""
    return page('P2 · Package details: Dubai (try the tabs and the departure dates)', body, logic)


# ---------------------------------------------------------------- P3 DEPARTURE
def p3():
    hero_html = hero(DUBAI, 'Dubai · 5 Days, 4 Nights', 'When are you <em style="color: #E9CF8E">going?</em>')
    months = ('<div style="display: flex; gap: 8px"><sc-for list="{{ months }}" as="m"><button onClick="{{ m.pick }}" style="border: 1px solid {{ m.bd }}; background: {{ m.bg }}; color: {{ m.fg }}; border-radius: 999px; padding: 9px 16px; font-size: 14px; font-weight: 800; cursor: pointer">{{ m.label }}</button></sc-for></div>')
    deps = ('<div style="display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px"><sc-for list="{{ deps }}" as="d"><button onClick="{{ d.pick }}" style="position: relative; text-align: left; padding: 16px; border-radius: 16px; border: 1.5px solid {{ d.bd }}; background: {{ d.bg }}; color: var(--text); opacity: {{ d.op }}; cursor: pointer">'
            '<span style="position: absolute; right: 12px; top: 12px; width: 20px; height: 20px; border-radius: 50%; border: 2px solid {{ d.bd }}; box-shadow: inset 0 0 0 3px var(--surface); background: {{ d.mark }}"></span>'
            '<p style="font-size: 12px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; color: var(--muted)">{{ d.dow }}</p><p style="font-size: 22px; font-weight: 800; margin-top: 2px">{{ d.date }}</p>'
            '<p style="font-size: 13px; color: var(--muted)">Back {{ d.back }}</p><p style="font-size: 16px; font-weight: 800; margin-top: 10px">₹[PRICE]<span style="font-size: 12px; font-weight: 600; color: var(--muted)"> /person</span></p>'
            '<p style="font-size: 12px; font-weight: 800; color: {{ d.sfg }}; margin-top: 4px">{{ d.seats }}</p></button></sc-for></div>')
    dep_card = card('calendar', 'Choose your departure', 'Fixed group departures. Prices are per person, twin sharing.', months + deps)
    trav = (counter('Adults', '12 years and above', 'nA', 'decA', 'incA') + counter('Children', '2 to 11 years, sharing a bed', 'nC', 'decC', 'incC')
            + note('Up to 6 travellers in one booking. Rooms are twin sharing; a single traveller pays the single-room supplement shown on the next screens.', 'field', 'info'))
    trav_card = card('users', 'Who\'s travelling?', 'The seats are held for 15 minutes once you continue', trav)
    left = dep_card + trav_card
    body = hero_html + pkg_top(2) + main(left, aside(pkg_summary(), pkg_side_notes())) + bar('Back to package', [('calendar', 'Sat, 12 Dec → Wed, 16 Dec', '5 days, 4 nights'), ('users', '{{ who }}', 'Twin sharing')], 'Continue to Travellers', 'Your seats are held for 15 minutes')
    logic = """
    const MO = ['December 2026', 'January 2027'];
    const DP = [[['Sat', '5 Dec', '9 Dec', 6], ['Sat', '12 Dec', '16 Dec', 12], ['Sat', '19 Dec', '23 Dec', 6], ['Sat', '26 Dec', '30 Dec', 9]],
                [['Sat', '2 Jan', '6 Jan', 9], ['Sat', '9 Jan', '13 Jan', 12], ['Sat', '16 Jan', '20 Jan', 4], ['Sat', '23 Jan', '27 Jan', 0]]];
    const mSel = S.mo || 0, dSel = S.dep === undefined ? 1 : S.dep, nA = S.nA || 2, nC = S.nC || 0;
    return Object.assign(base, {
      months: MO.map((l, k) => ({ label: l, bd: mSel === k ? th.pill : th.fieldbd, bg: mSel === k ? th.pill : 'transparent', fg: mSel === k ? th.pilltext : th.text, pick: () => this.setState({ mo: k, dep: k ? 4 : 1 }) })),
      deps: DP[mSel].map(([dow, date, back, n], j) => { const k = mSel * 4 + j; return Object.assign({ dow, date, back, op: n ? 1 : 0.5,
        seats: n === 0 ? 'Sold out' : (n <= 5 ? 'Only ' + n + ' places left' : n + ' places left'), sfg: n === 0 ? th.muted : (n <= 5 ? th.warn : th.good),
        pick: () => n && this.setState({ dep: k }) }, soft(dSel === k)); }),
      nA, nC, who: nA + ' Adult' + (nA > 1 ? 's' : '') + (nC ? ', ' + nC + ' Child' + (nC > 1 ? 'ren' : '') : ''),
      decA: () => this.setState({ nA: Math.max(1, nA - 1) }), incA: () => this.setState({ nA: Math.min(6 - nC, nA + 1) }),
      decC: () => this.setState({ nC: Math.max(0, nC - 1) }), incC: () => this.setState({ nC: Math.min(6 - nA, nC + 1) })
    });
"""
    return page('P3 · Package: departure and travellers (pick a date, change the counts)', body, logic)


# ---------------------------------------------------------------- P4 TRAVELLERS
def p4():
    hero_html = hero(DUBAI, 'Dubai · Sat, 12 Dec 2026', 'Who\'s <em style="color: #E9CF8E">travelling?</em>')
    up = (f'<div style="display: flex; align-items: center; gap: 14px; padding: 14px 16px; border: 1.5px dashed var(--fieldbd); border-radius: 14px">{tile("upload", 38, 18)}'
          '<div style="flex: 1"><b style="font-size: 14px">Upload passport to fill this in</b><p style="font-size: 13px; color: var(--muted)">We read the name, date of birth and passport details; you check them.</p></div>'
          f'{btn("Upload passport", "upload", "ghost")}</div>')
    lead_fields = grid12(field('Title', 'Mr', 2, True, select=True), field('First name', 'Ravi', 5, True, 'As on passport'), field('Last name', 'Kumar', 5, True, 'As on passport'),
                         field('Date of birth', '12 Apr 1988', 4, True, icon='calendar'), field('Gender', 'Male', 4, True, select=True), field('Nationality', 'Indian', 4, True, select=True),
                         field('Passport number', 'Z1234567', 6, True), field('Passport expiry', '18 Mar 2031', 6, True, icon='calendar', note='Must be valid 6 months beyond your return'))
    lead = (f'<div style="border: 1.5px solid var(--accent); border-radius: 16px; overflow: hidden"><div style="display: flex; align-items: center; gap: 10px; padding: 14px 18px; background: var(--chip)">'
            f'<span style="width: 32px; height: 32px; border-radius: 50%; background: var(--accent); color: var(--onaccent); display: grid; place-items: center">{svg("user", 16)}</span>'
            f'<b style="font-size: 15px; flex: 1">Adult 1</b>{chip("Lead traveller")}</div><div style="padding: 16px 18px; display: flex; flex-direction: column; gap: 14px">{up}{lead_fields}</div></div>')
    t2_fields = grid12(field('Title', '', 2, True, 'Select', select=True), field('First name', '', 5, True, 'As on passport'), field('Last name', '', 5, True, 'As on passport'),
                       field('Date of birth', '', 4, True, 'DD MMM YYYY', icon='calendar'), field('Gender', '', 4, True, 'Select', select=True), field('Nationality', 'Indian', 4, True, select=True),
                       field('Passport number', '', 6, True), field('Passport expiry', '', 6, True, 'DD MMM YYYY', icon='calendar'))
    t2 = (f'<div style="border: 1px solid var(--border); border-radius: 16px; overflow: hidden"><button onClick="{{{{ t2 }}}}" style="width: 100%; display: flex; align-items: center; gap: 10px; padding: 14px 18px; border: 0; background: var(--field); color: var(--text); cursor: pointer; text-align: left">'
          f'<span style="width: 32px; height: 32px; border-radius: 50%; background: var(--surface); color: var(--link); display: grid; place-items: center">{svg("user", 16)}</span>'
          f'<b style="font-size: 15px; flex: 1">Adult 2</b><span style="font-size: 13px; color: var(--muted)">Pick a saved traveller or fill in</span>'
          f'<span style="color: var(--muted); transform: rotate({{{{ t2Rot }}}}); transition: transform .25s">{svg("chevD", 18)}</span></button>'
          f'<div style="display: {{{{ t2Show }}}}; padding: 16px 18px">{t2_fields}</div></div>')
    saved = (f'<div style="display: flex; align-items: center; gap: 12px; flex-wrap: wrap">{caps("Saved travellers")}' + ''.join(
        f'<span style="display: inline-flex; align-items: center; gap: 8px; padding: 7px 12px; border-radius: 999px; border: 1px solid var(--fieldbd); font-size: 13px; font-weight: 700"><span style="color: var(--link)">{svg("user", 14)}</span>{n}</span>'
        for n in ['Anita Kumar', 'Arjun Kumar']) + '</div>')
    trav = card('users', 'Traveller details', 'Names must match each passport exactly. They cannot be changed after booking.', saved + lead + t2)
    contact = card('mail', 'Contact details', 'Your e-tickets, hotel vouchers and updates go here',
                   grid12(field('Email', 'ravi.kumar@example.com', 6, True, icon='mail'), field('Mobile', '+91 98765 43210', 6, True, icon='phone')) +
                   '<label style="display: flex; gap: 10px; align-items: center; font-size: 14px"><span style="width: 18px; height: 18px; border-radius: 5px; background: var(--accent); color: var(--onaccent); display: grid; place-items: center">' + svg('check', 12, 3) + '</span>Send me updates on WhatsApp</label>')
    gst = card('file', 'GST details <span style="font-size: 14px; font-weight: 600; color: var(--muted)">(optional)</span>', 'Add your GSTIN to receive a business tax invoice',
               f'<button onClick="{{{{ gst }}}}" style="display: flex; gap: 10px; align-items: center; border: 0; background: none; color: var(--text); font-size: 14px; cursor: pointer; padding: 0"><span style="width: 18px; height: 18px; border-radius: 5px; border: 1.5px solid {{{{ gstBd }}}}; background: {{{{ gstBg }}}}; color: {{{{ gstTk }}}}; display: grid; place-items: center">{svg("check", 12, 3)}</span>I have a GST number</button>'
               f'<div style="display: {{{{ gstShow }}}}">{grid12(field("GSTIN", "", 6, True, "22AAAAA0000A1Z5"), field("Company name", "", 6, True))}</div>')
    body = hero_html + pkg_top(3) + main(trav + contact + gst, aside(pkg_summary(), pkg_side_notes())) + bar('Back', [('calendar', 'Sat, 12 Dec → Wed, 16 Dec', '5 days, 4 nights'), ('users', '2 Adults', 'Twin sharing')], 'Continue to Add-ons', 'Hotel upgrade, guide, transfers, insurance')
    logic = """
    const on2 = !!S.t2, g = !!S.g;
    return Object.assign(base, { t2: () => this.setState({ t2: !on2 }), t2Rot: on2 ? '180deg' : '0deg', t2Show: on2 ? 'block' : 'none',
      gst: () => this.setState({ g: !g }), gstShow: g ? 'block' : 'none', gstBd: g ? th.accent : th.fieldbd, gstBg: g ? th.accent : 'transparent', gstTk: g ? th.onaccent : 'transparent' });
"""
    return page('P4 · Package: traveller details (try Adult 2 and the GST tick)', body, logic, '{ t2: false, g: false }')


# ---------------------------------------------------------------- P5 ADD-ONS
def p5():
    hero_html = hero(DUBAI, 'Dubai · Sat, 12 Dec 2026', 'Make it <em style="color: #E9CF8E">yours</em>')
    item = ('<button onClick="{{ it.pick }}" class="sg-lift" style="position: relative; text-align: left; display: flex; flex-direction: column; gap: 12px; padding: 16px; border-radius: 16px; border: 2px solid {{ it.bd }}; background: {{ it.bg }}; color: var(--text); cursor: pointer">'
            '<span style="height: 86px; border-radius: 12px; background: var(--field); display: grid; place-items: center; color: var(--link)">{{ it.icon }}</span>'
            '<span style="position: absolute; right: 26px; top: 26px; width: 24px; height: 24px; border-radius: 7px; border: 2px solid {{ it.bd }}; background: {{ it.mark }}; color: {{ it.tick }}; display: grid; place-items: center">' + svg('check', 14, 3) + '</span>'
            '<span><b style="font-size: 16px">{{ it.name }}</b><br><span style="font-size: 13px; color: var(--muted)">{{ it.desc }}</span></span>'
            '<span style="margin-top: auto; display: flex; justify-content: space-between; align-items: baseline"><b style="font-size: 17px">₹[PRICE]</b><span style="font-size: 12px; color: var(--muted)">{{ it.per }}</span></span></button>')
    grid = pick_cards('addons', item, 2)
    left = card('gift', 'Add-ons', 'Optional extras from our team. Pick any; you can also add them later from My Trips.', grid)
    left += card('globe', 'Visa for the UAE', 'Indian passport holders need a visa for Dubai',
                 note('Our visa desk applies for you once the booking is confirmed. The fee is quoted separately; nothing is charged for it now.', 'field', 'info')
                 + f'<div style="display: flex; gap: 12px; align-items: center"><span style="flex: 1; font-size: 14px">Add <b>visa assistance</b> to this booking</span>{btn("Yes, help me", "plus", "ghost")}</div>')
    body = hero_html + pkg_top(4) + main(left, aside(pkg_summary(addons=True), pkg_side_notes())) + bar('Back', [('gift', '{{ count }} add-ons', 'Added to the total')], 'Continue to Review', 'Check everything on the next screen')
    # the svg icons are injected as raw strings into the list (the runtime escapes holes), so they are pre-baked per item instead:
    logic = """
    const AD = [['upgrade', 'Hotel upgrade', 'Move up to the next room category at every stop.', 'per booking'],
                ['guide', 'Private guide', 'A dedicated English-speaking guide for the whole trip.', 'per booking'],
                ['transfer', 'Airport transfer', 'Private cab to or from the airport.', 'per booking'],
                ['insurance', 'Travel insurance', 'Trip cancellation and medical cover.', 'per traveller']];
    const sel = S.sel || ['transfer', 'insurance'];
    return Object.assign(base, { count: sel.length,
      addons: AD.map(([k, name, desc, per]) => Object.assign({ name, desc, per, icon: '', pick: () => this.setState({ sel: sel.indexOf(k) > -1 ? sel.filter((x) => x !== k) : sel.concat([k]) }) }, soft(sel.indexOf(k) > -1)))
    });
"""
    html = page('P5 · Package: add-ons (tick and untick them)', body, logic)
    # Put a real icon in each add-on picture (holes are escaped, so swap the empty hole for per-item art).
    art = {'upgrade': 'hotel', 'guide': 'compass', 'transfer': 'car', 'insurance': 'shield'}
    pic = '<span style="height: 86px; border-radius: 12px; background: var(--field); display: grid; place-items: center; color: var(--link)">{{ it.icon }}</span>'
    html = html.replace(pic, '<span style="height: 86px; border-radius: 12px; background: var(--field); display: grid; place-items: center; color: var(--link)"><img alt="" src="data:image/svg+xml,{{ it.art }}" style="width: 40px; height: 40px"></span>')
    html = html.replace("icon: '',", "art: encodeURIComponent(ART[k]),")
    arts = ',\n      '.join(
        f"{k}: \"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23D4AF5A' stroke-width='1.6' stroke-linecap='round' stroke-linejoin='round'><path d='{ICONS[v]}'/></svg>\"".replace('%23', '#')
        for k, v in art.items())
    html = html.replace("    const sel = S.sel", "    const ART = {\n      " + arts + "\n    };\n    const sel = S.sel")
    return html


# ---------------------------------------------------------------- P6 REVIEW
def p6():
    hero_html = hero(DUBAI, 'Dubai · Sat, 12 Dec 2026', 'Review your <em style="color: #E9CF8E">trip</em>')
    edit = f'<a href="#" style="font-size: 13px; font-weight: 800; color: var(--link); display: flex; gap: 6px; align-items: center">{svg("edit", 14)}Edit</a>'
    trip = card('package', 'Your package', '', f'<div style="display: grid; grid-template-columns: 150px 1fr; gap: 18px; align-items: center"><img src="{ASSET}{DUBAI_T}" alt="" style="width: 150px; height: 104px; border-radius: 14px; object-fit: cover">'
                f'<div><p style="{SERIF}; font-size: 30px; font-weight: 600; line-height: 1">Dubai</p><p style="font-size: 14px; color: var(--muted); margin-top: 4px">Desert safari, Burj Khalifa and a dhow dinner cruise.</p></div></div>'
                + facts_grid([('Departs', 'Sat, 12 Dec 2026'), ('Returns', 'Wed, 16 Dec 2026'), ('Duration', '5 Days · 4 Nights'), ('Rooms', '1 room, twin sharing')], 4), right=edit)
    th_ = ''.join(f'<span style="{CAPS}">{h}</span>' for h in ['Traveller', 'Type', 'Date of birth', 'Passport'])
    rows = ''.join(f'<div style="display: grid; grid-template-columns: 1.4fr .8fr 1fr 1fr; gap: 12px; padding: 12px 14px; font-size: 14px; {"border-top: 1px solid var(--border)" if i else ""}"><b>{a}</b><span>{b}</span><span>{c}</span><span>{d}</span></div>'
                   for i, (a, b, c, d) in enumerate([('Mr Ravi Kumar', 'Adult · Lead', '12 Apr 1988', 'Z1234567'), ('Mrs Anita Kumar', 'Adult', '03 Sep 1990', 'Z7654321')]))
    trav = card('users', 'Travellers', 'Contact: ravi.kumar@example.com · +91 98765 43210',
                f'<div style="border: 1px solid var(--border); border-radius: 14px; overflow: hidden"><div style="display: grid; grid-template-columns: 1.4fr .8fr 1fr 1fr; gap: 12px; padding: 12px 14px; background: var(--field)">{th_}</div>{rows}</div>', right=edit)
    ad = ''.join(f'<div style="display: flex; align-items: center; gap: 14px; padding: 12px 0; {"border-top: 1px solid var(--border)" if i else ""}">{tile(ic, 38, 18)}<div style="flex: 1"><b style="font-size: 15px">{n}</b><p style="font-size: 13px; color: var(--muted)">{s}</p></div><b>₹[PRICE]</b></div>'
                 for i, (ic, n, s) in enumerate([('car', 'Airport transfer', 'Private cab, both ways'), ('shield', 'Travel insurance', '2 travellers · cancellation and medical')]))
    adds = card('gift', 'Add-ons', '', ad, right=edit)
    pol = card('file', 'Before you pay', '', note(POLICY, 'good', 'shield', 'Cancellation') +
               f'<button onClick="{{{{ agree }}}}" style="display: flex; gap: 10px; align-items: flex-start; border: 0; background: none; color: var(--text); font-size: 14px; text-align: left; cursor: pointer; padding: 0"><span style="width: 18px; height: 18px; flex: none; margin-top: 2px; border-radius: 5px; border: 1.5px solid {{{{ agBd }}}}; background: {{{{ agBg }}}}; color: {{{{ agTk }}}}; display: grid; place-items: center">{svg("check", 12, 3)}</span>'
               '<span>I have read the itinerary, inclusions and cancellation policy, and the traveller names match the passports.</span></button>')
    body = hero_html + pkg_top(5) + main(trip + trav + adds + pol, aside(pkg_summary(True, True), coupon_card(), pkg_side_notes())) + bar('Back', [('users', '2 Adults', 'Mr Ravi Kumar (lead)')], 'Continue to Payment', 'You pay on the next step')
    logic = """
    const a = S.ag !== false;
    return Object.assign(base, { agree: () => this.setState({ ag: !a }), agBd: a ? th.accent : th.fieldbd, agBg: a ? th.accent : 'transparent', agTk: a ? th.onaccent : 'transparent' });
"""
    return page('P6 · Package: review + coupon', body, logic)


# ---------------------------------------------------------------- P7 PAYMENT
def p7():
    hero_html = hero(DUBAI, 'Dubai · Sat, 12 Dec 2026', 'Secure <em style="color: #E9CF8E">payment</em>')
    band = amount_band('₹[TOTAL]', ['<b style="color: var(--bandtext)">Holiday package</b> · Dubai', 'Sat, 12 Dec 2026 · 2 Adults', 'Booking reference <b style="color: var(--bandtext)">[REF]</b>'])
    methods = f'<div style="display: grid; grid-template-columns: 300px 1fr; gap: 18px; align-items: start"><div style="display: flex; flex-direction: column; gap: 10px">{pay_methods()}</div>{pay_panel()}</div>'
    pay = card('lock', 'Complete your payment', 'Choose how you would like to pay', methods)
    body = hero_html + pkg_top(6) + main(band + pay, aside(pkg_summary(True, True), pkg_side_notes())) + bar('Back', [('lock', 'Secure payment', 'UPI, cards, net banking, wallets')], 'Pay now', 'Secure payment')
    return page('P7 · Package: payment (switch methods)', body, PAY_LOGIC + '    return Object.assign(base, PAY);\n')


# ---------------------------------------------------------------- P8 CONFIRMED
def p8():
    hero_html = hero(DUBAI, 'Booking reference JPP[REF]', 'You\'re going to <em style="color: #E9CF8E">Dubai</em>', 360)
    ban = done_banner('Booking <em style="color: var(--link)">confirmed</em>', 'Dubai · Sat, 12 Dec 2026 · 2 Adults. Your confirmation is on its way to ravi.kumar@example.com.', 'Booking reference', 'JPP[REF]')
    details = card('file', 'Booking details', 'Everything you need for the trip', facts_grid([
        ('Booking reference', 'JPP[REF]'), ('Package', 'Dubai · 5D / 4N'), ('Status', '● Confirmed'),
        ('Departs', 'Sat, 12 Dec 2026'), ('Returns', 'Wed, 16 Dec 2026'), ('Travellers', '2 Adults'),
        ('Add-ons', 'Transfer, insurance'), ('Amount paid', '₹[TOTAL]'), ('Payment', 'UPI')]))
    nxt = card('compass', 'What happens next', '', next_steps([
        ('Your travel documents', 'Flight e-tickets and hotel vouchers reach your email within 24 hours.'),
        ('UAE visa', 'If you asked for visa assistance, our visa desk contacts you today with the document list.'),
        ('Pre-departure call', 'Your trip manager calls 3 days before you fly, with pick-up times and a local contact.')]))
    body = (hero_html + '<section style="max-width: 1240px; margin: -90px auto 0; padding: 0 24px; position: relative; z-index: 2">' + ban + '</section>'
            + main(details + nxt, aside(actions_card('Your booking', [('eye', 'View booking in My Trips', True), ('download', 'Download voucher', False), ('mail', 'Email confirmation', False), ('print', 'Print', False)]),
                                        help_card(), label='Your booking')))
    return page('P8 · Package: booking confirmed', body)


if __name__ == '__main__':
    for name, fn in [('PkgList.html', p1), ('PkgDetails.html', p2), ('PkgDeparture.html', p3), ('PkgTravellers.html', p4),
                     ('PkgAddons.html', p5), ('PkgReview.html', p6), ('PkgPayment.html', p7), ('PkgConfirmed.html', p8)]:
        print('wrote', write(name, fn()))
