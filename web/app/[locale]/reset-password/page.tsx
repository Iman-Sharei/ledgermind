"use client";

import { FormEvent, useEffect, useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";

import { api, clearTokens } from "@/lib/api";
import { errorText, input, primaryBtn } from "@/lib/format";

/** The e-mailed link lands here (?uid=&token=). Success signs every device out, this browser included. */
export default function ResetPasswordPage() {
  const t = useTranslations("auth");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [link, setLink] = useState<{ uid: string; token: string } | null>(null);
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const uid = q.get("uid") || "";
    const token = q.get("token") || "";
    setLink(uid && token ? { uid, token } : null);
    if (!uid || !token) setError(t("badLink"));
  }, [t]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!link) return;
    if (password !== repeat) return setError(t("mismatch"));
    setError("");
    setBusy(true);
    try {
      await api("/auth/password/reset/confirm/", { method: "POST", body: JSON.stringify({ ...link, new_password: password }) });
      clearTokens(); // the server revoked every session; drop this browser's stale tokens too
      setDone(true);
    } catch (err) {
      setError(errorText(err, tc("failed")));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-6">
      <h1 className="font-display text-3xl font-bold tracking-tight">{t("resetTitle")}</h1>
      {done ? (
        <p className="notice-ok">{t("resetDone")}</p>
      ) : (
        <>
          <label className="block text-xs font-semibold text-muted">
            {t("newPassword")}
            <input
              className={`${input} mt-1.5 py-3`}
              type="password"
              autoComplete="new-password"
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={!link}
              required
            />
          </label>
          <label className="block text-xs font-semibold text-muted">
            {t("repeatPassword")}
            <input
              className={`${input} mt-1.5 py-3`}
              type="password"
              autoComplete="new-password"
              minLength={8}
              value={repeat}
              onChange={(e) => setRepeat(e.target.value)}
              disabled={!link}
              required
            />
          </label>
          {error && <p className="notice-error">{error}</p>}
          <button type="submit" className={primaryBtn} disabled={busy || !link || password.length < 8}>
            {busy ? "…" : t("savePassword")}
          </button>
        </>
      )}
      <p className="text-center text-sm">
        <Link href={`/${locale}/${done ? "login" : "forgot-password"}`} className="font-semibold text-apricot hover:text-apricot-deep">
          {done ? t("login") : t("forgot")}
        </Link>
      </p>
    </form>
  );
}
