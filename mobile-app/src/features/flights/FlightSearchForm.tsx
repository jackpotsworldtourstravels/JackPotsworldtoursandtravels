import { Ionicons } from '@expo/vector-icons';
import { useMemo, useState } from 'react';
import { Pressable, View } from 'react-native';

import { Banner } from '@/components/Banner';
import { BottomSheet } from '@/components/BottomSheet';
import { Button } from '@/components/Button';
import { CalendarScreen } from '@/components/CalendarScreen';
import { SearchListScreen } from '@/components/SearchListScreen';
import { Text } from '@/components/Text';
import { Chip } from '@/components/layout';
import { Stepper } from '@/components/pickers';
import { colors, spacing, themedStyles } from '@/theme';
import { addDays, formatShortDate, todayISO, type ISODate } from '@/utils/dates';

import { airportByCode, airportLabel, matchAirports } from './airports';
import { BoardAction, BoardChip, BoardField, BoardLabel, BoardPanel, BoardTabs, FlapCode } from './board';
import {
  CABINS,
  FARES,
  MAX_LEGS,
  MIN_LEGS,
  TRIP_TYPES,
  clampParty,
  defaultFlightSearch,
  flightProblem,
  maxChildren,
  maxInfants,
  partySummary,
  PAX,
  type FlightParty,
  type FlightSearch,
  type Leg,
  type TripType,
} from './flightForm';

/**
 * An airport on the board: its code on split-flap tiles and the city under it, chosen from the website's list on a
 * full-screen search page.
 */
