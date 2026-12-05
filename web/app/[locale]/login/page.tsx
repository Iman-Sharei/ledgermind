"use client";

import { FormEvent, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";
import { api, setTokens } from "@/lib/api";

export default function LoginPage() {
  const t = useTranslations("auth");
  const locale = useLocale();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const res = await api<{ access: string; refresh: string }>("/auth/login/", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setTokens(res.access, res.refresh);
      window.location.href = `/${locale}`;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-6">
      <div>
        <h1 className="font-display text-3xl font-bold tracking-tight">{t("welcome")}</h1>
        <p className="mt-2 text-sm text-muted">{t("welcomeSub")}</p>
      </div>
      <label className="block">
        <span className="label">{t("email")}</span>
        <input className="field py-3" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
      </label>
      <label className="block">
        <span className="mb-1.5 flex items-center justify-between text-xs font-semibold text-muted">
          {t("password")}
          <Link href={`/${locale}/forgot-password`} className="font-semibold text-apricot hover:text-apricot-deep">
            {t("forgot")}
          </Link>
        </span>
        <input className="field py-3" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
      </label>
      {error && <p className="notice-error">{error}</p>}
      <button type="submit" className="btn-primary w-full py-3">
        {t("login")}
      </button>
      <p className="text-center text-sm text-muted">
        <Link href={`/${locale}/register`} className="font-semibold text-apricot hover:text-apricot-deep">
          {t("register")}
        </Link>
      </p>
    </form>
  );
}
