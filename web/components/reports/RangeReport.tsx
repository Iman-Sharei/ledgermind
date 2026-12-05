"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { isoDay } from "@/components/DayView";
import { Bars, Breakdown, Kpis, ReportSkeleton } from "@/components/reports/ReportParts";
import { api } from "@/lib/api";
import { errorText, input, money } from "@/lib/format";

type Range = {
  date_from: string;
  date_to: string;
  days: number;
  currency: string;
  total: string;
  income_total: string;
  expense_total: string;
  net: string;
  previous_period: { date_from: string; date_to: string; total: string };
  diff_vs_prev: string;
  transaction_count: number;
  daily: { date: string; total: string }[];
  daily_average: string;
  breakdown: { category_id: number | null; name: string; amount: string; percent: number }[];
  totals_by_currency: Record<string, unknown>;
};

/** Any period up to 366 days (Poolaki's report filter), compared with the equal period right before it. */
export function RangeReport({ kind, accountId }: { kind: "expense" | "income"; accountId: number | null }) {
  const t = useTranslations("reports");
  const tc = useTranslations("common");
  const locale = useLocale();
  const now = new Date();
  const [from, setFrom] = useState(() => isoDay(new Date(now.getFullYear(), now.getMonth(), 1)));
  const [to, setTo] = useState(() => isoDay(now));
  const [currency, setCurrency] = useState("");
  const [report, setReport] = useState<Range | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!from || !to) return;
    const q = new URLSearchParams({ date_from: from, date_to: to, kind });
    if (accountId) q.set("account_id", String(accountId));
    else if (currency) q.set("currency", currency);
    setError("");
    api<Range>(`/reports/range/?${q}`)
      .then(setReport)
      .catch((e) => {
        setReport(null);
        setError(errorText(e, tc("failed")));
      });
  }, [from, to, kind, accountId, currency, tc]);

  const fmt = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(locale, { day: "numeric", month: "short" });
  const currencies = report ? Object.keys(report.totals_by_currency) : [];
  const diff = Number(report?.diff_vs_prev ?? 0);

  const fill = kind === "expense" ? "bg-gradient-to-t from-expense/80 to-expense/50" : "bg-gradient-to-t from-income/80 to-income/50";
  const step = Math.max(1, Math.ceil((report?.daily.length ?? 0) / 12));

  return (
    <div className="space-y-6">
      <div className="card flex flex-wrap items-end gap-4 p-4">
        <label className="block w-48">
          <span className="label">{t("from")}</span>
          <input type="date" className={input} value={from} max={to} onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label className="block w-48">
          <span className="label">{t("to")}</span>
          <input type="date" className={input} value={to} min={from} onChange={(e) => setTo(e.target.value)} />
        </label>
        {!accountId && currencies.length > 1 && report && (
          <div className="seg">
            {currencies.map((c) => (
              <button key={c} type="button" aria-pressed={report.currency === c} onClick={() => setCurrency(c)}>
                {c}
              </button>
            ))}
          </div>
        )}
        {report && (
          <p className="ml-auto pb-2 text-sm text-muted">
            {fmt(report.date_from)} – {fmt(report.date_to)} · {t("txnCount", { count: report.transaction_count })}
          </p>
        )}
      </div>
      {error && <p className="notice-error">{error}</p>}
      {!report && !error && <ReportSkeleton />}
      {report && (
        <>
          <Kpis
            items={[
              {
                label: t("net"),
                value: `${Number(report.net) > 0 ? "+" : ""}${money(report.net, locale)}`,
                unit: report.currency,
                tone: Number(report.net) < 0 ? "text-expense" : "text-income",
              },
              { label: tc("income"), amount: report.income_total, unit: report.currency, tone: "text-income" },
              { label: tc("expense"), amount: report.expense_total, unit: report.currency, tone: "text-expense" },
              {
                label: t("dailyAverageLabel"),
                amount: report.daily_average,
                unit: report.currency,
                sub: (
                  <span className={diff > 0 === (kind === "expense") && diff !== 0 ? "font-semibold text-expense" : "font-semibold text-income"}>
                    {t("vsPrevPeriod", { change: `${diff >= 0 ? "+" : ""}${money(report.diff_vs_prev, locale)}`, days: report.days })}
                  </span>
                ),
              },
            ]}
          />
          <div className="grid gap-6 xl:grid-cols-12">
            <section className="card-pad xl:col-span-8">
              <div className="card-head">
                <h3 className="card-title">{t("trend")}</h3>
                <p className="amount text-xs text-muted">
                  {tc(kind)}: {money(report.total, locale)} {report.currency}
                </p>
              </div>
              <Bars
                tone={fill}
                points={report.daily.map((d, i) => ({
                  key: d.date,
                  label: i % step === 0 ? fmt(d.date) : undefined,
                  value: Number(d.total),
                  title: `${fmt(d.date)} · ${money(d.total, locale)}`,
                }))}
              />
            </section>
            <section className="card-pad xl:col-span-4">
              <div className="card-head">
                <h3 className="card-title">{t("breakdown")}</h3>
              </div>
              <Breakdown slices={report.breakdown} total={report.total} currency={report.currency} emptyText={t("empty")} />
            </section>
          </div>
        </>
      )}
    </div>
  );
}
