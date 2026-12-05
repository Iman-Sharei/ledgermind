"use client";

import { FormEvent, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { Account, AccountPicker, str, useDuesList } from "@/components/dues/shared";
import { RowsSkeleton } from "@/components/ui/Skeleton";
import { api } from "@/lib/api";
import { CURRENCIES, chip, errorText, flow, input, money, primaryBtn, shortDate } from "@/lib/format";

type Statement = {
  total_paid: string;
  total_received: string;
  transactions: { id: number; type: string; amount: string; currency: string; title: string; occurred_on: string; source_type: string }[];
};

export function PartiesTab({ accounts, onChanged }: { accounts: Account[]; onChanged: () => void }) {
  const t = useTranslations("dues");
  const tc = useTranslations("common");
  const locale = useLocale();
  const { rows, loaded, act, error } = useDuesList("/dues/parties/", onChanged);
  const [name, setName] = useState("");
  const [note, setNote] = useState("");
  const [currency, setCurrency] = useState("AMD");
  const [statement, setStatement] = useState<{ id: unknown; data: Statement } | null>(null);
  const [renaming, setRenaming] = useState<{ id: unknown; name: string; note: string } | null>(null);
  const [localError, setLocalError] = useState("");

  async function add(e: FormEvent) {
    e.preventDefault();
    if (await act("/dues/parties/", "POST", { name, currency, note })) {
      setName("");
      setNote("");
    }
  }

  async function openStatement(id: unknown) {
    if (statement?.id === id) return setStatement(null);
    try {
      setStatement({ id, data: await api<Statement>(`/dues/parties/${id}/`) });
    } catch (err) {
      setLocalError(errorText(err, tc("failed")));
    }
  }

  return (
    <div className="two-pane">
      <form onSubmit={add} className="card-pad space-y-3 lg:sticky lg:top-24">
        <input className={input} placeholder={tc("name")} value={name} onChange={(e) => setName(e.target.value)} required />
        <select className={input} value={currency} onChange={(e) => setCurrency(e.target.value)} aria-label={tc("currency")}>
          {CURRENCIES.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
        <input className={input} placeholder={tc("note")} value={note} onChange={(e) => setNote(e.target.value)} />
        <button type="submit" className={primaryBtn}>
          {t("addParty")}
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
            <div className="flex justify-between font-medium">
              {renaming && renaming.id === p.id ? (
                <form
                  className="me-3 flex-1 animate-pop space-y-2"
                  onSubmit={async (e) => {
                    e.preventDefault();
                    if (await act(`/dues/parties/${p.id}/`, "PATCH", { name: renaming.name, note: renaming.note })) setRenaming(null);
                  }}
                >
                  <input className={input} value={renaming.name} onChange={(e) => setRenaming({ ...renaming, name: e.target.value })} autoFocus />
                  <input className={input} placeholder={tc("note")} value={renaming.note} onChange={(e) => setRenaming({ ...renaming, note: e.target.value })} />
                  <div className="flex gap-2">
                    <button type="submit" className={chip}>
                      {tc("save")}
                    </button>
                    <button type="button" className={chip} onClick={() => setRenaming(null)}>
                      {tc("cancel")}
                    </button>
                  </div>
                </form>
              ) : (
                <span>{str(p.name)}</span>
              )}
              <span className="amount whitespace-nowrap">
                {money(str(p.balance), locale)} {str(p.currency)}
              </span>
            </div>
            <div className="text-xs text-muted">{t(`relation.${str(p.relation) || "settled"}` as "relation.settled")}</div>
            {p.note && !(renaming && renaming.id === p.id) ? <p className="mt-1 text-xs text-muted">{str(p.note)}</p> : null}
            <AccountPicker
              accounts={accounts}
              currency={str(p.currency)}
              withAmount
              actions={[
                { label: t("pay"), onPick: (account_id, amount) => act(`/dues/parties/${p.id}/pay/`, "POST", { account_id, amount }) },
                { label: t("receive"), onPick: (account_id, amount) => act(`/dues/parties/${p.id}/receive/`, "POST", { account_id, amount }) },
              ]}
            />
            {str(p.relation) !== "settled" && (
              <AccountPicker
                accounts={accounts}
                currency={str(p.currency)}
                actions={[{ label: t("settle"), onPick: (account_id) => act(`/dues/parties/${p.id}/settle/`, "POST", { account_id }) }]}
              />
            )}
            <div className="mt-2 flex flex-wrap gap-2">
              <button type="button" className={chip} onClick={() => openStatement(p.id)}>
                {t("statement")}
              </button>
              <button type="button" className={chip} onClick={() => setRenaming({ id: p.id, name: str(p.name), note: str(p.note) })}>
                {tc("edit")}
              </button>
              <button type="button" className={chip} onClick={() => window.confirm(tc("confirmDelete")) && act(`/dues/parties/${p.id}/`, "DELETE")}>
                {tc("delete")}
              </button>
            </div>
            {statement && statement.id === p.id && (
              <div className="mt-3 animate-pop border-t border-line pt-2 text-xs">
                <p className="text-muted">
                  {t("totalPaid", { amount: money(statement.data.total_paid, locale) })} ·{" "}
                  {t("totalReceived", { amount: money(statement.data.total_received, locale) })}
                </p>
                <ul className="mt-1">
                  {statement.data.transactions.map((txn) => (
                    <li key={txn.id} className="flex justify-between py-0.5">
                      <span>
                        {txn.title} · {shortDate(txn.occurred_on, locale)}
                      </span>
                      <span className={`amount ${flow(txn).tone}`}>
                        {flow(txn).sign}
                        {money(txn.amount, locale)}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </li>
        ))}
      </ul>
      {(error || localError) && <p className="text-sm text-expense">{error || localError}</p>}
      </div>
    </div>
  );
}
