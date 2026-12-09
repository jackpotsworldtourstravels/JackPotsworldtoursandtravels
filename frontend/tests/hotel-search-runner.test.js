'use strict';
/* Tests for assets/js/hotel-search-runner.js (H3 server-search async hygiene).
 *
 *   run:  node --test frontend/tests/hotel-search-runner.test.js
 *
 * No browser, no network, no real timers: the runner takes its clock and its
 * fetch as injected dependencies, so debounce, stale-response protection and
 * dedupe are all driven deterministically here.
 */
const test = require('node:test');
const assert = require('node:assert');
const path = require('path');

const HotelSearchRunner = require(path.join(__dirname, '..', 'assets', 'js', 'hotel-search-runner.js'));

/** A controllable clock: setTimeout stores the callback; tick() runs it. */
function fakeClock() {
  let pending = null, nextId = 1;
  return {
    setTimeout: (fn) => { pending = { id: nextId, fn }; return nextId++; },
    clearTimeout: (id) => { if (pending && pending.id === id) pending = null; },
    tick() { const p = pending; pending = null; if (p) p.fn(); },
    hasPending() { return pending !== null; },
  };
}

/** A deferred promise, so a test controls exactly when a fetch resolves. */
function deferred() {
  let resolve, reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

const flush = () => new Promise((r) => setImmediate(r));

function harness(fetchImpl, debounceMs) {
  const clock = fakeClock();
  const calls = [];        // params of each fetch issued
  const applied = [];      // {rows, info} committed
  const errors = [];
  const loads = [];
  const runner = HotelSearchRunner.create({
    debounceMs: debounceMs == null ? 320 : debounceMs,
    setTimeout: clock.setTimeout,
    clearTimeout: clock.clearTimeout,
    fetchPage: (params) => { calls.push(params); return fetchImpl(params); },
    apply: (rows, info) => applied.push({ rows, info }),
    onError: (info) => errors.push(info),
    onLoading: (info) => loads.push(info),
  });
  return { runner, clock, calls, applied, errors, loads };
}

test('debounced runs coalesce into a single request', async () => {
  const h = harness(() => Promise.resolve([]));
  h.runner.run({ params: { q: 'g' }, key: 'k1' });
  h.runner.run({ params: { q: 'go' }, key: 'k2' });
  h.runner.run({ params: { q: 'goa' }, key: 'k3' });
  assert.equal(h.calls.length, 0, 'nothing fires before the clock ticks');
  h.clock.tick();
  await flush();
  assert.equal(h.calls.length, 1, 'only the last scheduled run fires');
  assert.deepEqual(h.calls[0], { q: 'goa' });
});

test('immediate runs fire without the clock', async () => {
  const h = harness(() => Promise.resolve([{ id: 1 }]));
  h.runner.run({ params: { q: 'goa' }, key: 'k', immediate: true });
  await flush();
  assert.equal(h.calls.length, 1);
  assert.equal(h.applied.length, 1);
  assert.equal(h.applied[0].rows.length, 1);
});

test('an identical key is not re-sent (dedupe), but force and append bypass it', async () => {
  const h = harness(() => Promise.resolve([]));
  h.runner.run({ params: { bbox: 'A' }, key: 'same', immediate: true });
  await flush();
  h.runner.run({ params: { bbox: 'A' }, key: 'same', immediate: true });   // unchanged viewport
  await flush();
  assert.equal(h.calls.length, 1, 'the unchanged query was not re-sent');
  h.runner.run({ params: { bbox: 'A' }, key: 'same', immediate: true, force: true });
  await flush();
  assert.equal(h.calls.length, 2, 'force bypasses dedupe');
  h.runner.run({ params: { bbox: 'A', offset: 24 }, key: 'same', immediate: true, append: true });
  await flush();
  assert.equal(h.calls.length, 3, 'append (load-more) bypasses dedupe');
});

test('a stale (slower, older) response never overwrites a newer one', async () => {
  const d1 = deferred(), d2 = deferred();
  const seqFetch = [() => d1.promise, () => d2.promise];
  let i = 0;
  const h = harness(() => seqFetch[i++]());
  h.runner.run({ params: { q: 'goa' }, key: 'k1', immediate: true });     // request 1
  h.runner.run({ params: { q: 'goan beach' }, key: 'k2', immediate: true }); // request 2 (newer)
  // The NEWER one resolves first, then the OLDER one resolves late.
  d2.resolve([{ id: 'newer' }]);
  await flush();
  d1.resolve([{ id: 'older' }]);
  await flush();
  assert.equal(h.applied.length, 1, 'only one apply committed');
  assert.equal(h.applied[0].rows[0].id, 'newer', 'the newer result wins; the stale one is dropped');
});

test('append is reported to apply/onLoading as a page append', async () => {
  const h = harness(() => Promise.resolve([{ id: 2 }]));
  h.runner.run({ params: { offset: 24 }, key: 'k', immediate: true, append: true });
  await flush();
  assert.equal(h.loads[0].append, true);
  assert.equal(h.applied[0].info.append, true);
});

test('a fetch error reaches onError (and not for a stale request)', async () => {
  const d1 = deferred(), d2 = deferred();
  const seqFetch = [() => d1.promise, () => d2.promise];
  let i = 0;
  const h = harness(() => seqFetch[i++]());
  h.runner.run({ params: { q: 'a' }, key: 'k1', immediate: true });
  h.runner.run({ params: { q: 'b' }, key: 'k2', immediate: true });
  d1.reject(new Error('boom-stale'));   // older fails
  d2.resolve([{ id: 'ok' }]);           // newer succeeds
  await flush();
  assert.equal(h.errors.length, 0, 'the stale error is swallowed');
  assert.equal(h.applied.length, 1);
});

test('reset() lets an identical query be sent again', async () => {
  const h = harness(() => Promise.resolve([]));
  h.runner.run({ params: { q: 'x' }, key: 'k', immediate: true });
  await flush();
  h.runner.reset();
  h.runner.run({ params: { q: 'x' }, key: 'k', immediate: true });
  await flush();
  assert.equal(h.calls.length, 2, 'after reset the same key is not deduped');
});

test('cancel() drops a pending debounced request and invalidates in-flight ones', async () => {
  const d = deferred();
  const h = harness(() => d.promise);
  h.runner.run({ params: { q: 'x' }, key: 'k', immediate: true });  // in-flight
  h.runner.run({ params: { q: 'y' }, key: 'k2' });                  // pending (debounced)
  assert.equal(h.clock.hasPending(), true);
  h.runner.cancel();
  assert.equal(h.clock.hasPending(), false, 'pending debounced request cleared');
  d.resolve([{ id: 1 }]);  // the in-flight one now lands
  await flush();
  assert.equal(h.applied.length, 0, 'the cancelled in-flight response is dropped');
});
