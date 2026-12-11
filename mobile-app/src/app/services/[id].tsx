import { Ionicons } from '@expo/vector-icons';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useState } from 'react';
import { Linking, View } from 'react-native';

import { Button, Card, EmptyState, Screen, Text } from '@/components';
import { SUPPORT_PHONE, SUPPORT_PHONE_DISPLAY } from '@/features/account/support';
import { SOON_UNTIL_THEN, soonService } from '@/features/services/catalog';
import { ServiceRequestForm } from '@/features/services/ServiceRequestForm';
import { colors, fontFamily, spacing, themedStyles } from '@/theme';

/**
 * A service from the Home grid that the app cannot book yet (cabs, buses, cruises, trains, visa, insurance). It says
 * so plainly and offers what the app can honestly do instead: send the team a request, or call. Nothing here looks
 * like a booking.
 */
export default function ComingSoonServiceScreen() {
  const router = useRouter();
  const params = useLocalSearchParams<{ id?: string }>();
  const id = Array.isArray(params.id) ? params.id[0] : params.id;
  const service = soonService(id);
  const [asking, setAsking] = useState(false);

  if (!service) {
    return (
      <Screen header={{ title: 'Services', back: true }}>
        <EmptyState title="We couldn’t find that service" message="Head back to Home to see everything you can book." actionLabel="Back to Home" onAction={() => router.replace('/')} />
      </Screen>
    );
  }

  return (
    <Screen header={{ title: service.label, back: true }} scroll keyboard bottomInset>
      <View style={styles.hero}>
        <View style={styles.badge} accessible={false} importantForAccessibility="no-hide-descendants">
          <Ionicons name={service.icon} size={44} color={colors.gold} />
        </View>
        <Text variant="eyebrow" color="goldInk">
          Coming soon
        </Text>
        <Text variant="h1" color="ink" align="center" accessibilityRole="header" style={styles.title}>
          {service.title}
        </Text>
        <Text variant="body" color="textSecondary" align="center">
          {`${service.lead} ${SOON_UNTIL_THEN}`}
        </Text>
      </View>

      <View style={styles.actions}>
        {asking ? (
          <Card style={styles.card}>
            <Text variant="h3" color="ink" accessibilityRole="header">
              Send us a request
            </Text>
            <ServiceRequestForm service={service} />
          </Card>
        ) : (
          <Button title={service.action} onPress={() => setAsking(true)} />
        )}
        <Button title={`Call ${SUPPORT_PHONE_DISPLAY}`} variant="outline" icon="call-outline" onPress={() => void Linking.openURL(`tel:${SUPPORT_PHONE}`).catch(() => undefined)} />
        <Text variant="small" color="textSecondary" align="center">
          Our team replies by email or phone.
        </Text>
      </View>
    </Screen>
  );
}

const styles = themedStyles(() => ({
  hero: { alignItems: 'center', gap: spacing.s3, paddingTop: spacing.s6, paddingBottom: spacing.s6, paddingHorizontal: spacing.s2 },
  badge: {
    width: 96,
    height: 96,
    borderRadius: 48,
    backgroundColor: colors.navy900,
    borderWidth: 8,
    borderColor: colors.skeleton,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: spacing.s2,
  },
  title: { fontFamily: fontFamily.sansExtraBold },
  actions: { gap: spacing.s3 },
  card: { gap: spacing.s3 },
}));
