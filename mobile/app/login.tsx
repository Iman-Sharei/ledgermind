import { useState } from 'react';
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import Tokens from '@/constants/Tokens';
import { ApiError } from '@/lib/api/client';
import { useAuth } from '@/lib/auth/AuthContext';
import { API_BASE_URL } from '@/lib/config';

export default function LoginScreen() {
  const { login, register } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      if (mode === 'login') await login(email, password);
      else await register(email, password);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : e instanceof Error ? e.message : 'Failed');
    } finally {
      setBusy(false);
    }
  };

  return (
    <KeyboardAvoidingView
      style={styles.root}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <Text style={styles.brand}>LedgerMind</Text>
      <Text style={styles.sub}>Sign in to your ledger</Text>

      <TextInput
        style={styles.input}
        autoCapitalize="none"
        keyboardType="email-address"
        placeholder="Email"
        placeholderTextColor={Tokens.muted}
        value={email}
        onChangeText={setEmail}
      />
      <TextInput
        style={styles.input}
        secureTextEntry
        placeholder="Password"
        placeholderTextColor={Tokens.muted}
        value={password}
        onChangeText={setPassword}
      />

      {error ? <Text style={styles.error}>{error}</Text> : null}

      <Pressable style={styles.cta} onPress={submit} disabled={busy}>
        {busy ? <ActivityIndicator color="#fff" /> : <Text style={styles.ctaText}>{mode === 'login' ? 'Sign in' : 'Create account'}</Text>}
      </Pressable>

      <Pressable onPress={() => setMode(mode === 'login' ? 'register' : 'login')}>
        <Text style={styles.switch}>
          {mode === 'login' ? 'Need an account? Register' : 'Have an account? Sign in'}
        </Text>
      </Pressable>

      <Text style={styles.api}>{API_BASE_URL}</Text>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  root: {
    flex: 1,
    backgroundColor: Tokens.surface,
    padding: 24,
    justifyContent: 'center',
  },
  brand: { color: Tokens.ink, fontSize: 40, fontWeight: '700' },
  sub: { color: Tokens.muted, marginTop: 6, marginBottom: 28 },
  input: {
    backgroundColor: Tokens.surfaceRaised,
    borderWidth: 1,
    borderColor: Tokens.border,
    borderRadius: Tokens.radius,
    paddingHorizontal: 14,
    paddingVertical: 14,
    marginBottom: 12,
    color: Tokens.ink,
  },
  cta: {
    backgroundColor: Tokens.primary,
    borderRadius: Tokens.radius,
    paddingVertical: 14,
    alignItems: 'center',
    marginTop: 8,
  },
  ctaText: { color: '#fff', fontWeight: '700', fontSize: 16 },
  switch: { color: Tokens.agent, textAlign: 'center', marginTop: 18, fontWeight: '600' },
  error: { color: Tokens.expense, marginBottom: 8 },
  api: { color: Tokens.muted, fontSize: 11, textAlign: 'center', marginTop: 28 },
});
