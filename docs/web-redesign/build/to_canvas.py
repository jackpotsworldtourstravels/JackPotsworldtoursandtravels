"""Turn generated boards into claude.ai Design-canvas artboards (.dc.html) and merge them into the canvas index.

    python docs/web-redesign/build/to_canvas.py <out_root> <service> [<service> ...] [--index current_canvas.json] [--today]

--today adds the as-in-the-code boards (build_preview.py) of the six preview services as a top row of their pages.

Writes <out_root>/project/<Name>.dc.html for each board of the named services, and <out_root>/project/canvas.json:
the --index file (the canvas's live index, read just before) with these services' frames, pages and titles
added or replaced, every other entry kept. Without --index it starts a new index. Each service is one page
of the canvas. Images point at the canvas's uploads (canvas_assets.json: repo asset path -> /_blob/ url).
Primary buttons become links between artboards, so each page plays as a clickable prototype. See HANDOFF §7b.
"""
import json
import os
import re
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BOARDS = os.path.join(HERE, '..', 'boards')
ASSETS = json.load(open(os.path.join(HERE, 'canvas_assets.json'), encoding='utf-8'))
PREFIX = '../../../frontend/assets/'
W, GAP_X, GAP_Y, PER_ROW = 1440, 80, 120, 4

# service -> (page id, page name, title note, [(board file, canvas file, frame title, height at 1440, [(button label, target board)])])
SERVICES = {
    'packages': ('packages', 'Holiday Packages', 'Holiday Packages: booking flow P1–P8', [
        ('PkgList', 'Main', 'P1 · Holiday Packages: browse', 2015, [('Book now', 'PkgDetails'), ('View details', 'PkgDetails')]),
        ('PkgDetails', 'PkgDetails', 'P2 · Package details', 2555, [('Book now', 'PkgDeparture')]),
        ('PkgDeparture', 'PkgDeparture', 'P3 · Departure and travellers', 1390, [('Continue to Travellers', 'PkgTravellers'), ('Back to package', 'PkgDetails')]),
        ('PkgTravellers', 'PkgTravellers', 'P4 · Traveller details', 1786, [('Continue to Add-ons', 'PkgAddons'), ('Back', 'PkgDeparture')]),
        ('PkgAddons', 'PkgAddons', 'P5 · Add-ons', 1497, [('Continue to Review', 'PkgReview'), ('Back', 'PkgTravellers')]),
        ('PkgReview', 'PkgReview', 'P6 · Review and coupon', 1817, [('Continue to Payment', 'PkgPayment'), ('Back', 'PkgAddons')]),
        ('PkgPayment', 'PkgPayment', 'P7 · Payment', 1549, [('Pay now', 'PkgConfirmed'), ('Back', 'PkgReview')]),
        ('PkgConfirmed', 'PkgConfirmed', 'P8 · Booking confirmed', 1158, []),
    ]),
    'insurance': ('insurance', 'Travel Insurance', 'Travel Insurance: quote and buy I1–I5', [
        ('InsSearch', 'InsSearch', 'I1 · Insurance: search', 1678, [('Explore plans', 'InsPlans')]),
        ('InsPlans', 'InsPlans', 'I2 · Insurance: plans', 1384, [('Select plan', 'InsTravellers')]),
        ('InsTravellers', 'InsTravellers', 'I3 · Insurance: traveller details', 1561, [('Continue to payment', 'InsPayment'), ('Back to plans', 'InsPlans')]),
        ('InsPayment', 'InsPayment', 'I4 · Insurance: payment', 1363, [('Pay now', 'InsIssued'), ('Pay ₹1,536', 'InsIssued'), ('Edit traveller details', 'InsTravellers')]),
        ('InsIssued', 'InsIssued', 'I5 · Insurance: policy issued', 1156, []),
    ]),
    'visa': ('visa', 'Visa', 'Visa: enquiry flow V1–V6', [
        ('VisaHome', 'VisaHome', 'V1 · Visa: landing', 2935, [('Talk to an expert', 'VisaExpert'), ('Check visa options', 'VisaCountry'), ('Track it here', 'VisaTrack')]),
        ('VisaExpert', 'VisaExpert', 'V2 · Visa: talk to an expert', 958, []),
        ('VisaCountry', 'VisaCountry', 'V3 · Visa: Dubai (UAE) visa types', 1761, [('Enquire now', 'VisaForm'), ('Talk to an expert', 'VisaExpert')]),
        ('VisaForm', 'VisaForm', 'V4 · Visa: enquiry form', 3541, [('Submit enquiry', 'VisaReceived'), ('Back to visa types', 'VisaCountry')]),
        ('VisaReceived', 'VisaReceived', 'V5 · Visa: enquiry received', 1401, [('Track enquiry', 'VisaTrack'), ('Explore more visas', 'VisaHome')]),
        ('VisaTrack', 'VisaTrack', 'V6 · Visa: track an enquiry', 1490, [('Talk to an expert', 'VisaExpert')]),
    ]),
    'villas': ('villas', 'Villas & Homestays', 'Villas & Homestays: booking flow VL1–VL6', [
        ('VillaList', 'VillaList', 'VL1 · Villas: search results', 1841, [('View property', 'VillaDetails')]),
        ('VillaDetails', 'VillaDetails', 'VL2 · Villas: property details', 2325, [('Reserve', 'VillaGuests')]),
        ('VillaGuests', 'VillaGuests', 'VL3 · Villas: guest details', 1506, [('Continue to Review', 'VillaReview'), ('Back to property', 'VillaDetails')]),
        ('VillaReview', 'VillaReview', 'VL4 · Villas: review and coupon', 1510, [('Continue to Payment', 'VillaPayment'), ('Back', 'VillaGuests')]),
        ('VillaPayment', 'VillaPayment', 'VL5 · Villas: payment', 1352, [('Pay now', 'VillaBooked'), ('Pay ₹[TOTAL]', 'VillaBooked'), ('Back', 'VillaReview')]),
        ('VillaBooked', 'VillaBooked', 'VL6 · Villas: booking confirmed', 1149, []),
    ]),
    'trains': ('trains', 'Trains', 'Trains: booking flow T1–T6', [
        ('TrainList', 'TrainList', 'T1 · Trains: search results', 1837, [('Book now', 'TrainPassengers')]),
        ('TrainPassengers', 'TrainPassengers', 'T2 · Trains: passengers', 1518, [('Continue', 'TrainOptions'), ('Back to trains', 'TrainList')]),
        ('TrainOptions', 'TrainOptions', 'T3 · Trains: IRCTC user ID and options', 1557, [('Continue to Review', 'TrainReview'), ('Back', 'TrainPassengers')]),
        ('TrainReview', 'TrainReview', 'T4 · Trains: review and coupon', 1542, [('Continue to Payment', 'TrainPayment'), ('Back', 'TrainOptions')]),
        ('TrainPayment', 'TrainPayment', 'T5 · Trains: payment', 1449, [('Pay now', 'TrainBooked'), ('Pay ₹[TOTAL]', 'TrainBooked'), ('Back', 'TrainReview')]),
        ('TrainBooked', 'TrainBooked', 'T6 · Trains: ticket booked', 1149, []),
    ]),
    'buses': ('buses', 'Buses', 'Buses: booking flow B1–B6', [
        ('BusList', 'BusList', 'B1 · Buses: search results', 1473, [('Select seats', 'BusSeats')]),
        ('BusSeats', 'BusSeats', 'B2 · Buses: seat map', 1726, [('Continue', 'BusPoints'), ('Back to buses', 'BusList')]),
        ('BusPoints', 'BusPoints', 'B3 · Buses: boarding and drop points', 1348, [('Continue to Passengers', 'BusPassengers'), ('Back to seats', 'BusSeats')]),
        ('BusPassengers', 'BusPassengers', 'B4 · Buses: passengers and coupon', 1487, [('Continue to Payment', 'BusPayment'), ('Back', 'BusPoints')]),
        ('BusPayment', 'BusPayment', 'B5 · Buses: payment', 1394, [('Pay now', 'BusBooked'), ('Pay ₹[TOTAL]', 'BusBooked'), ('Back', 'BusPassengers')]),
        ('BusBooked', 'BusBooked', 'B6 · Buses: ticket booked', 1226, []),
    ]),
    'cabs': ('cabs', 'Cabs', 'Cabs & Transfers: booking flow C1–C5', [
        ('CabList', 'CabList', 'C1 · Cabs: search results', 1443, [('Select cab', 'CabDetails')]),
        ('CabDetails', 'CabDetails', 'C2 · Cabs: ride details and extras', 1846, [('Continue to Review', 'CabReview'), ('Back to cabs', 'CabList')]),
        ('CabReview', 'CabReview', 'C3 · Cabs: review and coupon', 1594, [('Continue to Payment', 'CabPayment'), ('Back', 'CabDetails')]),
        ('CabPayment', 'CabPayment', 'C4 · Cabs: payment', 1485, [('Pay now', 'CabBooked'), ('Pay ₹[TOTAL]', 'CabBooked'), ('Back', 'CabReview')]),
        ('CabBooked', 'CabBooked', 'C5 · Cabs: ride booked', 1149, []),
    ]),
    'activities': ('activities', 'Tours & Attractions', 'Tours & Attractions: booking flow A1–A5', [
        ('ActList', 'ActList', 'A1 · Tours: search results', 1495, [('View experience', 'ActDetails')]),
        ('ActDetails', 'ActDetails', 'A2 · Tours: experience, date and slot', 1471, [('Book now', 'ActTravellers')]),
        ('ActTravellers', 'ActTravellers', 'A3 · Tours: travellers and coupon', 1394, [('Continue to Payment', 'ActPayment'), ('Back to experience', 'ActDetails')]),
        ('ActPayment', 'ActPayment', 'A4 · Tours: payment', 1352, [('Pay now', 'ActBooked'), ('Pay ₹[TOTAL]', 'ActBooked'), ('Back', 'ActTravellers')]),
        ('ActBooked', 'ActBooked', 'A5 · Tours: booking confirmed', 1149, []),
    ]),
    'forex': ('forex', 'Forex', 'Forex card & currency: quote request FX1–FX5', [
        ('FxSearch', 'FxSearch', 'FX1 · Forex: search and options', 1409, [('Get a quote', 'FxOrder')]),
        ('FxOrder', 'FxOrder', 'FX2 · Forex: build your order', 1286, [('Continue', 'FxKyc'), ('Back to options', 'FxSearch')]),
        ('FxKyc', 'FxKyc', 'FX3 · Forex: traveller and KYC', 1698, [('Continue', 'FxDelivery'), ('Back', 'FxOrder')]),
        ('FxDelivery', 'FxDelivery', 'FX4 · Forex: delivery and review', 1362, [('Send request', 'FxSent'), ('Back', 'FxKyc')]),
        ('FxSent', 'FxSent', 'FX5 · Forex: request sent', 1149, []),
    ]),
}

