'use strict';
/* ===========================================================================
   hotel-results.js — the Hotel Results screen.
   ===========================================================================
   The professional three-column results layout: filters on the left, the
   result cards in the middle, the booking summary on the right, with a search
   summary bar, a horizontal stepper and a sticky action bar.

   WHAT THIS FILE IS ALLOWED TO SAY. Every figure on this screen is either a
   column in `customer_hotels` / `customer_hotel_rooms`, or is derived from one
   by a rule written down here and in the pricing service. Nothing is invented.
   That rules out four things the reference screens show which this data cannot
   support, and they are omitted rather than faked:

       review count ("2,348 reviews")   no column, and no source to fill one
       property type facet              every property here is a hotel
       strikethrough "was" price        no historical rate is recorded
       "Best Seller" badge              no ranking signal exists

   The two derived fields the cards DO show — a meal plan and a
   free-cancellation badge — come from the server (`meal_plans`,
   `free_cancellation` on the search result), computed from the property's own
   rooms and its own policy text. See `CustomerHotel` for both derivations.

   TAX IS 12%. Not a guess: `customer_hotel_pricing_service.quote()` charges
   12% of the room subtotal, and this screen previews the same arithmetic so
   the number here and the number at checkout agree. Because the room is not
   chosen yet, the preview uses the property's lowest nightly rate and says so.

   OWNERSHIP. travel-explore.js still fetches the catalogue and owns the search
   panel; when this module is present on the page it takes over rendering the
   hotel results, and travel-explore steps aside. Cruises, packages and the
   whole of Flights are untouched by anything in this file.
   =========================================================================== */

