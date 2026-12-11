import { Animated, Easing, Text, View } from 'react-native';

import { fontFamily } from '@/theme';

import { useLoop } from '../Loader';
import { Circle, LOADER, Pivot, Rect, Seg, Stage, Tri, sampled, sampledDeg, stops, styles, swing, unit } from './kit';

/**
 * THE HOLIDAY PACKAGE SEARCH LOADERS, from the approved mockups (Loading states page, Tour A · B · C · D), retimed so
 * each one's key moment lands within about a second.
 */

type LoaderProps = { width?: number; label?: string };
type U = (v: number) => number;

const linear = (from: number, to: number) => (p: number) => from + (to - from) * p;

/** A small bird: two little peaks, flapping. Drawn about (x, y). */
function Bird({ u, x, y, size, flap, phase }: { u: U; x: number; y: number; size: number; flap: Animated.Value; phase: number }) {
  const w = 10 * size;
  const h = 2.4 * size;
  return (
    <Pivot x={u(x + w / 2)} y={u(y - h / 2)} style={{ transform: [{ scaleY: sampled(flap, swing(1, 0.35), phase) }] }}>
      <Seg x1={u(-w / 2)} y1={u(h / 2)} x2={u(-w / 4)} y2={u(-h / 2)} width={u(1)} color={LOADER.goldLight} />
      <Seg x1={u(-w / 4)} y1={u(-h / 2)} x2={0} y2={u(h / 2)} width={u(1)} color={LOADER.goldLight} />
      <Seg x1={0} y1={u(h / 2)} x2={u(w / 4)} y2={u(-h / 2)} width={u(1)} color={LOADER.goldLight} />
      <Seg x1={u(w / 4)} y1={u(-h / 2)} x2={u(w / 2)} y2={u(h / 2)} width={u(1)} color={LOADER.goldLight} />
    </Pivot>
  );
}

/* ------------------------------------------------------------------ A · Mountain sunrise (3.6 s) */

// The trail from the foot of the hill to the summit flag, as a polyline in units.
const TRAIL: readonly (readonly [number, number])[] = [
  [84, 104],
  [90, 94],
  [84, 88],
  [96, 78],
  [104, 64],
  [110, 48],
  [116, 33],
];

/** Points every `step` units along a polyline, each with its fraction of the way along. */
function along(points: readonly (readonly [number, number])[], step: number) {
  const lens = points.slice(1).map(([x, y], i) => Math.hypot(x - points[i][0], y - points[i][1]));
  const total = lens.reduce((a, b) => a + b, 0);
  const out: { x: number; y: number; f: number }[] = [];
  for (let d = 0; d <= total; d += step) {
    let rest = d;
    let i = 0;
    while (i < lens.length - 1 && rest > lens[i]) rest -= lens[i++];
    const k = lens[i] === 0 ? 0 : rest / lens[i];
    out.push({ x: points[i][0] + (points[i + 1][0] - points[i][0]) * k, y: points[i][1] + (points[i + 1][1] - points[i][1]) * k, f: d / total });
  }
  return out;
}
const TRAIL_DOTS = along(TRAIL, 3.4);

