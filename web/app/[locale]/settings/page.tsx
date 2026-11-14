"use client";

import { FormEvent, useEffect, useState } from "react";
import { useLocale } from "next-intl";
import { usePathname, useRouter } from "next/navigation";
import { api, clearTokens, getToken } from "@/lib/api";

type Settings = { theme: string; lock_enabled: boolean; pin_set: boolean };
type Account = { id: number; name: string; currency: string };

export default function SettingsPage() {
  const locale = useLocale();
  const router = useRouter();
  const pathname = usePathname();
  const [settings, setSettings] = useState<Settings | null>(null);
  const [pin, setPin] = useState("");
  const [currentPin, setCurrentPin] = useState("");
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [accountId, setAccountId] = useState<number | "">("");
  const [csvText, setCsvText] = useState("");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!getToken()) {
      window.location.href = `/${locale}/login`;
      return;
    }
    api<Settings>("/settings/").then(setSettings).catch((e) => setError(e.message));
    api<Account[]>("/ledger/accounts/").then((a) => {
      setAccounts(a);
      if (a[0]) setAccountId(a[0].id);
    });
  }, [locale]);

  function switchLocale(next: string) {
    const rest = pathname.replace(/^\/(en|hy|ru)/, "");
    router.push(`/${next}${rest || ""}`);
  }

  async function saveTheme(theme: string) {
    const s = await api<Settings>("/settings/", {
      method: "PATCH",
      body: JSON.stringify({ theme }),
    });
    setSettings(s);
    document.documentElement.dataset.theme = theme;
  }

  async function setPinSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api("/settings/pin/", {
        method: "POST",
        body: JSON.stringify({ pin, current_pin: currentPin }),
      });
      setMsg("PIN saved");
      setPin("");
      setCurrentPin("");
      const s = await api<Settings>("/settings/");
      setSettings(s);
    } catch (err) {
      setError(err instanceof Error ? err.message : "PIN failed");
    }
  }

  async function downloadBackup() {
    const data = await api<unknown>("/settings/backup/");
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `ledgermind-backup-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function importCsv(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const result = await api<{ created: number; errors: string[] }>("/imports/csv/", {
        method: "POST",
        body: JSON.stringify({ account_id: accountId, csv_text: csvText }),
      });
      setMsg(`Imported ${result.created}${result.errors?.length ? ` · ${result.errors.length} errors` : ""}`);
      setCsvText("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Import failed");
    }
  }

  function logout() {
    clearTokens();
    window.location.href = `/${locale}/login`;
  }

  return (
    <div className="space-y-4">
      <h1 className="font-display text-xl font-bold">Settings</h1>

      <section className="rounded-2xl bg-white p-4 space-y-3">
        <h2 className="text-sm font-semibold">Language</h2>
        <div className="flex gap-2">
          {(["en", "hy", "ru"] as const).map((l) => (
            <button
              key={l}
              type="button"
              onClick={() => switchLocale(l)}
              className={`flex-1 rounded-xl py-2 text-sm font-semibold uppercase ${
                locale === l ? "bg-apricot text-white" : "bg-surface"
              }`}
            >
              {l}
            </button>
          ))}
        </div>
      </section>

      <section className="rounded-2xl bg-white p-4 space-y-3">
        <h2 className="text-sm font-semibold">Theme</h2>
        <div className="flex gap-2">
          {(["light", "dark"] as const).map((th) => (
            <button
              key={th}
              type="button"
              onClick={() => saveTheme(th)}
              className={`flex-1 rounded-xl py-2 text-sm font-semibold capitalize ${
                settings?.theme === th ? "bg-slate text-white" : "bg-surface"
              }`}
            >
              {th}
            </button>
          ))}
        </div>
      </section>

      <form onSubmit={setPinSubmit} className="rounded-2xl bg-white p-4 space-y-2">
        <h2 className="text-sm font-semibold">App PIN {settings?.pin_set ? "(set)" : ""}</h2>
        {settings?.pin_set && (
          <input
            className="w-full rounded-xl border border-slate/10 px-3 py-2"
            placeholder="Current PIN"
            type="password"
            inputMode="numeric"
            value={currentPin}
            onChange={(e) => setCurrentPin(e.target.value)}
          />
        )}
        <input
          className="w-full rounded-xl border border-slate/10 px-3 py-2"
          placeholder="New PIN (4–8 digits)"
          type="password"
          inputMode="numeric"
          value={pin}
          onChange={(e) => setPin(e.target.value)}
          required
        />
        <button type="submit" className="w-full rounded-xl bg-apricot py-2.5 text-sm font-semibold text-white">
          Save PIN
        </button>
      </form>

      <section className="rounded-2xl bg-white p-4 space-y-2">
        <h2 className="text-sm font-semibold">Backup</h2>
        <button
          type="button"
          onClick={downloadBackup}
          className="w-full rounded-xl border border-slate/20 py-2.5 text-sm font-semibold"
        >
          Download JSON backup
        </button>
      </section>

      <form onSubmit={importCsv} className="rounded-2xl bg-white p-4 space-y-2">
        <h2 className="text-sm font-semibold">Import CSV</h2>
        <select
          className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
          value={accountId}
          onChange={(e) => setAccountId(Number(e.target.value))}
        >
          {accounts.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name} ({a.currency})
            </option>
          ))}
        </select>
        <textarea
          className="w-full rounded-xl border border-slate/10 px-3 py-2 font-mono text-xs"
          rows={5}
          placeholder={"date,amount,type,title,note\n2026-01-15,1200,expense,Coffee,"}
          value={csvText}
          onChange={(e) => setCsvText(e.target.value)}
        />
        <button type="submit" className="w-full rounded-xl bg-slate py-2.5 text-sm font-semibold text-white">
          Import
        </button>
      </form>

      {msg && <p className="text-sm text-income">{msg}</p>}
      {error && <p className="text-sm text-expense">{error}</p>}

      <button type="button" onClick={logout} className="w-full rounded-xl bg-expense/10 py-3 text-sm font-semibold text-expense">
        Log out
      </button>
    </div>
  );
}
