import { Ionicons } from '@expo/vector-icons';
import { useMemo, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { CalendarScreen } from '@/components/CalendarScreen';
import { Text } from '@/components/Text';
import { DatePickerField, FieldRow, GuestsField } from '@/components/pickers';
import { colors, fontFamily, radius, spacing, themedStyles } from '@/theme';
import { addDays, formatShortDate, nightsBetween, todayISO } from '@/utils/dates';

import type { Party } from './party';
import { maxDate, setCheckIn, setCheckOut, type StayDates } from './stay';

/**
 * Check-in, check-out and guests: the three fields a hotel stay is made of,
 * shared by the hotel search and the hotel page so they can never disagree about
 * the rules (check-out stays after check-in, nothing in the past, a year ahead
 * at most, party limits the booking call accepts).
 *
 * `card` (the hotel search) shows the two dates as one date-picker field with the nights on its edge; each half
 * opens the same range calendar. `tile` is the compact version for forms inside a page.
 */
export function StayFields({
  stay,
  onStayChange,
  party,
  onPartyChange,
  appearance = 'tile',
}: {
  stay: StayDates;
  onStayChange: (stay: StayDates) => void;
  party: Party;
  onPartyChange: (party: Party) => void;
  appearance?: 'tile' | 'card';
}) {
  const today = todayISO();
  const max = useMemo(() => maxDate(), []);
  const nights = nightsBetween(stay.checkIn, stay.checkOut);
  const [calendar, setCalendar] = useState<'start' | 'end' | null>(null);

  if (appearance === 'card') {
    return (
      <>
        {/* One date-picker field: each half opens the same range calendar at its own end; the nights ride the top edge. */}
        <View style={styles.range}>
          <Ionicons name="calendar-outline" size={19} color={colors.goldDeep} />
          <Pressable
            onPress={() => setCalendar('start')}
            accessibilityRole="button"
            accessibilityLabel={`Check-in: ${formatShortDate(stay.checkIn)}`}
            accessibilityHint="Opens the calendar"
            style={({ pressed }) => [styles.half, pressed && styles.dim]}
          >
            <Text variant="label" color="textSecondary" chrome numberOfLines={1}>
              Check-in
            </Text>
            <Text variant="h3" color="ink" numberOfLines={1} style={styles.rangeValue}>
              {formatShortDate(stay.checkIn)}
            </Text>
          </Pressable>
          <View style={styles.rangeRule} />
          <Pressable
            onPress={() => setCalendar('end')}
            accessibilityRole="button"
            accessibilityLabel={`Check-out: ${formatShortDate(stay.checkOut)}`}
            accessibilityHint="Opens the calendar"
            style={({ pressed }) => [styles.half, pressed && styles.dim]}
          >
            <Text variant="label" color="textSecondary" chrome numberOfLines={1}>
              Check-out
            </Text>
            <Text variant="h3" color="ink" numberOfLines={1} style={styles.rangeValue}>
              {formatShortDate(stay.checkOut)}
            </Text>
          </Pressable>
          <View style={styles.nightsRow} pointerEvents="none">
            <View style={styles.nightsPill}>
              <Ionicons name="moon" size={11} color={colors.goldInk} />
              <Text variant="caption" color="goldInk" chrome numberOfLines={1} style={styles.nightsPillText}>
                {nights} night{nights === 1 ? '' : 's'}
              </Text>
            </View>
          </View>
        </View>
        <GuestsField value={party} onChange={onPartyChange} appearance="card" />
        <CalendarScreen
          mode="range"
          visible={calendar !== null}
          title="Select dates"
          start={stay.checkIn}
          end={stay.checkOut}
          initialPhase={calendar ?? 'start'}
          min={today}
          max={addDays(max, 1)}
          onStart={(d) => onStayChange(setCheckIn(stay, d))}
          onEnd={(d) => onStayChange(setCheckOut(stay, d))}
          onClose={() => setCalendar(null)}
        />
      </>
    );
  }

  return (
    <>
      <FieldRow>
        <DatePickerField
          label="Check-in"
          value={stay.checkIn}
          min={today}
          max={max}
          onChange={(d) => onStayChange(setCheckIn(stay, d))}
        />
        <DatePickerField
          label="Check-out"
          value={stay.checkOut}
          min={addDays(stay.checkIn, 1)}
          max={addDays(max, 1)}
          onChange={(d) => onStayChange(setCheckOut(stay, d))}
        />
      </FieldRow>
      <Text variant="small" color="textSecondary" align="center" style={styles.nightsLine}>
        {nights} night{nights === 1 ? '' : 's'}
      </Text>
      <GuestsField value={party} onChange={onPartyChange} />
    </>
  );
}

const styles = themedStyles(() => ({
  nightsLine: { marginVertical: -4 },
  range: {
    minHeight: 62,
    marginTop: spacing.s2,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.s3,
    paddingTop: 10,
    paddingBottom: spacing.s2,
    paddingHorizontal: spacing.s3,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.surface,
  },
  half: { flex: 1, minWidth: 0, minHeight: 44, justifyContent: 'center' },
  dim: { opacity: 0.6 },
  rangeValue: { fontFamily: fontFamily.sansExtraBold, fontSize: 15, lineHeight: 19, marginTop: 2 },
  rangeRule: { width: StyleSheet.hairlineWidth, alignSelf: 'stretch', marginVertical: 4, backgroundColor: colors.line },
  // The nights count rides the top edge, centred on the rule between the two dates: a full-width row (Android sizes
  // an absolute pill by its row, not its text), nudged right by half the calendar icon and its gap.
  nightsRow: { position: 'absolute', top: -11, left: 0, right: 0, paddingLeft: 31, alignItems: 'center' },
  nightsPill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    paddingHorizontal: 9,
    paddingVertical: 2,
    borderRadius: radius.pill,
    borderWidth: 2,
    borderColor: colors.surface,
    backgroundColor: colors.warningSoft,
  },
  nightsPillText: { fontFamily: fontFamily.sansExtraBold, fontSize: 11, lineHeight: 14, flexShrink: 0 },
}));