# The six preview services as the code draws them today (build_preview.py): the row to build, placed above the
# proposal flow on the same page. service -> (short name, frame height at 1440)
TODAY = {'villas': ('Villa', 'Villas & Homestays', 2892), 'trains': ('Train', 'Trains', 2335), 'buses': ('Bus', 'Buses', 2306),
         'cabs': ('Cab', 'Cabs & Transfers', 2246), 'activities': ('Act', 'Tours & Attractions', 2297), 'forex': ('Fx', 'Forex Card & Currency', 2094)}
NOTE_ROOM = 300  # space above a row for its title note


def add_today(index, svc, root):
    """Put <Svc>Today and <Svc>TodayDetails in a new top row of the service's page; the proposal flow and its title move down."""
    prefix, name, h = TODAY[svc]
    pid = SERVICES[svc][0]
    h += 40
    shift = h + GAP_Y + NOTE_ROOM
    rows = [(prefix + 'Today', f'Build this · {name} today 1: search, filters and results (as in the code)'),
            (prefix + 'TodayDetails', f'Build this · {name} today 2: Preview details popup (as in the code)')]
    if rows[0][0] + '.dc.html' not in index['boards']:  # first time: move what is on the page down, once
        for b in index['boards'].values():
            if b.get('page') == pid:
                b['y'] = b.get('y', 0) + shift
        for nid, nt in index['notes'].items():
            if nt.get('page') == pid:
                nt['y'] = nt.get('y', 0) + shift
                if nid == pid + '-title' and not nt['text'].startswith('Later'):
                    nt['text'] = 'Later · proposal, not in the code yet: ' + nt['text']
    for n, (board, title) in enumerate(rows):
        path = board + '.dc.html'
        open(os.path.join(root, 'project', path), 'w', encoding='utf-8', newline='\n').write(convert(board, [], {}, h, title))
        entry = index['boards'].get(path, {})
        entry.update({'x': entry.get('x', n * (W + GAP_X)), 'y': entry.get('y', 0), 'w': W, 'h': h, 'title': title, 'expand': 'fill', 'is_interactive': True, 'page': pid})
        index['boards'][path] = entry
        if path not in index['order']:
            index['order'].append(path)
        print('wrote', path)
    index['notes'].setdefault(pid + '-today', {'x': 0, 'y': -NOTE_ROOM, 'kind': 'title1', 'maxW': PER_ROW * W + (PER_ROW - 1) * GAP_X, 'page': pid,
                                               'text': f'Build this · {name}: the page as the code draws it today, in the new look'})


