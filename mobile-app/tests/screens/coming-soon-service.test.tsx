import { fireEvent, screen, waitFor } from '@testing-library/react-native';
import { Linking } from 'react-native';

import { engagementApi } from '@/api/endpoints/engagement';
import { ApiError } from '@/api/errors';
import ComingSoonServiceScreen from '@/app/services/[id]';
import { LIVE_SERVICES, SOON_SERVICES, soonService } from '@/features/services/catalog';
import { buildServiceRequest } from '@/features/services/serviceRequest';

import { renderWithClient, resetNavigation, router, signOut } from '../helpers/mocks';

jest.mock('expo-router', () => require('../helpers/mocks').routerModule);
jest.mock('@/providers/AuthProvider', () => require('../helpers/mocks').authModule);
jest.mock('@/api/endpoints/engagement', () => ({ engagementApi: { subscribeNewsletter: jest.fn(), sendContactMessage: jest.fn() } }));

const engagement = engagementApi as jest.Mocked<typeof engagementApi>;

const open = (id: string) => resetNavigation({ id }, { pathname: `/services/${id}`, segments: ['services', '[id]'] });

beforeEach(() => {
  engagement.sendContactMessage.mockReset().mockResolvedValue(undefined);
});

describe('The service catalogue', () => {
  it('lists three bookable services and six coming-soon ones, with no Gaming Tour Packages', () => {
    expect(LIVE_SERVICES.map((s) => s.href)).toEqual(['/flights', '/search/hotels', '/search/packages']);
    expect(SOON_SERVICES.map((s) => s.id)).toEqual(['cabs', 'buses', 'cruises', 'trains', 'visa', 'insurance']);
    expect(JSON.stringify([LIVE_SERVICES, SOON_SERVICES])).not.toMatch(/gaming/i);
  });

  it('finds a coming-soon service by id, and nothing else', () => {
    expect(soonService('cruises')?.label).toBe('Cruises');
    expect(soonService('hotels')).toBeNull();
    expect(soonService('gaming')).toBeNull();
    expect(soonService(undefined)).toBeNull();
  });
});

describe('Coming-soon service page', () => {
  it('says plainly that cabs cannot be booked yet, and offers a request and a call', async () => {
    open('cabs');
    await renderWithClient(<ComingSoonServiceScreen />);
    expect(screen.getByRole('header', { name: 'Cab bookings are coming soon' })).toBeOnTheScreen();
    expect(screen.getByText('Soon you’ll book cabs right here. Until then, send us a request and our team will get back to you.')).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: 'Request a cab' })).toBeOnTheScreen();
    const call = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
    await fireEvent.press(screen.getByRole('button', { name: 'Call +91 91778 47799' }));
    expect(call).toHaveBeenCalledWith('tel:+919177847799');
    call.mockRestore();
  });

  it('opens a request form, prefilled for a signed-in customer, that needs to know what they need', async () => {
    open('cabs');
    await renderWithClient(<ComingSoonServiceScreen />);
    await fireEvent.press(screen.getByRole('button', { name: 'Request a cab' }));
    expect(screen.getByLabelText('Your name').props.value).toBe('Asha Rao');
    expect(screen.getByLabelText('Email we can reply to').props.value).toBe('asha@example.com');

    await fireEvent.press(screen.getByRole('button', { name: 'Request a cab' }));
    expect(await screen.findByText('Tell us what you need.')).toBeOnTheScreen();
    expect(engagement.sendContactMessage).not.toHaveBeenCalled();
  });

  it('sends the request to the team, saying nothing was booked or charged', async () => {
    open('cabs');
    await renderWithClient(<ComingSoonServiceScreen />);
    await fireEvent.press(screen.getByRole('button', { name: 'Request a cab' }));
    await fireEvent.changeText(screen.getByLabelText('What do you need?'), 'Airport drop on 4 Dec, 2 people');
    await fireEvent.press(screen.getByRole('button', { name: 'Request a cab' }));

    await waitFor(() => expect(engagement.sendContactMessage).toHaveBeenCalledTimes(1));
    const sent = engagement.sendContactMessage.mock.calls[0][0];
    expect(sent).toMatchObject({ name: 'Asha Rao', email: 'asha@example.com', subject: 'Cabs request' });
    expect(sent.message).toContain('Airport drop on 4 Dec, 2 people');
    expect(sent.message).toContain('nothing was booked or charged');
    expect(await screen.findByText(/We’ve sent your request to our team\. They will reply to asha@example\.com\./)).toBeOnTheScreen();
  });

  it('says when a request could not be sent, and offers the phone and email instead', async () => {
    open('visa');
    signOut();
    engagement.sendContactMessage.mockRejectedValueOnce(new ApiError('server', { status: 503, message: 'down' }));
    await renderWithClient(<ComingSoonServiceScreen />);
    await fireEvent.press(screen.getByRole('button', { name: 'Ask about a visa' }));
    await fireEvent.changeText(screen.getByLabelText('What do you need?'), 'Tourist visa for Dubai');
    await fireEvent.changeText(screen.getByLabelText('Your name'), 'Ravi');
    await fireEvent.changeText(screen.getByLabelText('Email we can reply to'), 'ravi@example.com');
    await fireEvent.press(screen.getByRole('button', { name: 'Ask about a visa' }));
    expect(await screen.findByText(/We couldn’t send that just now/)).toBeOnTheScreen();
  });

  it('shows a clear dead end, with a way home, for a bookable or unknown service', async () => {
    for (const id of ['hotels', 'gaming']) {
      open(id);
      await renderWithClient(<ComingSoonServiceScreen />);
      expect(screen.getByRole('header', { name: 'We couldn’t find that service' })).toBeOnTheScreen();
      await fireEvent.press(screen.getByRole('button', { name: 'Back to Home' }));
      expect(router.replace).toHaveBeenLastCalledWith('/');
      screen.unmount();
    }
  });
});

describe('The request email', () => {
  it('leaves out a blank mobile number and keeps one that was given', () => {
    const cabs = soonService('cabs')!;
    const without = buildServiceRequest({ service: cabs, name: ' Asha ', email: 'a@example.com', mobile: '  ', details: 'A cab' });
    expect(without.name).toBe('Asha');
    expect(without.message).not.toContain('Mobile:');
    const withMobile = buildServiceRequest({ service: cabs, name: 'Asha', email: 'a@example.com', mobile: '+91 98765 43210', details: 'A cab' });
    expect(withMobile.message).toContain('Mobile: +91 98765 43210');
  });
});