export function MountainLoader({ width = 300, label = 'Loading' }: LoaderProps) {
  const u = unit(width);
  const t = useLoop(3600, Easing.linear, 0.5);
  const march = useLoop(1000);
  const flag = useLoop(1000);
  const flap = useLoop(500);
  const k = width / 200;
  const sunY = Animated.multiply(sampled(t, stops([[0, 14], [0.22, 0], [0.8, 0], [1, 14]])), k);
  const flagScale = swing(1, 0.7);

  return (
    <Stage width={width} label={label} testID="loader-mountain">
      {/* The sun, already peeking over the valley, up by ~0.8 s. */}
      <Animated.View style={[styles.fill, { transform: [{ translateY: sunY }] }]}>
        <Circle cx={u(150)} cy={u(48)} r={u(22)} color={LOADER.gold} style={{ opacity: 0.12 }} />
        <Circle cx={u(150)} cy={u(48)} r={u(11)} color={LOADER.goldLight} />
      </Animated.View>
      <Animated.View style={[styles.fill, { transform: [{ translateX: Animated.multiply(sampled(t, swing(0, -10)), k) }] }]}>
        <Rect box={{ left: u(164), top: u(26), width: u(22), height: u(6) }} color={LOADER.track} radius={u(3)} />
      </Animated.View>
      <Animated.View style={[styles.fill, { transform: [{ translateX: Animated.multiply(sampled(t, swing(0, -10), 0.28), k) }] }]}>
        <Rect box={{ left: u(30), top: u(28), width: u(18), height: u(5) }} color={LOADER.track} radius={u(2.5)} />
      </Animated.View>

      {/* Two ranges, each built from overlapping peaks, the far one with snow. */}
      <View style={[styles.abs, { left: u(8), top: 0, width: u(184), height: u(104), overflow: 'hidden' }]}>
        <Tri left={u(0)} right={u(96.2)} apexX={u(42)} top={u(54)} height={u(50)} color={LOADER.navy700} />
        <Tri left={u(46.3)} right={u(174.2)} apexX={u(108)} top={u(30)} height={u(74)} color={LOADER.navy700} />
        <Tri left={u(73.3)} right={u(184)} apexX={u(184)} top={u(46)} height={u(58)} color={LOADER.navy700} />
        <Tri left={u(99.7)} right={u(116.95)} apexX={u(108)} top={u(30)} height={u(10)} color={LOADER.goldLight} />
        <Tri left={u(36.96)} right={u(48.5)} apexX={u(42)} top={u(54)} height={u(6)} color={LOADER.goldLight} />
        <Tri left={u(170.6)} right={u(184)} apexX={u(184)} top={u(46)} height={u(7)} color={LOADER.goldLight} />
        <Tri left={u(0)} right={u(72)} apexX={u(30)} top={u(80)} height={u(24)} color={LOADER.track} />
        <Tri left={u(45.3)} right={u(153.6)} apexX={u(96)} top={u(72)} height={u(32)} color={LOADER.track} />
        <Tri left={u(108)} right={u(212)} apexX={u(160)} top={u(78)} height={u(26)} color={LOADER.track} />
      </View>

      {/* The trail up to the summit, its dashes marching upwards. */}
      {TRAIL_DOTS.map((d) => (
        <Animated.View key={`${d.x.toFixed(1)}-${d.y.toFixed(1)}`} style={[styles.fill, { opacity: sampled(march, swing(1, 0.25), (d.f * 6) % 1) }]}>
          <Circle cx={u(d.x)} cy={u(d.y)} r={u(0.7)} color={LOADER.gold} />
        </Animated.View>
      ))}
      <Rect box={{ left: u(115.55), top: u(18), width: u(0.9), height: u(12) }} color={LOADER.goldLight} />
      <Animated.View
        style={[
          styles.abs,
          {
            left: u(116),
            top: u(18),
            width: 0,
            height: 0,
            borderTopWidth: u(2.5),
            borderBottomWidth: u(2.5),
            borderLeftWidth: u(9),
            borderTopColor: 'transparent',
            borderBottomColor: 'transparent',
            borderLeftColor: LOADER.gold,
            transform: [{ translateX: sampled(flag, (p) => -((1 - flagScale(p)) * u(9)) / 2) }, { scaleX: sampled(flag, flagScale) }],
          },
        ]}
      />

      {/* Birds gliding across. */}
      {[
        { x: 20, y: 36, size: 1, phase: 0 },
        { x: 10, y: 44, size: 0.8, phase: 0.25 / 3.6 },
        { x: 26, y: 50, size: 0.8, phase: 0.5 / 3.6 },
      ].map((b) => (
        <Animated.View
          key={`${b.x}-${b.y}`}
          style={[
            styles.fill,
            {
              opacity: sampled(t, stops([[0, 0], [0.04, 1], [0.82, 1], [1, 0]], false), b.phase),
              transform: [{ translateX: Animated.multiply(sampled(t, linear(0, 150), b.phase), k) }],
            },
          ]}
        >
          <Bird u={u} x={b.x} y={b.y} size={b.size} flap={flap} phase={b.phase * 7} />
        </Animated.View>
      ))}
    </Stage>
  );
}

