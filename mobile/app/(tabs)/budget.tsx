import { RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';

import { StateBanner } from '@/components/StateBanner';
import Tokens from '@/constants/Tokens';
import { useApi } from '@/hooks/useApi';
import { budgetApi } from '@/lib/api/endpoints';
import { currentYearMonth, formatAmount, monthLabel } from '@/lib/format';

export default function BudgetScreen() {
  const { year, month } = currentYearMonth();
  const { data, error, loading, refresh } = useApi(
    () => budgetApi.month(year, month),
    [year, month],
  );

  return (
    <ScrollView
      style={styles.root}
      contentContainerStyle={styles.content}
      refreshControl={<RefreshControl refreshing={loading} onRefresh={refresh} />}>
      <Text style={styles.title}>Budget</Text>
      <Text style={styles.hint}>{monthLabel(year, month)} · All accounts</Text>

      <StateBanner
        loading={loading && !data}
        error={error}
        empty={!loading && !error && !(data?.length) ? 'No budgets this month' : null}
        onRetry={refresh}
      />

      {(data ?? []).map((b) => {
        const over = b.progress > 1;
        const pct = Math.min(b.progress, 1.2);
        return (
          <View key={b.id} style={styles.row}>
            <View style={styles.rowTop}>
              <Text style={styles.name}>{b.category_name}</Text>
              <Text style={styles.amt}>
                {formatAmount(b.spent)} / {formatAmount(b.limit_amount)} {b.currency}
              </Text>
            </View>
            {b.account_name ? <Text style={styles.meta}>{b.account_name}</Text> : null}
            <View style={styles.track}>
              <View
                style={[
                  styles.fill,
                  {
                    width: `${Math.min(pct * 100, 100)}%`,
                    backgroundColor: over ? Tokens.expense : Tokens.primary,
                  },
                ]}
              />
            </View>
            <Text style={[styles.meta, over && { color: Tokens.expense }]}>
              {(b.progress * 100).toFixed(0)}%
            </Text>
          </View>
        );
      })}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: Tokens.surface },
  content: { padding: 20, paddingBottom: 40 },
  title: { color: Tokens.ink, fontSize: 24, fontWeight: '700' },
  hint: { color: Tokens.muted, marginTop: 8, marginBottom: 16 },
  row: {
    backgroundColor: Tokens.surfaceRaised,
    borderRadius: Tokens.radius,
    borderWidth: 1,
    borderColor: Tokens.border,
    padding: 14,
    marginBottom: 10,
  },
  rowTop: { flexDirection: 'row', justifyContent: 'space-between', gap: 12 },
  name: { color: Tokens.ink, fontWeight: '700', flex: 1 },
  amt: { color: Tokens.ink, fontWeight: '600', fontVariant: ['tabular-nums'], fontSize: 13 },
  meta: { color: Tokens.muted, fontSize: 12, marginTop: 6 },
  track: {
    height: 8,
    backgroundColor: Tokens.fxChip,
    borderRadius: 4,
    marginTop: 10,
    overflow: 'hidden',
  },
  fill: { height: 8, borderRadius: 4 },
});
