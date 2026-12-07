"""Villas & Homestays, VL1-VL6 (run: python docs/web-redesign/build/build_villas.py).

Search fields, filters, sort options and the three sample stays are the ones in marketplace-services.js
(villas). Rates, ratings, times and house-rule answers come from the supplier, so they are placeholders.
Photos show the area: property photos come from the supplier once it is connected.
"""
from svc_common import *  # noqa: F401,F403

STEPS = ['Search', 'Property', 'Guest details', 'Review', 'Payment', 'Booked']
PHOTO = 'destinations/goa-1600.webp'
A = ASSET
STAYS = [  # name, where, size, type, photo, tags, cancellation, rating bucket
    ('Private Garden Villa', 'Illustrative property · Goa', '3 bedrooms · Entire villa', 'Villa', 'destinations/goa-480.webp',
     ['Private pool', 'Garden view', 'Instant book'], 'Free cancellation', 'Excellent 4.5+'),
    ('Sea View Apartment', 'Illustrative property · Coastal destination', '2 bedrooms · Apartment', 'Apartment', 'locations/goa__palolem-beach-480.webp',
     ['Sea view', 'Entire property', 'Wi-Fi'], 'Free cancellation', 'Very good 4.0+'),
    ('Boutique Homestay', 'Illustrative property · City centre', '1 bedroom · Homestay', 'Homestay', 'locations/goa__basilica-of-bom-jesus-480.webp',
     ['Breakfast included', 'City view', 'Family friendly'], '', 'Good 3.5+'),
]


def stay_top(step):
    info = (thumb('destinations/goa-480.webp', 'Private Garden Villa', ['Goa · Entire villa', '3 bedrooms'])
            + fact('Dates', '18 Dec – 21 Dec', '3 nights') + fact('Guests', '4 guests', 'Entire villa')
            + change_link('Modify search'))
    return topcard(info, STEPS, step, cols='1.4fr 1fr 1fr auto')


def stay_summary(coupon=False):
    head = (thumb('destinations/goa-480.webp', 'Private Garden Villa', ['Goa · Entire villa'], 72, 56)
            + '<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px; font-size: 13px">'
            '<div style="padding: 10px 12px; border-radius: 10px; background: var(--field)"><p style="color: var(--muted)">Check-in</p><b>Fri, 18 Dec</b></div>'
            '<div style="padding: 10px 12px; border-radius: 10px; background: var(--field)"><p style="color: var(--muted)">Check-out</p><b>Mon, 21 Dec</b></div></div>')
    groups = [('Price Details', [row('₹[PRICE] × 3 nights', '₹[PRICE]'), row('Taxes &amp; fees', '₹[TAXES]')])]
    if coupon:
        groups.append(('', ['<div style="display: flex; justify-content: space-between; gap: 12px; font-size: 14px"><span style="color: var(--muted)">Coupon [CODE]</span><b style="color: var(--good); white-space: nowrap">− ₹[PRICE]</b></div>']))
    return summary('Your stay', head, groups, total_note='For 3 nights, including taxes')


def cancel_note():
    return side_note('Free cancellation', 'Cancel before [DATE] for a full refund. The host\'s exact terms are shown before you pay.', 'good', 'shield')


