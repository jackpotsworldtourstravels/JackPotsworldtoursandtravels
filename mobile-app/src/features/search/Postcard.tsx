import { LinearGradient } from 'expo-linear-gradient';
import { StyleSheet, View } from 'react-native';

import { Text } from '@/components/Text';
import { colors, fontFamily, spacing, themedStyles } from '@/theme';
import { todayISO } from '@/utils/dates';

const MONTHS = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];

/** "27 NOV": today, as a postmark prints it. */
function postmarkDate(iso: string): string {
  return `${Number(iso.slice(8, 10))} ${MONTHS[Number(iso.slice(5, 7)) - 1]}`;
}

/**
 * The top of the package search postcard: "Greetings from…" and the place chosen (or "Anywhere you like"), with a
 * stamp of hills in the corner and today's postmark (day over month) over it. Drawn from plain views, so it needs no
 * pictures.
 */
export function PostcardHeader({ place }: { place?: string | null }) {
  return (
    <View style={styles.row}>
      <View style={styles.words}>
        <Text variant="small" color="goldInk" chrome style={styles.greeting}>
          Greetings from…
        </Text>
        <Text variant="h1" color="ink" style={styles.place} accessibilityRole="header">
          {place ?? 'Anywhere\nyou like'}
        </Text>
      </View>
      <View style={styles.stamp} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
        <View style={styles.stampArt}>
          <LinearGradient colors={['#CFE6C9', '#8BBF8A']} style={StyleSheet.absoluteFill} />
          <View style={styles.sun} />
          <View style={[styles.peak, styles.peakBack]} />
          <View style={[styles.peak, styles.peakFront]} />
        </View>
      </View>
      <View style={styles.postmark} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
        <View style={styles.postmarkInner}>
          <Text variant="caption" color="goldInk" chrome numberOfLines={1} style={styles.postmarkDay}>
            {postmarkDate(todayISO()).split(' ')[0]}
          </Text>
          <Text variant="caption" color="goldInk" chrome numberOfLines={1} style={styles.postmarkText}>
            {postmarkDate(todayISO()).split(' ')[1]}
          </Text>
        </View>
      </View>
    </View>
  );
}

const styles = themedStyles(() => ({
  row: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.s3 },
  words: { flex: 1, minWidth: 0, paddingTop: 2 },
  greeting: { fontFamily: fontFamily.sansSemiBold },
  place: { fontFamily: fontFamily.sansExtraBold, fontSize: 21, lineHeight: 26, marginTop: 2 },
  stamp: {
    width: 60,
    height: 70,
    padding: 4,
    backgroundColor: colors.white,
    borderWidth: 2,
    borderStyle: 'dashed',
    borderColor: colors.gold,
    borderRadius: 4,
    transform: [{ rotate: '4deg' }],
  },
  stampArt: { flex: 1, overflow: 'hidden', borderRadius: 2 },
  sun: { position: 'absolute', top: 8, right: 8, width: 10, height: 10, borderRadius: 5, backgroundColor: '#FFF3C8' },
  peak: { position: 'absolute', width: 40, height: 40, transform: [{ rotate: '45deg' }] },
  peakBack: { left: -6, bottom: -26, backgroundColor: '#5E9A6A' },
  peakFront: { left: 16, bottom: -30, backgroundColor: '#245638' },
  postmark: {
    position: 'absolute',
    right: 38,
    top: 36,
    width: 50,
    height: 50,
    borderRadius: 25,
    borderWidth: 1.5,
    borderColor: colors.goldInk,
    opacity: 0.6,
    alignItems: 'center',
    justifyContent: 'center',
    transform: [{ rotate: '-12deg' }],
  },
  postmarkInner: { width: 40, height: 40, borderRadius: 20, borderWidth: 0.8, borderColor: colors.goldInk, alignItems: 'center', justifyContent: 'center' },
  postmarkDay: { fontFamily: fontFamily.sansExtraBold, fontSize: 12, lineHeight: 13 },
  postmarkText: { fontFamily: fontFamily.sansExtraBold, fontSize: 8, lineHeight: 10, letterSpacing: 1 },
}));
