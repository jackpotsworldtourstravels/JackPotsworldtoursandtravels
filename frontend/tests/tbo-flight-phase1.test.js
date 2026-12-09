'use strict';
/* ===========================================================================
   tbo-flight-phase1.test.js — the customer-facing TBO flight pieces, checked
   against REAL TBO UAT responses (backend/tests/fixtures/tbo_uat), not a mock.

     A. SSR -> seat map / add-on list (booking-data.js): placeholders dropped,
        meal labels from AirlineDescription, bag labels from Weight, real
        prices and availability; and a DEMO flight never touches SSR.
     B. Fare revalidation + fare-rules strip (booking-flows.js): the real
        FareRule text renders without markup; price-change and requirement
        flags are stated; a demo flight renders nothing.
     C. Passenger compliance fields (booking-products.js): PAN / passport issue
        date / address are specified, harvested off the card and sent in the
        booking payload with GST and frequent-flyer details.
     D. booking-api.js exports the three live-supplier calls.
     E. E-ticket (booking-ticket.js): ticket numbers show per passenger once
        issued, and nothing is invented before.

   run:  node frontend/tests/tbo-flight-phase1.test.js
   =========================================================================== */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const JS = rel => fs.readFileSync(path.join(__dirname, '..', 'assets', 'js', rel), 'utf8').replace(/\r\n/g, '\n');
const UAT = name => {
  const d = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', 'backend', 'tests', 'fixtures', 'tbo_uat', name), 'utf8'));
  return d.Response || d;
};

const failures = [];
const check = (cond, msg) => { if (!cond) failures.push(msg); };

function extract(src, startSig, { endAt } = {}) {
  const at = src.indexOf(startSig);
  if (at === -1) { failures.push(`${startSig} not found`); return ''; }
  if (endAt) {
    const end = src.indexOf(endAt, at);
    if (end === -1) { failures.push(`end of ${startSig} not found`); return ''; }
    return src.slice(at, end + endAt.length);
  }
  const open = src.indexOf('{', at);
  let depth = 0;
  for (let i = open; i < src.length; i++) {
    if (src[i] === '{') depth++;
    else if (src[i] === '}') { depth--; if (depth === 0) return src.slice(at, i + 1); }
  }
  failures.push(`${startSig} braces unbalanced`);
  return '';
}
const ESC = `function esc(v){return String(v==null?'':v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}`;

