"use client";

import { FormEvent, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";
import { api, setTokens } from "@/lib/api";

export default function RegisterPage() {
  const t = useTranslations("auth");
  const locale = useLocale();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [error, setError] = useState("");

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    try {
      const res = await api<{ access: string; refresh: string }>("/auth/register/", {
        method: "POST",
        body: JSON.stringify({ email, password, display_name: displayName }),
      });
      setTokens(res.access, res.refresh);
      window.location.href = `/${locale}`;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Register failed");
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-6">
      <div>
        <h1 className="font-display text-3xl font-bold tracking-tight">{t("register")}</h1>
        <p className="mt-2 text-sm text-muted">{t("createSub")}</p>
      </div>
      <label className="block">
        <span className="label">{t("name")}</span>
        <input className="field py-3" autoComplete="name" value={displayName} onChange={(e) => setDisplayName(e.target.value)} autoFocus />
      </label>
      <label className="block">
        <span className="label">{t("email")}</span>
        <input className="field py-3" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
      </label>
      <label className="block">
        <span className="label">{t("password")}</span>
        <input className="field py-3" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} />
      </label>
      {error && <p className="notice-error">{error}</p>}
      <button type="submit" className="btn-primary w-full py-3">
        {t("register")}
      </button>
      <p className="text-center text-sm">
        <Link href={`/${locale}/login`} className="font-semibold text-apricot hover:text-apricot-deep">
          {t("login")}
        </Link>
      </p>
    </form>
  );
}
