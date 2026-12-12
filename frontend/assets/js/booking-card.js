'use strict';
/* ===========================================================================
   booking-card.js — the hero search card, rendered once and used everywhere.
   ===========================================================================
   WHY THIS IS A MODULE AND NOT MARKUP IN index.html

   The card now exists on TWO pages: the landing page, and the Flights page,
   which is a continuation of it rather than a different layout. Two copies of
   this markup would have disagreed within a week — and the whole point of the
   Flights page looking like the landing page is that the card is not merely
   similar but the SAME control, holding the same criteria.

   IT RENDERS SYNCHRONOUSLY, DURING PARSE. index.html calls render() from an
   inline <script> sitting where the card goes, so the DOM exists by the time
   app.js runs at the bottom of the page and its handlers (voice search, the
   auth gate, the account center) still find `.search-panel`, `.search-go` and
   the field ids exactly where they were.

   IT CARRIES THE PRODUCT TABS, AND SWITCHING THEM DOES NOT NAVIGATE. Flights,
   Hotels, Cruises and Tour Packages sit above the fields; clicking one swaps
   the panel underneath in place and changes nothing else on the page. That is
   a SEARCH control, not navigation — it decides what is being searched for,
   the same way the trip type decides what a flight search means. Navigation
   happens on Search, through the host page's handler. See PANELS and TABS.

   WHAT IT OWNS: the markup of one product panel, the hero video that goes with
   it, the date fields, the swap button, the trip type, the return-route mirror
   and the passenger popup. WHAT IT DOES NOT: which product is being searched,
   where a search goes, and whether the traveller is allowed to run one. Those
   are the host page's business and arrive through render()'s `tab` option and
   setSearchHandler() — which is why the landing page can put an auth gate in
   front of a search while the Flights page just re-renders its list in place.

   PASSENGER RULES LIVE IN pax-selector.js, not here. See its header for the
   four rules and why the caps intersect.
   =========================================================================== */

