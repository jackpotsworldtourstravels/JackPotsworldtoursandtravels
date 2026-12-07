"""Shared parts for the service boards (docs/web-redesign/boards/*.html).

The flight and hotel boards were exported from the claude.ai Design canvas. Every service board
built here reuses their exact <head> (fonts, motion classes) and the small runtime that runs the
canvas template as a plain page, both read from boards/HotelGuests.html, so a new board matches
F1-F8 and H1-H7 to the pixel: same tokens, header, hero, overlapping card, stepper, rail and bar.

A board is: page(title, body, logic) where body is the template HTML (it may use {{ holes }},
<sc-for list="{{ x }}" as="y"> and onClick="{{ fn }}", nothing else) and logic is the JavaScript
body of renderVals() after `base` (it returns Object.assign(base, {...})).

Prices are never invented: amounts are the ₹[PRICE] / ₹[TOTAL] placeholders the boards use.
"""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
BOARDS = os.path.normpath(os.path.join(HERE, '..', 'boards'))
_SRC = open(os.path.join(BOARDS, 'HotelGuests.html'), encoding='utf-8').read()

_HEAD = _SRC[:_SRC.index('<style>body{margin:0}</style>')]
_HEAD = re.sub(r'<title>.*?</title>', '<title>%TITLE%</title>', _HEAD, count=1, flags=re.S)
_RT_START = _SRC.index('<script>\n// Minimal stand-in')
RUNTIME = _SRC[_RT_START:_SRC.index('</script>', _RT_START) + len('</script>')]
_TPL_START = _SRC.index('<div class="sg-root"')
ROOT_OPEN = _SRC[_TPL_START:_SRC.index('>', _TPL_START) + 1]
_HDR_START = _SRC.index('<header style="position: absolute')
HEADER = _SRC[_HDR_START:_SRC.index('</header>', _HDR_START) + len('</header>')]
_FT_START = _SRC.index('<footer style="border-top')
FOOTER = _SRC[_FT_START:_SRC.index('</footer>', _FT_START) + len('</footer>')]

ASSET = '../../../frontend/assets/'
SERIF = "font-family: 'Cormorant Garamond', Georgia, serif"
CAPS = 'font-size: 12px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; color: var(--muted)'

# Lucide-style icon paths (24x24, stroke).
ICONS = {
    'check': 'M20 6 9 17l-5-5',
    'arrowR': 'M5 12h14M12 5l7 7-7 7',
    'arrowL': 'M19 12H5M12 19l-7-7 7-7',
    'chevD': 'm6 9 6 6 6-6',
    'chevR': 'm9 18 6-6-6-6',
    'user': 'M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
    'users': 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75',
    'shield': 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10zM9 12l2 2 4-4',
    'headset': 'M3 18v-6a9 9 0 0 1 18 0v6M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z',
    'clock': 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2',
    'calendar': 'M8 2v4M16 2v4M3 10h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z',
    'pin': 'M12 22s7-6.2 7-12a7 7 0 1 0-14 0c0 5.8 7 12 7 12zM12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z',
    'search': 'M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.3-4.3',
    'edit': 'M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z',
    'bed': 'M2 4v16M2 8h18a2 2 0 0 1 2 2v10M2 17h20M6 8v9',
    'hotel': 'M4 21V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v16M16 9h2a2 2 0 0 1 2 2v10M2 21h20M8 7h4M8 11h4M8 15h4',
    'plane': 'M17.8 19.2 16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9.1-1.1.5l-.3.5c-.2.5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3.4.8.5 1.3.3l.5-.2c.4-.3.6-.7.5-1.2z',
    'car': 'M19 17h2c.6 0 1-.4 1-1v-3c0-.9-.7-1.7-1.5-1.9L18 10l-2.7-3.6A2 2 0 0 0 13.7 6H8.3a2 2 0 0 0-1.6.8L4 10l-2.5 1.1C.7 11.3 0 12.1 0 13v3c0 .6.4 1 1 1h2M7 17a2 2 0 1 0 0 0M17 17a2 2 0 1 0 0 0M9 17h6',
    'coffee': 'M17 8h1a4 4 0 1 1 0 8h-1M3 8h14v9a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4zM6 2v2M10 2v2M14 2v2',
    'camera': 'M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3zM12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
    'ticket': 'M2 9a3 3 0 0 0 0 6v2a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-2a3 3 0 0 0 0-6V7a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2zM13 5v2M13 17v2M13 11v2',
    'star': 'm12 2 3.1 6.3 6.9 1-5 4.9 1.2 6.8L12 17.8 5.8 21l1.2-6.8-5-4.9 6.9-1z',
    'sun': 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4',
    'globe': 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z',
    'heart': 'M19 14c1.5-1.5 3-3.2 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.8 0-3 .5-4.5 2-1.5-1.5-2.7-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4 3 5.5l7 7z',
    'mountain': 'm8 3 4 8 5-5 5 15H2z',
    'tag': 'M12.6 2.6A2 2 0 0 0 11.2 2H4a2 2 0 0 0-2 2v7.2a2 2 0 0 0 .6 1.4l8.7 8.7a2.4 2.4 0 0 0 3.4 0l6.6-6.6a2.4 2.4 0 0 0 0-3.4zM7.5 7.5h.01',
    'card': 'M2 5h20v14H2zM2 10h20M6 15h4',
    'phone': 'M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2zM12 18h.01',
    'bank': 'M3 21h18M3 10h18M5 6l7-3 7 3M4 10v11M20 10v11M8 14v3M12 14v3M16 14v3',
    'wallet': 'M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4',
    'lock': 'M5 11h14v10H5zM8 11V7a4 4 0 0 1 8 0v4',
    'file': 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8M8 17h5',
    'download': 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3',
    'mail': 'M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM22 6l-10 7L2 6',
    'print': 'M6 9V2h12v7M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2M6 14h12v8H6z',
    'eye': 'M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
    'info': 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 16v-4M12 8h.01',
    'alert': 'M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0zM12 9v4M12 17h.01',
    'x': 'M18 6 6 18M6 6l12 12',
    'plus': 'M12 5v14M5 12h14',
    'minus': 'M5 12h14',
    'upload': 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12',
    'package': 'M16.5 9.4 7.5 4.2M21 16V8a2 2 0 0 0-1-1.7l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.7l7 4a2 2 0 0 0 2 0l7-4a2 2 0 0 0 1-1.7zM3.3 7 12 12l8.7-5M12 22V12',
    'map': 'M9 3 3 6v15l6-3 6 3 6-3V3l-6 3zM9 3v15M15 6v15',
    'sliders': 'M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6',
    'percent': 'M19 5 5 19M6.5 9a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM17.5 20a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z',
    'compass': 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM16.2 7.8l-2.1 6.3-6.3 2.1 2.1-6.3z',
    'gift': 'M20 12v10H4V12M2 7h20v5H2zM12 22V7M12 7H7.5a2.5 2.5 0 0 1 0-5C11 2 12 7 12 7zM12 7h4.5a2.5 2.5 0 0 0 0-5C13 2 12 7 12 7z',
    'qr': 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h3v3h-3zM18 18h3v3h-3zM14 18h.01M18 14h3',
}


