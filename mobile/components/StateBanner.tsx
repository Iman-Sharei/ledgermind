import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';

import Tokens from '@/constants/Tokens';

export function StateBanner({
  loading,
  error,
  empty,
  onRetry,
}: {
  loading?: boolean;
  error?: string | null;
  empty?: string | null;
  onRetry?: () => void;
}) {
  if (loading) {
    return (
      <View style={styles.box}>
        <ActivityIndicator color={Tokens.primary} />
      </View>
    );
  }
  if (error) {
    return (
      <View style={styles.box}>
        <Text style={styles.error}>{error}</Text>
        {onRetry ? (
          <Pressable onPress={onRetry} style={styles.retry}>
            <Text style={styles.retryText}>Retry</Text>
          </Pressable>
        ) : null}
      </View>
    );
  }
  if (empty) {
    return (
      <View style={styles.box}>
        <Text style={styles.empty}>{empty}</Text>
      </View>
    );
  }
  return null;
}

const styles = StyleSheet.create({
  box: { paddingVertical: 24, alignItems: 'center', gap: 10 },
  error: { color: Tokens.expense, textAlign: 'center' },
  empty: { color: Tokens.muted, textAlign: 'center' },
  retry: {
    backgroundColor: Tokens.primary,
    paddingHorizontal: 16,
    paddingVertical: 8,
    borderRadius: 10,
  },
  retryText: { color: '#fff', fontWeight: '600' },
});
