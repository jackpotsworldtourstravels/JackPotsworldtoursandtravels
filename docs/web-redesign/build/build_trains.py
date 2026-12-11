"""Trains, T1-T6 (run: python docs/web-redesign/build/build_trains.py).

Search fields (classes, quotas), filters, sort options and the three sample trains with their times, classes,
availability type and facilities are the ones in marketplace-services.js (trains). Train numbers, running days,
seat counts, fares and PNRs come from the rail partner, so they are placeholders. The ticket is booked on the
traveller's own IRCTC account: IRCTC asks for its password on its own page after payment.
"""
from svc_common import *  # noqa: F401,F403

STEPS = ['Search', 'Passengers', 'IRCTC &amp; options', 'Review', 'Payment', 'Booked']
PHOTO = 'destinations/bengaluru-1600.webp'
THUMB = 'destinations/bengaluru-480.webp'
CLASS = {'1A': 'AC First Class', '2A': 'AC 2 Tier', '3A': 'AC 3 Tier', '3E': 'AC 3 Economy', 'SL': 'Sleeper', 'CC': 'Chair Car', '2S': 'Second Sitting'}
TRAINS = [  # name, type, dep, arr, duration, classes, availability, facility, note
    ('Intercity Express', 'Intercity', '06:15', '13:40', '7h 25m', ['CC', '2S'], 'Available', 'Catering', 'Same-day arrival'),
    ('Superfast Express', 'Superfast', '17:10', '02:20', '9h 10m', ['2A', '3A'], 'RAC', 'Pantry', 'Arrives next day'),
    ('Overnight Express', 'Express', '21:40', '07:30', '9h 50m', ['SL', '3A'], 'Waitlist', 'Charging point', 'Arrives next day'),
]


def train_top(step):
    info = (thumb(THUMB, 'Hyderabad → Bengaluru', ['Intercity Express · [TRAIN NO]', 'Chair Car (CC) · General quota'])
            + fact('Journey', 'Fri, 18 Dec', '06:15 – 13:40 · 7h 25m') + fact('Passengers', '2 adults', 'Ravi, Anita')
            + change_link('Change train'))
    return topcard(info, STEPS, step, cols='1.5fr 1fr 1fr auto')


def leg(dep, arr, dur, a='Hyderabad', b='Bengaluru', big=30):
    return (f'<div style="display: grid; grid-template-columns: auto 1fr auto; gap: 16px; align-items: center">'
            f'<div><p style="font-size: {big}px; font-weight: 800; line-height: 1">{dep}</p><p style="font-size: 13px; color: var(--muted); margin-top: 4px">{a}</p></div>'
            f'<div style="text-align: center; font-size: 12px; color: var(--muted)"><p style="font-weight: 700">{dur}</p>'
            f'<div style="display: flex; align-items: center; gap: 6px; margin: 6px 0"><span style="width: 8px; height: 8px; border-radius: 50%; border: 2px solid var(--accent)"></span>'
            f'<span style="flex: 1; border-top: 2px dashed var(--fieldbd)"></span><span style="width: 8px; height: 8px; border-radius: 50%; background: var(--accent)"></span></div><p>[STOPS] stops</p></div>'
            f'<div style="text-align: right"><p style="font-size: {big}px; font-weight: 800; line-height: 1">{arr}</p><p style="font-size: 13px; color: var(--muted); margin-top: 4px">{b}</p></div></div>')


def train_summary(coupon=False):
    head = (f'<div><p style="font-size: 16px; font-weight: 800">Intercity Express</p><p style="font-size: 12px; color: var(--muted)">[TRAIN NO] · Chair Car (CC) · General</p></div>'
            + leg('06:15', '13:40', '7h 25m', big=20) + '<p style="font-size: 13px; color: var(--muted)">Fri, 18 Dec 2026</p>')
    groups = [('Fare Details', [row('Ticket fare', '₹[FARE]', '2 adults'), row('Catering charges', '₹[FEE]'), row('IRCTC convenience fee', '₹[FEE]'), row('Travel insurance', '₹[FEE]', '2 passengers')])]
    if coupon:
        groups.append(('', ['<div style="display: flex; justify-content: space-between; gap: 12px; font-size: 14px"><span style="color: var(--muted)">Coupon [CODE]</span><b style="color: var(--good); white-space: nowrap">− ₹[PRICE]</b></div>']))
    return summary('Your journey', head, groups, total_note='Including all charges')


def id_note():
    return side_note('Carry a photo ID', 'One passenger on the ticket shows an original photo ID on board, with the e-ticket or the IRCTC SMS.', 'plain', 'info')


