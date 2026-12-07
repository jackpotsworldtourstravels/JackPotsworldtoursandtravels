"""Cabs & Transfers, C1-C5 (run: python docs/web-redesign/build/build_cabs.py).

Trip types, search fields, filters, sort options and the three sample fleet categories (seats, bags, facilities,
cancellation type) are the ones in marketplace-services.js (cabs). The final fare depends on the route, tolls,
parking, waiting and the supplier's quote, and the vehicle model and driver are assigned by the supplier, so
those are placeholders.
"""
from svc_common import *  # noqa: F401,F403

STEPS = ['Search', 'Ride details', 'Review', 'Payment', 'Booked']
PHOTO = 'destinations/hyderabad-1600.webp'
CABS = [  # name, seats, bags, tags, cancellation, colour
    ('Comfort Sedan', '4 seats', '2 bags', ['Sedan', 'AC', 'Airport pickup'], 'Free cancellation', 'good'),
    ('Premium SUV', '6 seats', '4 bags', ['SUV', 'AC', 'Extra luggage'], 'Pay later', 'good'),
    ('Executive Hatchback', '4 seats', '1 bag', ['Hatchback', 'AC', 'One way'], 'Non-refundable', 'muted'),
]


def cab_top(step):
    info = (f'<div style="display: flex; gap: 14px; align-items: center">{tile("car", 68, 30, radius=14)}<div><p style="font-size: 17px; font-weight: 800">Comfort Sedan</p>'
            '<p style="font-size: 13px; color: var(--muted)">4 seats · 2 bags · AC</p><p style="font-size: 13px; color: var(--muted)">Airport transfer</p></div></div>'
            + fact('Pickup', 'Fri, 18 Dec · 07:30', 'Rajiv Gandhi Intl. Airport') + fact('Drop', 'Banjara Hills', 'Hyderabad · 2 passengers')
            + change_link('Modify search'))
    return topcard(info, STEPS, step, cols='1.3fr 1.1fr 1fr auto')


def route(big=False):
    fs = 17 if big else 14
    return (f'<div style="display: grid; grid-template-columns: 20px 1fr; gap: 4px 12px; font-size: {fs}px">'
            '<span style="width: 12px; height: 12px; border-radius: 50%; border: 3px solid var(--accent); margin-top: 4px"></span>'
            '<div><b>Rajiv Gandhi International Airport (HYD)</b><p style="font-size: 12px; color: var(--muted)">Arrivals · Fri 18 Dec · 07:30</p></div>'
            '<span style="width: 2px; height: 22px; background: var(--fieldbd); margin-left: 5px"></span><span></span>'
            '<span style="width: 12px; height: 12px; border-radius: 3px; background: var(--accent); margin-top: 4px"></span>'
            '<div><b>Banjara Hills, Hyderabad</b><p style="font-size: 12px; color: var(--muted)">Drop at the address you give</p></div></div>')


def cab_summary(coupon=False):
    head = (f'<div style="display: flex; gap: 12px; align-items: center">{tile("car", 46, 22)}<div><p style="font-size: 16px; font-weight: 800">Comfort Sedan</p>'
            '<p style="font-size: 12px; color: var(--muted)">4 seats · 2 bags · model assigned by the supplier</p></div></div>' + route())
    groups = [('Fare Details', [row('Base fare', '₹[FARE]', 'Airport transfer'), row('Child seat', '₹[FEE]'), row('GST', '₹[TAXES]'),
                                row('Tolls &amp; parking', 'As per actuals', 'Paid to the driver')])]
    if coupon:
        groups.append(('', ['<div style="display: flex; justify-content: space-between; gap: 12px; font-size: 14px"><span style="color: var(--muted)">Coupon [CODE]</span><b style="color: var(--good); white-space: nowrap">− ₹[PRICE]</b></div>']))
    return summary('Your ride', head, groups, total_note='Estimated. Tolls, parking and extra waiting are paid as per actuals')


def cancel_note():
    return side_note('Free cancellation', 'Cancel up to [HOURS] hours before pickup for a full refund.', 'good', 'shield')


