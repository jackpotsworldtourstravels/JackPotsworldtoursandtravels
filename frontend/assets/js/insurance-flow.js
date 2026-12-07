'use strict';
/* Travel Insurance — customer flow.
   ============================================================================
   Search card → plan comparison → traveller details → payment → policy issued,
   all on /insurance. No insurer or payment gateway is connected yet:
     - plans come from the admin's Insurers & Plans (GET /api/insurance/plans, see
    loadPlans; INS_PLANS is the fallback) and premiums from insPremium();
     - "payment" takes no money (no gateway call);
     - the finished purchase IS saved for real: POST /api/customer/insurance/purchases
       stores it on the server, which returns the booking id and policy number,
       and the Admin Portal's Travel Insurance desk lists it from there.
       A signed-in customer's purchase is linked to their account.
   When the insurer integration lands, replace insPlansFor() and the payment
   step with the real calls; the screens need no other change.

   Renders into #mktRoot (insurance.html). Every class is `ins-`. */
(function () {
  /* Same rule as contact-enquiry.js: same-origin, except the static file-server
     ports used in local dev, which send API calls to the backend on 8000. */
  const API_BASE = (['localhost', '127.0.0.1'].includes(location.hostname)
                  && ['5500', '5501', '8420', '8425'].includes(location.port))
    ? 'http://127.0.0.1:8000' : '';
  const PURCHASE_URL = '/api/customer/insurance/purchases';
  /* One line on the payment step saying no money is taken. Set false only once
     a real gateway and insurer are connected. */
  const INS_SHOW_DEMO_NOTE = true;

  const DESTS = [
    { name: 'Thailand', region: 'Asia', factor: 1 },
    { name: 'United Arab Emirates', region: 'Middle East', factor: 1 },
    { name: 'Singapore', region: 'Asia', factor: 1 },
    { name: 'Malaysia', region: 'Asia', factor: 1 },
    { name: 'Indonesia (Bali)', region: 'Asia', factor: 1 },
    { name: 'Maldives', region: 'Asia', factor: 1.05 },
    { name: 'Vietnam', region: 'Asia', factor: 1 },
    { name: 'Sri Lanka', region: 'Asia', factor: 0.95 },
    { name: 'Japan', region: 'Asia', factor: 1.2 },
    { name: 'Schengen countries', region: 'Europe', factor: 1.45, schengen: true },
    { name: 'United Kingdom', region: 'Europe', factor: 1.5 },
    { name: 'Turkey', region: 'Europe', factor: 1.3 },
    { name: 'United States', region: 'Americas', factor: 2.1 },
    { name: 'Canada', region: 'Americas', factor: 2 },
    { name: 'Australia', region: 'Oceania', factor: 1.6 },
    { name: 'New Zealand', region: 'Oceania', factor: 1.6 },
  ];

  /* base = fixed part, day = per travel day, both per traveller in rupees. */
  let INS_PLANS = [
    { id: 'tata-ess', code: 'TATA', insurer: 'Tata AIG', name: 'Travel Guard Essential', cover: 50000, base: 290, day: 39, tag: '',
      perks: ['Cashless hospitalisation abroad', 'Checked-in baggage loss ₹15,000', 'Flight delay ₹3,000 (after 6 hours)'],
      more: { 'Trip cancellation': '₹25,000', 'Passport loss': '₹5,000', 'Personal accident': '₹5,00,000', 'Adventure sports': 'Not covered', 'Deductible': '$100', 'Schengen compliant': 'No' } },
    { id: 'icici-plus', code: 'ICICI', insurer: 'ICICI Lombard', name: 'Overseas Travel Plus', cover: 100000, base: 420, day: 64, tag: 'RECOMMENDED',
      perks: ['Cashless hospitalisation abroad', 'Trip cancellation ₹50,000', 'Passport loss ₹10,000'],
      more: { 'Checked-in baggage': '₹25,000', 'Flight delay': '₹5,000', 'Personal accident': '₹10,00,000', 'Adventure sports': 'Not covered', 'Deductible': '$50', 'Schengen compliant': 'Yes' } },
    { id: 'hdfc-gold', code: 'HDFC', insurer: 'HDFC ERGO', name: 'Explorer Gold', cover: 100000, base: 515, day: 84, tag: 'SCHENGEN COMPLIANT',
      perks: ['Cashless hospitalisation abroad', 'Adventure sports cover', 'Personal liability $25,000'],
      more: { 'Trip cancellation': '₹50,000', 'Checked-in baggage': '₹30,000', 'Passport loss': '₹10,000', 'Personal accident': '₹10,00,000', 'Deductible': 'Nil', 'Schengen compliant': 'Yes' } },
    { id: 'bajaj-max', code: 'BAJAJ', insurer: 'Bajaj Allianz', name: 'Travel Elite Max', cover: 250000, base: 690, day: 102, tag: 'HIGHEST COVER',
      perks: ['Cashless hospitalisation abroad', 'Trip cancellation ₹1,00,000', 'Home burglary while away ₹50,000'],
      more: { 'Checked-in baggage': '₹50,000', 'Flight delay': '₹10,000', 'Personal accident': '₹25,00,000', 'Adventure sports': 'Covered', 'Deductible': 'Nil', 'Schengen compliant': 'Yes' } },
    { id: 'tata-stu', code: 'TATA', insurer: 'Tata AIG', name: 'Student Guard', cover: 100000, base: 610, day: 22, tag: 'FOR STUDENTS', studentOnly: true,
      perks: ['Cashless hospitalisation abroad', 'Study interruption ₹2,00,000', 'Sponsor protection ₹5,00,000'],
      more: { 'Bail bond': '$1,000', 'Passport loss': '₹10,000', 'Personal accident': '₹10,00,000', 'Mental health cover': 'Covered', 'Deductible': '$100', 'Schengen compliant': 'Yes' } },
  ];

  const PROMOS = { JPSAFE25: { pct: 25, max: 2500, label: '25% off up to ₹2,500' }, FIRSTTRIP: { pct: 10, max: 1000, label: '10% off up to ₹1,000' } };
  const GST = 0.18;
  const MAX_PAX = 9;

  const $ = (s, r = document) => r.querySelector(s);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const inr = n => '₹' + Math.round(n).toLocaleString('en-IN');
  const usd = n => '$' + Number(n).toLocaleString('en-IN');
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const parse = s => { const [y, m, d] = String(s).split('-').map(Number); return new Date(y, m - 1, d); };
  const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
  const fmtShort = s => { const d = parse(s); return `${String(d.getDate()).padStart(2, '0')} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`; };
  const tripDays = (a, b) => Math.max(1, Math.round((parse(b) - parse(a)) / 86400000) + 1);
  const ICON_OK = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#0b6b4a" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6L9 17l-5-5"/></svg>';

  const today = new Date(); today.setHours(0, 0, 0, 0);
  const auth = (typeof getStoredAuth === 'function' && getStoredAuth()) || {};

  const S = {
    step: 'search', trip: 'single', planType: 'regular',
    dest: 'Thailand', start: iso(addDays(today, 7)), end: iso(addDays(today, 11)), pax: 1,
    destOpen: false, destQuery: '', searchErr: '',
    insurerFilter: new Set(), coverFilter: '', schengenOnly: false, sort: 'rec', openMore: '',
    planId: '', travellers: [], contact: { mobile: '', email: '', city: '' }, errors: {},
    promo: 'JPSAFE25', promoMsg: '', pay: 'upi', paying: false, booking: null,
  };

  /* ARRIVING FROM THE LANDING PAGE'S CARD (?plan=&destination=&start=&end=&travellers=).
     Only values this form can hold are taken: a destination it lists, dates
     that are not in the past (the end no earlier than the start) and a
     traveller count within MAX_PAX. Anything else keeps the default. */
  try {
    const qs = new URLSearchParams(location.search);
    if (/annual/i.test(qs.get('plan') || '')) S.trip = 'annual';
    const want = (qs.get('destination') || '').trim().toLowerCase();
    const hit = want && DESTS.find(d => d.name.toLowerCase() === want);
    if (hit) S.dest = hit.name;
    const okDay = v => /^\d{4}-\d{2}-\d{2}$/.test(v || '') && parse(v) >= today;
    const start = qs.get('start'), end = qs.get('end');
    if (okDay(start)) S.start = start;
    if (okDay(end) && parse(end) >= parse(S.start)) S.end = end;
    else if (parse(S.end) < parse(S.start)) S.end = S.start;
    const n = parseInt(qs.get('travellers'), 10);
    if (n >= 1) S.pax = Math.min(MAX_PAX, n);
  } catch (e) { /* keep the defaults */ }

  /* ---------------- pricing ---------------- */
  function destInfo() { return DESTS.find(d => d.name === S.dest) || { name: S.dest, region: '', factor: 1.2 }; }
  function insPremium(plan) {
    const days = S.trip === 'annual' ? 365 : tripDays(S.start, S.end);
    let per = S.trip === 'annual' ? (plan.base + plan.day * 30) * 3.2 : plan.base + plan.day * days;
    per *= destInfo().factor;
    if (S.planType === 'student' && !plan.studentOnly) per *= 0.9;
    return Math.round(per / 1) ;
  }
  function insPlansFor() {
    return INS_PLANS.filter(p => (S.planType === 'student' ? true : !p.studentOnly));
  }
  function quote() {
    const plan = INS_PLANS.find(p => p.id === S.planId) || insPlansFor()[0];
    const per = insPremium(plan);
    const base = per * S.pax;
    const promo = PROMOS[S.promo];
    const discount = promo ? Math.min(base * promo.pct / 100, promo.max) : 0;
    const gst = (base - discount) * GST;
    return { plan, per, base, discount, gst, total: base - discount + gst };
  }

  /* ---------------- shell ---------------- */
  const root = $('#mktRoot');
  if (!root) return;
  root.classList.add('ins');

  function stepper() {
    const order = ['plans', 'travellers', 'pay', 'done'];
    const labels = ['Choose plan', 'Traveller details', 'Payment', 'Policy issued'];
    const at = order.indexOf(S.step);
    return `<nav class="ins-stepper" aria-label="Booking progress"><ol>${labels.map((l, i) =>
      `<li class="${i < at ? 'is-done' : i === at ? 'is-on' : ''}"${i === at ? ' aria-current="step"' : ''}><i>${i < at ? '✓' : i + 1}</i>${l}</li>`).join('')}</ol></nav>`;
  }

  function render(focusSel) {
    let html = '';
    if (S.step === 'search') html = viewSearch();
    else html = stepper() + (S.step === 'plans' ? viewPlans() : S.step === 'travellers' ? viewTravellers() : S.step === 'pay' ? viewPay() : viewDone());
    root.innerHTML = html;
    if (focusSel) { const el = $(focusSel, root); if (el) el.focus(); }
  }
  function go(step) {
    S.step = step;
    render();
    window.scrollTo({ top: 0, behavior: 'smooth' });
    const h = $('h1', root); if (h && step !== 'search') { h.setAttribute('tabindex', '-1'); h.focus({ preventScroll: true }); }
  }

  /* ---------------- 1. search ---------------- */
  function viewSearch() {
    const s = parse(S.start), e = parse(S.end);
    const dests = DESTS.filter(d => !S.destQuery || d.name.toLowerCase().includes(S.destQuery.toLowerCase()));
    const minEnd = S.start;
    return `
    <section class="ins-hero"><div class="ins-wrap">
      <p class="ins-hero__kicker">TRAVEL INSURANCE</p>
      <h1>International travel + medical insurance</h1>
      <p>Visa-compliant plans from trusted insurers. Download your policy the moment you pay.</p>
    </div></section>
    <div class="ins-wrap ins-card">
      <form class="ins-search" id="insSearch" novalidate>
        <div class="ins-search__top">
          <button type="button" class="ins-radio" data-act="trip" data-v="single" aria-pressed="${S.trip === 'single'}">Single Trip</button>
          <button type="button" class="ins-radio" data-act="trip" data-v="annual" aria-pressed="${S.trip === 'annual'}">Annual Multi Trip <span class="ins-new">NEW</span></button>
          <div class="ins-offer"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#c9482f" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 15l6-6"/><circle cx="9.5" cy="9.5" r="1"/><circle cx="14.5" cy="14.5" r="1"/><circle cx="12" cy="12" r="10"/></svg><span>Use code <b>JPSAFE25</b> for 25% off your premium</span></div>
        </div>
        <div class="ins-fields">
          <div class="ins-field">
            <button type="button" class="ins-field__btn" data-act="dest-toggle" aria-expanded="${S.destOpen}" aria-haspopup="listbox">
              <span class="ins-field__label">Travelling to ▾</span>
              <span class="ins-field__value">${esc(S.dest)}</span>
              <span class="ins-field__sub">${esc(destInfo().region || 'Destination')}${destInfo().schengen ? ' · 29 countries' : ' · 1 country'}</span>
            </button>
            ${S.destOpen ? `<div class="ins-dd" role="dialog" aria-label="Choose destination">
              <label><span class="ins-eyebrow" style="display:block;margin-bottom:6px">Search country</span><input id="insDestQ" type="search" value="${esc(S.destQuery)}" placeholder="e.g. Japan" autocomplete="off"></label>
              <div role="listbox" aria-label="Destinations">${dests.map(d => `<button type="button" role="option" aria-selected="${d.name === S.dest}" class="ins-dd__opt" data-act="dest" data-v="${esc(d.name)}">${esc(d.name)}<span>${esc(d.region)}</span></button>`).join('') || '<p class="ins-muted" style="padding:8px 12px;margin:0;font-size:13px">No match. Our team can still quote it: call +91 40 4812 6600.</p>'}</div>
            </div>` : ''}
          </div>
          <label class="ins-field">
            <span class="ins-field__label">Start date ▾</span>
            <span class="ins-field__value"><b>${String(s.getDate()).padStart(2, '0')}</b> <small>${MONTHS[s.getMonth()]} '${String(s.getFullYear()).slice(2)}</small></span>
            <span class="ins-field__sub">${DAYS[s.getDay()]}</span>
            <input class="ins-date" type="date" data-act="start" value="${S.start}" min="${iso(today)}" aria-label="Start date">
          </label>
          <label class="ins-field">
            <span class="ins-field__label">${S.trip === 'annual' ? 'Cover until' : 'End date ▾'}</span>
            ${S.trip === 'annual'
              ? `<span class="ins-field__value"><b>${String(addDays(s, 364).getDate()).padStart(2, '0')}</b> <small>${MONTHS[addDays(s, 364).getMonth()]} '${String(addDays(s, 364).getFullYear()).slice(2)}</small></span><span class="ins-field__sub">1 year · trips up to 45 days each</span>`
              : `<span class="ins-field__value"><b>${String(e.getDate()).padStart(2, '0')}</b> <small>${MONTHS[e.getMonth()]} '${String(e.getFullYear()).slice(2)}</small></span><span class="ins-field__sub">${DAYS[e.getDay()]} · ${tripDays(S.start, S.end)} days</span>
            <input class="ins-date" type="date" data-act="end" value="${S.end}" min="${minEnd}" aria-label="End date">`}
          </label>
          <div class="ins-field">
            <span class="ins-field__label" id="insPaxLbl">No. of travellers</span>
            <div class="ins-counter" role="group" aria-labelledby="insPaxLbl">
              <button type="button" data-act="dec" aria-label="Remove a traveller" ${S.pax <= 1 ? 'disabled' : ''}>−</button>
              <b aria-live="polite">${S.pax}</b>
              <button type="button" data-act="inc" aria-label="Add a traveller" ${S.pax >= MAX_PAX ? 'disabled' : ''}>+</button>
              <span>${S.pax === 1 ? 'Traveller' : 'Travellers'}</span>
            </div>
            <span class="ins-field__sub">Age: 6 months to 70 years</span>
          </div>
        </div>
        <div class="ins-plantype">
          <span class="ins-eyebrow" style="margin-right:6px">Type of plan</span>
          <button type="button" class="ins-radio" data-act="ptype" data-v="regular" aria-pressed="${S.planType === 'regular'}">Regular</button>
          <button type="button" class="ins-radio" data-act="ptype" data-v="student" aria-pressed="${S.planType === 'student'}">Student</button>
        </div>
        ${S.searchErr ? `<p class="ins-err-line" role="alert">${esc(S.searchErr)}</p>` : ''}
      </form>
      <div class="ins-cta"><button type="submit" form="insSearch" class="ins-btn ins-btn--primary">EXPLORE PLANS</button></div>
    </div>
    <div class="ins-wrap ins-below">
      <div class="ins-trust">
        <div class="ins-trust__pts"><span>${ICON_OK}Cashless hospitalisation worldwide</span><span>${ICON_OK}Schengen visa compliant plans</span><span>${ICON_OK}24×7 emergency assistance</span></div>
        <div class="ins-partners">Partner insurers <span>Tata AIG</span><span>ICICI Lombard</span><span>Bajaj Allianz</span><span>HDFC ERGO</span></div>
      </div>
      <section><h2 class="ins-h2">What your plan covers</h2><div class="ins-grid3">
        <div class="ins-tile"><h3>Medical cover</h3><p>Hospital bills, doctor visits and emergency evacuation abroad, settled directly with the hospital.</p></div>
        <div class="ins-tile"><h3>Trip cover</h3><p>Trip cancellation, flight delays, lost checked-in baggage and a lost passport.</p></div>
        <div class="ins-tile"><h3>On-trip help</h3><p>One number to call for ambulances, tele-consultation and passport replacement, any time of day.</p></div>
      </div></section>
      <section><h2 class="ins-h2">How to make a claim</h2><ol class="ins-grid4">
        <li class="ins-tile"><div class="ins-num">01</div><p>Read the policy terms we email with your policy.</p></li>
        <li class="ins-tile"><div class="ins-num">02</div><p>Call the insurer helpline printed on your emergency card.</p></li>
        <li class="ins-tile"><div class="ins-num">03</div><p>Upload the bills and documents the insurer asks for.</p></li>
        <li class="ins-tile"><div class="ins-num">04</div><p>The approved amount is paid into your bank account.</p></li>
      </ol></section>
      <section class="ins-faq"><h2 class="ins-h2">Questions travellers ask</h2>
        <details><summary>Is travel insurance mandatory for a Schengen visa?</summary><p>Yes. Schengen embassies ask for at least €30,000 of medical cover valid in every Schengen country for your whole stay. Plans marked Schengen compliant meet this.</p></details>
        <details><summary>Can I buy a policy after I have left India?</summary><p>No. The policy must be bought while you are in India and before your trip starts.</p></details>
        <details><summary>Are pre-existing illnesses covered?</summary><p>Most plans cover them only in a life-threatening emergency. Declare any condition on the traveller details screen so the insurer can confirm.</p></details>
        <details><summary>How do I cancel my policy?</summary><p>Before the start date you get a full refund less ₹250. Write to insurance@jackpotsworldtours.com or open the booking in My Trips.</p></details>
      </section>
    </div>`;
  }

  /* ---------------- 2. plans ---------------- */
  function filteredPlans() {
    let rows = insPlansFor().map(p => ({ ...p, per: insPremium(p) }));
    if (S.insurerFilter.size) rows = rows.filter(p => S.insurerFilter.has(p.insurer));
    if (S.coverFilter === 'lo') rows = rows.filter(p => p.cover <= 50000);
    if (S.coverFilter === 'mid') rows = rows.filter(p => p.cover > 50000 && p.cover <= 100000);
    if (S.coverFilter === 'hi') rows = rows.filter(p => p.cover > 100000);
    if (S.schengenOnly || destInfo().schengen) rows = rows.filter(p => p.more['Schengen compliant'] === 'Yes');
    if (S.sort === 'price') rows.sort((a, b) => a.per - b.per);
    if (S.sort === 'cover') rows.sort((a, b) => b.cover - a.cover);
    return rows;
  }
  function viewPlans() {
    const rows = filteredPlans();
    const insurers = [...new Set(insPlansFor().map(p => p.insurer))];
    const dateLine = S.trip === 'annual' ? `${fmtShort(S.start)} · 1 year` : `${fmtShort(S.start)} – ${fmtShort(S.end)}`;
    return `<div class="ins-wrap ins-page">
      <h1 class="ins-h2" style="margin-bottom:14px">Plans for ${esc(S.dest)}</h1>
      <div class="ins-bar">
        <div class="ins-bar__facts"><span><span>Dates</span><b>${dateLine}</b></span><span><span>Travellers</span><b>${S.pax}</b></span><span><span>Plan</span><b>${S.trip === 'annual' ? 'Annual multi trip' : 'Single trip'} · ${S.planType === 'student' ? 'Student' : 'Regular'}</b></span></div>
        <button type="button" class="ins-btn ins-btn--light" data-act="go" data-v="search">Modify search</button>
      </div>
      <div class="ins-split">
        <aside class="ins-side" aria-label="Filters">
          <div style="display:flex;justify-content:space-between;align-items:center"><b>Filters</b><button type="button" class="ins-link" data-act="clear-filters">Clear all</button></div>
          <fieldset><legend>Insurer</legend>${insurers.map(n => `<label><input type="checkbox" data-act="f-ins" value="${esc(n)}" ${S.insurerFilter.has(n) ? 'checked' : ''}>${esc(n)}</label>`).join('')}</fieldset>
          <fieldset><legend>Medical cover</legend>
            <label><input type="radio" name="insCov" data-act="f-cov" value="" ${!S.coverFilter ? 'checked' : ''}>Any amount</label>
            <label><input type="radio" name="insCov" data-act="f-cov" value="lo" ${S.coverFilter === 'lo' ? 'checked' : ''}>Up to $50,000</label>
            <label><input type="radio" name="insCov" data-act="f-cov" value="mid" ${S.coverFilter === 'mid' ? 'checked' : ''}>$50,000 – $1,00,000</label>
            <label><input type="radio" name="insCov" data-act="f-cov" value="hi" ${S.coverFilter === 'hi' ? 'checked' : ''}>Above $1,00,000</label>
          </fieldset>
          <label><input type="checkbox" data-act="f-sch" ${S.schengenOnly || destInfo().schengen ? 'checked' : ''} ${destInfo().schengen ? 'disabled' : ''}>Schengen visa compliant only</label>
        </aside>
        <div class="ins-main">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
            <p style="margin:0;font-size:14px;color:#44506a" aria-live="polite"><b style="color:var(--ins-ink)">${rows.length} plan${rows.length === 1 ? '' : 's'}</b> · prices are for all ${S.pax} traveller${S.pax === 1 ? '' : 's'}, before GST</p>
            <label style="font-size:13px;font-weight:600;display:flex;gap:8px;align-items:center">Sort by <select data-act="sort" style="padding:8px 10px;border:1.5px solid var(--ins-line-2);border-radius:8px;font-size:13px"><option value="rec" ${S.sort === 'rec' ? 'selected' : ''}>Recommended</option><option value="price" ${S.sort === 'price' ? 'selected' : ''}>Price: low to high</option><option value="cover" ${S.sort === 'cover' ? 'selected' : ''}>Cover: highest first</option></select></label>
          </div>
          ${rows.length ? rows.map(planCard).join('') : `<div class="ins-empty"><h2 class="ins-h2">No plans match these filters</h2><button type="button" class="ins-btn ins-btn--ghost" data-act="clear-filters">Clear filters</button></div>`}
        </div>
      </div>
    </div>`;
  }
  function planCard(p) {
    const open = S.openMore === p.id;
    return `<article class="ins-plan${S.planId === p.id ? ' is-sel' : ''}">
      <div class="ins-plan__id">${p.tag ? `<span class="ins-tag">${esc(p.tag)}</span>` : ''}
        <div class="ins-plan__ins">${esc(p.insurer)}</div><h2 class="ins-plan__name" style="margin:2px 0 0">${esc(p.name)}</h2>
        <div class="ins-plan__cov">Medical cover <b style="color:var(--ins-ink)">${usd(p.cover)}</b></div></div>
      <ul class="ins-perks">${p.perks.map(k => `<li>${ICON_OK}${esc(k)}</li>`).join('')}</ul>
      <div class="ins-plan__buy">
        <div class="ins-plan__price">${inr(p.per * S.pax)}</div>
        <div class="ins-plan__note">${inr(p.per)} per traveller + GST</div>
        <button type="button" class="ins-btn ins-btn--primary" data-act="select" data-v="${p.id}">Select plan</button>
        <button type="button" class="ins-link" data-act="more" data-v="${p.id}" aria-expanded="${open}">${open ? 'Hide' : 'View'} all benefits</button>
      </div>
      ${open ? `<div class="ins-plan__more">${Object.entries(p.more).map(([k, v]) => `<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('')}</div>` : ''}
    </article>`;
  }

  /* ---------------- 3. travellers ---------------- */
  function ensureTravellers() {
    while (S.travellers.length < S.pax) S.travellers.push({ name: S.travellers.length === 0 && auth.name ? auth.name : '', dob: '', gender: '', passport: '', nominee: '', relation: 'Spouse', ped: false });
    S.travellers.length = S.pax;
  }
  function inp(key, label, val, attrs = '') {
    const err = S.errors[key];
    return `<label class="ins-in${err ? ' has-err' : ''}">${label}<input data-k="${key}" value="${esc(val)}" ${attrs} ${err ? `aria-invalid="true" aria-describedby="e-${key}"` : ''}>${err ? `<em id="e-${key}">${esc(err)}</em>` : ''}</label>`;
  }
  function sel(key, label, val, opts) {
    const err = S.errors[key];
    return `<label class="ins-in${err ? ' has-err' : ''}">${label}<select data-k="${key}" ${err ? `aria-invalid="true" aria-describedby="e-${key}"` : ''}>${opts.map(o => `<option value="${esc(o[0])}" ${o[0] === val ? 'selected' : ''}>${esc(o[1])}</option>`).join('')}</select>${err ? `<em id="e-${key}">${esc(err)}</em>` : ''}</label>`;
  }
  function viewTravellers() {
    ensureTravellers();
    const maxDob = iso(addDays(today, -183));
    const minDob = iso(new Date(today.getFullYear() - 70, today.getMonth(), today.getDate()));
    return `<div class="ins-wrap ins-page"><div class="ins-split" style="margin-top:0">
      <form class="ins-main" id="insTrav" novalidate>
        <h1 class="ins-h2" style="margin:0">Traveller details</h1>
        <p style="margin:-6px 0 0;font-size:14px;color:#44506a">Enter each name exactly as printed on the passport. The policy is issued in these names.</p>
        ${Object.keys(S.errors).length ? `<p class="ins-err-line" role="alert" style="margin:0">Check the ${Object.keys(S.errors).length} highlighted field${Object.keys(S.errors).length === 1 ? '' : 's'} below.</p>` : ''}
        ${S.travellers.map((t, i) => `<section class="ins-sec"><h2>Traveller ${i + 1}<small>${i === 0 ? 'Primary traveller' : ''}</small></h2>
          <div class="ins-form">
            ${inp(`t${i}.name`, 'Full name', t.name, 'autocomplete="name" placeholder="As on passport"')}
            ${inp(`t${i}.dob`, 'Date of birth', t.dob, `type="date" min="${minDob}" max="${maxDob}"`)}
            ${sel(`t${i}.gender`, 'Gender', t.gender, [['', 'Select'], ['Male', 'Male'], ['Female', 'Female'], ['Other', 'Other']])}
            ${inp(`t${i}.passport`, 'Passport number', t.passport, 'placeholder="e.g. N4829137" maxlength="8" style="text-transform:uppercase"')}
            ${inp(`t${i}.nominee`, 'Nominee name', t.nominee, 'placeholder="Nominee full name"')}
            ${sel(`t${i}.relation`, 'Nominee relation', t.relation, [['Spouse', 'Spouse'], ['Parent', 'Parent'], ['Child', 'Child'], ['Sibling', 'Sibling'], ['Other', 'Other']])}
          </div>
          <label class="ins-check"><input type="checkbox" data-k="t${i}.ped" ${t.ped ? 'checked' : ''}>This traveller has a pre-existing medical condition</label>
        </section>`).join('')}
        <section class="ins-sec"><h2>Contact details<small>Your policy and updates are sent here</small></h2><div class="ins-form">
          ${inp('c.mobile', 'Mobile number', S.contact.mobile, 'type="tel" autocomplete="tel" placeholder="+91 98480 22671"')}
          ${inp('c.email', 'Email', S.contact.email, 'type="email" autocomplete="email" placeholder="you@example.com"')}
          ${inp('c.city', 'City', S.contact.city, 'autocomplete="address-level2" placeholder="e.g. Hyderabad"')}
        </div></section>
        <div class="ins-actions">
          <button type="button" class="ins-btn ins-btn--ghost" data-act="go" data-v="plans">Back to plans</button>
          <button type="submit" class="ins-btn ins-btn--primary">Continue to payment</button>
        </div>
      </form>
      ${summary(true)}
    </div></div>`;
  }
  function validateTravellers() {
    const e = {};
    S.travellers.forEach((t, i) => {
      if (!/^[A-Za-z][A-Za-z .'-]{1,}\s+[A-Za-z .'-]+$/.test(t.name.trim())) e[`t${i}.name`] = 'Enter first and last name';
      if (!t.dob) e[`t${i}.dob`] = 'Enter date of birth';
      else {
        const age = (today - parse(t.dob)) / (365.25 * 86400000);
        if (age < 0.5 || age > 70) e[`t${i}.dob`] = 'Age must be 6 months to 70 years';
      }
      if (!t.gender) e[`t${i}.gender`] = 'Select gender';
      if (!/^[A-Z][0-9]{7}$/.test(t.passport.trim().toUpperCase())) e[`t${i}.passport`] = 'One letter then 7 digits, e.g. N4829137';
      if (t.nominee.trim().length < 3) e[`t${i}.nominee`] = 'Enter nominee name';
    });
    if (!/^(\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}$/.test(S.contact.mobile.trim())) e['c.mobile'] = 'Enter a 10-digit Indian mobile number';
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(S.contact.email.trim())) e['c.email'] = 'Enter a valid email';
    if (S.contact.city.trim().length < 2) e['c.city'] = 'Enter your city';
    S.errors = e;
    return !Object.keys(e).length;
  }

  /* ---------------- summary card ---------------- */
  function summary(withPromo) {
    const q = quote();
    const promo = PROMOS[S.promo];
    return `<aside class="ins-sum" aria-label="Price summary">
      <b style="font-size:16px">Your plan</b>
      <div class="ins-sum__box"><span style="font-weight:700">${esc(q.plan.insurer)}</span><b>${esc(q.plan.name)}</b>
        <span>Medical cover ${usd(q.plan.cover)}</span><span>${esc(S.dest)} · ${S.trip === 'annual' ? '1 year' : `${fmtShort(S.start)} – ${fmtShort(S.end)}`}</span><span>${S.pax} traveller${S.pax === 1 ? '' : 's'}</span></div>
      <div class="ins-sum__rows">
        <div><span>Base premium</span><span>${inr(q.base)}</span></div>
        ${q.discount ? `<div class="is-off"><span>${esc(S.promo)} discount</span><span>− ${inr(q.discount)}</span></div>` : ''}
        <div><span>GST 18%</span><span>${inr(q.gst)}</span></div>
        <div class="is-total"><span>Total</span><span>${inr(q.total)}</span></div>
      </div>
      ${withPromo ? `<form class="ins-promo" id="insPromo"><label style="flex:1;display:flex"><span class="ins-eyebrow" style="position:absolute;left:-9999px">Promo code</span><input id="insPromoIn" value="${esc(S.promo)}" placeholder="Promo code"></label><button class="ins-btn ins-btn--ghost" style="padding:10px 14px">${promo ? 'Change' : 'Apply'}</button></form>
      ${S.promoMsg ? `<p class="ins-promo-msg ${promo ? 'ok' : 'bad'}" role="status">${esc(S.promoMsg)}</p>` : promo ? `<p class="ins-promo-msg ok">${esc(promo.label)} applied</p>` : ''}` : ''}
      <p class="ins-fine">Policy issued by ${esc(q.plan.insurer)}. JackPots World Tours &amp; Travels is the booking agent.</p>
    </aside>`;
  }

  /* ---------------- 4. payment ---------------- */
  function viewPay() {
    const q = quote();
    const tabs = [['upi', 'UPI'], ['card', 'Credit / Debit card'], ['net', 'Net banking'], ['wallet', 'JackPots Wallet']];
    let body = '';
    if (S.pay === 'upi') body = `<div class="ins-form" style="grid-template-columns:1fr"><label class="ins-in">UPI ID<input id="insUpi" placeholder="yourname@okhdfcbank" autocomplete="off"></label></div><p style="margin:0;font-size:13px;color:#44506a">You will get a payment request in your UPI app. Approve it within 5 minutes.</p>`;
    if (S.pay === 'card') body = `<div class="ins-form"><label class="ins-in" style="grid-column:span 2">Card number<input inputmode="numeric" placeholder="XXXX XXXX XXXX XXXX" autocomplete="cc-number"></label><label class="ins-in">Expiry<input placeholder="MM / YY" autocomplete="cc-exp"></label><label class="ins-in">CVV<input placeholder="3 digits" inputmode="numeric" autocomplete="cc-csc"></label></div>`;
    if (S.pay === 'net') body = `<div class="ins-form" style="grid-template-columns:1fr"><label class="ins-in">Your bank<select><option>HDFC Bank</option><option>State Bank of India</option><option>ICICI Bank</option><option>Axis Bank</option><option>Kotak Mahindra Bank</option></select></label></div>`;
    if (S.pay === 'wallet') body = `<p style="margin:0;font-size:14px">Pay ${inr(q.total)} from your JackPots Wallet. Any shortfall is charged to your saved card.</p>`;
    return `<div class="ins-wrap ins-page"><div class="ins-split" style="margin-top:0">
      <div class="ins-main">
        <h1 class="ins-h2" style="margin:0">Payment</h1>
        <div class="ins-pay">
          <div class="ins-pay__tabs" role="tablist" aria-label="Payment method">${tabs.map(([id, l]) => `<button type="button" role="tab" aria-selected="${S.pay === id}" data-act="paym" data-v="${id}">${l}</button>`).join('')}</div>
          <div class="ins-pay__body" role="tabpanel">
            ${body}
            ${q.discount ? `<div class="ins-ok">${ICON_OK}Code ${esc(S.promo)} applied. You save ${inr(q.discount)}.</div>` : ''}
            <label class="ins-check" style="margin:0;font-weight:500;color:#44506a"><input type="checkbox" id="insAgree">I confirm every traveller is an Indian resident starting the trip from India, and I agree to the policy wording and declarations.</label>
            <p class="ins-err-line" id="insPayErr" role="alert" style="margin:0" hidden></p>
            ${S.paying ? `<div class="ins-processing" role="status"><span class="ins-spin" aria-hidden="true"></span>Confirming payment with your bank…</div>`
              : `<button type="button" class="ins-btn ins-btn--primary" data-act="pay" style="align-self:flex-start;padding:15px 34px;font-size:16px;font-weight:800">Pay ${inr(q.total)}</button>`}
            <div style="font-size:12px;color:var(--ins-muted)">Secured payment · 256-bit encryption</div>
            ${INS_SHOW_DEMO_NOTE ? '<p class="ins-demo">Demo mode: no money is taken and no real policy is issued until the insurer integration is live.</p>' : ''}
          </div>
        </div>
        <button type="button" class="ins-link" data-act="go" data-v="travellers" style="align-self:flex-start">← Edit traveller details</button>
      </div>
      ${summary(false)}
    </div></div>`;
  }
  function purchasePayload(q) {
    const r = n => Math.round(n);
    const base = r(q.base), discount = r(q.discount), gst = r(q.gst);
    const end = S.trip === 'annual' ? iso(addDays(parse(S.start), 364)) : S.end;
    return {
      trip_type: S.trip, plan_type: S.planType, destination: S.dest, start_date: S.start, end_date: end,
      email: S.contact.email.trim(), mobile: S.contact.mobile.trim(), city: S.contact.city.trim() || null,
      travellers: S.travellers.map(t => ({
        full_name: t.name.trim(), date_of_birth: t.dob || null,
        gender: { Male: 'M', Female: 'F', Other: 'Other' }[t.gender] || null,
        passport_number: t.passport.trim().toUpperCase() || null,
        nominee_name: t.nominee.trim() || null, nominee_relation: t.relation || null,
        pre_existing_condition: !!t.ped,
      })),
      insurer: q.plan.insurer, plan_name: q.plan.name, sum_insured: usd(q.plan.cover),
      base_premium: base, discount, gst, total_premium: base - discount + gst,
      promo_code: discount ? S.promo : null,
      payment_method: { upi: 'upi', card: 'card', net: 'netbanking', wallet: 'wallet' }[S.pay],
    };
  }
  function apiError(err) {
    const d = err && err.response && err.response.data && err.response.data.detail;
    if (Array.isArray(d) && d.length) return String(d[0].msg || '').replace(/^Value error, /, '');
    if (typeof d === 'string') return d;
    if (err && err.response && err.response.status === 429) return 'Too many attempts. Please wait a minute and try again.';
    return 'We could not reach our server. Check your connection and try again.';
  }
  async function completePayment() {
    const q = quote();
    const body = purchasePayload(q);
    const access = localStorage.getItem('jpc_access');
    const headers = access ? { Authorization: `Bearer ${access}` } : {};
    try {
      const { data } = await axios.post(`${API_BASE}${PURCHASE_URL}`, body, { headers });
      S.booking = {
        id: data.booking_reference, ref: data.enquiry_reference, token: data.download_token,
        policyNo: data.policy_number, txn: data.payment_reference,
        insurer: q.plan.insurer, plan: q.plan.name, cover: usd(q.plan.cover),
        dest: S.dest, start: body.start_date, end: body.end_date,
        travellers: body.travellers.map(t => ({ name: t.full_name })),
        contact: { ...S.contact }, total: body.total_premium,
        method: { upi: 'UPI', card: 'Card', net: 'Net banking', wallet: 'Wallet' }[S.pay],
      };
      S.paying = false;
      go('done');
    } catch (err) {
      S.paying = false;
      render();
      const el = $('#insPayErr');
      if (el) { el.textContent = apiError(err); el.hidden = false; }
    }
  }

  /* ---------------- 5. done ---------------- */
  function viewDone() {
    const b = S.booking;
    if (!b) return viewSearch();
    return `<div class="ins-done">
      <div class="ins-done__head"><div class="ins-done__icon"><svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="#0b6b4a" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6L9 17l-5-5"/></svg></div>
        <div style="flex:1 1 300px"><h1>Your policy is issued</h1><p>Download your policy below and keep your Booking ID handy. Signed in? It is also in My Trips.</p></div></div>
      <div class="ins-facts">
        <div><span>POLICY NUMBER</span><b>${esc(b.policyNo)}</b></div>
        <div><span>BOOKING ID</span><b>${esc(b.id)}</b></div>
        <div><span>AMOUNT PAID</span><b>${inr(b.total)} · ${esc(b.method)}</b></div>
        <div><span>PLAN</span><b>${esc(b.insurer)} · ${esc(b.plan)}</b></div>
        <div><span>COVERAGE</span><b>${esc(b.dest)} · ${fmtShort(b.start)} – ${fmtShort(b.end)}</b></div>
        <div><span>INSURED</span><b>${b.travellers.map(t => esc(t.name)).join(', ')}</b></div>
      </div>
      <div class="ins-actions">
        <button type="button" class="ins-btn ins-btn--primary" data-act="pdf">Download policy PDF</button>
        <a class="ins-btn ins-btn--ghost" href="/my-bookings">View in My Trips</a>
      </div>
      <div class="ins-help"><div><span>IN AN EMERGENCY ABROAD</span><b>Call the 24×7 helpline on your ${esc(b.insurer)} policy schedule</b></div>
        <button type="button" class="ins-btn ins-btn--light" data-act="restart">Insure another trip</button></div>
    </div>`;
  }

  /* The policy PDF, fetched with the token the purchase returned so it works
     whether or not the buyer is signed in. */
  async function downloadPolicy(btn) {
    const b = S.booking; if (!b) return;
    btn.disabled = true;
    try {
      const res = await axios.get(`${API_BASE}/api/customer/insurance/policies/${encodeURIComponent(b.ref)}/pdf`,
        { params: { token: b.token }, responseType: 'blob' });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a'); a.href = url; a.download = `${b.policyNo.replace(/\//g, '-')}.pdf`;
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
    } catch (err) { toast('We could not download the policy right now. Please try again.'); }
    btn.disabled = false;
  }

  function toast(msg) {
    const old = $('.ins-toast'); if (old) old.remove();
    const t = document.createElement('div'); t.className = 'ins-toast'; t.setAttribute('role', 'status'); t.textContent = msg;
    document.body.appendChild(t); setTimeout(() => t.remove(), 3200);
  }

  /* ---------------- events ---------------- */
  root.addEventListener('click', e => {
    const b = e.target.closest('[data-act]'); if (!b || b.tagName === 'INPUT' || b.tagName === 'SELECT') return;
    const a = b.dataset.act, v = b.dataset.v;
    if (a === 'trip') { S.trip = v; render(); }
    else if (a === 'ptype') { S.planType = v; S.planId = ''; render(); }
    else if (a === 'dest-toggle') { S.destOpen = !S.destOpen; S.destQuery = ''; render(S.destOpen ? '#insDestQ' : '[data-act="dest-toggle"]'); }
    else if (a === 'dest') { S.dest = v; S.destOpen = false; render('[data-act="dest-toggle"]'); }
    else if (a === 'inc') { S.pax = Math.min(MAX_PAX, S.pax + 1); render('[data-act="inc"]'); }
    else if (a === 'dec') { S.pax = Math.max(1, S.pax - 1); render('[data-act="dec"]'); }
    else if (a === 'go') go(v);
    else if (a === 'select') { S.planId = v; S.errors = {}; go('travellers'); }
    else if (a === 'more') { S.openMore = S.openMore === v ? '' : v; render(`[data-act="more"][data-v="${v}"]`); }
    else if (a === 'clear-filters') { S.insurerFilter.clear(); S.coverFilter = ''; S.schengenOnly = false; render(); }
    else if (a === 'paym') { S.pay = v; render(`[data-act="paym"][data-v="${v}"]`); }
    else if (a === 'pay') {
      const err = $('#insPayErr');
      if (S.pay === 'upi' && !/^[\w.-]{2,}@[a-z]{2,}$/i.test(($('#insUpi')?.value || '').trim())) { err.textContent = 'Enter your UPI ID, e.g. yourname@okhdfcbank'; err.hidden = false; return; }
      if (!$('#insAgree').checked) { err.textContent = 'Tick the declaration to continue.'; err.hidden = false; return; }
      S.paying = true; render(); completePayment();
    }
    else if (a === 'toast') toast(v);
    else if (a === 'pdf') downloadPolicy(b);
    else if (a === 'restart') { S.travellers = []; S.planId = ''; S.booking = null; S.errors = {}; go('search'); }
  });
  document.addEventListener('click', e => {
    if (S.destOpen && !e.target.closest('.ins-field')) { S.destOpen = false; render(); }
  });
  root.addEventListener('keydown', e => {
    if (e.key === 'Escape' && S.destOpen) { S.destOpen = false; render('[data-act="dest-toggle"]'); }
  });
  root.addEventListener('input', e => {
    const t = e.target;
    if (t.id === 'insDestQ') { S.destQuery = t.value; const pos = t.selectionStart; render('#insDestQ'); const n = $('#insDestQ'); if (n) n.setSelectionRange(pos, pos); return; }
    const k = t.dataset.k; if (!k) return;
    if (k.startsWith('c.')) S.contact[k.slice(2)] = t.value;
    else { const [ti, f] = k.slice(1).split('.'); S.travellers[+ti][f] = t.type === 'checkbox' ? t.checked : t.value; }
  });
  root.addEventListener('change', e => {
    const t = e.target, a = t.dataset.act;
    if (t.dataset.k) { const k = t.dataset.k; if (k.startsWith('t')) { const [ti, f] = k.slice(1).split('.'); S.travellers[+ti][f] = t.type === 'checkbox' ? t.checked : t.value; } return; }
    if (a === 'start') {
      if (!t.value) return;
      S.start = t.value;
      if (parse(S.end) < parse(S.start)) S.end = iso(addDays(parse(S.start), 4));
      if (tripDays(S.start, S.end) > 180) S.end = iso(addDays(parse(S.start), 179));
      render();
    } else if (a === 'end') {
      if (!t.value) return;
      S.end = parse(t.value) < parse(S.start) ? S.start : t.value; render();
    } else if (a === 'f-ins') { t.checked ? S.insurerFilter.add(t.value) : S.insurerFilter.delete(t.value); render(); }
    else if (a === 'f-cov') { S.coverFilter = t.value; render(); }
    else if (a === 'f-sch') { S.schengenOnly = t.checked; render(); }
    else if (a === 'sort') { S.sort = t.value; render(); }
  });
  root.addEventListener('submit', e => {
    e.preventDefault();
    const f = e.target;
    if (f.id === 'insSearch') {
      if (parse(S.start) < today) { S.searchErr = 'The start date has passed. Pick today or later.'; render(); return; }
      if (S.trip === 'single' && tripDays(S.start, S.end) > 180) { S.searchErr = 'A single trip can be at most 180 days. Choose Annual Multi Trip for longer cover.'; render(); return; }
      S.searchErr = ''; S.destOpen = false; go('plans');
    } else if (f.id === 'insTrav') {
      if (validateTravellers()) go('pay');
      else { render(); const first = $('[aria-invalid="true"]', root); if (first) first.focus(); }
    } else if (f.id === 'insPromo') {
      const code = ($('#insPromoIn').value || '').trim().toUpperCase();
      if (!code) { S.promo = ''; S.promoMsg = 'Promo code removed.'; }
      else if (PROMOS[code]) { S.promo = code; S.promoMsg = `${PROMOS[code].label} applied.`; }
      else { S.promo = ''; S.promoMsg = `${code} is not a valid code. Try JPSAFE25.`; }
      render('#insPromoIn');
    }
  });

  /* The plans come from Travel Insurance -> Insurers & Plans in the admin
     (GET /api/insurance/plans: active plans marked for the website). The list
     above stays if that cannot be reached or returns nothing. */
  async function loadPlans() {
    try {
      const { data } = await axios.get(`${API_BASE}/api/insurance/plans`);
      if (!Array.isArray(data) || !data.length) return;
      INS_PLANS = data.map(p => ({
        id: p.code, code: p.code.split('-')[0].toUpperCase(), insurer: p.insurer, name: p.name, cover: p.sum_insured_usd,
        base: +p.base_price, day: +p.per_day_price, tag: p.tag || '', studentOnly: !!p.student_only,
        perks: p.perks || [], more: p.benefits || {},
      }));
      if (S.planId && !INS_PLANS.some(p => p.id === S.planId)) S.planId = '';
      if (S.step === 'plans') render();
    } catch (e) { /* keep the built-in list */ }
  }

  render();
  loadPlans();
})();