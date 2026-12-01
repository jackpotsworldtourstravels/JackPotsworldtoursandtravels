'use strict';
/* ===========================================================================
   Supplier bootstrap + live-result normalisation in assets/js/travel-data.js.

   The backend owns which provider serves flights/hotels (FLIGHT_SUPPLIER /
   HOTEL_SUPPLIER); travel-data.js asks /api/customer/suppliers once and routes
   accordingly. This harness loads the real module in a VM with a fake `fetch`,
   and pins:

     1. MOCK MODE — when the suppliers route reports mock, flights() fetches the
        live /flights/search endpoint and returns the supplier's own row intact
        (flight number, date, total, stops — NOT the sample board), marked
        sample:false / mock:true; hotels() switches to /hotels/search and sends
        the destination.
     2. GUARD — a supplier hotel search with no destination makes NO request and
        returns [] (the page shows its normal "search a stay" empty state).
     3. SAFE DEFAULTS — if the suppliers route fails, flights stay on the sample
        board and hotels stay on the catalogue endpoint (today's behaviour).
     4. LIVE NORMALISATION (the bug fix) — a rich supplier row is passed through
        normaliseFlight WITHOUT being forced into the sample shape or having a
        demo fare fabricated over its real total.

   run:  node frontend/tests/supplier-bootstrap.test.js
   =========================================================================== */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const SRC = fs.readFileSync(
  path.join(__dirname, '..', 'assets/js/travel-data.js'), 'utf8'
).replace(/\r\n/g, '\n');

const failures = [];
const check = (cond, msg) => { if (!cond) failures.push(msg); };

/* A fake supplier row in the SAME rich shape the backend tbo/duffel mapper
   produces — flightNumber, origin{code,city}, total, currency, stops. */
function liveFlightRow(extra) {
  return Object.assign({
    id: 'MOCK-0', flight_key: 'MOCK-TRACE|MOCK-0',
    flightNumber: '6E 100', flightNumberRaw: '6E100',
    airline: 'IndiGo', airlineCode: '6E',
    origin: { code: 'HYD', city: 'Hyderabad' },
    destination: { code: 'DEL', city: 'Delhi' },
    date: '2026-12-20', departure: '06:10', arrival: '07:45',
    durationMinutes: 95, stops: 0,
    fare: 7000, taxes: 1052, total: 8052, currency: 'INR',
    refundable: true, fareType: 'RefundableFare',
    baggage: { cabin: '7 KG', checkIn: '15 KG' },
    supplier: 'mock', mock: true,
  }, extra || {});
}

function liveHotelRow() {
  return {
    id: 'mock:MOCK-1', name: 'Royal Palm Residency', image: null, stars: 4,
    guest_rating: null, location: '100 Marine Drive, Goa', distanceKm: null,
    pricePerNight: 5800, amenities: ['Free Wi-Fi', 'Pool'],
    cancellation_policy: 'Free cancellation available', meal_plans: ['Breakfast'],
    free_cancellation: true, source: 'mock', provider_images: [], mock: true,
  };
}

/* Build a fresh TravelData with a fetch that answers from `routes` (by path)
   and records every path it was asked for. */
function makeTravelData(routes) {
  const seen = [];
  const sandbox = {
    JPAirports: { IST: 330, TABLE: {} },
    API_BASE: '',
    URLSearchParams,
    AbortController,
    setTimeout, clearTimeout,
    console: { error() {}, warn() {}, log() {} },
    fetch(url) {
      const pathOnly = String(url).split('?')[0];
      seen.push(pathOnly);
      if (Object.prototype.hasOwnProperty.call(routes, pathOnly)) {
        const body = routes[pathOnly];
        if (body === '__throw__') return Promise.reject(new Error('network'));
        return Promise.resolve({ ok: true, status: 200, json: async () => body });
      }
      return Promise.resolve({ ok: false, status: 404, json: async () => ({}) });
    },
  };
  const TravelData = vm.runInNewContext(SRC + '\nTravelData;', sandbox, { filename: 'travel-data.js' });
  return { TravelData, seen };
}

