"""Buses, B1-B6 (run: python docs/web-redesign/build/build_buses.py).

Search fields, filters, sort options and the three sample buses (times, durations, bus types, facilities,
cancellation type) are the ones in marketplace-services.js (buses). Operators are the file's illustrative
ones. Seat maps, seat counts, point times, fares and ticket numbers come from the operator, so the seat map
is marked as a sample and the rest are placeholders.
"""
from svc_common import *  # noqa: F401,F403

STEPS = ['Search', 'Seats', 'Boarding &amp; drop', 'Passengers', 'Payment', 'Booked']
PHOTO = 'destinations/mumbai-1600.webp'
THUMB = 'destinations/mumbai-480.webp'
BUSES = [  # name, operator, dep, arr, duration, tags, cancellation, kind, types
    ('Premium AC Sleeper', 'Illustrative operator A', '18:30', '08:15', '13h 45m', ['AC', 'Sleeper', 'Live tracking', 'Lower berth'], 'Free cancellation', 'good', ['AC', 'Sleeper']),
    ('Volvo Multi-Axle Seater', 'Illustrative operator B', '20:00', '09:20', '13h 20m', ['AC', 'Seater', 'Charging point', 'Volvo'], 'Partial refund', 'warn', ['AC', 'Seater', 'Volvo']),
    ('Non-AC Sleeper', 'Illustrative operator C', '21:15', '11:45', '14h 30m', ['Non AC', 'Sleeper', 'Upper berth', 'Blanket'], 'Non-refundable', 'muted', ['Non AC', 'Sleeper']),
]
BOARD = [('Lakdikapul', '18:30'), ('Ameerpet', '[TIME]'), ('Kukatpally', '[TIME]'), ('Miyapur', '[TIME]')]
DROP = [('Vashi', '[TIME]'), ('Sion', '[TIME]'), ('Dadar', '[TIME]'), ('Borivali', '08:15')]


def bus_top(step):
    info = (thumb(THUMB, 'Hyderabad → Mumbai', ['Premium AC Sleeper', 'Illustrative operator A'])
            + fact('Departs', 'Fri, 18 Dec · 18:30', 'Arrives Sat 08:15 · 13h 45m') + fact('Passengers', '2', 'Seats L5, L6')
            + change_link('Change bus'))
    return topcard(info, STEPS, step, cols='1.4fr 1.2fr 0.8fr auto')


def bus_leg(dep, arr, dur, big=30):
    return (f'<div style="display: grid; grid-template-columns: auto 1fr auto; gap: 16px; align-items: center">'
            f'<div><p style="font-size: {big}px; font-weight: 800; line-height: 1">{dep}</p><p style="font-size: 13px; color: var(--muted); margin-top: 4px">Hyderabad · Fri</p></div>'
            f'<div style="text-align: center; font-size: 12px; color: var(--muted)"><p style="font-weight: 700">{dur}</p>'
            f'<div style="display: flex; align-items: center; gap: 6px; margin: 6px 0"><span style="width: 8px; height: 8px; border-radius: 50%; border: 2px solid var(--accent)"></span>'
            f'<span style="flex: 1; border-top: 2px dashed var(--fieldbd)"></span><span style="color: var(--link)">{svg("car", 16)}</span><span style="flex: 1; border-top: 2px dashed var(--fieldbd)"></span>'
            f'<span style="width: 8px; height: 8px; border-radius: 50%; background: var(--accent)"></span></div><p>Overnight</p></div>'
            f'<div style="text-align: right"><p style="font-size: {big}px; font-weight: 800; line-height: 1">{arr}</p><p style="font-size: 13px; color: var(--muted); margin-top: 4px">Mumbai · Sat</p></div></div>')


