"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { api } from "@/lib/api";
import { chip, errorText, input, shortDate } from "@/lib/format";

export type InsightAlerts = "off" | "high" | "medium";

type BudgetRules = {
  summary: string;
  rules: string[];
  budgets: { id: number; category_name: string; spent: string; limit_amount: string; currency: string; progress: number }[];
};

type Profile = { ready: boolean; months_covered: number; computed_at: string | null };

/** Proactive alert level + "how do my budgets work?" (the assistant's settings touchpoint). */
export function AssistantPrefs({ level, onLevel }: { level: InsightAlerts; onLevel: (next: InsightAlerts) => void }) {
  const t = useTranslations("assistant");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [rules, setRules] = useState<BudgetRules | null>(null);
  const [error, setError] = useState("");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [learnMsg, setLearnMsg] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<Profile>("/agent/profile/").then(setProfile).catch(() => setProfile(null));
  }, []);

  /** Re-learn the spending profile or re-read notes and titles into the assistant's memory. */
  async function relearn(kind: "profile" | "memory") {
    setBusy(true);
    setError("");
    setLearnMsg("");
    try {
      if (kind === "profile") {
        setProfile(await api<Profile>("/agent/profile/rebuild/", { method: "POST" }));
        setLearnMsg(tc("done"));
      } else {
        const { indexed } = await api<{ indexed: number }>("/agent/memory/reindex/", { method: "POST" });
        setLearnMsg(t("reindexed", { count: indexed }));
      }
    } catch (e) {
      setError(errorText(e, tc("failed")));
    } finally {
      setBusy(false);
    }
  }

  async function explain() {
    setError("");
    try {
      setRules(await api<BudgetRules>(`/agent/budget-rules/?locale=${locale}`));
    } catch (e) {
      setError(errorText(e, tc("failed")));
    }
  }

  return (
    <div className="space-y-3">
      <label className="block text-sm">
        {t("alerts")}
        <select className={`${input} mt-1`} value={level} onChange={(e) => onLevel(e.target.value as InsightAlerts)}>
          {(["high", "medium", "off"] as const).map((v) => (
            <option key={v} value={v}>
              {t(`levels.${v}`)}
            </option>
          ))}
        </select>
      </label>
      <p className="text-xs text-muted">{t("alertsHint")}</p>
      {profile && (
        <div className="space-y-2 border-t border-line pt-3">
          <p className="text-sm font-semibold">{t("learning")}</p>
          <p className="text-xs text-muted">
            {profile.ready
              ? t("profileReady", { months: profile.months_covered, date: profile.computed_at ? shortDate(profile.computed_at, locale) : "—" })
              : t("profileNotReady")}
          </p>
          <div className="flex flex-wrap gap-2">
            <button type="button" className={chip} disabled={busy} onClick={() => relearn("profile")}>
              {t("rebuild")}
            </button>
            <button type="button" className={chip} disabled={busy} onClick={() => relearn("memory")}>
              {t("reindex")}
            </button>
          </div>
          {learnMsg && <p className="text-xs text-income">{learnMsg}</p>}
        </div>
      )}
      <div className="space-y-2 border-t border-line pt-3">
        <button type="button" className={`${chip} w-full py-2`} onClick={() => (rules ? setRules(null) : explain())}>
          {rules ? t("hideRules") : t("showRules")}
        </button>
        {rules && (
          <div className="space-y-2 rounded-xl bg-surface p-3 text-sm text-agent">
            <p className="font-medium">{rules.summary}</p>
            {rules.budgets.length > 0 && (
              <ul className="space-y-1 text-xs">
                {rules.budgets.map((b) => (
                  <li key={b.id} className="flex justify-between gap-2">
                    <span>{b.category_name}</span>
                    <span className="amount">
                      {b.spent} / {b.limit_amount} {b.currency} ({Math.round(b.progress * 100)}%)
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <ul className="list-disc space-y-1 ps-4 text-xs">
              {rules.rules.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          </div>
        )}
        {error && <p className="text-xs text-expense">{error}</p>}
      </div>
    </div>
  );
}
