'use strict';
/* ===========================================================================
   booking-products.js — what each product's booking actually contains.
   ===========================================================================
   BookingFlow owns navigation, validation, the progress rail and the price
   rail. This file owns the steps. Five products, one engine.

   Most steps are shared: travellers, add-ons, summary, payment and
   confirmation are built once here and reused, which is why a hotel booking
   and a cruise booking feel like the same product. Only the genuinely
   different steps — the seat map, the room grid, the cabin grid, the visa
   requirements — are written per product.

   NO CARD DETAILS ARE COLLECTED, ANYWHERE. The payment step chooses a method
   and simulates the result. A realistic card form is not needed to demonstrate
   a booking flow, and building one — even labelled demo — creates a screen
   that looks exactly like a real one for anybody who later screenshots it or
   copies the markup.
   =========================================================================== */

const BookingProducts = (function () {

  const esc = s => (typeof escapeHtml === 'function' ? escapeHtml(String(s ?? '')) : String(s ?? ''));
  const money = n => '₹' + Number(n || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 });
  const icon = n => (typeof JPIcon !== 'undefined' ? JPIcon.html(n, { size: 'sm' }) : '');

  /** Whether the traveller step may offer "Upload Passport" at all.
   *  `undefined` = not asked yet, `false`/`true` once the server has answered.
   *  Asked once per page load and cached module-wide — this is a deployment
   *  fact, not something that varies per traveller or repaint — and a
   *  deployment with no provider configured must render no control at all,
   *  never one that fails when pressed. */
  let _ocrAvailable;

  function checkOcrAvailability() {
    if (_ocrAvailable !== undefined) return;
    if (typeof BookingApi === 'undefined') { _ocrAvailable = false; return; }
    _ocrAvailable = false; // hidden until proven otherwise
    BookingApi.ocrAvailability().then(v => {
      if (v) { _ocrAvailable = true; BookingFlow.repaint(); }
    });
  }

  /* The signed-in customer's saved travellers, fetched once per booking flow so
     the reference layout can offer a "Choose a saved traveller" picker. Owner
     scoped on the server (GET /api/customer/travellers); a signed-out customer
     never triggers a fetch, and the picker falls back to a sign-in hint.

       _savedTravellers  undefined = not yet asked, array = loaded (maybe empty)
       _savedTravellersPending  a request is in flight
       _savedTravellersError    the request failed — form stays manual
       _savedOwner  the credential (access token) all of the above belong to
       _savedSeq    bumped on every reset, so a response that was started for an
                    earlier customer can tell it is stale and is dropped

     WHY THE CACHE IS KEYED ON THE ACCESS TOKEN. Nothing announces a sign-out, or
     a different customer signing in on the same page (no event, no reload), and
     the stored user id is only written when a caller passes one, so it can
     outlive its owner. The access token is the credential the request is
     actually sent with: two customers never share one, sign-out removes it and a
     sign-in replaces it. So a list is only ever reused under the token it was
     loaded with. A token refresh costs one extra fetch — the price of never being
     able to show one customer's saved passports to another. */
  let _savedTravellers;
  let _savedTravellersPending = false;
  let _savedTravellersError = false;
  let _savedOwner = null;
  let _savedSeq = 0;
  /* The signed-in customer's account profile (GET /api/customer/auth/me), used
     only to pre-fill an EMPTY booking-contact email / mobile. Same ownership
     rules as the list above: dropped on any credential change. */
  let _profile;
  let _profilePending = false;
  let _profileError = false;

  function savedOwnerKey() {
    try {
      const a = (typeof getCustomerAuth === 'function') ? getCustomerAuth() : null;
      return (a && a.access) ? String(a.access) : null;
    } catch { return null; }
  }

  function resetSavedTravellers() {
    _savedTravellers = undefined;
    _savedTravellersPending = false;
    _savedTravellersError = false;
    _savedOwner = null;
    _savedSeq++;
    _profile = undefined;
    _profilePending = false;
    _profileError = false;
  }

  /** Drop everything cached if the signed-in credential is not the one it was
   *  loaded under (sign-out, a different customer, a refreshed token). Returns
   *  the current credential, or null when signed out. */
  function syncSavedTravellersOwner() {
    const key = savedOwnerKey();
    if (key !== _savedOwner) { resetSavedTravellers(); _savedOwner = key; }
    return key;
  }

  /* Input types whose caret can be read and set. email, number, date and the
     like throw or return null for selectionStart, so they only get focus back. */
  const BKF_CARET_TYPES = /^(text|search|tel|url|password)$/i;

  /** What is focused inside `root`, and where its caret is — or null when nothing
   *  there is (focus on the page, the header, another overlay: not ours to move). */
  function bkfCaptureFocus(root) {
    const a = document.activeElement;
    if (!a || a === document.body || !a.id || !root || !root.contains(a)) return null;
    const snap = { id: a.id };
    if (a.tagName === 'TEXTAREA' || (a.tagName === 'INPUT' && BKF_CARET_TYPES.test(a.type || 'text'))) {
      try {
        if (typeof a.selectionStart === 'number') {
          snap.start = a.selectionStart;
          snap.end = a.selectionEnd;
          snap.dir = a.selectionDirection || 'none';
        }
      } catch { /* a type that refuses selection: focus alone is restored */ }
    }
    return snap;
  }

  /** Put focus (and the caret) back after a rebuild. It writes NO value — what
   *  the traveller typed is the draft's business, restored by the rebuild — so it
   *  cannot overwrite their latest input. It does nothing when the same element is
   *  still focused (the step was patched, not rebuilt), when the traveller has
   *  already moved focus somewhere else, or when the field no longer exists. */
  function bkfRestoreFocus(root, snap) {
    if (!snap || !root) return;
    const el = root.querySelector('[id="' + String(snap.id).replace(/"/g, '\\"') + '"]');
    if (!el || el.disabled) return;
    const cur = document.activeElement;
    if (cur === el) return;
    if (cur && cur !== document.body) return;      // focus is already somewhere the traveller chose
    try { el.focus({ preventScroll: true }); } catch { return; }
    if (typeof snap.start === 'number' && typeof el.setSelectionRange === 'function') {
      const n = String(el.value || '').length;
      try { el.setSelectionRange(Math.min(snap.start, n), Math.min(snap.end, n), snap.dir); }
      catch { /* focus is back; the caret just goes to the default place */ }
    }
  }

  /** Repaint once the list (or its failure) is known.
   *
   *  THE PICKER LIVES IN A data-bk-slot BOX (bkfSavedPickerHtml), so the repaint
   *  normally PATCHES the step: only the box changes, the passenger fields are
   *  the same elements, and focus, caret and text are simply untouched.
   *
   *  The draft is still read first and focus is still restored after, for any
   *  repaint that does rebuild (the shape of the card differing for some other
   *  reason): a rebuild restores only what the draft holds — which typing does not
   *  update — and drops focus. Only when the traveller cards are on screen: on
   *  any other step there is nothing of this form to read or focus.
   *
   *  WHOSE DRAFT. BookingFlow.start() builds a NEW ctx for every flow, and the request
   *  outlives the render that started it: close the sheet and pick another flight
   *  while it is pending and the cards on screen belong to a different flow. So the
   *  draft is the one the flow holds NOW (BookingFlow.context), asked for when the
   *  response lands — never the ctx captured when the request began. With no flow open
   *  there is no draft and nothing to read; the list is still cached for the customer. */
  function savedTravellersRepaint() {
    const ctx = (typeof BookingFlow !== 'undefined') ? BookingFlow.context : null;
    const root = document.getElementById('bkMain');
    const onCards = !!(ctx && root && root.querySelector('.bkf-pax'));
    let focus = null;
    if (onCards) {
      try { focus = bkfCaptureFocus(root); } catch { /* focus is a nicety */ }
      try { readInto(ctx, root); } catch { /* the repaint below must still happen */ }
    }
    BookingFlow.repaint();
    if (focus) {
      try { bkfRestoreFocus(document.getElementById('bkMain'), focus); } catch { /* ditto */ }
    }
  }

  /** Split the account mobile into the form's dial-code select + number, without
   *  guessing. A "+" number must start with a dial code the select knows (longest
   *  match wins) or nothing is filled. A bare number keeps whatever code the form
   *  already shows, and is only used when `codeTouched` is false -- the traveller
   *  has not chosen a code of their own. Returns null when unsure. */
  function bkfSplitProfilePhone(raw, currentCode, codeTouched) {
    const v = String(raw == null ? '' : raw).replace(/[\s()-]/g, '');
    if (!v) return null;
    if (v.charAt(0) === '+') {
      const hit = COUNTRY_CODES
        .map(c => ({ c, dial: c.split(' ')[0] }))
        .filter(x => v.startsWith(x.dial))
        .sort((a, b) => b.dial.length - a.dial.length)[0];
      if (!hit) return null;
      const number = v.slice(hit.dial.length);
      return /^\d{6,14}$/.test(number) ? { code: hit.c, number } : null;
    }
    if (codeTouched || !currentCode) return null;
    return /^\d{8,15}$/.test(v) ? { code: null, number: v } : null;
  }

  /** Pre-fill the lead's booking-contact email / mobile from the account profile,
   *  field by field, ONLY where the field is empty and the traveller has not
   *  touched it (ctx.leadTouched). Reads the live DOM when it runs, so a response
   *  that arrives after the traveller typed -- or after the flow moved on to
   *  another ctx -- changes nothing. Never touches another passenger. */
  function bkfApplyProfileToLead(ctx) {
    if (!_profile || typeof BookingFlow === 'undefined' || BookingFlow.context !== ctx) return;
    const root = document.getElementById('bkMain');
    if (!root) return;
    const email = root.querySelector('#p0_email');
    const mobile = root.querySelector('#p0_mobile');
    const code = root.querySelector('#p0_ccode');
    const touched = ctx.leadTouched || {};
    let wrote = false;
    if (email && !touched.email && !email.value.trim() && _profile.email) { email.value = String(_profile.email); wrote = true; }
    if (mobile && code && !touched.mobile && !mobile.value.trim()) {
      const parsed = bkfSplitProfilePhone(_profile.mobile, code.value, !!touched.ccode);
      if (parsed) {
        if (parsed.code) code.value = parsed.code;
        mobile.value = parsed.number;
        wrote = true;
      }
    }
    if (wrote) readInto(ctx, root);
  }

  function checkProfile(ctx) {
    const owner = syncSavedTravellersOwner();
    if (!owner || typeof BookingApi === 'undefined' || !BookingApi.isSignedIn() ||
        typeof BookingApi.profile !== 'function') return;
    if (_profile !== undefined) { bkfApplyProfileToLead(ctx); return; }
    if (_profilePending || _profileError) return;
    const seq = _savedSeq;
    _profilePending = true;
    BookingApi.profile().then(me => {
      if (seq !== _savedSeq || savedOwnerKey() !== owner) return;   // a different customer's response
      _profile = me && typeof me === 'object' ? me : {};
      _profilePending = false;
      bkfApplyProfileToLead(BookingFlow.context);
    }).catch(() => {
      if (seq !== _savedSeq) return;
      _profileError = true;                          // the form simply stays as typed
      _profilePending = false;
    });
  }

  function checkSavedTravellers() {
    const owner = syncSavedTravellersOwner();
    /* Signed out: no fetch — render() shows the sign-in hint and re-checks
       cheaply on each repaint without ever hitting the network. */
    if (!owner || typeof BookingApi === 'undefined' || !BookingApi.isSignedIn()) return;
    if (_savedTravellers !== undefined || _savedTravellersPending || _savedTravellersError) return;
    const seq = _savedSeq;
    _savedTravellersPending = true;
    BookingApi.travellers().then(list => {
      if (seq !== _savedSeq) return;                 // a reset happened: not ours any more
      if (savedOwnerKey() !== owner) {               // the credential changed mid-flight:
        savedTravellersRepaint();                 // re-sync, drop this, refetch for the new one
        return;
      }
      _savedTravellers = Array.isArray(list) ? list : [];
      _savedTravellersPending = false;
      savedTravellersRepaint();
    }).catch(() => {
      /* A load failure must never block a booking — no number is logged. */
      if (seq !== _savedSeq) return;
      if (savedOwnerKey() !== owner) { savedTravellersRepaint(); return; }
      _savedTravellersError = true;
      _savedTravellersPending = false;
      savedTravellersRepaint();
    });
  }

  function fmtDate(iso) {
    if (!iso) return '—';
    const d = new Date(iso.length > 10 ? iso : iso + 'T00:00:00');
    return isNaN(d) ? iso : d.toLocaleDateString('en-IN',
      { weekday: 'short', day: '2-digit', month: 'short', year: 'numeric' });
  }

  /* ---------------------------------------------------------------------
     Form helpers — one definition, so every field in every product matches.
     --------------------------------------------------------------------- */
  function field(o) {
    const id = esc(o.id);
    const req = o.required ? ' required' : '';
    /* NO "optional" WORD. It used to hang a `<span class="bk-opt">optional</span>`
       off every non-required label — the exact thing the profile form dropped.
       An optional field is now shown by weight, not by a word (`is-optional`,
       booking.css): the required ones read a shade stronger, the rest sit back,
       and the form is quieter for it. */
    let control;
    if (o.type === 'select') {
      control = `<select id="${id}" name="${id}"${req}>
          <option value="">${esc(o.placeholder || 'Select…')}</option>
          ${(o.options || []).map(v => {
            const val = typeof v === 'string' ? v : v.value;
            const lab = typeof v === 'string' ? v : v.label;
            return `<option value="${esc(val)}"${o.value === val ? ' selected' : ''}>${esc(lab)}</option>`;
          }).join('')}
        </select>`;
    } else if (o.type === 'textarea') {
      control = `<textarea id="${id}" name="${id}" rows="3" placeholder="${esc(o.placeholder || '')}"${req}>${esc(o.value || '')}</textarea>`;
    } else {
      control = `<input id="${id}" name="${id}" type="${esc(o.type || 'text')}"
        value="${esc(o.value || '')}" placeholder="${esc(o.placeholder || '')}"
        ${o.max ? `max="${esc(o.max)}"` : ''} ${o.min ? `min="${esc(o.min)}"` : ''}
        ${o.inputmode ? `inputmode="${esc(o.inputmode)}"` : ''}
        ${o.autocomplete ? `autocomplete="${esc(o.autocomplete)}"` : ''}${req}>`;
    }
    const hint = o.hint ? `<small class="bk-field-hint" id="${id}-hint">${esc(o.hint)}</small>` : '';
    return `<div class="bk-field ${o.wide ? 'is-wide' : ''}${o.required ? '' : ' is-optional'}">
        <label for="${id}">${esc(o.label)}</label>${control}${hint}
      </div>`;
  }

  const val = (root, id) => (root.querySelector('#' + id)?.value || '').trim();

  /** Mark the first empty required control and hand back its label, so the
   *  engine's message names the field instead of saying "check the form". */
  function firstMissing(root, specs) {
    for (const s of specs) {
      if (!s.required) continue;
      const el = root.querySelector('#' + s.id);
      if (el && !el.value.trim()) {
        root.querySelectorAll('.is-invalid').forEach(e => e.classList.remove('is-invalid'));
        el.classList.add('is-invalid');
        return s.label;
      }
    }
    return null;
  }

  /* =====================================================================
     FLIGHT STEP — fare selection
     =====================================================================
     The screen between "Select" on the results list and Traveller Details.

     WHY IT EXISTS WITH ONE OPTION ON IT TODAY. A traveller who has just
     clicked a fare should see what that fare actually buys before they start
     typing passport numbers — the baggage, whether it can be refunded, what a
     cancellation costs. That is worth a screen whether there is one fare or
     five, and it is the screen an airline's fare families would land on.

     NOTHING HERE INVENTS A FARE FAMILY. fareOptions() reads whatever the
     itinerary carries: a supplier that returns several fares gets several
     cards, and today's single published fare gets one, labelled as one. There
     is no Saver / Regular / Flexi ladder written down anywhere in this file,
     because no part of this application produces one.

     NOTHING HERE DOES ARITHMETIC EITHER. The figure on the card is
     ctx.pricing.total — the same server answer the Fare Summary rail beside it
     is showing, already multiplied for the cabin and the party by
     customer_pricing_service. Reading item.total instead would have been the
     ECONOMY fare for one adult, which is the right number only when the search
     was economy and the party was one.
     ===================================================================== */

  /** The sentence the results page's View Details panel prints under "Fare
   *  rules", derived from the same field, so the two screens cannot disagree
   *  about what cancelling costs. */
  function fareRuleText(item) {
    /* Tri-state, like the data: `true`, `false`, or not published. A fare whose
       refund terms nobody stated is not "non-refundable". */
    const r = item && item.refundable;
    if (r === true) return 'Cancellation and date changes are allowed for a fee, up to 4 hours before departure.';
    if (r === false) return 'Non-refundable: cancellation forfeits the fare. A date change is allowed for a fee.';
    return 'Cancellation and date-change terms are not published for this fare and are confirmed at booking.';
  }

  /* =====================================================================
     CHECKOUT HOLD - a round trip can be chosen, reviewed and priced, but it
     cannot be paid for.

     The backend books ONE flight per booking (one flight_number, one quote, one
     payment, one e-ticket), so paying for a round trip would create a booking
     for the onward leg only while showing the combined fare. This is the single
     answer to "may this draft be paid for?" and is asked from every place a
     payment can start: the engine refuses to enter the Payment or Confirmation
     step (booking-flow.js, `step.block`), the Payment step refuses to run, the
     draft builder refuses to build, and BookingStore.create refuses to create.
     Hiding or disabling a button is not one of those: each of them holds with
     the button gone.

     Returns the reason as the sentence to show, or null when the draft is free
     to continue (every one-way and multi-city draft). */
  function checkoutHold(ctx) {
    if (!ctx) return null;
    /* No pre-payment hold remains. One-way, round-trip and multi-city are all
       bookable — round-trip and multi-city as ONE booking through the
       multi-segment endpoint — and demo/sample flights are bookable in demo
       mode: the backend confirms them because supplier_guard lets a demo flight
       pass, while a LIVE-supplier flight still needs a real supplier order id to
       confirm. Every legitimate check (amount-equals-total across all segments,
       currency, the supplier guard, passenger and payment validation) still runs
       downstream; this seam only decides whether to STOP before payment, and
       nothing stops now. It is kept, and every caller still handles a returned
       string, so a future genuine hold (a sold-out fare, a withdrawn route) has
       one home. */
    return null;
  }

  /** THE SEAM. When a supplier starts returning fare families they arrive on
   *  the itinerary as an array and each becomes a card, with its own name,
   *  price and inclusions. Until then a flight carries exactly one published
   *  fare and this returns exactly one.
   *
   *  A supplied fare is read, never filled in: a family that does not say what
   *  its baggage allowance is renders no baggage row rather than borrowing the
   *  itinerary's. */
  function fareOptions(ctx) {
    const item = (ctx && ctx.item) || {};
    const supplied = Array.isArray(item.fares) ? item.fares
      : (Array.isArray(item.fareFamilies) ? item.fareFamilies : null);

    if (supplied && supplied.length) {
      return supplied.map((f, i) => ({
        id: String(f.id || f.code || `fare${i}`),
        name: f.name || f.label || `Fare ${i + 1}`,
        refundable: f.refundable,
        baggage: f.baggage || null,
        rules: f.rules || f.fare_rules || null,
        /* Only a supplier that prices its families can show a per-family
           figure. Absent, the card shows the booking's own total. */
        total: f.total != null ? Number(f.total) : null,
      }));
    }

    const cabin = (typeof BookingData !== 'undefined'
      && (BookingData.CABIN_CLASSES.find(c => c.id === (ctx.cabin || 'economy')) || {}).label)
      || 'Economy';
    /* A ROUND TRIP is two flights with two fares: the card describes the trip,
       so it is only "refundable" if both legs are, carries the tighter of the
       two check-in allowances, and states each leg's rules rather than the
       onward flight's alone. */
    const back = ctx && ctx.returnItem;
    if (back) {
      const kg = b => (b && parseInt(String(b.checkIn), 10)) || 0;
      const tighter = kg(item.baggage) && kg(back.baggage) && kg(back.baggage) < kg(item.baggage)
        ? back.baggage : item.baggage;
      return [{
        id: 'published',
        name: cabin,
        /* Tri-state: refundable only if both legs are known refundable,
           non-refundable if either is known not to be, otherwise unknown. */
        refundable: (item.refundable === false || back.refundable === false) ? false
          : (item.refundable === true && back.refundable === true) ? true : null,
        baggage: tighter || null,
        rules: `Onward: ${fareRuleText(item)} Return: ${fareRuleText(back)}`,
        total: null,
        only: true,
      }];
    }
    return [{
      id: 'published',
      name: cabin,
      refundable: item.refundable,
      baggage: item.baggage || null,
      rules: fareRuleText(item),
      total: null,
      only: true,
    }];
  }

  /** The fare the traveller has actually chosen (or the only one there is). */
  function selectedFare(ctx) {
    const opts = fareOptions(ctx);
    return opts.find(o => o.id === (ctx && ctx.fareOptionId)) || opts[0] || null;
  }

  /** THE CANCELLATION PANEL, BOUND TO THE FARE.
   *
   *  It used to be a constant: "Free Cancellation — Cancel within 24 hours of
   *  booking", on every fare, refundable or not, beside a "Best Price
   *  Guarantee" nothing in this application backs. No 24-hour window exists in
   *  the backend either. It now says what the chosen fare's restriction says —
   *  the same `refundable` field and the same rule sentence the results page's
   *  View Details and the fare card use — and says nothing when the fare does
   *  not say. */
  function bkfCancelHtml(ctx) {
    const fare = selectedFare(ctx);
    if (!fare || typeof fare.refundable !== 'boolean') return '';
    const rule = fare.rules || fareRuleText({ refundable: fare.refundable });
    return `
      <div class="bkf-assure ${fare.refundable ? 'is-good' : 'is-plain'}">
        ${svg('refresh')}
        <div><b>${fare.refundable ? 'Refundable fare' : 'Non-refundable fare'}</b><span>${esc(rule)}</span></div>
      </div>`;
  }

  /** One inclusion row. `tone` decides the mark: a tick for what the fare
   *  carries, a cross for what it does not, a dot for something decided at a
   *  later step rather than by the fare. */
  function bkfFareLine(tone, label, value) {
    return `<li class="bkf-ff-line is-${tone}">
      <span>${esc(label)}</span>${value ? `<b>${esc(value)}</b>` : ''}
    </li>`;
  }

  function bkfFareCard(opt, ctx) {
    const on = ctx.fareOptionId === opt.id;
    const bag = opt.baggage || {};

    /* WHAT THE FARE INCLUDES. Every row is a field that was actually present;
       an itinerary with no baggage figures renders no baggage rows rather than
       a reassuring guess. */
    const included = [
      bag.cabin ? bkfFareLine('yes', 'Cabin baggage', bag.cabin) : '',
      bag.checkIn ? bkfFareLine('yes', 'Check-in baggage', bag.checkIn) : '',
      opt.refundable === true ? bkfFareLine('yes', 'Refundable') : '',
      opt.refundable === false ? bkfFareLine('no', 'Non-refundable') : '',
    ].filter(Boolean).join('');

    /* NOT INCLUSIONS — STEPS. These two are certain because this booking has
       those steps in it, which is a different kind of fact from "the airline
       includes a meal". Nothing is claimed about what the catalogue holds or
       what anything in it costs. */
    const later = [
      bkfFareLine('later', 'Seat selection', 'At the Seats step'),
      bkfFareLine('later', 'Baggage, meals & extras', 'At the Add-ons step'),
    ].join('');

    const price = opt.total != null
      ? `<b>${esc(money(opt.total))}</b>`
      : `<b>${esc(money((ctx.pricing || {}).total || 0))}</b>`;
    const paxCount = Math.max(1, (ctx.paxKinds || []).length || ctx.paxCount || 1);

    return `
      <label class="bkf-ff ${on ? 'is-on' : ''}" data-fare="${esc(opt.id)}">
        <input type="radio" name="bkFare" value="${esc(opt.id)}" ${on ? 'checked' : ''}>
        <span class="bkf-ff-top">
          <span class="bkf-radio"></span>
          <span class="bkf-ff-name">${esc(opt.name)}</span>
          ${opt.refundable === true ? '<span class="bkf-ff-tag is-good">Refundable</span>' : ''}
          ${opt.refundable === false ? '<span class="bkf-ff-tag">Non-refundable</span>' : ''}
        </span>

        <span class="bkf-ff-price">
          ${price}
          <span>Total for ${paxCount} traveller${paxCount > 1 ? 's' : ''} &middot; incl. taxes</span>
        </span>

        ${included ? `<span class="bkf-ff-grp">Included in this fare</span>
        <ul class="bkf-ff-list">${included}</ul>` : ''}

        <span class="bkf-ff-grp">Chosen later in this booking</span>
        <ul class="bkf-ff-list">${later}</ul>

        ${opt.rules ? `<span class="bkf-ff-rules">${esc(opt.rules)}</span>` : ''}

        <span class="bkf-ff-cta ${on ? 'is-on' : ''}">${on ? 'Selected' : 'Select'}</span>
      </label>`;
  }

  function bkfFareSelectHtml(ctx) {
    const opts = fareOptions(ctx);
    const single = opts.length === 1;
    const item = ctx.item || {};

    /* A one-option chooser has to say why it is a one-option chooser, or it
       reads as a screen that failed to load the rest. */
    const note = single
      ? `<p class="bkf-sub">Only one fare is published for this ${ctx.returnItem ? 'trip' : 'flight'}.</p>`
      : `<p class="bkf-sub">Compare what each fare includes, then continue.</p>`;

    /* The same scarcity cue the results card carries, from the same field, and
       only when that field says so. */
    const seats = (item.seatsLow && item.seatsLeft)
      ? `<div class="bkf-strip is-warn">${svg('warn')}
           <span>${esc(item.seatsLeft)} seat${item.seatsLeft === 1 ? '' : 's'} left at this fare.</span>
         </div>`
      : '';

    /* The same card shell as Traveller Details, Seats, Add-ons and Review, so
       this reads as the first screen of that sequence rather than a different
       product's step that happens to come before it. */
    return `<div class="bk-step bkf-step">
      <section class="bkf-card">
        <div class="bkf-card-head has-rule">
          <div>
            <h2 class="bkf-h2">Choose your fare</h2>
            ${note}
          </div>
        </div>
        <div class="bkf-card-body">
          ${seats}
          <div class="bkf-ff-grid ${single ? 'is-single' : ''}">
            ${opts.map(o => bkfFareCard(o, ctx)).join('')}
          </div>
        </div>
      </section>
    </div>`;
  }

  /** Selecting a fare repaints the step so the chosen card takes the ring and
   *  the CTA flips to "Selected". It does NOT re-price: today's single fare is
   *  the fare the rail is already quoting, and a supplier's family will carry
   *  its own figure rather than one computed here. */
  function bkfMountFareSelect(root, ctx) {
    root.querySelectorAll('[data-fare]').forEach(card => {
      card.addEventListener('click', () => {
        const id = card.dataset.fare;
        if (id === ctx.fareOptionId) return;
        ctx.fareOptionId = id;
        BookingFlow.repaint();
      });
    });
  }

  function fareSelectStep() {
    return {
      id: 'fare',
      label: 'Fare',
      nextLabel: 'Continue to Traveller Details',
      ctaNote: 'Next: who is travelling',
      load(ctx) {
        const opts = fareOptions(ctx);
        /* Preselected, and kept across a Back: the traveller has already
           chosen this flight, so landing on an unselected chooser would make
           them pick the only thing on the screen before they may continue. */
        if (!opts.some(o => o.id === ctx.fareOptionId)) {
          ctx.fareOptionId = opts[0] && opts[0].id;
        }
      },
      render(ctx) { return bkfFareSelectHtml(ctx); },
      mount(root, ctx) { bkfMountFareSelect(root, ctx); },
      validate(ctx) {
        return ctx.fareOptionId ? true : 'Choose a fare to continue.';
      },
    };
  }

  /* =====================================================================
     SHARED STEP — travellers

     THE CARD IS SPLIT IN TWO ON PURPOSE. What an airline needs to sell a seat
     is a name and a gender; everything else — passport, nationality, date of
     birth, title — is either situational or only needed for international
     travel. Putting all of it in one grid made a domestic hop ask for a
     passport, so the rarely-needed half now lives behind OTHER DETAILS, shut
     by default and opened by the traveller (or opened automatically when the
     itinerary genuinely requires it).

     There is no timeline and no stepper here: the flow's existing horizontal
     rail already says where we are, and this step renders inside it.
     ===================================================================== */

  /* Dialling codes for the countries the portal actually sells to. Kept short
     for the same reason NATIONALITIES is — a credible dropdown, not ISO 3166. */
  const COUNTRY_CODES = [
    '+91 India', '+971 UAE', '+966 Saudi Arabia', '+65 Singapore', '+66 Thailand',
    '+44 United Kingdom', '+1 USA / Canada', '+61 Australia', '+49 Germany',
    '+33 France', '+60 Malaysia', '+94 Sri Lanka', '+977 Nepal', '+974 Qatar',
    '+968 Oman', '+973 Bahrain', '+965 Kuwait', '+960 Maldives', '+62 Indonesia',
  ];

  /** Fields inside the main (always-visible) half of a traveller card. */
  function primarySpecs(i, o) {
    const p = `p${i}_`;
    const contact = i === 0 ? [
      { id: p + 'ccode', label: 'Country code', type: 'select', required: false,
        options: COUNTRY_CODES, value: '+91 India' },
      { id: p + 'mobile', label: 'Mobile number', type: 'tel', required: false,
        inputmode: 'numeric', autocomplete: 'tel' },
      { id: p + 'email', label: 'Email', type: 'email', required: false,
        autocomplete: 'email', wide: true },
    ] : [];
    return [
      { id: p + 'first', label: 'First name', required: true, autocomplete: 'given-name',
        hint: 'Enter as mentioned on your passport' },
      /* Opt-in (o.savedTravellers): kept apart from first name and sent as its own
         field, so the saved traveller never gets "First Middle" in one box. */
      ...(o.savedTravellers
        ? [{ id: p + 'middle', label: 'Middle name', required: false, autocomplete: 'additional-name' }]
        : []),
      { id: p + 'last', label: 'Last name', required: true, autocomplete: 'family-name' },
      { id: p + 'gender', label: 'Gender', type: 'select', required: true,
        options: ['Male', 'Female'] },
      ...contact,
    ];
  }

  /** Fields inside OTHER DETAILS -> Passport Details. */
  function passportSpecs(i) {
    const p = `p${i}_`;
    return [
      { id: p + 'ppno', label: 'Passport number', required: false, placeholder: 'e.g. M1234567' },
      { id: p + 'ppexp', label: 'Passport expiry', type: 'date', required: false,
        min: new Date().toISOString().slice(0, 10) },
      { id: p + 'ppiss', label: 'Issuing country', type: 'select', required: false,
        options: BookingData.NATIONALITIES, value: 'India' },
      { id: p + 'nat', label: 'Nationality', type: 'select', required: false,
        options: BookingData.NATIONALITIES, value: 'India' },
      { id: p + 'dob', label: 'Date of birth', type: 'date', required: false,
        max: new Date().toISOString().slice(0, 10) },
      { id: p + 'title', label: 'Title', type: 'select', required: false,
        options: BookingData.TITLES },
    ];
  }

  function frequentFlyerSpecs(i) {
    const p = `p${i}_`;
    return [
      { id: p + 'ffair', label: 'Frequent flyer airline', type: 'select', required: false,
        options: ['', ...FREQUENT_FLYER_AIRLINES] },
      { id: p + 'ff', label: 'Frequent flyer number', required: false },
    ];
  }

  /** Fields the live supplier (TBO) asks for and the demo flow does not:
   *  PAN (when the fare requires it), the passport issue date, and the lead
   *  passenger's address (mandatory on the TBO Book request). Shown only for a
   *  live-supplier offer — a demo flight never renders them. All optional in
   *  the form; for a supplier offer the server refuses the booking when the
   *  offer's own FareQuote flags require one that is missing (PAN, passport
   *  issue date) and always needs the lead passenger's address. */
  function supplierSpecs(i) {
    const p = `p${i}_`;
    return [
      { id: p + 'pan', label: 'PAN', required: false, placeholder: 'e.g. ABCDE1234F',
        hint: 'Required by some fares / for certain international tickets' },
      { id: p + 'ppiss_date', label: 'Passport issue date', type: 'date', required: false,
        max: new Date().toISOString().slice(0, 10) },
      { id: p + 'addr1', label: 'Address line 1', required: false, wide: true },
      { id: p + 'city', label: 'City', required: false },
      { id: p + 'addrcc', label: 'Country code', required: false, placeholder: 'e.g. IN' },
    ];
  }

  const FREQUENT_FLYER_AIRLINES = [
    'Air India', 'IndiGo', 'Vistara', 'SpiceJet', 'Akasa Air',
    'Emirates', 'Qatar Airways', 'Singapore Airlines', 'Etihad Airways',
    'British Airways', 'Lufthansa', 'Thai Airways', 'Malaysia Airlines',
  ];

  /** A disclosure section: a button that opens a panel, using the flow's own
   *  card and button styling rather than introducing a new widget. */
  function disclosure(id, label, hint, bodyHtml, opts) {
    const open = !!(opts && opts.open);
    return `
      <div class="bk-disclose ${open ? 'is-open' : ''}" data-disclose="${id}">
        <button type="button" class="bk-disclose-btn" aria-expanded="${open}"
                aria-controls="${id}-panel" id="${id}-btn">
          <span class="bk-disclose-sign" aria-hidden="true">${open ? '&minus;' : '+'}</span>
          <span class="bk-disclose-label">${esc(label)}</span>
          ${hint ? `<span class="bk-disclose-hint">${esc(hint)}</span>` : ''}
        </button>
        <div class="bk-disclose-panel" id="${id}-panel" role="region"
             aria-labelledby="${id}-btn" ${open ? '' : 'hidden'}>
          ${bodyHtml}
        </div>
      </div>`;
  }

  function travellersStep(opts) {
    const o = Object.assign({ passport: true, frequentFlyer: true, noun: 'Traveller' }, opts);

    /* Whether the passport half is required at all. International travel needs
       it; a domestic hop does not, and demanding it there would be the app
       inventing a rule the airline did not ask for. */
    const needsPassport = ctx =>
      o.passport && !!(typeof BookingApi !== 'undefined' && BookingApi.isInternational(ctx.item));

    /** A traveller counts as complete once the fields the airline actually
     *  needs are on the draft — the same set validate() enforces, checked
     *  here only to decide what the status pill says. */
    function paxComplete(ctx, i, intl) {
      const p = (ctx.passengers && ctx.passengers[i]) || {};
      if (!p.first || !p.last || !p.gender) return false;
      if (intl && (!p.passportNumber || !p.passportExpiry)) return false;
      return true;
    }

    /** The "Upload Passport" control shown above the passport fields — absent
     *  entirely on a deployment with no OCR provider configured (see
     *  `checkOcrAvailability`), so there is never a button that fails when
     *  pressed. States: idle, busy (reading), done (fields filled — the
     *  traveller still reviews and edits them below, this only reports what
     *  happened), error (a message the form can show without blocking manual
     *  entry). No provider name ever appears here. */
    function scanControlHtml(i, ctx) {
      if (!_ocrAvailable) return '';
      const scan = (ctx.paxScan && ctx.paxScan[i]) || { status: 'idle' };
      const busy = scan.status === 'busy';
      const done = scan.status === 'done';
      const failed = scan.status === 'error';

      if (done) {
        return `<div class="bk-scan is-done">
          <p class="bk-scan-msg is-ok">&#10003; Passport details detected</p>
          <button type="button" class="bk-btn bk-btn-ghost bk-btn-sm" data-scan-edit="${i}">Edit Details</button>
        </div>`;
      }

      return `<div class="bk-scan ${failed ? 'is-error' : ''}">
        <input type="file" id="${scanId(i)}" class="bk-scan-input" data-scan-input="${i}"
               accept="image/jpeg,image/png,image/webp,application/pdf" ${busy ? 'disabled' : ''}>
        <label class="bk-scan-btn ${busy ? 'is-busy' : ''}" for="${scanId(i)}">
          ${icon('upload')}<span>${busy ? 'Reading your passport…' : 'Upload Passport'}</span>
        </label>
        <p class="bk-scan-hint">Upload a clear passport image to automatically fill your details.</p>
        ${failed ? `<p class="bk-scan-msg is-bad" role="alert">${esc(scan.message)}</p>` : ''}
      </div>`;
    }

    const scanId = i => `p${i}_ppscan`;

    function cardHtml(i, ctx) {
      const kind = (ctx.paxKinds && ctx.paxKinds[i]) || 'Adult';
      const intl = needsPassport(ctx);
      const p = `p${i}_`;
      const open = !!(ctx.paxOpen && ctx.paxOpen[i]);
      const complete = paxComplete(ctx, i, intl);

      const passportBody = `
        ${scanControlHtml(i, ctx)}
        <p class="bk-disclose-note" id="${p}ppnote" role="status" aria-live="polite"></p>
        <div class="bk-grid">${passportSpecs(i).map(field).join('')}</div>`;

      const ffBody = `<div class="bk-grid">${frequentFlyerSpecs(i).map(field).join('')}</div>`;

      // Live-supplier (TBO) offers ask for PAN / passport issue date / address;
      // a demo flight shows none of this.
      const supplierOffer = !!(typeof BookingData !== 'undefined'
        && BookingData.offerHandle && ctx.item && BookingData.offerHandle(ctx.item));
      const supplierBody = `<div class="bk-grid">${supplierSpecs(i).map(field).join('')}</div>`;

      return `<section class="bk-pax ${open ? 'is-open' : ''}" data-pax="${i}">
        <header class="bk-pax-head">
          <button type="button" class="bk-pax-toggle" data-pax-toggle="${i}"
                  aria-expanded="${open}" aria-controls="pax${i}-body">
            <span class="bk-pax-chev" aria-hidden="true">${icon('arrowUp')}</span>
            <h3>${esc(o.noun)} ${i + 1} <span class="bk-tag">${esc(kind)}</span></h3>
          </button>
          <span class="bk-pax-status ${complete ? 'is-done' : ''}">${complete ? '&#10003; Details completed' : 'Details required'}</span>
          ${i > 0 ? `<button type="button" class="bk-pax-remove" data-remove="${i}"
                       aria-label="Remove ${esc(o.noun)} ${i + 1}">Remove</button>` : ''}
        </header>

        <div class="bk-pax-body" id="pax${i}-body" ${open ? '' : 'hidden'}>
          ${i === 0 ? '<p class="bk-pax-note">Contact details for the whole booking</p>' : ''}
          ${o.savedTravellers ? bkfSavedPickerHtml(i) : ''}
          <div class="bk-grid">${primarySpecs(i, o).map(field).join('')}</div>

          ${o.frequentFlyer ? disclosure(
            `${p}ff`, 'Frequent flyer number', 'Avail extra benefits & earn points', ffBody
          ) : ''}

          ${o.passport ? `
            <div class="bk-subcard">
              <h4 class="bk-subcard-title">OTHER DETAILS</h4>
              ${disclosure(`${p}pp`, 'Passport details',
                intl ? 'Required for international travel' : 'Optional for domestic travel',
                passportBody, { open: intl })}
              ${supplierOffer ? disclosure(`${p}sup`, 'Supplier requirements (PAN / address)',
                'Some fares need a PAN; the lead passenger’s address is required to ticket',
                supplierBody, { open: i === 0 }) : ''}
            </div>` : ''}
        </div>
      </section>`;
    }

    return {
      id: 'travellers',
      label: o.stepLabel || (o.noun + 's'),

      render(ctx) {
        if (o.passport) checkOcrAvailability();
        /* The saved-traveller list (and its picker) for steps that opt in; the
           list is owner-scoped and cached exactly as on the flight layout. */
        if (o.savedTravellers) checkSavedTravellers();

        /* The party size is the traveller's to change from here on, so it is
           held on the draft rather than recomputed from the search each time. */
        if (!Array.isArray(ctx.paxKinds) || !ctx.paxKinds.length) {
          ctx.paxKinds = Array.from({ length: Math.max(1, ctx.paxCount || 1) }, () => 'Adult');
        }
        ctx.paxCount = ctx.paxKinds.length;
        /* Traveller 1 opens by default — there is always something to fill in.
           Anyone already in the party beyond that starts collapsed, per the
           reference; a traveller added just now via "+ Add" opens instead
           (that push happens in mount(), not here). */
        if (!Array.isArray(ctx.paxOpen)) ctx.paxOpen = [];
        ctx.paxKinds.forEach((_, i) => { if (ctx.paxOpen[i] === undefined) ctx.paxOpen[i] = i === 0; });

        /* Flights wear the supplied reference (booking-ref.css). The other
           four products keep the split card this step has always had. */
        if (o.reference) {
          /* The "Choose a saved traveller" picker is a reference-layout
             feature; the fetch is kicked off here so the markup below can
             offer it once the list arrives. */
          checkSavedTravellers();
          return bkfTravellersHtml(ctx, o);
        }

        const cards = ctx.paxKinds.map((_, i) => cardHtml(i, ctx)).join('');
        const intl = needsPassport(ctx);
        /* 9 is the party size every airline caps a single booking at. */
        const canAdd = ctx.paxKinds.length < 9;

        return `<div class="bk-step">
          <h2 class="bk-step-title">Who is travelling?</h2>
          <p class="bk-step-sub">Please enter the traveller details as per the travel document.</p>
          ${intl ? `<p class="bk-note bk-note-info">This is an international itinerary, so
            passport details are required and must be valid for at least six months from the
            travel date.</p>` : ''}
          <div id="bkPaxList">${cards}</div>
          ${canAdd ? `<div class="bk-addpax">
            <button type="button" class="bk-btn bk-btn-ghost bk-btn-sm" id="bkAddAdult">+ Add Adult</button>
            <button type="button" class="bk-btn bk-btn-ghost bk-btn-sm" id="bkAddChild">+ Add Child</button>
            <button type="button" class="bk-btn bk-btn-ghost bk-btn-sm" id="bkAddInfant">+ Add Infant</button>
          </div>` : ''}
          <label class="bk-check bk-savelist">
            <input type="checkbox" id="bkSaveTravellers" ${ctx.saveTravellers ? 'checked' : ''}>
            <span>
              <b>Add these travellers to My Traveller List</b>
              <em>You won't have to fill traveller info on your next visit.</em>
            </span>
          </label>
        </div>`;
      },

      mount(root, ctx) {
        /* Product D: load customer-facing Special Fares availability once and
           repaint so the capability-aware per-passenger selector appears for the
           enabled categories only. Fail-safe: never blocks an ordinary booking. */
        bkfLoadSpecialFares(ctx);
        /* --- disclosure open/close, and the + / − it shows --- */
        /* (absent on the reference layout, where nothing is collapsed) */
        root.querySelectorAll('.bk-disclose-btn').forEach(btn => {
          btn.addEventListener('click', () => {
            const wrap = btn.closest('.bk-disclose');
            const panel = wrap.querySelector('.bk-disclose-panel');
            const open = wrap.classList.toggle('is-open');
            panel.hidden = !open;
            btn.setAttribute('aria-expanded', String(open));
            wrap.querySelector('.bk-disclose-sign').innerHTML = open ? '&minus;' : '+';
          });
        });

        /* --- collapse/expand a whole traveller card --- */
        root.querySelectorAll('[data-pax-toggle]').forEach(btn => {
          btn.addEventListener('click', () => {
            const i = Number(btn.dataset.paxToggle);
            readInto(ctx, root);                 // keep what is on screen in every card
            ctx.paxOpen[i] = !ctx.paxOpen[i];
            BookingFlow.repaint();
          });
        });

        /* --- optional GST block: reveal/hide the fields with the toggle, and
               capture state so Back/repaint does not lose it. No repaint needed
               for the reveal itself — it is a plain show/hide. --- */
        const gstToggle = root.querySelector('#bkGstToggle');
        if (gstToggle) {
          const gstFields = root.querySelector('#bkGstFields');
          gstToggle.addEventListener('change', () => {
            if (gstFields) gstFields.hidden = !gstToggle.checked;
            readGstInto(ctx, root);
          });
          root.querySelectorAll('#bkGstFields input').forEach(inp =>
            inp.addEventListener('change', () => readGstInto(ctx, root)));
        }

        /* --- restore anything already typed, so Back does not lose it --- */
        (ctx.passengers || []).forEach((pax, i) => {
          const set = (suffix, value) => {
            const el = root.querySelector(`#p${i}_${suffix}`);
            if (el && value != null && value !== '') el.value = value;
          };
          set('first', pax.first); set('middle', pax.middle);
          set('last', pax.last); set('gender', pax.gender);
          set('ccode', pax.countryCode); set('mobile', pax.mobile); set('email', pax.email);
          set('ppno', pax.passportNumber); set('ppexp', pax.passportExpiry);
          set('ppiss', pax.issuingCountry); set('nat', pax.nationality);
          set('dob', pax.dob); set('title', pax.title);
          set('ffair', pax.frequentFlyerAirline); set('ff', pax.frequentFlyer);
        });

        /* --- passport auto-fetch --------------------------------------
           Looks the number up in THIS customer's own saved travellers and
           fills back what they saved before. It never derives anything from
           the number itself: a passport number does not encode a name or a
           date of birth, and a form that appeared to know them would be
           making them up. Nothing found means nothing is filled in. */
        root.querySelectorAll('[id$="_ppno"]').forEach(input => {
          const i = input.id.match(/^p(\d+)_/)[1];
          const note = root.querySelector(`#p${i}_ppnote`);

          input.addEventListener('change', async () => {
            const number = input.value.trim();
            if (note) { note.textContent = ''; note.className = o.reference ? 'bkf-note' : 'bk-disclose-note'; }
            if (!number || typeof BookingApi === 'undefined' || !BookingApi.isSignedIn()) return;

            try {
              const found = await BookingApi.lookupPassport(number);
              if (!found) return;                       // unknown passport: say nothing
              const fill = (suffix, value) => {
                const el = root.querySelector(`#p${i}_${suffix}`);
                /* Only fill blanks — never overwrite something the traveller
                   has already typed on this screen. */
                if (el && value != null && value !== '' && !el.value) el.value = value;
              };
              fill('first', found.first_name); fill('middle', found.middle_name); fill('last', found.last_name);
              fill('gender', found.gender); fill('title', found.title);
              fill('dob', found.date_of_birth); fill('nat', found.nationality);
              fill('ppexp', found.passport_expiry); fill('ppiss', found.issuing_country);
              fill('ffair', found.frequent_flyer_airline); fill('ff', found.frequent_flyer_number);
              if (note) {
                note.textContent = 'Passenger details found — check them and edit if anything has changed.';
                note.className = (o.reference ? 'bkf-note' : 'bk-disclose-note') + ' is-ok';
              }
            } catch { /* a lookup failure must never block the booking */ }
          });
        });

        /* --- passport scan: upload a photo, fill blanks from what it read --
           Same "only fill blanks" rule as the lookup above, and the same
           tolerance for failure: a bad scan reports itself and leaves the
           form exactly as usable as it was before the upload. */
        root.querySelectorAll('[data-scan-input]').forEach(input => {
          const i = Number(input.dataset.scanInput);

          input.addEventListener('change', async () => {
            const file = input.files && input.files[0];
            if (!file) return;
            readInto(ctx, root);
            if (!Array.isArray(ctx.paxScan)) ctx.paxScan = [];
            ctx.paxScan[i] = { status: 'busy' };
            BookingFlow.repaint();

            try {
              const result = await BookingApi.extractPassport(file);
              const fields = (result && result.fields) || {};
              const fill = (suffix, key) => {
                const el = root.querySelector(`#p${i}_${suffix}`);
                const value = fields[key] && fields[key].value;
                if (el && value && !el.value) el.value = value;
              };
              fill('first', 'first_name'); fill('last', 'last_name');
              fill('gender', 'gender'); fill('title', 'title');
              fill('dob', 'date_of_birth'); fill('nat', 'nationality');
              fill('ppno', 'passport_number'); fill('ppexp', 'passport_expiry');
              fill('ppiss', 'issuing_country');
              readInto(ctx, root);
              ctx.paxScan[i] = { status: 'done' };
            } catch (err) {
              const message = (typeof BookingApi.errorText === 'function')
                ? BookingApi.errorText(err, 'We could not read that passport. Please enter the details by hand.')
                : 'We could not read that passport. Please enter the details by hand.';
              ctx.paxScan[i] = { status: 'error', message };
            }
            BookingFlow.repaint();
          });
        });

        root.querySelectorAll('[data-scan-edit]').forEach(btn => {
          btn.addEventListener('click', () => {
            const i = Number(btn.dataset.scanEdit);
            readInto(ctx, root);
            if (Array.isArray(ctx.paxScan)) ctx.paxScan[i] = { status: 'idle' };
            BookingFlow.repaint();
          });
        });

        /* --- add / remove travellers --- */
        const add = kind => {
          readInto(ctx, root);                 // keep what is on screen
          ctx.paxKinds.push(kind);
          ctx.paxOpen.push(true);              // open the one just added — it's empty
          ctx.paxCount = ctx.paxKinds.length;
          BookingFlow.repaint();
        };
        const btnAdult = root.querySelector('#bkAddAdult');
        const btnChild = root.querySelector('#bkAddChild');
        const btnInfant = root.querySelector('#bkAddInfant');
        if (btnAdult) btnAdult.addEventListener('click', () => add('Adult'));
        if (btnChild) btnChild.addEventListener('click', () => add('Child'));
        if (btnInfant) btnInfant.addEventListener('click', () => add('Infant'));

        root.querySelectorAll('[data-remove]').forEach(btn => {
          btn.addEventListener('click', () => {
            readInto(ctx, root);
            const i = Number(btn.dataset.remove);
            ctx.paxKinds.splice(i, 1);
            (ctx.passengers || []).splice(i, 1);
            if (Array.isArray(ctx.paxOpen)) ctx.paxOpen.splice(i, 1);
            if (Array.isArray(ctx.paxScan)) ctx.paxScan.splice(i, 1);
            /* A seat belonged to the traveller who just left, not to the
               position, so drop it rather than shifting it onto someone else. */
            if (Array.isArray(ctx.seats)) ctx.seats.splice(i, 1);
            ctx.paxCount = ctx.paxKinds.length;
            BookingFlow.repaint();
          });
        });

        const save = root.querySelector('#bkSaveTravellers');
        if (save) save.addEventListener('change', () => { ctx.saveTravellers = save.checked; });

        /* --- "Choose a saved traveller" ------------------------------------
           Fills ONE passenger's fields from the signed-in customer's own saved
           list (loaded by checkSavedTravellers). It only ever writes into this
           passenger's `p{i}_` fields, never another's, and never the booking
           contact's email/mobile. Passport fields are written only when the
           international block is actually on the card. It reads the draft back
           in with readInto() but does not repaint, submit or save anything —
           selecting a traveller is a convenience, not a confirmation. */
        /* Bound on each passenger's picker SLOT, not on the <select>: the slot's
           contents are rewritten in place when the list arrives, the slot is not. */
        root.querySelectorAll('[data-saved-slot]').forEach(slot => {
          slot.addEventListener('change', ev => {
            const sel = ev.target && ev.target.closest ? ev.target.closest('[data-saved-pick]') : null;
            if (!sel) return;
            const i = Number(sel.dataset.savedPick);
            const id = sel.value;
            sel.value = '';                       // let the same person be re-picked
            /* A list belonging to a previous credential is dropped here, not used. */
            if (!id || !syncSavedTravellersOwner() || !Array.isArray(_savedTravellers)) return;
            const t = _savedTravellers.find(
              x => String(x.customer_traveller_id) === String(id));
            if (!t) return;
            const plan = bkfSavedFillPlan(t, needsPassport(ctx));
            bkfApplySavedPlan(root, i, plan);
            readInto(ctx, root);                  // keep the draft, do not submit
          });
        });

        /* --- the lead's booking contact: remember what the traveller edits, then
           offer the account profile for whatever is still empty. A profile can
           never replace a value the traveller typed (or cleared) themselves. */
        ctx.leadTouched = ctx.leadTouched || {};
        [['email', 'p0_email'], ['mobile', 'p0_mobile'], ['ccode', 'p0_ccode']].forEach(([key, id]) => {
          const el = root.querySelector('#' + id);
          if (el) ['input', 'change'].forEach(ev => el.addEventListener(ev, () => { ctx.leadTouched[key] = true; }));
        });
        checkProfile(ctx);
      },

      validate(ctx) {
        const root = document.getElementById('bkMain');
        const n = ctx.paxKinds.length;
        const intl = needsPassport(ctx);
        const travelDate = ctx.item && ctx.item.date ? new Date(ctx.item.date) : null;

        const flag = (id, message) => {
          root.querySelectorAll('.is-invalid').forEach(e => e.classList.remove('is-invalid'));
          const el = root.querySelector('#' + id);
          if (el) {
            el.classList.add('is-invalid');
            /* Open the traveller card itself first — a field inside a
               collapsed card cannot be focused at all — then the disclosure
               panel inside it, or the traveller is told to fix something
               they cannot see. */
            const card = el.closest('.bk-pax');
            const body = card && card.querySelector('.bk-pax-body');
            if (body && body.hidden) {
              body.hidden = false;
              card.classList.add('is-open');
              const toggle = card.querySelector('.bk-pax-toggle');
              if (toggle) toggle.setAttribute('aria-expanded', 'true');
              const i = card.dataset.pax;
              if (i != null && ctx.paxOpen) ctx.paxOpen[i] = true;
            }
            const panel = el.closest('.bk-disclose-panel');
            if (panel && panel.hidden) {
              const wrap = panel.closest('.bk-disclose');
              wrap.classList.add('is-open');
              panel.hidden = false;
              wrap.querySelector('.bk-disclose-btn').setAttribute('aria-expanded', 'true');
              wrap.querySelector('.bk-disclose-sign').innerHTML = '&minus;';
            }
            el.focus({ preventScroll: false });
          }
          return message;
        };

        for (let i = 0; i < n; i++) {
          const p = `p${i}_`;
          const who = o.reference
            ? `${(ctx.paxKinds || [])[i] || 'Adult'} ${bkfKindNo(ctx, i)}`
            : `${o.noun} ${i + 1}`;

          if (!val(root, p + 'first')) return flag(p + 'first', `${who}: first name is required.`);
          if (!val(root, p + 'last')) return flag(p + 'last', `${who}: last name is required.`);
          if (!val(root, p + 'gender')) return flag(p + 'gender', `${who}: gender is required.`);

          /* The reference's form marks Date of Birth, Nationality, Email ID and
             Mobile Number with an asterisk. A required marker that is not
             enforced is a lie, so on that layout they are enforced; the other
             four products keep the looser rule they had. */
          if (o.reference) {
            if (!val(root, p + 'dob')) return flag(p + 'dob', `${who}: date of birth is required.`);
            if (!val(root, p + 'nat')) return flag(p + 'nat', `${who}: nationality is required.`);
          }

          /* A contact value that IS given has to be usable — a typo'd email is
             worse than a blank one, because the ticket goes to it. */
          if (i === 0) {
            const email = val(root, p + 'email');
            if (o.reference && !email) return flag(p + 'email', 'An email address is required — your ticket is sent to it.');
            if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
              return flag(p + 'email', 'Enter a valid email address, or leave it blank.');
            }
            const mob = val(root, p + 'mobile').replace(/[\s-]/g, '');
            if (o.reference && !mob) return flag(p + 'mobile', 'A mobile number is required for booking updates.');
            if (mob && !/^\d{8,15}$/.test(mob)) {
              return flag(p + 'mobile', 'Enter a valid mobile number, or leave it blank.');
            }
          }

          if (!intl) continue;

          const ppno = val(root, p + 'ppno');
          const ppexp = val(root, p + 'ppexp');
          if (!ppno) {
            return flag(p + 'ppno', `${who}: passport number is required for international travel.`);
          }
          if (!ppexp) {
            return flag(p + 'ppexp', `${who}: passport expiry is required for international travel.`);
          }
          /* Six months FROM THE TRAVEL DATE, which is the rule border control
             actually applies — not six months from today, which would pass a
             passport that expires mid-trip on a booking made far enough ahead. */
          if (travelDate && !isNaN(travelDate)) {
            const sixMonthsOn = new Date(travelDate);
            sixMonthsOn.setMonth(sixMonthsOn.getMonth() + 6);
            if (new Date(ppexp) < sixMonthsOn) {
              return flag(p + 'ppexp',
                `${who}: passport must be valid for at least 6 months from the travel date.`);
            }
          }
        }

        readInto(ctx, root);
        return true;
      },
    };
  }

  /** Read every traveller card off the screen into the draft.
   *  Called before a repaint and again on validate, so nothing typed is lost
   *  when a traveller is added, removed, or the step is revisited via Back. */
  function readInto(ctx, root) {
    root = root || document.getElementById('bkMain');
    if (!root) return;
    const n = (ctx.paxKinds || []).length || Math.max(1, ctx.paxCount || 1);
    ctx.passengers = Array.from({ length: n }, (_, i) => {
      const p = `p${i}_`;
      const prev = (ctx.passengers && ctx.passengers[i]) || {};
      const pick = (suffix, fallback) => {
        const el = root.querySelector(`#${p}${suffix}`);
        return el ? el.value.trim() : (fallback || '');
      };
      return {
        title: pick('title', prev.title),
        first: pick('first', prev.first),
        middle: pick('middle', prev.middle),
        last: pick('last', prev.last),
        gender: pick('gender', prev.gender),
        dob: pick('dob', prev.dob),
        nationality: pick('nat', prev.nationality),
        passportNumber: pick('ppno', prev.passportNumber),
        passportExpiry: pick('ppexp', prev.passportExpiry),
        issuingCountry: pick('ppiss', prev.issuingCountry),
        frequentFlyerAirline: pick('ffair', prev.frequentFlyerAirline),
        frequentFlyer: pick('ff', prev.frequentFlyer),
        /* Live-supplier (TBO) extras — only rendered for a supplier offer, so
           a demo flight leaves these empty and the payload carries nulls. */
        pan: pick('pan', prev.pan),
        passportIssueDate: pick('ppiss_date', prev.passportIssueDate),
        addressLine1: pick('addr1', prev.addressLine1),
        city: pick('city', prev.city),
        addrCountryCode: pick('addrcc', prev.addrCountryCode),
        countryCode: i === 0 ? pick('ccode', prev.countryCode) : null,
        mobile: i === 0 ? pick('mobile', prev.mobile) : null,
        email: i === 0 ? pick('email', prev.email) : null,
        // Product D: the optional per-passenger special-fare category ('' = Regular).
        specialFareCategory: pick('sfcat', prev.specialFareCategory),
        kind: (ctx.paxKinds && ctx.paxKinds[i]) || 'Adult',
      };
    });
    const save = root.querySelector('#bkSaveTravellers');
    if (save) ctx.saveTravellers = save.checked;
    readGstInto(ctx, root);
  }

  /** Capture the optional GST business-invoice block into ``ctx.gst``.
   *  Flights-only; the block is absent on the other products, so this no-ops
   *  there. ``ctx.gst`` is null unless the toggle is on AND a GSTIN was typed,
   *  so a booking never carries an empty GST object. The server validates the
   *  GSTIN and company name; this only gathers what was entered. */
  function readGstInto(ctx, root) {
    const toggle = root.querySelector('#bkGstToggle');
    if (!toggle) return;                 // not a GST-bearing step (non-flight)
    const val = id => {
      const el = root.querySelector(id);
      return el ? el.value.trim() : '';
    };
    const number = val('#bkGstNumber');
    if (!toggle.checked || !number) { ctx.gst = null; return; }
    ctx.gst = {
      gst_number: number.toUpperCase(),
      company_name: val('#bkGstCompany'),
      company_address: val('#bkGstAddress') || null,
      company_email: val('#bkGstEmail') || null,
      company_contact: val('#bkGstContact') || null,
    };
  }

  /* =====================================================================
     SHARED STEP — add-ons
     ===================================================================== */
  function addonsStep(productType) {
    /* Headings in the order the step reads. The server groups the catalogue
       (baggage / meal / service) and each row carries its group, so this does
       not need a second opinion about what a thing is. */
    const GROUPS = [
      { key: 'baggage', title: 'Additional baggage' },
      { key: 'meal', title: 'Meals' },
      { key: 'service', title: 'Other services' },
    ];

    return {
      id: 'addons',
      label: 'Add-ons',
      async load(ctx) { ctx.addonCatalogue = await BookingData.addons(productType, ctx.item); },
      render(ctx) {
        /* Flights wear the supplied reference; the other four products keep
           the tile grid this step has always had. */
        if (productType === 'flight') return bkfAddonsHtml(ctx);
        const chosen = new Set(ctx.addons.map(a => a.id));
        const cat = ctx.addonCatalogue || [];

        const card = a => `
          <label class="bk-addon ${chosen.has(a.id) ? 'is-on' : ''}" data-addon="${esc(a.id)}">
            <input type="checkbox" data-addon-cb="${esc(a.id)}" ${chosen.has(a.id) ? 'checked' : ''}>
            <span class="bk-addon-icon">${icon(a.icon)}</span>
            <span class="bk-addon-body">
              <b>${esc(a.name)}</b>
              <span>${a.note ? esc(a.note) : (a.per === 'passenger' ? 'Per traveller' : 'Per booking')}</span>
            </span>
            <span class="bk-addon-price">${a.price ? esc(money(a.price)) : 'Free'}</span>
          </label>`;

        /* WHAT THE FARE ALREADY BUYS, BEFORE WHAT IT DOES NOT. A traveller
           being sold extra baggage should first be able to see the allowance
           they already have — otherwise "add 10 kg" is a number with nothing
           to add to. Values come from the API (included_baggage); nothing here
           hardcodes an allowance. */
        const included = (cat.included || []).map(b => `
          <div class="bk-included">
            <span class="bk-addon-icon">${icon('transfers')}</span>
            <span class="bk-addon-body">
              <b>${esc(b.name)}${b.allowance ? ` · ${esc(b.allowance)}` : ''}</b>
              <span>${esc(b.description || '')}</span>
            </span>
            <span class="bk-included-tag">Included</span>
          </div>`).join('');

        /* Grouped where the catalogue says which group a row is in (flights,
           from the server). The other products still return a flat list with
           no group, and fall back to one ungrouped block. */
        const grouped = cat.some(a => a.group);
        const body = grouped
          ? GROUPS.map(g => {
              const rows = cat.filter(a => a.group === g.key);
              if (!rows.length) return '';
              return `<section class="bk-addon-group">
                  <h3 class="bk-addon-group-title">${esc(g.title)}</h3>
                  <div class="bk-addons">${rows.map(card).join('')}</div>
                </section>`;
            }).join('')
          : `<div class="bk-addons">${cat.map(card).join('')}</div>`;

        return `<div class="bk-step">
            <h2 class="bk-step-title">Anything else?</h2>
            <p class="bk-step-sub">Every extra can be removed later — nothing here is final.</p>
            ${included ? `<section class="bk-addon-group">
              <h3 class="bk-addon-group-title">Baggage included in your fare</h3>
              <div class="bk-includes">${included}</div>
            </section>` : ''}
            ${body}
          </div>`;
      },
      mount(root, ctx) {
        if (productType === 'flight') return bkfMountAddons(root, ctx);
        root.querySelectorAll('[data-addon-cb]').forEach(cb => {
          cb.addEventListener('change', () => {
            const id = cb.dataset.addonCb;
            const item = ctx.addonCatalogue.find(a => a.id === id);
            ctx.addons = cb.checked
              ? [...ctx.addons.filter(a => a.id !== id), item]
              : ctx.addons.filter(a => a.id !== id);
            cb.closest('.bk-addon').classList.toggle('is-on', cb.checked);
            /* The rail is the whole point of this step — it has to move as
               boxes are ticked, not only when the step changes. */
            BookingFlow.refreshPrice();
          });
        });
      },
    };
  }

  /* =====================================================================
     REVIEW — the flight Review screen
     ---------------------------------------------------------------------
     Built to the supplied reference: itinerary strip, then one card per thing
     the traveller can still change, a grouped Fare Summary in the sticky rail
     and a wide action bar pinned to the bottom.

     EVERY FIGURE COMES FROM ctx.pricing / ctx.quote — the server's answer.
     Nothing on this screen adds anything up.

     SEGMENTS. The screen renders a LIST of legs and is correct for any length,
     but the booking flow carries exactly one flight (`ctx.item`), and
     `customer_bookings` stores one flight per row — singular `flight_number`,
     `origin_code`, `destination_code`, with no segments table. So a real
     booking is one segment today. `ctx.segments` is read first, so the day the
     flow carries several this screen renders them without further change.
     ===================================================================== */

  function rvSegments(ctx) {
    if (Array.isArray(ctx.segments) && ctx.segments.length) return ctx.segments;
    const it = ctx.item || {};
    if (!it.origin) return [];
    return [{
      origin: it.origin, destination: it.destination,
      date: ctx.travelDate || it.date, departure: it.departure, arrival: it.arrival,
      airline: it.airline, airlineCode: it.airlineCode, flightNumber: it.flightNumber,
      stops: it.stops, durationLabel: it.durationLabel, fare: it.price,
    }];
  }

  const rvTripLabel = n => (n > 2 ? 'Multi City Trip' : n === 2 ? 'Round Trip' : 'One Way Trip');

  const rvStops = s => (s ? `${s} stop${s > 1 ? 's' : ''}` : 'Non Stop');

  /* Window / Aisle / Middle from the column letter, when the seat map did not
     already say. A 3-3 cabin is the assumption the seat step also makes. */
  function rvSeatType(seat) {
    if (!seat) return '';
    /* The seat map returns 'window' / 'aisle' / 'middle' in lower case. */
    if (seat.type) return seat.type.charAt(0).toUpperCase() + seat.type.slice(1);
    const col = String(seat.id || '').slice(-1).toUpperCase();
    if ('AF'.includes(col)) return 'Window';
    if ('CD'.includes(col)) return 'Aisle';
    if ('BE'.includes(col)) return 'Middle';
    return '';
  }

  /* =====================================================================
     SHARED STEP — summary
     ===================================================================== */
  function summaryStep(describe) {
    /* Every figure on this screen comes from ctx.pricing, which is the last
       answer the server gave. Nothing here adds anything up. */
    return {
      id: 'summary',
      label: 'Review',
      nextLabel: 'Continue to Payment',
      render(ctx) {
        const kinds = ctx.paxKinds || [];
        const editable = typeof BookingFlow !== 'undefined' && BookingFlow.goTo;
        const edit = (stepId, label) => editable
          ? `<button type="button" class="bk-edit" data-edit="${esc(stepId)}">Edit ${esc(label)}</button>`
          : '';

        /* Flights get the reference Review screen. The other four products keep
           the original panel layout below — none of them has segments, seats or
           a per-leg fare, which is most of what the reference screen is for. */
        if (ctx.kind === 'flight') return bkfReviewHtml(ctx);

        /* An add-on priced per traveller is bought for the whole party, so it
           is listed under each of them; one priced per booking is listed once,
           below. This mirrors how the server charges them (`per`), rather than
           showing a meal on the booking and leaving who eats it unstated. */
        const addonsFor = i => (ctx.addons || []).filter(
          a => a.passengerIndex === i || (a.passengerIndex == null && a.per === 'passenger'));
        const bookingAddons = (ctx.addons || []).filter(
          a => a.passengerIndex == null && a.per !== 'passenger');

        const travellers = (ctx.passengers || []).map((p, i) => {
          const mine = addonsFor(i);
          /* Seats get their own dedicated panel below (flights only), so this
             card stays about who the traveller is, not where they sit. */
          const rows = [
            ...mine.map(a => [a.group === 'meal' ? 'Meal' : a.group === 'baggage' ? 'Baggage' : 'Service',
                              `${esc(a.name)} — ${a.price ? esc(money(a.price)) : 'Free'}`]),
          ];
          /* Passport status, not passport contents: the number is on file and
             does not need reprinting on a review screen. */
          if (p.passportNumber) {
            rows.push(['Passport', `On file${p.passportExpiry ? ` · expires ${esc(fmtDate(p.passportExpiry))}` : ''}`]);
          } else if (ctx.item && typeof BookingApi !== 'undefined' && BookingApi.isInternational(ctx.item)) {
            rows.push(['Passport', 'Not provided']);
          }

          return `<article class="bk-review-pax">
              <header>
                <div>
                  <b>Traveller ${i + 1}</b>
                  <span>${esc([p.title, p.first, p.last].filter(Boolean).join(' '))}</span>
                </div>
                <span class="bk-tag">${esc(kinds[i] || p.kind || 'Adult')}</span>
              </header>
              <dl class="bk-review-dl">
                ${rows.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${v}</dd></div>`).join('')}
              </dl>
            </article>`;
        }).join('');

        const addonList = bookingAddons.length
          ? bookingAddons.map(a => `
              <li><span>${esc(a.name)}</span>
                  <span>${a.price ? esc(money(a.price)) : 'Free'}</span></li>`).join('')
          : '<li class="is-muted">None selected</li>';

        const lines = (ctx.pricing.lines || []).map(l =>
          `<div class="bk-price-line"><span>${esc(l.label)}</span><span>${l.free ? 'Included' : esc(money(l.amount))}</span></div>`).join('');

        return `<div class="bk-step">
            <h2 class="bk-step-title">Check everything over</h2>
            <p class="bk-step-sub">Nothing is charged until you confirm on the next step.</p>

            <section class="bk-panel">
              <div class="bk-panel-head"><h3>${ctx.kind === 'flight' ? 'Flight' : 'Journey details'}</h3></div>
              ${describe(ctx)}
            </section>

            <section class="bk-panel">
              <div class="bk-panel-head">
                <h3>${esc(ctx.passengers.length)} ${ctx.passengers.length === 1 ? 'traveller' : 'travellers'}</h3>
                ${edit('travellers', 'travellers')}
              </div>
              <div class="bk-review-paxlist">${travellers}</div>
            </section>

            ${ctx.kind === 'flight' ? `
            <section class="bk-panel">
              <div class="bk-panel-head"><h3>Seats</h3>${edit('seats', 'seats')}</div>
              <div class="bk-review-seats">
                ${(ctx.passengers || []).map((p, i) => {
                  const seat = ctx.seats && ctx.seats[i];
                  return `<div class="bk-review-seat">
                      <span>Traveller ${i + 1}</span>
                      ${seat
                        ? `<b>${esc(seat.id)}</b><span>${seat.price ? esc(money(seat.price)) : 'No extra charge'}</span>`
                        : '<span class="is-muted">Assigned at check-in</span>'}
                    </div>`;
                }).join('')}
              </div>
            </section>` : ''}

            <section class="bk-panel">
              <div class="bk-panel-head"><h3>Add-ons</h3>${edit('addons', 'add-ons')}</div>
              <ul class="bk-list">${addonList}</ul>
            </section>

            <section class="bk-panel">
              <div class="bk-panel-head"><h3>Fare summary</h3></div>
              ${lines}
              <div class="bk-price-total"><span>Total amount</span><span>${esc(money(ctx.pricing.total))}</span></div>
            </section>
          </div>`;
      },
      /* The flight rail and action bar are the flow's now (booking-flows.js),
         because the reference uses the same two on every step. Returning null
         here lets every product fall through to whatever owns them. */
      ctaNote: "You won't be charged yet",
      mount(root, ctx) {
        root.querySelectorAll('[data-edit]').forEach(btn => {
          btn.addEventListener('click', () => BookingFlow.goTo(btn.dataset.edit));
        });
        bkfWireFolds(root, ctx);
      },
    };
  }

  /* =====================================================================
     THE FLIGHT SCREENS, BUILT TO THE SUPPLIED REFERENCE
     ---------------------------------------------------------------------
     Traveller Details, Seats, Add-ons and Review share one shell: an
     itinerary card under the stepper, one white card in the main column, the
     same Fare Summary rail, and the same wide action bar. Only the card body
     changes per step, which is why these helpers live together.

     NOTHING HERE IS SPECIFIC TO THE SAMPLE DATA IN THE REFERENCE. Every
     figure, name, airline, seat and price is read off ctx / the server's
     quote; the reference supplies layout, not content.

     ICONS. JPIcon's family is the six product marks plus a handful of UI
     glyphs — it has no seat, suitcase, passport or headset — so the marks the
     reference puts on these screens are drawn here as plain inline SVG. They
     are decorative and inherit currentColor.
     ===================================================================== */

  /* THE FLIGHT FLOW'S PRIVATE ICON SET IS GONE. Twenty-two marks lived here as
     raw path data behind a local svg() helper, drawn at stroke 1.7 while the
     header above them drew at 1.8, the search card at 2 and the footer at 2 --
     four icon systems on one screen. This table is all that is left of it: the
     names every call site in this file already uses, pointed at the jp-icons
     drawing that means the same thing. Call sites did not change. */
  const ICON_NAME = {
    edit: 'pencil',        user: 'userRound',     users: 'usersRound',
    child: 'userRound',    infant: 'baby',        seat: 'armchair',
    bag: 'luggage',        meal: 'utensils',      shield: 'shieldCheck',
    shieldCheck: 'shieldCheck', phone: 'phone',   mail: 'mail',
    info: 'info',          warn: 'triangleAlert', chevDown: 'chevronDown',
    arrowRight: 'arrowRight', plane: 'plane',     refresh: 'rotateCcw',
    support: 'headset',    tag: 'tag',            upload: 'upload',
    check: 'check',
  };

  /** One decorative inline glyph. Unknown names render nothing rather than a
   *  broken box, matching JPIcon.html's contract. */
  function svg(name, cls) {
    const n = ICON_NAME[name];
    if (!n || typeof JPIcon === 'undefined') return '';
    return JPIcon.html(n, { className: cls || '' });
  }

  /* The reference prints "04 Jul, 2026" — no weekday. fmtDate() above is the
     flow's long form and is still what every other product uses. */
  function bkfDate(iso) {
    if (!iso) return '';
    const d = new Date(String(iso).length > 10 ? iso : iso + 'T00:00:00');
    if (isNaN(d)) return String(iso);
    const m = d.toLocaleDateString('en-IN', { month: 'short' });
    return `${String(d.getDate()).padStart(2, '0')} ${m}, ${d.getFullYear()}`;
  }

  const bkfInitials = p =>
    [p && p.first, p && p.last].filter(Boolean).map(s => s[0]).join('').toUpperCase() || '—';

  const bkfName = p => [p && p.title, p && p.first, p && p.middle, p && p.last]
    .filter(Boolean).join(' ').trim();

  /** How many travellers of each kind, and this one's number within its kind —
   *  the reference labels cards "Adult 1", "Child 1", not "Traveller 3". */
  function bkfKindNo(ctx, i) {
    const kinds = ctx.paxKinds || [];
    const mine = String(kinds[i] || 'Adult');
    let n = 0;
    for (let k = 0; k <= i; k++) if (String(kinds[k] || 'Adult') === mine) n++;
    return n;
  }

  /* ---- the itinerary card, above every flight step -------------------- */
  function itineraryHtml(ctx, step) {
    const segs = rvSegments(ctx);
    if (!segs.length) return '';
    const review = !!(step && step.id === 'summary');
    const n = segs.length;
    const flights = `${n} ${n === 1 ? 'Flight' : 'Flights'}`;
    const paxCount = Math.max(1, (ctx.paxKinds || []).length || ctx.paxCount || 1);
    const cabin = (typeof BookingData !== 'undefined'
      && (BookingData.CABIN_CLASSES.find(c => c.id === (ctx.cabin || 'economy')) || {}).label) || 'Economy';
    const party = (ctx.paxKinds || []).length
      ? ['Adult', 'Child', 'Infant']
          .map(k => {
            const c = ctx.paxKinds.filter(x => String(x || 'Adult') === k).length;
            return c ? `${c} ${k}${c > 1 ? (k === 'Child' ? 'ren' : 's') : ''}` : '';
          }).filter(Boolean).join(', ')
      : `${paxCount} Adult${paxCount > 1 ? 's' : ''}`;

    /* THE LEG, DRAWN AS THE JOURNEY IT IS.
       This used to be three stacked lines — "HYD → VGA", then the date and
       times run together, then the airline — which is the same facts with no
       shape: every one of them the same size, in the same grey, reading left
       to right in one column. The traveller is checking ONE thing here, that
       this is the flight they picked, and the two ends of the trip are what
       they check it by.

       So the two ends are the structure: time over code over city at each
       end, and the path between them carrying what happens in between (the
       duration, the stops). The carrier, its number and the date sit above as
       a header, because they identify the leg rather than describe it.

       THE PATH IS DECORATION AROUND REAL TEXT, not an image of it. Only the
       rule and the glyph are aria-hidden; the duration and "Non Stop" are
       read out in place, between the two ends, which is the order they are
       meant to be understood in. */
    const end = (place, time, cls) => `
      <div class="bkf-leg-end ${cls}">
        <b class="bkf-leg-time">${esc(time || '--:--')}</b>
        <span class="bkf-leg-code">${esc(place.code || '')}</span>
        <span class="bkf-leg-city">${esc(place.city || '')}</span>
      </div>`;

    const cells = segs.map((s, i) => `
      <div class="bkf-seg">
        <div class="bkf-seg-head">
          ${n > 1 ? `<i class="bkf-n">${i + 1}</i>` : ''}
          ${bkfLogo(s)}
          <span class="bkf-seg-carrier">
            <b>${esc(s.airline || '')}</b>
            <span>${esc(s.flightNumber || '')}</span>
          </span>
          <span class="bkf-seg-date">${esc(bkfDate(s.date))}</span>
        </div>
        <div class="bkf-seg-leg">
          ${end(s.origin || {}, s.departure, 'is-from')}
          <div class="bkf-leg-path">
            <span class="bkf-leg-dur">${esc(s.durationLabel || '')}</span>
            <span class="bkf-leg-line" aria-hidden="true">${svg('plane')}</span>
            <span class="bkf-leg-stops${s.stops ? '' : ' is-direct'}">${esc(rvStops(s.stops))}</span>
          </div>
          ${end(s.destination || {}, s.arrival, 'is-to')}
        </div>
      </div>`).join('<div class="bkf-seg-link">' + svg('plane') + '</div>');

    return `
      <section class="bkf-itin ${review ? 'is-review' : ''}" aria-label="Your itinerary">
        <div class="bkf-itin-head">
          <div class="bkf-itin-titles">
            <h2 class="bkf-itin-title">${esc(rvTripLabel(n))}</h2>
            <span class="bkf-chip">${review ? `(${flights})` : flights}</span>
            ${review ? `<span class="bkf-itin-meta">${esc(party)}<i>&middot;</i>${esc(cabin)}</span>` : ''}
          </div>
          <button type="button" class="bkf-obtn" data-bk-exit="1">
            ${svg('edit')}<span>${review ? 'Edit Search' : 'Modify Flights'}</span>
          </button>
        </div>
        <div class="bkf-itin-segs">${cells}</div>
      </section>`;
  }

  function bkfLogo(seg) {
    const code = seg.airlineCode
      || (typeof TravelData !== 'undefined' && TravelData.airlineCode ? TravelData.airlineCode(seg.flightNumber) : '');
    const files = (typeof AIRLINE_LOGO_FILES !== 'undefined') ? AIRLINE_LOGO_FILES : null;
    if (files && code && files[code]) {
      const dir = (typeof AIRLINE_LOGO_DIR === 'string') ? AIRLINE_LOGO_DIR : 'assets/images/airlines/';
      return `<span class="bkf-logo"><img src="${esc(dir + files[code])}" alt=""
        width="26" height="26" decoding="async" loading="lazy"></span>`;
    }
    return `<span class="bkf-logo"><span class="bkf-logo-fb">${esc(code || '✈')}</span></span>`;
  }

  /* ---- the Fare Summary rail, identical on every flight step ---------- */
  /* THE SERVER'S OWN BREAKDOWN, GROUPED. Nothing here adds anything up: the
     lines, their labels and the total are whatever the last quote returned
     (customer_pricing_service.py). The grouping is presentational. */
  function bkfFareHtml(ctx, h, step) {
    /* The reference draws no coupon entry box on Traveller Details, Seats or
       Add-ons — only the applied state, on Review. So the control lives on
       Review, and the three steps before it look exactly as supplied. */
    const onReview = !!(step && step.id === 'summary');
    const segs = rvSegments(ctx);
    const p = ctx.pricing || { lines: [], total: 0 };
    const lines = p.lines || [];

    const isSeat = l => /seat/i.test(l.label || '');
    const isDiscount = l => Number(l.amount) < 0 || /discount/i.test(l.label || '');
    const isAddon = l => !isSeat(l) && !isDiscount(l)
      && /baggage|meal|priorit|service|add-?on/i.test(l.label || '');

    const seatLines = lines.filter(isSeat);
    const discountLines = lines.filter(isDiscount);
    const addonLines = lines.filter(isAddon);
    const mainLines = lines.filter(l => !isSeat(l) && !isDiscount(l) && !isAddon(l));
    const addonSum = addonLines.reduce((t, l) => t + Number(l.amount || 0), 0);

    const money2 = n => money(Math.abs(Number(n || 0)));
    const rule = '<div class="bkf-rule"></div>';

    const segRows = segs.length > 1 ? segs.map((s, i) => `
      <div class="bkf-fare-seg">
        <span><i class="bkf-n">${i + 1}</i>${esc(s.origin.code)}
          <span class="bkf-arrow" aria-hidden="true">&#8594;</span> ${esc(s.destination.code)}</span>
        <span>${s.fare ? esc(money(s.fare)) : ''}</span>
      </div>`).join('') : '';

    const seatBlock = seatLines.length ? `
      <div class="bkf-fare-trip">Seat(s)</div>
      ${seatLines.map(l => `
        <div class="bk-price-line"><span>${esc(bkfSeatScope(ctx))}</span>
          <span>${esc(money(l.amount))}</span></div>`).join('')}
      ${rule}` : '';

    const addonBlock = addonLines.length ? `
      ${rule}
      <div class="bkf-fare-group">
        <div class="bkf-fare-group-head"><span>Add-ons</span>
          <span class="bkf-amt">${esc(money(addonSum))}</span></div>
        ${addonLines.map(l => `
          <div class="bk-price-line is-sub"><span>${esc(l.label)}</span>
            <span>${l.free ? 'Included' : esc(money(l.amount))}</span></div>`).join('')}
      </div>` : '';

    /* The applied coupon: its value is the server's Discount line, the pill
       and Remove are the control. #bkCouponRemove is what mountSide() wires,
       so applying and removing stay one implementation. */
    const discountBlock = discountLines.length ? `
      ${rule}
      ${discountLines.map(l => `
        <div class="bk-price-line is-discount"><span>Discount</span>
          <span>&minus; ${esc(money2(l.amount))}</span></div>`).join('')}
      ${ctx.couponCode ? `
        <div class="bkf-coupon-row">
          <span class="bkf-coupon-tag">${esc(ctx.couponCode)} Applied</span>
          <button type="button" class="bkf-edit" id="bkCouponRemove">Remove</button>
        </div>` : ''}` : '';

    return `
      <div class="bk-price bkf-fare">
        <div class="bkf-fare-head">
          <h3 class="bkf-fare-title">Fare Summary</h3>
        </div>
        <div class="bkf-fare-body">
          ${segs.length ? `<div class="bkf-fare-trip">${esc(rvTripLabel(segs.length))}
            <span style="font-weight:500">(${segs.length} ${segs.length === 1 ? 'Flight' : 'Flights'})</span></div>` : ''}
          ${segRows}
          ${segRows ? rule : ''}
          ${seatBlock}
          ${mainLines.map(l => `
            <div class="bk-price-line"><span>${esc(l.label)}</span>
              <span>${l.free ? 'Included' : esc(money(l.amount))}</span></div>`).join('')
            || '<p class="bk-price-empty">Choose an option to see the fare.</p>'}
          ${addonBlock}
          ${discountBlock}
          <div class="bk-price-total"><span>Total Amount</span><span>${esc(money(p.total))}</span></div>
          <p class="bkf-incl">Inclusive of all taxes</p>
          ${(ctx.couponCode || !onReview) ? '' : h.couponHtml()}
          ${p.note ? `<p class="bk-price-note ${p.noteIsError ? 'is-error' : ''}"
              ${p.noteIsError ? 'role="alert"' : ''}>${esc(p.note)}</p>` : ''}
        </div>
      </div>
      ${bkfCancelHtml(ctx)}
      <ul class="bkf-benefits">
        <li>${svg('shieldCheck')}<div><b>Secure Booking</b><span>Your data is 100% protected</span></div></li>
        <li>${svg('support')}<div><b>24/7 Customer Support</b><span>We're here to help you anytime</span></div></li>
      </ul>`;
  }

  function bkfSeatScope(ctx) {
    const n = (ctx.seats || []).filter(Boolean).length || 1;
    return `${n} Traveller${n > 1 ? 's' : ''}`;
  }

  /* ---- the wide action bar, identical on every flight step ------------ */
  function bkfFootHtml(ctx) {
    const segs = rvSegments(ctx);
    const p = ctx.pricing || { total: 0 };
    const legs = segs.map((s, i) => `
      <div class="bkf-foot-leg">
        ${segs.length > 1 ? `<i class="bkf-n">${i + 1}</i>` : ''}
        <div><b>${esc(s.origin.code)} <span aria-hidden="true">&#8594;</span> ${esc(s.destination.code)}</b>
          <span>${esc(bkfDate(s.date))}</span></div>
      </div>`).join('');
    return `
      <div class="bkf-foot-trust">
        ${svg('shieldCheck')}
        <div><b>Secure Booking</b><span>Your data is 100% protected</span></div>
      </div>
      <div class="bkf-foot-legs">${legs}</div>
      <div class="bkf-foot-total">
        <span>Total Amount</span>
        <b>${esc(money(p.total))}</b>
        <span class="bkf-foot-incl">Inclusive of all taxes ${svg('info')}</span>
      </div>`;
  }

  /* ---- fields, the reference's shape: label above a 42px control -------- */
  function bkfField(o) {
    const id = esc(o.id);
    const req = o.required ? '<span class="req">*</span>' : '';
    /* Required keeps its asterisk; optional loses its "(Optional)" word and is
       shown by a lighter label instead (is-optional, booking.css) — the same
       quieting the shared field() and the profile form use. */
    let control;
    if (o.type === 'select') {
      control = `<select id="${id}" name="${id}">
          ${o.placeholder !== false ? `<option value="">${esc(o.placeholder || 'Select')}</option>` : ''}
          ${(o.options || []).map(v => {
            const value = typeof v === 'string' ? v : v.value;
            const label = typeof v === 'string' ? v : v.label;
            return `<option value="${esc(value)}"${o.value === value ? ' selected' : ''}>${esc(label)}</option>`;
          }).join('')}
        </select>`;
    } else {
      control = `<input id="${id}" name="${id}" type="${esc(o.type || 'text')}"
        value="${esc(o.value || '')}" placeholder="${esc(o.placeholder || '')}"
        ${o.max ? `max="${esc(o.max)}"` : ''} ${o.min ? `min="${esc(o.min)}"` : ''}
        ${o.inputmode ? `inputmode="${esc(o.inputmode)}"` : ''}
        ${o.autocomplete ? `autocomplete="${esc(o.autocomplete)}"` : ''}>`;
    }
    return `<div class="bkf-f ${o.span ? 'span' + o.span : ''}${o.optional ? ' is-optional' : ''}">
        <label for="${id}">${esc(o.label)}${req}</label>${control}
        ${o.note ? `<p class="bkf-note" id="${id}-note" role="status" aria-live="polite"></p>` : ''}
      </div>`;
  }

  /** The mobile field: dial code + number in one grid slot, one label. */
  function bkfTelField(i) {
    const p = `p${i}_`;
    return `<div class="bkf-f span2">
        <label for="${p}mobile">Mobile Number<span class="req">*</span></label>
        <div class="bkf-tel">
          <select id="${p}ccode" name="${p}ccode" aria-label="Country dialling code">
            ${COUNTRY_CODES.map(c => {
              const dial = c.split(' ')[0];
              return `<option value="${esc(c)}"${c === '+91 India' ? ' selected' : ''}>${esc(dial)}</option>`;
            }).join('')}
          </select>
          <input id="${p}mobile" name="${p}mobile" type="tel" inputmode="numeric"
                 autocomplete="tel" placeholder="Enter mobile number">
        </div>
      </div>`;
  }

  /* ---- one traveller card ---------------------------------------------- */
  /* Product D — per-passenger Special Fares selector (flight, v1). Offers ONLY
     Student and Senior (no Armed Forces / Marine / Corporate). Sends ONLY the
     chosen category name to the booking API; eligibility, availability and price
     are decided server-side. Demonstration-only: the illustrative discount is
     NOT applied to the payable amount and no supplier confirms a discounted fare,
     so no discounted amount is shown here. */
  /* CAPABILITY-AWARE VISIBILITY. The selector is shown ONLY for categories the
     backend reports available in the current mode (``ctx.specialFares``, an array
     of category ids filled by bkfLoadSpecialFares). When the product is disabled,
     nothing is available, the capability has not loaded yet, or the fetch failed,
     ``ctx.specialFares`` is empty/undefined and NO selector renders — so an
     ordinary booking always works. The backend stays authoritative: this only
     decides visibility, never eligibility or price, and v1 only ever considers
     Student/Senior (corporate / armed-forces / marine / unverified-live are never
     offered). */
  const _SF_LABELS = { student: 'Student (demo)', senior: 'Senior citizen (demo)' };

  function bkfSpecialFareField(i, ctx) {
    const avail = (Array.isArray(ctx.specialFares) ? ctx.specialFares : [])
      .filter(c => c === 'student' || c === 'senior');
    if (!avail.length) return '';                 // disabled / unavailable / not loaded → no selector
    const p = `p${i}_`;
    const prev = (ctx.passengers && ctx.passengers[i]) || {};
    const cur = prev.specialFareCategory || '';
    const opt = (v, label) => `<option value="${esc(v)}"${cur === v ? ' selected' : ''}>${esc(label)}</option>`;
    const options = [opt('', 'Regular fare')]
      .concat(avail.map(v => opt(v, _SF_LABELS[v] || v))).join('');
    return `<div class="bkf-sf" data-sfcat="${i}">
      <label class="bkf-sf-label" for="${p}sfcat">Special fare
        <span class="bkf-sf-tag">Demonstration only</span></label>
      <select id="${p}sfcat" name="${p}sfcat" class="bkf-sf-select">${options}</select>
      <p class="bkf-sf-note">Eligibility is checked from this passenger's date of birth. Special fares are a
        demonstration — any illustrative discount is <b>not</b> applied to the amount you pay, and no
        supplier has confirmed a discounted fare. Leave on <b>Regular fare</b> for an ordinary booking.</p>
    </div>`;
  }

  /* Fetch the customer-facing Special Fares availability ONCE per flow and repaint
     the Traveller step so the (capability-aware) selector appears. Fail-safe: any
     error or missing API leaves ctx.specialFares = [] so ordinary booking is never
     blocked. Only Student/Senior are ever kept. */
  let _sfPending = false;
  function bkfLoadSpecialFares(ctx) {
    if (!ctx || ctx.specialFares !== undefined || _sfPending) return;
    if (typeof BookingApi === 'undefined' || typeof BookingApi.specialFareCategories !== 'function') {
      ctx.specialFares = []; return;
    }
    _sfPending = true;
    BookingApi.specialFareCategories().then(data => {
      _sfPending = false;
      const cats = (data && Array.isArray(data.categories)) ? data.categories : [];
      ctx.specialFares = cats
        .filter(c => c && c.available && (c.category === 'student' || c.category === 'senior'))
        .map(c => c.category);
      if (ctx.specialFares.length) bkfSpecialFaresRepaint();
    }).catch(() => { _sfPending = false; ctx.specialFares = []; });
  }

  function bkfSpecialFaresRepaint() {
    const ctx = (typeof BookingFlow !== 'undefined') ? BookingFlow.context : null;
    const root = document.getElementById('bkMain');
    if (!ctx || !root || !root.querySelector('.bkf-pax') || typeof BookingFlow === 'undefined') return;
    let focus = null;
    try { focus = bkfCaptureFocus(root); } catch { /* focus is a nicety */ }
    try { readInto(ctx, root); } catch { /* keep the repaint resilient */ }
    BookingFlow.repaint();
    if (focus) { try { bkfRestoreFocus(document.getElementById('bkMain'), focus); } catch { /* ditto */ } }
  }

  function bkfPaxCard(i, ctx, o) {
    const p = `p${i}_`;
    const kind = String((ctx.paxKinds || [])[i] || 'Adult');
    const intl = !!(o.passport && typeof BookingApi !== 'undefined' && BookingApi.isInternational(ctx.item));
    const lead = i === 0;
    const icons = { Adult: 'user', Child: 'child', Infant: 'infant' };

    const fields = [
      bkfField({ id: p + 'title', label: 'Title', type: 'select',
                 /* The placeholder is the blank "no title chosen" entry, so it
                    must not be labelled 'Mr' — that listed Mr twice. */
                 options: BookingData.TITLES, placeholder: 'Select' }),
      bkfField({ id: p + 'first', label: 'First Name', required: true, autocomplete: 'given-name',
                 placeholder: 'Enter first name' }),
      bkfField({ id: p + 'middle', label: 'Middle Name', optional: true,
                 autocomplete: 'additional-name', placeholder: 'Enter middle name' }),
      bkfField({ id: p + 'last', label: 'Last Name', required: true, autocomplete: 'family-name',
                 placeholder: 'Enter last name' }),
      bkfField({ id: p + 'dob', label: 'Date of Birth', required: true, type: 'date',
                 max: new Date().toISOString().slice(0, 10) }),
      bkfField({ id: p + 'gender', label: 'Gender', type: 'select', required: true,
                 options: BookingData.GENDERS, placeholder: 'Select' }),
      bkfField({ id: p + 'nat', label: 'Nationality', type: 'select', required: true,
                 options: BookingData.NATIONALITIES, value: 'India' }),
      o.frequentFlyer
        ? bkfField({ id: p + 'ff', label: 'Frequent Flyer', optional: true,
                     placeholder: 'Enter FF number' })
        : '',
      lead ? bkfField({ id: p + 'email', label: 'Email ID', required: true, type: 'email',
                        autocomplete: 'email', placeholder: 'Enter email address', span: 2 }) : '',
      lead ? bkfTelField(i) : '',
    ].join('');

    /* Passport is asked for where it is actually needed. The reference is a
       domestic itinerary and shows no passport block; an international one
       requires the details, and that is the case OCR exists for. */
    const passport = intl ? `
      <div class="bkf-passport">
        <div class="bkf-group-head">${bkfIc('shield')}<h3>Passport Details</h3></div>
        ${bkfScanHtml(i, ctx)}
        <p class="bkf-note" id="${p}ppnote" role="status" aria-live="polite"></p>
        <div class="bkf-grid">
          ${bkfField({ id: p + 'ppno', label: 'Passport Number', required: true, placeholder: 'e.g. M1234567' })}
          ${bkfField({ id: p + 'ppexp', label: 'Passport Expiry', required: true, type: 'date',
                       min: new Date().toISOString().slice(0, 10) })}
          ${bkfField({ id: p + 'ppiss', label: 'Issuing Country', type: 'select',
                       options: BookingData.NATIONALITIES, value: 'India' })}
        </div>
      </div>` : '';

    return `<div class="bkf-pax" data-pax="${i}">
        <div class="bkf-pax-head">
          <div class="bkf-pax-who">
            ${bkfIc(icons[kind] || 'user')}
            <h3>${esc(kind)} ${bkfKindNo(ctx, i)}</h3>
            ${lead ? '<span class="bkf-pill">Lead Traveller</span>' : ''}
          </div>
          <div class="bkf-pax-right">
            ${lead ? `<label class="bkf-switch">
              <span>Save to my profile</span>
              <input type="checkbox" id="bkSaveTravellers" ${ctx.saveTravellers ? 'checked' : ''}><i></i>
            </label>` : `<button type="button" class="bkf-pax-remove" data-remove="${i}">Remove</button>`}
          </div>
        </div>
        <div class="bkf-pax-body">
          ${bkfSavedPickerHtml(i)}
          <div class="bkf-grid">${fields}</div>
          ${bkfSpecialFareField(i, ctx)}
          ${passport}
        </div>
      </div>`;
  }

  const bkfIc = name => `<span class="bkf-ic">${svg(name)}</span>`;

  /* ---- saved-traveller picker ------------------------------------------
     Pure, so it is unit-testable and can be reasoned about on its own; the
     wiring lives in travellersStep.mount. NONE of these functions ever emits a
     full passport number — the label shows only the masked tail. */

  /** Mask a passport for a dropdown label: only enough of the tail survives to tell
   *  two travellers apart, and the SHORTER the number the less of it. 8+ characters
   *  show the last four (the Account Centre's own rule); 5-7 the last two; 3-4 the
   *  last one; 1-2 nothing at all. No value is ever returned whole, however short;
   *  empty stays empty. */
  function bkfMaskPassport(num) {
    const s = String(num || '').trim();
    if (!s) return '';
    const keep = s.length >= 8 ? 4 : s.length >= 5 ? 2 : s.length >= 3 ? 1 : 0;
    return keep ? '•••• ' + s.slice(-keep) : '••••';
  }

  /** One dropdown option's visible text: the name, then whatever helps tell two
   *  people apart (DOB, nationality, the MASKED passport). Never the raw
   *  number — see bkfMaskPassport. */
  function bkfSavedOptionLabel(t) {
    const name = [t && t.first_name, t && t.middle_name, t && t.last_name].filter(Boolean).join(' ');
    const bits = [];
    if (t && t.date_of_birth) bits.push(t.date_of_birth);
    if (t && t.nationality) bits.push(t.nationality);
    if (t && t.passport_number) bits.push(bkfMaskPassport(t.passport_number));
    return bits.length ? `${name || 'Traveller'} · ${bits.join(' · ')}` : (name || 'Traveller');
  }

  /** The field writes a pick should make, keyed by the `p{i}_` suffix. Email
   *  and mobile are deliberately absent — they are the booking contact's, not
   *  the traveller's. Middle name is written like the others (blank when the
   *  saved record has none), so a stale middle name is not left stranded between
   *  two new names. Passport
   *  keys appear only when the international block exists on the card. */
  function bkfSavedFillPlan(t, hasPassport) {
    if (!t) return {};
    const plan = {
      title: t.title || '',
      first: t.first_name || '',
      middle: t.middle_name || '',
      last: t.last_name || '',
      dob: t.date_of_birth || '',
      gender: t.gender || '',
      nat: t.nationality || '',
      ff: t.frequent_flyer_number || '',
    };
    if (hasPassport) {
      plan.ppno = t.passport_number || '';
      plan.ppexp = t.passport_expiry || '';
      plan.ppiss = t.issuing_country || '';
    }
    return plan;
  }

  /** Write one value into a field, gracefully.
   *   - a field not on this card (e.g. a passport field on a domestic card) is
   *     skipped, so passport data never lands where there is nowhere to put it;
   *   - a <select> only takes a value that is one of its options — an unknown
   *     nationality or gender leaves the current value untouched rather than
   *     silently blanking the control;
   *   - the match ignores case and surrounding space, and what is SET is the
   *     option's own spelling: Account Center stores gender as "female" while
   *     the flight form's options are "Female";
   *   - with flags.aliases (a map of comparison key -> option name), a value that is not
   *     an option as written may still name one: "Indian" -> "India". Ambiguity is
   *     impossible by construction (one key, one country) and an alias whose country
   *     is not among the select's options is no match;
   *   - with flags.clearIfUnmatched, a value that matches NO option clears the select
   *     (to its blank option, or to nothing if it has none) instead of leaving what
   *     was there. That is the rule for the fields in BKF_PICK_CLEARS: whatever stood
   *     in them may belong to the person picked a moment ago, and none of them is ours
   *     to guess. */
  function applyPickValue(root, id, value, flags) {
    const el = root.querySelector('#' + id);
    if (!el) return;
    if (el.tagName === 'SELECT') {
      const raw = String(value == null ? '' : value);
      const want = raw.trim().toLowerCase();
      const opts = Array.prototype.slice.call(el.options);
      /* An exact match wins; '' matches the blank option, which clears the field. */
      let hit = opts.find(o => o.value === raw) ||
        (want ? opts.find(o => String(o.value).trim().toLowerCase() === want) : null);
      /* Not an option as written: a known alias ("Indian") names exactly one country, and
         that country must itself be one of THIS select's options — else it is no match. */
      if (!hit && want && flags && flags.aliases) {
        const key = bkfAliasKey(raw);
        const canon = Object.prototype.hasOwnProperty.call(flags.aliases, key) ? flags.aliases[key] : null;
        if (canon) hit = opts.find(o => String(o.value).trim().toLowerCase() === canon.toLowerCase()) || null;
      }
      if (hit) el.value = hit.value;      // the option's own value, not the stored one
      else if (flags && flags.clearIfUnmatched) {
        if (opts.some(o => o.value === '')) el.value = ''; else el.selectedIndex = -1;
      }
      return;
    }
    el.value = value;
  }

  /* Country -> the demonym the reference prints on a traveller line. ONE table, read
     two ways: bkfNationalityAdj goes country -> demonym for display, and
     BKF_NATIONALITY_ALIASES below goes demonym -> country, so a saved "Indian" reaches
     the form's "India". That is the portals' own rule (shared/countries.js: nationality
     is the demonym, the issuing country is the country, "the same row read two ways").
     Only the countries the flight form offers (BookingData.NATIONALITIES). */
  const BKF_NATIONALITY_ADJ = {
    'India': 'Indian', 'United Arab Emirates': 'Emirati', 'Saudi Arabia': 'Saudi',
    'Singapore': 'Singaporean', 'Thailand': 'Thai', 'United Kingdom': 'British',
    'United States': 'American', 'Australia': 'Australian', 'Canada': 'Canadian',
    'Germany': 'German', 'France': 'French', 'Malaysia': 'Malaysian',
    'Sri Lanka': 'Sri Lankan', 'Nepal': 'Nepali', 'Qatar': 'Qatari', 'Oman': 'Omani',
    'Bahrain': 'Bahraini', 'Kuwait': 'Kuwaiti', 'Maldives': 'Maldivian',
    'Indonesia': 'Indonesian',
  };

  /** The comparison form of a nationality: lower case, no dots, single spaces
   *  ("U.A.E" and "uae" are one key). */
  function bkfAliasKey(s) {
    return String(s == null ? '' : s).replace(/\./g, '').replace(/\s+/g, ' ').trim().toLowerCase();
  }

  /* Known, unambiguous spellings -> the form's own country name. Each key names exactly
     one of those countries: the demonym of every row of BKF_NATIONALITY_ADJ plus a few
     documented variants. Deliberately NOT here: three-letter codes ("IND", "AUS" — Austria
     is as likely, "Ind" Indonesia) and anything vague. Anything not listed — "Indian
     origin", "Kashmiri", a country the form does not offer — resolves to nothing, and the
     caller clears the field: it is never guessed and never left holding the previous
     traveller's value. */
  const BKF_NATIONALITY_ALIASES = (function () {
    const a = {};
    Object.keys(BKF_NATIONALITY_ADJ).forEach(country => { a[bkfAliasKey(BKF_NATIONALITY_ADJ[country])] = country; });
    const extra = {
      'nepalese': 'Nepal', 'saudi arabian': 'Saudi Arabia', 'emirian': 'United Arab Emirates',
      'uae': 'United Arab Emirates', 'usa': 'United States', 'us': 'United States',
      'united states of america': 'United States', 'uk': 'United Kingdom',
      'great britain': 'United Kingdom', 'britain': 'United Kingdom',
    };
    Object.keys(extra).forEach(k => { a[k] = extra[k]; });
    return a;
  })();

  /* The select fields a pick must never leave a PREVIOUS pick's value standing in.
     A saved value the form has no option for ("Mx", "nonbinary", a nationality
     outside its list) clears the field to its blank option, so the traveller
     chooses; it is never kept from the person picked before, and never guessed.
     Text fields are not listed: they are always overwritten (an absent value is ''),
     and email and mobile are not in the plan at all. */
  const BKF_PICK_CLEARS = ['title', 'gender', 'nat', 'ppiss'];

  /** Write one saved traveller's fill plan into passenger `i`'s card. */
  function bkfApplySavedPlan(root, i, plan) {
    Object.keys(plan).forEach(suffix => applyPickValue(root, `p${i}_${suffix}`, plan[suffix], {
      clearIfUnmatched: BKF_PICK_CLEARS.indexOf(suffix) !== -1,
      /* Account Center takes nationality as free text, the form offers country names.
         The issuing country is the country already, so it needs no aliases. */
      aliases: suffix === 'nat' ? BKF_NATIONALITY_ALIASES : null,
    }));
  }

  /** The picker's place on a passenger card. THE SLOT IS ALWAYS THERE, whatever
   *  the state, and marked data-bk-slot. The flow patches a step in place only while
   *  its markup keeps the same shape, and a slot is the one element whose contents
   *  may change without that counting: so the list arriving — or a sign-in hint
   *  turning into the picker — rewrites this box alone and the rest of the card is
   *  not rebuilt. The change listener is therefore on the slot itself (mount), since
   *  one bound to the <select> would go with the markup. */
  function bkfSavedPickerHtml(i) {
    return `<div class="bkf-saved-slot" data-bk-slot data-saved-slot="${esc(i)}">${bkfSavedPickerInner(i)}</div>`;
  }

  /** The picker shown at the top of each passenger card on the reference
   *  layout. Signed out, mid-load, empty and failed each render something the
   *  traveller can proceed past — the form is always usable by hand. */
  function bkfSavedPickerInner(i) {
    const hint = msg => `<div class="bkf-saved is-hint">${bkfIc('user')}<span>${esc(msg)}</span></div>`;
    syncSavedTravellersOwner();      // never draw a list that belongs to another credential
    const signedIn = typeof BookingApi !== 'undefined' && BookingApi.isSignedIn();
    if (!signedIn) return hint('Sign in to pick from your saved travellers.');
    if (_savedTravellersError) return hint("We couldn't load your saved travellers — enter the details below.");
    if (_savedTravellersPending || _savedTravellers === undefined) return '';
    const list = Array.isArray(_savedTravellers) ? _savedTravellers : [];
    if (!list.length) {
      const kind = (typeof BookingFlow !== 'undefined' && BookingFlow.context) ? BookingFlow.context.kind : '';
      return hint(kind === 'flight'
        ? 'No saved travellers yet — tick "Save to my profile" to speed up next time.'
        : 'No saved travelers yet — add them under Saved Travelers in your account.');
    }
    const opts = list.map(t =>
      `<option value="${esc(t.customer_traveller_id)}">${esc(bkfSavedOptionLabel(t))}</option>`).join('');
    return `<div class="bkf-saved">
        <label for="p${i}_saved">Choose a saved traveller</label>
        <select id="p${i}_saved" data-saved-pick="${i}">
          <option value="">Select a saved traveller</option>
          ${opts}
        </select>
      </div>`;
  }

  /** "Upload Passport" — absent entirely where no OCR provider is configured,
   *  so there is never a control that fails when pressed. Same states and the
   *  same ids as before; only the styling is the reference's. */
  function bkfScanHtml(i, ctx) {
    if (!_ocrAvailable) return '';
    const scan = (ctx.paxScan && ctx.paxScan[i]) || { status: 'idle' };
    const busy = scan.status === 'busy';
    if (scan.status === 'done') {
      return `<div class="bkf-scan">
        <p class="bkf-scan-msg is-ok">&#10003; Passport details detected</p>
        <button type="button" class="bkf-obtn" data-scan-edit="${i}">Edit Details</button>
      </div>`;
    }
    return `<div class="bkf-scan">
      <input type="file" id="p${i}_ppscan" data-scan-input="${i}"
             accept="image/jpeg,image/png,image/webp,application/pdf" ${busy ? 'disabled' : ''}>
      <label class="bkf-scan-btn ${busy ? 'is-busy' : ''}" for="p${i}_ppscan">
        ${svg('upload')}<span>${busy ? 'Reading your passport…' : 'Upload Passport'}</span>
      </label>
      <span class="bkf-scan-hint">Upload a clear passport image to fill these details automatically.</span>
      ${scan.status === 'error' ? `<p class="bkf-scan-msg is-bad" role="alert">${esc(scan.message)}</p>` : ''}
    </div>`;
  }

  /* ---- the whole Traveller Details step -------------------------------- */
  function bkfTravellersHtml(ctx, o) {
    const kinds = ctx.paxKinds || [];
    const idx = kind => kinds.map((k, i) => [k, i])
      .filter(([k]) => String(k || 'Adult') === kind).map(([, i]) => i);
    const cards = list => list.map(i => bkfPaxCard(i, ctx, o)).join('');

    /* A group is shown once it has someone in it. */
    const group = (kind, icon, heading) => idx(kind).length ? `
      <div class="bkf-group">
        <div class="bkf-group-head">${bkfIc(icon)}<h3>${esc(heading)}</h3></div>
        ${cards(idx(kind))}
      </div>` : '';

    return `<div class="bk-step bkf-step">
      <section class="bkf-card">
        <div class="bkf-card-head has-rule">
          <div>
            <h2 class="bkf-h2">Traveller Details</h2>
            <p class="bkf-sub">Enter details as per government ID proof</p>
          </div>
        </div>
        <div class="bkf-card-body">
          ${cards(idx('Adult'))}
          ${group('Child', 'child', 'Children')}
          ${group('Infant', 'infant', 'Infants')}
          <div class="bkf-strip is-warn" style="margin-top:20px">
            ${svg('info')}
            <span>Names must match government-issued ID proof. Corrections are not allowed after booking.</span>
          </div>
        </div>
      </section>
      ${bkfGstHtml(ctx)}
    </div>`;
  }

  /** The optional GST business-invoice block on the flight Traveller step.
   *  Entirely optional: left closed, the booking carries no GST and nothing
   *  changes. When a traveller opens it and enters a GSTIN, ``readGstInto``
   *  captures it into ``ctx.gst`` and the server validates it at booking. The
   *  five fields map one-to-one onto the TBO Book request's GST fields. */
  function bkfGstHtml(ctx) {
    const g = ctx.gst || {};
    const on = !!ctx.gst;
    return `
      <section class="bkf-card" data-gst-card>
        <div class="bkf-card-head has-rule">
          <div>
            <h2 class="bkf-h2">GST details <span class="bkf-optional">(optional)</span></h2>
            <p class="bkf-sub">Add your GSTIN to receive a business tax invoice</p>
          </div>
        </div>
        <div class="bkf-card-body">
          <label class="bkf-gst-toggle">
            <input type="checkbox" id="bkGstToggle" ${on ? 'checked' : ''}>
            <span>I have a GST number (for a business tax invoice)</span>
          </label>
          <div class="bkf-gst-fields" id="bkGstFields" ${on ? '' : 'hidden'}>
            <div class="bkf-gst-row">
              <label class="bkf-gst-field"><span>GSTIN</span>
                <input id="bkGstNumber" maxlength="15" autocomplete="off"
                       value="${esc(g.gst_number || '')}" placeholder="29ABCDE1234F1Z5"></label>
              <label class="bkf-gst-field"><span>Registered company name</span>
                <input id="bkGstCompany" maxlength="160" value="${esc(g.company_name || '')}"></label>
            </div>
            <label class="bkf-gst-field"><span>Company address</span>
              <input id="bkGstAddress" maxlength="300" value="${esc(g.company_address || '')}"></label>
            <div class="bkf-gst-row">
              <label class="bkf-gst-field"><span>Email <em>(optional)</em></span>
                <input id="bkGstEmail" type="email" maxlength="160" value="${esc(g.company_email || '')}"></label>
              <label class="bkf-gst-field"><span>Contact number <em>(optional)</em></span>
                <input id="bkGstContact" maxlength="20" value="${esc(g.company_contact || '')}"></label>
            </div>
            <p class="bkf-gst-note">The GSTIN and company name appear on your tax invoice. Leave this off for a personal booking.</p>
          </div>
        </div>
      </section>`;
  }

  /* =====================================================================
     ADD-ONS, the reference's "Customize your journey"
     ---------------------------------------------------------------------
     The catalogue is the server's (GET /api/customer/addons): baggage, meal
     and service rows with their own codes and prices. Baggage and meals are
     one-of within their group, as the reference's radio cards are; the other
     services are independent, which is why they keep tick boxes.

     PER PASSENGER IS REAL. The quote endpoint already takes
     {code, passenger_index} and charges qty 1 when an index is named
     (customer_pricing_service.price_addons), so the Passenger selector picks
     who an extra is bought for rather than decorating the screen.
     ===================================================================== */
  const BKF_ADDON_TABS = [
    { key: 'baggage', label: 'Baggage', title: 'Baggage', icon: 'bag' },
    { key: 'meal', label: 'Meals', title: 'Meals', icon: 'meal' },
    { key: 'service', label: 'Other Add-ons', title: 'Other Add-ons', icon: 'shield' },
  ];

  /* Identity of a chosen add-on: id + passenger + SECTOR (leg). The sector
     makes the same bag/meal on two legs two independent selections. */
  const bkfAddonKey = (a, i, sec) => `${a.id}#${i == null ? '' : i}#${sec == null ? (a && a.sector != null ? a.sector : 0) : sec}`;

  /** Illustration for an option card. No photography exists in this project,
   *  so these are drawn — a case whose size tracks the allowance, a tray for
   *  a meal, a mark for everything else. */
  function bkfArt(group, n, tone) {
    const fills = ['#C9CFD8', '#8FB6E8', '#6E9BE0', '#A98BD8', '#E8A05C'];
    const c = fills[Math.min(n, fills.length - 1)];
    if (group === 'baggage') {
      const h = 26 + Math.min(n, 4) * 4;
      return `<svg width="46" height="52" viewBox="0 0 46 52" fill="none" aria-hidden="true">
        <rect x="17" y="${44 - h - 8}" width="12" height="8" rx="3" stroke="#98A2B3" stroke-width="2"/>
        <rect x="8" y="${44 - h}" width="30" height="${h}" rx="4" fill="${c}"/>
        <rect x="14" y="${44 - h}" width="3" height="${h}" fill="rgba(255,255,255,.5)"/>
        <rect x="29" y="${44 - h}" width="3" height="${h}" fill="rgba(255,255,255,.5)"/>
        <rect x="11" y="44" width="4" height="4" rx="1.4" fill="#98A2B3"/>
        <rect x="31" y="44" width="4" height="4" rx="1.4" fill="#98A2B3"/>
      </svg>`;
    }
    if (group === 'meal') {
      const food = tone || '#E8A05C';
      return `<svg width="56" height="48" viewBox="0 0 56 48" fill="none" aria-hidden="true">
        <rect x="2" y="7" width="52" height="34" rx="7" fill="#F3EEE6"/>
        <ellipse cx="28" cy="26" rx="20" ry="13" fill="#FFFFFF" stroke="#E7DDCB" stroke-width="1.5"/>
        <path d="M13 27c0-4.4 4.3-7.5 9.5-7.5S32 22.6 32 27z" fill="#FBF6EC" stroke="#E8DFC9" stroke-width="1"/>
        <ellipse cx="38" cy="27" rx="7.5" ry="5.2" fill="${food}"/>
        <ellipse cx="38" cy="25.4" rx="4.6" ry="2.6" fill="rgba(255,255,255,.28)"/>
        <circle cx="23" cy="20.5" r="2.3" fill="#9CC98A"/>
        <circle cx="30" cy="19.8" r="1.8" fill="#C4603F" opacity=".85"/>
      </svg>`;
    }
    /* JPIcon.inner(), not JPIcon.html(): this is a 24-grid drawing embedded in
       a 44-grid illustration, and a nested <svg> would inherit neither the
       scene's palette nor its scale. That is the case inner() exists for. */
    const mark = (typeof JPIcon !== 'undefined') ? JPIcon.inner('shieldCheck') : '';
    return `<svg width="44" height="44" viewBox="0 0 44 44" fill="none" aria-hidden="true">
      <circle cx="22" cy="22" r="16" fill="#EEF1F5"/>
      <g transform="translate(11,11)" stroke="#7E8CA0" stroke-width="2"
         stroke-linecap="round" stroke-linejoin="round" fill="none">${mark}</g>
    </svg>`;
  }

  function bkfAddonsHtml(ctx) {
    const cat = ctx.addonCatalogue || [];
    /* A round trip is quoted leg by leg, but add-ons are priced against the
       onward flight only, so the return leg is not offered a sector of its own
       here (it would be selectable and silently priced on the wrong flight). */
    const segs = ctx.returnItem ? rvSegments(ctx).slice(0, 1) : rvSegments(ctx);
    const chosen = new Map((ctx.addons || []).map(a => [bkfAddonKey(a, a.passengerIndex), a]));
    /* MUST default the same way bkfMountAddons does (0, not null): the mount
       stores `passengerIndex: 0` on the chosen add-on, so a render that looked
       for `passengerIndex: null` matched nothing and every group kept showing
       its "none" card as selected. */
    const who = ctx.addonPax == null ? 0 : Number(ctx.addonPax);
    const people = (ctx.paxKinds || ['Adult']).map((k, i) => {
      const p = (ctx.passengers || [])[i] || {};
      const name = [p.first, p.last].filter(Boolean).join(' ').trim();
      return { i, label: `${i + 1}. ${name || `${k} ${bkfKindNo(ctx, i)}`}` };
    });
    const active = ctx.addonSector == null ? 0 : Number(ctx.addonSector);

    const sectorRow = segs.length ? `
      <div class="bkf-sectors" role="tablist" aria-label="Flight">
        ${segs.map((s, i) => `
          <button type="button" class="bkf-sector ${i === active ? 'is-on' : ''}"
                  data-sector="${i}" role="tab" aria-selected="${i === active}">
            <b>${esc(s.origin.code)} <span aria-hidden="true">&#8594;</span> ${esc(s.destination.code)}</b>
            <span>${esc([s.airline, s.flightNumber].filter(Boolean).join(' '))}</span>
          </button>`).join('')}
      </div>` : '';

    /* "Best Value" goes to the cheapest rupee per kilo the catalogue offers —
       derived, not decided here. */
    const kg = a => { const m = /(\d+)\s*kg/i.exec(a.name || ''); return m ? Number(m[1]) : 0; };
    const bagRows = cat.filter(a => a.group === 'baggage');
    let bestId = null;
    bagRows.forEach(a => {
      if (!kg(a) || !a.price) return;
      const rate = a.price / kg(a);
      if (bestId === null || rate < bestId.rate) bestId = { id: a.id, rate };
    });

    const noneCard = (group, title, note) => `
      <label class="bkf-opt ${!bkfGroupPick(ctx, group, who, active) ? 'is-on' : ''}" data-none="${group}">
        <input type="radio" name="bkf-${group}" ${!bkfGroupPick(ctx, group, who, active) ? 'checked' : ''}>
        <span class="bkf-opt-top"><span class="bkf-radio"></span>
          <span class="bkf-opt-txt"><b>${esc(title)}</b><span>${esc(note)}</span></span></span>
        <span class="bkf-opt-art">${bkfArt(group, 0)}</span>
        <span class="bkf-opt-foot"><span class="bkf-opt-price is-free">Included</span></span>
      </label>`;

    const optCard = (a, n, single) => {
      const on = chosen.has(bkfAddonKey(a, who, active));
      return `
      <label class="bkf-opt ${on ? 'is-on' : ''}" data-addon="${esc(a.id)}" data-group="${esc(a.group)}">
        <input type="${single ? 'radio' : 'checkbox'}" ${single ? `name="bkf-${esc(a.group)}"` : ''} ${on ? 'checked' : ''}>
        <span class="bkf-opt-top">
          <span class="bkf-radio ${single ? '' : 'is-box'}"></span>
          <span class="bkf-opt-txt"><b>${bkfVegMark(a)}${esc(bkfShortName(a))}</b><span>${esc(a.note || '')}</span></span>
        </span>
        <span class="bkf-opt-art">${bkfArt(a.group, n + 1, bkfMealTone(a))}</span>
        <span class="bkf-opt-foot">
          <span class="bkf-opt-price ${a.price ? '' : 'is-free'}">${a.price ? esc(money(a.price)) : 'Free'}</span>
          ${bestId && bestId.id === a.id ? '<span class="bkf-best">Best Value</span>' : ''}
        </span>
      </label>`;
    };

    const section = tab => {
      const rows = cat.filter(a => a.group === tab.key);
      if (!rows.length) return '';
      const single = tab.key !== 'service';
      const none = tab.key === 'baggage'
        ? noneCard('baggage', 'No Extra Baggage', bkfIncludedNote(cat, 'baggage'))
        : tab.key === 'meal' ? noneCard('meal', 'No Meal', 'Complimentary') : '';
      return `
        <section class="bkf-sect" data-sect="${esc(tab.key)}">
          <div class="bkf-sect-head">
            ${bkfIc(tab.icon)}<h3>${esc(tab.title)}</h3>
            <span class="bkf-hint">Prices are per passenger per sector</span>
          </div>
          ${sectorRow}
          <div class="bkf-opts">${none}${rows.map((a, n) => optCard(a, n, single)).join('')}</div>
          ${bkfApplyAllHtml(segs, tab)}
        </section>`;
    };

    return `<div class="bk-step bkf-step">
      <section class="bkf-card">
        <div class="bkf-card-head">
          <div>
            <h2 class="bkf-h2">Customize your journey</h2>
            <p class="bkf-sub">Add baggage, meals and other services for a more comfortable trip.</p>
          </div>
          <div class="bkf-paxpick">
            <span>Passenger</span>
            <select id="bkfAddonPax" aria-label="Passenger these add-ons are for">
              ${people.map(x => `<option value="${x.i}"${x.i === who ? ' selected' : ''}>${esc(x.label)}</option>`).join('')}
            </select>
          </div>
        </div>
        <div class="bkf-tabs" role="tablist" aria-label="Add-on type">
          ${BKF_ADDON_TABS.filter(t => cat.some(a => a.group === t.key)).map((t, i) => `
            <button type="button" class="bkf-tab ${i === 0 ? 'is-on' : ''}" data-tab="${esc(t.key)}"
                    role="tab" aria-selected="${i === 0}">${esc(t.label)}</button>`).join('')}
        </div>
        ${BKF_ADDON_TABS.map(section).join('')}
      </section>
    </div>`;
  }


  /* "Apply to all flights" is in the reference, and it cannot be honest here:
     an add-on in this backend carries a code and (optionally) a passenger, and
     no segment at all — customer_pricing_service.price_addons has no per-leg
     dimension to apply anything TO. So it is rendered only once a booking
     genuinely carries more than one leg, and until then there is no switch
     that silently does nothing. See docs/ for the multi-city note. */
  function bkfApplyAllHtml(segs, tab) {
    if (segs.length < 2) return '';
    return `
      <div class="bkf-applyall">
        <span class="bkf-bullet" aria-hidden="true"></span>
        <p>Add ${esc(tab.title.toLowerCase())} for all remaining flights in this trip.</p>
        <label class="bkf-switch"><span>Apply to all flights</span>
          <input type="checkbox" data-applyall="${esc(tab.key)}"><i></i></label>
      </div>`;
  }

  /** What is already in the fare, in the reference's short form. */
  function bkfIncludedNote(cat, group) {
    const inc = (cat.included || []).map(b => b.allowance).filter(Boolean);
    return inc.length ? `${inc.join(' + ')} included` : 'Included in your fare';
  }

  /** The catalogue names things for an API ("Extra baggage 10 kg"); the
   *  reference's card leads with the number. Nothing is invented — this only
   *  moves the allowance to the front of the name the server gave. */
  function bkfShortName(a) {
    const m = /(\d+\s*kg)/i.exec(a.name || '');
    if (a.group === 'baggage' && m) return `+${m[1].replace(/\s+/g, ' ')}`;
    return a.name || '';
  }

  function bkfMealTone(a) {
    const n = (a.name || '').toLowerCase();
    if (n.includes('non-veg') || n.includes('non veg')) return '#C4603F';
    if (n.includes('special')) return '#D7B45A';
    return '#7FA96A';
  }

  /** Veg / non-veg / special, from the catalogue name only. */
  function bkfMealDiet(a) {
    const n = (a.name || '').toLowerCase();
    if (n.includes('non-veg') || n.includes('non veg')) return 'nonveg';
    if (n.includes('special')) return 'special';
    return 'veg';
  }

  /** The green-square / red / gold diet mark flight menus carry, on meal
   *  cards only. Derived from the name, never invented. */
  function bkfVegMark(a) {
    if (!a || a.group !== 'meal') return '';
    const d = bkfMealDiet(a);
    const t = d === 'nonveg' ? 'Non-vegetarian' : d === 'special' ? 'Special' : 'Vegetarian';
    return `<span class="bkf-diet is-${d}" title="${t}" aria-label="${t}"></span>`;
  }

  /** The add-on currently chosen in a one-of group, for this passenger. */
  function bkfGroupPick(ctx, group, who, sec) {
    return (ctx.addons || []).find(a => a.group === group
      && Number(a.passengerIndex == null ? 0 : a.passengerIndex) === Number(who == null ? 0 : who)
      && Number(a.sector == null ? 0 : a.sector) === Number(sec == null ? 0 : sec));
  }

  /* ---- Add-ons: wiring ------------------------------------------------
     Every change writes to ctx.addons and asks the flow to re-price, so the
     rail moves as boxes are ticked. `passengerIndex` is what the quote
     endpoint already understands, so who an extra is for survives all the way
     to the booking. */
  function bkfMountAddons(root, ctx) {
    const cat = ctx.addonCatalogue || [];
    const who = () => (ctx.addonPax == null ? 0 : Number(ctx.addonPax));
    const sector = () => Number(ctx.addonSector == null ? 0 : ctx.addonSector);
    /* A selection belongs to the passenger AND the sector (leg) on screen, so
       editing one leg never disturbs another's add-ons. */
    const mine = a => Number(a.passengerIndex == null ? 0 : a.passengerIndex) === who()
      && Number(a.sector == null ? 0 : a.sector) === sector();

    const pax = root.querySelector('#bkfAddonPax');
    if (pax) pax.addEventListener('change', () => {
      ctx.addonPax = Number(pax.value);
      BookingFlow.repaint();
    });

    /* The tabs are jump links, not filters: the reference shows every section
       on the page with the tab marking where you are. */
    root.querySelectorAll('[data-tab]').forEach(btn => {
      btn.addEventListener('click', () => {
        root.querySelectorAll('[data-tab]').forEach(b => {
          const on = b === btn;
          b.classList.toggle('is-on', on);
          b.setAttribute('aria-selected', String(on));
        });
        const sect = root.querySelector(`[data-sect="${btn.dataset.tab}"]`);
        if (sect) sect.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      });
    });

    root.querySelectorAll('[data-sector]').forEach(btn => {
      btn.addEventListener('click', () => {
        ctx.addonSector = Number(btn.dataset.sector);
        BookingFlow.repaint();
      });
    });

    const drop = group => {
      ctx.addons = (ctx.addons || []).filter(a => !(a.group === group && mine(a)));
    };

    root.querySelectorAll('[data-none]').forEach(label => {
      const input = label.querySelector('input');
      if (!input) return;
      input.addEventListener('change', () => {
        drop(label.dataset.none);
        BookingFlow.repaint();
        BookingFlow.refreshPrice();
      });
    });

    root.querySelectorAll('[data-addon]').forEach(label => {
      const input = label.querySelector('input');
      if (!input) return;
      input.addEventListener('change', () => {
        const item = cat.find(a => a.id === label.dataset.addon);
        if (!item) return;
        const picked = Object.assign({}, item, { passengerIndex: who(), sector: sector() });
        if (input.type === 'radio') {
          drop(item.group);                       // one baggage, one meal
          ctx.addons.push(picked);
        } else if (input.checked) {
          ctx.addons.push(picked);
        } else {
          ctx.addons = ctx.addons.filter(a => !(a.id === item.id && mine(a)));
        }
        BookingFlow.repaint();
        BookingFlow.refreshPrice();
      });
    });

    /* "Apply to all flights": copy this sector's picks for a group onto every
       other leg, for the passenger on screen. An action, not a sticky toggle. */
    root.querySelectorAll('[data-applyall]').forEach(sw => {
      sw.addEventListener('change', () => {
        if (!sw.checked) return;
        const group = sw.dataset.applyall;
        const nSeg = Array.isArray(ctx.segments) ? ctx.segments.length : 1;
        const src = (ctx.addons || []).filter(a => a.group === group && mine(a));
        for (let seg = 0; seg < nSeg; seg++) {
          if (seg === sector()) continue;
          ctx.addons = ctx.addons.filter(a => !(a.group === group
            && Number(a.passengerIndex == null ? 0 : a.passengerIndex) === who()
            && Number(a.sector == null ? 0 : a.sector) === seg));
          src.forEach(a => ctx.addons.push(Object.assign({}, a, { sector: seg })));
        }
        sw.checked = false;
        BookingFlow.repaint();
        BookingFlow.refreshPrice();
      });
    });
  }

  /* =====================================================================
     REVIEW, the reference's "Review your booking"
     ---------------------------------------------------------------------
     One card per thing that can still be changed, each with an Edit that
     jumps back to the step that owns it. The itinerary card above it is the
     shell's (see itineraryHtml) — the Review variant, which is the one that
     names the party and the cabin and offers "Edit Search".
     ===================================================================== */
  function bkfReviewHtml(ctx) {
    const editable = typeof BookingFlow !== 'undefined' && BookingFlow.goTo;
    const segs = rvSegments(ctx);
    const edit = (stepId, what) => editable
      ? `<button type="button" class="bkf-edit" data-edit="${esc(stepId)}"
           aria-label="Edit ${esc(what)}">Edit</button>` : '';
    const fold = key => `<button type="button" class="bkf-chev" data-bkf-fold="${esc(key)}"
        aria-label="Collapse section">${svg('chevDown')}</button>`;

    return `<div class="bk-step bkf-step bk-rv">
      <div class="bkf-rv-head">
        <div>
          <h2 class="bkf-h2">Review your booking</h2>
          <p class="bkf-sub">Please review your details before proceeding to payment.</p>
        </div>
        ${editable ? `<button type="button" class="bkf-obtn" data-edit="travellers"
            aria-label="Edit all booking details">${svg('edit')}<span>Edit All</span></button>` : ''}
      </div>
      ${(ctx.item && ctx.item.sample) || (ctx.returnItem && ctx.returnItem.sample)
        || (Array.isArray(ctx.legs) && ctx.legs.some(l => l && l.sample))
        ? `<div class="bkf-strip is-warn" role="status">${svg('warn')}
        <span><b>Demonstration booking.</b>
        This itinerary uses sample schedule and fares, not live airline availability. You can
        complete it in demo mode; no live seat is reserved and, unless a live payment provider is
        configured, no real charge is made.</span></div>` : ''}
      ${bkfRvTravellerHtml(ctx, edit)}
      ${bkfRvSeatsHtml(ctx, segs, edit, fold)}
      ${bkfRvAddonsHtml(ctx, segs, edit, fold)}
      ${bkfRvGstHtml(ctx, edit)}
      ${bkfRvInfoHtml(ctx)}
    </div>`;
  }

  /** The GST business-invoice party on the Review screen. Shown only when the
   *  traveller supplied a GSTIN on Traveller Details (captured into ctx.gst);
   *  a personal booking has no ctx.gst and this draws nothing. The GSTIN and
   *  company name are what print on the tax invoice, so a business traveller
   *  can confirm them here before paying rather than only on the e-ticket. */
  function bkfRvGstHtml(ctx, edit) {
    const g = ctx.gst;
    if (!g || !g.gst_number) return '';
    const field = (k, v) => v
      ? `<div class="bkf-gstrv-field"><span>${esc(k)}</span><b>${esc(v)}</b></div>` : '';
    return `
      <section class="bkf-card bkf-rvcard">
        <div class="bkf-card-head">
          <h3 class="bkf-rvtitle">${bkfIc('tag')}<span>GST details</span></h3>
          ${edit('travellers', 'GST details')}
        </div>
        <div class="bkf-card-body">
          <div class="bkf-gstrv">
            ${field('GSTIN', g.gst_number)}${field('Company', g.company_name)}
            ${field('Address', g.company_address)}${field('Email', g.company_email)}
            ${field('Contact', g.company_contact)}
          </div>
          <p class="bkf-gstrv-note">This GSTIN and company name will appear on your tax invoice.</p>
        </div>
      </section>`;
  }

  function bkfRvTravellerHtml(ctx, edit) {
    const p = (ctx.passengers || [])[0] || {};
    const kinds = ctx.paxKinds || [];
    /* "Verified" has to mean verified: this reports whether the fields the
       traveller step requires are actually on the draft, rather than assuming
       that reaching Review implies they are. */
    const intl = ctx.item && typeof BookingApi !== 'undefined' && BookingApi.isInternational
      ? BookingApi.isInternational(ctx.item) : false;
    const missing = [];
    if (!p.first || !p.last) missing.push('name');
    if (!p.dob) missing.push('date of birth');
    if (!p.nationality) missing.push('nationality');
    if (intl && !p.passportNumber) missing.push('passport');
    const ok = missing.length === 0;

    const meta = [kinds[0] || p.kind || 'Adult', p.gender, p.dob ? bkfDate(p.dob) : '',
                  p.nationality ? bkfNationalityAdj(p.nationality) : ''].filter(Boolean);
    const email = (ctx.contact && ctx.contact.email) || p.email || '';
    const phone = bkfPhone(p, ctx);

    const others = (ctx.passengers || []).slice(1).map((q, i) => `
      <div class="bkf-rvpax-more">
        <span class="bkf-avatar is-sm">${esc(bkfInitials(q))}</span>
        <div><b>${esc(bkfName(q))}</b>
          <span>${esc([kinds[i + 1] || q.kind || 'Adult', q.gender,
                       q.dob ? bkfDate(q.dob) : ''].filter(Boolean).join(' · '))}</span></div>
      </div>`).join('');

    /* ONE CARD, TWO LABELLED SUBSECTIONS. Traveller Details and Contact Details
       used to be two cards; they are one card now, each part keeping its own
       heading, its own Edit link and every field it showed before. The contact
       part still only appears when there is a contact to show. */
    return `
      <section class="bkf-card bkf-rvcard">
       <div class="bkf-rvsec" data-rv-section="travellers">
        <div class="bkf-card-head">
          <h3 class="bkf-rvtitle">${bkfIc('users')}<span>Traveller Details</span></h3>
          <div class="bkf-rvright">
            <span class="bkf-verified ${ok ? '' : 'is-warn'}">${ok ? '&#10003; Details Verified' : 'Needs attention'}</span>
            ${edit('travellers', 'traveller details')}
          </div>
        </div>
        <div class="bkf-card-body">
          <div class="bkf-rvpax">
            <span class="bkf-avatar">${esc(bkfInitials(p))}</span>
            <div class="bkf-rvpax-main">
              <div class="bkf-rvpax-name"><b>${esc(bkfName(p) || 'Traveller 1')}</b>
                <span class="bkf-pill">Lead Traveller</span></div>
              <div class="bkf-rvpax-meta">${meta.map(esc).join('<i aria-hidden="true">·</i>')}</div>
              ${!ok ? `<p class="bkf-warn">Missing: ${esc(missing.join(', '))}</p>` : ''}
              ${(email || phone) ? `<div class="bkf-rvpax-contact">
                ${email ? `<span>${svg('mail')}${esc(email)}</span>` : ''}
                ${phone ? `<span>${svg('phone')}${esc(phone)}</span>` : ''}
              </div>` : ''}
            </div>
          </div>
          ${others}
        </div>
       </div>
       ${bkfRvContactHtml(ctx, edit)}
      </section>`;
  }

  /** "Indian" reads better than "India" on a traveller line, which is what the
   *  reference prints. Only the handful the portal actually sells to
   *  (BKF_NATIONALITY_ADJ, above the saved-traveller picker). */
  function bkfNationalityAdj(n) {
    return Object.prototype.hasOwnProperty.call(BKF_NATIONALITY_ADJ, n) ? BKF_NATIONALITY_ADJ[n] : n;
  }

  function bkfPhone(p, ctx) {
    const c = (ctx.contact && ctx.contact.phone) || '';
    if (c) return c;
    if (!p.mobile) return '';
    const dial = String(p.countryCode || '+91 India').split(' ')[0];
    return `${dial} ${p.mobile}`;
  }

  function bkfRvSeatsHtml(ctx, segs, edit, fold) {
    const rows = (ctx.passengers || []).map((p, i) => {
      const seat = (ctx.seats || [])[i];
      const seg = segs[Math.min(i, segs.length - 1)] || segs[0];
      if (!seat || !seg) return '';
      return `
        <div class="bkf-row">
          <div class="bkf-row-lead">${bkfLogo(seg)}
            <div><b>${esc(seg.origin.code)} <span aria-hidden="true">&#8594;</span> ${esc(seg.destination.code)}</b>
              <span>${esc(bkfDate(seg.date))} &middot; ${esc([seg.airline, seg.flightNumber].filter(Boolean).join(' '))}</span></div>
          </div>
          <div class="bkf-row-facts">
            <div><span>Seat</span><b class="is-seat">${esc(seat.id)}</b></div>
            <div><span>Type</span><b>${esc(rvSeatType(seat) || '—')}</b></div>
          </div>
          ${edit('seats', 'seats')}
        </div>`;
    }).filter(Boolean).join('');
    if (!rows) return '';
    return `
      <section class="bkf-card bkf-rvcard" data-fold="seats">
        <div class="bkf-card-head">
          <h3 class="bkf-rvtitle">${bkfIc('seat')}<span>Seats</span></h3>
          <div class="bkf-rvright">${fold('seats')}</div>
        </div>
        <div class="bkf-card-body bkf-rows">${rows}</div>
      </section>`;
  }

  function bkfRvAddonsHtml(ctx, segs, edit, fold) {
    const all = ctx.addons || [];
    if (!all.length) return '';
    const scope = i => {
      const who = i == null ? null : Number(i);
      if (who == null) return segs.length === 1 && segs[0]
        ? `${segs[0].origin.code} → ${segs[0].destination.code}` : 'All Flights';
      const p = (ctx.passengers || [])[who] || {};
      return [p.first, p.last].filter(Boolean).join(' ') || `Traveller ${who + 1}`;
    };
    const groups = [
      ['baggage', 'Baggage', 'bag'],
      ['meal', 'Meals', 'meal'],
      ['other', 'Other Add-ons', 'shield'],
    ];
    const rows = groups.map(([key, label, ic]) => {
      const mine = all.filter(a => (key === 'other')
        ? (a.group !== 'baggage' && a.group !== 'meal')
        : a.group === key);
      if (!mine.length) return '';
      const sum = mine.reduce((t, a) => t + Number(a.price || 0), 0);
      return `
        <div class="bkf-row">
          <div class="bkf-row-lead">${bkfIc(ic)}
            <div><b>${esc(label)}</b>
              <span>${mine.map(a => `${esc(a.name)} (${esc(scope(a.passengerIndex))})`).join(', ')}</span></div>
          </div>
          <div class="bkf-row-amt">${sum ? esc(money(sum)) : 'Included'}</div>
          ${edit('addons', 'add-ons')}
        </div>`;
    }).filter(Boolean).join('');
    if (!rows) return '';
    return `
      <section class="bkf-card bkf-rvcard" data-fold="addons">
        <div class="bkf-card-head">
          <h3 class="bkf-rvtitle">${bkfIc('bag')}<span>Add-ons</span></h3>
          <div class="bkf-rvright">${fold('addons')}</div>
        </div>
        <div class="bkf-card-body bkf-rows">${rows}</div>
      </section>`;
  }

  function bkfRvContactHtml(ctx, edit) {
    const p = (ctx.passengers || [])[0] || {};
    const c = ctx.contact || {};
    const email = c.email || p.email || '';
    const phone = bkfPhone(p, ctx);
    if (!email && !phone) return '';
    /* A subsection of the Traveller card (bkfRvTravellerHtml), not a card. */
    return `
       <div class="bkf-rvsec" data-rv-section="contact">
        <div class="bkf-card-head">
          <h3 class="bkf-rvtitle">${bkfIc('phone')}<span>Contact Details</span></h3>
          <div class="bkf-rvright">${edit('travellers', 'contact details')}</div>
        </div>
        <div class="bkf-card-body">
          <div class="bkf-contact">
            ${email ? `<div><span>Email</span><b>${esc(email)}</b></div>` : ''}
            ${phone ? `<div><span>Mobile</span><b>${esc(phone)}</b></div>` : ''}
          </div>
          <p class="bkf-okline">&#10003; We will send booking updates on this contact</p>
        </div>
       </div>`;
  }

  /* The app's own rules, not invented ones. The cancellation line is the
     CHOSEN FARE's rule (see bkfCancelHtml) — it used to promise a 24-hour
     cancellation window "for eligible fares" that nothing enforces. */
  function bkfRvInfoHtml(ctx) {
    const intl = ctx.item && typeof BookingApi !== 'undefined' && BookingApi.isInternational
      ? BookingApi.isInternational(ctx.item) : false;
    const items = [
      'Names must match government-issued ID proof.',
      'Check-in baggage allowance and fare rules vary by airline.',
    ];
    if (intl) items.push('Passports must be valid for at least six months from the date of travel.');
    const fare = selectedFare(ctx);
    if (fare && typeof fare.refundable === 'boolean') {
      items.push(esc(fare.rules || fareRuleText({ refundable: fare.refundable })));
    }
    items.push('By continuing, you agree to our <a href="#" data-bkf-terms="terms">Terms &amp; Conditions</a> and <a href="#" data-bkf-terms="privacy">Privacy Policy</a>.');
    return `
      <section class="bkf-card bkf-rvcard">
        <div class="bkf-card-head">
          <h3 class="bkf-rvtitle">${bkfIc('info')}<span>Important Information</span></h3>
        </div>
        <div class="bkf-card-body">
          <ul class="bkf-info-list">${items.map((t, i) =>
            `<li>${i === items.length - 1 ? t : esc(t)}</li>`).join('')}</ul>
        </div>
      </section>`;
  }

  /* ---- shared mount: collapsible cards, on Review and on the fare rail --- */
  function bkfWireFolds(scope, ctx) {
    if (!scope) return;
    if (!ctx.bkfShut) ctx.bkfShut = {};
    scope.querySelectorAll('[data-bkf-fold]').forEach(btn => {
      const key = btn.dataset.bkfFold;
      const card = btn.closest('.bkf-rvcard') || btn.closest('.bk-price');
      if (!card) return;
      const body = card.querySelector('.bkf-card-body, .bkf-fare-body');
      if (ctx.bkfShut[key]) {
        card.classList.add('is-shut');
        if (body && card.classList.contains('bk-price')) body.style.display = 'none';
      }
      btn.addEventListener('click', () => {
        const shut = !ctx.bkfShut[key];
        ctx.bkfShut[key] = shut;
        card.classList.toggle('is-shut', shut);
        if (body && card.classList.contains('bk-price')) body.style.display = shut ? 'none' : '';
        btn.setAttribute('aria-label', shut ? 'Expand section' : 'Collapse section');
      });
    });
  }


  /* =====================================================================
     SHARED STEP — payment (simulated)
     ===================================================================== */
  const PAY_METHODS = [
    { id: 'card',    name: 'Credit card',  note: 'Visa, Mastercard, Amex, RuPay' },
    { id: 'debit',   name: 'Debit card',   note: 'All major Indian banks' },
    { id: 'upi',     name: 'UPI',          note: 'GPay, PhonePe, Paytm, BHIM' },
    { id: 'netbank', name: 'Net banking',  note: '50+ banks supported' },
    { id: 'wallet',  name: 'Wallet',       note: 'Paytm, Amazon Pay, Mobikwik' },
  ];

  /** DEMO MODE: after the booking is written (still `pending` on the server —
   *  nothing here marks it paid), show the demo-complete screen in place of
   *  the payment step and wait for Continue. The shell's own Back/Pay row is
   *  hidden meanwhile; the shell is still inside onNext, so it is busy and
   *  will not navigate. Reference and amount are the SERVER's, off the row it
   *  just wrote. */
  async function showDemoPayment(ctx) {
    const step = document.querySelector('#bkMain .bk-paystep');
    if (!step || typeof JPay === 'undefined' || !JPay.demoComplete) return;
    const b = ctx.booking || {};
    const foot = document.getElementById('bkFoot');
    const total = Number(b.total);
    if (foot) foot.hidden = true;
    try {
      step.scrollIntoView({ block: 'start' });
      await JPay.demoComplete(step, {
        bookingRef: b.id,
        packageName: ctx.summaryTitle || b.title,
        methodLabel: ctx.payment && ctx.payment.methodLabel,
        amountMinor: Number.isFinite(total) ? Math.round(total * 100) : null,
      });
    } finally {
      if (foot) foot.hidden = false;
    }
  }

  function paymentStep() {
    return {
      id: 'payment',
      label: 'Payment',
      nextLabel: 'Pay now',
      busyLabel: 'Processing…',

      /* The methods, and whether a gateway exists at all, come from the server.
         PAY_METHODS below is the fallback for the four products with no backend
         — it is no longer what a flight renders. */
      async load(ctx) {
        /* GATEWAY_PRODUCTS is what decides whether the branded payment screen
           appears. Only packages have a checkout endpoint today, so only
           packages get it; flights and hotels keep the existing screen until
           their own endpoints exist. Widening this list without widening the
           backend would give those products a Pay button with nothing behind
           it. */
        ctx.gatewayLive = false;
        ctx.paymentDemo = false;
        this.hideNext = false;

        if (typeof BookingApi === 'undefined' || !BookingApi.isLive(ctx.kind)) {
          ctx.payMethods = PAY_METHODS;
          ctx.gatewayConfigured = false;
          return;
        }
        try {
          const res = await BookingApi.paymentMethods();
          ctx.payMethods = (res.methods || []).length ? res.methods : PAY_METHODS;
          ctx.gatewayConfigured = !!res.gateway_configured;
        } catch {
          ctx.payMethods = PAY_METHODS;
          ctx.gatewayConfigured = false;
        }

        if (GATEWAY_PRODUCTS.indexOf(ctx.kind) === -1) return;
        try {
          const cfg = await BookingApi.paymentConfig();
          /* DEMO MODE: the server's call, never this page's. It keeps the
             method list and the shell's Pay button, and onNext shows a
             demo-complete screen instead of opening any provider. The server
             never answers "demo" on a deployed or live host. */
          ctx.paymentDemo = !!(cfg && cfg.mode === 'demo');
          if (ctx.paymentDemo) return;
          /* Both halves are required. A provider with no publishable key
             cannot open a checkout, and showing the screen anyway would put a
             Pay button in front of a traveller that could only fail. */
          ctx.gatewayLive = !!(cfg && cfg.configured && cfg.key_id);
          ctx.gatewayProvider = cfg && cfg.provider;
        } catch {
          ctx.gatewayLive = false;
        }
        /* The branded screen carries its own Pay button; the shell's Continue
           would skip the payment entirely. */
        this.hideNext = ctx.gatewayLive;
      },

      render(ctx) {
        /* The gateway screen draws itself in mount(), because it has to create
           the booking and open a provider order before it knows what to show.
           This is the container it draws into. */
        if (ctx.gatewayLive) return '<div class="bk-step" data-jpay-host></div>';

        const list = ctx.payMethods || PAY_METHODS;
        const payIcons = {
          upi: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/></svg>',
          card: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20"/></svg>',
          netbank: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 10l9-6 9 6"/><path d="M4 10v8M20 10v8M9 10v8M15 10v8M3 21h18"/></svg>',
          wallet: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="6" width="18" height="13" rx="2"/><path d="M16 12h2"/></svg>',
        };
        const payIc = id => payIcons[id] || (id === 'debit' ? payIcons.card : payIcons.card);
        const methods = list.map((m, i) => `
          <label class="bk-pay bk-paycard ${i === 0 ? 'is-on' : ''}">
            <input type="radio" name="bkPay" value="${esc(m.id)}" ${i === 0 ? 'checked' : ''}>
            <span class="bk-pay-ic" aria-hidden="true">${payIc(m.id)}</span>
            <span class="bk-pay-body"><b>${esc(m.name)}</b><span>${esc(m.note || '')}</span></span>
            <span class="bk-pay-check" aria-hidden="true"></span>
          </label>`).join('');

        /* WHEN THERE IS NO GATEWAY, SAY WHAT IS TRUE WITHOUT NAMING PLUMBING.
           The traveller is told nothing will be charged and the booking is
           held — which is exactly what happens — rather than being shown a
           fake success or a sentence about unconfigured providers. */
        const notice = ctx.paymentDemo ? `
            <div class="bk-demo-note">
              ${icon('insurance')}
              <div>
                <b>Demo payment</b>
                <p>This is a local demo checkout. Choose a payment method and press
                   Pay now to see a completed payment — no gateway is opened, no money
                   is taken and no card details are collected.</p>
              </div>
            </div>` : ctx.gatewayConfigured ? '' : `
            <div class="bk-demo-note">
              ${icon('insurance')}
              <div>
                <b>No payment is taken yet</b>
                <p>Online payment is not available on this booking. Choose how you
                   intend to pay and we will hold your booking — nothing is charged
                   now, and no card details are collected.</p>
              </div>
            </div>`;

        return `<div class="bk-step bk-paystep">
            <h2 class="bk-step-title">Complete your booking</h2>
            <div class="bk-pay-secure">${svg('shieldCheck')}<span>Your payment information is securely processed &mdash; we never store your card details.</span></div>
            ${notice}
            <h3 class="bk-pay-h3">Choose a payment method</h3>
            <div class="bk-pays">${methods}</div>
            <div class="bk-paytotal">
              <span>Amount payable</span><b data-bk-total>${esc(money(ctx.pricing.total))}</b>
            </div>
            <div class="bk-pay-processing" id="bkPayProcessing" role="status" aria-live="polite" hidden>
              <span class="bk-pay-spin" aria-hidden="true"></span>
              <div><b>Processing your payment&hellip;</b>
                <p>Please do not refresh, close, or go back while your payment is being processed.</p></div>
            </div>
          </div>`;
      },

      mount(root, ctx) {
        if (ctx && ctx.gatewayLive) { mountGatewayScreen(root, ctx); return; }
        root.querySelectorAll('.bk-pay input').forEach(r => r.addEventListener('change', () => {
          root.querySelectorAll('.bk-pay').forEach(l => l.classList.toggle('is-on', l.contains(r) && r.checked));
        }));
      },

      async onNext(ctx) {
        /* Second line of defence behind the engine's step block: even if this
           step were somehow running for a draft that may not be paid for, it
           does nothing. The engine shows the message. */
        const hold = checkoutHold(ctx);
        if (hold) throw new Error(hold);
        const list = ctx.payMethods || PAY_METHODS;
        const picked = document.querySelector('input[name="bkPay"]:checked');
        const id = picked ? picked.value : list[0].id;
        ctx.payment = {
          method: id,
          methodLabel: (list.find(m => m.id === id) || list[0]).name,
          amount: ctx.pricing.total,
          /* Only true where nothing real is happening. A flight booking is
             genuinely written to the server, so it is not "simulated" — it is
             an unpaid booking, which is a different and honest thing. */
          simulated: !BookingApi || !BookingApi.isLive(ctx.kind),
        };
        /* Part 10: show the "do not refresh" warning only while the booking is
           actually being created; hide it again if creation fails. The shell
           already disables the Pay button during onNext (no double submit), and
           the idempotency key below means a retry re-uses the same booking. */
        const payWarn = document.getElementById('bkPayProcessing');
        if (payWarn) payWarn.hidden = false;
        try {
          ctx.booking = await BookingStore.create(flowDraft(ctx));
        } finally {
          if (payWarn && document.body.contains(payWarn)) payWarn.hidden = true;
        }
        if (ctx.paymentDemo) await showDemoPayment(ctx);
      },
    };
  }

  /* ---------------------------------------------------------------------
     ONE SUBMISSION = ONE BOOKING (flights and packages).
     Hotels got this in hotel-payment.js; the shared flow had the same hole.
     A submission is identified by a key generated once for a given set of
     choices and kept in sessionStorage, so a double-click, a reload, or a
     Back into Payment re-sends the SAME key — and the server returns the
     booking it already made instead of making another. The unique index from
     migration 0061 is the actual guarantee; this is the courteous half.
     --------------------------------------------------------------------- */
  const SUBMIT_SESSION_KEY = 'jpc_booking_session';

  /** What makes this a DIFFERENT booking: the product, the item, the date,
   *  the party, the seats, the extras and the coupon. Change any of them and
   *  it deserves its own key. */
  function submitFingerprint(ctx) {
    return JSON.stringify({
      k: ctx.kind,
      i: ctx.item && ctx.item.id,
      /* The journey SHAPE is part of the identity now that round-trip and
         multi-city are bookable: a one-way and a round trip that share the same
         outbound flight, date and party must NOT collide on the idempotency key
         (that would dedupe the second submit to the first booking). */
      r: ctx.returnItem && ctx.returnItem.id,
      g: Array.isArray(ctx.legs) ? ctx.legs.map(l => l && l.id) : null,
      d: ctx.departure && (ctx.departure.id || ctx.departure.date),
      t: ctx.travelDate,
      p: (ctx.passengers || []).length,
      s: (ctx.seats || []).map(x => x && x.id).filter(Boolean),
      a: (ctx.addons || []).map(a => a.id).sort(),
      c: ctx.couponCode || null,
    });
  }

  function newSubmitKey(kind) {
    const p = String(kind || 'bk').slice(0, 3) + '_';
    try {
      if (window.crypto && crypto.randomUUID) return p + crypto.randomUUID();
    } catch { /* fall through */ }
    return p + Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
  }

  /** The key for the choices currently on screen, minting one the first time
   *  these exact choices are submitted. */
  function submitKey(ctx) {
    const fp = submitFingerprint(ctx);
    let s = null;
    try { s = JSON.parse(sessionStorage.getItem(SUBMIT_SESSION_KEY) || 'null'); }
    catch { /* private mode */ }
    if (!s || s.fp !== fp) {
      s = { fp: fp, key: newSubmitKey(ctx.kind) };
      try { sessionStorage.setItem(SUBMIT_SESSION_KEY, JSON.stringify(s)); }
      catch { /* private mode — the server index still holds */ }
    }
    return s.key;
  }

  /* =====================================================================
     THE BRANDED GATEWAY SCREEN (Phase 4)

     Only reached when a provider is configured AND the product has a checkout
     endpoint. Everything else in this file is untouched by it.

     THE ORDER OF OPERATIONS MATTERS AND IS NOT NEGOTIABLE
       1. write the booking            (server prices it; status pending)
       2. open a provider order        (server reads the amount off that row)
       3. hand the customer to the provider's own checkout
       4. ask OUR server whether the booking became confirmed

     The booking exists before any money is discussed, which is what makes the
     amount unforgeable: by the time a checkout is opened there is a priced row
     on the server to open it against, and the browser never supplies a figure.
     ===================================================================== */
  /* WHICH PRODUCTS CAN OPEN A PROVIDER CHECKOUT.
     A product belongs here only once it has BOTH endpoints on the server and an
     entry in GATEWAY_API below. Widening this list without widening those would
     give travellers a Pay button with nothing behind it -- which is what the
     list is for.

     All three B2C products are here now. Cruises and visas are not: they
     have no server-side booking at all, let alone a payment one. */
  const GATEWAY_PRODUCTS = ['package', 'flight', 'hotel'];

  /* The endpoint set per product. The gateway screen used to name the package
     calls directly, which meant adding a product meant editing the screen. */
  const GATEWAY_API = {
    package: {
      checkout: (ref, key) => BookingApi.startPackageCheckout(ref, key),
      reconcile: (ref, handler) => BookingApi.reconcilePackageBooking(ref, handler),
      read: (ref) => BookingApi.getPackageBooking(ref),
    },
    flight: {
      checkout: (ref, key) => BookingApi.startFlightCheckout(ref, key),
      reconcile: (ref, handler) => BookingApi.reconcileFlightBooking(ref, handler),
      read: (ref) => BookingApi.getBooking(ref),
    },
    hotel: {
      checkout: (ref, key) => BookingApi.startHotelCheckout(ref, key),
      reconcile: (ref, handler) => BookingApi.reconcileHotelBooking(ref, handler),
      read: (ref) => BookingApi.getHotelBooking(ref),
    },
  };

  function mountGatewayScreen(root, ctx) {
    const host = root.querySelector('[data-jpay-host]') || root;

    if (typeof JPay === 'undefined') {
      host.innerHTML = `<div class="bk-demo-note"><div><b>Payment is unavailable</b>
        <p>The payment screen could not be loaded. Please refresh and try again.</p></div></div>`;
      return;
    }

    /* Placeholder while the booking is being written. The amount shown is the
       quote already on screen, so the figure does not jump when the server's
       total arrives — they are the same number, computed the same way. */
    host.innerHTML = `<div class="jpay"><div class="jpay-status">
        <div class="jpay-status-icon is-wait"><div class="jpay-spinner"></div></div>
        <h3>Preparing your payment</h3><p>Just a moment.</p></div></div>`;

    (async () => {
      try {
        /* (1) The booking. Reuses the very same call the non-gateway path
           makes, so a package booked with a provider configured is identical
           in the database to one booked without. */
        if (!ctx.booking) {
          ctx.payment = {
            /* NULL ON PURPOSE, and BookingStore checks for it.
               /pay records an INTENT — "the traveller says they will use UPI" —
               and it is the no-gateway path. On the gateway path the order is
               opened by /checkout instead, and the method the customer really
               used is written later by the webhook from the provider's own
               answer. Sending 'gateway' here made /pay 400 (it is not one of
               card/debit/upi/netbank/wallet) on every single booking, silently
               swallowed by the catch below it — a wasted round trip, and an
               ignored error sitting exactly where a real one would appear. */
            method: null,
            methodLabel: 'UPI',
            amount: ctx.pricing.total,
            simulated: false,
          };
          ctx.booking = await BookingStore.create(flowDraft(ctx));
        }
        const ref = ctx.booking && (ctx.booking.id || ctx.booking.booking_ref);
        if (!ref) throw new Error('The booking could not be created.');

        /* (2) The provider order. submitKey(ctx) is the SAME key the booking
           was written under, so a retry, a reload or a second click resolves
           to the one order — see the idempotency notes above. */
        const key = submitKey(ctx);
        const api = GATEWAY_API[ctx.kind] || GATEWAY_API.package;
        const checkout = await api.checkout(ref, key);

        /* Held on the draft so the flow's history layer can see whether a charge
           is in flight (ctx.jpay.state()) and block a browser Back mid-payment —
           read-only; JPay still owns every transition. */
        ctx.jpay = JPay.mount(host, {
          bookingRef: ref,
          packageName: (ctx.item && ctx.item.name) || ctx.summaryTitle,
          /* The PROVIDER's figure, echoed by our server. Not ctx.pricing. */
          amountMinor: checkout.amount,
          checkout: checkout,

          /* (4) The only question the browser is allowed to ask, and it asks
             it of us — never of the provider, and never of itself. */
          pollStatus: async (handler) => {
            /* RECONCILE FIRST, then fall back to a plain read.

               Asking the server to re-check with the provider is what lets this
               loop finish at all where no webhook can arrive — a laptop, or a
               delivery that is late or lost. It is the SAME verifier the webhook
               runs, so nothing is trusted here that would not be trusted there,
               and a settled payment costs one locked read rather than a provider
               round trip.

               A failure is not fatal: reconcile can 503 when the provider is
               briefly unreachable, and the booking may already have been
               confirmed by a webhook that did arrive. So the plain read below
               still runs, and the loop keeps its original behaviour. */
            let st = '';
            try {
              const r = await api.reconcile(ref, handler);
              st = String((r && r.booking_status) || '').toLowerCase();
            } catch {
              st = '';
            }
            if (!st) {
              const b = await api.read(ref);
              st = String((b && b.status) || '').toLowerCase();
            }
            if (st === 'confirmed' || st === 'completed') return 'confirmed';
            if (st === 'cancelled') return 'cancelled';
            return 'pending';
          },
          onRetry: async () => api.checkout(ref, key),
          onDone: () => { window.location.href = '/my-bookings'; },
        });
      } catch (err) {
        const msg = (typeof BookingApi !== 'undefined' && BookingApi.errorText)
          ? BookingApi.errorText(err, 'We could not start the payment.')
          : 'We could not start the payment.';
        host.innerHTML = `<div class="jpay"><div class="jpay-error" role="alert">${esc(msg)}</div>
          <div class="jpay-actions">
            <button type="button" class="jpay-cta" onclick="location.reload()">Try again</button>
          </div></div>`;
      }
    })();
  }

  /** The shape handed to BookingStore. Kept in one place so every product
   *  stores the same thing and My Bookings can render any of them. */
  function flowDraft(ctx) {
    /* Third: a draft that may not be paid for cannot even be built, so no
       caller of BookingStore.create can be handed one by this flow. */
    const hold = checkoutHold(ctx);
    if (hold) throw new Error(hold);

    /* Passengers map once; both the one-way and the multi-segment flight
       payloads below reuse it so the two shapes can never drift. */
    const flightPax = (ctx.passengers || []).map((p, i) => ({
      traveller_type: String(p.kind || 'Adult').toLowerCase(),
      title: p.title || null,
      /* First and middle travel separately; the server composes the given
         name at the booking boundary. */
      first_name: p.first,
      middle_name: p.middle || null,
      last_name: p.last,
      gender: p.gender || null,
      date_of_birth: p.dob || null,
      nationality: p.nationality || null,
      passport_number: p.passportNumber || null,
      passport_expiry: p.passportExpiry || null,
      issuing_country: p.issuingCountry || null,
      frequent_flyer_airline: p.frequentFlyerAirline || null,
      frequent_flyer_number: p.frequentFlyer || null,
      /* Product D: only the chosen category name is sent; never a client price,
         discount, eligibility decision or supplier reference. '' → null (regular). */
      special_fare_category: p.specialFareCategory || null,
      /* Live-supplier (TBO) fields — null for a demo booking. The server stores
         them and, for a supplier offer, refuses the booking when the offer's
         FareQuote flags require one that is missing (plus the lead's address). */
      pan: p.pan || null,
      passport_issue_date: p.passportIssueDate || null,
      address_line1: p.addressLine1 || null,
      city: p.city || null,
      country_code: p.addrCountryCode || null,
      /* Only the first traveller carries the booking contact. */
      is_contact: i === 0,
      mobile: i === 0 && p.mobile
        ? `${(p.countryCode || '+91 India').split(' ')[0]}${p.mobile}` : null,
      email: i === 0 ? (p.email || null) : null,
    }));
    /* Round-trip is two legs (outbound + return); a future multi-city builder
       supplies ctx.legs. One booking, N segments, each repriced by the server.
       Seats/add-ons the UI collected belong to the OUTBOUND leg — the only leg
       the review screen details today — so later legs carry none until per-leg
       selection exists. */
    const flightLegs = ctx.returnItem ? [ctx.item, ctx.returnItem]
                     : (Array.isArray(ctx.legs) && ctx.legs.length ? ctx.legs : [ctx.item]);
    const flightMulti = ctx.kind === 'flight' && flightLegs.length > 1;

    return {
      /* A round trip / multi-city booking goes to the multi-segment endpoint;
         apiMulti tells BookingStore.create which call to make. */
      roundTrip: !!ctx.returnItem,
      apiMulti: flightMulti,
      kind: ctx.kind,
      title: ctx.summaryTitle,
      subtitle: ctx.summarySubtitle,
      travelDate: ctx.travelDate,
      total: ctx.pricing.total,
      currency: 'INR',
      airlineCode: ctx.item && ctx.item.airlineCode,
      passengers: ctx.passengers,
      seats: ctx.seats.map(s => s && s.id).filter(Boolean),
      addons: ctx.addons.map(a => ({ id: a.id, name: a.name, price: a.price })),
      payment: ctx.payment,
      pricing: ctx.pricing,
      item: ctx.item ? { id: ctx.item.id, name: ctx.summaryTitle } : null,
      /* For flights, hotels and packages, what the server is actually asked
         to book. Note it names choices only — no prices — so the total is the
         server's arithmetic and not something this page could dictate.
         Absent for cruises and visa, which BookingStore keeps local. */
      apiPayload: (ctx.kind === 'flight' && typeof BookingApi !== 'undefined')
        ? (flightMulti
          /* Round-trip / multi-city: one booking owning a segment per leg. No
             prices here either — the server reprices each segment and sums. */
          ? {
              idempotency_key: submitKey(ctx),
              segments: flightLegs.map((leg, i) => ({
                flight: BookingApi.flightPayloadFor(leg, ctx.cabin),
                /* Per-leg seats and add-ons when the flow collected them
                   (ctx.seatsByLeg / ctx.addonsByLeg); otherwise the first leg
                   carries the flat selections and the rest carry none. */
                seats: BookingApi.seatPayloadForLeg(ctx, i),
                addons: BookingApi.addonPayloadForLeg(ctx, i),
              })),
              passengers: flightPax,
              coupon_code: ctx.couponCode || null,
              gst: ctx.gst || null,
              save_travellers: !!ctx.saveTravellers,
            }
          /* One-way: unchanged single-flight shape. */
          : {
              /* Same key on every retry of this submission — see submitKey(). */
              idempotency_key: submitKey(ctx),
              flight: BookingApi.flightPayload(ctx),
              passengers: flightPax,
              seats: BookingApi.seatPayload(ctx),
              addons: BookingApi.addonPayload(ctx),
              coupon_code: ctx.couponCode || null,
              gst: ctx.gst || null,
              save_travellers: !!ctx.saveTravellers,
            })
        : (ctx.kind === 'hotel' && typeof BookingApi !== 'undefined' && ctx.room)
        ? {
            stay: BookingApi.hotelPayload(ctx),
            guests: (ctx.passengers || []).map((p, i) => ({
              guest_type: String(p.kind || 'Adult').toLowerCase() === 'child' ? 'child' : 'adult',
              /* Which room this guest is staying in. The Guest Details screen
                 groups the party by room and that grouping has to survive the
                 write, or the property receives names and rooms with nothing
                 tying the two together (migration 0059). Null when the guest
                 came from a flow that never asked. */
              room_index: (p.roomIndex === undefined || p.roomIndex === null) ? null : p.roomIndex,
              title: p.title || null,
              /* First and middle travel separately. The server composes the
                 airline/hotel given name from the two at the booking boundary,
                 so the saved traveller keeps them apart. */
              first_name: p.first,
              middle_name: p.middle || null,
              last_name: p.last,
              gender: p.gender || null,
              date_of_birth: p.dob || null,
              nationality: p.nationality || null,
              is_contact: i === 0,
              mobile: i === 0 && p.mobile
                ? `${(p.countryCode || '+91 India').split(' ')[0]}${p.mobile}` : null,
              email: i === 0 ? (p.email || null) : null,
            })),
            addons: BookingApi.hotelAddonPayload(ctx),
            special_requests: ctx.requests || [],
            notes: ctx.notes || null,
            coupon_code: ctx.couponCode || null,
          }
        : (ctx.kind === 'package' && typeof BookingApi !== 'undefined' && ctx.departure)
        ? {
            /* Same key on every retry of this submission — see submitKey(). */
            idempotency_key: submitKey(ctx),
            trip: BookingApi.packagePayload(ctx),
            travellers: (ctx.passengers || []).map((p, i) => ({
              traveller_type: String(p.kind || 'Adult').toLowerCase(),
              title: p.title || null,
              /* First and middle travel separately. The server composes the
                 airline/hotel given name from the two at the booking boundary,
                 so the saved traveller keeps them apart. */
              first_name: p.first,
              middle_name: p.middle || null,
              last_name: p.last,
              gender: p.gender || null,
              date_of_birth: p.dob || null,
              nationality: p.nationality || null,
              passport_number: p.passportNumber || null,
              passport_expiry: p.passportExpiry || null,
              issuing_country: p.issuingCountry || null,
              is_contact: i === 0,
              mobile: i === 0 && p.mobile
                ? `${(p.countryCode || '+91 India').split(' ')[0]}${p.mobile}` : null,
              email: i === 0 ? (p.email || null) : null,
            })),
            addons: BookingApi.packageAddonPayload(ctx),
            coupon_code: ctx.couponCode || null,
          }
        : null,
    };
  }

  /* =====================================================================
     SHARED STEP — confirmation
     ===================================================================== */
  function confirmationStep() {
    return {
      id: 'done',
      label: 'Confirmation',
      hideSummary: true,
      hideBack: true,
      nextLabel: 'Done',
      render(ctx) {
        const b = ctx.booking || {};
        /* A server booking carries its own reference and status; a local demo
           booking (the four products with no backend) still carries the ones
           booking-store.js stamps. */
        const live = b.demo === false;
        const isHotel = ctx.kind === 'hotel';
        const isPackage = ctx.kind === 'package';
        const isFlight = ctx.kind === 'flight';
        const refs = [
          ['Booking ID', b.id],
          /* PNR IS SHOWN AS PENDING, NOT AS A NUMBER WE MADE UP. An airline
             issues it through a GDS and none is integrated, so a string
             invented here would be quoted at a check-in desk and rejected.
             There is no such concept for a hotel stay or a tour package, so
             it is skipped entirely rather than shown as "Pending" for
             something that will never exist. */
          (live && isFlight)
            ? ['PNR', b.pnr || 'Pending — issued by the airline on ticketing']
            : (b.pnr ? ['PNR', b.pnr] : null),
          b.ticketNumber ? ['Ticket number', b.ticketNumber] : null,
          [isHotel ? 'Hotel' : isPackage ? 'Package' : 'Airline', b.title],
          !isPackage ? [isHotel ? 'Location' : 'Route', b.subtitle] : null,
          isPackage && b.days ? ['Duration', `${b.days} day${b.days === 1 ? '' : 's'}`] : null,
          isHotel && b.checkIn ? ['Check-in', fmtDate(b.checkIn)] : null,
          isHotel && b.checkOut ? ['Check-out', fmtDate(b.checkOut)] : null,
          isHotel && b.nights ? ['Nights', b.nights] : null,
          isHotel && b.roomName ? ['Room', b.roomName] : null,
          !isHotel && b.travelDate ? [isPackage ? 'Departure date' : 'Travel date', fmtDate(b.travelDate)] : null,
          (isFlight && (b.departure || b.arrival)) ? ['Departure / arrival',
            `${b.departure || '—'} → ${b.arrival || '—'}`] : null,
          (isFlight && b.seats && b.seats.length) ? ['Seat' + (b.seats.length > 1 ? 's' : ''),
            b.seats.join(', ')] : null,
          ['Booked on', fmtDate(b.bookedAt)],
          ['Payment method', (b.payment || {}).methodLabel || (b.payments && b.payments[0] && b.payments[0].method) || '—'],
          ['Total amount', money(b.total)],
          ['Booking status', b.status || 'Pending'],
        ].filter(Boolean).map(([k, v]) =>
          `<div class="bk-ref"><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('');

        const pax = (b.passengers || []).map((p, i) =>
          `<li>${esc(p.title)} ${esc(p.first)} ${esc(p.last)}
             <span>${esc(p.kind || 'Adult')}${b.seats && b.seats[i] ? ' · Seat ' + esc(b.seats[i]) : ''}</span></li>`).join('');

        /* THE HEADLINE MUST MATCH THE STATUS.
           No payment gateway is integrated, so a server booking is created
           `pending` and stays there — nothing has been paid and no property
           has confirmed anything. Saying "Booking confirmed" over a pending
           booking is the one claim this screen must never make.

           Scoped to hotels deliberately. Flight bookings are created `pending`
           for exactly the same reason and carry exactly the same wrong
           headline, but the Flights journey is signed off and is not being
           changed here — see the Phase 6 report. */
        /* THE HEADLINE FOLLOWS THE STATUS, FOR EVERY PRODUCT.
           No payment gateway is integrated, so a server booking — flight,
           hotel or package alike — is created `pending` and stays there:
           nothing has been paid and no supplier has confirmed anything.
           "Booking confirmed" over that is the one claim this screen must
           never make. It was scoped to hotels when the hotel journey was
           built; flights and packages carried the same wrong headline for the
           same reason, and now they do not.

           Cruise and visa have no backend at all: booking-store stamps those
           local rows `Confirmed` itself, and they are labelled "Demo booking"
           in the footer below, so reading their own status leaves them
           exactly as they were. */
        const confirmed = /confirm|complete|paid/i.test(String(b.status || ''));
        const heading = confirmed ? 'Booking confirmed' : 'Booking received';
        const subline = confirmed
          ? `Your booking has been successfully confirmed.
             ${esc(ctx.summaryTitle || '')} — recorded against your account.`
          : `${esc(ctx.summaryTitle || '')} — held against your account. Your booking
             is <b>pending</b> until payment is arranged; nothing has been charged.`;

        return `<div class="bk-step bk-done">
            <div class="bk-done-mark">${typeof JPIcon !== 'undefined' ? JPIcon.html('insurance', { size: 'xl' }) : ''}</div>
            <h2>${heading}</h2>
            <p class="bk-step-sub">${subline}</p>

            <div class="bk-refs">${refs}</div>

            <section class="bk-panel">
              <h3>${isHotel ? 'Guests' : 'Travellers'}</h3>
              <ul class="bk-list">${pax || '<li class="is-muted">—</li>'}</ul>
            </section>

            <div class="bk-done-actions">
              <a class="bk-btn bk-btn-primary" href="/my-bookings">View booking</a>
              <button type="button" class="bk-btn bk-btn-ghost" data-act="download">Download ticket</button>
              <button type="button" class="bk-btn bk-btn-ghost" data-act="email">Email ticket</button>
              <button type="button" class="bk-btn bk-btn-ghost" data-act="print">Print</button>
            </div>
            <p class="bk-demo-foot">${b.demo === false
              ? (isFlight
                  ? 'No payment gateway is connected, so nothing has been charged and no ticket has been issued by an airline yet. Your booking reference above is real and can be quoted to support.'
                  : 'No payment gateway is connected, so nothing has been charged yet. Your booking reference above is real and can be quoted to support.')
              : 'Demo booking — no payment was taken and no ticket has been issued by an airline.'}</p>
          </div>`;
      },
      mount(root, ctx) {
        root.querySelectorAll('[data-act]').forEach(btn => {
          btn.addEventListener('click', () => BookingTicket.handle(btn.dataset.act, ctx.booking));
        });
      },
    };
  }

  /* =====================================================================
     PRICING
     ===================================================================== */
  function addonTotal(ctx) {
    const pax = Math.max(1, ctx.paxCount || 1);
    /* An extra bought for ONE named traveller is charged once — the same rule
       customer_pricing_service.price_addons applies, so the local estimate and
       the server's quote cannot disagree about it. */
    return ctx.addons.reduce((sum, a) => {
      const qty = (a.per === 'passenger' && a.passengerIndex == null) ? pax : 1;
      return sum + (a.price || 0) * qty;
    }, 0);
  }

  function flightPrice(ctx) {
    const f = ctx.item;
    const pax = Math.max(1, ctx.paxCount || 1);
    const mult = (BookingData.CABIN_CLASSES.find(c => c.id === (ctx.cabin || 'economy')) || {}).multiplier || 1;
    /* The offline estimate for a round trip is both legs' own fares: the
       return flight is priced exactly as the onward one is. */
    const legs = ctx.returnItem ? [f, ctx.returnItem] : [f];
    const base = legs.reduce((t, l) => t + Math.round(l.fare * mult) * pax, 0);
    const taxes = legs.reduce((t, l) => t + Math.round(l.taxes * mult) * pax, 0);
    const seats = ctx.seats.reduce((s, x) => s + (x ? x.price : 0), 0);
    const extras = addonTotal(ctx);
    const lines = [
      { label: `Base fare × ${pax}`, amount: base },
      { label: 'Taxes & fees', amount: taxes },
    ];
    if (seats) lines.push({ label: 'Seat selection', amount: seats });
    if (extras) lines.push({ label: 'Add-ons', amount: extras });
    return { lines, total: base + taxes + seats + extras };
  }

  function nightsBetween(a, b) {
    if (!a || !b) return 1;
    const ms = new Date(b) - new Date(a);
    return Math.max(1, Math.round(ms / 86400000));
  }

  function hotelPrice(ctx) {
    const room = ctx.room;
    if (!room) return { lines: [], total: 0 };
    const nights = nightsBetween(ctx.checkIn, ctx.checkOut);
    const rooms = Math.max(1, ctx.roomCount || 1);
    const base = room.price * nights * rooms;
    const taxes = Math.round(base * 0.12);
    const extras = addonTotal(ctx);
    const lines = [
      { label: `${esc(room.name)} × ${nights} ${nights === 1 ? 'night' : 'nights'}${rooms > 1 ? ` × ${rooms} rooms` : ''}`, amount: base },
      { label: 'Taxes & service', amount: taxes },
    ];
    if (extras) lines.push({ label: 'Add-ons', amount: extras });
    return { lines, total: base + taxes + extras };
  }

  function cruisePrice(ctx) {
    const cab = ctx.cabin_;
    if (!cab) return { lines: [], total: 0 };
    const pax = Math.max(1, ctx.paxCount || 1);
    const base = cab.price * pax;
    const port = 2400 * pax;
    const extras = addonTotal(ctx);
    const lines = [
      { label: `${esc(cab.name)} × ${pax}`, amount: base },
      { label: 'Port charges & gratuities', amount: port },
    ];
    if (extras) lines.push({ label: 'Add-ons', amount: extras });
    return { lines, total: base + port + extras };
  }

  function packagePrice(ctx) {
    const dep = ctx.departure;
    if (!dep) return { lines: [], total: 0 };
    const pax = Math.max(1, ctx.paxCount || 1);
    const base = dep.price * pax;
    const taxes = Math.round(base * 0.05);
    const extras = addonTotal(ctx);
    const lines = [
      { label: `${esc(ctx.item.name)} × ${pax}`, amount: base },
      { label: 'GST', amount: taxes },
    ];
    if (extras) lines.push({ label: 'Add-ons', amount: extras });
    return { lines, total: base + taxes + extras };
  }

  function visaPrice(ctx) {
    const t = ctx.visaType;
    if (!t) return { lines: [], total: 0 };
    const pax = Math.max(1, ctx.paxCount || 1);
    const base = t.fee * pax;
    const service = 1200 * pax;
    return {
      lines: [
        { label: `${esc(t.name)} × ${pax}`, amount: base },
        { label: 'Service charge', amount: service },
      ],
      total: base + service,
    };
  }

  return {
    // shared pieces, exported so product files stay short
    field, val, firstMissing, fmtDate, money, icon, esc,
    travellersStep, addonsStep, summaryStep, paymentStep, confirmationStep,
    /* Flights only — the fare chooser, and the two readers behind it. Exported
       so the flow can mount the step and so a test can assert that a flight
       with no supplied fare families produces exactly one option. */
    fareSelectStep, fareOptions, fareRuleText,
    readTravellersInto: readInto,
    addonTotal, nightsBetween,
    /* The flight reference screens, used by booking-flow.js (the itinerary
       card and the CTA arrow) and booking-flows.js (the rail and action bar). */
    svg, itineraryHtml, fareHtml: bkfFareHtml, footHtml: bkfFootHtml, bkfDate,
    seatTypeLabel: rvSeatType, wireFolds: bkfWireFolds,
    flightPrice, hotelPrice, cruisePrice, packagePrice, visaPrice,
    checkoutHold,
    /* The draft builder, exported so a browser test can drive one-way,
       round-trip and multi-city drafts through the real BookingStore path. */
    flowDraft,
    PAY_METHODS,
  };
})();
