"""Travel Insurance, I1-I5 (run: python docs/web-redesign/build/build_insurance.py).

The screens follow insurance-flow.js: search -> plans -> traveller details -> payment -> policy issued.
Plans, insurers, cover amounts, benefits, destinations, promo codes and the copy are the real ones from that
file; premiums are placeholders, as on every board.
"""
from board_kit import *  # noqa: F401,F403

STEPS = ['Search', 'Choose plan', 'Traveller details', 'Payment', 'Policy issued']
PHOTO = 'destinations/thailand-1600.webp'
THUMB = 'destinations/thailand-480.webp'
PLANS = [  # insurer, name, cover, tag, perks, more
    ('Tata AIG', 'Travel Guard Essential', '$50,000', '', ['Cashless hospitalisation abroad', 'Checked-in baggage loss ₹15,000', 'Flight delay ₹3,000 (after 6 hours)'],
     [('Trip cancellation', '₹25,000'), ('Passport loss', '₹5,000'), ('Personal accident', '₹5,00,000'), ('Adventure sports', 'Not covered'), ('Deductible', '$100'), ('Schengen compliant', 'No')]),
    ('ICICI Lombard', 'Overseas Travel Plus', '$1,00,000', 'RECOMMENDED', ['Cashless hospitalisation abroad', 'Trip cancellation ₹50,000', 'Passport loss ₹10,000'],
     [('Checked-in baggage', '₹25,000'), ('Flight delay', '₹5,000'), ('Personal accident', '₹10,00,000'), ('Adventure sports', 'Not covered'), ('Deductible', '$50'), ('Schengen compliant', 'Yes')]),
    ('HDFC ERGO', 'Explorer Gold', '$1,00,000', 'SCHENGEN COMPLIANT', ['Cashless hospitalisation abroad', 'Adventure sports cover', 'Personal liability $25,000'],
     [('Trip cancellation', '₹50,000'), ('Checked-in baggage', '₹30,000'), ('Passport loss', '₹10,000'), ('Personal accident', '₹10,00,000'), ('Deductible', 'Nil'), ('Schengen compliant', 'Yes')]),
    ('Bajaj Allianz', 'Travel Elite Max', '$2,50,000', 'HIGHEST COVER', ['Cashless hospitalisation abroad', 'Trip cancellation ₹1,00,000', 'Home burglary while away ₹50,000'],
     [('Checked-in baggage', '₹50,000'), ('Flight delay', '₹10,000'), ('Personal accident', '₹25,00,000'), ('Adventure sports', 'Covered'), ('Deductible', 'Nil'), ('Schengen compliant', 'Yes')]),
]


def bigf(label, value, sub, extra=''):
    return (f'<div style="padding: 14px 18px; border: 1px solid var(--fieldbd); border-radius: 16px; background: var(--surface); min-width: 0{"; " + extra if extra else ""}">'
            f'{caps(label)}<p style="font-size: 26px; font-weight: 800; line-height: 1.15; margin-top: 4px; white-space: nowrap">{value}</p><p style="font-size: 13px; color: var(--muted)">{sub}</p></div>')


def pill_group(hole):
    return (f'<div style="display: inline-flex; gap: 4px; padding: 4px; border-radius: 999px; background: var(--field); border: 1px solid var(--border)">'
            f'<sc-for list="{{{{ {hole} }}}}" as="o"><button onClick="{{{{ o.pick }}}}" style="border: 0; border-radius: 999px; padding: 8px 16px; font-size: 13px; font-weight: 800; background: {{{{ o.bg }}}}; color: {{{{ o.fg }}}}; cursor: pointer">{{{{ o.label }}}}</button></sc-for></div>')


PILL_JS = """
    const pills = (labels, cur, key) => labels.map((l, k) => ({ label: l, bg: cur === k ? th.pill : 'transparent', fg: cur === k ? th.pilltext : th.text, pick: () => this.setState({ [key]: k }) }));
"""


def ins_top(step):
    info = (thumb(THUMB, 'Thailand', ['Asia · 1 country', 'Single trip · Regular']) +
            fact('Dates', '12 Dec – 18 Dec', '7 days') + fact('Travellers', '2', 'Age 6 months to 70 years')
            + change_link('Modify search'))
    return topcard(info, STEPS, step, cols='1.4fr 1fr 1fr auto')


