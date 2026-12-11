import { LinearGradient } from 'expo-linear-gradient';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Animated, Keyboard, View, type ScrollViewInstance } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Button, Screen, Text } from '@/components';
import { useLoop } from '@/components/Loader';
import { FlightSearchForm } from '@/features/flights/FlightSearchForm';
import { FlightsUnavailable } from '@/features/flights/FlightsUnavailable';
import { airportByCode } from '@/features/flights/airports';
import { parseFlightSearch, partySummary, type FlightSearch } from '@/features/flights/flightForm';
import { TopBar } from '@/features/navigation/TopBar';
import { useTheme } from '@/providers/ThemeProvider';
import { colors, fontFamily, radius, spacing, themedStyles } from '@/theme';
import { formatShortDate } from '@/utils/dates';

/** How far the light theme's navy band reaches under the status bar: behind the top bar and heading, and the top of the board. */
const LIGHT_BAND = 200;

/** The sample-flight previews: development builds only, and never under test, where the page is checked as customers see it. */
const SHOW_PREVIEWS = __DEV__ && process.env.NODE_ENV !== 'test';

const asString = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v);

/** The gold "on air" light beside DEPARTURES: a dot with a ring that swells and fades. Still when motion is reduced. */
function Beacon() {
  const t = useLoop(2000, undefined, 0.3);
  const scale = t.interpolate({ inputRange: [0, 0.7, 1], outputRange: [1, 2.6, 2.6] });
  const opacity = t.interpolate({ inputRange: [0, 0.7, 1], outputRange: [0.55, 0, 0] });
  return (
    <View style={styles.beacon} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <Animated.View style={[styles.beaconRing, { opacity, transform: [{ scale }] }]} />
      <View style={styles.beaconDot} />
    </View>
  );
}

/**
 * FLIGHTS: the departure board, white under a navy band in the light theme and an all-navy display in the dark. The navy top bar (≡ menu, whose Home item is the way back; notifications; profile),
 * then the flight search (the website's rules: trip type, airports, dates, travellers and class, special fare) drawn
 * as an airport display, with an honest ending. Search scrolls the page down to what it found. There is no live flight supplier behind the app, so a search does not
 * list fares and nothing can be booked or paid: under the board it says so, reads the search back, and offers a quote
 * from the team. When a real supplier exists, its results replace that block, behind `useFlightCapability()`.
 */
