'use strict';
/* ===========================================================================
   signature-base.js — the Signature design's shared header behaviour.
   Loaded by index.html and flights.html (docs/web-redesign/HANDOFF.md), the
   pages that carry body.sig and signature-base.css.
   ===========================================================================
   Two jobs:

   1. THE HEADER EXTRAS. The Signature bar has the 24×7 line and a Light/Dark
      switch beside My Partner. index.html carries them in its static header;
      every other page's header is built by hero-shell.js (jw-header.js's
      markup), so they are added here, once, before the profile slot. Nothing
      that is already there is added twice.
   2. THE LIGHT / DARK SWITCH. The choice is stored under `jw-home-theme` and
      set on <html data-sig-theme>; each page's <head> reads the same key
      before first paint, so a dark-mode visitor never sees a white flash.
   =========================================================================== */
(function () {
  const root = document.documentElement;
  const KEY = 'jw-home-theme';

  const PHONE = '<a class="sg-hdr-phone" href="tel:+919177847799" aria-label="Call us 24 by 7 on +91 91778 47799">'
    + '<svg class="jw-hdr__svg" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.4 1.8.7 2.7a2 2 0 0 1-.5 2.1L8 9.8a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.7.7a2 2 0 0 1 1.7 2z"/></svg>'
    + '<span>24&times;7 &middot; +91 91778 47799</span></a>';
  const SWITCH = '<div class="sg-theme" role="group" aria-label="Colour theme">'
    + '<button type="button" class="sg-theme__btn" data-sig-theme-set="light" aria-pressed="true" title="Light mode">'
    + '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg><span>Light</span></button>'
    + '<button type="button" class="sg-theme__btn" data-sig-theme-set="dark" aria-pressed="false" title="Dark mode">'
    + '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg><span>Dark</span></button>'
    + '</div>';

  function applyTheme(t) {
    const dark = t === 'dark';
    root.setAttribute('data-sig-theme', dark ? 'dark' : 'light');
    document.querySelectorAll('[data-sig-theme-set]').forEach(b => {
      b.setAttribute('aria-pressed', String(b.dataset.sigThemeSet === (dark ? 'dark' : 'light')));
    });
  }

  /** Adds the phone line and the switch to a header that lacks them. */
  function dressHeader() {
    const actions = document.querySelector('#siteHeader .jw-hdr__actions');
    if (!actions || actions.querySelector('.sg-theme')) return;
    const slot = actions.querySelector('.pm-slot');
    const html = (actions.querySelector('.sg-hdr-phone') ? '' : PHONE) + SWITCH;
    if (slot) slot.insertAdjacentHTML('beforebegin', html);
    else actions.insertAdjacentHTML('beforeend', html);
  }

  function init() {
    dressHeader();
    applyTheme(root.getAttribute('data-sig-theme'));
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
  else init();

  document.addEventListener('click', e => {
    const b = e.target.closest && e.target.closest('[data-sig-theme-set]');
    if (!b) return;
    const t = b.dataset.sigThemeSet;
    applyTheme(t);
    try { localStorage.setItem(KEY, t); } catch (err) { /* private mode: this visit only */ }
  });

  window.SigBase = { applyTheme, dressHeader };
})();
