import { Ionicons } from '@expo/vector-icons';
import { useRouter } from 'expo-router';
import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Screen, Text } from '@/components';
import { RemoteImage } from '@/components/RemoteImage';
import { useDestinations, useHotels } from '@/features/discovery/hooks';
import { destinationPhotoUrl } from '@/features/media/mediaUrl';
import { TopBar } from '@/features/navigation/TopBar';
import { NightSkyline } from '@/features/search/NightSkyline';
import { HotelSearchForm } from '@/features/search/SearchCard';
import { colors, fontFamily, radius, shadow, spacing, themedStyles } from '@/theme';

/** "Banjara Hills, Hyderabad" -> "Hyderabad": the city a listed hotel is in. */
function hotelCity(location: string): string {
  const parts = location.split(',').map((p) => p.trim()).filter(Boolean);
  return parts[parts.length - 1] ?? '';
}

/** How tall the night sky is under the status bar; the search card rides its lower edge. */
const SKY_HEIGHT = 340;

/**
 * HOTEL SEARCH: a city at dusk with its windows lighting up, the ≡ menu, notifications and profile over it, and the
 * search on a white card that floats over the skyline: destination, the stay's dates (one calendar) and rooms &
 * guests, then the gold Search. Under it, the cities the catalogue really has hotels in, with how many, as one-tap
 * searches. There is no back arrow: the menu's Home item is the way back.
 */
export default function HotelSearchScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const hotels = useHotels();
  const destinations = useDestinations();

  const counts = new Map<string, number>();
  for (const h of hotels.data ?? []) {
    const city = hotelCity(h.location ?? '');
    if (city) counts.set(city, (counts.get(city) ?? 0) + 1);
  }
  const cities = [...counts.entries()].sort((a, b) => b[1] - a[1]);

  return (
    <Screen scroll flush keyboard bottomInset={false} statusBar="light" contentStyle={styles.page}>
      <View style={[styles.sky, { height: insets.top + SKY_HEIGHT }]}>
        <NightSkyline />
      </View>
      <View
        style={[
          styles.body,
          { paddingTop: insets.top + spacing.s3, paddingBottom: insets.bottom + spacing.s8, paddingLeft: spacing.s4 + insets.left, paddingRight: spacing.s4 + insets.right },
        ]}
      >
        <TopBar title="Hotels" />
        <Text variant="hero" color="white" style={styles.heading}>
          {'Stay somewhere\nwonderful tonight'}
        </Text>
        <View style={styles.card}>
          <HotelSearchForm />
        </View>

        {cities.length > 0 ? (
          <View style={styles.below}>
            <Text variant="label" color="textSecondary" chrome>
              Cities with hotels
            </Text>
            <View style={styles.list}>
              {cities.map(([city, n], i) => {
                const dest = (destinations.data ?? []).find((d) => d.name.toLowerCase() === city.toLowerCase());
                const photo = dest ? destinationPhotoUrl(dest.image ?? dest.id) : null;
                return (
                  <Pressable
                    key={city}
                    onPress={() => router.push({ pathname: '/hotels', params: dest ? { destination: dest.id } : {} })}
                    accessibilityRole="button"
                    accessibilityLabel={`${city}, ${n} hotel${n === 1 ? '' : 's'}`}
                    style={({ pressed }) => [styles.row, i > 0 && styles.rowRule, pressed && styles.pressed]}
                  >
                    {photo ? (
                      <RemoteImage uri={photo} alt="" style={styles.thumb} placeholderLabel={city} />
                    ) : (
                      <View style={[styles.thumb, styles.thumbIcon]}>
                        <Ionicons name="business-outline" size={22} color={colors.goldLight} />
                      </View>
                    )}
                    <View style={styles.flex}>
                      <Text variant="h3" color="ink" numberOfLines={1} style={styles.city}>
                        {city}
                      </Text>
                      {dest?.country ? (
                        <Text variant="caption" color="textSecondary" numberOfLines={1}>
                          {dest.country}
                        </Text>
                      ) : null}
                    </View>
                    <Text variant="caption" color="goldInk" chrome style={styles.count}>
                      {`${n} hotel${n === 1 ? '' : 's'}`}
                    </Text>
                    <Ionicons name="chevron-forward" size={16} color={colors.textSecondary} />
                  </Pressable>
                );
              })}
            </View>
          </View>
        ) : null}
      </View>
    </Screen>
  );
}

const styles = themedStyles(() => ({
  page: { flexGrow: 1, backgroundColor: colors.bg },
  sky: { position: 'absolute', left: 0, right: 0, top: 0, overflow: 'hidden' },
  body: { gap: spacing.s4 },
  heading: { fontSize: 26, lineHeight: 32, letterSpacing: -0.3, marginTop: spacing.s2, paddingHorizontal: spacing.s1 },
  card: { marginTop: 100, backgroundColor: colors.surface, borderRadius: radius.xl, padding: 14, ...shadow.md },
  below: { gap: spacing.s2, marginTop: spacing.s1 },
  list: { backgroundColor: colors.surface, borderRadius: radius.lg, overflow: 'hidden', ...shadow.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.s3, paddingVertical: 10, paddingHorizontal: spacing.s3 },
  rowRule: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.divider },
  pressed: { backgroundColor: colors.bg },
  thumb: { width: 52, height: 52, borderRadius: radius.md, overflow: 'hidden' },
  thumbIcon: { backgroundColor: colors.navy700, alignItems: 'center', justifyContent: 'center' },
  flex: { flex: 1, minWidth: 0 },
  city: { fontFamily: fontFamily.sansExtraBold, fontSize: 15, lineHeight: 20 },
  count: { fontFamily: fontFamily.sansBold },
}));
