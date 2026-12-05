"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { api } from "@/lib/api";
import { chip, errorText, input } from "@/lib/format";

type Session = { id: string; user_agent: string; created_at: string; last_refreshed_at: string; current: boolean };

/** "Chrome · Windows" from a user agent (the raw string is kept as the tooltip). */
function describe(ua: string): string {
  const browser = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "";
  const os = /Windows/.test(ua) ? "Windows" : /iPhone|iPad/.test(ua) ? "iOS" : /Mac OS/.test(ua) ? "macOS" : /Android/.test(ua) ? "Android" : /Linux/.test(ua) ? "Linux" : "";
  return [browser, os].filter(Boolean).join(" · ") || ua.slice(0, 40) || "—";
}

/** Password change + signed-in devices. Changing the password signs out every other device. */
export function AccountSecurity() {
  const t = useTranslations("account");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [sessions, setSessions] = useState<Session[]>([]);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Session[]>("/auth/sessions/").then(setSessions).catch(() => setSessions([]));
  }, []);
  useEffect(load, [load]);

  async function run(fn: () => Promise<string>) {
    setMsg("");
    setError("");
    try {
      setMsg(await fn());
      load();
    } catch (e) {
      setError(errorText(e, tc("failed")));
    }
  }

  function changePassword(e: FormEvent) {
    e.preventDefault();
    if (next !== repeat) return setError(t("mismatch"));
    run(async () => {
      const res = await api<{ sessions_revoked: number }>("/auth/password/change/", {
        method: "POST",
        body: JSON.stringify({ current_password: current, new_password: next }),
      });
      setCurrent("");
      setNext("");
      setRepeat("");
      return t("passwordChanged", { count: res.sessions_revoked });
    });
  }

  const when = (iso: string) => new Date(iso).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" });
  const others = sessions.filter((s) => !s.current).length;

  return (
    <div className="space-y-3 border-t border-line pt-3">
      <form onSubmit={changePassword} className="space-y-2">
        <h3 className="text-sm font-semibold">{t("changePassword")}</h3>
        <input className={input} type="password" autoComplete="current-password" placeholder={t("currentPassword")} value={current} onChange={(e) => setCurrent(e.target.value)} required />
        <input className={input} type="password" autoComplete="new-password" minLength={8} placeholder={t("newPassword")} value={next} onChange={(e) => setNext(e.target.value)} required />
        <input className={input} type="password" autoComplete="new-password" minLength={8} placeholder={t("repeatPassword")} value={repeat} onChange={(e) => setRepeat(e.target.value)} required />
        <button type="submit" className={chip} disabled={!current || next.length < 8}>
          {t("changePassword")}
        </button>
      </form>

      <div className="space-y-2">
        <h3 className="text-sm font-semibold">{t("devices")}</h3>
        <ul className="space-y-1 text-sm">
          {sessions.map((s) => (
            <li key={s.id} className="flex items-center justify-between gap-2 rounded-xl bg-surface px-3 py-2">
              <span title={s.user_agent}>
                {describe(s.user_agent)}
                {s.current ? <span className="ml-2 rounded-full bg-income/10 px-2 text-[11px] font-semibold text-income">{t("thisDevice")}</span> : null}
                <span className="block text-xs text-muted">{t("lastActive", { when: when(s.last_refreshed_at) })}</span>
              </span>
              {!s.current && (
                <button type="button" className={chip} onClick={() => run(async () => (await api(`/auth/sessions/${s.id}/`, { method: "DELETE" }), t("signedOutOne")))}>
                  {t("signOut")}
                </button>
              )}
            </li>
          ))}
        </ul>
        {others > 0 && (
          <button
            type="button"
            className={`${chip} w-full py-2`}
            onClick={() =>
              run(async () => {
                const res = await api<{ revoked: number }>("/auth/sessions/revoke-others/", { method: "POST" });
                return t("signedOutOthers", { count: res.revoked });
              })
            }
          >
            {t("signOutOthers")}
          </button>
        )}
      </div>
      {msg && <p className="text-xs text-income">{msg}</p>}
      {error && <p className="text-xs text-expense">{error}</p>}
    </div>
  );
}
