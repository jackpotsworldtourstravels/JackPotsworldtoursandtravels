/* Visa Service — customer pages (frontend-only phase)
   ============================================================================
   One page, four views, chosen by the query string so no new routes are
   needed (the backend already serves /visa → visa.html):

     /visa                                   landing: search, trending, how it works
     /visa?dest=singapore                    destination: its visa types
     /visa?dest=singapore&type=sg-t30s&step=apply   the 8-section enquiry form
     (after submit)                          confirmation, rendered in place

   All data comes from VisaService (visa-data.js). Visa is a MANUAL service:
   nothing here approves anything, and nothing here calls a visa API.

   HONESTY RULE: VisaService.MODE === 'sample' means enquiries are not saved.
   The confirmation screen says so plainly — it never claims the visa desk has
   received the enquiry. Uploaded files never leave the browser. */
(function () {
  'use strict';

  const VS = window.VisaService;
  const root = document.getElementById('mktRoot');
  if (!root || !VS) return;

  const SAMPLE = VS.MODE === 'sample';
  const SUPPORT_PHONE = '+91 91778 47799';
  const SUPPORT_TEL = 'tel:+919177847799';
  const SUPPORT_MAIL = 'support@jackpotsworldtours.com';

  /* ------------------------------------------------------------- helpers */
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const qs = new URLSearchParams(location.search);
  const inr = n => '₹' + Number(n).toLocaleString('en-IN');
  const priceText = t => (t.price ? inr(t.price) : 'Price on request');
  const todayIso = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
  const addMonths = (iso, m) => { const d = new Date(iso + 'T00:00:00'); d.setMonth(d.getMonth() + m); return d.toISOString().slice(0, 10); };
  const fmtDate = iso => iso ? new Date(iso + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—';
  const url = params => {
    const p = new URLSearchParams();
    Object.keys(params).forEach(k => { if (params[k] !== '' && params[k] != null) p.set(k, params[k]); });
    const s = p.toString();
    // Same path this page was served on: /visa in production, /visa.html on a plain static server.
    const base = /\/visa(\.html)?$/.test(location.pathname) ? location.pathname : '/visa';
    return base + (s ? '?' + s : '');
  };
  const clampInt = (v, lo, hi, d) => { const n = parseInt(v, 10); return isNaN(n) ? d : Math.min(hi, Math.max(lo, n)); };

  function thumb(d, size) {
    const src = size === 'large' ? d.imageLarge : d.imageSmall;
    return src
      ? '<img src="' + esc(src) + '" alt="" loading="lazy" decoding="async">'
      : '<span class="vz-mono" aria-hidden="true">' + esc(d.code) + '</span>';
  }
  const codeBadge = d => '<span class="vz-code" aria-hidden="true">' + esc(d.code) + '</span>';

  function notice(title, body) {
    return '<div class="mkt-preview-alert vz-notice" role="note"><span class="mkt-alert-mark" aria-hidden="true">i</span>'
      + '<div><strong>' + esc(title) + '</strong><p>' + body + '</p></div></div>';
  }
  const DISCLAIMER = notice('Visa decisions are made by the destination country',
    'JackpotsWorld Tours &amp; Travels helps you prepare and submit your application. We do not issue visas and cannot '
    + 'guarantee approval. Durations, processing times, fees and document lists shown here are indicative and can change '
    + 'without notice — our visa desk confirms the current rules before you apply.');

  function hero(kicker, title, sub, crumbs) {
    return '<section class="mkt-hero vz-hero"><div class="mkt-hero__inner">'
      + (crumbs ? '<nav class="vz-crumbs" aria-label="Breadcrumb">' + crumbs + '</nav>' : '')
      + '<p class="mkt-kicker">' + esc(kicker) + '</p>'
      + '<h1>' + title + '</h1>'
      + '<p>' + sub + '</p>'
      + '</div></section>';
  }

  function mountIcons() { if (window.JPIcon && JPIcon.mount) JPIcon.mount(root); }
  function setTitle(t) { document.title = t + ' — JackPots World Tours & Travels'; }

  /* ============================================================ LANDING */
  const trav = { adults: clampInt(qs.get('travellers'), 1, 9, 1), children: 0, infants: 0 };
  const travTotal = () => trav.adults + trav.children + trav.infants;
  const travLabel = () => {
    const n = travTotal();
    return n + (n === 1 ? ' Traveller' : ' Travellers');
  };

  async function renderLanding() {
    setTitle('Visa Services');
    const dests = await VS.listDestinations();
    const trending = dests.filter(d => d.trending);

    root.innerHTML = hero('Visa Services', 'Visa assistance, <em>handled by people.</em>',
      'Tell us where you are going. Our visa desk checks your documents, prepares your application and keeps you '
      + 'updated — every enquiry is reviewed by a member of our team.')
      + '<div class="mkt-wrap">'
      + '<form class="mkt-search-card vz-search" id="vzSearch" novalidate autocomplete="off">'
      + '<div class="mkt-search-head"><h2>Where do you need a visa for?</h2><span class="mkt-step-tag">Manual visa enquiry</span></div>'
      + '<div class="vz-search-grid">'
      + '<div class="mkt-field vz-ac"><span id="vzDestLbl">Destination country</span>'
      + '<input id="vzDest" type="text" role="combobox" aria-labelledby="vzDestLbl" aria-autocomplete="list" aria-expanded="false" aria-controls="vzDestList" placeholder="Type a country, e.g. Singapore">'
      + '<ul class="vz-ac-list" id="vzDestList" role="listbox" hidden></ul></div>'
      + '<div class="mkt-field vz-trav"><span id="vzTravLbl">Travellers</span>'
      + '<button type="button" class="vz-trav-btn" id="vzTravBtn" aria-haspopup="dialog" aria-expanded="false" aria-labelledby="vzTravLbl vzTravBtn">' + esc(travLabel()) + '</button>'
      + travPopover() + '</div>'
      + '<button type="submit" class="mkt-search-btn">Check Visa Options</button>'
      + '</div>'
      + '<p class="vz-field-err" id="vzSearchErr" role="alert" hidden></p>'
      + '</form>'

      + '<section class="vz-section" aria-labelledby="vzTrendH"><div class="mkt-toolbar"><div>'
      + '<p class="mkt-eyebrow">Trending</p><h2 id="vzTrendH">Popular visa destinations</h2>'
      + '<p class="mkt-muted">Where our travellers are heading this season.</p></div></div>'
      + '<div class="vz-dest-grid">' + trending.map(destCard).join('') + '</div></section>'

      + '<section class="vz-section" aria-labelledby="vzHowH"><p class="mkt-eyebrow">How it works</p>'
      + '<h2 class="vz-h2" id="vzHowH">Four steps, one visa desk</h2><ol class="vz-steps">'
      + step('1', 'Choose your visa', 'Pick the destination and the visa type that fits your trip.')
      + step('2', 'Send your enquiry', 'Share traveller, passport and trip details and upload your documents.')
      + step('3', 'We review it', 'A visa specialist checks everything and tells you if anything is missing.')
      + step('4', 'Application & updates', 'We guide the submission and keep you posted until the decision.')
      + '</ol></section>'

      + '<section class="vz-section vz-all" aria-labelledby="vzAllH"><p class="mkt-eyebrow">All destinations</p>'
      + '<h2 class="vz-h2" id="vzAllH">Countries we assist with</h2><div class="vz-chip-row">'
      + dests.map(d => '<a class="vz-chip" href="' + esc(url({ dest: d.slug })) + '">' + codeBadge(d) + esc(d.short) + '</a>').join('')
      + '</div></section>'
      + DISCLAIMER
      + '</div>';

    bindAutocomplete(dests);
    bindTravellers();
    document.getElementById('vzSearch').addEventListener('submit', e => {
      e.preventDefault();
      const input = document.getElementById('vzDest');
      const err = document.getElementById('vzSearchErr');
      const q = input.value.trim().toLowerCase();
      const hit = dests.find(d => d.slug === input.dataset.slug)
        || dests.find(d => d.name.toLowerCase() === q || d.short.toLowerCase() === q)
        || (q ? dests.filter(d => matches(d, q))[0] : null);
      if (!hit) {
        err.textContent = q ? 'We don’t assist with visas for “' + input.value.trim() + '” yet. Choose a country from the list.'
          : 'Choose the country you are travelling to.';
        err.hidden = false; input.setAttribute('aria-invalid', 'true'); input.focus();
        return;
      }
      location.href = url({ dest: hit.slug, travellers: travTotal() > 1 ? travTotal() : '' });
    });
  }

  function step(n, t, d) {
    return '<li class="vz-step"><span class="vz-step-n">' + n + '</span><h3>' + esc(t) + '</h3><p>' + esc(d) + '</p></li>';
  }

  function destCard(d) {
    return '<a class="vz-dest-card" href="' + esc(url({ dest: d.slug })) + '">'
      + '<span class="vz-dest-img">' + thumb(d) + '</span>'
      + '<span class="vz-dest-body"><span class="vz-dest-name">' + codeBadge(d) + esc(d.short) + '</span>'
      + '<span class="vz-dest-meta">' + d.visaTypeCount + (d.visaTypeCount === 1 ? ' visa type' : ' visa types')
      + ' · ' + esc(d.facts.processing || '') + '</span>'
      + '<span class="vz-dest-price">' + (d.fromPrice ? 'From <b>' + inr(d.fromPrice) + '</b>' : 'Price on request') + '</span>'
      + '</span></a>';
  }

  const matches = (d, q) => (d.name + ' ' + d.short + ' ' + d.code + ' ' + d.region).toLowerCase().indexOf(q) !== -1;

  function bindAutocomplete(dests) {
    const input = document.getElementById('vzDest');
    const list = document.getElementById('vzDestList');
    let items = [], at = -1;
    const close = () => { list.hidden = true; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); at = -1; };
    const paint = () => {
      const q = input.value.trim().toLowerCase();
      items = q ? dests.filter(d => matches(d, q)) : dests.slice();
      list.innerHTML = items.length
        ? items.map((d, i) => '<li role="option" id="vzOpt' + i + '" data-i="' + i + '" aria-selected="' + (i === at) + '" class="vz-ac-opt' + (i === at ? ' is-on' : '') + '">'
          + codeBadge(d) + '<span><b>' + esc(d.short) + '</b><small>' + esc(d.region) + ' · ' + d.visaTypeCount + ' visa types</small></span></li>').join('')
        : '<li class="vz-ac-empty" role="option" aria-disabled="true">No matching country. We’re adding destinations regularly.</li>';
      list.hidden = false; input.setAttribute('aria-expanded', 'true');
      if (at >= 0) input.setAttribute('aria-activedescendant', 'vzOpt' + at);
    };
    const pick = i => {
      const d = items[i]; if (!d) return;
      input.value = d.short; input.dataset.slug = d.slug; close();
      document.getElementById('vzSearchErr').hidden = true; input.removeAttribute('aria-invalid');
    };
    input.addEventListener('input', () => { delete input.dataset.slug; at = -1; paint(); });
    input.addEventListener('focus', paint);
    input.addEventListener('keydown', e => {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault(); if (list.hidden) paint();
        if (!items.length) return;
        at = e.key === 'ArrowDown' ? (at + 1) % items.length : (at - 1 + items.length) % items.length;
        paint();
        const el = document.getElementById('vzOpt' + at); if (el) el.scrollIntoView({ block: 'nearest' });
      } else if (e.key === 'Enter' && !list.hidden && at >= 0) { e.preventDefault(); pick(at); }
      else if (e.key === 'Escape') close();
    });
    list.addEventListener('mousedown', e => { const li = e.target.closest('[data-i]'); if (li) { e.preventDefault(); pick(+li.dataset.i); } });
    document.addEventListener('click', e => { if (!e.target.closest('.vz-ac')) close(); });
  }

  function travPopover() {
    const row = (k, t, s) => '<div class="vz-trav-row"><span><b>' + t + '</b><small>' + s + '</small></span>'
      + '<span class="vz-stepper"><button type="button" data-k="' + k + '" data-d="-1" aria-label="Fewer ' + t + '">−</button>'
      + '<output id="vzT_' + k + '" aria-live="polite">' + trav[k] + '</output>'
      + '<button type="button" data-k="' + k + '" data-d="1" aria-label="More ' + t + '">+</button></span></div>';
    return '<div class="vz-trav-pop" id="vzTravPop" role="dialog" aria-label="Travellers" hidden>'
      + row('adults', 'Adults', '12 years and above') + row('children', 'Children', '2–11 years') + row('infants', 'Infants', 'Under 2 years')
      + '<p class="vz-trav-note">Each traveller needs their own visa. Maximum 9 per enquiry.</p>'
      + '<button type="button" class="vz-btn vz-btn-dark vz-trav-done">Done</button></div>';
  }
  function bindTravellers() {
    const btn = document.getElementById('vzTravBtn');
    const pop = document.getElementById('vzTravPop');
    const set = open => { pop.hidden = !open; btn.setAttribute('aria-expanded', String(open)); };
    btn.addEventListener('click', () => set(pop.hidden));
    pop.addEventListener('click', e => {
      const b = e.target.closest('[data-k]');
      if (b) {
        const k = b.dataset.k, d = +b.dataset.d;
        const next = trav[k] + d;
        const min = k === 'adults' ? 1 : 0;
        if (next < min || (d > 0 && travTotal() >= 9) || (k === 'infants' && next > trav.adults)) return;
        trav[k] = next;
        document.getElementById('vzT_' + k).textContent = next;
        btn.textContent = travLabel();
      }
      if (e.target.closest('.vz-trav-done')) { set(false); btn.focus(); }
    });
    document.addEventListener('click', e => { if (!e.target.closest('.vz-trav')) set(false); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && !pop.hidden) { set(false); btn.focus(); } });
  }

  /* ======================================================== DESTINATION */
  async function renderDestination(slug) {
    const d = await VS.getDestination(slug);
    if (!d || !d.active) return renderNotFound();
    setTitle(d.short + ' Visa');
    const types = await VS.listVisaTypes(slug);
    const reqs = {};
    await Promise.all(types.map(t => VS.requirementsFor(t.id).then(r => { reqs[t.id] = r; })));
    const travellers = clampInt(qs.get('travellers'), 1, 9, 1);

    root.innerHTML = '<section class="mkt-hero vz-hero vz-hero--dest"' + (d.imageLarge ? ' style="--vz-bg:url(\'' + esc(d.imageLarge) + '\')"' : '') + '>'
      + '<div class="mkt-hero__inner">'
      + '<nav class="vz-crumbs" aria-label="Breadcrumb"><a href="/">Home</a><span aria-hidden="true">/</span><a href="' + esc(url({})) + '">Visa</a><span aria-hidden="true">/</span><span aria-current="page">' + esc(d.short) + '</span></nav>'
      + '<p class="mkt-kicker">' + esc(d.region) + ' · Visa</p>'
      + '<h1>' + esc(d.short) + ' Visa</h1>'
      + '<p>' + esc(d.intro) + '</p>'
      + '<ul class="vz-facts"><li><small>Visa types</small><b>' + types.length + '</b></li>'
      + '<li><small>Typical processing</small><b>' + esc(d.facts.processing || '—') + '</b></li>'
      + '<li><small>Passport validity</small><b>' + esc(d.facts.passport || '—') + '</b></li></ul>'
      + '</div></section>'
      + '<div class="mkt-wrap">'
      + '<div class="mkt-search-card vz-types-card"><div class="mkt-search-head"><div><h2>Choose your ' + esc(d.short) + ' visa</h2>'
      + '<p class="mkt-muted">Prices are per traveller and indicative. Our visa desk confirms the final amount before anything is charged.</p></div>'
      + '<a class="vz-link" href="' + esc(url({})) + '">Change country</a></div>'
      + (types.length ? '<div class="vz-type-list">' + types.map(t => typeCard(d, t, reqs[t.id], travellers)).join('') + '</div>'
        : '<p class="vz-empty">No visa types are open for enquiry for this country right now. Please call us on <a href="' + SUPPORT_TEL + '">' + SUPPORT_PHONE + '</a>.</p>')
      + '</div>'
      + '<section class="vz-section vz-help"><div><h2 class="vz-h2">Not sure which visa you need?</h2>'
      + '<p class="mkt-muted">Talk to our visa desk — we’ll recommend the right type for your trip.</p></div>'
      + '<div class="vz-help-actions"><a class="vz-btn vz-btn-dark" href="' + SUPPORT_TEL + '">Call ' + SUPPORT_PHONE + '</a>'
      + '<a class="vz-btn vz-btn-ghost" href="mailto:' + SUPPORT_MAIL + '?subject=' + encodeURIComponent(d.short + ' visa enquiry') + '">Email us</a></div></section>'
      + DISCLAIMER
      + '</div>';

    root.querySelectorAll('[data-docs-toggle]').forEach(b => b.addEventListener('click', () => {
      const box = document.getElementById(b.getAttribute('aria-controls'));
      const open = box.hidden; box.hidden = !open; b.setAttribute('aria-expanded', String(open));
      b.textContent = open ? 'Hide documents' : 'Documents required';
    }));
  }

  function typeCard(d, t, reqs, travellers) {
    const id = 'vzDocs_' + t.id;
    return '<article class="vz-type">'
      + '<div class="vz-type-main">'
      + '<div class="vz-type-head"><h3>' + esc(t.name) + '</h3>' + (t.tag ? '<span class="vz-tag">' + esc(t.tag) + '</span>' : '') + '</div>'
      + '<p class="vz-type-desc">' + esc(t.description) + '</p>'
      + '<dl class="vz-type-facts">'
      + '<div><dt>Validity</dt><dd>' + esc(t.duration) + '</dd></div>'
      + '<div><dt>Entry</dt><dd>' + esc(t.entry) + '</dd></div>'
      + '<div><dt>Stay</dt><dd>' + esc(t.stay) + '</dd></div>'
      + '<div><dt>Processing</dt><dd>' + esc(t.processing) + '</dd></div>'
      + '</dl>'
      + '<button type="button" class="vz-link vz-docs-toggle" data-docs-toggle aria-expanded="false" aria-controls="' + id + '">Documents required</button>'
      + '<ul class="vz-docs" id="' + id + '" hidden>' + reqs.map(r => '<li><span class="vz-req ' + (r.mandatory ? 'is-req' : 'is-opt') + '">'
        + (r.mandatory ? 'Required' : 'Optional') + '</span>' + esc(r.name) + '<small>' + esc(r.help) + '</small></li>').join('') + '</ul>'
      + '</div>'
      + '<div class="vz-type-side"><span class="vz-price">' + (t.price ? '<b>' + inr(t.price) + '</b><small>per traveller</small>' : '<b class="vz-por">Price on request</b><small>quoted by our visa desk</small>') + '</span>'
      + '<a class="mkt-search-btn vz-cta" href="' + esc(url({ dest: d.slug, type: t.id, step: 'apply', travellers: travellers > 1 ? travellers : '' })) + '">Enquire Now</a></div>'
      + '</article>';
  }

  function renderNotFound() {
    setTitle('Visa');
    root.innerHTML = hero('Visa Services', 'We couldn’t find that visa', 'The country or visa type in this link is not open for enquiry. Choose another destination.')
      + '<div class="mkt-wrap"><div class="mkt-search-card"><p>Go back to <a class="vz-link" href="' + esc(url({})) + '">all visa destinations</a>, or call us on <a class="vz-link" href="' + SUPPORT_TEL + '">' + SUPPORT_PHONE + '</a>.</p></div></div>';
  }

  /* ============================================================== FORM */
  const SECTIONS = [
    ['trip', 'Trip details'], ['applicant', 'Applicant details'], ['contact', 'Contact details'],
    ['passport', 'Passport details'], ['history', 'Travel history'], ['employment', 'Employment & finances'],
    ['documents', 'Documents'], ['declaration', 'Declaration'],
  ];
  const files = {};   // doc code -> File (never uploaded anywhere in this phase)

  const fld = (id, label, input, opts) => {
    opts = opts || {};
    return '<div class="vz-f' + (opts.wide ? ' is-wide' : '') + '" data-f="' + id + '">'
      + '<label for="' + id + '">' + esc(label) + (opts.req ? ' <span class="vz-star" aria-hidden="true">*</span>' : ' <span class="vz-optl">(optional)</span>') + '</label>'
      + input + (opts.hint ? '<small class="vz-hint" id="' + id + '_h">' + esc(opts.hint) + '</small>' : '')
      + '<small class="vz-err" id="' + id + '_e" role="alert"></small></div>';
  };
  const inp = (id, type, extra) => '<input id="' + id + '" name="' + id + '" type="' + type + '" ' + (extra || '') + '>';
  const sel = (id, options, extra) => '<select id="' + id + '" name="' + id + '" ' + (extra || '') + '>'
    + options.map(o => Array.isArray(o) ? '<option value="' + esc(o[0]) + '">' + esc(o[1]) + '</option>' : '<option>' + esc(o) + '</option>').join('') + '</select>';
  const yesNo = (name, label) => '<fieldset class="vz-f is-wide vz-yn" data-f="' + name + '"><legend>' + esc(label) + ' <span class="vz-star" aria-hidden="true">*</span></legend>'
    + '<label><input type="radio" name="' + name + '" value="no" checked> No</label><label><input type="radio" name="' + name + '" value="yes"> Yes</label>'
    + '<small class="vz-err" id="' + name + '_e" role="alert"></small></fieldset>';
  const sect = (n, key, title, body, sub) => '<section class="vz-fs" id="vzS_' + key + '" aria-labelledby="vzS_' + key + '_h">'
    + '<header><span class="vz-fs-n">' + n + '</span><div><h2 id="vzS_' + key + '_h">' + esc(title) + '</h2>' + (sub ? '<p>' + sub + '</p>' : '') + '</div></header>'
    + '<div class="vz-grid">' + body + '</div></section>';

  async function renderForm(slug, typeId) {
    const d = await VS.getDestination(slug);
    const types = d ? await VS.listVisaTypes(slug) : [];
    let t = types.find(x => x.id === typeId);
    if (!d || !d.active || !t) return renderNotFound();
    setTitle('Visa enquiry — ' + d.short);
    const reqs = await VS.requirementsFor(t.id);
    const travellers = clampInt(qs.get('travellers'), 1, 9, 1);
    const today = todayIso();
    const COUNTRIES = ['India', 'Nepal', 'Bangladesh', 'Sri Lanka', 'United Arab Emirates', 'United Kingdom', 'United States', 'Other'];
    const STATES = ['', 'Andhra Pradesh', 'Delhi', 'Gujarat', 'Karnataka', 'Kerala', 'Maharashtra', 'Rajasthan', 'Tamil Nadu', 'Telangana', 'Uttar Pradesh', 'West Bengal', 'Other'];

    root.innerHTML = '<section class="mkt-hero vz-hero vz-hero--slim"><div class="mkt-hero__inner">'
      + '<nav class="vz-crumbs" aria-label="Breadcrumb"><a href="/">Home</a><span aria-hidden="true">/</span><a href="' + esc(url({})) + '">Visa</a><span aria-hidden="true">/</span>'
      + '<a href="' + esc(url({ dest: d.slug })) + '">' + esc(d.short) + '</a><span aria-hidden="true">/</span><span aria-current="page">Enquiry</span></nav>'
      + '<p class="mkt-kicker">Visa enquiry</p><h1>' + esc(d.short) + ' — ' + esc(t.name) + '</h1>'
      + '<p>Fill in the details below. Fields marked <span class="vz-star">*</span> are required. Our visa desk reviews every enquiry by hand.</p>'
      + '</div></section>'
      + '<div class="mkt-wrap"><div class="vz-form-layout">'
      + '<nav class="vz-progress" aria-label="Form sections"><ol>' + SECTIONS.map((s, i) => '<li><a href="#vzS_' + s[0] + '" data-prog="' + s[0] + '"><span>' + (i + 1) + '</span>' + esc(s[1]) + '</a></li>').join('') + '</ol></nav>'
      + '<form id="vzForm" class="vz-form" novalidate>'
      + '<div class="vz-form-errors" id="vzFormErrors" role="alert" tabindex="-1" hidden></div>'

      + sect(1, 'trip', 'Trip details',
        fld('vDest', 'Destination', '<input id="vDest" type="text" value="' + esc(d.name) + '" readonly aria-readonly="true">', { req: true, hint: 'To change country, go back to the Visa page.' })
        + fld('vType', 'Visa type', sel('vType', types.map(x => [x.id, x.name + ' · ' + x.entry])), { req: true })
        + fld('vTrav', 'Number of travellers', sel('vTrav', [1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => [n, n + (n === 1 ? ' traveller' : ' travellers')])), { req: true, hint: 'Details below are for the main applicant. We collect the others’ details after review.' })
        + fld('vPurpose', 'Purpose of travel', sel('vPurpose', ['', 'Tourism / holiday', 'Visiting family or friends', 'Business meeting', 'Conference / event', 'Transit', 'Other']), { req: true })
        + fld('vArrive', 'Intended arrival date', inp('vArrive', 'date', 'min="' + today + '"'), { req: true })
        + fld('vDepart', 'Intended departure date', inp('vDepart', 'date', 'min="' + today + '"'), { req: true }))

      + sect(2, 'applicant', 'Applicant details',
        fld('aName', 'Full name (as on passport)', inp('aName', 'text', 'autocomplete="name" maxlength="80"'), { req: true, wide: true, hint: 'Exactly as printed on the passport, including middle names.' })
        + fld('aGender', 'Gender', sel('aGender', ['', 'Female', 'Male', 'Other']), { req: true })
        + fld('aDob', 'Date of birth', inp('aDob', 'date', 'max="' + today + '" autocomplete="bday"'), { req: true })
        + fld('aNat', 'Nationality', sel('aNat', COUNTRIES), { req: true })
        + fld('aRes', 'Country of residence', sel('aRes', COUNTRIES), { req: true })
        + fld('aBirth', 'Place of birth', inp('aBirth', 'text', 'maxlength="60"'), { req: true })
        + fld('aMarital', 'Marital status', sel('aMarital', ['', 'Single', 'Married', 'Divorced', 'Widowed']), {}))

      + sect(3, 'contact', 'Contact details',
        fld('cEmail', 'Email address', inp('cEmail', 'email', 'autocomplete="email" maxlength="120"'), { req: true })
        + fld('cMobile', 'Mobile number', '<div class="vz-tel"><span>+91</span>' + inp('cMobile', 'tel', 'autocomplete="tel-national" inputmode="numeric" maxlength="10" placeholder="10-digit mobile"') + '</div>', { req: true })
        + fld('cWa', 'WhatsApp number', '<div class="vz-tel"><span>+91</span>' + inp('cWa', 'tel', 'inputmode="numeric" maxlength="10"') + '</div>'
          + '<label class="vz-check vz-check--inline"><input type="checkbox" id="cWaSame"> Same as mobile</label>', {})
        + fld('cAddr', 'Address', '<textarea id="cAddr" rows="2" maxlength="200" autocomplete="street-address"></textarea>', { req: true, wide: true })
        + fld('cCity', 'City', inp('cCity', 'text', 'autocomplete="address-level2" maxlength="60"'), { req: true })
        + fld('cState', 'State', sel('cState', STATES.map(s => [s, s || 'Select state'])), { req: true })
        + fld('cPin', 'PIN code', inp('cPin', 'text', 'inputmode="numeric" maxlength="6" autocomplete="postal-code"'), { req: true })
        + fld('cCountry', 'Country', sel('cCountry', COUNTRIES), { req: true }))

      + sect(4, 'passport', 'Passport details',
        fld('pNum', 'Passport number', inp('pNum', 'text', 'maxlength="9" autocapitalize="characters" placeholder="e.g. Z1234567"'), { req: true, hint: 'Indian passports: one letter followed by 7 digits.' })
        + fld('pType', 'Passport type', sel('pType', ['Ordinary', 'Official', 'Diplomatic']), { req: true })
        + fld('pIssue', 'Date of issue', inp('pIssue', 'date', 'max="' + today + '"'), { req: true })
        + fld('pExpiry', 'Date of expiry', inp('pExpiry', 'date', 'min="' + today + '"'), { req: true, hint: 'Most countries ask for 6 months’ validity beyond your return date.' })
        + fld('pCountry', 'Issuing country', sel('pCountry', COUNTRIES), { req: true })
        + fld('pPlace', 'Place of issue', inp('pPlace', 'text', 'maxlength="60"'), {}))

      + sect(5, 'history', 'Travel history',
        yesNo('hTravelled', 'Have you travelled internationally in the last 5 years?')
        + fld('hTravelDetail', 'Countries visited and years', '<textarea id="hTravelDetail" rows="2" maxlength="300" placeholder="e.g. Thailand 2024, UAE 2023"></textarea>', { wide: true })
        + yesNo('hRefused', 'Have you ever been refused a visa to any country?')
        + fld('hRefusedDetail', 'Refusal details', '<textarea id="hRefusedDetail" rows="2" maxlength="300" placeholder="Country, year and reason if known"></textarea>', { wide: true }))

      + sect(6, 'employment', 'Employment & finances',
        fld('eType', 'Occupation', sel('eType', ['', 'Salaried', 'Self-employed / business owner', 'Student', 'Retired', 'Homemaker', 'Not employed']), { req: true })
        + fld('eCompany', 'Company / institution name', inp('eCompany', 'text', 'maxlength="80"'), {})
        + fld('eRole', 'Designation', inp('eRole', 'text', 'maxlength="60"'), {})
        + fld('eIncome', 'Monthly income', sel('eIncome', ['', 'Below ₹50,000', '₹50,000 – ₹1 lakh', '₹1–2 lakh', '₹2–3 lakh', 'Above ₹3 lakh', 'Prefer not to say']), {})
        + fld('eSponsor', 'Who is paying for the trip?', sel('eSponsor', ['Self', 'Employer', 'Family member', 'Host / inviting party']), { req: true }))

      + sect(7, 'documents', 'Documents', '<div class="vz-uploads is-wide" id="vzUploads">' + uploadSlots(reqs) + '</div>',
        'Upload clear scans or photos. ' + (SAMPLE ? '<b>In this preview your files stay on your device — nothing is uploaded.</b>' : ''))

      + sect(8, 'declaration', 'Declaration',
        '<div class="vz-f is-wide" data-f="dTrue"><label class="vz-check"><input type="checkbox" id="dTrue"> I confirm the information I have given is true and complete. <span class="vz-star">*</span></label><small class="vz-err" id="dTrue_e" role="alert"></small></div>'
        + '<div class="vz-f is-wide" data-f="dDecide"><label class="vz-check"><input type="checkbox" id="dDecide"> I understand that JackpotsWorld Tours &amp; Travels does not issue visas, and that approval is decided solely by the destination country’s authorities. <span class="vz-star">*</span></label><small class="vz-err" id="dDecide_e" role="alert"></small></div>'
        + '<div class="vz-f is-wide" data-f="dContact"><label class="vz-check"><input type="checkbox" id="dContact"> I agree to be contacted by phone, email or WhatsApp about this enquiry. <span class="vz-star">*</span></label><small class="vz-err" id="dContact_e" role="alert"></small></div>'
        + '<p class="vz-legal is-wide">By submitting you agree to our <a href="/terms-and-conditions">Terms</a> and <a href="/privacy-policy">Privacy Policy</a>.</p>')

      + '<div class="vz-submit-row"><a class="vz-btn vz-btn-ghost" href="' + esc(url({ dest: d.slug })) + '">Back</a>'
      + '<button type="submit" class="mkt-search-btn vz-submit" id="vzSubmit">Submit Enquiry</button></div>'
      + '</form>'

      + '<aside class="vz-summary" aria-label="Your visa enquiry"><div class="vz-summary-card">'
      + '<div class="vz-summary-img">' + thumb(d) + '</div>'
      + '<div class="vz-summary-body"><p class="mkt-eyebrow">Your enquiry</p><h3>' + esc(d.short) + '</h3>'
      + '<p id="vzSumType" class="vz-sum-type"></p><dl class="vz-sum-dl" id="vzSumDl"></dl>'
      + '<p class="vz-sum-note">Price confirmed by our visa desk after review. Nothing is charged now.</p></div></div>'
      + '<div class="vz-summary-help"><b>Need help?</b><a href="' + SUPPORT_TEL + '">' + SUPPORT_PHONE + '</a></div></aside>'
      + '</div>' + DISCLAIMER + '</div>';

    const $ = id => document.getElementById(id);
    $('vType').value = t.id;
    $('vTrav').value = String(travellers);

    const paintSummary = async () => {
      const cur = await VS.getVisaType($('vType').value);
      const n = +$('vTrav').value;
      $('vzSumType').textContent = cur.name + ' · ' + cur.entry;
      $('vzSumDl').innerHTML = '<div><dt>Validity</dt><dd>' + esc(cur.duration) + '</dd></div>'
        + '<div><dt>Processing</dt><dd>' + esc(cur.processing) + '</dd></div>'
        + '<div><dt>Travellers</dt><dd>' + n + '</dd></div>'
        + '<div><dt>Dates</dt><dd>' + ($('vArrive').value ? fmtDate($('vArrive').value) + ' – ' + fmtDate($('vDepart').value) : '—') + '</dd></div>'
        + '<div class="vz-sum-total"><dt>Estimated</dt><dd>' + (cur.price ? inr(cur.price * n) : 'On request') + '</dd></div>';
    };
    paintSummary();

    $('vType').addEventListener('change', async () => {
      const r = await VS.requirementsFor($('vType').value);
      Object.keys(files).forEach(k => delete files[k]);
      $('vzUploads').innerHTML = uploadSlots(r);
      reqs.length = 0; r.forEach(x => reqs.push(x));
      paintSummary();
    });
    ['vTrav', 'vArrive', 'vDepart'].forEach(id => $(id).addEventListener('change', paintSummary));
    $('vArrive').addEventListener('change', () => { if ($('vArrive').value) $('vDepart').min = $('vArrive').value; });
    $('pNum').addEventListener('input', e => { e.target.value = e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, ''); });
    ['cMobile', 'cWa', 'cPin'].forEach(id => $(id).addEventListener('input', e => { e.target.value = e.target.value.replace(/\D/g, ''); }));
    $('cWaSame').addEventListener('change', e => { $('cWa').value = e.target.checked ? $('cMobile').value : ''; $('cWa').readOnly = e.target.checked; });
    $('cMobile').addEventListener('input', () => { if ($('cWaSame').checked) $('cWa').value = $('cMobile').value; });
    const toggleDetail = (name, detail) => {
      const on = (document.querySelector('input[name="' + name + '"]:checked') || {}).value === 'yes';
      document.querySelector('[data-f="' + detail + '"]').hidden = !on;
    };
    ['hTravelled:hTravelDetail', 'hRefused:hRefusedDetail'].forEach(p => {
      const [n, det] = p.split(':');
      document.querySelectorAll('input[name="' + n + '"]').forEach(r => r.addEventListener('change', () => toggleDetail(n, det)));
      toggleDetail(n, det);
    });

    bindUploads(() => reqs);
    // Clear a field's error as soon as the customer fixes it.
    $('vzForm').addEventListener('input', e => { const f = e.target.closest('[data-f]'); if (f) clearErr(f.dataset.f); });
    $('vzForm').addEventListener('change', e => { const f = e.target.closest('[data-f]'); if (f) clearErr(f.dataset.f); });
    bindProgress();

    $('vzForm').addEventListener('submit', async e => {
      e.preventDefault();
      const errs = validate(reqs);
      const box = $('vzFormErrors');
      if (errs.length) {
        box.innerHTML = '<b>Please fix ' + errs.length + (errs.length === 1 ? ' field' : ' fields') + ' before submitting:</b><ul>'
          + errs.slice(0, 8).map(x => '<li><a href="#' + x.id + '">' + esc(x.msg) + '</a></li>').join('') + (errs.length > 8 ? '<li>…and ' + (errs.length - 8) + ' more</li>' : '') + '</ul>';
        box.hidden = false; box.focus();
        box.scrollIntoView({ behavior: 'smooth', block: 'center' });
        return;
      }
      box.hidden = true;
      const btn = $('vzSubmit'); btn.disabled = true; btn.textContent = 'Submitting…';
      try {
        const res = await VS.submitEnquiry(collect(d, reqs));
        renderConfirmation(d, await VS.getVisaType($('vType').value), res);
      } catch (err) {
        btn.disabled = false; btn.textContent = 'Submit Enquiry';
        box.innerHTML = '<b>Something went wrong.</b> Please try again, or call us on ' + SUPPORT_PHONE + '.'; box.hidden = false;
      }
    });
  }

  function uploadSlots(reqs) {
    return reqs.map(r => '<div class="vz-up" data-f="up_' + r.code + '" data-doc="' + r.code + '">'
      + '<div class="vz-up-info"><b>' + esc(r.name) + (r.mandatory ? ' <span class="vz-star" aria-hidden="true">*</span>' : ' <span class="vz-optl">(optional)</span>') + '</b>'
      + '<small>' + esc(r.help) + ' · ' + r.formats.map(f => f.toUpperCase()).join(', ') + ' · max ' + r.maxMB + ' MB</small>'
      + '<span class="vz-up-file" id="up_' + r.code + '_name"></span>'
      + '<small class="vz-err" id="up_' + r.code + '_e" role="alert"></small></div>'
      + '<label class="vz-btn vz-btn-ghost vz-up-btn"><input type="file" id="up_' + r.code + '" accept="' + r.formats.map(f => '.' + f).join(',') + '" class="vz-sr">'
      + '<span>Choose file</span></label>'
      + '<button type="button" class="vz-up-rm" data-rm="' + r.code + '" hidden aria-label="Remove ' + esc(r.name) + '">Remove</button>'
      + '</div>').join('');
  }

  function bindUploads(getReqs) {
    const box = document.getElementById('vzUploads');
    box.addEventListener('change', e => {
      const input = e.target;
      if (input.type !== 'file') return;
      const code = input.id.slice(3);
      const r = getReqs().find(x => x.code === code);
      const f = input.files && input.files[0];
      clearErr('up_' + code);
      if (!f || !r) return;
      const ext = (f.name.split('.').pop() || '').toLowerCase();
      if (r.formats.indexOf(ext) === -1) { input.value = ''; return setErr('up_' + code, 'This file type isn’t accepted. Use ' + r.formats.map(x => x.toUpperCase()).join(', ') + '.'); }
      if (f.size > r.maxMB * 1024 * 1024) { input.value = ''; return setErr('up_' + code, 'This file is ' + (f.size / 1048576).toFixed(1) + ' MB. The limit is ' + r.maxMB + ' MB.'); }
      if (f.size === 0) { input.value = ''; return setErr('up_' + code, 'This file is empty.'); }
      files[code] = f;
      paintFile(code, f);
    });
    box.addEventListener('click', e => {
      const b = e.target.closest('[data-rm]'); if (!b) return;
      delete files[b.dataset.rm];
      document.getElementById('up_' + b.dataset.rm).value = '';
      paintFile(b.dataset.rm, null);
    });
  }
  function paintFile(code, f) {
    const slot = document.querySelector('[data-doc="' + code + '"]');
    slot.classList.toggle('has-file', !!f);
    document.getElementById('up_' + code + '_name').textContent = f ? '✓ ' + f.name + ' · ' + (f.size < 1048576 ? Math.round(f.size / 1024) + ' KB' : (f.size / 1048576).toFixed(1) + ' MB') : '';
    slot.querySelector('.vz-up-btn span').textContent = f ? 'Replace' : 'Choose file';
    slot.querySelector('[data-rm]').hidden = !f;
  }

  function setErr(key, msg) {
    const wrap = document.querySelector('[data-f="' + key + '"]');
    const e = document.getElementById(key + '_e');
    if (e) e.textContent = msg;
    if (wrap) wrap.classList.add('is-bad');
    const input = document.getElementById(key);
    if (input) { input.setAttribute('aria-invalid', 'true'); input.setAttribute('aria-describedby', key + '_e'); }
  }
  function clearErr(key) {
    const wrap = document.querySelector('[data-f="' + key + '"]');
    const e = document.getElementById(key + '_e');
    if (e) e.textContent = '';
    if (wrap) wrap.classList.remove('is-bad');
    const input = document.getElementById(key);
    if (input) input.removeAttribute('aria-invalid');
  }

  function validate(reqs) {
    const $ = id => document.getElementById(id);
    const v = id => ($(id) && $(id).value || '').trim();
    const errs = [];
    document.querySelectorAll('.vz-f.is-bad, .vz-up.is-bad').forEach(w => clearErr(w.dataset.f));
    const bad = (id, msg) => { setErr(id, msg); errs.push({ id: id, msg: msg }); };
    const req = (id, label) => { if (!v(id)) bad(id, label + ' is required.'); return !!v(id); };
    const today = todayIso();

    req('vPurpose', 'Purpose of travel');
    if (req('vArrive', 'Arrival date') && v('vArrive') < today) bad('vArrive', 'Arrival date can’t be in the past.');
    if (req('vDepart', 'Departure date') && v('vArrive') && v('vDepart') < v('vArrive')) bad('vDepart', 'Departure must be on or after arrival.');

    if (req('aName', 'Full name')) {
      if (!/^[A-Za-z][A-Za-z .'-]{1,79}$/.test(v('aName'))) bad('aName', 'Use letters only, as printed on the passport.');
      else if (v('aName').split(/\s+/).length < 2) bad('aName', 'Enter first and last name as on the passport.');
    }
    req('aGender', 'Gender');
    if (req('aDob', 'Date of birth')) {
      if (v('aDob') >= today) bad('aDob', 'Date of birth must be in the past.');
      else if (v('aDob') < '1900-01-01') bad('aDob', 'Check the date of birth.');
    }
    req('aNat', 'Nationality'); req('aRes', 'Country of residence');
    req('aBirth', 'Place of birth');

    if (req('cEmail', 'Email') && !/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v('cEmail'))) bad('cEmail', 'Enter a valid email address.');
    if (req('cMobile', 'Mobile number') && !/^[6-9]\d{9}$/.test(v('cMobile'))) bad('cMobile', 'Enter a valid 10-digit Indian mobile number.');
    if (v('cWa') && !/^[6-9]\d{9}$/.test(v('cWa'))) bad('cWa', 'Enter a valid 10-digit WhatsApp number.');
    if (req('cAddr', 'Address') && v('cAddr').length < 8) bad('cAddr', 'Enter your full address.');
    req('cCity', 'City'); req('cState', 'State'); req('cCountry', 'Country');
    if (req('cPin', 'PIN code') && !/^[1-9]\d{5}$/.test(v('cPin'))) bad('cPin', 'Enter a valid 6-digit PIN code.');

    if (req('pNum', 'Passport number')) {
      const indian = v('pCountry') === 'India';
      if (indian ? !/^[A-Z][0-9]{7}$/.test(v('pNum')) : !/^[A-Z0-9]{6,9}$/.test(v('pNum')))
        bad('pNum', indian ? 'Indian passport numbers are one letter followed by 7 digits.' : 'Enter a valid passport number.');
    }
    req('pType', 'Passport type'); req('pCountry', 'Issuing country');
    if (req('pIssue', 'Date of issue')) {
      if (v('pIssue') > today) bad('pIssue', 'Issue date can’t be in the future.');
      else if (v('aDob') && v('pIssue') < v('aDob')) bad('pIssue', 'Issue date can’t be before date of birth.');
    }
    if (req('pExpiry', 'Date of expiry')) {
      if (v('pExpiry') <= today) bad('pExpiry', 'This passport has expired. You’ll need to renew it first.');
      else if (v('pIssue') && v('pExpiry') <= v('pIssue')) bad('pExpiry', 'Expiry must be after the issue date.');
      else if (v('vDepart') && v('pExpiry') < addMonths(v('vDepart'), 6)) bad('pExpiry', 'Passport must be valid for at least 6 months after your departure date.');
    }

    const yes = n => (document.querySelector('input[name="' + n + '"]:checked') || {}).value === 'yes';
    if (yes('hTravelled') && !v('hTravelDetail')) bad('hTravelDetail', 'List the countries you visited.');
    if (yes('hRefused') && !v('hRefusedDetail')) bad('hRefusedDetail', 'Tell us about the refusal — it helps us prepare your file.');

    req('eType', 'Occupation'); req('eSponsor', 'Who is paying');
    if (v('eType') === 'Salaried' && !v('eCompany')) bad('eCompany', 'Company name is required for salaried applicants.');

    reqs.filter(r => r.mandatory && !files[r.code]).forEach(r => bad('up_' + r.code, r.name + ' is required.'));

    [['dTrue', 'Confirm the information is true.'], ['dDecide', 'Confirm you understand who decides the visa.'], ['dContact', 'Agree to be contacted about this enquiry.']]
      .forEach(p => { if (!$(p[0]).checked) bad(p[0], p[1]); });

    // Highlight sections in the progress rail that still have errors.
    document.querySelectorAll('[data-prog]').forEach(a => {
      const s = document.getElementById('vzS_' + a.dataset.prog);
      a.classList.toggle('has-err', !!(s && s.querySelector('.is-bad')));
    });
    return errs;
  }

  function collect(d, reqs) {
    const v = id => (document.getElementById(id).value || '').trim();
    const yes = n => (document.querySelector('input[name="' + n + '"]:checked') || {}).value === 'yes';
    return {
      dest: d.slug, visa_type: v('vType'), travellers: +v('vTrav'), purpose: v('vPurpose'), arrival: v('vArrive'), departure: v('vDepart'),
      applicant: { full_name: v('aName'), gender: v('aGender'), dob: v('aDob'), nationality: v('aNat'), residence: v('aRes'), birth_place: v('aBirth'), marital: v('aMarital') },
      contact: { email: v('cEmail'), mobile: '+91' + v('cMobile'), whatsapp: v('cWa') ? '+91' + v('cWa') : '', address: v('cAddr'), city: v('cCity'), state: v('cState'), postal: v('cPin'), country: v('cCountry') },
      passport: { number: v('pNum'), type: v('pType'), issued: v('pIssue'), expiry: v('pExpiry'), country: v('pCountry'), place: v('pPlace') },
      history: { travelled: yes('hTravelled'), travelled_detail: v('hTravelDetail'), refused: yes('hRefused'), refused_detail: v('hRefusedDetail') },
      employment: { type: v('eType'), company: v('eCompany'), designation: v('eRole'), income: v('eIncome'), sponsor: v('eSponsor') },
      // File NAMES only. The files themselves are not sent anywhere in this phase.
      documents: reqs.filter(r => files[r.code]).map(r => ({ doc: r.code, file: files[r.code].name, size: files[r.code].size })),
    };
  }

  function bindProgress() {
    const links = Array.prototype.slice.call(document.querySelectorAll('[data-prog]'));
    if (!('IntersectionObserver' in window)) return;
    const io = new IntersectionObserver(entries => {
      entries.forEach(en => {
        if (!en.isIntersecting) return;
        const key = en.target.id.slice(4);
        links.forEach(a => a.classList.toggle('is-on', a.dataset.prog === key));
      });
    }, { rootMargin: '-35% 0px -60% 0px' });
    SECTIONS.forEach(s => { const el = document.getElementById('vzS_' + s[0]); if (el) io.observe(el); });
  }

  /* ====================================================== CONFIRMATION */
  function renderConfirmation(d, t, res) {
    setTitle('Visa enquiry reference ' + res.reference);
    const p = res.payload;
    root.innerHTML = '<section class="mkt-hero vz-hero vz-hero--slim"><div class="mkt-hero__inner">'
      + '<p class="mkt-kicker">Visa enquiry</p><h1>' + (res.persisted ? 'Enquiry received' : 'Enquiry ready') + '</h1>'
      + '<p>' + esc(d.short) + ' · ' + esc(t.name) + '</p></div></section>'
      + '<div class="mkt-wrap"><div class="mkt-search-card vz-confirm">'
      + '<div class="vz-confirm-head"><span class="vz-confirm-tick" aria-hidden="true">✓</span><div>'
      + '<p class="mkt-eyebrow">Your reference number</p><p class="vz-ref" id="vzRef">' + esc(res.reference) + '</p>'
      + '<button type="button" class="vz-link" id="vzCopy">Copy reference</button></div></div>'
      + (res.persisted ? '' : '<div class="vz-preview-warn" role="status"><b>Preview only — this enquiry has not been sent to our visa desk yet.</b>'
        + '<p>Online visa enquiries are being set up. Your details and files were not saved or uploaded. To start your application now, '
        + 'call <a href="' + SUPPORT_TEL + '">' + SUPPORT_PHONE + '</a> or email <a href="mailto:' + SUPPORT_MAIL + '?subject=' + encodeURIComponent('Visa enquiry ' + res.reference) + '">' + SUPPORT_MAIL + '</a> and quote the reference above.</p></div>')
      + '<div class="vz-confirm-grid">'
      + '<dl class="vz-sum-dl vz-confirm-dl">'
      + '<div><dt>Applicant</dt><dd>' + esc(p.applicant.full_name) + '</dd></div>'
      + '<div><dt>Destination</dt><dd>' + esc(d.name) + '</dd></div>'
      + '<div><dt>Visa type</dt><dd>' + esc(t.name) + ' · ' + esc(t.entry) + '</dd></div>'
      + '<div><dt>Travellers</dt><dd>' + p.travellers + '</dd></div>'
      + '<div><dt>Travel dates</dt><dd>' + fmtDate(p.arrival) + ' – ' + fmtDate(p.departure) + '</dd></div>'
      + '<div><dt>Contact</dt><dd>' + esc(p.contact.email) + '<br>' + esc(p.contact.mobile) + '</dd></div>'
      + '<div><dt>Documents attached</dt><dd>' + p.documents.length + '</dd></div>'
      + '<div><dt>Status</dt><dd><span class="vz-status">' + (res.persisted ? 'New' : 'Not submitted (preview)') + '</span></dd></div>'
      + '</dl>'
      + '<div><h2 class="vz-h3">What happens next</h2><ol class="vz-next">'
      + '<li><b>Review</b> — a visa specialist checks your details and documents' + (res.persisted ? '' : ' (once your enquiry reaches us)') + '.</li>'
      + '<li><b>We contact you</b> — by phone, email or WhatsApp if anything is missing, and to confirm the fee.</li>'
      + '<li><b>Application</b> — we guide you through submission to the authority.</li>'
      + '<li><b>Decision</b> — made by the ' + esc(d.short) + ' authorities. We keep you updated.</li></ol></div>'
      + '</div>'
      + '<div class="vz-submit-row"><a class="vz-btn vz-btn-ghost" href="' + esc(url({})) + '">Explore more visas</a>'
      + '<a class="mkt-search-btn vz-cta" href="/">Back to home</a></div>'
      + '</div>' + DISCLAIMER + '</div>';
    window.scrollTo({ top: 0, behavior: 'smooth' });
    document.getElementById('vzCopy').addEventListener('click', e => {
      const done = () => { e.target.textContent = 'Copied'; setTimeout(() => { e.target.textContent = 'Copy reference'; }, 1800); };
      if (navigator.clipboard) navigator.clipboard.writeText(res.reference).then(done, () => {}); else done();
    });
  }

  /* ============================================================ router */
  const dest = qs.get('dest');
  const type = qs.get('type');
  const route = !dest ? renderLanding()
    : (qs.get('step') === 'apply' && type) ? renderForm(dest, type)
      : renderDestination(dest);
  Promise.resolve(route).then(mountIcons);
})();