def svg(name, size=20, sw=2, style=''):
    st = f' style="{style}"' if style else ''
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"{st}>'
            f'<path d="{ICONS[name]}"/></svg>')


def tile(name, size=40, icon=20, bg='var(--chip)', fg='var(--link)', radius=12):
    return (f'<span style="width: {size}px; height: {size}px; border-radius: {radius}px; background: {bg}; color: {fg}; '
            f'display: grid; place-items: center; flex: none">{svg(name, icon)}</span>')


def chip(text, kind='chip'):
    bg, fg = {'chip': ('var(--chip)', 'var(--chiptext)'), 'good': ('var(--goodbg)', 'var(--good)'),
              'warn': ('var(--warnbg)', 'var(--warn)'), 'pill': ('var(--pill)', 'var(--pilltext)'),
              'field': ('var(--field)', 'var(--muted)')}[kind]
    return (f'<span style="display: inline-flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 800; '
            f'padding: 4px 10px; border-radius: 999px; background: {bg}; color: {fg}; white-space: nowrap">{text}</span>')


def caps(text, extra=''):
    return f'<p style="{CAPS}{"; " + extra if extra else ""}">{text}</p>'


def btn(text, icon='arrowR', kind='accent', big=False, extra='', click=''):
    pad = '16px 26px' if big else '12px 18px'
    fs = '16px' if big else '14px'
    styles = {'accent': 'border: 0; background: var(--accent); color: var(--onaccent)',
              'navy': 'border: 0; background: var(--pill); color: var(--pilltext)',
              'ghost': 'border: 1px solid var(--fieldbd); background: transparent; color: var(--text)',
              'link': 'border: 0; background: none; color: var(--link); padding: 0'}[kind]
    if kind == 'link':
        pad = '0'
    ic = svg(icon, 18 if big else 16) if icon else ''
    oc = f' onClick="{{{{ {click} }}}}"' if click else ''
    return (f'<button class="fl-btn"{oc} style="display: inline-flex; align-items: center; justify-content: center; gap: 10px; '
            f'border-radius: {14 if big else 12}px; padding: {pad}; {styles}; font-size: {fs}; font-weight: 800; cursor: pointer{"; " + extra if extra else ""}">'
            f'{text}{ic}</button>')


