import { useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';

import { StateBanner } from '@/components/StateBanner';
import Tokens from '@/constants/Tokens';
import { useApi } from '@/hooks/useApi';
import { reportsApi } from '@/lib/api/endpoints';
import { currentYearMonth, formatAmount, monthLabel } from '@/lib/format';

export default function ReportsScreen() {
  const { year, month } = currentYearMonth();
  const [kind, setKind] = useState<'expense' | 'income'>('expense');
  const { data, error, loading, refresh } = useApi(
    () => reportsApi.month(year, month, kind),
    [year, month, kind],
  );

  return (
    <ScrollView
      style={styles.root}
      contentContainerStyle={styles.content}
      refreshControl={<RefreshControl refreshing={loading} onRefresh={refresh} />}>
      <Text style={styles.title}>Reports</Text>
      <Text style={styles.hint}>{monthLabel(year, month)} · party_transfer excluded from P&L</Text>

      <View style={styles.segments}>
        {(['expense', 'income'] as const).map((k) => (
          <Pressable
            key={k}
            style={[styles.seg, kind === k && styles.segActive]}
            onPress={() => setKind(k)}>
            <Text style={[styles.segText, kind === k && styles.segTextActive]}>
              {k === 'expense' ? 'Expense' : 'Income'}
            </Text>
          </Pressable>
        ))}
      </View>

      <StateBanner loading={loading && !data} error={error} onRetry={refresh} />

      {data ? (
        <>
          <View style={styles.summary}>
            <View style={styles.cell}>
              <Text style={styles.cellLabel}>Income</Text>
              <Text style={[styles.cellVal, { color: Tokens.income }]}>
                {formatAmount(data.income_total)}
              </Text>
            </View>
            <View style={styles.cell}>
              <Text style={styles.cellLabel}>Expense</Text>
              <Text style={[styles.cellVal, { color: Tokens.expense }]}>
                {formatAmount(data.expense_total)}
              </Text>
            </View>
            <View style={styles.cell}>
              <Text style={styles.cellLabel}>Net</Text>
              <Text style={styles.cellVal}>{formatAmount(data.net)}</Text>
            </View>
          </View>

          <Pressable style={styles.ask}>
            <Text style={styles.askText}>Ask LedgerMind</Text>
          </Pressable>

          <Text style={styles.section}>By category</Text>
          {data.breakdown.length === 0 ? (
            <Text style={styles.empty}>No {kind} this month</Text>
          ) : (
            data.breakdown.map((b) => (
              <View key={b.category_id} style={styles.row}>
                <View style={{ flex: 1 }}>
                  <Text style={styles.name}>{b.name}</Text>
                  <Text style={styles.meta}>{b.percent.toFixed(0)}%</Text>
                </View>
                <Text style={styles.amt}>{formatAmount(b.amount)}</Text>
              </View>
            ))
          )}
        </>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: Tokens.surface },
  content: { padding: 20, paddingBottom: 40 },
  title: { color: Tokens.ink, fontSize: 24, fontWeight: '700' },
  hint: { color: Tokens.muted, marginTop: 8, marginBottom: 16 },
  segments: { flexDirection: 'row', gap: 8, marginBottom: 16 },
  seg: {
    flex: 1,
    paddingVertical: 10,
    borderRadius: 10,
    backgroundColor: Tokens.fxChip,
    alignItems: 'center',
  },
  segActive: { backgroundColor: Tokens.primary },
  segText: { color: Tokens.ink, fontWeight: '600', fontSize: 13 },
  segTextActive: { color: '#fff' },
  summary: { flexDirection: 'row', gap: 8, marginBottom: 12 },
  cell: {
    flex: 1,
    backgroundColor: Tokens.surfaceRaised,
    borderRadius: Tokens.radius,
    borderWidth: 1,
    borderColor: Tokens.border,
    padding: 12,
  },
  cellLabel: { color: Tokens.muted, fontSize: 11, fontWeight: '600' },
  cellVal: { color: Tokens.ink, fontWeight: '700', marginTop: 6, fontVariant: ['tabular-nums'] },
  ask: {
    backgroundColor: '#E8F1F8',
    borderRadius: Tokens.radius,
    padding: 14,
    marginBottom: 8,
  },
  askText: { color: Tokens.agent, fontWeight: '700' },
  section: { marginTop: 16, marginBottom: 10, color: Tokens.ink, fontSize: 16, fontWeight: '700' },
  empty: { color: Tokens.muted },
  row: {
    backgroundColor: Tokens.surfaceRaised,
    borderRadius: Tokens.radius,
    borderWidth: 1,
    borderColor: Tokens.border,
    padding: 14,
    marginBottom: 8,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  name: { color: Tokens.ink, fontWeight: '600' },
  meta: { color: Tokens.muted, fontSize: 12, marginTop: 2 },
  amt: { color: Tokens.ink, fontWeight: '700', fontVariant: ['tabular-nums'] },
});
