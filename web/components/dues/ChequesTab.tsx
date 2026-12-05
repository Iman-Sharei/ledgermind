"use client";

import { FormEvent, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { Account, AccountPicker, str, useDuesList, useParties } from "@/components/dues/shared";
import { RowsSkeleton } from "@/components/ui/Skeleton";
import { CURRENCIES, chip, input, money, primaryBtn, shortDate, today } from "@/lib/format";

const STATUSES = ["in_progress", "at_bank", "cleared", "rejected", "bounced", "returned"];
const DEAD = ["rejected", "bounced", "returned"];

export function ChequesTab({ accounts, onChanged }: { accounts: Account[]; onChanged: () => void }) {
  const t = useTranslations("dues");
  const tc = useTranslations("common");
  const locale = useLocale();
  const { rows, loaded, act, error } = useDuesList("/dues/cheques/", onChanged);
  const parties = useParties();
  const [party, setParty] = useState("");
  const [amount, setAmount] = useState("");
  const [currency, setCurrency] = useState("AMD");
  const [direction, setDirection] = useState("payable");
  const [dueDate, setDueDate] = useState(today);
  const [bank, setBank] = useState("");
  const [number, setNumber] = useState("");
  const [note, setNote] = useState("");
  const [editing, setEditing] = useState<{ id: unknown; amount: string; due_date: string; note: string; bank_label: string; cheque_number: string } | null>(
    null,
  );

  async function add(e: FormEvent) {
    e.preventDefault();
    // A name the user already keeps as a party links the cheque to that party's ledger; any other name stays free text.
    const known = parties.find((p) => p.name.trim().toLowerCase() === party.trim().toLowerCase());
    const who = known ? { counterparty: known.id } : { party };
    if (await act("/dues/cheques/", "POST", { ...who, amount, currency, direction, due_date: dueDate, bank_label: bank, cheque_number: number, note })) {
      setParty("");
      setAmount("");
      setNumber("");
      setNote("");
    }
  }

  const partyName = (c: Record<string, unknown>) => str(c.party) || parties.find((p) => p.id === c.counterparty)?.name || "";

  async function remove(c: Record<string, unknown>) {
    if (!window.confirm(tc("confirmDelete"))) return;
    const withCash = Boolean(c.linked_transaction) && window.confirm(t("deleteLinkedCash"));
    await act(`/dues/cheques/${c.id}/${c.linked_transaction ? `?delete_linked_cash=${withCash}` : ""}`, "DELETE");
  }

  return (
    <div className="two-pane">
      <form onSubmit={add} className="card-pad space-y-3 lg:sticky lg:top-24">
        <input className={input} placeholder={t("party")} value={party} onChange={(e) => setParty(e.target.value)} list="cheque-parties" required />
        <datalist id="cheque-parties">
          {parties.map((p) => (
            <option key={p.id} value={p.name} />
          ))}
        </datalist>
        <div className="flex gap-2">
          <input className={input} placeholder={tc("amount")} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} required />
          <select className="field w-28" value={currency} onChange={(e) => setCurrency(e.target.value)}>
            {CURRENCIES.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </div>
        <select className={input} value={direction} onChange={(e) => setDirection(e.target.value)}>
          <option value="payable">{t("payable")}</option>
          <option value="receivable">{t("receivable")}</option>
        </select>
        <label className="block text-xs text-muted">
          {t("dueDate")}
          <input type="date" className={input} value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
        </label>
        <div className="grid grid-cols-2 gap-2">
          <input className={input} placeholder={t("bankLabel")} value={bank} onChange={(e) => setBank(e.target.value)} />
          <input className={input} placeholder={t("chequeNumber")} value={number} onChange={(e) => setNumber(e.target.value)} />
        </div>
        <input className={input} placeholder={tc("note")} value={note} onChange={(e) => setNote(e.target.value)} />
        <button type="submit" className={primaryBtn}>
          {t("addCheque")}
        </button>
      </form>
      <div className="min-w-0 space-y-3">
      {!loaded && (
        <div className="card overflow-hidden">
          <RowsSkeleton rows={3} />
        </div>
      )}
      <ul className="stagger space-y-2">
        {rows.map((c) => {
          const status = str(c.status);
          return (
            <li key={str(c.id)} className="card px-5 py-4 text-sm">
              <div className="font-medium">
                {partyName(c)} · <span className="amount">{money(str(c.amount), locale)}</span> {str(c.currency)}
              </div>
              <div className="flex flex-wrap items-center gap-2 text-muted">
                <span>
                  {[
                    t(str(c.direction) as "payable"),
                    t("dueOn", { date: shortDate(str(c.due_date), locale) }),
                    str(c.bank_label),
                    c.cheque_number ? `№ ${str(c.cheque_number)}` : "",
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
                <select
                  className="field w-auto py-1.5 text-xs"
                  value={status}
                  onChange={(e) => act(`/dues/cheques/${c.id}/status/`, "POST", { status: e.target.value })}
                >
                  {(STATUSES.includes(status) ? STATUSES : [status, ...STATUSES]).map((s) => (
                    <option key={s} value={s}>
                      {t(`status.${s}` as "status.in_progress")}
                    </option>
                  ))}
                </select>
              </div>
              {c.note ? <p className="mt-1 text-xs text-muted">{str(c.note)}</p> : null}
              {c.linked_transaction ? (
                <div className="mt-2 flex items-center gap-2 text-xs text-income">
                  {t("cashRecorded")}
                  <button type="button" className={chip} onClick={() => act(`/dues/cheques/${c.id}/link-cash/`, "DELETE")}>
                    {t("undo")}
                  </button>
                </div>
              ) : DEAD.includes(status) ? null : (
                <AccountPicker
                  accounts={accounts}
                  currency={str(c.currency)}
                  actions={[
                    {
                      label: c.direction === "receivable" ? t("recordReceived") : t("recordPaid"),
                      onPick: (account_id) => act(`/dues/cheques/${c.id}/link-cash/`, "POST", { account_id }),
                    },
                  ]}
                />
              )}
              <div className="mt-2 flex gap-2">
                <button
                  type="button"
                  className={chip}
                  onClick={() =>
                    setEditing({
                      id: c.id,
                      amount: str(c.amount),
                      due_date: str(c.due_date),
                      note: str(c.note),
                      bank_label: str(c.bank_label),
                      cheque_number: str(c.cheque_number),
                    })
                  }
                >
                  {tc("edit")}
                </button>
                <button type="button" className={chip} onClick={() => remove(c)}>
                  {tc("delete")}
                </button>
              </div>
              {editing && editing.id === c.id && (
                <form
                  className="mt-2 animate-pop space-y-2 border-t border-line pt-2"
                  onSubmit={async (e) => {
                    e.preventDefault();
                    const { id: _id, amount: editedAmount, ...rest } = editing;
                    const body = c.linked_transaction ? rest : { ...rest, amount: editedAmount };
                    if (await act(`/dues/cheques/${c.id}/`, "PATCH", body)) setEditing(null);
                  }}
                >
                  {!c.linked_transaction && (
                    <input className={input} inputMode="decimal" value={editing.amount} onChange={(e) => setEditing({ ...editing, amount: e.target.value })} />
                  )}
                  <input type="date" className={input} value={editing.due_date} onChange={(e) => setEditing({ ...editing, due_date: e.target.value })} />
                  <div className="grid grid-cols-2 gap-2">
                    <input className={input} placeholder={t("bankLabel")} value={editing.bank_label} onChange={(e) => setEditing({ ...editing, bank_label: e.target.value })} />
                    <input
                      className={input}
                      placeholder={t("chequeNumber")}
                      value={editing.cheque_number}
                      onChange={(e) => setEditing({ ...editing, cheque_number: e.target.value })}
                    />
                  </div>
                  <input className={input} placeholder={tc("note")} value={editing.note} onChange={(e) => setEditing({ ...editing, note: e.target.value })} />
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
          );
        })}
      </ul>
      {error && <p className="text-sm text-expense">{error}</p>}
      </div>
    </div>
  );
}
