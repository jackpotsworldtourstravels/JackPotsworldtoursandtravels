import * as SecureStore from 'expo-secure-store';
import * as SystemUI from 'expo-system-ui';
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type PropsWithChildren } from 'react';
import { Appearance, Platform } from 'react-native';

import { colors } from '@/theme';
import { applyScheme, appliedScheme, paletteVersion, resolveScheme, type ColorScheme, type ThemePreference } from '@/theme/scheme';

const KEY = 'jw.theme';
const PREFERENCES: readonly ThemePreference[] = ['system', 'light', 'dark'];
const isPreference = (v: unknown): v is ThemePreference => PREFERENCES.includes(v as ThemePreference);

/** The saved choice, read at once so the first frame is already in the right theme. Web keeps it for the tab only. */
let webPreference: ThemePreference = 'system';
function readPreference(): ThemePreference {
  if (Platform.OS === 'web') return webPreference;
  try {
    const v = SecureStore.getItem(KEY);
    return isPreference(v) ? v : 'system';
  } catch {
    return 'system';
  }
}
function savePreference(p: ThemePreference) {
  if (Platform.OS === 'web') {
    webPreference = p;
    return;
  }
  SecureStore.setItemAsync(KEY, p).catch(() => undefined);
}

interface ThemeState {
  /** What the customer chose: System, Light or Dark. */
  preference: ThemePreference;
  /** What is showing. */
  scheme: ColorScheme;
  /** Changes with every switch; the app's screens are rebuilt under a new one. */
  version: number;
  setPreference: (p: ThemePreference) => void;
}

const ThemeContext = createContext<ThemeState | null>(null);

/**
 * Light, dark, or the phone's own setting. The choice is saved on the device and applied before the first frame.
 * Switching puts the other palette into `colors` and bumps `version`; the root navigator is keyed on it, so every
 * screen draws again in the new colours.
 */
export function ThemeProvider({ children }: PropsWithChildren) {
  const [preference, setPreferenceState] = useState<ThemePreference>(readPreference);
  const [system, setSystem] = useState<ColorScheme | null | undefined>(() => Appearance.getColorScheme());
  const scheme = resolveScheme(preference, system);
  // Before children render, so they read the right palette (a no-op when it is already showing).
  applyScheme(scheme);
  const version = paletteVersion();

  useEffect(() => {
    const sub = Appearance.addChangeListener(({ colorScheme }) => setSystem(colorScheme));
    return () => sub.remove();
  }, []);

  // The window behind the app (seen during transitions and the keyboard) follows the page colour.
  useEffect(() => {
    SystemUI.setBackgroundColorAsync(colors.bg).catch(() => undefined);
  }, [version]);

  const setPreference = useCallback((p: ThemePreference) => {
    savePreference(p);
    setPreferenceState(p);
  }, []);

  const value = useMemo(() => ({ preference, scheme: appliedScheme(), version, setPreference }), [preference, version, setPreference]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

/** Outside a ThemeProvider (a screen rendered on its own, as in tests): the palette showing, and no way to change it. */
const STANDALONE: ThemeState = { preference: 'system', scheme: 'light', version: 0, setPreference: () => undefined };

export function useTheme(): ThemeState {
  return useContext(ThemeContext) ?? { ...STANDALONE, scheme: appliedScheme(), version: paletteVersion() };
}

export const THEME_LABELS: Record<ThemePreference, string> = { system: 'System default', light: 'Light', dark: 'Dark' };
