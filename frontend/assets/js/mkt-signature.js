'use strict';
/* ===========================================================================
   mkt-signature.js — the Signature arrangement of the six preview services
   (villas, trains, buses, cabs, activities, forex; docs/web-redesign/
   HANDOFF.md §7d and §10 part 14; boards *Today). Loaded last by each page.
   ===========================================================================
   Presentation only. marketplace-services.js draws one page into #mktRoot;
   this moves and marks what it drew so mkt-signature.css can lay it out as
   the boards do. It never changes what a control says or does.

   1. THE HEADER OVER THE PHOTOGRAPH. jw-header.js chose solid when it was
      bound, before the hero existed; the bar is put in its over-the-photo
      state.
   2. THE HEADLINE'S LAST WORD in gold italic, as on every Signature page.
   (The board's services tabs on the search card were removed at the owner's
   request on 7 Dec 2026; mkt-signature.css hides the services strip.)
   =========================================================================== */
(function () {
  const body = document.body;
  if (!body.classList.contains('sig-mkt')) return;
  const $ = id => document.getElementById(id);

  function headerOver() {
    const hdr = $('siteHeader');
    if (!hdr) return;
    hdr.classList.add('is-over');
    hdr.classList.remove('jw-hdr--solid');
    document.documentElement.classList.remove('jw-hdr-solid-page');
  }

  function goldLastWord() {
    const h = document.querySelector('#mktRoot .mkt-hero h1');
    if (!h || h.querySelector('em')) return;
    const t = h.textContent.replace(/\s+/g, ' ').trim(), i = t.lastIndexOf(' ');
    if (i < 1) return;
    h.textContent = t.slice(0, i + 1);
    const em = document.createElement('em');
    em.textContent = t.slice(i + 1);
    h.appendChild(em);
  }

  function init() {
    headerOver();
    goldLastWord();
  }

  /* marketplace-services.js mounts at DOMContentLoaded (or at once if the
     document is already parsed); run after it, and once more on load. Every
     step is idempotent. */
  /* Listeners run in the order they were added, and this script loads after
     marketplace-services.js, so its mount has already run. */
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
  else init();
  window.addEventListener('load', init, { once: true });
})();