def plan_summary(promo=True):
    head = (f'<div style="display: flex; gap: 12px; align-items: center">{tile("shield", 46, 22)}'
            '<div><p style="font-size: 12px; font-weight: 800; color: var(--muted)">ICICI Lombard</p><p style="font-size: 16px; font-weight: 800">Overseas Travel Plus</p>'
            '<p style="font-size: 12px; color: var(--muted)">Medical cover $1,00,000</p></div></div>'
            '<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px; font-size: 13px">'
            '<div style="padding: 10px 12px; border-radius: 10px; background: var(--field)"><p style="color: var(--muted)">Thailand</p><b>12 Dec – 18 Dec</b></div>'
            '<div style="padding: 10px 12px; border-radius: 10px; background: var(--field)"><p style="color: var(--muted)">Travellers</p><b>2</b></div></div>')
    groups = [('Price Details', [row('Base premium', '₹1,736', '2 travellers'), row('GST 18%', '₹234')])]
    if promo:
        groups.append(('', [f'<div style="display: flex; justify-content: space-between; gap: 12px; font-size: 14px"><span style="color: var(--muted)">JPSAFE25 discount<br><span style="font-size: 12px; color: var(--good)">25% off up to ₹2,500</span></span><b style="color: var(--good); white-space: nowrap">− ₹434</b></div>']))
    return summary('Your plan', head, groups, total='₹1,536', total_note='Including GST')


def insurer_note():
    return side_note('Policy issued by ICICI Lombard', 'JackPots World Tours &amp; Travels is the booking agent.', 'plain', 'info')