# ---------------------------------------------------------------- T1 RESULTS
def t1():
    hero_html = hero(PHOTO, 'Train tickets', 'Trains to <em style="color: #E9CF8E">Bengaluru</em>', 430,
                     'Compare trains by departure, arrival, duration, class and station.')
    extra = f'<div style="display: flex; align-items: center; gap: 12px">{caps("Quota")}{pills("quotas")}<span style="margin-left: auto; font-size: 13px; color: var(--muted)">{{{{ quotaNote }}}}</span></div>'
    top = search_card([bigf('From station or city', 'Hyderabad', 'All stations', 'pin'), bigf('To station or city', 'Bengaluru', 'All stations', 'pin'),
                       bigf('Journey date', '18 Dec \'26', 'Friday', 'calendar'), bigf('Travel class', 'All classes', '1A, 2A, 3A, SL, CC, 2S', 'ticket')],
                      'Search trains', '1.2fr 1.2fr 1fr 1.1fr auto', extra)
    rail = filter_rail([('Travel class', ['1A', '2A', '3A', '3E', 'SL', 'CC', '2S'], [], 'chip'),
                        ('Departure time', ['Early morning', 'Morning', 'Afternoon', 'Evening', 'Night'], [], 'check'),
                        ('Train type', ['Express', 'Superfast', 'Intercity', 'Passenger'], [], 'check'),
                        ('Availability', ['Available', 'RAC', 'Waitlist'], [0], 'check'),
                        ('Facilities', ['Pantry', 'Catering', 'Charging point', 'Accessible coach'], [], 'check')])
    dates = ('<div class="sg-surf" style="display: grid; grid-template-columns: repeat(7, 1fr); background: var(--surface); border: 1px solid var(--border); border-radius: 16px; overflow: hidden">'
             '<sc-for list="{{ dates }}" as="d"><button onClick="{{ d.pick }}" style="border: 0; border-bottom: 3px solid {{ d.line }}; background: {{ d.bg }}; color: var(--text); padding: 12px 6px; cursor: pointer">'
             '<p style="font-size: 12px; color: var(--muted)">{{ d.day }}</p><p style="font-size: 15px; font-weight: 800">{{ d.date }}</p></button></sc-for></div>')
    cards = ''
    for k, (name, typ, dep, arr, dur, cls, av, fac, nt) in enumerate(TRAINS):
        tiles = (f'<div style="display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px"><sc-for list="{{{{ c{k} }}}}" as="c">'
                 '<button onClick="{{ c.pick }}" style="text-align: left; border: 1.5px solid {{ c.bd }}; background: {{ c.bg }}; color: var(--text); border-radius: 14px; padding: 12px 14px; cursor: pointer">'
                 '<p style="display: flex; justify-content: space-between; font-size: 14px; font-weight: 800">{{ c.cls }}<span>₹[FARE]</span></p>'
                 '<p style="font-size: 12px; color: var(--muted)">{{ c.full }}</p><p style="font-size: 12px; font-weight: 800; color: {{ c.sc }}; margin-top: 6px">{{ c.status }}</p></button></sc-for></div>')
        cards += (f'<article class="sg-surf sg-lift" style="background: var(--surface); border: 1px solid var(--border); border-radius: 20px; padding: 20px 22px; display: flex; flex-direction: column; gap: 16px">'
                  f'<div style="display: flex; align-items: flex-start; gap: 14px">{tile("ticket", 44, 20)}<div style="flex: 1"><h3 style="{SERIF}; font-size: 28px; font-weight: 600; line-height: 1">{name}</h3>'
                  f'<p style="font-size: 13px; color: var(--muted); margin-top: 4px">[TRAIN NO] · Runs [DAYS] · Illustrative train, example {k + 1}</p></div>'
                  f'<div style="display: flex; gap: 6px">{chip(typ, "field")}{chip(fac, "field")}</div></div>'
                  f'<div style="display: grid; grid-template-columns: 1fr 200px; gap: 24px; align-items: center">{leg(dep, arr, dur)}<p style="font-size: 13px; color: var(--muted); text-align: right">{nt}</p></div>'
                  f'{tiles}<div style="display: flex; align-items: center; gap: 12px; border-top: 1px solid var(--border); padding-top: 14px"><p style="font-size: 13px; color: var(--muted); flex: 1">{{{{ pick{k} }}}}</p>'
                  f'{btn("Book now", "arrowR")}</div></article>')
    results = (dates + sort_bar('Showing <b>3 trains</b> · Hyderabad to Bengaluru') + cards
               + preview_note('Train numbers, running days, live seat availability and fares'))
    trains_js = ', '.join("[" + ', '.join(f"['{c}', '{CLASS[c]}']" for c in cls) + f", '{av}']" for _, _, _, _, _, cls, av, _, _ in TRAINS)
    logic = PILL_JS + sort_js(['Recommended', 'Departure: earliest', 'Arrival: earliest', 'Duration: shortest']) + f"""
    const q = S.q || 0, dt = S.dt === undefined ? 2 : S.dt, sel = S.sel || '0-0';
    const QN = ['Book up to 60 days ahead', 'Opens one day before the journey', 'For women travelling alone or together', 'For travellers aged 60 and above'];
    const DAYS = [['Wed', '16 Dec'], ['Thu', '17 Dec'], ['Fri', '18 Dec'], ['Sat', '19 Dec'], ['Sun', '20 Dec'], ['Mon', '21 Dec'], ['Tue', '22 Dec']];
    const T = [{trains_js}];
    const out = {{}};
    T.forEach((t, k) => {{
      const av = t[t.length - 1];
      const status = av === 'Available' ? 'AVAILABLE [SEATS]' : av === 'RAC' ? 'RAC [NO]' : 'WAITLIST [NO]';
      out['c' + k] = t.slice(0, -1).map(([cls, full], j) => {{ const on = sel === k + '-' + j; return {{ cls, full, status, sc: av === 'Available' ? th.good : th.warn,
        bd: on ? th.accent : th.border, bg: on ? th.chip : th.surface, pick: () => this.setState({{ sel: k + '-' + j }}) }}; }});
      const j = sel.startsWith(k + '-') ? +sel.split('-')[1] : -1;
      out['pick' + k] = j < 0 ? 'Pick a class to book' : t[j][1] + ' (' + t[j][0] + ') selected · ₹[FARE] per adult · ' + (av === 'Available' ? 'confirmed seat' : av === 'RAC' ? 'RAC: a shared berth until confirmed' : 'waitlisted: confirmed only if seats free up');
    }});
    return Object.assign(base, out, {{ quotas: pillv(['General', 'Tatkal', 'Ladies', 'Senior Citizen'], q, 'q'), quotaNote: QN[q], sorts: SORTS,
      dates: DAYS.map(([day, date], k) => ({{ day, date, line: dt === k ? th.accent : 'transparent', bg: dt === k ? th.chip : th.surface, pick: () => this.setState({{ dt: k }}) }})) }});
"""
    return page('T1 · Trains: search results (try quota, date, class tiles)', hero_html + top + rail_left(rail, results), logic)