def field(label, value='', span=6, req=False, placeholder='', select=False, icon=None, note=''):
    star = ' <span style="color: #C0392B">*</span>' if req else ''
    lead = f'<span style="color: var(--muted); display: flex">{svg(icon, 16)}</span>' if icon else ''
    tail = f'<span style="color: var(--muted); display: flex">{svg("chevD", 16)}</span>' if select else ''
    nt = f'<span style="font-size: 12px; color: var(--muted)">{note}</span>' if note else ''
    return (f'<label style="grid-column: span {span}; display: flex; flex-direction: column; gap: 6px; min-width: 0">'
            f'<span style="font-size: 12px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--muted)">{label}{star}</span>'
            f'<span style="display: flex; align-items: center; gap: 8px; border: 1px solid var(--fieldbd); border-radius: 12px; padding: 12px 14px; background: var(--surface)">'
            f'{lead}<input value="{value}" placeholder="{placeholder}" readonly style="font-size: 15px; font-weight: 600; min-width: 0; flex: 1">{tail}</span>{nt}</label>')


def grid12(*fields, gap=12):
    return f'<div style="display: grid; grid-template-columns: repeat(12, 1fr); gap: {gap}px">{"".join(fields)}</div>'


def card(icon, title, sub='', body='', right='', delay='.25s', pad='20px 26px 26px', head=True):
    h = ''
    if head:
        s = f'<p style="font-size: 14px; color: var(--muted); margin-top: 3px">{sub}</p>' if sub else ''
        h = (f'<div style="display: flex; align-items: center; gap: 14px; padding: 22px 26px; border-bottom: 1px solid var(--border)">'
             f'{tile(icon)}<div style="flex: 1; min-width: 0"><h2 style="font-size: 21px; font-weight: 800">{title}</h2>{s}</div>{right}</div>')
    return (f'<section class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 20px; animation-delay: {delay}">'
            f'{h}<div style="padding: {pad}; display: flex; flex-direction: column; gap: 18px">{body}</div></section>')


def note(text, kind='good', icon='shield', title=''):
    bg = {'good': 'var(--goodbg)', 'warn': 'var(--warnbg)', 'field': 'var(--field)', 'chip': 'var(--chip)'}[kind]
    fg = {'good': 'var(--good)', 'warn': 'var(--warn)', 'field': 'var(--link)', 'chip': 'var(--link)'}[kind]
    t = f'<b style="font-size: 14px">{title}</b><br>' if title else ''
    return (f'<div style="background: {bg}; border-radius: 14px; padding: 14px 16px; display: flex; gap: 12px; align-items: flex-start">'
            f'<span style="color: {fg}; flex: none">{svg(icon, 20)}</span><div style="font-size: 13px; line-height: 1.5">{t}<span style="color: var(--muted)">{text}</span></div></div>')


def hero(photo, eyebrow, title_html, min_h=350, sub='', pad_top=130):
    s = f'<p class="sg-rise" style="font-size: 16px; color: rgba(255,255,255,0.9); max-width: 640px; text-shadow: 0 1px 14px rgba(7,17,31,.75); animation-delay: .15s">{sub}</p>' if sub else ''
    return f'''<section style="position: relative; overflow: hidden; background: #07111F; min-height: {min_h}px; display: flex">
    <img class="sg-ken" src="{ASSET}{photo}" alt="" style="position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover">
    <div aria-hidden="true" style="position: absolute; inset: 0; background: linear-gradient(180deg, rgba(7,17,31,0) 0%, rgba(7,17,31,0.1) 40%, rgba(7,17,31,0.45) 80%, rgba(7,17,31,0.35) 100%)"></div>
    <div aria-hidden="true" style="position: absolute; left: 0; right: 0; top: 0; height: 240px; background: linear-gradient(180deg, var(--top) 0%, var(--top) 22%, rgba(0,0,0,0) 100%); opacity: 0.94; transition: background .35s ease"></div>
    <div aria-hidden="true" style="position: absolute; left: 0; right: 0; bottom: 0; height: 170px; background: linear-gradient(180deg, rgba(0,0,0,0) 0%, var(--bg) 92%); transition: background .35s ease"></div>
    {HEADER}
    <div style="position: relative; max-width: 1240px; width: 100%; box-sizing: border-box; margin: 0 auto; padding: {pad_top}px 24px 0; display: flex; flex-direction: column; gap: 10px; color: #FFFFFF">
      <p class="sg-rise" style="font-size: 13px; font-weight: 700; letter-spacing: 0.16em; text-transform: uppercase; color: #E9CF8E">{eyebrow}</p>
      <h1 class="sg-rise" style="{SERIF}; font-weight: 500; font-size: 62px; line-height: 0.98; animation-delay: .1s">{title_html}</h1>
      {s}
    </div>
  </section>'''