# ---------------------------------------------------------------- I1 SEARCH
def i1():
    hero_html = hero(PHOTO, 'Travel insurance', 'Travel, <em style="color: #E9CF8E">covered.</em>', 430,
                     'Visa-compliant plans from trusted insurers. Download your policy the moment you pay.')
    form = (f'<div style="display: flex; align-items: center; justify-content: space-between; gap: 14px">{pill_group("trips")}'
            f'<span style="font-size: 13px; color: var(--muted)">{{{{ tripNote }}}}</span></div>'
            '<div style="display: grid; grid-template-columns: 1.3fr 1fr 1fr 1.1fr; gap: 12px">'
            + bigf('Travelling to', 'Thailand', 'Asia · 1 country')
            + bigf('Start date', '12 <span style="font-size: 16px">Dec \'26</span>', 'Saturday')
            + f'<div style="padding: 14px 18px; border: 1px solid var(--fieldbd); border-radius: 16px; background: var(--surface); min-width: 0">{caps("{{ endLabel }}")}<p style="font-size: 26px; font-weight: 800; line-height: 1.15; margin-top: 4px">{{{{ endDay }}}} <span style="font-size: 16px">{{{{ endMon }}}}</span></p><p style="font-size: 13px; color: var(--muted)">{{{{ endSub }}}}</p></div>'
            + f'<div style="padding: 14px 18px; border: 1px solid var(--fieldbd); border-radius: 16px; background: var(--surface)">{caps("No. of travellers")}'
            f'<div style="display: flex; align-items: center; gap: 12px; margin-top: 6px"><button onClick="{{{{ dec }}}}" aria-label="Remove a traveller" style="width: 32px; height: 32px; border-radius: 50%; border: 1.5px solid var(--fieldbd); background: var(--surface); color: var(--text); display: grid; place-items: center; cursor: pointer">{svg("minus", 14)}</button>'
            f'<b style="font-size: 24px">{{{{ pax }}}}</b><button onClick="{{{{ inc }}}}" aria-label="Add a traveller" style="width: 32px; height: 32px; border-radius: 50%; border: 1.5px solid var(--fieldbd); background: var(--surface); color: var(--text); display: grid; place-items: center; cursor: pointer">{svg("plus", 14)}</button>'
            f'<span style="font-size: 14px; font-weight: 700">{{{{ paxWord }}}}</span></div><p style="font-size: 13px; color: var(--muted); margin-top: 4px">Age: 6 months to 70 years</p></div></div>'
            f'<div style="display: flex; align-items: center; gap: 14px">{caps("Type of plan")}{pill_group("ptypes")}<span style="margin-left: auto"></span>{btn("Explore plans", "arrowR", big=True)}</div>')
    top = topcard(f'<div style="display: flex; flex-direction: column; gap: 16px">{form}</div>', cols='1fr', margin=-110)
    partners = ''.join(chip(n, 'field') for n in ['Tata AIG', 'ICICI Lombard', 'Bajaj Allianz', 'HDFC ERGO'])
    trustbar = (f'<div class="sg-surf" style="display: flex; align-items: center; gap: 22px; flex-wrap: wrap; padding: 16px 22px; border-radius: 18px; background: var(--surface); border: 1px solid var(--border)">'
                + ''.join(f'<span style="display: flex; gap: 8px; align-items: center; font-size: 14px; font-weight: 700"><span style="color: var(--good)">{svg("check", 16, 2.6)}</span>{t}</span>'
                          for t in ['Cashless hospitalisation worldwide', 'Schengen visa compliant plans', '24×7 emergency assistance'])
                + f'<span style="margin-left: auto; display: flex; gap: 8px; align-items: center; font-size: 13px; color: var(--muted)">Partner insurers {partners}</span></div>')

    def sec(title, body, eyebrow=''):
        e = f'<p style="font-size: 13px; font-weight: 800; letter-spacing: .14em; text-transform: uppercase; color: var(--link)">{eyebrow}</p>' if eyebrow else ''
        return f'<section style="display: flex; flex-direction: column; gap: 16px">{e}<h2 style="{SERIF}; font-size: 40px; font-weight: 600; line-height: 1">{title}</h2>{body}</section>'
    covers = '<div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px">' + ''.join(
        f'<div class="sg-surf sg-lift" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 22px; display: flex; flex-direction: column; gap: 10px">{tile(i, 46, 22)}<b style="font-size: 18px">{t}</b><p style="font-size: 14px; color: var(--muted)">{s}</p></div>'
        for i, t, s in [('heart', 'Medical cover', 'Hospital bills, doctor visits and emergency evacuation abroad, settled directly with the hospital.'),
                        ('plane', 'Trip cover', 'Trip cancellation, flight delays, lost checked-in baggage and a lost passport.'),
                        ('headset', 'On-trip help', 'One number to call for ambulances, tele-consultation and passport replacement, any time of day.')]) + '</div>'
    claim = '<ol style="list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px">' + ''.join(
        f'<li class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 20px"><p style="{SERIF}; font-size: 40px; font-weight: 600; color: var(--link); line-height: 1">0{n + 1}</p><p style="font-size: 14px; margin-top: 10px">{t}</p></li>'
        for n, t in enumerate(['Read the policy terms we email with your policy.', 'Call the insurer helpline printed on your emergency card.',
                               'Upload the bills and documents the insurer asks for.', 'The approved amount is paid into your bank account.'])) + '</ol>'
    faq = ('<div class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden"><sc-for list="{{ faqs }}" as="q">'
           '<div style="border-bottom: 1px solid var(--border)"><button onClick="{{ q.pick }}" style="width: 100%; display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 18px 22px; border: 0; background: none; color: var(--text); font-size: 16px; font-weight: 800; text-align: left; cursor: pointer">{{ q.q }}'
           f'<span style="color: var(--link); transform: rotate({{{{ q.rot }}}}); transition: transform .25s">{svg("chevD", 18)}</span></button>'
           '<p style="display: {{ q.show }}; padding: 0 22px 18px; font-size: 14px; color: var(--muted); max-width: 820px">{{ q.a }}</p></div></sc-for></div>')
    below = (f'<section style="max-width: 1240px; margin: 26px auto 0; padding: 0 24px; display: flex; flex-direction: column; gap: 48px">{trustbar}'
             + sec('What your plan <em style="color: var(--link)">covers</em>', covers, 'Cover') + sec('How to make a <em style="color: var(--link)">claim</em>', claim, 'Claims')
             + '<div style="display: grid; grid-template-columns: 1fr 1.6fr; gap: 32px; align-items: start">'
             + sec('Questions travellers <em style="color: var(--link)">ask</em>', '<p style="font-size: 15px; color: var(--muted)">Still unsure? Our team answers 24×7 on +91 91778 47799.</p>', 'FAQ') + faq + '</div></section>')
    logic = PILL_JS + """
    const trip = S.trip || 0, pt = S.pt || 0, pax = S.pax || 2, open = S.open === undefined ? 0 : S.open;
    const FAQ = [['Is travel insurance mandatory for a Schengen visa?', 'Yes. Schengen embassies ask for at least €30,000 of medical cover valid in every Schengen country for your whole stay. Plans marked Schengen compliant meet this.'],
      ['Can I buy a policy after I have left India?', 'No. The policy must be bought while you are in India and before your trip starts.'],
      ['Are pre-existing illnesses covered?', 'Most plans cover them only in a life-threatening emergency. Declare any condition on the traveller details screen so the insurer can confirm.'],
      ['How do I cancel my policy?', 'Before the start date you get a full refund less ₹250. Write to insurance@jackpotsworldtours.com or open the booking in My Trips.']];
    return Object.assign(base, {
      trips: pills(['Single trip', 'Annual multi trip'], trip, 'trip'), ptypes: pills(['Regular', 'Student'], pt, 'pt'),
      tripNote: trip ? 'One policy for every trip in a year' : 'A single trip can be at most 180 days',
      endLabel: trip ? 'Cover until' : 'End date', endDay: trip ? '11' : '18', endMon: trip ? "Dec '27" : "Dec '26", endSub: trip ? '1 year · trips up to 45 days each' : 'Friday · 7 days',
      pax, paxWord: pax === 1 ? 'Traveller' : 'Travellers', dec: () => this.setState({ pax: Math.max(1, pax - 1) }), inc: () => this.setState({ pax: Math.min(9, pax + 1) }),
      faqs: FAQ.map(([q, a], k) => ({ q, a, show: open === k ? 'block' : 'none', rot: open === k ? '180deg' : '0deg', pick: () => this.setState({ open: open === k ? -1 : k }) }))
    });
"""
    return page('I1 · Travel insurance: search (try Single / Annual, travellers, plan type, FAQ)', hero_html + top + below, logic)