# ---------------------------------------------------------------- T2 PASSENGERS
def t2():
    hero_html = hero(PHOTO, 'Intercity Express · Hyderabad → Bengaluru', 'Passenger <em style="color: #E9CF8E">details</em>')
    p1 = lead_block('Passenger 1', 'Adult', grid12(
        field('Full name', 'Ravi Kumar', 6, True, 'As on photo ID'), field('Age', '38', 2, True), field('Gender', 'Male', 2, True, select=True), field('Nationality', 'Indian', 2, True, select=True),
        field('Seat preference', 'Window', 4, False, select=True, note='Given if available'))
        + f'<div style="display: flex; align-items: center; gap: 14px">{caps("Food")}{pills("food")}<span style="font-size: 12px; color: var(--muted)">Catering is served on this train</span></div>')
    p2 = fold('p2', 'Passenger 2', 'Anita Kumar · 35 · Female', grid12(
        field('Full name', 'Anita Kumar', 6, True), field('Age', '35', 2, True), field('Gender', 'Female', 2, True, select=True), field('Nationality', 'Indian', 2, True, select=True),
        field('Seat preference', 'No preference', 4, False, select=True)))
    add = (f'<div style="display: flex; align-items: center; gap: 12px"><a href="#" style="display: flex; gap: 8px; align-items: center; font-size: 14px; font-weight: 800; color: var(--link)">{svg("plus", 16)}Add passenger</a>'
           '<span style="font-size: 13px; color: var(--muted)">Up to 6 passengers on one ticket, 4 in Tatkal</span></div>')
    pax = card('users', 'Passengers', 'Names and ages must match the photo ID shown on board', p1 + p2 + add
               + note('Children under 5 travel free without a seat and are not added here.', 'field', 'info'))
    contact = contact_card('IRCTC sends the ticket and PNR updates to this mobile and email')
    body = (hero_html + train_top(1) + main(pax + contact, aside(train_summary(), id_note(), trust(), label='Your journey'))
            + bar('Back to trains', [('ticket', 'Intercity Express', 'CC · Fri 18 Dec · 06:15'), ('users', '2 Passengers', 'General quota')], 'Continue', 'Next: IRCTC user ID and options'))
    logic = PILL_JS + fold_js('p2') + """
    const fd = S.fd || 0;
    return Object.assign(base, p2V, { food: pillv(['Veg', 'Non-veg', 'No food'], fd, 'fd') });
"""
    return page('T2 · Trains: passengers (food choice, Passenger 2)', body, logic)