# ---------------------------------------------------------------- C1 RESULTS
def c1():
    hero_html = hero(PHOTO, 'Cabs &amp; transfers', 'Go door <em style="color: #E9CF8E">to door</em>', 430,
                     'Airport transfers, local rentals, one-way trips and round trips.')
    drop = ('<div style="padding: 12px 16px; border: 1px solid var(--fieldbd); border-radius: 16px; background: var(--surface); min-width: 0">'
            f'<p style="display: flex; gap: 6px; align-items: center; font-size: 11px; font-weight: 800; letter-spacing: .1em; text-transform: uppercase; color: var(--muted)"><span style="color: var(--link)">{svg("pin", 16)}</span>{{{{ dropLabel }}}}</p>'
            '<p style="font-size: 20px; font-weight: 800; line-height: 1.2; margin-top: 4px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis">{{ dropValue }}</p>'
            '<p style="font-size: 12px; color: var(--muted)">{{ dropSub }}</p></div>')
    top = search_card([bigf('Pickup location', '{{ pickValue }}', '{{ pickSub }}', 'pin'), drop, bigf('Pickup date &amp; time', '18 Dec · 07:30', 'Friday', 'calendar'), bigf('Passengers', '2', 'Up to 12', 'users')],
                      'Search cabs', '1.4fr 1.3fr 1fr 0.7fr auto', f'<div style="display: flex; align-items: center; gap: 12px">{caps("Trip type")}{pills("trips")}</div>', margin=-110)
    top = top.replace('<div style="display: grid; grid-template-columns: 1.4fr', '<div style="order: 2; display: grid; grid-template-columns: 1.4fr', 1)
    rail = filter_rail([('Vehicle type', ['Hatchback', 'Sedan', 'SUV', 'Premium', 'Tempo Traveller'], [], 'check'),
                        ('Seats', ['4 seats', '5 seats', '6 seats', '7+ seats'], [], 'chip'),
                        ('Facilities', ['AC', 'Extra luggage', 'Child seat', 'Wheelchair accessible'], [0], 'check'),
                        ('Trip features', ['Airport pickup', 'One way', 'Round trip', 'Hourly'], [0], 'check'),
                        ('Cancellation', ['Free cancellation', 'Pay later', 'Non-refundable'], [], 'check')])
    tag = '<span style="display: inline-flex; font-size: 12px; font-weight: 700; padding: 4px 10px; border-radius: 999px; background: var(--field); color: var(--muted)">{{ c.%s }}</span>'
    cardt = ('<sc-for list="{{ cabs }}" as="c"><article class="sg-surf sg-lift" style="display: grid; grid-template-columns: 150px 1fr 230px; background: var(--surface); border: 1px solid var(--border); border-radius: 20px; overflow: hidden">'
             f'<div style="background: var(--chip); color: var(--link); display: grid; place-items: center">{svg("car", 64, 1.4)}</div>'
             '<div style="padding: 20px 22px; display: flex; flex-direction: column; gap: 10px; min-width: 0">'
             '<p style="font-size: 12px; font-weight: 800; letter-spacing: .06em; text-transform: uppercase; color: var(--muted)">Illustrative fleet category</p>'
             f'<h3 style="{SERIF}; font-size: 30px; font-weight: 600; line-height: 1">{{{{ c.name }}}}</h3>'
             f'<p style="font-size: 14px; display: flex; gap: 16px"><span style="display: flex; gap: 6px; align-items: center"><span style="color: var(--link)">{svg("users", 16)}</span>{{{{ c.seats }}}}</span>'
             f'<span style="display: flex; gap: 6px; align-items: center"><span style="color: var(--link)">{svg("package", 16)}</span>{{{{ c.bags }}}}</span></p>'
             f'<div style="display: flex; gap: 6px; flex-wrap: wrap">{tag % "t0"}{tag % "t1"}{tag % "t2"}</div>'
             '<p style="font-size: 12px; color: var(--muted)">Make and model are confirmed by the supplier</p></div>'
             '<div style="padding: 20px; border-left: 1px solid var(--border); display: flex; flex-direction: column; justify-content: space-between; align-items: flex-end; gap: 6px; text-align: right">'
             f'<p style="font-size: 13px; font-weight: 700; color: {{{{ c.cxc }}}}; display: flex; gap: 6px; align-items: center">{svg("shield", 14)}{{{{ c.cx }}}}</p>'
             '<div><p style="font-size: 12px; color: var(--muted)">Estimated fare</p><p style="font-size: 26px; font-weight: 800">₹[FARE]</p><p style="font-size: 12px; color: var(--muted)">+ tolls &amp; parking as per actuals</p></div>'
             + btn('Select cab', 'arrowR', extra='width: 100%') + '</div></article></sc-for>')
    results = (sort_bar('Showing <b>3 cab types</b> · {{ tripName }}') + cardt
               + preview_note('Exact fares, vehicle models and driver details'))
    cabs = ', '.join(f"{{ name: '{n}', seats: '{s}', bags: '{b}', t0: '{t[0]}', t1: '{t[1]}', t2: '{t[2]}', cx: '{cx}', k: '{k}' }}" for n, s, b, t, cx, k in CABS)
    logic = PILL_JS + sort_js(['Recommended', 'Price: low to high', 'Capacity: high to low']) + f"""
    const tr = S.tr || 0, TRIPS = ['Airport transfer', 'One way', 'Round trip', 'Hourly rental', 'Outstation'];
    const DROP = [['Drop location', 'Banjara Hills', 'Hyderabad'], ['Drop location', 'Banjara Hills', 'Hyderabad'], ['Return', '18 Dec · 21:00', 'Back to the pickup point'],
      ['Package', '[HOURS] hrs · [KM] km', 'Extra hours and km charged as per actuals'], ['Destination', 'Warangal', 'Telangana · outstation']];
    const PICK = tr === 0 ? ['Rajiv Gandhi Intl. Airport', 'Hyderabad (HYD) · Arrivals'] : ['Gachibowli', 'Hyderabad'];
    return Object.assign(base, {{ trips: pillv(TRIPS, tr, 'tr'), tripName: TRIPS[tr], sorts: SORTS, pickValue: PICK[0], pickSub: PICK[1],
      dropLabel: DROP[tr][0], dropValue: DROP[tr][1], dropSub: DROP[tr][2],
      cabs: [{cabs}].map(c => Object.assign({{}}, c, {{ cxc: th[c.k] }})) }});
"""
    return page('C1 · Cabs: search results (try the trip types and sort)', hero_html + top + rail_left(rail, results), logic)


