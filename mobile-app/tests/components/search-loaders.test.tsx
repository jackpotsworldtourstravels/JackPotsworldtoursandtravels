import { render, screen } from '@testing-library/react-native';

import { SearchLoader, type SearchLoaderId } from '@/components/loaders/SearchLoader';
import { SearchingScreen } from '@/components/SearchingScreen';

const IDS: SearchLoaderId[] = ['lights', 'keycard', 'bell', 'mountain', 'sailboat', 'balloon', 'route'];

describe('the search loaders', () => {
  it.each(IDS)('%s draws, and tells a screen reader what is happening', async (id) => {
    await render(<SearchLoader id={id} label="Finding the best stays in Hyderabad" />);
    expect(screen.getByTestId(`loader-${id}`)).toBeOnTheScreen();
    expect(screen.getByRole('progressbar', { name: 'Finding the best stays in Hyderabad' })).toBeOnTheScreen();
  });

  it('is the take-off unless told otherwise', async () => {
    await render(<SearchLoader id="takeoff" label="Searching" />);
    expect(screen.getByRole('progressbar', { name: 'Searching' })).toBeOnTheScreen();
    for (const id of IDS) expect(screen.queryByTestId(`loader-${id}`)).toBeNull();
  });
});

describe('the searching screen', () => {
  it('shows the loader it is given, with the search in words and a way out', async () => {
    await render(<SearchingScreen visible title="Finding holidays in Goa" subtitle="All trip types" loader="sailboat" onCancel={() => undefined} />);
    expect(screen.getByTestId('loader-sailboat')).toBeOnTheScreen();
    expect(screen.getByText('Finding holidays in Goa')).toBeOnTheScreen();
    expect(screen.getByText('Cancel search')).toBeOnTheScreen();
  });

  it('keeps the take-off by default', async () => {
    await render(<SearchingScreen visible title="Searching" onCancel={() => undefined} />);
    for (const id of IDS) expect(screen.queryByTestId(`loader-${id}`)).toBeNull();
  });
});
