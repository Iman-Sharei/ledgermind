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
    <form onSubmit={onSubmit} className="mx-auto mt-10 max-w-sm space-y-4 rounded-2xl bg-white p-6 shadow-sm">
      <h1 className="font-display text-2xl font-bold">{t("login")}</h1>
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
        />
      </label>
      {error && <p className="text-sm text-expense">{error}</p>}
      <button type="submit" className="w-full rounded-xl bg-apricot py-3 font-semibold text-white">
        {t("login")}
      </button>
      <p className="text-center text-sm text-muted">
        <Link href={`/${locale}/register`} className="text-apricot">
          {t("register")}
        </Link>
      </p>
    </form>
  );
}
