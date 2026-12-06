"use client";

import { FormEvent, useState } from "react";
import { useTranslations } from "next-intl";

import { api } from "@/lib/api";
import { evalAmount, isSum } from "@/lib/calc";
import { errorText, input } from "@/lib/format";

export type EditableTxn = { id: number; type: string; amount: string; title: string; note: string; occurred_on: string; category: number | null };
export type CategoryOption = { id: number; name: string; kind: string; children?: { id: number; name: string }[] };

/** `<option>`s for one kind's category tree (parents, then their children indented). */
export function categoryOptions(categories: CategoryOption[], kind: string) {
  return categories
    .filter((c) => c.kind === kind)
    .map((c) => [
      <option key={c.id} value={c.id}>
        {c.name}
      </option>,
      ...(c.children ?? []).map((ch) => (
        <option key={ch.id} value={ch.id}>
          {`  — ${ch.name}`}
        </option>
      )),
    ]);
}

/** Inline edit of an income or expense (transactions table and home list). */
export function TxnEditForm({
  txn,
  categories,
  onClose,
  onSaved,
}: {
  txn: EditableTxn;
  categories: CategoryOption[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const tc = useTranslations("common");
  const tn = useTranslations("newTxn");
  const [amount, setAmount] = useState(txn.amount);
  const [title, setTitle] = useState(txn.title);
  const [note, setNote] = useState(txn.note);
  const [occurredOn, setOccurredOn] = useState(txn.occurred_on);
  const [categoryId, setCategoryId] = useState<string>(txn.category ? String(txn.category) : "");
  const [error, setError] = useState("");

  async function save(e: FormEvent) {
    e.preventDefault();
    setError("");
    const total = evalAmount(amount);
    if (total === null) return setError(tn("badAmount"));
    try {
      await api(`/ledger/transactions/${txn.id}/`, {
        method: "PATCH",
        body: JSON.stringify({ amount: total, title, note, occurred_on: occurredOn, category_id: categoryId ? Number(categoryId) : null }),
      });
      onSaved();
    } catch (err) {
      setError(errorText(err, tc("failed")));
    }
  }

  return (
    <form onSubmit={save} className="grid gap-3 py-2 md:grid-cols-4">
      <input
        className={input}
        value={amount}
        onChange={(e) => setAmount(e.target.value)}
        onBlur={() => isSum(amount) && setAmount((v) => evalAmount(v) ?? v)}
        aria-label={tc("amount")}
        autoFocus
      />
      <input type="date" className={input} value={occurredOn} onChange={(e) => setOccurredOn(e.target.value)} aria-label={tc("date")} />
      <input className={input} value={title} onChange={(e) => setTitle(e.target.value)} placeholder={tc("title")} />
      <select className={input} value={categoryId} onChange={(e) => setCategoryId(e.target.value)} aria-label={tc("category")}>
        <option value="">{tc("noCategory")}</option>
        {categoryOptions(categories, txn.type)}
      </select>
      <textarea className={`${input} md:col-span-3`} rows={1} value={note} onChange={(e) => setNote(e.target.value)} placeholder={tc("note")} />
      <div className="flex items-start gap-2">
        <button type="submit" className="btn-primary flex-1 py-2">
          {tc("save")}
        </button>
        <button type="button" className="btn-secondary py-2" onClick={onClose}>
          {tc("cancel")}
        </button>
      </div>
      {error && <p className="text-xs text-expense md:col-span-4">{error}</p>}
    </form>
  );
}