# ---------------------------------------------------------------- C2 RIDE DETAILS
def c2():
    hero_html = hero(PHOTO, 'Comfort Sedan · Airport transfer', 'Ride <em style="color: #E9CF8E">details</em>')
    pick = card('plane', 'Pickup', 'Rajiv Gandhi International Airport (HYD) · Fri 18 Dec · 07:30', grid12(
        field('Flight number', '', 4, True, 'e.g. 6E 123', icon='plane', note='We track it and adjust the pickup if it lands late'),
        field('Pickup point', 'Arrivals · domestic', 4, True, select=True), field('Name board for the driver', 'Ravi Kumar', 4, False))
        + note('The driver waits [MINUTES] minutes after landing at no charge. Waiting after that is paid as per actuals.', 'field', 'clock'))
    dropc = card('pin', 'Drop', 'Banjara Hills, Hyderabad', grid12(field('Drop address', '', 12, True, 'House or building, road, landmark')))
    extras = card('package', 'Extras', 'Added to the fare and shown in your summary',
                  tickbox('child', 'Child seat <span style="color: var(--muted)">· ₹[FEE]</span>') + tickbox('lug', 'Extra luggage space <span style="color: var(--muted)">· ₹[FEE]</span>')
                  + tickbox('wc', 'Wheelchair accessible vehicle <span style="color: var(--muted)">· subject to availability</span>'))
    rider = card('user', 'Passenger', 'The driver calls this number', lead_block('Lead passenger', '2 passengers', grid12(
        field('Full name', 'Ravi Kumar', 6, True), field('Mobile', '+91 98765 43210', 6, True, icon='phone'),
        field('Email', 'ravi.kumar@example.com', 6, True, icon='mail'), field('Note for the driver', '', 6, False, 'Optional'))))
    body = (hero_html + cab_top(1) + main(pick + dropc + extras + rider, aside(cab_summary(), cancel_note(), trust(), label='Your ride'))
            + bar('Back to cabs', [('car', 'Comfort Sedan', '4 seats · 2 bags'), ('clock', 'Fri 18 Dec · 07:30', 'Airport → Banjara Hills')], 'Continue to Review', 'You won\'t be charged yet', total='₹[TOTAL]', total_label='Estimated fare'))
    logic = tick_js('child', 'lug', 'wc', on=('child',)) + """
    return Object.assign(base, childV, lugV, wcV);
"""
    return page('C2 · Cabs: ride details and extras (try the ticks)', body, logic)