# ---------------------------------------------------------------- VL1 RESULTS
def vl1():
    hero_html = hero(PHOTO, 'Villas &amp; homestays', 'Stay your <em style="color: #E9CF8E">own way</em>', 430,
                     'Villas, apartments, resorts and homestays for every kind of stay.')
    top = search_card([bigf('City, area or property', 'Goa', 'India', 'pin'), bigf('Check-in', '18 Dec \'26', 'Friday', 'calendar'),
                       bigf('Check-out', '21 Dec \'26', 'Monday · 3 nights', 'calendar'), bigf('Guests', '4 guests', 'Adults and children', 'users')],
                      'Search stays', '1.5fr 1fr 1fr 1fr auto', f'<div style="display: flex; align-items: center; gap: 12px">{caps("Property type")}{pills("types")}</div>')
    rail = filter_rail([('Property type', ['Villa', 'Apartment', 'Resort', 'Homestay', 'Farm stay'], [], 'check'),
                        ('Price per night', ['Under ₹2,000', '₹2,000–₹4,000', '₹4,000–₹7,000', '₹7,000–₹12,000', '₹12,000+'], [], 'check'),
                        ('Guest rating', ['Excellent 4.5+', 'Very good 4.0+', 'Good 3.5+'], [], 'check'),
                        ('Room amenities', ['Kitchenette', 'Jacuzzi', 'Bathtub', 'Private pool', 'Fireplace'], [3], 'chip'),
                        ('Room views', ['Garden view', 'City view', 'Sea view', 'Pool view'], [], 'chip'),
                        ('Booking preferences', ['Instant book', 'Entire property', 'Great deals'], [], 'check'),
                        ('House rules', ['Self check-in', 'Pets allowed', 'Family friendly', 'Smoking allowed'], [], 'check'),
                        ('Cancellation', ['Free cancellation', 'Non-refundable'], [0], 'check')])
    tag = '<span style="display: inline-flex; font-size: 12px; font-weight: 700; padding: 4px 10px; border-radius: 999px; background: var(--field); color: var(--muted)">{{ p.%s }}</span>'
    cardt = ('<sc-for list="{{ stays }}" as="p"><article class="sg-surf sg-lift" style="display: {{ p.show }}; grid-template-columns: 250px 1fr 210px; background: var(--surface); border: 1px solid var(--border); border-radius: 20px; overflow: hidden">'
             '<div style="position: relative"><img src="{{ p.img }}" alt="" style="width: 100%; height: 100%; min-height: 220px; object-fit: cover; display: block">'
             '<span style="position: absolute; left: 12px; top: 12px; font-size: 12px; font-weight: 800; padding: 4px 10px; border-radius: 999px; background: #FFFFFF; color: #0B1D35">{{ p.type }}</span></div>'
             '<div style="padding: 20px 22px; display: flex; flex-direction: column; gap: 10px; min-width: 0">'
             '<p style="font-size: 12px; font-weight: 800; letter-spacing: .06em; text-transform: uppercase; color: var(--muted)">{{ p.where }}</p>'
             f'<h3 style="{SERIF}; font-size: 30px; font-weight: 600; line-height: 1">{{{{ p.name }}}}</h3>'
             f'<p style="font-size: 14px; display: flex; gap: 8px; align-items: center"><span style="color: var(--link)">{svg("bed", 16)}</span>{{{{ p.size }}}}</p>'
             f'<div style="display: flex; gap: 6px; flex-wrap: wrap">{tag % "t0"}{tag % "t1"}{tag % "t2"}</div>'
             f'<p style="font-size: 13px; font-weight: 700; color: {{{{ p.cxc }}}}; display: flex; gap: 6px; align-items: center">{svg("shield", 14)}{{{{ p.cx }}}}</p>'
             f'<p style="font-size: 13px; color: var(--muted); display: flex; gap: 6px; align-items: center"><span style="color: var(--link)">{svg("star", 14)}</span>Guest rating [RATING] · {{{{ p.bucket }}}} band</p></div>'
             '<div style="padding: 20px; border-left: 1px solid var(--border); display: flex; flex-direction: column; justify-content: flex-end; align-items: flex-end; gap: 6px; text-align: right">'
             '<p style="font-size: 12px; color: var(--muted)">Per night</p><p style="font-size: 26px; font-weight: 800">₹[PRICE]</p><p style="font-size: 12px; color: var(--muted)">+ ₹[TAXES] taxes &amp; fees</p>'
             + btn('View property', 'arrowR', extra='margin-top: 8px; width: 100%') + '</div></article></sc-for>')
    results = (sort_bar('Showing <b>{{ count }}</b> in <b>Goa</b>') + cardt
               + note('Photos show the area. Property photos, the address, rates and availability come from an authorised accommodation supplier once it is connected.', 'field', 'info', 'Sample stays'))
    stays = ', '.join(
        f"{{ name: '{n}', where: '{w}', size: '{s}', type: '{t}', img: '{A}{p}', t0: '{tg[0]}', t1: '{tg[1]}', t2: '{tg[2]}', cx: '{cx or 'Cancellation terms shown before you pay'}', free: {'true' if cx else 'false'}, bucket: '{b}' }}"
        for n, w, s, t, p, tg, cx, b in STAYS)
    logic = PILL_JS + sort_js(['Recommended', 'Price: low to high', 'Guest rating: highest', 'Lowest price & best rated']) + f"""
    const ty = S.ty || 0, TYPES = ['All stays', 'Villa', 'Apartment', 'Homestay'];
    const all = [{stays}];
    const list = all.map(p => Object.assign({{}}, p, {{ cxc: p.free ? th.good : th.muted, show: ty === 0 || TYPES[ty] === p.type ? 'grid' : 'none' }}));
    return Object.assign(base, {{ types: pillv(TYPES, ty, 'ty'), sorts: SORTS, stays: list, count: ((n) => n + (n === 1 ? ' stay' : ' stays'))(list.filter(p => p.show === 'grid').length) }});
"""
    return page('VL1 · Villas: search results (try property type and sort)', hero_html + top + rail_left(rail, results), logic)


