import { act, fireEvent, render, screen } from '@testing-library/react-native';
import * as SecureStore from 'expo-secure-store';
import { Pressable, Text } from 'react-native';

import { THEME_LABELS, ThemeProvider, useTheme } from '@/providers/ThemeProvider';
import { colors, darkColors, lightColors, themedStyles } from '@/theme';
import { applyScheme, resolveScheme } from '@/theme/scheme';

jest.mock('expo-secure-store', () => ({ getItem: jest.fn(() => null), setItemAsync: jest.fn(() => Promise.resolve()) }));
jest.mock('expo-system-ui', () => ({ setBackgroundColorAsync: jest.fn(() => Promise.resolve()) }));

afterEach(() => {
  applyScheme('light');
});

describe('the palette', () => {
  it('swaps every role colour for dark, and keeps the brand navy, gold and white', () => {
    applyScheme('dark');
    expect(colors.bg).toBe(darkColors.bg);
    expect(colors.surface).toBe(darkColors.surface);
    expect(colors.ink).toBe(darkColors.ink);
    expect(colors.navy900).toBe(lightColors.navy900);
    expect(colors.gold).toBe(lightColors.gold);
    expect(colors.white).toBe('#FFFFFF');
    applyScheme('light');
    expect(colors.bg).toBe(lightColors.bg);
  });

  it('gives text a light colour on dark surfaces, and dark on light ones', () => {
    // A rough luminance: the sum of the RGB channels.
    const lum = (hex: string) => [1, 3, 5].reduce((n, i) => n + parseInt(hex.slice(i, i + 2), 16), 0);
    expect(lum(lightColors.ink)).toBeLessThan(lum(lightColors.surface));
    expect(lum(darkColors.ink)).toBeGreaterThan(lum(darkColors.surface));
    expect(lum(darkColors.navyInk)).toBeGreaterThan(lum(darkColors.surface));
  });

  it('rebuilds themed styles for the palette in use', () => {
    const styles = themedStyles(() => ({ card: { backgroundColor: colors.surface } }));
    expect(styles.card.backgroundColor).toBe(lightColors.surface);
    applyScheme('dark');
    expect(styles.card.backgroundColor).toBe(darkColors.surface);
    expect(Object.keys(styles)).toEqual(['card']);
  });

  it('System default follows the phone; Light and Dark ignore it', () => {
    expect(resolveScheme('system', 'dark')).toBe('dark');
    expect(resolveScheme('system', null)).toBe('light');
    expect(resolveScheme('light', 'dark')).toBe('light');
    expect(resolveScheme('dark', 'light')).toBe('dark');
  });
});

function Probe() {
  const { preference, scheme, setPreference } = useTheme();
  return (
    <>
      <Text>{`${THEME_LABELS[preference]} / ${scheme}`}</Text>
      <Pressable accessibilityRole="button" accessibilityLabel="Dark" onPress={() => setPreference('dark')} />
    </>
  );
}

describe('the theme setting', () => {
  it('starts on System default, switches the palette when Dark is chosen, and saves the choice on the phone', async () => {
    await render(
      <ThemeProvider>
        <Probe />
      </ThemeProvider>,
    );
    expect(screen.getByText('System default / light')).toBeOnTheScreen();
    await act(async () => {
      fireEvent.press(screen.getByRole('button', { name: 'Dark' }));
    });
    expect(screen.getByText('Dark / dark')).toBeOnTheScreen();
    expect(colors.bg).toBe(darkColors.bg);
    expect(SecureStore.setItemAsync).toHaveBeenCalledWith('jw.theme', 'dark');
  });

  it("opens in the theme saved last time", async () => {
    (SecureStore.getItem as jest.Mock).mockReturnValueOnce('dark');
    await render(
      <ThemeProvider>
        <Probe />
      </ThemeProvider>,
    );
    expect(screen.getByText('Dark / dark')).toBeOnTheScreen();
  });
});