const BookingCard = (function () {

  const esc = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  const $ = id => document.getElementById(id);

  /* Local midnight, not toISOString() — that converts to UTC first, and in IST
     (the timezone this site is built for) local midnight is still yesterday in
     UTC, so every default date landed a day early. */
  function isoDay(d) {
    return d.getFullYear() + '-'
      + String(d.getMonth() + 1).padStart(2, '0') + '-'
      + String(d.getDate()).padStart(2, '0');
  }

  /** N days after an ISO day, as an ISO day. */
  function addDays(iso, n) {
    if (!iso) return '';
    const d = new Date(iso + 'T00:00:00');
    d.setDate(d.getDate() + n);
    return isoDay(d);
  }

  const TRIPS = [
    { id: 'oneway', label: 'One Way' },
    { id: 'round',  label: 'Round Trip' },
    { id: 'multi',  label: 'Multi City' },
  ];

  const CABINS = ['Economy', 'Premium Economy', 'Business', 'First'];

  const state = {
    tab: 'flights',
    trip: 'oneway',
    /* The special fare, carried into flightCriteria() as `fare`. */
    fare: 'regular',
    hotelMode: 'rooms',
    /* The landing page's dressing (render opts.premium): field icons, the
       Search button in the flights row, the benefits strip. Markup only —
       the fields, their ids, handlers and validation are the same card. */
    premium: false,
    /* The landing card's eleven-service strip (render opts.services). */
    services: false,
  };

  /** A field's leading glyph on the premium card; nothing elsewhere. */
  const fieldIcon = name => state.premium
    ? '<i data-jp-icon="' + name + '" class="fld-ic" aria-hidden="true"></i>' : '';

  let pax = null;            // the PaxSelector instance, one for every trip type
  let rooms = null;          // the RoomsSelector instance, standard hotel mode
  let searchHandler = null;  // set by the host page
  let root = null;           // the .search-card element
  /* TRUE only for the landing page's card — the one mount that is the page's
     own content rather than an editor opened over a results list. It is the
     only card whose open tab is a preference worth remembering; a results page
     always opens on its own product. Set in render() from the absence of any
     seed, and read by activateTab() before it persists a tab. */
  let landingScope = false;
  let wantFocus = false;     // opened by a header product link: bring the card into view

  /* ---------------------------------------------------------------------
     Markup
     --------------------------------------------------------------------- */
  /* CalendarDays, from jp-icons. It was drawn here with a bare rectangle and
     three strokes, which is a calendar with no dates on it. */
  const calIcon = '<i data-jp-icon="calendarDays" class="cal-icon"></i>';

  /** `area` is the named grid area the flights row places this field in
   *  (booking-card.css). The hotels panel uses main.css's plain column
   *  template and passes none, so it gets no attribute rather than a
   *  placeholder one that the CSS would then have to ignore. */
  /** `attr` names WHICH grid the area belongs to — the flights row places its
   *  cells by data-fg, the hotels row by data-hf, and a date field is used by
   *  both. Passing the attribute in beats emitting both and letting each grid
   *  ignore the one it does not use. */
  const dateField = (id, label, area, attr) =>
    '<div class="field field-date"' + (area ? ' data-' + (attr || 'fg') + '="' + area + '"' : '') + '>'
    + '<label for="' + id + '">' + esc(label) + '</label>'
    + '<input id="' + id + '" class="date-display" placeholder="Add date" readonly>'
    + '<input type="date" class="date-native" aria-hidden="true" tabindex="-1">'
    + calIcon
    + '</div>';

  /** A return-leg airport box. Readonly and marked as mirrored rather than
   *  disabled: a disabled input is skipped by the tab order and by most screen
   *  readers, and the traveller still needs to be able to READ where they are
   *  coming back from. */
  const mirrorField = (id, label, area) =>
    '<div class="field field-mirrored" data-fg="' + area + '">'
    + '<label for="' + id + '">' + esc(label) + '</label>'
    + '<input id="' + id + '" readonly aria-readonly="true" tabindex="0"'
    + ' aria-describedby="fMirrorNote">'
    + '</div>';

  /* ONE airport box, one swap button, one date box — built here and used by
     every trip type. Multi city rows are not a second implementation of the
     route controls; they are these, with different ids.

     `role` is 'from' or 'to', and it is what the swap button looks for inside
     its own [data-swap-scope]. Naming the pair by role rather than by id is why
     a single handler can swap the outbound row AND any multi-city leg without
     knowing which one it is sitting in. */
  const airportField = (id, label, role, value, placeholder, area) =>
    '<div class="field field-airport"' + (area ? ' data-fg="' + area + '"' : '') + '>'
    + fieldIcon('mapPin')
    + '<label for="' + id + '">' + esc(label) + '</label>'
    + '<input id="' + id + '" data-swap-' + role + '="1"'
    + ' value="' + esc(value || '') + '"'
    + ' data-key="' + esc(codeFrom(value)) + '"'
    + ' placeholder="' + esc(placeholder) + '" autocomplete="off"'
    /* The combobox contract SearchWidgets.mountAutocomplete expects: it writes
       aria-expanded and aria-activedescendant, and paints into `${id}List`. */
    + ' role="combobox" aria-autocomplete="list" aria-expanded="false"'
    + ' aria-controls="' + id + 'List">'
    + '<div class="tx-ap-list" id="' + id + 'List" role="listbox"'
    + ' aria-label="' + esc(label) + ' suggestions" hidden></div>'
    /* The airport line under the city, as the reference draws it. Filled by
       paintSubLabels() from the airports table — never typed in, so it cannot
       disagree with the code the field actually holds. */
    + '<span class="fld-sub" data-sub-for="' + id + '" aria-hidden="true"></span>'
    + '</div>';

  /* THE SECOND LINE IN EVERY CELL, from data the card already holds.

     The reference prints the airport under the city ("DEL, Delhi Airport
     India") and the weekday under the date ("Thursday"). The airports table
     carries a code, a city and a country but NOT an airport's proper name —
     so this line used to read "DEL, Delhi India" and settle for it. It now
     asks JPAirports.describe, which consults the wider reference too and has
     the proper names, and a code NO table knows still prints nothing rather
     than a guess. The weekday is derived from the date input's own value.

     Called after every repaint and on every change, because both lines follow
     fields the traveller can edit. */
  function paintSubLabels() {
    if (!root) return;
    root.querySelectorAll('.fld-sub[data-sub-for]').forEach(el => {
      const src = root.querySelector('#' + el.dataset.subFor);
      if (!src) { el.textContent = ''; return; }

      if (src.type === 'date' || src.dataset.native === 'date' || /Dep|Ret|date/i.test(src.id)) {
        const v = src.value || src.dataset.value || '';
        const d = /^\d{4}-\d{2}-\d{2}$/.test(v) ? new Date(v + 'T00:00:00') : null;
        el.textContent = d && !isNaN(d)
          ? d.toLocaleDateString('en-IN', { weekday: 'long' }) : '';
        return;
      }

      const code = (src.dataset.key || codeFrom(src.value) || '').toUpperCase();
      /* `describe` guarded, not just `JPAirports`: these two files change
         together and are cache-busted together, but a browser holding one
         new and one old is a real state and a TypeError here would take the
         whole card's repaint down with it. Without it, this line falls back
         to the table and reads exactly as it always did. */
      const describe = (typeof JPAirports !== 'undefined' && JPAirports.describe)
        ? JPAirports.describe
        : c => (((typeof JPAirports !== 'undefined' && JPAirports.TABLE) || {})[c] || null);
      const a = code ? describe(code) : null;
      /* THE AIRPORT'S PROPER NAME when one is known — "HYD, Rajiv Gandhi
         International Airport", which is what the reference prints and what
         the paragraph above says this line could not do. It still cannot come
         from the table beside it; JPAirports.describe answers from the wider
         reference as well now, and still returns nothing rather than a guess
         for a code no table knows. Where that reference is not loaded, every
         line here reads exactly as it did before. */
      el.textContent = !a ? ''
        : a.airportName ? code + ', ' + a.airportName
        : code + ', ' + a.city + (a.country ? ' ' + a.country : '');
    });
  }

  const swapButton = area =>
    '<button class="swap-btn" type="button"' + (area ? ' data-fg="' + area + '"' : '')
    + ' aria-label="Swap origin and destination">'
    + '<span data-jp-icon="swap" class="jpi-field"></span></button>';

  /* SELECT A SPECIAL FARE — the five categories the reference names.

     THE AXIS IS REAL. flight-filters.js already models it as `fareCategory`
     and renders a filter for it the day results carry the field; this control
     is what sets it, and the value rides along in the search criteria as
     `fare`, so nothing new has to be invented on the results side.

     THIS IS A SEARCH PREFERENCE, NOT A PASSENGER-LEVEL SELECTION. It only sets
     the `fare` value carried in the search criteria; it does not choose a
     per-passenger Special Fare and does not change a price at checkout. The
     ACTUAL Product D Special Fares selection is per passenger on the Traveller
     Details step (see bkfSpecialFareField in booking-products.js), which the
     server validates and prices.

     Earlier this list also advertised "Armed Forces" and "Marine Fare" with a
     fabricated "Up to ₹600 off" — categories Product D v1 does NOT support and a
     discount nothing applies. Those were removed, and the remaining sub-lines no
     longer claim a specific discount, so the search tiles cannot mislead. v1
     supports Student and Senior only (validated per passenger server-side). */
  const SPECIAL_FARES = [
    { id: 'regular', label: 'Regular',        note: 'Regular fares',        icon: 'circleDot' },
    { id: 'student', label: 'Student',        note: 'Search student fares', icon: 'graduationCap' },
    { id: 'senior',  label: 'Senior Citizen', note: 'Search senior fares',  icon: 'userRound' },
  ];

  function specialFaresHtml() {
    const tiles = SPECIAL_FARES.map(f =>
      '<button type="button" class="hr-fare' + (f.id === state.fare ? ' is-on' : '') + '"'
      + ' data-fare="' + f.id + '" aria-pressed="' + (f.id === state.fare) + '">'
      + '<i data-jp-icon="' + f.icon + '" class="jpi-filter"></i>'
      + '<span class="hr-fare-txt"><b>' + esc(f.label) + '</b>'
      + '<span>' + esc(f.note) + '</span></span></button>').join('');

    /* QUICK TOOLS WERE REMOVED HERE. Two of the three (Price Alerts, Flight
       Status) had no feature behind them and answered a click with "not
       available yet"; the third only re-opened the departure date picker that
       is already one field above. The row cost a third of the card's height to
       offer nothing the card could not already do. */
    return '<div class="hr-fares">'
      + '<div class="hr-fares-group">'
      + '<span class="hr-fares-lab">Select a special fare</span>'
      + '<div class="hr-fare-row" role="group" aria-label="Special fare">' + tiles + '</div>'
      + '</div></div>';
  }

  function flightsPanel() {
    const trip = TRIPS.map(t =>
      '<button type="button" class="trip-type' + (t.id === state.trip ? ' is-on' : '') + '"'
      + ' role="radio" aria-checked="' + (t.id === state.trip) + '"'
      + ' tabindex="' + (t.id === state.trip ? '0' : '-1') + '"'
      + ' data-trip="' + t.id + '">' + esc(t.label) + '</button>').join('');

    const cabin = CABINS.map(c => '<option>' + esc(c) + '</option>').join('');

    return panelOpen('flights')
      /* First control in the PANEL, before any field — the trip type decides
         what the rest of the row even means. The product tabs sit above the
         panel, outside it, because they choose which panel this is. */
      + '<div class="trip-types" role="radiogroup" aria-label="Trip type">' + trip + '</div>'

      /* data-swap-scope pairs the swap button with the two boxes it belongs
         to. Every multi-city row declares its own, which is what lets one
         handler serve all of them. */
      + '<div class="search-fields flight-grid" data-trip-fields data-swap-scope>'
      + airportField('fFrom', 'From Airport', 'from', 'Hyderabad (HYD)', 'City or airport', 'from')
      + swapButton('swap')
      + airportField('fTo', 'To Airport', 'to', 'Delhi (DEL)', 'Where to?', 'to')
      + dateField('fDep', 'Departure', 'dep')

      /* Return leg. Present in the DOM for every trip type so the row keeps
         its shape; one way disables the date and hides the two mirrored
         airports rather than collapsing the column. */
      + mirrorField('fRetFrom', 'Return From', 'rfrom')
      + '<div class="mirror-mark" data-fg="mirror" aria-hidden="true">'
      + '<i data-jp-icon="arrowLeftRight"></i></div>'
      + mirrorField('fRetTo', 'Return To', 'rto')
      + dateField('fRet', 'Return', 'ret')
      + '</div>'

      /* MULTI CITY. The route rows live here; Passengers and Cabin do NOT —
         they are the same two DOM nodes as the row above, relocated by
         paintTrip(). One itinerary has one party and one cabin, and moving the
         real elements rather than rendering a second pair is what guarantees
         the value cannot differ between trip types. */
      + '<div class="mc" data-trip-multi hidden>'
      + '<div class="mc-routes" id="mcRoutes"></div>'
      + '<div class="mc-actions">'
      + '<button type="button" class="mc-add" id="mcAdd">'
      + '<i data-jp-icon="plus"></i>Add Another City</button>'
      + '<p class="mc-limit" id="mcLimit" role="status"></p>'
      + '</div>'
      + '<div class="mc-party" id="mcParty"></div>'
      + '</div>'

      /* The party. Rendered once, here, and moved into .mc-party for multi
         city — never duplicated. */
      + '<div class="field field-pax" data-fg="pax" id="fPaxField"></div>'
      + '<div class="field" data-fg="cabin" id="fCabinField">' + fieldIcon('armchair')
      + '<label for="fCabin">Cabin</label>'
      + '<select id="fCabin">' + cabin + '</select></div>'
      /* The premium card's Search button sits here, at the end of the second
         row — the card's ONE button, moved in by placeGo(), not a copy. */
      + (state.premium ? '<div class="field-go" data-fg="go"></div>' : '')

      /* The special-fare row, under the fields — where the reference puts it,
         and inside the flights panel because it is about flights and nothing
         else. */
      + specialFaresHtml()
      + '</div>';
  }

  /* ---------------------------------------------------------------------
     Hotels

     TWO MODES, ONE SET OF COMMON FIELDS. "Up to 4 Rooms" is a search that ends
     on a results page; "Group Deals" is an enquiry that ends in an inbox. They
     are different enough to need different validation and different submission,
     and alike enough that Destination, Check-in and Check-out must survive a
     switch between them — so those three are rendered ONCE, outside either
     mode's block, and only the mode-specific fields are toggled. Re-rendering
     the panel per mode is what would lose them.
     --------------------------------------------------------------------- */
  const HOTEL_MODES = [
    { id: 'rooms', label: 'Up to 4 Rooms' },
    { id: 'group', label: 'Group Deals' },
  ];

  /* The ceiling on a group enquiry. Configurable because it is a commercial
     policy, not a technical limit — nothing breaks at 21, the desk just has to
     be willing to quote it. */
  const MAX_GROUP_ROOMS = 20;
  const MAX_GROUP_GUESTS = 200;

  const textField = (id, label, area, opts) => {
    opts = opts || {};
    return '<div class="field" data-hf="' + area + '">'
      + '<label for="' + id + '">' + esc(label)
      + (opts.optional ? ' <span class="field-optional">optional</span>' : '') + '</label>'
      + '<input id="' + id + '" type="' + (opts.type || 'text') + '"'
      + (opts.mode ? ' inputmode="' + opts.mode + '"' : '')
      + (opts.autocomplete ? ' autocomplete="' + opts.autocomplete + '"' : '')
      + ' placeholder="' + esc(opts.placeholder || '') + '"></div>';
  };

  const numberField = (id, label, area, value, min, max) =>
    '<div class="field" data-hf="' + area + '">'
    + '<label for="' + id + '">' + esc(label) + '</label>'
    + '<input id="' + id + '" type="number" inputmode="numeric"'
    + ' value="' + value + '" min="' + min + '" max="' + max + '" step="1"></div>';

  function hotelsPanel() {
    const modes = HOTEL_MODES.map(m =>
      '<button type="button" class="trip-type' + (m.id === state.hotelMode ? ' is-on' : '') + '"'
      + ' role="radio" aria-checked="' + (m.id === state.hotelMode) + '"'
      + ' tabindex="' + (m.id === state.hotelMode ? '0' : '-1') + '"'
      + ' data-hmode="' + m.id + '">' + esc(m.label) + '</button>').join('');

    return panelOpen('hotels')
      + '<div class="trip-types" role="radiogroup" aria-label="Hotel booking type">' + modes + '</div>'

      /* Common to both modes — never re-rendered, so switching cannot lose
         what is already typed into them. */
      + '<div class="search-fields hotel-grid" data-hotel-fields>'
      + '<div class="field field-airport" data-hf="dest">'
      + '<label for="hDest">Destination</label>'
      + '<input id="hDest" placeholder="City, area, hotel or resort" autocomplete="off"'
      + ' data-key="" role="combobox" aria-autocomplete="list" aria-expanded="false"'
      + ' aria-controls="hDestList">'
      + '<div class="tx-ap-list" id="hDestList" role="listbox"'
      + ' aria-label="Destination suggestions" hidden></div></div>'
      + dateField('hIn', 'Check-in', 'in', 'hf')
      + dateField('hOut', 'Check-out', 'out', 'hf')
      /* Read-only, derived from the two dates. It is the one number a guest
         checks before anything else, and making them count it is rude. */
      + '<div class="field field-nights" data-hf="nights">'
      + '<label for="hNights">Nights</label>'
      + '<output class="nights-out" id="hNights">&mdash;</output></div>'

      /* Standard mode */
      + '<div class="field field-pax" data-hf="rooms" id="hRoomsField"></div>'

      /* Group mode */
      + numberField('hGroupRooms', 'Rooms', 'grooms', 5, 1, MAX_GROUP_ROOMS)
      + numberField('hGroupGuests', 'Expected guests', 'gguests', 10, 1, MAX_GROUP_GUESTS)
      + '</div>'

      /* Group mode only: who to quote back to. */
      + '<div class="hotel-group" data-hotel-group hidden>'
      + '<p class="hotel-group-lead">Parties over four rooms are quoted by hand. '
      + 'Tell us how to reach you and the desk will come back with a price.</p>'
      + '<div class="search-fields hotel-contact">'
      + textField('hName', 'Full name', 'name', { autocomplete: 'name', placeholder: 'Your name' })
      + textField('hEmail', 'Email address', 'email', { type: 'email', autocomplete: 'email', placeholder: 'you@example.com' })
      + textField('hPhone', 'Phone number', 'phone', { type: 'tel', mode: 'tel', autocomplete: 'tel', placeholder: '+91 12345 67890' })
      + textField('hCompany', 'Company / organisation', 'company', { autocomplete: 'organization', placeholder: 'If you are booking for one', optional: true })
      + '<div class="field" data-hf="notes"><label for="hNotes">Special requests '
      + '<span class="field-optional">optional</span></label>'
      + '<textarea id="hNotes" rows="2" placeholder="Meeting space, airport transfers, dietary needs…"></textarea></div>'
      + '</div></div>'
      + '</div>';
  }

  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June',
                  'July', 'August', 'September', 'October', 'November', 'December'];

  const monthOptions = selected =>
    MONTHS.map(m => '<option' + (m === selected ? ' selected' : '') + '>' + m + '</option>').join('');

  function cruisesPanel() {
    return panelOpen('cruises')
      + '<div class="search-fields cols-5">'
      + '<div class="field"><label for="crType">Cruise Type</label><select id="crType">'
      + '<option>Goa Cruise</option><option>Kerala Backwater Cruise</option>'
      + '<option>Singapore Cruise</option><option>Dubai Cruise</option></select></div>'
      + '<div class="field"><label for="crMonth">Month</label><select id="crMonth">'
      + monthOptions('July') + '</select></div>'
      + '<div class="field"><label for="crDur">Duration</label><select id="crDur">'
      + '<option>2 Days</option><option>3 Days</option><option>5 Days</option>'
      + '<option>7 Days</option></select></div>'
      + '<div class="field"><label for="crTrav">Travellers</label><input id="crTrav" value="2 Adults"></div>'
      + '</div></div>';
  }

  function packagesPanel() {
    return panelOpen('packages')
      + '<div class="search-fields cols-3">'
      + '<div class="field"><label for="pType">Tour Package Type</label><select id="pType">'
      /* CASINO IS NOT A TOUR PACKAGE TYPE ANY MORE. It was the only trace of a
         gaming product anywhere in this codebase, sitting in a dropdown on the
         holiday panel; gaming is its own shelf and its own tab now, so leaving
         it here would be two doors to one product, one of which searches the
         wrong category. */
      + '<option>Domestic Tour Package</option>'
      + '<option>International Tour Package</option>'
      + '<option>Pilgrimage Tour Package</option></select></div>'
      + '<div class="field"><label for="pMonth">Month</label><select id="pMonth">'
      + monthOptions('July') + '</select></div>'
      + '</div></div>';
  }

  /* Gaming Tour Packages is an ENQUIRY now, not a search — a casino trip is
     quoted by hand (visas, table limits and property relationships vary too
     much for a live price), so there is no destination/date/time to collect
     here any more. The tab click is intercepted before it ever reaches
     activateTab() (see goToTab and the click handler below) and sent straight
     to gaming-packages.html, which is the enquiry form itself.

     THIS PANEL IS A FALLBACK, NOT THE NORMAL PATH. Every ordinary click or
     keypress redirects before this is ever shown; it exists only so that
     activateTab('gaming') — called some other way this file has not
     anticipated — still lands on something true rather than a crash or a
     stale search form. 'gaming' is deliberately absent from SEARCHABLE, so
     the card's own Search button is hidden here exactly as it is for every
     other enquiry-only tab (see paintSearchButton). */
  function gamingPanel() {
    return panelOpen('gaming')
      + '<div class="search-fields cols-gaming">'
      + '<p class="search-enquiry-note">Gaming Tour Packages are arranged by our desk, one traveller at '
      + 'a time. <a href="/gaming-packages">Open the enquiry form</a> to tell us where and when you '
      + 'want to go.</p>'
      + '</div></div>';
  }

  /* VISA IS A MANUAL ENQUIRY, NOT A SEARCH.
     There is no visa booking backend and no visa API: /visa explains the
     options for a destination and takes an enquiry that the visa desk handles
     by hand. So this panel asks the two things the Visa page opens with —
     where, and how many travellers — and its own button NAVIGATES to /visa
     with them. 'visa' is deliberately absent from SEARCHABLE, so the card's
     Search button is hidden here (see paintSearchButton) and submit() can
     never send a visa "search" to the host page's handler.
     VISA_DESTS is the no-network fallback; once the panel exists it is
     replaced by the live list from /api/visa/catalogue (what the visa desk
     has switched on in the Admin Portal). An unknown slug simply opens the
     Visa landing page. */
  const VISA_DESTS = [
    ['singapore', 'Singapore'], ['uae', 'Dubai (UAE)'], ['thailand', 'Thailand'],
    ['indonesia', 'Bali (Indonesia)'], ['maldives', 'Maldives'], ['malaysia', 'Malaysia'],
    ['sri-lanka', 'Sri Lanka'], ['uk', 'United Kingdom'], ['france', 'France'],
    ['usa', 'United States'], ['australia', 'Australia'],
  ];
  function visaPanel() {
    let trav = '';
    for (let i = 1; i <= 9; i++) trav += '<option value="' + i + '">' + i + (i === 1 ? ' Traveller' : ' Travellers') + '</option>';
    return panelOpen('visa')
      + '<div class="search-fields cols-3 bc-visa-fields">'
      + '<div class="field"><label for="vDest">Visa for</label><select id="vDest">'
      + '<option value="">Choose a country</option>'
      + VISA_DESTS.map(d => '<option value="' + d[0] + '">' + esc(d[1]) + '</option>').join('')
      + '</select></div>'
      + '<div class="field"><label for="vTrav">Travellers</label><select id="vTrav">' + trav + '</select></div>'
      + '<div class="field bc-visa-go-cell"><a class="bc-enquire-go bc-visa-go" href="/visa" data-visa-go>'
      + 'Check Visa Options</a></div>'
      + '</div>'
      + '<p class="bc-visa-note">Our visa desk reviews every enquiry by hand. Approval is decided by the destination country.</p>'
      + '</div>';
  }

  /* THE PRODUCT TABS, AND WHY ALL FOUR PANELS ARE BUILT.

     The card opens with a Flights / Hotels / Cruises / Tour Packages strip and
     every panel is in the DOM behind it, one of them `.active`. It is not the
     header's product nav wearing a different hat: the header NAVIGATES — a
     click there loads that product's page — while these tabs change what the
     card in front of you is asking about, on the page you are already on, with
     nothing else disturbed. A traveller who came to compare a flight and a
     hotel for the same weekend should not lose the page to find out.

     ALL FOUR ARE BUILT, NOT LAZILY. The panels carry mounted sub-controls —
     the passenger popup hangs off #fPaxField, the rooms-and-guests popover off
     #hRoomsField — and those are created once in render(). Building a panel
     later would mean re-running that mount, and a half-built card is how the
     Rooms selector ends up missing on the second visit to the Hotels tab.
     Four panels is a few hundred bytes of markup; correctness is worth more.

     `tab` at mount still decides which one OPENS — render(host,{tab:'hotels'})
     — so the Hotels page opens on Hotels. It no longer decides which ones
     EXIST. */
  /* A PANEL FOR A PRODUCT THAT CANNOT BE SEARCHED YET.

     The supplied reference draws nine product tabs. Four of them — Villas &
     Homestays, Trains, Buses and Cabs — have no catalogue, no search endpoint
     and no results page anywhere in this application, and Visa has a page but
     no search panel.

     They are drawn, because the reference draws them and the business asked
     for them. What they must not do is imitate a search: a From/To/Date form
     with a Search button that cannot answer is worse than no tab at all,
     because the traveller only finds out after filling it in. So the panel
     says plainly that the product is arranged by the team, and its button goes
     to the enquiry route that already exists rather than to a search that does
     not. When a real panel is built, it replaces the entry in PANELS below and
     nothing else changes. */
  function enquiryPanel(id, blurb, href, cta) {
    return panelOpen(id)
      + '<div class="bc-enquire">'
      + '<p>' + esc(blurb) + '</p>'
      + '<a class="bc-enquire-go" href="' + esc(href) + '">' + esc(cta) + '</a>'
      + '</div></div>';
  }

  /* FOUR PANELS, ALL OF THEM SEARCHES.
     -----------------------------------------------------------------------
     Villas, Trains, Buses, Cabs and Visa opened an enquiryPanel() — a sentence
     and a link, because none of them has a booking backend. Five of nine tabs
     that could not be searched is a product strip advertising things the site
     cannot sell, and the nav carried the same six (hero-shell.js's LINKS).
     They are withdrawn together.

     enquiryPanel() IS DELIBERATELY KEPT even though nothing calls it: it is
     the honest shape for a product that is coming, and the next one will want
     it. cruisesPanel() is kept on the same terms and has been unused since
     Cruise left this list. */
  const PANELS = {
    flights: flightsPanel,
    hotels: hotelsPanel,
    packages: packagesPanel,
    visa: visaPanel,
    gaming: gamingPanel,
  };

  /* The products, in the order the landing page has always listed them. `icon`
     is a jp-icons name; the label carries the meaning, so a missing icon
     library leaves a working tab rather than a broken glyph. */
  /* Cruises is no longer offered in the card. cruisesPanel() is still defined
     just above — it is what cruises.html would need if that product is ever
     put back — but it is not in this list, so the tab is not drawn and the
     panel is not built. Nothing is hidden; it simply is not rendered. */
  /* THE FOUR PRODUCTS THIS BUSINESS SELLS, in the order the header nav lists
     them. hero-shell.js's LINKS and index.html's static markup are the other
     two copies of this list — CHANGE ONE, CHANGE THE OTHERS. */
  const TABS = [
    { id: 'flights',  label: 'Flights',          icon: 'flights' },
    { id: 'hotels',   label: 'Hotels',           icon: 'hotels' },
    { id: 'packages', label: 'Tour Packages', icon: 'packages' },
    /* Visa is back as a MANUAL ENQUIRY tab (visaPanel): its button opens /visa,
       it never runs a search. Not in SEARCHABLE. */
    { id: 'visa',     label: 'Visa',             icon: 'globe' },
    /* Cabs opens its own page (/cabs: One Way, Round Trip, Local Rental and
       Airport Transfer search). Not in SEARCHABLE: the tab click navigates
       (see the tab click handler). Its panel is the landing card's
       SERVICE_FORMS.cabs, which the landing card shows in place. */
    { id: 'cabs',     label: 'Cabs',             icon: 'cabs' },
    /* Gaming Tour Packages is disabled business scope (fail-closed). The tab is
       removed from the strip exactly as Cruises/Visa/Villas were — gamingPanel()
       stays defined but unreferenced, so nothing renders and no route opens. */
  ];

  /* Which tabs can actually run a search. The Search button and the criteria
     dispatch both read this, so a tab with no handler can never submit a form.
     'gaming' is deliberately absent: Gaming Tour Packages is an enquiry now
     (see gamingPanel), not a search, so its Search button stays hidden the
     same way an enquiry-only product's always has — that mechanism already
     existed for Villas/Trains/Buses/Cabs/Visa before this. 'cruises' left
     with the tab for the same reason it always has; cruisesPanel() is still
     defined and still unreferenced. */
  const SEARCHABLE = ['flights', 'hotels', 'packages'];

  /* THE LANDING PAGE'S ELEVEN SERVICES — render(host, { services: true }).
     -----------------------------------------------------------------------
     The approved landing design ("31 · Signature", docs/web-redesign/) puts
     every service the site lists on this card, in the order the site's
     service strip and /api/services list them. ONLY the landing card asks for
     this; every other mount keeps TABS above, so the Flights page and the
     Modify editor are unchanged.

     Flights, Hotels and Tour Packages are the same searchable panels as
     before. Visa opens its existing enquiry panel in place. The other seven
     have no booking backend (their pages are supplier previews or enquiries),
     so their panels are SERVICE_FORMS: the fields that service's own page
     asks for, and a button that opens that page with what was typed in the
     address — marketplace-services.js and insurance-flow.js read it back.
     Nothing here runs a search or quotes a price. */
  const SERVICE_TABS = [
    { id: 'flights',    label: 'Flights',               icon: 'flights' },
    { id: 'hotels',     label: 'Hotels',                icon: 'hotels' },
    { id: 'villas',     label: 'Villas & Homestays',    icon: 'house' },
    { id: 'packages',   label: 'Tour Packages',         icon: 'packages' },
    { id: 'trains',     label: 'Trains',                icon: 'trainFront' },
    { id: 'buses',      label: 'Buses',                 icon: 'busFront' },
    { id: 'cabs',       label: 'Cabs',                  icon: 'carFront' },
    { id: 'activities', label: 'Tours & Attractions',   icon: 'ticket' },
    { id: 'visa',       label: 'Visa',                  icon: 'globe' },
    { id: 'forex',      label: 'Forex Card & Currency', icon: 'indianRupee' },
    { id: 'insurance',  label: 'Travel Insurance',      icon: 'shieldCheck' },
  ];

  /* Field ids are the ids each page's own form uses (marketplace-services.js
     CONFIG, insurance-flow.js), so the values land in the matching boxes. */
  const SERVICE_FORMS = {
    villas: { href: '/villas', cta: 'Search Stays', fields: [
      { id: 'destination', label: 'City, area or property', placeholder: 'Where do you want to stay?' },
      { id: 'checkin', label: 'Check-in', type: 'date' },
      { id: 'checkout', label: 'Check-out', type: 'date' },
      { id: 'guests', label: 'Guests', type: 'number', value: 2, min: 1, max: 20 },
    ] },
    trains: { href: '/trains', cta: 'Search Trains',
      pills: { id: 'quota', label: 'Quota', options: ['General', 'Tatkal', 'Ladies', 'Senior Citizen'] },
      fields: [
        { id: 'from', label: 'From station or city', placeholder: 'e.g. Hyderabad' },
        { id: 'to', label: 'To station or city', placeholder: 'e.g. Bengaluru' },
        { id: 'date', label: 'Journey date', type: 'date' },
        { id: 'class', label: 'Travel class', type: 'select', options: ['All classes', 'AC First Class (1A)', 'AC 2 Tier (2A)', 'AC 3 Tier (3A)', 'Sleeper (SL)', 'Chair Car (CC)', 'Second Sitting (2S)'] },
      ] },
    buses: { href: '/buses', cta: 'Search Buses', fields: [
      { id: 'from', label: 'From', placeholder: 'Departure city' },
      { id: 'to', label: 'To', placeholder: 'Destination city' },
      { id: 'date', label: 'Travel date', type: 'date' },
      { id: 'travellers', label: 'Passengers', type: 'number', value: 1, min: 1, max: 9 },
    ] },
    cabs: { href: '/cabs', cta: 'Search Cabs',
      pills: { id: 'trip', label: 'Trip type', options: ['Airport transfer', 'One way', 'Round trip', 'Hourly rental', 'Outstation'] },
      fields: [
        { id: 'pickup', label: 'Pickup location', placeholder: 'Pickup address or airport' },
        { id: 'drop', label: 'Drop location', placeholder: 'Drop address' },
        { id: 'date', label: 'Pickup date', type: 'date' },
        { id: 'time', label: 'Pickup time', type: 'time' },
      ] },
    activities: { href: '/activities', cta: 'Explore Experiences', fields: [
      { id: 'destination', label: 'Destination', placeholder: 'City or attraction' },
      { id: 'date', label: 'Activity date', type: 'date' },
      { id: 'category', label: 'Experience type', type: 'select', options: ['All experiences', 'Sightseeing', 'Adventure', 'Theme parks', 'Museums & culture', 'Food experiences', 'Day trips'] },
      { id: 'travellers', label: 'Travellers', type: 'number', value: 2, min: 1, max: 20 },
    ] },
    forex: { href: '/forex', cta: 'Get a Quote', fields: [
      { id: 'city', label: 'Your city', placeholder: 'Delivery or pickup city' },
      { id: 'currency', label: 'Currency', type: 'select', options: ['USD · US Dollar', 'EUR · Euro', 'GBP · Pound Sterling', 'AED · UAE Dirham', 'SGD · Singapore Dollar', 'AUD · Australian Dollar', 'CAD · Canadian Dollar', 'THB · Thai Baht'] },
      { id: 'amount', label: 'Amount required', type: 'number', placeholder: 'Enter amount', min: 1 },
      { id: 'date', label: 'Travel date', type: 'date' },
    ] },
    insurance: { href: '/insurance', cta: 'Explore Plans',
      pills: { id: 'plan', label: 'Plan duration', options: ['Single trip', 'Annual multi-trip'] },
      fields: [
        { id: 'destination', label: 'Travelling to', placeholder: 'Country, e.g. Thailand' },
        { id: 'start', label: 'Start date', type: 'date' },
        { id: 'end', label: 'End date', type: 'date' },
        { id: 'travellers', label: 'Travellers', type: 'number', value: 1, min: 1, max: 9 },
      ] },
  };

  function servicePanel(key) {
    const f = SERVICE_FORMS[key];
    const pills = f.pills
      ? '<div class="bc-pills" role="radiogroup" aria-label="' + esc(f.pills.label) + '" data-svc-pills="' + f.pills.id + '">'
        + f.pills.options.map((o, i) => '<button type="button" class="bc-pill' + (i ? '' : ' is-on') + '"'
          + ' role="radio" aria-checked="' + !i + '" tabindex="' + (i ? '-1' : '0') + '"'
          + ' data-value="' + esc(o) + '">' + esc(o) + '</button>').join('')
        + '</div>'
      : '';
    const fields = f.fields.map(x => {
      const id = 'svc-' + key + '-' + x.id;
      const ctl = x.type === 'select'
        ? '<select id="' + id + '" name="' + x.id + '">' + x.options.map(o => '<option>' + esc(o) + '</option>').join('') + '</select>'
        : '<input id="' + id + '" name="' + x.id + '" type="' + (x.type || 'text') + '"'
          + (x.placeholder ? ' placeholder="' + esc(x.placeholder) + '"' : '')
          + (x.value != null ? ' value="' + esc(x.value) + '"' : '')
          + (x.min != null ? ' min="' + x.min + '"' : '')
          + (x.max != null ? ' max="' + x.max + '"' : '')
          + (x.type === 'date' ? ' data-svc-date' : '')
          + ' autocomplete="off">';
      return '<div class="field bc-svc-field"><label for="' + id + '">' + esc(x.label) + '</label>' + ctl + '</div>';
    }).join('');
    return panelOpen(key)
      + pills
      + '<div class="search-fields bc-svc-fields">' + fields
      + '<div class="field bc-svc-go-cell"><a class="bc-enquire-go bc-svc-go" href="' + f.href + '" data-svc-go="' + key + '">'
      + esc(f.cta) + '</a></div></div>'
      + '</div>';
  }
  Object.keys(SERVICE_FORMS).forEach(k => { PANELS[k] = () => servicePanel(k); });

  /* CABS -- promoted from a plain-text enquiry (servicePanel('cabs') above)
     to a real, validated search ONLY when TripJack is the active cab
     supplier (CAB_SUPPLIER=tripjack|mock -- see cab_supplier_service.py,
     exposed to the browser as /api/customer/cabs/options.tripjack_enabled).
     On a fleet-only deployment this falls back to the original plain-text
     panel, unchanged: nothing here touches that path.

     Pickup/drop are comboboxes fed by the server's own place search; only a
     place the dropdown offered can be picked -- the stored id is cleared on
     every keystroke, so typed text that was never selected can never pass
     validation (see cabGoClick). Selecting a plan hands the trip to /cabs's
     own results page (cabs.js, provider=tripjack), which is where the
     fare, the vehicle and the booking itself are decided -- nothing here
     prices anything or talks to TripJack directly. */
  let cabFeature = null; /* null = not checked yet; else {tripjackEnabled} */
  function loadCabFeature() {
    if (cabFeature !== null || typeof BookingApi === 'undefined') return;
    cabFeature = { tripjackEnabled: false, pending: true };
    BookingApi.cabOptions().then(o => {
      cabFeature = { tripjackEnabled: !!(o && o.tripjack_enabled), pending: false };
      if (cabFeature.tripjackEnabled) repaintCabsPanel();
    }).catch(() => { cabFeature = { tripjackEnabled: false, pending: false }; });
  }
  function repaintCabsPanel() {
    const el = root && root.querySelector('[data-panel="cabs"]');
    if (!el) return;
    el.outerHTML = cabsPanel();
    bindCabsPanel();
  }
  const CAB_TRIP_PILLS = [
    { label: 'Airport transfer', journeyType: 'airport_transfer', tripType: 'oneway' },
    { label: 'One way', journeyType: 'outstation', tripType: 'oneway' },
    { label: 'Round trip', journeyType: 'outstation', tripType: 'roundtrip', needsReturn: true },
    { label: 'Hourly rental', journeyType: 'local', tripType: 'oneway' },
  ];
  /* Shown before anything is typed, same shape and purpose as the hotels
     panel's "Recent searches"/"Trending destinations" groups (destinations.js)
     -- but these are real, pickable TripJack places, not a static seed:
     RECENT rows were themselves picked from a live /cabs/tripjack/locations
     result and keep that place_id, so reselecting one needs no network call.
     TRENDING rows are just city names worth suggesting first; picking one
     looks the city up for real (see resolveTrending below) rather than
     inventing a place_id for it. */
  const CAB_RECENT_KEY = 'jpc_recent_cab_places';
  const CAB_RECENT_MAX = 5;
  const CAB_TRENDING = ['Hyderabad', 'Vijayawada', 'Visakhapatnam', 'Bengaluru', 'Goa', 'Tirupati'];
  function cabRecent() {
    try {
      const raw = JSON.parse(localStorage.getItem(CAB_RECENT_KEY) || '[]');
      return Array.isArray(raw) ? raw.filter(r => r && r.place_id && r.label).slice(0, CAB_RECENT_MAX) : [];
    } catch { return []; }
  }
  function cabRemember(place) {
    if (!place || !place.place_id) return;
    try {
      const next = [place].concat(cabRecent().filter(r => r.place_id !== place.place_id)).slice(0, CAB_RECENT_MAX);
      localStorage.setItem(CAB_RECENT_KEY, JSON.stringify(next));
    } catch { /* private mode -- recents are a convenience, not a requirement */ }
  }
  function cabLocField(id, label, placeholder) {
    const fid = 'svc-cabs-' + id;
    return '<div class="field bc-svc-field bc-cab-ac" data-cab-ac="' + id + '">'
      + '<label for="' + fid + '">' + esc(label) + '</label>'
      + '<input id="' + fid + '" type="text" placeholder="' + esc(placeholder) + '" autocomplete="off" data-cab-ac-input="' + id + '">'
      + '<ul class="tx-ap-list" data-cab-ac-list="' + id + '" hidden></ul>'
      + '</div>';
  }
  function cabsPanel() {
    loadCabFeature();
    if (!cabFeature || !cabFeature.tripjackEnabled) return servicePanel('cabs');
    const pillsHtml = '<div class="bc-pills" role="radiogroup" aria-label="Trip type" data-cab-pills>'
      + CAB_TRIP_PILLS.map((o, i) => '<button type="button" class="bc-pill' + (i ? '' : ' is-on') + '" role="radio"'
        + ' aria-checked="' + !i + '" tabindex="' + (i ? '-1' : '0') + '" data-value="' + esc(o.label) + '">' + esc(o.label) + '</button>').join('')
      + '</div>';
    return panelOpen('cabs') + pillsHtml
      + '<div class="search-fields bc-svc-fields bc-cabs-fields">'
      + cabLocField('pickup', 'Pickup location', 'Search city, area or airport')
      + cabLocField('drop', 'Drop location', 'Search city, area or airport')
      + '<div class="field bc-svc-field"><label for="svc-cabs-date">Pickup date</label><input id="svc-cabs-date" type="date" data-svc-date data-cab-date autocomplete="off"></div>'
      + '<div class="field bc-svc-field"><label for="svc-cabs-time">Pickup time</label><input id="svc-cabs-time" type="time" value="09:00" data-cab-time autocomplete="off"></div>'
      + '<div class="field bc-svc-field" data-cab-return hidden><label for="svc-cabs-return">Return date</label><input id="svc-cabs-return" type="date" data-svc-date data-cab-return-date autocomplete="off"></div>'
      + '<div class="field bc-svc-field"><label for="svc-cabs-pax">Passengers</label><select id="svc-cabs-pax" data-cab-pax>'
      + Array.from({ length: 10 }, (_, i) => i + 1).map(n => '<option' + (n === 2 ? ' selected' : '') + '>' + n + '</option>').join('')
      + '</select></div>'
      + '<div class="field bc-svc-go-cell"><p class="bc-cab-msg" data-cab-msg hidden></p>'
      + '<button type="button" class="bc-enquire-go bc-svc-go" data-cab-go>Search Cabs</button></div>'
      + '</div></div>';
  }
  PANELS.cabs = cabsPanel;

  function bindCabsPanel() {
    const panel = root && root.querySelector('[data-panel="cabs"]');
    if (!panel || !panel.querySelector('[data-cab-go]')) return; /* fleet-only fallback panel: nothing to bind */
    const pillGroup = panel.querySelector('[data-cab-pills]');
    const returnField = panel.querySelector('[data-cab-return]');
    const msg = panel.querySelector('[data-cab-msg]');
    const showMsg = (text) => { msg.textContent = text || ''; msg.hidden = !text; };
    const activePill = () => {
      const on = pillGroup.querySelector('.bc-pill.is-on');
      return CAB_TRIP_PILLS.find(p => p.label === (on && on.dataset.value)) || CAB_TRIP_PILLS[0];
    };
    const syncReturnVisibility = () => { returnField.hidden = !activePill().needsReturn; };
    pillGroup.querySelectorAll('.bc-pill').forEach(b => b.addEventListener('click', () => {
      pillGroup.querySelectorAll('.bc-pill').forEach(x => { const on = x === b; x.classList.toggle('is-on', on); x.setAttribute('aria-checked', String(on)); x.tabIndex = on ? 0 : -1; });
      syncReturnVisibility();
    }));
    syncReturnVisibility();

    panel.querySelectorAll('[data-cab-ac]').forEach(wrap => {
      const which = wrap.dataset.cabAc;
      const input = wrap.querySelector('[data-cab-ac-input]');
      const list = wrap.querySelector('[data-cab-ac-list]');
      anchorDropdown(input, list);
      let items = [], at = -1, timer = null;
      const close = () => { list.hidden = true; at = -1; };
      /* Recent searches first (already-real places this box picked before),
         then a short list of cities worth suggesting -- same two-group shape
         as the hotels destination box (destinations.js), minus a "Popular"
         group: there is no static catalogue of every place TripJack serves
         to draw one from honestly. */
      const pretypeItems = () => {
        const recents = cabRecent().map(r => Object.assign({}, r, { group: 'Recent searches' }));
        const taken = new Set(recents.map(r => r.label.toLowerCase()));
        const trending = CAB_TRENDING
          .filter(name => !taken.has(name.toLowerCase()))
          .map(name => ({ label: name, place_id: '', pending: true, group: 'Trending destinations' }));
        return recents.concat(trending);
      };
      const paintList = () => {
        if (!items.length) { list.innerHTML = '<li class="tx-ap-empty">No matching place. Try a city, landmark or airport.</li>'; }
        else {
          let lastGroup = null;
          list.innerHTML = items.map((p, i) => {
            const head = p.group && p.group !== lastGroup ? '<li class="tx-ap-group">' + esc(p.group) + '</li>' : '';
            lastGroup = p.group || lastGroup;
            return head + '<li class="tx-ap-opt' + (i === at ? ' is-active' : '') + '" data-i="' + i + '">'
              + '<b>' + esc(p.label) + '</b></li>';
          }).join('');
        }
        list.hidden = false;
      };
      const openPretype = () => { items = pretypeItems(); at = -1; paintList(); };
      const search = (q) => {
        if (timer) clearTimeout(timer);
        if (!q || q.trim().length < 2) { openPretype(); return; }
        timer = setTimeout(() => {
          BookingApi.tripjackLocations(q.trim()).then(res => {
            items = (Array.isArray(res) ? res : []).map(p => Object.assign({}, p, { group: '' }));
            at = -1;
            paintList();
          }).catch(() => { items = []; paintList(); });
        }, 250);
      };
      const choose = (p) => {
        input.value = p.label; input.dataset.placeId = p.place_id; input.dataset.label = p.label;
        cabRemember({ place_id: p.place_id, label: p.label });
        close();
      };
      const pick = i => {
        const p = items[i]; if (!p) return;
        if (!p.pending) { choose(p); return; }
        /* A trending chip names a city, not yet a resolved place -- look it
           up for real instead of inventing a place_id for it. */
        input.value = p.label;
        list.innerHTML = '<li class="tx-ap-empty">Finding ' + esc(p.label) + '…</li>';
        BookingApi.tripjackLocations(p.label).then(res => {
          const rows = Array.isArray(res) ? res : [];
          const hit = rows.find(r => r.label.toLowerCase() === p.label.toLowerCase()) || rows[0];
          if (hit) choose(hit);
          else { items = []; paintList(); }
        }).catch(() => { items = []; paintList(); });
      };
      input.addEventListener('focus', () => {
        const filled = input.dataset.placeId && input.value === input.dataset.label;
        if (!input.value.trim() || filled) openPretype(); else search(input.value);
      });
      input.addEventListener('input', () => {
        input.dataset.placeId = ''; input.dataset.label = ''; at = -1;
        if (!input.value.trim()) openPretype(); else search(input.value);
      });
      input.addEventListener('keydown', e => {
        if (list.hidden) return;
        if (e.key === 'ArrowDown') { at = Math.min(items.length - 1, at + 1); paintList(); e.preventDefault(); }
        else if (e.key === 'ArrowUp') { at = Math.max(0, at - 1); paintList(); e.preventDefault(); }
        else if (e.key === 'Enter' && items.length) { pick(at < 0 ? 0 : at); e.preventDefault(); }
        else if (e.key === 'Escape') close();
      });
      list.addEventListener('mousedown', e => { const li = e.target.closest('.tx-ap-opt'); if (li) { e.preventDefault(); pick(+li.dataset.i); } });
      input.addEventListener('blur', () => setTimeout(close, 120));
    });

    panel.querySelector('[data-cab-go]').addEventListener('click', () => {
      const pill = activePill();
      const from = panel.querySelector('[data-cab-ac-input="pickup"]');
      const to = panel.querySelector('[data-cab-ac-input="drop"]');
      const date = panel.querySelector('[data-cab-date]').value;
      const time = panel.querySelector('[data-cab-time]').value || '09:00';
      const ret = panel.querySelector('[data-cab-return-date]').value;
      const pax = +panel.querySelector('[data-cab-pax]').value || 1;
      const errs = [];
      if (!from.dataset.placeId) errs.push('Choose a pickup location from the list.');
      if (!to.dataset.placeId) errs.push('Choose a drop location from the list.');
      if (!date) errs.push('Choose a pickup date.');
      const at = date ? new Date(date + 'T' + time) : null;
      if (at && at.getTime() < Date.now() + 120 * 60000) errs.push('Pickup must be at least 2 hours from now.');
      if (pill.needsReturn) {
        if (!ret) errs.push('Choose a return date.');
        else if (at && new Date(ret + 'T' + time).getTime() < at.getTime() + 30 * 60000) errs.push('Return must be after the pickup date.');
      }
      if (errs.length) { showMsg(errs[0]); return; }
      /* VALIDATED. Now the login gate: this page owns the real sign-in
         modal (app.js), so there is no redirect-and-back dance -- the
         form is simply never touched by signing in, which is why nothing
         here needs to persist the trip before opening it. The customer
         must click Search again after signing in (see the spec this
         implements), which this satisfies by doing nothing automatic. */
      if (typeof BookingApi === 'undefined' || !BookingApi.isSignedIn()) {
        showMsg('Please login first to search for cabs.');
        if (typeof openAuth === 'function') openAuth('login');
        return;
      }
      showMsg('');
      const qs = new URLSearchParams({
        p: 'tripjack', jt: pill.journeyType, tt: pill.tripType,
        fid: from.dataset.placeId, flab: from.dataset.label,
        tid: to.dataset.placeId, tlab: to.dataset.label,
        at: date + 'T' + time, pax: pax,
      });
      if (pill.needsReturn) qs.set('ret', ret + 'T' + time);
      window.location.href = '/cabs#/results?' + qs.toString();
    });
  }

  /** The tabs this card draws: all eleven services on the landing card, the
   *  four products everywhere else. */
  const tabList = () => (state.services ? SERVICE_TABS : TABS);

  const panelId = name => 'bcPanel-' + name;
  const tabId = name => 'bcTab-' + name;

  /** A panel's opening tag. Every panel is a tabpanel labelled by its tab, so
   *  a screen reader announces "Hotels, tab panel" rather than an unnamed
   *  region, and only the open one is in the tab order. */
  function panelOpen(name) {
    const on = state.tab === name;
    return '<div class="search-panel' + (on ? ' active' : '') + '"'
      + ' data-panel="' + name + '" id="' + panelId(name) + '"'
      + ' role="tabpanel" aria-labelledby="' + tabId(name) + '"'
      + (on ? '' : ' hidden') + '>';
  }

  function tabsHtml() {
    return '<div class="search-tabs" role="tablist" aria-label="What are you booking?">'
      + tabList().map(t => {
        const on = t.id === state.tab;
        return '<button type="button" class="search-tab' + (on ? ' is-on' : '') + '"'
          + ' id="' + tabId(t.id) + '" role="tab"'
          + ' aria-selected="' + on + '" aria-controls="' + panelId(t.id) + '"'
          + ' tabindex="' + (on ? '0' : '-1') + '"'
          + ' data-tab="' + t.id + '">'
          + '<i data-jp-icon="' + t.icon + '" class="jpi-btn"></i>'
          + '<span>' + esc(t.label) + '</span></button>';
      }).join('')
      + '</div>';
  }

  /* THE PREMIUM CARD'S BENEFITS STRIP — the SAME three claims as the plain
     trust row, each with a quiet second line. "Best Prices Guaranteed" is
     deliberately absent: travel-explore.js and booking-products.js both
     record that no policy or mechanism in this application backs a best-price
     guarantee, so the card does not make one. "SSL secured" is the footer's
     own badge (site-footer.js), not a new claim. */
  const PREMIUM_TRUST = [
    { icon: 'lock',       title: 'Secure Payments',      sub: 'SSL secured' },
    { icon: 'headset',    title: '24/7 Support',         sub: 'Always here for you' },
    { icon: 'badgeCheck', title: 'Fast Confirmation',    sub: 'Quick booking updates' },
  ];

  function cardHtml() {
    const trust = state.premium ? PREMIUM_TRUST.map(t => '<span class="bc-benefit">'
      + '<i data-jp-icon="' + t.icon + '" class="bc-benefit-ic"></i>'
      + '<span class="bc-benefit-txt"><b>' + esc(t.title) + '</b><small>' + esc(t.sub) + '</small></span>'
      + '</span>').join('') : [
      /* The traveller-count claim was removed on request. The three that
         remain are statements about how the service works, not about how many
         people have used it. */
      '24/7 Support', 'Secure Payments', 'Fast Confirmation',
    ].map(t => '<span class="jpi-row jpi-row--tight">'
      + '<i data-jp-icon="check" class="jpi-meta"></i>' + esc(t) + '</span>').join('');

    /* THE RESULTS-PAGE FORM IS A BAR, NOT THE LANDING PAGE'S CARD.
       Same fields, same handlers, same validation — what it drops is the
       chrome that belongs to a page selling a search rather than showing
       one: the product tabs (choosing a product is navigation, and the
       header does that), and the trust row. */
    const bar = state.bar;

    /* A RESULTS CARD drops the same chrome the bar does — the product tabs and
       the trust row — while keeping the premium skin. `.is-results` is what
       hero-shell's header reads to let a product link navigate instead of
       switching this card in place. */
    const plain = bar || state.results;

    return '<div class="search-card' + (bar ? ' is-bar' : '') + (state.premium ? ' is-premium' : '')
      + (state.results ? ' is-results' : '') + '"'
      + ' role="region" aria-label="' + (plain ? 'Edit your search' : 'Booking search') + '">'
      /* THE COLLAPSED SUMMARY, for a phone on a results page. Always rendered,
         shown by CSS only where it belongs — see .search-strip in
         booking-card.css. It is the card's own disclosure button, so it stays
         on screen while the card is open and is the way to shut it again. */
      + '<button type="button" class="search-strip" data-search-strip'
      + ' aria-expanded="true" aria-label="Your search — tap to change">'
      + '<span class="search-strip-text">'
      + '<span class="search-strip-main"></span>'
      + '<span class="search-strip-sub"></span>'
      + '</span>'
      + '<span class="search-strip-edit">Edit<span class="sse-more"> Search</span>'
      + '<i data-jp-icon="chevronDown"></i>'
      + '</span></button>'
      /* THE PRODUCT TABS ARE THE FIRST THING IN THE CARD PROPER, above every
         field. What you are booking is the question that decides what the rest
         of the card even means, so it is asked first. */
      + (plain ? '' : tabsHtml())
      + '<div class="search-body">'
      + tabList().map(t => PANELS[t.id]()).join('')
      + '</div>'
      /* ONE Search button for the whole card, at the bottom right.
         It used to be the last cell of each panel's field row, which pinned it
         to the outer edge and made it a different height per panel — and with
         Multi City able to grow to five route rows there is no field row for it
         to be the end of any more. Out here it sits below whatever the panel is
         showing, in the same place every time, and the note beside it explains
         whatever the current trip type is doing. */
      + '<div class="search-foot">'
      + '<p class="search-foot-note" id="fMirrorNote" role="status"></p>'
      + '<p class="search-foot-error" role="alert"></p>'
      + '<button class="btn btn-coral search-go">Search</button>'
      + '</div>'
      + (plain ? '' : '<div class="trust-row">' + trust + '</div>')
      + '</div>';
  }

  /* ---------------------------------------------------------------------
     Multi city

     ROWS ARE ADDED AND REMOVED IN PLACE, NOT RE-RENDERED. Re-rendering the
     whole list on every change is simpler to write and wrong to use: it throws
     away what is typed in the other rows, drops focus to <body> mid-edit, and
     restarts any animation in flight. So add appends one node, remove deletes
     one, and everything else on screen is left alone.

     IDS NEVER SHIFT. A row keeps the id it was born with (mcFrom3 stays
     mcFrom3) even when the row above it is deleted; only the VISIBLE numbering
     is recomputed from DOM order. Index-based ids would have to be rewritten on
     every removal, and a <label for> or an aria-label that missed the rewrite
     points at the wrong box in a way nothing visibly complains about.
     --------------------------------------------------------------------- */
  const MAX_LEGS = 5;
  let routeSeq = 0;

  function routeRowHtml(uid, seg) {
    seg = seg || {};
    return '<div class="mc-route" data-mc-route="' + uid + '" data-swap-scope>'
      + '<span class="mc-num" aria-hidden="true"></span>'
      + airportField('mcFrom' + uid, 'From Airport', 'from', seg.from || '', 'City or airport')
      + swapButton()
      + airportField('mcTo' + uid, 'To Airport', 'to', seg.to || '', 'Where to?')
      + dateField('mcDate' + uid, 'Departure')
      + '<button type="button" class="mc-remove" data-mc-remove="' + uid + '">'
      + '<i data-jp-icon="x"></i>'
      + '<span class="sr-only">Remove this flight</span></button>'
      + '</div>';
  }

  const routeRows = () =>
    root ? Array.prototype.slice.call(root.querySelectorAll('.mc-route')) : [];

  const liveRoutes = () => routeRows().filter(r => !r.classList.contains('is-leaving'));

  /** Numbering, the remove buttons and the Add button ceiling — everything that
   *  depends on a row POSITION rather than its contents. Called after every add
   *  and every remove, so no row can keep a stale number. */
  function paintRouteChrome() {
    const rows = liveRoutes();
    rows.forEach((row, i) => {
      const num = row.querySelector('.mc-num');
      if (num) num.textContent = String(i + 1);

      const rm = row.querySelector('.mc-remove');
      if (rm) {
        /* The first leg IS the itinerary; there is nothing to remove it back
           to. Its button keeps its cell so every row stays aligned — hidden,
           not absent, and visibility:hidden also takes it out of the tab
           order. */
        rm.classList.toggle('is-hidden', i === 0);
        rm.setAttribute('aria-label', 'Remove flight ' + (i + 1));
      }

      /* A screen reader hears three rows of "From Airport" otherwise. The
         visible label stays short; the accessible name carries the leg. */
      const from = row.querySelector('[data-swap-from]');
      const to = row.querySelector('[data-swap-to]');
      const date = row.querySelector('.date-display');
      if (from) from.setAttribute('aria-label', 'Flight ' + (i + 1) + ' from airport');
      if (to) to.setAttribute('aria-label', 'Flight ' + (i + 1) + ' to airport');
      if (date) date.setAttribute('aria-label', 'Flight ' + (i + 1) + ' departure date');
    });

    const add = $('mcAdd');
    if (add) add.disabled = rows.length >= MAX_LEGS;
    const limit = $('mcLimit');
    if (limit) {
      limit.textContent = rows.length >= MAX_LEGS
        ? 'Up to ' + MAX_LEGS + ' flights in one itinerary.'
        : '';
    }
  }

  const inputValue = (row, role) => {
    const el = row.querySelector('[data-swap-' + role + ']');
    return el ? el.value.trim() : '';
  };

  const routeInput = (row, role) => row.querySelector('[data-swap-' + role + ']');

  /** The rows read back in the order they are on screen. */
  function readRoutes() {
    return liveRoutes().map(row => ({
      from: readAirport(routeInput(row, 'from')),
      to: readAirport(routeInput(row, 'to')),
      date: (row.querySelector('.date-native') || {}).value || '',
      row: row,
    }));
  }

  function appendRoute(seg, animate) {
    const host = $('mcRoutes');
    if (!host || liveRoutes().length >= MAX_LEGS) return null;
    const uid = ++routeSeq;
    host.insertAdjacentHTML('beforeend', routeRowHtml(uid, seg));
    const row = host.lastElementChild;
    if (seg && seg.date) setDate('mcDate' + uid, seg.date);
    bindRoute(row);
    paintRouteChrome();
    if (typeof JPIcon !== 'undefined') JPIcon.mount(row);
    if (animate) {
      /* The class only carries a keyframe animation with no fill-mode, so the
         row is at its natural height with or without it — taking it off again
         is housekeeping, not what makes the row appear. See the CSS for why
         entry is an animation and removal is a transition. */
      row.classList.add('is-entering');
      const clear = () => row.classList.remove('is-entering');
      row.addEventListener('animationend', clear, { once: true });
      setTimeout(clear, 400);
    }
    return row;
  }

  function removeRoute(uid) {
    const row = root && root.querySelector('[data-mc-route="' + uid + '"]');
    if (!row || liveRoutes().length <= 1) return;

    /* Move focus off the row BEFORE it goes, or it lands on <body> and a
       keyboard user is dropped at the top of the document. */
    if (row.contains(document.activeElement)) {
      const rows = liveRoutes();
      const at = rows.indexOf(row);
      const neighbour = rows[at + 1] || rows[at - 1];
      const target = (neighbour && neighbour.querySelector('.mc-remove:not(.is-hidden)'))
        || (neighbour && neighbour.querySelector('input'))
        || $('mcAdd');
      if (target) target.focus();
    }

    row.classList.add('is-leaving');
    /* Renumbered immediately: the row is on its way out and must not be counted
       while it animates, or "Flight 3" lingers over a list of two. */
    paintRouteChrome();

    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      row.remove();
      /* The row's two airport dropdowns live in <body>, not in the row. */
      sweepDropdowns();
      paintRouteChrome();
    };
    row.addEventListener('transitionend', e => {
      if (e.target === row && e.propertyName === 'max-height') finish();
    });
    /* transitionend never fires if the row is display:none-d mid-flight — the
       traveller switching trip type, say — and a node left behind would still
       be read back by readRoutes(). */
    setTimeout(finish, 420);
  }

  /** Build the itinerary from scratch. Used at mount and when legs arrive in a
   *  URL; everything on screen is discarded, which is only correct here because
   *  there is nothing yet to preserve. */
  function renderRoutes(segments) {
    const host = $('mcRoutes');
    if (!host) return;
    host.innerHTML = '';
    const legs = (segments && segments.length >= 2) ? segments.slice(0, MAX_LEGS) : [
      { from: '', to: '', date: '' },
      { from: '', to: '', date: '' },
    ];
    legs.forEach(seg => appendRoute(seg, false));
  }

  /* ---------------------------------------------------------------------
     Hero videos — one per product, lazy-loaded on first use.
     Lives here rather than in app.js because the Flights page has the same
     video layer and does not load app.js.
     --------------------------------------------------------------------- */
  const HERO_VIDEO_SPEED = 1.35;   // a touch faster than real time, still natural

  /** Applied once at mount and again per clip, because playbackRate set before
   *  a lazy-loaded clip has metadata is discarded when it arrives. */
  function armHeroVideos() {
    document.querySelectorAll('.hero-video-layer video').forEach(v => {
      v.playbackRate = HERO_VIDEO_SPEED;
      v.addEventListener('loadedmetadata', () => { v.playbackRate = HERO_VIDEO_SPEED; });
    });
  }

  function switchHeroVideo(name) {
    const videos = document.querySelectorAll('.hero-video-layer video');
    videos.forEach(v => {
      if (v.dataset.video === name) {
        v.classList.add('active');
        if (!v.getAttribute('src') && v.dataset.src) v.setAttribute('src', v.dataset.src);
        v.playbackRate = HERO_VIDEO_SPEED;
        const p = v.play();
        if (p && p.catch) p.catch(() => {});
      } else {
        v.classList.remove('active');
        v.pause();
      }
    });
  }

  /* A group enquiry is the one submission that goes over the network from this
     card — everything else navigates, and a page that is leaving needs no
     pending state. So the button has to say it is working, and must not be
     pressable twice while it is. */
  let busy = false;

  /** The one Search button, labelled for whatever is being submitted. */
  /* ---------------------------------------------------------------------
     The collapsed summary

     WHAT IT READS. The DISPLAYED values, straight out of the fields, not
     `state` and not criteria(). Two reasons: the card already formats them for
     humans ("Thu, 10 Sep", "1 Room \u2022 2 Adults", "Hyderabad (HYD)"), and
     reading what is on screen means the strip cannot disagree with the card it
     is standing in for — which is the one thing a summary must never do.
     --------------------------------------------------------------------- */
  /** "Hyderabad (HYD)" -> "Hyderabad". The code is precision the strip has no
   *  room for; the full label is one tap away. */
  const shortPlace = v => String(v || '').split(' (')[0].trim();

  const textOf = id => { const e = $(id); return e ? (e.value || e.textContent || '').trim() : ''; };

  /** [main, sub] for whichever panel is open, or null when there is nothing
   *  worth summarising yet. */
  function summaryParts() {
    const join = list => list.filter(Boolean).join(' | ');

    if (state.tab === 'flights') {
      if (state.trip === 'multi') {
        const rows = readRoutes();
        const first = rows[0] || {};
        const main = rows.length
          ? shortPlace(inputValue(first.row, 'from')) + ' \u2192 '
            + shortPlace(inputValue(first.row, 'to'))
            + (rows.length > 1 ? ' +' + (rows.length - 1) : '')
          : 'Multi City';
        return [main, join(['Multi City', paxText(), val('fCabin')])];
      }
      const from = shortPlace(textOf('fFrom'));
      const to = shortPlace(textOf('fTo'));
      /* A round trip says so in the one line that is always on screen: the two-way arrow. */
      const arrow = state.trip === 'round' ? ' \u21C4 ' : ' \u2192 ';
      const main = (from || to) ? (from || '?') + arrow + (to || '?') : 'Search flights';
      const dates = state.trip === 'round' && textOf('fRet')
        ? textOf('fDep') + ' \u2013 ' + textOf('fRet')
        : textOf('fDep');
      return [main, join([dates, paxText(), val('fCabin')])];
    }

    if (state.tab === 'hotels') {
      const main = shortPlace(textOf('hDest')) || 'Search hotels';
      const dates = textOf('hIn') && textOf('hOut')
        ? textOf('hIn') + ' \u2013 ' + textOf('hOut') : '';
      const party = state.hotelMode === 'group'
        ? 'Group deals'
        : (roomsBtnText() || '');
      return [main, join([dates, party])];
    }

    if (state.tab === 'visa') {
      const sel = $('vDest');
      return [(sel && sel.value && sel.options[sel.selectedIndex].text) || 'Visa', val('vTrav') ? val('vTrav') + ' traveller(s)' : ''];
    }

    if (state.tab === 'gaming') {
      return [val('gDest') || 'Gaming tour packages', join([textOf('gDate'), val('gTime')])];
    }

    /* cruises is unreachable from TABS now; the branch is kept with
       cruisesPanel() for the same reason. */
    if (state.tab === 'cruises') {
      return [val('crType') || 'Search cruises', join([val('crMonth'), val('crDur'), textOf('crTrav')])];
    }

    return [val('pType') || 'Tour packages', val('pMonth')];
  }

  /** The passenger trigger's own words, so the strip says what the popup says. */
  function paxText() {
    const btn = root && root.querySelector('#fPaxField .pax-trigger-text');
    return btn ? btn.textContent.trim() : '';
  }
  function roomsBtnText() {
    const btn = root && root.querySelector('#hRoomsField .pax-trigger-text');
    return btn ? btn.textContent.trim() : '';
  }

  function paintSummary() {
    if (!root) return;
    const main = root.querySelector('.search-strip-main');
    const sub = root.querySelector('.search-strip-sub');
    if (!main || !sub) return;
    const parts = summaryParts();
    main.textContent = parts[0] || '';
    sub.textContent = parts[1] || '';
  }

  /** Open or shut the card behind the strip. The strip itself never hides —
   *  it is the handle, and a disclosure with no handle to close it is a trap. */
  function setCollapsed(on) {
    if (!root) return;
    /* A page whose design shows the card open as "Modify search" (the
       Signature flight flow, F1) says so with <body data-card-open>; the
       results pages' calls to fold it then leave it open. Once the page has
       scrolled past it, flights-sticky-search.js pins it (.is-stuck) as the
       one-line Edit Search bar, and only then may it fold. */
    if (on && document.body && document.body.hasAttribute('data-card-open')) {
      const dock = root.closest('.search-dock');
      if (!dock || !dock.classList.contains('is-stuck')) on = false;
    }
    root.classList.toggle('is-collapsed', !!on);
    const strip = root.querySelector('[data-search-strip]');
    if (strip) strip.setAttribute('aria-expanded', String(!on));
    if (on) paintSummary();
  }

  const GO_ARROW = '<i data-jp-icon="search" class="search-go-arrow jpi-btn"></i>';

  function paintSearchButton() {
    const go = root && root.querySelector('.search-go');
    if (!go || busy) return;   // a repaint mid-send must not undo setBusy's label

    /* AN ENQUIRY TAB HAS NO SEARCH. Villas, Trains, Buses, Cabs and Visa carry
       their own link inside the panel; leaving the card's own Search button
       under them would offer to run a search that has nothing to answer it.
       Hidden rather than disabled — a greyed-out button still reads as "this
       should work and does not". */
    const searchable = SEARCHABLE.indexOf(state.tab) !== -1;
    go.hidden = !searchable;
    const row = go.closest('.hr-go-row, .search-actions, .search-go-row');
    if (row) row.hidden = !searchable;
    if (!searchable) return;

    const group = state.tab === 'hotels' && state.hotelMode === 'group';
    /* The reference names the product on the button. */
    const LABEL = { flights: 'Search Flights', hotels: 'Search Hotels',
                    packages: 'Search Packages', gaming: 'Search Gaming Tours',
                    cruises: 'Search Cruises' };
    const label = group ? 'Request Group Quote' : (LABEL[state.tab] || 'Search');
    /* THE ARROW IS THE DESIGN'S, and it is only on a SEARCH. "Request Group
       Quote" opens an enquiry and goes nowhere, so an arrow promising forward
       motion would be describing the wrong thing. The button is already
       inline-flex with a 12px gap (home-ref.css), so the glyph needs no
       layout of its own. innerHTML, not textContent — setBusy() still writes
       textContent for "Sending…", which drops the arrow for the duration and
       paintSearchButton() puts it back. */
    /* The premium card draws its glyphs as markup straight away (JPIcon.html)
       rather than as <i data-jp-icon> placeholders: this runs on every tab
       change, long after JPIcon.mount() has hydrated the card. */
    const ic = n => (typeof JPIcon !== 'undefined' ? JPIcon.html(n, { className: 'search-go-ic' }) : '');
    go.innerHTML = state.premium && !group
      ? (state.tab === 'flights' ? ic('plane') : '') + '<span>' + esc(label) + '</span>' + ic('arrowRight')
      : esc(label) + (group ? '' : GO_ARROW);
    go.classList.toggle('is-wide', group);
  }

  /** Where the premium card's ONE Search button lives: at the end of the
   *  flights row while that row is showing, in the card's footer otherwise
   *  (Hotels, Tour Packages, Multi City). Moved, never copied — its click
   *  handler is bound to the element and travels with it, which is the same
   *  reason paintTrip() moves Passengers and Cabin rather than re-rendering
   *  them. A no-op on every card that is not premium. */
  function placeGo() {
    if (!root || !state.premium) return;
    const go = root.querySelector('.search-go');
    const slot = root.querySelector('[data-fg="go"]');
    const foot = root.querySelector('.search-foot');
    if (!go || !slot || !foot) return;
    /* Which grid, if any, carries the Search button at the end of its row this
       time. Flights (not Multi City) and standard-mode Hotels ("Up to 4 Rooms")
       put it inline as the last column, so the whole primary search reads as one
       row; Multi City, Group Deals and the other products use the footer. Hotels
       inline ONLY on a results card (state.results) — the landing hero keeps the
       hotel button in its footer. The slot and the button it holds are MOVED,
       never copied, the same way paintTrip() moves Passengers and Cabin. */
    let grid = null;
    if (state.tab === 'flights' && state.trip !== 'multi') {
      grid = root.querySelector('.flight-grid[data-trip-fields]');
    } else if (state.results && state.tab === 'hotels' && state.hotelMode === 'rooms') {
      grid = root.querySelector('.hotel-grid[data-hotel-fields]');
    } else if (!state.results && state.tab === 'packages') {
      /* The landing card's Tour Packages row is two short fields, so Search
         joins them as a third column instead of sitting alone under them
         (owner, 10 Dec 2026). home-signature.css sizes the three. */
      grid = root.querySelector('[data-panel="packages"] .search-fields');
    }
    if (grid) {
      /* The slot is the row's LAST cell, not merely somewhere in it: other
         fields move in and out of this grid too (paintTrip's Passengers and
         Cabin), and anything that lands after the slot shoves the button
         into the middle of the row. */
      if (slot.parentElement !== grid || grid.lastElementChild !== slot) grid.appendChild(slot);
      if (go.parentElement !== slot) slot.appendChild(go);
    } else {
      /* Park the empty slot back in the flights grid (hidden while another tab
         is active) so it never orphans a cell in the grid it just left. */
      const park = root.querySelector('.flight-grid[data-trip-fields]');
      if (park && slot.parentElement !== park) park.appendChild(slot);
      if (go.parentElement !== foot) foot.appendChild(go);
    }
  }

  function setBusy(on, label) {
    busy = !!on;
    const go = root && root.querySelector('.search-go');
    if (!go) return;
    go.disabled = busy;
    go.classList.toggle('is-busy', busy);
    go.setAttribute('aria-busy', String(busy));
    if (busy) go.textContent = label || 'Sending…';
    else paintSearchButton();
  }

  /** The enquiry landed. Replace the form with an acknowledgement rather than
   *  leaving the fields sitting there — a form that still looks submittable
   *  after a successful submit is an invitation to send it twice. */
  function showGroupSuccess(info) {
    const panel = root && root.querySelector('[data-panel="hotels"]');
    if (!panel) return;
    const who = (info && info.name) ? String(info.name).split(/\s+/)[0] : '';
    const where = (info && info.dest) ? info.dest : 'your group';

    const done = document.createElement('div');
    done.className = 'hotel-sent';
    done.setAttribute('role', 'status');
    done.innerHTML =
      '<i data-jp-icon="circleCheckBig" class="hotel-sent-tick"></i>'
      + '<h3>' + (who ? 'Thanks, ' + esc(who) + '.' : 'Thanks — that\'s with us.') + '</h3>'
      + '<p>Your enquiry for ' + esc(where) + ' has reached the group desk. '
      + 'We reply to group enquiries within one working day.</p>'
      + '<button type="button" class="btn btn-ghost hotel-sent-again" data-group-again>'
      + 'Make another enquiry</button>';

    panel.classList.add('is-sent');
    panel.appendChild(done);
    /* The footer belongs to the form that is no longer there. */
    const foot = root.querySelector('.search-foot');
    if (foot) foot.hidden = true;
    const again = done.querySelector('[data-group-again]');
    if (again) {
      again.addEventListener('click', () => {
        done.remove();
        panel.classList.remove('is-sent');
        if (foot) foot.hidden = false;
        clearError();
        setBusy(false);
        const dest = $('hDest');
        if (dest) dest.focus();
      });
      again.focus();
    }
  }

  /** Show the named product's panel, and mark its tab.
   *
   *  Returns false for a product the card does not hold, changing nothing —
   *  the four are always built, so today that only happens on a bad name, but
   *  the caller still gets a truthful answer. app.js's voice search relies on
   *  it: false means "this card cannot serve that", and it navigates instead.
   *
   *  IT NEVER NAVIGATES AND NEVER RE-RENDERS. Toggling classes is the whole of
   *  it, so everything typed into the other panels — an origin, a date, a room
   *  count — is exactly where it was left when the traveller comes back. */
  function activateTab(name) {
    if (!root) return false;
    const panels = Array.prototype.slice.call(root.querySelectorAll('.search-panel'));
    /* Checked BEFORE anything is toggled. Toggling first and bailing out after
       would have deactivated the panel the card is actually showing on its way
       to discovering it does not have the one being asked for. */
    if (!panels.some(p => p.dataset.panel === name)) return false;
    panels.forEach(p => {
      const on = p.dataset.panel === name;
      p.classList.toggle('active', on);
      /* `hidden` as well as the class: a display:none panel is still reachable
         by a screen reader in some browsers, and its fields would be read out
         as part of a search nobody is running. */
      p.hidden = !on;
    });
    root.querySelectorAll('.search-tab').forEach(b => {
      const on = b.dataset.tab === name;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-selected', String(on));
      /* Roving tabindex: one stop for the whole strip, arrows move within it,
         which is what role="tablist" promises. */
      b.tabIndex = on ? 0 : -1;
    });
    state.tab = name;
    /* Remember which product the landing card is showing, so a refresh or a
       return to the landing page opens on the same tab. Landing only (a results
       page always opens on its own product), and never 'gaming' — that tab is a
       redirect to the enquiry page, not a state the card can restore to. */
    if (landingScope && name !== 'gaming' && typeof JPSearchStore !== 'undefined') {
      JPSearchStore.saveTab(name);
    }
    switchHeroVideo(name);
    clearError();
    placeGo();
    paintSearchButton();
    const note = $('fMirrorNote');
    if (note) {
      note.textContent = name === 'flights' ? (FOOT_NOTE[state.trip] || '')
        : name === 'hotels' ? (HOTEL_FOOT_NOTE[state.hotelMode] || '') : '';
    }
    paintSummary();
    return true;
  }

  /* ---------------------------------------------------------------------
     Trip type
     --------------------------------------------------------------------- */
  /** Everything that changes when the trip type does, in ONE place.
   *
   *  The alternative — a handler per control, each toggling its own bit — is
   *  what lets a card end up with the return date enabled and the return route
   *  hidden at the same time. Called on every switch and once at mount, so the
   *  first paint and the tenth switch cannot disagree. */
  const FOOT_NOTE = {
    oneway: '',
    round: 'Your return route mirrors the outbound trip automatically.',
    multi: 'Passengers and cabin apply to every flight in this itinerary.',
  };

  function paintTrip() {
    setTimeout(paintSubLabels, 0);
    if (!root) return;
    const panel = root.querySelector('[data-panel="flights"]');
    if (!panel) return;
    const grid = panel.querySelector('[data-trip-fields]');
    const mc = panel.querySelector('[data-trip-multi]');
    const round = state.trip === 'round';
    const multi = state.trip === 'multi';

    panel.querySelectorAll('.trip-type').forEach(b => {
      const on = b.dataset.trip === state.trip;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-checked', String(on));
      b.tabIndex = on ? 0 : -1;
    });

    grid.classList.toggle('is-round', round);
    grid.hidden = multi;
    if (mc) mc.hidden = !multi;

    /* THE PARTY IS MOVED, NOT COPIED.
       Passengers and Cabin are the same two elements for every trip type —
       relocated into the multi-city block and back, rather than rendered twice
       and kept in step. There is no second PaxSelector to drift, no second
       <select id="fCabin"> to make the id ambiguous, and switching trip type
       cannot lose what was chosen because nothing is re-created. */
    const paxField = $('fPaxField');
    const cabinField = $('fCabinField');
    const home = multi ? $('mcParty') : grid;
    if (home && paxField && cabinField && paxField.parentElement !== home) {
      /* Back in the flights row they go where they were rendered: in front of
         the premium card's Search slot, which stays parked in this row while
         Multi City is on. Appended after it, they pushed the button into the
         middle of the row (One Way -> Multi City -> One Way). */
      const before = multi ? null : home.querySelector(':scope > [data-fg="go"]');
      home.insertBefore(paxField, before);
      home.insertBefore(cabinField, before);
    }

    /* RETURN IS A ROUND-TRIP FIELD ONLY. One Way does not show it at all: the
       grid drops the column (booking-card.css, and the premium grid in
       home-cinema.css), and here the control is cleared and disabled so a hidden
       field can neither be tabbed into nor carry a stale date into a one-way
       search. criteria() already omits the return unless the trip is round. */
    const retField = panel.querySelector('[data-fg="ret"]');
    const retDisplay = $('fRet');
    const retNative = retField ? retField.querySelector('.date-native') : null;
    if (retField) retField.classList.remove('is-disabled');
    if (retDisplay) {
      if (round) {
        retDisplay.disabled = false;
        retDisplay.tabIndex = 0;
        retDisplay.removeAttribute('aria-disabled');
        if (!retDisplay.value) retDisplay.placeholder = 'Add date';
      } else {
        retDisplay.value = '';
        retDisplay.disabled = true;
        retDisplay.tabIndex = -1;
        retDisplay.setAttribute('aria-disabled', 'true');
        if (retNative) retNative.value = '';
      }
    }
    syncReturnFloor();

    if (round) mirrorRoute();
    if (multi) paintRouteChrome();
    placeGo();

    const note = $('fMirrorNote');
    if (note) note.textContent = FOOT_NOTE[state.trip] || '';
  }

  /* ---------------------------------------------------------------------
     Hotel mode

     Same shape as paintTrip: everything that changes with the mode happens
     here, once, so the panel cannot end up showing a group contact form beside
     a four-room limit.
     --------------------------------------------------------------------- */
  const HOTEL_FOOT_NOTE = {
    rooms: '',
    group: 'We reply to group enquiries within one working day.',
  };

  function paintHotelMode() {
    if (!root) return;
    const panel = root.querySelector('[data-panel="hotels"]');
    if (!panel) return;
    const group = state.hotelMode === 'group';

    panel.querySelectorAll('[data-hmode]').forEach(b => {
      const on = b.dataset.hmode === state.hotelMode;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-checked', String(on));
      b.tabIndex = on ? 0 : -1;
    });

    const grid = panel.querySelector('[data-hotel-fields]');
    if (grid) grid.classList.toggle('is-group', group);
    const contact = panel.querySelector('[data-hotel-group]');
    if (contact) contact.hidden = !group;

    /* The Search button is the card's, shared with every other panel, so its
       label is the one thing that has to be told which mode it is in. Group
       Deals does not search — it asks — and a button that still said "Search"
       would be describing the wrong action. */
    placeGo();
    paintSearchButton();
    paintNights();
  }

  function setHotelMode(next) {
    if (state.hotelMode === next) return;
    state.hotelMode = next;
    clearError();
    paintHotelMode();
  }

  /** The stay length, from the two dates. Written on every date change rather
   *  than at submit, because it is feedback about the choice being made. */
  function paintNights() {
    const out = $('hNights');
    if (!out) return;
    const n = nightsBetween(nativeDate('hIn'), nativeDate('hOut'));
    out.textContent = n ? n + (n === 1 ? ' Night' : ' Nights') : '\u2014';
  }

  /** Whole nights between two ISO days. */
  function nightsBetween(a, b) {
    if (!a || !b) return 0;
    const ms = new Date(b + 'T00:00:00') - new Date(a + 'T00:00:00');
    return Math.max(0, Math.round(ms / 86400000));
  }

  function setTrip(next) {
    if (state.trip === next) return;
    const was = state.trip;

    /* Carry the route the traveller has already typed across the switch.
       Reading the LIVE boxes, not `state` — the simple row only writes state
       when a search is submitted, so a route sitting in the inputs would
       otherwise be thrown away by pressing a trip-type pill. Seeded only into
       an EMPTY first leg, so coming back to Multi City does not overwrite an
       itinerary already planned. */
    if (next === 'multi' && was !== 'multi') {
      const rows = readRoutes();
      const first = rows[0];
      if (first && !first.from && !first.to) {
        setInput(routeInput(first.row, 'from'), $('fFrom'));
        setInput(routeInput(first.row, 'to'), $('fTo'));
        const dep = nativeDate('fDep');
        if (dep) setDate(first.row.querySelector('.date-display').id, dep);
      }
    } else if (next !== 'multi' && was === 'multi') {
      /* And back the other way, so the simple row is not blank after planning
         an itinerary in the multi-city one. */
      const first = readRoutes()[0];
      if (first && (first.from || first.to)) {
        if (!val('fFrom')) setInput($('fFrom'), routeInput(first.row, 'from'));
        if (!val('fTo')) setInput($('fTo'), routeInput(first.row, 'to'));
      }
    }

    state.trip = next;
    paintTrip();
  }

  /** Copy one airport box onto another, label and confirmed code together. */
  function setInput(target, source) {
    if (!target || !source || !source.value) return;
    target.value = source.value;
    target.dataset.key = source.dataset.key || '';
  }

  /* ---------------------------------------------------------------------
     Return route mirror

     Outbound HYD -> DXB means coming back DXB -> HYD. The two return boxes are
     written from the outbound ones on every edit rather than being editable
     copies, so they cannot drift out of step — and they are readonly for the
     same reason. When per-leg routes become a real feature, this is the one
     function that changes.
     --------------------------------------------------------------------- */
  function mirrorRoute() {
    const from = $('fFrom');
    const to = $('fTo');
    const rFrom = $('fRetFrom');
    const rTo = $('fRetTo');
    if (!from || !to || !rFrom || !rTo) return;
    rFrom.value = to.value;
    rTo.value = from.value;
  }

  /* ---------------------------------------------------------------------
     Reading the card
     --------------------------------------------------------------------- */
  const val = id => (($(id) || {}).value || '').trim();

  /** The ISO value behind a formatted date field. The visible input is a
   *  readonly display; the real value is on the type="date" sibling. */
  function nativeDate(displayId) {
    const el = $(displayId);
    const field = el && el.closest('.field-date');
    const native = field && field.querySelector('.date-native');
    return (native && native.value) || '';
  }

  /** "Hyderabad (HYD)" -> "HYD", falling back to the raw string so a hand-typed
   *  city is carried rather than silently dropped. airports.js owns the parsing
   *  because it owns the table it has to match against; this is the shim for
   *  the landing page's own bracket format when that file is absent. */
  function codeFrom(value) {
    if (typeof JPAirports !== 'undefined') return JPAirports.codeOf(value);
    const v = String(value || '').trim();
    const m = /\(([A-Za-z]{3})\)/.exec(v);
    return m ? m[1].toUpperCase() : v;
  }

  /** What an airport box actually means.
   *
   *  data-key FIRST: it is set only by choosing from the list, so it is a
   *  confirmed airport, and it survives a label this table happens to render
   *  differently from what the traveller typed. Free text falls through to
   *  parsing, because a picker must never be the ONLY way to fill a field. */
  function readAirport(el) {
    if (!el) return '';
    if (el.dataset && el.dataset.key) return el.dataset.key;
    return codeFrom(el.value);
  }

  const airportCode = id => readAirport($(id));

  /** "HYD:DXB:2026-09-10,DXB:BKK:2026-09-20" — the itinerary as one query
   *  parameter. Colons and commas survive a URL unescaped and stay readable in
   *  the address bar, which repeated legs[0][from]-style keys do not. */
  const encodeLegs = legs =>
    legs.map(l => [l.from, l.to, l.date].join(':')).join(',');

  function decodeLegs(raw) {
    return String(raw || '').split(',').map(part => {
      const bits = part.split(':');
      return { from: (bits[0] || '').toUpperCase(), to: (bits[1] || '').toUpperCase(), date: bits[2] || '' };
    }).filter(l => l.from && l.to);
  }

  /** "2:7,2" — one room per comma, adults first then each child's age.
   *
   *  Same shape and the same reasoning as encodeLegs above: the rooms array is
   *  the only nested value a hotel search carries, and URLSearchParams turns a
   *  nested value into the string "[object Object]". That is what this used to
   *  put in the address bar, which quietly threw away the child ages the search
   *  will not run without — a gate that costs the traveller a decision and then
   *  discards the answer. */
  const encodeRooms = list =>
    (list || []).map(r => [r.adults].concat(r.childAges || []).join(':')).join(',');

  function decodeRooms(raw) {
    return String(raw || '').split(',').filter(Boolean).map(part => {
      const bits = part.split(':').map(n => parseInt(n, 10));
      const ages = bits.slice(1).filter(Number.isFinite);
      return {
        adults: Number.isFinite(bits[0]) ? bits[0] : 2,
        children: ages.length,
        childAges: ages,
      };
    }).filter(r => r.adults > 0);
  }

  /** Everything the Flights page needs to reproduce this search.
   *
   *  The party and the cabin are read the same way for all three trip types,
   *  because there is only one of each on the card — see paintTrip. */
  function flightCriteria() {
    const party = pax ? pax.value() : { adults: 1, children: 0, infants: 0 };
    const cabin = (val('fCabin') || 'Economy').toLowerCase().replace(/\s+/g, '-');
    const base = {
      trip: state.trip,
      adults: party.adults,
      children: party.children,
      infants: party.infants,
      cabin: cabin,
      /* The special fare. `fareCategory` is the axis flight-filters.js already
         models, so the results page can narrow on it the day rows carry the
         field; until then it rides in the URL and changes nothing. */
      fare: state.fare || 'regular',
    };

    if (state.trip === 'multi') {
      const legs = readRoutes().map(l => ({ from: l.from, to: l.to, date: l.date }));
      return Object.assign(base, {
        /* ENCODED HERE, not by the caller. Criteria go into a URL by way of
           `new URLSearchParams(Object.entries(params))`, which stringifies an
           array of objects as "[object Object],[object Object]" — the itinerary
           arrived at the Flights page as literal garbage. Every value in this
           object is now a string or a number, which is what a query parameter
           can actually carry; whoever needs the array back calls decodeLegs. */
        legs: encodeLegs(legs),
        /* The first leg doubles as from/to/depart so a reader that knows
           nothing about itineraries still gets a sensible single search
           rather than three empty fields. */
        from: (legs[0] || {}).from || '',
        to: (legs[0] || {}).to || '',
        depart: (legs[0] || {}).date || '',
        ret: '',
      });
    }

    return Object.assign(base, {
      from: airportCode('fFrom'),
      to: airportCode('fTo'),
      depart: nativeDate('fDep'),
      /* Only a round trip has one. Sending a stale return date from a previous
         round-trip selection would search a trip nobody asked for. */
      ret: state.trip === 'round' ? nativeDate('fRet') : '',
    });
  }

  /** What a destination box means. A picked row sets data-key and wins. For
   *  free text, an exact destination match resolves to its key (so "goa" becomes
   *  the seeded Goa), and anything else falls through as the raw text — unlike an
   *  airport, which must be one of a fixed set, a hotel search accepts a typed
   *  property name. The hotels backend searches name/location/city via ``?q=``,
   *  so "Taj" typed and submitted without picking is a real search that returns
   *  the Taj (or an honest empty set), never a rejected destination and never a
   *  silent fall-back to the whole catalogue. An empty box still returns '' so
   *  the validator can ask where the traveller is going. */
  function readDestination() {
    const el = $('hDest');
    if (!el) return '';
    if (el.dataset.key) return el.dataset.key;
    const typed = el.value.trim();
    if (!typed) return '';
    return (typeof JPDestinations !== 'undefined')
      ? (JPDestinations.keyOf(typed) || typed)
      : typed;
  }

  const intOf = (id, dflt) => {
    const n = parseInt(val(id), 10);
    return Number.isFinite(n) ? n : dflt;
  };

  /** Everything the results page — or the group desk — needs.
   *
   *  Both modes share the first four fields, which is the whole reason those
   *  controls are rendered once: a switch between modes changes what is
   *  ASKED FOR, not what has already been said. */
  function hotelCriteria() {
    const group = state.hotelMode === 'group';
    const base = {
      mode: state.hotelMode,
      dest: readDestination(),
      checkIn: nativeDate('hIn'),
      checkOut: nativeDate('hOut'),
      nights: nightsBetween(nativeDate('hIn'), nativeDate('hOut')),
    };

    if (group) {
      return Object.assign(base, {
        rooms: intOf('hGroupRooms', 5),
        guests: intOf('hGroupGuests', 10),
        name: val('hName'),
        email: val('hEmail'),
        phone: val('hPhone'),
        company: val('hCompany'),
        notes: val('hNotes'),
      });
    }

    const list = rooms ? rooms.value() : [{ adults: 2, children: 0, childAges: [] }];
    const t = (typeof RoomsSelector !== 'undefined')
      ? RoomsSelector.totals(list) : { adults: 2, children: 0 };
    return Object.assign(base, {
      rooms: list.length,
      adults: t.adults,
      children: t.children,
      /* The per-room breakdown is what a hotel actually prices; the flat
         adults/children totals above are for the results filter.

         TWO REPRESENTATIONS, DELIBERATELY. `roomsDetail` is the array, for a
         caller in this tab that wants the structure (the validator reads it to
         find a missing age). `pax` is the same thing flattened, because that is
         what a URL can carry — whoever needs the array back calls decodeRooms,
         exactly as the Flights page does with decodeLegs. */
      roomsDetail: list,
      pax: encodeRooms(list),
      guests: t.adults + t.children,
    });
  }

  function criteria(kind) {
    if (kind === 'flights') return flightCriteria();
    if (kind === 'hotels') return hotelCriteria();
    if (kind === 'packages') return { type: val('pType'), month: val('pMonth') };
    /* An enquiry tab has no criteria to give — its panel carries its own link
       and the Search button is hidden on it. Gaming Tour Packages is one of
       these now (see gamingPanel); it used to build a destination/date/time
       payload here, back when it was a fourth search rather than an enquiry. */
    return {};
  }

  /* ---------------------------------------------------------------------
     Validation. Inline where the card can show it, and the field is focused
     so a keyboard user lands on the thing that is wrong.
     --------------------------------------------------------------------- */
  const VALIDATORS = {
    flights(p) {
      /* The party is checked FIRST, for every trip type. The popup cannot
         produce an illegal one, but a seeded URL can, and this is the last gate
         before a search runs. */
      if (typeof PaxSelector !== 'undefined' && !PaxSelector.isValid(p)) {
        return ['That combination of passengers is not allowed.', null];
      }

      if (p.trip === 'multi') {
        const rows = readRoutes();
        for (let i = 0; i < rows.length; i++) {
          const leg = rows[i];
          const at = role => (leg.row.querySelector('[data-swap-' + role + ']') || {}).id;
          const dateId = (leg.row.querySelector('.date-display') || {}).id;
          const n = i + 1;
          if (!leg.from) return ['Choose where flight ' + n + ' departs from.', at('from')];
          if (!leg.to) return ['Choose where flight ' + n + ' arrives.', at('to')];
          if (leg.from === leg.to) {
            return ['Flight ' + n + ' cannot start and end in the same city.', at('to')];
          }
          if (!leg.date) return ['Choose a departure date for flight ' + n + '.', dateId];
          if (i > 0 && leg.date < rows[i - 1].date) {
            return ['Flight ' + n + ' cannot depart before flight ' + i + '.', dateId];
          }
        }
        return null;
      }

      if (!p.from) return ['Choose where you are flying from.', 'fFrom'];
      if (!p.to) return ['Choose where you are flying to.', 'fTo'];
      if (p.from === p.to) return ['Origin and destination cannot be the same.', 'fTo'];
      if (!p.depart) return ['Choose a departure date.', 'fDep'];
      if (p.trip === 'round') {
        if (!p.ret) return ['Choose a return date, or switch to One Way.', 'fRet'];
        if (p.ret < p.depart) return ['The return date cannot be before departure.', 'fRet'];
      }
      return null;
    },
    hotels(p) {
      /* Common to both modes, and checked first — a group enquiry with no
         destination is as unanswerable as a search with none. */
      if (!p.dest) {
        const typed = val('hDest');
        return [typed
          ? 'We could not find that destination — pick one from the list.'
          : 'Tell us where you are going.', 'hDest'];
      }
      if (!p.checkIn) return ['Choose a check-in date.', 'hIn'];
      if (!p.checkOut) return ['Choose a check-out date.', 'hOut'];
      if (p.checkOut <= p.checkIn) {
        return ['Check-out must be at least one night after check-in.', 'hOut'];
      }

      if (p.mode === 'group') {
        if (p.rooms < 1) return ['How many rooms does the group need?', 'hGroupRooms'];
        if (p.guests < 1) return ['How many guests are you expecting?', 'hGroupGuests'];
        if (!p.name) return ['Tell us who to address the quote to.', 'hName'];
        if (!isEmail(p.email)) {
          return [p.email ? 'That email address does not look right.'
                          : 'We need an email address to send the quote to.', 'hEmail'];
        }
        if (!isPhone(p.phone)) {
          return [p.phone ? 'That phone number does not look right.'
                          : 'We need a phone number in case we have a question.', 'hPhone'];
        }
        return null;
      }

      if (!p.rooms) return ['Choose at least one room.', null];
      if (!p.adults) return ['Every room needs at least one adult.', null];
      /* Rule 8's last line: a child with no age cannot be priced, so the search
         does not proceed until every one has been answered. The popup is opened
         on the way so the answer is one click away rather than a hunt. */
      if (typeof RoomsSelector !== 'undefined' && !RoomsSelector.isComplete(p.roomsDetail)) {
        const m = RoomsSelector.missingAges(p.roomsDetail)[0];
        if (rooms) rooms.open();
        return ['Choose an age for child ' + m.child + ' in room ' + m.room + '.', null];
      }
      return null;
    },
    packages() { return null; },
    /* No `gaming` entry: it is an enquiry tab (see gamingPanel/SEARCHABLE)
       and VALIDATORS[kind] is only ever consulted for a searchable one — the
       lookup at the call site already falls through safely when a kind has
       no validator. */
  };

  /* ---------------------------------------------------------------------
     Inline errors — never alert(), never a toast that floats away from the
     field it is about.

     The message goes in the card's own footer beside the Search button and the
     offending field is outlined, rather than a message under each field: the
     grid rows are a fixed height and a paragraph appearing inside one pushes
     every other field down, which moves the control the traveller is about to
     click. One line in the footer says the same thing and nothing moves.
     --------------------------------------------------------------------- */
  function clearError() {
    if (!root) return;
    const box = root.querySelector('.search-foot-error');
    if (box) box.textContent = '';
    root.querySelectorAll('.is-invalid').forEach(el => {
      el.classList.remove('is-invalid');
      el.removeAttribute('aria-invalid');
    });
  }

  /* Deliberately permissive. These reject what is obviously not an address or
     a number; they do not try to decide what a valid one looks like worldwide,
     because the only real test is whether the reply arrives. */
  const isEmail = v => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(String(v || '').trim());
  const isPhone = v => (String(v || '').match(/\d/g) || []).length >= 8;

  function complain(message, focusId) {
    clearError();
    const box = root && root.querySelector('.search-foot-error');
    if (box) box.textContent = message;
    else if (typeof showToast === 'function') showToast(message, true);

    const el = focusId && $(focusId);
    if (!el) return;
    const field = el.closest('.field') || el;
    field.classList.add('is-invalid');
    el.setAttribute('aria-invalid', 'true');
    if (!el.disabled) {
      el.focus();
      /* A field inside a hidden mode block cannot be focused; scroll the card
         itself into view instead so the outline is at least visible. */
      if (document.activeElement !== el && root.scrollIntoView) {
        root.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }
    }
  }

  function submit() {
    /* The button is the card's now, not a panel's, so which product is being
       searched comes from whichever panel is showing rather than from where the
       button happens to sit. */
    const panel = root && root.querySelector('.search-panel.active');
    const kind = panel && panel.dataset.panel;
    if (!kind) return;

    /* Clear FIRST, so a message from the previous attempt cannot outlive the
       thing it was about. Switching tab or mode does not clear it, so without
       this a Group Deals complaint stays on screen through a switch to the
       standard flow and a search that then succeeds. */
    clearError();

    const params = criteria(kind);
    const check = VALIDATORS[kind];
    const bad = check ? check(params) : null;
    if (bad) { complain(bad[0], bad[1]); return; }

    /* PERSIST this product's search, now that it has validated, so the card can
       restore it on a later visit or a refresh. Per product — a flight search
       never touches the stored hotel one. A hotel GROUP enquiry is not a
       repeatable search and carries a name/email/phone, so it is not stored (the
       store also strips those keys, but not storing the enquiry at all is the
       clearer contract). */
    if (typeof JPSearchStore !== 'undefined'
        && !(kind === 'hotels' && params.mode === 'group')) {
      JPSearchStore.save(kind, params);
    }

    /* A search that ran is a search that is settled: on a phone the card folds
       back to its one-line summary so the results it just produced are the
       thing on screen, not the form that produced them. */
    setCollapsed(true);
    if (searchHandler) searchHandler(kind, params);
  }

  /* ---------------------------------------------------------------------
     Seeding — a search arriving in the URL, so the card shows what is being
     displayed underneath it rather than its own defaults.
     --------------------------------------------------------------------- */
  function setDate(displayId, iso) {
    const el = $(displayId);
    const field = el && el.closest('.field-date');
    if (!field || !iso) return;
    const native = field.querySelector('.date-native');
    native.value = iso;
    paintDate(field);
  }

  function paintDate(field) {
    const display = field.querySelector('.date-display');
    const native = field.querySelector('.date-native');
    if (!native.value) return;
    const d = new Date(native.value + 'T00:00:00');
    display.value = d.toLocaleDateString('en-US', { weekday: 'short' })
      + ', ' + d.getDate() + ' ' + d.toLocaleDateString('en-US', { month: 'short' });
  }

  /** @param p a flightCriteria()-shaped object; unknown fields are ignored. */
  function seedFlights(p) {
    if (!p) return;
    if (p.trip === 'oneway' || p.trip === 'round' || p.trip === 'multi') state.trip = p.trip;

    /* An itinerary arriving from a URL replaces the rows wholesale — this runs
       before anything is typed, so there is nothing to preserve. */
    const legs = typeof p.legs === 'string' ? decodeLegs(p.legs) : p.legs;
    if (legs && legs.length) {
      renderRoutes(legs.map(l => ({
        from: l.from ? labelFor(l.from) : '',
        to: l.to ? labelFor(l.to) : '',
        date: l.date || '',
      })));
    }
    /* `undefined` means "leave it alone"; an empty string means "clear it".
       The Flights page needs the second: arriving there with no criteria shows
       every departure from the base, and a To box still reading "Delhi (DEL)"
       would be describing a search the list below is not running. */
    if (p.from !== undefined) setAirport($('fFrom'), p.from);
    if (p.to !== undefined) setAirport($('fTo'), p.to);
    if (p.depart) setDate('fDep', p.depart);
    if (p.ret && state.trip === 'round') setDate('fRet', p.ret);
    if (p.cabin && $('fCabin')) {
      const want = String(p.cabin).replace(/-/g, ' ').toLowerCase();
      const hit = CABINS.find(c => c.toLowerCase() === want
        || (want === 'premium' && c === 'Premium Economy'));
      if (hit) $('fCabin').value = hit;
    }
    if (pax) pax.set({ adults: p.adults, children: p.children, infants: p.infants }, true);
    paintTrip();
    /* Same reason as seedHotels below: the strip must describe the search that
       was actually run, and seeding happens after render(). */
    paintSummary();
  }

  /** @param p a hotelCriteria()-shaped object; unknown fields are ignored. */
  function seedHotels(p) {
    if (!p) return;
    if (p.mode === 'rooms' || p.mode === 'group') state.hotelMode = p.mode;
    if (p.dest !== undefined && $('hDest')) {
      $('hDest').value = p.dest || '';
      $('hDest').dataset.key = p.dest || '';
    }
    if (p.checkIn) setDate('hIn', p.checkIn);
    if (p.checkOut) setDate('hOut', p.checkOut);
    if (rooms && p.roomsDetail && p.roomsDetail.length) rooms.set(p.roomsDetail, true);
    else if (rooms && p.rooms) {
      /* Only a room COUNT survived the URL — rebuild that many default rooms
         rather than dropping to one, and spread the adults across them. */
      const n = Math.max(1, Math.min(RoomsSelector.MAX_ROOMS, p.rooms));
      const adults = Math.max(n, p.adults || n * 2);
      rooms.set(Array.from({ length: n }, (_, i) => ({
        adults: Math.max(1, Math.floor(adults / n) + (i < adults % n ? 1 : 0)),
        children: 0, childAges: [],
      })), true);
    }
    if (p.groupRooms && $('hGroupRooms')) $('hGroupRooms').value = p.groupRooms;
    if (p.groupGuests && $('hGroupGuests')) $('hGroupGuests').value = p.groupGuests;
    paintHotelMode();
    paintNights();
    /* The strip describes the SEEDED search, not the card's defaults. Seeding
       runs after render(), so without this the folded card on a results page
       said "Wed, 2 Sep" over a list of the 10th. */
    paintSummary();
  }

  /** @param p a packages criteria object — {type, month}; others ignored.
   *
   *  The third seeder, and it exists for the same reason as the other two: the
   *  card on a results page has to show the search that produced the list
   *  under it. Without this, arriving at packages.html?type=…&month=… restored
   *  the RESULTS from the URL and left the card on its own defaults, so the
   *  page said "Casino Tour Package / July" over a search for something else.
   *
   *  A value the select does not offer is left alone rather than forced in:
   *  the options are the catalogue's, and appending an unknown one would
   *  invite a search for a package that does not exist. */
  function seedPackages(p) {
    if (!p) return;
    const set = (id, want) => {
      const el = $(id);
      if (!el || !want) return;
      const hit = Array.prototype.slice.call(el.options)
        .find(o => o.value.toLowerCase() === String(want).toLowerCase());
      if (hit) el.value = hit.value;
    };
    set('pType', p.type);
    set('pMonth', p.month);
    paintSummary();
  }

  /** Restore a product's last stored search into its panel, through the very
   *  same seeder a URL would use — one restore path, not a second one that could
   *  read the values differently. A no-op when nothing is stored (a first visit)
   *  or when the store is unavailable, so the panel keeps its defaults. */
  function restoreStored(kind) {
    if (typeof JPSearchStore === 'undefined') return;
    const saved = JPSearchStore.load(kind);
    if (!saved) return;
    if (kind === 'flights') {
      /* A remembered search is only a convenience: its dates go stale. A past
         departure (or a return before today) is dropped so the card keeps its
         "today" default instead of showing a day that can no longer be booked. */
      const today = isoDay(new Date());
      const fresh = Object.assign({}, saved);
      if (fresh.depart && fresh.depart < today) { delete fresh.depart; delete fresh.ret; }
      if (fresh.ret && fresh.ret < today) delete fresh.ret;
      if (Array.isArray(fresh.legs)) {
        fresh.legs = fresh.legs.map(l => (l && l.date && l.date < today ? Object.assign({}, l, { date: '' }) : l));
      }
      seedFlights(fresh);
    }
    else if (kind === 'hotels') seedHotels(saved);
    else if (kind === 'packages') seedPackages(saved);
  }

  /** "HYD" -> "Hyderabad (HYD)", or the bare code if airports.js is absent. */
  function labelFor(code) {
    return (typeof JPAirports !== 'undefined') ? JPAirports.label(code) : String(code || '');
  }

  /** Write an airport box the way a PICK would: label in the value, code in
   *  data-key. A seeded field that set only the text would be re-parsed on
   *  submit, which is fine for "Hyderabad (HYD)" and wrong for anything the
   *  table renders differently from what came down the wire. */
  function setAirport(el, code) {
    if (!el) return;
    el.value = code ? labelFor(code) : '';
    el.dataset.key = code ? String(code).toUpperCase() : '';
  }

  /* ---------------------------------------------------------------------
     Wiring
     --------------------------------------------------------------------- */
  /* The two sub-lines follow fields the traveller edits, so they repaint on
     any input inside the card as well as after every structural repaint.
     Delegated on the card root: multi-city rows are added and removed at
     runtime and a per-field listener would miss the new ones. */
  function bindSubLabels() {
    if (!root) return;
    ['input', 'change'].forEach(ev =>
      root.addEventListener(ev, () => paintSubLabels(), true));
    paintSubLabels();
  }

  function bind() {
    bindSubLabels();

    /* The special fare. Delegated on the card root because the flights panel
       is re-rendered whenever the trip type changes. */
    root.addEventListener('click', e => {
      const fare = e.target.closest('[data-fare]');
      if (fare) {
        state.fare = fare.dataset.fare;
        root.querySelectorAll('[data-fare]').forEach(b => {
          const on = b.dataset.fare === state.fare;
          b.classList.toggle('is-on', on);
          b.setAttribute('aria-pressed', String(on));
        });
        return;
      }
    });
    /* The collapsed summary. Delegated so it survives a re-render, and it
       repaints on any change inside the card so the strip is never describing
       a search the fields no longer hold. */
    root.addEventListener('click', e => {
      if (e.target.closest('[data-search-strip]')) {
        setCollapsed(!root.classList.contains('is-collapsed'));
        return;
      }
      /* Anything else clicked in here might have changed a value — the pax and
         rooms popups commit on their own buttons, which fire no `change`. */
      paintSummary();
    });
    root.addEventListener('change', paintSummary);

    /* Product tabs. Arrow keys walk the strip and Home/End jump to its ends —
       role="tablist" promises that and the browser gives us nothing, because
       the tabs are buttons. Selection follows focus, which is the right
       pattern here: every panel is already built, so moving along the strip
       costs nothing and the traveller sees each product as they arrive at it. */
    const tabBtns = Array.prototype.slice.call(root.querySelectorAll('.search-tab'));
    /* GAMING IS A REDIRECT, NOT A TAB SWITCH. Every other product answers to
       activateTab() and stays on this page; Gaming Tour Packages instead goes
       straight to the enquiry form (gaming-packages.html) — the "destination /
       date / time" search this tab used to run is gone (see gamingPanel).
       Intercepted here, before activateTab ever runs, so activateTab's own
       contract ("never navigates") stays true for every caller that still
       relies on it — app.js's voice search among them. */
    const goToTab = btn => {
      if (btn.dataset.tab === 'gaming') { window.location.href = '/gaming-packages'; return; }
      if (btn.dataset.tab === 'cabs' && !state.services) { window.location.href = '/cabs'; return; }
      activateTab(btn.dataset.tab);
      btn.focus();
    };
    /* The Visa panel's own button carries the destination and travellers to
       /visa. It is a link first (works with no script), enhanced here. */
    const visaGo = root.querySelector('[data-visa-go]');
    if (visaGo) visaGo.addEventListener('click', e => {
      const dest = val('vDest'), trav = val('vTrav');
      const q = [];
      if (dest) q.push('dest=' + encodeURIComponent(dest));
      if (trav && trav !== '1') q.push('travellers=' + encodeURIComponent(trav));
      e.preventDefault();
      window.location.href = '/visa' + (q.length ? '?' + q.join('&') : '');
    });
    /* Refresh the country list from the live visa catalogue. Same API_BASE
       rule as the other pages: same-origin, except the static dev ports. */
    const visaSel = root.querySelector('#vDest');
    if (visaSel && window.fetch) {
      const base = (['localhost', '127.0.0.1'].includes(location.hostname) && ['5500', '5501', '8420'].includes(location.port))
        ? 'http://127.0.0.1:8000' : '';
      fetch(base + '/api/visa/catalogue').then(r => (r.ok ? r.json() : null)).then(cat => {
        if (!cat || !Array.isArray(cat.destinations) || !cat.destinations.length) return;
        const keep = visaSel.value;
        visaSel.innerHTML = '<option value="">Choose a country</option>' + cat.destinations
          .slice().sort((a, b) => a.order - b.order)
          .map(d => '<option value="' + esc(d.slug) + '">' + esc(d.short || d.name) + '</option>').join('');
        if (keep) visaSel.value = keep;
      }).catch(() => { /* keep the built-in list */ });
    }

    /* SERVICE PANELS (landing card only — SERVICE_FORMS). The pills are a
       radio group like the trip type; the button opens that service's page
       with what was typed. Each button is a plain link first, so it still
       opens the page with no script. Dates cannot be in the past. */
    root.querySelectorAll('[data-svc-date]').forEach(d => { d.min = isoDay(new Date()); });
    root.querySelectorAll('[data-svc-pills]').forEach(g => {
      const pills = Array.prototype.slice.call(g.querySelectorAll('.bc-pill'));
      const pick = b => pills.forEach(x => {
        const on = x === b;
        x.classList.toggle('is-on', on);
        x.setAttribute('aria-checked', String(on));
        x.tabIndex = on ? 0 : -1;
      });
      g.addEventListener('click', e => { const b = e.target.closest('.bc-pill'); if (b) pick(b); });
      g.addEventListener('keydown', e => {
        const at = pills.indexOf(document.activeElement);
        if (at < 0) return;
        const step = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0;
        if (!step) return;
        e.preventDefault();
        const b = pills[(at + step + pills.length) % pills.length];
        pick(b); b.focus();
      });
    });
    root.querySelectorAll('[data-svc-go]').forEach(a => a.addEventListener('click', e => {
      const f = SERVICE_FORMS[a.dataset.svcGo];
      const panel = a.closest('.search-panel');
      if (!f || !panel) return;
      const q = new URLSearchParams();
      const group = panel.querySelector('[data-svc-pills]');
      const pill = group && group.querySelector('.bc-pill.is-on');
      if (pill) q.set(group.dataset.svcPills, pill.dataset.value);
      panel.querySelectorAll('input[name], select[name]').forEach(el => {
        const v = String(el.value || '').trim();
        if (v) q.set(el.name, v);
      });
      e.preventDefault();
      const qs = q.toString();
      window.location.href = f.href + (qs ? '?' + qs : '');
    }));
    bindCabsPanel();

    tabBtns.forEach(btn => {
      btn.addEventListener('click', () => {
        if (btn.dataset.tab === 'gaming') { window.location.href = '/gaming-packages'; return; }
        /* Visa is a page of its own (search, popular and trending countries),
           not a two-field panel — the /visa page opens with its own intro. */
        if (btn.dataset.tab === 'visa' && !state.services) { window.location.href = '/visa'; return; }
        /* The landing card (state.services) shows the Visa panel in place,
           like every other service — its button then opens /visa. Cabs the
           same: on the landing card its in-place panel hands the search to
           /cabs (cabs.js reads it back); every other card's Cabs tab opens
           /cabs directly. */
        if (btn.dataset.tab === 'cabs' && !state.services) { window.location.href = '/cabs'; return; }
        activateTab(btn.dataset.tab);
      });
      btn.addEventListener('keydown', e => {
        const at = tabBtns.indexOf(btn);
        let to = -1;
        if (e.key === 'ArrowRight' || e.key === 'ArrowDown') to = (at + 1) % tabBtns.length;
        else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') to = (at - 1 + tabBtns.length) % tabBtns.length;
        else if (e.key === 'Home') to = 0;
        else if (e.key === 'End') to = tabBtns.length - 1;
        else return;
        e.preventDefault();
        goToTab(tabBtns[to]);
      });
    });

    /* Trip type. Arrow keys walk the group, which is what role="radiogroup"
       promises — the pills are buttons, so the browser gives us nothing. */
    const tripBtns = Array.prototype.slice.call(root.querySelectorAll('.trip-type'));
    tripBtns.forEach(btn => {
      btn.addEventListener('click', () => setTrip(btn.dataset.trip));
      btn.addEventListener('keydown', e => {
        let to = -1;
        const at = tripBtns.indexOf(btn);
        if (e.key === 'ArrowRight' || e.key === 'ArrowDown') to = (at + 1) % tripBtns.length;
        else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') to = (at - 1 + tripBtns.length) % tripBtns.length;
        else return;
        e.preventDefault();
        setTrip(tripBtns[to].dataset.trip);
        tripBtns[to].focus();
      });
    });

    /* Swap. Delegated and scope-based: ONE handler serves the outbound row and
       every multi-city leg, because each of them declares a [data-swap-scope]
       around its own pair. Per-row handlers would have to be attached to rows
       that do not exist yet. */
    root.addEventListener('click', e => {
      const btn = e.target.closest('.swap-btn');
      if (!btn || !root.contains(btn)) return;
      const scope = btn.closest('[data-swap-scope]');
      if (!scope) return;
      const from = scope.querySelector('[data-swap-from]');
      const to = scope.querySelector('[data-swap-to]');
      if (!from || !to) return;
      const tmp = from.value;
      from.value = to.value;
      to.value = tmp;
      /* data-key travels with the text. Swapping the labels alone would leave
         each box asserting the airport the OTHER one is now showing, and
         readAirport trusts the key first. */
      const tmpKey = from.dataset.key || '';
      from.dataset.key = to.dataset.key || '';
      to.dataset.key = tmpKey;
      /* Only the outbound row has a mirror to keep up to date; a multi-city
         leg is its own route. */
      if (scope.hasAttribute('data-trip-fields')) mirrorRoute();
    });

    /* Add / remove a leg. Delegated for the same reason as the swap. */
    const add = $('mcAdd');
    if (add) {
      add.addEventListener('click', () => {
        /* Route continuity: the new leg starts where the last one ended, and
           only the origin is filled — where they go next is the question being
           asked, and answering it for them is not help. */
        const rows = readRoutes();
        const last = rows[rows.length - 1];
        const row = appendRoute({ from: last ? inputValue(last.row, 'to') : '' }, true);
        /* Focus the box the traveller has to fill in next, not the row. */
        const next = row && row.querySelector('[data-swap-to]');
        if (next) next.focus();
      });
    }

    root.addEventListener('click', e => {
      const rm = e.target.closest('[data-mc-remove]');
      if (rm && root.contains(rm)) removeRoute(rm.dataset.mcRemove);
    });

    /* Date fields present at mount. Rows added later are wired by bindRoute,
       which is the same code — see bindDateField. */
    root.querySelectorAll('.field-date').forEach(bindDateField);

    mountAirportPair('fFrom', 'fTo');

    /* The mirror follows the outbound boxes however they are edited. */
    ['fFrom', 'fTo'].forEach(id => {
      const el = $(id);
      if (el) {
        el.addEventListener('input', mirrorRoute);
        el.addEventListener('change', mirrorRoute);
      }
    });

    /* --- Hotels --------------------------------------------------------- */
    const modeBtns = Array.prototype.slice.call(root.querySelectorAll('[data-hmode]'));
    modeBtns.forEach(btn => {
      btn.addEventListener('click', () => setHotelMode(btn.dataset.hmode));
      btn.addEventListener('keydown', e => {
        let to = -1;
        const at = modeBtns.indexOf(btn);
        if (e.key === 'ArrowRight' || e.key === 'ArrowDown') to = (at + 1) % modeBtns.length;
        else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') to = (at - 1 + modeBtns.length) % modeBtns.length;
        else return;
        e.preventDefault();
        setHotelMode(modeBtns[to].dataset.hmode);
        modeBtns[to].focus();
      });
    });

    mountDestination('hDest');

    /* Typing anywhere clears a standing error — leaving "we need an email" up
       while one is being typed is the form arguing with the person filling it. */
    root.addEventListener('input', e => {
      if (e.target.closest('.field')) clearError();
    });

    /* Search — one button for the whole card. */
    const go = root.querySelector('.search-go');
    if (go) go.addEventListener('click', e => { e.preventDefault(); submit(); });
  }

  /** Click opens the native picker, the chosen day is formatted into the
   *  display input, and the real value stays on the hidden one.
   *
   *  Its own function because multi-city rows appear after bind() has run and
   *  need exactly this, not a copy of it. */
  function bindDateField(field) {
    const display = field.querySelector('.date-display');
    const native = field.querySelector('.date-native');
    if (!display || !native) return;
    const openPicker = () => {
      if (display.disabled) return;
      if (native.showPicker) {
        try { native.showPicker(); } catch (e) { native.focus(); }
      } else {
        native.focus();
        native.click();
      }
    };
    display.addEventListener('click', openPicker);
    /* The calendar glyph, delegated from the field: JPIcon.mount() swaps the
       <i data-jp-icon> placeholder for its rendered <span> AFTER this runs,
       so a listener bound to the placeholder was lost and a click on the
       icon did nothing. */
    field.addEventListener('click', e => { if (e.target.closest('.cal-icon')) openPicker(); });
    native.addEventListener('change', () => {
      paintDate(field);
      clearError();

      /* Check-out cannot be the arrival day — a stay is at least one night —
         so the floor moves with check-in, and a date that has just become
         impossible is corrected here rather than rejected at submit. */
      if (field.dataset.hf === 'in') {
        const out = root.querySelector('[data-hf="out"] .date-native');
        if (out) {
          const floor = addDays(native.value, 1);
          out.min = floor;
          if (out.value && out.value <= native.value) {
            out.value = floor;
            paintDate(out.closest('.field-date'));
          }
        }
      }
      if (field.dataset.hf === 'in' || field.dataset.hf === 'out') paintNights();

      /* A return can never precede departure, so move the floor with it and
         drop a now-impossible return rather than failing at submit. */
      if (field.dataset.fg === 'dep') {
        const ret = root.querySelector('[data-fg="ret"] .date-native');
        if (ret) {
          ret.min = native.value;
          if (ret.value && ret.value < native.value) {
            ret.value = '';
            $('fRet').value = '';
          }
        }
      }

      /* A RETURN DATE CHOSEN ON ONE WAY MAKES IT A ROUND TRIP. setTrip() is
         the one path every trip change takes, so the pills, the mirrored
         route and the foot note all follow; it re-creates nothing, so From,
         To, the departure, the passengers and the cabin are exactly as they
         were. paintTrip() only clears the return when the trip is NOT round,
         so the date just picked survives the switch. A return earlier than
         the departure is not corrected here: the picker's `min` already
         refuses one, and VALIDATORS.flights still rejects it at submit. */
      if (field.dataset.fg === 'ret' && native.value && state.trip === 'oneway') {
        setTrip('round');
      }
    });
  }

  /** The return date's floor: the departure day, or today before one is
   *  chosen. Set at mount and after seeding, not only when the departure
   *  changes — the return is open on One Way now, and without a floor its
   *  picker offered every day before the trip had even started. */
  function syncReturnFloor() {
    if (!root) return;
    const ret = root.querySelector('[data-fg="ret"] .date-native');
    if (!ret) return;
    ret.min = nativeDate('fDep') || isoDay(new Date());
  }

  /* ---------------------------------------------------------------------
     Airport picker

     The LISTBOX is SearchWidgets.mountAutocomplete — the same one the hotels
     and packages panels use, so the keyboard handling, the grouping and the
     blur timing exist once. The AIRPORTS are airports.js. This function is only
     the join between them, which is all that was ever particular to flights.

     Degrades to a plain text box if either file is missing: the field still
     accepts "Hyderabad (HYD)" or "Kolkata" and readAirport() still resolves it,
     so a picker that fails to load costs suggestions, not the search.
     --------------------------------------------------------------------- */
  /** Keep a dropdown pinned under its input as a FIXED element.
   *
   *  WHY IT IS NOT SIMPLY ABSOLUTE INSIDE THE FIELD. The card lives in .hero,
   *  which is overflow:hidden (main.css) — an absolutely positioned list opening
   *  from a field near the top of the card runs about 100px past the hero's
   *  bottom edge and is cut off there. Same problem the passenger popover had,
   *  same answer: fixed positioning has no clipping ancestor to fight.
   *
   *  Driven by a MutationObserver rather than by mountAutocomplete calling us,
   *  because the shared widget shows and hides the list by setting [hidden] and
   *  owes this file no hook. Watching the attribute means the widget stays
   *  general and the hotels panel, which has no hero to be clipped by, needs no
   *  change at all. */
  function anchorDropdown(input, list) {
    /* PORTALLED TO <body>, AND position:fixed IS NOT ENOUGH ON ITS OWN.
       .search-card carries `backdrop-filter: blur(20px)` (main.css) — and a
       backdrop-filter makes the element a containing block for fixed-position
       DESCENDANTS, exactly as transform does. Left inside the card, the list
       resolved its coordinates against the card instead of the viewport and
       landed 500px down the page from the field it belongs to. Out here there
       is no such ancestor, which is the same reason the passenger popover is
       moved out.

       data-ap-owner is how a portalled list is later matched back to its input,
       for both the styling hook and the sweep below. */
    list.dataset.apOwner = input.id;
    document.body.appendChild(list);

    const place = () => {
      /* Anchored to the FIELD, not the input: the input is inset by the field's
         18px of padding, and a list that lined up with the text rather than
         with the box it came out of reads as belonging to nothing. */
      const field = input.closest('.field') || input;
      const r = field.getBoundingClientRect();
      const gap = 6;
      /* The field is the floor, not the width. "Thiruvananthapuram (TRV)" does
         not fit in a 176px column, and a suggestion list that truncates its
         suggestions is not helping anyone choose between them. */
      list.style.minWidth = r.width + 'px';
      const w = list.offsetWidth;
      list.style.left = Math.max(8, Math.min(r.left, window.innerWidth - w - 8)) + 'px';
      /* Flip above when the space below is short — a phone in landscape has
         very little of it. */
      const below = window.innerHeight - r.bottom;
      const h = list.offsetHeight;
      list.style.top = (below < h + gap && r.top > below)
        ? Math.max(8, r.top - h - gap) + 'px'
        : (r.bottom + gap) + 'px';
    };

    let raf = 0;
    const reposition = () => {
      if (raf || list.hidden) return;
      raf = requestAnimationFrame(() => { raf = 0; if (!list.hidden) place(); });
    };

    new MutationObserver(() => {
      if (list.hidden) {
        window.removeEventListener('scroll', reposition, true);
        window.removeEventListener('resize', reposition);
      } else {
        place();
        window.addEventListener('scroll', reposition, true);
        window.addEventListener('resize', reposition);
      }
    }).observe(list, { attributes: true, attributeFilter: ['hidden'] });

    /* The widget repaints the list in place while typing, which changes its
       height without touching [hidden]. */
    new MutationObserver(() => { if (!list.hidden) place(); })
      .observe(list, { childList: true });
  }

  /** Portalled lists whose input has left the document — a removed multi-city
   *  leg, or a previous render of the whole card. They cannot remove themselves
   *  because they are no longer anywhere near the node that was deleted. */
  function sweepDropdowns() {
    document.querySelectorAll('.tx-ap-list[data-ap-owner]').forEach(list => {
      if (!document.getElementById(list.dataset.apOwner)) list.remove();
    });
  }

  function mountAirport(inputId, pairedId) {
    if (typeof SearchWidgets === 'undefined' || typeof JPAirports === 'undefined') return null;
    const input = $(inputId);
    const list = $(inputId + 'List');
    if (!input || !list) return null;
    anchorDropdown(input, list);
    /* Typing replaces rather than appends. Landing a caret at the end of
       "Hyderabad (HYD)" and expecting the traveller to clear it first is how a
       filled field becomes harder to change than an empty one. */
    input.addEventListener('focus', () => input.select());

    return SearchWidgets.mountAutocomplete(inputId, {
      source: q => {
        /* A FILLED BOX IS NOT A QUERY. The widget passes the input's value, and
           on focus that value is the label of the airport already chosen —
           "Hyderabad (HYD)" matches no city, so opening a filled field showed an
           empty list. Recognising the box's own label as "nothing typed yet"
           makes focus offer alternatives, which is what opening it is for. */
        const chosen = input.dataset.key;
        const query = (chosen && q === JPAirports.label(chosen)) ? '' : q;
        /* The other half of the pair is excluded live rather than validated
           afterwards: offering the origin as a destination only to reject it on
           submit is a worse way to say the same thing. */
        return JPAirports.match(query, pairedId ? readAirport($(pairedId)) : '');
      },
      emptyText: 'No airports match that — try a city name or a 3-letter code.',
      format: r => JPAirports.label(r.code),
      onPick: r => {
        JPAirports.remember(r.code);
        /* The return leg follows the outbound however it is filled in, and a
           pick does not fire `input`. */
        mirrorRoute();
        /* The airport line under the box for the same reason, and it is the
           same omission: bindSubLabels listens for input/change on the card
           root, which a pick does not send either. It showed as a blank line
           under a box the traveller had just filled. */
        paintSubLabels();
      },
    });
  }

  /** The destination box. Same shared listbox as the airport pickers, pointed
   *  at destinations.js instead — the widget does not know or care which. */
  function mountDestination(inputId) {
    if (typeof SearchWidgets === 'undefined' || typeof JPDestinations === 'undefined') return null;
    const input = $(inputId);
    const list = $(inputId + 'List');
    if (!input || !list) return null;
    anchorDropdown(input, list);
    input.addEventListener('focus', () => input.select());
    return SearchWidgets.mountAutocomplete(inputId, {
      source: q => {
        /* Focusing a filled box offers alternatives rather than filtering by
           the label already in it — see mountAirport for the same reasoning. */
        const chosen = input.dataset.key;
        return JPDestinations.match(chosen && q === chosen ? '' : q);
      },
      emptyText: 'No destinations match that — try a city, area or hotel name.',
      format: r => r.label,
      onPick: r => JPDestinations.remember(r.key),
    });
  }

  /** Both airport boxes of a scope, wired to exclude each other. */
  function mountAirportPair(fromId, toId) {
    mountAirport(fromId, toId);
    mountAirport(toId, fromId);
  }

  /** Everything a freshly appended multi-city row needs. The swap and the
   *  remove button are delegated from the card, so only the date picker and the
   *  two airport pickers are actually per-row. */
  function bindRoute(row) {
    const field = row.querySelector('.field-date');
    if (field) {
      bindDateField(field);
      /* A multi-city leg can never depart in the past, same as the one-way
         departure. The native picker honours min, so a past day is greyed out
         and manual entry is refused; the backend stays authoritative. */
      const native = field.querySelector('.date-native');
      if (native && !native.min) native.min = isoDay(new Date());
    }
    const from = routeInput(row, 'from');
    const to = routeInput(row, 'to');
    if (from && to) mountAirportPair(from.id, to.id);
  }

  /* ---------------------------------------------------------------------
     Entry
     --------------------------------------------------------------------- */
  /**
   * @param {Element|string} host   element (or id) the card is rendered into
   * @param {Object} [opts]
   * @param {string} [opts.tab]     which product this card searches; the only
   *                                panel it builds. Defaults to flights.
   * @param {Object} [opts.flights] criteria to seed the flights panel with
   */
  function render(host, opts) {
    const el = typeof host === 'string' ? document.getElementById(host) : host;
    if (!el) return null;
    opts = opts || {};
    /* THE LANDING CARD is the one mount that arrives with no instructions at
       all — no tab to open on and no search to seed. A results page always
       names its product (opts.tab) and seeds the search that produced its list.
       Only the landing card remembers its open tab, and only it restores a
       stored search (the others have the URL as their source of truth). */
    landingScope = !opts.tab && !opts.flights && !opts.hotels && !opts.packages && !opts.bar;
    /* All eleven services (see SERVICE_TABS) — the landing card only. */
    state.services = !!opts.services && landingScope && !opts.results;

    /* WHICH product this card is. Unknown names fall back to flights rather
       than rendering an empty card. */
    if (opts.tab && PANELS[opts.tab]) state.tab = opts.tab;
    else if (typeof JPSearchStore !== 'undefined') {
      /* No tab asked for: reopen the one the traveller last used here. 'gaming'
         is never stored (it redirects), so a stored tab is always a real panel,
         but PANELS is checked anyway — a value from an older build must not pick
         a panel that no longer exists. */
      const savedTab = JPSearchStore.loadTab();
      if (savedTab && PANELS[savedTab] && savedTab !== 'gaming'
          && tabList().some(t => t.id === savedTab)
          /* Cabs is restored only on the landing card, where it has an
             in-place panel; elsewhere its tab navigates to /cabs. */
          && (state.services || savedTab !== 'cabs')) state.tab = savedTab;
    }
    /* ?tab=flights|hotels|packages: the site header's product links, clicked
       from any other page, land here asking for that product's card. It beats
       the remembered tab, and is dropped from the address so a refresh or a
       later visit goes back to the remembered one. */
    if (landingScope) {
      try {
        const want = new URLSearchParams(window.location.search).get('tab');
        if (want === 'flights' || want === 'hotels' || want === 'packages') {
          state.tab = want;
          wantFocus = true;
          const u = new URL(window.location.href);
          u.searchParams.delete('tab');
          window.history.replaceState(null, '', u.pathname + u.search + u.hash);
        }
      } catch (e) { /* no URL API: the remembered tab opens, as before */ }
    }
    state.bar = !!opts.bar;
    state.premium = !!opts.premium && !state.bar;
    /* RESULTS CONTEXT. A card mounted above a page of results (flights.html)
       edits ONE product's search; choosing a different product there is
       navigation, which the site header owns. So a results card drops the
       product tabs and the landing page's trust row, and carries `.is-results`
       so hero-shell's header lets a product link NAVIGATE rather than switching
       this card's tab in place. Independent of `premium` (the visual skin) and
       of `bar` (the old compact layout, unused now). Landing and the Modify
       editor pass nothing, so they are unaffected. */
    state.results = !!opts.results;

    el.innerHTML = cardHtml();
    /* Anything portalled out by a previous render is orphaned the moment the
       card's markup is replaced. */
    sweepDropdowns();
    root = el.querySelector('.search-card');
    armHeroVideos();

    /* Departure defaults to today so the card is submittable without a date
       hunt; the return is deliberately left empty, because a guessed return
       date is a trip nobody planned. */
    setDate('fDep', isoDay(new Date()));
    const depNative = root.querySelector('[data-fg="dep"] .date-native');
    if (depNative) depNative.min = isoDay(new Date());

    /* Mount-guarded: a card built for a non-flights product has no #fPaxField
       to hang the picker on, and the selectors do not check for themselves. */
    if (typeof PaxSelector !== 'undefined' && $('fPaxField')) {
      pax = PaxSelector.create({
        mount: $('fPaxField'),
        label: 'Passengers',
        value: { adults: 1, children: 0, infants: 0 },
      });
      /* The selector writes its own markup into the field, so its glyph is
         added after it rather than in flightsPanel(). */
      if (state.premium) $('fPaxField').insertAdjacentHTML('afterbegin', fieldIcon('userRound'));
    }

    if (typeof RoomsSelector !== 'undefined' && $('hRoomsField')) {
      rooms = RoomsSelector.create({
        mount: $('hRoomsField'),
        label: 'Rooms & Guests',
        value: [RoomsSelector.blankRoom()],
        onChange: () => clearError(),
      });
    }

    /* Tomorrow and the night after: a hotel search with no dates is not a
       search, and today/tomorrow is the shortest real stay. */
    const today = new Date();
    setDate('hIn', addDays(isoDay(today), 1));
    setDate('hOut', addDays(isoDay(today), 2));
    const inNative = root.querySelector('[data-hf="in"] .date-native');
    const outNative = root.querySelector('[data-hf="out"] .date-native');
    if (inNative) inNative.min = isoDay(today);
    if (outNative) outNative.min = addDays(isoDay(today), 2);

    bind();
    /* Two empty legs, because one leg is not a multi-city trip and asking the
       traveller to press Add before they can type anything is a step with no
       purpose. seedFlights replaces these if an itinerary arrives in the URL. */
    renderRoutes();
    /* SEED, in order of precedence. A search handed in through opts — the one in
       the page's URL — wins, because it is what the results underneath are
       showing. With none, the card restores this product's last stored search.
       With neither (a first-ever visit), the panel keeps its premium defaults:
       nothing is invented, and no other product's search is ever shown here. */
    if (opts.flights) seedFlights(opts.flights);
    else restoreStored('flights');
    if (opts.hotels) seedHotels(opts.hotels);
    else restoreStored('hotels');
    if (opts.packages) seedPackages(opts.packages);
    else restoreStored('packages');
    paintTrip();
    paintHotelMode();
    paintNights();
    activateTab(state.tab);
    paintSummary();
    if (typeof JPIcon !== 'undefined') JPIcon.mount(root);
    if (wantFocus) {
      wantFocus = false;
      const card = root;
      /* After layout, the way hero-shell's own header tab switch does it. */
      const go = () => requestAnimationFrame(() => revealHero(card));
      if (document.readyState === 'complete') go();
      else window.addEventListener('load', go, { once: true });
    }
    return root;
  }

  /** Bring the hero scene into view: the headline just under the fixed header, the card below it.
   *
   *  A header product link has already switched the card to its tab; this decides what the visitor
   *  SEES. The headline ("The World Awaits You.") is part of the page and stays: the target is the
   *  headline's top edge (or the card's, on a page with no headline) placed just below the header,
   *  and at or near the top of the page it is simply the top — the homepage exactly as it opens.
   *
   *  It measures LAYOUT positions (offsetTop), not painted ones: the card and the copy sit on
   *  transforms while the opening sequence and the hero's scroll motion run, and a painted
   *  rectangle is off by however far through them it happens to be. The header's height is the
   *  taller of what it is now and what it becomes (the bar is a compact strip while scrolled and
   *  full height near the top, where this lands). The fonts change the hero's size as they arrive,
   *  so it measures once more when they are in. */
  function revealHero(card) {
    const el = card || root;
    if (!el) return;
    const calm = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const place = () => {
      const bar = document.querySelector('#siteHeader .jw-hdr__bar') || document.getElementById('siteHeader');
      const full = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--ds-header-h')) || 0;
      const barH = Math.max(bar ? bar.offsetHeight : 0, full);
      const anchor = document.querySelector('.cine-copy, .sg-hero__copy') || el;
      let layoutTop = 0;
      for (let n = anchor; n; n = n.offsetParent) layoutTop += n.offsetTop;
      let top = Math.round(layoutTop - barH - 24);
      if (top < 40) top = 0;                       // the hero as it opens: nothing to move
      if (Math.abs(top - window.pageYOffset) < 2) return;
      window.scrollTo({ top, behavior: calm ? 'auto' : 'smooth' });
    };
    place();
    if (document.fonts && document.fonts.status !== 'loaded') {
      document.fonts.ready.then(() => requestAnimationFrame(place));
    }
  }

  return {
    render,
    revealHero,
    /* The itinerary codec is exported because the Flights page has to read the
       same `legs=` parameter this card writes. One encoder, one decoder. */
    encodeLegs,
    decodeLegs,
    /* Same pair for the hotel party, so a results page can get the per-room
       breakdown (and the child ages) back out of the URL. */
    encodeRooms,
    decodeRooms,
    activateTab,
    criteria,
    flightCriteria,
    seedFlights,
    seedHotels,
    seedPackages,
    paintTrip,
    paintHotelMode,
    get hotelMode() { return state.hotelMode; },
    hotelCriteria,
    roomsValue: () => (rooms ? rooms.value() : []),
    setSearchHandler(fn) { searchHandler = fn; },
    /* hero-shell folds the card on the results pages; only it knows the
       page is a results page rather than the landing page. */
    setCollapsed,
    /* The group-enquiry submission is the search handler's job, not the card's
       — the card does not know where an enquiry goes any more than it knows
       which page a search lands on. These are how it reports back. */
    setBusy,
    showGroupSuccess,
    complain,
    clearError,
    get trip() { return state.trip; },
    get tab() { return state.tab; },
    passengers: () => (pax ? pax.value() : { adults: 1, children: 0, infants: 0 }),
  };
})();
