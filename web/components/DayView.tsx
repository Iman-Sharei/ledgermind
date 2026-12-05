"use client";

import { useEffect, useMemo, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { api } from "@/lib/api";
import { Icon } from "@/components/ui/Icon";
import { RowsSkeleton } from "@/components/ui/Skeleton";
import { TxnRow } from "@/components/ui/TxnRow";
import { money } from "@/lib/format";

type Txn = { id: number; type: string; amount: string; currency: string; title: string; occurred_on: string; source_type: string | null };
type Agenda = {
  date: string;
  transactions: Txn[];
  notes: { id: number; title: string; body: string }[];
  reminders: { id: number; title: string; due_at: string; is_done: boolean }[];
  cheques: { id: number; party: string; amount: string; currency: string; direction: string; status: string }[];
  installments: { plan_id: number; title: string; step: number; count: number; amount: string; currency: string; direction: string }[];
};
type CalendarDay = { date: string; transactions: number; notes: number; reminders: number; cheques: number; installments: number };

const pad = (n: number) => String(n).padStart(2, "0");
/** Local calendar date as YYYY-MM-DD (no UTC shift). */
export const isoDay = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const parse = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
};
const shift = (iso: string, days: number) => {
  const d = parse(iso);
  return isoDay(new Date(d.getFullYear(), d.getMonth(), d.getDate() + days));
};
const addMonths = (ym: string, n: number) => {
  const [y, m] = ym.split("-").map(Number);
  return isoDay(new Date(y, m - 1 + n, 1)).slice(0, 7);
};

