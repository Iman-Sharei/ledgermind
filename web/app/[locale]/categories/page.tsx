"use client";

import { FormEvent, useEffect, useState } from "react";
import { api } from "@/lib/api";

type Category = { id: number; name: string; kind: string; parent: number | null };

export default function CategoriesPage() {
  const [cats, setCats] = useState<Category[]>([]);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<"expense" | "income">("expense");
  const [error, setError] = useState("");

  function load() {
    api<Category[]>("/ledger/categories/").then(setCats).catch((e) => setError(e.message));
  }

  useEffect(() => {
    load();
  }, []);

  async function seed() {
    await api("/ledger/categories/seed/", { method: "POST", body: "{}" });
    load();
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    try {
      await api("/ledger/categories/", {
        method: "POST",
        body: JSON.stringify({ name, kind }),
      });
      setName("");
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="font-display text-xl font-bold">Categories</h1>
        <button type="button" onClick={seed} className="text-sm font-medium text-apricot">
          Seed defaults
        </button>
      </div>
      <form onSubmit={onSubmit} className="space-y-2 rounded-2xl bg-white p-4">
        <div className="flex gap-2">
          {(["expense", "income"] as const).map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => setKind(k)}
              className={`flex-1 rounded-xl py-2 text-sm font-semibold capitalize ${
                kind === k ? "bg-apricot text-white" : "bg-surface"
              }`}
            >
              {k}
            </button>
          ))}
        </div>
        <input
          className="w-full rounded-xl border border-slate/10 px-3 py-2"
          placeholder="Name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
        />
        <button type="submit" className="w-full rounded-xl bg-slate py-2.5 text-sm font-semibold text-white">
          Add category
        </button>
      </form>
      {error && <p className="text-sm text-expense">{error}</p>}
      <ul className="space-y-2">
        {cats.map((c) => (
          <li key={c.id} className="flex justify-between rounded-xl bg-white px-3 py-3 text-sm">
            <span className="font-medium">{c.name}</span>
            <span className="capitalize text-muted">{c.kind}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