def bus_summary(coupon=False, bp='Ameerpet · [TIME]', dp='Dadar · [TIME]', seats='L5, L6'):
    head = (thumb(THUMB, 'Premium AC Sleeper', ['Illustrative operator A'], 72, 56)
            + '<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px; font-size: 13px">'
            f'<div style="padding: 10px 12px; border-radius: 10px; background: var(--field)"><p style="color: var(--muted)">Boarding</p><b>{bp}</b></div>'
            f'<div style="padding: 10px 12px; border-radius: 10px; background: var(--field)"><p style="color: var(--muted)">Drop</p><b>{dp}</b></div></div>')
    groups = [('Fare Details', [row('Seats ' + seats, '₹[FARE]', 'Lower berths'), row('GST', '₹[TAXES]'), row('Service fee', '₹[FEE]')])]
    if coupon:
        groups.append(('', ['<div style="display: flex; justify-content: space-between; gap: 12px; font-size: 14px"><span style="color: var(--muted)">Coupon [CODE]</span><b style="color: var(--good); white-space: nowrap">− ₹[PRICE]</b></div>']))
    return summary('Your trip', head, groups, total_note='Including GST')


def cancel_note():
    return side_note('Free cancellation', 'Cancel up to [HOURS] hours before departure for a full refund. The operator\'s exact terms are shown before you pay.', 'good', 'shield')


