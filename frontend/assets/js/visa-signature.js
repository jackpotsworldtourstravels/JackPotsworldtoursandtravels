'use strict';
/* ===========================================================================
   visa-signature.js — the Signature arrangement of Visa Services
   (docs/web-redesign/HANDOFF.md §10 part 13; boards Visa*). Loaded last by
   visa.html.
   ===========================================================================
   Presentation only. visa.js draws each screen into #mktRoot (landing,
   country, enquiry form, confirmation, track); this marks what it drew so
   visa-signature.css can lay it out as the boards do. It never changes what
   a control says or does.

   1. THE HEADER OVER THE PHOTOGRAPH. jw-header.js chose solid when it was
      bound, before visa.js had drawn a hero; the bar is put in its
      over-the-photo state.
   2. THE PHOTOGRAPH. The country page carries its own (--vz-bg, set by
      visa.js). The enquiry form shows the country's photo too, read from its
      summary card's picture at full size, and the confirmation that follows
      keeps it. The landing and track pages use the board's photograph
      (visa-signature.css).
   3. THE HEADLINE'S LAST WORD in gold italic, as on every Signature page
      (the landing headline already has its own).
   =========================================================================== */
(function () {
  const body = document.body;
  if (!body.classList.contains('sig-visa')) return;
  const root = document.getElementById('mktRoot');
  if (!root) return;

  /* ------------------------------------------------------------ 1. header */
  function headerOver() {
    const hdr = document.getElementById('siteHeader');
    if (!hdr) return;
    hdr.classList.add('is-over');
    hdr.classList.remove('jw-hdr--solid');
    document.documentElement.classList.remove('jw-hdr-solid-page');
  }

  /* ------------------------------------------------------- 2. the photo */
  let lastPhoto = '';
  function paintPhoto(hero) {
    const own = hero.style.getPropertyValue('--vz-bg');
    if (own) { lastPhoto = own; return; }
    const pic = root.querySelector('.vz-summary-img img');
    const src = pic && (pic.currentSrc || pic.getAttribute('src'));
    if (src) lastPhoto = 'url("' + src.replace(/-480(\.\w+)(\?.*)?$/, '-1600$1') + '")';
    if (lastPhoto && hero.classList.contains('vz-hero--slim')) hero.style.setProperty('--vz-bg', lastPhoto);
  }

  /* ------------------------------------------- 3. the gold last word */
  function goldLastWord(h) {
    if (!h || h.querySelector('em')) return;
    const t = h.textContent.replace(/\s+/g, ' ').trim(), i = t.lastIndexOf(' ');
    if (i < 1) return;
    h.textContent = t.slice(0, i + 1);
    const em = document.createElement('em');
    em.textContent = t.slice(i + 1);
    h.appendChild(em);
  }

  function arrange() {
    const hero = root.querySelector(':scope > .vz-hero');
    if (!hero || hero.dataset.sg) return;
    hero.dataset.sg = '1';
    paintPhoto(hero);
    goldLastWord(hero.querySelector('h1'));
  }

  headerOver();
  arrange();
  /* visa.js replaces root.innerHTML per screen (and once more when the
     enquiry is sent): arrange each new drawing. */
  new MutationObserver(arrange).observe(root, { childList: true });
  window.addEventListener('load', headerOver, { once: true });
})();
