"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";

import { api } from "@/lib/api";
import { errorText, input, primaryBtn } from "@/lib/format";

/** Signed out: ask for a reset link. The answer is the same whether or not the address is registered. */
export default function ForgotPasswordPage() {
  const t = useTranslations("auth");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      await api("/auth/password/reset/", { method: "POST", body: JSON.stringify({ email, locale }) });
      setSent(true);
    } catch (err) {
      setError(errorText(err, tc("failed")));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-6">
      <h1 className="font-display text-3xl font-bold tracking-tight">{t("forgotTitle")}</h1>
      {sent ? (
        <p className="notice-ok">{t("linkSent")}</p>
      ) : (
        <>
          <p className="text-sm text-muted">{t("forgotHint")}</p>
          <label className="block text-xs font-semibold text-muted">
            {t("email")}
            <input className={`${input} mt-1.5 py-3`} type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </label>
          {error && <p className="notice-error">{error}</p>}
          <button type="submit" className={primaryBtn} disabled={busy || !email}>
            {busy ? "…" : t("sendLink")}
          </button>
        </>
      )}
      <p className="text-center text-sm">
        <Link href={`/${locale}/login`} className="font-semibold text-apricot hover:text-apricot-deep">
          {t("backToLogin")}
        </Link>
      </p>
    </form>
  );
}
