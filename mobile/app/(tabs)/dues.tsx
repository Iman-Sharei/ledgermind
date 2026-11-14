import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';

import { StateBanner } from '@/components/StateBanner';
import Tokens from '@/constants/Tokens';
import { useApi } from '@/hooks/useApi';
import { duesApi } from '@/lib/api/endpoints';
import { useAuth } from '@/lib/auth/AuthContext';
import { formatAmount } from '@/lib/format';

const TILES: { key: keyof Awaited<ReturnType<typeof duesApi.hub>>; label: string }[] = [
  { key: 'parties', label: 'Parties' },
  { key: 'notes', label: 'Notes' },
  { key: 'cheques', label: 'Cheques' },
  { key: 'installments', label: 'Installments' },
  { key: 'accounts', label: 'Accounts' },
  { key: 'transactions', label: 'Txns' },
];

export default function DuesScreen() {
  const { logout } = useAuth();
  const hub = useApi(() => duesApi.hub(), []);
  const parties = useApi(() => duesApi.parties(), []);

  return (
    <ScrollView
      style={styles.root}
      contentContainerStyle={styles.content}
      refreshControl={
        <RefreshControl
          refreshing={hub.loading || parties.loading}
          onRefresh={() => {
            hub.refresh();
            parties.refresh();
          }}
        />
      }>
      <View style={styles.header}>
        <Text style={styles.title}>Due</Text>
        <Pressable onPress={() => logout()}>
          <Text style={styles.logout}>Sign out</Text>
        </Pressable>
      </View>
      <Text style={styles.hint}>Party ledger hub — notes, cheques, installments</Text>

      <StateBanner loading={hub.loading && !hub.data} error={hub.error} onRetry={hub.refresh} />

      <View style={styles.grid}>
        {TILES.map((t) => (
          <View key={t.key} style={styles.tile}>
            <Text style={styles.tileCount}>{hub.data?.[t.key] ?? '—'}</Text>
            <Text style={styles.tileText}>{t.label}</Text>
          </View>
        ))}
      </View>

      <Text style={styles.section}>Parties</Text>
      {parties.data ? (
        <Text style={styles.net}>
          {parties.data.net_balance != null
            ? `Net ${formatAmount(parties.data.net_balance)}`
            : Object.entries(parties.data.net_by_currency ?? {})
                .map(([cur, amt]) => `${formatAmount(amt)} ${cur}`)
                .join(' · ') || 'Net —'}{' '}
          · {parties.data.relation || 'balanced'}
        </Text>
      ) : null}
      <StateBanner
        loading={parties.loading && !parties.data}
        error={parties.error}
        empty={!parties.loading && !parties.error && !(parties.data?.results.length)
          ? 'No parties yet'
          : null}
        onRetry={parties.refresh}
      />
      {(parties.data?.results ?? []).map((p) => (
        <View key={p.id} style={styles.row}>
          <Text style={styles.name}>{p.name}</Text>
          <Text style={styles.amt}>
            {formatAmount(p.balance)} {p.currency}
          </Text>
        </View>
      ))}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: Tokens.surface },
  content: { padding: 20, paddingBottom: 40 },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  title: { color: Tokens.ink, fontSize: 24, fontWeight: '700' },
  logout: { color: Tokens.agent, fontWeight: '600' },
  hint: { color: Tokens.muted, marginTop: 8, marginBottom: 16, lineHeight: 20 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  tile: {
    width: '47%',
    backgroundColor: Tokens.surfaceRaised,
    borderRadius: Tokens.radius,
    borderWidth: 1,
    borderColor: Tokens.border,
    paddingVertical: 18,
    alignItems: 'center',
  },
  tileCount: { color: Tokens.ink, fontSize: 22, fontWeight: '700', fontVariant: ['tabular-nums'] },
  tileText: { color: Tokens.muted, fontWeight: '600', marginTop: 4 },
  section: { marginTop: 24, marginBottom: 8, color: Tokens.ink, fontSize: 16, fontWeight: '700' },
  net: { color: Tokens.muted, marginBottom: 10 },
  row: {
    backgroundColor: Tokens.surfaceRaised,
    borderRadius: Tokens.radius,
    borderWidth: 1,
    borderColor: Tokens.border,
    padding: 14,
    marginBottom: 8,
    flexDirection: 'row',
    justifyContent: 'space-between',
  },
  name: { color: Tokens.ink, fontWeight: '600' },
  amt: { color: Tokens.ink, fontWeight: '700', fontVariant: ['tabular-nums'] },
});