(async () => {
  /* ----- 1. MOCK MODE ------------------------------------------------------ */
  {
    const { TravelData, seen } = makeTravelData({
      '/api/customer/suppliers': { flights: 'mock', hotels: 'mock' },
      '/api/customer/flights/search': { provider: 'mock', currency: 'INR', results: [liveFlightRow()] },
      '/api/customer/hotels/search': { provider: 'mock', currency: 'INR', results: [liveHotelRow()] },
    });

    const flights = await TravelData.flights({ from: 'HYD', to: 'DEL', date: '2026-12-20' });
    check(seen.includes('/api/customer/flights/search'), 'mock: flights() should call the live search endpoint');
    check(flights.length === 1, 'mock: one flight row expected');
    const f = flights[0];
    check(f.flightNumber === '6E 100', 'mock: live flight number preserved, got ' + f.flightNumber);
    check(f.date === '2026-12-20', 'mock: live date preserved (not SAMPLE_DATE), got ' + f.date);
    check(f.total === 8052, 'mock: live total preserved (no demo fare), got ' + f.total);
    check(f.currency === 'INR', 'mock: currency preserved');
    check(f.sample === false, 'mock: row marked sample:false');
    check(f.mock === true, 'mock: row marked mock:true');
    check(f.flight_key === 'MOCK-TRACE|MOCK-0', 'mock: booking handle preserved');
    check(TravelData.provider('flights') === 'mock', 'mock: provider(flights)=mock');
    check(TravelData.isMock('flights') === true, 'mock: isMock(flights)=true');

    const hotels = await TravelData.hotels({ destination: 'Goa', check_in: '2026-12-20', check_out: '2026-12-22' });
    check(seen.includes('/api/customer/hotels/search'), 'mock: hotels() should call /hotels/search');
    check(hotels.length === 1 && hotels[0].name === 'Royal Palm Residency', 'mock: hotel row mapped');
    check(hotels[0].pricePerNight === 5800 && hotels[0].stars === 4, 'mock: hotel price/stars mapped');
    check(TravelData.isMock('hotels') === true, 'mock: isMock(hotels)=true');
  }

  /* ----- 2. GUARD: supplier hotel search with no destination --------------- */
  {
    const { TravelData, seen } = makeTravelData({
      '/api/customer/suppliers': { flights: 'demo', hotels: 'mock' },
    });
    const hotels = await TravelData.hotels({});   // no destination
    check(Array.isArray(hotels) && hotels.length === 0, 'guard: no-destination supplier search returns []');
    check(!seen.includes('/api/customer/hotels/search'), 'guard: no request made without a destination');
  }

  /* ----- 3. SAFE DEFAULTS when /suppliers fails ---------------------------- */
  {
    const { TravelData, seen } = makeTravelData({
      '/api/customer/suppliers': '__throw__',
      '/api/customer/hotels': [ { id: 1, name: 'Catalogue Hotel', stars: 3, location: 'Goa', pricePerNight: 4000, amenities: [] } ],
    });
    const flights = await TravelData.flights({ from: 'HYD', to: 'DEL', date: '2026-12-20' });
    check(!seen.includes('/api/customer/flights/search'), 'defaults: flights stay on the sample board (no live call)');
    check(flights.length > 0 && flights[0].sample === true, 'defaults: sample flights returned');

    const hotels = await TravelData.hotels({ destination: 'Goa' });
    check(seen.includes('/api/customer/hotels'), 'defaults: hotels use the catalogue endpoint');
    check(!seen.includes('/api/customer/hotels/search'), 'defaults: hotels do NOT use /hotels/search');
    check(hotels.length === 1 && hotels[0].name === 'Catalogue Hotel', 'defaults: catalogue hotel mapped');
  }

  if (failures.length) {
    console.error('FAIL (' + failures.length + '):');
    failures.forEach(f => console.error('  - ' + f));
    process.exit(1);
  }
  console.log('supplier-bootstrap.test.js: all checks passed');
})();
