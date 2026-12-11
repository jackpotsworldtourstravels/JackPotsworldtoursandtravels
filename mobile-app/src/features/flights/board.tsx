import { Ionicons } from '@expo/vector-icons';
import { useEffect, useState, type ReactNode } from 'react';
import { Animated, Easing, Pressable, View, type StyleProp, type ViewStyle } from 'react-native';

import { ANIMATE, NATIVE_DRIVER, useReduceMotion } from '@/components/Loader';
import { Text } from '@/components/Text';
import { colors, fontFamily, radius, spacing, themedStyles } from '@/theme';

type IconName = keyof typeof Ionicons.glyphMap;

/**
 * THE DEPARTURE BOARD: the flight search drawn as an airport display. These are its pieces; the form
 * (`FlightSearchForm`) puts them together. Its colours are the `board*` tokens: a white board with pale fields in the
 * light theme, the near-black display in the dark one. The split-flap tiles are navy with gold letters in both, and
 * every control keeps the 48dp touch target.
 */
const TILE_TOP = '#1B2D4A';
const TILE_BOTTOM = '#152540';

/** The board itself: a panel with a fine edge (white in light, near-black in dark). */
export function BoardPanel({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  return <View style={[styles.panel, style]}>{children}</View>;
}

/** A small tracked-capitals label on the board ("FROM", "DEPARTURE"). */
export function BoardLabel({ children }: { children: string }) {
  return (
    <Text variant="label" chrome numberOfLines={1} style={styles.label}>
      {children.toUpperCase()}
    </Text>
  );
}

/**
 * An airport code on split-flap tiles. When the code changes the tiles flip in one after another, as a departure board
 * does; with motion reduced (and in tests) they simply show the new code.
 */
export function FlapCode({ code, size = 'lg' }: { code: string | null; size?: 'lg' | 'md' }) {
  const letters = (code ?? '').padEnd(3, ' ').slice(0, 3).split('');
  const [flip] = useState(() => new Animated.Value(1));
  const reduce = useReduceMotion();
  useEffect(() => {
    if (!ANIMATE || reduce) {
      flip.setValue(1);
      return;
    }
    flip.setValue(0);
    const run = Animated.timing(flip, { toValue: 1, duration: 560, easing: Easing.out(Easing.cubic), useNativeDriver: NATIVE_DRIVER });
    run.start();
    return () => run.stop();
  }, [code, flip, reduce]);

  const tile = size === 'lg' ? styles.tileLg : styles.tileMd;
  const glyph = size === 'lg' ? styles.glyphLg : styles.glyphMd;
  return (
    <View style={styles.flaps}>
      {letters.map((ch, i) => {
        // Each tile starts a little after the one before: 0, 0.2, 0.4 of the way through, half the run each.
        const d = i * 0.2;
        const rotateX = flip.interpolate(
          i === 0 ? { inputRange: [0, 0.5, 1], outputRange: ['-90deg', '0deg', '0deg'] } : { inputRange: [0, d, d + 0.5, 1], outputRange: ['-90deg', '-90deg', '0deg', '0deg'] },
        );
        return (
          <Animated.View key={i} style={[styles.tile, tile, { transform: [{ perspective: 300 }, { rotateX }] }]}>
            <View style={styles.tileLower} />
            <Text chrome style={[styles.glyph, glyph]}>
              {ch.trim() === '' ? '–' : ch}
            </Text>
            <View style={styles.seam} />
          </Animated.View>
        );
      })}
    </View>
  );
}

/** A field on the board: an icon, a label, the value, and an optional chevron. Opens a picker. */
export function BoardField({
  icon,
  label,
  value,
  placeholder,
  accessibilityLabel,
  onPress,
  chevron = false,
  style,
}: {
  icon: IconName;
  label: string;
  value?: string;
  placeholder?: string;
  accessibilityLabel: string;
  onPress: () => void;
  chevron?: boolean;
  style?: StyleProp<ViewStyle>;
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityHint="Opens a picker"
      style={({ pressed }) => [styles.field, pressed && styles.pressed, style]}
    >
      <Ionicons name={icon} size={19} color={colors.gold} />
      <View style={styles.fieldText}>
        <BoardLabel>{label}</BoardLabel>
        <Text variant="bodyStrong" color={value ? 'boardText' : 'boardAccent'} numberOfLines={1} style={styles.fieldValue}>
          {value ?? placeholder}
        </Text>
      </View>
      {chevron ? <Ionicons name="chevron-down" size={16} color={colors.boardMuted} /> : null}
    </Pressable>
  );
}

/** The trip-type switch on the board: three tabs in a track, the chosen one navy. */
export function BoardTabs<T extends string>({ options, value, onChange, accessibilityLabel }: { options: { value: T; label: string }[]; value: T; onChange: (v: T) => void; accessibilityLabel: string }) {
  return (
    <View accessibilityRole="tablist" accessibilityLabel={accessibilityLabel} style={styles.tabs}>
      {options.map((o) => {
        const on = o.value === value;
        return (
          <Pressable
            key={o.value}
            onPress={() => onChange(o.value)}
            accessibilityRole="tab"
            accessibilityLabel={o.label}
            accessibilityState={{ selected: on }}
            hitSlop={{ top: 6, bottom: 6 }}
            style={({ pressed }) => [styles.tab, on && styles.tabOn, pressed && styles.pressed]}
          >
            <Text variant="small" chrome numberOfLines={1} color={on ? 'white' : 'boardMuted'} style={on ? styles.tabTextOn : styles.tabText}>
              {o.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

/** A chip on the board (special fares): gold when chosen, an outline otherwise. */
export function BoardChip({ label, icon, selected, onPress }: { label: string; icon: IconName; selected: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ selected }}
      hitSlop={{ top: 6, bottom: 6 }}
      style={({ pressed }) => [styles.chip, selected && styles.chipOn, pressed && styles.pressed]}
    >
      <Ionicons name={icon} size={15} color={selected ? colors.navy900 : colors.boardAccent} />
      <Text variant="small" chrome numberOfLines={1} color={selected ? 'navy900' : 'boardText2'} style={styles.chipText}>
        {label}
      </Text>
    </Pressable>
  );
}

/** A quiet action on the board ("Add another flight"): a dashed gold outline. */
export function BoardAction({ label, icon, disabled, onPress }: { label: string; icon: IconName; disabled?: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !!disabled }}
      style={({ pressed }) => [styles.action, disabled && styles.disabled, pressed && styles.pressed]}
    >
      <Ionicons name={icon} size={18} color={colors.boardAccent} />
      <Text variant="bodyStrong" chrome color="boardAccent">
        {label}
      </Text>
    </Pressable>
  );
}

const styles = themedStyles(() => ({
  panel: {
    backgroundColor: colors.boardFace,
    borderWidth: 1,
    borderColor: colors.boardEdge,
    borderRadius: 20,
    padding: spacing.s3,
    paddingBottom: spacing.s4,
    gap: spacing.s4,
    shadowColor: colors.navy900,
    shadowOffset: { width: 0, height: 12 },
    shadowOpacity: 0.22,
    shadowRadius: 24,
    elevation: 6,
  },
  label: { color: colors.boardMuted, letterSpacing: 1 },
  flaps: { flexDirection: 'row', gap: 4 },
  tile: { borderRadius: 6, backgroundColor: TILE_TOP, alignItems: 'center', justifyContent: 'center', overflow: 'hidden' },
  tileLg: { width: 32, height: 42 },
  tileMd: { width: 26, height: 34 },
  tileLower: { position: 'absolute', left: 0, right: 0, bottom: 0, height: '50%', backgroundColor: TILE_BOTTOM },
  seam: { position: 'absolute', left: 0, right: 0, top: '50%', height: 1, backgroundColor: colors.navy900 },
  glyph: { fontFamily: fontFamily.sansExtraBold, color: colors.goldLight, includeFontPadding: false },
  glyphLg: { fontSize: 25, lineHeight: 30 },
  glyphMd: { fontSize: 20, lineHeight: 24 },
  field: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s3,
    minHeight: 56,
    paddingHorizontal: spacing.s3,
    paddingVertical: spacing.s2,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.boardEdge,
    backgroundColor: colors.boardField,
  },
  fieldText: { flex: 1, minWidth: 0, gap: 2 },
  fieldValue: { fontFamily: fontFamily.sansExtraBold },
  tabs: { flexDirection: 'row', gap: 4, backgroundColor: colors.boardField, borderRadius: 12, padding: 3 },
  tab: { flex: 1, minHeight: 38, borderRadius: 10, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 4 },
  tabOn: { backgroundColor: colors.boardTabOn },
  tabText: { fontFamily: fontFamily.sansSemiBold },
  tabTextOn: { fontFamily: fontFamily.sansExtraBold },
  chip: { flexDirection: 'row', alignItems: 'center', gap: 6, minHeight: 36, paddingHorizontal: 12, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.boardEdge },
  chipOn: { backgroundColor: colors.gold, borderColor: colors.gold },
  chipText: { fontFamily: fontFamily.sansSemiBold },
  action: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing.s2,
    minHeight: 48,
    borderRadius: 14,
    borderWidth: 1.5,
    borderStyle: 'dashed',
    borderColor: colors.goldRing,
  },
  disabled: { opacity: 0.4 },
  pressed: { opacity: 0.75 },
}));