def stepper(steps, current):
    """steps: labels; the first is always done (Search). current: index of the live step."""
    out = []
    for i, lab in enumerate(steps):
        if i:
            out.append(f'<li aria-hidden="true" style="flex: 1; min-width: 14px; height: 2px; border-radius: 2px; background: {"var(--accent)" if i <= current else "var(--border)"}"></li>')
        if i < current:
            out.append(f'<li style="display: flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 700; color: var(--text); white-space: nowrap"><span style="width: 26px; height: 26px; border-radius: 50%; background: var(--accent); color: var(--onaccent); display: grid; place-items: center">{svg("check", 14, 3)}</span>{lab}</li>')
        elif i == current:
            out.append(f'<li aria-current="step" style="display: flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 800; color: var(--text); white-space: nowrap"><span style="width: 26px; height: 26px; border-radius: 50%; border: 2px solid var(--accent); background: var(--chip); color: var(--link); display: grid; place-items: center; font-size: 12px; font-weight: 800; box-shadow: 0 0 0 5px var(--chip)">{i}</span>{lab}</li>')
        else:
            out.append(f'<li style="display: flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 600; color: var(--muted); white-space: nowrap"><span style="width: 26px; height: 26px; border-radius: 50%; border: 1.5px solid var(--fieldbd); color: var(--muted); display: grid; place-items: center; font-size: 12px; font-weight: 700">{i}</span>{lab}</li>')
    return f'<ol aria-label="Booking steps" style="list-style: none; margin: 0; padding: 0; display: flex; align-items: center; gap: 10px">{"".join(out)}</ol>'


def topcard(info, steps=None, current=1, cols='1.5fr 1.6fr 1fr auto', margin=-118):
    st = ''
    tail = ''
    if steps:
        st = f'<div style="border-top: 1px solid var(--border); background: var(--field); padding: 16px 28px">{stepper(steps, current)}</div>'
        tail = f'<p style="margin-top: 12px; font-size: 13px; color: var(--muted)">Step {current} of {len(steps) - 1} · <b style="color: var(--text)">{steps[current]}</b></p>'
    return f'''<section style="max-width: 1240px; margin: {margin}px auto 0; padding: 0 24px; position: relative; z-index: 2">
    <div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 22px; box-shadow: 0 24px 60px rgba(0,0,0,0.22); overflow: hidden; animation-delay: .15s">
      <div style="display: grid; grid-template-columns: {cols}; gap: 28px; align-items: center; padding: 20px 28px">{info}</div>
      {st}
    </div>
    {tail}
  </section>'''


def fact(label, value, sub='', align='left'):
    s = f'<p style="font-size: 13px; color: var(--muted); margin-top: 2px">{sub}</p>' if sub else ''
    return f'<div style="text-align: {align}; min-width: 0">{caps(label)}<p style="font-size: 20px; font-weight: 800; margin-top: 3px">{value}</p>{s}</div>'


def thumb(photo, title, lines, w=92, h=68):
    ls = ''.join(f'<p style="font-size: 13px; color: var(--muted)">{x}</p>' for x in lines)
    return (f'<div style="display: flex; gap: 14px; align-items: center; min-width: 0"><img src="{ASSET}{photo}" alt="" style="width: {w}px; height: {h}px; border-radius: 12px; object-fit: cover; flex: none">'
            f'<div style="min-width: 0"><p style="font-size: 17px; font-weight: 800">{title}</p>{ls}</div></div>')


def change_link(text='Change'):
    return f'<a href="#" style="font-size: 13px; font-weight: 800; color: var(--link); display: flex; align-items: center; gap: 6px; white-space: nowrap">{svg("edit", 14)}{text}</a>'


def main(left, aside, cols='1fr 370px'):
    return f'''<main style="max-width: 1240px; margin: 26px auto 0; padding: 0 24px; display: grid; grid-template-columns: {cols}; gap: 26px; align-items: start">
    <div style="display: flex; flex-direction: column; gap: 20px; min-width: 0">{left}</div>
    {aside}
  </main>'''


def aside(*blocks, label='Booking summary'):
    return f'<aside aria-label="{label}" style="display: flex; flex-direction: column; gap: 16px; position: sticky; top: 20px">{"".join(blocks)}</aside>'


def row(label, value, sub='', strong=False):
    s = f'<br><span style="font-size: 12px">{sub}</span>' if sub else ''
    return (f'<div style="display: flex; justify-content: space-between; gap: 12px; font-size: 14px"><span style="color: var(--muted)">{label}{s}</span>'
            f'<span style="font-weight: {800 if strong else 700}; color: var(--text); white-space: nowrap">{value}</span></div>')


def summary(title='Booking Summary', head='', groups=(), total='₹[TOTAL]', total_note='Inclusive of all taxes', extra=''):
    """groups: [(caps label or '', [row html...])]"""
    hd = f'<div style="padding: 16px 20px; border-bottom: 1px solid var(--border); display: flex; flex-direction: column; gap: 14px">{head}</div>' if head else ''
    gs = ''.join(
        f'<div style="padding: 14px 20px; border-bottom: 1px solid var(--border); display: flex; flex-direction: column; gap: 9px">'
        f'{caps(lab) if lab else ""}{"".join(rows)}</div>' for lab, rows in groups)
    return f'''<div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; overflow: hidden; animation-delay: .3s">
        <div style="padding: 18px 20px; border-bottom: 1px solid var(--border)"><p style="font-size: 18px; font-weight: 800">{title}</p></div>
        {hd}{gs}{extra}
        <div style="padding: 16px 20px; background: var(--chip); display: flex; justify-content: space-between; align-items: flex-end; gap: 12px">
          <div><p style="font-size: 15px; font-weight: 800">Total Amount</p><p style="font-size: 12px; color: var(--muted); max-width: 170px">{total_note}</p></div>
          <p style="font-size: 24px; font-weight: 800; text-align: right; white-space: nowrap">{total}</p>
        </div>
      </div>'''


