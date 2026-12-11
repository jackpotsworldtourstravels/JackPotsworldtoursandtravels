import { HOTEL_LOADERS, TOUR_LOADERS } from '@/components/loaders/SearchLoader';
import { hotelLoaderForVisit, packageLoaderFor, pickNext, primeLoaderRotation, resetLoaderRotation } from '@/features/loaders/rotation';

/** An in-memory stand-in for the phone's secure store. */
function memoryStore(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial));
  return {
    data,
    getItemAsync: jest.fn(async (k: string) => data.get(k) ?? null),
    setItemAsync: jest.fn(async (k: string, v: string) => {
      data.set(k, v);
    }),
  };
}

beforeEach(() => resetLoaderRotation({ hotel: 'lights', tour: 'balloon' }));

describe('pickNext', () => {
  it('never repeats the last pick, whatever the dice say', () => {
    for (const r of [0, 0.2, 0.5, 0.8, 0.9999]) {
      expect(pickNext(HOTEL_LOADERS, 'keycard', () => r)).not.toBe('keycard');
      expect(HOTEL_LOADERS).toContain(pickNext(HOTEL_LOADERS, 'keycard', () => r));
    }
  });

  it('picks from all of them when there was no last pick', () => {
    const seen = new Set([0, 0.4, 0.8].map((r) => pickNext(HOTEL_LOADERS, null, () => r)));
    expect(seen).toEqual(new Set(HOTEL_LOADERS));
  });
});

describe('one pick per visit', () => {
  it('picks something other than last visit’s, and remembers it for next time', async () => {
    const store = memoryStore({ 'jw.loader.hotel': 'bell', 'jw.loader.tour': 'route' });
    await primeLoaderRotation(store, () => 0.99);
    expect(hotelLoaderForVisit()).not.toBe('bell');
    expect(packageLoaderFor('Anywhere')).not.toBe('route');
    expect(store.data.get('jw.loader.hotel')).toBe(hotelLoaderForVisit());
    expect(TOUR_LOADERS).toContain(store.data.get('jw.loader.tour'));
  });

  it('reads the store once per visit', async () => {
    const store = memoryStore();
    await primeLoaderRotation(store);
    await primeLoaderRotation(store);
    expect(store.getItemAsync).toHaveBeenCalledTimes(2); // one hotel key, one tour key
  });

  it('ignores something it does not recognise in the store', async () => {
    const store = memoryStore({ 'jw.loader.hotel': 'casino', 'jw.loader.tour': '' });
    await primeLoaderRotation(store);
    expect(HOTEL_LOADERS).toContain(hotelLoaderForVisit());
  });

  it('keeps going with its own pick when the store fails', async () => {
    const store = { getItemAsync: jest.fn().mockRejectedValue(new Error('locked')), setItemAsync: jest.fn() };
    await expect(primeLoaderRotation(store)).resolves.toBeUndefined();
    expect(hotelLoaderForVisit()).toBe('lights');
  });
});

describe('the package loader follows the destination', () => {
  it('sails to beaches and islands', () => {
    for (const d of ['Goa', 'North Goa Heritage Tour', 'Maldives', 'Andaman Islands', 'Bali']) expect(packageLoaderFor(d)).toBe('sailboat');
  });

  it('climbs to the hills', () => {
    for (const d of ['Kashmir', 'Manali & Shimla', 'Darjeeling', 'Munnar Hills', 'Switzerland']) expect(packageLoaderFor(d)).toBe('mountain');
  });

  it('uses this visit’s pick anywhere else', () => {
    for (const d of ['Dubai', 'Anywhere', '', undefined, null]) expect(packageLoaderFor(d)).toBe('balloon');
  });
});
