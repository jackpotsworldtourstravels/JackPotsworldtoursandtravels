'use strict';
/* Pure-helper tests for assets/js/hotel-map.js (H3.2).
 *
 *   run:  node --test frontend/tests/hotel-map.test.js
 *
 * Only the coordinate/marker helpers are exercised — they are deliberately free
 * of Leaflet and the DOM so they can be checked here. The Leaflet lifecycle
 * (mount/setRows) needs a browser and is verified in the live app instead.
 */
const test = require('node:test');
const assert = require('node:assert');
const path = require('path');

const HotelMap = require(path.join(__dirname, '..', 'assets', 'js', 'hotel-map.js'));

const HYD = { id: 1, name: 'Taj Palace', latitude: 17.4126, longitude: 78.4448, pricePerNight: 12500, stars: 5, location: 'Banjara Hills, Hyderabad' };
const BLR = { id: 6, name: 'Novotel Bengaluru', latitude: 12.956, longitude: 77.701, pricePerNight: 7300 };
const NOCO = { id: 99, name: 'Unknown', latitude: null, longitude: null, pricePerNight: 5000 };
const ZERO = { id: 98, name: 'Null Island', latitude: 0, longitude: 0, pricePerNight: 5000 };

test('validCoord accepts a real point and rejects null, 0,0 and out-of-range', () => {
  assert.equal(HotelMap.validCoord(HYD), true);
  assert.equal(HotelMap.validCoord(NOCO), false);
  assert.equal(HotelMap.validCoord(ZERO), false, '0,0 (null island) is treated as no coordinate');
  assert.equal(HotelMap.validCoord({ latitude: 91, longitude: 10 }), false);
  assert.equal(HotelMap.validCoord({ latitude: 10, longitude: 181 }), false);
  assert.equal(HotelMap.validCoord({ latitude: '17.41', longitude: '78.44' }), true, 'numeric strings coerce');
});

test('markerData maps only hotels with coordinates and keeps the shown price', () => {
  const data = HotelMap.markerData([HYD, NOCO, BLR, ZERO]);
  assert.equal(data.length, 2, 'two of four have usable coordinates');
  assert.deepEqual(data.map(d => d.id), ['1', '6']);
  const taj = data[0];
  assert.equal(taj.lat, 17.4126);
  assert.equal(taj.lng, 78.4448);
  assert.equal(taj.price, 12500);
  assert.match(taj.priceLabel, /12,500/, 'default formatter groups Indian-style');
});

test('markerData uses the caller price formatter and falls back to "On request"', () => {
  const data = HotelMap.markerData([HYD, { id: 2, name: 'X', latitude: 17, longitude: 78, pricePerNight: 0 }],
    n => 'INR ' + n);
  assert.equal(data[0].priceLabel, 'INR 12500');
  assert.equal(data[1].priceLabel, 'On request', 'a zero/absent price is never shown as ₹0');
});

test('markerData carries the nearest_airport through to the marker', () => {
  const withAir = Object.assign({}, HYD, { nearest_airport: { code: 'HYD', city: 'Hyderabad', distanceKm: 19.2 } });
  const [m] = HotelMap.markerData([withAir]);
  assert.deepEqual(m.nearestAirport, { code: 'HYD', city: 'Hyderabad', distanceKm: 19.2 });
});

test('withoutCoords counts exactly the unmappable rows', () => {
  const miss = HotelMap.withoutCoords([HYD, NOCO, BLR, ZERO]);
  assert.deepEqual(miss.map(h => h.id), [99, 98]);
});

test('boundsOf is the tightest box over mappable rows, null when none map', () => {
  const b = HotelMap.boundsOf([HYD, BLR, NOCO]);
  assert.equal(b.minLat, 12.956);
  assert.equal(b.maxLat, 17.4126);
  assert.equal(b.minLng, 77.701);
  assert.equal(b.maxLng, 78.4448);
  assert.equal(HotelMap.boundsOf([NOCO, ZERO]), null);
});

test('inBounds / filterByBounds select by viewport and drop coordinate-less rows', () => {
  // A box around Hyderabad only.
  const hyd = { minLat: 17.0, minLng: 78.0, maxLat: 17.6, maxLng: 78.7 };
  assert.equal(HotelMap.inBounds({ lat: 17.41, lng: 78.44 }, hyd), true);
  assert.equal(HotelMap.inBounds({ lat: 12.95, lng: 77.70 }, hyd), false);
  const kept = HotelMap.filterByBounds([HYD, BLR, NOCO], hyd);
  assert.deepEqual(kept.map(h => h.id), [1], 'Bengaluru and the no-coord hotel fall outside the Hyderabad viewport');
});
