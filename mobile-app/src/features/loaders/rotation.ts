import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';

import { HOTEL_LOADERS, TOUR_LOADERS, type HotelLoaderId, type TourLoaderId } from '@/components/loaders/SearchLoader';

/**
 * WHICH SEARCH LOADER SHOWS. Flights always take off. Hotels and holiday packages each have several loaders, and
 * use them all:
 *
 *   - One is picked for each visit (each time the app opens), never the same as the visit before, so a customer
 *     searching again and again in one sitting sees one calm animation rather than a different one every time.
 *   - A package search that names a beach or island gets the sailboat; one that names the hills gets the mountains.
 *     Anything else takes the visit's pick.
 */

const KEYS = { hotel: 'jw.loader.hotel', tour: 'jw.loader.tour' } as const;

/** Any option but `last`, at random. */
export function pickNext<T>(options: readonly T[], last: T | null, random: () => number = Math.random): T {
  const pool = options.filter((o) => o !== last);
  const from = pool.length > 0 ? pool : options;
  return from[Math.min(from.length - 1, Math.floor(random() * from.length))];
}

const asHotel = (v: string | null): HotelLoaderId | null => (HOTEL_LOADERS as readonly string[]).includes(v ?? '') ? (v as HotelLoaderId) : null;
const asTour = (v: string | null): TourLoaderId | null => (TOUR_LOADERS as readonly string[]).includes(v ?? '') ? (v as TourLoaderId) : null;

/** This visit's picks. Random until the last visit's picks are read, which happens once at start-up. */
let visit: { hotel: HotelLoaderId; tour: TourLoaderId } = { hotel: pickNext(HOTEL_LOADERS, null), tour: pickNext(TOUR_LOADERS, null) };
let primed: Promise<void> | null = null;

interface PickStore {
  getItemAsync(key: string): Promise<string | null>;
  setItemAsync(key: string, value: string): Promise<void>;
}

/**
 * Read what the last visit showed, pick something different for this one, and remember it. Called once at app
 * start; failing to read or write only means the pick may repeat.
 */
export function primeLoaderRotation(store: PickStore | null = Platform.OS === 'web' ? null : SecureStore, random: () => number = Math.random): Promise<void> {
  if (primed) return primed;
  primed = (async () => {
    if (!store) return;
    try {
      const [h, t] = await Promise.all([store.getItemAsync(KEYS.hotel), store.getItemAsync(KEYS.tour)]);
      visit = { hotel: pickNext(HOTEL_LOADERS, asHotel(h), random), tour: pickNext(TOUR_LOADERS, asTour(t), random) };
      await Promise.all([store.setItemAsync(KEYS.hotel, visit.hotel), store.setItemAsync(KEYS.tour, visit.tour)]);
    } catch {
      // Keep the in-memory pick.
    }
  })();
  return primed;
}

/** For tests: forget this visit, as if the app had just opened. */
export function resetLoaderRotation(picks?: { hotel: HotelLoaderId; tour: TourLoaderId }) {
  primed = null;
  visit = picks ?? { hotel: pickNext(HOTEL_LOADERS, null), tour: pickNext(TOUR_LOADERS, null) };
}

export function hotelLoaderForVisit(): HotelLoaderId {
  return visit.hotel;
}

const BEACH = [
  'goa', 'maldives', 'andaman', 'port blair', 'havelock', 'lakshadweep', 'bali', 'phuket', 'krabi', 'pattaya', 'mauritius', 'seychelles',
  'pondicherry', 'puducherry', 'gokarna', 'varkala', 'kovalam', 'langkawi', 'boracay', 'beach', 'island',
];
const HILLS = [
  'kashmir', 'srinagar', 'gulmarg', 'pahalgam', 'manali', 'shimla', 'darjeeling', 'ooty', 'munnar', 'ladakh', 'leh', 'sikkim', 'gangtok',
  'mussoorie', 'nainital', 'coorg', 'kodaikanal', 'himachal', 'uttarakhand', 'spiti', 'auli', 'switzerland', 'nepal', 'bhutan', 'hill', 'mountain',
];

/** The package loader for a search: the sailboat for a beach or island, the mountains for the hills, else the visit's pick. */
export function packageLoaderFor(destination?: string | null): TourLoaderId {
  const d = (destination ?? '').toLowerCase();
  if (d && BEACH.some((w) => d.includes(w))) return 'sailboat';
  if (d && HILLS.some((w) => d.includes(w))) return 'mountain';
  return visit.tour;
}
