import { LinearGradient } from 'expo-linear-gradient';
import { useRouter } from 'expo-router';
import { Pressable, ScrollView, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Screen, Text } from '@/components';
import { RemoteImage } from '@/components/RemoteImage';
import { usePackages } from '@/features/discovery/hooks';
import { packagePricing } from '@/features/discovery/packages';
import { packagePhotoUrl } from '@/features/media/mediaUrl';
import { TopBar } from '@/features/navigation/TopBar';
import { PackageSearchForm } from '@/features/search/SearchCard';
import { colors, fontFamily, shadow, spacing, themedStyles } from '@/theme';
import { formatShortDate } from '@/utils/dates';
import { formatMoney } from '@/utils/money';
import type { PackageSummary } from '@/types/discovery';

const TRIP_LABEL: Record<string, string> = { domestic: 'Domestic', international: 'International', pilgrimage: 'Pilgrimage' };

/** "28 NOV" for the date tag on a postcard's photo. */
function dayMonthTag(iso: string): string {
  return formatShortDate(iso).split(', ')[1]?.toUpperCase() ?? '';
}

/** One "departing soon" postcard: the photo with its date tag, the name, the length and trip type, the price. */
function DeparturePostcard({ pkg, onPress }: { pkg: PackageSummary; onPress: () => void }) {
  const pricing = packagePricing(pkg);
  const departure = pricing.nextDeparture as string;
  const facts = [pkg.nights ? `${pkg.nights}N / ${pkg.days}D` : null, pkg.trip_type ? TRIP_LABEL[pkg.trip_type] : null].filter(Boolean).join(' · ');
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`${pkg.name}, next departure ${formatShortDate(departure)}, ${formatMoney(pricing.amount)} per person`}
      style={({ pressed }) => [styles.postcard, pressed && styles.pressed]}
    >
      <View>
        <RemoteImage uri={packagePhotoUrl(pkg.image)} alt="" style={styles.photo} placeholderLabel={pkg.destination ?? pkg.name} />
        {/* A full-width row holds the tag: Android sizes an absolute box by its container, not its text. */}
        <View style={styles.dateRow} pointerEvents="none">
          <View style={styles.dateTag}>
            <Text variant="caption" color="navy900" chrome numberOfLines={1} style={styles.dateTagText}>
              {dayMonthTag(departure)}
            </Text>
          </View>
        </View>
      </View>
      <View style={styles.postcardText}>
        <Text variant="h3" color="ink" numberOfLines={1} style={styles.name}>
          {pkg.name}
        </Text>
        {facts ? (
          <Text variant="caption" color="textSecondary" numberOfLines={1}>
            {facts}
          </Text>
        ) : null}
        <Text variant="h3" color="goldInk" numberOfLines={1} style={styles.price}>
          {formatMoney(pricing.amount)}
          <Text variant="caption" color="textSecondary">
            {' per person'}
          </Text>
        </Text>
      </View>
    </Pressable>
  );
}

/**
 * TOUR PACKAGE SEARCH: the navy band with the ≡ menu, notifications and profile, then the search as a postcard
 * ("Greetings from…" the place chosen, a stamp and today's postmark): trip type, destination, and the gold Search.
 * Under it, the packages with the soonest real departures as postcards to swipe, each with its date and price per
 * person. There is no back arrow: the menu's Home item is the way back. Gaming Tour Packages are disabled and never
 * listed.
 */
export default function PackageSearchScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const packages = usePackages({});
  const side = { paddingLeft: spacing.s4 + insets.left, paddingRight: spacing.s4 + insets.right };

  const soon = (packages.data ?? [])
    .filter((p) => p.category !== 'gaming' && packagePricing(p).nextDeparture)
    .sort((a, b) => (packagePricing(a).nextDeparture as string).localeCompare(packagePricing(b).nextDeparture as string))
    .slice(0, 6);

  return (
    <Screen scroll flush keyboard bottomInset={false} statusBar="light" contentStyle={styles.page}>
      <LinearGradient
        colors={['#16294A', colors.navy900]}
        locations={[0, 0.7]}
        start={{ x: 1, y: 0 }}
        end={{ x: 0.2, y: 1 }}
        style={[styles.band, { height: insets.top + 250 }]}
        pointerEvents="none"
      />
      <View style={[styles.body, side, { paddingTop: insets.top + spacing.s3 }]}>
        <TopBar title="Tour packages" />
        <View style={styles.intro}>
          <Text variant="hero" color="white" style={styles.heading}>
            Wish you were here?
          </Text>
          <Text variant="small" color="onDark2">
            Holidays planned end to end by our team
          </Text>
        </View>
        <View style={styles.card}>
          <PackageSearchForm />
        </View>
      </View>

      {soon.length > 0 ? (
        <View style={[styles.below, { paddingBottom: insets.bottom + spacing.s8 }]}>
          <View style={[styles.soonHead, side]}>
            <Text variant="label" color="textSecondary" chrome>
              Departing soon
            </Text>
            <Pressable onPress={() => router.push('/packages')} accessibilityRole="button" accessibilityLabel="View all packages" hitSlop={12}>
              <Text variant="small" color="goldInk" chrome style={styles.viewAll}>
                View all
              </Text>
            </Pressable>
          </View>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={[styles.strip, side]}>
            {soon.map((p) => (
              <DeparturePostcard key={p.id} pkg={p} onPress={() => router.push({ pathname: '/packages/[id]', params: { id: p.id } })} />
            ))}
          </ScrollView>
        </View>
      ) : (
        <View style={{ height: insets.bottom + spacing.s8 }} />
      )}
    </Screen>
  );
}

const styles = themedStyles(() => ({
  page: { flexGrow: 1, backgroundColor: colors.bg },
  band: { position: 'absolute', left: 0, right: 0, top: 0 },
  body: { gap: spacing.s4 },
  intro: { gap: 2, paddingHorizontal: spacing.s1 },
  heading: { fontSize: 22, lineHeight: 28, letterSpacing: -0.3 },
  card: { backgroundColor: colors.postcardPaper, borderWidth: 1, borderColor: colors.postcardEdge, borderRadius: 18, padding: 14, ...shadow.md },
  below: { gap: spacing.s2, paddingTop: spacing.s5 },
  soonHead: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  viewAll: { fontFamily: fontFamily.sansExtraBold },
  strip: { gap: 10, paddingBottom: spacing.s2 },
  postcard: { width: 156, backgroundColor: colors.postcardPaper, borderWidth: 1, borderColor: colors.postcardEdge, borderRadius: 14, overflow: 'hidden', ...shadow.sm },
  pressed: { opacity: 0.85 },
  photo: { width: '100%', height: 86 },
  dateRow: { position: 'absolute', left: 8, right: 8, bottom: 8, flexDirection: 'row' },
  dateTag: { paddingHorizontal: 7, paddingVertical: 2, borderRadius: 6, backgroundColor: 'rgba(255,255,255,0.92)' },
  dateTagText: { fontFamily: fontFamily.sansExtraBold, fontSize: 11, lineHeight: 14, flexShrink: 0 },
  postcardText: { paddingHorizontal: 10, paddingTop: spacing.s2, paddingBottom: 10, gap: 1 },
  name: { fontFamily: fontFamily.sansExtraBold, fontSize: 13.5, lineHeight: 18 },
  price: { fontFamily: fontFamily.sansExtraBold, fontSize: 14, lineHeight: 19, marginTop: 3 },
}));
