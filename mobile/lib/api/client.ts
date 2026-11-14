import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';

import { API_BASE_URL } from '@/lib/config';
import type { TokenPair } from '@/lib/api/types';

const ACCESS_KEY = 'ledgermind.access';
const REFRESH_KEY = 'ledgermind.refresh';
const USER_KEY = 'ledgermind.user_id';

async function storageSet(key: string, value: string) {
  if (Platform.OS === 'web') {
    await AsyncStorage.setItem(key, value);
    return;
  }
  await SecureStore.setItemAsync(key, value);
}

async function storageGet(key: string): Promise<string | null> {
  if (Platform.OS === 'web') return AsyncStorage.getItem(key);
  return SecureStore.getItemAsync(key);
}

async function storageDelete(key: string) {
  if (Platform.OS === 'web') {
    await AsyncStorage.removeItem(key);
    return;
  }
  await SecureStore.deleteItemAsync(key);
}

export async function saveTokens(pair: TokenPair) {
  await storageSet(ACCESS_KEY, pair.access);
  await storageSet(REFRESH_KEY, pair.refresh);
  await storageSet(USER_KEY, String(pair.user_id));
}

export async function clearTokens() {
  await storageDelete(ACCESS_KEY);
  await storageDelete(REFRESH_KEY);
  await storageDelete(USER_KEY);
}

export async function getAccessToken() {
  return storageGet(ACCESS_KEY);
}

export async function getRefreshToken() {
  return storageGet(REFRESH_KEY);
}

export async function getStoredUserId() {
  const v = await storageGet(USER_KEY);
  return v ? Number(v) : null;
}

export class ApiError extends Error {
  status: number;
  body: unknown;
  constructor(status: number, body: unknown, message?: string) {
    super(message ?? `API ${status}`);
    this.status = status;
    this.body = body;
  }
}

type RequestOptions = {
  method?: string;
  body?: unknown;
  auth?: boolean;
  query?: Record<string, string | number | undefined | null>;
};

let refreshPromise: Promise<boolean> | null = null;

async function refreshAccess(): Promise<boolean> {
  const refresh = await getRefreshToken();
  if (!refresh) return false;
  try {
    const res = await fetch(`${API_BASE_URL}/api/auth/refresh/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ refresh }),
    });
    if (!res.ok) {
      await clearTokens();
      return false;
    }
    const data = (await res.json()) as TokenPair;
    await saveTokens(data);
    return true;
  } catch {
    return false;
  }
}

function buildUrl(path: string, query?: RequestOptions['query']) {
  const url = new URL(path.startsWith('http') ? path : `${API_BASE_URL}${path}`);
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v === undefined || v === null || v === '') continue;
      url.searchParams.set(k, String(v));
    }
  }
  return url.toString();
}

export async function apiRequest<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const method = opts.method ?? (opts.body ? 'POST' : 'GET');
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json';

  const useAuth = opts.auth !== false;
  if (useAuth) {
    const access = await getAccessToken();
    if (access) headers.Authorization = `Bearer ${access}`;
  }

  const doFetch = () =>
    fetch(buildUrl(path, opts.query), {
      method,
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });

  let res = await doFetch();
  if (res.status === 401 && useAuth) {
    if (!refreshPromise) refreshPromise = refreshAccess().finally(() => {
      refreshPromise = null;
    });
    const ok = await refreshPromise;
    if (ok) {
      const access = await getAccessToken();
      if (access) headers.Authorization = `Bearer ${access}`;
      res = await doFetch();
    }
  }

  if (res.status === 204) return undefined as T;

  const text = await res.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }

  if (!res.ok) {
    const detail =
      typeof body === 'object' && body && 'detail' in body
        ? String((body as { detail: unknown }).detail)
        : undefined;
    throw new ApiError(res.status, body, detail);
  }
  return body as T;
}
