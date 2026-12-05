"use client";

import { useCallback, useEffect, useState } from "react";
import { useTranslations } from "next-intl";

import { toast } from "@/components/ui/Toast";
import { api } from "@/lib/api";
import { chip, errorText } from "@/lib/format";

export type Account = { id: number; name: string; currency: string };
export type Party = { id: number; name: string; currency: string };
export type Row = Record<string, unknown>;

/** Load a list endpoint (plain array or `{results}`) and expose a safe mutation helper. */
export function useDuesList(path: string, onChanged: () => void) {
  const tc = useTranslations("common");
  const [rows, setRows] = useState<Row[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Row[] | { results: Row[] }>(path)
      .then((data) => setRows(Array.isArray(data) ? data : data.results))
      .catch((e) => setError(errorText(e, tc("failed"))))
      .finally(() => setLoaded(true));
  }, [path, tc]);

  useEffect(load, [load]);

  const act = useCallback(
    async (url: string, method: string, body?: object): Promise<boolean> => {
      setError("");
      try {
        await api(url, { method, body: body ? JSON.stringify(body) : undefined });
        toast(tc("done"));
        load();
        onChanged();
        return true;
      } catch (e) {
        setError(errorText(e, tc("failed")));
        return false;
      }
    },
    [load, onChanged, tc],
  );

  return { rows, loaded, load, act, error };
}

/** The user's people and businesses, for the party fields of cheques and installments. */
export function useParties(): Party[] {
  const [parties, setParties] = useState<Party[]>([]);
  useEffect(() => {
    api<Party[] | { results: Party[] }>("/dues/parties/")
      .then((data) => setParties(Array.isArray(data) ? data : data.results))
      .catch(() => setParties([]));
  }, []);
  return parties;
}

/** The user records every cash movement: pick the account (same currency) and submit. */
export function AccountPicker({
  accounts,
  currency,
  actions,
  withAmount = false,
}: {
  accounts: Account[];
  currency: string;
  actions: { label: string; onPick: (accountId: number, amount: string) => void }[];
  withAmount?: boolean;
}) {
  const t = useTranslations("dues");
  const tc = useTranslations("common");
  const options = accounts.filter((a) => a.currency === currency);
  const [picked, setPicked] = useState<number | null>(null);
  const [amount, setAmount] = useState("");
  // Derived, not initial state: accounts usually arrive after the row renders.
  const accountId = options.find((a) => a.id === picked)?.id ?? options[0]?.id;
  if (accountId === undefined) return <p className="mt-2 text-xs text-muted">{t("noAccountFor", { currency })}</p>;
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2">
      <select className="field w-auto py-1.5 text-xs" value={accountId} onChange={(e) => setPicked(Number(e.target.value))}>
        {options.map((a) => (
          <option key={a.id} value={a.id}>
            {a.name}
          </option>
        ))}
      </select>
      {withAmount && (
        <input
          className="field w-28 py-1.5 text-xs"
          placeholder={tc("amount")}
          inputMode="decimal"
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
        />
      )}
      {actions.map(({ label, onPick }) => (
        <button
          key={label}
          type="button"
          className={chip}
          disabled={withAmount && !amount}
          onClick={() => {
            onPick(accountId, amount);
            setAmount("");
          }}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

export const str = (v: unknown) => (v === null || v === undefined ? "" : String(v));