/* ------------------------------------------------------------------ B · Island & sailboat (4.0 s) */

/** A row of little wave crests that rolls left forever. */
function WaveRow({ u, top, color, roll }: { u: U; top: number; color: string; roll: Animated.Value }) {
  return (
    <Animated.View style={[styles.abs, { left: u(-8), top: u(top), flexDirection: 'row', transform: [{ translateX: roll.interpolate({ inputRange: [0, 1], outputRange: [0, -u(16)] }) }] }]}>
      {Array.from({ length: 26 }, (_, i) => (
        <View
          key={i}
          style={{
            width: u(8),
            height: u(3),
            borderTopLeftRadius: u(4),
            borderTopRightRadius: u(4),
            borderTopWidth: u(1.2),
            borderLeftWidth: u(1.2),
            borderRightWidth: u(1.2),
            borderColor: color,
          }}
        />
      ))}
    </Animated.View>
  );
}

export function SailboatLoader({ width = 300, label = 'Loading' }: LoaderProps) {
  const u = unit(width);
  const k = width / 200;
  const t = useLoop(4000, Easing.linear, 0.3);
  const bob = useLoop(1400);
  const front = useLoop(1600);
  const back = useLoop(2200);
  const palm = useLoop(2400);
  const shimmer = useLoop(1600);
  const flap = useLoop(600);
  const sea = { left: u(8), top: u(86), width: u(184), height: u(22) };

  return (
    <Stage width={width} label={label} testID="loader-sailboat">
      <Circle cx={u(52)} cy={u(80)} r={u(22)} color={LOADER.gold} style={{ opacity: 0.12 }} />
      <Circle cx={u(52)} cy={u(80)} r={u(12)} color={LOADER.goldLight} />
      <View style={[styles.abs, sea, { borderRadius: u(3), backgroundColor: LOADER.track, overflow: 'hidden' }]}>
        {[
          [32, 3.5, 24, 0],
          [36, 7.5, 16, 0.3 / 1.6],
          [40, 11.5, 8, 0.6 / 1.6],
        ].map(([x, y, w, phase]) => (
          <Animated.View key={`${x}`} style={[styles.fill, { opacity: sampled(shimmer, swing(0.25, 0.7), phase) }]}>
            <Rect box={{ left: u(x), top: u(y), width: u(w), height: u(1.2) }} color={LOADER.goldLight} radius={u(0.6)} />
          </Animated.View>
        ))}
      </View>

      {/* The island and its palm, fronds swaying. */}
      <Rect box={{ left: u(126), top: u(81), width: u(48), height: u(12) }} color={LOADER.goldDeep} radius={u(6)} />
      <Rect box={{ left: u(130), top: u(82.5), width: u(40), height: u(6) }} color={LOADER.gold} radius={u(3)} />
      <Seg x1={u(150)} y1={u(85)} x2={u(152)} y2={u(58)} width={u(2.4)} color={LOADER.goldInk} />
      <Pivot x={u(152)} y={u(58)} style={{ transform: [{ rotate: sampledDeg(palm, swing(-4, 4)) }] }}>
        {/* Each frond arches out from the crown and droops at its tip. */}
        {[
          [-9, -3, -17, 3],
          [9, -3, 17, 3],
          [-5, -7, -11, -5],
          [5, -7, 11, -5],
        ].map(([mx, my, ex, ey]) => (
          <View key={`${ex}-${ey}`}>
            <Seg x1={0} y1={0} x2={u(mx)} y2={u(my)} width={u(2.2)} color={LOADER.gold} />
            <Seg x1={u(mx)} y1={u(my)} x2={u(ex)} y2={u(ey)} width={u(2.2)} color={LOADER.gold} />
          </View>
        ))}
      </Pivot>
      <Circle cx={u(150.5)} cy={u(60)} r={u(1.4)} color={LOADER.goldInk} />
      <Circle cx={u(153.5)} cy={u(60.5)} r={u(1.2)} color={LOADER.goldInk} />
      <Animated.View style={[styles.fill, { transform: [{ translateX: Animated.multiply(sampled(palm, swing(0, 8)), k) }, { translateY: Animated.multiply(sampled(palm, swing(0, -3)), k) }] }]}>
        <Bird u={u} x={164} y={34} size={1} flap={flap} phase={0} />
      </Animated.View>

      {/* The sailboat: on its way to the island, bobbing on the swell. */}
      <Animated.View
        style={[
          styles.fill,
          {
            opacity: sampled(t, stops([[0, 0], [0.05, 1], [0.82, 1], [1, 0]], false)),
            transform: [{ translateX: Animated.multiply(sampled(t, linear(-24, 36)), k) }],
          },
        ]}
      >
        <Pivot x={u(70)} y={u(90)} style={{ transform: [{ translateY: Animated.multiply(sampled(bob, swing(0, 1)), k) }, { rotate: sampledDeg(bob, swing(-3, 3)) }] }}>
          <Seg x1={0} y1={u(-4)} x2={0} y2={u(-29)} width={u(0.9)} color={LOADER.goldLight} />
          <View style={[styles.abs, { left: 0, top: u(-29), width: 0, height: 0, borderTopWidth: u(1), borderBottomWidth: u(1), borderLeftWidth: u(2.5), borderTopColor: 'transparent', borderBottomColor: 'transparent', borderLeftColor: LOADER.gold }]} />
          <View style={[styles.abs, { left: u(1), top: u(-26), width: 0, height: 0, borderBottomWidth: u(20), borderRightWidth: u(14), borderBottomColor: LOADER.goldLight, borderRightColor: 'transparent' }]} />
          <View style={[styles.abs, { left: u(-12), top: u(-23), width: 0, height: 0, borderBottomWidth: u(17), borderLeftWidth: u(11), borderBottomColor: LOADER.gold, borderLeftColor: 'transparent' }]} />
          <View style={[styles.abs, { left: u(-13), top: u(-4), width: u(17), height: 0, borderTopWidth: u(6), borderLeftWidth: u(4.5), borderRightWidth: u(4.5), borderTopColor: LOADER.gold, borderLeftColor: 'transparent', borderRightColor: 'transparent' }]} />
          <Rect box={{ left: u(-8), top: u(-2.4), width: u(16), height: u(0.9) }} color={LOADER.goldInk} />
        </Pivot>
      </Animated.View>

      {/* The waves, in front of the hull. */}
      <View style={[styles.abs, sea, { borderRadius: u(3), overflow: 'hidden' }]}>
        <WaveRow u={u} top={5.5} color={LOADER.wave} roll={front} />
        <WaveRow u={u} top={13.5} color={LOADER.navy600} roll={back} />
      </View>
    </Stage>
  );
}