# Holiday Packages as the code draws them today (build_pkg_today.py): two rows above P1-P8 on the first page.
PKG_TODAY = [
    ('PkgToday', 'Build this · Packages today 1: list', 2701, [('View details', 'PkgTodayDetails')]),
    ('PkgTodayDetails', 'Build this · Packages today 2: package details (Dubai)', 2511, [('Book now', 'PkgTodayDeparture'), ('Back to tour packages', 'PkgToday')]),
    ('PkgTodayDeparture', 'Build this · Packages today 3: booking, Departure', 969, [('Continue', 'PkgTodayTravellers'), ('Back to tour packages', 'PkgTodayDetails')]),
    ('PkgTodayTravellers', 'Build this · Packages today 4: booking, Travellers', 1658, [('Continue', 'PkgTodayAddons'), ('Back to Departure', 'PkgTodayDeparture')]),
    ('PkgTodayAddons', 'Build this · Packages today 5: booking, Add-ons', 991, [('Continue', 'PkgTodayReview'), ('Back to Travellers', 'PkgTodayTravellers')]),
    ('PkgTodayReview', 'Build this · Packages today 6: booking, Review', 1480, [('Continue to Payment', 'PkgTodayPayment'), ('Back to Add-ons', 'PkgTodayAddons')]),
    ('PkgTodayPayment', 'Build this · Packages today 7: booking, Payment', 1376, [('Pay now', 'PkgTodayConfirmed'), ('Back to Review', 'PkgTodayReview')]),
    ('PkgTodayConfirmed', 'Build this · Packages today 8: booking received', 1231, [('Back to Payment', 'PkgTodayPayment')]),
]


