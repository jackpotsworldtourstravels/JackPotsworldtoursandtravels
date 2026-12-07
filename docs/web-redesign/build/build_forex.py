"""Forex card & currency, FX1-FX5 (run: python docs/web-redesign/build/build_forex.py).

Search fields, the currency list, filters and the three product categories are the ones in
marketplace-services.js (forex). That file is explicit that rates, fees, KYC, issuance and delivery are
confirmed only by an authorised forex provider and that the site shows no executable quote, so this flow ends
in a quote request handed to the provider, not a payment. Rates and amounts are placeholders.
"""
from svc_common import *  # noqa: F401,F403

STEPS = ['Search', 'Your order', 'Traveller &amp; KYC', 'Delivery &amp; review', 'Request sent']
PHOTO = 'destinations/usa-1600.webp'
CURRENCIES = [('USD', 'US Dollar'), ('EUR', 'Euro'), ('GBP', 'Pound Sterling'), ('AED', 'UAE Dirham'), ('SGD', 'Singapore Dollar'),
              ('AUD', 'Australian Dollar'), ('CAD', 'Canadian Dollar'), ('THB', 'Thai Baht')]
PRODUCTS = [  # name, icon, kind, time, handoff, tags
    ('Multi-currency travel card', 'card', 'Multi-currency card', 'Provider availability varies by city', 'Secure provider handoff', ['Contactless', 'Online payments', 'Reloadable']),
    ('Foreign currency notes', 'wallet', 'Currency notes', 'Pickup or delivery subject to provider', 'Provider fulfilment', ['Branch pickup', 'Home delivery', 'Cash']),
    ('Single-currency travel card', 'card', 'Forex card', 'Provider availability varies', 'Secure provider handoff', ['ATM withdrawals', 'Online payments', 'One currency']),
]


def fx_top(step):
    info = (f'<div style="display: flex; gap: 14px; align-items: center">{tile("card", 68, 30, radius=14)}<div><p style="font-size: 17px; font-weight: 800">Multi-currency travel card</p>'
            '<p style="font-size: 13px; color: var(--muted)">Provider quote required</p></div></div>'
            + fact('You need', 'USD 1,500', 'Travelling Fri, 18 Dec') + fact('City', 'Hyderabad', 'Home delivery')
            + change_link('Change'))
    return topcard(info, STEPS, step, cols='1.4fr 1fr 1fr auto')


def fx_summary(cur_rows=None):
    head = (f'<div style="display: flex; gap: 12px; align-items: center">{tile("card", 46, 22)}<div><p style="font-size: 16px; font-weight: 800">Multi-currency travel card</p>'
            '<p style="font-size: 12px; color: var(--muted)">Issued by [PROVIDER]</p></div></div>')
    rows = cur_rows or [row('USD 1,500', '₹[AMOUNT]', 'at ₹[RATE] per USD')]
    groups = [('Estimate', rows + [row('Card issuance fee', '₹[FEE]'), row('GST on currency conversion', '₹[TAXES]')])]
    return summary('Your order', head, groups, total_note='Estimate only. The provider confirms the live rate and fees')


def provider_note():
    return side_note('Done by an authorised provider', 'Rates, fees, KYC, card issue and delivery are confirmed only by an RBI-authorised forex provider. We never ask for card PINs.', 'plain', 'shield')


