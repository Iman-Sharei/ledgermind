"use client";

import { FormEvent, useEffect, useState } from "react";
import { api } from "@/lib/api";

type Asset = { id: number; name: string; current_value: string; currency: string; asset_type: string };
type Summary = { total_value: string; assets: Asset[] };

export default function AssetsPage() {
  const [data, setData] = useState<Summary | null>(null);
  const [name, setName] = useState("");
  const [assetType, setAssetType] = useState("gold");
  const [value, setValue] = useState("");
  const [currency, setCurrency] = useState("AMD");

  function load() {
    api<Summary>("/assets/summary/").then(setData).catch(console.error);
  }

  useEffect(() => {
    load();
  }, []);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    await api("/assets/", {
      method: "POST",
      body: JSON.stringify({
        name,
        asset_type: assetType,
        currency,
        current_value: value || "0",
      }),
    });
    setName("");
    setValue("");
    load();
  }

  return (
    <div className="space-y-4">
      <h1 className="font-display text-xl font-bold">Assets</h1>
      <div className="rounded-2xl bg-white p-4">
        <p className="text-xs text-muted">Non-cash value</p>
        <p className="amount text-3xl font-bold">{data?.total_value ?? "0"}</p>
        <p className="mt-2 text-sm text-muted">Track gold, crypto and other holdings.</p>
      </div>

      <form onSubmit={onSubmit} className="space-y-2 rounded-2xl bg-white p-4">
        <input
          className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
          placeholder="Name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
        />
        <select
          className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
          value={assetType}
          onChange={(e) => setAssetType(e.target.value)}
        >
          {["gold", "crypto", "property", "other"].map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
        <div className="flex gap-2">
          <input
            className="flex-1 rounded-xl border border-slate/10 px-3 py-2 text-sm"
            placeholder="Value"
            value={value}
            onChange={(e) => setValue(e.target.value)}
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
          Add asset
        </button>
      </form>

      <ul className="space-y-2">
        {data?.assets.map((a) => (
          <li key={a.id} className="flex justify-between rounded-xl bg-white px-3 py-3 text-sm">
            <div>
              <div className="font-medium">{a.name}</div>
              <div className="text-xs capitalize text-muted">{a.asset_type}</div>
            </div>
            <div className="amount font-semibold">
              {a.current_value} {a.currency}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
