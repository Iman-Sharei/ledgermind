"use client";

import { FormEvent, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { str, useDuesList } from "@/components/dues/shared";
import { RowsSkeleton } from "@/components/ui/Skeleton";
import { chip, input, primaryBtn } from "@/lib/format";

const inOneHour = () => {
  const d = new Date(Date.now() + 3_600_000);
  d.setMinutes(0, 0, 0);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
};

export function RemindersTab({ onChanged }: { onChanged: () => void }) {
  const t = useTranslations("dues");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [showDone, setShowDone] = useState(false);
  const { rows, loaded, act, error } = useDuesList(`/dues/reminders/?is_done=${showDone}`, onChanged);
  const [title, setTitle] = useState("");
  const [dueAt, setDueAt] = useState(inOneHour);
  const [note, setNote] = useState("");

  async function add(e: FormEvent) {
    e.preventDefault();
    if (await act("/dues/reminders/", "POST", { title, note, due_at: new Date(dueAt).toISOString() })) {
      setTitle("");
      setNote("");
    }
  }

  const when = (iso: unknown) => new Date(str(iso)).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" });
  const overdue = (iso: unknown) => new Date(str(iso)).getTime() < Date.now();

  return (
    <div className="two-pane">
      <form onSubmit={add} className="card-pad space-y-3 lg:sticky lg:top-24">
        <input className={input} placeholder={tc("title")} value={title} onChange={(e) => setTitle(e.target.value)} required />
        <label className="block text-xs text-muted">
          {t("dueAt")}
          <input type="datetime-local" className={input} value={dueAt} onChange={(e) => setDueAt(e.target.value)} required />
        </label>
        <input className={input} placeholder={tc("note")} value={note} onChange={(e) => setNote(e.target.value)} />
        <button type="submit" className={primaryBtn}>
          {t("addReminder")}
        </button>
      </form>
      <div className="min-w-0 space-y-3">
      <label className="flex items-center gap-2 text-sm text-muted">
        <input type="checkbox" checked={showDone} onChange={(e) => setShowDone(e.target.checked)} />
        {t("showDone")}
      </label>
      {loaded && rows.length === 0 && <p className="empty">{t("reminderEmpty")}</p>}
      {!loaded && (
        <div className="card overflow-hidden">
          <RowsSkeleton rows={3} />
        </div>
      )}
      <ul className="stagger space-y-2">
        {rows.map((r) => (
          <li key={str(r.id)} className="card px-5 py-4 text-sm">
            <div className="font-medium">{str(r.title)}</div>
            <div className={`text-xs ${!r.is_done && overdue(r.due_at) ? "text-expense" : "text-muted"}`}>
              {when(r.due_at)}
              {r.source_type ? ` · ${t(`source.${str(r.source_type)}` as "source.agent")}` : ""}
            </div>
            {r.note ? <div className="mt-1 text-xs text-muted">{str(r.note)}</div> : null}
            <div className="mt-2 flex gap-2">
              <button type="button" className={chip} onClick={() => act(`/dues/reminders/${r.id}/`, "PATCH", { is_done: !r.is_done })}>
                {r.is_done ? t("reopen") : t("markDone")}
              </button>
              <button type="button" className={chip} onClick={() => window.confirm(tc("confirmDelete")) && act(`/dues/reminders/${r.id}/`, "DELETE")}>
                {tc("delete")}
              </button>
            </div>
          </li>
        ))}
      </ul>
      {error && <p className="text-sm text-expense">{error}</p>}
      </div>
    </div>
  );
}