# ---------------------------------------------------------------- I2 PLANS
def i2():
    hero_html = hero(PHOTO, 'Travel insurance · Thailand', 'Plans for <em style="color: #E9CF8E">Thailand</em>')

    def fgroup(title, body, last=False):
        bd = '' if last else 'border-bottom: 1px solid var(--border); '
        return f'<div style="{bd}padding: 16px 20px; display: flex; flex-direction: column; gap: 10px"><p style="font-size: 14px; font-weight: 800">{title}</p>{body}</div>'
    tick = ('<sc-for list="{{ insurers }}" as="d"><button onClick="{{ d.pick }}" style="display: flex; align-items: center; gap: 10px; border: 0; background: none; padding: 0; color: var(--text); font-size: 14px; cursor: pointer; text-align: left">'
            '<span style="width: 18px; height: 18px; border-radius: 5px; border: 1.5px solid {{ d.bd }}; background: {{ d.mark }}; color: {{ d.tick }}; display: grid; place-items: center">'
            f'{svg("check", 12, 3)}</span>{{{{ d.label }}}}</button></sc-for>')
    radio = ('<sc-for list="{{ covers }}" as="d"><button onClick="{{ d.pick }}" style="display: flex; align-items: center; gap: 10px; border: 0; background: none; padding: 0; color: var(--text); font-size: 14px; cursor: pointer; text-align: left">'
             '<span style="width: 18px; height: 18px; border-radius: 50%; border: 2px solid {{ d.bd }}; box-shadow: inset 0 0 0 3px var(--surface); background: {{ d.mark }}"></span>{{ d.label }}</button></sc-for>')
    sch = (f'<button onClick="{{{{ sch }}}}" style="display: flex; align-items: center; gap: 10px; border: 0; background: none; padding: 0; color: var(--text); font-size: 14px; cursor: pointer; text-align: left">'
           f'<span style="width: 18px; height: 18px; border-radius: 5px; border: 1.5px solid {{{{ schBd }}}}; background: {{{{ schBg }}}}; color: {{{{ schTk }}}}; display: grid; place-items: center">{svg("check", 12, 3)}</span>Schengen visa compliant only</button>')
    rail = (f'<aside aria-label="Filters" style="display: flex; flex-direction: column; gap: 16px; position: sticky; top: 20px">'
            f'<div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden; animation-delay: .25s">'
            f'<div style="padding: 16px 20px; border-bottom: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between"><p style="font-size: 18px; font-weight: 800; display: flex; gap: 8px; align-items: center"><span style="color: var(--link)">{svg("sliders", 18)}</span>Filters</p><button onClick="{{{{ clear }}}}" style="border: 0; background: none; font-size: 13px; font-weight: 800; color: var(--link); cursor: pointer">Clear all</button></div>'
            + fgroup('Insurer', tick) + fgroup('Medical cover', radio) + fgroup('Visa', sch, True) + '</div>'
            + side_note('Going to Europe?', 'Schengen embassies ask for at least €30,000 of medical cover. Plans marked Schengen compliant meet this.', 'plain', 'globe') + '</aside>')
    sort = ('<div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap"><p style="font-size: 15px"><b>{{ count }}</b> · prices are for all 2 travellers, before GST</p><span style="margin-left: auto; font-size: 13px; color: var(--muted)">Sort by</span>'
            '<sc-for list="{{ sorts }}" as="s"><button onClick="{{ s.pick }}" style="border: 1px solid {{ s.bd }}; background: {{ s.bg }}; color: {{ s.fg }}; border-radius: 999px; padding: 8px 14px; font-size: 13px; font-weight: 700; cursor: pointer">{{ s.label }}</button></sc-for></div>')
    cardt = ('<sc-for list="{{ plans }}" as="p"><article class="sg-surf sg-rise" style="background: var(--surface); border: 1.5px solid {{ p.bd }}; border-radius: 20px; overflow: hidden">'
             '<div style="display: grid; grid-template-columns: 1.15fr 1.3fr auto; gap: 24px; align-items: center; padding: 22px 24px">'
             '<div style="display: flex; flex-direction: column; gap: 6px; min-width: 0"><span style="display: {{ p.tagShow }}; align-self: flex-start; font-size: 11px; font-weight: 800; letter-spacing: .08em; padding: 4px 10px; border-radius: 999px; background: var(--chip); color: var(--chiptext)">{{ p.tag }}</span>'
             '<p style="font-size: 13px; font-weight: 800; color: var(--muted)">{{ p.insurer }}</p><h3 style="font-family: \'Cormorant Garamond\', Georgia, serif; font-size: 28px; font-weight: 600; line-height: 1">{{ p.name }}</h3>'
             '<p style="font-size: 14px; color: var(--muted)">Medical cover <b style="color: var(--text)">{{ p.cover }}</b></p></div>'
             '<ul style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px">'
             + ''.join(f'<li style="display: flex; gap: 8px; align-items: center; font-size: 14px"><span style="color: var(--good); flex: none">{svg("check", 16, 2.6)}</span>{{{{ p.k{n} }}}}</li>' for n in range(3)) + '</ul>'
             '<div style="display: flex; flex-direction: column; align-items: flex-end; gap: 6px; padding-left: 22px; border-left: 1px dashed var(--border)"><p style="font-size: 26px; font-weight: 800; line-height: 1">{{ p.total }}</p><p style="font-size: 12px; color: var(--muted)">{{ p.per }} per traveller + GST</p>'
             + btn('Select plan', 'arrowR') +
             '<button onClick="{{ p.more }}" style="border: 0; background: none; font-size: 13px; font-weight: 800; color: var(--link); cursor: pointer; padding: 0">{{ p.moreLabel }}</button></div></div>'
             '<div style="display: {{ p.open }}; border-top: 1px solid var(--border); background: var(--field); padding: 16px 24px"><div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px">' +
             ''.join(f'<div style="display: flex; justify-content: space-between; gap: 10px; padding: 10px 12px; border-radius: 10px; background: var(--surface); font-size: 13px"><span style="color: var(--muted)">{{{{ p.rk{n} }}}}</span><b>{{{{ p.rv{n} }}}}</b></div>' for n in range(6)) +
             '</div></div></article></sc-for>')
    results = sort + cardt
    body = (hero_html + ins_top(1) + main(results, rail, '290px 1fr').replace(
        '<div style="display: flex; flex-direction: column; gap: 20px; min-width: 0">' + results + '</div>\n    ' + rail,
        rail + '\n    <div style="display: flex; flex-direction: column; gap: 16px; min-width: 0">' + results + '</div>'))
    import json as _j
    plans_js = _j.dumps([[a, b, c, d, e, f] for a, b, c, d, e, f in PLANS], ensure_ascii=False)
    logic = f"""
    const P = {plans_js};
    // insurance-flow.js insPremium(): base + day x 7 days, Thailand factor 1, regular plan; x 2 travellers
    const PER = {{ 'Travel Guard Essential': 563, 'Overseas Travel Plus': 868, 'Explorer Gold': 1103, 'Travel Elite Max': 1404 }};
    const inr = (n) => '₹' + Math.round(n).toLocaleString('en-IN');
    const NAMES = ['Tata AIG', 'ICICI Lombard', 'HDFC ERGO', 'Bajaj Allianz'];
    const CV = [['', 'Any amount'], ['lo', 'Up to $50,000'], ['mid', '$50,000 – $1,00,000'], ['hi', 'Above $1,00,000']];
    const ins = S.ins || [], cov = S.cov || '', sc = !!S.sc, so = S.so || 0, open = S.open === undefined ? 1 : S.open;
    const amt = (c) => +c.replace(/[$,]/g, '');
    let rows = P.map((p, i) => ({{ p, i }}));
    if (ins.length) rows = rows.filter((r) => ins.indexOf(r.p[0]) > -1);
    if (cov === 'lo') rows = rows.filter((r) => amt(r.p[2]) <= 50000);
    if (cov === 'mid') rows = rows.filter((r) => amt(r.p[2]) > 50000 && amt(r.p[2]) <= 100000);
    if (cov === 'hi') rows = rows.filter((r) => amt(r.p[2]) > 100000);
    if (sc) rows = rows.filter((r) => r.p[5].some((x) => x[0] === 'Schengen compliant' && x[1] === 'Yes'));
    if (so === 1) rows = rows.slice().sort((a, b) => PER[a.p[1]] - PER[b.p[1]]);
    if (so === 2) rows = rows.slice().sort((a, b) => amt(b.p[2]) - amt(a.p[2]));
    return Object.assign(base, {{
      count: rows.length + (rows.length === 1 ? ' plan' : ' plans'),
      insurers: NAMES.map((n) => Object.assign({{ label: n, pick: () => this.setState({{ ins: ins.indexOf(n) > -1 ? ins.filter((x) => x !== n) : ins.concat([n]) }}) }}, soft(ins.indexOf(n) > -1))),
      covers: CV.map(([k, l]) => Object.assign({{ label: l, pick: () => this.setState({{ cov: k }}) }}, soft(cov === k))),
      sch: () => this.setState({{ sc: !sc }}), schBd: sc ? th.accent : th.fieldbd, schBg: sc ? th.accent : 'transparent', schTk: sc ? th.onaccent : 'transparent',
      clear: () => this.setState({{ ins: [], cov: '', sc: false }}),
      sorts: ['Recommended', 'Price: low to high', 'Cover: highest first'].map((l, k) => ({{ label: l, bd: so === k ? th.pill : th.fieldbd, bg: so === k ? th.pill : 'transparent', fg: so === k ? th.pilltext : th.text, pick: () => this.setState({{ so: k }}) }})),
      plans: rows.map(({{ p, i }}) => ({{ insurer: p[0], name: p[1], per: inr(PER[p[1]]), total: inr(PER[p[1]] * 2), cover: p[2], tag: p[3], tagShow: p[3] ? 'inline-flex' : 'none', bd: p[3] === 'RECOMMENDED' ? th.accent : th.border,
        k0: p[4][0], k1: p[4][1], k2: p[4][2], rk0: p[5][0][0], rv0: p[5][0][1], rk1: p[5][1][0], rv1: p[5][1][1], rk2: p[5][2][0], rv2: p[5][2][1], rk3: p[5][3][0], rv3: p[5][3][1], rk4: p[5][4][0], rv4: p[5][4][1], rk5: p[5][5][0], rv5: p[5][5][1], open: open === i ? 'block' : 'none', moreLabel: open === i ? 'Hide all benefits' : 'View all benefits',
        more: () => this.setState({{ open: open === i ? -1 : i }}) }}))
    }});
"""
    return page('I2 · Travel insurance: plans (filters, sort, View all benefits)', body, logic)