# ---------------------------------------------------------------- FX1 SEARCH + PRODUCTS
def fx1():
    hero_html = hero(PHOTO, 'Forex card &amp; currency', 'Get ready to travel <em style="color: #E9CF8E">globally</em>', 430,
                     'Foreign currency and travel cards through authorised providers.')
    top = search_card([bigf('Your city', 'Hyderabad', 'Delivery or pickup city', 'pin'), bigf('Currency', '{{ curName }}', 'Pick below', 'globe'),
                       bigf('Amount required', '{{ curCode }} 1,500', 'About ₹[AMOUNT]', 'wallet'), bigf('Travel date', '18 Dec \'26', 'Friday', 'calendar')],
                      'Compare options', '1fr 1.2fr 1fr 1fr auto', f'<div style="display: flex; align-items: center; gap: 12px">{caps("Currency")}{pills("curs")}</div>')
    rail = filter_rail([('Product type', ['Forex card', 'Currency notes', 'Multi-currency card'], [], 'check'),
                        ('Delivery option', ['Home delivery', 'Branch pickup'], [0], 'check'),
                        ('Card features', ['Contactless', 'Online payments', 'ATM withdrawals', 'Reloadable'], [], 'chip'),
                        ('Provider checks', ['KYC required', 'Eligibility review'], [], 'check')])
    tag = '<span style="display: inline-flex; font-size: 12px; font-weight: 700; padding: 4px 10px; border-radius: 999px; background: var(--field); color: var(--muted)">{{ p.%s }}</span>'
    cardt = ('<sc-for list="{{ prods }}" as="p"><article class="sg-surf sg-lift" style="display: {{ p.show }}; grid-template-columns: 1fr 240px; background: var(--surface); border: 1px solid var(--border); border-radius: 20px; overflow: hidden">'
             '<div style="padding: 20px 22px; display: flex; gap: 16px; min-width: 0">'
             f'<span style="width: 56px; height: 56px; border-radius: 14px; background: var(--chip); color: var(--link); display: grid; place-items: center; flex: none"><span style="display: {{{{ p.isCard }}}}">{svg("card", 26)}</span><span style="display: {{{{ p.isCash }}}}">{svg("wallet", 26)}</span></span>'
             '<div style="display: flex; flex-direction: column; gap: 8px; min-width: 0"><p style="font-size: 12px; font-weight: 800; letter-spacing: .06em; text-transform: uppercase; color: var(--muted)">Product category · provider quote required</p>'
             f'<h3 style="{SERIF}; font-size: 30px; font-weight: 600; line-height: 1">{{{{ p.name }}}}</h3>'
             f'<p style="font-size: 13px; color: var(--muted); display: flex; gap: 8px; align-items: center"><span style="color: var(--link)">{svg("pin", 14)}</span>{{{{ p.time }}}} · {{{{ p.hand }}}}</p>'
             f'<div style="display: flex; gap: 6px; flex-wrap: wrap">{tag % "t0"}{tag % "t1"}{tag % "t2"}{chip("KYC required", "warn")}</div></div></div>'
             '<div style="padding: 20px; border-left: 1px solid var(--border); display: flex; flex-direction: column; justify-content: space-between; align-items: flex-end; gap: 6px; text-align: right">'
             '<div><p style="font-size: 12px; color: var(--muted)">Indicative rate</p><p style="font-size: 24px; font-weight: 800">₹[RATE]</p><p style="font-size: 12px; color: var(--muted)">per {{ cur }} · live rate from the provider</p></div>'
             + btn('Get a quote', 'arrowR', extra='width: 100%') + '</div></article></sc-for>')
    why = ('<div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px">' + ''.join(
        f'<div class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 18px; display: flex; flex-direction: column; gap: 8px">{tile(i, 40, 20)}<b style="font-size: 16px">{t}</b><p style="font-size: 13px; color: var(--muted)">{s}</p></div>'
        for i, t, s in [('card', 'Forex card', 'Load one or more currencies, pay abroad and withdraw cash. Reload while you travel.'),
                        ('wallet', 'Currency notes', 'Cash for taxis, tips and markets on arrival, delivered or picked up from a branch.'),
                        ('file', 'Simple KYC', 'PAN, passport and visa or ticket. The provider checks them before issuing.')]) + '</div>')
    results = (sort_bar('Showing <b>{{ count }}</b> for <b>{{ curCode }}</b>') + cardt + why
               + note('The currency list is a search aid, not a quote you can buy at. Rates, fees, KYC, card issue and delivery are confirmed only by an authorised forex provider.', 'field', 'info', 'About these options'))
    prods = ', '.join(f"{{ name: '{n}', isCard: '{'flex' if i == 'card' else 'none'}', isCash: '{'none' if i == 'card' else 'flex'}', kind: '{k}', time: '{tm}', hand: '{h}', t0: '{t[0]}', t1: '{t[1]}', t2: '{t[2]}' }}" for n, i, k, tm, h, t in PRODUCTS)
    curs = ', '.join(f"['{c}', '{n}']" for c, n in CURRENCIES)
    logic = PILL_JS + sort_js(['Recommended', 'Product type: A–Z']) + f"""
    const cu = S.cu || 0, CUR = [{curs}];
    const list = [{prods}].map(p => Object.assign({{}}, p, {{ cur: CUR[cu][0], show: 'grid' }}));
    return Object.assign(base, {{ curs: pillv(CUR.map(c => c[0]), cu, 'cu'), curCode: CUR[cu][0], curName: CUR[cu][0] + ' · ' + CUR[cu][1], sorts: SORTS, prods: list, count: list.length + ' options' }});
"""
    return page('FX1 · Forex: search and options (try the currencies)', hero_html + top + rail_left(rail, results), logic)


