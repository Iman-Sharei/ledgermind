"use client";

import { FormEvent, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { Account, AccountPicker, str, useDuesList, useParties } from "@/components/dues/shared";
import { RowsSkeleton } from "@/components/ui/Skeleton";
import { CURRENCIES, chip, input, money, primaryBtn, shortDate, today } from "@/lib/format";

const INTERVALS = ["monthly", "weekly", "yearly"] as const;

export function InstallmentsTab({ accounts, onChanged }: { accounts: Account[]; onChanged: () => void }) {
  const t = useTranslations("dues");
  const tc = useTranslations("common");
  const locale = useLocale();
  const { rows, loaded, act, error } = useDuesList("/dues/installments/", onChanged);
  const parties = useParties();
  const [title, setTitle] = useState("");
  const [amount, setAmount] = useState("");
  const [currency, setCurrency] = useState("AMD");
  const [count, setCount] = useState("12");
  const [start, setStart] = useState(today);
  const [remind, setRemind] = useState(true);
  const [direction, setDirection] = useState("payable");
  const [every, setEvery] = useState<string>("monthly");
  const [partyId, setPartyId] = useState("");
  const [bank, setBank] = useState("");
  const [note, setNote] = useState("");
  const [editing, setEditing] = useState<{ id: unknown; title: string; installment_amount: string; count: string } | null>(null);

  async function add(e: FormEvent) {
    e.preventDefault();
    const ok = await act("/dues/installments/", "POST", {
      title,
      installment_amount: amount,
      currency,
      count: Number(count),
      start_date: start,
      reminder_enabled: remind,
      direction,
      interval: every,
      party: partyId ? Number(partyId) : null,
      bank_label: bank,
      note,
    });
    if (ok) {
      setTitle("");
      setAmount("");
      setNote("");
    }
  }

  return (
    <div className="two-pane">
      <form onSubmit={add} className="card-pad space-y-3 lg:sticky lg:top-24">
        <div className="seg w-full">
          {(["payable", "receivable"] as const).map((d) => (
            <button key={d} type="button" className="flex-1" aria-pressed={direction === d} onClick={() => setDirection(d)}>
              {t(d)}
            </button>
          ))}
        </div>
        <input className={input} placeholder={tc("title")} value={title} onChange={(e) => setTitle(e.target.value)} required />
        <div className="flex gap-2">
          <input className={input} placeholder={t("planAmount")} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} required />
          <select className="field w-28" value={currency} onChange={(e) => setCurrency(e.target.value)}>
            {CURRENCIES.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </div>
        <div className="grid grid-cols-2 gap-2">
          <input className={input} placeholder={t("count")} aria-label={t("count")} inputMode="numeric" value={count} onChange={(e) => setCount(e.target.value)} required />
          <select className={input} value={every} onChange={(e) => setEvery(e.target.value)} aria-label={t("interval")}>
            {INTERVALS.map((i) => (
              <option key={i} value={i}>
                {t(`intervals.${i}`)}
              </option>
            ))}
          </select>
        </div>
        <label className="block text-xs text-muted">
          {t("startDate")}
          <input type="date" className={input} value={start} onChange={(e) => setStart(e.target.value)} />
        </label>
        <div className="grid grid-cols-2 gap-2">
          <select className={input} value={partyId} onChange={(e) => setPartyId(e.target.value)} aria-label={t("party")}>
            <option value="">{t("noParty")}</option>
            {parties.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          <input className={input} placeholder={t("bankLabel")} value={bank} onChange={(e) => setBank(e.target.value)} />
        </div>
        <input className={input} placeholder={tc("note")} value={note} onChange={(e) => setNote(e.target.value)} />
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={remind} onChange={(e) => setRemind(e.target.checked)} />
          {t("remindMe")}
        </label>
        <button type="submit" className={primaryBtn}>
          {t("addPlan")}
        </button>
      </form>
      <div className="min-w-0 space-y-3">
      {!loaded && (
        <div className="card overflow-hidden">
          <RowsSkeleton rows={3} />
        </div>
      )}
      <ul className="stagger space-y-2">
        {rows.map((p) => (
          <li key={str(p.id)} className="card px-5 py-4 text-sm">
            <div className="flex flex-wrap items-center gap-2 font-medium">
              {str(p.title)}
              <span className={`badge ${p.direction === "receivable" ? "bg-income/10 text-income" : "bg-expense/10 text-expense"}`}>
                {t(str(p.direction || "payable") as "payable")}
              </span>
            </div>
            <div className="text-muted">
              <span className="amount">{money(str(p.installment_amount), locale)}</span> {str(p.currency)} × {str(p.paid_count)}/{str(p.count)}
              {INTERVALS.includes(p.interval as "monthly") ? ` · ${t(`intervals.${p.interval as "monthly"}`)}` : ""}
              {p.next_due_date ? ` · ${t("next", { date: shortDate(str(p.next_due_date), locale) })}` : ""}
            </div>
            {p.party || p.bank_label || p.note ? (
              <div className="mt-1 text-xs text-muted">
                {[parties.find((x) => x.id === p.party)?.name, str(p.bank_label), str(p.note)].filter(Boolean).join(" · ")}
              </div>
            ) : null}
            {p.is_completed ? (
              <div className="mt-2 text-xs text-income">{t("completed")}</div>
            ) : (
              <>
                <AccountPicker
                  accounts={accounts}
                  currency={str(p.currency)}
                  actions={[
                    {
                      label:
                        p.direction === "receivable"
                          ? t("recordReceived")
                          : t("payInstallment", { amount: money(str(p.installment_amount), locale) }),
                      onPick: (account_id) => act(`/dues/installments/${p.id}/pay-cash/`, "POST", { account_id }),
                    },
                  ]}
                />
                <button type="button" className={`${chip} mt-2`} onClick={() => act(`/dues/installments/${p.id}/mark-paid/`, "POST")}>
                  {t("alreadyPaid")}
                </button>
              </>
            )}
            <div className="mt-2 flex flex-wrap gap-2">
              {Number(p.paid_count) > 0 && (
                <button type="button" className={chip} onClick={() => act(`/dues/installments/${p.id}/unmark-paid/`, "POST")}>
                  {t("undoPaid")}
                </button>
              )}
              <button
                type="button"
                className={chip}
                onClick={() => setEditing({ id: p.id, title: str(p.title), installment_amount: str(p.installment_amount), count: str(p.count) })}
              >
                {tc("edit")}
              </button>
              <button type="button" className={chip} onClick={() => window.confirm(tc("confirmDelete")) && act(`/dues/installments/${p.id}/`, "DELETE")}>
                {tc("delete")}
              </button>
            </div>
            {editing && editing.id === p.id && (
              <form
                className="mt-2 animate-pop space-y-2 border-t border-line pt-2"
                onSubmit={async (e) => {
                  e.preventDefault();
                  const ok = await act(`/dues/installments/${p.id}/`, "PATCH", {
                    title: editing.title,
                    installment_amount: editing.installment_amount,
                    count: Number(editing.count),
                  });
                  if (ok) setEditing(null);
                }}
              >
                <input className={input} value={editing.title} onChange={(e) => setEditing({ ...editing, title: e.target.value })} />
                <div className="flex gap-2">
                  <input
                    className={input}
                    inputMode="decimal"
                    value={editing.installment_amount}
                    onChange={(e) => setEditing({ ...editing, installment_amount: e.target.value })}
                  />
                  <input className={input} inputMode="numeric" value={editing.count} onChange={(e) => setEditing({ ...editing, count: e.target.value })} />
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
            )}
          </li>
        ))}
      </ul>
      {error && <p className="text-sm text-expense">{error}</p>}
      </div>
    </div>
  );
}
