"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { AgentAction, AgentActions } from "@/components/AgentActions";
import { CountUp } from "@/components/ui/CountUp";
import { Icon } from "@/components/ui/Icon";
import { Skeleton } from "@/components/ui/Skeleton";
import { toast } from "@/components/ui/Toast";
import { api } from "@/lib/api";
import { CURRENCIES, errorText, input, money } from "@/lib/format";

type Row = {
  id: number;
  category_name: string;
  account_name: string | null;
  limit_amount: string;
  spent: string;
  progress: number;
  currency: string;
  projected_spent: string;
  over_limit: boolean;
  projected_over_limit: boolean;
};
type Category = { id: number; name: string; kind: string; children?: { id: number; name: string }[] };
type Plan = { id: number; summary: string; rationale: string; exclusive?: boolean; proposed_actions: AgentAction[] };

export default function BudgetPage() {
  const t = useTranslations("budget");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [period, setPeriod] = useState(() => new Date().toISOString().slice(0, 7));
  const [rows, setRows] = useState<Row[] | null>(null);
  const [cats, setCats] = useState<{ id: number; label: string }[]>([]);
  const [categoryId, setCategoryId] = useState<number | "">("");
  const [limit, setLimit] = useState("");
  const [currency, setCurrency] = useState("AMD");
  const [error, setError] = useState("");
  const [plan, setPlan] = useState<Plan | null>(null); // the assistant's proposed limits, applied only on confirm
  const [planBusy, setPlanBusy] = useState(false);
  const [year, month] = period.split("-").map(Number);

  useEffect(() => setPlan(null), [period]);

  async function suggest() {
    setPlanBusy(true);
    setError("");
    try {
      setPlan(await api<Plan>("/agent/budget-plan/", { method: "POST", body: JSON.stringify({ year, month, locale }) }));
    } catch (err) {
      setError(errorText(err, tc("failed")));
    } finally {
      setPlanBusy(false);
    }
  }

  const load = useCallback(() => {
    api<Row[]>(`/budget/month/?year=${year}&month=${month}`).then(setRows).catch((e) => setError(errorText(e, tc("failed"))));
  }, [year, month, tc]);

  useEffect(load, [load]);

  useEffect(() => {
    api<Category[]>("/ledger/categories/")
      .then((c) => {
        // Budgets can sit on a subcategory too (e.g. Café under Food & Dining).
        const flat = c
          .filter((x) => x.kind === "expense")
          .flatMap((x) => [{ id: x.id, label: x.name }, ...(x.children ?? []).map((ch) => ({ id: ch.id, label: `  — ${ch.name}` }))]);
        setCats(flat);
        if (flat[0]) setCategoryId(flat[0].id);
      })
      .catch(() => undefined);
  }, []);

  async function run(fn: () => Promise<unknown>) {
    setError("");
    try {
      await fn();
      load();
    } catch (err) {
      setError(errorText(err, tc("failed")));
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    run(async () => {
      await api("/budget/month/", {
        method: "POST",
        body: JSON.stringify({ category_id: categoryId, year, month, limit_amount: limit, currency }),
      });
      setLimit("");
      toast(tc("saved"));
    });
  }

  return (
    <div className="space-y-6">
      <div className="page-head">
        <div>
          <h2 className="page-title">{t("title")}</h2>
          <p className="page-sub">{t("empty")}</p>
        </div>
        <input type="month" className={`${input} w-48`} value={period} onChange={(e) => setPeriod(e.target.value)} aria-label={t("title")} />
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[360px_minmax(0,1fr)]">
        <div className="space-y-4 lg:sticky lg:top-24">
        <form onSubmit={onSubmit} className="card-pad space-y-4">
          <h3 className="card-title flex items-center gap-2">
            <Icon name="target" className="h-[18px] w-[18px] text-apricot" />
            {t("set")}
          </h3>
          <label className="block">
            <span className="label">{tc("category")}</span>
            <select className={input} value={categoryId} onChange={(e) => setCategoryId(Number(e.target.value))}>
              {cats.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>
          <div className="grid grid-cols-[minmax(0,1fr)_96px] gap-2">
            <label className="block">
              <span className="label">{t("limit")}</span>
              <input className={input} placeholder="0" inputMode="decimal" value={limit} onChange={(e) => setLimit(e.target.value)} required />
            </label>
            <label className="block">
              <span className="label">{tc("currency")}</span>
              <select className={input} value={currency} onChange={(e) => setCurrency(e.target.value)}>
                {CURRENCIES.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </label>
          </div>
          <button type="submit" className="btn-primary w-full">
            {t("set")}
          </button>
          {error && <p className="text-sm text-expense">{error}</p>}
        </form>
        <div className="rounded-2xl border border-agent/15 bg-gradient-to-br from-agent-soft to-raised p-5 text-sm text-agent shadow-card">
          <p className="flex items-center gap-2 font-semibold text-slate">
            <Icon name="sparkles" className="h-4 w-4 text-agent" />
            {t("suggest")}
          </p>
          <p className="mt-1 text-xs text-muted">{t("suggestHint")}</p>
          {plan ? (
            <div className="animate-pop">
              <p className="mt-3 font-medium leading-relaxed text-slate">{plan.summary}</p>
              {plan.rationale ? <p className="mt-1 whitespace-pre-line text-xs leading-relaxed text-muted">{plan.rationale}</p> : null}
              {plan.proposed_actions.length > 0 && (
                <AgentActions suggestionId={plan.id} actions={plan.proposed_actions} exclusive={plan.exclusive} onDone={load} />
              )}
            </div>
          ) : (
            <button type="button" className="btn mt-3 bg-agent-deep text-white hover:bg-agent-deep/90" disabled={planBusy} onClick={suggest}>
              <Icon name="sparkles" className="h-4 w-4" />
              {t("suggest")}
            </button>
          )}
        </div>
        </div>

        {rows === null ? (
          <div className="grid gap-4 md:grid-cols-2" role="status" aria-busy>
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-36 rounded-2xl" />
            ))}
          </div>
        ) : rows.length === 0 ? (
          <div className="empty flex flex-col items-center gap-3 py-16">
            <Icon name="target" className="h-8 w-8 text-muted/50" />
            {t("empty")}
          </div>
        ) : (
          <ul className="stagger grid gap-4 md:grid-cols-2">
            {rows.map((r) => {
              const pct = Math.round(r.progress * 100);
              const left = Number(r.limit_amount) - Number(r.spent);
              const ring = r.over_limit ? "#C45C3E" : r.projected_over_limit ? "#C9A227" : "#E36A2E";
              return (
                <li key={r.id} className="card group p-5">
                  <div className="flex items-start gap-4">
                    <div className="relative h-16 w-16 shrink-0">
                      <svg viewBox="0 0 36 36" className="h-16 w-16 -rotate-90">
                        <circle cx="18" cy="18" r="15.5" fill="none" className="stroke-line" strokeWidth="3.5" />
                        <circle
                          cx="18"
                          cy="18"
                          r="15.5"
                          fill="none"
                          stroke={ring}
                          strokeWidth="3.5"
                          strokeLinecap="round"
                          className="animate-ring-fill transition-[stroke-dasharray] duration-700"
                          strokeDasharray={`${Math.min(100, pct) * 0.974} 100`}
                        />
                      </svg>
                      <span className="amount absolute inset-0 flex items-center justify-center text-xs font-bold">{pct}%</span>
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="truncate font-semibold">{r.category_name}</div>
                          {r.account_name ? <div className="truncate text-xs text-muted">{r.account_name}</div> : null}
                        </div>
                        <button
                          type="button"
                          className="icon-btn -mr-2 -mt-1 h-8 w-8 opacity-0 transition hover:text-expense group-hover:opacity-100"
                          title={tc("delete")}
                          aria-label={tc("delete")}
                          onClick={() => window.confirm(tc("confirmDelete")) && run(() => api(`/budget/${r.id}/`, { method: "DELETE" }))}
                        >
                          <Icon name="trash" className="h-4 w-4" />
                        </button>
                      </div>
                      <p className="amount mt-2 text-sm">
                        <span className="font-display text-lg font-bold">
                          <CountUp value={r.spent} />
                        </span>
                        <span className="text-muted">
                          {" "}
                          / {money(r.limit_amount, locale)} {r.currency}
                        </span>
                      </p>
                      <p className={`mt-1 text-xs font-semibold ${left < 0 ? "text-expense" : "text-income"}`}>
                        {left < 0
                          ? t("over", { amount: money(-left, locale), currency: r.currency })
                          : t("left", { amount: money(left, locale), currency: r.currency })}
                      </p>
                    </div>
                  </div>
                  {r.projected_over_limit && !r.over_limit ? (
                    <p className="mt-4 rounded-lg bg-gold/10 px-3 py-2 text-xs font-medium text-gold-ink">
                      {t("onPace", { amount: money(r.projected_spent, locale), currency: r.currency })}
                    </p>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}
