"use client";

import { Fragment, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";
import { AgentStrip } from "@/components/AgentStrip";
import { AskBox } from "@/components/AskBox";
import { DayView } from "@/components/DayView";
import { CategoryOption, EditableTxn, TxnEditForm } from "@/components/TxnEditForm";
import { CountUp } from "@/components/ui/CountUp";
import { Icon, IconName } from "@/components/ui/Icon";
import { Skeleton } from "@/components/ui/Skeleton";
import { toast } from "@/components/ui/Toast";
import { TxnRow } from "@/components/ui/TxnRow";
import { api, isSignedIn } from "@/lib/api";
import { money } from "@/lib/format";

type HomeData = {
  balances_by_currency: Record<string, string>;
  primary_currency: string | null;
  net_worth: { currency: string; amount: string; as_of: string | null } | null;
  accounts: { id: number; name: string; balance: string; currency: string; color?: string }[];
  recent_transactions: (EditableTxn & { currency: string; source_type: string | null })[];
};
type Month = {
  currency: string;
  income_total: string;
  expense_total: string;
  net: string;
  breakdown: { category_id: number | null; name: string; amount: string; percent: number }[];
};

const TILE_TINTS = ["from-[#E36A2E] to-[#F2A06E]", "from-[#2A5F8F] to-[#5B8DBA]", "from-[#1F8A5B] to-[#5DB88E]", "from-[#6B4E9B] to-[#9C82C4]", "from-[#3D8FA6] to-[#7CC0D2]"];

export default function HomePage() {
  const t = useTranslations("home");
  const locale = useLocale();
  const tc = useTranslations("common");
  const tn = useTranslations("nav");
  const tr = useTranslations("reports");
  const [data, setData] = useState<HomeData | null>(null);
  const [monthData, setMonthData] = useState<Month | null>(null);
  const [dueReminders, setDueReminders] = useState(0);
  const [accountId, setAccountId] = useState<number | null>(null); // clicking an account card filters the lists
  const [mode, setMode] = useState<"recent" | "day">("recent");
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<number | null>(null); // a recent row opened for quick edit
  const [categories, setCategories] = useState<CategoryOption[] | null>(null);
  const [version, setVersion] = useState(0); // bumped after an edit so balances and lists reload

  useEffect(() => {
    if (!isSignedIn()) return;
    api<{ display_name: string }>("/accounts/me/")
      .then((me) => setName(me.display_name))
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!isSignedIn()) {
      window.location.href = `/${locale}/login`;
      return;
    }
    api<HomeData>(`/ledger/home/${accountId ? `?account_id=${accountId}` : ""}`)
      .then(setData)
      .catch((e) => setError(e.message));
  }, [locale, accountId, version]);

  function openEdit(id: number) {
    setEditing(editing === id ? null : id);
    if (!categories) api<CategoryOption[]>("/ledger/categories/").then(setCategories).catch(() => setCategories([]));
  }

  useEffect(() => {
    if (!isSignedIn()) return;
    const now = new Date();
    api<Month>(`/reports/month/?year=${now.getFullYear()}&month=${now.getMonth() + 1}&kind=expense${accountId ? `&account_id=${accountId}` : ""}`)
      .then(setMonthData)
      .catch(() => setMonthData(null));
  }, [accountId, version]);

  useEffect(() => {
    if (!isSignedIn()) return;
    api<{ due_at: string }[]>("/dues/reminders/?is_done=false")
      .then((rows) => setDueReminders(rows.filter((r) => new Date(r.due_at).getTime() <= Date.now() + 86_400_000).length))
      .catch(() => undefined);
  }, [locale]);

  if (error) {
    return (
      <div className="notice-error">
        {error}{" "}
        <Link className="underline" href={`/${locale}/login`}>
          {tc("login")}
        </Link>
      </div>
    );
  }
  if (!data) {
    return (
      <div className="space-y-6" role="status" aria-busy>
        <div className="space-y-2">
          <Skeleton className="h-7 w-64" />
          <Skeleton className="h-4 w-48" />
        </div>
        <div className="grid gap-6 xl:grid-cols-12">
          <div className="space-y-6 xl:col-span-8">
            <Skeleton className="h-52 rounded-3xl" />
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="h-[92px] rounded-2xl" />
              ))}
            </div>
            <Skeleton className="h-80 rounded-2xl" />
          </div>
          <div className="space-y-6 xl:col-span-4">
            <Skeleton className="h-96 rounded-2xl" />
          </div>
        </div>
      </div>
    );
  }

  // Currencies are never added together: the hero shows one, the rest are listed beside it.
  const heroCurrency = data.primary_currency ?? Object.keys(data.balances_by_currency)[0];
  const others = Object.entries(data.balances_by_currency).filter(([ccy]) => ccy !== heroCurrency);
  const quick: { label: string; href: string; icon: IconName }[] = [
    { label: tn("newTransaction"), href: "/transactions/new", icon: "plus" },
    { label: t("note"), href: "/dues?tab=notes", icon: "note" },
    { label: t("cheque"), href: "/dues?tab=cheques", icon: "cheque" },
    { label: t("installment"), href: "/dues?tab=installments", icon: "layers" },
  ];
  const selected = data.accounts.find((a) => a.id === accountId);
  const heroAmount = selected ? selected.balance : heroCurrency ? data.balances_by_currency[heroCurrency] : "0";
  const heroCcy = selected ? selected.currency : heroCurrency;

  const hour = new Date().getHours();
  const greeting = t(hour < 12 ? "greetMorning" : hour < 18 ? "greetAfternoon" : "greetEvening");

  return (
    <div className="space-y-6">
      <div className="page-head mb-0">
        <div>
          <h2 className="page-title">
            {greeting}
            {name ? `, ${name}` : ""}
          </h2>
          <p className="page-sub">{new Date().toLocaleDateString(locale, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}</p>
        </div>
      </div>
    <div className="grid gap-6 xl:grid-cols-12">
      <div className="space-y-6 xl:col-span-8">
        {/* Balance hero */}
        <section className="relative overflow-hidden rounded-3xl bg-navy p-8 text-white shadow-lift dark:bg-navy-2 dark:ring-1 dark:ring-white/[0.06]">
          <div className="pointer-events-none absolute -right-20 -top-24 h-72 w-72 rounded-full bg-apricot/30 blur-3xl" />
          <div className="pointer-events-none absolute -bottom-28 left-1/3 h-64 w-64 rounded-full bg-[#2A5F8F]/40 blur-3xl" />
          <div className="relative flex flex-wrap items-end justify-between gap-8">
            <div className="min-w-0">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-white/50">
                {selected ? t("onlyAccount", { name: selected.name }) : t("balance")}
              </p>
              <p className="amount mt-2 font-display text-[44px] font-bold leading-none tracking-tight">
                <CountUp value={heroAmount} />
                <span className="ml-2 text-lg font-semibold text-white/50">{heroCcy}</span>
              </p>
              {!selected && data.net_worth && (
                <p className="amount mt-3 text-sm text-white/60">
                  {t("netWorth", { amount: money(data.net_worth.amount, locale), currency: data.net_worth.currency })}
                </p>
              )}
              {!selected && others.length > 0 && (
                <div className="mt-4 flex flex-wrap gap-2">
                  {others.map(([ccy, value]) => (
                    <span key={ccy} className="amount rounded-lg bg-white/[0.08] px-3 py-1.5 text-sm font-semibold ring-1 ring-white/10">
                      {money(value, locale)} <span className="text-xs text-white/50">{ccy}</span>
                    </span>
                  ))}
                </div>
              )}
            </div>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {quick.map((q, i) => (
                <Link
                  key={q.href}
                  href={`/${locale}${q.href}`}
                  className={`flex w-[104px] flex-col items-center gap-2 rounded-2xl px-2 py-3 text-center text-xs font-semibold transition ${
                    i === 0 ? "bg-apricot text-white shadow-glow hover:bg-apricot-deep" : "bg-white/[0.07] text-white/85 ring-1 ring-white/10 hover:bg-white/[0.12]"
                  }`}
                >
                  <Icon name={q.icon} className="h-5 w-5" />
                  <span className="leading-tight">{q.label}</span>
                </Link>
              ))}
            </div>
          </div>
        </section>

        {/* Accounts */}
        <section>
          <div className="mb-3 flex items-end justify-between">
            <div>
              <h2 className="card-title">{t("accountsTitle")}</h2>
              <p className="text-xs text-muted">{t("selectAccount")}</p>
            </div>
            {accountId && (
              <button type="button" className="btn-chip" onClick={() => setAccountId(null)}>
                <Icon name="x" className="h-3.5 w-3.5" />
                {t("allAccounts")}
              </button>
            )}
          </div>
          <div className="stagger grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {data.accounts.map((a, i) => {
              const on = accountId === a.id;
              return (
                <button
                  key={a.id}
                  type="button"
                  aria-pressed={on}
                  onClick={() => setAccountId(on ? null : a.id)}
                  className={`group card relative overflow-hidden p-4 text-left transition hover:-translate-y-0.5 hover:shadow-lift ${on ? "ring-2 ring-apricot" : ""}`}
                >
                  <span
                    className={`absolute inset-x-0 top-0 h-1 ${a.color ? "" : `bg-gradient-to-r ${TILE_TINTS[i % TILE_TINTS.length]}`}`}
                    style={a.color ? { backgroundColor: a.color } : undefined}
                  />
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-sm font-semibold text-muted">{a.name}</span>
                    <span className="badge bg-surface text-muted">{a.currency}</span>
                  </div>
                  <div className="amount mt-3 font-display text-xl font-bold">
                    <CountUp value={a.balance} />
                  </div>
                </button>
              );
            })}
            <Link
              href={`/${locale}/accounts/new`}
              className="flex min-h-[92px] items-center justify-center gap-2 rounded-2xl border border-dashed border-apricot/40 bg-apricot-soft/50 text-sm font-semibold text-apricot transition hover:bg-apricot-soft"
            >
              <Icon name="plus" className="h-4 w-4" />
              {t("addAccount")}
            </Link>
          </div>
        </section>

        {/* Transactions */}
        <section className="card">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
            <div className="seg">
              {(["recent", "day"] as const).map((m) => (
                <button key={m} type="button" aria-pressed={mode === m} onClick={() => setMode(m)}>
                  {t(m === "recent" ? "recent" : "byDay")}
                </button>
              ))}
            </div>
            <Link href={`/${locale}/transactions`} className="inline-flex items-center gap-1 text-sm font-semibold text-apricot hover:text-apricot-deep">
              {t("seeAll")} · {tn("transactions")}
              <Icon name="arrowRight" className="h-4 w-4" />
            </Link>
          </div>
          {mode === "day" ? (
            <div className="p-5">
              <DayView accountId={accountId} />
            </div>
          ) : data.recent_transactions.length === 0 ? (
            <p className="px-5 py-10 text-center text-sm text-muted">{t("dayEmpty")}</p>
          ) : (
            <ul className="stagger divide-y divide-line">
              {data.recent_transactions.slice(0, 8).map((txn) => {
                const editable = txn.type === "expense" || txn.type === "income";
                return (
                  <Fragment key={txn.id}>
                    <TxnRow txn={txn} onClick={editable ? () => openEdit(txn.id) : undefined} active={editing === txn.id} />
                    {editing === txn.id && (
                      <li className="animate-pop bg-surface/60 px-5 py-2">
                        <TxnEditForm
                          txn={txn}
                          categories={categories ?? []}
                          onClose={() => setEditing(null)}
                          onSaved={() => {
                            setEditing(null);
                            setVersion((v) => v + 1);
                            toast(tc("saved"));
                          }}
                        />
                      </li>
                    )}
                  </Fragment>
                );
              })}
            </ul>
          )}
        </section>
      </div>

      <div className="space-y-6 xl:col-span-4">
        {dueReminders > 0 && (
          <Link
            href={`/${locale}/dues?tab=reminders`}
            className="flex items-center gap-3 rounded-2xl border border-apricot/25 bg-apricot-soft px-5 py-4 text-sm font-semibold text-apricot-deep transition hover:border-apricot/50"
          >
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-apricot text-white">
              <Icon name="clock" className="h-[18px] w-[18px]" />
            </span>
            <span className="flex-1">{t("remindersDue", { count: dueReminders })}</span>
            <Icon name="right" className="h-4 w-4" />
          </Link>
        )}

        {monthData && (
          <section className="card-pad animate-fade-in">
            <div className="card-head">
              <h2 className="card-title">{t("thisMonth")}</h2>
              <span className="badge bg-surface text-muted">{monthData.currency}</span>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="rounded-xl bg-income/[0.07] p-3">
                <p className="text-xs font-semibold text-income">{tc("income")}</p>
                <p className="amount mt-1 font-display text-lg font-bold">
                  <CountUp value={monthData.income_total} />
                </p>
              </div>
              <div className="rounded-xl bg-expense/[0.07] p-3">
                <p className="text-xs font-semibold text-expense">{tc("expense")}</p>
                <p className="amount mt-1 font-display text-lg font-bold">
                  <CountUp value={monthData.expense_total} />
                </p>
              </div>
            </div>
            <div className="mt-3 flex items-center justify-between rounded-xl bg-surface px-3 py-2.5 text-sm">
              <span className="text-muted">{tr("net")}</span>
              <span className={`amount font-display font-bold ${Number(monthData.net) < 0 ? "text-expense" : "text-income"}`}>
                {Number(monthData.net) > 0 ? "+" : ""}
                <CountUp value={monthData.net} /> {monthData.currency}
              </span>
            </div>
            <p className="eyebrow mb-3 mt-5">{t("topSpending")}</p>
            {monthData.breakdown.length === 0 ? (
              <p className="text-sm text-muted">{t("noSpending")}</p>
            ) : (
              <ul className="stagger space-y-3">
                {monthData.breakdown.slice(0, 5).map((b) => (
                  <li key={b.name} className="text-sm">
                    <div className="flex justify-between gap-2">
                      <span className="truncate font-medium">{b.name}</span>
                      <span className="amount whitespace-nowrap text-muted">{money(b.amount, locale)}</span>
                    </div>
                    <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-surface">
                      <div
                        className="h-full origin-left animate-grow-x rounded-full bg-gradient-to-r from-apricot to-[#F2A06E] transition-[width] duration-500"
                        style={{ width: `${Math.min(100, b.percent)}%` }}
                      />
                    </div>
                  </li>
                ))}
              </ul>
            )}
            <Link href={`/${locale}/reports`} className="btn-secondary mt-5 w-full">
              {t("viewReport")}
              <Icon name="arrowRight" className="h-4 w-4" />
            </Link>
          </section>
        )}

        <section className="space-y-3">
          <h2 className="card-title flex items-center gap-2">
            <Icon name="sparkles" className="h-[18px] w-[18px] text-agent" />
            {t("assistant")}
          </h2>
          <AgentStrip onChanged={() => setVersion((v) => v + 1)} />
          <AskBox onChanged={() => setVersion((v) => v + 1)} />
        </section>
      </div>
    </div>
    </div>
  );
}
