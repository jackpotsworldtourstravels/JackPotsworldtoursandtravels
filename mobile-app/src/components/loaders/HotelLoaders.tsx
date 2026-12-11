import { Animated, Easing, Text, View } from 'react-native';

import { fontFamily } from '@/theme';

import { useLoop } from '../Loader';
import { Circle, LOADER, Rect, Seg, Stage, sampled, stops, styles, unit } from './kit';

/**
 * THE HOTEL SEARCH LOADERS, from the approved mockups (Loading states page, Hotel A · B · C), retimed so each one's
 * key moment lands within about a second: the searching screen is up for at least 1.2 s and often no longer.
 */

type LoaderProps = { width?: number; label?: string };

/* ------------------------------------------------------------------ A · Lights on (3.0 s) */

// When each floor starts to light, bottom floor first (fraction of the loop); all are lit by ~0.9 s.
const FLOOR_ON = [0.02, 0.07, 0.12, 0.17, 0.22];
const FLOOR_Y = [74, 62, 50, 38, 26];
const COL_X = [76, 89, 102, 115];
// Each window's small extra delay, in seconds, so a floor doesn't switch on as one block.
const WINDOW_DELAY = [
  [0, 0.12, 0.06, 0.18],
  [0.1, 0, 0.16, 0.06],
  [0.14, 0.04, 0, 0.1],
  [0.06, 0.16, 0, 0.12],
  [0, 0.1, 0.18, 0.05],
];
const floor = (on: number) => stops([[0, 0], [on, 0], [on + 0.05, 1], [0.8, 1], [0.9, 0], [1, 0]]);

export function LightsOnLoader({ width = 300, label = 'Loading' }: LoaderProps) {
  const u = unit(width);
  const t = useLoop(3000, Easing.linear, 0.5);
  const twinkle = useLoop(2400, Easing.linear, 0.5);
  const sign = sampled(t, stops([[0, 0.3], [0.24, 0.3], [0.3, 1], [0.82, 1], [0.92, 0.3], [1, 0.3]]));
  const door = sampled(t, floor(FLOOR_ON[0]));

  return (
    <Stage width={width} label={label} testID="loader-lights">
      {[
        [22, 20, 0.9, 0],
        [44, 34, 0.8, 0.25],
        [146, 12, 0.8, 0.5],
        [184, 46, 0.9, 0.75],
        [28, 52, 0.7, 0.375],
      ].map(([cx, cy, r, phase]) => (
        <Animated.View key={`${cx}`} style={[styles.fill, { opacity: sampled(twinkle, stops([[0, 0.2], [0.5, 1], [1, 0.2]]), phase) }]}>
          <Circle cx={u(cx)} cy={u(cy)} r={u(r)} color={LOADER.goldLight} />
        </Animated.View>
      ))}
      {/* The moon: a gold disc with a sky-coloured one over it. */}
      <Circle cx={u(166)} cy={u(24)} r={u(10)} color={LOADER.goldLight} />
      <Circle cx={u(171)} cy={u(21)} r={u(9)} color={LOADER.glow} />

      {/* The neighbours, dim. */}
      <Rect box={{ left: u(34), top: u(62), width: u(34), height: u(42) }} color={LOADER.navy700} />
      <Rect box={{ left: u(134), top: u(70), width: u(32), height: u(34) }} color={LOADER.navy700} />
      {[
        [40, 68], [54, 68], [40, 79], [54, 79], [40, 90], [54, 90], [140, 76], [153, 76], [140, 87], [153, 87],
      ].map(([x, y]) => (
        <Rect key={`n${x}-${y}`} box={{ left: u(x), top: u(y), width: u(6), height: u(5) }} color={LOADER.track} />
      ))}

      {/* The hotel tower, its roof and its sign. */}
      <Rect box={{ left: u(70), top: u(20), width: u(60), height: u(84) }} color={LOADER.navy700} />
      <Rect box={{ left: u(66), top: u(16), width: u(68), height: u(5) }} color={LOADER.track} radius={u(1.5)} />
      <View style={[styles.abs, { left: u(85), top: u(6), width: u(30), height: u(9), borderRadius: u(2), backgroundColor: LOADER.bg, borderWidth: u(0.8), borderColor: LOADER.gold, alignItems: 'center', justifyContent: 'center' }]}>
        <Animated.View style={[styles.fill, { opacity: sign }]}>
          <Text allowFontScaling={false} style={{ fontFamily: fontFamily.sansExtraBold, fontSize: u(5), lineHeight: u(6.5), letterSpacing: u(0.9), color: LOADER.gold }}>
            HOTEL
          </Text>
        </Animated.View>
      </View>

      {/* Every window dark, then each one lights in its turn. */}
      {FLOOR_Y.map((y) => COL_X.map((x) => <Rect key={`w${x}-${y}`} box={{ left: u(x), top: u(y), width: u(8), height: u(7) }} color={LOADER.bg} />))}
      {FLOOR_Y.map((y, row) =>
        COL_X.map((x, col) => (
          <Animated.View key={`l${x}-${y}`} style={[styles.fill, { opacity: sampled(t, floor(FLOOR_ON[row]), WINDOW_DELAY[row][col] / 3) }]}>
            <Rect box={{ left: u(x), top: u(y), width: u(8), height: u(7) }} color={(row + col) % 2 === 0 ? LOADER.goldLight : LOADER.gold} />
          </Animated.View>
        )),
      )}

      {/* The entrance: a lit door under a gold awning, its light on the pavement. */}
      <Rect box={{ left: u(93), top: u(88), width: u(14), height: u(16) }} color={LOADER.bg} />
      <Animated.View style={[styles.fill, { opacity: door }]}>
        <Rect box={{ left: u(93), top: u(88), width: u(14), height: u(16) }} color={LOADER.gold} />
        <Rect box={{ left: u(82), top: u(104), width: u(36), height: u(4) }} color={LOADER.gold} radius={u(2)} style={{ opacity: 0.35 }} />
      </Animated.View>
      <Rect box={{ left: u(99.6), top: u(88), width: u(0.8), height: u(16) }} color={LOADER.goldInk} />
      <Rect box={{ left: u(90), top: u(84), width: u(20), height: u(4) }} color={LOADER.gold} radius={u(1)} />
      <Rect box={{ left: u(10), top: u(104), width: u(180), height: u(1.5) }} color={LOADER.track} />
    </Stage>
  );
}

