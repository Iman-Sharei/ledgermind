"use client";

import { FormEvent, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { str, useDuesList } from "@/components/dues/shared";
import { RowsSkeleton } from "@/components/ui/Skeleton";
import { Icon } from "@/components/ui/Icon";
import { chip, input, primaryBtn, shortDate, today } from "@/lib/format";

export function NotesTab({ onChanged }: { onChanged: () => void }) {
  const t = useTranslations("dues");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const { rows, loaded, act, error } = useDuesList(query ? `/dues/notes/?q=${encodeURIComponent(query)}` : "/dues/notes/", onChanged);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [remindOn, setRemindOn] = useState("");
  const [day, setDay] = useState(today);
  const [editing, setEditing] = useState<{ id: unknown; title: string; body: string; occurred_on: string; reminder_on: string } | null>(null);

  async function add(e: FormEvent) {
    e.preventDefault();
    if (await act("/dues/notes/", "POST", { title, body, occurred_on: day, ...(remindOn ? { reminder_on: remindOn } : {}) })) {
      setTitle("");
      setBody("");
      setRemindOn("");
    }
  }

  return (
    <div className="two-pane">
      <form onSubmit={add} className="card-pad space-y-3 lg:sticky lg:top-24">
        <input className={input} placeholder={tc("title")} value={title} onChange={(e) => setTitle(e.target.value)} required />
        <textarea className={input} placeholder={t("noteBody")} value={body} onChange={(e) => setBody(e.target.value)} />
        <div className="grid grid-cols-2 gap-2">
          <label className="block text-xs text-muted">
            {tc("date")}
            <input type="date" className={input} value={day} onChange={(e) => setDay(e.target.value)} required />
          </label>
          <label className="block text-xs text-muted">
            {t("remindOn")}
            <input type="date" className={input} value={remindOn} onChange={(e) => setRemindOn(e.target.value)} />
          </label>
        </div>
        <button type="submit" className={primaryBtn}>
          {t("addNote")}
        </button>
      </form>
      <div className="min-w-0 space-y-3">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          setQuery(q.trim());
        }}
      >
        <input className={input} placeholder={t("searchNotes")} value={q} onChange={(e) => setQ(e.target.value)} />
      </form>
      {!loaded && (
        <div className="card overflow-hidden">
          <RowsSkeleton rows={3} />
        </div>
      )}
      <ul className="stagger space-y-2">
        {rows.map((n) =>
          editing && editing.id === n.id ? (
            <li key={str(n.id)} className="card px-5 py-4 text-sm">
              <form
                className="animate-pop space-y-2"
                onSubmit={async (e) => {
                  e.preventDefault();
                  const ok = await act(`/dues/notes/${n.id}/`, "PATCH", {
                    title: editing.title,
                    body: editing.body,
                    occurred_on: editing.occurred_on,
                    reminder_on: editing.reminder_on || null,
                  });
                  if (ok) setEditing(null);
                }}
              >
                <input className={input} value={editing.title} onChange={(e) => setEditing({ ...editing, title: e.target.value })} required />
                <textarea className={input} value={editing.body} onChange={(e) => setEditing({ ...editing, body: e.target.value })} />
                <div className="grid grid-cols-2 gap-2">
                  <label className="block text-xs text-muted">
                    {tc("date")}
                    <input type="date" className={input} value={editing.occurred_on} onChange={(e) => setEditing({ ...editing, occurred_on: e.target.value })} required />
                  </label>
                  <label className="block text-xs text-muted">
                    {t("remindOn")}
                    <input type="date" className={input} value={editing.reminder_on} onChange={(e) => setEditing({ ...editing, reminder_on: e.target.value })} />
                  </label>
                </div>
                <div className="flex gap-2">
                  <button type="submit" className={chip}>
                    {tc("save")}
                  </button>
                  <button type="button" className={chip} onClick={() => setEditing(null)}>
                    {tc("cancel")}
                  </button>
                </div>
              </form>
            </li>
          ) : (
            <li key={str(n.id)} className="card px-5 py-4 text-sm">
              <div className="flex items-baseline justify-between gap-3">
                <span className="font-medium">{str(n.title)}</span>
                <span className="shrink-0 text-xs text-muted">{shortDate(str(n.occurred_on), locale)}</span>
              </div>
              <div className="whitespace-pre-line text-muted">{str(n.body)}</div>
              {n.reminder_on ? (
                <div className="mt-1 flex items-center gap-1 text-xs font-semibold text-apricot">
                  <Icon name="bell" className="h-3.5 w-3.5" />
                  {shortDate(str(n.reminder_on), locale)}
                </div>
              ) : null}
              <div className="mt-2 flex gap-2">
                <button
                  type="button"
                  className={chip}
                  onClick={() =>
                    setEditing({ id: n.id, title: str(n.title), body: str(n.body), occurred_on: str(n.occurred_on), reminder_on: str(n.reminder_on) })
                  }
                >
                  {tc("edit")}
                </button>
                <button type="button" className={chip} onClick={() => window.confirm(tc("confirmDelete")) && act(`/dues/notes/${n.id}/`, "DELETE")}>
                  {tc("delete")}
                </button>
              </div>
            </li>
          ),
        )}
      </ul>
      {error && <p className="text-sm text-expense">{error}</p>}
      </div>
    </div>
  );
}
