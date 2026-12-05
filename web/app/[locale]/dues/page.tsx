"use client";

import { useCallback, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { ChequesTab } from "@/components/dues/ChequesTab";
import { InstallmentsTab } from "@/components/dues/InstallmentsTab";
import { NotesTab } from "@/components/dues/NotesTab";
import { PartiesTab } from "@/components/dues/PartiesTab";
import { RemindersTab } from "@/components/dues/RemindersTab";
import { Account } from "@/components/dues/shared";
import { Icon, IconName } from "@/components/ui/Icon";
import { api } from "@/lib/api";

type Tab = "hub" | "parties" | "notes" | "cheques" | "installments" | "reminders";
const TABS: Tab[] = ["hub", "parties", "notes", "cheques", "installments", "reminders"];
const TILES = ["parties", "notes", "transactions", "installments", "cheques", "accounts"] as const;
const TAB_ICONS: Record<Tab, IconName> = { hub: "home", parties: "users", notes: "note", cheques: "cheque", installments: "layers", reminders: "clock" };
const TILE_ICONS: Record<(typeof TILES)[number], IconName> = {
  parties: "users",
  notes: "note",
  transactions: "list",
  installments: "layers",
  cheques: "cheque",
  accounts: "card",
};

export default function DuesPage() {
  const t = useTranslations("dues");
  const locale = useLocale();
  const [tab, setTab] = useState<Tab>("hub");
  const [hub, setHub] = useState<Record<string, unknown> | null>(null);
  const [accounts, setAccounts] = useState<Account[]>([]);

  // After any change: hub counts and balances (pickers) may have moved.
  const refresh = useCallback(() => {
    api<Record<string, unknown>>("/dues/hub/").then(setHub).catch(() => undefined);
    api<Account[]>("/ledger/accounts/").then(setAccounts).catch(() => undefined);
  }, []);

  useEffect(() => {
    const requested = new URLSearchParams(window.location.search).get("tab") as Tab | null;
    if (requested && TABS.includes(requested)) setTab(requested);
    refresh();
  }, [refresh]);

  return (
    <div className="space-y-6">
      <div className="page-head">
        <h2 className="page-title">{t("title")}</h2>
      </div>
      <div className="seg flex-wrap">
        {TABS.map((key) => (
          <button key={key} type="button" aria-pressed={tab === key} onClick={() => setTab(key)} className="inline-flex items-center gap-2">
            <Icon name={TAB_ICONS[key]} className="h-4 w-4" />
            {t(`tabs.${key}`)}
          </button>
        ))}
      </div>

      {tab === "hub" && (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {TILES.map((key) => (
            <button
              key={key}
              type="button"
              onClick={() => {
                if (key === "transactions") window.location.href = `/${locale}/transactions`;
                else if (key === "accounts") window.location.href = `/${locale}/accounts`;
                else setTab(key);
              }}
              className="card group flex items-center gap-4 p-5 text-left transition hover:-translate-y-0.5 hover:shadow-lift"
            >
              <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-apricot-soft text-apricot transition group-hover:bg-apricot group-hover:text-white">
                <Icon name={TILE_ICONS[key]} className="h-5 w-5" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="text-sm font-semibold text-muted">{t(`tiles.${key}`)}</div>
                <div className="amount mt-0.5 font-display text-2xl font-bold">{String(hub?.[key] ?? 0)}</div>
              </div>
              <Icon name="right" className="h-4 w-4 text-muted" />
            </button>
          ))}
        </div>
      )}
      {tab === "parties" && <PartiesTab accounts={accounts} onChanged={refresh} />}
      {tab === "notes" && <NotesTab onChanged={refresh} />}
      {tab === "cheques" && <ChequesTab accounts={accounts} onChanged={refresh} />}
      {tab === "installments" && <InstallmentsTab accounts={accounts} onChanged={refresh} />}
      {tab === "reminders" && <RemindersTab onChanged={refresh} />}
    </div>
  );
}