# ---------------------------------------------------------------- I3 TRAVELLERS
def i3():
    hero_html = hero(PHOTO, 'ICICI Lombard · Overseas Travel Plus', 'Traveller <em style="color: #E9CF8E">details</em>')
    rel = 'Spouse'
    t1 = grid12(field('Full name', 'Ravi Kumar', 6, True, 'As on passport'), field('Date of birth', '12 Apr 1988', 3, True, icon='calendar'), field('Gender', 'Male', 3, True, select=True),
                field('Passport number', 'N4829137', 4, True, note='One letter then 7 digits'), field('Nominee name', 'Anita Kumar', 5, True), field('Nominee relation', rel, 3, True, select=True))
    ped = (f'<button onClick="{{{{ ped }}}}" style="display: flex; gap: 10px; align-items: center; border: 0; background: none; color: var(--text); font-size: 14px; cursor: pointer; padding: 0; text-align: left">'
           f'<span style="width: 18px; height: 18px; border-radius: 5px; border: 1.5px solid {{{{ pedBd }}}}; background: {{{{ pedBg }}}}; color: {{{{ pedTk }}}}; display: grid; place-items: center">{svg("check", 12, 3)}</span>This traveller has a pre-existing medical condition</button>'
           f'<div style="display: {{{{ pedShow }}}}">{note("Most plans cover pre-existing illnesses only in a life-threatening emergency. The insurer confirms before the policy is issued.", "warn", "alert")}</div>')
    lead = (f'<div style="border: 1.5px solid var(--accent); border-radius: 16px; overflow: hidden"><div style="display: flex; align-items: center; gap: 10px; padding: 14px 18px; background: var(--chip)">'
            f'<span style="width: 32px; height: 32px; border-radius: 50%; background: var(--accent); color: var(--onaccent); display: grid; place-items: center">{svg("user", 16)}</span>'
            f'<b style="font-size: 15px; flex: 1">Traveller 1</b>{chip("Primary traveller")}</div><div style="padding: 16px 18px; display: flex; flex-direction: column; gap: 14px">{t1}{ped}</div></div>')
    t2f = grid12(field('Full name', '', 6, True, 'As on passport'), field('Date of birth', '', 3, True, 'DD MMM YYYY', icon='calendar'), field('Gender', '', 3, True, 'Select', select=True),
                 field('Passport number', '', 4, True), field('Nominee name', '', 5, True), field('Nominee relation', 'Spouse', 3, True, select=True))
    t2 = (f'<div style="border: 1px solid var(--border); border-radius: 16px; overflow: hidden"><button onClick="{{{{ t2 }}}}" style="width: 100%; display: flex; align-items: center; gap: 10px; padding: 14px 18px; border: 0; background: var(--field); color: var(--text); cursor: pointer; text-align: left">'
          f'<span style="width: 32px; height: 32px; border-radius: 50%; background: var(--surface); color: var(--link); display: grid; place-items: center">{svg("user", 16)}</span>'
          f'<b style="font-size: 15px; flex: 1">Traveller 2</b><span style="font-size: 13px; color: var(--muted)">Add details</span>'
          f'<span style="color: var(--muted); transform: rotate({{{{ t2Rot }}}}); transition: transform .25s">{svg("chevD", 18)}</span></button>'
          f'<div style="display: {{{{ t2Show }}}}; padding: 16px 18px">{t2f}</div></div>')
    trav = card('users', 'Traveller details', 'Enter each name exactly as printed on the passport. The policy is issued in these names.', lead + t2)
    contact = card('mail', 'Contact details', 'Your policy and updates are sent here',
                   grid12(field('Mobile number', '+91 98765 43210', 4, True, icon='phone'), field('Email', 'ravi.kumar@example.com', 5, True, icon='mail'), field('City', 'Hyderabad', 3, True)))
    promo = (f'<div class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 18px 20px; display: flex; flex-direction: column; gap: 12px">'
             f'<p style="font-size: 15px; font-weight: 800; display: flex; gap: 8px; align-items: center"><span style="color: var(--link)">{svg("tag", 16)}</span>Promo code</p>'
             f'<div style="display: flex; gap: 8px"><span style="flex: 1; display: flex; align-items: center; border: 1px solid var(--fieldbd); border-radius: 12px; padding: 10px 12px; background: var(--field)"><input value="JPSAFE25" readonly style="font-size: 14px; font-weight: 700"></span>{btn("Change", None, "navy")}</div>'
             f'<p style="font-size: 13px; color: var(--good); display: flex; gap: 6px; align-items: center">{svg("check", 14, 2.6)}25% off up to ₹2,500 applied</p>'
             f'<p style="font-size: 12px; color: var(--muted)">Use code <b>FIRSTTRIP</b> for 10% off up to ₹1,000 on your first policy.</p></div>')
    body = (hero_html + ins_top(2) + main(trav + contact, aside(plan_summary(), promo, insurer_note(), trust(), label='Your plan'))
            + bar('Back to plans', [('shield', 'Overseas Travel Plus', 'ICICI Lombard · $1,00,000'), ('users', '2 Travellers', 'Thailand · 12–18 Dec')], 'Continue to payment', 'Pay by UPI, card, net banking or wallet', total='₹1,536'))
    logic = """
    const p = !!S.p, on2 = !!S.t2;
    return Object.assign(base, { ped: () => this.setState({ p: !p }), pedShow: p ? 'block' : 'none', pedBd: p ? th.accent : th.fieldbd, pedBg: p ? th.accent : 'transparent', pedTk: p ? th.onaccent : 'transparent',
      t2: () => this.setState({ t2: !on2 }), t2Rot: on2 ? '180deg' : '0deg', t2Show: on2 ? 'block' : 'none' });
"""
    return page('I3 · Travel insurance: traveller details + promo (Traveller 2, pre-existing condition)', body, logic)