def side_note(title, text, kind='good', icon='shield'):
    bg = 'var(--goodbg)' if kind == 'good' else ('var(--warnbg)' if kind == 'warn' else 'var(--surface)')
    fg = 'var(--good)' if kind == 'good' else ('var(--warn)' if kind == 'warn' else 'var(--link)')
    return (f'<div class="sg-surf" style="background: {bg}; border: 1px solid var(--border); border-radius: 18px; padding: 16px 18px; display: flex; gap: 12px">'
            f'<span style="color: {fg}">{svg(icon, 20)}</span><div style="font-size: 13px"><b style="font-size: 14px">{title}</b><br><span style="color: var(--muted)">{text}</span></div></div>')


def trust():
    def it(icon, t, s, last=False):
        bd = '' if last else '; border-bottom: 1px solid var(--border)'
        return (f'<div style="display: flex; gap: 12px; align-items: center; padding: 12px 0{bd}">{tile(icon, 36, 18, radius=10)}'
                f'<div style="font-size: 13px"><b>{t}</b><br><span style="color: var(--muted)">{s}</span></div></div>')
    return (f'<div class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 6px 18px">'
            f'{it("shield", "Secure booking", "Your data is protected")}{it("headset", "24/7 customer support", "We\'re here to help you anytime", True)}</div>')


def help_card(title_html='Need a change? <em style="color: #E9CF8E">We\'re up.</em>', text='Our Hyderabad team answers 24×7 for date changes, travellers and add-ons.'):
    return f'''<div class="sg-surf" style="background: var(--band); color: var(--bandtext); border-radius: 18px; padding: 20px">
        <p style="{SERIF}; font-size: 26px; font-weight: 600; line-height: 1.1">{title_html}</p>
        <p style="font-size: 13px; color: var(--bandmuted); margin-top: 8px">{text}</p>
        <p style="font-size: 14px; font-weight: 800; margin-top: 12px; display: flex; gap: 8px; align-items: center"><span style="color: #E9CF8E">{svg('headset', 16)}</span>+91 91778 47799</p>
        <p style="font-size: 14px; font-weight: 800; margin-top: 6px; display: flex; gap: 8px; align-items: center"><span style="color: #E9CF8E">{svg('mail', 16)}</span>support@jackpotsworldtours.com</p>
      </div>'''


def bar(back, items, cta, cta_note='', total='₹[TOTAL]', total_label='Total Amount'):
    """items: [(icon, bold, sub)]"""
    its = ''
    for ic, b, s in items:
        its += (f'<span style="width: 1px; height: 34px; background: var(--border)"></span>'
                f'<div style="display: flex; align-items: center; gap: 10px; font-size: 13px; color: var(--muted)"><span style="color: var(--link)">{svg(ic, 20)}</span>'
                f'<span><b style="color: var(--text)">{b}</b><br>{s}</span></div>')
    cn = f'<span style="font-size: 12px; color: var(--muted)">{cta_note}</span>' if cta_note else ''
    tl = (f'<div style="margin-left: auto; text-align: right"><p style="font-size: 12px; color: var(--muted)">{total_label}</p>'
          f'<p style="font-size: 24px; font-weight: 800; line-height: 1.1">{total}</p></div>') if total else '<div style="margin-left: auto"></div>'
    return f'''<div style="position: sticky; bottom: 0; z-index: 5; margin-top: 36px; background: var(--surface); border-top: 1px solid var(--border); box-shadow: 0 -14px 40px rgba(0,0,0,0.10)">
    <div style="max-width: 1240px; margin: 0 auto; padding: 16px 24px; display: flex; align-items: center; gap: 22px">
      <a href="#" style="display: flex; align-items: center; gap: 8px; padding: 12px 16px; border-radius: 12px; border: 1px solid var(--fieldbd); font-size: 14px; font-weight: 700">{svg('arrowL', 16)}{back}</a>
      <div style="display: flex; align-items: center; gap: 10px; font-size: 13px; color: var(--muted)"><span style="color: var(--good)">{svg('shield', 22)}</span><span><b style="color: var(--text)">Secure booking</b><br>Your data is protected</span></div>
      {its}
      {tl}
      <div style="display: flex; flex-direction: column; align-items: flex-end; gap: 4px">{btn(cta, big=True)}{cn}</div>
    </div>
  </div>'''