# ---------------------------------------------------------------- B1 RESULTS
def b1():
    hero_html = hero(PHOTO, 'Bus tickets', 'Buses to <em style="color: #E9CF8E">Mumbai</em>', 430,
                     'Compare bus types, departure times, boarding points and onboard facilities.')
    top = search_card([bigf('From', 'Hyderabad', 'Telangana', 'pin'), bigf('To', 'Mumbai', 'Maharashtra', 'pin'),
                       bigf('Travel date', '18 Dec \'26', 'Friday', 'calendar'), bigf('Passengers', '2', 'Up to 9', 'users')],
                      'Search buses', '1.3fr 1.3fr 1fr 0.8fr auto', f'<div style="display: flex; align-items: center; gap: 12px">{caps("Bus type")}{pills("types")}</div>')
    rail = filter_rail([('Bus type', ['AC', 'Non AC', 'Sleeper', 'Seater', 'Volvo'], [], 'check'),
                        ('Departure time', ['Early morning', 'Morning', 'Afternoon', 'Evening', 'Night'], [3], 'chip'),
                        ('Boarding facilities', ['Live tracking', 'Charging point', 'Water bottle', 'Blanket', 'Reading light'], [], 'check'),
                        ('Seat preference', ['Single seat', 'Upper berth', 'Lower berth', 'Women-only seat'], [], 'check'),
                        ('Cancellation', ['Free cancellation', 'Partial refund', 'Non-refundable'], [], 'check')])
    tag = '<span style="display: inline-flex; font-size: 12px; font-weight: 700; padding: 4px 10px; border-radius: 999px; background: var(--field); color: var(--muted)">{{ b.%s }}</span>'
    cardt = ('<sc-for list="{{ buses }}" as="b"><article class="sg-surf sg-lift" style="display: {{ b.show }}; grid-template-columns: 1fr 230px; background: var(--surface); border: 1px solid var(--border); border-radius: 20px; overflow: hidden">'
             '<div style="padding: 20px 22px; display: flex; flex-direction: column; gap: 14px; min-width: 0">'
             f'<div style="display: flex; gap: 14px; align-items: center">{tile("car", 44, 20)}<div><p style="font-size: 12px; font-weight: 800; letter-spacing: .06em; text-transform: uppercase; color: var(--muted)">{{{{ b.op }}}}</p>'
             f'<h3 style="{SERIF}; font-size: 28px; font-weight: 600; line-height: 1">{{{{ b.name }}}}</h3></div></div>'
             '<div style="display: grid; grid-template-columns: auto 1fr auto; gap: 16px; align-items: center">'
             '<div><p style="font-size: 28px; font-weight: 800; line-height: 1">{{ b.dep }}</p><p style="font-size: 13px; color: var(--muted); margin-top: 4px">Hyderabad · Fri</p></div>'
             '<div style="text-align: center; font-size: 12px; color: var(--muted)"><p style="font-weight: 700">{{ b.dur }}</p><div style="border-top: 2px dashed var(--fieldbd); margin: 6px 0"></div><p>[POINTS] boarding points</p></div>'
             '<div style="text-align: right"><p style="font-size: 28px; font-weight: 800; line-height: 1">{{ b.arr }}</p><p style="font-size: 13px; color: var(--muted); margin-top: 4px">Mumbai · Sat</p></div></div>'
             f'<div style="display: flex; gap: 6px; flex-wrap: wrap">{tag % "t0"}{tag % "t1"}{tag % "t2"}{tag % "t3"}</div></div>'
             '<div style="padding: 20px; border-left: 1px solid var(--border); display: flex; flex-direction: column; justify-content: space-between; align-items: flex-end; gap: 6px; text-align: right">'
             f'<p style="font-size: 13px; font-weight: 700; color: {{{{ b.cxc }}}}; display: flex; gap: 6px; align-items: center">{svg("shield", 14)}{{{{ b.cx }}}}</p>'
             '<div><p style="font-size: 12px; color: var(--muted)">Per seat from</p><p style="font-size: 26px; font-weight: 800">₹[PRICE]</p><p style="font-size: 12px; color: var(--muted)">[SEATS] seats left</p></div>'
             + btn('Select seats', 'arrowR', extra='width: 100%') + '</div></article></sc-for>')
    results = (sort_bar('Showing <b>{{ count }}</b> · Hyderabad to Mumbai') + cardt
               + preview_note('Operators, seat maps, boarding points, live seat availability and fares'))
    buses = ', '.join(
        f"{{ name: '{n}', op: '{o}', dep: '{d}', arr: '{a}', dur: '{u}', t0: '{t[0]}', t1: '{t[1]}', t2: '{t[2]}', t3: '{t[3]}', cx: '{cx}', k: '{k}', types: {ty!r} }}"
        for n, o, d, a, u, t, cx, k, ty in BUSES)
    logic = PILL_JS + sort_js(['Recommended', 'Price: low to high', 'Departure: earliest', 'Duration: shortest']) + f"""
    const ty = S.ty || 0, TYPES = ['All buses', 'AC', 'Non AC', 'Sleeper', 'Seater', 'Volvo'];
    const list = [{buses}].map(b => Object.assign({{}}, b, {{ cxc: th[b.k], show: ty === 0 || b.types.includes(TYPES[ty]) ? 'grid' : 'none' }}));
    const n = list.filter(b => b.show === 'grid').length;
    return Object.assign(base, {{ types: pillv(TYPES, ty, 'ty'), sorts: SORTS, buses: list, count: n + (n === 1 ? ' bus' : ' buses') }});
"""
    return page('B1 · Buses: search results (try bus type and sort)', hero_html + top + rail_left(rail, results), logic)


# ---------------------------------------------------------------- B2 SEATS
def deck(hole, title, icon):
    return (f'<div style="flex: 1; border: 1px solid var(--border); border-radius: 18px; padding: 16px">'
            f'<p style="display: flex; justify-content: space-between; align-items: center; font-size: 14px; font-weight: 800; margin-bottom: 12px">{title}<span style="color: var(--muted)">{svg(icon, 20)}</span></p>'
            f'<div style="display: grid; grid-template-columns: 1fr 22px 1fr 1fr; gap: 8px"><sc-for list="{{{{ {hole} }}}}" as="s">'
            '<button onClick="{{ s.pick }}" aria-label="{{ s.lab }}" style="visibility: {{ s.vis }}; height: 72px; border-radius: 10px; border: 1.5px solid {{ s.bd }}; background: {{ s.bg }}; color: {{ s.fg }}; font-size: 12px; font-weight: 800; cursor: {{ s.cur }}; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; padding-bottom: 8px">'
            '<span style="width: 60%; height: 6px; border-radius: 3px; background: {{ s.bd }}; margin-bottom: auto; margin-top: 8px; opacity: .6"></span>{{ s.lab }}</button></sc-for></div></div>')


