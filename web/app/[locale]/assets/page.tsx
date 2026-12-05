"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { CountUp } from "@/components/ui/CountUp";
import { Icon } from "@/components/ui/Icon";
import { Skeleton } from "@/components/ui/Skeleton";
import { toast } from "@/components/ui/Toast";
import { api } from "@/lib/api";
import { CURRENCIES, errorText, input, money, shortDate, today } from "@/lib/format";

type Asset = { id: number; name: string; current_value: string; currency: string; asset_type: string };
type Summary = { total_value: string; total_currency?: string; total_by_currency?: Record<string, string>; assets: Asset[] };
type Account = { id: number; name: string; currency: string };
type AssetTxn = { id: number; mode: string; amount: string; occurred_on: string; note: string; linked_transaction: number | null };

const TYPES = ["gold", "crypto", "property", "other"] as const;
const TYPE_TINT: Record<string, string> = {
  gold: "bg-gold/15 text-gold-ink",
  crypto: "bg-violet/10 text-violet",
  property: "bg-agent/10 text-agent",
  other: "bg-surface text-muted",
};

export default function AssetsPage() {
  const t = useTranslations("assets");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [data, setData] = useState<Summary | null>(null);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [name, setName] = useState("");
  const [assetType, setAssetType] = useState("gold");
  const [value, setValue] = useState("");
  const [currency, setCurrency] = useState("AMD");
  const [open, setOpen] = useState<number | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Summary>("/assets/summary/").then(setData).catch((e) => setError(errorText(e, tc("failed"))));
  }, [tc]);

  useEffect(() => {
    load();
    api<Account[]>("/ledger/accounts/").then(setAccounts).catch(() => undefined);
  }, [load]);

  async function run(fn: () => Promise<unknown>) {
    setError("");
    try {
      await fn();
      toast(tc("done"));
      load();
    } catch (e) {
      setError(errorText(e, tc("failed")));
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    run(async () => {
      await api("/assets/", {
        method: "POST",
        body: JSON.stringify({ name, asset_type: assetType, currency, current_value: value || "0" }),
      });
      setName("");
      setValue("");
    });
  }

  const others = Object.entries(data?.total_by_currency ?? {}).filter(([c]) => c !== data?.total_currency);

  const typeLabel = (a: Asset) => (TYPES.includes(a.asset_type as (typeof TYPES)[number]) ? t(`types.${a.asset_type}` as "types.gold") : a.asset_type);

  return (
    <div className="space-y-6">
      <div className="page-head">
        <div>
          <h2 className="page-title">{t("title")}</h2>
          <p className="page-sub">{t("hint")}</p>
        </div>
      </div>

      <section className="relative overflow-hidden rounded-3xl bg-navy p-8 text-white shadow-lift dark:bg-navy-2 dark:ring-1 dark:ring-white/[0.06]">
        <div className="pointer-events-none absolute -right-16 -top-24 h-64 w-64 rounded-full bg-[#C9A227]/25 blur-3xl" />
        <p className="relative text-[11px] font-semibold uppercase tracking-[0.12em] text-white/50">{t("nonCash")}</p>
        <p className="amount relative mt-2 font-display text-[40px] font-bold leading-none">
          <CountUp value={data?.total_value ?? "0"} /> <span className="text-lg font-semibold text-white/50">{data?.total_currency ?? ""}</span>
        </p>
        {others.length > 0 && (
          <div className="relative mt-4 flex flex-wrap gap-2">
            {others.map(([c, v]) => (
              <span key={c} className="amount rounded-lg bg-white/[0.08] px-3 py-1.5 text-sm font-semibold ring-1 ring-white/10">
                {money(v, locale)} <span className="text-xs text-white/50">{c}</span>
              </span>
            ))}
          </div>
        )}
      </section>

      {error && <p className="notice-error">{error}</p>}

      <div className="grid items-start gap-6 lg:grid-cols-[360px_minmax(0,1fr)]">
        <form onSubmit={onSubmit} className="card-pad space-y-4 lg:sticky lg:top-24">
          <h3 className="card-title flex items-center gap-2">
            <Icon name="gem" className="h-[18px] w-[18px] text-apricot" />
            {t("add")}
          </h3>
          <label className="block">
            <span className="label">{tc("name")}</span>
            <input className={input} value={name} onChange={(e) => setName(e.target.value)} required />
          </label>
          <label className="block">
            <span className="label">{t("type")}</span>
            <select className={input} value={assetType} onChange={(e) => setAssetType(e.target.value)}>
              {TYPES.map((k) => (
                <option key={k} value={k}>
                  {t(`types.${k}`)}
                </option>
              ))}
            </select>
          </label>
          <div className="grid grid-cols-[minmax(0,1fr)_96px] gap-2">
            <label className="block">
              <span className="label">{t("value")}</span>
              <input className={input} placeholder="0" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} />
            </label>
            <label className="block">
              <span className="label">{tc("currency")}</span>
              <select className={input} value={currency} onChange={(e) => setCurrency(e.target.value)}>
                {CURRENCIES.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </label>
          </div>
          <button type="submit" className="btn-primary w-full">
            {t("add")}
          </button>
        </form>

        {!data && !error ? (
          <div className="space-y-3" role="status" aria-busy>
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-[84px] rounded-2xl" />
            ))}
          </div>
        ) : data && data.assets.length === 0 ? (
          <div className="empty flex flex-col items-center gap-3 py-16">
            <Icon name="gem" className="h-8 w-8 text-muted/50" />
            {t("hint")}
          </div>
        ) : (
          <ul className="stagger space-y-3">
            {data?.assets.map((a) => (
              <li key={a.id} className={`card overflow-hidden transition ${open === a.id ? "ring-2 ring-apricot/40" : ""}`}>
                <button type="button" className="flex w-full items-center gap-4 p-5 text-left hover:bg-surface/50" onClick={() => setOpen(open === a.id ? null : a.id)}>
                  <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${TYPE_TINT[a.asset_type] ?? TYPE_TINT.other}`}>
                    <Icon name="gem" className="h-5 w-5" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-semibold">{a.name}</div>
                    <div className="text-xs text-muted">{typeLabel(a)}</div>
                  </div>
                  <div className="amount text-right font-display text-lg font-bold">
                    <CountUp value={a.current_value} /> <span className="text-xs font-semibold text-muted">{a.currency}</span>
                  </div>
                  <Icon name="down" className={`h-4 w-4 text-muted transition ${open === a.id ? "rotate-180" : ""}`} />
                </button>
                {open === a.id && <AssetPanel asset={a} accounts={accounts.filter((x) => x.currency === a.currency)} run={run} />}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function AssetPanel({
  asset,
  accounts,
  run,
}: {
  asset: Asset;
  accounts: Account[];
  run: (fn: () => Promise<unknown>) => Promise<void>;
}) {
  const t = useTranslations("assets");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [mode, setMode] = useState<"buy" | "sell">("buy");
  const [amount, setAmount] = useState("");
  const [accountId, setAccountId] = useState<string>("");
  const [tradeOn, setTradeOn] = useState(today);
  const [tradeNote, setTradeNote] = useState("");
  const [revalue, setRevalue] = useState(asset.current_value);
  const [history, setHistory] = useState<AssetTxn[] | null>(null);

  const loadHistory = useCallback(() => {
    api<AssetTxn[]>(`/assets/transactions/?asset_id=${asset.id}`).then(setHistory).catch(() => setHistory([]));
  }, [asset.id]);

  useEffect(loadHistory, [loadHistory]);

  function trade(e: FormEvent) {
    e.preventDefault();
    run(async () => {
      await api("/assets/transactions/", {
        method: "POST",
        body: JSON.stringify({
          asset_id: asset.id,
          mode,
          amount,
          occurred_on: tradeOn,
          note: tradeNote,
          link_cash: Boolean(accountId),
          account_id: accountId ? Number(accountId) : null,
        }),
      });
      setAmount("");
      setTradeNote("");
      loadHistory();
    });
  }

  return (
    <div className="grid animate-pop gap-6 border-t border-line bg-surface/40 p-5 md:grid-cols-2">
      <div className="space-y-4">
        <form onSubmit={trade} className="space-y-3">
          <div className="seg">
            {(["buy", "sell"] as const).map((m) => (
              <button key={m} type="button" aria-pressed={mode === m} onClick={() => setMode(m)}>
                {t(m)}
              </button>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-2">
            <input className={input} placeholder={tc("amount")} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} required />
            <select className={input} value={accountId} onChange={(e) => setAccountId(e.target.value)} aria-label={t("linkCash")}>
              <option value="">{t("noCash")}</option>
              {accounts.map((acc) => (
                <option key={acc.id} value={acc.id}>
                  {t("linkCash")} {acc.name}
                </option>
              ))}
            </select>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <input type="date" className={input} value={tradeOn} onChange={(e) => setTradeOn(e.target.value)} aria-label={tc("date")} />
            <input className={input} placeholder={tc("note")} value={tradeNote} onChange={(e) => setTradeNote(e.target.value)} />
          </div>
          <button type="submit" className="btn-dark">
            {t(mode)}
          </button>
        </form>
        <form
          className="flex gap-2 border-t border-line pt-4"
          onSubmit={(e) => {
            e.preventDefault();
            run(() => api(`/assets/${asset.id}/`, { method: "PATCH", body: JSON.stringify({ current_value: revalue }) }));
          }}
        >
          <input className={input} inputMode="decimal" value={revalue} onChange={(e) => setRevalue(e.target.value)} aria-label={t("revalue")} />
          <button type="submit" className="btn-secondary">
            {t("revalue")}
          </button>
        </form>
        <button
          type="button"
          className="btn-ghost px-0 text-expense hover:bg-transparent hover:text-expense"
          onClick={() => window.confirm(tc("confirmDelete")) && run(() => api(`/assets/${asset.id}/`, { method: "DELETE" }))}
        >
          <Icon name="trash" className="h-4 w-4" />
          {tc("delete")}
        </button>
      </div>
      <div>
        <p className="eyebrow mb-2">{t("history")}</p>
        {history?.length === 0 && <p className="text-sm text-muted">{t("noHistory")}</p>}
        <ul className="divide-y divide-line rounded-xl border border-line bg-raised text-sm">
          {history?.map((h) => (
            <li key={h.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
              <span className="flex items-center gap-2">
                <span className={`badge ${h.mode === "buy" ? "bg-income/10 text-income" : "bg-expense/10 text-expense"}`}>{t(h.mode as "buy")}</span>
                <span className="text-muted">{shortDate(h.occurred_on, locale)}</span>
                {h.linked_transaction ? <Icon name="card" className="h-4 w-4 text-muted" /> : null}
                {h.note ? <span className="max-w-[160px] truncate text-xs text-muted">{h.note}</span> : null}
              </span>
              <span className="amount font-semibold">{money(h.amount, locale)}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
