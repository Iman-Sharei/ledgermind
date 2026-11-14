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
    <form onSubmit={onSubmit} className="mx-auto mt-10 max-w-sm space-y-4 rounded-2xl bg-white p-6 shadow-sm">
      <h1 className="font-display text-2xl font-bold">{t("register")}</h1>
      <label className="block text-sm">
        {t("name")}
        <input
          className="mt-1 w-full rounded-xl border border-slate/10 px-3 py-2"
          value={displayName}
          onChange={(e) => setDisplayName(e.target.value)}
        />
      </label>
      <label className="block text-sm">
        {t("email")}
        <input
          className="mt-1 w-full rounded-xl border border-slate/10 px-3 py-2"
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
      </label>
      <label className="block text-sm">
        {t("password")}
        <input
          className="mt-1 w-full rounded-xl border border-slate/10 px-3 py-2"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          minLength={8}
        />
      </label>
      {error && <p className="text-sm text-expense">{error}</p>}
      <button type="submit" className="w-full rounded-xl bg-apricot py-3 font-semibold text-white">
        {t("register")}
      </button>
      <p className="text-center text-sm">
        <Link href={`/${locale}/login`} className="text-apricot">
          {t("login")}
        </Link>
      </p>
    </form>
  );
}
