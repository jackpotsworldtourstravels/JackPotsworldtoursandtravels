'use strict';
/* ===========================================================================
   pkg-signature.js — the Signature arrangement of Tour Packages
   (docs/web-redesign/HANDOFF.md §10 part 11; boards PkgToday*). Loaded last
   by packages.html and package.html.
   ===========================================================================
   Presentation only. It moves and marks existing nodes so pkg-signature.css
   can lay them out as the boards do; it never changes what a node says, what
   it links to or what it does, and every id stays where package-listing.js,
   package.js, service-directory.js and booking-flow.js look for it.

   1. THE HEADER OVER THE PHOTOGRAPH. jw-header.js decides transparent or
      solid when it is bound; the services strip under it pushed the hero
      down, so it chose solid. The hero is marked .jw-hero-over and the bar
      is put in its over-the-photo state (the flight flow does the same).
   2. (The board's services tabs on the search card were removed at the
      owner's request on 7 Dec 2026; pkg-signature.css hides the strip.)
   3. THE PHOTOGRAPH'S HEIGHT (list page). The board's photo runs to 110px
      below the top of the search card, never shorter than 430px; the card
      sits in the hero's flow, so the photo is sized to it (and again when
      the card opens or the hero's text wraps).
   4. THE BOOKING SHEET (package page). booking-flow.js builds one sheet for
      Book now: page head (Back, kicker, title), the progress rail, the step,
      the fare summary and the footer. The boards hang Back and the rail in
      one card over the foot of the hero photograph, so #bkExit and #bkSteps
      are moved into a .pk-bkcard after the head (ids, listeners and the
      text booking-flow.js rewrites per step all go with them), the head is
      handed the package photo as --pk-bk-photo, and the confirmation's
      mark, headline, line and facts are gathered into one .pk-done-card.
   =========================================================================== */
(function () {
  const $ = id => document.getElementById(id);
  const root = document.documentElement;
  const body = document.body;
  if (!body.classList.contains('sig-pkg')) return;

  /* ------------------------------------------------------------ 1. header */
  function heroEl() {
    return document.querySelector('.pkl-hero, .pk-hero, #siteHero');
  }
  function headerOver() {
    const hero = heroEl();
    const hdr = $('siteHeader');
    if (!hero || !hdr) return;
    hero.classList.add('jw-hero-over');
    if (body.classList.contains('bk-inpage')) return;
    hdr.classList.add('is-over');
    hdr.classList.remove('jw-hdr--solid');
    root.classList.remove('jw-hdr-solid-page');
  }

  /* ---------------------------------------------------- 3. photo height */
  let sized = false;
  function sizePhoto() {
    const hero = document.querySelector('.pkl-hero');
    const dock = $('heroSearchDock');
    if (!hero || !dock) return;
    const fit = () => {
      const top = dock.getBoundingClientRect().top - hero.getBoundingClientRect().top;
      hero.style.setProperty('--pk-media-h', Math.max(430, Math.round(top + 110)) + 'px');
    };
    fit();
    if (sized || typeof ResizeObserver === 'undefined') return;
    sized = true;
    const ro = new ResizeObserver(fit);
    ro.observe(hero);
    const inner = hero.querySelector('.ds-hero__inner');
    if (inner) ro.observe(inner);
  }

  /* --------------------------------------------- 4. the booking sheet */
  function arrangeSheet() {
    const sheet = document.querySelector('#bkRoot .bk-sheet');
    if (!sheet) return;
    const head = sheet.querySelector('.bk-pagehead');
    const exit = sheet.querySelector('#bkExit');
    const steps = sheet.querySelector('#bkSteps');
    if (!head || !exit || !steps) return;
    let card = sheet.querySelector('.pk-bkcard');
    if (!card) {
      card = document.createElement('div');
      card.className = 'pk-bkcard';
      head.after(card);
    }
    if (exit.parentNode !== card) card.insertBefore(exit, card.firstChild);
    if (steps.parentNode !== card) card.appendChild(steps);
    /* The confirmation: the board draws the mark, headline, line and facts
       in one card, with Travellers, the actions and the note under it. */
    const done = sheet.querySelector('#bkMain .bk-done');
    if (done && !done.querySelector('.pk-done-card')) {
      const top = [...done.children].filter(n => n.matches('.bk-done-mark, h2, .bk-step-sub, .bk-refs'));
      if (top.length) {
        const wrap = document.createElement('div');
        wrap.className = 'pk-done-card';
        done.insertBefore(wrap, top[0]);
        wrap.append(...top);
      }
    }
    if (!head.style.getPropertyValue('--pk-bk-photo')) {
      const img = document.querySelector('#pkHero .lp-hero-img, .pk-hero .lp-hero-img');
      const src = img && (img.currentSrc || img.src);
      if (src) head.style.setProperty('--pk-bk-photo', 'url("' + src.replace(/"/g, '%22') + '")');
    }
  }
  function watchSheet() {
    if (watchSheet.on || !document.querySelector('.pk-hero')) return;
    watchSheet.on = true;
    /* #bkRoot is created on the first Book now and refilled for each new
       booking: one lookup per frame at most. */
    let queued = false;
    new MutationObserver(() => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(() => { queued = false; arrangeSheet(); });
    }).observe(body, { childList: true, subtree: true });
    arrangeSheet();
  }

  function init() {
    headerOver();
    sizePhoto();
    watchSheet();
  }

  /* package-listing.js mounts the card at DOMContentLoaded; run after it,
     and once more on load. Every step is
     idempotent. */
  const later = () => setTimeout(init, 0);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', later, { once: true });
  else later();
  window.addEventListener('load', init, { once: true });
})();