def counter(label, sub, value_hole, dec, inc):
    b = ('display: grid; place-items: center; width: 36px; height: 36px; border-radius: 50%; border: 1.5px solid var(--fieldbd); '
         'background: var(--surface); color: var(--text); cursor: pointer')
    return (f'<div style="display: flex; align-items: center; gap: 16px; padding: 14px 18px; border: 1px solid var(--border); border-radius: 14px">'
            f'<div style="flex: 1"><b style="font-size: 15px">{label}</b><p style="font-size: 13px; color: var(--muted)">{sub}</p></div>'
            f'<button onClick="{{{{ {dec} }}}}" aria-label="Fewer" style="{b}">{svg("minus", 16)}</button>'
            f'<b style="font-size: 20px; min-width: 24px; text-align: center">{{{{ {value_hole} }}}}</b>'
            f'<button onClick="{{{{ {inc} }}}}" aria-label="More" style="{b}">{svg("plus", 16)}</button></div>')


def pay_methods(sel_hole_prefix='pm'):
    """Four payment methods (UPI, Card, Net banking, Wallet) driven by state pm; holes pmX* from pay_logic()."""
    ms = [('upi', 'phone', 'UPI', 'GPay, PhonePe, Paytm, BHIM'), ('card', 'card', 'Credit / Debit card', 'Visa, Mastercard, Amex, RuPay'),
          ('net', 'bank', 'Net banking', '50+ banks supported'), ('wallet', 'wallet', 'Wallet', 'Popular wallets')]
    out = ''
    for k, ic, t, s in ms:
        out += (f'<button onClick="{{{{ pick_{k} }}}}" style="display: flex; align-items: center; gap: 12px; padding: 14px 16px; border-radius: 14px; '
                f'border: 1.5px solid {{{{ pm_{k}.bd }}}}; background: {{{{ pm_{k}.bg }}}}; text-align: left; cursor: pointer; color: var(--text)">'
                f'<span style="width: 38px; height: 38px; border-radius: 10px; background: {{{{ pm_{k}.tile }}}}; color: {{{{ pm_{k}.tfg }}}}; display: grid; place-items: center; flex: none">{svg(ic, 18)}</span>'
                f'<span style="flex: 1"><b style="font-size: 14px">{t}</b><br><span style="font-size: 12px; color: var(--muted)">{s}</span></span>'
                f'<span style="width: 18px; height: 18px; border-radius: 50%; border: 2px solid {{{{ pm_{k}.bd }}}}; box-shadow: inset 0 0 0 3px var(--surface); background: {{{{ pm_{k}.dot }}}}"></span></button>')
    return out


PAY_LOGIC = """
    const pmk = this.state.pm || 'upi';
    const pmv = (k) => ({ bd: pmk === k ? th.accent : th.border, bg: pmk === k ? th.chip : th.surface, tile: pmk === k ? th.accent : th.field, tfg: pmk === k ? th.onaccent : th.link, dot: pmk === k ? th.accent : 'transparent' });
    const PAY = { pm_upi: pmv('upi'), pm_card: pmv('card'), pm_net: pmv('net'), pm_wallet: pmv('wallet'),
      pick_upi: () => this.setState({ pm: 'upi' }), pick_card: () => this.setState({ pm: 'card' }), pick_net: () => this.setState({ pm: 'net' }), pick_wallet: () => this.setState({ pm: 'wallet' }),
      showUpi: pmk === 'upi' ? 'grid' : 'none', showCard: pmk === 'card' ? 'grid' : 'none', showNet: pmk === 'net' ? 'block' : 'none', showWallet: pmk === 'wallet' ? 'block' : 'none' };
"""


def pay_panel(amount='₹[TOTAL]'):
    """The method panel the flight board F7 draws: QR for UPI, a card form, a bank list, a wallet list."""
    qr = ''.join(f'<span style="background: {"var(--text)" if (i * 7 + i // 9) % 3 else "transparent"}; border-radius: 1px"></span>' for i in range(81))
    banks = ''.join(f'<span style="padding: 12px; border: 1px solid var(--border); border-radius: 12px; font-size: 13px; font-weight: 700; text-align: center">{b}</span>'
                    for b in ['HDFC Bank', 'ICICI Bank', 'SBI', 'Axis Bank', 'Kotak', 'Other banks'])
    wallets = ''.join(f'<span style="padding: 12px; border: 1px solid var(--border); border-radius: 12px; font-size: 13px; font-weight: 700; text-align: center">{b}</span>'
                      for b in ['Paytm', 'PhonePe', 'Amazon Pay', 'Mobikwik'])
    return f'''<div style="border: 1px solid var(--border); border-radius: 16px; padding: 20px; display: flex; flex-direction: column; gap: 16px">
        <div style="display: {{{{ showUpi }}}}; grid-template-columns: 150px 1fr; gap: 20px; align-items: center">
          <div style="padding: 12px; border: 1px solid var(--border); border-radius: 14px; background: #FFFFFF"><div aria-label="Sample QR code" style="display: grid; grid-template-columns: repeat(9, 1fr); gap: 2px; aspect-ratio: 1; filter: none">{qr.replace('var(--text)', '#0B1D35')}</div></div>
          <div><p style="font-size: 18px; font-weight: 800">Scan to pay with any UPI app</p><p style="font-size: 13px; color: var(--muted); margin-top: 6px">Open GPay, PhonePe, Paytm or BHIM and scan this code. The page moves on by itself once the payment goes through.</p>
          <p style="font-size: 12px; font-weight: 700; color: var(--warn); margin-top: 8px">Sample QR: a live one is made for each payment</p></div>
        </div>
        <div style="display: {{{{ showCard }}}}; grid-template-columns: repeat(12, 1fr); gap: 12px">{field('Card number', '', 12, True, '1234 5678 9012 3456', icon='card')}{field('Name on card', '', 6, True, 'As printed on the card')}{field('Expiry', '', 3, True, 'MM / YY')}{field('CVV', '', 3, True, '•••')}</div>
        <div style="display: {{{{ showNet }}}}"><div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px">{banks}</div></div>
        <div style="display: {{{{ showWallet }}}}"><div style="display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px">{wallets}</div></div>
        {note('Your payment information is processed securely by our payment partner. We never store your card details.', 'good', 'lock')}
        {btn('Pay ' + amount + ' securely', 'lock', big=True, extra='width: 100%')}
        <p style="font-size: 12px; color: var(--muted); text-align: center">You will be taken to our payment partner's secure page to finish.</p>
      </div>'''