# ---------------------------------------------------------------- C3 REVIEW
def c3():
    hero_html = hero(PHOTO, 'Comfort Sedan · Airport transfer', 'Review your <em style="color: #E9CF8E">ride</em>')
    trip = card('map', 'Your trip', 'Airport transfer · 2 passengers', route(True)
                + '<div style="display: flex; gap: 8px; flex-wrap: wrap">' + chip('Flight 6E [FLIGHT NO]', 'field') + chip('Name board: Ravi Kumar', 'field') + chip('Child seat') + '</div>', right=change_link())
    cab = card('car', 'Comfort Sedan', 'Illustrative fleet category', facts_grid([('Seats', '4'), ('Bags', '2'), ('Facilities', 'AC'),
                                                                                  ('Vehicle', 'Model assigned by the supplier'), ('Driver', 'Shared before pickup'), ('Passenger', 'Ravi Kumar')]))
    rules = card('file', 'Fare rules', '', '<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 14px">'
                 + note('Base fare, driver allowance, GST and the child seat.', 'good', 'check', 'Included')
                 + note('Tolls, parking and waiting beyond [MINUTES] minutes, paid to the driver as per actuals.', 'warn', 'alert', 'Not included') + '</div>'
                 + tickbox('agree', 'I agree to the fare rules and the cancellation policy.'))
    body = (hero_html + cab_top(2) + main(trip + cab + rules, aside(cab_summary(True), coupon_card(), trust(), label='Your ride'))
            + bar('Back', [('car', 'Comfort Sedan', '4 seats · 2 bags'), ('clock', 'Fri 18 Dec · 07:30', 'Airport → Banjara Hills')], 'Continue to Payment', 'Free cancellation until [HOURS] h before pickup'))
    logic = tick_js('agree', on=('agree',)) + """
    return Object.assign(base, agreeV);
"""
    return page('C3 · Cabs: review and coupon (try the terms tick)', body, logic)


# ---------------------------------------------------------------- C4 PAYMENT
def c4():
    hero_html = hero(PHOTO, 'Comfort Sedan · Airport transfer', 'Secure <em style="color: #E9CF8E">payment</em>')
    pay = pay_section('Comfort Sedan · Airport transfer', ['Rajiv Gandhi Intl. Airport → Banjara Hills', 'Fri 18 Dec · 07:30 · 2 passengers'])
    body = (hero_html + cab_top(3) + main(pay, aside(cab_summary(True), cancel_note(), trust(), label='Your ride'))
            + bar('Back', [('lock', 'Secure payment', 'UPI, cards, net banking, wallet')], 'Pay now', 'Secured payment · 256-bit encryption'))
    logic = PAY_LOGIC + """
    return Object.assign(base, PAY);
"""
    return page('C4 · Cabs: payment (switch methods)', body, logic)


# ---------------------------------------------------------------- C5 BOOKED
def c5():
    ban = done_banner('Your cab is <em style="color: var(--link)">booked</em>', 'Driver and vehicle details reach +91 98765 43210 before pickup. Signed in? The booking is in My Trips.', 'Booking ID', 'JPC[REF]')
    details = card('car', 'Booking details', '', facts_grid([
        ('Booking ID', 'JPC[REF]'), ('Cab', 'Comfort Sedan'), ('Trip', 'Airport transfer'),
        ('Pickup', 'Fri, 18 Dec · 07:30'), ('From', 'Rajiv Gandhi Intl. Airport'), ('To', 'Banjara Hills'),
        ('Driver', '[DRIVER] · [PHONE]'), ('Vehicle number', '[VEHICLE NO]'), ('Amount paid', '₹[TOTAL]')]))
    nxt = card('compass', 'On the day', '', next_steps([
        ('Driver details by SMS', 'The driver\'s name, phone and vehicle number are sent [HOURS] hours before pickup.'),
        ('Meet at Arrivals', 'The driver waits with a name board. We track flight 6E [FLIGHT NO] and adjust for delays.'),
        ('Tolls and parking', 'Pay these to the driver as per actuals. Ask for receipts.')]))
    body = done_layout(PHOTO, 'Booking ID JPC[REF]', 'Your ride is <em style="color: #E9CF8E">set</em>', ban, details, nxt,
                       actions_card('Your ride', [('download', 'Download voucher', True), ('map', 'Track driver', False), ('eye', 'View in My Trips', False), ('x', 'Cancel ride', False)]),
                       help_card('Flight <em style="color: #E9CF8E">delayed?</em>', 'Our Hyderabad team answers 24×7 and can move your pickup.'))
    return page('C5 · Cabs: ride booked', body)


if __name__ == '__main__':
    for name, fn in [('CabList.html', c1), ('CabDetails.html', c2), ('CabReview.html', c3), ('CabPayment.html', c4), ('CabBooked.html', c5)]:
        print('wrote', write(name, fn()))