# ---------------------------------------------------------------- I4 PAYMENT
def ins_panel():
    banks = ''.join(f'<span style="padding: 12px; border: 1px solid var(--border); border-radius: 12px; font-size: 13px; font-weight: 700; text-align: center">{b}</span>'
                    for b in ['HDFC Bank', 'State Bank of India', 'ICICI Bank', 'Axis Bank', 'Kotak Mahindra Bank'])
    return f'''<div style="border: 1px solid var(--border); border-radius: 16px; padding: 20px; display: flex; flex-direction: column; gap: 16px">
        <div style="display: {{{{ showUpi }}}}; grid-template-columns: repeat(12, 1fr); gap: 12px">{field('UPI ID', 'ravi.kumar@okhdfcbank', 12, True, icon='phone', note='You will get a payment request in your UPI app. Approve it within 5 minutes.')}</div>
        <div style="display: {{{{ showCard }}}}; grid-template-columns: repeat(12, 1fr); gap: 12px">{field('Card number', '', 12, True, 'XXXX XXXX XXXX XXXX', icon='card')}{field('Expiry', '', 6, True, 'MM / YY')}{field('CVV', '', 6, True, '•••')}</div>
        <div style="display: {{{{ showNet }}}}">{caps('Your bank', 'margin-bottom: 10px')}<div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px">{banks}</div></div>
        <div style="display: {{{{ showWallet }}}}">{note('Pay ₹1,536 from your JackPots Wallet. Any shortfall is charged to your saved card.', 'chip', 'wallet', 'JackPots Wallet')}</div>
        <button onClick="{{{{ agree }}}}" style="display: flex; gap: 10px; align-items: flex-start; border: 0; background: none; color: var(--text); font-size: 13px; text-align: left; cursor: pointer; padding: 0"><span style="width: 18px; height: 18px; flex: none; margin-top: 1px; border-radius: 5px; border: 1.5px solid {{{{ agBd }}}}; background: {{{{ agBg }}}}; color: {{{{ agTk }}}}; display: grid; place-items: center">{svg("check", 12, 3)}</span><span>I confirm every traveller is an Indian resident starting the trip from India, and I agree to the policy wording and declarations.</span></button>
        {btn('Pay ₹1,536', 'lock', big=True, extra='width: 100%')}
        {note('Demo mode: no money is taken and no real policy is issued until the insurer integration is live.', 'warn', 'info')}
        <p style="font-size: 12px; color: var(--muted); text-align: center; display: flex; gap: 6px; justify-content: center; align-items: center">{svg('lock', 13)}Secured payment · 256-bit encryption</p>
      </div>'''