def amount_band(amount='₹[TOTAL]', right_lines=()):
    rl = ''.join(f'<p style="font-size: 13px; color: var(--bandmuted)">{x}</p>' for x in right_lines)
    return f'''<section class="sg-rise" style="border-radius: 22px; overflow: hidden; background: var(--band); color: var(--bandtext); position: relative; animation-delay: .25s">
      <div style="position: relative; padding: 26px 30px; display: grid; grid-template-columns: 1fr auto; gap: 18px; align-items: center">
        <div><p style="display: flex; align-items: center; gap: 10px; font-size: 14px; font-weight: 800"><span style="width: 10px; height: 10px; border-radius: 50%; background: #E9CF8E; box-shadow: 0 0 0 4px rgba(233,207,142,.2)"></span>JackPots World Tours &amp; Travels</p>
          <p style="margin-top: 18px; font-size: 13px; color: var(--bandmuted)">Amount payable</p>
          <p style="{SERIF}; font-size: 58px; font-weight: 600; line-height: 1; color: #E9CF8E">{amount}</p></div>
        <div style="text-align: right; display: flex; flex-direction: column; gap: 4px">{rl}</div>
      </div>
    </section>'''


def coupon_card(code='[CODE]', offer='[OFFER]'):
    return f'''<div class="sg-surf" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 18px 20px; display: flex; flex-direction: column; gap: 12px">
        <p style="font-size: 15px; font-weight: 800; display: flex; gap: 8px; align-items: center"><span style="color: var(--link)">{svg('tag', 16)}</span>Coupons &amp; offers</p>
        <div style="display: flex; gap: 8px"><span style="flex: 1; display: flex; align-items: center; border: 1px solid var(--fieldbd); border-radius: 12px; padding: 10px 12px; background: var(--field)"><input value="{code}" readonly style="font-size: 14px; font-weight: 700"></span>{btn('Apply', None, 'navy')}</div>
        <div style="border: 1.5px dashed var(--good); border-radius: 12px; padding: 10px 12px; background: var(--goodbg); font-size: 13px"><b style="color: var(--good)">{code}</b> · {offer}<br><span style="color: var(--muted)">Only coupons that are live for this booking are listed.</span></div>
      </div>'''


def done_banner(title_html, sub, ref_label, ref):
    return f'''<section class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 22px; padding: 26px 30px; display: grid; grid-template-columns: auto 1fr auto; gap: 24px; align-items: center; animation-delay: .2s">
      <span style="width: 84px; height: 84px; border-radius: 50%; border: 3px solid var(--good); background: var(--goodbg); color: var(--good); display: grid; place-items: center">{svg('check', 38, 2.8)}</span>
      <div><h2 style="{SERIF}; font-size: 48px; font-weight: 600; line-height: 1">{title_html}</h2><p style="font-size: 15px; color: var(--muted); margin-top: 8px">{sub}</p></div>
      <div style="text-align: right">{caps(ref_label)}<p style="font-size: 28px; font-weight: 800; letter-spacing: .04em">{ref}</p></div>
    </section>'''


def facts_grid(items, cols=3):
    t = ''.join(f'<div style="padding: 14px 16px; border-radius: 12px; background: var(--field); min-width: 0">{caps(l)}<p style="font-size: 15px; font-weight: 800; margin-top: 5px">{v}</p></div>' for l, v in items)
    return f'<div style="display: grid; grid-template-columns: repeat({cols}, minmax(0, 1fr)); gap: 10px">{t}</div>'


def next_steps(items):
    t = ''.join(f'<li style="display: flex; gap: 14px; align-items: flex-start"><span style="width: 30px; height: 30px; border-radius: 50%; background: var(--chip); color: var(--link); display: grid; place-items: center; font-weight: 800; flex: none">{i + 1}</span>'
                f'<div><b style="font-size: 15px">{a}</b><p style="font-size: 13px; color: var(--muted); margin-top: 2px">{b}</p></div></li>' for i, (a, b) in enumerate(items))
    return f'<ol style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 16px">{t}</ol>'


