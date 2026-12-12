import type { Ionicons } from '@expo/vector-icons';

type IconName = keyof typeof Ionicons.glyphMap;

/**
 * THE SERVICES GRID (Home). Every service the customer can pick, in the order Home shows them. Three can be booked
 * in the app today and open their own search; the rest are not in the app yet, so each opens an honest "coming soon"
 * page where the customer can send the team a request. Gaming Tour Packages stay disabled and are not listed.
 */

export type LiveServiceId = 'flights' | 'hotels' | 'packages';
export type SoonServiceId = 'cabs' | 'buses' | 'cruises' | 'trains' | 'visa' | 'insurance';

export interface LiveService {
  id: LiveServiceId;
  label: string;
  icon: IconName;
  href: '/flights' | '/search/hotels' | '/search/packages';
}

export interface SoonService {
  id: SoonServiceId;
  label: string;
  icon: IconName;
  /** The page's headline. */
  title: string;
  /** What will be possible here one day. Never a promise of what the team can arrange today. */
  lead: string;
  /** The button that opens the request form, and sends it. */
  action: string;
}

export const LIVE_SERVICES: readonly LiveService[] = [
  { id: 'flights', label: 'Flights', icon: 'airplane-outline', href: '/flights' },
  { id: 'hotels', label: 'Hotels', icon: 'bed-outline', href: '/search/hotels' },
  { id: 'packages', label: 'Tour packages', icon: 'map-outline', href: '/search/packages' },
];

export const SOON_SERVICES: readonly SoonService[] = [
  { id: 'cabs', label: 'Cabs', icon: 'car-outline', title: 'Cab bookings are coming soon', lead: 'Soon you’ll book cabs right here.', action: 'Request a cab' },
  { id: 'buses', label: 'Buses', icon: 'bus-outline', title: 'Bus bookings are coming soon', lead: 'Soon you’ll book bus tickets right here.', action: 'Request a bus ticket' },
  { id: 'cruises', label: 'Cruises', icon: 'boat-outline', title: 'Cruise bookings are coming soon', lead: 'Soon you’ll book cruises right here.', action: 'Ask about a cruise' },
  { id: 'trains', label: 'Trains', icon: 'train-outline', title: 'Train bookings are coming soon', lead: 'Soon you’ll book train tickets right here.', action: 'Request a train ticket' },
  { id: 'visa', label: 'Visa', icon: 'document-text-outline', title: 'Visa help is coming soon', lead: 'Soon you’ll ask for visa help right here.', action: 'Ask about a visa' },
  { id: 'insurance', label: 'Insurance', icon: 'shield-checkmark-outline', title: 'Travel insurance is coming soon', lead: 'Soon you’ll buy travel insurance right here.', action: 'Ask about insurance' },
];

/** What every coming-soon page says after its lead: the one thing the app can honestly offer today. */
export const SOON_UNTIL_THEN = 'Until then, send us a request and our team will get back to you.';

/** A coming-soon service by its id, or null for anything else (a live service, a typo, a removed one). */
export function soonService(id: string | undefined): SoonService | null {
  return SOON_SERVICES.find((s) => s.id === id) ?? null;
}