/* ------------------------------------------------------------------ B · Key card & door (3.2 s) */

const DOOR_SCALE = stops([[0, 1], [0.14, 1], [0.3, 0.3], [0.78, 0.3], [0.92, 1], [1, 1]]);
const DOOR_OPEN = (v: number) => stops([[0, 0], [0.14, 0], [0.3, v], [0.78, v], [0.92, 0], [1, 0]]);

export function KeyCardLoader({ width = 300, label = 'Loading' }: LoaderProps) {
  const u = unit(width);
  const t = useLoop(3200, Easing.linear, 0.5);
  const doorW = u(40);
  const scaleX = sampled(t, DOOR_SCALE);
  // Scale about the hinge (the door's left edge), not its middle.
  const hinge = sampled(t, (p) => -((1 - DOOR_SCALE(p)) * doorW) / 2);
  const cardY = sampled(t, stops([[0, 8], [0.1, 22], [0.12, 22], [0.22, 6], [0.92, -2], [1, 8]]));
  const cardOpacity = sampled(t, stops([[0, 1], [0.12, 1], [0.22, 0], [0.92, 0], [1, 1]]));
  const green = sampled(t, stops([[0, 0], [0.1, 0], [0.12, 1], [0.82, 1], [0.88, 0], [1, 0]]));
  const ping = sampled(t, stops([[0, 0.4], [0.1, 0.4], [0.13, 0.6], [0.26, 2.6], [1, 2.6]], false));
  const pingOpacity = sampled(t, stops([[0, 0], [0.1, 0], [0.13, 0.8], [0.26, 0], [1, 0]], false));

  return (
    <Stage width={width} label={label} testID="loader-keycard">
      {/* The room behind the door: warm light, a lamp and the end of a bed. */}
      <Rect box={{ left: u(74), top: u(18), width: doorW, height: u(86) }} color={LOADER.goldLight} />
      <Rect box={{ left: u(74), top: u(18), width: doorW, height: u(86) }} color={LOADER.gold} style={{ opacity: 0.35 }} />
      <Rect box={{ left: u(96), top: u(30), width: u(2), height: u(14) }} color={LOADER.goldInk} />
      <Rect box={{ left: u(92), top: u(38), width: u(10), height: u(6) }} color={LOADER.goldDeep} radius={u(1)} />
      <Rect box={{ left: u(80), top: u(88), width: u(30), height: u(8) }} color={LOADER.goldDeep} radius={u(1.5)} />
      <Rect box={{ left: u(82), top: u(84), width: u(11), height: u(5) }} color={LOADER.white} radius={u(1.5)} style={{ opacity: 0.85 }} />
      <Rect box={{ left: u(80), top: u(96), width: u(2), height: u(8) }} color={LOADER.goldInk} />
      <Rect box={{ left: u(108), top: u(96), width: u(2), height: u(8) }} color={LOADER.goldInk} />
      {/* Light spilling out onto the floor when the door is open. */}
      <Animated.View style={[styles.fill, { opacity: sampled(t, DOOR_OPEN(0.55)) }]}>
        <View
          style={[
            styles.abs,
            {
              left: u(74.8 - 24),
              top: u(104.8),
              width: u(38.4),
              height: 0,
              borderBottomWidth: u(12),
              borderLeftWidth: u(24),
              borderRightWidth: u(24),
              borderBottomColor: LOADER.goldLight,
              borderLeftColor: 'transparent',
              borderRightColor: 'transparent',
            },
          ]}
        />
      </Animated.View>

      {/* The door, swinging open on its hinge: room 204. */}
      <Animated.View style={[styles.abs, { left: u(74), top: u(18), width: doorW, height: u(86), transform: [{ translateX: hinge }, { scaleX }] }]}>
        <View style={{ flex: 1, backgroundColor: LOADER.navy700 }} />
        <View style={[styles.abs, { left: u(5), top: u(6), width: u(30), height: u(30), borderRadius: u(1), borderWidth: u(1.2), borderColor: LOADER.track }]} />
        <View style={[styles.abs, { left: u(5), top: u(42), width: u(30), height: u(38), borderRadius: u(1), borderWidth: u(1.2), borderColor: LOADER.track }]} />
        <View style={[styles.abs, { left: u(12), top: u(13), width: u(16), height: u(7), borderRadius: u(1.5), backgroundColor: LOADER.gold, alignItems: 'center', justifyContent: 'center' }]}>
          <Text allowFontScaling={false} style={{ fontFamily: fontFamily.sansExtraBold, fontSize: u(5), lineHeight: u(6.5), color: LOADER.bg }}>
            204
          </Text>
        </View>
        <Rect box={{ left: u(29), top: u(43.2), width: u(6), height: u(1.6) }} color={LOADER.gold} radius={u(0.8)} />
        <Circle cx={u(35)} cy={u(44)} r={u(1.6)} color={LOADER.gold} />
        <Animated.View style={[styles.fill, { backgroundColor: LOADER.bg, opacity: sampled(t, DOOR_OPEN(0.4)) }]} />
      </Animated.View>

      {/* The gold door frame. */}
      <Rect box={{ left: u(70.2), top: u(15), width: u(1.6), height: u(89) }} color={LOADER.gold} />
      <Rect box={{ left: u(116.2), top: u(15), width: u(1.6), height: u(89) }} color={LOADER.gold} />
      <Rect box={{ left: u(70.2), top: u(14.2), width: u(47.6), height: u(1.6) }} color={LOADER.gold} />

      {/* The key card, sliding into the lock and back out. */}
      <Animated.View style={[styles.abs, { left: u(125), top: u(24), opacity: cardOpacity, transform: [{ translateY: Animated.multiply(cardY, width / 200) }] }]}>
        <Rect box={{ left: 0, top: 0, width: u(10), height: u(15) }} color={LOADER.goldLight} radius={u(1.5)} />
        <Rect box={{ left: 0, top: u(3), width: u(10), height: u(2) }} color={LOADER.goldInk} />
        <Circle cx={u(5)} cy={u(10)} r={u(1.5)} color={LOADER.gold} />
      </Animated.View>

      {/* The lock, over the card's lower end; its light turns from red to green. */}
      <View style={[styles.abs, { left: u(124), top: u(52), width: u(12), height: u(22), borderRadius: u(2), backgroundColor: LOADER.navy700, borderWidth: u(0.8), borderColor: LOADER.gold }]} />
      <Rect box={{ left: u(127), top: u(54), width: u(6), height: u(1.3) }} color={LOADER.bg} radius={u(0.6)} />
      <Circle cx={u(130)} cy={u(69)} r={u(1.7)} color={LOADER.red} />
      <Animated.View style={[styles.fill, { opacity: green }]}>
        <Circle cx={u(130)} cy={u(69)} r={u(1.7)} color={LOADER.green} />
      </Animated.View>
      <Animated.View
        style={[
          styles.abs,
          { left: u(130 - 2.6), top: u(69 - 2.6), width: u(5.2), height: u(5.2), borderRadius: u(2.6), borderWidth: u(0.7), borderColor: LOADER.green, opacity: pingOpacity, transform: [{ scale: ping }] },
        ]}
      />
      <Rect box={{ left: u(20), top: u(104), width: u(160), height: u(1.5) }} color={LOADER.track} />
    </Stage>
  );
}

