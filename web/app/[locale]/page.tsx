"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";
import { AgentStrip } from "@/components/AgentStrip";
import { api, getToken } from "@/lib/api";

type HomeData = {
  balances_by_currency: Record<string, string>;
  accounts: { id: number; name: string; balance: string; currency: string }[];
  recent_transactions: {
    id: number;
    type: string;
    amount: string;
    currency: string;
    title: string;
    occurred_on: string;
  }[];
};

export default function HomePage() {
  const t = useTranslations("home");
  const locale = useLocale();
  const [data, setData] = useState<HomeData | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!getToken()) {
      window.location.href = `/${locale}/login`;
      return;
    }
    api<HomeData>("/ledger/home/")
      .then(setData)
      .catch((e) => setError(e.message));
  }, [locale]);

  if (error) {
    return (
      <div className="rounded-xl bg-white p-4 text-expense">
        {error}{" "}
        <Link className="underline" href={`/${locale}/login`}>
          Login
        </Link>
      </div>
    );
  }
  if (!data) return <p className="text-muted">{t("recent")}…</p>;

  const primary = Object.entries(data.balances_by_currency)[0];

  return (
    <div className="space-y-4">
      <section className="rounded-2xl bg-white p-4 shadow-sm">
        <p className="text-xs uppercase tracking-wide text-muted">{t("balance")}</p>
        <p className="amount mt-1 text-3xl font-bold">
          {primary ? `${primary[1]} ${primary[0]}` : "0"}
        </p>
        <div className="mt-3 flex gap-2 overflow-x-auto">
          {data.accounts.map((a) => (
            <div key={a.id} className="min-w-[140px] rounded-xl bg-surface px-3 py-2">
              <div className="text-xs text-muted">{a.name}</div>
              <div className="amount text-sm font-semibold">
                {a.balance} {a.currency}
              </div>
            </div>
          ))}
          <Link
            href={`/${locale}/accounts/new`}
            className="flex min-w-[100px] items-center justify-center rounded-xl border border-dashed border-apricot/40 text-sm text-apricot"
          >
            {t("addAccount")}
          </Link>
        </div>
      </section>

      <div className="flex gap-2">
        {(
          [
            [t("note"), "notes"],
            [t("cheque"), "cheques"],
            [t("installment"), "installments"],
          ] as const
        ).map(([label]) => (
          <Link
            key={label}
            href={`/${locale}/dues`}
            className="flex-1 rounded-full bg-white px-2 py-2 text-center text-xs font-medium text-slate shadow-sm"
          >
            {label}
          </Link>
        ))}
      </div>

      <AgentStrip />

      <section>
        <h2 className="mb-2 font-display text-base font-semibold">{t("recent")}</h2>
        <ul className="space-y-2">
          {data.recent_transactions.map((txn) => (
            <li key={txn.id} className="flex items-center justify-between rounded-xl bg-white px-3 py-3">
              <div>
                <div className="text-sm font-medium">{txn.title || txn.type}</div>
                <div className="text-xs text-muted">{txn.occurred_on}</div>
              </div>
              <div
                className={`amount text-sm font-semibold ${
                  txn.type === "expense" ? "text-expense" : "text-income"
                }`}
              >
                {txn.type === "expense" ? "−" : "+"}
                {txn.amount} {txn.currency}
              </div>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
