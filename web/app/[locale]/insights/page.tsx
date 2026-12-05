"use client";

import { useCallback, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { AgentAction, AgentActions } from "@/components/AgentActions";
import { Icon } from "@/components/ui/Icon";
import { RowsSkeleton, Skeleton } from "@/components/ui/Skeleton";
import { toast } from "@/components/ui/Toast";
import { api } from "@/lib/api";
import { errorText, money, shortDate } from "@/lib/format";

type Why = { rule: string; facts: Record<string, unknown>; learned: { accepts: number; dismisses: number; standing: string }; note: string };
type Insight = {
  id: number;
  summary: string;
  rationale: string;
  severity?: string;
  insight_kind?: string;
  exclusive?: boolean;
  why?: Why;
  proposed_actions: AgentAction[];
};
type Past = { id: number; kind: string; summary: string; status: string; created_at: string | null };
type Page = { next: string | null; results: Past[] };

const TONE: Record<string, string> = { high: "bg-expense/10 text-expense", medium: "bg-apricot/10 text-apricot", low: "bg-agent-soft text-agent" };
const STATUS_TONE: Record<string, string> = {
  confirmed: "bg-income/10 text-income",
  accepted: "bg-income/10 text-income",
  undone: "bg-gold/15 text-gold-ink",
  dismissed: "bg-surface text-muted",
  expired: "bg-surface text-muted",
  pending: "bg-agent-soft text-agent",
};
const KNOWN = { kinds: ["advice", "insight", "capture", "budget_plan"], statuses: Object.keys(STATUS_TONE) };

/** Live insights (the home strip only shows the top one) and the history of everything the assistant proposed. */
export default function InsightsPage() {
  const t = useTranslations("insights");
  const ta = useTranslations("agent");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [tab, setTab] = useState<"now" | "history">("now");
  const [items, setItems] = useState<Insight[] | null>(null);
  const [past, setPast] = useState<Past[] | null>(null);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [why, setWhy] = useState<number | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Insight[]>(`/agent/insights/?locale=${locale}`)
      .then(setItems)
      .catch((e) => setError(errorText(e, tc("failed"))));
  }, [locale, tc]);

  const loadPast = useCallback(
    (next = 1) => {
      api<Page>(`/agent/suggestions/?page=${next}`)
        .then((data) => {
          setPast((prev) => (next === 1 || !prev ? data.results : [...prev, ...data.results]));
          setHasMore(Boolean(data.next));
          setPage(next);
        })
        .catch((e) => setError(errorText(e, tc("failed"))));
    },
    [tc],
  );

  useEffect(load, [load]);
  useEffect(() => {
    if (tab === "history") loadPast(1);
  }, [tab, loadPast]);

  async function undo(id: number) {
    setError("");
    try {
      await api(`/agent/suggestions/${id}/undo/`, { method: "POST" });
      toast(ta("undone"));
      loadPast(1);
    } catch (e) {
      setError(errorText(e, tc("failed")));
    }
  }

  const fact = (key: string, v: unknown) => {
    const numeric = typeof v === "number" || (typeof v === "string" && /^-?\d+(\.\d+)?$/.test(v));
    if (!numeric) return String(v);
    return key === "progress" ? `${Math.round(Number(v) * 100)}%` : money(v as string, locale);
  };

  return (
    <div className="space-y-6">
      <div className="page-head">
        <div>
          <h2 className="page-title">{t("title")}</h2>
          <p className="page-sub">{t("hint")}</p>
        </div>
        <div className="seg">
          {(["now", "history"] as const).map((k) => (
            <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}>
              {t(k)}
            </button>
          ))}
        </div>
      </div>
      {error && <p className="notice-error">{error}</p>}

      {tab === "now" && items === null && !error && (
        <div className="grid gap-4 lg:grid-cols-2" role="status" aria-busy>
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-40 rounded-2xl" />
          ))}
        </div>
      )}
      {tab === "now" && items?.length === 0 && (
        <div className="empty flex flex-col items-center gap-3 py-16">
          <Icon name="sparkles" className="h-8 w-8 text-agent/40" />
          {t("empty")}
        </div>
      )}
      {tab === "now" && (
        <ul className="stagger grid gap-4 lg:grid-cols-2">
          {items?.map((item) => (
            <li key={item.id} className="card flex gap-4 p-5 text-sm">
              <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${TONE[item.severity ?? "low"] ?? TONE.low}`}>
                <Icon name="sparkles" className="h-5 w-5" />
              </span>
              <div className="min-w-0 flex-1 text-agent">
                <div className="mb-2 flex items-center justify-between gap-2">
                  {item.severity ? (
                    <span className={`badge ${TONE[item.severity] ?? TONE.low}`}>{ta(`severity.${item.severity}` as "severity.low")}</span>
                  ) : (
                    <span />
                  )}
                  {item.why ? (
                    <button
                      type="button"
                      className="text-xs font-semibold text-muted hover:text-agent"
                      aria-expanded={why === item.id}
                      onClick={() => setWhy(why === item.id ? null : item.id)}
                    >
                      {ta("why")}
                    </button>
                  ) : null}
                </div>
                <p className="font-medium leading-relaxed text-slate">{item.summary}</p>
                {item.rationale ? <p className="mt-1.5 whitespace-pre-line text-xs leading-relaxed text-muted">{item.rationale}</p> : null}
                {why === item.id && item.why ? (
                  <div className="mt-3 animate-pop space-y-2 rounded-xl bg-surface p-3 text-xs text-muted">
                    <p className="text-slate">{item.why.rule}</p>
                    {Object.keys(item.why.facts ?? {}).length > 0 && (
                      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
                        {Object.entries(item.why.facts).map(([k, v]) => (
                          <div key={k} className="contents">
                            <dt className="capitalize">{k.replace(/_/g, " ")}</dt>
                            <dd className="amount text-right font-semibold text-slate">{fact(k, v)}</dd>
                          </div>
                        ))}
                      </dl>
                    )}
                    {item.why.learned.accepts + item.why.learned.dismisses > 0 && (
                      <p>{ta("learned", { accepts: item.why.learned.accepts, dismisses: item.why.learned.dismisses })}</p>
                    )}
                    {item.why.note ? <p>{item.why.note}</p> : null}
                  </div>
                ) : null}
                {item.proposed_actions.length > 0 && (
                  <AgentActions suggestionId={item.id} actions={item.proposed_actions} exclusive={item.exclusive} onDone={load} />
                )}
              </div>
            </li>
          ))}
        </ul>
      )}

      {tab === "history" && past === null && !error && (
        <div className="card overflow-hidden">
          <RowsSkeleton />
        </div>
      )}
      {tab === "history" && past?.length === 0 && <div className="empty py-16 text-center">{t("historyEmpty")}</div>}
      {tab === "history" && past && past.length > 0 && (
        <div className="card overflow-hidden">
          <ul className="stagger divide-y divide-line text-sm">
            {past.map((s) => (
              <li key={s.id} className="flex items-start gap-4 px-5 py-3.5">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-agent-soft text-agent">
                  <Icon name="sparkles" className="h-[18px] w-[18px]" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="leading-relaxed">{s.summary || "—"}</p>
                  <p className="mt-0.5 text-xs text-muted">
                    {[KNOWN.kinds.includes(s.kind) ? ta(`kinds.${s.kind}` as "kinds.advice") : s.kind, s.created_at ? shortDate(s.created_at, locale) : ""]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <span className={`badge ${STATUS_TONE[s.status] ?? STATUS_TONE.expired}`}>
                    {KNOWN.statuses.includes(s.status) ? ta(`statuses.${s.status}` as "statuses.pending") : s.status}
                  </span>
                  {s.status === "confirmed" && (
                    <button type="button" className="btn-chip" onClick={() => undo(s.id)}>
                      {ta("undo")}
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
          {hasMore && (
            <div className="flex justify-center border-t border-line p-3">
              <button type="button" className="btn-secondary" onClick={() => loadPast(page + 1)}>
                {tc("more")}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