def b2():
    hero_html = hero(PHOTO, 'Premium AC Sleeper · Illustrative operator A', 'Choose your <em style="color: #E9CF8E">berths</em>')
    legend = '<div style="display: flex; gap: 18px; flex-wrap: wrap; font-size: 13px">' + ''.join(
        f'<span style="display: flex; gap: 8px; align-items: center"><span style="width: 18px; height: 22px; border-radius: 5px; border: 1.5px solid {bd}; background: {bg}"></span>{t}</span>'
        for t, bd, bg in [('Available', 'var(--fieldbd)', 'var(--surface)'), ('Selected', 'var(--accent)', 'var(--accent)'), ('Booked', 'var(--border)', 'var(--field)'), ('Women only', 'var(--warn)', 'var(--warnbg)')]) + '</div>'
    seatmap = card('car', 'Seat map', '2 passengers · pick 2 berths', legend
                   + f'<div style="display: flex; gap: 16px">{deck("lower", "Lower deck", "car")}{deck("upper", "Upper deck", "bed")}</div>'
                   + note('This is a sample sleeper layout. The live seat map, berth fares and which berths are free come from the operator.', 'field', 'info', 'Sample seat map'),
                   right='<p style="font-size: 14px; font-weight: 800">{{ seatsLabel }}</p>')
    bus = card('star', 'About this bus', 'Illustrative operator A', '<div style="display: flex; gap: 8px; flex-wrap: wrap">'
               + ''.join(chip(t, 'field') for t in ['AC', 'Sleeper', 'Live tracking', 'Lower berth', 'Free cancellation']) + '</div>'
               + bus_leg('18:30', '08:15', '13h 45m'))
    body = (hero_html + bus_top(1) + main(seatmap + bus, aside(bus_summary(seats='{{ seatsShort }}'), cancel_note(), trust(), label='Your trip'))
            + bar('Back to buses', [('bed', '{{ seatsLabel }}', 'Lower deck'), ('clock', 'Fri 18 Dec · 18:30', 'Hyderabad → Mumbai')], 'Continue', 'Next: boarding and drop points'))
    logic = """
    const BOOKED = ['L1', 'L2', 'L7', 'L9', 'L14', 'U3', 'U4', 'U10', 'U14', 'U17'], WOMEN = ['L12', 'U6'];
    const picked = S.picked || ['L5', 'L6'];
    const toggle = (id) => { const has = picked.includes(id); this.setState({ picked: has ? picked.filter(x => x !== id) : picked.concat(id).slice(-2) }); };
    const deck = (p) => { const out = []; let n = 1; for (let r = 0; r < 6; r++) { for (let c = 0; c < 4; c++) {
        if (c === 1) { out.push({ lab: '', vis: 'hidden', bd: 'transparent', bg: 'transparent', fg: th.text, cur: 'default', pick: () => {} }); continue; }
        const id = p + n++; const bk = BOOKED.includes(id), w = WOMEN.includes(id), on = picked.includes(id);
        out.push({ lab: id, vis: 'visible', cur: bk ? 'not-allowed' : 'pointer', bd: on ? th.accent : bk ? th.border : w ? th.warn : th.fieldbd,
          bg: on ? th.accent : bk ? th.field : w ? th.warnbg : th.surface, fg: on ? th.onaccent : bk ? th.muted : th.text, pick: bk ? () => {} : () => toggle(id) }); } }
      return out; };
    const k = picked.length;
    return Object.assign(base, { lower: deck('L'), upper: deck('U'), seatsShort: k ? picked.join(', ') : 'none',
      seatsLabel: k === 0 ? 'No berths picked' : (k === 1 ? '1 berth: ' : k + ' berths: ') + picked.join(', ') });
"""
    return page('B2 · Buses: seat map (pick and unpick berths)', body, logic)


