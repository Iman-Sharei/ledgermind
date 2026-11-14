"use client";

import { FormEvent, useState } from "react";
import { useLocale } from "next-intl";
import { api } from "@/lib/api";

export default function NewAccountPage() {
  const locale = useLocale();
  const [name, setName] = useState("");
  const [currency, setCurrency] = useState("AMD");
  const [initial, setInitial] = useState("0");
  const [error, setError] = useState("");

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    try {
      await api("/ledger/accounts/", {
        method: "POST",
        body: JSON.stringify({
          kind: "other",
          name,
          currency,
          initial_balance: initial,
        }),
      });
      window.location.href = `/${locale}`;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4 rounded-2xl bg-white p-4">
      <h1 className="font-display text-xl font-bold">Add account</h1>
      <input
        className="w-full rounded-xl border border-slate/10 px-3 py-2"
        placeholder="Name"
        value={name}
        onChange={(e) => setName(e.target.value)}
        required
      />
      <select
        className="w-full rounded-xl border border-slate/10 px-3 py-2"
        value={currency}
        onChange={(e) => setCurrency(e.target.value)}
      >
        {["AMD", "EUR", "USD", "GBP", "RUB"].map((c) => (
          <option key={c} value={c}>
            {c}
          </option>
        ))}
      </select>
      <input
        className="w-full rounded-xl border border-slate/10 px-3 py-2"
        placeholder="Initial balance"
        value={initial}
        onChange={(e) => setInitial(e.target.value)}
      />
      {error && <p className="text-sm text-expense">{error}</p>}
      <button type="submit" className="w-full rounded-xl bg-apricot py-3 font-semibold text-white">
        Save
      </button>
    </form>
  );
}
