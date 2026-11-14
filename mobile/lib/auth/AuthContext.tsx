import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';

import {
  clearTokens,
  getAccessToken,
  getStoredUserId,
  saveTokens,
} from '@/lib/api/client';
import { authApi } from '@/lib/api/endpoints';

type AuthState = {
  ready: boolean;
  userId: number | null;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, displayName?: string) => Promise<void>;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [ready, setReady] = useState(false);
  const [userId, setUserId] = useState<number | null>(null);

  useEffect(() => {
    (async () => {
      const access = await getAccessToken();
      const uid = await getStoredUserId();
      if (access && uid) setUserId(uid);
      setReady(true);
    })();
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const pair = await authApi.login(email.trim(), password);
    await saveTokens(pair);
    setUserId(pair.user_id);
  }, []);

  const register = useCallback(async (email: string, password: string, displayName = '') => {
    const pair = await authApi.register(email.trim(), password, displayName);
    await saveTokens(pair);
    setUserId(pair.user_id);
  }, []);

  const logout = useCallback(async () => {
    try {
      await authApi.logout();
    } catch {
      // clear local session even if API fails
    }
    await clearTokens();
    setUserId(null);
  }, []);

  const value = useMemo(
    () => ({ ready, userId, login, register, logout }),
    [ready, userId, login, register, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
