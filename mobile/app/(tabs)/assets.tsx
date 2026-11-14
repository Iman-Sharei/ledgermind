import { RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';

import { StateBanner } from '@/components/StateBanner';
import Tokens from '@/constants/Tokens';
import { useApi } from '@/hooks/useApi';
import { assetsApi } from '@/lib/api/endpoints';
import { formatAmount } from '@/lib/format';

export default function AssetsScreen() {
  const { data, error, loading, refresh } = useApi(() => assetsApi.summary(), []);

  return (
    <ScrollView
      style={styles.root}
      contentContainerStyle={styles.content}
      refreshControl={<RefreshControl refreshing={loading} onRefresh={refresh} />}>
      <Text style={styles.label}>NON-CASH ASSETS</Text>
      <Text style={styles.value}>{formatAmount(data?.total_value ?? '0')}</Text>
      <Text style={styles.hint}>Gold / FX / other — values from /api/assets/summary/</Text>

      <StateBanner
        loading={loading && !data}
        error={error}
        empty={!loading && !error && !(data?.assets.length) ? 'No assets yet' : null}
        onRetry={refresh}
      />

      {(data?.assets ?? []).map((a) => (
        <View key={a.id} style={styles.row}>
          <View>
            <Text style={styles.name}>{a.name}</Text>
            <Text style={styles.meta}>{a.asset_type}</Text>
          </View>
          <Text style={styles.amt}>
            {formatAmount(a.current_value)} {a.currency}
          </Text>
        </View>
      ))}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: Tokens.surface },
  content: { padding: 20, paddingBottom: 40 },
  label: { color: Tokens.muted, fontSize: 12, letterSpacing: 1, fontWeight: '600' },
  value: { color: Tokens.ink, fontSize: 32, fontWeight: '700', marginTop: 8, fontVariant: ['tabular-nums'] },
  hint: { color: Tokens.muted, marginTop: 8, marginBottom: 16, lineHeight: 20 },
  row: {
    backgroundColor: Tokens.surfaceRaised,
    borderRadius: Tokens.radius,
    borderWidth: 1,
    borderColor: Tokens.border,
    padding: 16,
    marginBottom: 8,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  name: { color: Tokens.ink, fontWeight: '600' },
  meta: { color: Tokens.muted, fontSize: 12, marginTop: 2 },
  amt: { color: Tokens.ink, fontWeight: '700', fontVariant: ['tabular-nums'] },
});
