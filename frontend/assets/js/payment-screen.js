/* ===========================================================================
   JackPots World — branded payment screen (Phase 4)

   WHAT THIS FILE DOES, AND THE ONE THING IT REFUSES TO DO

   It renders our own screen — the amount in rupees and what is about to
   happen — and then sends the customer to the bank's hosted payment page
   (HDFC SmartGateway) to actually authorise the payment. It never sees a UPI
   PIN, a card number, a CVV or a bank password, because it never asks for one:
   there is no input element in this file that could take a credential.

   AND IT NEVER DECIDES THAT A PAYMENT SUCCEEDED.
   When the customer comes back, this screen switches to "Payment Processing"
   and asks OUR server whether the booking has been confirmed. The answer comes
   from the server's own check with the gateway, or it does not come at all.

   UPI COLLECT IS NOT IMPLEMENTED AND CANNOT BE.
   NPCI withdrew it for merchant payments on 28 February 2026. There is no
   "enter your UPI ID" field anywhere in this file, and adding one would be
   both non-compliant and useless.
   =========================================================================== */

const JPay = (function () {
  'use strict';

  /* The seven states the screen can be in. Named rather than boolean-flagged so
     an impossible combination (processing AND failed) cannot be represented. */
  const STATE = {
    READY: 'ready',            // 1. Ready to Pay
    OPENING: 'opening',        // 2. Opening Payment
    PROCESSING: 'processing',  // 3. Payment Processing (backend confirming)
    SUCCESS: 'success',        // 4. Payment Successful
    FAILED: 'failed',          // 5. Payment Failed
    CANCELLED: 'cancelled',    // 6. Payment Cancelled
    PENDING: 'pending',        // 7. Payment Pending (taking longer than expected)
  };

  /* How long we keep asking our own server before telling the customer it is
     taking longer than usual. Not a timeout on the PAYMENT — the payment is
     the gateway's business and may still land; this is a timeout on the spinner. */
  const POLL_EVERY_MS = 2500;
  const POLL_FOR_MS = 90000;

  /* ---------------------------------------------------------------------
     Utilities
     --------------------------------------------------------------------- */
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
  }

  /** Minor units to a money string. INR (the default, and what every current
   *  product prices in) uses the ₹ symbol with Indian digit grouping; any other
   *  ISO currency the server reports is formatted in that currency rather than
   *  being mislabelled as rupees. */
  function rupees(minor, currency) {
    const value = Number(minor || 0) / 100;
    const cur = String(currency || 'INR').toUpperCase();
    try {
      if (cur === 'INR') {
        return '₹' + value.toLocaleString('en-IN', {
          minimumFractionDigits: 2, maximumFractionDigits: 2,
        });
      }
      return value.toLocaleString(undefined, {
        style: 'currency', currency: cur,
      });
    } catch {
      return (cur === 'INR' ? '₹' : cur + ' ') + value.toFixed(2);
    }
  }

  /** The hosted payment page this checkout sends the customer to, or ''.
   *
   *  HDFC SmartGateway: the server hands back `redirect_url`, HDFC's own
   *  `payment_links.web`, and the customer pays on HDFC's page ("Iframe
   *  Integration is not supported", per HDFC). */
  function hostedUrl(checkout) {
    const url = String((checkout && checkout.redirect_url) || '');
    /* The server already checked this is HDFC's https domain. Checked again
       here only for the scheme, so a bad value can never become a javascript:
       or http: navigation. */
    return /^https:\/\//i.test(url) ? url : '';
  }

  /** Who is processing the payment, for the one line that names them. */
  function processorName(checkout) {
    return (checkout && checkout.provider === 'hdfc') ? 'HDFC Bank SmartGateway' : 'our payment partner';
  }

  /* ---------------------------------------------------------------------
     Markup
     --------------------------------------------------------------------- */
  /* The payment screen drew its own five marks at three stroke weights
     (2.2, 2 and 2.6). They are jp-icons names now: the padlock beside "secure"
     here and the padlock in the footer's SSL badge are the same padlock. */
  const ic = (name, cls) =>
    (typeof JPIcon !== 'undefined') ? JPIcon.html(name, { className: cls || '' }) : '';

  function iconLock() { return ic('lock', 'jpay-ic-sm'); }

  /* Payment failure, per the spec: TriangleAlert, so a bare cross is not left
     to carry the whole outcome of a transaction on two strokes with no shape
     around it. (Success has its own larger, purpose-built mark — successMark()
     below — rather than a status-icon glyph.) */
  function iconCross() { return ic('triangleAlert', 'jpay-ic-lg'); }

  /* THE SUCCESS MARK. A large green disc with a bold white check, a soft glow
     halo and two layered rings. This is its OWN inline SVG rather than the
     shared circleCheckBig, because this one mark carries the whole outcome of a
     paid booking and wants to be unmistakably large and centred — bigger than
     any status icon elsewhere on the screen. The check stroke draws itself in
     (stroke-dasharray/offset in payment.css); the rings bloom out once. Reduced
     motion is handled entirely in CSS — the media query zeroes every animation
     here, so the mark is simply present, drawn and still. No emoji, no library
     icon: a shape built for this moment. */
  function successMark() {
    return `
      <div class="jpay-tick" role="img" aria-label="Payment successful">
        <span class="jpay-tick-halo" aria-hidden="true"></span>
        <span class="jpay-tick-ring jpay-tick-ring-1" aria-hidden="true"></span>
        <span class="jpay-tick-ring jpay-tick-ring-2" aria-hidden="true"></span>
        <span class="jpay-tick-disc" aria-hidden="true">
          <svg viewBox="0 0 52 52" fill="none" aria-hidden="true">
            <path class="jpay-tick-check" d="M15 27.5 L23 35.5 L38 18.5"
                  stroke="#fff" stroke-width="4.6"
                  stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
        </span>
      </div>`;
  }

  /* A short, light confetti burst — ONLY ever drawn from successView(), which
     is only reached when OUR SERVER has confirmed the booking. So the confetti
     is, by construction, impossible to show for a pending, failed or unverified
     payment. Pieces are plain spans the CSS animates and then removes from view;
     under prefers-reduced-motion the CSS hides them, so this spawns nothing a
     reduced-motion reader can perceive. It no-ops while a burst is still in the
     DOM (childElementCount), so a re-render cannot stack a second burst. */
  function spawnConfetti(root) {
    try {
      if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    } catch { /* if matchMedia is unavailable, fall through — the CSS still gates it */ }
    const layer = root.querySelector('[data-jpay-confetti]');
    if (!layer || layer.childElementCount) return;
    const colors = ['#16A34A', '#F5C451', '#0A2540', '#34D399', '#E63946'];
    const PIECES = 26;
    let html = '';
    for (let i = 0; i < PIECES; i++) {
      const left = Math.round((i / PIECES) * 100 + (Math.random() * 6 - 3));
      const delay = (Math.random() * 0.25).toFixed(2);
      const dur = (1.1 + Math.random() * 0.8).toFixed(2);
      const drift = Math.round(Math.random() * 60 - 30);
      const rot = Math.round(Math.random() * 360);
      const color = colors[i % colors.length];
      const round = i % 3 === 0 ? ' is-round' : '';
      html += `<span class="jpay-confetti-piece${round}" style="left:${left}%;`
        + `--jc-delay:${delay}s;--jc-dur:${dur}s;--jc-drift:${drift}px;--jc-rot:${rot}deg;`
        + `background:${color}"></span>`;
    }
    layer.innerHTML = html;
    /* Clear after the longest piece has landed, so a re-render never stacks a
       second burst and the DOM does not keep 26 dead spans around. */
    setTimeout(() => { try { layer.innerHTML = ''; } catch { /* gone */ } }, 2600);
  }

  function amountCard(s) {
    /* No amount when confirming a return from a hosted page: this screen was
       not handed one, and a ₹0.00 would be a figure nobody agreed to. */
    const amount = s.amountMinor == null ? '' : `
        <div class="jpay-amount-label">Amount payable</div>
        <div class="jpay-amount">${esc(rupees(s.amountMinor))}</div>`;
    return `
      <div class="jpay-amount-card">
        <div class="jpay-brand"><span class="jpay-brand-dot"></span>JackPots World Tours &amp; Travels</div>${amount}
        <div class="jpay-amount-sub">${esc(s.packageName || 'Tour package')}</div>
        ${s.bookingRef ? `<div class="jpay-ref">${esc(s.bookingRef)}</div>` : ''}
      </div>`;
  }

  /** The ready screen. Says only what is true of it: the customer is about to
   *  leave for the bank's page and choose a method there. */
  function readyView(s) {
    return `
      <div class="jpay">
        ${amountCard(s)}
        <h2 class="jpay-title">Complete your payment</h2>
        <p class="jpay-sub">You will be taken to ${esc(processorName(s.checkout))}'s secure
           payment page to pay by UPI, card or net banking, and brought back here
           afterwards. We never see your card details or UPI PIN.</p>
        ${s.error ? `<div class="jpay-error" role="alert">${esc(s.error)}</div>` : ''}
        <div class="jpay-actions">
          <button type="button" class="jpay-cta" data-jpay-pay>
            Pay ${esc(rupees(s.amountMinor))}
          </button>
        </div>
        <div class="jpay-secure">${iconLock()} Payments are processed securely by ${esc(processorName(s.checkout))}</div>
      </div>`;
  }

  function statusView(s) {
    const views = {
      [STATE.OPENING]: {
        cls: 'is-wait', icon: '<div class="jpay-spinner"></div>',
        h: 'Opening payment', p: 'Taking you to the secure checkout… Please do not refresh, close, or go back while your payment is being processed.',
      },
      [STATE.PROCESSING]: {
        cls: 'is-wait', icon: '<div class="jpay-spinner"></div>',
        h: 'Payment processing',
        p: 'We are confirming your payment with the bank. This usually takes a few '
           + 'seconds — please do not refresh, close, or use the browser Back '
           + 'button while your payment is being processed.',
      },
      [STATE.PENDING]: {
        cls: 'is-wait', icon: '<div class="jpay-spinner"></div>',
        h: 'Payment processing',
        p: 'This is taking longer than usual. Your payment may still be going through — '
           + 'we will confirm your booking as soon as the bank tells us. '
           + 'You can safely check My Trips in a few minutes.',
      },
      [STATE.CANCELLED]: {
        cls: 'is-bad', icon: iconCross(),
        h: 'Payment cancelled',
        p: s.error || ('You closed the payment window before it finished. '
           + 'Nothing has been charged and your booking is still held.'),
      },
      [STATE.FAILED]: {
        cls: 'is-bad', icon: iconCross(),
        h: 'Payment unsuccessful',
        p: s.error || 'The payment did not go through. Nothing has been charged.',
      },
    }[s.state];

    if (!views) return '';

    const retry = (s.state === STATE.FAILED || s.state === STATE.CANCELLED)
      ? `<div class="jpay-actions">
           <button type="button" class="jpay-cta" data-jpay-retry>Try payment again</button>
         </div>`
      : '';

    /* THE WAIT STATES WEAR THE BRANDED LOADER. Opening / processing / pending
       are the blocking, content-less moments the JackPots globe-and-plane was
       built for — the heading becomes its line, the reassurance its sub-line.
       The failed / cancelled states keep the plain cross, which is not a
       "loading" and should not spin a globe. Falls back to the original icon
       markup wherever jw-loader.js is not on the page, so nothing depends on it. */
    const isWait = views.cls === 'is-wait';
    const statusInner = (isWait && typeof JWLoader !== 'undefined')
      ? JWLoader.markup({ logo: false, text: views.h, sub: views.p })
      : `<div class="jpay-status-icon ${views.cls}">${views.icon}</div>
          <h3>${esc(views.h)}</h3>
          <p>${esc(views.p)}</p>`;

    return `
      <div class="jpay">
        ${amountCard(s)}
        <div class="jpay-status">
          ${statusInner}
        </div>
        ${retry}
      </div>`;
  }

  /** The only screen that may say the money arrived — and it is only reachable
   *  when OUR SERVER has said the booking is confirmed. */
  function successView(s) {
    return `
      <div class="jpay jpay-success">
        <div class="jpay-confetti" data-jpay-confetti aria-hidden="true"></div>
        <div class="jpay-status jpay-success-head">
          ${successMark()}
          <h3 class="jpay-success-title">Payment Successful!</h3>
          <p>Your booking has been confirmed and payment has been received successfully.</p>
        </div>
        <dl class="jpay-summary">
          <div class="jpay-summary-row"><dt>Booking ID</dt><dd>${esc(s.bookingRef || '—')}</dd></div>
          ${s.gatewayOrderId
            /* The payment gateway's order number. Present only once the server
               has verified the payment (it is returned for a captured payment
               only), so this row cannot appear before the money is confirmed. */
            ? `<div class="jpay-summary-row"><dt>Gateway order ID</dt><dd class="num">${esc(s.gatewayOrderId)}</dd></div>`
            : ''}
          <div class="jpay-summary-row"><dt>Package</dt><dd>${esc(s.packageName || '—')}</dd></div>
          <div class="jpay-summary-row"><dt>Amount paid</dt>${s.amountMinor == null
            /* Confirmed, but the verified figure has not come back yet. Say that
               honestly rather than omit the row or invent a number. */
            ? `<dd class="jpay-verifying">Confirming…</dd>`
            : `<dd class="num">${esc(rupees(s.amountMinor, s.currency))}</dd>`}</div>
          <div class="jpay-summary-row"><dt>Payment status</dt><dd class="is-paid">Paid Successfully</dd></div>
        </dl>
        <div class="jpay-actions">
          <button type="button" class="jpay-cta" data-jpay-done>View my trip</button>
        </div>
      </div>`;
  }

  /** DEMO MODE ONLY (the server's /payments/config says mode: "demo", which it
   *  never does on a deployed or live host). The same success layout, but it
   *  cannot say "Paid": no provider was opened and the booking is still
   *  pending on our server. It names no bank or gateway, because none took
   *  part. */
  function demoSuccessView(s) {
    return `
      <div class="jpay jpay-demo jpay-success">
        <div class="jpay-demo-tag">Demo payment</div>
        <div class="jpay-status jpay-success-head">
          ${successMark()}
          <h3 class="jpay-success-title">Payment successful</h3>
          <p>Your demo payment has been completed for this booking. No money was taken.</p>
        </div>
        <dl class="jpay-summary">
          <div class="jpay-summary-row"><dt>Booking reference</dt><dd>${esc(s.bookingRef || '—')}</dd></div>
          ${s.packageName ? `<div class="jpay-summary-row"><dt>Booking</dt><dd>${esc(s.packageName)}</dd></div>` : ''}
          ${s.methodLabel ? `<div class="jpay-summary-row"><dt>Payment method</dt><dd>${esc(s.methodLabel)}</dd></div>` : ''}
          ${s.amountMinor == null ? '' : `<div class="jpay-summary-row"><dt>Amount</dt><dd class="num">${esc(rupees(s.amountMinor))}</dd></div>`}
        </dl>
        <div class="jpay-actions">
          <button type="button" class="jpay-cta" data-jpay-done>Continue</button>
        </div>
      </div>`;
  }

  /** Draw the demo-complete screen and resolve when the traveller presses
   *  Continue. Touches nothing but `root`. */
  function demoComplete(root, opts) {
    return new Promise(resolve => {
      root.innerHTML = demoSuccessView({
        bookingRef: opts.bookingRef,
        packageName: opts.packageName,
        methodLabel: opts.methodLabel,
        amountMinor: opts.amountMinor,
      });
      if (typeof JPIcon !== 'undefined') JPIcon.mount(root);
      const done = root.querySelector('[data-jpay-done]');
      if (done) {
        done.addEventListener('click', () => { done.disabled = true; resolve(); });
        try { done.focus({ preventScroll: true }); } catch { /* old browsers */ }
      }
    });
  }

  function viewFor(s) {
    if (s.state === STATE.READY) return readyView(s);
    if (s.state === STATE.SUCCESS) return successView(s);
    return statusView(s);
  }

  /* ---------------------------------------------------------------------
     The screen
     --------------------------------------------------------------------- */
  /**
   * @param {HTMLElement} root       where to draw
   * @param {object} opts
   *   bookingRef, packageName, amountMinor  what is being paid
   *   checkout   {provider, order_id, amount, currency, key_id, options}
   *   pollStatus async () => 'confirmed' | 'pending' | 'cancelled'
   *   onDone     called when the customer leaves a terminal screen
   *   onRetry    async () => a FRESH checkout object, for Try again
   */
  function mount(root, opts) {
    const s = {
      state: STATE.READY,
      error: null,
      bookingRef: opts.bookingRef,
      packageName: opts.packageName,
      amountMinor: opts.amountMinor,
      /* ISO currency for the amount. Defaults to INR, which every current
         product prices in; the hosted-return path can replace it with the
         currency the server reports alongside the verified amount. */
      currency: opts.currency || 'INR',
      checkout: opts.checkout,
      /* The payment gateway's own order id. Filled from the server's reconcile
         answer in askServer() — and only for a captured payment — so it is
         shown on the success screen alongside our Booking ID, never before the
         money is verified and never from anything the browser supplied. */
      gatewayOrderId: opts.gatewayOrderId || null,
    };
    let pollTimer = null;
    let pollStartedAt = 0;

    /* The checkout callback payload, when the browser has one (it does not
       for a hosted page; kept so the server contract is unchanged). */
    let lastHandler = null;

    function render() {
      /* WHILE THE PROVIDER IS COMING UP, SHOW NOTHING.

         With autoOpen there is no ready screen and nothing useful to draw
         while the browser leaves for the payment page. Drawing our panel underneath would replace the
         traveller's page at precisely the moment they are deciding whether to
         trust it. The host is revealed again for what the provider cannot
         show: confirming, cancelled, failed, pending, success. */
      const quiet = !!opts.autoOpen
        && (s.state === STATE.READY || s.state === STATE.OPENING);
      if (opts.onChrome) opts.onChrome(!quiet);
      root.innerHTML = quiet ? '' : viewFor(s);
      /* HYDRATE THE ICONS WE JUST WROTE. JPIcon.html() returns markup; it is
         mount() that ARMS it — observing each .jpi so its entrance plays once,
         or marking it .jpi--static where motion is reduced. The lock on the
         ready screen and the alert on the failed screen both rely on this.
         (The success tick is NOT a .jpi — it is successMark()'s own inline SVG,
         drawn by CSS from the moment it is written, so it never depends on an
         observer resolving.) Before bind(), so any placeholder mount() replaces
         is in place before listeners attach; safe on every render, as mount()
         marks what it has already armed. */
      if (typeof JPIcon !== 'undefined') JPIcon.mount(root);
      /* The celebration, only on a server-confirmed success. successView() is
         the only caller that reaches here in SUCCESS state. */
      if (s.state === STATE.SUCCESS) spawnConfetti(root);
      bind();
    }

    function to(state, error) {
      s.state = state;
      s.error = error || null;
      render();
    }

    function bind() {
      const pay = root.querySelector('[data-jpay-pay]');
      if (pay) pay.addEventListener('click', () => { pay.disabled = true; openCheckout(); });
      const retry = root.querySelector('[data-jpay-retry]');
      if (retry) retry.addEventListener('click', () => { retry.disabled = true; restart(); });
      const done = root.querySelector('[data-jpay-done]');
      if (done && opts.onDone) done.addEventListener('click', () => opts.onDone());
    }

    async function restart() {
      to(STATE.OPENING);
      try {
        /* A retry asks the server for a checkout again. Because the request
           carries the same idempotency key, the server returns the order it
           already opened rather than a second one — so "Try again" cannot
           produce two orders for one booking. */
        s.checkout = await opts.onRetry();
        openCheckout();
      } catch (err) {
        to(STATE.FAILED, (err && err.message) || 'Could not restart the payment.');
      }
    }

    async function openCheckout() {
      to(STATE.OPENING);

      /* A HOSTED PAGE: LEAVE FOR IT. Nothing is decided on the way back
         either -- HDFC returns the browser to our server, which asks HDFC for
         the order's status and only then lands the customer on My Trips, where
         this screen polls reconcile. */
      const hosted = hostedUrl(s.checkout);
      if (hosted) {
        window.location.assign(hosted);
        return;
      }
      to(STATE.FAILED, 'We could not open the secure payment page. Please try again.');
    }

    /** The customer says it is done. We do not believe it yet — we ask our server.
     *
     *  This is the whole point of the design: the browser's word starts a
     *  question, it does not provide an answer. The answer arrives when the
     *  webhook has been verified server-side and the booking has moved. */
    function beginConfirming(handlerResponse) {
      /* Held for the poll below. A reload loses it, which is why the server
         treats every field as optional and reconciles the same way without it. */
      lastHandler = handlerResponse || null;
      to(STATE.PROCESSING);
      pollStartedAt = Date.now();
      clearTimeout(pollTimer);
      askServer();
    }

    async function askServer() {
      if (!opts.pollStatus) return;
      let status = 'pending';
      try {
        /* pollStatus may answer with a bare status string (the booking-flow
           callers, which already know the amount) OR an object
           {status, amountMinor, currency} (the hosted-return caller, which
           learns the verified amount only once the server confirms). Both are
           accepted so neither caller has to change in lock-step with the other. */
        const res = await opts.pollStatus(lastHandler);
        if (res && typeof res === 'object') {
          status = res.status || 'pending';
          /* Fill the amount ONLY if we were not already handed one up front —
             the provider echo passed to a booking-flow checkout always wins,
             and this never overwrites a known figure. The value is the server's
             authoritative amount; it is never derived from the URL. */
          if (res.amountMinor != null && s.amountMinor == null) {
            s.amountMinor = res.amountMinor;
            if (res.currency) s.currency = res.currency;
          }
          /* The gateway order id, when the server returned one — it does so
             only for a captured payment. Set once; never overwritten and never
             derived from the URL. */
          if (res.gatewayOrderId && !s.gatewayOrderId) {
            s.gatewayOrderId = res.gatewayOrderId;
          }
        } else {
          status = res || 'pending';
        }
      } catch {
        status = 'pending';   // a hiccup is not a failure
      }

      if (status === 'confirmed') { clearTimeout(pollTimer); to(STATE.SUCCESS); return; }
      if (status === 'cancelled') { clearTimeout(pollTimer); to(STATE.FAILED); return; }
      if (status === 'failed') {
        clearTimeout(pollTimer);
        to(STATE.FAILED, 'The payment did not go through. If any amount was deducted, '
          + 'the bank will return it automatically.');
        return;
      }

      if (Date.now() - pollStartedAt > POLL_FOR_MS) {
        /* Still not confirmed. NOT reported as a failure — the money may well
           have moved and the confirmation may be seconds away. Saying "failed"
           here would be the same lie as saying "paid", in the other direction. */
        if (s.state !== STATE.PENDING) to(STATE.PENDING);
        return;
      }
      pollTimer = setTimeout(askServer, POLL_EVERY_MS);
    }

    /* Back from a hosted page via the browser's Back button: the page comes
       out of the back/forward cache still saying "Opening payment". Put it back
       to the ready screen -- NOT "cancelled", because we do not know whether
       they paid before pressing Back; the server will say when asked. */
    window.addEventListener('pageshow', (e) => {
      if (!e.persisted || s.state !== STATE.OPENING) return;
      /* With autoOpen the ready screen is drawn as nothing, which would leave
         an invisible overlay over the page -- so say what happened instead. */
      if (opts.autoOpen) {
        to(STATE.CANCELLED, 'You left the payment page before it finished. If you did '
          + 'complete the payment, your booking will show as confirmed on My Trips shortly.');
      } else {
        to(STATE.READY);
      }
    });

    render();

    /* Returned from a hosted page: there is nothing to open, only a question
       for our server. Straight to confirming, with no handler payload -- the
       reconcile endpoint settles it from the provider either way. */
    if (opts.confirmOnly) { beginConfirming(null); }

    /* Straight to the provider. Only ever set by a Pay button on a list, where
       the traveller has already said what they want; the booking flow keeps the
       ready screen, because there it is the step rather than a repeat of one. */
    else if (opts.autoOpen) openCheckout();

    return {
      destroy() { clearTimeout(pollTimer); },
      state() { return s.state; },
    };
  }

  return { mount, demoComplete, STATE, rupees };
})();

if (typeof window !== 'undefined') window.JPay = JPay;
