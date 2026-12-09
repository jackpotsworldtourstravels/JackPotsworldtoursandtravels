'use strict';
/* ===========================================================================
   travel-data.js — THE ONLY FILE THAT KNOWS WHERE TRAVEL DATA COMES FROM.
   ===========================================================================
   The Explore sections (flights, hotels, cruises, packages) render from the
   NORMALISED shapes documented below and never touch a raw payload. Swapping
   today's sample data for the real Flight API is therefore a change to this
   file alone:

     1. set CONFIG.useLiveApi = true (or leave the per-source flags)
     2. point CONFIG.endpoints.flights at the real route
     3. rewrite ONLY normaliseFlight() to map the API's field names

   travel-explore.js must keep working untouched. If a change to the API ever
   forces an edit there, the boundary has been broken — fix it here instead.

   WHY EVERY GETTER IS ASYNC EVEN THOUGH THE DATA IS LOCAL
   A synchronous getter would let the UI render straight from an array, and the
   day the real API lands every call site would have to learn to await. They
   return Promises now so the network version is a drop-in.
   =========================================================================== */

const TravelData = (function () {

  const CONFIG = {
    /* Flip per source as each real endpoint lands — flights, then hotels,
       then packages. Cruises and visa stay demo for now. */
    useLiveApi: { flights: false, hotels: true, cruises: false, packages: true },
    endpoints: {
      flights: '/api/customer/flights/search',
      hotels: '/api/customer/hotels',
      cruises: '/api/customer/cruises',
      packages: '/api/customer/packages',
    },
    /* Sample flights are one day's departures from a single airport. The real
       API will carry its own origin per row and this becomes a fallback. */
    defaultOrigin: 'HYD',
  };

  /* -------------------------------------------------------------------------
     Airport reference — moved to airports.js.

     It left this file so the landing page could have an airport picker without
     also loading a flight schedule and a hotel image map for the sake of 17
     city names. See that file's header for the table and for why the UTC offset
     matters to durationMinutes() below.

     LOAD ORDER IS A REAL DEPENDENCY: airports.js must come before this script
     on every page that loads it, or every flight here loses its origin and
     destination cities. The fallback keeps that failure loud in the console
     rather than silently rendering blank routes.
     ---------------------------------------------------------------------- */
  if (typeof JPAirports === 'undefined') {
    console.error('[travel-data] airports.js must load before travel-data.js');
  }
  const IST = (typeof JPAirports !== 'undefined') ? JPAirports.IST : 330;
  const AIRPORTS = (typeof JPAirports !== 'undefined') ? JPAirports.TABLE : {};

  /* Carrier -> IATA, so airline-logos.js can resolve a vendored logo file.
     Keyed by name because the sample data names the airline; the flight number
     prefix is used as a second chance in airlineCode(). */
  const AIRLINE_IATA = {
    'Air India': 'AI',
    'Air India Express': 'IX',
    'IndiGo': '6E',
    'Akasa Air': 'QP',
    'Gulf Air': 'GF',
  };

  /* -------------------------------------------------------------------------
     SAMPLE FLIGHTS — one day of departures, supplied 2026-08-08.

     ORIGIN IS AN ASSUMPTION. The source tables list only destinations. The mix
     (Tirupati, Vijayawada, Ayodhya, Madinah, Bahrain, Jeddah) is Hyderabad's
     route map, and the page's own search defaults to HYD, so HYD it is. If the
     real data is from another base, change defaultOrigin above.

     THE TWO SOURCE TABLES OVERLAP BY ONE ROW. Table 1's "QP1405 Akasa Air ->
     Delhi 06:00" and table 2's "AKJ 1405 Akasa Air -> Delhi 06:00 -> 08:15" are
     the same departure written two ways (Akasa's IATA code is QP; AKJ is not a
     carrier code). They are merged into one row that keeps the QP number and
     gains the arrival time — listing both would show a duplicate 06:00 Delhi
     flight. 12 + 14 rows, one shared, so 25 flights.

     `arrival: null` is honest missing data, not a gap to fill: table 1 gave no
     arrival times. Those cards show the departure and omit the duration rather
     than estimating one.
     ---------------------------------------------------------------------- */
  const SAMPLE_FLIGHTS = [
    // ---- table 1 (departure only) ----
    { no: 'AI1806',  airline: 'Air India',         to: 'DEL', dep: '05:30', arr: null    },
    { no: 'AI2860',  airline: 'Air India',         to: 'DEL', dep: '07:30', arr: null    },
    { no: '6E815',   airline: 'IndiGo',            to: 'JAI', dep: '05:55', arr: null    },
    { no: '6E913',   airline: 'IndiGo',            to: 'JAI', dep: '11:50', arr: null    },
    { no: '6E6638',  airline: 'IndiGo',            to: 'JAI', dep: '19:30', arr: null    },
    { no: '6E6646',  airline: 'IndiGo',            to: 'CJB', dep: '07:20', arr: null    },
    { no: '6E468',   airline: 'IndiGo',            to: 'CJB', dep: '10:10', arr: null    },
    { no: '6E6424',  airline: 'IndiGo',            to: 'CJB', dep: '14:10', arr: null    },
    { no: '6E6308',  airline: 'IndiGo',            to: 'CJB', dep: '18:10', arr: null    },
    { no: '6E57',    airline: 'IndiGo',            to: 'MED', dep: '17:40', arr: null    },
    { no: '6E6160',  airline: 'IndiGo',            to: 'AYJ', dep: '13:55', arr: null    },
    // ---- the merged row (table 1 number + table 2 arrival) ----
    { no: 'QP1405',  airline: 'Akasa Air',         to: 'DEL', dep: '06:00', arr: '08:15' },
    // ---- table 2 (departure + arrival) ----
    { no: 'IX939',   airline: 'Air India Express', to: 'JED', dep: '05:05', arr: '08:50' },
    { no: '6E1509',  airline: 'IndiGo',            to: 'BKK', dep: '05:40', arr: '10:55' },
    { no: '6E6494',  airline: 'IndiGo',            to: 'CCU', dep: '05:55', arr: '08:05' },
    { no: '6E7452',  airline: 'IndiGo',            to: 'NAG', dep: '06:00', arr: '07:40' },
    { no: 'GF275',   airline: 'Gulf Air',          to: 'BAH', dep: '06:05', arr: '08:05' },
    { no: '6E6567',  airline: 'IndiGo',            to: 'TIR', dep: '06:10', arr: '07:20' },
    { no: '6E5278',  airline: 'IndiGo',            to: 'TRV', dep: '06:10', arr: '07:55' },
    { no: '6E7252',  airline: 'IndiGo',            to: 'IXU', dep: '06:15', arr: '07:45' },
    { no: '6E7201',  airline: 'IndiGo',            to: 'VGA', dep: '06:15', arr: '07:15' },
    { no: '6E928',   airline: 'IndiGo',            to: 'STV', dep: '06:20', arr: '07:55' },
    { no: 'IX2934',  airline: 'Air India Express', to: 'BLR', dep: '06:20', arr: '07:55' },
    { no: '6E707',   airline: 'IndiGo',            to: 'DEL', dep: '06:25', arr: '08:45' },
    { no: '6E413',   airline: 'IndiGo',            to: 'BLR', dep: '06:30', arr: '07:50' },
  ];

  /* -------------------------------------------------------------------------
     SAMPLE RETURN BOARD — derived, not supplied.

     The supplied schedule above is departures FROM Hyderabad only, so a round
     trip has nothing to fly back on: there is no BLR -> HYD row anywhere in it.
     This reverses each supplied sector (same carrier, number + 1, destination
     -> Hyderabad) so the round-trip results page can be exercised against the
     sample environment. It is DEMO DATA in the same sense the fares are, and
     the results page already carries a "Sample schedule" badge.

     Used ONLY for the return leg of a round trip (returnFlights below). The
     one-way list never sees it, so a one-way search from another city still
     answers "no departures" exactly as before.

     Deterministic from the flight number, like the fares, so a reload shows
     the same board. The elapsed time is the supplied sector's own (a sector
     with no supplied arrival has none here either: `arr: null`, shown as TBA).
     With a live supplier (CONFIG.useLiveApi.flights) this board is not used:
     the return direction is searched for real.
     ---------------------------------------------------------------------- */
  function sampleReturnRows() {
    const base = CONFIG.defaultOrigin;
    const hhmm = mins => {
      const m = ((Math.round(mins) % 1440) + 1440) % 1440;
      return String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
    };
    return SAMPLE_FLIGHTS.map(r => {
      const m = /^([A-Z0-9]{2})(\d+)$/i.exec(r.no);
      const no = m ? m[1].toUpperCase() + (Number(m[2]) + 1) : r.no;
      /* 06:00 - 21:55, on the 5-minute grid the supplied times use. */
      const dep = 360 + Math.floor(seeded(fareSeed(no), 'rdep') * 192) * 5;
      const elapsed = durationMinutes(r.dep, r.arr, base, r.to);
      let arr = null;
      if (elapsed !== null) {
        const depUtc = dep - airport(r.to).utc;
        arr = hhmm(depUtc + elapsed + airport(base).utc);
      }
      return { no, airline: r.airline, from: r.to, to: base, dep: hhmm(dep), arr };
    });
  }

  /* The sample is "one day of departures"; the source table was dated 08-Aug.
     A fixed past date makes the default results view quote past-dated flights,
     which the server now rejects (422), so the sample day is computed
     dynamically as TODAY — local ISO (not UTC, matching the date picker's own
     floor) — keeping every sample quote valid without hard-coding a date. */
  const SAMPLE_DATE = (() => {
    const d = new Date();
    return d.getFullYear() + '-'
      + String(d.getMonth() + 1).padStart(2, '0') + '-'
      + String(d.getDate()).padStart(2, '0');
  })();

  /* -------------------------------------------------------------------------
     Helpers
     ---------------------------------------------------------------------- */
  /* The airport's own name, for the flight card's itinerary. airports.js keeps
     the city and the UTC offset but not this, and loading the wider
     travel-locations.js table just to get it would also widen the search
     picker, so the board's own airports are named here. A code with no entry
     gets '' and the card prints no name line rather than a guess. */
  const AIRPORT_NAMES = {
    HYD: 'Rajiv Gandhi International Airport',
    DEL: 'Indira Gandhi International Airport',
    JAI: 'Jaipur International Airport',
    CJB: 'Coimbatore International Airport',
    AYJ: 'Maharishi Valmiki International Airport',
    CCU: 'Netaji Subhas Chandra Bose International Airport',
    NAG: 'Dr. Babasaheb Ambedkar International Airport',
    TIR: 'Tirupati Airport',
    TRV: 'Trivandrum International Airport',
    IXU: 'Chhatrapati Sambhajinagar Airport',
    VGA: 'Vijayawada International Airport',
    STV: 'Surat Airport',
    BLR: 'Kempegowda International Airport',
    JED: 'King Abdulaziz International Airport',
    MED: 'Prince Mohammad bin Abdulaziz International Airport',
    BAH: 'Bahrain International Airport',
    BKK: 'Suvarnabhumi Airport',
  };

  function airport(code) {
    return { ...(AIRPORTS[code] || { city: code, country: '', utc: IST }), name: AIRPORT_NAMES[code] || '' };
  }

  function toMinutes(hhmm) {
    if (!hhmm) return null;
    const m = /^(\d{1,2}):(\d{2})$/.exec(hhmm.trim());
    return m ? Number(m[1]) * 60 + Number(m[2]) : null;
  }

  /** Real elapsed time, both ends converted to UTC first. Returns null when
   *  there is no arrival. A negative result means the arrival is next-day
   *  (a red-eye, or a big westward offset), so a day is added rather than
   *  showing a negative duration. */
  function durationMinutes(dep, arr, fromCode, toCode) {
    const d = toMinutes(dep);
    const a = toMinutes(arr);
    if (d === null || a === null) return null;
    const depUtc = d - airport(fromCode).utc;
    const arrUtc = a - airport(toCode).utc;
    let mins = arrUtc - depUtc;
    if (mins < 0) mins += 24 * 60;
    return mins;
  }

  function durationLabel(mins) {
    if (mins === null) return null;
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    return m ? `${h}h ${m}m` : `${h}h`;
  }

  /** IATA for the logo lookup: the carrier name first, then the flight-number
   *  prefix as a fallback for a carrier the map has not been taught yet. */
  function airlineCode(name, flightNumber) {
    if (AIRLINE_IATA[name]) return AIRLINE_IATA[name];
    const m = /^([A-Z0-9]{2})\s*\d/i.exec(String(flightNumber || '').trim());
    return m ? m[1].toUpperCase() : null;
  }

  /** "6E815" -> "6E 815", which is how a carrier prints it. */
  function prettyFlightNumber(no) {
    const m = /^([A-Z0-9]{2})\s*(\d+)$/i.exec(String(no).trim());
    return m ? `${m[1].toUpperCase()} ${m[2]}` : String(no);
  }

  /* -------------------------------------------------------------------------
     NORMALISERS — the seam.

     Everything above the UI speaks these shapes. When the real API lands, only
     the right-hand side of each assignment changes.

     Flight:
       { id, flightNumber, flightNumberRaw, airline, airlineCode,
         origin:{code,city,country}, destination:{code,city,country},
         date, departure, arrival, durationMinutes, durationLabel,
         stops, nonStop, status, fare }
     ---------------------------------------------------------------------- */
  function normaliseFlight(row, i) {
    /* A LIVE supplier row (Duffel / TBO / mock) already arrives in our internal
       render shape — the backend mapper produced it: flightNumber, origin
       {code,city}, total, currency, stops, baggage, flight_key. It must NOT go
       through the sample transformation below, which reads `row.no`/`row.dep`,
       hardcodes the date and stops to 0, and fabricates a demo fare — all of
       which would corrupt a real result. Pass it through, filling only derived
       display fields, and NEVER inventing a price. */
    if (row && (row.flightNumber || row.flight_key || row.supplier)) {
      return normaliseLiveFlight(row);
    }
    /* A row names its own origin only on the derived RETURN board (below); the
       supplied departures board has none and is HYD by assumption. */
    const from = row.from || CONFIG.defaultOrigin;
    const to = row.to;
    const mins = durationMinutes(row.dep, row.arr, from, to);
    return {
      id: `${row.no}-${SAMPLE_DATE}-${i}${row.from ? '-ret' : ''}`,
      flightNumber: prettyFlightNumber(row.no),
      flightNumberRaw: row.no,
      airline: row.airline,
      airlineCode: airlineCode(row.airline, row.no),
      origin: { code: from, ...airport(from) },
      destination: { code: to, ...airport(to) },
      date: SAMPLE_DATE,
      departure: row.dep,
      arrival: row.arr,
      durationMinutes: mins,
      durationLabel: durationLabel(mins),
      /* The sample is a departures board — every row is a single sector, so
         non-stop is a fact here, not a guess. The API will say. */
      stops: 0,
      nonStop: true,
      status: 'Scheduled',
      /* WHERE THE ROW CAME FROM, as data rather than as a page badge. `sample`
         is true for every row while flights run on the sample schedule (the
         supplied board AND the derived return board), false once a live feed
         is switched on, so a card, a filter or a booking guard can ask the row.
         `sampleReturn` marks the derived return board in particular. */
      sample: !CONFIG.useLiveApi.flights,
      sampleReturn: !!row.from,
      /* What `fare` / `taxes` / `total` MEAN. The sample prices ONE traveller
         (the booking flow multiplies by the party and the cabin); a supplier
         row carries `supplier` and prices the WHOLE party in the cabin it was
         asked for, so it must never be multiplied again. This mapping has not
         been verified against a live response: the live path is off. */
      priceBasis: row.supplier ? 'party' : 'per-traveller',
      /* DEMO COMMERCIALS.

         These were deliberately absent at first: a made-up rupee figure beside
         a real flight number reads as a real quote. This is now an explicitly
         labelled demo booking environment (every page carries a "Sample"
         badge), and a booking flow cannot be demonstrated without a fare, so
         they are generated here — the one place the real API will replace.

         Seeded from the flight number, so a fare, a seat count and a baggage
         allowance are STABLE across reloads. Random values would change while
         someone is presenting, and the summary would not match the card. */
      ...demoCommercials(row.no, mins),
    };
  }

  /** A live supplier flight row -> the card's render shape, preserving the
   *  supplier's own numbers. The mapper already shaped most of it; we only
   *  derive the display helpers and mark provenance. No demo fare is generated:
   *  the price is the supplier's `total` for the WHOLE party, so `priceBasis`
   *  is 'party' and the booking flow must not multiply it again. */
  function normaliseLiveFlight(row) {
    const mins = (row.durationMinutes != null) ? Number(row.durationMinutes) : undefined;
    const stops = Number(row.stops) || 0;
    const rawNo = row.flightNumberRaw || row.flightNumber;
    return {
      ...row,
      id: row.id || row.flight_key || rawNo,
      flightNumber: row.flightNumber || prettyFlightNumber(rawNo),
      flightNumberRaw: rawNo,
      airline: row.airline,
      airlineCode: row.airlineCode || airlineCode(row.airline, rawNo),
      origin: row.origin || {},
      destination: row.destination || {},
      date: row.date,
      departure: row.departure,
      arrival: row.arrival,
      durationMinutes: mins,
      durationLabel: row.durationLabel || durationLabel(mins),
      stops,
      nonStop: stops === 0,
      status: row.status || 'Scheduled',
      sample: false,
      /* A live feed never falls back to the derived sample return board, in
         either direction — so this is always false, never undefined. */
      sampleReturn: false,
      priceBasis: 'party',
      fare: dec(row.fare),
      taxes: dec(row.taxes),
      total: dec(row.total),
      currency: row.currency,
      seatsLeft: row.seatsLeft,
      refundable: row.refundable,
      fareType: row.fareType,
      baggage: row.baggage,
      /* Provenance, so a card can label a mock/supplier result and a booking
         guard can tell a live offer (with a flight_key) from the sample board. */
      supplier: row.supplier,
      flight_key: row.flight_key || row.id,
      mock: !!row.mock,
    };
  }

  /** Deterministic pseudo-random in [0,1) from a string. */
  function seeded(str, salt) {
    let h = 2166136261;
    const s = String(str) + '|' + salt;
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
    return ((h >>> 0) % 100000) / 100000;
  }

  /** The flight number as a SEED, not as a label.
   *
   *  THE SAME FLIGHT REACHES THE TWO SIDES SPELT TWO WAYS. This file holds the
   *  raw number `6E815` and prices the results card from it; prettyFlightNumber
   *  below renders `6E 815` for display, and that spaced form is what
   *  booking-api.js sends to the server as `flight_number`. Both are correct
   *  spellings of one flight — but they are different strings, so they hashed
   *  to different fares and the price on the card was not the price the booking
   *  quoted. QP1405 advertised ₹4,480 and quoted ₹4,190.
   *
   *  So the seed is canonicalised before hashing rather than every caller being
   *  asked to remember which spelling to pass. Nothing displayed changes: this
   *  value is never rendered.
   *
   *  KEEP THIS IDENTICAL TO `fare_seed` IN customer_pricing_service.py. The two
   *  hash the same string or the bug comes back. */
  function fareSeed(no) {
    return String(no == null ? '' : no).replace(/\s+/g, '').toUpperCase();
  }

  function demoCommercials(no, mins) {
    /* Priced off block time, which is the honest proxy for distance when the
       sample has no distance in it. ~₹9/min plus a floor, then a per-flight
       wobble so a results page does not look generated. */
    const minutes = mins || 120;
    /* Every commercial below is seeded off the canonical number, not off `no`
       as it arrived — the fare because the server has to agree with it, and the
       other three so a live feed that sends spaced numbers does not silently
       reshuffle seat counts and baggage on a page refresh. */
    const seed = fareSeed(no);
    const base = Math.round((2200 + minutes * 9 + seeded(seed, 'fare') * 1800) / 50) * 50;
    const taxes = Math.round(base * 0.18 / 10) * 10;
    const seatsLeft = 1 + Math.floor(seeded(seed, 'seats') * 9);
    const refundable = seeded(seed, 'refund') > 0.55;
    return {
      fare: base,
      taxes,
      total: base + taxes,
      currency: 'INR',
      seatsLeft,
      /* Below 4 the card shows it in red — the scarcity cue every booking site
         uses, and the reason seatsLeft is generated rather than fixed. */
      seatsLow: seatsLeft <= 3,
      refundable,
      fareType: refundable ? 'Refundable' : 'Non-refundable',
      baggage: {
        cabin: '7 kg',
        checkIn: seeded(seed, 'bag') > 0.5 ? '20 kg' : '15 kg',
      },
    };
  }

  /* -------------------------------------------------------------------------
     SAMPLE HOTELS / CRUISES / PACKAGES

     Demo content, and labelled as such in the UI. Hotel images are the REAL
     vendored photographs under assets/hotels/ (see hotel-images.js and its
     CREDITS.md) rather than grey boxes; cruises and packages have no photo
     library, so travel-explore.js draws them a generated scene.
     ---------------------------------------------------------------------- */
  const SAMPLE_HOTELS = [
    { id: 'h1', name: 'Taj Palace',        image: 'taj-palace',        stars: 5, location: 'Banjara Hills, Hyderabad', distanceKm: 24, pricePerNight: 12500, amenities: ['Free Wi-Fi', 'Pool', 'Spa', 'Airport shuttle'] },
    { id: 'h2', name: 'Novotel Hyderabad', image: 'novotel-hyderabad', stars: 5, location: 'HITEC City, Hyderabad',    distanceKm: 28, pricePerNight: 8200,  amenities: ['Free Wi-Fi', 'Pool', 'Gym', 'Breakfast'] },
    { id: 'h3', name: 'Hyatt Regency',     image: 'hyatt-regency',     stars: 5, location: 'Road No. 2, Hyderabad',    distanceKm: 26, pricePerNight: 9600,  amenities: ['Free Wi-Fi', 'Restaurant', 'Gym'] },
    { id: 'h4', name: 'Radisson',          image: 'radisson',          stars: 4, location: 'Gachibowli, Hyderabad',    distanceKm: 22, pricePerNight: 6400,  amenities: ['Free Wi-Fi', 'Breakfast', 'Parking'] },
    { id: 'h5', name: 'Marriott',          image: 'marriott',          stars: 5, location: 'Tank Bund, Hyderabad',     distanceKm: 31, pricePerNight: 11200, amenities: ['Free Wi-Fi', 'Pool', 'Lake view'] },
    { id: 'h6', name: 'Novotel Bengaluru', image: 'novotel-bengaluru', stars: 4, location: 'Outer Ring Road, Bengaluru', distanceKm: 34, pricePerNight: 7300, amenities: ['Free Wi-Fi', 'Gym', 'Breakfast'] },
  ];

  const SAMPLE_CRUISES = [
    { id: 'c1', name: 'Arabian Gulf Discovery', route: 'Dubai · Abu Dhabi · Doha',        nights: 5, priceFrom: 48000 },
    { id: 'c2', name: 'Andaman Island Hopper',  route: 'Chennai · Port Blair · Havelock', nights: 6, priceFrom: 52500 },
    { id: 'c3', name: 'Singapore & Malacca',    route: 'Singapore · Penang · Phuket',     nights: 4, priceFrom: 39900 },
    { id: 'c4', name: 'Mediterranean Classic',  route: 'Rome · Santorini · Dubrovnik',    nights: 8, priceFrom: 96000 },
  ];

  const SAMPLE_PACKAGES = [
    { id: 'p1', name: 'Dubai',     days: 5, priceFrom: 54900, blurb: 'Desert safari, Burj Khalifa and a dhow dinner cruise.' },
    { id: 'p2', name: 'Bali',      days: 6, priceFrom: 61500, blurb: 'Ubud rice terraces, Nusa Penida and a private villa stay.' },
    { id: 'p3', name: 'Maldives',  days: 4, priceFrom: 78000, blurb: 'Overwater villa, house-reef snorkelling and a sunset cruise.' },
    { id: 'p4', name: 'Singapore', days: 5, priceFrom: 58900, blurb: 'Gardens by the Bay, Sentosa and Universal Studios.' },
    { id: 'p5', name: 'Thailand',  days: 6, priceFrom: 46500, blurb: 'Bangkok temples, Phi Phi islands and Krabi beaches.' },
    { id: 'p6', name: 'Kashmir',   days: 5, priceFrom: 32900, blurb: 'Dal Lake houseboat, Gulmarg gondola and Pahalgam valleys.' },
    { id: 'p7', name: 'Goa',       days: 4, priceFrom: 21900, blurb: 'North and South Goa beaches, Old Goa churches, a river cruise.' },
  ];

  /** NUMBERS ARRIVE AS STRINGS. FastAPI serialises a SQL ``Numeric`` to JSON as
   *  a quoted decimal — "12500.00", "24.0" — so every numeric field is coerced
   *  here, at the API boundary, and nowhere else. The card's money() already
   *  called Number() and got away with it; a range filter comparing "9600.00"
   *  against a slider does not, and Math.min over quoted decimals is a bug
   *  waiting for the first four-digit tariff. */
  const dec = v => (v == null || v === '' ? undefined : Number(v));

  function normaliseHotel(h) {
    return {
      id: h.id, name: h.name, imageKey: h.image, stars: h.stars,
      location: h.location,
      distanceKm: dec(h.distanceKm),
      pricePerNight: dec(h.pricePerNight),
      amenities: (h.amenities || []).slice(),
      /* H3 geography. Only the real endpoint sends these; undefined on the
         sample rows, where the map keeps the hotel in the list but off the
         markers, and the card falls back to the seeded airport distance. The
         coordinates are coerced (they arrive as quoted Numerics); nearest_airport
         is a small object passed through verbatim. */
      latitude: dec(h.latitude),
      longitude: dec(h.longitude),
      city: h.city || undefined,
      destinationId: h.destination_id != null ? h.destination_id : undefined,
      nearest_airport: (h.nearest_airport && typeof h.nearest_airport === 'object')
        ? h.nearest_airport : undefined,
      /* Only the real endpoint sends these — undefined on the sample rows,
         which the card/details renderers already treat as "not shown". */
      guestRating: dec(h.guest_rating),
      cancellationPolicy: h.cancellation_policy,
      /* Derived server-side from the property's rooms and its policy text.
         Undefined on the sample rows, which the results renderer treats as
         "not known" and omits — it never guesses a meal plan. */
      mealPlans: Array.isArray(h.meal_plans) ? h.meal_plans.slice() : undefined,
      freeCancellation: typeof h.free_cancellation === 'boolean' ? h.free_cancellation : undefined,
      /* Structured attributes (Phase 2.1). The filter rail (hotel-filters.js)
         already reads these exact keys; a scalar is undefined and an array is
         undefined-when-empty so the engine treats such a row as "cannot answer
         this filter" rather than inventing an option. The arrays are display
         strings, so they need no label table. */
      propertyType: h.property_type || undefined,
      houseRules: Array.isArray(h.house_rules) && h.house_rules.length ? h.house_rules.slice() : undefined,
      bookingPreferences: Array.isArray(h.booking_preferences) && h.booking_preferences.length ? h.booking_preferences.slice() : undefined,
      roomViews: Array.isArray(h.room_views) && h.room_views.length ? h.room_views.slice() : undefined,
      roomAmenities: Array.isArray(h.room_amenities) && h.room_amenities.length ? h.room_amenities.slice() : undefined,
      /* Room type + bed type facets. Derived server-side from the active
         rooms' existing name/bed_type; undefined-when-empty so the engine
         enables each facet only once a row actually supplies it. */
      roomTypes: Array.isArray(h.room_types) && h.room_types.length ? h.room_types.slice() : undefined,
      bedTypes: Array.isArray(h.bed_types) && h.bed_types.length ? h.bed_types.slice() : undefined,
      highlights: Array.isArray(h.highlights) && h.highlights.length ? h.highlights.slice() : undefined,
      /* Provider identity + imagery, forwarded verbatim for HotelPhoto's
         provider tier (hotel-image-map.js). Undefined on the sample rows, so
         the resolver simply falls through to the curated/placeholder tiers. */
      source: h.source,
      hotelbeds_code: h.hotelbeds_code,
      provider_images: Array.isArray(h.provider_images) ? h.provider_images : undefined,
    };
  }
  function normaliseCruise(c) {
    return { id: c.id, name: c.name, route: c.route, nights: c.nights, priceFrom: c.priceFrom };
  }
  function normalisePackage(p) {
    return {
      id: p.id, name: p.name, days: p.days, priceFrom: p.priceFrom, blurb: p.blurb,
      /* Only the real endpoint sends this — undefined on the sample rows,
         which isInternational() already treats as "unknown, assume domestic"
         the same way a flight with no origin/destination country does. */
      isInternational: p.is_international,
    };
  }

  /* -------------------------------------------------------------------------
     Fetch — used only once a source is switched to live.
     ---------------------------------------------------------------------- */
  /** How long a catalogue request gets before it is abandoned. A results page
   *  that spins forever is indistinguishable from one that is broken, and the
   *  traveller cannot tell which without being told. */
  const REQUEST_TIMEOUT_MS = 12000;

  /** Errors carry a `kind` so the page can say WHICH thing went wrong —
   *  "no connection" and "the server refused" need different words and
   *  different advice, and a single "something went wrong" gives neither. */
  function dataError(kind, message, status) {
    const err = new Error(message);
    err.kind = kind;              // 'timeout' | 'network' | 'http'
    if (status != null) err.status = status;
    return err;
  }

  async function getJson(url, params) {
    const qs = params && Object.keys(params).length
      ? '?' + new URLSearchParams(params).toString() : '';
    const base = (typeof API_BASE === 'string') ? API_BASE : '';

    /* AbortController rather than a Promise.race: race leaves the request
       running and its response still lands, which on a slow connection means a
       "timed out" page quietly repopulating half a minute later. */
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), REQUEST_TIMEOUT_MS);
    let res;
    try {
      res = await fetch(`${base}${url}${qs}`, {
        headers: { Accept: 'application/json' }, signal: ctl.signal,
      });
    } catch (err) {
      /* An abort we caused is a timeout; anything else thrown by fetch is the
         connection itself — DNS, offline, CORS, a refused socket. */
      throw ctl.signal.aborted
        ? dataError('timeout', `${url} did not answer within ${REQUEST_TIMEOUT_MS / 1000}s`)
        : dataError('network', `${url} could not be reached`);
    } finally {
      clearTimeout(timer);
    }

    if (!res.ok) throw dataError('http', `${url} responded ${res.status}`, res.status);
    try {
      return await res.json();
    } catch {
      throw dataError('http', `${url} did not return JSON`, res.status);
    }
  }

  /* -------------------------------------------------------------------------
     Supplier bootstrap. The BACKEND owns which provider serves each product
     (FLIGHT_SUPPLIER / HOTEL_SUPPLIER); the browser must never guess. We ask
     once, at the first search, and switch the live flags + endpoints to match.
     On any failure we keep the safe defaults (demo flights / catalogue hotels),
     so a missing or broken suppliers route degrades to exactly today's site.
     Only the provider NAME crosses the wire — never a credential.
     ---------------------------------------------------------------------- */
  const LIVE_FLIGHT_PROVIDERS = { tbo: 1, mock: 1 };
  const SUPPLIER_HOTEL_PROVIDERS = { tbo: 1, mock: 1 };
  let suppliersPromise = null;

  function applySuppliers(info) {
    const f = (info && info.flights) || 'demo';
    const h = (info && info.hotels) || 'catalogue';
    CONFIG.provider = { flights: f, hotels: h };
    if (LIVE_FLIGHT_PROVIDERS[f]) CONFIG.useLiveApi.flights = true;
    if (SUPPLIER_HOTEL_PROVIDERS[h]) {
      CONFIG.useLiveApi.hotels = true;
      CONFIG.endpoints.hotels = '/api/customer/hotels/search';
    }
  }

  function ensureSuppliers() {
    if (suppliersPromise) return suppliersPromise;
    suppliersPromise = (async () => {
      try {
        applySuppliers(await getJson('/api/customer/suppliers', {}));
      } catch {
        /* Keep the defaults — the site behaves exactly as it does today. */
      }
    })();
    return suppliersPromise;
  }

  /** Resolve a source: live when switched on, otherwise the sample rows.
   *  The sample path still returns a Promise so callers never branch. */
  async function load(source, sampleRows, params) {
    await ensureSuppliers();
    if (!CONFIG.useLiveApi[source]) return sampleRows;
    /* A supplier hotel search is destination-scoped on the server; with no
       destination there is nothing to ask for, so show the normal "search a
       stay" empty state rather than sending a request that 400s. */
    if (source === 'hotels' && SUPPLIER_HOTEL_PROVIDERS[(CONFIG.provider || {}).hotels]
        && !(params && (params.destination || params.dest))) {
      return [];
    }
    const body = await getJson(CONFIG.endpoints[source], params);
    /* A list endpoint may answer with a bare array or wrap it — accept both so
       the shape of the envelope is not a second thing to get right later.
       Remember the provider the envelope declares so the UI can label a
       mock/supplier result set and never pass it off as something it is not. */
    if (body && !Array.isArray(body) && body.provider) {
      CONFIG.lastProvider = CONFIG.lastProvider || {};
      CONFIG.lastProvider[source] = body.provider;
    }
    return Array.isArray(body) ? body : (body.results || body.items || body.data || []);
  }

  /** The request parameters a flight search sends, whichever direction it is
   *  for. /api/customer/flights/search reads from, to, date, adults, children,
   *  infants and cabin (flight_supplier_service.search_flights); the cabin is
   *  passed in Duffel's own vocabulary, which is not the booking card's
   *  ('premium' is 'premium_economy'). Unused in sample mode, where the board is
   *  fixed and the page filters by route; sent unchanged to a live supplier so
   *  BOTH legs of a round trip are searched for the same party and cabin. */
  const SUPPLIER_CABIN = { economy: 'economy', premium: 'premium_economy', business: 'business', first: 'first' };
  function flightQuery(c) {
    const pax = (c && c.pax) || {};
    return {
      from: c.from, to: c.to, date: c.date,
      adults: Math.max(1, Number(pax.adults) || 1),
      children: Number(pax.children) || 0,
      infants: Number(pax.infants) || 0,
      cabin: SUPPLIER_CABIN[c.cabin] || 'economy',
    };
  }

  return {
    config: CONFIG,
    airports: AIRPORTS,
    flightQuery,

    async flights(params = {}) {
      const rows = await load('flights', SAMPLE_FLIGHTS, params);
      return rows.map(normaliseFlight);
    },
    /** The flights back, for a round trip's return leg: the same shape as
     *  flights(), searched in the opposite direction. `params` should carry the
     *  reversed route and the return date for a live supplier; the sample board
     *  ignores them (the page filters by route, as it does for the outbound). */
    async returnFlights(params = {}) {
      const rows = await load('flights', sampleReturnRows(), params);
      return rows.map(normaliseFlight);
    },
    async hotels(params = {}) {
      const rows = await load('hotels', SAMPLE_HOTELS, params);
      return rows.map(normaliseHotel);
    },
    async cruises(params = {}) {
      const rows = await load('cruises', SAMPLE_CRUISES, params);
      return rows.map(normaliseCruise);
    },
    async packages(params = {}) {
      const rows = await load('packages', SAMPLE_PACKAGES, params);
      return rows.map(normalisePackage);
    },

    /* Exposed for the UI's labels and for tests. */
    durationMinutes, durationLabel, prettyFlightNumber, airlineCode, airport,
    isSample: source => !CONFIG.useLiveApi[source],
    /* Supplier awareness, so the UI can label a mock/supplier result set and
       never present it as a real sale. `ready()` resolves once the active
       providers are known; `provider()`/`isMock()` read them. */
    ready: ensureSuppliers,
    provider: source => ((CONFIG.lastProvider || {})[source]) || ((CONFIG.provider || {})[source]) || null,
    isMock: source => (((CONFIG.lastProvider || {})[source]) || ((CONFIG.provider || {})[source])) === 'mock',
  };
})();