def add_pkg_today(index, root):
    """Holiday Packages is the first page, whose frames carry no 'page' key. The P1-P8 proposal and its title move down once."""
    rows = [PKG_TODAY[i:i + PER_ROW] for i in range(0, len(PKG_TODAY), PER_ROW)]
    heights = [max(b[2] for b in r) + 40 for r in rows]
    shift = sum(heights) + GAP_Y * len(rows) + NOTE_ROOM
    target_of = {b[0]: b[0] for b in PKG_TODAY}
    if 'PkgToday.dc.html' not in index['boards']:
        for b in index['boards'].values():
            if 'page' not in b:
                b['y'] = b.get('y', 0) + shift
        for nid, nt in index['notes'].items():
            if 'page' not in nt:
                nt['y'] = nt.get('y', 0) + shift
                if nid == 'title' and not nt['text'].startswith('Later'):
                    nt['text'] = 'Later · proposal, not in the code yet: ' + nt['text']
    y = 0
    for r, row in enumerate(rows):
        for n, (board, title, h, links) in enumerate(row):
            h += 40
            path = board + '.dc.html'
            open(os.path.join(root, 'project', path), 'w', encoding='utf-8', newline='\n').write(convert(board, links, target_of, h, title))
            entry = index['boards'].get(path, {})
            entry.update({'x': entry.get('x', n * (W + GAP_X)), 'y': entry.get('y', y), 'w': W, 'h': h, 'title': title, 'expand': 'fill', 'is_interactive': True})
            index['boards'][path] = entry
            if path not in index['order']:
                index['order'].append(path)
            print('wrote', path)
        y += heights[r] + GAP_Y
    index['notes'].setdefault('packages-today', {'x': 0, 'y': -NOTE_ROOM, 'kind': 'title1', 'maxW': PER_ROW * W + (PER_ROW - 1) * GAP_X,
                                                 'text': 'Build this · Holiday Packages: the pages as the code draws them today, in the new look'})


