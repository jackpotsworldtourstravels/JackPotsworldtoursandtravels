"""Tours & Attractions, A1-A5 (run: python docs/web-redesign/build/build_activities.py).

Search fields, experience types, filters, sort options and the three sample experiences (duration, slots,
language, rating band, cancellation) are the ones in marketplace-services.js (activities). Meeting points,
inclusions, slot times, ratings and prices come from the operator, so they are placeholders. Photos show
the city, not the experience.
"""
from svc_common import *  # noqa: F401,F403

STEPS = ['Search', 'Experience', 'Travellers', 'Payment', 'Booked']
PHOTO = 'destinations/dubai-1600.webp'
A = ASSET
EXPS = [  # name, sub, category, duration, slots, language, band, cancellation, photo
    ('City Highlights Guided Tour', 'Illustrative experience · Guided tour', 'Sightseeing', '3 hours', 'Morning and afternoon slots', 'English', 'Excellent 4.5+', 'Free cancellation', 'locations/dubai__burj-khalifa-480.webp'),
    ('Adventure Day Experience', 'Illustrative experience · Outdoor', 'Adventure', 'Full day', 'Morning departure', 'English', 'Very good 4.0+', '', 'locations/dubai__burj-al-arab-480.webp'),
    ('Culture &amp; Food Walk', 'Illustrative experience · Local culture', 'Food experiences', '2 hours', 'Evening slot', 'Hindi', '', 'Free cancellation', 'locations/dubai__al-fahidi-historical-district-480.webp'),
]


def act_top(step):
    info = (thumb('locations/dubai__burj-khalifa-480.webp', 'City Highlights Guided Tour', ['Dubai · Sightseeing', '3 hours · English'])
            + fact('Date', 'Sat, 19 Dec', 'Morning slot · [TIME]') + fact('Travellers', '2 adults', 'Free cancellation')
            + change_link('Change'))
    return topcard(info, STEPS, step, cols='1.5fr 1fr 1fr auto')


def act_summary(coupon=False):
    head = (thumb('locations/dubai__burj-khalifa-480.webp', 'City Highlights Guided Tour', ['Dubai · 3 hours'], 72, 56)
            + '<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px; font-size: 13px">'
            '<div style="padding: 10px 12px; border-radius: 10px; background: var(--field)"><p style="color: var(--muted)">Date</p><b>Sat, 19 Dec</b></div>'
            '<div style="padding: 10px 12px; border-radius: 10px; background: var(--field)"><p style="color: var(--muted)">Slot</p><b>Morning · [TIME]</b></div></div>')
    groups = [('Price Details', [row('Adults × 2', '₹[PRICE]'), row('Taxes &amp; fees', '₹[TAXES]')])]
    if coupon:
        groups.append(('', ['<div style="display: flex; justify-content: space-between; gap: 12px; font-size: 14px"><span style="color: var(--muted)">Coupon [CODE]</span><b style="color: var(--good); white-space: nowrap">− ₹[PRICE]</b></div>']))
    return summary('Your experience', head, groups, total_note='Including taxes')


def cancel_note():
    return side_note('Free cancellation', 'Cancel up to [HOURS] hours before the start for a full refund.', 'good', 'shield')