# ---------------------------------------------------------------- FX2 ORDER
def fx2():
    hero_html = hero(PHOTO, 'Multi-currency travel card', 'Build your <em style="color: #E9CF8E">order</em>')
    rowsT = ('<div style="display: flex; flex-direction: column; gap: 10px"><sc-for list="{{ lines }}" as="l">'
             '<div style="display: grid; grid-template-columns: 56px 1fr 180px 150px 36px; gap: 14px; align-items: center; padding: 12px 16px; border: 1px solid var(--border); border-radius: 14px">'
             '<span style="width: 48px; height: 48px; border-radius: 12px; background: var(--chip); color: var(--link); display: grid; place-items: center; font-weight: 800">{{ l.code }}</span>'
             '<div><b style="font-size: 15px">{{ l.name }}</b><p style="font-size: 12px; color: var(--muted)">₹[RATE] per {{ l.code }} · indicative</p></div>'
             '<span style="display: flex; align-items: center; gap: 8px; border: 1px solid var(--fieldbd); border-radius: 12px; padding: 10px 12px; background: var(--surface)"><b style="color: var(--muted); font-size: 13px">{{ l.code }}</b><input value="{{ l.amt }}" readonly style="font-size: 15px; font-weight: 700; min-width: 0; flex: 1"></span>'
             '<p style="text-align: right; font-size: 15px; font-weight: 800">₹[AMOUNT]</p>'
             f'<button onClick="{{{{ l.drop }}}}" aria-label="Remove" style="visibility: {{{{ l.rm }}}}; width: 32px; height: 32px; border-radius: 50%; border: 1px solid var(--fieldbd); background: var(--surface); color: var(--muted); display: grid; place-items: center; cursor: pointer">{svg("x", 14)}</button></div></sc-for></div>')
    add = ('<div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap">' + caps('Add a currency')
           + '<sc-for list="{{ adds }}" as="a"><button onClick="{{ a.pick }}" style="display: {{ a.show }}; border: 1px dashed var(--fieldbd); background: var(--surface); color: var(--text); border-radius: 999px; padding: 7px 12px; font-size: 13px; font-weight: 700; cursor: pointer">+ {{ a.code }}</button></sc-for></div>')
    order = card('globe', 'Currencies on your card', 'A multi-currency card holds up to [MAX] currencies', rowsT + add
                 + note('You can reload the card while you travel. Unused money can be refunded to your bank account when you are back.', 'field', 'info'))
    purpose = card('compass', 'Purpose of travel', 'Asked by the provider under RBI rules',
                   f'<div style="display: flex; align-items: center; gap: 14px">{pills("purp")}</div><p style="font-size: 13px; color: var(--muted)">{{{{ purpNote }}}}</p>')
    body = (hero_html + fx_top(1) + main(order + purpose, aside(fx_summary(), provider_note(), trust(), label='Your order'))
            + bar('Back to options', [('card', 'Multi-currency card', '{{ curList }}'), ('calendar', 'Travelling Fri 18 Dec', 'Hyderabad')], 'Continue', 'Next: traveller and KYC', total='₹[TOTAL]', total_label='Estimated amount'))
    curs = ', '.join(f"['{c}', '{n}']" for c, n in CURRENCIES)
    logic = PILL_JS + f"""
    const CUR = [{curs}], picked = S.picked || ['USD'], pu = S.pu || 0;
    const PN = ['Holiday or visiting family and friends.', 'Meetings, conferences or work trips. The provider may ask for a company letter.', 'Fees and living costs abroad. The provider asks for the admission letter.', 'Treatment abroad. The provider asks for the hospital\\'s letter.'];
    const name = (c) => CUR.find(x => x[0] === c)[1];
    return Object.assign(base, {{
      lines: picked.map(c => ({{ code: c, name: name(c), amt: c === 'USD' ? '1,500' : '[AMOUNT]', rm: picked.length > 1 ? 'visible' : 'hidden', drop: () => this.setState({{ picked: picked.filter(x => x !== c) }}) }})),
      adds: CUR.map(([code]) => ({{ code, show: picked.includes(code) ? 'none' : 'inline-flex', pick: () => this.setState({{ picked: picked.concat(code) }}) }})),
      curList: picked.join(' · '), purp: pillv(['Leisure / holiday', 'Business', 'Study abroad', 'Medical'], pu, 'pu'), purpNote: PN[pu] }});
"""
    return page('FX2 · Forex: build your order (add and remove currencies, purpose)', body, logic)