def blob(path):
    if path not in ASSETS:
        raise SystemExit('no upload for ' + path + ' (upload it to the canvas and add it to canvas_assets.json)')
    return ASSETS[path]


def link_buttons(tpl, links, target_of):
    """<button ...>Label...</button> (no handler) or <a href="#">Label -> a link to the target artboard."""
    for label, target in links:
        href = target_of[target] + '.dc.html'
        pat = re.compile(r'<button((?:(?!onClick)[^>])*)>(\s*(?:<svg[^>]*>.*?</svg>)?\s*' + re.escape(label) + r'(?![A-Za-z]).*?)</button>', re.S)
        tpl, n = pat.subn(lambda m: f'<a href="{href}"{m.group(1).replace("cursor: pointer", "cursor: pointer; text-decoration: none")}>{m.group(2)}</a>', tpl)
        apat = re.compile(r'<a href="#"([^>]*)>(\s*(?:<svg[^>]*>.*?</svg>)?\s*' + re.escape(label) + r'(?![A-Za-z]))', re.S)
        tpl, m2 = apat.subn(lambda m: f'<a href="{href}"{m.group(1)}>{m.group(2)}', tpl)
        if not n + m2:
            print('  (no button found for', repr(label) + ')')
    return tpl


def convert(board, links, target_of, height, title):
    s = open(os.path.join(BOARDS, board + '.html'), encoding='utf-8').read()
    css = s[s.find('<style>') + 7:s.find('</style>')].strip().splitlines()
    fonts = re.search(r'<link href="https://fonts.googleapis.com/css2[^>]+>', s).group(0)
    i = s.find('id="dc-template">') + len('id="dc-template">')
    tpl = s[i:s.find('</script>', i)].strip()
    k = s.find('class Component')
    logic = s[k:s.find('</script>', k)].rstrip()
    tpl = re.sub(re.escape(PREFIX) + r'([A-Za-z0-9_./-]+)', lambda m: blob(m.group(1)), tpl)
    logic = re.sub(re.escape(PREFIX) + r'([A-Za-z0-9_./-]+\.(?:webp|png|jpg))', lambda m: blob(m.group(1)), logic)
    logic = logic.replace("const A = '../../../frontend/assets/';", "const A = '';")
    logic = re.sub(r"""(['"])((?:destinations|locations|images)/[A-Za-z0-9_.-]+\.(?:webp|png|jpg))\1""", lambda m: m.group(1) + blob(m.group(2)) + m.group(1), logic)
    if '../../../' in tpl + logic:
        raise SystemExit('unmapped asset path left in ' + board)
    tpl = link_buttons(tpl, links, target_of)
    packed = [''.join(css[n:n + 4]) for n in range(0, len(css), 4)]
    props = {'startDark': {'editor': 'boolean', 'default': False}, '$preview': {'width': W, 'height': height}}
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<script src="./support.js"></script>
</head>
<body>
<x-dc>
<helmet>
{fonts}
<style>
{chr(10).join(packed)}
</style>
</helmet>
{tpl}
</x-dc>
<script type="text/x-dc" data-dc-script data-props='{json.dumps(props)}'>
{logic}
</script>
</body>
</html>
"""


def main(root, services, index_path=None, today=False):
    os.makedirs(os.path.join(root, 'project'), exist_ok=True)
    if index_path:
        index = json.load(open(index_path, encoding='utf-8'))
    else:
        index = {'v': 3, 'createdOnFiles': {'v': 1, 'at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')},
                 'title': 'JackPots web redesign: other services', 'launch': {'view': 'canvas'}, 'pages': [], 'boards': {}, 'order': [], 'notes': {}, 'designSystems': []}
    pages = index.setdefault('pages', [])
    if not pages:  # the first page holds every frame without a page: Holiday Packages
        pages.append({'id': 'packages', 'name': 'Holiday Packages'})
    for svc in services:
        if today:
            if svc == 'packages':
                add_pkg_today(index, root)
            else:
                add_today(index, svc, root)
            continue
        pid, pname, note_title, boards = SERVICES[svc]
        if not any(p['id'] == pid for p in pages):
            pages.append({'id': pid, 'name': pname})
        first_page = pages[0]['id'] == pid
        target_of = {b: c for b, c, *_ in boards}
        y = 0
        for r in range(0, len(boards), PER_ROW):
            row = boards[r:r + PER_ROW]
            for n, (board, cfile, title, h, links) in enumerate(row):
                h += 40
                path = cfile + '.dc.html'
                open(os.path.join(root, 'project', path), 'w', encoding='utf-8', newline='\n').write(convert(board, links, target_of, h, title))
                entry = index['boards'].get(path, {})
                entry.update({'x': entry.get('x', n * (W + GAP_X)), 'y': entry.get('y', y), 'w': W, 'h': h, 'title': title, 'expand': 'fill', 'is_interactive': True})
                if not first_page:
                    entry['page'] = pid
                index['boards'][path] = entry
                if path not in index['order']:
                    index['order'].append(path)
                print('wrote', path)
            y += max(b[3] for b in row) + 40 + GAP_Y
        nid = pid + '-title' if not first_page else 'title'
        if nid not in index['notes']:
            nt = {'x': 0, 'y': -300, 'text': note_title, 'kind': 'title1', 'maxW': PER_ROW * W + (PER_ROW - 1) * GAP_X}
            if not first_page:
                nt['page'] = pid
            index['notes'][nid] = nt
    open(os.path.join(root, 'project', 'canvas.json'), 'w', encoding='utf-8', newline='\n').write(json.dumps(index, ensure_ascii=False, indent=1))
    print('wrote canvas.json with pages', [p['id'] for p in pages])


if __name__ == '__main__':
    args = sys.argv[1:]
    idx = None
    if '--index' in args:
        j = args.index('--index')
        idx = args[j + 1]
        del args[j:j + 2]
    today = '--today' in args
    if today:
        args.remove('--today')
    main(args[0], args[1:], idx, today)