# ---------------------------------------------------------------- T3 IRCTC & OPTIONS
def t3():
    hero_html = hero(PHOTO, 'Intercity Express · Hyderabad → Bengaluru', 'IRCTC &amp; <em style="color: #E9CF8E">options</em>')
    irctc = card('user', 'Your IRCTC account', 'Train tickets are booked on your own IRCTC account',
                 grid12(field('IRCTC user ID', 'ravikumar88', 7, True, icon='user'), field('Mobile linked to IRCTC', '+91 98765 43210', 5, False, icon='phone'))
                 + note('After you pay, IRCTC opens its own secure page for your IRCTC password. The ticket is booked the moment you enter it. We never see your password.', 'good', 'lock', 'Your password stays with IRCTC')
                 + '<div style="display: flex; gap: 18px"><a href="#" style="font-size: 14px; font-weight: 800; color: var(--link)">Create an IRCTC account</a><a href="#" style="font-size: 14px; font-weight: 800; color: var(--link)">Forgot your user ID?</a></div>')
    opts = card('sliders', 'Booking options', '',
                grid12(field('Boarding station', 'Same as From station', 6, False, select=True, icon='pin', note='Change it if you get on at a later stop'))
                + tickbox('upg', 'Consider for auto upgradation <span style="color: var(--muted)">· you may get a higher class at no extra cost</span>')
                + tickbox('cnf', 'Book only if confirmed seats are allotted <span style="color: var(--muted)">· otherwise the booking is cancelled and refunded</span>'))
    ins = card('shield', 'Travel insurance', 'Offered by IRCTC\'s insurance partner for ₹[FEE] per passenger',
               f'<div style="display: flex; align-items: center; gap: 14px">{pills("ins")}</div><p style="font-size: 13px; color: var(--muted)">{{{{ insNote }}}}</p>')
    body = (hero_html + train_top(2) + main(irctc + opts + ins, aside(train_summary(), id_note(), trust(), label='Your journey'))
            + bar('Back', [('ticket', 'Intercity Express', 'CC · Fri 18 Dec · 06:15'), ('users', '2 Passengers', 'General quota')], 'Continue to Review', 'You won\'t be charged yet'))
    logic = PILL_JS + tick_js('upg', 'cnf', on=('upg',)) + """
    const ins = S.ins || 0;
    return Object.assign(base, upgV, cnfV, { ins: pillv(['Yes, add insurance', 'No, thanks'], ins, 'ins'),
      insNote: ins === 0 ? 'Covers accidents during the journey. The policy is emailed by the insurer after booking.' : 'You can still travel without insurance. It cannot be added after booking.' });
"""
    return page('T3 · Trains: IRCTC user ID and options (ticks, insurance)', body, logic)


# ---------------------------------------------------------------- T4 REVIEW
def t4():
    hero_html = hero(PHOTO, 'Intercity Express · Hyderabad → Bengaluru', 'Review your <em style="color: #E9CF8E">journey</em>')
    journey = card('ticket', 'Intercity Express · [TRAIN NO]', 'Chair Car (CC) · General quota · Fri, 18 Dec 2026', leg('06:15', '13:40', '7h 25m', big=34)
                   + '<div style="display: flex; gap: 8px">' + chip('AVAILABLE [SEATS]', 'good') + chip('Catering', 'field') + chip('Boards at Hyderabad', 'field') + '</div>', right=change_link())
    th_ = 'padding: 10px 12px; font-size: 12px; font-weight: 800; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); text-align: left'
    td = 'padding: 12px; font-size: 14px; border-top: 1px solid var(--border)'
    rows_ = ''.join(f'<tr><td style="{td}; font-weight: 800">{n}</td><td style="{td}">{a}</td><td style="{td}">{g}</td><td style="{td}">{p}</td><td style="{td}">{f}</td></tr>'
                    for n, a, g, p, f in [('Ravi Kumar', '38', 'Male', 'Window', 'Veg'), ('Anita Kumar', '35', 'Female', 'No preference', 'Veg')])
    table = (f'<table style="width: 100%; border-collapse: collapse; border: 1px solid var(--border); border-radius: 14px; overflow: hidden"><thead style="background: var(--field)"><tr>'
             + ''.join(f'<th style="{th_}">{h}</th>' for h in ['Passenger', 'Age', 'Gender', 'Seat preference', 'Food']) + f'</tr></thead><tbody>{rows_}</tbody></table>')
    pax = card('users', 'Passengers', 'IRCTC user ID ravikumar88 · ticket and updates to +91 98765 43210', table, right=change_link())
    opts = card('sliders', 'Options and cancellation', '',
                '<div style="display: flex; gap: 8px; flex-wrap: wrap">' + chip('Auto upgradation: yes') + chip('Confirmed seats only: no', 'field') + chip('Travel insurance: yes') + '</div>'
                + note('Cancellation charges follow Indian Railways rules. Refunds go back to the way you paid.', 'field', 'info')
                + tickbox('agree', 'I have checked the passenger details and agree to the IRCTC and booking terms.'))
    body = (hero_html + train_top(3) + main(journey + pax + opts, aside(train_summary(True), coupon_card(), trust(), label='Your journey'))
            + bar('Back', [('ticket', 'Intercity Express', 'CC · Fri 18 Dec · 06:15'), ('users', '2 Passengers', 'General quota')], 'Continue to Payment', 'Then confirm on IRCTC'))
    logic = tick_js('agree', on=('agree',)) + """
    return Object.assign(base, agreeV);
"""
    return page('T4 · Trains: review and coupon (try the terms tick)', body, logic)