# ---------------------------------------------------------------- VL2 PROPERTY
def vl2():
    hero_html = hero(PHOTO, 'Illustrative property · Goa', 'Private Garden <em style="color: #E9CF8E">Villa</em>', 380,
                     '3 bedrooms · Entire villa · Private pool · Garden view')
    pics = ['destinations/goa-480.webp', 'locations/goa__palolem-beach-480.webp', 'locations/goa__fort-aguada-480.webp', 'locations/goa__baga-beach-480.webp']
    gallery = ('<div style="display: grid; grid-template-columns: 2fr 1fr 1fr; grid-template-rows: 150px 150px; gap: 10px; border-radius: 18px; overflow: hidden">'
               f'<img src="{A}{pics[0]}" alt="" style="grid-row: span 2; width: 100%; height: 100%; object-fit: cover">'
               + ''.join(f'<img src="{A}{p}" alt="" style="width: 100%; height: 100%; object-fit: cover">' for p in pics[1:])
               + '<div style="display: grid; place-items: center; background: var(--field); color: var(--muted); font-size: 13px; font-weight: 700; text-align: center; padding: 10px">Property photos<br>from the supplier</div></div>')
    over = card('hotel', 'About this stay', 'Illustrative property · Goa', gallery + facts_grid([
        ('Property type', 'Villa'), ('Bedrooms', '3'), ('Space', 'Entire villa'),
        ('Sleeps up to', '[MAX GUESTS]'), ('Check-in from', '[TIME]'), ('Check-out by', '[TIME]')]))
    am = '<div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px">' + ''.join(
        f'<div style="display: flex; gap: 10px; align-items: center; padding: 12px 14px; border-radius: 12px; background: var(--field); font-size: 14px; font-weight: 700"><span style="color: var(--link)">{svg(i, 18)}</span>{t}</div>'
        for i, t in [('globe', 'Wi-Fi'), ('sun', 'Private pool'), ('mountain', 'Garden view'), ('check', 'Instant book'), ('shield', 'Free cancellation'), ('hotel', 'Entire villa')]) + '</div>'
    amen = card('star', 'What this place offers', 'The full list comes from the host', am)
    rooms = '<div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px">' + ''.join(
        f'<div style="padding: 16px; border: 1px solid var(--border); border-radius: 14px"><span style="color: var(--link)">{svg("bed", 22)}</span><p style="font-size: 15px; font-weight: 800; margin-top: 8px">Bedroom {n}</p><p style="font-size: 13px; color: var(--muted)">[BEDS]</p></div>'
        for n in (1, 2, 3)) + '</div>'
    sleep = card('bed', 'Where you\'ll sleep', '', rooms)
    rules = card('file', 'House rules', 'Answered by the host before you book', facts_grid([
        ('Self check-in', '[YES / NO]'), ('Pets', '[ALLOWED / NOT ALLOWED]'), ('Family friendly', '[YES / NO]'), ('Smoking', '[ALLOWED / NOT ALLOWED]')], 2))
    loc = card('pin', 'Location', 'The exact address is shared once the booking is confirmed',
               f'<div style="height: 190px; border-radius: 16px; background: var(--field); display: grid; place-items: center; color: var(--link); border: 1px dashed var(--fieldbd)"><div style="text-align: center">{svg("map", 34)}<p style="font-size: 13px; color: var(--muted); margin-top: 6px">Map of the area · Goa</p></div></div>')
    price = (f'<div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 20px; display: flex; flex-direction: column; gap: 14px; animation-delay: .3s">'
             f'<p><span style="font-size: 28px; font-weight: 800">₹[PRICE]</span> <span style="font-size: 14px; color: var(--muted)">/ night</span></p>'
             '<div style="display: grid; grid-template-columns: 1fr 1fr; border: 1px solid var(--fieldbd); border-radius: 14px; overflow: hidden">'
             f'<div style="padding: 10px 14px; border-right: 1px solid var(--fieldbd)">{caps("Check-in")}<b>Fri, 18 Dec</b></div><div style="padding: 10px 14px">{caps("Check-out")}<b>Mon, 21 Dec</b></div></div>'
             + counter('Adults', 'Age 13 or above', 'ad', 'adDec', 'adInc') + counter('Children', 'Age 2 to 12', 'ch', 'chDec', 'chInc')
             + row('₹[PRICE] × 3 nights', '₹[PRICE]') + row('Taxes &amp; fees', '₹[TAXES]')
             + '<div style="border-top: 1px solid var(--border); padding-top: 12px">' + row('<b style="color: var(--text)">Total</b>', '₹[TOTAL]', strong=True) + '</div>'
             + btn('Reserve', 'arrowR', big=True, extra='width: 100%')
             + f'<p style="font-size: 12px; color: var(--muted); text-align: center">{{{{ guestNote }}}}</p></div>')
    body = (hero_html + stay_top(1) + main(over + amen + sleep + rules + loc,
                                          aside(price, side_note('Instant book', 'Your stay is confirmed as soon as you pay. No waiting for the host.', 'plain', 'check'), cancel_note(), trust(), label='Reserve')))
    logic = """
    const ad = S.ad || 4, ch = S.ch || 0;
    return Object.assign(base, { ad, ch, adDec: () => this.setState({ ad: Math.max(1, ad - 1) }), adInc: () => this.setState({ ad: Math.min(12, ad + 1) }),
      chDec: () => this.setState({ ch: Math.max(0, ch - 1) }), chInc: () => this.setState({ ch: Math.min(6, ch + 1) }),
      guestNote: (ad + ch) + ' guests · you won\\'t be charged yet' });
"""
    return page('VL2 · Villas: property details (try the guest counters)', body, logic)