# ---------------------------------------------------------------- FX3 TRAVELLER & KYC
def fx3():
    hero_html = hero(PHOTO, 'Multi-currency travel card', 'Traveller &amp; <em style="color: #E9CF8E">KYC</em>')
    trav = card('user', 'Traveller', 'The card is issued in this name. It must match the passport', grid12(
        field('Full name', 'Ravi Kumar', 6, True, 'As on passport'), field('PAN', 'ABCPK1234F', 3, True, note='Needed for any forex purchase'), field('Passport number', 'N4829137', 3, True),
        field('Mobile', '+91 98765 43210', 4, True, icon='phone'), field('Email', 'ravi.kumar@example.com', 5, True, icon='mail'), field('Date of birth', '12 Apr 1988', 3, True, icon='calendar')))
    trip = card('plane', 'Your trip', '', grid12(field('Travelling to', 'United States', 4, True, select=True), field('Departure date', 'Fri, 18 Dec 2026', 4, True, icon='calendar'), field('Return date', 'Sat, 9 Jan 2027', 4, False, icon='calendar')))
    docs = ('<div style="display: flex; flex-direction: column; gap: 10px"><sc-for list="{{ docs }}" as="d">'
            '<div style="display: flex; align-items: center; gap: 14px; padding: 12px 16px; border: 1px solid var(--border); border-radius: 14px">'
            f'{tile("file", 40, 18)}<div style="flex: 1"><b style="font-size: 15px">{{{{ d.name }}}}</b><p style="font-size: 12px; color: var(--muted)">{{{{ d.help }}}}</p></div>'
            '<span style="font-size: 12px; font-weight: 800; padding: 4px 10px; border-radius: 999px; background: {{ d.cbg }}; color: {{ d.cfg }}">{{ d.state }}</span>'
            f'<button onClick="{{{{ d.pick }}}}" style="display: flex; gap: 8px; align-items: center; border: 1px solid var(--fieldbd); background: var(--surface); color: var(--text); border-radius: 12px; padding: 9px 14px; font-size: 13px; font-weight: 800; cursor: pointer">{svg("upload", 14)}{{{{ d.btn }}}}</button></div></sc-for></div>')
    kyc = card('shield', 'KYC documents', 'Sent straight to the provider for its checks', docs
               + note('The provider may ask to see the originals at delivery or at the branch.', 'field', 'info'))
    body = (hero_html + fx_top(2) + main(trav + trip + kyc, aside(fx_summary(), provider_note(), trust(), label='Your order'))
            + bar('Back', [('card', 'Multi-currency card', 'USD 1,500'), ('file', '{{ docCount }}', 'KYC documents')], 'Continue', 'Next: delivery and review', total='₹[TOTAL]', total_label='Estimated amount'))
    logic = """
    const D = [['PAN card', 'Front side, clear and readable'], ['Passport', 'Front and back pages'], ['Visa', 'For the country you are travelling to, where one is needed'], ['Air ticket', 'Onward or return ticket']];
    const up = S.up || [true, true, false, false];
    const n = up.filter(Boolean).length;
    return Object.assign(base, { docCount: n + ' of 4 uploaded',
      docs: D.map(([name, help], k) => ({ name, help, state: up[k] ? 'Uploaded' : 'Needed', cbg: up[k] ? th.goodbg : th.warnbg, cfg: up[k] ? th.good : th.warn, btn: up[k] ? 'Replace' : 'Upload',
        pick: () => this.setState({ up: up.map((v, j) => j === k ? !v : v) }) })) });
"""
    return page('FX3 · Forex: traveller and KYC (try the uploads)', body, logic)