/* ------------------------------------------------------------------ C · Reception bell (2.8 s) */

const RING_A = stops([[0, 0.6], [0.07, 0.6], [0.09, 0.7], [0.35, 2.3], [1, 2.3]], false);
const RING_A_OP = stops([[0, 0], [0.07, 0], [0.09, 0.85], [0.35, 0], [1, 0]], false);
const RING_B = stops([[0, 0.6], [0.47, 0.6], [0.49, 0.7], [0.75, 2.3], [1, 2.3]], false);
const RING_B_OP = stops([[0, 0], [0.47, 0], [0.49, 0.85], [0.75, 0], [1, 0]], false);

export function BellLoader({ width = 300, label = 'Loading' }: LoaderProps) {
  const u = unit(width);
  const t = useLoop(2800, Easing.linear, 0.1);
  const press = sampled(t, stops([[0, 0], [0.04, 0], [0.07, 3], [0.12, 0], [0.44, 0], [0.47, 3], [0.52, 0], [1, 0]]));
  const wobX = stops([[0, 1], [0.06, 1], [0.09, 1.03], [0.13, 0.99], [0.17, 1], [0.46, 1], [0.49, 1.03], [0.53, 0.99], [0.57, 1], [1, 1]]);
  const wobY = stops([[0, 1], [0.06, 1], [0.09, 0.96], [0.13, 1.01], [0.17, 1], [0.46, 1], [0.49, 0.96], [0.53, 1.01], [0.57, 1], [1, 1]]);
  const bellH = u(34);
  const flash = sampled(t, stops([[0, 0], [0.07, 0], [0.09, 1], [0.19, 1], [0.27, 0], [0.47, 0], [0.49, 1], [0.59, 1], [0.67, 0], [1, 0]], false));
  const ring = (scale: (p: number) => number, op: (p: number) => number, phase: number) => (
    <Animated.View
      style={[
        styles.abs,
        {
          left: u(100 - 16),
          top: u(66 - 16),
          width: u(32),
          height: u(32),
          borderRadius: u(16),
          borderWidth: u(1),
          borderColor: LOADER.gold,
          opacity: sampled(t, op, phase),
          transform: [{ scale: sampled(t, scale, phase) }],
        },
      ]}
    />
  );

  return (
    <Stage width={width} label={label} testID="loader-bell">
      {ring(RING_A, RING_A_OP, 0)}
      {ring(RING_A, RING_A_OP, 0.18 / 2.8)}
      {ring(RING_B, RING_B_OP, 0)}
      {ring(RING_B, RING_B_OP, 0.18 / 2.8)}
      <Animated.View style={[styles.fill, { opacity: flash }]}>
        <Seg x1={u(64)} y1={u(60)} x2={u(57)} y2={u(56)} width={u(1.6)} color={LOADER.goldLight} />
        <Seg x1={u(62)} y1={u(69)} x2={u(54)} y2={u(69)} width={u(1.6)} color={LOADER.goldLight} />
        <Seg x1={u(64)} y1={u(78)} x2={u(57)} y2={u(82)} width={u(1.6)} color={LOADER.goldLight} />
        <Seg x1={u(136)} y1={u(60)} x2={u(143)} y2={u(56)} width={u(1.6)} color={LOADER.goldLight} />
        <Seg x1={u(138)} y1={u(69)} x2={u(146)} y2={u(69)} width={u(1.6)} color={LOADER.goldLight} />
        <Seg x1={u(136)} y1={u(78)} x2={u(143)} y2={u(82)} width={u(1.6)} color={LOADER.goldLight} />
      </Animated.View>

      {/* The front desk, its RECEPTION plaque and a room key. */}
      <Rect box={{ left: u(36), top: u(100), width: u(128), height: u(14) }} color={LOADER.navy700} />
      <Rect box={{ left: u(30), top: u(96), width: u(140), height: u(4) }} color={LOADER.track} radius={u(2)} />
      <View style={[styles.abs, { left: u(38), top: u(80), width: u(30), height: u(16), borderRadius: u(2), backgroundColor: LOADER.navy700, borderWidth: u(0.6), borderColor: LOADER.gold, alignItems: 'center', justifyContent: 'center' }]}>
        <Text allowFontScaling={false} style={{ fontFamily: fontFamily.sansExtraBold, fontSize: u(3.6), lineHeight: u(5), letterSpacing: u(0.4), color: LOADER.gold }}>
          RECEPTION
        </Text>
      </View>
      <View style={[styles.abs, { left: u(148 - 3.2), top: u(90 - 3.2), width: u(6.4), height: u(6.4), borderRadius: u(3.2), borderWidth: u(1.2), borderColor: LOADER.gold }]} />
      <Rect box={{ left: u(151), top: u(89.3), width: u(8), height: u(1.4) }} color={LOADER.gold} radius={u(0.6)} />
      <Rect box={{ left: u(156), top: u(90.6), width: u(1.4), height: u(2.4) }} color={LOADER.gold} />
      <Rect box={{ left: u(160), top: u(85), width: u(6), height: u(9) }} color={LOADER.goldDeep} radius={u(1)} />

      {/* The bell: it squashes a little on its base as it rings. */}
      <Animated.View
        style={[
          styles.abs,
          {
            left: u(72),
            top: u(62),
            width: u(56),
            height: bellH,
            transform: [{ translateY: sampled(t, (p) => ((1 - wobY(p)) * bellH) / 2) }, { scaleX: sampled(t, wobX) }, { scaleY: sampled(t, wobY) }],
          },
        ]}
      >
        <View style={[styles.abs, { left: u(4), top: 0, width: u(48), height: u(26), borderTopLeftRadius: u(24), borderTopRightRadius: u(24), backgroundColor: LOADER.gold }]} />
        <View style={[styles.abs, { left: u(11), top: u(8), width: u(6), height: u(12), borderRadius: u(3), backgroundColor: LOADER.goldLight, opacity: 0.7, transform: [{ rotate: '28deg' }] }]} />
        <Rect box={{ left: 0, top: u(26), width: u(56), height: u(8) }} color={LOADER.goldDeep} radius={u(3)} />
        <Rect box={{ left: u(3), top: u(26), width: u(50), height: u(1.5) }} color={LOADER.gold} radius={u(0.75)} />
      </Animated.View>
      {/* The plunger, pressed twice. */}
      <Animated.View style={[styles.fill, { transform: [{ translateY: Animated.multiply(press, width / 200) }] }]}>
        <Rect box={{ left: u(98.5), top: u(57), width: u(3), height: u(6.5) }} color={LOADER.goldDeep} />
        <Rect box={{ left: u(94.5), top: u(53.4), width: u(11), height: u(5.2) }} color={LOADER.goldLight} radius={u(2.6)} />
      </Animated.View>
    </Stage>
  );
}