# ---------------------------------------------------------------- B3 POINTS
def points(hole, title, sub, icon):
    return card(icon, title, sub, '<div style="display: flex; flex-direction: column; gap: 10px"><sc-for list="{{ ' + hole + ' }}" as="p">'
                '<button onClick="{{ p.pick }}" style="display: flex; align-items: center; gap: 12px; padding: 14px 16px; border-radius: 14px; border: 1.5px solid {{ p.bd }}; background: {{ p.bg }}; color: var(--text); text-align: left; cursor: pointer">'
                '<span style="width: 18px; height: 18px; border-radius: 50%; border: 2px solid {{ p.bd }}; box-shadow: inset 0 0 0 3px var(--surface); background: {{ p.dot }}; flex: none"></span>'
                '<span style="flex: 1"><b style="font-size: 15px">{{ p.name }}</b><br><span style="font-size: 12px; color: var(--muted)">[LANDMARK] · [ADDRESS]</span></span>'
                '<b style="font-size: 16px">{{ p.time }}</b></button></sc-for></div>')


def b3():
    hero_html = hero(PHOTO, 'Premium AC Sleeper · Illustrative operator A', 'Boarding &amp; <em style="color: #E9CF8E">drop</em>')
    two = ('<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 20px">'
           + points('board', 'Boarding point', 'Hyderabad · Fri 18 Dec', 'pin') + points('drop', 'Drop point', 'Mumbai · Sat 19 Dec', 'map') + '</div>')
    tip = note('Be at the boarding point 15 minutes early. The operator shares the bus number and the crew\'s phone number by SMS before departure.', 'field', 'clock', 'Before you board')
    body = (hero_html + bus_top(2) + main(two + tip, aside(bus_summary(bp='{{ bName }}', dp='{{ dName }}'), cancel_note(), trust(), label='Your trip'))
            + bar('Back to seats', [('pin', '{{ bName }}', 'Boarding'), ('map', '{{ dName }}', 'Drop')], 'Continue to Passengers', 'You won\'t be charged yet'))
    logic = f"""
    const bi = S.bi === undefined ? 1 : S.bi, di = S.di === undefined ? 2 : S.di;
    const B = {[list(x) for x in BOARD]!r}, D = {[list(x) for x in DROP]!r};
    const mk = (L, cur, key) => L.map(([name, time], k) => ({{ name, time, bd: cur === k ? th.accent : th.border, bg: cur === k ? th.chip : th.surface, dot: cur === k ? th.accent : 'transparent', pick: () => this.setState({{ [key]: k }}) }}));
    return Object.assign(base, {{ board: mk(B, bi, 'bi'), drop: mk(D, di, 'di'), bName: B[bi][0] + ' · ' + B[bi][1], dName: D[di][0] + ' · ' + D[di][1] }});
"""
    return page('B3 · Buses: boarding and drop points (pick each)', body, logic)


# ---------------------------------------------------------------- B4 PASSENGERS
def b4():
    hero_html = hero(PHOTO, 'Premium AC Sleeper · Illustrative operator A', 'Passenger <em style="color: #E9CF8E">details</em>')
    p1 = lead_block('Berth L5 · Passenger 1', 'Lower berth', grid12(
        field('Full name', 'Ravi Kumar', 6, True, 'As on photo ID'), field('Age', '38', 3, True), field('Gender', 'Male', 3, True, select=True)), 'bed')
    p2 = fold('p2', 'Berth L6 · Passenger 2', 'Anita Kumar · 35 · Female', grid12(
        field('Full name', 'Anita Kumar', 6, True), field('Age', '35', 3, True), field('Gender', 'Female', 3, True, select=True)), 'bed')
    pax = card('users', 'Passengers', 'One passenger for each berth', p1 + p2)
    contact = contact_card('Your m-ticket, bus number and crew contact go here')
    extras = card('shield', 'Travel protection', '', tickbox('ins', 'Add travel insurance for ₹[FEE] per passenger <span style="color: var(--muted)">· covers accidents and lost luggage on this trip</span>')
                  + tickbox('wa', 'Send my ticket and updates on WhatsApp too'))
    body = (hero_html + bus_top(3) + main(pax + contact + extras, aside(bus_summary(True), coupon_card(), trust(), label='Your trip'))
            + bar('Back', [('bed', '2 berths: L5, L6', 'Lower deck'), ('pin', 'Ameerpet → Dadar', 'Fri 18 Dec · 18:30')], 'Continue to Payment', 'Pay by UPI, card, net banking or wallet'))
    logic = fold_js('p2') + tick_js('ins', 'wa', on=('wa',)) + """
    return Object.assign(base, p2V, insV, waV);
"""
    return page('B4 · Buses: passengers and coupon (Passenger 2, ticks)', body, logic)


