import { LinearGradient } from 'expo-linear-gradient';
import { useMemo } from 'react';
import { Animated, Easing, StyleSheet, View, useWindowDimensions } from 'react-native';

import { useLoop } from '@/components/Loader';
import { colors, themedStyles } from '@/theme';

/** The skyline's own colours: a dusk sky, the buildings against it, and the lit windows. */
const SKY = ['#0B1530', '#1D2550', '#4A3A68', '#8A5A6A'] as const;
const BUILDING = '#0E1730';
const MOON = '#F6E7C4';
const SKYLINE_HEIGHT = 190;

interface Building {
  x: number;
  width: number;
  height: number;
  windows: { x: number; y: number; group: number }[];
}

/** A fixed pseudo-random sequence, so the city is the same street on every visit and every device. */
function seeded(seed: number) {
  let s = seed;
  return () => {
    s = (s * 1103515245 + 12345) % 2147483648;
    return s / 2147483648;
  };
}

/** Buildings from left to right until `width` is covered, each with a few lit windows in one of four groups. */
export function buildCity(width: number): Building[] {
  const rnd = seeded(7);
  const out: Building[] = [];
  let x = -4;
  while (x < width + 4) {
    const w = [26, 32, 38, 44][Math.floor(rnd() * 4)];
    const h = [90, 110, 130, 150, 170][Math.floor(rnd() * 5)];
    const windows: Building['windows'] = [];
    for (let wy = 10; wy < h - 8; wy += 14) {
      for (let wx = 6; wx < w - 6; wx += 9) {
        if (rnd() < 0.36) windows.push({ x: wx, y: wy, group: Math.floor(rnd() * 4) });
      }
    }
    out.push({ x, width: w, height: h, windows });
    x += w + [2, 4, 6][Math.floor(rnd() * 3)];
  }
  return out;
}

const STARS = [
  { top: 0.22, left: 0.11, group: 1 },
  { top: 0.36, left: 0.25, group: 2 },
  { top: 0.26, left: 0.44, group: 3 },
  { top: 0.18, left: 0.64, group: 1 },
  { top: 0.42, left: 0.56, group: 3 },
  { top: 0.33, left: 0.83, group: 2 },
  { top: 0.48, left: 0.08, group: 2 },
];

/**
 * HOTELS: a city at dusk. A moon, a few stars, and a row of buildings whose windows switch on and off at their own
 * pace, so the street looks lived in. Fills its parent; the hotel search sits under it. Still when motion is reduced
 * (and in tests), with every window lit.
 */
export function NightSkyline() {
  const { width } = useWindowDimensions();
  const city = useMemo(() => buildCity(width), [width]);
  // Three slow loops; group 0 stays lit. Each window takes one, so they never all blink together.
  const a = useLoop(3800, Easing.inOut(Easing.sin), 0.5);
  const b = useLoop(5200, Easing.inOut(Easing.sin), 0.5);
  const c = useLoop(6800, Easing.inOut(Easing.sin), 0.5);
  const glow = (t: Animated.Value) => t.interpolate({ inputRange: [0, 0.25, 0.5, 0.75, 1], outputRange: [0.2, 0.95, 0.95, 0.95, 0.2] });
  const groups = [0.9, glow(a), glow(b), glow(c)];

  return (
    <View style={StyleSheet.absoluteFill} pointerEvents="none" accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <LinearGradient colors={SKY} locations={[0, 0.45, 0.75, 1]} style={StyleSheet.absoluteFill} />
      {STARS.map((s, i) => (
        <Animated.View key={i} style={[styles.star, { top: `${s.top * 100}%`, left: `${s.left * 100}%`, opacity: groups[s.group] }]} />
      ))}
      <View style={styles.moon} />
      <LinearGradient colors={['rgba(217,146,106,0)', 'rgba(217,146,106,0.45)']} style={styles.horizon} />
      <View style={styles.city}>
        {city.map((bld, i) => (
          <View key={i} style={[styles.building, { left: bld.x, width: bld.width, height: bld.height }]}>
            {bld.windows.map((w, j) => (
              <Animated.View key={j} style={[styles.window, { left: w.x, top: w.y, opacity: groups[w.group] }]} />
            ))}
          </View>
        ))}
      </View>
    </View>
  );
}

const styles = themedStyles(() => ({
  star: { position: 'absolute', width: 2, height: 2, borderRadius: 1, backgroundColor: colors.white },
  moon: {
    position: 'absolute',
    top: '30%',
    right: 46,
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: MOON,
    shadowColor: MOON,
    shadowOpacity: 0.5,
    shadowRadius: 18,
    shadowOffset: { width: 0, height: 0 },
  },
  horizon: { position: 'absolute', left: 0, right: 0, bottom: 0, height: SKYLINE_HEIGHT },
  city: { position: 'absolute', left: 0, right: 0, bottom: 0, height: SKYLINE_HEIGHT, overflow: 'hidden' },
  building: { position: 'absolute', bottom: 0, backgroundColor: BUILDING },
  window: { position: 'absolute', width: 4, height: 6, backgroundColor: colors.goldLight },
}));