const HotelResults = (function () {

  /* Same rate the server charges. One constant, one comment, one place to
     change it if the pricing service ever changes. */
  const TAX_RATE = 0.12;

  /* The eight steps of the hotel journey, in order. Horizontal only — this
     product has no vertical timeline anywhere. */
  /* THE STEP LIST LIVES IN booking-steps.js NOW, with the flight and package
     ones, so the three products cannot drift apart. Kept here as a fallback
     only for a page that somehow loads this file without that one. */
  const CURRENT_STEP = 1;              // Select Hotel, zero-based.

  /* STAR_FILTERS, RATING_FILTERS, SORTS and the `filters` object were the
     rail's hardcoded contents. They are hotel-filters.js's definition list
     now — which is what lets a facet appear when the API starts sending its
     field, instead of when someone edits four places in this file.

     Filters stay separate from the SEARCH criteria in travel-explore's
     `state`, exactly as before: a filter narrows the list, it does not change
     what was searched for. */

  let rows = [];                       // everything the catalogue returned
  let shell = null;                    // travel-explore's `state`
  let selectedId = null;

  /* H3.2 Map view. `inst` is the Leaflet controller, created lazily the first
     time Map is opened (so List-only visitors never download Leaflet). When
     `moveSearch` is on, panning the map narrows the list to what is in view —
     `bounds` is the last viewport reported. All inert while `on` is false. */
  const mapView = { on: false, inst: null, moveSearch: false, bounds: null };

  const $ = id => document.getElementById(id);
  const esc = s => String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  const rupees = n => (typeof money === 'function' ? money(n)
    : '₹' + Math.round(Number(n) || 0).toLocaleString('en-IN'));

  /* Bookable now, or quoted by hand. ONE source of truth with the filter rail
     (HotelFilters.priceOf), so the "Bookable first" sort, the hidden price
     facet and the card can never disagree about which a property is. A real
     nightly rate means the server found a sellable room; its absence (the 745
     rate-on-request rows of the 0072 catalogue) means an enquiry, not a ₹0
     booking. The fallback keeps this file working if it ever loads alone. */
  const isBookable = h => (typeof HotelFilters !== 'undefined' && HotelFilters.priceOf)
    ? HotelFilters.priceOf(h) != null
    : Number(h && h.pricePerNight) > 0;

  /* ---------------------------------------------------------------------
     Small inline icons. The site's jp-icons set covers products, not
     amenities, so these are drawn here — as SVG, never emoji.
     --------------------------------------------------------------------- */
  /* THE HOTEL FLOW'S PRIVATE ICON SET IS GONE. Ten marks lived here as filled
     path data on a 16-unit grid, at 14px, while every other icon in the
     product was a 24-grid outline at 2px -- so a padlock in the hotel results
     and a padlock in the footer were not merely different sizes, they were
     different DRAWINGS, one solid and one outlined. hotel-details.js and
     hotel-rooms.js both borrow this helper through HotelResults.icon, so they
     changed with it and no call site moved. */
  const ICON_NAME = {
    pin: 'mapPin',       wifi: 'wifi',       check: 'check',
    calendar: 'calendarDays', bed: 'bedDouble', person: 'userRound',
    shield: 'shieldCheck', tag: 'tag',        headset: 'headset',
    chevron: 'chevronDown',
  };
  const icon = (name, cls) => {
    const n = ICON_NAME[name];
    if (!n || typeof JPIcon === 'undefined') return '';
    return JPIcon.html(n, { className: ((cls || '') + ' jpi-meta').trim() });
  };

  /* ---------------------------------------------------------------------
     Stay maths. Nights come from the searched dates; when none were given
     the flow's own default of one night is used, and the summary says so
     rather than implying a stay length nobody chose.
     --------------------------------------------------------------------- */
  function nights() {
    const a = shell && shell.checkIn ? new Date(shell.checkIn) : null;
    const b = shell && shell.checkOut ? new Date(shell.checkOut) : null;
    if (!a || !b || isNaN(a) || isNaN(b)) return 1;
    return Math.max(1, Math.round((b - a) / 86400000));
  }
  function roomCount() { return Math.max(1, Number(shell && shell.rooms) || 1); }
  function guestCount() { return Math.max(1, Number(shell && shell.guests) || 2); }

  /** What a property costs for THIS stay, at its lowest nightly rate.
   *  `pricePerNight` is that lowest rate — the seed keeps it equal to the
   *  cheapest room, and the API documents it as "lowest nightly rate". */
  function stayCost(h) {
    const base = Number(h.pricePerNight) || 0;
    const room = base * nights() * roomCount();
    const tax = Math.round(room * TAX_RATE);
    return { room: Math.round(room), tax, total: Math.round(room) + tax };
  }

  function fmtDay(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (isNaN(d)) return '—';
    return d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
  }
  function fmtWeekday(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    return isNaN(d) ? '' : d.toLocaleDateString('en-IN', { weekday: 'short' });
  }

  /** "Banjara Hills, Hyderabad" -> "Banjara Hills". The area facet is built
   *  from this, so it can only ever offer areas that exist in the data. */
  function areaOf(h) {
    const parts = String(h.location || '').split(',').map(s => s.trim()).filter(Boolean);
    return parts[0] || '';
  }

  /** The cheapest room's meal plan, when the server sent one. Ordered by room
   *  price, so index 0 is what the headline rate actually includes. */
  function headlineMeal(h) {
    return Array.isArray(h.mealPlans) && h.mealPlans.length ? h.mealPlans[0] : null;
  }

  /** Whether a meal plan adds something to the room rate. Anything that is not
   *  plainly "room only" is treated as an inclusion. */
  function isInclusion(meal) {
    return !/^\s*room only\s*$/i.test(String(meal || ''));
  }

  /* ---------------------------------------------------------------------
     Filtering — HotelFilters owns it.

     THE RAIL USED TO BE SIX HARDCODED FACETS HERE: a price ceiling, four star
     bands, four rating bands, a breakfast checkbox, a free-cancellation
     checkbox and an area list, each with its own line in `passes()`, its own
     block in `filtersHtml()` and its own case in the change handler. Adding a
     seventh meant touching all three.

     They are now a definition list in hotel-filters.js, rendered by the shared
     filter-engine.js that also drives the Flights rail. What changes for this
     screen:

       * a facet appears only when the ROWS can answer it — two or more
         distinct values, or a range with a spread — so the area group's old
         `areas.length > 1` check is the general rule rather than a special
         case, and property type, brand, bed type and the rest are written and
         waiting rather than absent.
       * the price ceiling becomes a real range with a floor as well, so "under
         ₹8,000" and "between ₹4,000 and ₹8,000" are both expressible.
       * meal plan and cancellation stop being two yes/no boxes and become the
         actual values the API sends, now that it sends `meal_plans` and
         `free_cancellation`.
       * filters, sort and paging go in the URL, and Back undoes one step.

     Destination narrowing still stays where it already lived — travel-explore's
     search — so this rail only ever narrows within what that returned.

     `passes()` is gone with the rail: the engine's own predicate replaced it,
     and its counts are computed against the other active filters exactly as
     `countIf(skip, …)` did.
     --------------------------------------------------------------------- */
  const rail = () => (typeof HotelFilters === 'undefined' ? null : HotelFilters);

  /** What the rail has left, in the chosen order.
   *
   *  Both halves belong to HotelFilters now — see the note above `rail()`.
   *  The six hardcoded facets and the four-entry sort table that used to live
   *  here are a definition list in hotel-filters.js, so a facet the API starts
   *  sending appears without an edit to this file. */
  function visible() {
    /* The client rail still applies the FACET filters (price, stars, amenities)
       to whatever ``rows`` currently holds. It no longer filters by the map
       viewport: "Search as I move the map" is now a SERVER query (``?bbox=``),
       so ``rows`` already is the in-viewport set when that mode is on. */
    return rail() ? rail().apply(rows) : rows.slice();
  }

  /* =====================================================================
     H3 — SERVER-SIDE SEARCH CONTROLLER.

     Wires the destination/hotel-name box, sorting, pagination and the map
     viewport to the backend's ``GET /api/customer/hotels`` (``q``/``sort``/
     ``bbox``/``limit``/``offset``), with the async hygiene a real search needs:
       * stale-response protection — a per-request ``seq`` token; a response
         whose token is no longer current is dropped, so a slow earlier search
         can never overwrite a newer one.
       * debounce — map pans are coalesced; discrete submits fire immediately.
       * dedupe — an identical query (e.g. an unchanged viewport) is not re-sent.
       * pagination reset — any criteria change restarts at offset 0; load-more
         appends the next page.
     The FACET rail stays client-side (the backend has no facet params); it
     filters whatever page the server returned. Sorting and pagination only reach
     the server while a query/viewport is active — a plain "show everything" is
     the catalogue travel-explore already fetched, so it needs no new request. */
  const PAGE_SIZE_DEFAULT = 24;
  let fullRows = [];      // the unfiltered catalogue page handed to render()
  const search = { loaded: 0, exhausted: true, lastKey: null, busy: false, appending: false };

  function pageSize() {
    // A URL override (``?pageSize=``) exists only so pagination can be exercised
    // against the small sample catalogue; real use takes the default.
    const raw = Number(new URLSearchParams(location.search).get('pageSize'));
    return (raw >= 1 && raw <= 200) ? Math.floor(raw) : PAGE_SIZE_DEFAULT;
  }

  /** Map the rail's sort id to a backend sort, or undefined for the ones only
   *  the browser can do (bookable-first, recommended, best value, distance). */
  function backendSort(id) {
    const s = String(id || '');
    if (s.indexOf('price-asc') === 0) return 'price_asc';
    if (s.indexOf('price-desc') === 0) return 'price_desc';
    if (s.indexOf('star') === 0) return 'stars';
    if (s.indexOf('guest') === 0 || s.indexOf('rating') === 0) return 'rating';
    return undefined;
  }

  /** Is the server the authority for the current result set? True when a
   *  destination query or a live map viewport is in play. */
  function serverNarrowingNeeded() {
    const q = String((shell && shell.dest) || '').trim();
    return !!q || !!(mapView.on && mapView.moveSearch && mapView.bounds);
  }

  /** The query for the current criteria at a given offset. Empty values are
   *  omitted so ``URLSearchParams`` never sends ``?q=undefined``. */
  function searchParams(offset) {
    const p = {};
    const q = String((shell && shell.dest) || '').trim();
    if (q) p.q = q;
    const s = backendSort(rail() ? rail().sort : null);
    if (s) p.sort = s;
    if (mapView.on && mapView.moveSearch && mapView.bounds) {
      const b = mapView.bounds;
      p.bbox = [b.minLng, b.minLat, b.maxLng, b.maxLat].join(',');
    }
    p.limit = pageSize();
    p.offset = offset || 0;
    return p;
  }

  /** A dedupe key over everything except the offset. */
  function paramKey(p) { const c = Object.assign({}, p); delete c.offset; return JSON.stringify(c); }

  /** The async runner (debounce + stale-guard + dedupe) lives in its own module
   *  so it can be unit-tested with a fake clock. Built lazily, once. */
  let _runner = null;
  function runner() {
    if (_runner || typeof HotelSearchRunner === 'undefined') return _runner;
    _runner = HotelSearchRunner.create({
      debounceMs: 320,
      fetchPage: params => TravelData.hotels(params),
      onLoading: ({ append }) => {
        if (append) { search.appending = true; paintLoadMore(); }
        else { search.busy = true; skeleton(); }
      },
      apply: (fresh, { append, params, key }) => {
        rows = append ? rows.concat(fresh) : fresh;
        search.loaded = rows.length;
        search.exhausted = fresh.length < params.limit;   // a short page is the last page
        search.lastKey = key;
        search.busy = false; search.appending = false;
        if (!append && selectedId && !rows.some(h => String(h.id) === selectedId)) selectedId = null;
        repaint();
      },
      onError: ({ append }) => {
        search.busy = false; search.appending = false;
        if (append) paintLoadMore(); else error();
      },
    });
    return _runner;
  }

  /** Run (or debounce) a server search for the current criteria.
   *  opts: {append, immediate, force}. A no-op in sample mode (no server). */
  function runSearch(opts) {
    opts = opts || {};
    const live = typeof TravelData !== 'undefined' && TravelData.config
      && TravelData.config.useLiveApi && TravelData.config.useLiveApi.hotels;
    const r = runner();
    if (!live || !r) return;
    const offset = opts.append ? search.loaded : 0;
    const params = searchParams(offset);
    r.run({ params, key: paramKey(params), append: !!opts.append, immediate: !!opts.immediate, force: !!opts.force });
  }

  /** The "Show more hotels" control — present only while the server reports more
   *  pages. Built once, then shown/hidden as pagination state changes. */
  function paintLoadMore() {
    const host = $('hrCards');
    if (!host || !host.parentNode) return;
    let btn = $('hrMore');
    const show = !search.exhausted && rows.length > 0;
    if (!btn) {
      btn = document.createElement('button');
      btn.id = 'hrMore';
      btn.type = 'button';
      btn.className = 'hr-btn hr-btn-secondary hr-more';
      host.parentNode.insertBefore(btn, host.nextSibling);
    }
    btn.hidden = !show;
    btn.disabled = !!search.appending;
    btn.textContent = search.appending ? 'Loading…' : 'Show more hotels';
  }

  /* =====================================================================
     H3.2 — Map view wiring. The map draws the same rows the list shows and
     selection is shared both ways: a marker click selects the card, and
     choosing a card restyles its marker.
     ===================================================================== */

  /** Create the Leaflet controller once, bound to #hrMap. */
  function ensureMapInst() {
    if (mapView.inst || typeof HotelMap === 'undefined') return mapView.inst;
    const el = $('hrMap');
    if (!el) return null;
    mapView.inst = HotelMap.create(el, {
      priceFmt: rupees,
      onSelect: id => { const h = rows.find(x => String(x.id) === String(id)); if (h && isBookable(h)) select(id, false); else if (h) openEnquiry(id); },
      onOpen: id => { const h = rows.find(x => String(x.id) === String(id)); if (h) goToDetails(h); },
      onViewportChange: b => {
        mapView.bounds = b;
        /* "Search as I move the map": fetch the hotels in this viewport from the
           server. Debounced + deduped inside runSearch, so a pan storm becomes
           at most one request and an unchanged viewport none. The map is NOT
           re-fitted afterwards (see repaint), so this cannot loop. */
        if (mapView.moveSearch) runSearch({});
      },
    });
    return mapView.inst;
  }

  /** Push the current rows (and selection) to the map. `fit` false keeps the
     user's current pan/zoom — used after a map move so the view does not jump. */
  function syncMap(fit) {
    if (!mapView.on) return;
    const inst = ensureMapInst();
    if (!inst) return;
    const list = visible();
    inst.setRows(list, { selectedId: selectedId, fit: fit !== false });
    const hidden = (typeof HotelMap !== 'undefined') ? HotelMap.withoutCoords(list).length : 0;
    const note = $('hrMapNote');
    if (note) {
      if (hidden > 0) {
        note.hidden = false;
        note.textContent = `${hidden} ${hidden === 1 ? 'hotel is' : 'hotels are'} not shown on the map — no verified location yet. ${hidden === 1 ? 'It stays' : 'They stay'} in the list.`;
      } else {
        note.hidden = true;
        note.textContent = '';
      }
    }
  }

  /** Switch between List and Map. Idempotent; safe to call with the current view. */
  function setView(view) {
    const toMap = view === 'map';
    mapView.on = toMap;
    const root = $('hrRoot');
    if (root) root.classList.toggle('hr-mapmode', toMap);
    const mapEl = $('hrMap');
    if (mapEl) mapEl.hidden = !toMap;
    document.querySelectorAll('#hrViewToggle [data-hr-view]').forEach(b => {
      b.setAttribute('aria-pressed', String(b.getAttribute('data-hr-view') === view));
    });
    ensureMapTools();
    const note = $('hrMapNote');
    if (!toMap && note) { note.hidden = true; }
    if (toMap) { syncMap(true); } else if (mapView.moveSearch) { repaint(); }
  }

  /** The "search as I move the map" control, built once, shown only in map mode. */
  function ensureMapTools() {
    const split = document.querySelector('.hr-mapsplit');
    if (!split) return;
    let tools = $('hrMapTools');
    if (!tools) {
      tools = document.createElement('div');
      tools.id = 'hrMapTools';
      tools.className = 'hr-maptools';
      tools.innerHTML = '<label><input type="checkbox" id="hrMoveSearch"> Search as I move the map</label>';
      const mapEl = $('hrMap');
      if (mapEl && mapEl.parentNode) mapEl.parentNode.insertBefore(tools, mapEl);
    }
    tools.hidden = !mapView.on;
  }

  /* countIf() lived here and answered "how many would this facet leave, counted
     against every OTHER active filter". The engine computes exactly that for
     every option it renders, so the helper went with the rail it served. */

  /* ---------------------------------------------------------------------
     Render — search summary bar
     --------------------------------------------------------------------- */
  /* ---------------------------------------------------------------------
     The search summary — EDITABLE IN PLACE.

     Every screen in the journey renders this same bar, so it is the one place
     the criteria can be changed and the one place that has to be got right.

     IT USED TO BE FIVE READ-ONLY SPANS behind a "Modify Search" button, and
     that was worse than inconvenient: the flow can be entered with no dates at
     all — the landing page's card does not require them — and Room Selection
     then asks the server to price a stay with no nights in it, gets a 422, and
     disables Continue with "We could not price these rooms". The traveller was
     stuck at step 4 with no way forward and no way to supply what was missing
     except going back to the start.

     The fields are real inputs now. Changing one writes it to the shared search
     state, updates the URL and tells the current screen to re-price. Modify
     Search remains and focuses the first field rather than being the only door.
     --------------------------------------------------------------------- */
  const SB_TODAY = () => new Date().toISOString().slice(0, 10);
  const SB_PLUS = n => {
    const d = new Date(); d.setDate(d.getDate() + n);
    return d.toISOString().slice(0, 10);
  };

  /** The destinations the catalogue actually has, so the list cannot offer a
   *  city with nothing in it. */
  function sbPlaces() {
    return [...new Set(rows.map(h => {
      const parts = String(h.location || '').split(',').map(x => x.trim()).filter(Boolean);
      return parts[parts.length - 1];
    }).filter(Boolean))];
  }

  /** The old per-screen criteria bar, which is no longer drawn anywhere.
   *
   *  STILL EXPORTED AND STILL RETURNING A STRING, because Details, Rooms,
   *  Guests, Review and Payment each fill their own #hdSearchbar / #hrmSearchbar
   *  / … from it. Returning '' empties those five slots from one place rather
   *  than unpicking five call sites — the same shape stepperHtml took.
   *
   *  What replaced it: search-strip.js's compact row, which now stays on the
   *  booking screens instead of being hidden there. One search bar per page,
   *  the same one on every page, editable in place. The body below is kept
   *  because it is the only description of what that bar contained. */
  function searchbarHtml() {
    return '';
  }

  function unusedSearchbarHtml() {
    const dest = (shell && shell.dest) || '';
    const ci = (shell && shell.checkIn) || '';
    const co = (shell && shell.checkOut) || '';
    const places = sbPlaces();

    return `
      <div class="hr-searchbar is-editable">
        <label class="hr-sb-field">
          <span class="hr-sb-label">Destination</span>
          <input class="hr-sb-input" type="text" list="hrSbPlaces" data-hr-sb="dest"
                 placeholder="All destinations" autocomplete="off" value="${esc(dest)}">
          <datalist id="hrSbPlaces">${
            places.map(p => `<option value="${esc(p)}"></option>`).join('')
          }</datalist>
        </label>
        <label class="hr-sb-field">
          <span class="hr-sb-label">Check-in</span>
          <input class="hr-sb-input" type="date" data-hr-sb="checkIn"
                 min="${esc(SB_TODAY())}" value="${esc(ci)}">
          <span class="hr-sb-sub">${esc(fmtWeekday(ci))}</span>
        </label>
        <label class="hr-sb-field">
          <span class="hr-sb-label">Check-out</span>
          <input class="hr-sb-input" type="date" data-hr-sb="checkOut"
                 min="${esc(ci || SB_TODAY())}" value="${esc(co)}">
          <span class="hr-sb-sub">${esc(fmtWeekday(co))}</span>
        </label>
        <label class="hr-sb-field is-narrow">
          <span class="hr-sb-label">Rooms</span>
          <input class="hr-sb-input" type="number" data-hr-sb="rooms"
                 min="1" max="8" value="${roomCount()}">
        </label>
        <label class="hr-sb-field is-narrow">
          <span class="hr-sb-label">Guests</span>
          <input class="hr-sb-input" type="number" data-hr-sb="guests"
                 min="1" max="32" value="${guestCount()}">
        </label>
        <div class="hr-sb-action">
          <button type="button" class="hr-btn hr-btn-ghost" id="hrModify">Modify Search</button>
        </div>
      </div>`;
  }

  /** Fill in dates the traveller never gave us.
   *
   *  Tonight and tomorrow, which is what a hotel search means with no dates,
   *  and the same default every booking site applies. Done ONCE on entry to
   *  the flow and written straight into the visible, editable bar — a default
   *  the traveller can see and change is a starting point; one they cannot see
   *  would be us quietly booking dates nobody chose. */
  function ensureStayDates() {
    if (!shell) return false;
    let changed = false;
    if (!shell.checkIn) { shell.checkIn = SB_TODAY(); changed = true; }
    if (!shell.checkOut || shell.checkOut <= shell.checkIn) {
      const base = new Date(shell.checkIn);
      base.setDate(base.getDate() + 1);
      shell.checkOut = base.toISOString().slice(0, 10);
      changed = true;
    }
    return changed;
  }

  /** Apply one edited field and tell the current screen to re-price. */
  function applySearchField(name, raw) {
    if (!shell) return;
    if (name === 'dest') shell.dest = String(raw || '').trim();
    else if (name === 'checkIn') {
      shell.checkIn = raw || '';
      /* Check-out must stay after check-in; push it rather than refuse the
         edit, which reads as the field being stuck. */
      if (shell.checkIn && shell.checkOut && shell.checkOut <= shell.checkIn) {
        const d = new Date(shell.checkIn); d.setDate(d.getDate() + 1);
        shell.checkOut = d.toISOString().slice(0, 10);
      }
    } else if (name === 'checkOut') {
      shell.checkOut = raw || '';
      if (shell.checkIn && shell.checkOut && shell.checkOut <= shell.checkIn) {
        const d = new Date(shell.checkOut); d.setDate(d.getDate() - 1);
        shell.checkIn = d.toISOString().slice(0, 10);
      }
    } else if (name === 'rooms') shell.rooms = Math.max(1, Math.min(8, Number(raw) || 1));
    else if (name === 'guests') shell.guests = Math.max(1, Math.min(32, Number(raw) || 1));

    writeStayUrl();
    /* One event, every screen. A screen that is on the page re-prices; the
       others are hidden and will read the new state when they next paint. */
    document.dispatchEvent(new CustomEvent('hr:searchchange', { detail: { field: name } }));
  }

  /** Keep the criteria in the address bar so a refresh or a share carries the
   *  stay, not just the hotel. */
  function writeStayUrl() {
    const q = new URLSearchParams(location.search);
    const set = (k, v) => { if (v) q.set(k, v); else q.delete(k); };
    set('dest', shell.dest);
    set('checkIn', shell.checkIn);
    set('checkOut', shell.checkOut);
    set('rooms', shell.rooms);
    set('guests', shell.guests);
    set('adults', shell.adults);
    set('children', shell.children);
    set('roomsDetail', shell.roomsDetail && shell.roomsDetail.length
      ? JSON.stringify(shell.roomsDetail) : '');
    const url = `${location.pathname}?${q.toString()}`;
    if (url !== location.pathname + location.search) history.replaceState(null, '', url);
  }

  /** The stepper, at whichever step is current. Exported so Hotel Details
   *  renders the same rail one step further along rather than owning a second
   *  copy of the journey that could disagree about its length. */
  /** The booking progress bar.
   *
   *  STILL EXPORTED UNDER THIS NAME, and still called with an explicit index
   *  by all six hotel booking screens (Details passes 2, Rooms 3, Guests 4,
   *  Review 5, Payment 6, Confirmation 7). Only the drawing moved — to
   *  booking-steps.js, which draws the flights and packages bars too. Changing
   *  the callers as well would have meant editing seven files to move one
   *  renderer. */
  /** The booking progress bar, which is no longer drawn anywhere.
   *
   *  STILL EXPORTED, AND STILL RETURNING A STRING, because all six hotel
   *  booking screens call it to fill their own #hdStepper / #hrmStepper / …
   *  slot. Returning '' empties those slots — the bar is not rendered and not
   *  hidden — without unpicking six call sites for a component that may yet
   *  come back. Each screen's Back link is what tells the traveller where they
   *  are relative to where they were. */
  /* IT IS BACK, in the design system's stepper (jw-system.css §3.14:
     horizontal, compact, never a vertical timeline). Six booking steps, from
     the moment a property is opened; Results is browsing and gets none. The
     indices are the ones the six screens already pass (Details 2 … Confirm 7). */
  /* 'Confirmation' names the SCREEN; 'Confirmed' would claim a status the
     booking may not have — a pending booking lands here too. */
  const JOURNEY = ['Hotel', 'Room', 'Guests', 'Review', 'Payment', 'Confirmation'];
  /* REMOVED AGAIN (2026-10-04, owner's request): the hotel flow shows no
     progress bar. Off here, at the one source, so the six #h…Stepper slots
     stay empty — nothing is rendered, so no gap is left — and every caller is
     untouched. Hotels only: this function serves no other product. Delete
     this line to bring the bar back.
     BACK ON THE SIGNATURE PAGE ONLY (Dec 2026): the approved H2–H7 boards
     (docs/web-redesign/HANDOFF.md §7) show this stepper on every step, so it
     is drawn when hotels.html carries body.sig-stay — the same call the flight
     flow made for its stepper (booking-flow.js renderSteps, body.sig-flow). */
  const SHOW_JOURNEY = false;
  function stepperHtml(i) {
    if (!SHOW_JOURNEY && !document.body.classList.contains('sig-stay')) return '';
    const cur = Number(i) - 2;
    if (!(cur >= 0 && cur < JOURNEY.length)) return '';
    return `<ol class="ds-stepper hr-journey" aria-label="Booking progress">${JOURNEY.map((s, k) =>
      `<li class="ds-step${k < cur ? ' is-done' : ''}"${k === cur ? ' aria-current="step"' : ''}>${s}</li>`).join('')}</ol>`;
  }

  /* ---------------------------------------------------------------------
     Render — filters
     --------------------------------------------------------------------- */
  /* opt() drew one checkbox row for the hand-built rail; the engine has its
     own. */


  /* filtersHtml() drew the rail by hand — a head, six groups, and an `opt()`
     helper for each checkbox. filter-engine.js renders it now, from the
     definitions in hotel-filters.js, into the same #hrFilters element. The
     `hr-` look is preserved in hotel.css, which styles the engine's markup to
     match the rest of this screen rather than the Flights sidebar. */


  /* ---------------------------------------------------------------------
     Render — one hotel card
     --------------------------------------------------------------------- */
  /** The save-for-later heart, from wishlist.js.
   *
   *  Rendered only where that module is loaded, so a page without it gets no
   *  button rather than a broken one. The module owns the whole interaction —
   *  the API call, the optimistic fill, putting it back when the server
   *  disagrees, and sending a signed-out visitor to sign in — and it is
   *  generic over item_type because the endpoint is, so this is one call
   *  rather than a wishlist implementation living in a results screen. */
  function saveButton(h) {
    return (typeof Wishlist !== 'undefined') ? Wishlist.button('hotel', h.id, h.name) : '';
  }

  /** "Banjara Hills, Hyderabad" -> "Hyderabad". */
  function cityOf(h) {
    const parts = String(h.location || '').split(',').map(s => s.trim()).filter(Boolean);
    return parts.length > 1 ? parts[parts.length - 1] : '';
  }

  /* ---------------------------------------------------------------------
     THE HOTEL CARD — three zones.

       PHOTOGRAPH  THE shared resolver's answer (hotel-image-map.js): this
                   property's verified photo, a city photo labelled on the
                   picture as not the hotel, or the honest placeholder. It
                   develops (blur -> sharp) through the design system.
       IDENTITY    area · city, the name, stars and the guest score, then the
                   facts that decide a stay — every one a column or a server
                   derivation (meal_plans, free_cancellation), never a claim.
       FOLIO       the lowest nightly rate as the anchor, the tax preview and
                   the stay total beneath it, and the one decision: View rooms.
                   Select keeps the card in the summary without leaving.
     --------------------------------------------------------------------- */
  function cardHtml(h, i) {
    const cost = stayCost(h);
    const bookable = isBookable(h);
    const plans = Array.isArray(h.mealPlans) ? h.mealPlans.filter(Boolean) : [];
    const meal = headlineMeal(h);
    const n = nights();
    const rooms = roomCount();
    const picked = selectedId === String(h.id);
    const area = areaOf(h);
    const city = cityOf(h);
    const media = (typeof HotelPhoto !== 'undefined')
      ? HotelPhoto.html(h, { surface: 'card', eager: i < 2, allowDestination: false, sizes: '(max-width: 760px) 100vw, 380px' })
      : '';
    const stars = h.stars && typeof JPIcon !== 'undefined'
      ? `<span class="hr-stars" role="img" aria-label="${esc(h.stars)}-star hotel">${JPIcon.stars(h.stars, h.stars)}</span>` : '';

    /* Meal plans as the property actually offers them. The first is what the
       headline rate includes (plans arrive ordered by room price), so it is
       the one marked; the rest cost more and are listed, not promised. */
    const mealFact = meal ? `
      <li class="hc-fact ${isInclusion(meal) ? 'is-good' : ''}">
        <span class="hc-fact-k">At this rate</span>${esc(meal)}
      </li>` : '';
    const otherPlans = plans.slice(1);
    const cancelFact = h.freeCancellation === true
      ? `<li class="hc-fact is-good"><span class="hc-fact-k">Cancellation</span>Free cancellation</li>`
      : '';   // not free: the policy text below says what it is, in its own words
    /* Airport distance. When the catalogue has verified coordinates (H3), show
       the nearest SOLD airport computed from them — named, so it is a fact and
       not an unsourced number — as an approximate straight-line "~N km". Without
       coordinates, fall back to the seeded editorial distance exactly as before. */
    const air = h.nearest_airport;
    const distFact = air
      ? `<li class="hc-fact"><span class="hc-fact-k">Airport</span>~${esc(air.distanceKm)} km · ${esc(air.city)} (${esc(air.code)})</li>`
      : (h.distanceKm != null
          ? `<li class="hc-fact"><span class="hc-fact-k">Airport</span>${esc(h.distanceKm)} km</li>` : '');

    return `
      <article class="hr-card hc ${picked ? 'is-selected' : ''}" data-hotel="${esc(h.id)}">
        <div class="hc-media">
          ${media}
          ${saveButton(h)}
        </div>

        <div class="hc-body">
          ${area || city ? `<p class="hc-kicker">${esc(area)}${area && city ? '<i aria-hidden="true">·</i>' : ''}${esc(city)}</p>` : ''}
          <h3 class="hr-name hc-name">${esc(h.name)}</h3>
          <div class="hc-meta">
            <span class="hc-status ${bookable ? 'is-bookable' : 'is-enquiry'}">${bookable ? 'Instant booking' : 'Enquiry only'}</span>
            ${stars}
            ${h.guestRating != null ? `
              <span class="hc-score"><b>${esc(Number(h.guestRating).toFixed(1))}</b>${esc(ratingWord(h.guestRating))}
                <span class="hr-sr">guest rating out of 5</span></span>` : ''}
          </div>
          ${mealFact || cancelFact || distFact ? `<ul class="hc-facts">${mealFact}${cancelFact}${distFact}</ul>` : ''}
          ${otherPlans.length ? `<p class="hc-line"><span>Also offered</span> ${otherPlans.map(esc).join(' · ')}</p>` : ''}
          ${h.cancellationPolicy ? `<p class="hc-line hc-policy">${esc(h.cancellationPolicy)}</p>` : ''}
          ${(h.amenities || []).length ? `
            <p class="hc-amen">${h.amenities.slice(0, 5).map(a => `<span>${esc(a)}</span>`).join('')}</p>` : ''}
        </div>

        <div class="hc-folio${bookable ? '' : ' hc-folio--enquiry'}">
          ${bookable ? `
          <div class="hc-rate">
            <span class="hc-from">Lowest nightly rate</span>
            <span class="hc-amt"><span class="jpw-price" data-svc="hotel" data-base="${Number(h.pricePerNight) || 0}">${esc(rupees(h.pricePerNight))}</span></span>
            <span class="hc-per">per room, per night</span>
          </div>
          <dl class="hc-sum">
            <div><dt>Taxes &amp; fees</dt><dd>+ ${esc(rupees(cost.tax))}</dd></div>
            <div class="hc-sum-total"><dt>${n} night${n > 1 ? 's' : ''}${rooms > 1 ? ` · ${rooms} rooms` : ''}</dt><dd>${esc(rupees(cost.total))}</dd></div>
          </dl>
          <div class="hc-acts">
            <button type="button" class="hr-btn hr-btn-primary hc-cta" data-view-rooms="${esc(h.id)}">
              View rooms
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>
            </button>
            <button type="button" class="hc-select" aria-pressed="${picked}">
              ${picked ? 'Selected' : 'Select'}
            </button>
          </div>` : `
          <div class="hc-rate hc-rate--enquiry">
            <span class="hc-from">Rates on request</span>
            <span class="hc-amt-note">Price confirmed after an availability check</span>
          </div>
          <div class="hc-acts">
            <button type="button" class="hr-btn hr-btn-primary hc-cta" data-enquire="${esc(h.id)}">
              Enquire
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h16v11H7l-3 3V5z"/></svg>
            </button>
            <span class="hc-enquiry-note">We’ll email you a quote — usually within a day.</span>
          </div>`}
        </div>
      </article>`;
  }

  /** The word beside the score. Bands only — never a review count, which this
   *  data does not have. */
  function ratingWord(r) {
    const n = Number(r) || 0;
    if (n >= 4.5) return 'Excellent';
    if (n >= 4.0) return 'Very Good';
    if (n >= 3.5) return 'Good';
    return 'Pleasant';
  }

  /* The photographer credit and the image path used to be worked out here from
     the API's image key. Both belong to HotelPhoto now: the credit is kept as a
     licence record in the resolved photo (nothing is drawn on the card), and the
     key is no longer trusted as the hotel's identity. */

  /* ---------------------------------------------------------------------
     Render — booking summary
     --------------------------------------------------------------------- */
  function summaryHtml() {
    const picked = rows.find(h => String(h.id) === String(selectedId));
    const n = nights();

    const stay = `
      <div class="hr-sum-dest">${esc((shell && shell.dest) || 'Your stay')}</div>
      <div class="hr-sum-dates">
        ${esc(fmtDay(shell && shell.checkIn))} ${icon('chevron')} ${esc(fmtDay(shell && shell.checkOut))}
      </div>
      <div class="hr-sum-meta">${roomCount()} Room${roomCount() > 1 ? 's' : ''} · ${guestCount()} Guest${guestCount() > 1 ? 's' : ''}</div>
      <div class="hr-sum-meta">${n} Night${n > 1 ? 's' : ''}</div>`;

    if (!picked) {
      return `
        <div class="hr-summary">
          <div class="hr-sum-head"><h2>Booking Summary</h2></div>
          <div class="hr-sum-body">${stay}</div>
          <div class="hr-sum-placeholder">
            Choose a hotel to see its price breakdown.
          </div>
          ${trustHtml()}
        </div>`;
    }

    const cost = stayCost(picked);
    return `
      <div class="hr-summary">
        <div class="hr-sum-head"><h2>Booking Summary</h2></div>
        <div class="hr-sum-body">
          <div class="hr-sum-hotel">
            <div class="hr-sum-thumb">${HotelPhoto.thumb(picked)}</div>
            <div>
              <p class="hr-sum-hotel-name">${esc(picked.name)}</p>
              ${picked.stars ? `<span class="hr-stars">${typeof JPIcon !== 'undefined'
                ? JPIcon.stars(picked.stars, picked.stars)
                : ''}</span>` : ''}
              <p class="hr-sum-hotel-loc">${esc(picked.location)}</p>
            </div>
          </div>
          <div class="hr-sum-rule"></div>
          ${stay}
          <div class="hr-sum-rule"></div>
          <div class="hr-sum-sec-title">Price Details</div>
          <div class="hr-sum-line">
            <span>Room charges (${n} night${n > 1 ? 's' : ''}${roomCount() > 1 ? ` × ${roomCount()} rooms` : ''})</span>
            <b>${esc(rupees(cost.room))}</b>
          </div>
          <div class="hr-sum-line"><span>Taxes &amp; fees</span><b>${esc(rupees(cost.tax))}</b></div>
          <div class="hr-sum-total">
            <span class="hr-sum-total-label">Total Amount</span>
            <span class="hr-sum-total-value">${esc(rupees(cost.total))}</span>
          </div>
          <span class="hr-sum-note">
            Indicative, at this property's lowest nightly rate. The final price is
            confirmed once you choose a room.
          </span>
          ${picked.freeCancellation === true ? `
            <div class="hr-sum-callout">
              ${icon('shield')}
              <div>
                <b>Free cancellation</b>
                <span>${esc(picked.cancellationPolicy || '')}</span>
              </div>
            </div>` : ''}
        </div>
        ${trustHtml()}
      </div>`;
  }

  /* Claims that are true of this portal regardless of the property: they
     describe how the site works, not the inventory. */
  function trustHtml() {
    return `
      <div class="hr-trust">
        <div class="hr-trust-row">${icon('shield')}
          <div><b>Secure booking</b><span>Your data is protected</span></div></div>
        <div class="hr-trust-row">${icon('headset')}
          <div><b>24/7 customer support</b><span>We're here to help you anytime</span></div></div>
      </div>`;
  }

  /* ---------------------------------------------------------------------
     Render — sticky action bar
     --------------------------------------------------------------------- */
  function actionbarHtml() {
    const picked = rows.find(h => String(h.id) === String(selectedId));
    const cost = picked ? stayCost(picked) : null;
    const n = nights();

    return `
      <div class="hr-actionbar-inner">
        <div class="hr-ab-item hr-ab-hide-sm">${icon('shield')}
          <div><b>Secure booking</b><span>Your data is protected</span></div></div>
        <span class="hr-ab-sep" aria-hidden="true"></span>
        <div class="hr-ab-item">${icon('calendar')}
          <div><b>${esc(fmtDay(shell && shell.checkIn))} → ${esc(fmtDay(shell && shell.checkOut))}</b>
          <span>${n} night${n > 1 ? 's' : ''}</span></div></div>
        <span class="hr-ab-sep" aria-hidden="true"></span>
        <div class="hr-ab-item hr-ab-hide-sm">${icon('bed')}
          <div><b>${roomCount()} Room${roomCount() > 1 ? 's' : ''}</b>
          <span>${guestCount()} Guest${guestCount() > 1 ? 's' : ''}</span></div></div>

        <div class="hr-ab-total">
          <b>${cost ? esc(rupees(cost.total)) : '—'}</b>
          <span>${cost ? 'Indicative total' : 'Select a hotel'}</span>
        </div>
        <div class="hr-ab-cta">
          <button type="button" class="hr-btn hr-btn-primary hr-btn-lg" id="hrContinue"
                  ${picked ? '' : 'disabled'}>
            Continue<span class="hr-ab-long"> to Hotel Details</span>
          </button>
          ${picked ? '' : '<span>Choose a hotel to continue</span>'}
        </div>
      </div>`;
  }

  /* ---------------------------------------------------------------------
     Paint
     --------------------------------------------------------------------- */
  function paintResults() {
    /* A full server search is in flight: show the skeleton, not a flash of the
       previous results or a premature "no hotels". (A load-more append keeps the
       list and spins its own button instead.) */
    if (search.busy && !search.appending) { skeleton(); return; }
    const list = visible();
    const el = $('hrCards');
    const count = $('hrCount');
    if (count) {
      count.textContent = `${list.length} hotel${list.length === 1 ? '' : 's'} found`;
    }
    paintFilterBadge();
    if (!el) return;
    el.removeAttribute('aria-busy');

    if (!list.length) {
      /* The design system's one empty composition. Two different emptinesses:
         filters that ruled everything out (clear them), and a search that
         returned nothing to filter (change the search). */
      const filtered = rows.length > 0;
      const opts = filtered
        ? { kind: 'empty', kicker: 'No matches', title: 'No hotels match these filters',
            body: 'Try a wider price range, fewer star categories, or another area.',
            actions: [{ label: 'Clear filters', onClick: clearAll }] }
        : { kind: 'empty', kicker: 'Nothing here yet', title: shell && shell.dest ? `No hotels in ${shell.dest} yet` : 'No hotels to show',
            body: 'Try another destination from the search above.',
            actions: [{ label: 'Show all hotels', href: location.pathname }] };
      if (typeof DS !== 'undefined') DS.state(el, opts);
      else {
        const a = opts.actions[0];
        el.innerHTML = `<div class="hr-empty"><b>${esc(opts.title)}</b><p>${esc(opts.body)}</p>
          ${a.href ? `<a class="hr-btn hr-btn-primary" href="${esc(a.href)}">${esc(a.label)}</a>`
                   : `<button type="button" class="hr-btn hr-btn-primary" id="hrResetEmpty">${esc(a.label)}</button>`}</div>`;
        const btn = $('hrResetEmpty');
        if (btn && a.onClick) btn.addEventListener('click', a.onClick);
      }
      return;
    }
    el.innerHTML = list.map(cardHtml).join('');
    if (typeof HotelPhoto !== 'undefined') HotelPhoto.develop(el);
    /* The cards were just replaced, so their hearts are freshly built from
       whatever Wishlist knew at the time. Repaint in case the saved set landed
       after this render — it is fetched in parallel, not awaited. */
    if (typeof Wishlist !== 'undefined') Wishlist.refresh();
  }

  /** Hand the panel the current rows. It re-derives which facets the data can
   *  answer, reconciles anything the URL asked for against what actually came
   *  back, and repaints itself — counts included. */
  function paintFilters() {
    if (!rail()) return;
    rail().setRows(rows);
    /* Which sorts are offered depends on the same rows the facets do, so the
       menu is rebuilt here rather than once per search — otherwise a search
       whose properties carry no guest rating would keep offering to sort by
       one until the page reloaded. */
    paintSortOptions();
  }
  function paintSummary() {
    const el = $('hrSummary');
    if (el) el.innerHTML = summaryHtml();
  }
  function paintActionbar() {
    const el = $('hrActionbar');
    if (el) {
      el.innerHTML = actionbarHtml();
      /* Nothing chosen yet: on a phone the bar is only a disabled button
         over the list, and every card already carries its own View rooms. */
      el.classList.toggle('is-idle', !rows.some(h => String(h.id) === String(selectedId)));
    }
  }

  /** Everything that depends on the filter state. Filters repaint too, because
   *  their counts are relative to the other active filters. */
  function repaint() {
    paintFilters();
    paintResults();
    paintSummary();
    paintActionbar();
    paintLoadMore();
    /* The result set changed, so the map's markers must follow. Refit to the new
       set — EXCEPT while "search as I move the map" is on, where refitting would
       fight the pan the user just made (and retrigger the viewport search). */
    if (mapView.on) syncMap(!mapView.moveSearch);
  }

  function clearAll() {
    if (rail()) rail().clear();
    /* Explicitly, because the engine's clear() repaints the rail but does not
       fire the change callback that normally writes the URL — so without this
       the address bar kept advertising filters that had just been removed, and
       a refresh brought them all back. */
    writeUrl(true);
    repaint();
  }

  /* ---------------------------------------------------------------------
     Events — delegated once, at the root, so every repaint stays live.
     --------------------------------------------------------------------- */
  let bound = false;
  function bind() {
    if (bound) return;
    const root = $('hrRoot');
    if (!root) return;
    bound = true;

    /* The rail. Mounted once; setRows() feeds it and this fires on every
       change it makes. Filters are the engine's, sorting is the select
       above — changing one never resets the other. */
    if (rail()) {
      rail().mount($('hrFilters'), () => {
        writeUrl(true);
        paintResults();
        paintSummary();
        paintActionbar();
      });
    }

    root.addEventListener('click', e => {
      const viewBtn = e.target.closest('[data-hr-view]');
      if (viewBtn) { setView(viewBtn.getAttribute('data-hr-view')); return; }

      const chip = e.target.closest('[data-hr-sort]');
      if (chip) {
        const sel = $('hrSort');
        if (sel && sel.value !== chip.dataset.hrSort) {
          sel.value = chip.dataset.hrSort;
          sel.dispatchEvent(new Event('change', { bubbles: true }));
        }
        return;
      }
      if (e.target.closest('#hrFilterOpen')) { openFilterSheet(); return; }

      const enquire = e.target.closest('[data-enquire]');
      if (enquire) { openEnquiry(enquire.getAttribute('data-enquire')); return; }

      const view = e.target.closest('[data-view-rooms]');
      if (view) { select(view.getAttribute('data-view-rooms'), true); return; }

      const card = e.target.closest('[data-hotel]');
      if (card) {
        const id = card.getAttribute('data-hotel');
        const h = rows.find(x => String(x.id) === String(id));
        /* A rate-on-request property is never added to the summary as a ₹0
           stay — tapping its card opens the enquiry, the only honest next
           step for it. Only a bookable property can be selected. */
        if (h && !isBookable(h)) { openEnquiry(id); return; }
        select(id, false);
        return;
      }

      if (e.target.closest('#hrMore')) { runSearch({ append: true }); return; }
      if (e.target.closest('#hrClear')) { clearAll(); return; }
      if (e.target.closest('#hrModify')) { modifySearch(); return; }
    });

    /* Only the sort is this file's now. Every facet in the rail is the
       engine's, which owns its own delegated listeners on #hrFilters. */
    root.addEventListener('change', e => {
      if (e.target.id === 'hrMoveSearch') {
        mapView.moveSearch = !!e.target.checked;
        if (mapView.moveSearch) {
          // Seed the viewport from the map as it stands, then fetch that box.
          if (mapView.inst && mapView.inst.getBounds) mapView.bounds = mapView.inst.getBounds() || mapView.bounds;
          runSearch({ immediate: true, force: true });
        } else {
          mapView.bounds = null;                          // stop narrowing by viewport
          if (serverNarrowingNeeded()) {
            runSearch({ immediate: true, force: true });  // back to the destination set
          } else {
            rows = fullRows.slice();                      // back to the full catalogue
            search.loaded = rows.length; search.exhausted = true;
            search.lastKey = paramKey(searchParams(0));
            repaint();
          }
        }
        return;
      }
      if (e.target.id !== 'hrSort') return;
      if (rail()) rail().sort = e.target.value;
      writeUrl(true);
      paintSortChips();
      /* While a query/viewport is active the server owns the order (so page
         boundaries stay correct), and the sort change restarts it at offset 0.
         For a plain show-all the already-loaded set is re-ordered client-side —
         no request, because none is needed. */
      if (serverNarrowingNeeded()) runSearch({ immediate: true, force: true });
      else paintResults();
    });

    /* The bespoke price-slider handlers went with the hand-built rail. The
       engine debounces its own range input, suppresses repaints mid-drag so
       the element being dragged is never replaced under the pointer, and
       commits on release and on `change` for keyboard users.

    /* The sticky bar sits outside #hrRoot, so its CTA is bound separately. */
    const bar = $('hrActionbar');
    if (bar) bar.addEventListener('click', e => {
      if (e.target.closest('#hrContinue')) continueToDetails();
    });
  }


  function select(id, andContinue) {
    /* Defensive: every caller is already gated on bookability, but a
       rate-on-request property must never enter the summary/continue path —
       it has no rate and no room, so Continue would dead-end at "no rooms". */
    const target = rows.find(h => String(h.id) === String(id));
    if (target && !isBookable(target)) { openEnquiry(id); return; }
    selectedId = String(id);
    /* In place, not a repaint: rebuilding the list would replay every card's
       arrival and re-develop every photograph for a change to one flag. */
    document.querySelectorAll('#hrCards [data-hotel]').forEach(card => {
      const on = card.getAttribute('data-hotel') === selectedId;
      card.classList.toggle('is-selected', on);
      const b = card.querySelector('.hc-select');
      if (b) { b.setAttribute('aria-pressed', String(on)); b.textContent = on ? 'Selected' : 'Select'; }
    });
    paintSummary();
    paintActionbar();
    /* Keep the map in step with the list: restyle the chosen property's marker
       and bring it into view. Skipped (no pan) when the map is not open. */
    if (mapView.on && mapView.inst) mapView.inst.select(selectedId, true);
    if (andContinue) continueToDetails();
  }

  /** Results now leads to Hotel Details, not straight into the booking flow —
   *  Details is step 3 of the journey and Room Selection follows it. */
  function continueToDetails() {
    const picked = rows.find(h => String(h.id) === String(selectedId));
    if (picked) goToDetails(picked);
  }

  /** Modify Search reveals the panel that is already on the page — the same
   *  control the landing page uses. It is not redesigned here.
   *
   *  The section around it is un-collapsed, and only the panel is allowed back:
   *  the Explore band's heading and toolbar stay suppressed so the criteria
   *  controls appear on their own rather than under a second page title. */
  function modifySearch() {
    /* THE BAR IS EDITABLE, so the first thing this does is put the cursor in
       it. Only when the full panel exists — the Results screen — does it also
       reveal that; on Details, Rooms, Guests, Review and Payment there is no
       panel to reveal and the strip at the top of the page is the whole
       answer. */
    const field = document.querySelector('[data-hr-sb="dest"]');
    if (field) {
      field.focus();
      field.select && field.select();
      field.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    const panel = $('txSearchPanel');
    if (!panel) return;
    const section = document.querySelector('.tx-scope .tx-section');
    if (section) section.classList.remove('hr-collapsed');
    document.querySelectorAll('.tx-scope .tx-head, #txResults, #txHotelGrid')
      .forEach(el => el.classList.add('hr-hidden'));
    panel.hidden = false;
    panel.scrollIntoView({ behavior: 'smooth', block: 'center' });
    const first = panel.querySelector('input, select, button');
    if (first) first.focus();
  }

  /* ---------------------------------------------------------------------
     Entry
     --------------------------------------------------------------------- */
  /** True when this page has the results shell — i.e. this module owns the
   *  hotel results and travel-explore should not render its grid. */
  function owns() { return !!document.getElementById('hrRoot'); }

  /** Skeletons shaped like the card that is coming — photograph, words,
   *  folio — not a spinner and not grey bars of the wrong proportion. */
  function skeleton() {
    const el = $('hrCards');
    if (!el) return;
    el.setAttribute('aria-busy', 'true');
    el.innerHTML = '<span class="hr-sr" role="status">Loading hotels</span>' + Array.from({ length: 3 }, () => `
      <div class="hr-card hc hc-skel" aria-hidden="true">
        <div class="hc-media"><div class="hp hp--card"><div class="hp-ph"></div></div></div>
        <div class="hc-body">
          <span class="ds-skel ds-skel--line w-40"></span>
          <span class="ds-skel ds-skel--title"></span>
          <span class="ds-skel ds-skel--line w-60"></span>
          <span class="ds-skel ds-skel--line w-80"></span>
        </div>
        <div class="hc-folio"><span class="ds-skel ds-skel--title"></span><span class="ds-skel ds-skel--pill"></span></div>
      </div>`).join('');
  }

  function error() {
    const el = $('hrCards');
    if (!el) return;
    const shellEl = $('hrRoot');
    if (shellEl) shellEl.hidden = false;
    el.removeAttribute('aria-busy');
    const opts = {
      kind: navigator.onLine === false ? 'offline' : 'error',
      title: "We couldn't load hotel availability",
      body: 'Something went wrong at our end. Please try again in a moment.',
      actions: [{ label: 'Try again', onClick: () => location.reload() }],
    };
    if (typeof DS !== 'undefined') { DS.state(el, opts); return; }
    el.innerHTML = `
      <div class="hr-error">
        <b>${esc(opts.title)}</b>
        <p>${esc(opts.body)}</p>
        <button type="button" class="hr-btn hr-btn-primary" onclick="location.reload()">Try again</button>
      </div>`;
  }

  /** Called by travel-explore once the catalogue is in hand, and again after
   *  every search. `state` is travel-explore's own — read, never written. */
  /** A stay always has dates by the time a room can be priced.
   *
   *  THE BUG THIS FIXES. Arriving at hotels.html without searching first — a
   *  direct link, the nav bar, a bookmark — left `checkIn`/`checkOut` empty
   *  strings. Everything looked fine until Room Selection, where the quote
   *  POSTs those empties, the server answers 422 ("input is too short"), and
   *  the screen says "We could not price these rooms" with Continue disabled.
   *  The traveller is stranded one step before Payment with no way to tell
   *  that the real problem is two blank dates in the bar above them.
   *
   *  Tomorrow to the day after: the shortest real stay, the default every
   *  hotel site opens on. It is not invented data — it is a starting point,
   *  shown in the search bar and editable there, which is exactly what the
   *  bar's date inputs are for. Anything the traveller actually searched for
   *  is left alone. */
  function ensureStayDates(state) {
    if (!state || (state.checkIn && state.checkOut)) return;
    if (!state.checkIn) state.checkIn = SB_PLUS(1);
    if (!state.checkOut || state.checkOut <= state.checkIn) {
      /* One night after whatever check-in ended up being, so a supplied
         check-in with no check-out is completed rather than overwritten. */
      const after = new Date(state.checkIn);
      after.setDate(after.getDate() + 1);
      state.checkOut = after.toISOString().slice(0, 10);
    }
  }

  /* Real coupons for this product, or nothing — the same honest strip the
     flights results page carries (renderOffers in travel-explore.js). GET
     /api/customer/coupons?product_type=hotel is the coupon table, date-filtered
     server-side; what it returns is rendered verbatim (code + title). An empty
     table, a failed call or a deployment with no backend all leave the strip
     absent rather than advertising a discount nobody can claim. Fetched once —
     the coupon table does not change while somebody reads a page of results.
     This is display only: it reads no price and applies no coupon. The booking
     flow's coupon entry and server-side validation (booking-flow.js,
     POST /coupons/validate) are untouched. */
  let offersLoaded = false;
  async function renderOffers() {
    const host = $('hrOffers');
    if (!host || offersLoaded) return;
    offersLoaded = true;
    if (typeof BookingApi === 'undefined' || !BookingApi.isLive('hotel')) return;

    let coupons;
    try {
      coupons = await BookingApi.coupons('hotel');
    } catch {
      return;                       // no strip, rather than a broken one
    }
    if (!Array.isArray(coupons) || !coupons.length) return;

    host.innerHTML = `<div class="fx-offers">
        <span class="fx-offers-label">Offers</span>
        <div class="fx-offers-track">
          ${coupons.map(c => `<article class="fx-offer">
              <b>${esc(c.code)}</b><span>${esc(c.title || '')}</span>
            </article>`).join('')}
        </div>
      </div>`;
  }

  function render(allRows, sharedState) {
    rows = Array.isArray(allRows) ? allRows.slice() : [];
    shell = sharedState || {};

    /* HOTEL-NAME AUTOCOMPLETE. Fold the live catalogue into the destination
       picker the hero card reads, so typing "Taj" offers the property, not just
       the 14 seeded cities/regions. ``allRows`` is the full catalogue
       travel-explore fetched with no query (renderHotels always hands over
       ``allHotels``), so this is the complete property list, never a narrowed
       page; merge() replaces its catalogue rows wholesale, so repainting with
       the same set is idempotent. Done here — not with a new request — because
       this is the one fetch the page already makes, and the box reads
       JPDestinations live on every open, so a merge after mount is picked up by
       the next dropdown. Guarded so a page without destinations.js is untouched. */
    if (typeof JPDestinations !== 'undefined' && Array.isArray(allRows)) {
      JPDestinations.merge(allRows);
    }

    /* Before anything reads the dates — the searchbar, the summary, and the
       quote every downstream screen depends on. */
    ensureStayDates(shell);

    /* H3 — SERVER-SIDE SEARCH. The destination (and a hotel-name query, which is
       the same box) now narrows on the server via ``?q=``, not by filtering the
       whole list in the browser. ``allRows`` is the catalogue travel-explore
       fetched with no query — exactly the right data for a search with no
       destination, so it is used as-is and NO request is made. The moment a
       destination (or a live map viewport) is in play, the server owns the set
       and ``runSearch`` fetches it (with a skeleton until it lands). */
    fullRows = rows.slice();                     // the unfiltered catalogue page
    const _key = paramKey(searchParams(0));
    if (serverNarrowingNeeded()) {
      if (_key !== search.lastKey) { search.lastKey = null; runSearch({ immediate: true, force: true }); }
    } else {
      // Show-all: the passed catalogue IS the answer (travel-explore fetched the
      // whole thing), so there is nothing to page and nothing to request.
      search.loaded = rows.length;
      search.exhausted = true;
      search.lastKey = _key;
    }

    /* Price bounds and the clamping of a stale ceiling were computed here for
       the hand-built slider. The engine derives both from the rows it is given
       and reconciles any value the URL carried against them. */
    if (selectedId && !rows.some(h => String(h.id) === selectedId)) selectedId = null;

    const shellEl = $('hrRoot');
    if (shellEl) shellEl.hidden = false;
    const bar = $('hrActionbar');
    if (bar) bar.hidden = false;

    /* THE RESULTS SCREEN CARRIES NEITHER THE CRITERIA BAR NOR THE STEPPER.
       Not hidden — not built.

       The criteria bar would be a SECOND search summary: the compact card at
       the top of this page already shows the destination, both dates and the
       party, and is editable in place, so the bar under it said the same four
       things again with a Modify Search button that reopens a third one. The
       bar earns its place on Details, Rooms, Guests, Review and Payment, where
       the card is not on screen — those screens paint their own copies into
       #hdSearchbar, #hrmSearchbar and the rest, and are untouched.

       The stepper is a BOOKING phase indicator, and this screen is not part of
       the booking: it is browsing. Search → Hotel Results → Hotel Details →
       … over a list nobody has chosen from yet announces a journey that has
       not started. It appears from Hotel Details onward, which is where the
       booking actually begins. */
    const sb = $('hrSearchbar');
    if (sb) sb.innerHTML = '';
    /* NEITHER THE CRITERIA BAR NOR THE PROGRESS BAR ON THIS SCREEN.
       The search bar above is the editable criteria, and the booking has not
       started: the traveller is still choosing. Both appear from Hotel
       Details onwards, which is where the journey actually begins — those
       screens paint their own into #hdStepper, #hrmStepper and the rest, and
       are untouched. */
    const st = $('hrStepper');
    if (st) st.innerHTML = '';
    const heading = $('hrHeading');
    if (heading) heading.textContent = shell.dest ? `Hotels in ${shell.dest}` : 'Hotels';


    /* Started, not awaited: the saved set is a decoration on cards that should
       render at once, and a slow wishlist must not hold the results back.
       Signed out it is a no-op rather than a 401 on every load. */
    if (typeof Wishlist !== 'undefined') {
      Wishlist.init().then(() => Wishlist.refresh());
    }

    /* A stay with no dates cannot be priced, and the flow used to discover
       that four screens later. Filled in here, before anything renders, and
       shown in the editable bar where they can be changed. */
    /* Always written, not only when this second pass fills something: the
       first pass above may already have supplied the default dates, and the
       stay hero (and a refresh, and a shared link) read the stay from the URL. */
    ensureStayDates();
    writeStayUrl();
    /* THE ROW MUST SAY WHAT WILL BE PRICED. The strip draws first, with its
       own default (today); the stay just settled on tomorrow. Without this the
       strip showed one check-in and the summary priced another. */
    if (typeof SearchStrip !== 'undefined' && SearchStrip.seed) {
      SearchStrip.seed({ dest: shell.dest || '', checkIn: shell.checkIn, checkOut: shell.checkOut });
    }
    bindSearchbar();

    /* Before the first paint, so the rail renders already holding whatever the
       URL asked for rather than being corrected a frame later. */
    if (rail()) {
      rail().readParams(name => new URLSearchParams(location.search).get(name));
    }

    bind();
    bindRouter();
    /* route() decides between Results and Details and repaints whichever wins,
       so it replaces the direct repaint() that used to be here. */
    route();

    /* The search panel is a disclosure on this screen — open only when the
       traveller asks for it via Modify Search. */
    const panel = $('txSearchPanel');
    if (panel && !panel.dataset.hrInit) {
      panel.dataset.hrInit = '1';
      panel.hidden = true;
    }

    /* The Explore band's own chrome describes a grid this screen has replaced.
       The whole section is collapsed rather than hidden element by element:
       `hidden` alone did not work, because `.tx-head` sets `display: flex` and
       that beats the user agent's `[hidden] { display: none }` on specificity,
       leaving a 60px ghost heading; with the section's own 56px of padding top
       and bottom that was 230px of empty page between the hero and the search
       bar. Modify Search brings the section back with only the panel in it. */
    const section = document.querySelector('.tx-scope .tx-section');
    if (section) section.classList.add('hr-collapsed');

    /* Real coupons for this product, once — guarded so repeated renders (a
       filter, a sort, a reload of the same list) never refetch. */
    renderOffers();
  }

  /* =====================================================================
     Routing — Results <-> Details, in one page, on real history entries.
     =====================================================================
     The property being viewed lives in the URL (`?hotel=3`) alongside the
     criteria that were already there, which buys three things at once: the
     screen is linkable, a refresh lands back on it, and browser Back returns
     to Results with the search intact rather than leaving the site. Nothing
     is stored in a variable that a reload would lose.
     ===================================================================== */

  /** The current criteria as query parameters — the same names travel-explore's
   *  own `seedFromUrl()` reads, so a reload rebuilds the search from them. */
  function criteriaParams() {
    const q = new URLSearchParams(location.search);
    ['dest', 'checkIn', 'checkOut', 'rooms', 'guests'].forEach(k => {
      const v = shell && shell[k === 'dest' ? 'dest' : k];
      if (v) q.set(k, v); else q.delete(k);
    });
    return q;
  }

  function goToDetails(hotel) {
    const q = criteriaParams();
    q.set('hotel', String(hotel.id));
    history.pushState({ hotel: String(hotel.id) }, '', `${location.pathname}?${q}`);
    route();
  }

  function goToResults() {
    /* Prefer a real Back so the entry this screen pushed is consumed rather
       than stacked — otherwise Back from Results would return to Details. */
    if (history.state && history.state.hotel) { history.back(); return; }
    const q = criteriaParams();
    q.delete('hotel');
    history.replaceState({}, '', `${location.pathname}${q.toString() ? '?' + q : ''}`);
    route();
  }

  function goToGuests(hotel) {
    const q = criteriaParams();
    q.set('hotel', String(hotel.id));
    q.set('step', 'guests');
    history.pushState({ hotel: String(hotel.id), step: 'guests' }, '', `${location.pathname}?${q}`);
    route();
  }

  function goToRooms(hotel) {
    const q = criteriaParams();
    q.set('hotel', String(hotel.id));
    q.set('step', 'rooms');
    history.pushState({ hotel: String(hotel.id), step: 'rooms' }, '', `${location.pathname}?${q}`);
    route();
  }

  /** Show whichever screen the URL names.
   *
   *  Three screens live on this page — Results, Details and Room Selection —
   *  and the URL is the only thing that says which is current. Every one of
   *  them is therefore linkable, survives a refresh, and sits on its own
   *  history entry, which is what makes browser Back walk the journey
   *  backwards instead of leaving the site. */
  function route() {
    const q = new URLSearchParams(location.search);
    const wanted = q.get('hotel');
    const step = q.get('step');
    const hotel = wanted && rows.find(h => String(h.id) === String(wanted));
    const resultsEl = $('hrRoot');

    const hideAll = () => {
      if (typeof HotelDetails !== 'undefined') HotelDetails.hide();
      if (typeof HotelRooms !== 'undefined') HotelRooms.hide();
      if (typeof HotelGuests !== 'undefined') HotelGuests.hide();
      if (typeof HotelReview !== 'undefined') HotelReview.hide();
      if (typeof HotelPayment !== 'undefined') HotelPayment.hide();
      if (typeof HotelConfirm !== 'undefined') HotelConfirm.hide();
    };

    /* The service-page banner is 256px of chrome the approved booking screens
       do not have, so it is suppressed on Details, Rooms, Guests, Review,
       Payment and Confirmation (this page only; no other service page is
       touched).

       NOT on Results. That banner now carries the hero search card — the same
       component the landing page and Flights mount — and hiding it there left
       a traveller who arrived from the nav bar with no way to search at all.
       On the booking screens the criteria bar above the stepper is already
       showing the search, so the hero would only be repeating it. */
    const onBooking = !!(step || (wanted && hotel));
    document.body.classList.toggle('hr-booking', onBooking);
    /* A receipt is not a search: the strip's criteria are not this booking's
       dates, so on Confirmation the strip is not shown at all. */
    document.body.classList.toggle('hr-confirm', step === 'confirmation');

    const ref = q.get('ref');
    if (step === 'confirmation' && ref && typeof HotelConfirm !== 'undefined') {
      if (resultsEl) resultsEl.hidden = true;
      hideAll();
      HotelConfirm.show(ref, {});
      return;
    }

    if (hotel && step === 'payment' && typeof HotelPayment !== 'undefined') {
      /* Payment is only reachable from Review, because it needs the accepted
         quote. Without it the traveller is sent back to Review rather than
         shown a payment screen for a price nobody has agreed. */
      if (!pendingPayment) { goToReview(hotel); return; }
      selectedId = String(hotel.id);
      if (resultsEl) resultsEl.hidden = true;
      if (typeof HotelDetails !== 'undefined') HotelDetails.hide();
      if (typeof HotelRooms !== 'undefined') HotelRooms.hide();
      if (typeof HotelGuests !== 'undefined') HotelGuests.hide();
      if (typeof HotelReview !== 'undefined') HotelReview.hide();
      HotelPayment.show(hotel, shell, {
        back: () => history.back(),
        done: booking => openConfirmation(hotel, booking),
        /* An already-submitted stay routes to its confirmation rather than
           being submitted again. */
        viewBooking: ref => openConfirmation(hotel, { id: ref }),
      }, pendingPayment);
      return;
    }

    if (hotel && step === 'review' && typeof HotelReview !== 'undefined') {
      const picks = (typeof HotelRooms !== 'undefined') ? HotelRooms.selections().filter(Boolean) : [];
      const guestData = (typeof HotelGuests !== 'undefined') ? HotelGuests.payload() : null;
      /* Review needs both the rooms and the party; without either there is
         nothing to review, so the traveller is returned to the step that
         supplies what is missing rather than shown an empty summary. */
      if (picks.length !== roomCount()) { goToRooms(hotel); return; }
      if (!guestData || !guestData.party || !guestData.party.length) { goToGuests(hotel); return; }

      selectedId = String(hotel.id);
      if (resultsEl) resultsEl.hidden = true;
      if (typeof HotelDetails !== 'undefined') HotelDetails.hide();
      if (typeof HotelRooms !== 'undefined') HotelRooms.hide();
      if (typeof HotelGuests !== 'undefined') HotelGuests.hide();
      HotelReview.show(hotel, shell, {
        back: () => history.back(),
        edit: which => editFromReview(hotel, which),
        payment: data => openPayment(hotel, Object.assign({ guestData }, data)),
      }, picks, guestData);
      return;
    }

    if (hotel && step === 'guests' && typeof HotelGuests !== 'undefined') {
      /* Guest Details is only reachable once every room has been chosen —
         the party is built from the room selections, so without them there is
         nothing to ask about. Arriving here directly (a stale link, a
         refresh) sends the traveller to Room Selection rather than showing an
         empty form. */
      const picks = (typeof HotelRooms !== 'undefined') ? HotelRooms.selections().filter(Boolean) : [];
      if (picks.length !== roomCount()) { goToRooms(hotel); return; }

      selectedId = String(hotel.id);
      if (resultsEl) resultsEl.hidden = true;
      if (typeof HotelDetails !== 'undefined') HotelDetails.hide();
      if (typeof HotelRooms !== 'undefined') HotelRooms.hide();
      HotelGuests.show(hotel, shell, {
        back: () => history.back(),
        review: () => goToReview(hotel),
      }, picks, HotelGuests.state());
      return;
    }

    if (hotel && step === 'rooms' && typeof HotelRooms !== 'undefined') {
      selectedId = String(hotel.id);
      if (resultsEl) resultsEl.hidden = true;
      if (typeof HotelDetails !== 'undefined') HotelDetails.hide();
      if (typeof HotelGuests !== 'undefined') HotelGuests.hide();
      HotelRooms.show(hotel, shell, {
        back: () => history.back(),
        guests: () => goToGuests(hotel),
      });
      return;
    }

    if (hotel && typeof HotelDetails !== 'undefined') {
      selectedId = String(hotel.id);
      if (resultsEl) resultsEl.hidden = true;
      if (typeof HotelRooms !== 'undefined') HotelRooms.hide();
      HotelDetails.show(hotel, shell, {
        back: goToResults,
        rooms: () => goToRooms(hotel),
      });
      return;
    }

    hideAll();
    if (resultsEl) resultsEl.hidden = false;
    repaint();
  }

  /* EDIT FROM REVIEW, WITHOUT DUPLICATING HISTORY.

     Review is only ever reached by walking forward through Details → Rooms →
     Guests (route() bounces a direct link back to whatever step is missing), so
     the step an Edit link targets is always ALREADY behind Review in the history
     stack. Stepping the pointer back to that existing entry — rather than pushing
     a fresh one — is what stops a second Rooms/Guests/Review piling up, so after
     the edit a browser Back still walks the journey once. Continuing forward from
     the edited step rebuilds the entries ahead cleanly (each goTo* pushState
     clears the stale forward entries). The push below is a safety net only; with
     the route() guard above it should never be the path taken. */
  const STEP_SEQ = ['details', 'rooms', 'guests', 'review', 'payment'];
  function stepSeq(step) { const i = STEP_SEQ.indexOf(step || 'details'); return i < 0 ? 0 : i; }
  function editFromReview(hotel, which) {
    const target = which === 'rooms' ? 'rooms' : 'guests';
    const cur = new URLSearchParams(location.search).get('step') || 'details';
    const offset = stepSeq(target) - stepSeq(cur);
    if (offset < 0) { history.go(offset); return; }
    if (target === 'rooms') goToRooms(hotel); else goToGuests(hotel);
  }

  function goToReview(hotel) {
    const q = criteriaParams();
    q.set('hotel', String(hotel.id));
    q.set('step', 'review');
    history.pushState({ hotel: String(hotel.id), step: 'review' }, '', `${location.pathname}?${q}`);
    route();
  }

  /** What Review accepted, held for the Payment screen. Deliberately NOT in
   *  the URL: a quote is a server answer with a lifetime, not a bookmarkable
   *  criterion, and a refreshed Payment screen must re-derive it from Review
   *  rather than trust a number pasted into an address bar. */
  let pendingPayment = null;

  function openPayment(hotel, data) {
    pendingPayment = {
      picks: data.picks,
      guestData: data.guestData || {},
      addons: data.addons || [],
      couponCode: data.couponCode || null,
      quote: data.quote || null,
    };
    const q = criteriaParams();
    q.set('hotel', String(hotel.id));
    q.set('step', 'payment');
    history.pushState({ hotel: String(hotel.id), step: 'payment' }, '', `${location.pathname}?${q}`);
    route();
  }

  /** The booking exists now. Its reference goes in the URL and the
   *  confirmation screen re-reads it from the server — nothing about the
   *  booking is carried in memory, so a refresh on this screen is correct. */
  function openConfirmation(hotel, booking) {
    const q = criteriaParams();
    q.set('hotel', String(hotel.id));
    q.set('step', 'confirmation');
    q.set('ref', String(booking.id || booking.booking_ref || ''));
    history.pushState({ step: 'confirmation' }, '', `${location.pathname}?${q}`);
    route();
  }


  /* The editable search bar. Delegated on DOCUMENT rather than on #hrRoot,
     because the same bar is rendered into six different screens' own chrome
     containers and each of them repaints it. */
  let sbBound = false;
  function bindSearchbar() {
    if (sbBound) return;
    sbBound = true;
    document.addEventListener('change', e => {
      const f = e.target.closest('[data-hr-sb]');
      if (!f) return;
      applySearchField(f.dataset.hrSb, f.value);
    });
  }

  let routeBound = false;
  function bindRouter() {
    if (routeBound) return;
    routeBound = true;
    window.addEventListener('popstate', () => {
      if (!rows.length) return;
      /* A PAYMENT IS BEING CONFIRMED — a browser Back must not leave the screen
         mid-charge (no abandoned order, no duplicate booking, no fake success).
         The pointer has already moved, so re-assert the payment entry to stay
         put; JPay's own "do not refresh, close, or go back" warning is already
         on screen. Scoped to an in-flight charge only (HotelPayment.processing),
         so Back behaves normally everywhere else and before Pay is pressed. */
      if (typeof HotelPayment !== 'undefined' && HotelPayment.processing
          && HotelPayment.processing() && selectedId) {
        const pq = criteriaParams();
        pq.set('hotel', String(selectedId));
        pq.set('step', 'payment');
        history.pushState({ hotel: String(selectedId), step: 'payment' }, '',
          `${location.pathname}?${pq}`);
        return;
      }
      /* A history entry carries the filters and the sort as well as which
         screen was open, so both are re-read before anything repaints. Cleared
         first: readParams only ASSIGNS what the URL names, so a facet absent
         from this entry would otherwise survive from the last one. */
      if (rail()) {
        rail().clear();
        rail().sort = rail().DEFAULT_SORT;
        rail().readParams(name => new URLSearchParams(location.search).get(name));
        rail().setRows(rows);
        paintSortOptions();
      }
      route();
    });
  }

  /* ---------------------------------------------------------------------
     The sort menu

     Written from the data rather than a fixed list, so a sort is offered only
     when the rows can answer it — "Guest Rating" disappears on a route where
     nothing carries one, and "Highest discount" stays absent until the API
     sends an original price to discount from.
     --------------------------------------------------------------------- */
  function paintSortOptions() {
    const sel = $('hrSort');
    if (!sel || !rail()) return;
    const opts = rail().availableSorts();
    if (!opts.some(o => o.id === rail().sort)) rail().sort = rail().DEFAULT_SORT;
    sel.innerHTML = opts.map(o =>
      `<option value="${esc(o.id)}"${o.id === rail().sort ? ' selected' : ''}>${esc(o.label)}</option>`
    ).join('');
    paintSortChips(opts);
  }

  /** The sort, as chips. They DRIVE the select above rather than holding a
   *  state of their own: a click sets its value and fires its `change`, and
   *  the one handler that already sorts, writes the URL and repaints does
   *  the rest. The select stays for assistive tech and as the fallback. */
  function paintSortChips(opts) {
    const box = $('hrSortChips');
    if (!box || !rail()) return;
    box.innerHTML = (opts || rail().availableSorts()).map(o =>
      `<button type="button" class="ds-chip hr-sortchip" data-hr-sort="${esc(o.id)}"
         aria-pressed="${o.id === rail().sort}">${esc(o.label)}</button>`).join('');
  }

  /** How many filters are on, on the phone's Filters button. */
  function paintFilterBadge() {
    const b = $('hrFilterOpen');
    if (!b || !rail() || typeof rail().activeCount !== 'function') return;
    const n = rail().activeCount();
    const c = b.querySelector('[data-count]');
    if (c) c.textContent = n ? String(n) : '';
    b.classList.toggle('has-count', n > 0);
  }

  /* ---------------------------------------------------------------------
     The filter rail on a phone or tablet: the design system's bottom sheet.
     The SAME element — #hrFilters, mounted once, handlers intact — is lifted
     over the page with DS.open (scrim, focus trap, Escape, scroll lock) and
     put back with DS.close. On a desktop it is the rail it always was.
     --------------------------------------------------------------------- */
  const SHEET_MQ = window.matchMedia('(max-width: 900px)');
  function openFilterSheet() {
    const el = $('hrFilters');
    if (!el || typeof DS === 'undefined') return;
    el.classList.add('hr-sheet');
    if (!el.querySelector('.hr-sheet-foot')) {
      const foot = document.createElement('div');
      foot.className = 'hr-sheet-foot';
      foot.innerHTML = '<button type="button" class="ds-btn ds-btn--primary ds-btn--block" data-ds-close>Show hotels</button>';
      el.appendChild(foot);
    }
    DS.open(el);
  }
  function closeFilterSheet() {
    const el = $('hrFilters');
    if (el && typeof DS !== 'undefined') DS.close(el);
  }
  SHEET_MQ.addEventListener && SHEET_MQ.addEventListener('change', e => {
    if (!e.matches) {
      closeFilterSheet();
      const el = $('hrFilters');
      if (el) { el.classList.remove('hr-sheet'); el.removeAttribute('aria-modal'); el.removeAttribute('role'); }
    }
  });

  /* ---------------------------------------------------------------------
     URL state

     The filters and the sort join the criteria already in the address bar, so
     a result set can be shared, survives a refresh, and Back undoes one
     deliberate act rather than the whole search. `h_`-namespaced by the engine,
     so they cannot collide with `hotel`/`step`, which this screen's router owns.
     --------------------------------------------------------------------- */
  function writeUrl(push) {
    if (!rail()) return;
    const q = new URLSearchParams(location.search);
    const params = {};
    rail().writeParams(params);
    /* Drop every h_* the engine did not just set — a facet that has been
       unticked has to leave the URL, not linger. */
    [...q.keys()].forEach(k => { if (k.startsWith('h_')) q.delete(k); });
    Object.entries(params).forEach(([k, v]) => {
      if (v !== '' && v != null) q.set(k, v);
    });
    const url = `${location.pathname}?${q.toString()}`;
    if (url === location.pathname + location.search) return;
    if (push) history.pushState(null, '', url);
    else history.replaceState(null, '', url);
  }

  /* ---------------------------------------------------------------------
     THE RATE-ON-REQUEST ENQUIRY.

     A property with no live rate cannot be booked here — it is quoted by a
     person. Rather than dead-end at "no rooms available", its card offers an
     Enquire action that opens this dialog and posts to the SAME public hotel
     enquiry endpoint the Group Deals card already uses (GroupEnquiry → POST
     /api/hotel-group-enquiry). No new backend contract, no fabricated price
     or availability: the stay from the current search, the property named in
     the notes, and the enquirer's own contact details, delivered as mail to
     be quoted by hand. The dialog is the design system's accessible modal
     (DS.open: scrim, focus trap, Escape, scroll lock, focus restored).
     --------------------------------------------------------------------- */
  const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

  /** Today / tomorrow in YYYY-MM-DD, as a last resort when a stay was never
   *  dated — the endpoint requires check-out after check-in. The search card
   *  almost always has both; this only covers a direct, dateless entry. */
  function stayDatesForEnquiry() {
    let ci = shell && shell.checkIn, co = shell && shell.checkOut;
    const iso = d => d.toISOString().slice(0, 10);
    if (!ci || isNaN(new Date(ci))) { const t = new Date(); t.setHours(12, 0, 0, 0); ci = iso(t); }
    if (!co || isNaN(new Date(co)) || new Date(co) <= new Date(ci)) {
      const t = new Date(ci); t.setDate(t.getDate() + 1); co = iso(t);
    }
    return { ci, co };
  }

  let enquiryModal = null;
  function enquiryModalEl() {
    if (enquiryModal) return enquiryModal;
    const el = document.createElement('div');
    el.className = 'ds-modal hr-enquiry';
    el.id = 'hrEnquiryModal';
    el.setAttribute('role', 'dialog');
    el.setAttribute('aria-labelledby', 'hrEnqTitle');
    el.hidden = false;
    document.body.appendChild(el);
    enquiryModal = el;
    return el;
  }

  function openEnquiry(id) {
    const h = rows.find(x => String(x.id) === String(id));
    if (!h) return;
    if (typeof DS === 'undefined' || typeof GroupEnquiry === 'undefined') {
      /* Degraded path — no modal/enquiry module on the page. Send them to the
         one place that can still help rather than doing nothing. */
      location.href = '/#contact';
      return;
    }
    const { ci, co } = stayDatesForEnquiry();
    const n = nights(), r = roomCount(), g = guestCount();
    const where = [areaOf(h), cityOf(h)].filter(Boolean).join(', ') || h.location || '';

    const el = enquiryModalEl();
    el.innerHTML = `
      <button type="button" class="ds-close" data-ds-close aria-label="Close enquiry">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>
      </button>
      <h2 class="hr-enq-title" id="hrEnqTitle">Request a quote</h2>
      <p class="hr-enq-sub">${esc(h.name)}${where ? ` · ${esc(where)}` : ''}</p>
      <dl class="hr-enq-stay">
        <div><dt>Stay</dt><dd>${esc(fmtDay(ci))} → ${esc(fmtDay(co))} · ${n} night${n > 1 ? 's' : ''}</dd></div>
        <div><dt>Rooms &amp; guests</dt><dd>${r} room${r > 1 ? 's' : ''} · ${g} guest${g > 1 ? 's' : ''}</dd></div>
      </dl>
      <form class="hr-enq-form" novalidate>
        <label class="hr-enq-field">
          <span>Full name</span>
          <input type="text" name="name" autocomplete="name" required maxlength="120" />
        </label>
        <div class="hr-enq-row">
          <label class="hr-enq-field">
            <span>Email</span>
            <input type="email" name="email" autocomplete="email" required maxlength="160" />
          </label>
          <label class="hr-enq-field">
            <span>Phone</span>
            <input type="tel" name="phone" autocomplete="tel" required minlength="6" maxlength="40" />
          </label>
        </div>
        <label class="hr-enq-field">
          <span>Anything we should know? <i>(optional)</i></span>
          <textarea name="message" rows="2" maxlength="1200" placeholder="Preferred room type, occasion, flexibility on dates…"></textarea>
        </label>
        <p class="hr-enq-error" id="hrEnqError" role="alert" hidden></p>
        <div class="hr-enq-acts">
          <button type="button" class="hr-btn hr-btn-ghost" data-ds-close>Cancel</button>
          <button type="submit" class="hr-btn hr-btn-primary">Send enquiry</button>
        </div>
        <p class="hr-enq-fine">No payment is taken. We’ll reply with a price and availability.</p>
      </form>`;

    const form = el.querySelector('.hr-enq-form');
    const errBox = el.querySelector('.hr-enq-error');
    const submitBtn = form.querySelector('button[type="submit"]');
    const showErr = msg => { errBox.textContent = msg; errBox.hidden = !msg; };
    /* Mark the offending field for assistive tech, not just the error line:
       aria-invalid on the field it focuses, described by the one error box. */
    const clearInvalid = () => form.querySelectorAll('[aria-invalid="true"]').forEach(f => {
      f.removeAttribute('aria-invalid'); f.removeAttribute('aria-describedby');
    });
    const bad = (fieldEl, msg) => {
      showErr(msg);
      fieldEl.setAttribute('aria-invalid', 'true');
      fieldEl.setAttribute('aria-describedby', 'hrEnqError');
      fieldEl.focus();
    };

    form.addEventListener('submit', async ev => {
      ev.preventDefault();
      showErr('');
      clearInvalid();
      const name = form.name.value.trim();
      const email = form.email.value.trim();
      const phone = form.phone.value.trim();
      const note = form.message.value.trim();
      if (!name) { bad(form.name, 'Please tell us your name.'); return; }
      if (!EMAIL_RE.test(email)) { bad(form.email, 'Please enter a valid email address.'); return; }
      if (phone.length < 6) { bad(form.phone, 'Please enter a phone number we can reach you on.'); return; }

      const notes = (`Rate enquiry for ${h.name}${where ? ` (${where})` : ''}.`
        + (note ? ` ${note}` : '')).slice(0, 2000);

      submitBtn.disabled = true;
      submitBtn.textContent = 'Sending…';
      try {
        await GroupEnquiry.submit({
          dest: (h.location || where || h.name).slice(0, 200),
          checkIn: ci, checkOut: co, rooms: r, guests: g,
          name, email, phone, notes,
        });
        el.innerHTML = `
          <button type="button" class="ds-close" data-ds-close aria-label="Close">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>
          </button>
          <div class="hr-enq-done">
            <span class="hr-enq-tick" aria-hidden="true">
              <svg viewBox="0 0 24 24"><path d="M5 13l4 4L19 7"/></svg>
            </span>
            <h2 class="hr-enq-title">Enquiry sent</h2>
            <p class="hr-enq-sub">Thanks, ${esc(name)}. Our team will email a quote for <b>${esc(h.name)}</b> — usually within a day.</p>
            <div class="hr-enq-acts hr-enq-acts--center">
              <button type="button" class="hr-btn hr-btn-primary" data-ds-close>Done</button>
            </div>
          </div>`;
        el.querySelectorAll('[data-ds-close]').forEach(b => {
          if (!b.dataset.dsCloseBound) { b.dataset.dsCloseBound = '1'; b.addEventListener('click', () => DS.close(el)); }
        });
        if (typeof showToast === 'function') showToast('Enquiry sent — we’ll email you a quote.');
      } catch (err) {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Send enquiry';
        showErr((err && err.message) || 'We could not send your enquiry just now — please try again, or call us.');
      }
    });

    DS.open(el);
  }

  return {
    owns, render, skeleton, error, route, TAX_RATE, icon,
    /* Shared chrome, so Hotel Details renders the same criteria bar and the
       same stepper instead of a near-copy. */
    searchbarHtml, stepperHtml, modifySearch,
    /* So a screen entered directly by URL — Rooms, say, after a refresh — gets
       the same date guarantee the Results screen applies on entry. */
    ensureStayDates, writeStayUrl,
  };
})();
