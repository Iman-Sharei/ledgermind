"use client";

import { FormEvent, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { AgentAction, AgentActions } from "@/components/AgentActions";
import { api } from "@/lib/api";

type Answer = {
  id: number;
  route?: string;
  summary: string;
  rationale: string;
  thread_id: string;
  proposed_actions: AgentAction[];
};

/**
 * "Ask LedgerMind": one box for everything — record what you describe ("coffee 1500 AMD yesterday"),
 * ask about your money ("how was this month?"), check affordability or plan budgets. Every change it
 * proposes waits for your confirm.
 */
export function AskBox({ context, onChanged }: { context?: { year?: number; month?: number; currency?: string }; onChanged?: () => void }) {
  const t = useTranslations("agent");
  const locale = useLocale();
  const [message, setMessage] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const text = message.trim();
    if (!text) return;
    setBusy(true);
    setError("");
    try {
      // Only send real values: the API rejects an empty thread id / currency.
      const screen = Object.fromEntries(Object.entries(context ?? {}).filter(([, v]) => v));
      const body = { message: text, locale, thread_id: answer?.thread_id || undefined, ...screen };
      setAnswer(await api<Answer>("/agent/ask/", { method: "POST", body: JSON.stringify(body) }));
      setMessage("");
    } catch (err) {
      setError(err instanceof Error ? err.message : t("failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card p-4 text-sm">
      <form onSubmit={onSubmit} className="flex gap-2">
        <input
          className="field flex-1"
          placeholder={t("askPlaceholder")}
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          maxLength={4000}
        />
        <button
          type="submit"
          disabled={busy || !message.trim()}
          className="btn bg-agent-deep text-white hover:bg-agent-deep/90"
        >
          {busy ? "…" : t("ask")}
        </button>
      </form>
      {error && <p className="mt-3 text-xs text-expense">{error}</p>}
      {answer && (
        <div className="mt-3 rounded-xl bg-agent-soft/70 p-4 text-agent">
          <p className="font-medium leading-relaxed text-slate">{answer.summary}</p>
          {answer.rationale ? <p className="mt-1.5 whitespace-pre-line text-xs leading-relaxed text-muted">{answer.rationale}</p> : null}
          {answer.proposed_actions.length > 0 && (
            <AgentActions key={answer.id} suggestionId={answer.id} actions={answer.proposed_actions} onDone={onChanged} />
          )}
        </div>
      )}
    </div>
  );
}
