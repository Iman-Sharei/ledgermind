"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";

import { CountUp } from "@/components/ui/CountUp";
import { Icon } from "@/components/ui/Icon";
import { Skeleton } from "@/components/ui/Skeleton";
import { toast } from "@/components/ui/Toast";
import { Swatches } from "@/components/ui/Swatches";
import { api } from "@/lib/api";
import { errorText, input } from "@/lib/format";

type Account = {
  id: number;
  kind: string;
  name: string;
  currency: string;
  balance: string;
  card_number_last4: string;
  bank_label: string;
  color: string;
  track_balance: boolean;
  is_archived: boolean;
};

const CARD_TINTS = ["#2A5F8F", "#E36A2E", "#1F8A5B", "#6B4E9B", "#14233A"];

export default function AccountsPage() {
  const t = useTranslations("accounts");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  const [editing, setEditing] = useState<number | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Account[]>(`/ledger/accounts/?include_archived=${showArchived}`)
      .then(setAccounts)
      .catch((e) => setError(errorText(e, tc("failed"))));
  }, [showArchived, tc]);

  useEffect(load, [load]);

  async function patch(id: number, body: object) {
    setError("");
    try {
      await api(`/ledger/accounts/${id}/`, { method: "PATCH", body: JSON.stringify(body) });
      setEditing(null);
      toast(tc("saved"));
      load();
    } catch (e) {
      setError(errorText(e, tc("failed")));
    }
  }

  async function archive(id: number) {
    setError("");
    try {
      await api(`/ledger/accounts/${id}/`, { method: "DELETE" });
      toast(tc("done"));
      load();
    } catch (e) {
      setError(errorText(e, tc("failed")));
    }
  }

  return (
    <div className="space-y-6">
      <div className="page-head">
        <div>
          <h2 className="page-title">{t("title")}</h2>
          <label className="mt-2 flex cursor-pointer items-center gap-2 text-sm text-muted">
            <input type="checkbox" className="toggle" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
            {t("showArchived")}
          </label>
        </div>
        <Link href={`/${locale}/accounts/new`} className="btn-primary">
          <Icon name="plus" className="h-4 w-4" strokeWidth={2.4} />
          {t("add")}
        </Link>
      </div>
      {error && <p className="notice-error">{error}</p>}
      {accounts === null && !error && (
        <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3" role="status" aria-busy>
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-[196px] rounded-2xl" />
          ))}
        </div>
      )}
      <ul className="stagger grid gap-5 md:grid-cols-2 xl:grid-cols-3">
        {accounts?.map((a, i) => {
          // An account without its own color gets one from the brand palette (6-digit hex: an alpha is appended below).
          const tint = /^#[0-9a-f]{6}$/i.test(a.color) ? a.color : CARD_TINTS[i % CARD_TINTS.length];
          return (
            <li key={a.id} className={`card overflow-hidden ${a.is_archived ? "opacity-60" : ""}`}>
              <div
                className="relative overflow-hidden p-5 text-white"
                style={{ background: `linear-gradient(135deg, ${tint} 0%, ${tint}cc 55%, #0E1A2B 140%)` }}
              >
                <div className="pointer-events-none absolute -right-10 -top-10 h-32 w-32 rounded-full bg-white/10" />
                <div className="relative flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="truncate font-display text-base font-bold">{a.name}</div>
                    <div className="truncate text-xs text-white/70">
                      {t(`kinds.${a.kind}` as "kinds.other")}
                      {a.bank_label ? ` · ${a.bank_label}` : ""}
                    </div>
                  </div>
                  <span className="rounded-md bg-white/15 px-2 py-0.5 text-[11px] font-bold">{a.currency}</span>
                </div>
                <div className="amount relative mt-6 font-display text-2xl font-bold">{a.track_balance ? <CountUp value={a.balance} /> : "—"}</div>
                <div className="relative mt-1 flex justify-between text-xs text-white/70">
                  <span>{a.card_number_last4 ? `•••• ${a.card_number_last4}` : ""}</span>
                  <span>
                    {a.is_archived ? t("archived") : ""}
                    {!a.track_balance ? t("untracked") : ""}
                  </span>
                </div>
              </div>
              <div className="flex items-center gap-2 px-4 py-3">
                <button type="button" className="btn-chip" onClick={() => setEditing(editing === a.id ? null : a.id)}>
                  <Icon name="pencil" className="h-3.5 w-3.5" />
                  {tc("edit")}
                </button>
                {a.is_archived ? (
                  <button type="button" className="btn-chip" onClick={() => patch(a.id, { is_archived: false })}>
                    {t("restore")}
                  </button>
                ) : (
                  <button type="button" className="btn-chip" onClick={() => archive(a.id)}>
                    <Icon name="archive" className="h-3.5 w-3.5" />
                    {t("archive")}
                  </button>
                )}
              </div>
              {editing === a.id && <EditAccount account={a} onSave={(body) => patch(a.id, body)} />}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function EditAccount({ account, onSave }: { account: Account; onSave: (body: object) => void }) {
  const t = useTranslations("accounts");
  const tc = useTranslations("common");
  const [name, setName] = useState(account.name);
  const [bankLabel, setBankLabel] = useState(account.bank_label);
  const [last4, setLast4] = useState(account.card_number_last4);
  const [color, setColor] = useState(account.color || "");

  function submit(e: FormEvent) {
    e.preventDefault();
    onSave({ name, bank_label: bankLabel, card_number_last4: last4, color });
  }

  return (
    <form onSubmit={submit} className="animate-pop space-y-3 border-t border-line bg-surface/50 p-4">
      <input className={input} value={name} onChange={(e) => setName(e.target.value)} placeholder={tc("name")} required />
      <input className={input} value={bankLabel} onChange={(e) => setBankLabel(e.target.value)} placeholder={t("bankLabel")} />
      <input
        className={input}
        value={last4}
        onChange={(e) => setLast4(e.target.value.replace(/\D/g, "").slice(0, 4))}
        placeholder={t("last4")}
        inputMode="numeric"
      />
      <Swatches value={color} onChange={setColor} label={t("color")} />
      <button type="submit" className="btn-dark w-full py-2">
        {tc("save")}
      </button>
    </form>
  );
}
