import { Ionicons } from '@expo/vector-icons';
import type { ReactNode } from 'react';
import { Pressable, View } from 'react-native';

import { Text } from '@/components';
import { colors, fontFamily, radius, spacing, themedStyles } from '@/theme';

/**
 * One service on the Home grid: a white card, the icon in a soft circle, the name under it. The bookable services
 * and the coming-soon ones look the same; the section they sit in says which is which.
 */
export function ServiceTile({
  label,
  icon,
  onPress,
  accessibilityLabel,
}: {
  label: string;
  icon: keyof typeof Ionicons.glyphMap;
  onPress: () => void;
  accessibilityLabel?: string;
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? label}
      style={({ pressed }) => [styles.tile, pressed && styles.pressed]}
    >
      <View style={styles.circle}>
        <Ionicons name={icon} size={22} color={colors.link} />
      </View>
      <Text variant="caption" color="ink2" align="center" chrome numberOfLines={2} style={styles.label}>
        {label}
      </Text>
    </Pressable>
  );
}

/** Tiles in rows of three, every tile the same width. */
export function ServiceRows({ children }: { children: ReactNode[] }) {
  const rows: ReactNode[][] = [];
  children.forEach((child, i) => {
    if (i % 3 === 0) rows.push([]);
    rows[rows.length - 1].push(child);
  });
  return (
    <View style={styles.rows}>
      {rows.map((row, r) => (
        <View key={r} style={styles.row}>
          {row}
          {/* A short last row keeps its tiles at a third of the width. */}
          {Array.from({ length: 3 - row.length }, (_, k) => (
            <View key={`gap-${k}`} style={styles.spacer} />
          ))}
        </View>
      ))}
    </View>
  );
}

const styles = themedStyles(() => ({
  rows: { gap: spacing.s2 },
  row: { flexDirection: 'row', gap: spacing.s2 },
  spacer: { flex: 1 },
  tile: {
    flex: 1,
    minWidth: 0,
    alignItems: 'center',
    gap: 6,
    paddingTop: spacing.s3,
    paddingBottom: 10,
    paddingHorizontal: spacing.s1,
    borderRadius: radius.md + 2,
    backgroundColor: colors.surface,
  },
  pressed: { opacity: 0.7 },
  circle: { width: 40, height: 40, borderRadius: 20, backgroundColor: colors.navyTint, alignItems: 'center', justifyContent: 'center' },
  label: { fontFamily: fontFamily.sansBold, lineHeight: 16 },
}));