export default function FlightsScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const { scheme } = useTheme();
  const params = useLocalSearchParams<{ search?: string }>();
  // A search carried from elsewhere in the app. A parameter that is not a well-formed search is ignored.
  const carried = useMemo(() => parseFlightSearch(asString(params.search)), [params.search]);
  const [searched, setSearched] = useState<FlightSearch | null>(carried);

  // Search brings the results into view: the page scrolls so they start just under the status bar. Their top is
  // known once they have been laid out; the first search waits for that, later ones scroll at once.
  const scrollRef = useRef<ScrollViewInstance>(null);
  const resultsY = useRef<number | null>(null);
  const scrollPending = useRef(false);
  const scrollToResults = () => {
    if (resultsY.current === null) return;
    scrollPending.current = false;
    scrollRef.current?.scrollTo?.({ y: Math.max(0, resultsY.current - insets.top - spacing.s2), animated: true });
  };
  const onSearch = (search: FlightSearch) => {
    Keyboard.dismiss();
    scrollPending.current = true;
    setSearched(search);
  };
  useEffect(() => {
    if (searched && scrollPending.current) scrollToResults();
    // Runs after each search; scrollToResults reads refs only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searched]);

  const from = searched?.trip === 'multi' ? searched.legs[0]?.from : searched?.from;
  const to = searched?.trip === 'multi' ? searched.legs[searched.legs.length - 1]?.to : searched?.to;
  const when = searched ? (searched.trip === 'multi' ? searched.legs[0]?.date : searched.depart) : null;

  return (
    <Screen scroll flush keyboard bottomInset={false} statusBar="light" contentStyle={styles.page} scrollRef={scrollRef}>
      {/* Dark: the navy glow runs into the navy page. Light: a navy band behind the top bar and heading, which the
          white board overlaps, as on Hotels and Tour packages. */}
      <LinearGradient
        colors={['#16294A', colors.navy900, colors.navy900]}
        locations={[0, 0.6, 1]}
        start={{ x: 1, y: 0 }}
        end={{ x: 0.2, y: 1 }}
        style={[styles.glow, { height: scheme === 'dark' ? 420 : insets.top + LIGHT_BAND }]}
        pointerEvents="none"
      />
      <View
        style={[
          styles.body,
          { paddingTop: insets.top + spacing.s3, paddingBottom: insets.bottom + spacing.s8, paddingLeft: spacing.s4 + insets.left, paddingRight: spacing.s4 + insets.right },
        ]}
      >
        <TopBar title="Flights" />
        <View style={styles.intro}>
          <View style={styles.eyebrowRow}>
            <Beacon />
            <Text variant="label" chrome style={styles.eyebrow}>
              DEPARTURES
            </Text>
          </View>
          <Text variant="hero" color="white" style={styles.heading}>
            Plan your flight
          </Text>
        </View>

        <FlightSearchForm initial={carried ?? undefined} onSearch={onSearch} />

        {searched ? (
          <View
            style={styles.after}
            onLayout={(e) => {
              resultsY.current = e.nativeEvent.layout.y;
              if (scrollPending.current) scrollToResults();
            }}
          >
            {/* The results header: what was searched, in one line, as a results list would open. */}
            <View style={styles.summary} accessible accessibilityLabel={`Results for ${from ?? ''} to ${to ?? ''}`}>
              <Text variant="h3" color="boardText">
                {`${airportByCode(from)?.code ?? from ?? '?'} → ${airportByCode(to)?.code ?? to ?? '?'}`}
              </Text>
              <Text variant="small" color="boardMuted">
                {[when ? formatShortDate(when) : null, partySummary(searched.party), searched.cabin].filter(Boolean).join(' · ')}
              </Text>
            </View>
            <FlightsUnavailable search={searched} />
            {/* Development builds only: the booking screens built ahead of a flight supplier, on sample flights. */}
            {SHOW_PREVIEWS ? (
              <View style={styles.preview}>
                <Text variant="caption" color="boardMuted">
                  Development build · sample data
                </Text>
                <Button
                  title="Preview the new flight booking"
                  variant="gold"
                  icon="airplane-outline"
                  onPress={() => router.push({ pathname: '/flights/book/results', params: { search: JSON.stringify(searched) } })}
                />
                <Button title="Preview a booked flight" variant="outline" icon="ticket-outline" onPress={() => router.push('/flights/booked/trip')} />
              </View>
            ) : null}
          </View>
        ) : null}
      </View>
    </Screen>
  );
}

const styles = themedStyles(() => ({
  page: { flexGrow: 1, backgroundColor: colors.flightsPage },
  glow: { position: 'absolute', left: 0, right: 0, top: 0 },
  body: { gap: spacing.s4 },
  intro: { gap: 2, paddingHorizontal: spacing.s1 },
  eyebrowRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.s2 },
  eyebrow: { color: colors.gold, letterSpacing: 2, fontFamily: fontFamily.sansExtraBold },
  heading: { fontSize: 22, lineHeight: 28, letterSpacing: -0.3 },
  beacon: { width: 8, height: 8, alignItems: 'center', justifyContent: 'center' },
  beaconRing: { position: 'absolute', width: 8, height: 8, borderRadius: 4, borderWidth: 1.5, borderColor: colors.gold },
  beaconDot: { width: 7, height: 7, borderRadius: 4, backgroundColor: colors.gold },
  after: { gap: spacing.s3, marginTop: spacing.s2 },
  summary: { backgroundColor: colors.boardField, borderWidth: 1, borderColor: colors.boardEdge, borderRadius: radius.md, paddingVertical: spacing.s3, paddingHorizontal: spacing.s4, gap: 2 },
  preview: { gap: spacing.s2, padding: spacing.s3, borderRadius: radius.md, borderWidth: 1, borderStyle: 'dashed', borderColor: colors.gold },
}));
