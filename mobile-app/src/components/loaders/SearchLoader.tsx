import { TakeoffLoader } from '../Loader';
import { BellLoader, KeyCardLoader, LightsOnLoader } from './HotelLoaders';
import { BalloonLoader, MountainLoader, RouteLoader, SailboatLoader } from './TourLoaders';

/** Every loader the full-screen searching screen can show. Flights keep the take-off. */
export type HotelLoaderId = 'lights' | 'keycard' | 'bell';
export type TourLoaderId = 'mountain' | 'sailboat' | 'balloon' | 'route';
export type SearchLoaderId = 'takeoff' | HotelLoaderId | TourLoaderId;

export const HOTEL_LOADERS: readonly HotelLoaderId[] = ['lights', 'keycard', 'bell'];
export const TOUR_LOADERS: readonly TourLoaderId[] = ['mountain', 'sailboat', 'balloon', 'route'];

/** One searching animation, on navy, `width` points wide. */
export function SearchLoader({ id, width = 300, label }: { id: SearchLoaderId; width?: number; label: string }) {
  switch (id) {
    case 'lights':
      return <LightsOnLoader width={width} label={label} />;
    case 'keycard':
      return <KeyCardLoader width={width} label={label} />;
    case 'bell':
      return <BellLoader width={width} label={label} />;
    case 'mountain':
      return <MountainLoader width={width} label={label} />;
    case 'sailboat':
      return <SailboatLoader width={width} label={label} />;
    case 'balloon':
      return <BalloonLoader width={width} label={label} />;
    case 'route':
      return <RouteLoader width={width} label={label} />;
    default:
      return <TakeoffLoader width={width} tone="onDark" label={label} />;
  }
}