# ---------------------------------------------------------------- A1 RESULTS
def a1():
    hero_html = hero(PHOTO, 'Tours &amp; attractions', 'Make more of <em style="color: #E9CF8E">Dubai</em>', 430,
                     'City tours, guided experiences, attraction tickets and day trips.')
    top = search_card([bigf('Destination', 'Dubai', 'United Arab Emirates', 'pin'), bigf('Activity date', '19 Dec \'26', 'Saturday', 'calendar'),
                       bigf('Experience type', '{{ catName }}', 'Pick a type below', 'compass'), bigf('Travellers', '2', 'Adults and children', 'users')],
                      'Search experiences', '1.3fr 1fr 1.2fr 0.8fr auto', f'<div style="display: flex; align-items: center; gap: 12px">{caps("Type")}{pills("cats")}</div>')
    rail = filter_rail([('Categories', ['Sightseeing', 'Adventure', 'Theme parks', 'Museums &amp; culture', 'Food experiences', 'Day trips'], [], 'check'),
                        ('Duration', ['Under 2 hours', '2–4 hours', 'Half day', 'Full day'], [], 'chip'),
                        ('Start time', ['Morning', 'Afternoon', 'Evening'], [], 'check'),
                        ('Language', ['English', 'Hindi', 'Local language'], [], 'check'),
                        ('Traveller rating', ['Excellent 4.5+', 'Very good 4.0+'], [], 'check'),
                        ('Cancellation', ['Free cancellation', 'Non-refundable'], [0], 'check')])
    li = lambda ic, h: f'<p style="font-size: 13px; display: flex; gap: 8px; align-items: center"><span style="color: var(--link)">{svg(ic, 15)}</span>{{{{ e.{h} }}}}</p>'
    cardt = ('<div style="display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px"><sc-for list="{{ exps }}" as="e">'
             '<article class="sg-surf sg-lift" style="display: {{ e.show }}; flex-direction: column; background: var(--surface); border: 1px solid var(--border); border-radius: 20px; overflow: hidden">'
             '<div style="position: relative"><img src="{{ e.img }}" alt="" style="width: 100%; height: 170px; object-fit: cover; display: block">'
             '<span style="position: absolute; left: 12px; top: 12px; font-size: 12px; font-weight: 800; padding: 4px 10px; border-radius: 999px; background: #FFFFFF; color: #0B1D35">{{ e.cat }}</span></div>'
             '<div style="padding: 16px 18px; display: flex; flex-direction: column; gap: 8px; flex: 1">'
             '<p style="font-size: 11px; font-weight: 800; letter-spacing: .06em; text-transform: uppercase; color: var(--muted)">{{ e.sub }}</p>'
             f'<h3 style="{SERIF}; font-size: 25px; font-weight: 600; line-height: 1.05">{{{{ e.name }}}}</h3>'
             + li('clock', 'dur') + li('sun', 'slots') + li('globe', 'lang') + li('star', 'band')
             + f'<p style="font-size: 13px; font-weight: 700; color: {{{{ e.cxc }}}}; display: flex; gap: 6px; align-items: center">{svg("shield", 14)}{{{{ e.cx }}}}</p>'
             '<div style="margin-top: auto; padding-top: 12px; border-top: 1px solid var(--border); display: flex; flex-direction: column; gap: 10px">'
             '<p style="display: flex; justify-content: space-between; align-items: baseline"><span style="font-size: 12px; color: var(--muted)">From, per person</span><span style="font-size: 22px; font-weight: 800">₹[PRICE]</span></p>'
             + btn('View experience', 'arrowR', extra='width: 100%') + '</div></div></article></sc-for></div>'
             '<div style="display: {{ emptyShow }}">' + note('There are no sample experiences of this type yet. Once an operator is connected, every type shows its own list.', 'field', 'info', 'Nothing here yet') + '</div>')
    results = (sort_bar('Showing <b>{{ count }}</b> in <b>Dubai</b>') + cardt
               + preview_note('Meeting points, guide languages, inclusions, ticket validity and prices'))
    exps = ', '.join(
        f"{{ name: '{n.replace('&amp;', '&')}', sub: '{s}', cat: '{c}', dur: '{d}', slots: '{sl}', lang: '{lg}', band: '{('Rated ' + b + ' band') if b else 'Not rated yet'}', "
        f"cx: '{cx or 'Non-refundable'}', free: {'true' if cx else 'false'}, img: '{A}{p}' }}"
        for n, s, c, d, sl, lg, b, cx, p in EXPS)
    logic = PILL_JS + sort_js(['Recommended', 'Price: low to high', 'Duration: shortest', 'Rating: highest']) + f"""
    const ct = S.ct || 0, CATS = ['All experiences', 'Sightseeing', 'Adventure', 'Theme parks', 'Museums & culture', 'Food experiences', 'Day trips'];
    const list = [{exps}].map(e => Object.assign({{}}, e, {{ cxc: e.free ? th.good : th.muted, show: ct === 0 || CATS[ct] === e.cat ? 'flex' : 'none' }}));
    const n = list.filter(e => e.show === 'flex').length;
    return Object.assign(base, {{ cats: pillv(CATS, ct, 'ct'), catName: CATS[ct], sorts: SORTS, exps: list, emptyShow: n ? 'none' : 'block', count: n + (n === 1 ? ' experience' : ' experiences') }});
"""
    return page('A1 · Tours &amp; attractions: results (try the experience types and sort)', hero_html + top + rail_left(rail, results), logic)