# ---------------------------------------------------------------- B5 PAYMENT
def b5():
    hero_html = hero(PHOTO, 'Premium AC Sleeper · Illustrative operator A', 'Secure <em style="color: #E9CF8E">payment</em>')
    pay = pay_section('Premium AC Sleeper · Illustrative operator A', ['Hyderabad → Mumbai · Fri 18 Dec · 18:30', 'Berths L5, L6 · 2 passengers'])
    body = (hero_html + bus_top(4) + main(pay, aside(bus_summary(True), cancel_note(), trust(), label='Your trip'))
            + bar('Back', [('lock', 'Secure payment', 'UPI, cards, net banking, wallet')], 'Pay now', 'Secured payment · 256-bit encryption'))
    logic = PAY_LOGIC + """
    return Object.assign(base, PAY);
"""
    return page('B5 · Buses: payment (switch methods)', body, logic)


# ---------------------------------------------------------------- B6 BOOKED
def b6():
    ban = done_banner('Your bus is <em style="color: var(--link)">booked</em>', 'Your m-ticket is on its way to ravi.kumar@example.com and +91 98765 43210.', 'Ticket number', 'JPB[REF]')
    details = card('ticket', 'Ticket details', '', facts_grid([
        ('Ticket number', 'JPB[REF]'), ('Operator PNR', '[PNR]'), ('Bus', 'Premium AC Sleeper'),
        ('Operator', 'Illustrative operator A'), ('Departs', 'Fri, 18 Dec · 18:30'), ('Arrives', 'Sat, 19 Dec · 08:15'),
        ('Boarding', 'Ameerpet · [TIME]'), ('Drop', 'Dadar · [TIME]'), ('Berths', 'L5, L6 · lower deck'),
        ('Passengers', 'Ravi Kumar, Anita Kumar'), ('Cancellation', 'Free until [HOURS] h before'), ('Amount paid', '₹[TOTAL]')]))
    nxt = card('compass', 'Before you travel', '', next_steps([
        ('Bus number and crew contact', 'The operator sends them by SMS a few hours before departure.'),
        ('Reach Ameerpet 15 minutes early', 'Show the m-ticket and a photo ID to the crew.'),
        ('Track your bus', 'Live tracking is on for this bus. Open the booking in My Trips on the day.')]))
    body = done_layout(PHOTO, 'Ticket JPB[REF]', 'See you in <em style="color: #E9CF8E">Mumbai</em>', ban, details, nxt,
                       actions_card('Your ticket', [('download', 'Download m-ticket', True), ('map', 'Track bus', False), ('eye', 'View in My Trips', False), ('x', 'Cancel ticket', False)]),
                       help_card('Running <em style="color: #E9CF8E">late?</em>', 'Our Hyderabad team answers 24×7 and can reach the bus crew for you.'))
    return page('B6 · Buses: ticket booked', body)


if __name__ == '__main__':
    for name, fn in [('BusList.html', b1), ('BusSeats.html', b2), ('BusPoints.html', b3), ('BusPassengers.html', b4), ('BusPayment.html', b5), ('BusBooked.html', b6)]:
        print('wrote', write(name, fn()))
