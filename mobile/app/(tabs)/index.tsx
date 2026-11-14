import { Link } from 'expo-router';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';

import { StateBanner } from '@/components/StateBanner';
import Tokens from '@/constants/Tokens';
import { useApi } from '@/hooks/useApi';
import { agentApi, ledgerApi } from '@/lib/api/endpoints';
import { formatAmount, signedAmount, txnColor } from '@/lib/format';

export default function HomeScreen() {
  const home = useApi(() => ledgerApi.home(), []);
  const agent = useApi(() => agentApi.strip(), []);

  const balances = home.data?.balances_by_currency ?? {};
  const primaryCurrency = Object.keys(balances)[0];
  const hero = primaryCurrency ? balances[primaryCurrency] : '0.00';

  return (
    <View style={styles.root}>
      <ScrollView
        contentContainerStyle={styles.scroll}
        showsVerticalScrollIndicator={false}
        refreshControl={<RefreshControl refreshing={home.loading} onRefresh={home.refresh} />}>
        <Text style={styles.eyebrow}>TOTAL BALANCE</Text>
        <Text style={styles.balance}>{formatAmount(hero)}</Text>
        <Text style={styles.currencyHint}>
          {primaryCurrency ? `${primaryCurrency} · tracked accounts` : 'No accounts yet'}
        </Text>

        {Object.keys(balances).length > 1 ? (
          <View style={styles.fxRow}>
            {Object.entries(balances).map(([ccy, amt]) => (
              <View key={ccy} style={styles.fxChip}>
                <Text style={styles.fxText}>
                  {formatAmount(amt)} {ccy}
                </Text>
              </View>
            ))}
          </View>
        ) : null}

        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.chips}>
          {(home.data?.accounts ?? []).map((a) => (
            <View key={a.id} style={styles.chip}>
              <View style={[styles.stripe, { backgroundColor: a.color || Tokens.primary }]} />
              <View>
                <Text style={styles.chipText}>{a.name}</Text>
                <Text style={styles.chipBal}>
                  {formatAmount(a.balance)} {a.currency}
                </Text>
              </View>
            </View>
          ))}
        </ScrollView>

        <View style={styles.quickRow}>
          {['Installment', 'Cheque', 'Note'].map((q) => (
            <Pressable key={q} style={styles.quick}>
              <Text style={styles.quickText}>{q}</Text>
            </Pressable>
          ))}
        </View>

        {agent.data?.suggestion ? (
          <View style={styles.agent}>
            <Text style={styles.agentText}>LedgerMind suggests: {agent.data.suggestion}</Text>
          </View>
        ) : null}

        <Text style={styles.section}>Recent</Text>
        <StateBanner
          loading={home.loading && !home.data}
          error={home.error}
          empty={!home.loading && !home.error && !(home.data?.recent_transactions.length)
            ? 'No transactions yet'
            : null}
          onRetry={home.refresh}
        />
        {(home.data?.recent_transactions ?? []).map((row) => (
          <View key={row.id} style={styles.txn}>
            <View style={{ flex: 1 }}>
              <Text style={styles.txnTitle}>{row.title || row.type}</Text>
              <Text style={styles.txnMeta}>{row.occurred_on}</Text>
            </View>
            <Text
              style={[
                styles.txnAmt,
                { color: txnColor(row.type, Tokens) },
              ]}>
              {signedAmount(row.type, row.amount, String(row.currency))}
            </Text>
          </View>
        ))}
      </ScrollView>

      <Link href="/modal" asChild>
        <Pressable style={styles.fab} accessibilityLabel="New transaction">
          <Text style={styles.fabPlus}>+</Text>
        </Pressable>
      </Link>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: Tokens.surface },
  scroll: { padding: 20, paddingBottom: 120 },
  eyebrow: {
    color: Tokens.muted,
    fontSize: 12,
    letterSpacing: 1.2,
    fontWeight: '600',
    marginTop: 8,
  },
  balance: {
    color: Tokens.ink,
    fontSize: 36,
    fontWeight: '700',
    marginTop: 6,
    fontVariant: ['tabular-nums'],
  },
  currencyHint: { color: Tokens.muted, marginTop: 4, fontSize: 13 },
  fxRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 12 },
  fxChip: {
    backgroundColor: Tokens.fxChip,
    borderRadius: 10,
    paddingHorizontal: 10,
    paddingVertical: 6,
  },
  fxText: { color: Tokens.ink, fontSize: 12, fontWeight: '600' },
  chips: { marginTop: 20, maxHeight: 72 },
  chip: {
    backgroundColor: Tokens.surfaceRaised,
    borderColor: Tokens.border,
    borderWidth: 1,
    borderRadius: Tokens.radius,
    paddingHorizontal: 12,
    paddingVertical: 10,
    marginRight: 10,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
  },
  stripe: { width: 4, height: 36, borderRadius: 2 },
  chipText: { color: Tokens.ink, fontWeight: '600', fontSize: 13 },
  chipBal: { color: Tokens.muted, fontSize: 12, marginTop: 2, fontVariant: ['tabular-nums'] },
  quickRow: { flexDirection: 'row', gap: 10, marginTop: 18 },
  quick: {
    flex: 1,
    backgroundColor: Tokens.fxChip,
    borderRadius: Tokens.radius,
    paddingVertical: 12,
    alignItems: 'center',
  },
  quickText: { color: Tokens.ink, fontWeight: '600', fontSize: 12 },
  agent: {
    marginTop: 16,
    backgroundColor: '#E8F1F8',
    borderRadius: Tokens.radius,
    padding: 14,
  },
  agentText: { color: Tokens.agent, fontWeight: '600' },
  section: {
    marginTop: 28,
    marginBottom: 10,
    color: Tokens.ink,
    fontSize: 16,
    fontWeight: '700',
  },
  txn: {
    backgroundColor: Tokens.surfaceRaised,
    borderRadius: Tokens.radius,
    padding: 16,
    marginBottom: 8,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    borderWidth: 1,
    borderColor: Tokens.border,
    gap: 12,
  },
  txnTitle: { color: Tokens.ink, fontWeight: '600' },
  txnMeta: { color: Tokens.muted, fontSize: 12, marginTop: 2 },
  txnAmt: { fontWeight: '700', fontVariant: ['tabular-nums'] },
  fab: {
    position: 'absolute',
    right: 20,
    bottom: 24,
    width: 58,
    height: 58,
    borderRadius: 29,
    backgroundColor: Tokens.primary,
    alignItems: 'center',
    justifyContent: 'center',
    elevation: 4,
    shadowColor: Tokens.ink,
    shadowOpacity: 0.18,
    shadowRadius: 8,
    shadowOffset: { width: 0, height: 4 },
  },
  fabPlus: { color: '#fff', fontSize: 32, fontWeight: '400', marginTop: -2 },
});
