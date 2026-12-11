'use strict';
/* ===========================================================================
   Advertisement Banners (Demo Pack Feature 6) — admin panel render.

   Pure render tests over admin-b2c-advertisements.js. It reuses admin.js /
   catalogue-common helpers, so `catE` is shimmed; the module exposes a setter
   for its list + permission state. Asserts: the status badge, the per-row
   action set (which buttons appear for each lifecycle state, and view-only
   access), and that the table / KPIs / "New banner" affordance render.

   run:  node --test frontend/tests/admin-advertisements.test.js
   =========================================================================== */
const test = require('node:test');
const assert = require('node:assert');

globalThis.catE = s => String(s == null ? '' : s)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

const panel = require('../assets/js/admin-b2c-advertisements.js');
const { adbStatusBadge, adbRowActions, adbRender, __setState } = panel;

function banner(over) {
  return Object.assign({
    banner_id: 1, name: 'promo-x', headline: 'Great stays',
    placement: 'homepage', status: 'published', effective_status: 'published',
    is_live: true, priority: 10, impressions: 100, clicks: 20, is_demo: true,
  }, over || {});
}

test('status badge shows a label and a tone', () => {
  assert.match(adbStatusBadge('published'), /Published/);
  assert.match(adbStatusBadge('scheduled'), /Scheduled/);
  assert.match(adbStatusBadge('paused'), /Paused/);
  assert.match(adbStatusBadge('expired'), /Expired/);
});

test('view-only sees no action buttons', () => {
  __setState([], false);
  assert.match(adbRowActions(banner()), /View only/);
});

test('a published banner offers Pause (not Publish/Delete)', () => {
  __setState([], true);
  const a = adbRowActions(banner({ status: 'published', effective_status: 'published' }));
  assert.match(a, /data-adb-pause/, 'Pause');
  assert.match(a, /data-adb-preview/, 'Preview');
  assert.match(a, /data-adb-edit/, 'Edit');
  assert.match(a, /data-adb-schedule/, 'Schedule');
  assert.ok(!/data-adb-publish/.test(a), 'no Publish when already published');
  assert.ok(!/data-adb-delete/.test(a), 'no Delete when not a draft');
});

test('a draft offers Publish, Schedule and Delete', () => {
  __setState([], true);
  const a = adbRowActions(banner({ status: 'draft', effective_status: 'draft', is_live: false }));
  assert.match(a, /data-adb-publish/, 'Publish');
  assert.match(a, /data-adb-delete/, 'Delete');
  assert.match(a, /data-adb-schedule/, 'Schedule');
  assert.ok(!/data-adb-pause/.test(a), 'no Pause on a draft');
});

test('a paused banner offers Publish (not Pause/Delete)', () => {
  __setState([], true);
  const a = adbRowActions(banner({ status: 'paused', effective_status: 'paused', is_live: false }));
  assert.match(a, /data-adb-publish/, 'Publish');
  assert.ok(!/data-adb-pause/.test(a), 'no Pause');
  assert.ok(!/data-adb-delete/.test(a), 'no Delete (not a draft)');
});

test('the table renders rows, KPIs and a New-banner control when allowed to manage', () => {
  __setState([
    banner({ banner_id: 1, headline: 'A', effective_status: 'published', is_live: true }),
    banner({ banner_id: 2, headline: 'B', status: 'scheduled', effective_status: 'scheduled', is_live: false }),
  ], true);
  const html = adbRender();
  assert.match(html, /Live now/, 'a KPI tile');
  assert.match(html, />A</, 'row A headline');
  assert.match(html, />B</, 'row B headline');
  assert.match(html, /data-adb-new/, 'the New-banner button');
  assert.match(html, /Demo/, 'the demo marker on a demo banner');
});

test('view-only hides the New-banner control and shows a permission note', () => {
  __setState([banner()], false);
  const html = adbRender();
  assert.ok(!/data-adb-new/.test(html), 'no New-banner button for view-only');
  assert.match(html, /b2c\.advertisements\.manage/, 'explains the manage permission');
});

test('an empty list renders an honest empty state', () => {
  __setState([], true);
  assert.match(adbRender(), /No banners yet/);
});
