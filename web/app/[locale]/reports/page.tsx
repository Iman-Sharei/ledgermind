"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { AskBox } from "@/components/AskBox";
import { RangeReport } from "@/components/reports/RangeReport";
import { Bars, Breakdown, Kpis, ReportSkeleton } from "@/components/reports/ReportParts";
import { Icon } from "@/components/ui/Icon";
import { api, downloadFile } from "@/lib/api";
import { errorText, input, money } from "@/lib/format";

type Report = {
  currency: string;
  totals_by_currency: Record<string, { income: string; expense: string; net: string; count: number }>;
  total: string;
  net: string;
  income_total: string;
  expense_total: string;
  transaction_count: number;
  breakdown: { category_id: number | null; name: string; amount: string; percent: number }[];
  compare_months: { month: number; year: number; total: string }[];
  daily: { day: number; total: string }[];
  diff_vs_prev: string;
  daily_average: string;
};
type Drill = {
  category_id: number;
  name: string;
  currency: string;
  total: string;
  transactions: { id: number; amount: string; title: string; occurred_on: string }[];
  by_day: { date: string; total: string; count: number }[];
  compare_months: { month: number; year: number; total: string }[];
};
type Account = { id: number; name: string; currency: string };

export default function ReportsPage() {
  const t = useTranslations("reports");
  const tc = useTranslations("common");
  const locale = useLocale();
  const now = new Date();
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [kind, setKind] = useState<"expense" | "income">("expense");
  const [currency, setCurrency] = useState("");
  const [report, setReport] = useState<Report | null>(null);
  const [drill, setDrill] = useState<Drill | null>(null);
  const [chart, setChart] = useState<"daily" | "compare">("daily");
  const [period, setPeriod] = useState<"month" | "range">("month");
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [accountId, setAccountId] = useState<number | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0); // bumped after an assistant write so the report reloads

  useEffect(() => {
    // Agent "open details" links here with ?year=&month=.
    const q = new URLSearchParams(window.location.search);
    const y = Number(q.get("year"));
    const m = Number(q.get("month"));
    if (y >= 2000 && y <= 2100) setYear(y);
    if (m >= 1 && m <= 12) setMonth(m);
    api<Account[]>("/ledger/accounts/").then(setAccounts).catch(() => undefined);
  }, []);

  // One account → its own currency (the API picks it); all accounts → the chosen currency.
  const query = `year=${year}&month=${month}${accountId ? `&account_id=${accountId}` : currency ? `&currency=${currency}` : ""}`;

  useEffect(() => {
    setError("");
    setDrill(null);
    api<Report>(`/reports/month/?${query}&kind=${kind}`)
      .then(setReport)
      .catch((e) => setError(errorText(e, tc("failed"))));
  }, [kind, query, tc, version]);

  const currencies = report ? Object.keys(report.totals_by_currency) : [];
  const monthName = (m: number) => new Date(2000, m - 1, 1).toLocaleString(locale, { month: "long" });

  async function exportFmt(fmt: "pdf" | "xlsx") {
    setBusy(fmt);
    try {
      await downloadFile(`/reports/export/${fmt}/?${query}`, `ledgermind-statement-${year}-${String(month).padStart(2, "0")}.${fmt}`);
    } catch (e) {
      setError(errorText(e, tc("failed")));
    } finally {
      setBusy("");
    }
  }

  async function openDrill(categoryId: number | null) {
    if (categoryId === null) return;
    try {
      setDrill(await api<Drill>(`/reports/categories/${categoryId}/?${query}`));
    } catch (e) {
      setError(errorText(e, tc("failed")));
    }
  }

  const fill = kind === "expense" ? "bg-gradient-to-t from-expense/80 to-expense/50" : "bg-gradient-to-t from-income/80 to-income/50";
  const diff = Number(report?.diff_vs_prev ?? 0);
  const daysInMonth = report?.daily.length ?? 0;

  return (
    <div className="space-y-6">
      <div className="page-head">
        <div>
          <h2 className="page-title">{t("title")}</h2>
          {period === "month" && <p className="page-sub">{t(accountId ? "statementHintAccount" : "statementHint")}</p>}
        </div>
        {period === "month" && (
          <div className="flex gap-2">
            {(["pdf", "xlsx"] as const).map((fmt) => (
              <button key={fmt} type="button" disabled={!!busy} onClick={() => exportFmt(fmt)} className={fmt === "pdf" ? "btn-dark" : "btn-secondary"}>
                <Icon name="download" className="h-4 w-4" />
                {busy === fmt ? "…" : tc(fmt === "pdf" ? "exportPdf" : "exportExcel")}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="card flex flex-wrap items-center gap-3 p-4">
        <div className="seg">
          {(["month", "range"] as const).map((p) => (
            <button key={p} type="button" aria-pressed={period === p} onClick={() => setPeriod(p)}>
              {t(p === "month" ? "periodMonth" : "periodRange")}
            </button>
          ))}
        </div>
        {period === "month" && (
          <div className="flex gap-2">
            <select className={`${input} w-40`} value={month} onChange={(e) => setMonth(Number(e.target.value))}>
              {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => (
                <option key={m} value={m}>
                  {monthName(m)}
                </option>
              ))}
            </select>
            <select className={`${input} w-28`} value={year} onChange={(e) => setYear(Number(e.target.value))}>
              {[year - 1, year, year + 1].map((y) => (
                <option key={y} value={y}>
                  {y}
                </option>
              ))}
            </select>
          </div>
        )}
        <select className={`${input} w-56`} value={accountId ?? ""} onChange={(e) => setAccountId(e.target.value ? Number(e.target.value) : null)} aria-label={tc("account")}>
          <option value="">{t("allAccounts")}</option>
          {accounts.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name} ({a.currency})
            </option>
          ))}
        </select>
        {period === "month" && !accountId && currencies.length > 1 && report && (
          <div className="seg">
            {currencies.map((c) => (
              <button key={c} type="button" aria-pressed={report.currency === c} onClick={() => setCurrency(c)}>
                {c}
              </button>
            ))}
          </div>
        )}
        <div className="seg ml-auto">
          {(["expense", "income"] as const).map((k) => (
            <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(k)}>
              {tc(k)}
            </button>
          ))}
        </div>
      </div>

      {error && <p className="notice-error">{error}</p>}

      {period === "range" && <RangeReport kind={kind} accountId={accountId} />}
      {period === "month" && !report && !error && <ReportSkeleton />}

      {period === "month" && report && !drill && (
        <>
          <Kpis
            items={[
              {
                label: t("net"),
                value: `${Number(report.net) > 0 ? "+" : ""}${money(report.net, locale)}`,
                unit: report.currency,
                tone: Number(report.net) < 0 ? "text-expense" : "text-income",
                sub: t("txnCount", { count: report.transaction_count }),
              },
              { label: tc("income"), amount: report.income_total, unit: report.currency, tone: "text-income" },
              { label: tc("expense"), amount: report.expense_total, unit: report.currency, tone: "text-expense" },
              {
                label: t("dailyAverageLabel"),
                amount: report.daily_average,
                unit: report.currency,
                sub: (
                  <span className={diff > 0 === (kind === "expense") && diff !== 0 ? "font-semibold text-expense" : "font-semibold text-income"}>
                    {t("vsPrevMonth", { change: `${diff >= 0 ? "+" : ""}${money(report.diff_vs_prev, locale)}` })}
                  </span>
                ),
              },
            ]}
          />
          <div className="grid gap-6 xl:grid-cols-12">
            <section className="card-pad xl:col-span-8">
              <div className="card-head">
                <div>
                  <h3 className="card-title">{t("trend")}</h3>
                  <p className="amount text-xs text-muted">
                    {tc(kind)}: {money(report.total, locale)} {report.currency}
                  </p>
                </div>
                <div className="seg">
                  {(["daily", "compare"] as const).map((mode) => (
                    <button key={mode} type="button" aria-pressed={chart === mode} onClick={() => setChart(mode)}>
                      {t(mode)}
                    </button>
                  ))}
                </div>
              </div>
              {chart === "daily" ? (
                <Bars
                  tone={fill}
                  points={(report.daily ?? []).map((d) => ({
                    key: String(d.day),
                    label: d.day === 1 || d.day === daysInMonth || (d.day % 5 === 0 && daysInMonth - d.day >= 3) ? String(d.day) : undefined,
                    value: Number(d.total),
                    title: `${d.day} ${monthName(month).slice(0, 3)} · ${money(d.total, locale)}`,
                  }))}
                />
              ) : (
                <Bars
                  showValues
                  tone="bg-gradient-to-t from-apricot to-[#F2A06E]"
                  points={(report.compare_months ?? []).map((c) => ({
                    key: `${c.year}-${c.month}`,
                    label: `${monthName(c.month).slice(0, 3)} ${String(c.year).slice(2)}`,
                    value: Number(c.total),
                    title: money(c.total, locale),
                  }))}
                />
              )}
            </section>
            <section className="card-pad xl:col-span-4">
              <div className="card-head">
                <h3 className="card-title">{t("breakdown")}</h3>
              </div>
              <Breakdown slices={report.breakdown} total={report.total} currency={report.currency} onPick={openDrill} emptyText={t("empty")} />
            </section>
          </div>
        </>
      )}

      {period === "month" && drill && (
        <section className="card-pad">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <button type="button" className="btn-chip" onClick={() => setDrill(null)}>
                <Icon name="left" className="h-3.5 w-3.5" />
                {t("back")}
              </button>
              <h3 className="mt-4 font-display text-xl font-bold">{t("details", { name: drill.name })}</h3>
              <p className="amount mt-1 font-display text-3xl font-bold">
                {money(drill.total, locale)} <span className="text-base font-semibold text-muted">{drill.currency}</span>
              </p>
            </div>
            <div className="w-full max-w-sm">
              <p className="eyebrow mb-2">{t("lastMonths")}</p>
              <Bars
                showValues
                height="h-32"
                tone="bg-gradient-to-t from-apricot to-[#F2A06E]"
                points={drill.compare_months.map((c) => ({
                  key: `${c.year}-${c.month}`,
                  label: monthName(c.month).slice(0, 3),
                  value: Number(c.total),
                  title: money(c.total, locale),
                }))}
              />
            </div>
          </div>
          <div className="mt-6 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {drill.by_day.map((g) => (
              <div key={g.date} className="rounded-xl border border-line p-4 text-sm">
                <div className="mb-2 flex justify-between border-b border-line pb-2 text-xs font-semibold text-muted">
                  <span>{new Date(`${g.date}T00:00:00`).toLocaleDateString(locale, { weekday: "short", day: "numeric", month: "short" })}</span>
                  <span className="amount">{money(g.total, locale)}</span>
                </div>
                <ul className="space-y-1.5">
                  {drill.transactions
                    .filter((txn) => txn.occurred_on === g.date)
                    .map((txn) => (
                      <li key={txn.id} className="flex justify-between gap-2">
                        <span className="truncate">{txn.title || "—"}</span>
                        <span className="amount font-semibold">{money(txn.amount, locale)}</span>
                      </li>
                    ))}
                </ul>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* "Ask LedgerMind" about the month on screen: summary, anomalies, follow-ups */}
      <section className="space-y-3">
        <h3 className="card-title flex items-center gap-2">
          <Icon name="sparkles" className="h-[18px] w-[18px] text-agent" />
          {t("ask")}
        </h3>
        <AskBox context={{ year, month, currency: report?.currency }} onChanged={() => setVersion((v) => v + 1)} />
      </section>
    </div>
  );
}
