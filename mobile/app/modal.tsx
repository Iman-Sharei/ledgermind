import { router } from 'expo-router';
import { useMemo, useState } from 'react';
import { StatusBar } from 'expo-status-bar';
import {
  ActivityIndicator,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import Tokens from '@/constants/Tokens';
import { useApi } from '@/hooks/useApi';
import { ApiError } from '@/lib/api/client';
import { ledgerApi } from '@/lib/api/endpoints';
import { todayISO } from '@/lib/format';

type Mode = 'expense' | 'income' | 'transfer';

export default function NewTransactionModal() {
  const home = useApi(() => ledgerApi.home(), []);
  const [mode, setMode] = useState<Mode>('expense');
  const categories = useApi(
    () => ledgerApi.categories(mode === 'transfer' ? undefined : mode),
    [mode === 'transfer' ? 'all' : mode],
  );

  const accounts = home.data?.accounts ?? [];
  const [amount, setAmount] = useState('');
  const [title, setTitle] = useState('');
  const [accountId, setAccountId] = useState<number | null>(null);
  const [fromId, setFromId] = useState<number | null>(null);
  const [toId, setToId] = useState<number | null>(null);
  const [categoryId, setCategoryId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const flatCategories = useMemo(() => {
    const roots = categories.data ?? [];
    return roots.flatMap((c) => [c, ...(c.children ?? [])]);
  }, [categories.data]);

  const selectedAccount = accountId ?? accounts[0]?.id ?? null;
  const selectedFrom = fromId ?? accounts[0]?.id ?? null;
  const selectedTo = toId ?? accounts[1]?.id ?? accounts[0]?.id ?? null;

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const occurred_on = todayISO();
      if (mode === 'transfer') {
        if (!selectedFrom || !selectedTo) throw new Error('Pick both accounts');
        await ledgerApi.createTransfer({
          amount,
          from_account_id: selectedFrom,
          to_account_id: selectedTo,
          title,
          occurred_on,
        });
      } else {
        if (!selectedAccount) throw new Error('Pick an account');
        await ledgerApi.createExpenseIncome({
          type: mode,
          amount,
          account_id: selectedAccount,
          category_id: categoryId,
          title,
          occurred_on,
        });
      }
      router.back();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : e instanceof Error ? e.message : 'Failed');
    } finally {
      setBusy(false);
    }
  };

  return (
    <ScrollView style={styles.root} contentContainerStyle={styles.content}>
      <Text style={styles.title}>New transaction</Text>
      <View style={styles.segments}>
        {(['expense', 'income', 'transfer'] as const).map((s) => (
          <Pressable
            key={s}
            style={[styles.seg, mode === s && styles.segActive]}
            onPress={() => setMode(s)}>
            <Text style={[styles.segText, mode === s && styles.segTextActive]}>
              {s === 'expense' ? 'Expense' : s === 'income' ? 'Income' : 'Transfer'}
            </Text>
          </Pressable>
        ))}
      </View>

      <TextInput
        style={styles.amount}
        keyboardType="decimal-pad"
        placeholder="0.00"
        placeholderTextColor={Tokens.muted}
        value={amount}
        onChangeText={setAmount}
      />

      <TextInput
        style={styles.input}
        placeholder="Title"
        placeholderTextColor={Tokens.muted}
        value={title}
        onChangeText={setTitle}
      />

      {mode !== 'transfer' ? (
        <>
          <Text style={styles.label}>Account</Text>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.chips}>
            {accounts.map((a) => (
              <Pressable
                key={a.id}
                style={[styles.chip, selectedAccount === a.id && styles.chipOn]}
                onPress={() => setAccountId(a.id)}>
                <Text style={[styles.chipText, selectedAccount === a.id && styles.chipTextOn]}>
                  {a.name} · {a.currency}
                </Text>
              </Pressable>
            ))}
          </ScrollView>

          <Text style={styles.label}>Category</Text>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.chips}>
            {flatCategories.map((c) => (
              <Pressable
                key={c.id}
                style={[styles.chip, categoryId === c.id && styles.chipOn]}
                onPress={() => setCategoryId(c.id)}>
                <Text style={[styles.chipText, categoryId === c.id && styles.chipTextOn]}>{c.name}</Text>
              </Pressable>
            ))}
          </ScrollView>
        </>
      ) : (
        <>
          <Text style={styles.label}>From</Text>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.chips}>
            {accounts.map((a) => (
              <Pressable
                key={`f-${a.id}`}
                style={[styles.chip, selectedFrom === a.id && styles.chipOn]}
                onPress={() => setFromId(a.id)}>
                <Text style={[styles.chipText, selectedFrom === a.id && styles.chipTextOn]}>{a.name}</Text>
              </Pressable>
            ))}
          </ScrollView>
          <Text style={styles.label}>To</Text>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.chips}>
            {accounts.map((a) => (
              <Pressable
                key={`t-${a.id}`}
                style={[styles.chip, selectedTo === a.id && styles.chipOn]}
                onPress={() => setToId(a.id)}>
                <Text style={[styles.chipText, selectedTo === a.id && styles.chipTextOn]}>{a.name}</Text>
              </Pressable>
            ))}
          </ScrollView>
        </>
      )}

      {error ? <Text style={styles.error}>{error}</Text> : null}

      <Pressable style={styles.cta} onPress={submit} disabled={busy || !amount}>
        {busy ? <ActivityIndicator color="#fff" /> : <Text style={styles.ctaText}>Save</Text>}
      </Pressable>

      <StatusBar style={Platform.OS === 'ios' ? 'light' : 'auto'} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: Tokens.surface },
  content: { padding: 20, paddingTop: 28, paddingBottom: 40 },
  title: { color: Tokens.ink, fontSize: 22, fontWeight: '700' },
  segments: { flexDirection: 'row', gap: 8, marginTop: 20 },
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
  amount: {
    marginTop: 28,
    fontSize: 40,
    fontWeight: '700',
    color: Tokens.ink,
    textAlign: 'center',
    fontVariant: ['tabular-nums'],
  },
  input: {
    marginTop: 16,
    backgroundColor: Tokens.surfaceRaised,
    borderWidth: 1,
    borderColor: Tokens.border,
    borderRadius: Tokens.radius,
    paddingHorizontal: 14,
    paddingVertical: 12,
    color: Tokens.ink,
  },
  label: { marginTop: 18, marginBottom: 8, color: Tokens.muted, fontWeight: '600', fontSize: 12 },
  chips: { maxHeight: 48 },
  chip: {
    backgroundColor: Tokens.surfaceRaised,
    borderWidth: 1,
    borderColor: Tokens.border,
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 10,
    marginRight: 8,
  },
  chipOn: { backgroundColor: Tokens.primary, borderColor: Tokens.primary },
  chipText: { color: Tokens.ink, fontWeight: '600', fontSize: 12 },
  chipTextOn: { color: '#fff' },
  error: { color: Tokens.expense, marginTop: 12 },
  cta: {
    marginTop: 24,
    backgroundColor: Tokens.primary,
    borderRadius: Tokens.radius,
    paddingVertical: 14,
    alignItems: 'center',
  },
  ctaText: { color: '#fff', fontWeight: '700', fontSize: 16 },
});