# ---------------------------------------------------------------- VL3 GUESTS
def vl3():
    hero_html = hero(PHOTO, 'Private Garden Villa · Goa', 'Guest <em style="color: #E9CF8E">details</em>')
    lead = lead_block('Lead guest', 'Checks in', grid12(
        field('Full name', 'Ravi Kumar', 6, True, 'As on photo ID'), field('Nationality', 'Indian', 3, True, select=True), field('Age', '38', 3, True),
        field('Email', 'ravi.kumar@example.com', 6, True, icon='mail'), field('Mobile', '+91 98765 43210', 6, True, icon='phone'))
        + tickbox('other', 'I am booking for someone else')
        + '<div style="display: {{ otherShow }}">' + grid12(field('Guest\'s full name', '', 6, True, 'Who will check in'), field('Guest\'s mobile', '', 6, True, '+91', icon='phone')) + '</div>')
    party = card('users', 'Who\'s coming', 'The host needs the number of guests for the stay', lead
                 + '<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px">'
                 + counter('Adults', 'Age 13 or above', 'ad', 'adDec', 'adInc') + counter('Children', 'Age 2 to 12', 'ch', 'chDec', 'chInc') + '</div>')
    arrive = card('clock', 'Arrival', 'Helps the host plan your check-in',
                  f'<div style="display: flex; align-items: center; gap: 14px">{caps("Expected arrival")}{pills("arr")}</div>'
                  + grid12(field('Special requests', '', 12, False, 'Early check-in, a cot, airport pickup… The host will try to help.'))
                  + note('ID proof is needed at check-in for every adult guest.', 'field', 'info'))
    body = (hero_html + stay_top(2) + main(party + arrive, aside(stay_summary(), cancel_note(), trust(), label='Your stay'))
            + bar('Back to property', [('hotel', 'Private Garden Villa', 'Goa · 18 – 21 Dec'), ('users', '{{ guests }}', 'Entire villa')], 'Continue to Review', 'You won\'t be charged yet'))
    logic = PILL_JS + tick_js('other') + """
    const ad = S.ad || 4, ch = S.ch || 0, ar = S.ar === undefined ? 1 : S.ar;
    return Object.assign(base, otherV, { otherShow: otherOn ? 'block' : 'none', ad, ch,
      adDec: () => this.setState({ ad: Math.max(1, ad - 1) }), adInc: () => this.setState({ ad: Math.min(12, ad + 1) }),
      chDec: () => this.setState({ ch: Math.max(0, ch - 1) }), chInc: () => this.setState({ ch: Math.min(6, ch + 1) }),
      guests: (ad + ch) + ' Guests', arr: pillv(['Before noon', 'Afternoon', 'Evening', 'After 9 pm'], ar, 'ar') });
"""
    return page('VL3 · Villas: guest details (booking for someone else, guests, arrival)', body, logic)


