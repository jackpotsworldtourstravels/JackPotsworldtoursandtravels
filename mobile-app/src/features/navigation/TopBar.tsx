import { Ionicons } from '@expo/vector-icons';
import { useRouter } from 'expo-router';
import { useState } from 'react';
import { Pressable, View } from 'react-native';

import { Text } from '@/components/Text';
import { useUnreadCount } from '@/features/account/hooks';
import { useAuth } from '@/providers/AuthProvider';
import { colors, spacing, themedStyles } from '@/theme';

import { SideMenu } from './SideMenu';

/** "AR" for Asha Rao: the profile button's letters. */
export function initialsOf(fullName: string): string {
  return fullName
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join('');
}

/**
 * The navy top bar of Home and the service screens: ≡ menu at the left (its Home item is the way back from a
 * service), an optional title beside it, then notifications and the profile at the right. It sits on a navy band the
 * screen draws; the screen also pads it for the status bar and the side insets.
 */
export function TopBar({ title }: { title?: string }) {
  const router = useRouter();
  const { status, customer } = useAuth();
  const unread = useUnreadCount();
  const [menuOpen, setMenuOpen] = useState(false);
  const initials = status === 'customer' && customer ? initialsOf(customer.full_name) : null;

  return (
    <View style={styles.row}>
      <Pressable onPress={() => setMenuOpen(true)} accessibilityRole="button" accessibilityLabel="Open menu" hitSlop={4} style={({ pressed }) => [styles.menuBtn, pressed && styles.dim]}>
        <Ionicons name="menu" size={24} color={colors.white} />
      </Pressable>
      <View style={styles.titleBox}>
        {title ? (
          <Text variant="h2" color="white" accessibilityRole="header" numberOfLines={1}>
            {title}
          </Text>
        ) : null}
      </View>
      <View style={styles.right}>
        <Pressable
          onPress={() => router.push('/notifications')}
          accessibilityRole="button"
          accessibilityLabel={unread.data ? `Notifications, ${unread.data} unread` : 'Notifications'}
          hitSlop={4}
          style={({ pressed }) => [styles.round, pressed && styles.dim]}
        >
          <Ionicons name="notifications-outline" size={21} color={colors.white} />
          {unread.data ? <View style={styles.unreadDot} /> : null}
        </Pressable>
        <Pressable onPress={() => router.push('/profile')} accessibilityRole="button" accessibilityLabel="Your profile" hitSlop={4} style={({ pressed }) => [styles.avatar, pressed && styles.dim]}>
          {initials ? (
            <Text variant="bodyStrong" chrome color="goldLight">
              {initials}
            </Text>
          ) : (
            <Ionicons name="person-outline" size={20} color={colors.goldLight} />
          )}
        </Pressable>
      </View>
      <SideMenu visible={menuOpen} onClose={() => setMenuOpen(false)} />
    </View>
  );
}

const styles = themedStyles(() => ({
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.s3 },
  titleBox: { flex: 1, minWidth: 0 },
  right: { flexDirection: 'row', alignItems: 'center', gap: spacing.s3 },
  dim: { opacity: 0.7 },
  menuBtn: { width: 44, height: 44, borderRadius: 14, backgroundColor: colors.navy700, alignItems: 'center', justifyContent: 'center' },
  round: { width: 44, height: 44, borderRadius: 22, backgroundColor: colors.navy700, alignItems: 'center', justifyContent: 'center' },
  unreadDot: { position: 'absolute', top: 10, right: 11, width: 10, height: 10, borderRadius: 5, backgroundColor: colors.gold, borderWidth: 2, borderColor: colors.navy700 },
  avatar: { width: 44, height: 44, borderRadius: 22, borderWidth: 1.5, borderColor: colors.gold, alignItems: 'center', justifyContent: 'center' },
}));