def i4():
    hero_html = hero(PHOTO, 'ICICI Lombard · Overseas Travel Plus', 'Secure <em style="color: #E9CF8E">payment</em>')
    band = amount_band('₹1,536', ['<b style="color: var(--bandtext)">Travel insurance</b> · Overseas Travel Plus', 'Thailand · 12 Dec – 18 Dec · 2 travellers', 'Including GST 18%'])
    methods = (f'<div style="display: grid; grid-template-columns: 300px 1fr; gap: 18px; align-items: start"><div style="display: flex; flex-direction: column; gap: 10px">'
               + pay_methods().replace('<b style="font-size: 14px">Wallet</b>', '<b style="font-size: 14px">JackPots Wallet</b>').replace('Popular wallets', 'Your JackPots balance')
               + f'</div>{ins_panel()}</div>')
    pay = card('lock', 'Payment', 'Choose how you would like to pay', methods)
    body = hero_html + ins_top(3) + main(band + pay, aside(plan_summary(), insurer_note(), trust(), label='Your plan')) + bar('Edit traveller details', [('lock', 'Secure payment', 'UPI, cards, net banking, wallet')], 'Pay now', 'Secured payment · 256-bit encryption', total='₹1,536')
    logic = PAY_LOGIC + """
    const a = S.ag !== false;
    return Object.assign(base, PAY, { agree: () => this.setState({ ag: !a }), agBd: a ? th.accent : th.fieldbd, agBg: a ? th.accent : 'transparent', agTk: a ? th.onaccent : 'transparent' });
"""
    return page('I4 · Travel insurance: payment (switch methods, declaration tick)', body, logic)