# ---------------------------------------------------------------- VL4 REVIEW
def vl4():
    hero_html = hero(PHOTO, 'Private Garden Villa · Goa', 'Review your <em style="color: #E9CF8E">stay</em>')
    stay = card('hotel', 'Your stay', 'Illustrative property · Goa', facts_grid([
        ('Check-in', 'Fri, 18 Dec 2026 · from [TIME]'), ('Check-out', 'Mon, 21 Dec 2026 · by [TIME]'), ('Nights', '3'),
        ('Property', 'Entire villa · 3 bedrooms'), ('Guests', '4 adults'), ('Arrival', 'Afternoon')]), right=change_link())
    guest = card('user', 'Lead guest', '', facts_grid([('Name', 'Ravi Kumar'), ('Email', 'ravi.kumar@example.com'), ('Mobile', '+91 98765 43210')]), right=change_link())
    rules = card('file', 'House rules and cancellation', 'Please read before you pay',
                 facts_grid([('Self check-in', '[YES / NO]'), ('Pets', '[ALLOWED / NOT ALLOWED]'), ('Smoking', '[ALLOWED / NOT ALLOWED]')])
                 + note('Cancel before [DATE] for a full refund. After that the first night is charged.', 'good', 'shield', 'Free cancellation')
                 + tickbox('agree', 'I have read the house rules and the cancellation policy, and I agree to the booking terms.'))
    body = (hero_html + stay_top(3) + main(stay + guest + rules, aside(stay_summary(True), coupon_card(), trust(), label='Your stay'))
            + bar('Back', [('hotel', 'Private Garden Villa', 'Goa · 18 – 21 Dec'), ('users', '4 Guests', 'Entire villa')], 'Continue to Payment', 'Instant book: confirmed when you pay'))
    logic = tick_js('agree', on=('agree',)) + """
    return Object.assign(base, agreeV);
"""
    return page('VL4 · Villas: review and coupon (try the terms tick)', body, logic)


# ---------------------------------------------------------------- VL5 PAYMENT
def vl5():
    hero_html = hero(PHOTO, 'Private Garden Villa · Goa', 'Secure <em style="color: #E9CF8E">payment</em>')
    pay = pay_section('Private Garden Villa', ['Goa · Fri 18 Dec – Mon 21 Dec · 3 nights', '4 guests · Entire villa'])
    body = (hero_html + stay_top(4) + main(pay, aside(stay_summary(True), cancel_note(), trust(), label='Your stay'))
            + bar('Back', [('lock', 'Secure payment', 'UPI, cards, net banking, wallet')], 'Pay now', 'Secured payment · 256-bit encryption'))
    logic = PAY_LOGIC + """
    return Object.assign(base, PAY);
"""
    return page('VL5 · Villas: payment (switch methods)', body, logic)


# ---------------------------------------------------------------- VL6 BOOKED
def vl6():
    ban = done_banner('Your stay is <em style="color: var(--link)">booked</em>', 'We have emailed your booking voucher to ravi.kumar@example.com. Signed in? It is also in My Trips.', 'Booking ID', 'JPV[REF]')
    details = card('hotel', 'Booking details', '', facts_grid([
        ('Booking ID', 'JPV[REF]'), ('Property', 'Private Garden Villa'), ('Where', 'Goa'),
        ('Check-in', 'Fri, 18 Dec 2026 · [TIME]'), ('Check-out', 'Mon, 21 Dec 2026 · [TIME]'), ('Guests', '4 adults'),
        ('Lead guest', 'Ravi Kumar'), ('Cancellation', 'Free until [DATE]'), ('Amount paid', '₹[TOTAL]')]))
    nxt = card('compass', 'What happens next', '', next_steps([
        ('The host confirms your arrival', 'They contact you on +91 98765 43210 with the address and check-in steps.'),
        ('Bring photo ID', 'Every adult guest shows a government photo ID at check-in.'),
        ('Need to change or cancel?', 'Open the booking in My Trips. Free cancellation until [DATE].')]))
    body = done_layout(PHOTO, 'Booking ID JPV[REF]', 'Pack for <em style="color: #E9CF8E">Goa</em>', ban, details, nxt,
                       actions_card('Your booking', [('download', 'Download voucher', True), ('eye', 'View in My Trips', False), ('mail', 'Email voucher', False), ('x', 'Cancel booking', False)]),
                       help_card('Questions about <em style="color: #E9CF8E">your stay?</em>', 'Our Hyderabad team answers 24×7 for date changes, guests and cancellations.'))
    return page('VL6 · Villas: booking confirmed', body)


if __name__ == '__main__':
    for name, fn in [('VillaList.html', vl1), ('VillaDetails.html', vl2), ('VillaGuests.html', vl3), ('VillaReview.html', vl4), ('VillaPayment.html', vl5), ('VillaBooked.html', vl6)]:
        print('wrote', write(name, fn()))