/* ------------------------------------------------------------------ C · Hot-air balloon (float 3.2 s) */

export function BalloonLoader({ width = 300, label = 'Loading' }: LoaderProps) {
  const u = unit(width);
  const k = width / 200;
  const float = useLoop(3200);
  const drift = useLoop(4800);
  const flame = useLoop(450);
  const clouds = useLoop(6000, Easing.linear, 0.3);
  const lift = Animated.multiply(sampled(float, swing(0, -7)), k);
  const cloud = (phase: number) => ({
    opacity: sampled(clouds, stops([[0, 0], [0.06, 1], [0.8, 1], [1, 0]], false), phase),
    transform: [{ translateX: Animated.multiply(sampled(clouds, linear(0, -30), phase), k) }],
  });
  const flameScale = swing(1, 0.55);

  return (
    <Stage width={width} label={label} testID="loader-balloon">
      <Animated.View style={[styles.fill, cloud(0)]}>
        <Rect box={{ left: u(132), top: u(40), width: u(30), height: u(7) }} color={LOADER.track} radius={u(3.5)} />
        <Rect box={{ left: u(140), top: u(35), width: u(14), height: u(8) }} color={LOADER.track} radius={u(4)} />
      </Animated.View>
      <Animated.View style={[styles.fill, cloud(0.5)]}>
        <Rect box={{ left: u(34), top: u(56), width: u(26), height: u(6) }} color={LOADER.track} radius={u(3)} />
        <Rect box={{ left: u(40), top: u(52), width: u(12), height: u(7) }} color={LOADER.track} radius={u(3.5)} />
      </Animated.View>

      {/* A second balloon, far away. */}
      <Animated.View style={[styles.fill, { opacity: 0.65, transform: [{ translateY: Animated.multiply(sampled(float, swing(0, -7), 0.31), k) }] }]}>
        <Circle cx={u(158.4)} cy={u(30.5)} r={u(8.8)} color={LOADER.goldDeep} />
        <Rect box={{ left: u(156.6), top: u(22), width: u(3.6), height: u(17) }} color={LOADER.gold} radius={u(1.8)} />
        <Rect box={{ left: u(156.3), top: u(44), width: u(4.2), height: u(3)}} color={LOADER.goldInk} radius={u(0.6)} />
      </Animated.View>

      {/* Rolling hills, with a few trees. */}
      <View style={[styles.abs, { left: u(8), top: 0, width: u(184), height: u(104), overflow: 'hidden' }]}>
        <Circle cx={u(36)} cy={u(118)} r={u(44)} color={LOADER.navy700} />
        <Circle cx={u(142)} cy={u(112)} r={u(36)} color={LOADER.navy700} />
        <Tri left={u(142)} right={u(150)} apexX={u(146)} top={u(74)} height={u(10)} color={LOADER.navy600} />
        <Tri left={u(152)} right={u(158)} apexX={u(155)} top={u(76)} height={u(7)} color={LOADER.navy600} />
        <Circle cx={u(52)} cy={u(128)} r={u(34)} color={LOADER.track} />
        <Circle cx={u(142)} cy={u(124)} r={u(30)} color={LOADER.track} />
        <Circle cx={u(182)} cy={u(118)} r={u(26)} color={LOADER.track} />
        <Tri left={u(26)} right={u(34)} apexX={u(30)} top={u(89)} height={u(10)} color={LOADER.navy600} />
        <Tri left={u(36)} right={u(42)} apexX={u(39)} top={u(91)} height={u(7)} color={LOADER.navy600} />
      </View>

      {/* The balloon's shadow on the ground breathes as it rises and sinks. */}
      <Animated.View style={[styles.fill, { opacity: sampled(float, swing(0.3, 0.16)) }]}>
        <Animated.View style={[styles.abs, { left: u(89), top: u(96.2), width: u(22), height: u(3.6), borderRadius: u(1.8), backgroundColor: '#000000', transform: [{ scale: sampled(float, swing(1, 0.78)) }] }]} />
      </Animated.View>

      {/* The balloon: striped envelope, burner flame, basket. */}
      <Animated.View style={[styles.fill, { transform: [{ translateX: Animated.multiply(sampled(drift, swing(-4, 4)), k) }, { translateY: lift }] }]}>
        <Circle cx={u(100)} cy={u(38)} r={u(22)} color={LOADER.gold} />
        <View style={[styles.abs, { left: u(80), top: u(52), width: u(10), height: 0, borderTopWidth: u(12), borderLeftWidth: u(15), borderRightWidth: u(15), borderTopColor: LOADER.gold, borderLeftColor: 'transparent', borderRightColor: 'transparent' }]} />
        <Rect box={{ left: u(93.5), top: u(16), width: u(13), height: u(46) }} color={LOADER.goldLight} radius={u(6.5)} />
        <Seg x1={u(88)} y1={u(22)} x2={u(91)} y2={u(56)} width={u(1.6)} color={LOADER.goldDeep} />
        <Seg x1={u(112)} y1={u(22)} x2={u(109)} y2={u(56)} width={u(1.6)} color={LOADER.goldDeep} />
        <Rect box={{ left: u(93.5), top: u(62), width: u(13), height: u(3) }} color={LOADER.goldDeep} radius={u(1)} />
        <Animated.View
          style={[
            styles.abs,
            {
              left: u(98.6),
              top: u(64.5),
              width: u(2.8),
              height: u(7.5),
              borderRadius: u(1.4),
              backgroundColor: LOADER.goldLight,
              opacity: sampled(flame, swing(0.95, 0.5)),
              transform: [{ translateY: sampled(flame, (p) => ((1 - flameScale(p)) * u(7.5)) / 2) }, { scaleY: sampled(flame, flameScale) }],
            },
          ]}
        />
        <Seg x1={u(95)} y1={u(65)} x2={u(96)} y2={u(74)} width={u(0.7)} color={LOADER.goldLight} />
        <Seg x1={u(105)} y1={u(65)} x2={u(104)} y2={u(74)} width={u(0.7)} color={LOADER.goldLight} />
        <Rect box={{ left: u(94.5), top: u(73.4), width: u(11), height: u(1.6) }} color={LOADER.goldDeep} radius={u(0.8)} />
        <Rect box={{ left: u(95), top: u(74.6), width: u(10), height: u(7) }} color={LOADER.goldInk} radius={u(1.2)} />
      </Animated.View>
    </Stage>
  );
}

