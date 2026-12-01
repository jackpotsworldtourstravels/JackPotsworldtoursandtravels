'use strict';
/* ===========================================================================
   hotel-filters.js — what a property can be filtered and sorted BY.
   ===========================================================================
   The panel itself is filter-engine.js. This file is the hotel half: a list of
   definitions, a list of sorts, and the readers they share.

   WHAT THE BACKEND ACTUALLY SENDS, and therefore what can be filtered. The
   results grid is fed by ``GET /api/customer/hotels`` -> ``HotelSearchResult``,
   whose whole shape is:

       id  name  image  stars  guest_rating  location
       distanceKm  pricePerNight  amenities[]  cancellation_policy

   Seven filters below read those fields and render. The rest are defined
   against the field names the API would use and render NOTHING today, because
   no row carries them — property type, brand, meal plan, room type, bed type,
   payment options, deals and property policies are not columns on
   ``customer_hotels``. Meal plan, room type and bed type DO exist, but on
   ``customer_hotel_rooms``, which only the per-hotel Details endpoint returns;
   they are not on a results row, so they cannot narrow a results grid.

   The engine decides all of that from the data, so the day any of those fields
   is added to HotelSearchResult its filter appears on its own — with counts, in
   the URL, in "clear all". Nothing here is invented to fill a gap, and nothing
   is greyed out to promise one.

   DERIVED FACETS ARE NOT INVENTED DATA. `neighbourhood`, `city`, the guest
   rating bands and the cancellation window are all read out of fields the API
   really sends — "Banjara Hills, Hyderabad" genuinely contains both an area and
   a city. Deriving a facet from a real value is not the same as making one up.
   =========================================================================== */