function AirportField({
  label,
  shortLabel,
  value,
  onChange,
  align = 'left',
  size = 'lg',
}: {
  label: string;
  shortLabel: string;
  value: string | null;
  onChange: (code: string) => void;
  align?: 'left' | 'right';
  size?: 'lg' | 'md';
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const results = useMemo(() => matchAirports(query), [query]);
  const close = () => {
    setOpen(false);
    setQuery('');
  };
  const airport = airportByCode(value);
  return (
    <>
      <Pressable
        onPress={() => setOpen(true)}
        accessibilityRole="button"
        accessibilityLabel={`${label}: ${value ? airportLabel(value) : 'not set'}`}
        accessibilityHint="Opens a list of airports"
        style={({ pressed }) => [styles.airport, align === 'right' && styles.airportRight, pressed && styles.pressed]}
      >
        <BoardLabel>{shortLabel}</BoardLabel>
        <FlapCode code={value} size={size} />
        <Text variant="small" color={airport ? 'boardText2' : 'boardAccent'} numberOfLines={1} style={styles.city}>
          {airport?.city ?? 'Select'}
        </Text>
      </Pressable>
      <SearchListScreen
        visible={open}
        title={shortLabel}
        query={query}
        onQueryChange={setQuery}
        placeholder="City or airport"
        onClose={close}
        empty={
          <Text variant="body" color="textSecondary" align="center">
            No airport matches “{query.trim()}”.
          </Text>
        }
        sections={[
          {
            title: query.trim() === '' ? 'Popular airports' : 'Airports',
            data: results.map((a) => ({
              key: a.code,
              code: a.code,
              title: a.city,
              subtitle: a.airportName ?? undefined,
              trailing: a.country,
              selected: a.code === value,
              accessibilityLabel: `${a.city} (${a.code})`,
              onPress: () => {
                onChange(a.code);
                close();
              },
            })),
          },
        ]}
      />
    </>
  );
}

/** A date on the board, picked from the full-screen calendar. */
function BoardDate({ label, value, min, max, onChange }: { label: string; value: ISODate | null; min: ISODate; max: ISODate; onChange: (date: ISODate) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <BoardField
        icon="calendar-outline"
        label={label}
        value={value ? formatShortDate(value) : undefined}
        placeholder="Choose a date"
        accessibilityLabel={`${label}: ${value ? formatShortDate(value) : 'Choose a date'}`}
        onPress={() => setOpen(true)}
      />
      <CalendarScreen mode="single" visible={open} title={label} value={value} min={min} max={max} onSelect={onChange} onClose={() => setOpen(false)} />
    </>
  );
}

const FARE_ICONS: Record<string, keyof typeof Ionicons.glyphMap> = {
  regular: 'radio-button-on-outline',
  student: 'school-outline',
  armed: 'shield-checkmark-outline',
  senior: 'accessibility-outline',
  marine: 'boat-outline',
};

/** Travellers and class in one bottom sheet: steppers within the website's passenger rules, then class chips. */
function TravellersField({
  party,
  cabin,
  onParty,
  onCabin,
}: {
  party: FlightParty;
  cabin: (typeof CABINS)[number];
  onParty: (party: FlightParty) => void;
  onCabin: (cabin: (typeof CABINS)[number]) => void;
}) {
  const [open, setOpen] = useState(false);
  const update = (patch: Partial<FlightParty>) => onParty(clampParty({ ...party, ...patch }));
  const seatsLeft = PAX.MAX_SEATED - party.adults - party.children;
  return (
    <>
      <BoardField
        icon="people-outline"
        label="Travellers & Class"
        value={`${partySummary(party)} · ${cabin}`}
        accessibilityLabel={`Travellers & Class: ${partySummary(party)}, ${cabin}`}
        onPress={() => setOpen(true)}
        chevron
      />
      <BottomSheet visible={open} title="Travellers & Class" onClose={() => setOpen(false)} footer={<Button title="Done" caps onPress={() => setOpen(false)} />}>
        <Stepper label="Adults" value={party.adults} min={1} max={PAX.MAX_ADULTS} hint="12 years and over" onChange={(adults) => update({ adults })} />
        <Stepper
          label="Children"
          value={party.children}
          min={0}
          max={maxChildren(party.adults)}
          hint={`2 to 11 years. ${seatsLeft} seat${seatsLeft === 1 ? '' : 's'} left`}
          onChange={(children) => update({ children })}
        />
        <Stepper label="Infants" value={party.infants} min={0} max={maxInfants(party.adults)} hint="Under 2 years, on a lap" onChange={(infants) => update({ infants })} />
        <Text variant="label" color="textSecondary" style={styles.sheetLabel}>
          Travel class
        </Text>
        <View style={styles.chips}>
          {CABINS.map((c) => (
            <Chip key={c} label={c} selected={c === cabin} onPress={() => onCabin(c)} />
          ))}
        </View>
      </BottomSheet>
    </>
  );
}

/**
 * The flight search form (the website's rules), drawn as a departure board: trip type, From and To as airport codes
 * on split-flap tiles with a swap button, the dates from a calendar, travellers and class, special fares, and "Search
 * Flights". A multi-city trip is two to five flights. The form refuses what the site refuses, in the site's words. It
 * searches nothing here: `onSearch` hands over a valid search.
 */
export function FlightSearchForm({ initial, onSearch }: { initial?: FlightSearch; onSearch: (search: FlightSearch) => void }) {
  const today = todayISO();
  const max = addDays(today, 365);
  const [search, setSearch] = useState<FlightSearch>(() => initial ?? defaultFlightSearch(today));
  const [attempted, setAttempted] = useState(false);
  // "+ Add" under Return turns the trip into a round trip and opens the calendar for the return at once.
  const [returnOpen, setReturnOpen] = useState(false);
  const problem = flightProblem(search);
  const patch = (p: Partial<FlightSearch>) => setSearch((s) => ({ ...s, ...p }));

  const setLeg = (i: number, change: Partial<Leg>) =>
    setSearch((s) => ({ ...s, legs: s.legs.map((l, idx) => (idx === i ? { ...l, ...change } : l)) }));

  const go = () => {
    setAttempted(true);
    if (!problem) onSearch(search);
  };

  const fare = FARES.find((f) => f.id === search.fare) ?? FARES[0];

  return (
    <BoardPanel>
      <BoardTabs options={TRIP_TYPES.map((t) => ({ value: t.id as TripType, label: t.label }))} value={search.trip} onChange={(trip) => patch({ trip })} accessibilityLabel="Trip type" />

      {search.trip === 'multi' ? (
        <View style={styles.legs}>
          {search.legs.map((leg, i) => (
            <View key={i} style={[styles.leg, i > 0 && styles.legRule]}>
              <View style={styles.legHead}>
                <Text variant="bodyStrong" chrome color="boardAccent">
                  Flight {i + 1}
                </Text>
                {search.legs.length > MIN_LEGS ? (
                  <Pressable
                    onPress={() => setSearch((s) => ({ ...s, legs: s.legs.filter((_, idx) => idx !== i) }))}
                    accessibilityRole="button"
                    accessibilityLabel={`Remove flight ${i + 1}`}
                    hitSlop={8}
                  >
                    <Text variant="bodyStrong" color="boardMuted" chrome>
                      Remove
                    </Text>
                  </Pressable>
                ) : null}
              </View>
              <View style={styles.route}>
                <AirportField label="From Airport" shortLabel="From" value={leg.from} size="md" onChange={(from) => setLeg(i, { from })} />
                <Ionicons name="airplane" size={18} color={colors.gold} style={styles.legPlane} />
                <AirportField label="To Airport" shortLabel="To" value={leg.to} size="md" align="right" onChange={(to) => setLeg(i, { to })} />
              </View>
              <BoardDate
                label="Departure"
                value={leg.date}
                min={i > 0 && search.legs[i - 1].date ? (search.legs[i - 1].date as ISODate) : today}
                max={max}
                onChange={(date) => setLeg(i, { date })}
              />
            </View>
          ))}
          <BoardAction
            label="Add another flight"
            icon="add"
            disabled={search.legs.length >= MAX_LEGS}
            onPress={() =>
              setSearch((s) => {
                const last = s.legs[s.legs.length - 1];
                return { ...s, legs: [...s.legs, { from: last.to, to: null, date: last.date }] };
              })
            }
          />
          {search.legs.length >= MAX_LEGS ? (
            <Text variant="small" color="boardMuted">
              Up to {MAX_LEGS} flights in one itinerary.
            </Text>
          ) : null}
        </View>
      ) : (
        <>
          <View style={styles.route}>
            <AirportField label="From Airport" shortLabel="From" value={search.from} onChange={(from) => patch({ from })} />
            <Pressable
              onPress={() => patch({ from: search.to, to: search.from })}
              accessibilityRole="button"
              accessibilityLabel="Swap origin and destination"
              hitSlop={4}
              style={({ pressed }) => [styles.swap, pressed && styles.pressed]}
            >
              <Ionicons name="swap-horizontal" size={20} color={colors.gold} />
            </Pressable>
            <AirportField label="To Airport" shortLabel="To" value={search.to} align="right" onChange={(to) => patch({ to })} />
          </View>
          <View style={styles.dates}>
            <View style={styles.half}>
              <BoardDate label="Departure" value={search.depart} min={today} max={max} onChange={(depart) => patch({ depart, ret: search.ret && search.ret < depart ? depart : search.ret })} />
            </View>
            <View style={styles.half}>
              {search.trip === 'round' ? (
                <BoardDate label="Return" value={search.ret} min={search.depart ?? today} max={max} onChange={(ret) => patch({ ret })} />
              ) : (
                <BoardField
                  icon="calendar-outline"
                  label="Return"
                  placeholder="+ Add"
                  accessibilityLabel="Add a return flight"
                  onPress={() => {
                    patch({ trip: 'round' });
                    setReturnOpen(true);
                  }}
                />
              )}
            </View>
          </View>
          <CalendarScreen
            mode="single"
            visible={returnOpen}
            title="Return"
            value={search.ret}
            min={search.depart ?? today}
            max={max}
            onSelect={(ret) => patch({ ret })}
            onClose={() => setReturnOpen(false)}
          />
        </>
      )}

      <TravellersField party={search.party} cabin={search.cabin} onParty={(party) => patch({ party })} onCabin={(cabin) => patch({ cabin })} />

      <View style={styles.fares}>
        <BoardLabel>Special fares</BoardLabel>
        <View style={styles.chips}>
          {FARES.map((f) => (
            <BoardChip key={f.id} label={f.label} icon={FARE_ICONS[f.id] ?? 'pricetag-outline'} selected={search.fare === f.id} onPress={() => patch({ fare: f.id })} />
          ))}
        </View>
        <Text variant="caption" color="boardMuted">
          {fare.note}
        </Text>
      </View>

      {attempted && problem ? <Banner tone="error" message={problem} /> : null}
      <Button title="Search Flights" variant="gold" caps onPress={go} />
    </BoardPanel>
  );
}

const styles = themedStyles(() => ({
  route: { flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-between', gap: spacing.s2 },
  airport: { gap: 6, alignItems: 'flex-start', flexShrink: 1, minWidth: 0 },
  airportRight: { alignItems: 'flex-end' },
  city: { maxWidth: 120 },
  swap: { width: 44, height: 44, borderRadius: 22, borderWidth: 1.5, borderColor: colors.gold, alignItems: 'center', justifyContent: 'center', marginBottom: 22 },
  dates: { flexDirection: 'row', gap: spacing.s2 },
  half: { flex: 1, minWidth: 0 },
  legs: { gap: spacing.s3 },
  leg: { gap: spacing.s3 },
  legRule: { borderTopWidth: 1, borderTopColor: colors.boardEdge, paddingTop: spacing.s3 },
  legHead: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  legPlane: { marginBottom: 30 },
  fares: { gap: spacing.s2 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.s2 },
  sheetLabel: { marginTop: spacing.s3 },
  pressed: { opacity: 0.75 },
}));