# ---------------------------------------------------------------- FX4 DELIVERY & REVIEW
def fx4():
    hero_html = hero(PHOTO, 'Multi-currency travel card', 'Delivery &amp; <em style="color: #E9CF8E">review</em>')
    deliv = card('package', 'How do you want it?', '', f'<div style="display: flex; align-items: center; gap: 14px">{pills("dl")}</div>'
                 + '<div style="display: {{ homeShow }}">' + grid12(field('Delivery address', '', 8, True, 'House or flat, street, area'), field('PIN code', '500034', 4, True),
                                                                   field('Preferred date', 'Tue, 15 Dec 2026', 6, False, icon='calendar', note='The provider confirms the slot'), field('Contact at the address', 'Ravi Kumar', 6, False)) + '</div>'
                 + '<div style="display: {{ branchShow }}">' + '<div style="display: flex; flex-direction: column; gap: 8px">'
                 + ''.join(f'<div style="display: flex; align-items: center; gap: 12px; padding: 12px 16px; border: 1px solid {"var(--accent)" if k == 0 else "var(--border)"}; border-radius: 14px; background: {"var(--chip)" if k == 0 else "var(--surface)"}">{svg("pin", 18)}<div style="flex: 1"><b>[BRANCH] · Hyderabad</b><p style="font-size: 12px; color: var(--muted)">[ADDRESS] · open [HOURS]</p></div></div>' for k in range(2))
                 + '</div></div>')
    review = card('file', 'Review your request', '', facts_grid([
        ('Product', 'Multi-currency travel card'), ('Currencies', 'USD 1,500'), ('Purpose', 'Leisure / holiday'),
        ('Traveller', 'Ravi Kumar'), ('Travelling to', 'United States'), ('Departure', 'Fri, 18 Dec 2026')])
        + tickbox('decl', 'I declare that this foreign exchange is for the purpose stated, within the RBI Liberalised Remittance Scheme limit, and that the documents are mine.'))
    body = (hero_html + fx_top(3) + main(deliv + review, aside(fx_summary(), side_note('No payment here', 'You pay the provider after it confirms the live rate, fees and KYC.', 'good', 'lock'), provider_note(), label='Your order'))
            + bar('Back', [('card', 'Multi-currency card', 'USD 1,500'), ('package', '{{ dlName }}', 'Hyderabad')], 'Send request', 'The provider calls you with a quote', total='₹[TOTAL]', total_label='Estimated amount'))
    logic = PILL_JS + tick_js('decl', on=('decl',)) + """
    const dl = S.dl || 0;
    return Object.assign(base, declV, { dl: pillv(['Home delivery', 'Branch pickup'], dl, 'dl'), dlName: dl ? 'Branch pickup' : 'Home delivery',
      homeShow: dl ? 'none' : 'block', branchShow: dl ? 'block' : 'none' });
"""
    return page('FX4 · Forex: delivery and review (home delivery or branch, declaration)', body, logic)


# ---------------------------------------------------------------- FX5 REQUEST SENT
def fx5():
    ban = done_banner('Your request is <em style="color: var(--link)">sent</em>', 'An authorised provider calls +91 98765 43210 with the live rate and fees. Nothing is charged until you accept.', 'Request ID', 'JPF[REF]')
    details = card('file', 'Request details', '', facts_grid([
        ('Request ID', 'JPF[REF]'), ('Product', 'Multi-currency travel card'), ('Currencies', 'USD 1,500'),
        ('Purpose', 'Leisure / holiday'), ('Delivery', 'Home delivery · Hyderabad'), ('Provider', '[PROVIDER]'),
        ('Traveller', 'Ravi Kumar'), ('Departure', 'Fri, 18 Dec 2026'), ('Status', 'Awaiting provider quote')]))
    nxt = card('compass', 'What happens next', '', next_steps([
        ('The provider calls with a quote', 'The live rate, card fee and taxes for USD 1,500. The rate holds for the time the provider states.'),
        ('KYC check', 'The provider checks your PAN, passport, visa and ticket, and may ask to see the originals.'),
        ('Pay the provider and receive your card', 'Delivered to your address before Fri, 18 Dec, with the PIN sent separately by the provider.')]))
    body = done_layout(PHOTO, 'Request ID JPF[REF]', 'Almost <em style="color: #E9CF8E">ready</em>', ban, details, nxt,
                       actions_card('Your request', [('eye', 'Track request', True), ('mail', 'Email summary', False), ('x', 'Cancel request', False)]),
                       help_card('Questions about <em style="color: #E9CF8E">forex?</em>', 'Our Hyderabad team answers 24×7 and follows up with the provider for you.'))
    return page('FX5 · Forex: request sent to the provider', body)


if __name__ == '__main__':
    for name, fn in [('FxSearch.html', fx1), ('FxOrder.html', fx2), ('FxKyc.html', fx3), ('FxDelivery.html', fx4), ('FxSent.html', fx5)]:
        print('wrote', write(name, fn()))
