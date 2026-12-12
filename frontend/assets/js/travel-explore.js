'use strict';
/* ===========================================================================
   travel-explore.js — renders the Explore band under the V1 hero.
   ===========================================================================
   Reads ONLY the normalised shapes from travel-data.js. It does not know
   whether a row came from the sample set or a live endpoint, which is the
   whole point: when the real Flight API lands, nothing in this file changes.

   Filtering, sorting and paging are client-side because the sample set is one
   day of departures. If the live endpoint grows past a few hundred rows, move
   `state` into the query passed to TravelData.flights() — the render functions
   already take a plain array and will not care.
   =========================================================================== */

const TravelExplore = (function () {

  const PAGE_SIZE = 8;

  /* The departure-time buckets moved to flight-filters.js, which now owns five
     of them (the "night" the four here had no room for) and uses the same list
     for arrival. windowOf() went with them. */

  const state = {
    /* The free-text box and the paging cursor. Every FACET the sidebar offers
       lives in flight-filters.js instead — one place that owns what a filter is,
       rather than a named Set here per filter that ever gets added. */
    q: '', sort: 'best', shown: PAGE_SIZE,
    /* Hotels page out of the flights page's way: two results grids on two
       pages, each with its own sort and its own paging cursor. */
    hotelSort: 'recommended', hotelShown: PAGE_SIZE,
    /* Which card is expanded, so a shared link reopens the same one. */
    openHotel: null,
    /* Step 1 of the booking journey. These are carried into the flow so the
       traveller forms already know how many people to ask about — nobody
       should have to say "2 adults" twice. */
    trip: 'oneway', from: 'HYD', to: '', depart: '', ret: '',
    /* A multi-city itinerary, [{from, to, date}, ...]. Empty for the other two
       trip types, so nothing has to ask which one is in play before reading it. */
    legs: [],
    /* WHICH LEG of a multi-city itinerary the results below are for (0-based), and the flight the
       traveller has chosen on each leg so far ({ [leg]: summary }). Both are meaningless for the
       other two trip types and stay at their defaults there. */
    leg: 0, picks: {},
    pax: { adults: 1, children: 0, infants: 0 },
    cabin: 'economy',
    guests: 2, rooms: 1, checkIn: '', checkOut: '',
  };

  /** What the booking engine needs to seed a flow, whichever product it is. */
  function searchParams() {
    return {
      pax: state.pax, cabin: state.cabin,
      guests: state.guests, rooms: state.rooms,
      checkIn: state.checkIn || null, checkOut: state.checkOut || null,
    };
  }

  let flights = [];
  let allHotels = [];
  let allPackages = [];
  /* The rendered rows, kept so a Book Now click can find the object it belongs
     to. Reading the item back out of the DOM would mean re-parsing formatted
     prices, which is how a booking ends up costing "₹12,500" the string. */
  const catalogue = { hotel: [], cruise: [], package: [] };
  let ready = false;

  /* ---------------------------------------------------------------------
     Small helpers
     --------------------------------------------------------------------- */
  const esc = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  const $ = id => document.getElementById(id);

  function minutesOf(hhmm) {
    const m = /^(\d{1,2}):(\d{2})$/.exec(String(hhmm || ''));
    return m ? Number(m[1]) * 60 + Number(m[2]) : 0;
  }

  /** Indian grouping, no decimals — these are whole-rupee tariffs. */
  function money(n) {
    return '₹' + Number(n || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 });
  }

  /** A rating row. Uses the jp-icons star so it matches the rest of the set;
   *  the "★".repeat() it replaces picked up whatever star the OS font had and
   *  turned into a colour emoji on some of them. */
  function starRow(n) {
    return (typeof JPIcon !== 'undefined')
      ? JPIcon.stars(n)
      : `<span aria-label="${n} star">${'★'.repeat(n)}</span>`;
  }

  /** Arm any icons a freshly rendered block just introduced. jp-icons.js mounts
   *  once on DOMContentLoaded; everything rendered after that — every filter
   *  change, every "show more" — brings in icons it has never seen. */
  function armIcons(scope) {
    if (typeof JPIcon !== 'undefined') JPIcon.mount(scope || document);
  }

  function fmtDate(iso) {
    const d = new Date(iso + 'T00:00:00');
    return isNaN(d) ? iso
      : d.toLocaleDateString('en-IN', { weekday: 'short', day: '2-digit', month: 'short' });
  }

  /* ---------------------------------------------------------------------
     Imagery
     --------------------------------------------------------------------- */

  /** Vendored carrier logo, or the IATA code as a legible fallback tile.
   *  Reuses airline-logos.js rather than shipping a second copy of the map. */
  function airlineLogo(f) {
    const code = f.airlineCode;
    const have = typeof AIRLINE_LOGO_FILES !== 'undefined'
      && code && AIRLINE_LOGO_FILES[code];
    if (have) {
      const dir = (typeof AIRLINE_LOGO_DIR === 'string') ? AIRLINE_LOGO_DIR : 'assets/images/airlines/';
      /* A vendored file that 404s degrades to the carrier's IATA code, which is
         always present in this branch — `have` required it. */
      return `<span class="tx-logo"><img src="${esc(dir + AIRLINE_LOGO_FILES[code])}"
        alt="${esc(f.airline)} logo" width="34" height="34" decoding="async"
        onerror="this.parentNode.innerHTML='<span class=&quot;tx-logo-fb&quot;>${esc(code)}</span>'"></span>`;
    }
    /* No logo AND no code — a carrier the API knows and this app does not. Was
       a '✈' text glyph; now the jp-icons mark, so an unknown airline still
       looks like the rest of the set. */
    const fallback = code
      ? `<span class="tx-logo-fb">${esc(code)}</span>`
      : (typeof JPIcon !== 'undefined' ? JPIcon.html('flights') : '<span class="tx-logo-fb">--</span>');
    return `<span class="tx-logo">${fallback}</span>`;
  }

  /** The hotel's picture, from THE shared resolver (hotel-image-map.js):
   *  its verified property photo, a labelled city photo, or the honest
   *  placeholder. The API's image key is not proof of identity and is not
   *  read here. */
  function hotelImage(h) {
    return (typeof HotelPhoto !== 'undefined')
      ? HotelPhoto.html(h, { surface: 'card', allowDestination: false, sizes: '(max-width: 760px) 90vw, 280px' })
      : '';
  }

  /* Cruises and packages have no photo library, so they get a drawn scene
     instead of a grey box. Deterministic from the name, so a given package
     always looks the same rather than reshuffling on every render. */
  function hashOf(str) {
    let h = 0;
    for (let i = 0; i < str.length; i++) h = (h * 31 + str.charCodeAt(i)) >>> 0;
    return h;
  }
  const SCENE_PALETTES = [
    ['#0EA5E9', '#0369A1'], ['#F59E0B', '#B45309'], ['#10B981', '#065F46'],
    ['#8B5CF6', '#5B21B6'], ['#EF4444', '#991B1B'], ['#06B6D4', '#155E75'],
  ];
  function sceneSvg(kind, seedText) {
    const h = hashOf(seedText);
    const [c1, c2] = SCENE_PALETTES[h % SCENE_PALETTES.length];
    const gid = `g${kind}${h % 100000}`;
    const sun = 40 + (h % 120);

    /* The centrepiece is the jp-icons drawing, not an emoji: the same ship and
       island the nav uses, so a card and its menu entry are visibly the same
       product. Drawn at 72px from a 24 grid (scale 3), with stroke-width pulled
       back to 0.6 so it renders ~1.8px after the transform rather than 4.8. */
    const mark = (typeof JPIcon !== 'undefined')
      ? `<g transform="translate(124 84) scale(3)" fill="none" stroke="#fff"
             stroke-width="0.6" stroke-linecap="round" stroke-linejoin="round" opacity=".95">
           ${JPIcon.inner(kind === 'cruise' ? 'cruises' : 'packages')}
         </g>`
      : '';

    /* aria-hidden: the card's heading already names it, so the decoration
       should not be announced a second time. */
    return `<svg viewBox="0 0 320 240" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="${c1}"/><stop offset="1" stop-color="${c2}"/>
      </linearGradient></defs>
      <rect width="320" height="240" fill="url(#${gid})"/>
      <circle cx="${sun}" cy="56" r="26" fill="#fff" opacity=".28"/>
      <path d="M0 176 Q 40 160 80 176 T 160 176 T 240 176 T 320 176 V240 H0 Z" fill="#fff" opacity=".16"/>
      <path d="M0 200 Q 50 184 100 200 T 200 200 T 320 200 V240 H0 Z" fill="#fff" opacity=".2"/>
      ${mark}
    </svg>`;
  }

  /* ---------------------------------------------------------------------
     Flights — filter, sort, render
     --------------------------------------------------------------------- */
  /** The free-text box in the toolbar, which is NOT one of the sidebar filters:
   *  it searches across every field at once rather than narrowing one facet, so
   *  it stays here and the panel stays generic. Everything else the sidebar
   *  decides — see flight-filters.js. */
  function matchesQuery(f) {
    /* A ROUND-TRIP ROW was built from legs that already match the route in each
       direction (pairTrips), so only the free-text box has anything left to
       say, and it reads both legs. */
    if (f.isTrip) {
      if (!state.q) return true;
      return textHit(f.out) || textHit(f.ret);
    }
    /* THE SEARCHED ROUTE, both ends. Origin matters as much as destination: the
       sample schedule is one base airport so it changes nothing today, but the
       criteria say HYD -> DEL and a list that ignored the HYD would start lying
       the moment a second base lands.

       This is the SEARCH's destination, which is not the sidebar's "Arrival
       airport" filter — that one narrows within these results and is the
       traveller's, this one is the query. */
    if (state.from && f.origin.code !== state.from) return false;
    if (state.to && f.destination.code !== state.to) return false;
    if (!state.q) return true;
    return textHit(f);
  }

  function textHit(f) {
    const hay = [f.flightNumber, f.flightNumberRaw, f.airline,
                 f.destination.city, f.destination.code,
                 f.origin.city, f.origin.code].join(' ').toLowerCase();
    return hay.includes(state.q.toLowerCase());
  }

  /** The calendar day these results are FOR. A real search sets state.depart;
   *  with none it is today. Never a past day — the date strip and the URL seed
   *  are both clamped to today — so this is today or a future date. */
  function effectiveDate() {
    return state.depart || fxToday();
  }

  /** The flight's scheduled departure as a real UTC instant (ms), or null when
   *  it has no parseable time.
   *
   *  The schedule is LOCAL to the origin airport — IST for every domestic
   *  sector here — so the departure HH:MM on effectiveDate() is turned into a
   *  real instant using the origin's own offset (f.origin.utc, minutes east of
   *  UTC). Converting to an instant first means every comparison against it is
   *  independent of the browser's own timezone: a phone set to UTC still judges
   *  a 14:00 IST flight by 14:00 IST. It is also what the live-expiry timer
   *  schedules against, so "is it gone?" and "when is it gone?" read the same
   *  number. */
  function departureInstant(f, iso) {
    if (f && f.isTrip) return departureInstant(f.out);   // a trip leaves when its onward leg does
    if (!f || !f.departure) return null;
    const mins = minutesOf(f.departure);
    const offset = (f.origin && typeof f.origin.utc === 'number')
      ? f.origin.utc : 330;                       // 330 = IST, the sample's tz
    const [y, m, d] = (iso || effectiveDate()).split('-').map(Number);
    if (!y || !m || !d) return null;
    return Date.UTC(y, m - 1, d) + (mins - offset) * 60000;
  }

  /** True once a flight's scheduled departure has arrived or passed, so the
   *  seat can no longer be sold. Exactly at departure counts as gone (14:00 at
   *  14:00 is not bookable). A future-dated search never matches — every
   *  instant is tomorrow or later — so this only ever trims today's board,
   *  never a whole future day. A row with no parseable time is kept rather than
   *  guessed away. */
  function departed(f) {
    const instant = departureInstant(f);
    return instant != null && instant <= Date.now();
  }

  /** Everything the query allows, before the sidebar has its say. This is the
   *  set the filter panel derives its options and counts from — deriving them
   *  from the whole schedule would offer airlines that the searched route does
   *  not fly. Already-departed flights are dropped here so the counts, the fare
   *  rail and the list below all speak for the same, still-bookable set. */
  const searchable = () => flights.filter(f => matchesQuery(f) && !departed(f));

  function matches(f) {
    return matchesQuery(f) && !departed(f)
      && (typeof FlightFilters === 'undefined' || FlightFilters.test(f));
  }

  function sorted(list) {
    return (typeof FlightFilters !== 'undefined')
      ? FlightFilters.sortRows(list, state.sort)
      : list.slice();
  }

  /** The day these results are FOR, and the day a booking off this card is for.
   *
   *  The sample set is one supplied day of departures (travel-data.js,
   *  SAMPLE_DATE) and it is already in the past. Filtering it against a chosen
   *  departure date would empty the page for every real search, so the searched
   *  day is what the cards and the heading show instead — which is what a live
   *  endpoint would return anyway, and the "Sample schedule" badge beside the
   *  heading is what says the tariffs are not quotes.
   *
   *  With no search yet, this is TODAY — the same day the date strip highlights
   *  and the completed-departure filter judges against — never the sample set's
   *  own past SAMPLE_DATE. Falling back to f.date would print a past day on the
   *  card and, worse, carry it into the booking sheet (see the Select handler):
   *  a flight dated before today is not a date anyone can fly or buy. */
  function shownDate(f) {
    return effectiveDate();
  }

  /* THE ROUTE, DRAWN. One quadratic arc from origin to destination in a fixed
     240x56 box, so the card can scale it without the aeroplane leaving the
     line. A stop is a node ON the arc at its share of the journey — drawn from
     f.stops, never from a guessed airport. The aeroplane's flight along the
     arc is SMIL (animateMotion), paused at render and released by
     jw-products.js when the card is first seen; with no script it simply
     never flies and the arc is drawn in full. */
  const ARC = { x0: 14, y0: 46, cx: 120, cy: -2, x1: 226, y1: 46 };
  const ARC_D = `M${ARC.x0} ${ARC.y0} Q${ARC.cx} ${ARC.cy} ${ARC.x1} ${ARC.y1}`;
  function arcPoint(t) {
    const u = 1 - t;
    return {
      x: u * u * ARC.x0 + 2 * u * t * ARC.cx + t * t * ARC.x1,
      y: u * u * ARC.y0 + 2 * u * t * ARC.cy + t * t * ARC.y1,
    };
  }
  function routeSvg(f) {
    const n = f.nonStop ? 0 : Math.max(0, Math.min(3, Number(f.stops) || 0));
    const stops = Array.from({ length: n }, (_, i) => {
      const p = arcPoint((i + 1) / (n + 1));
      return `<circle class="jf-stop" cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.6"/>`;
    }).join('');
    return `<svg class="jf-svg" viewBox="0 0 240 56" aria-hidden="true" focusable="false">
        <path class="jf-ghost" d="${ARC_D}"/>
        <path class="jf-draw" d="${ARC_D}" pathLength="1"/>
        <circle class="jf-node" cx="${ARC.x0}" cy="${ARC.y0}" r="4"/>
        <circle class="jf-node jf-node--to" cx="${ARC.x1}" cy="${ARC.y1}" r="4"/>
        <circle class="jf-halo" cx="${ARC.x1}" cy="${ARC.y1}" r="9"/>
        ${stops}
        <g class="jf-plane">
          <path d="M9 0 3 -1.3 -1 -7.5 -3.2 -7.5 -.6 -1.4 -5 -1.3 -7 -3.8 -8.6 -3.8 -7.3 0 -8.6 3.8 -7 3.8 -5 1.3 -.6 1.4 -3.2 7.5 -1 7.5 3 1.3Z"/>
          <animateMotion dur="1.5s" begin="0s" fill="freeze" rotate="auto" calcMode="spline"
            keyPoints="0;0.5" keyTimes="0;1" keySplines=".22 1 .36 1" path="${ARC_D}"/>
        </g>
      </svg>`;
  }

  /** One baggage line for a single-flight card ('li', with its heading in a <span>) or for the
   *  details panel ('detail'). Text that carries its unit keeps the heading ("Cabin 7 kg"); a count
   *  of bags already names its bag ("1 cabin bag"). A value whose unit or type is not known gives
   *  nothing at all — see RoundTrip.bagLabel. */
  function bagFact(bag, kind, as, cls) {
    const v = bag ? bag[kind] : null;
    const text = RoundTrip.bagLabel(v, kind);
    if (!text) return '';
    const head = kind === 'cabin' ? 'Cabin' : 'Check-in';
    const counted = typeof v === 'number';
    if (as === 'detail') return counted ? `<li><b>${esc(text)}</b></li>` : `<li><span>${head}</span><b>${esc(text)}</b></li>`;
    return `<li class="${cls}">${counted ? esc(text) : `<span>${head}</span> ${esc(text)}`}</li>`;
  }

  function flightCard(f) {
    /* Table 1 of the source has no arrival times. Saying so beats printing a
       guessed one next to a real flight number. */
    const arrival = f.arrival
      ? `<b class="jf-time">${esc(f.arrival)}</b>`
      : `<b class="jf-time jf-time--tba">TBA</b>`;

    const stopsLabel = f.nonStop ? 'Non-stop' : esc(f.stops + (Number(f.stops) === 1 ? ' stop' : ' stops'));

    const fare = f.fare == null
      ? `<div class="jf-fare"><span class="jf-from">Fare</span><b class="jf-amt jf-amt--req">On request</b></div>`
      : `<div class="jf-fare"><span class="jf-from">from</span><b class="jf-amt"><span class="jpw-price" data-svc="flight" data-base="${Number(f.fare) || 0}" data-tax="${Math.max(0, (Number(f.total) || 0) - (Number(f.fare) || 0))}">${esc(money(f.total))}</span></b><span class="jf-tax">incl. taxes</span></div>`;

    /* The commercial line every booking site carries: what it costs to change
       your mind, what you may bring, and how much is left. */
    const facts = f.fare == null ? '' : `
      <ul class="jf-facts" aria-label="Fare facts">
        <li class="jf-fact ${f.refundable ? 'is-good' : ''}">${esc(f.fareType)}</li>
        ${bagFact(f.baggage, 'cabin', 'li', 'jf-fact')}
        ${bagFact(f.baggage, 'checkIn', 'li', 'jf-fact')}
        <li class="jf-fact ${f.seatsLow ? 'is-warn' : ''}">${esc(f.seatsLeft)} seat${f.seatsLeft === 1 ? '' : 's'} left</li>
      </ul>`;

    const label = `${f.airline} ${f.flightNumber}, ${f.origin.city} to ${f.destination.city}, departs ${f.departure}`;

    return `<article class="tx-flight jf" data-flight="${esc(f.id)}" aria-label="${esc(label)}">
      <div class="jf-main">
        <div class="jf-carrier">
          ${airlineLogo(f)}
          <div class="jf-carrier-txt">
            <span class="jf-airline">${esc(f.airline)}</span>
            <span class="jf-no">${esc(f.flightNumber)} · ${esc(fmtDate(shownDate(f)))}</span>
          </div>
          <span class="jf-status">${esc(f.status)}</span>
        </div>

        <div class="jf-route">
          <div class="jf-end">
            <b class="jf-time">${esc(f.departure)}</b>
            <span class="jf-code">${esc(f.origin.code)}</span>
            <span class="jf-city">${esc(f.origin.city)}</span>
          </div>
          <div class="jf-arc">
            <span class="jf-dur">${esc(f.durationLabel || 'Duration not published')}</span>
            ${routeSvg(f)}
            <span class="jf-stops${f.nonStop ? '' : ' has-stops'}">${stopsLabel}</span>
          </div>
          <div class="jf-end jf-end--to">
            ${arrival}
            <span class="jf-code">${esc(f.destination.code)}</span>
            <span class="jf-city">${esc(f.destination.city)}</span>
          </div>
        </div>
        ${facts}
      </div>

      <div class="jf-stub">
        ${fare}
        <div class="jf-acts">
          <button type="button" class="ds-btn ds-btn--primary ds-btn--sm jf-select" data-tx-book="${esc(f.id)}">Select<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button>
          <button type="button" class="jf-more" data-tx-details="${esc(f.id)}">View Details</button>
        </div>
      </div>
    </article>`;
  }

  function detailsHtml(f) {
    /* Same constant booking-data.js's seat map uses — every aircraft in this
       sample dataset is one type — read here rather than left absent. */
    const aircraft = 'Airbus A320neo';
    const cabin = (typeof BookingData !== 'undefined'
      && BookingData.CABIN_CLASSES.find(c => c.id === state.cabin)) || {};
    const cabinLabel = cabin.label || 'Economy';
    /* The policy as the line(s) a traveller reads: one sentence per row, so
       "cancellation" and "date change" never run together in one paragraph. */
    /* THE DRAWER'S SELECT. On a one-way or round-trip card it hands the flight to the booking engine (data-tx-book). On a
       MULTI-CITY card that would start a real booking of this one leg, and there is no multi-city checkout - so there it is
       the same leg pick as the card's own SELECT (data-fx-pick -> togglePick), and nothing is booked. */
    const arrow = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>';
    const pickedHere = isMulti() && !!(state.picks[state.leg] && state.picks[state.leg].id === f.id);
    const selectBtn = isMulti()
      ? `<button type="button" class="ds-btn ds-btn--primary ds-btn--sm txd-select" data-fx-pick="${esc(f.id)}" aria-pressed="${pickedHere}">${pickedHere ? 'Selected' : 'Select this flight'}${arrow}</button>`
      : `<button type="button" class="ds-btn ds-btn--primary ds-btn--sm txd-select" data-tx-book="${esc(f.id)}">Select this flight${arrow}</button>`;
    const fareRules = f.refundable
      ? ['Cancellation and date changes are allowed for a fee, up to 4 hours before departure.']
      : ['Non-refundable: cancellation forfeits the fare.', 'A date change is allowed for a fee.'];
    const dateLabel = fmtDate(shownDate(f));
    const stopsLabel = f.nonStop ? 'Non-stop' : (f.stops + (Number(f.stops) === 1 ? ' stop' : ' stops'));
    const price = f.fare == null
      ? '<span class="txd-amt txd-amt--req">On request</span>'
      : `<span class="txd-from">from</span><b class="txd-amt">${esc(money(f.total))}</b><span class="txd-tax">incl. taxes</span>`;
    /* The full airport name, when one is known. It is '' otherwise, and the
       row is simply left out rather than padded with a guess. */
    const airportName = end => end.name || (typeof JPAirports !== 'undefined' && JPAirports.describe
      && (JPAirports.describe(end.code) || {}).airportName) || '';
    const place = (end, tag) => {
      const name = airportName(end);
      return `<div class="txd-place">
            <b class="txd-city">${esc(end.city)} (${esc(end.code)})</b>
            ${name ? `<span class="txd-airport">${esc(name)}</span>` : ''}
            <span class="txd-tag">${tag}</span>
          </div>`;
    };
    const seats = (f.seatsLeft == null || f.seatsLeft === '') ? ''
      : `<li><span>Seats left</span><b>${esc(String(f.seatsLeft))}</b></li>`;
    return `<div class="tx-details tx-details--rich">
      <div class="txd-head">
        ${airlineLogo(f)}
        <div class="txd-head-txt">
          <b class="txd-title">${esc(f.airline)} ${esc(f.flightNumber)}</b>
          <span class="txd-sub">${esc(aircraft)} &middot; ${esc(cabinLabel)}</span>
        </div>
        <div class="txd-pills">
          <span class="txd-pill${f.nonStop ? ' is-good' : ''}">${esc(stopsLabel)}</span>
          ${f.durationLabel ? `<span class="txd-pill">${esc(f.durationLabel)}</span>` : ''}
        </div>
      </div>
      <div class="txd-body">
        <ol class="txd-timeline" aria-label="Itinerary">
          <li class="txd-leg">
            <div class="txd-when"><b>${esc(f.departure)}</b><span>${esc(dateLabel)}</span></div>
            <span class="txd-node"></span>
            ${place(f.origin, 'Departure')}
          </li>
          <li class="txd-mid" aria-hidden="true">
            <span class="txd-mid-line"></span>
            <svg class="txd-plane" viewBox="0 0 24 24"><path d="M21 15.5v-1.7l-8-5V4.5a1.5 1.5 0 0 0-3 0v4.3l-8 5v1.7l8-2.5v4.3l-2 1.5V21l3.5-1 3.5 1v-1.7l-2-1.5V13z"/></svg>
            <span class="txd-mid-line"></span>
          </li>
          <li class="txd-leg">
            <div class="txd-when">${f.arrival ? `<b>${esc(f.arrival)}</b>` : '<b class="is-tba">TBA</b>'}<span>${esc(dateLabel)}</span></div>
            <span class="txd-node txd-node--end"></span>
            ${place(f.destination, 'Arrival')}
          </li>
        </ol>
        <div class="txd-info">
          <section class="txd-card">
            <h5>Baggage</h5>
            <ul>
              ${bagFact(f.baggage, 'cabin', 'detail')}
              ${bagFact(f.baggage, 'checkIn', 'detail')}
            </ul>
          </section>
          <section class="txd-card">
            <h5>Fare</h5>
            <ul>
              <li><span>Type</span><b>${esc(f.fareType)}</b></li>
              ${seats}
            </ul>
          </section>
          <section class="txd-card txd-card--wide">
            <h5>Cancellation &amp; date change</h5>
            ${fareRules.map(r => `<p>${esc(r)}</p>`).join('')}
          </section>
        </div>
        <div class="txd-buy">
          <div class="txd-price">${price}</div>
          ${selectBtn}
        </div>
      </div>
    </div>`;
  }

  /* facet() lived here and counted one field into {key,label,count} rows. The
     filter panel needs its counts computed against the OTHER active filters
     rather than the whole set, so that job moved into flight-filters.js with
     the definitions it belongs to. */

  /* =====================================================================
     THE DATE STRIP
     =====================================================================
     Seven days centred on the searched date. Picking one writes state.depart
     and re-runs the search through runFlightSearch(), which is the same path
     the search strip's own Search button takes — so a date change here and a
     date change up there cannot behave differently.

     WHAT IT DOES NOT DO IS PRICE THE OTHER DAYS. There is no date-level fare
     endpoint in this application; TravelData.flights() answers with one day of
     departures and takes no date. So a cell shows a fare only for the day whose
     results are on screen, and that fare is the cheapest of those results —
     read off the same rows the list is rendering, not fetched or guessed. Every
     other cell shows its date with an en-dash where the fare would be.

     When a fare calendar does land, fareFor() is the only function that
     changes: give it the day's price and every cell fills in.
     ===================================================================== */

  const DATE_WINDOW = 7;

  /** N days from an ISO day, as an ISO day. Local midnight throughout — see
   *  booking-card.js's isoDay for why toISOString() is wrong here. */
  function addDays(iso, n) {
    const base = /^\d{4}-\d{2}-\d{2}$/.test(iso || '') ? iso : fxToday();
    const d = new Date(base + 'T00:00:00');
    d.setDate(d.getDate() + n);
    return d.getFullYear() + '-'
      + String(d.getMonth() + 1).padStart(2, '0') + '-'
      + String(d.getDate()).padStart(2, '0');
  }

  function fxToday() {
    const d = new Date();
    return d.getFullYear() + '-'
      + String(d.getMonth() + 1).padStart(2, '0') + '-'
      + String(d.getDate()).padStart(2, '0');
  }

  /** The lowest total among the rows currently loaded, or null.
   *
   *  Only ever answers for the day being shown. Returning a number for any
   *  other date would be inventing one. */
  function fareFor(iso) {
    if (iso !== (state.depart || '')) return null;
    const fares = searchable().map(f => f.total).filter(v => v != null);
    return fares.length ? Math.min(...fares) : null;
  }

  function renderDateStrip() {
    const host = $('fxDates');
    if (!host) return;
    /* Multi-city has a date per leg; one strip cannot speak for four of them,
       so it stays out of the way rather than editing leg 1 behind the
       traveller's back. */
    if (state.trip === 'multi') { if (isMulti()) renderLegCards(); else host.innerHTML = ''; return; }

    const today = fxToday();
    const centre = state.depart || today;
    const half = Math.floor(DATE_WINDOW / 2);
    /* The window would sit three days either side of the selected day, which on
       today's own date puts YESTERDAY and older on the strip — days that can no
       longer be flown. Slide the window forward so it never opens before today:
       on today the strip reads today → today+6; on a future day the selected
       day still sits inside a window that starts no earlier than today. */
    let start = addDays(centre, -half);
    if (start < today) start = today;
    const cells = Array.from({ length: DATE_WINDOW }, (_, i) => {
      const iso = addDays(start, i);
      const d = new Date(iso + 'T00:00:00');
      const day = d.toLocaleDateString('en-IN', { weekday: 'short' });
      const num = d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short' });
      const fare = fareFor(iso);
      const on = iso === centre;
      return `<button type="button" class="fx-date${on ? ' is-on' : ''}"
                data-fx-date="${esc(iso)}"${on ? ' aria-current="date"' : ''}>
          <span class="fx-date-day">${esc(day)}</span>
          <span class="fx-date-num">${esc(num)}</span>
          <span class="fx-date-fare">${fare == null ? '' : esc(money(fare))}</span>
        </button>`;
    }).join('');

    host.innerHTML = `<div class="fx-dates" role="group" aria-label="Departure date">
        <button type="button" class="fx-dates-nav" data-fx-date-shift="-1"
                aria-label="Earlier dates">&#8249;</button>
        <div class="fx-dates-track">${cells}</div>
        <button type="button" class="fx-dates-nav" data-fx-date-shift="1"
                aria-label="Later dates">&#8250;</button>
      </div>`;
    centreSelectedDate(host);
  }

  /** Put the searched day in the middle of the track.
   *
   *  THE TRACK IS A SCROLLER AND IT OPENS AT ZERO. Seven cells with a 70px
   *  floor need 514px; on a 375px phone the track gets 254 of that, so four of
   *  the seven are off to the right — and the selected day is the FOURTH,
   *  because the window is built three days either side of it (DATE_WINDOW /
   *  2). The strip therefore opened showing three days BEFORE the search with
   *  the searched day itself half cut off at the edge: the one cell that is
   *  highlighted, carries the only real fare and explains what the list
   *  underneath is showing.
   *
   *  Centred rather than merely scrolled into view, so the days either side of
   *  the search are reachable in both directions — which is the whole point of
   *  a date strip. scrollLeft is clamped by the browser, so the first and last
   *  days of the window need no special case.
   *
   *  Measured off getBoundingClientRect rather than offsetLeft: the track sets
   *  no `position`, so its offsetParent is somewhere up the page and offsetLeft
   *  would not be relative to it. Nothing here scrolls the PAGE — scrollIntoView
   *  would have, dragging the viewport to the strip on every date change. */
  function centreSelectedDate(host) {
    const track = host.querySelector('.fx-dates-track');
    const on = track && track.querySelector('.fx-date.is-on');
    if (!track || !on) return;
    if (track.scrollWidth <= track.clientWidth) return;   // it all fits
    const cell = on.getBoundingClientRect();
    const view = track.getBoundingClientRect();
    track.scrollLeft += (cell.left - view.left) - (track.clientWidth - cell.width) / 2;
  }

  /** Move to a day and search it. Same two calls the strip's Search runs, in
   *  the same order, so nothing about a date change is special-cased. */
  function goToDate(iso) {
    if (!iso) return;
    /* A past day is never a valid booking date. The "Earlier dates" nav steps
       back a whole window at a time and would otherwise walk off the front of
       today; clamp here so every path onto a date — the nav, a cell, a restored
       value — lands on today or later. */
    const today = fxToday();
    if (iso < today) iso = today;
    if (iso === state.depart) return;
    pushNext();
    state.depart = iso;
    /* A return date that now precedes the outbound is not a trip. Clearing it
       is what the search strip's own date pair does. */
    if (state.ret && state.ret < iso) state.ret = '';
    writeUrl(false);
    renderDateStrip();
    runFlightSearch({ scroll: false });
  }

  /* =====================================================================
     PHASE 4 - FLEXIBLE DATES (live-supplier gated fare calendar)
     =====================================================================
     A "Flexible dates" toggle on the flights results page. When on, it asks the
     fare-calendar API for the lowest fare per nearby date using the CURRENT
     search context (route, passengers, cabin, trip, return date). Under the demo
     supplier the API returns the honest gated message; under a live supplier the
     FlightFareCalendar component draws the real per-date fares. Selecting a date
     runs the SAME goToDate() the date-strip cells use, so filters, sorting, the
     summary and the booking handoff stay the existing ones - never a second
     search system. A re-mount on a route/passenger change is stale-guarded by
     the component, so an older response can never overwrite a newer search. */
  let flexOpen = false;
  let flexSig = null;
  let flexInited = false;

  function flexAvailable() {
    return typeof FlightFareCalendar !== 'undefined' && state.trip !== 'multi';
  }
  function flexSignature() {
    return [state.from, state.to, state.trip, state.cabin,
            state.pax.adults, state.pax.children, state.pax.infants].join('|');
  }
  function flexParams() {
    const p = {
      from: state.from, to: state.to, date: effectiveDate(), span: 3,
      cabin: state.cabin, adults: state.pax.adults,
      children: state.pax.children, infants: state.pax.infants,
      trip_type: state.trip === 'round' ? 'round_trip' : 'one_way',
    };
    if (state.trip === 'round' && state.ret) p.return_date = state.ret;
    return p;
  }
  function renderFlexControl() {
    const bar = $('fxFlex');
    const panel = $('fxFlexPanel');
    if (!bar) return;
    if (!flexAvailable()) { bar.innerHTML = ''; if (panel) { panel.hidden = true; panel.innerHTML = ''; } return; }
    bar.innerHTML = '<div class="fx-flex-bar">'
      + '<button type="button" class="fx-flex-toggle' + (flexOpen ? ' is-on' : '') + '" data-fx-flex'
      + ' aria-pressed="' + flexOpen + '">'
      + (flexOpen ? 'Hide flexible dates' : 'Flexible dates')
      + '</button></div>';
    if (panel) panel.hidden = !flexOpen;
  }
  function loadFlexCalendar() {
    const panel = $('fxFlexPanel');
    if (!panel || !flexAvailable()) return;
    flexSig = flexSignature();
    FlightFareCalendar.mount(panel, flexParams(), {
      onSelectDate: function (iso) { goToDate(iso); },
    });
  }
  /* =====================================================================
     PHASE 5 - INTERNAL PRICE HOLD (results page, capability-gated)
     =====================================================================
     Offers "hold this fare" for the cheapest shown one-way/round-trip fare. The
     component calls the backend; when the product is unavailable (the default,
     and demo-not-enabled) it renders NOTHING, so the page is never cluttered. A
     signature guard avoids re-POSTing on every filter change. Multi-city is out
     of scope for the hold (one price to hold does not describe four legs). */
  let phSig = null;
  function priceHoldContext() {
    const rows = searchable().filter(f => f && f.total != null);
    if (!rows.length) return null;
    const cheapest = rows.reduce((a, b) => (Number(b.total) < Number(a.total) ? b : a));
    const ctx = {
      from: state.from, to: state.to, date: effectiveDate(),
      trip_type: state.trip === 'round' ? 'round_trip' : 'one_way',
      cabin: state.cabin, adults: state.pax.adults,
      children: state.pax.children, infants: state.pax.infants,
      airline: cheapest.airline, flight_number: cheapest.flightNumber,
      flight_key: cheapest.flight_key || cheapest.id,
      price_minor: Math.round(Number(cheapest.total) * 100),
    };
    if (state.trip === 'round' && state.ret) ctx.return_date = state.ret;
    return ctx;
  }
  function renderPriceHold() {
    const host = $('fxPriceHold');
    if (!host) return;
    if (typeof FlightPriceHold === 'undefined' || state.trip === 'multi') {
      host.innerHTML = ''; phSig = null; return;
    }
    const ctx = priceHoldContext();
    if (!ctx) { host.innerHTML = ''; phSig = null; return; }
    const sig = [ctx.from, ctx.to, ctx.date, ctx.trip_type, ctx.cabin,
                 ctx.price_minor, ctx.adults, ctx.children, ctx.infants].join('|');
    if (sig === phSig) return;                 // nothing material changed -> no re-POST
    phSig = sig;
    FlightPriceHold.mount(host, ctx, {});
  }
  function syncFlex() {
    renderPriceHold();
    renderFlexControl();
    if (!flexOpen || !flexAvailable()) { flexSig = null; return; }
    if (flexSignature() !== flexSig) loadFlexCalendar();   // route/pax/trip changed -> refetch
  }
  function initFlex() {
    if (flexInited) return;
    flexInited = true;
    document.addEventListener('click', function (e) {
      if (!e.target.closest('[data-fx-flex]')) return;
      flexOpen = !flexOpen;
      renderFlexControl();
      if (flexOpen) loadFlexCalendar();
    });
  }

  /* =====================================================================
     MULTI-CITY: ONE LEG AT A TIME
     =====================================================================
     A multi-city search is several one-way sectors, and the sample/supplier search can answer
     one sector at a time. So the page keeps the WHOLE itinerary (state.legs) and a cursor
     (state.leg); from / to / depart always mirror the leg under the cursor, which is what every
     existing renderer, the date logic, the filter panel and the departed-flight timer already read.
     Moving the cursor is therefore just "set from/to/depart, search again" — and the other legs'
     filter choices and picks are kept on the side, so coming back to a leg finds it as it was.

     A PICK IS NOT A BOOKING. A pick only remembers which flight the traveller liked on each leg;
     nothing in the leg nav reaches the booking flow or a payment. The whole-trip CTA (multiBookBar)
     is what assembles every leg's pick into ONE multi-segment booking through the server, the same
     way a round trip is booked as two segments. Sample legs are allowed — the trip books in demo
     mode, just as a one-way or round-trip sample now does. */
  const isMulti = () => state.trip === 'multi' && state.legs.length >= 2;
  const cityName = code => {
    const a = typeof TravelData !== 'undefined' && TravelData.airports[code];
    return a ? a.city : code;
  };
  /** Each leg's filter selections and sort, by leg index: { f_*: value, ... }. */
  let legMemory = {};

  const legRoute = l => `${cityName(l.from)} → ${cityName(l.to)}`;
  const dayMonth = iso => {
    const d = new Date(iso + 'T00:00:00');
    return Number.isNaN(d.getTime()) ? iso
      : d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short' });
  };
  const CABIN_NAME = { economy: 'Economy', premium: 'Premium Economy', business: 'Business', first: 'First' };

  /** One card per leg, in the date strip's own slot (the strip cannot speak for several dates). */
  function renderLegCards() {
    const host = $('fxDates');
    if (!host || !isMulti()) return;
    const n = state.legs.length;
    host.innerHTML = `<nav class="fx-legs" aria-label="Flights in your itinerary" style="--fx-n:${n}">${
      state.legs.map((l, i) => {
        const on = i === state.leg;
        const pick = state.picks[i];
        return `<button type="button" class="fx-leg${on ? ' is-on' : ''}" data-fx-leg="${i}" aria-pressed="${on}"${on ? ' aria-current="step"' : ''}>
          <span class="fx-leg-n" aria-hidden="true">${i + 1}</span>
          <span class="fx-leg-body">
            <b class="fx-leg-title">Flight ${i + 1} of ${n}</b>
            <span class="fx-leg-route">${esc(legRoute(l))}</span>
            <span class="fx-leg-date">${esc(fmtDate(l.date))}</span>
            ${pick ? `<span class="fx-leg-pick">Chosen: ${esc(pick.label)}</span>` : ''}
          </span>
          <svg class="fx-leg-go" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>
        </button>`;
      }).join('')}</nav>${multiBookBar()}`;
  }

  /** The whole-trip CTA under the leg nav. Shown only when every leg has a
   *  chosen flight. Sample legs are allowed — the trip books in demo mode, the
   *  same as a one-way or round-trip sample now does. Choosing flights per leg
   *  only remembers them — nothing is booked until this is pressed. */
  function multiBookBar() {
    if (!isMulti()) return '';
    const picks = state.legs.map((_, i) => state.picks[i]);
    if (!picks.every(Boolean)) {
      return `<p class="fx-book-note fx-book-note--muted" role="status">Choose a flight on every leg to book the whole trip together.</p>`;
    }
    const demo = picks.some(pk => pk && pk.flight && pk.flight.sample)
      ? `<p class="fx-book-note fx-book-note--muted" role="status">Demonstration schedule and fares on one or more legs — bookable in demo mode.</p>`
      : '';
    const codes = [state.legs[0].from].concat(state.legs.map(l => l.to)).map(cityName).join(' → ');
    return `${demo}<div class="fx-book"><button type="button" class="ds-btn ds-btn--primary jf-book-multi" data-fx-book-multi>`
      + `Book this trip · ${esc(codes)}`
      + `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button></div>`;
  }

  const PLANE_SVG = '<svg class="fx-plane" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5z"/></svg>';

  /** The hero's route timeline, from the SEARCH: every city of the itinerary, in order. */
  function renderJourney() {
    const sub = $('txFlightsSub');
    let el = $('fxJourney');
    if (!isMulti()) { if (el) el.remove(); return; }
    if (!sub) return;
    if (!el) {
      el = document.createElement('div');
      el.id = 'fxJourney';
      el.className = 'fx-journey';
      sub.parentNode.insertBefore(el, sub);
    }
    const stops = [state.legs[0].from].concat(state.legs.map(l => l.to));
    el.innerHTML = `<ol class="fx-route" aria-label="Itinerary: ${esc(stops.map(cityName).join(', then '))}">${
      stops.map((c, i) => `<li class="fx-stop"><span class="fx-node" aria-hidden="true"></span>
          <b class="fx-code">${esc(c)}</b><span class="fx-city">${esc(cityName(c))}</span></li>`
        + (i < stops.length - 1 ? `<li class="fx-hop" aria-hidden="true"><span class="fx-hopline"></span>${PLANE_SVG}</li>` : '')
      ).join('')}</ol>`;
  }

  /** Show another leg's results. Everything else about the search is untouched. */
  function setLeg(i) {
    if (!isMulti() || !Number.isInteger(i) || i === state.leg || i < 0 || i >= state.legs.length) return;
    if (typeof FlightFilters !== 'undefined') {
      /* Keep this leg's filters and sort, then restore the other leg's (or start it clean). */
      const mem = {};
      FlightFilters.writeParams(mem);
      legMemory[state.leg] = mem;
    }
    pushNext();
    state.leg = i;
    const l = state.legs[i];
    state.from = l.from; state.to = l.to; state.depart = l.date;
    state.shown = PAGE_SIZE;
    if (typeof FlightFilters !== 'undefined') {
      FlightFilters.clear();
      FlightFilters.sort = FlightFilters.DEFAULT_SORT;
      const mem = legMemory[i] || {};
      FlightFilters.readParams(k => mem[k]);
      state.sort = FlightFilters.sort;
    }
    writeUrl(false);
    renderLegCards();
    const btn = document.querySelector(`[data-fx-leg="${i}"]`);
    if (btn) btn.focus({ preventScroll: true });
    runFlightSearch({ scroll: false });
  }

  /** Remember (or forget) the flight chosen on the leg on screen. Never starts a booking. */
  function togglePick(id) {
    const f = flights.find(x => x.id === id);
    if (!f || !isMulti()) return;
    const cur = state.picks[state.leg];
    if (cur && cur.id === id) delete state.picks[state.leg];
    else state.picks[state.leg] = { id, label: `${f.airline} ${f.flightNumber} · ${f.departure}`,
      /* Keep the whole flight (stamped with this leg's searched date) so the
         trip can be assembled into one draft once every leg is chosen. A pick
         is still not a booking. */
      flight: Object.assign({}, f, { date: (state.legs[state.leg] || {}).date || f.date }) };
    renderLegCards();
    renderFlights();
  }

  /** One baggage / fare / change cell of a leg card's footer. Unknown stays "Not published". */
  function legCell(icon, title, text) {
    return `<div class="jfl-cell">${INFO_ICONS[icon]}<div><b>${esc(title)}</b><span>${esc(text == null ? 'Not published' : text)}</span></div></div>`;
  }

  /** A multi-city result: the reference card — carrier, times, route line, price panel with View
   *  Details, and the baggage / fare type / cancellation footer — built from the flight's own
   *  fields. A field the data lacks reads "Not published"; nothing is filled in. */
  function legCard(f, rank) {
    const stopsLabel = f.nonStop ? 'Non-stop' : `${f.stops} ${Number(f.stops) === 1 ? 'stop' : 'stops'}`;
    const arrival = f.arrival
      ? `<b class="jfl-time">${esc(f.arrival)}</b>`
      : '<b class="jfl-time jfl-time--tba">TBA</b>';
    const price = f.total == null
      ? '<b class="jfl-amt jfl-amt--req">On request</b>'
      : `<b class="jfl-amt">${esc(money(f.total))}</b>
         <span class="jfl-tax">${f.priceBasis === 'party' ? 'total for all travellers, incl. taxes' : 'per traveller, incl. taxes'}</span>`;
    /* THE ONE-WAY PAIR, verbatim: the same ds-btn SELECT (flightCard, above) with the same arrow, and the same View
       Details link beneath it. Here SELECT remembers the flight for the leg on screen (data-fx-pick -> togglePick) and
       never opens a booking - there is no multi-city checkout - so it carries no data-tx-book. Once chosen it reads
       "Selected" with a tick and the card shows its ring; pressing it again un-chooses. */
    const picked = !!(state.picks[state.leg] && state.picks[state.leg].id === f.id);
    const label = `Flight ${state.leg + 1}: ${f.airline} ${f.flightNumber}, ${f.origin.city} to ${f.destination.city}${f.sample ? ' (sample flight — demonstration data)' : ''}`;
    return `<article class="tx-flight jf-leg-card${f.sample ? ' is-sample' : ''}${picked ? ' is-picked' : ''}" data-flight="${esc(f.id)}" aria-label="${esc(label)}">
      ${f.sample ? '<p class="jfl-sample" role="note"><b>Sample flight.</b> <span>Demonstration schedule and fares, not live availability — bookable in demo mode.</span></p>' : ''}
      <div class="jfl-main">
        <div class="jfl-body">
          <div class="jfl-carrier">
            ${airlineLogo(f)}
            <div class="jfl-carrier-txt"><span class="jfl-airline">${esc(f.airline)}</span><span class="jfl-no">${esc(f.flightNumber)}</span></div>
          </div>
          <div class="jfl-route">
            <div class="jfl-end"><b class="jfl-time">${esc(f.departure)}</b><span class="jfl-code">${esc(f.origin.code)}</span>
              <span class="jfl-airport" title="${esc(f.origin.name || f.origin.city)}">${esc(airportShort(f.origin))}</span></div>
            <div class="jfl-mid"><span class="jfl-dur">${esc(f.durationLabel || 'Duration not published')}</span>
              <span class="jfl-line" aria-hidden="true"></span>
              <span class="jfl-stops${f.nonStop ? ' is-direct' : ''}">${esc(stopsLabel)}</span></div>
            <div class="jfl-end jfl-end--to">${arrival}<span class="jfl-code">${esc(f.destination.code)}</span>
              <span class="jfl-airport" title="${esc(f.destination.name || f.destination.city)}">${esc(airportShort(f.destination))}</span></div>
          </div>
        </div>
        <div class="jfl-price">
          ${price}
          <div class="jf-acts">
            <button type="button" class="ds-btn ds-btn--primary ds-btn--sm jf-select${picked ? ' is-on' : ''}" data-fx-pick="${esc(f.id)}" aria-pressed="${picked}">${picked ? 'Selected<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>' : 'Select<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>'}</button>
            <button type="button" class="jf-more" data-tx-details="${esc(f.id)}" aria-expanded="false">View Details</button>
          </div>
        </div>
      </div>
      <div class="jfl-info">
        ${legCell('bag', 'Baggage (per traveller)', bagText(f))}
        ${legCell('tag', 'Fare type', RoundTrip.refundLabel(f.refundable))}
        ${legCell('cal', 'Cancellation & date change', RoundTrip.ruleShort(f.refundable))}
      </div>
    </article>`;
  }

  /* =====================================================================
     THE OFFERS STRIP
     =====================================================================
     Real coupons or nothing. GET /api/customer/coupons is the coupon table,
     date-filtered server-side, and what it returns is what this renders — the
     code and the title, verbatim. An empty table, a failed call or a
     deployment with no backend all leave the strip absent rather than showing
     a discount nobody can claim.

     Fetched once per page load: the coupon table does not change while
     somebody reads a page of flights.
     ===================================================================== */
  let offersLoaded = false;

  async function renderOffers() {
    const host = $('fxOffers');
    if (!host || offersLoaded) return;
    offersLoaded = true;
    if (typeof BookingApi === 'undefined' || !BookingApi.isLive('flight')) return;

    let rows;
    try {
      rows = await BookingApi.coupons('flight');
    } catch {
      return;                       // no strip, rather than a broken one
    }
    if (!Array.isArray(rows) || !rows.length) return;

    host.innerHTML = `<div class="fx-offers">
        <span class="fx-offers-label">Offers</span>
        <div class="fx-offers-track">
          ${rows.map(c => `<article class="fx-offer">
              <b>${esc(c.code)}</b><span>${esc(c.title || '')}</span>
            </article>`).join('')}
        </div>
      </div>`;
  }

  /* =====================================================================
     DIRECT FLIGHTS ONLY
     =====================================================================
     NOT A SECOND FILTER. It drives the sidebar's own "Non-stop" checkbox —
     finds it and clicks it — so the engine's handler runs, the sidebar shows
     the tick, the URL gains f_stops, and "clear all" clears this too. A
     parallel piece of state here would be a second answer to the same
     question, and the two would disagree the first time somebody used the
     sidebar instead.

     Absent when the current results cannot answer it: an all-non-stop list has
     no Stops filter rendered, and a toggle with nothing to toggle is a control
     that does nothing.
     ===================================================================== */
  function stopsBox(value) {
    const panel = $('txFilters');
    return panel ? panel.querySelector(`[data-ff-opt="stops"][value="${value}"]`) : null;
  }

  function renderDirectToggle() {
    const host = $('fxDirect');
    if (!host) return;
    const box = stopsBox('0');
    /* The Stops section is always on screen now (disabled when empty), so the shortcut needs a real
       choice behind it: a Non-stop box that can be ticked AND some result that is not non-stop. */
    const choice = typeof FlightFilters !== 'undefined' && FlightFilters.rows.some(f => (FlightFilters.stopsOf(f) || 0) > 0);
    if (!box || box.disabled || !choice) { host.innerHTML = ''; return; }
    host.innerHTML = `<label class="fx-direct">
        <input type="checkbox" id="fxDirectBox" ${box.checked ? 'checked' : ''}>
        <span>Non-stop only</span>
      </label>`;
  }

  /** Hand the panel the current searchable set and repaint the sort menu.
   *
   *  Both are derived from the SAME rows, which is what keeps a sort mode from
   *  being offered for data the filters have already decided does not exist —
   *  "Lowest layover" over a list of non-stops, for instance. */
  function renderFilters() {
    if (typeof FlightFilters === 'undefined') return;
    FlightFilters.setRows(searchable());
    renderSortOptions();
    /* setRows repaints the sidebar synchronously, so the Non-stop checkbox the
       toggle mirrors exists by the time this runs. Here rather than at the call
       sites because every path that redraws the sidebar has to redraw the
       toggle with it, or the two start disagreeing. */
    renderDirectToggle();
  }

  function renderSortOptions() {
    const sel = $('txSort');
    if (!sel || typeof FlightFilters === 'undefined') return;
    const opts = FlightFilters.availableSorts();
    if (!opts.some(o => o.id === state.sort)) state.sort = FlightFilters.DEFAULT_SORT;
    sel.innerHTML = opts.map(o =>
      `<option value="${esc(o.id)}"${o.id === state.sort ? ' selected' : ''}>${esc(o.label)}</option>`
    ).join('');
    renderSortChips(opts);
  }

  /** The sort, as quick chips above the list — a one-tap mirror of the #txSort
   *  select. They hold NO state of their own: a chip DRIVES the select (sets its
   *  value and fires its change), and the one handler that already sorts and
   *  repaints does the rest, so the chips and the select can never disagree and
   *  no sort algorithm is duplicated. Rendered from the SAME availableSorts()
   *  the select uses, so an option the engine has ruled out for these results
   *  (a "Lowest layover" over a list of non-stops, say) is offered by neither.
   *  Plain <button>s with aria-pressed, like the hotels page's sort chips: each
   *  is natively Tab-focusable and Enter/Space activates it. */
  function renderSortChips(opts) {
    const box = $('txSortChips');
    if (!box || typeof FlightFilters === 'undefined') return;
    const list = opts || FlightFilters.availableSorts();
    box.innerHTML = list.map(o =>
      `<button type="button" class="ds-chip tx-sortchip" data-tx-sort="${esc(o.id)}"
         aria-pressed="${o.id === state.sort}">${esc(o.label)}</button>`).join('');
  }

  /* =====================================================================
     The booking progress, and the Booking Summary rail
     =====================================================================
     This screen is step 2 of the flight journey: the traveller has searched
     and is choosing. Everything from step 3 on happens inside the booking
     flow that Book Now opens, which draws its own rail — so these two are the
     only pieces of that journey this page owns.
     ===================================================================== */
  /* THE STEP LIST AND THE MARKUP ARE booking-steps.js's, for every product.
     This file used to carry its own copy for flights while hotel-results.js
     carried another for hotels — same bar, two implementations, two sets of
     labels. Zero-based index 1 on every results page: Search is behind them,
     choosing is where they are. */
  const RESULTS_STEP = 1;

  /* Was stroke 3 -- the heaviest mark anywhere in the product, next to a nav
     drawn at 1.6. One weight now, like everything else. */
  const tick = (typeof JPIcon !== 'undefined') ? JPIcon.html('check', { size: 'meta' }) : '';

  /** NO PROGRESS BAR WHILE BROWSING.
   *
   *  A results page is not part of the booking: nobody has chosen anything
   *  yet, and "Search → Select Flight → Traveller Details → …" over a list
   *  announces a journey that has not started. The bar belongs from Book Now
   *  onwards, where the booking flow draws its own.
   *
   *  The function stays so every caller does not have to be unpicked, and it
   *  EMPTIES the slot rather than leaving whatever was there — a stale bar
   *  from a previous render would be worse than none. */
  function renderStepper() {
    const host = $('txStepper');
    if (host) host.innerHTML = '';
  }

  /** Which flight the rail is costing.
   *
   *  Set by View Details — opening a flight is the closest thing this screen
   *  has to choosing one, and it is reversible. Book Now leaves the page
   *  entirely, so it is not a selection this rail ever has to show. */
  let railFlightId = null;

  function railFlight() {
    /* searchable(), not the whole schedule: the rail is labelled "Lowest fare
       on this route", and the cheapest departure to somewhere else is not. */
    const shown = searchable().filter(f => f.fare != null);
    if (railFlightId) {
      const hit = shown.find(f => String(f.id) === String(railFlightId));
      if (hit) return { flight: hit, chosen: true };
    }
    /* Nothing chosen yet: the results page shows no auto fare summary. It
       appears only once a flight is selected into the booking flow — opening
       View Details is not a selection. */
    return { flight: null, chosen: false };
  }

  const paxTotal = () => Math.max(1,
    (state.pax.adults || 0) + (state.pax.children || 0) + (state.pax.infants || 0));

  function paxLabel() {
    const p = state.pax;
    const bits = [];
    if (p.adults) bits.push(p.adults + ' Adult' + (p.adults > 1 ? 's' : ''));
    if (p.children) bits.push(p.children + ' Child' + (p.children > 1 ? 'ren' : ''));
    if (p.infants) bits.push(p.infants + ' Infant' + (p.infants > 1 ? 's' : ''));
    return bits.join(', ') || '1 Adult';
  }

  const CABIN_LABEL = {
    economy: 'Economy', premium: 'Premium Economy',
    business: 'Business', first: 'First',
  };

  function renderFlightSummary() {
    const host = $('txSummary');
    if (!host) return;

    /* "Hyderabad (HYD)" — the table's own label, so the rail names the airport
       the same way the card, the picker and the URL do. */
    const place = c => (c && typeof JPAirports !== 'undefined' ? JPAirports.label(c) : (c || ''));
    const from = place(state.from);
    const to = place(state.to);
    const route = state.to
      ? `${esc(from)} <span class="tx-sum-arrow">&#8594;</span> ${esc(to)}`
      : `All departures from ${esc(from || 'Hyderabad')}`;

    const { flight, chosen } = railFlight();
    const pax = paxTotal();

    /* EVERY NUMBER HERE IS THE FLIGHT'S OWN, MULTIPLIED BY THE PARTY.
       travel-data.js seeds `fare` and `taxes` per passenger and `total` as
       their sum; nothing is invented and no discount is implied, because the
       sample data carries none. The booking flow's server quote still has the
       last word — this is the estimate the card in the list is showing. */
    const fareBlock = !flight ? `
      <div class="tx-sum-empty">
        Select a flight to see your fare summary here.
      </div>`
      : `
      <div class="tx-sum-rule"></div>
      <div class="tx-sum-sec">${chosen ? 'Fare Summary' : 'Lowest fare on this route'}</div>
      <div class="tx-sum-line"><span>Base fare${pax > 1 ? ` &times; ${pax}` : ''}</span>
        <b>${esc(money(Number(flight.fare) * pax))}</b></div>
      <div class="tx-sum-line"><span>Taxes &amp; fees</span>
        <b>${esc(money(Number(flight.taxes) * pax))}</b></div>
      <div class="tx-sum-total">
        <span>Total</span><span>${esc(money(Number(flight.total) * pax))}</span>
      </div>
      <p class="tx-sum-note">${chosen
        ? `${esc(flight.airline)} ${esc(flight.flightNumber)} · confirmed at the payment step.`
        : 'Open a flight to price that one instead.'}</p>`;

    host.innerHTML = `
      <div class="tx-summary">
        <div class="tx-sum-head"><h2>Booking Summary</h2></div>
        <div class="tx-sum-body">
          <div class="tx-sum-route">${route}</div>
          <div class="tx-sum-meta">${esc(fmtDate(state.depart) || 'Any date')}${
            state.trip === 'round' && state.ret ? ' &rarr; ' + esc(fmtDate(state.ret)) : ''}</div>
          <div class="tx-sum-meta">${esc(paxLabel())} · ${
            esc(CABIN_LABEL[state.cabin] || 'Economy')}</div>
          ${fareBlock}
        </div>
        <ul class="tx-trust">
          <li>${tick}Secure payment</li>
          <!-- "Best price guarantee" was here; no policy or mechanism in
               this application backs it, so it is not claimed. -->
          <li>${tick}24&times;7 support</li>
        </ul>
      </div>`;
  }

  /* =====================================================================
     ROUND TRIPS - onward and return flights, paired
     =====================================================================
     WHY THIS EXISTS. A round-trip search used to show the onward direction
     only, as ordinary one-way cards: nothing ever fetched the flights BACK, so
     there was nothing to pair. Now both directions are fetched (runFlightSearch)
     and every VALID onward/return pair becomes one row - `isTrip` - that the
     existing filter panel, sort, paging, URL codec and expiry timer treat like
     any other row, because it carries the same fields (airline, stops,
     departure, total...) plus `out` and `ret`, the two real flights.

     THE RULES (pairing, pricing, refundability, baggage text) live in
     round-trip.js, which has no DOM and no search state, so they can be tested
     on their own. This file supplies the state and the clock, and draws. */
  /* A result card of either kind: one flight, or one round trip. */
  const CARD_SEL = '.tx-flight, .jf-trip';

  /** A round trip needs both ends of the route and a return day. Without them
   *  (a bare "Departures from Hyderabad" browse, or a return date not yet
   *  chosen) the page lists single flights exactly as it always did. */
  const isRoundTrip = () => state.trip === 'round' && !!state.to && !!state.ret;

  function arrivalInstant(f, iso) {
    const dep = departureInstant(f, iso);
    return (dep != null && f.durationMinutes != null) ? dep + f.durationMinutes * 60000 : null;
  }

  /** The cabin's price multiplier - the booking data's own table, which the
   *  server's pricing mirrors. */
  function cabinMultiplier() {
    const c = (typeof BookingData !== 'undefined' && BookingData.CABIN_CLASSES || [])
      .find(x => x.id === (state.cabin || 'economy'));
    return (c && c.multiplier) || 1;
  }

  /** This search as a request: the same criteria for BOTH directions, so a
   *  return leg is quoted for the party and cabin the onward leg was. */
  const legQuery = (from, to, date) => TravelData.flightQuery({
    from, to, date, pax: state.pax, cabin: state.cabin,
  });

  function pairTrips(outs, backs) {
    return RoundTrip.pairTrips(outs, backs, {
      from: state.from, to: state.to, day: effectiveDate(), ret: state.ret,
      pax: state.pax, multiplier: cabinMultiplier(),
      departed, departureInstant, arrivalInstant,
    });
  }

  /** The airport as a card line: its name with "International" shortened, as
   *  airlines print it ("Rajiv Gandhi Intl. Airport"), so two lines hold it
   *  without cutting it off. The full name stays in the tooltip. */
  const airportShort = end => String(end.name || end.city || '').replace(/\bInternational\b/g, 'Intl.');

  /** One direction of a trip, inside its card. Everything shown is the flight's
   *  own field; a field the data does not carry (an aircraft type, an arrival
   *  time, a baggage allowance, a refund policy) is left out or marked as not
   *  published rather than filled in. */
  function tripLeg(f, tag, dateIso) {
    const stopsLabel = f.nonStop ? 'Non-stop'
      : esc(f.stops + (Number(f.stops) === 1 ? ' stop' : ' stops'));
    const arrival = f.arrival
      ? `<b class="jft-time">${esc(f.arrival)}</b>`
      : `<b class="jft-time jft-time--tba">TBA</b>`;
    return `<section class="jft-leg" aria-label="${esc(tag)} journey, ${esc(f.origin.city)} to ${esc(f.destination.city)}">
        <div class="jft-leghead">
          <span class="jft-tag">${esc(tag)}</span>
          <b class="jft-rt">${esc(f.origin.code)} <i aria-hidden="true">&rarr;</i> ${esc(f.destination.code)}</b>
          <span class="jft-date">${esc(fmtDate(dateIso))}</span>
        </div>
        <div class="jft-carrier">
          ${airlineLogo(f)}
          <div class="jft-carrier-txt">
            <span class="jft-airline">${esc(f.airline)}</span>
            <span class="jft-no">${esc(f.flightNumber)}${f.aircraft ? ' &middot; ' + esc(f.aircraft) : ''}</span>
          </div>
        </div>
        <div class="jft-route">
          <div class="jft-end">
            <b class="jft-time">${esc(f.departure)}</b>
            <span class="jft-code">${esc(f.origin.code)}</span>
            <span class="jft-city" title="${esc(f.origin.name || f.origin.city)}">${esc(airportShort(f.origin))}</span>
          </div>
          <div class="jft-arc">
            <span class="jft-dur">${esc(f.durationLabel || 'Duration not published')}</span>
            <span class="jft-line" aria-hidden="true"></span>
            <span class="jft-stops${f.nonStop ? ' is-direct' : ''}">${stopsLabel}</span>
          </div>
          <div class="jft-end jft-end--to">
            ${arrival}
            <span class="jft-code">${esc(f.destination.code)}</span>
            <span class="jft-city" title="${esc(f.destination.name || f.destination.city)}">${esc(airportShort(f.destination))}</span>
          </div>
        </div>
      </section>`;
  }

  /** The party line under the price: who the total is for, in the server's own
   *  terms (infants are not charged, so they are named, not counted). */
  function tripPartyLine(price) {
    const infants = Number(state.pax.infants) || 0;
    const who = `${price.paying} traveller${price.paying > 1 ? 's' : ''}`;
    const extra = infants ? ` + ${infants} infant${infants > 1 ? 's' : ''} (no fare)` : '';
    return `${money(price.party)} for ${who}${extra}`;
  }

  /* THE FOOTER: baggage, fare type, and cancellation / date change, in three aligned columns under
     both journeys. Where the two directions agree, one line; where they differ, one line EACH,
     labelled Onward and Return. Every value is the flight's own field, or "Not published". */
  const INFO_ICONS = {
    bag: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="8" width="14" height="12" rx="2"/><path d="M9 8V6a3 3 0 0 1 6 0v2"/></svg>',
    tag: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 12V4h8l10 10-8 8L3 12Z"/><circle cx="7.5" cy="8.5" r="1"/></svg>',
    cal: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/></svg>',
  };

  function infoCell(icon, title, outText, retText, suffix) {
    /* A non-breaking hyphen and non-breaking spaces keep "Non-refundable" and "Cabin 7 kg" whole: a
       narrow column wraps BETWEEN these phrases, never through the middle of one. */
    const val = v => (v == null ? 'Not published' : String(v).replace(/Non-refundable/g, 'Non\u2011refundable'));
    const body = outText === retText
      ? `<span>${esc(val(outText))}${suffix && outText != null ? ` <i>${esc(suffix)}</i>` : ''}</span>`
      : `<span><b>Onward</b> ${esc(val(outText))}</span><span><b>Return</b> ${esc(val(retText))}</span>`;
    return `<div class="jft-info-cell">${INFO_ICONS[icon]}<div><b>${esc(title)}</b>${body}</div></div>`;
  }

  /** "Cabin 7 kg · Check-in 15 kg", or null when the data carries neither. */
  function bagText(f) {
    const parts = [
      f.baggage ? RoundTrip.bagPhrase(f.baggage.cabin, 'cabin') : null,
      f.baggage ? RoundTrip.bagPhrase(f.baggage.checkIn, 'checkIn') : null,
    ].filter(Boolean).map(x => x.replace(/ /g, '\u00a0'));
    return parts.length ? parts.join(' · ') : null;
  }

  function tripFooter(t) {
    return '<div class="jft-info">'
      + infoCell('bag', 'Baggage (per traveller)', bagText(t.out), bagText(t.ret), '(each leg)')
      + infoCell('tag', 'Fare type', RoundTrip.refundLabel(t.out.refundable), RoundTrip.refundLabel(t.ret.refundable))
      + infoCell('cal', 'Cancellation & date change', RoundTrip.ruleShort(t.out.refundable), RoundTrip.ruleShort(t.ret.refundable))
      + '</div>';
  }

  function tripCard(t, rank) {
    const price = t.price;
    let priceHtml;
    if (!price.known) {
      priceHtml = '<b class="jft-amt jft-amt--req">On request</b>';
    } else if (price.basis === 'party') {
      /* A supplier's total already covers everyone in the cabin it quoted. */
      priceHtml = `<b class="jft-amt">${esc(money(price.party))}</b>
         <span class="jft-tax">total for all travellers, incl. taxes</span>`;
    } else {
      const multi = price.paying > 1 || (Number(state.pax.infants) || 0) > 0;
      priceHtml = `<b class="jft-amt">${esc(money(price.perTraveller))}</b>
         <span class="jft-tax">per traveller, incl. taxes</span>
         ${multi ? `<span class="jft-party">${esc(tripPartyLine(price))}</span>` : ''}`;
    }
    const label = `Round trip: ${t.out.airline} ${t.out.flightNumber} out, ${t.ret.airline} ${t.ret.flightNumber} back${t.sample ? ' (sample flight — demonstration data)' : ''}`;
    const badge = rank === 0 && state.sort === 'best' ? '<span class="jft-badge">Recommended</span>' : '';
    return `<article class="jf-trip${t.sample ? ' is-sample' : ''}" data-flight="${esc(t.id)}" aria-label="${esc(label)}">
      ${t.sample ? '<p class="jft-sample" role="note"><b>Sample flight.</b> <span class="jft-sample-note">Demonstration schedule and fares, not live availability — bookable in demo mode.</span></p>' : ''}
      <div class="jft-body">
        <div class="jft-legs">
          ${tripLeg(t.out, 'Onward', t.out.date)}
          ${tripLeg(t.ret, 'Return', t.ret.date)}
        </div>
        ${tripFooter(t)}
      </div>
      <div class="jft-stub">
        <div class="jft-kindrow"><span class="jft-kind">Round trip</span>${badge}</div>
        <div class="jft-price">${priceHtml}</div>
        <button type="button" class="ds-btn ds-btn--primary ds-btn--sm jft-select" data-tx-book-trip="${esc(t.id)}">Select This Trip<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button>
      </div>
    </article>`;
  }

  function renderTripHeading() {
    const line = $('txCount');
    if (!line) return;
    if (isMulti()) {
      const l = state.legs[state.leg];
      line.className = 'tx-count-line tx-trip-head';
      line.style.display = '';
      line.innerHTML = `<b>Flight ${state.leg + 1}: ${esc(cityName(l.from))} to ${esc(cityName(l.to))}</b>
        <span>Choose from available flights for this leg of your journey</span>`;
      return;
    }
    if (isRoundTrip() && flights.length && flights[0].isTrip) {
      line.className = 'tx-count-line tx-trip-head';
      line.style.display = '';
      line.innerHTML = `<b>Round-trip flights</b>
        <span>Choose different airlines for your onward and return journey</span>`;
    } else {
      line.className = 'tx-count-line';
      line.innerHTML = '';
      line.style.display = 'none';
    }
  }

  /* ------------------------------------------------------------------ *
   * Screen-reader announcement of a search OUTCOME.
   *
   * The skeleton already announces the START of a search ("Searching…",
   * role=status). Nothing announced the END: the visible "Showing X of X"
   * count was removed from flights in the UX pass (the slot now carries the
   * round-trip heading instead), and neither results list is itself a live
   * region — so a screen-reader user heard "Searching for flights…" and then
   * silence, with no way to tell whether results arrived or the route came
   * back empty.
   *
   * One shared visually-hidden polite live region fixes both surfaces without
   * touching the visible design. It is created once and reused. Writing ''
   * before the message guarantees an identical consecutive outcome (two
   * searches that each find 12 flights) is still spoken. A short debounce
   * collapses the burst of renders a single search can trigger (seed, then
   * sort/filter/show-more) into one announcement of the final state. */
  let liveRegion = null;
  let liveClearTimer = null;
  let livePostTimer = null;
  function announceResults(message) {
    if (!message) return;
    if (!liveRegion) {
      liveRegion = document.createElement('div');
      liveRegion.className = 'sr-only';
      liveRegion.setAttribute('role', 'status');
      liveRegion.setAttribute('aria-live', 'polite');
      liveRegion.setAttribute('aria-atomic', 'true');
      document.body.appendChild(liveRegion);
    }
    clearTimeout(liveClearTimer);
    clearTimeout(livePostTimer);
    liveClearTimer = setTimeout(() => {
      liveRegion.textContent = '';
      livePostTimer = setTimeout(() => { liveRegion.textContent = message; }, 60);
    }, 150);
  }

  function renderFlights() {
    const list = $('txFlightList');
    if (!list) return;
    const found = sorted(flights.filter(matches));
    const page = found.slice(0, state.shown);

    /* "Showing X of X" line removed per the UX pass — the first result card
       begins directly below the filter/sort area. A round trip uses the slot
       for its own one-line heading instead. */
    renderTripHeading();

    /* TWO DIFFERENT EMPTINESSES, and only one of them is the filters' fault.
       If the search itself returned nothing for this route, blaming "the
       filters currently on" — when none are — sends the traveller to a Clear
       button that can change nothing. Which case it is comes from the same
       two sets the list is built from: `searchable()` (the query alone) and
       `found` (query + filters). Nothing about what is fetched or filtered
       changes. */
    const filtersActive = typeof FlightFilters !== 'undefined'
      && typeof FlightFilters.activeCount === 'function' && FlightFilters.activeCount() > 0;
    const byFilters = searchable().length > 0 && filtersActive;
    const round = isRoundTrip();
    list.innerHTML = page.length
      ? page.map((f, i) => (f.isTrip ? tripCard(f, i) : (isMulti() ? legCard(f, i) : flightCard(f)))).join('')
      : (byFilters
        ? `<div class="tx-empty">
           <b>No flights match those filters</b>
           Every result was ruled out by the filters currently on. Clear them to
           see the full list again, or change the route and dates above.
           <div class="tx-empty-acts">
             <button type="button" class="tx-btn tx-btn-primary" data-tx-clear>Clear filters</button>
             <button type="button" class="tx-btn tx-btn-ghost" data-tx-modify>Modify search</button>
           </div>
         </div>`
        : (round ? `<div class="tx-empty">
           <b>No round-trip combinations available</b>
           There is no valid onward and return pairing for ${esc(state.from)} to
           ${esc(state.to)} and back on these dates: both directions need a flight,
           and a same-day return needs a flight that leaves after the onward one
           lands. Try other dates or another route from the search above.
           <div class="tx-empty-acts">
             <button type="button" class="tx-btn tx-btn-primary" data-tx-modify>Modify search</button>
           </div>
         </div>` : `<div class="tx-empty">
           <b>${isMulti() ? `No sample flights for Flight ${state.leg + 1}` : 'No flights found for this route'}</b>
           ${isMulti()
             ? `There is no sample schedule for ${esc(state.from)} to ${esc(state.to)} on this date. Choose another
                flight above, or change the itinerary from Edit Search.`
             : `There are no departures listed for ${esc(state.from || 'this origin')} to
                ${esc(state.to || 'this destination')} right now. Try another destination
                or date from the search above.`}
           <div class="tx-empty-acts">
             <button type="button" class="tx-btn tx-btn-primary" data-tx-modify>Modify search</button>
           </div>
         </div>`));

    /* Written on every render, so a filter, a sort and a "show more" all leave
       a URL that reproduces exactly what is on screen. */
    writeUrl();

    /* Announce the outcome to assistive tech (the visible count stays hidden).
       Round trips are paired onward/return options, so they are counted as such. */
    announceResults(found.length
      ? `${found.length} ${round ? 'round-trip option' : 'flight'}${found.length === 1 ? '' : 's'} found${page.length < found.length ? `, showing ${page.length}` : ''}`
      : (byFilters ? 'No flights match those filters'
         : (round ? 'No round-trip combinations available' : 'No flights found for this route')));

    armIcons(list);

    /* The rail is re-costed with the list, because filtering and sorting
       change which fare is the cheapest one on screen. The stepper does not
       change, but painting it here means it cannot be forgotten on a path that
       renders the list without going through init(). */
    renderStepper();
    renderFlightSummary();

    updateMoreButton();

    /* A flight on screen now may depart while the page simply sits open. Arm a
       single timer for the next such moment so it vanishes on its own — no
       poll, no full re-render. Re-armed on every render, so a search, a filter
       or a sort always schedules against the set actually showing. */
    armDepartureExpiry();
  }

  /** The "Show N more" control, recomputed from what MATCHES versus what is on
   *  screen. Factored out of renderFlights so the live-expiry path can keep it
   *  honest after it has surgically removed a card, without re-rendering the
   *  cards that remain (which would drop their open details and scroll). */
  function updateMoreButton() {
    const more = $('txMore');
    if (!more) return;
    const list = $('txFlightList');
    const visible = list ? list.querySelectorAll(CARD_SEL).length : 0;
    const rest = flights.filter(matches).length - visible;
    more.style.display = rest > 0 ? '' : 'none';
    more.textContent = rest > 0 ? `Show ${Math.min(rest, PAGE_SIZE)} more` : '';
  }

  /* =====================================================================
     LIVE DEPARTURE EXPIRY
     =====================================================================
     The completed-departure filter (departed()) runs on every render, so a
     search, a date change, a filter or a sort already drops flights that have
     gone. This covers the one case those do not: the page is left open and the
     clock simply crosses a departure time with no interaction at all.

     WHY A TIMER AND NOT A RE-RENDER. renderFlights() rebuilds the whole list
     with `list.innerHTML = ...`, which would destroy an open "View Details"
     panel, the scroll position and any in-card state every time it fired. So
     this does NOT re-run that path. It schedules ONE timer for the next
     departure instant on the board and, when that moment arrives, removes only
     the card(s) that have now departed — reusing departed(), the same predicate
     the filter uses. Everything else (surviving cards, their open panels, the
     filters, the sort, the selection, the scroll) is left exactly as it was.

     Not a poll: one timer, pinned to a real departure, re-armed only when the
     visible set changes or a boundary passes. Only today's board can expire
     within a session — a future-dated search never arms, because its departures
     are a different, later day. */
  let expiryTimer = null;

  /** Remove the cards whose flight has now departed, in place. Returns whether
   *  anything was removed. Open panels on surviving cards are untouched because
   *  each panel is a child of its own card (see the details handler), so only a
   *  departed card's own panel goes with it. */
  function expireDepartedCards() {
    const list = $('txFlightList');
    if (!list) return false;
    const cards = [...list.querySelectorAll(CARD_SEL)];
    if (!cards.length) return false;
    let removed = 0;
    cards.forEach(card => {
      const f = flights.find(x => x.id === card.dataset.flight);
      if (f && departed(f)) { card.remove(); removed++; }
    });
    if (!removed) return false;

    const remaining = list.querySelectorAll(CARD_SEL).length;
    if (remaining === 0) {
      /* An empty list has no open panel or scroll-within to preserve, so it is
         safe to run the normal path — which also pulls up the next page of
         still-valid results, or shows the proper empty state. */
      renderFlights();
    } else {
      updateMoreButton();
      /* The rail cost can only have gone up (the cheapest on screen may be the
         one that left); re-cost from the survivors without touching them. */
      renderStepper();
      renderFlightSummary();
    }
    return true;
  }

  /** Arm one timer for the soonest still-future departure on screen. Cleared
   *  and re-armed on every render. No-ops for a future-dated board (nothing on
   *  it can depart while that future day is the one selected) and when nothing
   *  on screen is still ahead of the clock. */
  function armDepartureExpiry() {
    if (expiryTimer) { clearTimeout(expiryTimer); expiryTimer = null; }
    if (effectiveDate() !== fxToday()) return;   // only today's board expires live
    const list = $('txFlightList');
    if (!list) return;
    const now = Date.now();
    let soonest = null;
    list.querySelectorAll(CARD_SEL).forEach(card => {
      const inst = departureInstant(flights.find(x => x.id === card.dataset.flight));
      if (inst != null && inst > now && (soonest == null || inst < soonest)) soonest = inst;
    });
    if (soonest == null) return;
    /* A quarter-second past the boundary, so the moment the timer runs the
       `<= now` test has actually crossed it. The delay is the real distance to
       the next departure, not an arbitrary interval. */
    expiryTimer = setTimeout(onDepartureBoundary, (soonest - now) + 250);
  }

  function onDepartureBoundary() {
    expiryTimer = null;
    expireDepartedCards();   // drop whatever just departed
    armDepartureExpiry();    // and arm for the next one
  }

  /* ---------------------------------------------------------------------
     Hotels / cruises / packages
     --------------------------------------------------------------------- */
  /** Hotels matching the destination the traveller searched for.
   *
   *  Matched against `location` ("Banjara Hills, Hyderabad") as a substring,
   *  which is as much as the sample data supports — there is no city field to
   *  match exactly and inventing one here would be guessing. Phase 4's
   *  destination search is where this becomes a real lookup over cities,
   *  areas and landmarks.
   *
   *  An unmatched destination returns nothing rather than everything: showing
   *  Hyderabad hotels to somebody who asked for Goa is worse than saying we
   *  have none, because they would have to notice for themselves. */
  function hotelsMatching(rows, dest) {
    if (!dest) return rows;
    const needle = dest.trim().toLowerCase();
    if (!needle) return rows;
    return rows.filter(h => String(h.location || '').toLowerCase().includes(needle)
                         || String(h.name || '').toLowerCase().includes(needle));
  }

  /** Destination and nightly rate together — the two things the panel filters
   *  on. Kept beside hotelsMatching so "what a hotel search means" is one
   *  place rather than spread between here and the panel. */
  function hotelsFiltered(rows) {
    let out = hotelsMatching(rows, state.dest);
    if (state.priceRange && state.priceRange !== 'any' && typeof HotelSearch !== 'undefined') {
      out = out.filter(h => HotelSearch.inPriceBand(h.pricePerNight, state.priceRange));
    }
    return out;
  }

  /* ---------------------------------------------------------------------
     The sticky search summary

     WHY A SEPARATE BAR AND NOT THE PANEL PINNED. The search panel is a full
     form — destination, two calendars, a rooms-and-guests popover, a submit —
     and pinning it would hold about 180px of the viewport open on every scroll,
     on the page whose whole job is a long list. So the panel stays where it is
     and this appears once it has scrolled away: the criteria as one line, plus
     the way back to the form that owns them. Edit scrolls to the panel rather
     than duplicating its controls, which is what stops there being two places
     to type a destination and two answers to what was searched.
     --------------------------------------------------------------------- */
  function hotelSummaryBits() {
    const nights = (typeof SearchWidgets !== 'undefined')
      ? SearchWidgets.nightsBetween(state.checkIn, state.checkOut) : 0;
    const bits = [];
    if (state.dest) bits.push(state.dest);
    if (state.checkIn && state.checkOut) {
      bits.push(`${fmtDate(state.checkIn)} – ${fmtDate(state.checkOut)}`);
      if (nights) bits.push(`${nights} ${nights === 1 ? 'night' : 'nights'}`);
    }
    const rooms = Number(state.rooms) || 1;
    const guests = Number(state.guests) || 1;
    bits.push(`${rooms} ${rooms === 1 ? 'room' : 'rooms'}`);
    bits.push(`${guests} ${guests === 1 ? 'guest' : 'guests'}`);
    return bits;
  }

  /* The bar has two faces: the criteria as a line, and the same criteria as a
     small form. Editing happens HERE rather than by sending the traveller back
     up the page, because the results are what they are looking at and a search
     that scrolls them away from it to change one date is a search that loses
     their place. The full panel above stays the canonical form; this writes
     into the same `state` and re-runs the same render, so the two can never
     disagree about what was searched. */
  const todayIso = () => new Date().toISOString().slice(0, 10);

  function renderHotelSummary(editing) {
    const bar = $('txSummaryBar');
    if (!bar) return;
    bar.innerHTML = editing ? summaryFormHtml() : `
      <div class="tx-summary-in">
        <p class="tx-summary-text">${hotelSummaryBits().map(b => `<span>${esc(b)}</span>`).join('')}</p>
        <button type="button" class="tx-btn tx-btn-primary tx-summary-edit" data-tx-edit-search>
          Edit search
        </button>
      </div>`;
    if (editing) {
      const first = bar.querySelector('#txSumDest');
      if (first) { first.focus(); first.select(); }
    }
  }

  function summaryFormHtml() {
    const rooms = Number(state.rooms) || 1;
    const guests = Number(state.guests) || 2;
    /* The destinations the catalogue actually has, so the list cannot offer a
       city with nothing in it. */
    const places = [...new Set((allHotels || []).map(h => {
      const p = String(h.location || '').split(',').map(s => s.trim()).filter(Boolean);
      return p[p.length - 1];
    }).filter(Boolean))];

    return `<form class="tx-summary-in is-editing" id="txSummaryForm">
      <div class="tx-sum-field">
        <label for="txSumDest">Destination</label>
        <input id="txSumDest" name="dest" type="text" list="txSumPlaces" autocomplete="off"
               placeholder="City, area or hotel" value="${esc(state.dest || '')}">
        <datalist id="txSumPlaces">${places.map(p => `<option value="${esc(p)}"></option>`).join('')}</datalist>
      </div>
      <div class="tx-sum-field">
        <label for="txSumIn">Check-in</label>
        <input id="txSumIn" name="checkIn" type="date" min="${esc(todayIso())}"
               value="${esc(state.checkIn || '')}">
      </div>
      <div class="tx-sum-field">
        <label for="txSumOut">Check-out</label>
        <input id="txSumOut" name="checkOut" type="date" min="${esc(state.checkIn || todayIso())}"
               value="${esc(state.checkOut || '')}">
      </div>
      <div class="tx-sum-field is-narrow">
        <label for="txSumRooms">Rooms</label>
        <input id="txSumRooms" name="rooms" type="number" min="1" max="8" value="${rooms}">
      </div>
      <div class="tx-sum-field is-narrow">
        <label for="txSumGuests">Guests</label>
        <input id="txSumGuests" name="guests" type="number" min="1" max="32" value="${guests}">
      </div>
      <div class="tx-sum-actions">
        <button type="submit" class="tx-btn tx-btn-primary">Search</button>
        <button type="button" class="tx-btn tx-btn-ghost" data-tx-cancel-edit>Cancel</button>
      </div>
      <p class="tx-sum-error" id="txSumError" role="alert" hidden></p>
    </form>`;
  }

  /** Apply the inline form. Returns false (and says why) rather than running a
   *  search that cannot mean anything. */
  function applySummaryEdit(form) {
    const err = $('txSumError');
    const say = msg => {
      if (!err) return false;
      err.textContent = msg; err.hidden = false;
      return false;
    };
    if (err) err.hidden = true;

    const dest = form.dest.value.trim();
    const ci = form.checkIn.value;
    const co = form.checkOut.value;
    if (ci && co && co <= ci) return say('Check-out must be after check-in.');
    if (ci && ci < todayIso()) return say('Check-in cannot be in the past.');

    const rooms = Math.max(1, Math.min(8, Number(form.rooms.value) || 1));
    const guests = Math.max(1, Math.min(32, Number(form.guests.value) || 1));
    if (guests < rooms) return say('There must be at least one guest per room.');

    state.dest = dest;
    state.checkIn = ci;
    state.checkOut = co;
    state.rooms = rooms;
    state.guests = guests;
    /* A new search is a new result set — the same rule the panel above
       follows, for the same reason. */
    if (typeof HotelFilters !== 'undefined') HotelFilters.clear();
    state.hotelShown = PAGE_SIZE;
    state.openHotel = null;

    /* Keep the canonical panel in step, so opening it shows what was just
       searched rather than the values from before the edit. */
    if (typeof HotelSearch !== 'undefined' && HotelSearch.mount) HotelSearch.mount();

    renderHotelFilters();
    renderHotels(allHotels);
    renderHotelSummary(false);
    const head = $('txHotelsHead');
    if (head && typeof showToast === 'function') {
      showToast(state.dest ? `Showing stays in ${state.dest}` : 'Showing all stays', 'success');
    }
    return true;
  }

  /** Show the bar only once the panel it summarises is off screen. An
   *  IntersectionObserver rather than a scroll handler: no work per frame, and
   *  it is correct on a page whose height changes as filters run. */
  function watchHotelSummary() {
    const panel = $('txSearchPanel');
    const bar = $('txSummaryBar');
    if (!panel || !bar || typeof IntersectionObserver === 'undefined') return;
    new IntersectionObserver(([entry]) => {
      bar.classList.toggle('is-shown', !entry.isIntersecting);
      /* Hidden from assistive tech as well as from view — a duplicate summary
         in the tab order is noise while the real form is still on screen. */
      bar.setAttribute('aria-hidden', String(entry.isIntersecting));
    }, { rootMargin: '-80px 0px 0px 0px', threshold: 0 }).observe(panel);
  }

  /** Feed the panel the searchable set and repaint the sort menu. Both come
   *  from the SAME rows, so a sort whose field nothing carries is never
   *  offered — the same arrangement the flights page uses. */
  function renderHotelFilters() {
    if (typeof HotelFilters === 'undefined') return;
    HotelFilters.setRows(hotelsFiltered(allHotels));
    renderHotelSortOptions();
  }

  function renderHotelSortOptions() {
    const sel = $('txSort');
    if (!sel || typeof HotelFilters === 'undefined') return;
    const opts = HotelFilters.availableSorts();
    if (!opts.some(o => o.id === state.hotelSort)) state.hotelSort = HotelFilters.DEFAULT_SORT;
    sel.innerHTML = opts.map(o =>
      `<option value="${esc(o.id)}"${o.id === state.hotelSort ? ' selected' : ''}>${esc(o.label)}</option>`
    ).join('');
  }

  /** The heart on a card. Rendered only where the module is loaded, so a page
   *  that does not carry wishlist.js simply has no button rather than a
   *  broken one. */
  function wishlistButton(h) {
    return (typeof Wishlist !== 'undefined') ? Wishlist.button('hotel', h.id, h.name) : '';
  }

  /** A discount, only if the API sends something to discount FROM. No field
   *  does today, so the badge never renders — and will, unchanged, the moment
   *  an original price appears on the row. */
  function hotelDiscount(h) {
    const was = Number(h.originalPrice != null ? h.originalPrice : h.strikePrice);
    const now = Number(h.pricePerNight);
    if (!Number.isFinite(was) || !Number.isFinite(now) || was <= now) return null;
    return { pct: Math.round((was - now) / was * 100), was };
  }

  /* THE CARD'S HIERARCHY, in the order the eye should take it: the
     photograph, then the name, then how good it is (stars + score), then where
     it is, then what it costs. Amenities are capped at four because a card is
     a summary — the rest are one click away in the expanded panel, and a chip
     list that wraps to four rows buries the price under it. */
  const CARD_AMENITIES = 4;

  function hotelCard(h) {
    /* Distance is optional on the API row, so the badge is too — an empty
       "km from airport" is worse than no badge. */
    const badge = h.distanceKm != null
      ? `<span class="tx-badge">${esc(h.distanceKm)} km from airport</span>` : '';

    /* Guest rating as a scored block rather than a sentence: it is the number
       people compare properties on, so it gets its own weight. The review
       COUNT beside it is what makes a score trustworthy, so it renders the
       moment the API sends one — and stays absent until then, because "4.6"
       from three guests and from three thousand are not the same claim. */
    const rating = h.guestRating != null ? `
      <span class="tx-score" title="Guest rating">
        <b>${esc(h.guestRating.toFixed(1))}</b>
        <span>${esc(scoreWord(h.guestRating))}${h.reviewCount != null
          ? ` · ${esc(Number(h.reviewCount).toLocaleString('en-IN'))} reviews` : ''}</span>
      </span>` : '';

    const disc = hotelDiscount(h);
    const price = h.pricePerNight != null ? `
      <div class="tx-price">
        ${disc ? `<s class="tx-was">${esc(money(disc.was))}</s>` : ''}
        <b>${esc(money(h.pricePerNight))}</b>
        <span>per night</span>
        <i>+ taxes &amp; fees</i>
      </div>`
      : `<div class="tx-price"><b>Rate on request</b></div>`;

    /* Classified by the same reader the filter uses, so the badge and the
       filter can never disagree about what the policy says. */
    const cancelKey = typeof HotelFilters !== 'undefined' ? HotelFilters.cancellationOf(h) : null;
    const cancelBadge = cancelKey && cancelKey !== 'non-refundable'
      ? `<span class="tx-chip is-good">${esc(HotelFilters.cancellationLabel(cancelKey))}</span>` : '';
    /* Breakfast is the one amenity people filter a whole search on, so it gets
       a badge of its own rather than sitting anonymously in the chip list. */
    const meals = (h.amenities || []).find(a => /breakfast/i.test(a));
    const mealBadge = meals ? `<span class="tx-chip is-good">${esc(meals)}</span>` : '';

    const shown = (h.amenities || []).filter(a => a !== meals).slice(0, CARD_AMENITIES);
    const restCount = Math.max(0, (h.amenities || []).length - shown.length - (meals ? 1 : 0));

    return `<article class="tx-card" data-hotel-card="${esc(h.id)}">
      <div class="tx-media">
        ${hotelImage(h)}
        ${badge}
        ${disc ? `<span class="tx-deal">${disc.pct}% off</span>` : ''}
        ${wishlistButton(h)}
      </div>
      <div class="tx-body">
        <h3 class="tx-title">${esc(h.name)}</h3>
        <div class="tx-rate-row">${starRow(h.stars)}${rating}</div>
        <p class="tx-sub">${esc(h.location)}</p>
        <div class="tx-chips">
          ${cancelBadge}${mealBadge}
          ${shown.map(a => `<span class="tx-chip">${esc(a)}</span>`).join('')}
          ${restCount ? `<span class="tx-chip is-more">+${restCount} more</span>` : ''}
        </div>
        <div class="tx-foot">
          ${price}
          <div class="tx-card-actions">
            <button type="button" class="tx-btn tx-btn-ghost"
                    data-tx-hotel-details="${esc(h.id)}" aria-expanded="false">View Details</button>
            <button type="button" class="tx-btn tx-btn-primary"
                    data-tx-buy="hotel" data-tx-id="${esc(h.id)}">Book Now</button>
          </div>
        </div>
      </div>
    </article>`;
  }

  /** The word next to the score. Same thresholds the Guest rating filter bands
   *  use, read from that one list so the card and the filter cannot disagree. */
  function scoreWord(r) {
    if (typeof HotelFilters === 'undefined' || !HotelFilters.RATING_BANDS) return '';
    const band = HotelFilters.RATING_BANDS.find(b => r >= b.min);
    return band ? band.label : '';
  }

  function renderHotels(all) {
    /* The Hotels page carries the three-column Results screen, which
       hotel-results.js owns end to end — filters, cards, summary and the
       sticky bar. When that shell is on the page this file renders nothing
       for hotels and simply hands over the rows and the shared criteria.

       Guarded on the module AND the shell so every other page that shows a
       hotel grid — and cruises and packages, which share this renderer — is
       completely unaffected. */
    if (typeof HotelResults !== 'undefined' && HotelResults.owns()) {
      allHotels = all;
      catalogue.hotel = all;
      /* This file paints a skeleton into the grid before the fetch resolves.
         Handing over without clearing it leaves that skeleton stranded above
         the real results forever. */
      const grid = $('txHotelGrid');
      if (grid) grid.innerHTML = '';
      HotelResults.render(all, state);
      return;
    }

    const el = $('txHotelGrid');
    if (!el) return;
    allHotels = all;
    const dest = state.dest || '';

    const head = $('txHotelsHead');
    if (head) head.textContent = dest ? `Stays in ${dest}` : 'Hotels near the airport';

    /* Two stages, and the difference matters for the copy below. `searched` is
       what the destination and price band left; `found` is what the sidebar
       then allowed. An empty `searched` means the search found nothing; an
       empty `found` means the filters did, and those need different buttons. */
    const searched = hotelsFiltered(all);
    const found = (typeof HotelFilters !== 'undefined')
      ? HotelFilters.apply(searched)
      : searched;
    const page = found.slice(0, state.hotelShown);

    const line = $('txCount');
    if (line) {
      line.innerHTML = found.length
        ? `Showing <b>${page.length}</b> of <b>${found.length}</b> ${found.length === 1 ? 'stay' : 'stays'}`
        : '';
    }

    /* The visible count is sighted-only; mirror the outcome to assistive tech. */
    announceResults(found.length
      ? `${found.length} ${found.length === 1 ? 'stay' : 'stays'} found${page.length < found.length ? `, showing ${page.length}` : ''}`
      : (searched.length ? 'No stays match those filters' : 'No stays found for this search'));

    /* Only the rendered page is handed to the booking layer, matching what a
       Select Room click can actually reach. */
    catalogue.hotel = page;

    if (!page.length) {
      el.innerHTML = searched.length ? emptyByFilters() : emptyBySearch(dest);
      wireHotelEmptyState(all);
      return;
    }

    el.innerHTML = page.map(hotelCard).join('');
    armIcons(el);
    /* The cards were just replaced, so the hearts are freshly rendered from
       whatever Wishlist knew at build time; repaint in case the saved set
       arrived after the first render. */
    if (typeof Wishlist !== 'undefined') Wishlist.refresh();
    restoreOpenHotel();
    paintSheetDone();

    const more = $('txHotelMore');
    if (more) {
      const rest = found.length - page.length;
      more.style.display = rest > 0 ? '' : 'none';
      more.textContent = rest > 0 ? `Show ${Math.min(rest, PAGE_SIZE)} more` : '';
    }
    writeUrl();
  }

  /** The filters emptied it — the search itself found properties. */
  function emptyByFilters() {
    return `<div class="tx-empty">
      <b>No stays match those filters</b>
      Every property the search found was ruled out by the filters currently on.
      Clear them to see the full list again.
      <div class="tx-empty-acts">
        <button type="button" class="tx-btn tx-btn-primary" data-tx-hotel-clear>Clear filters</button>
      </div>
    </div>`;
  }

  /** The search itself found nothing, so clearing filters would not help. */
  function emptyBySearch(dest) {
    const because = dest ? `in ${esc(dest)}` : 'in that price range';
    return `<div class="tx-empty">
      <b>No stays ${because}</b>
      Try another destination or a wider price range, or browse everything we do have.
      <div class="tx-empty-acts">
        <button type="button" class="tx-btn tx-btn-primary" id="txShowAllHotels">Show all hotels</button>
      </div>
    </div>`;
  }

  function wireHotelEmptyState(all) {
    const clear = $('txHotelGrid').querySelector('[data-tx-hotel-clear]');
    if (clear) clear.addEventListener('click', () => {
      if (typeof HotelFilters !== 'undefined') HotelFilters.clear();
      state.hotelShown = PAGE_SIZE;
      renderHotelFilters();
      renderHotels(all);
    });
    const showAll = $('txShowAllHotels');
    if (showAll) showAll.addEventListener('click', () => {
      state.dest = '';
      state.priceRange = 'any';
      state.seededFromUrl = false;
      if (typeof HotelFilters !== 'undefined') HotelFilters.clear();
      state.hotelShown = PAGE_SIZE;
      if (typeof HotelSearch !== 'undefined') HotelSearch.mount();
      renderHotelFilters();
      renderHotels(all);
    });
  }

  /* ---------------------------------------------------------------------
     Hotel Details — an inline expansion, the same pattern flightCard's
     "View Details" already uses (detailsHtml/data-tx-details), rather than a
     second page: images, description, amenities, policies and every room
     option (price, meal plan, cancellation policy) with its own Select Room.
     --------------------------------------------------------------------- */
  const hotelDetailCache = new Map();

  async function hotelDetail(id) {
    if (hotelDetailCache.has(id)) return hotelDetailCache.get(id);
    const p = (typeof BookingApi !== 'undefined')
      ? BookingApi.getHotelDetail(id)
      : Promise.reject(new Error('offline'));
    hotelDetailCache.set(id, p);
    try { return await p; } catch (err) { hotelDetailCache.delete(id); throw err; }
  }

  /* The panel's markup moved to hotel-details.js, which renders each section
     only when the payload can fill it — gallery, rooms, about, amenities,
     policies, charges, nearby and map — rather than the fixed four this used
     to print whether or not there was anything in them. */
  function hotelDetailsHtml(h, detail) {
    if (typeof HotelDetails === 'undefined') return '';
    const body = HotelDetails.html(h, detail);
    return body ? `<div class="tx-hotel-details">${body}</div>` : '';
  }

  /** Expand one card. Its own function because the click handler and the
   *  restore-from-URL path both need it, and because a details fetch can fail
   *  on its own — separately from the catalogue that is already on screen. */
  function openHotelDetails(card, btn, h) {
    btn.textContent = 'Loading…';
    btn.setAttribute('aria-busy', 'true');
    hotelDetail(h.id).then(detail => {
      const html = hotelDetailsHtml(h, detail);
      btn.removeAttribute('aria-busy');
      if (!html) {
        /* Nothing the payload could fill. Saying so beats opening an empty
           drawer and leaving the traveller to wonder what they missed. */
        btn.textContent = 'No further details';
        btn.disabled = true;
        return;
      }
      btn.textContent = 'Hide Details';
      btn.setAttribute('aria-expanded', 'true');
      card.querySelector('.tx-body').insertAdjacentHTML('beforeend', html);
      if (typeof HotelDetails !== 'undefined') HotelDetails.mount(card);
      armIcons(card);
      state.openHotel = h.id;
      writeUrl(true);
    }).catch(err => {
      btn.removeAttribute('aria-busy');
      btn.textContent = 'View Details';
      /* The list is fine; only this panel failed. A toast says so without
         replacing results the traveller can still use. */
      if (typeof showToast === 'function') {
        showToast('We could not load those details just now. Please try again.', 'error');
      }
      console.error('[explore] hotel details failed', h.id, err);
    });
  }

  /** Re-open whatever the URL says was open, once the grid exists. */
  function restoreOpenHotel() {
    if (!state.openHotel) return;
    const card = document.querySelector(`[data-hotel-card="${CSS.escape(state.openHotel)}"]`);
    if (!card) return;
    const btn = card.querySelector('[data-tx-hotel-details]');
    const h = (catalogue.hotel || []).find(x => x.id === state.openHotel);
    if (btn && h && !card.querySelector('.tx-hotel-details')) openHotelDetails(card, btn, h);
  }

  /* THE CRUISE'S OWN ITINERARY, DRAWN. The rows carry no photograph, and a
     stock picture of "a ship" or of one port would be the card claiming
     something the data does not say. What the row DOES carry is its route —
     "Dubai · Abu Dhabi · Doha" — so the card draws exactly that: one node per
     port in the order sailed, joined by an arc, on the night. The port names
     are the row's own strings; nothing is looked up or invented. */
  function cruiseRoute(c) {
    const ports = String(c.route || '').split(/\s*[·•,→]\s*/).map(x => x.trim()).filter(Boolean).slice(0, 5);
    if (ports.length < 2) return sceneSvg('cruise', c.name);
    const W = 320, H = 190, pad = 36, n = ports.length;
    const pts = ports.map((p, i) => {
      const x = pad + (W - 2 * pad) * (n === 1 ? .5 : i / (n - 1));
      const y = 118 - Math.sin(Math.PI * (n === 1 ? .5 : i / (n - 1))) * 46 + (i % 2 ? 10 : -4);
      return [x, y];
    });
    let d = `M${pts[0][0]} ${pts[0][1]}`;
    for (let i = 1; i < n; i++) {
      const [x0, y0] = pts[i - 1], [x1, y1] = pts[i];
      d += ` Q ${(x0 + x1) / 2} ${Math.min(y0, y1) - 28} ${x1} ${y1}`;
    }
    const nodes = pts.map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="${i === 0 || i === n - 1 ? 5 : 3.5}" class="${i === 0 || i === n - 1 ? 'end' : ''}"/>`
      + `<text x="${x}" y="${y + 22}" text-anchor="middle">${esc(ports[i])}</text>`).join('');
    return `<svg class="tx-route-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Route: ${esc(ports.join(', '))}">
      <path class="ghost" d="${d}"/><path class="line" d="${d}" pathLength="1"/>${nodes}</svg>`;
  }

  function renderCruises(rows) {
    const el = $('txCruiseGrid');
    if (!el) return;
    catalogue.cruise = rows;
    el.innerHTML = rows.map(c => `<article class="tx-card tx-cruise">
      <div class="tx-media tx-cruise-map">${cruiseRoute(c)}
        <span class="tx-badge">${esc(c.nights)} nights</span>
      </div>
      <div class="tx-body">
        <h3 class="tx-title">${esc(c.name)}</h3>
        <p class="tx-sub">${esc(c.route)} · ${esc(c.nights)} nights</p>
        <div class="tx-foot">
          <div class="tx-price"><span>from</span><b>${esc(money(c.priceFrom))}</b><i> per person</i></div>
          <div class="tx-card-actions">
            <button type="button" class="tx-btn tx-btn-ghost" data-tx-detail="cruise" data-tx-id="${esc(c.id)}">View Details</button>
            <button type="button" class="tx-btn tx-btn-primary" data-tx-buy="cruise" data-tx-id="${esc(c.id)}">Book Now</button>
          </div>
        </div>
      </div>
    </article>`).join('');
    armIcons(el);
  }

  /* ---------------------------------------------------------------------
     WHICH SHELF THIS PAGE SELLS.

     packages.html and gaming-packages.html are the SAME page with a different
     category: same search strip, same grid, same booking flow, same table
     behind it (customer_packages, migration 0069). What differs is one query
     parameter and the words around it, so that is all the pages carry — a
     second copy of this machinery under a different name is how the two would
     drift, and the file header's whole argument is about not doing that.

     The default is 'holiday' rather than "no filter". A page that forgot to
     declare its shelf should show the catalogue it has always shown, not every
     shelf at once — that is how gaming trips would appear on the holiday page
     the moment the first one is added.
     --------------------------------------------------------------------- */
  const pkgCategory = () => document.body.dataset.spCategory || 'holiday';

  /** What to call these in a heading, an empty state and a count. */
  const pkgNoun = () => document.body.dataset.spNoun || 'packages';

  function renderPackages(all) {
    const el = $('txPackageGrid');
    if (!el) return;
    allPackages = all;
    const live = typeof PackageSearch !== 'undefined';
    const rows = live ? all.filter(p => PackageSearch.matches(p)) : all;

    const head = $('txPkgHead');
    if (head) {
      /* The unfiltered heading belongs to the PAGE — "Curated tour packages"
         is wrong above a gaming shelf — and the filtered one is built from the
         same noun so the two cannot describe different products. */
      const noun = pkgNoun();
      head.textContent = state.pkgDest
        ? `${noun.charAt(0).toUpperCase()}${noun.slice(1)} — ${state.pkgDest}`
        : (document.body.dataset.spHeading || 'Curated tour packages');
    }

    /* AN EMPTY SHELF IS NOT A TOO-NARROW SEARCH, and telling somebody to try
       a different month when there is nothing on sale at all would send them
       round a loop that cannot end. This is the state a new category is in
       before its first trip is added (see migration 0069, which deliberately
       seeds none): say so, and offer the one thing that does work. */
    if (!all.length) {
      catalogue.package = [];
      el.innerHTML = `<div class="tx-empty">
        <b>Our ${esc(pkgNoun())} are not bookable online yet</b>
        Tell us where and when, and we will put an itinerary and a price
        together for you.
        <div class="tx-empty-acts">
          <a class="tx-btn tx-btn-primary" href="/#contact">Enquire about a trip</a>
        </div>
      </div>`;
      return;
    }

    if (!rows.length) {
      catalogue.package = [];
      /* Name the filter that emptied it. With one shared departure calendar
         a month with no Saturdays in it is the usual culprit, and "no
         results" would leave that a mystery. */
      const bits = [];
      if (state.pkgDest) bits.push(`to ${esc(state.pkgDest)}`);
      if (state.pkgMonth && state.pkgMonth !== 'any' && live) {
        bits.push(`departing in ${esc(PackageSearch.monthLabel(state.pkgMonth))}`);
      }
      if (state.pkgBudget && state.pkgBudget !== 'any') bits.push('in that budget');
      if (state.pkgDuration && state.pkgDuration !== 'any') bits.push('of that length');
      el.innerHTML = `<div class="tx-empty">
        <b>No packages ${bits.length ? bits.join(', ') : 'match that'}</b>
        Try a different month, a wider budget or another destination.
        <div class="tx-empty-acts">
          <button type="button" class="tx-btn tx-btn-primary" id="txShowAllPkgs">Show all packages</button>
        </div>
      </div>`;
      const btn = $('txShowAllPkgs');
      if (btn) btn.addEventListener('click', () => {
        state.pkgDest = '';
        state.pkgMonth = 'any';
        state.pkgBudget = 'any';
        state.pkgDuration = 'any';
        if (live) PackageSearch.mount();
        renderPackages(all);
      });
      return;
    }

    catalogue.package = rows;
    el.innerHTML = rows.map(p => `<article class="tx-card">
      <div class="tx-media">${sceneSvg('package', p.name)}
        <span class="tx-badge">${esc(p.days)} days</span>
      </div>
      <div class="tx-body">
        <h3 class="tx-title">${esc(p.name)}</h3>
        <p class="tx-sub">${esc(p.blurb)}</p>
        <div class="tx-foot">
          <div class="tx-price"><span>from</span><b>${esc(money(p.priceFrom))}</b><i> per person</i></div>
          <button type="button" class="tx-btn tx-btn-primary" data-tx-buy="package" data-tx-id="${esc(p.id)}">Explore Package</button>
        </div>
      </div>
    </article>`).join('');
    armIcons(el);
  }

  /* ---------------------------------------------------------------------
     Search
     ---------------------------------------------------------------------
     The criteria filter the SAME client-side result set the facets do. When
     the live endpoint lands, this becomes a call carrying these values — the
     rendering below does not change either way. */

  /** Turn the current `state` into rendered results.
   *
   *  Shared by the Search button and by a search arriving in the URL, so the
   *  two cannot drift — landing-page criteria produce exactly the result set
   *  the button would have produced from the same values. */
  function applySearch() {
    state.shown = PAGE_SIZE;
    renderFilters();
    renderFlights();
    /* After renderFilters: the strip's fare is the cheapest of the rows the
       panel has just been given. The non-stop toggle repaints inside
       renderFilters itself, which is every path that redraws the sidebar. */
    renderDateStrip();
    syncFlex();          // Phase 4: keep the flexible-dates panel in step with the search
  }

  /** The Packages panel.
   *
   *  The landing page speaks a different dialect: its Month is a bare name
   *  ("July") and its Tour Package Type is a category, not a destination.
   *  Both are translated here into what the panel uses — a real departure
   *  month key, and a destination only when it names a package we sell.
   *  Anything that does not translate is dropped rather than guessed at. */
  /** The HERO card on the Tour Packages page.
   *
   *  Same arrangement as mountHotelCard above: the card in the hero is the
   *  landing page's, so a traveller arriving from the nav bar can start a
   *  search without scrolling to the panel below.
   *
   *  IT IS NOT A SECOND SEARCH PANEL. BookingCard's Packages panel asks for a
   *  destination and a month; PackageSearch, further down, also asks for
   *  budget, duration and travellers, and it stays exactly as it was. Both
   *  write into the SAME `state` and both end at renderPackages, so whichever
   *  one is used the page shows one answer. Anything the card does not ask
   *  about is left alone rather than reset, which is what makes using the hero
   *  card after setting a budget below behave the way it looks like it should.
   */
  function mountPackageCard(rows) {
    if (typeof SearchStrip === 'undefined' || !$('heroSearchDock')) return;

    /* AND THE SEARCH RUNS, without anyone pressing Search again.
       mountPackageSearch above resolves `type` to a package by EXACT NAME and
       leaves the filter off when nothing matches — which is right for a month
       nobody departs in, and wrong here: the card's options are package types,
       the catalogue's rows are package names, and the two only sometimes read
       the same. So arriving from the landing page showed all seven packages
       under a card that said "Casino Tour Package".

       This is the same line the card's own handler runs, so a search typed
       here and a search arriving in the URL now end in the same state instead
       of two. renderPackages() below does the filtering. */
    if (state.pkgType && !state.pkgDest) state.pkgDest = state.pkgType;

    SearchStrip.render('heroSearchDock', {
      product: 'packages',
      value: {
        dest: state.pkgDest || state.pkgType, month: state.pkgMonth,
        budget: state.pkgBudget, travellers: state.pkgTravellers,
      },
      destinations: q => (typeof PackageSearch !== 'undefined' && PackageSearch.destinationSource)
        ? PackageSearch.destinationSource(q) : [],
      onSearch: params => {
      state.pkgDest = params.dest || '';
      state.pkgType = params.dest || '';
      state.pkgMonth = params.month || 'any';
      state.pkgBudget = params.budget;
      state.pkgTravellers = params.travellers;

      /* A month NAME from the card becomes the first real departure month that
         matches it; nothing departing then leaves the filter off rather than
         silently emptying the page. The same reconciliation mountPackageSearch
         does with a month arriving in the URL. */
      if (typeof PackageSearch !== 'undefined'
          && state.pkgMonth && state.pkgMonth !== 'any'
          && !/^\d{4}-\d{2}$/.test(state.pkgMonth)) {
        const wanted = String(state.pkgMonth).toLowerCase();
        const match = PackageSearch.availableMonths()
          .find(k => PackageSearch.monthLabel(k).toLowerCase().startsWith(wanted));
        state.pkgMonth = match || 'any';
      }

      writeUrl(true);
      renderPackages(allPackages.length ? allPackages : rows);
      const list = $('txResults');
      if (list) list.scrollIntoView({ behavior: 'smooth', block: 'start' });
      },
    });
  }

  async function mountPackageSearch(rows) {
    if (typeof PackageSearch === 'undefined') return;

    if (state.pkgType && !state.pkgDest) {
      const hit = rows.find(p => p.name.toLowerCase() === String(state.pkgType).toLowerCase());
      if (hit) state.pkgDest = hit.name;
    }

    await PackageSearch.init(state, rows, req => {
      state.pkgDest = req.destination || '';
      /* pkgType is the key writeUrl persists (as ?type=) and seedFromUrl reads
         back; the hero search card already keeps it in step with the chosen
         destination, but this panel used to set only pkgDest. That left the two
         out of sync, so a panel search never updated the address bar — and a
         refresh, a browser Back/Forward or a shared/direct URL rebuilt the state
         from a URL that still held the PREVIOUS (or no) destination and month.
         Mirroring the hero path — sync pkgType and writeUrl — is what makes an
         edited package search survive those reloads. mountPackageSearch resolves
         pkgType back to pkgDest by exact package name on the next load. */
      state.pkgType = req.destination || '';
      state.pkgMonth = req.departureMonth || 'any';
      state.pkgBudget = req.budget;
      state.pkgDuration = req.duration;
      state.pkgTravellers = req.travellers;
      writeUrl(true);
      renderPackages(allPackages.length ? allPackages : rows);
      $('txResults')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });

    /* A month NAME from the hero becomes the first real departure month that
       matches it; if nothing departs then, the filter is left off rather than
       silently emptying the page. */
    if (state.pkgMonth && !/^\d{4}-\d{2}$/.test(state.pkgMonth) && state.pkgMonth !== 'any') {
      const wanted = String(state.pkgMonth).toLowerCase();
      const match = PackageSearch.availableMonths()
        .find(k => PackageSearch.monthLabel(k).toLowerCase().startsWith(wanted));
      state.pkgMonth = match || 'any';
      PackageSearch.mount();
    }
  }

  /** The Hotels panel, same arrangement as Flights: it owns the criteria and
   *  hands back a request; this file re-filters and re-renders. Absent module
   *  means no panel and the plain list, rather than a broken page. */
  function mountHotelSearch(rows) {
    if (typeof HotelSearch === 'undefined') return;
    HotelSearch.init(state, rows, req => {
      state.dest = req.destination;
      state.checkIn = req.checkIn;
      state.checkOut = req.checkOut;
      state.rooms = req.rooms;
      state.guests = req.adults + req.children;
      state.adults = req.adults;
      state.children = req.children;
      state.childAges = req.childAges;
      state.roomsDetail = req.roomsDetail;
      state.priceRange = req.priceRange;
      /* A NEW SEARCH CLEARS THE FILTERS. They were chosen against a different
         destination — a neighbourhood in Hyderabad means nothing in Goa, and a
         price band from one city would hide every result in another. This is
         the one case that resets them; sorting and paging leave them alone. */
      if (typeof HotelFilters !== 'undefined') HotelFilters.clear();
      state.hotelShown = PAGE_SIZE;
      const rowsNow = allHotels.length ? allHotels : rows;
      renderHotelFilters();
      renderHotels(rowsNow);
      renderHotelSummary();
      $('txResults')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  }

  /** The HERO card on the Hotels page — the same BookingCard the landing page
   *  and Flights mount, opened on its Hotels tab.
   *
   *  WHY THIS EXISTS. hotels.html had no search card of its own: the older
   *  #txSearchPanel is hidden on arrival (hotel-results.js turns it into the
   *  Modify Search disclosure), so a traveller who reached this page from the
   *  nav bar rather than from a search on the landing page had nowhere to type
   *  a destination. Rather than build a third set of criteria controls, the
   *  page mounts the card that already knows how to ask — destination, both
   *  dates, rooms and guests, and the Up to 4 Rooms / Group Deals modes.
   *
   *  A search here does NOT reload the page, for the same reason the Flights
   *  one does not: the criteria go into `state`, the URL is rewritten so the
   *  result is linkable, and the list re-renders underneath. The callback body
   *  is deliberately the same work mountHotelSearch's is — two ways in, one
   *  path through, so the panel and the card cannot drift apart. */
  function mountHotelCard(rows) {
    if (typeof BookingCard === 'undefined' || !$('heroSearchDock')) return;

    /* THE SAME PREMIUM RESULTS CARD FLIGHTS USES, on its Hotels tab. `results`
       drops the product tabs and the trust row and marks the card `.is-results`
       (so the header navigates between products instead of switching this card),
       and `premium` gives it the shared results-card skin (results-card-premium
       .css). It replaces the old compact SearchStrip so all three products read
       as one design; the search WIRING below is unchanged from that strip. The
       hotel panel owns every criterion the strip did — destination, both dates,
       Up to 4 Rooms (rooms/adults/children/child ages, multi-room) and Group
       Deals — so nothing is lost. Its own destination autocomplete is built from
       destinations.js, the same source the box below uses. */
    BookingCard.render('heroSearchDock', {
      tab: 'hotels',
      premium: true,
      results: true,
      hotels: {
        mode: 'rooms',
        dest: state.dest, checkIn: state.checkIn, checkOut: state.checkOut,
        /* The hotel URL carries counts, not a per-room breakdown, so the card
           rebuilds `rooms` default rooms with the guests spread across them —
           exactly the fidelity the old strip restored. */
        rooms: state.rooms, adults: state.guests,
      },
    });

    BookingCard.setSearchHandler((kind, params) => {
      if (kind !== 'hotels') return;   // this page edits only hotels
      /* A GROUP DEALS SUBMISSION IS AN ENQUIRY, NOT A SEARCH — the same choke
         point the landing card and the old Modify card used, through the same
         module, so the enquirer's name/email/phone cannot fall into a search. */
      if (typeof GroupEnquiry !== 'undefined' && GroupEnquiry.isGroup(kind, params)) {
        GroupEnquiry.handle(params);
        return;
      }
      state.dest = params.dest;
      state.checkIn = params.checkIn;
      state.checkOut = params.checkOut;
      state.rooms = params.rooms;
      state.guests = params.guests;
      state.adults = params.adults || undefined;
      state.children = params.children || undefined;
      state.childAges = params.childAges || undefined;
      state.roomsDetail = params.roomsDetail || undefined;
      /* A NEW SEARCH CLEARS THE FILTERS — a neighbourhood in Hyderabad means
         nothing in Goa. Same rule mountHotelSearch applies. */
      if (typeof HotelFilters !== 'undefined') HotelFilters.clear();
      state.hotelShown = PAGE_SIZE;
      const rowsNow = allHotels.length ? allHotels : rows;
      writeUrl(true);
      renderHotelFilters();
      renderHotels(rowsNow);
      renderHotelSummary();
      /* The results shell, not #txResults: that toolbar lives in the Explore
         section, which hotel-results.js collapses on this screen, so scrolling
         to it lands on a zero-height element above the actual list. */
      const list = $('hrRoot') || $('txResults');
      if (list) list.scrollIntoView({ behavior: 'smooth', block: 'start' });
      /* Fold back to the summary once the new list is in, as Flights does. */
      if (typeof BookingCard.setCollapsed === 'function') BookingCard.setCollapsed(true);
    });

    /* Results page: the card opens as the compact one-line summary; the Edit
       handle (or a tap on the summary) expands it in place, and it folds back
       after a search — the same interaction as Flights. */
    if (typeof BookingCard.setCollapsed === 'function') BookingCard.setCollapsed(true);
  }

  /* ---------------------------------------------------------------------
     The search panel IS the hero card.

     This page used to carry a second set of criteria controls below the fold,
     in a module of their own. It does not any more: the card in the hero is the
     landing page's card, mounted here with the criteria that produced the list
     underneath it, so there is one place to type a trip and one place it can
     be read back from.

     A search here does NOT reload the page. The criteria are written into
     `state`, the URL is rewritten so the result is linkable and survives a
     refresh, and the list re-renders under a skeleton — which is what makes
     Search on this page feel like a filter rather than a navigation.
     --------------------------------------------------------------------- */

  /** Hotels, cruises and packages still live on their own pages, so their tabs
   *  navigate. Flights is handled in place. */
  /* WHERE A SEARCH FOR SOMEONE ELSE'S PRODUCT GOES.
     The hero card carries the product tabs again, so a traveller on the
     Flights page can switch it to Hotels and press Search — and every page in
     this list has to be reachable from every other one, not just from the
     landing page. Flights is here for exactly that: it is never used by the
     Flights page itself (which handles its own product in place) and it is
     what the Hotels and Packages pages need to send a flight search home.

     Cruises has a panel in the card but no results page that answers it, so it
     is deliberately absent — leaveFor says so in words rather than navigating
     to a page that cannot help. */
  const OTHER_SERVICES = {
    flights: '/flights',
    hotels: '/hotels',
    packages: '/packages',
  };

  function leaveFor(kind, params) {
    /* A GROUP DEALS ENQUIRY IS NOT A NAVIGATION, and this is the choke point
       every non-flights submission passes through.

       BookingCard holds ONE search handler and the last page to mount wins it.
       On index.html that is app.js, which makes this same check; this page
       registers its own, so without the check here the Hotels panel's Group
       Deals form — which this page renders in full — would fall through to the
       URLSearchParams below and put the enquirer's name, email and phone in a
       query string. Two handlers, one rule, and GroupEnquiry owns both halves
       of it so they cannot drift. */
    if (typeof GroupEnquiry !== 'undefined' && GroupEnquiry.isGroup(kind, params)) {
      GroupEnquiry.handle(params);
      return;
    }
    const page = OTHER_SERVICES[kind];
    if (!page) {
      if (typeof showToast === 'function') {
        showToast("Cruise search isn't available yet — browse our featured sailings below.", true);
      }
      return;
    }
    /* Nested values are skipped rather than stringified — see the same filter
       in app.js's goToSearch. An array here becomes "[object Object]". */
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) =>
        v !== '' && v !== null && v !== undefined && typeof v !== 'object'));
    window.location.href = `${page}?${qs.toString()}`;
  }

  /** Push the criteria into the address bar without reloading, so a result set
   *  can be shared, bookmarked and reached again with Back. */
  /* Set by the handlers for deliberate acts — ticking a filter, changing the
     sort, paging, opening a card — and consumed by the next writeUrl(). A flag
     rather than an argument because writeUrl is called from inside the render
     functions, several layers below the click that caused it. */
  let pendingPush = false;
  const pushNext = () => { pendingPush = true; };

  function writeUrl(push) {
    if (pendingPush) { push = true; pendingPush = false; }
    const multi = state.trip === 'multi' && state.legs.length >= 2;
    const p = {
      trip: state.trip, from: state.from, to: state.to,
      depart: state.depart, ret: state.trip === 'round' ? state.ret : '',
      legs: multi && typeof BookingCard !== 'undefined'
        ? BookingCard.encodeLegs(state.legs) : '',
      /* 1-based and only when it is not the first, like `shown`: the default needs no saying. */
      leg: multi && state.leg > 0 ? state.leg + 1 : '',
      adults: state.pax.adults, children: state.pax.children, infants: state.pax.infants,
      cabin: state.cabin,
      q: state.q,
    };
    /* THE FILTERS GO IN THE URL TOO, which is the whole of "persist across a
       refresh, a sort change, opening a flight, and Back". They are namespaced
       f_* by the module, so nothing here has to know what they are or how many
       there now are — that is the point of asking it rather than listing them. */
    if (typeof FlightFilters !== 'undefined') FlightFilters.writeParams(p);

    /* The hotels page carries its own criteria and its own h_* filters. Both
       pages call one writeUrl so "what is in the address bar" is one answer. */
    if (document.body.dataset.spService === 'hotels') {
      Object.assign(p, {
        trip: undefined, from: undefined, to: undefined, ret: undefined,
        legs: undefined, leg: undefined, cabin: undefined,
        dest: state.dest, checkIn: state.checkIn, checkOut: state.checkOut,
        rooms: state.rooms, guests: state.guests,
        adults: state.adults || undefined,
        children: state.children || undefined,
        roomsDetail: state.roomsDetail && state.roomsDetail.length
          ? JSON.stringify(state.roomsDetail) : undefined,
        price: state.priceRange && state.priceRange !== 'any' ? state.priceRange : undefined,
        open: state.openHotel || undefined,
        /* How far down the list they had read. Only once they have paged at
           least once — the first page is the default and does not need saying. */
        shown: state.hotelShown > PAGE_SIZE ? state.hotelShown : undefined,
      });
      if (typeof HotelFilters !== 'undefined') HotelFilters.writeParams(p);
    }

    /* The packages page carries its own two criteria and NONE of the flight
       ones. Without this branch a search from its hero card wrote
       `trip=oneway&from=HYD&adults=1&cabin=economy` into the address bar of a
       page that has no flights on it — and seedFromUrl would read them back on
       the next visit. The keys it does read, `type` and `month`, are the same
       ones the landing page sends here. */
    if (document.body.dataset.spService === 'packages') {
      Object.assign(p, {
        trip: undefined, from: undefined, to: undefined, ret: undefined,
        legs: undefined, leg: undefined, cabin: undefined,
        adults: undefined, children: undefined, infants: undefined,
        type: state.pkgType || undefined,
        month: state.pkgMonth && state.pkgMonth !== 'any' ? state.pkgMonth : undefined,
      });
    }

    const qs = new URLSearchParams(
      Object.entries(p).filter(([, v]) => v !== '' && v !== null && v !== undefined && v !== 0));
    const url = `${location.pathname}?${qs.toString()}`;
    if (url === location.pathname + location.search) return;   // nothing changed

    /* REPLACE BY DEFAULT, PUSH ON A DELIBERATE CHANGE.
       A slider dragged across its range fires many commits; pushing each would
       bury the previous page under thirty history entries, and Back would walk
       the drag frame by frame. Ticking a filter, changing the sort, paging or
       opening a card are single deliberate acts, and Back should undo exactly
       one of them — so those push and everything else replaces. */
    if (push) history.pushState(null, '', url);
    else history.replaceState(null, '', url);
  }

  /** Bring the results into view.
   *
   *  A NO-OP ON THE COMPACT RESULTS PAGES, WHICH IS ALL OF THEM NOW.
   *  This existed to get past the full-height marketing hero these pages used
   *  to open with: the results were 1000px down, so arriving from a search
   *  scrolled to them. The hero is compact here now and the first result is
   *  already on screen, so scrolling would only push the search summary — the
   *  thing that says WHAT was searched for, and the way back to change it —
   *  off the top of the window.
   *
   *  Kept rather than deleted because a page that still mounts the full hero
   *  would still need it, and that is one attribute away. */
  function revealResults() {
    const hero = document.getElementById('siteHero');
    if (hero && hero.classList.contains('is-compact')) return;
    const target = $('txResults');
    if (!target) return;
    const smooth = !matchMedia('(prefers-reduced-motion: reduce)').matches;
    /* Deferred a frame: called straight after render the list is still being
       laid out and the scroll lands short of it. */
    requestAnimationFrame(() => {
      target.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: 'start' });
    });
  }

  function mountSearch() {
    /* ONE CARD, NOT A SEPARATE STRIP. The flights results page now reuses the
       landing page's premium BookingCard (booking-card.js, rendered with
       { premium: true, results: true } and dressed by results-card-premium.css)
       as its single search editor — no second search component. It is handed the criteria
       that produced the list below so the two never disagree, and it collapses
       to a one-line summary that Modify re-opens. Hotels/packages still use the
       strip (their own mounts). */
    if (typeof BookingCard === 'undefined' || !$('heroSearchDock')) return;

    BookingCard.render('heroSearchDock', {
      tab: 'flights',
      premium: true,
      /* RESULTS CONTEXT: no product tabs, no trust row, and `.is-results` so the
         site header navigates between products instead of switching this card. */
      results: true,
      flights: {
        trip: state.trip, from: state.from, to: state.to,
        depart: state.depart, ret: state.ret, cabin: state.cabin,
        adults: state.pax.adults, children: state.pax.children, infants: state.pax.infants,
        /* A Multi City arrival carries its itinerary so the card opens on the
           real legs, not two blank ones. */
        legs: (state.trip === 'multi' && state.legs.length >= 2)
          ? BookingCard.encodeLegs(state.legs) : '',
      },
    });

    BookingCard.setSearchHandler((kind, params) => {
      if (kind !== 'flights') return;   // this page edits only flights
      applyCardSearch(params);
    });

    /* Results page: the card opens as the compact summary; Modify (or a tap on
       the summary) expands it. The landing page leaves it expanded. */
    if (typeof BookingCard.setCollapsed === 'function') BookingCard.setCollapsed(true);
  }

  /* Map the card's flightCriteria() back onto the results state and run the
     search — the same reshaping the strip's onSearch did, Multi City legs and
     all, so switching the editor changed no behaviour. */
  function applyCardSearch(params) {
    state.trip = params.trip;
    if (params.trip === 'multi' && params.legs && typeof BookingCard !== 'undefined') {
      /* MULTI CITY CARRIES A WHOLE ITINERARY — KEEP IT, rather than flattening
         it to a single hop. The list answers one leg at a time, so from/to/
         depart mirror leg 1 (the shape the URL parser produces on arrival). */
      const legs = BookingCard.decodeLegs(params.legs)
        .filter(l => /^\d{4}-\d{2}-\d{2}$/.test(l.date));
      if (legs.length >= 2) {
        state.leg = 0; state.picks = {}; legMemory = {};
        state.legs = legs;
        state.from = legs[0].from;
        state.to = legs[0].to;
        state.depart = legs[0].date;
        state.ret = '';
      } else {
        state.legs = [];
        state.from = params.from; state.to = params.to;
        state.depart = params.depart; state.ret = params.ret || '';
      }
    } else {
      state.legs = [];
      state.from = params.from; state.to = params.to;
      state.depart = params.depart; state.ret = params.ret || '';
    }
    state.cabin = params.cabin === 'premium-economy' ? 'premium' : params.cabin;
    state.pax = { adults: params.adults, children: params.children, infants: params.infants };
    /* A NEW SEARCH CLEARS THE FILTERS — chosen against a different route, they
       would hide results on this one. Sorting/paging/opening a flight leave
       them alone; this is the one case that resets them. */
    if (typeof FlightFilters !== 'undefined') FlightFilters.clear();
    state.q = '';
    const box = $('txSearch');
    if (box) box.value = '';
    writeUrl();
    runFlightSearch({ scroll: true });
    /* Fold back to the summary once the new list is in. */
    if (typeof BookingCard !== 'undefined' && BookingCard.setCollapsed) BookingCard.setCollapsed(true);
  }


  /* ---------------------------------------------------------------------
     The mobile filter sheet

     On a narrow screen the panel is a bottom sheet rather than a block in the
     flow. That is a modal, so it owes the same things any modal does: a scrim
     that closes it, Escape, a locked page behind it, focus kept inside, and
     focus returned to the button that opened it. The "Show N stays" footer is
     the way out, and its number is the live result count — the answer to the
     question the traveller is actually asking while they tick boxes.
     --------------------------------------------------------------------- */
  let sheetOpener = null;

  function sheetParts() {
    const panel = $('txFilters');
    if (!panel) return null;
    let scrim = $('txSheetScrim');
    let done = $('txSheetDone');
    if (!scrim) {
      scrim = document.createElement('div');
      scrim.id = 'txSheetScrim';
      scrim.className = 'tx-sheet-scrim';
      scrim.hidden = false;
      panel.parentNode.insertBefore(scrim, panel);
    }
    if (!done) {
      done = document.createElement('div');
      done.id = 'txSheetDone';
      done.className = 'tx-sheet-done';
      /* Flights get the pair a filter sheet owes a thumb: Clear all beside Apply (the
         same two outcomes as the buttons in the panel, one tap from the bottom). Hotels
         keep the single "Show N stays" button. */
      done.innerHTML = document.body.dataset.spService === 'flights'
        ? '<button type="button" class="tx-btn tx-btn-ghost" data-tx-sheet-clear>Clear all</button>'
          + '<button type="button" class="tx-btn tx-btn-primary" data-tx-sheet-done></button>'
        : '<button type="button" class="tx-btn tx-btn-primary" data-tx-sheet-done></button>';
      panel.parentNode.insertBefore(done, panel.nextSibling);
    }
    return { panel, scrim, done };
  }

  /** How many results the current selection yields — the number on the footer
   *  button, recomputed whenever the panel changes. */
  function sheetCount() {
    /* Flights too: the button was blank there, which left the sheet's only
       way out an empty red bar. */
    if (document.body.dataset.spService === 'flights') {
      const n = flights.filter(matches).length;
      return n === 1 ? 'Apply · 1 flight' : `Apply · ${n} flights`;
    }
    if (document.body.dataset.spService !== 'hotels') return '';
    const found = (typeof HotelFilters !== 'undefined')
      ? HotelFilters.apply(hotelsFiltered(allHotels)) : (allHotels || []);
    return found.length === 1 ? 'Show 1 stay' : `Show ${found.length} stays`;
  }

  function paintSheetDone() {
    const done = $('txSheetDone');
    if (done) {
      const btn = done.querySelector('[data-tx-sheet-done]');
      if (btn) btn.textContent = sheetCount();
      const clr = done.querySelector('[data-tx-sheet-clear]');
      if (clr && typeof FlightFilters !== 'undefined') clr.disabled = FlightFilters.activeCount() === 0;
    }
    /* The floating button carries how many filters are on. While scrolled deep
       into the list it is the only thing on screen that could say so. */
    const t = $('txFilterToggle');
    if (!t) return;
    const panel = (document.body.dataset.spService === 'hotels')
      ? (typeof HotelFilters !== 'undefined' ? HotelFilters : null)
      : (typeof FlightFilters !== 'undefined' ? FlightFilters : null);
    const n = panel ? panel.activeCount() : 0;
    if (n) t.setAttribute('data-count', String(n)); else t.removeAttribute('data-count');
  }

  /** The floating Filters button waits until there is a list to filter.
   *
   *  IT IS FIXED TO THE BOTTOM OF THE VIEWPORT, so it covers whatever happens
   *  to be there — and on a phone, on first paint, that is the DATE STRIP. The
   *  hero band is most of the first screen (the search row stacks into seven
   *  cells), which puts the strip's centre exactly under a 44px pill: the
   *  selected day, the one cell carrying a real fare and the only one that
   *  says what the list below is showing.
   *
   *  The button's own reason for floating is that "the filters are wanted most
   *  while deep in the list" (travel-explore.css). The corollary is this: above
   *  the list it has nothing to act on, so it does not need to be there. It
   *  fades in once the results have actually come into view and stays for the
   *  rest of the visit — it is not a thing that should flicker in and out while
   *  a traveller scrolls back up to change the date.
   *
   *  Guarded on IntersectionObserver, and the fallback is to SHOW the button:
   *  a filter control that never appears is a worse failure than one that
   *  overlaps. Above 1000px the CSS hides it regardless, so this costs those
   *  widths nothing but a disconnected observer. */
  let filterRevealBound = false;

  function armFilterToggleReveal() {
    const toggle = $('txFilterToggle');
    const list = $('txFlightList') || $('txResults');
    if (!toggle || filterRevealBound) return;
    filterRevealBound = true;
    if (!list || typeof IntersectionObserver === 'undefined') {
      toggle.classList.add('is-ready');
      return;
    }
    const io = new IntersectionObserver(entries => {
      if (!entries.some(e => e.isIntersecting)) return;
      toggle.classList.add('is-ready');
      io.disconnect();
    }, { rootMargin: '-10% 0px 0px 0px' });
    io.observe(list);
  }

  function openFilterSheet(open) {
    const parts = sheetParts();
    if (!parts) return;
    const { panel, scrim, done } = parts;
    panel.classList.toggle('tx-open', open);
    scrim.classList.toggle('is-shown', open);
    done.classList.toggle('is-shown', open);
    document.body.classList.toggle('tx-sheet-open', open);
    const t = $('txFilterToggle');
    if (t) t.setAttribute('aria-expanded', String(open));

    if (open) {
      /* The toggle is the fallback rather than whatever happened to be focused:
         a mouse click does not always leave focus on the button it activated,
         and closing to <body> means tabbing back through the whole page. */
      const active = document.activeElement;
      sheetOpener = (active && active !== document.body) ? active : t;
      paintSheetDone();
      panel.setAttribute('role', 'dialog');
      panel.setAttribute('aria-modal', 'true');
      /* First control inside, so a keyboard lands in the sheet rather than
         behind it. */
      const first = panel.querySelector('button, input');
      if (first) first.focus();
    } else {
      panel.removeAttribute('role');
      panel.removeAttribute('aria-modal');
      if (sheetOpener && sheetOpener.focus) sheetOpener.focus();
      sheetOpener = null;
    }
  }

  const sheetIsOpen = () => {
    const p = $('txFilters');
    return !!p && p.classList.contains('tx-open');
  };

  function bindFilterSheet() {
    document.addEventListener('click', e => {
      if (e.target.closest('[data-tx-sheet-done]') || e.target.id === 'txSheetScrim') {
        openFilterSheet(false);
        return;
      }
      /* Clear all from the footer takes the panel's own path (clear, repaint,
         re-filter), then keeps the sheet open so the traveller can start over. */
      if (e.target.closest('[data-tx-sheet-clear]')) {
        const all = $('txFilters') && $('txFilters').querySelector('[data-ff-clear-all]');
        if (all) all.click();
        paintSheetDone();
      }
    });
    document.addEventListener('keydown', e => {
      if (!sheetIsOpen()) return;
      if (e.key === 'Escape') { e.preventDefault(); openFilterSheet(false); return; }
      if (e.key !== 'Tab') return;
      /* Trap: the sheet and its footer button are the whole ring. */
      const panel = $('txFilters');
      const done = $('txSheetDone');
      const focusables = [
        ...panel.querySelectorAll('button, input, select, [tabindex]:not([tabindex="-1"])'),
        ...(done ? done.querySelectorAll('button') : []),
      ].filter(el => el.offsetParent !== null);
      if (!focusables.length) return;
      const first = focusables[0], last = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    });
    /* Widening past the breakpoint must not leave a locked page behind an
       invisible sheet. */
    matchMedia('(max-width: 1000px)').addEventListener('change', ev => {
      if (!ev.matches && sheetIsOpen()) openFilterSheet(false);
    });
  }

  /* ---------------------------------------------------------------------
     Back and Forward

     Every filter, sort and page writes a URL, so the browser's own buttons
     ought to walk them — and without this they did not: the state lived in
     `state` and in the filter panel, and only the address bar moved. This
     re-reads the URL that Back landed on and rebuilds from it, which is the
     same path a cold load takes, so a restored view and a shared link cannot
     end up different.
     --------------------------------------------------------------------- */
  function bindHistory() {
    window.addEventListener('popstate', (e) => {
      /* The booking overlay runs its OWN history (booking-flow.js), tagging each
         step entry with `jpbk`. Ignore those here: stepping Back/Forward inside
         the booking must not re-read the URL and re-render the results list that
         sits underneath the overlay. A pop back OUT of the booking lands on the
         results entry (no `jpbk`) and falls through to the normal re-render. */
      if (e && e.state && e.state.jpbk) return;
      const service = document.body.dataset.spService;
      /* Filters hold their own values; clear before re-reading or a facet that
         is absent from the new URL would survive from the old one. */
      /* Sort as well as the facets. clear() resets the ticked boxes but not the
         order, and readParams only ASSIGNS a sort when the URL names one — so
         without this an entry with no h_sort inherited the previous entry's,
         and the replaceState at the end of the render wrote it back into the
         history entry we had just landed on. */
      if (typeof HotelFilters !== 'undefined') {
        HotelFilters.clear();
        HotelFilters.sort = HotelFilters.DEFAULT_SORT;
        state.hotelSort = HotelFilters.DEFAULT_SORT;
      }
      if (typeof FlightFilters !== 'undefined') {
        FlightFilters.clear();
        FlightFilters.sort = FlightFilters.DEFAULT_SORT;
        state.sort = FlightFilters.DEFAULT_SORT;
      }
      state.openHotel = null;
      state.hotelShown = PAGE_SIZE;
      state.shown = PAGE_SIZE;
      seedFromUrl();

      if (service === 'hotels') {
        /* Any open panel belongs to the entry we just left. */
        document.querySelectorAll('.tx-hotel-details').forEach(p => p.remove());
        document.querySelectorAll('[data-tx-hotel-details]').forEach(b => {
          b.textContent = 'View Details';
          b.setAttribute('aria-expanded', 'false');
        });
        if (typeof HotelSearch !== 'undefined' && HotelSearch.mount) HotelSearch.mount();
        renderHotelFilters();
        renderHotels(allHotels);
        renderHotelSummary(false);
      } else if (service === 'flights') {
        /* Re-render the strip too, not just the list: Back/Forward restores a
           different trip type, and the strip (its #ssTrip, and so the hero tabs
           and the form that follow it) has to move with it or the tab and the
           form it shows would disagree with the results below. */
        mountSearch();
        /* Back/Forward can land on another leg of a multi-city trip: the leg cards follow the URL. */
        if (isMulti()) renderLegCards();
        renderFilters();
        renderFlights();
      }
    });
  }

  function bind() {
    bindFilterSheet();
    bindHistory();

    /* A background tab throttles setTimeout, so a departure that passed while
       the page was hidden might still be on screen when it comes back. Catch up
       the moment it is visible again: drop anything now departed and re-arm.
       No-ops off the flights list and on a future-dated board. */
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) return;
      expireDepartedCards();
      armDepartureExpiry();
    });
    const search = $('txSearch');
    if (search) {
      let t = null;
      search.addEventListener('input', () => {
        clearTimeout(t);
        t = setTimeout(() => {
          state.q = search.value.trim();
          state.shown = PAGE_SIZE;
          /* The query changes which rows the panel is describing, so its
             options and counts have to be re-derived, not just the list. */
          renderFilters();
          renderFlights();
        }, 160);
      });
    }

    /* The sidebar. Mounted once; setRows() feeds it and this fires on every
       change it makes. Sorting is NOT reset here — the spec is explicit that
       changing one must not clear the other, and they are separate state. */
    if (typeof FlightFilters !== 'undefined') {
      FlightFilters.mount($('txFilters'), () => {
        /* Same as the hotels panel: ticking a filter is a deliberate act and
           Back should undo exactly one of them. */
        pushNext();
        state.shown = PAGE_SIZE;
        renderFilters();
        renderFlights();
        paintSheetDone();
      });
    }

    /* The hotels sidebar. Same engine, its own definitions and its own h_*
       parameters, so the two pages cannot read each other's URL state. */
    const hotelsPage = document.body.dataset.spService === 'hotels';
    if (hotelsPage && typeof HotelFilters !== 'undefined') {
      HotelFilters.mount($('txFilters'), () => {
        pushNext();
        state.hotelShown = PAGE_SIZE;
        renderHotelFilters();
        renderHotels(allHotels);
        /* The sheet's footer answers "how many will I get" — so it has to move
           with every tick, not only when the sheet is opened. */
        paintSheetDone();
      });
    }

    const sort = $('txSort');
    if (sort) sort.addEventListener('change', () => {
      /* Sorting NEVER resets the filters — separate state, and the spec is
         explicit about it on both pages. */
      if (hotelsPage) {
        pushNext();
        state.hotelSort = sort.value;
        if (typeof HotelFilters !== 'undefined') HotelFilters.sort = sort.value;
        renderHotels(allHotels);
        return;
      }
      pushNext();
      state.sort = sort.value;
      if (typeof FlightFilters !== 'undefined') FlightFilters.sort = sort.value;
      /* Keep the chips' pressed state in step with the select they mirror —
         the list repaint does not touch them. */
      renderSortChips();
      renderFlights();
    });

    /* Quick-sort chips DRIVE the select rather than holding their own state: a
       click sets #txSort's value and fires its change, and the handler above
       does the sort, the URL push and the repaint. Mirrors hotel-results.js;
       a no-op on any page without #txSortChips. */
    const sortChips = $('txSortChips');
    if (sortChips) sortChips.addEventListener('click', e => {
      const chip = e.target.closest('[data-tx-sort]');
      if (!chip) return;
      const sel = $('txSort');
      if (sel && sel.value !== chip.dataset.txSort) {
        sel.value = chip.dataset.txSort;
        sel.dispatchEvent(new Event('change', { bubbles: true }));
      }
    });

    /* The inline summary form. Delegated on document because the bar is
       re-rendered every time it flips between its two faces. */
    document.addEventListener('submit', e => {
      const form = e.target.closest('#txSummaryForm');
      if (!form) return;
      e.preventDefault();
      applySummaryEdit(form);
    });
    /* Escape leaves the inline editor without applying it. */
    document.addEventListener('keydown', e => {
      if (e.key !== 'Escape') return;
      if (!e.target.closest || !e.target.closest('#txSummaryForm')) return;
      renderHotelSummary(false);
      const again = $('txSummaryBar').querySelector('[data-tx-edit-search]');
      if (again) again.focus();
    });

    const hotelMore = $('txHotelMore');
    if (hotelMore) hotelMore.addEventListener('click', () => {
      pushNext();
      state.hotelShown += PAGE_SIZE;
      renderHotels(allHotels);
    });

    const more = $('txMore');
    if (more) more.addEventListener('click', () => {
      pushNext();
      state.shown += PAGE_SIZE;
      renderFlights();
    });

    const toggle = $('txFilterToggle');
    if (toggle) toggle.addEventListener('click', () => openFilterSheet(true));
    armFilterToggleReveal();

    /* Delegated: the filter panel and the result list are both re-rendered, so
       per-element listeners would be lost on every repaint. */
    document.addEventListener('click', e => {
      /* --- the date strip ------------------------------------------------ */
      const dateCell = e.target.closest('[data-fx-date]');
      if (dateCell) { goToDate(dateCell.dataset.fxDate); return; }

      /* --- multi-city: another leg, or a pick on this one ----------------- */
      const legBtn = e.target.closest('[data-fx-leg]');
      if (legBtn) { setLeg(Number(legBtn.dataset.fxLeg)); return; }
      const pickBtn = e.target.closest('[data-fx-pick]');
      if (pickBtn) { togglePick(pickBtn.dataset.fxPick); return; }
      const bookMulti = e.target.closest('[data-fx-book-multi]');
      if (bookMulti) {
        if (!isMulti()) return;
        const legs = state.legs.map((_, i) => state.picks[i] && state.picks[i].flight).filter(Boolean);
        /* Every leg chosen. Sample legs are allowed — they book in demo mode,
           exactly as a one-way or round-trip sample now does. */
        if (legs.length !== state.legs.length) return;
        BookingFlows.open('flight', Object.assign({}, legs[0]),
                          { pax: state.pax, cabin: state.cabin, legs });
        return;
      }

      /* The arrows move the WINDOW, not the selection: a week either side is
         browsable without committing to a search you did not ask for. */
      const shift = e.target.closest('[data-fx-date-shift]');
      if (shift) {
        const dir = Number(shift.dataset.fxDateShift) || 1;
        goToDate(addDays(state.depart || fxToday(), dir * DATE_WINDOW));
        return;
      }

      /* --- non-stop only -------------------------------------------------
         Forwarded to the sidebar's own checkbox rather than handled here, so
         there is one piece of state and the sidebar, the URL and this control
         cannot drift. The engine's change handler repaints both. */
      if (e.target.id === 'fxDirectBox') {
        const box = stopsBox('0');
        if (box) box.click();
        return;
      }

      /* Both buttons on the empty state, and the sidebar's own "clear all"
         routes here too — one way to reset, wherever it is asked for. */
      if (e.target.closest('[data-tx-clear]')) {
        state.q = '';
        state.shown = PAGE_SIZE;
        if (search) search.value = '';
        if (typeof FlightFilters !== 'undefined') FlightFilters.clear();
        renderFilters(); renderFlights();
        return;
      }
      /* Edit in place on the hotels page: the results are what they came for,
         and scrolling them back up to change one date loses their place. */
      if (e.target.closest('[data-tx-edit-search]')) {
        renderHotelSummary(true);
        return;
      }
      if (e.target.closest('[data-tx-cancel-edit]')) {
        renderHotelSummary(false);
        const again = $('txSummaryBar').querySelector('[data-tx-edit-search]');
        if (again) again.focus();
        return;
      }

      /* "Modify search" on the empty and error states still returns to the
         full form, which is where a search that found nothing is best rebuilt.
         The hotels page keeps that form in #txSearchPanel, flights in the hero
         card. */
      if (e.target.closest('[data-tx-modify]')) {
        const dock = $('txSearchPanel') || $('heroSearchDock');
        if (dock) {
          const smooth = !matchMedia('(prefers-reduced-motion: reduce)').matches;
          dock.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: 'center' });
          const first = dock.querySelector('input, button');
          if (first) setTimeout(() => first.focus(), smooth ? 420 : 0);
        }
        return;
      }
      const det = e.target.closest('[data-tx-details]');
      if (det) {
        const card = det.closest('.tx-flight');
        const open = card.querySelector('.tx-details');
        if (open) {
          open.remove();
          det.textContent = 'View Details';
          det.setAttribute('aria-expanded', 'false');
          card.classList.remove('is-open');
          return;
        }
        /* Accordion: only one flight's details open at a time, so the list
           never fills with giant panels. Close any other open card first. */
        document.querySelectorAll('.tx-flight.is-open').forEach(other => {
          if (other === card) return;
          const p = other.querySelector('.tx-details');
          if (p) p.remove();
          other.classList.remove('is-open');
          const b = other.querySelector('[data-tx-details]');
          if (b) { b.textContent = 'View Details'; b.setAttribute('aria-expanded', 'false'); }
        });
        const f = flights.find(x => x.id === det.dataset.txDetails);
        if (f) {
          card.insertAdjacentHTML('beforeend', detailsHtml(f));
          det.textContent = 'Hide Details';
          det.setAttribute('aria-expanded', 'true');
          card.classList.add('is-open');
          /* Opening details is NOT a selection: it does not populate the
             Booking Summary, which appears only when a flight is selected. */
        }
        return;
      }

      const hdet = e.target.closest('[data-tx-hotel-details]');
      if (hdet) {
        const card = hdet.closest('.tx-card');
        const open = card.querySelector('.tx-hotel-details');
        if (open) {
          open.remove();
          hdet.textContent = 'View Details';
          hdet.setAttribute('aria-expanded', 'false');
          state.openHotel = null;
          writeUrl(true);
          return;
        }
        const h = (catalogue.hotel || []).find(x => x.id === hdet.dataset.txHotelDetails);
        if (!h) return;
        openHotelDetails(card, hdet, h);
        return;
      }
      /* --- Book Now: hand the chosen item to the booking engine ------------
         These used to be placeholder toasts. The engine owns everything from
         here — travellers, seats, extras, payment, confirmation — and this
         file's only job is to say WHICH item was chosen. */
      /* SELECT THIS TRIP: both legs go to the booking flow together. The flow
         owns what happens next, including holding checkout back while the
         backend can only book one flight (see BookingFlows.flight). */
      const bookTrip = e.target.closest('[data-tx-book-trip]');
      if (bookTrip) {
        const t = flights.find(x => x.id === bookTrip.dataset.txBookTrip);
        if (t && t.isTrip) {
          BookingFlows.open('flight', Object.assign({}, t.out),
                            { pax: state.pax, cabin: state.cabin, returnItem: Object.assign({}, t.ret) });
        }
        return;
      }
      const book = e.target.closest('[data-tx-book]');
      if (book) {
        const f = flights.find(x => x.id === book.dataset.txBook);
        /* The row is handed on with the SEARCHED day, not the sample set's own.
           The card beside this button says "Thu, 10 Sept" (see shownDate); a
           booking sheet that then said "8 Aug 2026" is the same flight quoting
           two different dates, and the traveller has no way to tell which one
           they are buying. */
        if (f) {
          BookingFlows.open('flight', Object.assign({}, f, { date: shownDate(f) }),
                            { pax: state.pax, cabin: state.cabin });
        }
        return;
      }
      const buy = e.target.closest('[data-tx-buy]');
      if (buy) {
        const kind = buy.dataset.txBuy;
        const item = (catalogue[kind] || []).find(x => x.id === buy.dataset.txId);
        if (item) BookingFlows.open(kind, item, searchParams());
        return;
      }
      const detail = e.target.closest('[data-tx-detail]');
      if (detail) {
        const item = (catalogue[detail.dataset.txDetail] || []).find(x => x.id === detail.dataset.txId);
        /* Cruises have no separate detail page yet, so View Details opens the
           booking at its first step — which IS the detail, with a price. */
        if (item) BookingFlows.open(detail.dataset.txDetail, item, searchParams());
      }
    });
  }

  /* ---------------------------------------------------------------------
     Boot
     --------------------------------------------------------------------- */
  /* ONE SERVICE PER PAGE. The page declares which it is with
     <body data-sp-service="flights">, and only that source is fetched — a
     hotels page must not call the flight API, and once each service has its own
     backend that would be three pointless round-trips per visit. */
  /* ---------------------------------------------------------------------
     Criteria arriving from the landing page.

     The hero search cannot answer a query itself, so it collects the criteria
     and sends them here in the URL. Seeding `state` before the panel mounts is
     what makes the results page open ALREADY showing what was asked for —
     nobody types their route twice.

     Unknown or malformed values are ignored rather than trusted: this is a URL
     anyone can edit, and `state` drives what gets booked.
     --------------------------------------------------------------------- */
  function seedFromUrl() {
    const q = new URLSearchParams(location.search);
    if (![...q.keys()].length) return false;

    const str = (key, max) => {
      const v = (q.get(key) || '').trim();
      return v && v.length <= (max || 60) ? v : '';
    };
    const int = (key, lo, hi, dflt) => {
      const n = parseInt(q.get(key), 10);
      return Number.isFinite(n) && n >= lo && n <= hi ? n : dflt;
    };
    /* Dates are compared as strings elsewhere, so anything that is not a plain
       ISO day is dropped rather than half-parsed. */
    const day = key => (/^\d{4}-\d{2}-\d{2}$/.test(q.get(key) || '') ? q.get(key) : '');

    let seeded = false;
    const mark = () => { seeded = true; };

    const trip = str('trip');
    if (trip === 'oneway' || trip === 'round' || trip === 'multi') { state.trip = trip; mark(); }
    const from = str('from', 40); if (from) { state.from = from.toUpperCase(); mark(); }
    const to = str('to', 40);     if (to)   { state.to = to.toUpperCase(); mark(); }
    /* A URL is editable and bookmarkable, so ?depart= can carry a day that has
       since gone by. A past day is not a valid active booking date: normalise
       it to today rather than letting the page open on yesterday and search it.
       Comparison is plain ISO-string order, which is what the rest of the file
       uses for dates. */
    const today = fxToday();
    const dep = day('depart');
    if (dep)  { state.depart = dep < today ? today : dep; mark(); }
    const ret = day('ret');
    if (ret)  {
      /* A return that now precedes the (possibly bumped) outbound is not a
         trip — drop it rather than seed an impossible pair. */
      state.ret = (state.depart && ret < state.depart) ? '' : ret;
      state.trip = 'round';
      mark();
    }

    /* The itinerary, decoded by the card that wrote it — one codec, not two
       that have to agree about a separator. */
    const rawLegs = q.get('legs');
    if (rawLegs && typeof BookingCard !== 'undefined') {
      const legs = BookingCard.decodeLegs(rawLegs).filter(l => /^\d{4}-\d{2}-\d{2}$/.test(l.date));
      if (legs.length >= 2) {
        state.legs = legs;
        state.trip = 'multi';
        /* The leg on screen — the first unless the link names another (?leg=2, 1-based, clamped to
           the itinerary) — is what the results below answer, so it doubles as the plain
           from/to/depart the renderers already read. */
        const want = Math.max(1, Math.min(legs.length, parseInt(q.get('leg'), 10) || 1)) - 1;
        state.leg = want;
        state.from = legs[want].from;
        state.to = legs[want].to;
        state.depart = legs[want].date;
        mark();
      }
    }

    if (q.has('adults') || q.has('children') || q.has('infants')) {
      /* Clamped by the SAME rules the picker enforces, not by a second set of
         bounds written here. A URL is editable by anyone and `state.pax` is
         what gets booked, so "9 adults and 9 children" has to be reduced to a
         party that can actually fly rather than trusted because it parsed. */
      const wanted = {
        adults: int('adults', 1, 99, state.pax.adults),
        children: int('children', 0, 99, state.pax.children),
        infants: int('infants', 0, 99, state.pax.infants),
      };
      state.pax = (typeof PaxSelector !== 'undefined')
        ? PaxSelector.clamp(wanted)
        : wanted;
      mark();
    }
    const cabin = str('cabin', 20);
    if (['economy', 'premium-economy', 'premium', 'business', 'first'].includes(cabin)) {
      /* The hero labels it "Premium Economy"; the booking data calls it
         'premium'. Normalise here rather than teaching both sides both names. */
      state.cabin = cabin === 'premium-economy' ? 'premium' : cabin;
      mark();
    }

    /* The sidebar reads its own f_* parameters. Not marked as "seeded": a URL
       carrying only filters is not a search, and marking it would scroll a
       first-time visitor past the hero to a list they did not ask for. */
    if (typeof FlightFilters !== 'undefined') {
      FlightFilters.readParams(name => q.get(name));
      state.sort = FlightFilters.sort;
    }
    if (typeof HotelFilters !== 'undefined') {
      HotelFilters.readParams(name => q.get(name));
      state.hotelSort = HotelFilters.sort;
    }
    const freeText = str('q', 80);
    if (freeText) {
      state.q = freeText;
      const box = $('txSearch');
      if (box) box.value = freeText;
    }

    /* Which card was expanded. Not "seeded": reopening a panel is not a
       search, and marking it would scroll a visitor past the hero. */
    const open = str('open', 40);   if (open) state.openHotel = open;
    /* Clamped: `shown` comes from an editable URL, and an enormous one would
       render the whole catalogue in a single frame. */
    const shown = int('shown', PAGE_SIZE, 500, PAGE_SIZE);
    state.hotelShown = Math.max(PAGE_SIZE, shown);

    const dest = str('dest', 80);   if (dest) { state.dest = dest; mark(); }
    const ci = day('checkIn');      if (ci)   { state.checkIn = ci; mark(); }
    const co = day('checkOut');     if (co)   { state.checkOut = co; mark(); }
    if (q.has('guests')) { state.guests = int('guests', 1, 32, state.guests); mark(); }
    if (q.has('rooms'))  { state.rooms = int('rooms', 1, 4, state.rooms); mark(); }
    if (q.has('adults'))   { state.adults = int('adults', 1, 32, state.adults); }
    if (q.has('children')) { state.children = int('children', 0, 16, 0); }
    if (q.has('roomsDetail')) {
      try { state.roomsDetail = JSON.parse(q.get('roomsDetail')); } catch {}
    }

    const type = str('type', 60);   if (type)  { state.pkgType = type; mark(); }
    const month = str('month', 20); if (month) { state.pkgMonth = month; mark(); }

    return seeded;
  }

  /* =====================================================================
     Loading state
     =====================================================================
     A skeleton is a PROMISE ABOUT SHAPE. The flights one is built from the
     real card's own classes — .tx-flight, .tx-carrier, .tx-leg, .tx-act — so
     the placeholder occupies the same grid, the same three columns and very
     nearly the same height as the card that replaces it. That is what stops
     the list jumping when the data lands; a generic stack of grey bars looks
     tidier in isolation and moves everything when it is swapped out.
     ===================================================================== */

  /** One placeholder flight: logo, airline, both times, duration, fare, button
   *  — every element the real card carries, in its place. */
  function flightSkeletonCard() {
    /* The ticket's own zones (.jf-main / .jf-route / .jf-stub), filled with
       the design system's shimmer bars, so the placeholder is the card's shape
       to the pixel and nothing moves when the real one replaces it. */
    return `<article class="tx-flight jf tx-sk-flight" aria-hidden="true">
      <div class="jf-main">
        <div class="jf-carrier">
          <span class="ds-skel jf-sk-logo"></span>
          <div class="jf-carrier-txt"><span class="ds-skel ds-skel--line" style="width:120px"></span><span class="ds-skel ds-skel--line" style="width:90px"></span></div>
        </div>
        <div class="jf-route">
          <div class="jf-end"><span class="ds-skel jf-sk-time"></span><span class="ds-skel ds-skel--line" style="width:70px"></span></div>
          <div class="jf-arc"><svg class="jf-svg" viewBox="0 0 240 56" aria-hidden="true"><path class="jf-ghost" d="${ARC_D}"/></svg></div>
          <div class="jf-end jf-end--to"><span class="ds-skel jf-sk-time"></span><span class="ds-skel ds-skel--line" style="width:70px"></span></div>
        </div>
      </div>
      <div class="jf-stub">
        <div class="jf-fare"><span class="ds-skel ds-skel--line" style="width:40px"></span><span class="ds-skel jf-sk-amt"></span></div>
        <span class="ds-skel ds-skel--pill" style="width:100%"></span>
      </div>
    </article>`;
  }

  /** Card-shaped placeholders in the flight list.
   *
   *  role="status" on the wrapper, not aria-hidden on it: a screen reader is
   *  told a search is running, while the decorative bars inside it are not
   *  announced one by one. */
  function showFlightSkeleton(rows) {
    const host = $('txFlightList');
    if (!host) return;
    const count = rows || 5;
    host.innerHTML = `<div class="tx-sk-list" role="status" aria-live="polite">
      <span class="sr-only">Searching for flights…</span>
      ${Array.from({ length: count }, flightSkeletonCard).join('')}
    </div>`;
    /* The count line and the Show-more button belong to the previous result
       set; leaving them up over a skeleton says the old numbers still hold. */
    const line = $('txCount');
    if (line) line.innerHTML = '';
    const more = $('txMore');
    if (more) more.style.display = 'none';
  }

  /** One placeholder hotel: image, name, rating, location, amenities, price and
   *  both buttons — every element renderHotels puts on the real card, in its
   *  place.
   *
   *  Built on .tx-card/.tx-media/.tx-body themselves, exactly as the flight one
   *  is built on .tx-flight, so the placeholder inherits the real card's grid
   *  cell, aspect-ratio, padding, border and radius. Only the CONTENTS are grey
   *  bars; the box is the box. The previous three-line stack was a third of the
   *  height of what replaced it, so a full grid of them collapsed upward the
   *  moment the data landed. */
  function hotelSkeletonCard() {
    return `<article class="tx-card tx-sk-hotel" aria-hidden="true">
      <div class="tx-media tx-sk-media"></div>
      <div class="tx-body">
        <div class="tx-sk-line tx-sk-h-title"></div>
        <div class="tx-sk-line tx-sk-h-stars"></div>
        <div class="tx-sk-line tx-sk-h-sub"></div>
        <!-- FOUR chips, not three: the real cards carry four amenities, which
             wrap to two rows at this column width. Three sat on one row and
             made the placeholder a row shorter than the card. -->
        <div class="tx-chips">
          <span class="tx-sk-chip"></span>
          <span class="tx-sk-chip w-sm"></span>
          <span class="tx-sk-chip w-lg"></span>
          <span class="tx-sk-chip"></span>
        </div>
        <!-- The cancellation note. Two lines, because that is what "Free
             cancellation up to 48 hours before check-in" wraps to here. -->
        <div class="tx-sk-h-cancel">
          <div class="tx-sk-line tx-sk-h-note"></div>
          <div class="tx-sk-line tx-sk-h-note w60"></div>
        </div>
        <div class="tx-foot">
          <div class="tx-sk-col">
            <div class="tx-sk-line tx-sk-h-cap"></div>
            <div class="tx-sk-line tx-sk-h-price"></div>
            <div class="tx-sk-line tx-sk-h-tax"></div>
          </div>
          <div class="tx-sk-h-actions">
            <div class="tx-sk-btn tx-sk-h-btn"></div>
            <div class="tx-sk-btn tx-sk-h-btn"></div>
          </div>
        </div>
      </div>
    </article>`;
  }

  /** Placeholder cards in whichever grid this page has.
   *
   *  Flights and hotels get card-shaped sets built from their own markup.
   *  Cruises and packages are still simple stacks: their cards are image tiles
   *  with a caption, so a grey rectangle is already very nearly the shape. */
  function showSkeleton(rows) {
    /* The sidebar too, not just the list — see FilterEngine.showSkeleton. */
    const panel = (document.body.dataset.spService === 'hotels')
      ? (typeof HotelFilters !== 'undefined' ? HotelFilters : null)
      : (typeof FlightFilters !== 'undefined' ? FlightFilters : null);
    if (panel && $('txFilters')) panel.showSkeleton();

    if ($('txFlightList')) { showFlightSkeleton(rows); return; }

    const hotelGrid = $('txHotelGrid');
    /* The Hotels page's Results screen draws its own skeletons, shaped like
       its own cards, in its own column — not the Explore grid's above it. */
    if (hotelGrid && typeof HotelResults !== 'undefined' && HotelResults.owns()) {
      hotelGrid.innerHTML = '';
      const root = $('hrRoot');
      if (root) root.hidden = false;
      /* The Explore band's chrome belongs to a grid this screen replaces —
         collapsed now, while loading, not only once the rows arrive. */
      const section = document.querySelector('.tx-scope .tx-section');
      if (section) section.classList.add('hr-collapsed');
      HotelResults.skeleton();
      return;
    }
    if (hotelGrid) {
      /* Into the grid itself, not a wrapper: .tx-grid is what lays the cards
         out in columns, and a <div> in between would put every placeholder in
         one column and then reflow the lot when the real cards replace them. */
      hotelGrid.innerHTML = `<span class="sr-only" role="status">Searching for hotels…</span>`
        + Array.from({ length: rows || 6 }, hotelSkeletonCard).join('');
      return;
    }

    const host = $('txCruiseGrid') || $('txPackageGrid');
    if (!host) return;
    host.innerHTML = `<div class="tx-skeleton">${
      Array.from({ length: rows || 4 }, () => `
        <div class="tx-sk-card">
          <div class="tx-sk-line w40"></div>
          <div class="tx-sk-line w70"></div>
          <div class="tx-sk-line w55"></div>
        </div>`).join('')
    }</div>`;
  }

  /* The shortest time a skeleton stays up.
     Not padding for its own sake: the sample set resolves in the same frame the
     search starts, so without a floor the skeleton appears and vanishes inside
     one repaint — which reads as a flicker in the list, not as loading. Once a
     real endpoint is behind TravelData.flights() this stops mattering, because
     the response will already take longer than this. */
  const SKELETON_FLOOR_MS = 320;

  const wait = ms => new Promise(r => setTimeout(r, ms));

  /** Run the current `state` as a search: skeleton, fetch, render.
   *
   *  Every path that searches goes through here — the card's Search button and
   *  criteria arriving in the URL — so the first paint and the tenth search
   *  cannot produce different-looking results from the same values. */
  async function runFlightSearch(opts) {
    const started = Date.now();
    showFlightSkeleton();
    /* Scrolled to the SKELETON, not to the results: the placeholder is already
       the right shape and height, so the page settles once instead of moving
       again when the real cards land. */
    if (opts && opts.scroll) revealResults();
    try {
      flights = await TravelData.flights(legQuery(state.from, state.to, effectiveDate()));
      if (isRoundTrip()) {
        /* The way back is its own search, in the opposite direction on the
           return day: a real supplier is asked for it, the sample environment
           answers from its derived return board. */
        const back = await TravelData.returnFlights(legQuery(state.to, state.from, state.ret));
        flights = pairTrips(flights, back);
      }
      const left = SKELETON_FLOOR_MS - (Date.now() - started);
      if (left > 0) await wait(left);
      writeFlightHeading();
      applySearch();
    } catch (err) {
      const host = $('txFlightList');
      if (host) {
        host.innerHTML = `<div class="tx-empty"><b>We could not load these flights</b>
          Check your connection and try the search again.</div>`;
      }
    }
  }

  /** The results heading, written from the criteria rather than typed into the
   *  markup — the two disagreed the moment a city was hardcoded. */
  function writeFlightHeading() {
    const head = $('txFlightsHead');
    const sub = $('txFlightsSub');
    const city = code => {
      const a = typeof TravelData !== 'undefined' && TravelData.airports[code];
      return a ? a.city : code;
    };
    const multi = state.trip === 'multi' && state.legs.length >= 2;

    if (head) {
      if (multi) {
        /* The itinerary itself is drawn as the route timeline under this heading (renderJourney),
           from the search, so the heading no longer has to spell four cities out in a line. */
        head.textContent = 'Your multi-city journey';
      } else {
        head.textContent = state.to
          ? `${city(state.from)} to ${city(state.to)}`
          : `Departures from ${city(state.from)}`;
      }
    }

    if (sub) {
      /* The day the results are for — today when nothing was searched, the same
         day the strip highlights and the cards carry. Falling back to the sample
         set's own date (flights[0].date) printed a past "08 Aug" here while the
         strip and cards said today: one page, two dates. */
      const when = effectiveDate();
      const party = typeof PaxSelector !== 'undefined'
        ? PaxSelector.summary(state.pax) : '';
      const bits = [];
      if (multi) {
        /* Which leg is on screen is said by the leg cards and the heading above the list; this line
           is the trip as a whole: how many flights, which day(s), who, and in which cabin. */
        const days = [...new Set(state.legs.map(l => l.date))].sort();
        bits.push(`${state.legs.length} flights`);
        bits.push(days.length === 1 ? dayMonth(days[0]) : `${dayMonth(days[0])} \u2013 ${dayMonth(days[days.length - 1])}`);
      } else if (when) bits.push(fmtDate(when));
      if (state.trip === 'round' && state.ret) bits.push(`returning ${fmtDate(state.ret)}`);
      if (party) bits.push(party);
      if (multi) bits.push(CABIN_NAME[state.cabin] || state.cabin);
      sub.textContent = bits.length
        ? bits.join(' · ')
        : 'Non-stop services across India, the Gulf and South-East Asia.';
    }

    /* The multi-city hero: a route timeline from the search, and a trip-type hook for the CSS (the
       single-hop arc is hidden for it). The sample badge marks demonstration data. */
    document.body.dataset.fxTrip = state.trip;
    renderJourney();
    const badge = document.querySelector('.tx-sample');
    if (badge) {
      if (!badge.dataset.was) badge.dataset.was = badge.textContent;
      const sampleText = (multi || state.trip === 'round') && typeof TravelData !== 'undefined' && TravelData.isSample('flights')
        ? 'Sample schedule \u2014 demonstration data' : badge.dataset.was;
      /* Remembered on the badge: markSupplierMode() runs after the search and
         relabels every badge without a text, which used to reset this one. */
      badge.dataset.sample = sampleText;
      applySupplierBadge(badge, 'flights', sampleText);
    }
  }

  /* RESTORE A SAVED SEARCH WHEN THE URL CARRIES NONE.

     Arriving here from the header nav — a plain flights.html with no query —
     used to show the page's own defaults even when the traveller had just run a
     search. The last search for this product is kept by JPSearchStore (written
     by the booking card's submit()), in the very shape the landing page encodes
     into a URL. So the cleanest restore is to rebuild that URL and let the
     existing seedFromUrl() read it back: one parser, one set of clamps, and the
     writeUrl() at the end of the first render keeps it in the address bar, so a
     refresh holds it and the search stays shareable.

     PRECEDENCE: a URL that already carries a search wins and this does nothing.
     An explicit link — typed, shared or produced by a previous search — is never
     overridden by a remembered one. The nested per-room detail (roomsDetail) is
     dropped exactly as it is on any search URL; it is a booking-flow value, not
     something the results list reads, and the card keeps the full copy itself. */
  function restoreUrlFromStore(service) {
    if (typeof JPSearchStore === 'undefined') return;
    if (service !== 'flights' && service !== 'hotels') return;
    if ([...new URLSearchParams(location.search).keys()].length) return;
    const saved = JPSearchStore.load(service);
    if (!saved) return;
    const qs = new URLSearchParams(
      Object.entries(saved).filter(([, v]) =>
        v !== '' && v !== null && v !== undefined && typeof v !== 'object')
    );
    if (![...qs.keys()].length) return;
    history.replaceState(null, '', location.pathname + '?' + qs.toString());
  }

  async function init() {
    const service = document.body.dataset.spService;
    if (ready || !service) return;
    ready = true;
    /* A remembered search, rebuilt into the URL before anything reads it, so the
       one seedFromUrl() path below serves a restored search and a fresh one
       identically. Does nothing when the URL already carries a search. */
    restoreUrlFromStore(service);
    /* Before bind() and before the panel mounts, so the controls render
       already holding the criteria rather than being corrected afterwards. */
    const seeded = seedFromUrl();
    state.seededFromUrl = seeded;
    bind();
    /* Card-shaped placeholders while the catalogue loads. The sample data is
       instant, so this is usually a single frame — but it is the same await a
       real endpoint will sit behind, and an empty grid reads as "nothing
       here" rather than "not yet". */
    showSkeleton();
    /* The date strip is drawn from the criteria alone, so it can be up before
       the schedule is — one less thing that arrives late. The offers strip is
       deliberately NOT awaited: it is a network call for a decoration, and a
       slow coupon table must not hold up the flights. */
    if (service === 'flights') { initFlex(); renderDateStrip(); renderFlexControl(); renderOffers(); }
    await loadCatalogue(service);
  }

  /** Fetch and render one product's catalogue. Separate from init() so the
   *  error state's "Try again" can run it again without re-seeding the URL or
   *  binding a second set of listeners to every control on the page. */
  /* A thin, unmissable bar shown ONLY when the active supplier is the mock
     provider, so mock inventory is never mistaken for real availability. It is
     self-contained (created once, toggled by provider) and does nothing on the
     real demo/catalogue/TBO paths. */
  /* The hero "Sample schedule"/"Sample rates" badge must tell the truth about
     the active provider:
       - mock     -> sample-grade data, relabel "Sample supplier data";
       - a real live supplier (tbo/duffel) -> NOT sample, hide the badge;
       - demo / catalogue (the default) -> keep the original sample label.
     Reused for both the flights hero (re-rendered per search) and the hotels
     badges (static), so one rule governs every ".tx-sample". */
  function applySupplierBadge(badge, service, sampleText) {
    if (!badge) return;
    if (!badge.dataset.was) badge.dataset.was = badge.textContent;
    const td = (typeof TravelData !== 'undefined') ? TravelData : null;
    const provider = (td && td.provider) ? td.provider(service) : null;
    /* Key off the PROVIDER NAME, not isSample(): catalogue hotels run with the
       live flag on yet are still "Sample rates", so only a genuinely live
       supplier (tbo/duffel) hides the badge. demo/catalogue (the defaults) and
       an unknown provider keep their original label untouched. */
    if (provider === 'mock') {
      badge.hidden = false;
      badge.textContent = 'Sample supplier data';
    } else if (provider === 'tbo') {
      badge.hidden = true;                                   // real live supplier — not "sample"
    } else {
      badge.hidden = false;
      badge.textContent = sampleText || badge.dataset.sample || badge.dataset.was;   // demo / catalogue default — unchanged
    }
  }

  function markSupplierMode(service) {
    /* Relabel/hide every sample badge on the page to match the provider. */
    document.querySelectorAll('.tx-sample').forEach(b => applySupplierBadge(b, service));
    const isMock = typeof TravelData !== 'undefined' && TravelData.isMock && TravelData.isMock(service);
    let bar = document.getElementById('jwMockBar');
    if (!isMock) { if (bar) bar.remove(); return; }
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'jwMockBar';
      bar.setAttribute('role', 'status');
      bar.style.cssText = 'position:sticky;top:0;z-index:2000;background:#7c2d12;color:#fff;'
        + 'font:600 13px/1.4 system-ui,sans-serif;text-align:center;padding:8px 14px;';
      document.body.insertBefore(bar, document.body.firstChild);
    }
    bar.textContent = 'Sample supplier data (mock mode) — not real inventory. '
      + 'Set FLIGHT_SUPPLIER/HOTEL_SUPPLIER=tbo with live credentials for real results.';
  }

  async function loadCatalogue(service) {
    try {
      if (service === 'flights') {
        mountSearch();
        /* ONE path, whether the criteria arrived in the URL from the landing
           page or are this page's own defaults: skeleton, fetch, render. A
           second "just render the schedule" branch is how the first paint and
           a later search ended up looking different. */
        await runFlightSearch();
        markSupplierMode('flights');
        /* HOW THE SEAM IS HIDDEN.

           The hero above is pixel-identical to the landing page's — same nav,
           same video, same heading, same card in the same place — so arriving
           here looks like nothing happened, and the results would be a screen
           below the fold. Scrolling to them once they exist is what turns that
           into "the content beneath the hero changed": the page the traveller
           left is on screen for a moment, then moves up to reveal what they
           asked for. Only when they actually searched — a bare visit to this
           page should land on the hero like any other. */
        if (state.seededFromUrl) revealResults();
      } else if (service === 'hotels') {
        /* Pass the stay criteria so a live supplier (TBO/mock) can search the
           chosen destination. The catalogue endpoint ignores these params and
           returns every property as before, so this is safe either way. */
        const rows = await TravelData.hotels({
          destination: state.dest || '',
          check_in: state.checkIn || '',
          check_out: state.checkOut || '',
          adults: Number(state.adults) || Number(state.guests) || 2,
          children: Number(state.children) || 0,
          child_ages: state.childAges && state.childAges.length
            ? JSON.stringify(state.childAges) : '',
          rooms: Number(state.rooms) || 1,
          pax_rooms: state.roomsDetail && state.roomsDetail.length
            ? JSON.stringify(state.roomsDetail) : '',
        });
        allHotels = rows;
        /* Started, not awaited: the saved set is a decoration on cards that
           should render at once, and a slow wishlist must not hold the grid. */
        if (typeof Wishlist !== 'undefined') {
          Wishlist.init().then(() => Wishlist.refresh());
        }
        mountHotelSearch(rows);
        /* The hero card, after the panel: both register against the same
           state, and the card is the one a traveller actually sees first. */
        mountHotelCard(rows);
        /* Panel before grid: it derives the options and reconciles anything the
           URL asked for against what actually came back, so the first paint of
           the list is already the filtered one. */
        renderHotelFilters();
        renderHotels(rows);
        renderHotelSummary();
        watchHotelSummary();
        markSupplierMode('hotels');
        if (state.seededFromUrl) revealResults();
      } else if (service === 'cruises') {
        renderCruises(await TravelData.cruises());
      } else if (service === 'packages') {
        const rows = await TravelData.packages({ category: pkgCategory() });
        await mountPackageSearch(rows);
        /* The hero card, after the panel: both register against the same
           state, and the card is the one a traveller sees first. */
        mountPackageCard(rows);
        /* The same progress bar Flights and Hotels draw — a traveller booking
           a package could not see where they were at all before this. */
        renderStepper('packages');
        renderPackages(rows);
      }
    } catch (err) {
      showLoadError(err, service);
    }
  }

  /* ---------------------------------------------------------------------
     When the catalogue does not arrive

     WHY THIS IS FOUR MESSAGES AND NOT ONE. "Something went wrong" tells the
     traveller nothing they can act on. Whether the connection dropped, the
     request took too long, or the server answered with an error decides
     whether retrying is worth their time — and only the first is something
     they can fix themselves. TravelData tags the error with `kind`; this
     turns each into words plus the one or two buttons that actually help.
     --------------------------------------------------------------------- */
  /* `icon` is a jp-icons NAME now, not raw path data. It was a single <path>
     each, which is why the network error drew a crossed-out wifi as one
     continuous stroke and the timeout drew a clock with no ring around it. */
  const LOAD_ERRORS = {
    network: {
      icon: 'triangleAlert',
      title: 'No connection',
      body: 'Your device appears to be offline, so we could not reach our servers. Check the connection and try again.',
    },
    timeout: {
      icon: 'clock3',
      title: 'This is taking longer than it should',
      body: 'The request timed out before anything came back. It is usually a passing thing — trying again often works.',
    },
    http: {
      icon: 'triangleAlert',
      title: 'We could not load these results',
      body: 'Our servers answered with an error. Nothing is wrong with your search — please try again in a moment.',
    },
  };

  function errorStateHtml(kind, opts) {
    const e = LOAD_ERRORS[kind] || LOAD_ERRORS.http;
    const modify = (opts && opts.modify) ? `
      <button type="button" class="tx-btn tx-btn-ghost" data-tx-modify>Modify search</button>` : '';
    return `<div class="tx-state" role="alert">
      ${typeof JPIcon !== 'undefined' ? JPIcon.html(e.icon, { className: 'tx-state-art' }) : ''}
      <b>${esc(e.title)}</b>
      <p>${esc(e.body)}</p>
      <div class="tx-empty-acts">
        <button type="button" class="tx-btn tx-btn-primary" data-tx-retry>Try again</button>
        ${modify}
      </div>
    </div>`;
  }

  function showLoadError(err, service) {
    if (service === 'hotels' && typeof HotelResults !== 'undefined' && HotelResults.owns()) {
      const grid = $('txHotelGrid');
      if (grid) grid.innerHTML = '';
      HotelResults.error();
      console.error('[explore] load failed', service, err);
      return;
    }
    const host = $('txFlightList') || $('txHotelGrid') || $('txCruiseGrid') || $('txPackageGrid');
    /* Offline is worth trusting over the thrown kind: a browser that knows it
       has no network says so more reliably than a failed fetch can. */
    const kind = (navigator.onLine === false) ? 'network' : ((err && err.kind) || 'http');
    if (host) {
      host.innerHTML = errorStateHtml(kind, { modify: service === 'flights' || service === 'hotels' });
      const retry = host.querySelector('[data-tx-retry]');
      if (retry) retry.addEventListener('click', () => {
        /* `ready` is what stops init() running twice; reload the catalogue
           directly instead, so a retry does not re-bind every listener. */
        showSkeleton();
        loadCatalogue(service);
      });
    }
    /* Still logged: a 500 is our problem to find, whatever the page says. */
    console.error('[explore] load failed', service, err);
  }

  return { init, state };
})();

document.addEventListener('DOMContentLoaded', TravelExplore.init);
/* The scripts are at the end of <body>, so DOMContentLoaded may already have
   fired by the time this runs. */
if (document.readyState !== 'loading') TravelExplore.init();