# ---------------------------------------------------------------- A2 EXPERIENCE
def a2():
    hero_html = hero(PHOTO, 'Illustrative experience · Guided tour', 'City Highlights <em style="color: #E9CF8E">Guided Tour</em>', 380, 'Dubai · Sightseeing · 3 hours · English')
    pics = ['locations/dubai__burj-khalifa-480.webp', 'locations/dubai__dubai-fountain-480.webp', 'locations/dubai__dubai-frame-480.webp', 'locations/dubai__the-dubai-mall-480.webp']
    gallery = ('<div style="display: grid; grid-template-columns: 2fr 1fr 1fr; grid-template-rows: 150px 150px; gap: 10px; border-radius: 18px; overflow: hidden">'
               f'<img src="{A}{pics[0]}" alt="" style="grid-row: span 2; width: 100%; height: 100%; object-fit: cover">'
               + ''.join(f'<img src="{A}{p}" alt="" style="width: 100%; height: 100%; object-fit: cover">' for p in pics[1:])
               + '<div style="display: grid; place-items: center; background: var(--field); color: var(--muted); font-size: 13px; font-weight: 700; text-align: center; padding: 10px">Photos of the stops<br>from the operator</div></div>')
    over = card('compass', 'About this experience', 'Illustrative experience · Guided tour', gallery + facts_grid([
        ('Duration', '3 hours'), ('Slots', 'Morning and afternoon'), ('Language', 'English'),
        ('Category', 'Sightseeing'), ('Meeting point', '[MEETING POINT]'), ('Cancellation', 'Free cancellation')]))
    inc = card('check', 'What\'s included', 'The operator lists the stops, tickets and transport',
               '<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 14px">'
               + note('[INCLUSIONS]', 'good', 'check', 'Included') + note('[EXCLUSIONS]', 'warn', 'x', 'Not included') + '</div>'
               + note('Meeting point, guide language, inclusions and ticket validity are confirmed by the operator before you pay.', 'field', 'info', 'Good to know'))
    book = (f'<div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 20px; display: flex; flex-direction: column; gap: 14px; animation-delay: .3s">'
            '<p><span style="font-size: 12px; color: var(--muted)">From</span> <span style="font-size: 28px; font-weight: 800">₹[PRICE]</span> <span style="font-size: 14px; color: var(--muted)">/ person</span></p>'
            + caps('Pick a date')
            + '<div style="display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px"><sc-for list="{{ dates }}" as="d"><button onClick="{{ d.pick }}" style="border: 1.5px solid {{ d.bd }}; background: {{ d.bg }}; color: var(--text); border-radius: 12px; padding: 8px 4px; cursor: pointer">'
            '<p style="font-size: 11px; color: var(--muted)">{{ d.day }}</p><p style="font-size: 15px; font-weight: 800">{{ d.n }}</p></button></sc-for></div>'
            + caps('Pick a slot')
            + '<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px"><sc-for list="{{ slots }}" as="s"><button onClick="{{ s.pick }}" style="border: 1.5px solid {{ s.bd }}; background: {{ s.bg }}; color: var(--text); border-radius: 12px; padding: 10px; cursor: pointer; text-align: left">'
            '<b style="font-size: 14px">{{ s.label }}</b><br><span style="font-size: 12px; color: var(--muted)">Starts [TIME]</span></button></sc-for></div>'
            + counter('Adults', 'Age 12 or above', 'ad', 'adDec', 'adInc') + counter('Children', 'Age 3 to 11', 'ch', 'chDec', 'chInc')
            + btn('Book now', 'arrowR', big=True, extra='width: 100%')
            + '<p style="font-size: 12px; color: var(--muted); text-align: center">{{ pickNote }}</p></div>')
    body = (hero_html + act_top(1) + main(over + inc, aside(book, cancel_note(), trust(), label='Book this experience')))
    logic = """
    const di = S.di === undefined ? 1 : S.di, sl = S.sl || 0, ad = S.ad || 2, ch = S.ch || 0;
    const D = [['Fri', '18'], ['Sat', '19'], ['Sun', '20'], ['Mon', '21'], ['Tue', '22']], SL = ['Morning', 'Afternoon'];
    return Object.assign(base, { ad, ch, adDec: () => this.setState({ ad: Math.max(1, ad - 1) }), adInc: () => this.setState({ ad: Math.min(15, ad + 1) }),
      chDec: () => this.setState({ ch: Math.max(0, ch - 1) }), chInc: () => this.setState({ ch: Math.min(10, ch + 1) }),
      dates: D.map(([day, n], k) => ({ day, n, bd: di === k ? th.accent : th.border, bg: di === k ? th.chip : th.surface, pick: () => this.setState({ di: k }) })),
      slots: SL.map((label, k) => ({ label, bd: sl === k ? th.accent : th.border, bg: sl === k ? th.chip : th.surface, pick: () => this.setState({ sl: k }) })),
      pickNote: D[di][0] + ' ' + D[di][1] + ' Dec · ' + SL[sl] + ' · ' + (ad + ch) + ' travellers' });
"""
    return page('A2 · Tours &amp; attractions: experience (pick date, slot, travellers)', body, logic)