const HotelFilters = (function () {

  const nz = v => (v == null || v === '' || Number.isNaN(Number(v)) ? null : Number(v));

  const money = n => '₹' + Number(n || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 });
  const km = n => `${Number(n || 0).toFixed(0)} km`;

  /* A nightly rate of 0 is NOT a price of zero — it is "no rate known". The
     0072 Hotelbeds-sourced catalogue carries no rate until an availability
     check (745 of 751 rows today), and the seed set stores a real rate as a
     positive number. Reading 0 as null keeps a ₹0 floor out of the range
     slider and out of every price sort, and leaves the facet honest the day a
     real supplier starts returning rates. Nothing is hardcoded: when a row
     gains a positive rate it simply starts counting. */
  const priceOf = h => { const v = nz(h && h.pricePerNight); return v != null && v > 0 ? v : null; };
  /* Whether a property can be booked instantly (a real rate, and therefore a
     sellable room) versus quoted by hand. The one honest signal a results row
     carries — the server sets pricePerNight from the cheapest active room. */
  const bookableOf = h => (priceOf(h) != null ? 0 : 1);
  const ratingOf = h => nz(h && h.guestRating);
  const starsOf = h => nz(h && h.stars);
  const distanceOf = h => nz(h && h.distanceKm);

  /* "Banjara Hills, Hyderabad" -> area / city. Both are real values in the one
     `location` string the API sends; splitting it is reading, not inventing. A
     location with no comma is treated as a city with no stated area, which is
     what a single-token value means. */
  const parts = h => String((h && h.location) || '').split(',').map(s => s.trim()).filter(Boolean);
  const neighbourhoodOf = h => { const p = parts(h); return p.length > 1 ? p[0] : null; };
  const cityOf = h => { const p = parts(h); return p.length ? p[p.length - 1] : null; };

  /* Guest-rating bands. The thresholds are the ones the spec names; a property
     is placed by its real score, and a band with nobody in it never appears
     because the engine only offers options the rows produce. */
  const RATING_BANDS = [
    { id: 'excellent', label: 'Excellent', note: '4.5 and above', min: 4.5 },
    { id: 'very-good', label: 'Very good', note: '4.0 and above', min: 4.0 },
    { id: 'good',      label: 'Good',      note: '3.5 and above', min: 3.5 },
    { id: 'average',   label: 'Average',   note: '3.0 and above', min: 3.0 },
  ];
  const ratingBandOf = h => {
    const r = ratingOf(h);
    if (r == null) return null;
    const band = RATING_BANDS.find(b => r >= b.min);
    return band ? band.id : null;
  };
  const bandLabel = id => (RATING_BANDS.find(b => b.id === id) || {}).label || id;
  const bandNote = id => (RATING_BANDS.find(b => b.id === id) || {}).note || '';
  const bandOrder = id => RATING_BANDS.findIndex(b => b.id === id);

  /* The cancellation policy is one sentence of free text, not a code. What is
     genuinely IN it is whether cancellation is free and how long before
     check-in — so that is what becomes the facet, with the window kept because
     "free up to 48 hours" and "free up to 24 hours" are a real choice between
     two real rows. Text that says neither is left unclassified rather than
     guessed at: an unreadable policy must not become a reassuring badge. */
  const cancellationOf = h => {
    /* THE BOOLEAN FIRST. The API now derives `free_cancellation` server-side
       from the property's rooms and its policy text, which is a better answer
       than this file re-deriving it from one sentence — the server can see the
       rooms, and a policy worded a way the regex below does not expect would
       otherwise be silently unclassified. The text is still read for the
       WINDOW, because "free up to 48 hours" and "free up to 24 hours" are a
       real choice between two real rows and the boolean cannot express it. */
    const t = String((h && h.cancellationPolicy) || '').toLowerCase();
    const known = h && typeof h.freeCancellation === 'boolean';

    if (known && !h.freeCancellation) return 'non-refundable';
    if (/non[- ]?refundable/.test(t)) return 'non-refundable';

    const m = /free cancellation up to (\d+)\s*hour/.exec(t);
    if (m) return `free-${m[1]}`;
    if (known && h.freeCancellation) return 'free';
    if (/free cancellation/.test(t)) return 'free';
    return null;
  };
  const cancellationLabel = key => {
    if (key === 'non-refundable') return 'Non-refundable';
    if (key === 'free') return 'Free cancellation';
    const m = /^free-(\d+)$/.exec(key);
    return m ? `Free cancellation · ${m[1]}h before` : key;
  };
  const cancellationOrder = key => {
    if (key === 'non-refundable') return 999;
    const m = /^free-(\d+)$/.exec(key);
    /* Longest free window first — it is the most generous, and the one someone
       filtering for flexibility wants at the top. */
    return m ? -Number(m[1]) : 0;
  };

  const DEFS = [
    { id: 'price', label: 'Price per night', type: 'range',
      get: priceOf, format: money, step: 100,
      /* HIDDEN while the catalogue is overwhelmingly rate-on-request. A range
         built from the six priced rows in a 751-row list reads as "the price
         of these results" when it is nothing of the sort — the honest answer
         with so few real rates is to not offer the facet (Phase 4). It returns
         on its own once a real supplier prices a meaningful share of rows; no
         ₹0, no fabricated band in the meantime.

         A SUPPLIER SEARCH prices EVERY row, so the range IS "the price of these
         results" however few they are — offer the facet whenever (almost) all
         rows carry a real rate. The original large-absolute-count guard still
         governs a mostly rate-on-request catalogue, so that behaviour is
         unchanged. */
      available: list => {
        if (!list.length) return false;
        const priced = list.filter(h => priceOf(h) != null).length;
        if (priced >= list.length * 0.9 && priced >= 3) return true;
        return priced >= 12 && priced >= list.length * 0.25;
      } },

    { id: 'stars', label: 'Star rating', type: 'list',
      get: starsOf,
      label_: k => `${k} star${Number(k) === 1 ? '' : 's'}`,
      /* Highest first: nobody scans star filters upward. */
      order: k => -Number(k) },

    { id: 'guestRating', label: 'Guest rating', type: 'list',
      get: ratingBandOf, label_: bandLabel, note: bandNote, order: bandOrder },

    /* MULTI-VALUED: one property is both "Pool" and "Spa", so a row offers many
       values and matching is "has any of the ticked ones". */
    { id: 'businessEssentials', label: 'Business essentials', type: 'list', multi: true,
      get: h => {
        const known = ['wi-fi', 'wifi', 'breakfast', 'all meals', 'breakfast included', 'pay at hotel', 'pay at property'];
        return (h.amenities || []).filter(v => known.some(k => String(v).toLowerCase().includes(k)));
      },
      why: () => 'Business essentials are not separately identified by the current hotel catalogue.' },
    { id: 'amenities', label: 'Property amenities', type: 'list', multi: true, search: true,
      get: h => h.amenities },

    { id: 'cancellation', label: 'Cancellation', type: 'list',
      get: cancellationOf, label_: cancellationLabel, order: cancellationOrder },

    { id: 'city', label: 'City', type: 'list', get: cityOf },

    { id: 'distance', label: 'Distance from airport', type: 'range',
      get: distanceOf, format: km, step: 1 },

    /* ------------------------------------------------------------------
       Defined, and deliberately empty until the API says otherwise.
       Each reads the field name HotelSearchResult would use. None of them
       renders today; all of them will, unchanged, the day it does.
       ------------------------------------------------------------------ */
    { id: 'propertyType', label: 'Property type', type: 'list', multi: true, get: h => h.propertyTypes || h.propertyType,
      why: () => 'Property categories are not included in the current hotel search response.' },
    { id: 'brand', label: 'Hotel brand', type: 'list', search: true, get: h => h.brand,
      why: () => 'Brand information is not included in the current hotel search response.' },
    { id: 'topLocations', label: 'Top locations / neighbourhoods', type: 'list', search: true, get: h => h.topLocations || neighbourhoodOf(h),
      why: () => 'Named locality groups are not returned by the current hotel catalogue.' },
    { id: 'mealPlan', label: 'Meal plan', type: 'list', multi: true, get: h => h.mealPlans,
      why: () => 'Meal-plan details are not supplied for these properties.' },
    { id: 'roomType', label: 'Room type', type: 'list', multi: true, get: h => h.roomTypes,
      why: () => 'Room types are returned by the property details endpoint, not the search result.' },
    { id: 'bedType', label: 'Bed type', type: 'list', multi: true, get: h => h.bedTypes,
      why: () => 'Bed types are returned by the property details endpoint, not the search result.' },
    { id: 'roomAmenities', label: 'Room amenities', type: 'list', multi: true, search: true, get: h => h.roomAmenities,
      why: () => 'Room-level amenities are not included in the current hotel search response.' },
    { id: 'roomViews', label: 'Room views', type: 'list', multi: true, get: h => h.roomViews,
      why: () => 'Room view information is not included in the current hotel search response.' },
    { id: 'bookingPreferences', label: 'Booking preferences', type: 'list', multi: true, get: h => h.bookingPreferences,
      why: () => 'Instant-book and property booking preferences are not included in the current search response.' },
    { id: 'houseRules', label: 'House rules', type: 'list', multi: true, get: h => h.houseRules,
      why: () => 'Property house rules are not structured in the current hotel search response.' },
    { id: 'payment', label: 'Payment options', type: 'list', multi: true, get: h => h.paymentOptions,
      why: () => 'Payment options are confirmed during the property booking flow.' },
    { id: 'deals', label: 'Deals & offers', type: 'list', multi: true, get: h => h.deals,
      why: () => 'Property-specific offers are not included in the current hotel search response.' },
    { id: 'policies', label: 'Property policies', type: 'list', multi: true, get: h => h.policies,
      why: () => 'Structured property policies are not included in the current hotel search response.' },
  ];

  const n = (v, fallback) => (v == null || Number.isNaN(v) ? fallback : v);
  const has = (rows, fn) => rows.some(h => fn(h) != null);

  /** A percentage off, if the API ever sends an original price to compare
   *  against. Nothing sends one today, so "Highest discount" stays hidden. */
  const discountOf = h => {
    const was = nz(h && (h.originalPrice != null ? h.originalPrice : h.strikePrice));
    const now = priceOf(h);
    if (was == null || now == null || was <= now) return null;
    return (was - now) / was;
  };

  const SORTS = [
    { id: 'bookable', label: 'Bookable first',
      /* The default. Properties that can be booked instantly lead; the rest —
         quoted by hand after an availability check — follow, nothing hidden
         (Phase 3). Within each group the Recommended score keeps the order
         sensible, and the group term dominates by a wide margin so a
         high-scoring enquiry hotel can never jump a bookable one. A traveller
         who picks any other sort gets exactly that sort, bookable or not. */
      prepare(rows) {
        const recommended = SORTS.find(s => s.id === 'recommended');
        const score = recommended ? recommended.prepare(rows) : () => 0;
        return h => bookableOf(h) * 1000 + score(h);
      } },
    { id: 'recommended', label: 'Recommended',
      /* Neither the cheapest nor the best-rated property is "recommended" on
         its own. Guest rating and price are each scaled to 0..1 across the
         CURRENT result set; rating counts double, because someone browsing a
         results page is choosing a place to sleep before a saving. Scaled per
         set so a ₹2,000 spread and a ₹60,000 one both use the whole scale. */
      prepare(rows) {
        const span = arr => { const lo = Math.min(...arr); return { lo, span: Math.max(...arr) - lo || 1 }; };
        const prices = rows.map(priceOf).filter(v => v != null);
        const ratings = rows.map(ratingOf).filter(v => v != null);
        const p = prices.length ? span(prices) : null;
        const r = ratings.length ? span(ratings) : null;
        return h => {
          let s = 0;
          if (r) s -= 2 * ((n(ratingOf(h), r.lo) - r.lo) / r.span);
          if (p) s += (n(priceOf(h), p.lo) - p.lo) / p.span;
          return s;
        };
      } },
    { id: 'price-asc', label: 'Price: low to high', key: h => n(priceOf(h), Infinity),
      available: rows => has(rows, priceOf) },
    { id: 'price-desc', label: 'Price: high to low', key: h => -n(priceOf(h), -Infinity),
      available: rows => has(rows, priceOf) },
    { id: 'rating-desc', label: 'Guest rating', key: h => -n(ratingOf(h), -Infinity),
      available: rows => has(rows, ratingOf) },
    { id: 'stars-desc', label: 'Star rating', key: h => -n(starsOf(h), -Infinity),
      available: rows => has(rows, starsOf) },
    { id: 'distance-asc', label: 'Distance', key: h => n(distanceOf(h), Infinity),
      available: rows => has(rows, distanceOf) },
    { id: 'value', label: 'Best value',
      /* Rating per rupee — the most stars-per-money, not the cheapest. */
      key: h => {
        const r = ratingOf(h), p = priceOf(h);
        return (r == null || p == null || p <= 0) ? Infinity : -(r / p);
      },
      available: rows => has(rows, ratingOf) && has(rows, priceOf) },
    { id: 'discount-desc', label: 'Highest discount', key: h => -n(discountOf(h), -Infinity),
      available: rows => has(rows, discountOf) },
  ];

  const panel = FilterEngine.create({
    defs: DEFS, sorts: SORTS, prefix: 'h_', defaultSort: 'bookable',
    /* Match the reference marketplace's full facet rail. Missing supplier
       attributes stay visible as disabled groups with an explicit explanation;
       only facets supported by real result data can be selected. */
    layout: () => DEFS.map(def => def.id),
    /* Ties settle by name, so equal-priced properties keep a stable order
       between renders rather than shuffling. */
    tiebreak: (a, b) => String(a.name || '').localeCompare(String(b.name || '')),
  });

  return Object.assign(panel, {
    priceOf, bookableOf, ratingOf, starsOf, distanceOf,
    neighbourhoodOf, cityOf, cancellationOf, cancellationLabel, ratingBandOf,
    RATING_BANDS,
  });
})();

if (typeof module !== 'undefined' && module.exports) module.exports = HotelFilters;
