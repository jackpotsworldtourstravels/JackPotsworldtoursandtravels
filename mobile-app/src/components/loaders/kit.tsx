import type { ReactNode } from 'react';
import { Animated, Easing, StyleSheet, View, type ViewStyle } from 'react-native';

/**
 * THE SEARCH LOADERS' KIT. Each loader is drawn, like the take-off, from plain Views in the mockups' 200 × 120 units
 * (their SVG viewBox) scaled to the loader's width, and moved only by opacity and transforms on React Native's own
 * Animated (native driver; no SVG or animation library, so the installed build needs nothing new).
 *
 * Timing comes from the mockups' CSS keyframes: a stop list per moving part, eased per segment, sampled into one
 * interpolation of a 0→1 loop. A part that starts later in the mockup (an `animation-delay`) gets a `phase`.
 */

export const LOADER = {
  bg: '#0A1120',
  glow: '#0F1B2E',
  navy700: '#16263F',
  track: '#1E3254',
  navy600: '#22375A',
  wave: '#2C4670',
  fold: '#192B46',
  gold: '#D9B26F',
  goldLight: '#F0D9A6',
  goldDeep: '#B48A2E',
  goldInk: '#85602A',
  red: '#E8604C',
  green: '#3CCB8E',
  white: '#FFFFFF',
} as const;

const EASE = Easing.inOut(Easing.ease);

/** A keyframe list as a function of the loop's progress p ∈ [0, 1], eased within each segment like CSS does. */
export function stops(points: readonly (readonly [number, number])[], eased = true): (p: number) => number {
  return (p) => {
    if (p <= points[0][0]) return points[0][1];
    for (let i = 1; i < points.length; i++) {
      const [t1, v1] = points[i];
      if (p <= t1) {
        const [t0, v0] = points[i - 1];
        const k = t1 === t0 ? 1 : (p - t0) / (t1 - t0);
        return v0 + (v1 - v0) * (eased ? EASE(k) : k);
      }
    }
    return points[points.length - 1][1];
  };
}

/** One interpolation of a 0→1 loop, sampled from `f`, shifted later by `phase` (a fraction of the loop). */
export function sampled(t: Animated.Value, f: (p: number) => number, phase = 0, n = 48) {
  const inputRange: number[] = [];
  const outputRange: number[] = [];
  for (let k = 0; k <= n; k++) {
    const x = k / n;
    inputRange.push(x);
    outputRange.push(f((((x - phase) % 1) + 1) % 1));
  }
  return t.interpolate({ inputRange, outputRange });
}

/** The same, for a rotation in degrees. */
export function sampledDeg(t: Animated.Value, f: (p: number) => number, phase = 0, n = 48) {
  const inputRange: number[] = [];
  const outputRange: string[] = [];
  for (let k = 0; k <= n; k++) {
    const x = k / n;
    inputRange.push(x);
    outputRange.push(`${f((((x - phase) % 1) + 1) % 1)}deg`);
  }
  return t.interpolate({ inputRange, outputRange });
}

/** A smooth there-and-back between a and b over the loop (0 → a, ½ → b, 1 → a). */
export const swing = (a: number, b: number) => (p: number) => a + (b - a) * (0.5 - 0.5 * Math.cos(p * 2 * Math.PI));

/** The loader's frame: the mockups' 200 × 120 units at `width`, announced as one progress bar. */
export function Stage({ width, label, testID, children }: { width: number; label: string; testID?: string; children: ReactNode }) {
  return (
    <View testID={testID} accessible accessibilityRole="progressbar" accessibilityLabel={label} style={{ width, height: width * 0.6 }}>
      {children}
    </View>
  );
}

/** Units → points for a loader `width` points wide. */
export const unit = (width: number) => (v: number) => (v * width) / 200;

type Box = { left: number; top: number; width: number; height: number };

/** A filled box with an optional corner radius. All numbers in points (already scaled). */
export function Rect({ box, color, radius = 0, style }: { box: Box; color: string; radius?: number; style?: ViewStyle }) {
  return <View style={[styles.abs, box, { backgroundColor: color, borderRadius: radius }, style]} />;
}

/** A round dot centred on (cx, cy). */
export function Circle({ cx, cy, r, color, style }: { cx: number; cy: number; r: number; color: string; style?: ViewStyle }) {
  return <View style={[styles.abs, { left: cx - r, top: cy - r, width: 2 * r, height: 2 * r, borderRadius: r, backgroundColor: color }, style]} />;
}

/**
 * A triangle standing on its base: apex at (apexX, top), base from `left` to `right` at `top + height`. Drawn with the
 * border trick, so it needs no SVG.
 */
export function Tri({ left, right, apexX, top, height, color }: { left: number; right: number; apexX: number; top: number; height: number; color: string }) {
  return (
    <View
      style={[
        styles.abs,
        {
          left,
          top,
          width: 0,
          height: 0,
          borderLeftWidth: apexX - left,
          borderRightWidth: right - apexX,
          borderBottomWidth: height,
          borderLeftColor: 'transparent',
          borderRightColor: 'transparent',
          borderBottomColor: color,
        },
      ]}
    />
  );
}

/** A straight stroke from (x1, y1) to (x2, y2), `width` thick, with round ends. */
export function Seg({ x1, y1, x2, y2, width, color }: { x1: number; y1: number; x2: number; y2: number; width: number; color: string }) {
  const len = Math.hypot(x2 - x1, y2 - y1);
  const angle = (Math.atan2(y2 - y1, x2 - x1) * 180) / Math.PI;
  return (
    <View
      style={[
        styles.abs,
        {
          left: (x1 + x2) / 2 - len / 2,
          top: (y1 + y2) / 2 - width / 2,
          width: len,
          height: width,
          borderRadius: width / 2,
          backgroundColor: color,
          transform: [{ rotate: `${angle}deg` }],
        },
      ]}
    />
  );
}

/** A zero-size group pinned at (x, y): rotate or scale it and its children turn about that point. */
export function Pivot({ x, y, style, children }: { x: number; y: number; style?: Animated.WithAnimatedValue<ViewStyle>; children: ReactNode }) {
  return <Animated.View style={[styles.abs, { left: x, top: y, width: 0, height: 0 }, style]}>{children}</Animated.View>;
}

export const styles = StyleSheet.create({
  abs: { position: 'absolute' },
  /** A layer the size of the loader: for parts that fade or move together. */
  fill: { position: 'absolute', left: 0, top: 0, right: 0, bottom: 0 },
});
