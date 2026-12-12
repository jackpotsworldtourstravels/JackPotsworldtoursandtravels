'use strict';
/* ===========================================================================
   booking-api.js — the booking flow's line to the server.
   ===========================================================================
   THE ONE PLACE THE BOOKING FLOW TALKS TO THE BACKEND. booking-data.js and
   booking-store.js were written against a seam ("when the real endpoints land,
   only this file changes") and this is what landed behind it.

   WHAT MOVED, AND WHY IT MATTERS. The browser used to build its own seat map,
   know its own add-on prices, add the fare up itself and mint its own PNR. All
   four are now the server's job:

     seat map   GET  /api/customer/flights/seatmap
     add-ons    GET  /api/customer/addons
     the fare   POST /api/customer/bookings/quote
     the booking POST /api/customer/bookings

   Note what quote() sends: the flight, the party, seat ids, add-on codes, a
   coupon — and no money at all. A total this file computed would be a total
   the server had no reason to believe, so it does not compute one. Whatever
   the Fare Summary shows is the last answer the server gave.

   PRODUCTS OTHER THAN FLIGHTS ARE UNTOUCHED. Hotels, cruises, packages and
   visa still run on booking-data.js's local generators, because they have no
   backend yet. isLive() is what each call site checks, so the four of them
   keep working exactly as before rather than failing against endpoints that do
   not exist for them.
   =========================================================================== */

