/** Prefer same-origin `/api` (nginx). Absolute URL only when NEXT_PUBLIC_API_URL is set. */
const API_URL = process.env.NEXT_PUBLIC_API_URL || "/api";
const ACCESS_KEY = "ledgermind_access";
const REFRESH_KEY = "ledgermind_refresh"; // legacy: only kept when the refresh cookie cannot work (see setTokens)
const CSRF_COOKIE = "lm_csrf";

// The short-lived access token (15 min) lives only in this module (ADR 0004): a script injected into the page cannot
// lift it from storage. A reload starts without one and the first request refreshes it from the HttpOnly cookie.
let access: string | null = null;
if (typeof window !== "undefined") localStorage.removeItem(ACCESS_KEY); // drop a token an older build stored

export function getToken(): string | null {
  return access;
}

/** The readable half of the double-submit pair the API sets next to the HttpOnly refresh cookie. */
function csrfToken(): string | null {
  const hit = document.cookie.split("; ").find((c) => c.startsWith(`${CSRF_COOKIE}=`));
  return hit ? decodeURIComponent(hit.slice(CSRF_COOKIE.length + 1)) : null;
}

/** Whether this browser holds a session: a token in memory, or a refresh cookie (its readable CSRF half) to get one. */
export function isSignedIn(): boolean {
  if (typeof window === "undefined") return false;
  return Boolean(access || csrfToken() || localStorage.getItem(REFRESH_KEY));
}

/**
 * Keep the access token. The refresh token lives in the HttpOnly `lm_refresh` cookie the API just set; it is only
 * stored here when that cookie evidently did not stick (no readable `lm_csrf`, e.g. the API on another site).
 */
export function setTokens(token: string, refresh?: string) {
  access = token;
  if (refresh && !csrfToken()) localStorage.setItem(REFRESH_KEY, refresh);
  else localStorage.removeItem(REFRESH_KEY);
}

export function clearTokens() {
  access = null;
  localStorage.removeItem(REFRESH_KEY);
}

/** API error body: always `{code, message[, errors]}`. */
type ErrorBody = { code?: string; message?: string; detail?: string; errors?: unknown };

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string,
  ) {
    super(message);
  }
}

function firstFieldError(errors: unknown): string {
  if (Array.isArray(errors)) return typeof errors[0] === "string" ? errors[0] : "";
  if (!errors || typeof errors !== "object") return "";
  const [field, value] = Object.entries(errors as Record<string, unknown>)[0] ?? [];
  const msg = Array.isArray(value) ? value[0] : value;
  if (typeof msg !== "string") return "";
  return field && field !== "non_field_errors" ? `${field}: ${msg}` : msg;
}

function send(path: string, init: RequestInit): Promise<Response> {
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  // Error messages come back in the page's language.
  if (!headers.has("Accept-Language") && document.documentElement.lang) headers.set("Accept-Language", document.documentElement.lang);
  // Sign-in, refresh and sign-out set or read the refresh cookie (path /api/auth/).
  const auth = path.startsWith("/auth/");
  if (auth) {
    const csrf = csrfToken();
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }
  return fetch(`${API_URL}${path}`, { ...init, headers, ...(auth ? { credentials: "include" as const } : {}) });
}

let refreshing: Promise<boolean> | null = null;

/** One refresh per burst of 401s: the API rotates refresh tokens and revokes the session on reuse. */
function refreshAccess(): Promise<boolean> {
  refreshing ??= (async () => {
    // A legacy stored token goes in the body once; otherwise the cookie (+ X-CSRF-Token) carries it.
    const legacy = localStorage.getItem(REFRESH_KEY);
    if (!legacy && !csrfToken()) return false;
    const res = await send("/auth/refresh/", { method: "POST", body: JSON.stringify(legacy ? { refresh: legacy } : {}) }).catch(() => null);
    if (!res?.ok) return false;
    const pair: { access: string; refresh?: string } = await res.json();
    setTokens(pair.access, pair.refresh);
    return true;
  })().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

function endSession() {
  clearTokens();
  const locale = window.location.pathname.split("/")[1] || "en";
  if (!window.location.pathname.endsWith("/login")) window.location.href = `/${locale}/login`;
}

async function authed(path: string, init: RequestInit = {}): Promise<Response> {
  const auth = path.startsWith("/auth/");
  if (!access && !auth && isSignedIn()) await refreshAccess(); // after a reload: fetch a token before the first call
  const res = await send(path, init);
  if (res.status !== 401 || !isSignedIn() || auth) return res;
  if (await refreshAccess()) return send(path, init);
  endSession();
  return res;
}

/** Revoke this device session on the server (best effort), then forget the tokens locally. */
export async function logout(): Promise<void> {
  if (isSignedIn()) {
    const res = await send("/auth/logout/", { method: "POST" }).catch(() => null);
    // An expired access token is refused before the view runs: retry on the refresh cookie alone.
    if (res?.status === 401 && csrfToken()) {
      access = null;
      await send("/auth/logout/", { method: "POST" }).catch(() => undefined);
    }
  }
  clearTokens();
  try {
    sessionStorage.removeItem("ledgermind_unlocked_at");
  } catch {
    /* storage unavailable */
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await authed(path, init);
  if (!res.ok) {
    const body: ErrorBody = await res.json().catch(() => ({}));
    const message = firstFieldError(body.errors) || body.message || body.detail || `HTTP ${res.status}`;
    throw new ApiError(message, res.status, body.code);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

/** Authenticated binary download (PDF / XLSX). */
export async function downloadFile(path: string, filename: string) {
  const res = await authed(path);
  if (!res.ok) throw new Error(`Download failed (${res.status})`);
  saveBlob(await res.blob(), filename);
}

/** Hand a JSON payload (backup, personal-data export) to the browser as a file. */
export function saveJson(data: unknown, filename: string) {
  saveBlob(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }), filename);
}

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
