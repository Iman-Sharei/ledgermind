"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { useRouter } from "next/navigation";

import { CategoryOption, categoryOptions } from "@/components/TxnEditForm";
import { api } from "@/lib/api";

/** `label` is always built by the server from the payload; `hint` is the model's own wording, never a button. */
export type AgentAction = { type: string; label: string; payload: Record<string, unknown>; side_effect?: boolean; hint?: string };

/** Navigation actions only open the screen where the user acts; they write nothing. */
function actionHref(locale: string, action: AgentAction): string {
  const p = action.payload;
  if (action.type === "open_category_drill") return `/${locale}/reports?year=${p.year ?? ""}&month=${p.month ?? ""}`;
  if (action.type === "suggest_link_cash") return `/${locale}/dues?tab=${p.plan_id ? "installments" : "cheques"}`;
  return `/${locale}`;
}

/**
 * One button per proposed action. Nothing is written until the user picks one: each write is confirmed
 * on its own. "Apply all" only appears when several writes are proposed and they are not alternatives
 * (`exclusive`: "pay" vs "already paid", "raise the limit" vs "move spare limit"; the server refuses those together).
 * A drafted transaction shows its category as a picker: a different pick goes out as an override and the
 * server learns it for the next draft.
 */
export function AgentActions({
  suggestionId,
  actions,
  exclusive = false,
  onDone,
}: {
  suggestionId: number;
  actions: AgentAction[];
  exclusive?: boolean;
  onDone?: () => void;
}) {
  const t = useTranslations("agent");
  const tc = useTranslations("common");
  const locale = useLocale();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [closed, setClosed] = useState(false);
  const [msg, setMsg] = useState("");
  const [applied, setApplied] = useState(false); // confirmed writes can be reversed for a while
  const writes = actions.flatMap((a, i) => (a.side_effect === false ? [] : [i]));
  const drafts = actions.flatMap((a, i) => (a.type === "create_transaction" ? [i] : []));
  const proposed = (i: number) => (actions[i].payload.category_id ? String(actions[i].payload.category_id) : "");
  const [categories, setCategories] = useState<CategoryOption[]>([]);
  const [picked, setPicked] = useState<Record<number, string>>({});

  useEffect(() => {
    if (drafts.length) api<CategoryOption[]>("/ledger/categories/").then(setCategories).catch(() => setCategories([]));
  }, [drafts.length]);

  async function run(path: string, body: object | null, done: string): Promise<boolean> {
    setBusy(true);
    setMsg("");
    try {
      await api(path, { method: "POST", body: body ? JSON.stringify(body) : undefined });
      setClosed(true);
      setMsg(done);
      onDone?.();
      return true;
    } catch (e) {
      setMsg(e instanceof Error ? e.message : t("failed"));
      return false;
    } finally {
      setBusy(false);
    }
  }

  const confirm = async (indexes: number[]) => {
    const changed = indexes.filter((i) => i in picked && picked[i] !== proposed(i));
    const overrides = Object.fromEntries(changed.map((i) => [i, { category_id: picked[i] ? Number(picked[i]) : null }]));
    setApplied(await run(`/agent/suggestions/${suggestionId}/confirm/`, { action_indexes: indexes, overrides }, t("applied")));
  };

  const undo = async () => {
    if (await run(`/agent/suggestions/${suggestionId}/undo/`, null, t("undone"))) setApplied(false);
  };

  if (closed)
    return msg ? (
      <p className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted">
        {msg}
        {applied && (
          <button type="button" disabled={busy} onClick={undo} className="font-semibold text-agent hover:underline disabled:opacity-60">
            {t("undo")}
          </button>
        )}
      </p>
    ) : null;
  return (
    <>
      {categories.length
        ? drafts.map((i) => (
            <select
              key={`category-${i}`}
              className="mt-3 block rounded-lg border border-agent/25 bg-raised px-2 py-1 text-xs"
              value={picked[i] ?? proposed(i)}
              onChange={(e) => setPicked({ ...picked, [i]: e.target.value })}
              disabled={busy}
              aria-label={tc("category")}
            >
              <option value="">{tc("noCategory")}</option>
              {categoryOptions(categories, String(actions[i].payload.type))}
            </select>
          ))
        : null}
      <div className="mt-3 flex flex-wrap gap-2">
        {actions.map((a, i) => (
          <button
            key={`${a.type}-${i}`}
            type="button"
            disabled={busy}
            onClick={() => (a.side_effect === false ? router.push(actionHref(locale, a)) : confirm([i]))}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition disabled:opacity-60 ${
              a.side_effect === false ? "border border-agent/25 bg-raised text-agent hover:bg-agent-soft" : "bg-agent-deep text-white hover:bg-agent-deep/90"
            }`}
          >
            {a.label}
          </button>
        ))}
        {writes.length > 1 && !exclusive ? (
          <button
            type="button"
            disabled={busy}
            onClick={() => confirm(writes)}
            className="rounded-lg bg-agent-deep px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-agent-deep/90 disabled:opacity-60"
          >
            {t("applyAll")}
          </button>
        ) : null}
        <button
          type="button"
          disabled={busy}
          onClick={() => run(`/agent/suggestions/${suggestionId}/feedback/`, { action: "dismiss" }, t("dismissed"))}
          className="rounded-lg px-3 py-1.5 text-xs font-semibold text-muted transition hover:bg-surface hover:text-slate disabled:opacity-60"
        >
          {t("dismiss")}
        </button>
      </div>
      {actions.some((a) => a.hint) ? (
        <ul className="mt-2 space-y-0.5 text-xs text-muted">
          {actions.map((a, i) => (a.hint ? <li key={`hint-${i}`}>{`${a.label}: ${a.hint}`}</li> : null))}
        </ul>
      ) : null}
      {msg ? <p className="mt-2 text-xs text-muted">{msg}</p> : null}
    </>
  );
}
