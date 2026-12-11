import { StyleSheet } from 'react-native';

import { colors, darkColors, lightColors } from './tokens';

/** What `StyleSheet.create` accepts and returns. */
type Styles = Parameters<typeof StyleSheet.create>[0];

/** What the customer chose in Profile → Theme. `system` follows the phone's own light or dark setting. */
export type ThemePreference = 'system' | 'light' | 'dark';
/** What is on screen. */
export type ColorScheme = 'light' | 'dark';

let applied: ColorScheme = 'light';
let version = 0;

/** The scheme the palette is showing. */
export function appliedScheme(): ColorScheme {
  return applied;
}

/** Goes up by one each time the palette changes, so styles built for the old one are rebuilt. */
export function paletteVersion(): number {
  return version;
}

/** Puts the light or dark values into `colors`. Returns whether anything changed. */
export function applyScheme(scheme: ColorScheme): boolean {
  if (scheme === applied) return false;
  Object.assign(colors, scheme === 'dark' ? darkColors : lightColors);
  applied = scheme;
  version += 1;
  return true;
}

export function resolveScheme(preference: ThemePreference, system: ColorScheme | null | undefined): ColorScheme {
  if (preference === 'system') return system === 'dark' ? 'dark' : 'light';
  return preference;
}

/**
 * `StyleSheet.create`, built from the palette in use: the factory runs again after the theme changes, the first time
 * a style is read. Write `const styles = themedStyles(() => ({ ... }))` wherever a style uses `colors`.
 */
export function themedStyles<S extends Styles>(factory: () => S & Styles): Readonly<S> {
  let built: Readonly<S> | null = null;
  let builtFor = -1;
  const current = (): Readonly<S> => {
    if (built === null || builtFor !== version) {
      built = StyleSheet.create<S>(factory());
      builtFor = version;
    }
    return built as Readonly<S>;
  };
  return new Proxy({} as Readonly<S>, {
    get: (_target, key) => (current() as Record<string | symbol, unknown>)[key],
    has: (_target, key) => key in (current() as object),
    ownKeys: () => Reflect.ownKeys(current() as object),
    getOwnPropertyDescriptor: (_target, key) => {
      const d = Object.getOwnPropertyDescriptor(current() as object, key);
      return d ? { ...d, configurable: true } : undefined;
    },
  });
}
