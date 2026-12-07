"""Shared pieces for the service flows that have no live supplier yet (villas, trains, buses, cabs, activities, forex).

Their search fields, filters, sort options and sample cards come from marketplace-services.js. Anything a
supplier would supply (names, numbers, times not in that file, prices) is a [PLACEHOLDER].
"""
from board_kit import *  # noqa: F401,F403


def search_card(fields, button, cols, extra='', margin=-110):
    """fields: big-field html blocks; cols: grid columns incl. the button."""
    body = (f'<div style="display: grid; grid-template-columns: {cols}; gap: 12px; align-items: stretch">{"".join(fields)}'
            f'<div style="display: flex; align-items: center">{btn(button, "search", big=True, extra="height: 100%; min-height: 72px")}</div></div>{extra}')
    return topcard(f'<div style="display: flex; flex-direction: column; gap: 14px">{body}</div>', cols='1fr', margin=margin)


def bigf(label, value, sub='', icon=None):
    ic = f'<span style="color: var(--link)">{svg(icon, 16)}</span>' if icon else ''
    s = f'<p style="font-size: 12px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis">{sub}</p>' if sub else ''
    return (f'<div style="padding: 12px 16px; border: 1px solid var(--fieldbd); border-radius: 16px; background: var(--surface); min-width: 0">'
            f'<p style="display: flex; gap: 6px; align-items: center; font-size: 11px; font-weight: 800; letter-spacing: .1em; text-transform: uppercase; color: var(--muted)">{ic}{label}</p>'
            f'<p style="font-size: 20px; font-weight: 800; line-height: 1.2; margin-top: 4px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis">{value}</p>{s}</div>')


def filter_rail(groups, after=''):
    """groups: [(title, [labels], picked indexes, 'check'|'chip')] drawn static; the first group can be live via holes."""
    out = ''
    for n, (title, labels, picked, kind) in enumerate(groups):
        if kind == 'chip':
            body = '<div style="display: flex; flex-wrap: wrap; gap: 8px">' + ''.join(chip(l, 'chip' if i in picked else 'field') for i, l in enumerate(labels)) + '</div>'
        else:
            body = ''.join(
                f'<p style="display: flex; align-items: center; gap: 10px; font-size: 14px"><span style="width: 18px; height: 18px; border-radius: 5px; flex: none; '
                f'border: 1.5px solid {"var(--accent)" if i in picked else "var(--fieldbd)"}; background: {"var(--accent)" if i in picked else "transparent"}; '
                f'color: {"var(--onaccent)" if i in picked else "transparent"}; display: grid; place-items: center">{svg("check", 12, 3)}</span>{l}</p>' for i, l in enumerate(labels))
        bd = '' if n == len(groups) - 1 else 'border-bottom: 1px solid var(--border); '
        out += (f'<div style="{bd}padding: 16px 20px; display: flex; flex-direction: column; gap: 10px">'
                f'<p style="font-size: 14px; font-weight: 800; display: flex; justify-content: space-between">{title}<span style="color: var(--muted)">{svg("chevD", 16)}</span></p>{body}</div>')
    return (f'<aside aria-label="Filters" style="display: flex; flex-direction: column; gap: 16px; position: sticky; top: 20px">'
            f'<div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden; animation-delay: .25s">'
            f'<div style="padding: 16px 20px; border-bottom: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between"><p style="font-size: 18px; font-weight: 800; display: flex; gap: 8px; align-items: center"><span style="color: var(--link)">{svg("sliders", 18)}</span>Filters</p><a href="#" style="font-size: 13px; font-weight: 800; color: var(--link)">Clear all</a></div>'
            f'{out}</div>{after}</aside>')


def rail_left(rail, results, gap=16):
    return (f'<main style="max-width: 1240px; margin: 26px auto 0; padding: 0 24px; display: grid; grid-template-columns: 290px 1fr; gap: 26px; align-items: start">'
            f'{rail}<div style="display: flex; flex-direction: column; gap: {gap}px; min-width: 0">{results}</div></main>')


def sort_bar(count_html):
    return (f'<div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap"><p style="font-size: 15px">{count_html}</p><span style="margin-left: auto; font-size: 13px; color: var(--muted)">Sort</span>'
            '<sc-for list="{{ sorts }}" as="s"><button onClick="{{ s.pick }}" style="border: 1px solid {{ s.bd }}; background: {{ s.bg }}; color: {{ s.fg }}; border-radius: 999px; padding: 8px 14px; font-size: 13px; font-weight: 700; cursor: pointer">{{ s.label }}</button></sc-for></div>')


def sort_js(labels):
    ls = ', '.join("'" + l.replace("'", "\\'") + "'" for l in labels)
    return (f"    const so = S.so || 0;\n    const SORTS = [{ls}].map((l, k) => ({{ label: l, bd: so === k ? th.pill : th.fieldbd, bg: so === k ? th.pill : 'transparent', "
            "fg: so === k ? th.pilltext : th.text, pick: () => this.setState({ so: k }) }));\n")


def pills(hole):
    return (f'<div style="display: inline-flex; gap: 4px; padding: 4px; border-radius: 999px; background: var(--field); border: 1px solid var(--border); flex-wrap: wrap">'
            f'<sc-for list="{{{{ {hole} }}}}" as="o"><button onClick="{{{{ o.pick }}}}" style="border: 0; border-radius: 999px; padding: 8px 16px; font-size: 13px; font-weight: 800; background: {{{{ o.bg }}}}; color: {{{{ o.fg }}}}; cursor: pointer">{{{{ o.label }}}}</button></sc-for></div>')