# ---------------------------------------------------------------- T5 PAYMENT
def t5():
    hero_html = hero(PHOTO, 'Intercity Express · Hyderabad → Bengaluru', 'Secure <em style="color: #E9CF8E">payment</em>')
    pay = pay_section('Intercity Express · Chair Car (CC)', ['Hyderabad → Bengaluru · Fri 18 Dec · 06:15', '2 adults · General quota'])
    last = side_note('Last step on IRCTC', 'After you pay, enter your IRCTC password on IRCTC\'s page. If the ticket is not booked, the full amount is refunded.', 'plain', 'lock')
    body = (hero_html + train_top(4) + main(pay, aside(train_summary(True), last, trust(), label='Your journey'))
            + bar('Back', [('lock', 'Secure payment', 'UPI, cards, net banking, wallet')], 'Pay now', 'Then confirm on IRCTC'))
    logic = PAY_LOGIC + """
    return Object.assign(base, PAY);
"""
    return page('T5 · Trains: payment (switch methods)', body, logic)


# ---------------------------------------------------------------- T6 BOOKED
def t6():
    ban = done_banner('Your ticket is <em style="color: var(--link)">booked</em>', 'IRCTC has sent the e-ticket by SMS and email. Signed in? It is also in My Trips.', 'PNR', '[PNR]')
    details = card('ticket', 'Ticket details', '', facts_grid([
        ('PNR', '[PNR]'), ('Train', 'Intercity Express · [TRAIN NO]'), ('Class', 'Chair Car (CC)'),
        ('Departs', 'Fri, 18 Dec · 06:15 · Hyderabad'), ('Arrives', 'Fri, 18 Dec · 13:40 · Bengaluru'), ('Quota', 'General'),
        ('Ravi Kumar', 'CNF · [COACH] / [SEAT]'), ('Anita Kumar', 'CNF · [COACH] / [SEAT]'), ('Amount paid', '₹[TOTAL]')]))
    nxt = card('compass', 'Before you travel', '', next_steps([
        ('The chart is prepared before departure', 'Coach and seat numbers are final once the chart is ready, about 4 hours before the train leaves.'),
        ('Carry your ID', 'Show the e-ticket or the IRCTC SMS with an original photo ID of a passenger.'),
        ('Check your PNR any time', 'Use PNR [PNR] on this site or on IRCTC. Cancellation charges follow Indian Railways rules.')]))
    body = done_layout(PHOTO, 'PNR [PNR]', 'Next stop, <em style="color: #E9CF8E">Bengaluru</em>', ban, details, nxt,
                       actions_card('Your ticket', [('download', 'Download e-ticket', True), ('search', 'Check PNR status', False), ('eye', 'View in My Trips', False), ('x', 'Cancel ticket', False)]),
                       help_card('Plans <em style="color: #E9CF8E">changed?</em>', 'Our Hyderabad team answers 24×7 for cancellations, refunds and TDR filing.'))
    return page('T6 · Trains: ticket booked', body)


if __name__ == '__main__':
    for name, fn in [('TrainList.html', t1), ('TrainPassengers.html', t2), ('TrainOptions.html', t3), ('TrainReview.html', t4), ('TrainPayment.html', t5), ('TrainBooked.html', t6)]:
        print('wrote', write(name, fn()))
