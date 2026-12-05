"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { AgentAction, AgentActions } from "@/components/AgentActions";
import { Icon } from "@/components/ui/Icon";
import { Swatches } from "@/components/ui/Swatches";
import { toast } from "@/components/ui/Toast";
import { api } from "@/lib/api";
import { chip, errorText, input } from "@/lib/format";

type Child = { id: number; name: string; color?: string };
type Category = Child & { kind: string; parent: number | null; children: Child[] };
type Suggestion = { id: number; summary: string; insight_kind?: string; proposed_actions: AgentAction[] };

export default function CategoriesPage() {
  const t = useTranslations("categories");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [cats, setCats] = useState<Category[]>([]);
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<"expense" | "income">("expense");
  const [parentId, setParentId] = useState("");
  const [color, setColor] = useState("");
  const [renaming, setRenaming] = useState<{ id: number; name: string; color: string } | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Category[]>("/ledger/categories/").then(setCats).catch((e) => setError(errorText(e, tc("failed"))));
    // The agent's "file this merchant under a subcategory" proposals (none when the agent is off).
    api<Suggestion[]>(`/agent/insights/?locale=${locale}`)
      .then((items) => setSuggestions(items.filter((item) => item.insight_kind === "merchant_subcategory")))
      .catch(() => setSuggestions([]));
  }, [locale, tc]);

  useEffect(load, [load]);

  async function run(fn: () => Promise<unknown>) {
    setError("");
    try {
      await fn();
      toast(tc("saved"));
      load();
    } catch (e) {
      setError(errorText(e, tc("failed")));
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    run(async () => {
      await api("/ledger/categories/", {
        method: "POST",
        body: JSON.stringify({ name, kind, parent_id: parentId ? Number(parentId) : null, color }),
      });
      setName("");
      setColor("");
    });
  }

  const rename = (id: number, value: string, tint: string) =>
    run(async () => {
      await api(`/ledger/categories/${id}/`, { method: "PATCH", body: JSON.stringify({ name: value, color: tint }) });
      setRenaming(null);
    });

  const remove = (id: number) => {
    if (window.confirm(tc("confirmDelete"))) run(() => api(`/ledger/categories/${id}/`, { method: "DELETE" }));
  };

  const row = (c: Child, nested: boolean) => (
    <div
      key={c.id}
      className={`group flex items-center justify-between gap-2 rounded-xl px-3 py-2 transition hover:bg-surface ${nested ? "ms-6 text-muted" : "font-semibold"}`}
    >
      {renaming?.id === c.id ? (
        <form
          className="flex-1 animate-pop space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            rename(c.id, renaming.name, renaming.color);
          }}
        >
          <div className="flex gap-2">
            <input className={input} value={renaming.name} onChange={(e) => setRenaming({ ...renaming, name: e.target.value })} autoFocus />
            <button type="submit" className={chip}>
              {tc("save")}
            </button>
            <button type="button" className={chip} onClick={() => setRenaming(null)}>
              {tc("cancel")}
            </button>
          </div>
          <Swatches value={renaming.color} onChange={(tint) => setRenaming({ ...renaming, color: tint })} label={t("color")} />
        </form>
      ) : (
        <span className="flex items-center gap-2">
          {nested ? (
            <span className={`h-2 w-2 rounded-full ${c.color ? "" : "bg-line"}`} style={c.color ? { backgroundColor: c.color } : undefined} />
          ) : (
            <span className={c.color ? "" : "text-muted"} style={c.color ? { color: c.color } : undefined}>
              <Icon name="tag" className="h-4 w-4" />
            </span>
          )}
          {c.name}
        </span>
      )}
      {renaming?.id !== c.id && (
        <span className="flex gap-1 opacity-0 transition group-hover:opacity-100 focus-within:opacity-100">
          <button type="button" className="icon-btn h-8 w-8" title={t("rename")} aria-label={t("rename")} onClick={() => setRenaming({ id: c.id, name: c.name, color: c.color ?? "" })}>
            <Icon name="pencil" className="h-4 w-4" />
          </button>
          <button type="button" className="icon-btn h-8 w-8 hover:text-expense" title={tc("delete")} aria-label={tc("delete")} onClick={() => remove(c.id)}>
            <Icon name="trash" className="h-4 w-4" />
          </button>
        </span>
      )}
    </div>
  );

  return (
    <div className="space-y-6">
      <div className="page-head">
        <h2 className="page-title">{t("title")}</h2>
        <button type="button" onClick={() => run(() => api("/ledger/categories/seed/", { method: "POST", body: "{}" }))} className="btn-secondary">
          <Icon name="sparkles" className="h-4 w-4 text-apricot" />
          {t("seed")}
        </button>
      </div>
      {error && <p className="notice-error">{error}</p>}
      {suggestions.map((item) => (
        <div key={item.id} className="rounded-2xl border border-agent/15 bg-gradient-to-br from-agent-soft to-raised p-5 text-sm text-agent shadow-card">
          <p className="flex items-center gap-2 font-medium text-slate">
            <Icon name="sparkles" className="h-4 w-4 text-agent" />
            {item.summary}
          </p>
          <AgentActions suggestionId={item.id} actions={item.proposed_actions} onDone={load} />
        </div>
      ))}
      <div className="grid items-start gap-6 lg:grid-cols-[340px_minmax(0,1fr)]">
        <form onSubmit={onSubmit} className="card-pad space-y-4 lg:sticky lg:top-24">
          <h3 className="card-title">{t("add")}</h3>
          <div className="seg w-full">
            {(["expense", "income"] as const).map((k) => (
              <button
                key={k}
                type="button"
                aria-pressed={kind === k}
                className="flex-1"
                onClick={() => {
                  setKind(k);
                  setParentId("");
                }}
              >
                {tc(k)}
              </button>
            ))}
          </div>
          <label className="block">
            <span className="label">{tc("name")}</span>
            <input className={input} value={name} onChange={(e) => setName(e.target.value)} required />
          </label>
          <label className="block">
            <span className="label">{t("parent")}</span>
            <select className={input} value={parentId} onChange={(e) => setParentId(e.target.value)}>
              <option value="">{t("topLevel")}</option>
              {cats
                .filter((c) => c.kind === kind)
                .map((c) => (
                  <option key={c.id} value={c.id}>
                    {t("under", { name: c.name })}
                  </option>
                ))}
            </select>
          </label>
          <div>
            <span className="label">{t("color")}</span>
            <Swatches value={color} onChange={setColor} label={t("color")} />
          </div>
          <button type="submit" className="btn-dark w-full">
            <Icon name="plus" className="h-4 w-4" strokeWidth={2.4} />
            {t("add")}
          </button>
        </form>
        <div className="grid gap-6 xl:grid-cols-2">
          {(["expense", "income"] as const).map((k) => (
            <section key={k} className="stagger card p-3 text-sm">
              <h3 className="flex items-center justify-between px-3 pb-2 pt-2">
                <span className={`badge ${k === "expense" ? "bg-expense/10 text-expense" : "bg-income/10 text-income"}`}>{tc(k)}</span>
                <span className="text-xs text-muted">{cats.filter((c) => c.kind === k).length}</span>
              </h3>
              {cats
                .filter((c) => c.kind === k)
                .map((c) => [row(c, false), ...c.children.map((ch) => row(ch, true))])}
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
