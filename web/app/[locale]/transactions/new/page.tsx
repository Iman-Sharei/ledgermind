"use client";

import { FormEvent, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { api } from "@/lib/api";

type Account = { id: number; name: string; currency: string };
type Category = { id: number; name: string; kind: string };

export default function NewTransactionPage() {
  const t = useTranslations("common");
  const locale = useLocale();
  const [mode, setMode] = useState<"expense" | "income" | "transfer">("expense");
  const [amount, setAmount] = useState("");
  const [accountId, setAccountId] = useState<number | "">("");
  const [fromId, setFromId] = useState<number | "">("");
  const [toId, setToId] = useState<number | "">("");
  const [categoryId, setCategoryId] = useState<number | "">("");
  const [title, setTitle] = useState("");
  const [note, setNote] = useState("");
  const [occurredOn, setOccurredOn] = useState(() => new Date().toISOString().slice(0, 10));
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Account[]>("/ledger/accounts/").then((a) => {
      setAccounts(a);
      if (a[0]) {
        setAccountId(a[0].id);
        setFromId(a[0].id);
        if (a[1]) setToId(a[1].id);
      }
    });
    api<Category[]>("/ledger/categories/").then(setCategories).catch(() => undefined);
  }, []);

  const filteredCats = categories.filter((c) => c.kind === mode);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      if (mode === "transfer") {
        await api("/ledger/transfers/", {
          method: "POST",
          body: JSON.stringify({
            amount,
            from_account_id: fromId,
            to_account_id: toId,
            title,
            note,
            occurred_on: occurredOn,
          }),
        });
      } else {
        await api("/ledger/transactions/", {
          method: "POST",
          body: JSON.stringify({
            type: mode,
            amount,
            account_id: accountId,
            category_id: categoryId || null,
            title,
            note,
            occurred_on: occurredOn,
          }),
        });
      }
      window.location.href = `/${locale}`;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4 rounded-2xl bg-white p-4">
      <h1 className="font-display text-xl font-bold">New transaction</h1>
      <div className="flex gap-2">
        {(["expense", "income", "transfer"] as const).map((k) => (
          <button
            key={k}
            type="button"
            onClick={() => setMode(k)}
            className={`flex-1 rounded-xl py-2 text-sm font-semibold capitalize ${
              mode === k ? "bg-apricot text-white" : "bg-surface"
            }`}
          >
            {t(k)}
          </button>
        ))}
      </div>
      <input
        className="amount w-full rounded-xl border border-slate/10 px-3 py-3 text-2xl"
        placeholder="0.00"
        value={amount}
        onChange={(e) => setAmount(e.target.value)}
        required
      />
      {mode === "transfer" ? (
        <>
          <label className="block text-xs text-muted">From</label>
          <select
            className="w-full rounded-xl border border-slate/10 px-3 py-2"
            value={fromId}
            onChange={(e) => setFromId(Number(e.target.value))}
          >
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name} ({a.currency})
              </option>
            ))}
          </select>
          <label className="block text-xs text-muted">To</label>
          <select
            className="w-full rounded-xl border border-slate/10 px-3 py-2"
            value={toId}
            onChange={(e) => setToId(Number(e.target.value))}
          >
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name} ({a.currency})
              </option>
            ))}
          </select>
        </>
      ) : (
        <>
          <select
            className="w-full rounded-xl border border-slate/10 px-3 py-2"
            value={accountId}
            onChange={(e) => setAccountId(Number(e.target.value))}
          >
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name} ({a.currency})
              </option>
            ))}
          </select>
          <select
            className="w-full rounded-xl border border-slate/10 px-3 py-2"
            value={categoryId}
            onChange={(e) => setCategoryId(e.target.value ? Number(e.target.value) : "")}
          >
            <option value="">No category</option>
            {filteredCats.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </>
      )}
      <input
        type="date"
        className="w-full rounded-xl border border-slate/10 px-3 py-2"
        value={occurredOn}
        onChange={(e) => setOccurredOn(e.target.value)}
      />
      <input
        className="w-full rounded-xl border border-slate/10 px-3 py-2"
        placeholder="Title"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
      />
      <textarea
        className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
        placeholder="Note"
        rows={2}
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      {error && <p className="text-sm text-expense">{error}</p>}
      <button type="submit" className="w-full rounded-xl bg-apricot py-3 font-semibold text-white">
        {t("save")}
      </button>
    </form>
  );
}