/** Poolaki's ← day → strip with a month calendar: one day's money, notes and dues (optionally one account). */
export function DayView({ accountId }: { accountId: number | null }) {
  const t = useTranslations("home");
  const locale = useLocale();
  const [day, setDay] = useState(() => isoDay(new Date()));
  const [agenda, setAgenda] = useState<Agenda | null>(null);
  const [open, setOpen] = useState(false);
  const [month, setMonth] = useState(() => day.slice(0, 7));
  const [marks, setMarks] = useState<Record<string, CalendarDay>>({});

  useEffect(() => {
    const q = new URLSearchParams({ date: day });
    if (accountId) q.set("account_id", String(accountId));
    api<Agenda>(`/dues/day/?${q}`).then(setAgenda).catch(() => setAgenda(null));
  }, [day, accountId]);

  useEffect(() => {
    if (!open) return;
    const [y, m] = month.split("-").map(Number);
    api<{ days: CalendarDay[] }>(`/dues/calendar/?year=${y}&month=${m}`)
      .then((c) => setMarks(Object.fromEntries(c.days.map((d) => [d.date, d]))))
      .catch(() => setMarks({}));
  }, [open, month]);

  const grid = useMemo(() => {
    const [y, m] = month.split("-").map(Number);
    const first = new Date(y, m - 1, 1);
    const lead = (first.getDay() + 6) % 7; // Monday first
    const days = new Date(y, m, 0).getDate();
    return [...Array(lead).fill(null), ...Array.from({ length: days }, (_, i) => isoDay(new Date(y, m - 1, i + 1)))];
  }, [month]);
  const weekdays = useMemo(
    () => Array.from({ length: 7 }, (_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(locale, { weekday: "narrow" })),
    [locale],
  );

  const label = parse(day).toLocaleDateString(locale, { weekday: "short", day: "numeric", month: "long" });
  const today = isoDay(new Date());
  const dues = agenda ? agenda.reminders.length + agenda.cheques.length + agenda.installments.length : 0;
  const empty = agenda && !agenda.transactions.length && !agenda.notes.length && !dues;

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <button type="button" className="icon-btn border border-line bg-raised" aria-label={t("prevDay")} onClick={() => setDay(shift(day, -1))}>
          <Icon name="left" className="h-4 w-4" />
        </button>
        <button
          type="button"
          className="btn-secondary flex-1"
          aria-expanded={open}
          onClick={() => (setMonth(day.slice(0, 7)), setOpen(!open))}
        >
          <Icon name="calendar" className="h-4 w-4 text-muted" />
          {label}
          <Icon name="down" className={`h-4 w-4 text-muted transition ${open ? "rotate-180" : ""}`} />
        </button>
        <button type="button" className="icon-btn border border-line bg-raised" aria-label={t("nextDay")} onClick={() => setDay(shift(day, 1))}>
          <Icon name="right" className="h-4 w-4" />
        </button>
        {day !== today && (
          <button type="button" className="btn-chip py-2" onClick={() => setDay(today)}>
            {t("today")}
          </button>
        )}
      </div>

      {open && (
        <div className="rounded-2xl border border-line bg-raised p-4">
          <div className="mb-3 flex items-center justify-between text-sm font-semibold">
            <button type="button" className="icon-btn" onClick={() => setMonth(addMonths(month, -1))} aria-label={t("prevDay")}>
              <Icon name="left" className="h-4 w-4" />
            </button>
            {parse(`${month}-01`).toLocaleDateString(locale, { month: "long", year: "numeric" })}
            <button type="button" className="icon-btn" onClick={() => setMonth(addMonths(month, 1))} aria-label={t("nextDay")}>
              <Icon name="right" className="h-4 w-4" />
            </button>
          </div>
          <div className="grid grid-cols-7 gap-1 text-center text-xs">
            {weekdays.map((w, i) => (
              <span key={i} className="pb-1 font-semibold text-muted">
                {w}
              </span>
            ))}
            {grid.map((d, i) =>
              d ? (
                <button
                  key={d}
                  type="button"
                  onClick={() => (setDay(d), setOpen(false))}
                  className={`flex h-11 flex-col items-center justify-center gap-1 rounded-xl text-sm font-medium transition ${
                    d === day ? "bg-slate text-raised" : d === today ? "bg-apricot-soft text-apricot-deep" : "hover:bg-surface"
                  }`}
                >
                  {Number(d.slice(8))}
                  <span className="flex h-1.5 gap-0.5">
                    {marks[d]?.transactions ? <span className="h-1.5 w-1.5 rounded-full bg-income" /> : null}
                    {marks[d] && marks[d].cheques + marks[d].installments + marks[d].reminders ? <span className="h-1.5 w-1.5 rounded-full bg-apricot" /> : null}
                    {marks[d]?.notes ? <span className="h-1.5 w-1.5 rounded-full bg-agent" /> : null}
                  </span>
                </button>
              ) : (
                <span key={`lead-${i}`} />
              ),
            )}
          </div>
        </div>
      )}

      {empty && <p className="empty py-8">{t("dayEmpty")}</p>}
      {agenda && dues > 0 && (
        <ul className="space-y-2 rounded-2xl border border-apricot/20 bg-apricot-soft p-4 text-sm">
          <li className="eyebrow text-apricot-deep">{t("dayDue")}</li>
          {agenda.installments.map((i) => (
            <li key={`i-${i.plan_id}-${i.step}`} className="flex justify-between gap-3">
              <span className="flex items-center gap-2">
                <Icon name="layers" className="h-4 w-4 text-apricot" />
                {i.title} <span className="text-xs text-muted">{i.step}/{i.count}</span>
              </span>
              <span className="amount font-semibold">
                {i.direction === "payable" ? "−" : "+"}
                {money(i.amount, locale)} {i.currency}
              </span>
            </li>
          ))}
          {agenda.cheques.map((c) => (
            <li key={`c-${c.id}`} className="flex justify-between gap-3">
              <span className="flex items-center gap-2">
                <Icon name="cheque" className="h-4 w-4 text-apricot" />
                {t("cheque")} · {c.party || "—"}
              </span>
              <span className="amount font-semibold">
                {c.direction === "payable" ? "−" : "+"}
                {money(c.amount, locale)} {c.currency}
              </span>
            </li>
          ))}
          {agenda.reminders.map((r) => (
            <li key={`r-${r.id}`} className={`flex items-center gap-2 ${r.is_done ? "text-muted line-through" : ""}`}>
              <Icon name="clock" className="h-4 w-4 text-apricot" />
              {new Date(r.due_at).toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit" })} · {r.title}
            </li>
          ))}
        </ul>
      )}
      {agenda?.notes.map((n) => (
        <div key={`n-${n.id}`} className="flex gap-3 rounded-2xl border border-agent/15 bg-agent-soft/60 px-4 py-3 text-sm">
          <Icon name="note" className="mt-0.5 h-4 w-4 shrink-0 text-agent" />
          <div>
            <div className="font-semibold">{n.title}</div>
            {n.body ? <div className="whitespace-pre-line text-xs text-muted">{n.body}</div> : null}
          </div>
        </div>
      ))}
      {agenda && agenda.transactions.length > 0 && (
        <ul className="stagger -mx-5 divide-y divide-line border-t border-line">
          {agenda.transactions.map((txn) => (
            <TxnRow key={txn.id} txn={txn} />
          ))}
        </ul>
      )}
      {!agenda && (
        <div className="-mx-5">
          <RowsSkeleton rows={3} />
        </div>
      )}
    </div>
  );
}
