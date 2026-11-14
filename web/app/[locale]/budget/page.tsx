"use client";

import { FormEvent, useEffect, useState } from "react";
import { api } from "@/lib/api";

type Row = {
  category_id?: number;
  category_name: string;
  limit_amount: string;
  spent: string;
  progress: number;
  currency: string;
};
type Category = { id: number; name: string; kind: string };

export default function BudgetPage() {
  const now = new Date();
  const [year] = useState(now.getFullYear());
  const [month] = useState(now.getMonth() + 1);
  const [rows, setRows] = useState<Row[]>([]);
  const [cats, setCats] = useState<Category[]>([]);
  const [categoryId, setCategoryId] = useState<number | "">("");
  const [limit, setLimit] = useState("");
  const [currency, setCurrency] = useState("AMD");

  function load() {
    api<Row[]>(`/budget/month/?year=${year}&month=${month}`).then(setRows).catch(console.error);
  }

  useEffect(() => {
    load();
    api<Category[]>("/ledger/categories/")
      .then((c) => {
        const expense = c.filter((x) => x.kind === "expense");
        setCats(expense);
        if (expense[0]) setCategoryId(expense[0].id);
      })
      .catch(console.error);
  }, [year, month]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    await api("/budget/month/", {
      method: "POST",
      body: JSON.stringify({
        category_id: categoryId,
        year,
        month,
        limit_amount: limit,
        currency,
      }),
    });
    setLimit("");
    load();
  }

  return (
    <div className="space-y-4">
      <h1 className="font-display text-xl font-bold">Budget</h1>
      <p className="text-xs text-muted">
        {year}-{String(month).padStart(2, "0")}
      </p>

      <form onSubmit={onSubmit} className="space-y-2 rounded-2xl bg-white p-4">
        <select
          className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
          value={categoryId}
          onChange={(e) => setCategoryId(Number(e.target.value))}
        >
          {cats.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <div className="flex gap-2">
          <input
            className="flex-1 rounded-xl border border-slate/10 px-3 py-2 text-sm"
            placeholder="Limit"
            value={limit}
            onChange={(e) => setLimit(e.target.value)}
            required
          />
          <select
            className="w-24 rounded-xl border border-slate/10 px-2 py-2 text-sm"
            value={currency}
            onChange={(e) => setCurrency(e.target.value)}
          >
            {["AMD", "EUR", "USD", "GBP", "RUB"].map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </div>
        <button type="submit" className="w-full rounded-xl bg-apricot py-2.5 text-sm font-semibold text-white">
          Set budget
        </button>
      </form>

      {rows.length === 0 ? (
        <div className="rounded-2xl bg-white p-6 text-center">
          <p className="text-sm text-muted">Set a monthly budget per category to stay on track.</p>
        </div>
      ) : (
        <ul className="space-y-3">
          {rows.map((r) => (
            <li key={r.category_name} className="rounded-2xl bg-white p-4">
              <div className="flex justify-between text-sm font-medium">
                <span>{r.category_name}</span>
                <span className="amount">
                  {r.spent} / {r.limit_amount} {r.currency}
                </span>
              </div>
              <div className="mt-2 h-2 overflow-hidden rounded-full bg-surface">
                <div
                  className="h-full bg-apricot"
                  style={{ width: `${Math.min(100, r.progress * 100)}%` }}
                />
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