(async () => {
  /* ---------------------------------------------------------------- A. SSR */
  {
    const raw = UAT('ssr_response_lcc_sg603.json');
    const ssr = { seats: raw.SeatDynamic, meals: raw.MealDynamic, baggage: raw.Baggage };
    let ssrCalls = 0;
    const sb = {
      console, URLSearchParams, Map, Set, Promise, API_BASE: '',
      BookingApi: {
        isLive: () => true,
        flightAncillaries: async () => { ssrCalls++; return ssr; },
        seatMap: async () => ({ aircraft: 'demo', rows: [{ row: 1, seats: [{ id: '1A' }] }] }),
        addons: async () => ({ baggage: [{ code: 'bag5', name: 'Demo bag', price: 900 }], meal: [], service: [] }),
      },
    };
    vm.createContext(sb);
    vm.runInContext(JS('booking-data.js') + '\n;globalThis.__BD = BookingData;', sb);
    const BD = sb.__BD;

    const map = BD.ssrToSeatMap(ssr);
    const ids = map.rows.flatMap(r => r.seats.map(s => s.id));
    check(map.rows[0].row === 1, `SSR seat map starts at row 1 (got ${map.rows[0].row})`);
    check(!ids.includes('NoSeat'), 'NoSeat placeholder is not drawn as a seat');
    check(ids.length === 189, `189 real seats (got ${ids.length})`);
    const seat = id => map.rows.flatMap(r => r.seats).find(s => s.id === id);
    check(seat('2A').price === 300 && seat('2A').occupied === false, '2A: ₹300, open (real SSR)');
    check(seat('1A').occupied === true, '1A: AvailablityType 3 is shown occupied');

    const extras = BD.ssrToAddons(ssr);
    const meals = extras.filter(a => a.group === 'meal'), bags = extras.filter(a => a.group === 'baggage');
    check(meals.length === 19 && bags.length === 9, `19 meals + 9 bags (got ${meals.length} + ${bags.length})`);
    check(!extras.some(a => /^No(Meal|Baggage)$/.test(a.code)), 'NoMeal / NoBaggage are not offered');
    check(!extras.some(a => a.name === '2'), 'no item is labelled with the integer Description "2"');
    const vgsw = meals.find(m => m.code === 'VGSW');
    check(vgsw && vgsw.name === 'Cucumber, tomato & cheese in multigrain bread' && vgsw.price === 290,
      'VGSW label comes from AirlineDescription, quotes stripped, ₹290');
    const eb03 = bags.find(b => b.code === 'EB03');
    check(eb03 && eb03.name === '3 kg extra baggage' && eb03.price === 1800, 'EB03 label comes from Weight, ₹1800');

    // The live-supplier path end to end, and the demo path untouched.
    const live = await BD.seatMap({ supplier: 'tbo', flight_key: 'TRACE|RESULT' });
    check(live.supplier === true && live.rows.length === 32, 'a TBO offer gets the SSR seat map');
    const before = ssrCalls;
    const demoMap = await BD.seatMap({ id: '6E815', flightNumberRaw: '6E815' });
    const demoAddons = await BD.addons('flight', { id: '6E815' });
    check(ssrCalls === before, 'a demo flight never calls the supplier SSR');
    check(demoMap.aircraft === 'demo', 'a demo flight keeps the demo seat map');
    check(demoAddons.length === 1 && demoAddons[0].code === 'bag5', 'a demo flight keeps the demo add-on catalogue');
  }

  /* -------------------------------------------- B. revalidation + fare rules */
  {
    const SRC = JS('booking-flows.js');
    const fns = extract(SRC, 'function extractFareRuleText(') + '\n' + extract(SRC, 'function supplierStrip(');
    const sb = {};
    vm.createContext(sb);
    vm.runInContext(`${ESC}\nconst P={svg:()=>''};const money=n=>'₹'+Number(n||0);\n${fns}\n`
      + 'globalThis.rules=extractFareRuleText;globalThis.strip=supplierStrip;', sb);

    const text = sb.rules(UAT('farerule_response_sg_usav.json'));
    check(text.includes('The FareBasisCode is: USAV'), 'real FareRule text is extracted');
    check(!/<br|<\/?[a-z]/i.test(text), 'real FareRule markup (<br />) is not shown to the customer');
    check(!/\bNone\b$/.test(text), 'a literal "None" FareRestriction is not printed');

    check(sb.strip({}) === '', 'a demo flight (no revalidation) renders no supplier strip');
    const ok = sb.strip({ revalidation: { total: 5500, is_price_changed: false } });
    check(/Fare confirmed with the airline/.test(ok) && /₹5500/.test(ok), 'confirmed fare + airline total shown');
    const changed = sb.strip({ revalidation: { is_price_changed: true, pan_required_at_book: true, gst_mandatory: true } });
    check(/Fare updated by the airline/.test(changed) && /review the updated price/.test(changed), 'price change is called out');
    check(/PAN/.test(changed) && /GST details/.test(changed), 'requirement flags (PAN, GST) are stated');
    check(/Fare updated/.test(sb.strip({ revalidationError: 'price_changed' })), 'a 409 from revalidate reads as a price change');
  }

  /* ----------------------------------------- C. passenger compliance fields */
  {
    const SRC = JS('booking-products.js');
    const specs = extract(SRC, 'function supplierSpecs(');
    const read = extract(SRC, 'function readInto(');
    const pax = extract(SRC, 'const flightPax = (ctx.passengers || []).map(', { endAt: '\n    }));' });
    check(/supplierOffer \? disclosure\(/.test(SRC), 'the PAN/address section renders only for a supplier offer');

    const sb = { document: { getElementById: () => null } };
    vm.createContext(sb);
    vm.runInContext(`${specs}\nfunction readGstInto(){}\n${read}\n`
      + `globalThis.specs=supplierSpecs;globalThis.readInto=readInto;`
      + `globalThis.payload=function(ctx){${pax}\nreturn flightPax;};`, sb);

    const ids = sb.specs(0).map(f => f.id);
    ['p0_pan', 'p0_ppiss_date', 'p0_addr1', 'p0_city', 'p0_addrcc']
      .forEach(id => check(ids.includes(id), `supplier field ${id} is specified`));

    const values = { p0_first: 'Asha', p0_last: 'Rao', p0_gender: 'Female', p0_pan: 'ABCDE1234F',
      p0_ppiss_date: '2019-05-01', p0_addr1: '1 MG Road', p0_city: 'Hyderabad', p0_addrcc: 'IN',
      p0_ffair: '6E', p0_ff: '123456' };
    const root = { querySelector: sel => {
      const id = sel.replace(/^#/, '');
      return id in values ? { value: values[id], checked: false } : null;
    } };
    const ctx = { paxKinds: ['Adult'], passengers: [] };
    sb.readInto(ctx, root);
    const p = ctx.passengers[0];
    check(p.pan === 'ABCDE1234F' && p.passportIssueDate === '2019-05-01', 'PAN + passport issue date are read off the card');
    check(p.addressLine1 === '1 MG Road' && p.city === 'Hyderabad' && p.addrCountryCode === 'IN', 'address is read off the card');

    const out = sb.payload({ passengers: ctx.passengers })[0];
    check(out.pan === 'ABCDE1234F' && out.passport_issue_date === '2019-05-01', 'PAN + issue date are sent');
    check(out.address_line1 === '1 MG Road' && out.city === 'Hyderabad' && out.country_code === 'IN', 'address is sent');
    check(out.frequent_flyer_airline === '6E' && out.frequent_flyer_number === '123456', 'frequent flyer is sent');
    const demo = sb.payload({ passengers: [{ first: 'A', last: 'B', kind: 'Adult' }] })[0];
    check(demo.pan === null && demo.address_line1 === null, 'a demo booking sends nulls for the supplier fields');
  }

  /* ------------------------------------------------------- D. API exports */
  {
    const sb = { console, URLSearchParams, fetch: async () => ({}) };
    vm.createContext(sb);
    vm.runInContext(JS('booking-api.js') + '\n;globalThis.__API = BookingApi;', sb);
    ['fareRules', 'revalidateOffer', 'flightAncillaries']
      .forEach(m => check(typeof sb.__API[m] === 'function', `BookingApi.${m} is exported`));
  }

  /* -------------------------------------------------------- E. e-ticket */
  {
    const sb = { console, Intl, Date };
    vm.createContext(sb);
    vm.runInContext(JS('booking-ticket.js') + '\n;globalThis.__T = BookingTicket;', sb);
    const html = sb.__T.documentHtml({
      kind: 'flight', demo: false, id: 'JPB000123', pnr: 'ABC123', status: 'Confirmed',
      passengers: [{ first: 'Asha', last: 'Rao', kind: 'adult', ticketNumber: '0571234567890' },
                   { first: 'Ravi', last: 'Rao', kind: 'adult', ticketNumber: null }],
      seats: [], addons: [], payments: [],
    });
    check(html.includes('Ticket 0571234567890'), 'an issued ticket number is shown on the e-ticket');
    check((html.match(/Ticket \d/g) || []).length === 1, 'no ticket number is invented for a passenger without one');
    check(/ticketNumber: p\.supplier_ticket_number \|\| null/.test(JS('booking-store.js')),
      'the store maps the server ticket number onto the draft passenger');
  }

  if (failures.length) {
    console.error('FAIL tbo-flight-phase1:\n  • ' + failures.join('\n  • '));
    process.exit(1);
  }
  console.log('ok tbo-flight-phase1: SSR conversion, fare strip, passenger fields, exports, e-ticket');
})().catch(e => { console.error(e); process.exit(1); });