PILL_JS = """
    const pillv = (labels, cur, key) => labels.map((l, k) => ({ label: l, bg: cur === k ? th.pill : 'transparent', fg: cur === k ? th.pilltext : th.text, pick: () => this.setState({ [key]: k }) }));
"""


def tickbox(hole, text):
    """A live tick (state key = hole): holes <hole>, <hole>Bd/Bg/Tk."""
    return (f'<button onClick="{{{{ {hole} }}}}" style="display: flex; gap: 10px; align-items: flex-start; border: 0; background: none; color: var(--text); font-size: 14px; text-align: left; cursor: pointer; padding: 0">'
            f'<span style="width: 18px; height: 18px; flex: none; margin-top: 2px; border-radius: 5px; border: 1.5px solid {{{{ {hole}Bd }}}}; background: {{{{ {hole}Bg }}}}; color: {{{{ {hole}Tk }}}}; display: grid; place-items: center">{svg("check", 12, 3)}</span><span>{text}</span></button>')


def tick_js(*holes, on=()):
    out = ''
    for h in holes:
        d = 'true' if h in on else 'false'
        out += (f"    const {h}On = S.{h} === undefined ? {d} : S.{h};\n"
                f"    const {h}V = {{ {h}: () => this.setState({{ {h}: !{h}On }}), {h}Bd: {h}On ? th.accent : th.fieldbd, {h}Bg: {h}On ? th.accent : 'transparent', {h}Tk: {h}On ? th.onaccent : 'transparent' }};\n")
    return out


def fold(hole, title, sub, body, icon='user'):
    """A folded block (like Adult 2): holes <hole>, <hole>Rot, <hole>Show."""
    return (f'<div style="border: 1px solid var(--border); border-radius: 16px; overflow: hidden"><button onClick="{{{{ {hole} }}}}" style="width: 100%; display: flex; align-items: center; gap: 10px; padding: 14px 18px; border: 0; background: var(--field); color: var(--text); cursor: pointer; text-align: left">'
            f'<span style="width: 32px; height: 32px; border-radius: 50%; background: var(--surface); color: var(--link); display: grid; place-items: center">{svg(icon, 16)}</span>'
            f'<b style="font-size: 15px; flex: 1">{title}</b><span style="font-size: 13px; color: var(--muted)">{sub}</span>'
            f'<span style="color: var(--muted); transform: rotate({{{{ {hole}Rot }}}}); transition: transform .25s">{svg("chevD", 18)}</span></button>'
            f'<div style="display: {{{{ {hole}Show }}}}; padding: 16px 18px">{body}</div></div>')


def fold_js(*holes):
    out = ''
    for h in holes:
        out += (f"    const {h}On = !!S.{h};\n"
                f"    const {h}V = {{ {h}: () => this.setState({{ {h}: !{h}On }}), {h}Rot: {h}On ? '180deg' : '0deg', {h}Show: {h}On ? 'block' : 'none' }};\n")
    return out


def lead_block(title, badge, body, icon='user'):
    return (f'<div style="border: 1.5px solid var(--accent); border-radius: 16px; overflow: hidden"><div style="display: flex; align-items: center; gap: 10px; padding: 14px 18px; background: var(--chip)">'
            f'<span style="width: 32px; height: 32px; border-radius: 50%; background: var(--accent); color: var(--onaccent); display: grid; place-items: center">{svg(icon, 16)}</span>'
            f'<b style="font-size: 15px; flex: 1">{title}</b>{chip(badge) if badge else ""}</div><div style="padding: 16px 18px; display: flex; flex-direction: column; gap: 14px">{body}</div></div>')


def contact_card(sub='Your tickets and updates go here'):
    return card('mail', 'Contact details', sub, grid12(field('Email', 'ravi.kumar@example.com', 6, True, icon='mail'), field('Mobile', '+91 98765 43210', 6, True, icon='phone')))


def pay_section(product, lines):
    band = amount_band('₹[TOTAL]', [f'<b style="color: var(--bandtext)">{product}</b>'] + list(lines) + ['Booking reference <b style="color: var(--bandtext)">[REF]</b>'])
    methods = f'<div style="display: grid; grid-template-columns: 300px 1fr; gap: 18px; align-items: start"><div style="display: flex; flex-direction: column; gap: 10px">{pay_methods()}</div>{pay_panel()}</div>'
    return band + card('lock', 'Complete your payment', 'Choose how you would like to pay', methods)


def done_layout(photo, eyebrow, hero_title, banner, details, nxt, actions, help_html):
    hero_html = hero(photo, eyebrow, hero_title, 360)
    return (hero_html + '<section style="max-width: 1240px; margin: -90px auto 0; padding: 0 24px; position: relative; z-index: 2">' + banner + '</section>'
            + main(details + nxt, aside(actions, help_html, label='Your booking')))


def sec_title(eyebrow, title):
    return (f'<div style="display: flex; flex-direction: column; gap: 6px"><p style="font-size: 13px; font-weight: 800; letter-spacing: .14em; text-transform: uppercase; color: var(--link)">{eyebrow}</p>'
            f'<h2 style="{SERIF}; font-size: 36px; font-weight: 600; line-height: 1">{title}</h2></div>')


def preview_note(what):
    return note(f'{what} come from the supplier once it is connected. Until then the site shows these screens as a preview and our team confirms every booking by phone.', 'field', 'info', 'Supplier details')