# ---------------------------------------------------------------- A3 TRAVELLERS
def a3():
    hero_html = hero(PHOTO, 'City Highlights Guided Tour · Dubai', 'Traveller <em style="color: #E9CF8E">details</em>')
    lead = lead_block('Lead traveller', 'Gets the voucher', grid12(
        field('Full name', 'Ravi Kumar', 6, True, 'As on passport'), field('Nationality', 'Indian', 3, True, select=True), field('Age', '38', 3, True),
        field('Email', 'ravi.kumar@example.com', 6, True, icon='mail'), field('Mobile (WhatsApp)', '+91 98765 43210', 6, True, icon='phone')))
    t2 = fold('t2', 'Traveller 2', 'Anita Kumar · 35', grid12(field('Full name', 'Anita Kumar', 6, True), field('Nationality', 'Indian', 3, True, select=True), field('Age', '35', 3, True)))
    trav = card('users', 'Travellers', 'Names as on passport: some attractions check ID at entry', lead + t2)
    stay = card('hotel', 'Where are you staying?', 'Optional · helps the operator if pickup is offered',
                grid12(field('Hotel or address in Dubai', '', 12, False, 'Hotel name or area'))
                + tickbox('wa', 'Send the voucher and updates on WhatsApp too'))
    body = (hero_html + act_top(2) + main(trav + stay, aside(act_summary(True), coupon_card(), cancel_note(), label='Your experience'))
            + bar('Back to experience', [('compass', 'City Highlights Guided Tour', 'Sat 19 Dec · Morning'), ('users', '2 Travellers', 'Adults')], 'Continue to Payment', 'Free cancellation until [HOURS] h before'))
    logic = fold_js('t2') + tick_js('wa', on=('wa',)) + """
    return Object.assign(base, t2V, waV);
"""
    return page('A3 · Tours &amp; attractions: travellers and coupon (Traveller 2, WhatsApp tick)', body, logic)


# ---------------------------------------------------------------- A4 PAYMENT
def a4():
    hero_html = hero(PHOTO, 'City Highlights Guided Tour · Dubai', 'Secure <em style="color: #E9CF8E">payment</em>')
    pay = pay_section('City Highlights Guided Tour', ['Dubai · Sat 19 Dec · Morning slot', '2 adults · English guide'])
    body = (hero_html + act_top(3) + main(pay, aside(act_summary(True), cancel_note(), trust(), label='Your experience'))
            + bar('Back', [('lock', 'Secure payment', 'UPI, cards, net banking, wallet')], 'Pay now', 'Secured payment · 256-bit encryption'))
    logic = PAY_LOGIC + """
    return Object.assign(base, PAY);
"""
    return page('A4 · Tours &amp; attractions: payment (switch methods)', body, logic)


# ---------------------------------------------------------------- A5 BOOKED
def a5():
    ban = done_banner('You\'re <em style="color: var(--link)">all set</em>', 'Your voucher is on its way to ravi.kumar@example.com and WhatsApp. Signed in? It is also in My Trips.', 'Booking ID', 'JPA[REF]')
    details = card('ticket', 'Booking details', '', facts_grid([
        ('Booking ID', 'JPA[REF]'), ('Experience', 'City Highlights Guided Tour'), ('City', 'Dubai'),
        ('Date', 'Sat, 19 Dec 2026'), ('Slot', 'Morning · [TIME]'), ('Travellers', '2 adults'),
        ('Meeting point', '[MEETING POINT]'), ('Language', 'English'), ('Amount paid', '₹[TOTAL]')]))
    nxt = card('compass', 'On the day', '', next_steps([
        ('Show your voucher', 'On your phone or printed, at the meeting point.'),
        ('Be there 15 minutes early', 'Tours leave on time. The operator\'s contact is on the voucher.'),
        ('Plans changed?', 'Free cancellation until [HOURS] hours before the start. Open the booking in My Trips.')]))
    body = done_layout(PHOTO, 'Booking ID JPA[REF]', 'Enjoy <em style="color: #E9CF8E">Dubai</em>', ban, details, nxt,
                       actions_card('Your booking', [('download', 'Download voucher', True), ('eye', 'View in My Trips', False), ('mail', 'Email voucher', False), ('x', 'Cancel booking', False)]),
                       help_card('Questions on <em style="color: #E9CF8E">the day?</em>', 'Our Hyderabad team answers 24×7 and can reach the operator for you.'))
    return page('A5 · Tours &amp; attractions: booking confirmed', body)


if __name__ == '__main__':
    for name, fn in [('ActList.html', a1), ('ActDetails.html', a2), ('ActTravellers.html', a3), ('ActPayment.html', a4), ('ActBooked.html', a5)]:
        print('wrote', write(name, fn()))
