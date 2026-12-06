"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";

import { AgentAction, AgentActions } from "@/components/AgentActions";
import { Icon } from "@/components/ui/Icon";
import { api } from "@/lib/api";

type StripPayload = {
  enabled: boolean;
  suggestion: string | null;
  suggestion_id?: number | null;
  kind?: string | null;
  profile_ready?: boolean;
  affordability?: string;
  risk_level?: string;
  severity?: string | null;
  actions_count?: number;
  insights_count?: number;
};

type Suggestion = { proposed_actions: AgentAction[]; rationale: string; exclusive?: boolean };

/** Home insight strip: the most important proactive insight (or a cached tip) with its proposed actions. */
export function AgentStrip({ onChanged }: { onChanged?: () => void } = {}) {
  const t = useTranslations("agent");
  const tHome = useTranslations("home");
  const locale = useLocale();
  const [strip, setStrip] = useState<StripPayload | null>(null);
  const [detail, setDetail] = useState<Suggestion | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await api<StripPayload>(`/agent/strip/?locale=${locale}`);
      setStrip(data);
      setDetail(data.enabled && data.suggestion_id ? await api<Suggestion>(`/agent/suggestions/${data.suggestion_id}/`) : null);
    } catch {
      setStrip(null);
      setDetail(null);
    }
  }, [locale]);

  useEffect(() => {
    load();
  }, [load]);

  const text = strip?.enabled && strip.suggestion ? strip.suggestion : tHome("agentSoon");
  const more = strip?.kind === "insight" && strip.insights_count && strip.insights_count > 1 ? strip.insights_count - 1 : 0;
  // An insight's severity is shown as the badge above; tips carry their affordability instead.
  const meta =
    strip?.kind !== "insight" && strip?.enabled && strip.affordability && strip.affordability !== "unknown"
      ? `${strip.affordability}${strip.risk_level ? ` · ${strip.risk_level}` : ""}`
      : "";

  return (
    <div className="relative overflow-hidden rounded-2xl border border-agent/15 bg-gradient-to-br from-agent-soft via-raised to-raised p-5 text-sm text-agent shadow-card">
      <div className="mb-2 flex items-center gap-2">
        <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-agent-deep text-white">
          <Icon name="sparkles" className="h-4 w-4" />
        </span>
        {strip?.kind === "insight" && strip.severity ? (
          <span className={`badge ${strip.severity === "high" ? "bg-expense/10 text-expense" : strip.severity === "medium" ? "bg-apricot/10 text-apricot" : "bg-surface text-muted"}`}>
            {t(`severity.${strip.severity}`)}
          </span>
        ) : null}
      </div>
      <p className="font-medium leading-relaxed text-slate">{text}</p>
      {meta || more ? (
        <p className="mt-1.5 text-xs text-muted">
          {meta}
          {more ? (
            <Link href={`/${locale}/insights`} className="font-semibold text-agent underline-offset-2 hover:underline">
              {meta ? " · " : ""}
              {t("more", { count: more })}
            </Link>
          ) : null}
        </p>
      ) : null}
      {detail?.rationale ? <p className="mt-1.5 whitespace-pre-line text-xs leading-relaxed text-muted">{detail.rationale}</p> : null}
      {strip?.suggestion_id && detail ? (
        <AgentActions
          key={strip.suggestion_id}
          suggestionId={strip.suggestion_id}
          actions={detail.proposed_actions}
          exclusive={detail.exclusive}
          onDone={() => {
            load(); // refresh the strip to the next tip/insight
            onChanged?.(); // and let the host reload balances/lists a confirmed write changed
          }}
        />
      ) : null}
    </div>
  );
}