/* ------------------------------------------------------------------ D · Route & pins (3.6 s) */

type Pt = readonly [number, number];
const quad = (p0: Pt, c: Pt, p1: Pt, t: number): Pt => [
  (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p1[0],
  (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p1[1],
];
const P1: Pt = [46, 82];
const P2: Pt = [100, 40];
const P3: Pt = [154, 74];
const C1: Pt = [58, 42];
const C2: Pt = [134, 38];
// Nine dots per leg, lighting in order: Day 1 → Day 2 by ~0.65 s, Day 2 → Day 3 by ~1.3 s.
const ROUTE = [
  ...Array.from({ length: 9 }, (_, i) => ({ at: quad(P1, C1, P2, (i + 1) / 10), on: 0.04 + (0.13 * i) / 8 })),
  ...Array.from({ length: 9 }, (_, i) => ({ at: quad(P2, C2, P3, (i + 1) / 10), on: 0.23 + (0.13 * i) / 8 })),
];
const FAINT = [...Array.from({ length: 20 }, (_, i) => quad(P1, C1, P2, i / 20)), ...Array.from({ length: 21 }, (_, i) => quad(P2, C2, P3, i / 20))];
const drop = (at: number) =>
  stops([[0, -8], [Math.max(0, at - 0.03), -8], [at, 0], [at + 0.02, -2], [at + 0.04, 0], [1, 0]]);
const shown = (at: number) => stops([[0, 0], [Math.max(0, at - 0.03), 0], [at, 1], [0.86, 1], [0.94, 0], [1, 0]], false);

function Pin({ u, k, t, x, y, at, label, chipDx }: { u: U; k: number; t: Animated.Value; x: number; y: number; at: number; label: string; chipDx: number }) {
  const a = 10;
  return (
    <>
      <Rect box={{ left: u(x - 3.2), top: u(y - 0.4), width: u(6.4), height: u(2) }} color="#000000" radius={u(1)} style={{ opacity: 0.35 }} />
      <Animated.View style={[styles.fill, { opacity: sampled(t, shown(at)), transform: [{ translateY: Animated.multiply(sampled(t, drop(at)), k) }] }]}>
        <View
          style={[
            styles.abs,
            {
              left: u(x - a / 2),
              top: u(y - a * 0.7071 - a / 2),
              width: u(a),
              height: u(a),
              borderTopLeftRadius: u(a / 2),
              borderTopRightRadius: u(a / 2),
              borderBottomLeftRadius: u(a / 2),
              borderBottomRightRadius: 0,
              backgroundColor: LOADER.gold,
              transform: [{ rotate: '45deg' }],
            },
          ]}
        />
        <Circle cx={u(x)} cy={u(y - a * 0.7071)} r={u(2.2)} color={LOADER.bg} />
        <View style={[styles.abs, { left: u(x + chipDx), top: u(y - 26), width: u(20), height: u(8), borderRadius: u(4), backgroundColor: LOADER.bg, borderWidth: u(0.6), borderColor: LOADER.gold, alignItems: 'center', justifyContent: 'center' }]}>
          <Text allowFontScaling={false} style={{ fontFamily: fontFamily.sansExtraBold, fontSize: u(4.2), lineHeight: u(5.6), color: LOADER.goldLight }}>
            {label}
          </Text>
        </View>
      </Animated.View>
    </>
  );
}

export function RouteLoader({ width = 300, label = 'Loading' }: LoaderProps) {
  const u = unit(width);
  const k = width / 200;
  const t = useLoop(3600, Easing.linear, 0.6);
  const compass = useLoop(2400);

  return (
    <Stage width={width} label={label} testID="loader-route">
      {/* A folded paper map. */}
      <Rect box={{ left: u(20), top: u(10), width: u(160), height: u(96) }} color={LOADER.navy700} radius={u(8)} />
      <Rect box={{ left: u(73), top: u(10), width: u(54), height: u(96) }} color={LOADER.fold} />
      <Rect box={{ left: u(72.5), top: u(10), width: u(1), height: u(96) }} color={LOADER.track} />
      <Rect box={{ left: u(126.5), top: u(10), width: u(1), height: u(96) }} color={LOADER.track} />
      {[
        [40, 26, 36, 20],
        [48, 31, 20, 10],
        [126, 81, 40, 18],
        [138, 23, 24, 14],
      ].map(([x, y, w, h]) => (
        <View key={`${x}-${y}`} style={[styles.abs, { left: u(x), top: u(y), width: u(w), height: u(h), borderRadius: u(h / 2), borderWidth: u(0.8), borderColor: LOADER.track }]} />
      ))}

      {/* The route: faint, then lighting dot by dot from stop to stop. */}
      {FAINT.map(([x, y]) => (
        <Circle key={`f${x.toFixed(1)}-${y.toFixed(1)}`} cx={u(x)} cy={u(y)} r={u(0.6)} color={LOADER.wave} />
      ))}
      {ROUTE.map(({ at: [x, y], on }) => (
        <Animated.View key={`r${x.toFixed(1)}-${y.toFixed(1)}`} style={[styles.fill, { opacity: sampled(t, stops([[0, 0], [on, 0], [on + 0.02, 1], [0.86, 1], [0.94, 0], [1, 0]], false)) }]}>
          <Circle cx={u(x)} cy={u(y)} r={u(1.4)} color={LOADER.goldLight} />
        </Animated.View>
      ))}

      <Pin u={u} k={k} t={t} x={P1[0]} y={P1[1]} at={0.03} label="Day 1" chipDx={-26} />
      <Pin u={u} k={k} t={t} x={P2[0]} y={P2[1]} at={0.2} label="Day 2" chipDx={-10} />
      <Pin u={u} k={k} t={t} x={P3[0]} y={P3[1]} at={0.39} label="Day 3" chipDx={4} />

      {/* A compass, its needle swaying. */}
      <View style={[styles.abs, { left: u(157), top: u(17), width: u(14), height: u(14), borderRadius: u(7), backgroundColor: LOADER.bg, borderWidth: u(0.7), borderColor: LOADER.gold }]} />
      <Pivot x={u(164)} y={u(24)} style={{ transform: [{ rotate: sampledDeg(compass, swing(-14, 14)) }] }}>
        <Tri left={u(-1.8)} right={u(1.8)} apexX={0} top={u(-6.5)} height={u(6.5)} color={LOADER.goldLight} />
        <View style={[styles.abs, { left: u(-1.8), top: 0, width: 0, height: 0, borderTopWidth: u(6.5), borderLeftWidth: u(1.8), borderRightWidth: u(1.8), borderTopColor: LOADER.goldInk, borderLeftColor: 'transparent', borderRightColor: 'transparent' }]} />
      </Pivot>
    </Stage>
  );
}