def actions_card(title, items):
    """items: [(icon, label, primary?)]"""
    t = ''
    for ic, lab, prim in items:
        st = 'background: var(--accent); color: var(--onaccent); border: 0' if prim else 'background: transparent; color: var(--text); border: 1px solid var(--fieldbd)'
        t += f'<a href="#" style="display: flex; align-items: center; gap: 10px; padding: 13px 16px; border-radius: 12px; {st}; font-size: 14px; font-weight: 800">{svg(ic, 17)}{lab}</a>'
    return (f'<div class="sg-surf sg-rise" style="background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: 18px 20px; display: flex; flex-direction: column; gap: 10px; animation-delay: .3s">'
            f'<p style="font-size: 16px; font-weight: 800">{title}</p>{t}</div>')


def pick_cards(list_hole, item, cols=3):
    return f'<div style="display: grid; grid-template-columns: repeat({cols}, minmax(0, 1fr)); gap: 14px"><sc-for list="{{{{ {list_hole} }}}}" as="it">{item}</sc-for></div>'


TOKENS = """
    const LIGHT = { bg: '#F4F6FA', surface: '#FFFFFF', field: '#F4F6FA', text: '#0B1D35', muted: '#5A6478', border: '#E3E7EF', fieldbd: '#D5DBE6', accent: '#D4AF5A', link: '#8A6A1F', onaccent: '#0B1D35', band: '#0B1D35', bandtext: '#F7F3EA', bandmuted: '#C9CFDA', chip: '#FBF3DF', chiptext: '#6B5114', pill: '#0B1D35', pilltext: '#FFFFFF', shade: 'rgba(7,17,31,0.55)', top: '#0B1D35', good: '#1E7B4F', goodbg: '#E8F5EE', warn: '#9A5B00', warnbg: '#FFF4E0' };
    const DARK = { bg: '#15171C', surface: '#1D2027', field: '#15171C', text: '#ECE7DC', muted: '#B8B2A5', border: '#2E323B', fieldbd: '#2E323B', accent: '#CDB88A', link: '#CDB88A', onaccent: '#15171C', band: '#1D2027', bandtext: '#ECE7DC', bandmuted: '#B8B2A5', chip: 'rgba(205,184,138,0.14)', chiptext: '#CDB88A', pill: '#CDB88A', pilltext: '#15171C', shade: 'rgba(21,23,28,0.92)', top: '#15171C', good: '#7FC8A0', goodbg: 'rgba(127,200,160,0.12)', warn: '#E8B866', warnbg: 'rgba(232,184,102,0.12)' };
"""

# A helper every board's logic may use: soft(on) colours for a pickable card.
HELPERS = """
    const soft = (on) => ({ bg: on ? th.chip : th.surface, fg: on ? th.link : th.text, bd: on ? th.accent : th.border, mark: on ? th.accent : 'transparent', tick: on ? th.onaccent : 'transparent', on: on ? 'true' : 'false' });
"""


def page(title, body, logic='', state='{}'):
    js = f"""<script>
class Component extends DCLogic {{
  constructor(props) {{ super(props); this.state = Object.assign({{ dark: null }}, {state}); }}
  renderVals() {{
    const dark = this.state.dark === null ? !!this.props.startDark : this.state.dark;
{TOKENS}
    const th = dark ? DARK : LIGHT;
    const base = {{
      th,
      lightOn: dark ? 'false' : 'true', darkOn: dark ? 'true' : 'false',
      lBg: dark ? 'transparent' : '#FFFFFF', lFg: dark ? 'rgba(255,255,255,0.85)' : '#0B1D35',
      dBg: dark ? th.accent : 'transparent', dFg: dark ? '#15171C' : 'rgba(255,255,255,0.85)',
      toLight: () => this.setState({{ dark: false }}),
      toDark: () => this.setState({{ dark: true }})
    }};
    const S = this.state;
{HELPERS}
{logic if logic.strip() else '    return base;'}
  }}
}}
</script>"""
    head = _HEAD.replace('%TITLE%', title)
    return (head + '<style>body{margin:0}</style>\n</head>\n<body>\n'
            '<!-- Built by docs/web-redesign/build/ from the shared kit (same head, runtime and tokens as the exported F/H boards). Designed at 1440px wide. Add ?dark=1 to open in dark mode. -->\n'
            '<div id="dc-root"></div>\n<script type="text/plain" id="dc-template">\n'
            + ROOT_OPEN + '\n' + body + '\n  ' + FOOTER + '\n</div>\n</script>\n' + RUNTIME + '\n' + js + '\n</body>\n</html>\n')


def write(name, html):
    if '{{' in html.split('<script type="text/plain" id="dc-template">')[0]:
        raise ValueError('template holes outside the template in ' + name)
    p = os.path.join(BOARDS, name)
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)
    return p