const BookingApi = (function () {

  /* Same base the rest of the site uses — same-origin in production, the local
     uvicorn in development. Deliberately read from the global rather than
     redefined, so there is one answer to "where is the API". */
  const base = () => (typeof API_BASE === 'string' ? API_BASE : '');

  /** Flights, hotels and packages have a booking backend. Cruises and visa
   *  stay local for now. */
  function isLive(productKind) {
    return productKind === 'flight' || productKind === 'hotel' || productKind === 'package';
  }

  function authHeaders() {
    try {
      const a = (typeof getCustomerAuth === 'function') ? getCustomerAuth() : null;
      return (a && a.access) ? { Authorization: `Bearer ${a.access}` } : {};
    } catch { return {}; }
  }

  function isSignedIn() {
    try {
      return !!(typeof getCustomerAuth === 'function' && getCustomerAuth().access);
    } catch { return false; }
  }

  /** Pull the readable message out of a FastAPI error rather than showing
   *  "Request failed with status code 400" to somebody booking a holiday. */
  function errorText(err, fallback) {
    const d = err && err.data;
    if (typeof d === 'string' && d) return d;
    if (d && typeof d.detail === 'string') return d.detail;
    if (d && Array.isArray(d.detail) && d.detail.length) {
      const first = d.detail[0];
      return first.msg ? first.msg.replace(/^Value error,\s*/, '') : fallback;
    }
    return (err && err.message) || fallback || 'Something went wrong. Please try again.';
  }

  /* fetch, not axios: axios is loaded on index.html but NOT on the travel
     pages, which is where the booking flow actually runs. booking-store.js
     already talks to the API with fetch for the same reason — using it here
     keeps this file working on every page that can open a booking, with no
     new dependency to load. */
  /* A FastAPI 422 answers {detail: [{msg, loc, ...}]}, a list. Handed straight to Error() that list became the
     text "[object Object]", which every screen that shows err.message then printed to the traveller. A string
     detail is used as it is; a list reads as its first message, the way errorText() above reads it. */
  function detailMessage(data, status) {
    const d = data && data.detail;
    if (typeof d === 'string' && d) return d;
    if (Array.isArray(d) && d.length && d[0] && typeof d[0].msg === 'string') return d[0].msg.replace(/^Value error,\s*/, '');
    return `Request failed (${status})`;
  }

  class ApiError extends Error {
    constructor(status, data) {
      super(detailMessage(data, status));
      this.status = status;
      this.data = data;
      /* Kept so existing `err.response.status` checks keep reading true. */
      this.response = { status, data };
    }
  }

  async function request(method, path, { params, body, retried } = {}) {
    let url = `${base()}${path}`;
    if (params) {
      const qs = new URLSearchParams(
        Object.entries(params).filter(([, v]) => v !== undefined && v !== null)
      ).toString();
      if (qs) url += (url.includes('?') ? '&' : '?') + qs;
    }

    const res = await fetch(url, {
      method,
      headers: {
        ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
        ...authHeaders(),
      },
      ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    });

    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }

    /* A 401 ON A REQUEST WE SENT A TOKEN WITH MEANS THE TOKEN AGED OUT.
       Exchange the refresh token and send the request again, once.

       `retried` stops a loop: if the renewed token is refused too, the second
       401 is reported rather than starting another exchange. The refresh call
       itself is excluded for the same reason -- a 401 from it is the answer,
       not something to retry.

       Only attempted when a token was actually sent. A 401 without one is the
       server saying this endpoint needs a session, which no refresh can fix. */
    if (res.status === 401 && !retried
        && path.indexOf('/auth/refresh') === -1
        && Object.keys(authHeaders()).length
        && typeof refreshCustomerSession === 'function') {
      const renewed = await refreshCustomerSession();
      if (renewed) return request(method, path, { params, body, retried: true });
    }

    if (!res.ok) throw new ApiError(res.status, data);
    return data;
  }

  const get = (path, params) => request('GET', path, { params });
  const post = (path, body) => request('POST', path, { body: body || {} });

  /* ---------------------------------------------------------------------
     Catalogue
     --------------------------------------------------------------------- */
  const seatMap = (flightKey, rows) =>
    get('/api/customer/flights/seatmap', { flight_key: flightKey, ...(rows ? { rows } : {}) });

  const addons = (productType) =>
    get('/api/customer/addons', { product_type: productType || 'flight' });

  /* ---------------------------------------------------------------------
     Live-supplier (TBO) selected-offer calls. Keyed by the offer HANDLE —
     ``flight_key`` on a live-supplier result, i.e. "<TraceId>|<ResultIndex>".
     Each 404s under the demo provider (no offer to ask about), so a caller
     guards on the active supplier before using them. Purely additive: the
     demo seat map / add-on catalogue above are untouched.
       fareRules       GET /api/customer/flights/fare-rules  (airline rules text)
       revalidateOffer GET /api/customer/flights/revalidate   (FareQuote re-price)
       flightAncillaries GET /api/customer/flights/ancillaries (SSR seats/meals/baggage)
     NOTE: the figures revalidateOffer returns are the SUPPLIER's own; what the
     customer is charged is still priced by /bookings/quote (TBO FareQuote-based
     pricing — bug B5 — and the selling basis — B8 — are a pending decision). */
  const fareRules = (offerId) =>
    get('/api/customer/flights/fare-rules', { offer_id: offerId });

  const revalidateOffer = (offerId, shownAmount) =>
    get('/api/customer/flights/revalidate',
        { offer_id: offerId, ...(shownAmount != null ? { shown_amount: shownAmount } : {}) });

  const flightAncillaries = (offerId) =>
    get('/api/customer/flights/ancillaries', { offer_id: offerId });

  const reference = () => get('/api/customer/reference');

  const paymentMethods = () => get('/api/customer/payment-methods');

  /* Product D — the honest, mode-aware Special Fares category availability.
     The booking flow uses it only to decide which categories to SHOW; the
     server stays authoritative for eligibility and price. */
  const specialFareCategories = () => get('/api/customer/special-fares/categories');

  /* ---------------------------------------------------------------------
     Pricing
     --------------------------------------------------------------------- */
  /**
   * Ask the server what the booking currently costs.
   * @param {object} flight  the FlightInput payload — see flightPayload()
   * @param {string[]} passengerTypes  'adult' | 'child' | 'infant', in order
   * @param {object[]} seats  [{ passenger_index, seat_number }]
   * @param {object[]} addonCodes  [{ code, passenger_index? }]
   */
  const quote = (flight, passengerTypes, seats, addonCodes, couponCode) =>
    post('/api/customer/bookings/quote', {
      flight,
      passenger_types: passengerTypes,
      seats: seats || [],
      addons: addonCodes || [],
      coupon_code: couponCode || null,
    });

  /** Coupons that could apply to a product — the "view available" panel.
   *  Listing is not applying: what a code is worth depends on the fare, which
   *  is what validateCoupon() answers. */
  const coupons = (productType) =>
    get('/api/customer/coupons', { product_type: productType || 'flight' });

  const validateCoupon = (code, flight, passengerTypes) =>
    post('/api/customer/coupons/validate', {
      code, flight, passenger_types: passengerTypes,
    });

  /* ---------------------------------------------------------------------
     Travellers — the saved list, and the passport auto-fill behind it
     --------------------------------------------------------------------- */
  const travellers = () => get('/api/customer/travellers');

  /** The signed-in customer's own account profile (name, email, mobile). */
  const profile = () => get('/api/customer/auth/me');

  /** Returns the saved traveller with this passport, or null.
   *  A 404 is the normal "we have not seen this passport" answer, not an
   *  error worth surfacing — the traveller simply fills the form in. */
  async function lookupPassport(passportNumber) {
    try {
      return await get('/api/customer/travellers/lookup', { passport_number: passportNumber });
    } catch (err) {
      if (err && err.status === 404) return null;
      throw err;
    }
  }

  const saveTraveller = (payload) => post('/api/customer/travellers', payload);

  /** Whether the traveller step should offer a "Upload Passport" control at
   *  all — a deployment with no OCR provider configured answers `false`, and
   *  the form renders no control rather than one that fails when pressed.
   *  Never throws: a check that itself failed should read the same as "no". */
  async function ocrAvailability() {
    try {
      const res = await get('/api/customer/travellers/passport/availability');
      return !!(res && res.available);
    } catch { return false; }
  }

  /** Upload a passport photo/PDF and get back the fields it could read, each
   *  with its own confidence. Multipart, so it bypasses `request()`'s JSON
   *  body — the browser sets its own `Content-Type` boundary. */
  async function extractPassport(file) {
    const form = new FormData();
    form.append('file', file);
    const res = await fetch(`${base()}/api/customer/travellers/passport/extract`, {
      method: 'POST',
      headers: authHeaders(),
      body: form,
    });
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }
    if (!res.ok) throw new ApiError(res.status, data);
    return data;
  }

  /* ---------------------------------------------------------------------
     Bookings
     --------------------------------------------------------------------- */
  const createBooking = (payload) => post('/api/customer/bookings', payload);

  /** Create ONE booking spanning several flight segments (round-trip = 2,
   *  multi-city = N). Same no-prices contract as createBooking: the payload
   *  names flights, passengers, seats and add-ons per leg, and the server
   *  reprices every segment and sums them into the booking total. */
  const createMultiSegmentBooking = (payload) =>
    post('/api/customer/bookings/multi-segment', payload);

  const listBookings = () => get('/api/customer/bookings');

  const getBooking = (ref) => get(`/api/customer/bookings/${encodeURIComponent(ref)}`);

  const payBooking = (ref, method) =>
    post(`/api/customer/bookings/${encodeURIComponent(ref)}/pay`, { method });

  const cancelBooking = (ref) =>
    post(`/api/customer/bookings/${encodeURIComponent(ref)}/cancel`, {});

  /* Phase 3 — the reviewed cancellation path: a DEMO estimate before you ask,
     a desk-reviewed request (not an instant cancel), then tracking. */
  const cancellationQuote = (ref) =>
    get(`/api/customer/bookings/${encodeURIComponent(ref)}/cancellation-quote`);
  const requestCancellation = (ref, reason) =>
    post('/api/customer/cancellation-requests', { booking_ref: ref, reason: reason || null });
  const listCancellationRequests = () =>
    get('/api/customer/cancellation-requests');

  /* Phase 3B — flight rescheduling (date change): priced DEMO alternatives,
     a desk-reviewed request, then tracking. A reschedule is payable, never a refund. */
  const rescheduleOptions = (ref, date) =>
    get(`/api/customer/bookings/${encodeURIComponent(ref)}/reschedule-options`, date ? { date } : undefined);
  const requestReschedule = (ref, flightNumber, newDate, reason) =>
    post('/api/customer/reschedule-requests', {
      booking_ref: ref, new_flight_number: flightNumber, new_travel_date: newDate, reason: reason || null,
    });
  const listRescheduleRequests = () =>
    get('/api/customer/reschedule-requests');

  /* Phase 3C — Contact support from a booking. Reuses the existing customer
     support-ticket system (POST /api/customer/support-tickets); the booking reference and
     issue category are carried in the subject/description, since that endpoint
     has no dedicated fields for them. */
  /* Download the tax-invoice PDF for one of the customer's own bookings.
     Reuses the same auth headers as every other call; a 409 means the booking
     has no captured payment yet (no invoice), surfaced to the caller as
     ``err.status`` so it can show an honest message rather than a failure. */
  const downloadInvoice = async (ref) => {
    const res = await fetch(`${base()}/api/customer/bookings/${encodeURIComponent(ref)}/invoice`, {
      headers: authHeaders(),
    });
    if (!res.ok) { const e = new Error('invoice ' + res.status); e.status = res.status; throw e; }
    return { blob: await res.blob(), filename: `invoice-${ref}.pdf` };
  };

  const createSupportTicket = (subject, description) =>
    post('/api/customer/support-tickets', { subject, description, priority: 'normal' });

  /* ---------------------------------------------------------------------
     Hotels — its own path, its own table, its own reference series (JPH######).
     Mirrors the flight functions above one-for-one; kept separate rather than
     branching every flight function on kind, so neither reads like the other
     product's code.
     --------------------------------------------------------------------- */
  const searchHotels = () => get('/api/customer/hotels');

  const getHotelDetail = (hotelId, params) => {
    const qs = params && Object.keys(params).length
      ? '?' + new URLSearchParams(params).toString() : '';
    return get(`/api/customer/hotels/${encodeURIComponent(hotelId)}${qs}`);
  };

  /* Demo Activities & Experiences for a hotel's destination (Feature 1). Returns
     { city, is_demo, count, groups:[{category,label,experiences:[…]}] }. Demo
     content — the UI labels it so and never treats it as bookable inventory. */
  const hotelExperiences = (hotelId) =>
    get(`/api/customer/hotels/${encodeURIComponent(hotelId)}/experiences`);

  /* Demo gallery videos for a hotel's destination (Feature 2). Returns
     { city, is_demo, count, videos:[{video_id,title,video_url,poster_url,…}] }.
     Sample footage — the gallery labels it so and never claims it is the
     property's own video. */
  const hotelVideos = (hotelId) =>
    get(`/api/customer/hotels/${encodeURIComponent(hotelId)}/videos`);

  /* Travel Tips for a hotel's destination (Feature 5). Returns
     { city, is_demo, has_tips, tips:{overview,best_time,getting_around,
     nearby_attractions:[…], practical:[…], is_demo} | null }. Demo editorial
     guidance — the UI labels it and tells the reader to verify before travel. */
  const hotelTravelTips = (hotelId) =>
    get(`/api/customer/hotels/${encodeURIComponent(hotelId)}/travel-tips`);

  /* Curated For You (Feature 4): themed demo collections over the real catalogue. */
  const hotelsCurated = () => get('/api/customer/hotels/curated');

  /* DEMO Loyalty & Rewards (Feature 3), customer-scoped. Demo points only. */
  const loyaltySummary = () => get('/api/customer/loyalty');
  const loyaltyHistory = () => get('/api/customer/loyalty/history');
  const loyaltySimulateEarn = (amountInr, reference) =>
    post('/api/customer/loyalty/simulate-earn', { amount_inr: amountInr, reference: reference || null });

  /* Real date-based availability per room for a stay (H2 Phase 1). Returns
     [{room_id, available, sold_out}] — the Room Selection step uses it so a
     sold-out room cannot be chosen. The booking call re-checks under a lock. */
  const getHotelAvailability = (hotelId, checkIn, checkOut) =>
    get('/api/customer/hotels/availability',
        { hotel: hotelId, check_in: checkIn, check_out: checkOut });

  const hotelAddons = () => get('/api/customer/hotels/addons');

  const quoteHotel = (stay, addonCodes, couponCode) =>
    post('/api/customer/hotel-bookings/quote', {
      stay, addons: addonCodes || [], coupon_code: couponCode || null,
    });

  const createHotelBooking = (payload) => post('/api/customer/hotel-bookings', payload);

  const listHotelBookings = () => get('/api/customer/hotel-bookings');

  const getHotelBooking = (ref) => get(`/api/customer/hotel-bookings/${encodeURIComponent(ref)}`);

  const payHotelBooking = (ref, method) =>
    post(`/api/customer/hotel-bookings/${encodeURIComponent(ref)}/pay`, { method });

  const cancelHotelBooking = (ref) =>
    post(`/api/customer/hotel-bookings/${encodeURIComponent(ref)}/cancel`, {});

  /* Public reviews for one catalogue item (approved only). `reviews` takes an
     optional { limit, offset } page; `reviewSummary` returns { count, average,
     distribution }. Used by the hotel Details "Guest Reviews" tab. */
  const reviews = (itemType, itemId, opts = {}) => get('/api/customer/reviews', {
    item_type: itemType, item_id: itemId,
    ...(opts.limit != null ? { limit: opts.limit } : {}),
    ...(opts.offset != null ? { offset: opts.offset } : {}),
  });
  const reviewSummary = (itemType, itemId) =>
    get('/api/customer/reviews/summary', { item_type: itemType, item_id: itemId });

  /** The stay, in the shape StayInput wants. ``ctx.room.id`` is the string
   *  form of the real room id (see getHotelDetail/hotelRoomsPayload) — Number()
   *  here is the one place it becomes the integer the schema requires. */
  function hotelPayload(ctx) {
    /* Room Selection produces one room per room booked, which is what lets a
       stay mix room types (StayInput.room_ids, migration 0058). Absent — any
       flow that has not been through that screen — the stay is still
       `rooms_count` of the single `room_id`, exactly as before. */
    const picks = Array.isArray(ctx.roomPicks) ? ctx.roomPicks.filter(Boolean) : [];
    const roomsCount = ctx.roomCount || 1;

    /* The ages the search panel collected. `StayInput` has always accepted
       child_ages and `customer_hotel_bookings` has always had a column for
       them; this used to send a hard-coded empty list, so no age ever reached
       either. `ctx.roomsList` is where the search panel keeps them. */
    const list = Array.isArray(ctx.roomsList) ? ctx.roomsList : null;
    const ages = list
      ? list.flatMap(r => Array.from({ length: Number(r.children) || 0 },
          (_, i) => Number((r.childAges || [])[i] ?? 8)))
      : [];

    return {
      hotel_id: Number(ctx.item && ctx.item.id),
      room_id: Number(picks.length ? picks[0].id : (ctx.room && ctx.room.id)),
      ...(picks.length === roomsCount ? { room_ids: picks.map(p => Number(p.id)) } : {}),
      /* EXPLICIT room→rate-plan mapping (H2 Phase 2): only when a plan was chosen
         for some room, so plan-less flows send nothing new and are unchanged. */
      ...(picks.length === roomsCount && picks.some(p => p && p.ratePlan)
        ? { room_selections: picks.map(p => ({
            room_id: Number(p.id), rate_plan_id: p.ratePlan ? Number(p.ratePlan.id) : null })) }
        : {}),
      check_in: ctx.checkIn,
      check_out: ctx.checkOut,
      rooms_count: roomsCount,
      adults: (ctx.paxKinds || []).filter(k => String(k).toLowerCase() !== 'child').length || 1,
      children: (ctx.paxKinds || []).filter(k => String(k).toLowerCase() === 'child').length,
      child_ages: ages,
    };
  }

  /** Add-ons, as codes — every hotel extra is billed once per booking, so
   *  there is no passenger_index to carry. */
  function hotelAddonPayload(ctx) {
    return (ctx.addons || [])
      .map(a => (a && (a.code || a.id) ? { code: a.code || a.id } : null))
      .filter(Boolean);
  }

  /* ---------------------------------------------------------------------
     Packages — its own path, its own table, its own reference series
     (JPP######). Mirrors the hotel functions above one-for-one.
     --------------------------------------------------------------------- */
  const packageAddons = () => get('/api/customer/packages/addons');

  const quotePackage = (trip, addonCodes, couponCode) =>
    post('/api/customer/package-bookings/quote', {
      trip, addons: addonCodes || [], coupon_code: couponCode || null,
    });

  const createPackageBooking = (payload) => post('/api/customer/package-bookings', payload);

  const listPackageBookings = () => get('/api/customer/package-bookings');

  const getPackageBooking = (ref) => get(`/api/customer/package-bookings/${encodeURIComponent(ref)}`);

  const payPackageBooking = (ref, method) =>
    post(`/api/customer/package-bookings/${encodeURIComponent(ref)}/pay`, { method });

  /* --- real payments (Phase 3/4) ---------------------------------------
     paymentConfig() says whether a provider is configured and hands back its
     PUBLISHABLE key. There is no endpoint anywhere that returns the key secret
     or the webhook secret, so there is nothing here that could accidentally
     fetch one.

     PASS A BOOKING REFERENCE WHERE YOU HAVE ONE. Without it the server answers
     for the deployment, which is the wrong question for a booking routed to a
     specific provider — a pilot — where the deployment as a whole offers no
     payment but that one booking can still be collected for. Asked without a
     reference, such a booking looks unpayable and no Pay button is drawn.

     A booking with no special routing gives the same answer either way, so
     this cannot be used to discover whether a booking exists.

     startPackageCheckout() asks the server to open a provider order. The
     amount is NOT a parameter — the server reads it off the booking row it
     priced. The idempotency key is the caller's, so a double-click, a reload
     or a Try-again all resolve to the one order. */
  const paymentConfig = (bookingRef) =>
    get('/api/customer/payments/config'
        + (bookingRef ? `?booking_ref=${encodeURIComponent(bookingRef)}` : ''));

  const startPackageCheckout = (ref, idempotencyKey) =>
    post(`/api/customer/package-bookings/${encodeURIComponent(ref)}/checkout`,
         { idempotency_key: idempotencyKey });

  /* The flight equivalents. Same contract, different path -- flights got their
     own endpoints rather than a product parameter, so the server can keep the
     booking model in the URL and out of the body. */
  const startFlightCheckout = (ref, idempotencyKey) =>
    post(`/api/customer/bookings/${encodeURIComponent(ref)}/checkout`,
         { idempotency_key: idempotencyKey });

  const reconcileFlightBooking = (ref, handler) =>
    post(`/api/customer/bookings/${encodeURIComponent(ref)}/reconcile`,
         handler || {});

  const startHotelCheckout = (ref, idempotencyKey) =>
    post(`/api/customer/hotel-bookings/${encodeURIComponent(ref)}/checkout`,
         { idempotency_key: idempotencyKey });

  const reconcileHotelBooking = (ref, handler) =>
    post(`/api/customer/hotel-bookings/${encodeURIComponent(ref)}/reconcile`,
         handler || {});

  /* CABS. Search, quote and coupon calls carry the trip only -- never a fare.
     Every rupee on the cab screens is the last figure the server returned, and
     the booking is re-priced server-side when it is written. */
  const cabRef = (ref) => `/api/customer/cab-bookings/${encodeURIComponent(ref)}`;
  const cabLocations = (q, kind, limit) => get('/api/customer/cabs/locations', { q: q || undefined, kind, limit });
  const cabOptions = () => get('/api/customer/cabs/options');
  const searchCabs = (trip) => post('/api/customer/cabs/search', trip);
  const quoteCab = (trip) => post('/api/customer/cabs/quote', trip);
  const validateCabCoupon = (trip) => post('/api/customer/cabs/coupons/validate', trip);
  const cabCoupons = (tripType) => get('/api/customer/cabs/coupons', { trip_type: tripType });
  const createCabBooking = (payload) => post('/api/customer/cab-bookings', payload);
  const listCabBookings = () => get('/api/customer/cab-bookings');
  const getCabBooking = (ref) => get(cabRef(ref));
  const cabCancellationQuote = (ref) => get(`${cabRef(ref)}/cancellation-quote`);
  const cancelCabBooking = (ref, reason) => post(`${cabRef(ref)}/cancel`, { reason: reason || null });
  const startCabCheckout = (ref, idempotencyKey) => post(`${cabRef(ref)}/checkout`, { idempotency_key: idempotencyKey });
  const reconcileCabBooking = (ref, handler) => post(`${cabRef(ref)}/reconcile`, handler || {});

  /* TripJack — the second cab supplier (see cab_supplier_service.py). Never
     called from the browser with an API key: these hit OUR backend, which
     holds the TripJack credential and re-prices everything server-side. */
  const tripjackLocations = (q) => get('/api/customer/cabs/tripjack/locations', { q });
  const tripjackQuotes = (trip) => post('/api/customer/cabs/tripjack/quotes', trip);
  const createTripjackCabBooking = (payload) => post('/api/customer/cab-bookings/tripjack', payload);

  /* reconcilePackageBooking() asks OUR server to ask the PROVIDER where the
     payment actually stands, and returns the booking status that came back.

     WHY THE BROWSER IS ALLOWED TO TRIGGER THIS AT ALL
     It carries no amount and no status — there is no field for either — so the
     worst a forged call achieves is making the server re-read a payment it
     already owns and reach the same conclusion. The three handler values are
     optional corroboration; the server compares them against the order IT
     stored and settles the payment from the provider read regardless.

     It exists because the webhook cannot always arrive: never on a developer's
     laptop, and late or not at all when a delivery fails. Without it a paid
     booking sits at "pending" forever. */
  const reconcilePackageBooking = (ref, handler) =>
    post(`/api/customer/package-bookings/${encodeURIComponent(ref)}/reconcile`, {
      provider_payment_id: (handler && handler.provider_payment_id) || null,
      provider_order_id: (handler && handler.provider_order_id) || null,
      signature: (handler && handler.signature) || null,
    });

  const cancelPackageBooking = (ref) =>
    post(`/api/customer/package-bookings/${encodeURIComponent(ref)}/cancel`, {});

  /** The trip, in the shape TripInput wants. ``ctx.departure.id`` and
   *  ``ctx.item.id`` are the string forms of the real ids returned by the
   *  departures/packages endpoints — Number() here is the one place either
   *  becomes the integer the schema requires. */
  function packagePayload(ctx) {
    return {
      package_id: Number(ctx.item && ctx.item.id),
      departure_id: Number(ctx.departure && ctx.departure.id),
      pax_count: ctx.paxCount || 1,
    };
  }

  /** Add-ons, as codes. Travel insurance is priced per traveller server-side
   *  when no traveller_index is given, same as a flight per-passenger add-on. */
  function packageAddonPayload(ctx) {
    return (ctx.addons || [])
      .map(a => (a && (a.code || a.id) ? { code: a.code || a.id, traveller_index: null } : null))
      .filter(Boolean);
  }

  /* ---------------------------------------------------------------------
     Shaping the draft into what the API expects
     --------------------------------------------------------------------- */
  /** Minutes from a "2h 25m" style label, so the server can re-derive the
   *  fare. Returns null when the label says nothing useful — the server
   *  falls back to its own default rather than being handed a guess. */
  function durationMinutes(item) {
    if (typeof item.durationMinutes === 'number') return item.durationMinutes;
    const label = item.durationLabel || '';
    const h = /(\d+)\s*h/.exec(label);
    const m = /(\d+)\s*m/.exec(label);
    if (!h && !m) return null;
    return (h ? parseInt(h[1], 10) * 60 : 0) + (m ? parseInt(m[1], 10) : 0);
  }

  /** The itinerary, in the shape FlightInput wants. */
  function flightPayload(ctx) {
    const f = ctx.item || {};
    return {
      flight_key: String(f.id || f.flightNumber || 'unknown'),
      flight_number: String(f.flightNumber || 'XX000'),
      airline: f.airline || null,
      origin_code: (f.origin && f.origin.code) || null,
      origin_city: (f.origin && f.origin.city) || null,
      destination_code: (f.destination && f.destination.code) || null,
      destination_city: (f.destination && f.destination.city) || null,
      travel_date: f.date || null,
      departure_time: f.departure || null,
      arrival_time: f.arrival || null,
      duration_label: f.durationLabel || null,
      duration_minutes: durationMinutes(f),
      stops: f.stops || 0,
      cabin_class: ctx.cabin || 'economy',
      is_international: !!isInternational(f),
    };
  }

  /** Like flightPayload, but for an arbitrary leg item rather than ctx.item —
   *  used to build each segment of a round-trip / multi-city journey. */
  function flightPayloadFor(item, cabin) {
    return flightPayload({ item: item || {}, cabin: cabin || 'economy' });
  }

  /** International if either end is outside India.
   *
   *  This is what turns the passport rules on, so it is deliberately
   *  conservative: anything the itinerary does not clearly mark as domestic
   *  counts as international, because asking for a passport that turns out not
   *  to be needed is a smaller failure than not asking for one that was. */
  function isInternational(item) {
    if (!item) return false;
    if (typeof item.isInternational === 'boolean') return item.isInternational;
    /* A package item comes straight from the catalogue API, which names the flag
       is_international (package.js). It is an explicit answer either way, so it is
       read before the origin/destination guess below, which a package does not have
       and which would otherwise call every package domestic. camelCase still wins. */
    if (typeof item.is_international === 'boolean') return item.is_international;
    const home = c => !c || String(c).trim().toLowerCase() === 'india';
    const oc = item.origin && (item.origin.country || item.origin.nation);
    const dc = item.destination && (item.destination.country || item.destination.nation);
    if (oc === undefined && dc === undefined) return false;   // domestic sample data
    return !(home(oc) && home(dc));
  }

  /** Seats, as [{ passenger_index, seat_number }] — prices deliberately absent. */
  function seatPayload(ctx) {
    return (ctx.seats || [])
      .map((s, i) => (s && s.id ? { passenger_index: i, seat_number: s.id } : null))
      .filter(Boolean);
  }

  /** Add-ons, as codes. What each costs is the server's business. */
  function addonPayload(ctx) {
    return (ctx.addons || [])
      .map(a => (a && (a.code || a.id) ? {
        code: a.code || a.id,
        passenger_index: (a.passengerIndex === undefined ? null : a.passengerIndex),
      } : null))
      .filter(Boolean);
  }

  /** The seats / add-ons chosen for one leg of a multi-segment journey.
   *  Per-leg selections live in ctx.seatsByLeg / ctx.addonsByLeg (arrays by
   *  leg index); when a leg has none recorded the first leg falls back to the
   *  flat ctx.seats / ctx.addons (what a one-way / round-trip flow fills), so
   *  a flow that never split selections per leg behaves exactly as before. */
  function seatsForLeg(ctx, i) {
    const by = ctx.seatsByLeg;
    if (by && Array.isArray(by[i])) return by[i];
    return i === 0 ? (ctx.seats || []) : [];
  }
  function addonsForLeg(ctx, i) {
    const by = ctx.addonsByLeg;
    if (by && Array.isArray(by[i])) return by[i];
    /* Add-ons tag themselves with the sector (leg) they were chosen for;
       anything untagged counts as leg 0, so a one-way / round-trip flow
       (which never set a sector) puts them all on the first leg. */
    return (ctx.addons || []).filter(a => Number(a && a.sector != null ? a.sector : 0) === i);
  }
  function seatPayloadForLeg(ctx, i) { return seatPayload({ seats: seatsForLeg(ctx, i) }); }
  function addonPayloadForLeg(ctx, i) { return addonPayload({ addons: addonsForLeg(ctx, i) }); }

  function passengerTypes(ctx) {
    const kinds = ctx.paxKinds || [];
    const n = Math.max(1, ctx.paxCount || 1);
    return Array.from({ length: n }, (_, i) => String(kinds[i] || 'Adult').toLowerCase());
  }

  return {
    isLive, isSignedIn, errorText,
    seatMap, addons, reference, paymentMethods, specialFareCategories,
    fareRules, revalidateOffer, flightAncillaries,
    quote, validateCoupon, coupons,
    travellers, profile, lookupPassport, saveTraveller, ocrAvailability, extractPassport,
    createBooking, createMultiSegmentBooking, listBookings, getBooking, payBooking, cancelBooking,
    cancellationQuote, requestCancellation, listCancellationRequests,
    rescheduleOptions, requestReschedule, listRescheduleRequests,
    createSupportTicket,
    downloadInvoice,
    flightPayload, flightPayloadFor, seatPayload, addonPayload,
    seatPayloadForLeg, addonPayloadForLeg, seatsForLeg, addonsForLeg, passengerTypes,
    isInternational, durationMinutes,
    searchHotels, getHotelDetail, hotelExperiences, hotelVideos, hotelTravelTips, hotelsCurated, getHotelAvailability, hotelAddons, quoteHotel,
    loyaltySummary, loyaltyHistory, loyaltySimulateEarn,
    createHotelBooking, listHotelBookings, getHotelBooking,
    payHotelBooking, cancelHotelBooking, hotelPayload, hotelAddonPayload,
    reviews, reviewSummary,
    paymentConfig, startPackageCheckout, reconcilePackageBooking,
    startFlightCheckout, reconcileFlightBooking,
    startHotelCheckout, reconcileHotelBooking,
    cabLocations, cabOptions, searchCabs, quoteCab, validateCabCoupon, cabCoupons,
    createCabBooking, listCabBookings, getCabBooking, cabCancellationQuote, cancelCabBooking,
    startCabCheckout, reconcileCabBooking,
    tripjackLocations, tripjackQuotes, createTripjackCabBooking,
    packageAddons, quotePackage, createPackageBooking, listPackageBookings,
    getPackageBooking, payPackageBooking, cancelPackageBooking,
    packagePayload, packageAddonPayload,
  };
})();
