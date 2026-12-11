import { fireEvent, screen } from '@testing-library/react-native';

import { notificationsApi } from '@/api/endpoints/account';
import { discoveryApi } from '@/api/endpoints/discovery';
import HotelSearchScreen from '@/app/search/hotels';
import PackageSearchScreen from '@/app/search/packages';
import { buildCity } from '@/features/search/NightSkyline';

import { destinations, hotelList, packages } from '../fixtures/discovery';
import { renderWithClient, resetNavigation, router } from '../helpers/mocks';

jest.mock('expo-router', () => require('../helpers/mocks').routerModule);
jest.mock('@/providers/AuthProvider', () => require('../helpers/mocks').authModule);
jest.mock('@/api/endpoints/discovery', () => ({
  discoveryApi: { destinations: jest.fn(), hotels: jest.fn(), packages: jest.fn() },
}));
jest.mock('@/api/endpoints/account', () => ({
  notificationsApi: { unreadCount: jest.fn(), list: jest.fn(), markAllRead: jest.fn() },
}));
jest.mock('expo-web-browser', () => ({ openBrowserAsync: jest.fn() }));

const discovery = discoveryApi as jest.Mocked<typeof discoveryApi>;
const notifications = notificationsApi as jest.Mocked<typeof notificationsApi>;

beforeEach(() => {
  discovery.destinations.mockReset().mockResolvedValue(destinations);
  discovery.hotels.mockReset().mockResolvedValue(hotelList);
  discovery.packages.mockReset().mockResolvedValue(packages);
  notifications.unreadCount.mockReset().mockResolvedValue(0);
  resetNavigation();
});

describe.each([
  ['Hotels', HotelSearchScreen],
  ['Tour packages', PackageSearchScreen],
])('the %s search top bar', (title, Screen) => {
  it('has the menu, notifications and profile, and no back arrow: Home is in the menu', async () => {
    await renderWithClient(<Screen />);
    expect(screen.getByRole('header', { name: title })).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: 'Go back' })).toBeNull();
    expect(await screen.findByRole('button', { name: 'Notifications' })).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: 'Your profile' })).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: 'Open menu' }));
    await fireEvent.press(screen.getByText('Home'));
    expect(router.dismissTo).toHaveBeenLastCalledWith('/');
  });
});

describe('hotel search', () => {
  it('has one date-picker field for the stay, with the nights on it, and a gold Search', async () => {
    await renderWithClient(<HotelSearchScreen />);
    expect(screen.getByRole('button', { name: /^Check-in:/ })).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: /^Check-out:/ })).toBeOnTheScreen();
    expect(screen.getByText('1 night')).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: /^Guests and rooms:/ })).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: 'Search hotels' })).toBeOnTheScreen();
  });

  it('lists the cities with hotels, most first, each a one-tap search', async () => {
    await renderWithClient(<HotelSearchScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Hyderabad, 5 hotels' }));
    expect(router.push).toHaveBeenLastCalledWith({ pathname: '/hotels', params: { destination: 'hyderabad' } });
    // A city the destinations list doesn't know searches every hotel.
    await fireEvent.press(screen.getByRole('button', { name: 'Bengaluru, 1 hotel' }));
    expect(router.push).toHaveBeenLastCalledWith({ pathname: '/hotels', params: {} });
  });

  it('draws the same street every time, covering the screen', () => {
    const city = buildCity(360);
    expect(buildCity(360)).toEqual(city);
    const last = city[city.length - 1];
    expect(last.x + last.width).toBeGreaterThanOrEqual(360);
  });
});

describe('package search', () => {
  it('is a postcard from the place chosen, "anywhere" until one is', async () => {
    await renderWithClient(<PackageSearchScreen />);
    expect(screen.getByText('Greetings from…')).toBeOnTheScreen();
    expect(screen.getByRole('header', { name: 'Anywhere\nyou like' })).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: /^Destination:/ }));
    await fireEvent.press(await screen.findByRole('button', { name: 'Bali, Indonesia' }));
    expect(screen.getByRole('header', { name: 'Bali' })).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: 'Search packages' }));
    expect(router.push).toHaveBeenLastCalledWith({ pathname: '/packages', params: { destination: 'Bali' } });
  });

  it('shows the packages departing soonest as postcards, and View all opens every package', async () => {
    await renderWithClient(<PackageSearchScreen />);
    // Only packages with a real next departure; the rest have no date to show.
    expect(await screen.findByRole('button', { name: /^Goa, next departure Sat, 24 Oct, ₹30,900 per person$/ })).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: /^Dubai, next departure/ })).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: /^Goa Beach Escape/ })).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: /^Dubai, next departure/ }));
    expect(router.push).toHaveBeenLastCalledWith({ pathname: '/packages/[id]', params: { id: '12' } });
    await fireEvent.press(screen.getByRole('button', { name: 'View all packages' }));
    expect(router.push).toHaveBeenLastCalledWith('/packages');
  });
});
