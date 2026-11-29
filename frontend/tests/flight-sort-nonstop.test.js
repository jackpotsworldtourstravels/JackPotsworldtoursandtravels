/* Phase 4 Feature G — the flight sort list, loaded for real.

   Loads assets/js/flight-filters.js in a VM with a FilterEngine shim that
   captures the config it passes to FilterEngine.create, then checks the SORTS:
     - every required Phase 4 mode is present (Best, Cheapest, Fastest, Earliest
       / Latest departure, and the new Non-stop first);
     - Non-stop first orders a direct flight ahead of a one-stop one, and a row
       with no stops data sorts last (never assumed direct);
     - it is available only when the result set actually carries stops data.

   run:  node frontend/tests/flight-sort-nonstop.test.js
*/
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const read = rel => fs.readFileSync(path.join(__dirname, '..', rel), 'utf8').replace(/\r\n/g, '\n');
const SRC = read('assets/js/flight-filters.js');

const failures = [];
const check = (c, m) => { if (!c) failures.push(m); };

let captured = null;
const sandbox = {
  FilterEngine: { create: cfg => { captured = cfg; return {}; } },
  console,
};
vm.runInNewContext(SRC, sandbox, { filename: 'flight-filters.js' });

check(captured && Array.isArray(captured.sorts), 'FilterEngine.create received a sorts list');
const sorts = (captured && captured.sorts) || [];
const byId = Object.fromEntries(sorts.map(s => [s.id, s]));

for (const id of ['best', 'cheapest', 'fastest', 'dep-asc', 'dep-desc', 'nonstop-first']) {
  check(!!byId[id], `required sort "${id}" is defined`);
}
check(byId['nonstop-first'] && byId['nonstop-first'].label === 'Non-stop first',
  'nonstop-first is labelled "Non-stop first"');

const ns = byId['nonstop-first'];
if (ns && typeof ns.key === 'function') {
  const direct = { stops: 0, departure: '09:00' };
  const oneStop = { stops: 1, departure: '06:00' };
  const unknown = { departure: '05:00' };            // no stops, no layovers
  check(ns.key(direct) < ns.key(oneStop), 'non-stop (0) sorts before one-stop (1)');
  check(ns.key(oneStop) < ns.key(unknown), 'a row with no stops data sorts after a one-stop');
}
if (ns && typeof ns.available === 'function') {
  check(ns.available([{ stops: 0 }]) === true, 'nonstop-first is available when stops data exists');
  check(ns.available([{ departure: '09:00' }]) === false, 'nonstop-first hidden when no row carries stops data');
}

if (failures.length) {
  console.error('FAIL - flight-sort-nonstop.test.js');
  failures.forEach(f => console.error('  - ' + f));
  process.exit(1);
}
console.log('PASS - flight-sort-nonstop.test.js (Non-stop first: present, orders correctly, honest availability)');