# ---------------------------------------------------------------- I5 ISSUED
def i5():
    hero_html = hero(PHOTO, 'Booking ID JPI[REF]', 'You\'re <em style="color: #E9CF8E">covered</em>', 360)
    ban = done_banner('Your policy is <em style="color: var(--link)">issued</em>', 'Download your policy below and keep your Booking ID handy. Signed in? It is also in My Trips.', 'Policy number', '[POLICY NO]')
    details = card('file', 'Policy details', 'Policy issued by ICICI Lombard. JackPots World Tours &amp; Travels is the booking agent.', facts_grid([
        ('Booking ID', 'JPI[REF]'), ('Policy number', '[POLICY NO]'), ('Insurer', 'ICICI Lombard'),
        ('Plan', 'Overseas Travel Plus'), ('Coverage', '$1,00,000 medical'), ('Destination', 'Thailand'),
        ('Cover dates', '12 Dec – 18 Dec 2026'), ('Travellers', 'Ravi Kumar, Anita Kumar'), ('Amount paid', '₹1,536')]))
    sos = card('headset', 'In an emergency abroad', '', next_steps([
        ('Call the 24×7 helpline', 'The number is on your ICICI Lombard policy schedule and emergency card.'),
        ('Cashless hospital admission', 'The helpline finds a network hospital and settles the bill directly with it.'),
        ('Claims for anything else', 'Upload the bills and documents the insurer asks for; the approved amount is paid into your bank account.')]))
    body = (hero_html + '<section style="max-width: 1240px; margin: -90px auto 0; padding: 0 24px; position: relative; z-index: 2">' + ban + '</section>'
            + main(details + sos, aside(actions_card('Your policy', [('download', 'Download policy PDF', True), ('eye', 'View in My Trips', False), ('mail', 'Email policy', False), ('print', 'Print', False)]),
                                        help_card('Questions about <em style="color: #E9CF8E">cover?</em>', 'Our team answers 24×7. Before the start date you can cancel for a full refund less ₹250.'), label='Your policy')))
    return page('I5 · Travel insurance: policy issued', body)


if __name__ == '__main__':
    for name, fn in [('InsSearch.html', i1), ('InsPlans.html', i2), ('InsTravellers.html', i3), ('InsPayment.html', i4), ('InsIssued.html', i5)]:
        print('wrote', write(name, fn()))
