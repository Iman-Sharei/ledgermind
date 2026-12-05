"use client";

import { FormEvent, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import Link from "next/link";

import { Swatches } from "@/components/ui/Swatches";
import { api } from "@/lib/api";
import { CURRENCIES, errorText, input } from "@/lib/format";

export default function NewAccountPage() {
  const t = useTranslations("accounts");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [kind, setKind] = useState("other");
  const [name, setName] = useState("");
  const [currency, setCurrency] = useState("AMD");
  const [initial, setInitial] = useState("0");
  const [bankLabel, setBankLabel] = useState("");
  const [last4, setLast4] = useState("");
  const [trackBalance, setTrackBalance] = useState(true);
  const [color, setColor] = useState("");
  const [error, setError] = useState("");

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api("/ledger/accounts/", {
        method: "POST",
        body: JSON.stringify({
          kind,
          name,
          currency,
          initial_balance: trackBalance ? initial.trim() || "0" : "0",
          bank_label: bankLabel,
          card_number_last4: last4,
          track_balance: trackBalance,
          color,
        }),
      });
      window.location.href = `/${locale}/accounts`;
    } catch (err) {
      setError(errorText(err, tc("failed")));
    }
  }

  return (
    <form onSubmit={onSubmit} className="card mx-auto max-w-2xl overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-line px-8 py-5">
        <h2 className="font-display text-lg font-bold">{t("add")}</h2>
        <div className="seg">
          {(["bank_card", "other"] as const).map((k) => (
            <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(k)}>
              {t(`kinds.${k}`)}
            </button>
          ))}
        </div>
      </div>
      <div className="grid gap-5 px-8 py-7 md:grid-cols-2">
        <label className="block md:col-span-2">
          <span className="label">{tc("name")}</span>
          <input className={input} value={name} onChange={(e) => setName(e.target.value)} required autoFocus />
        </label>
        <label className="block">
          <span className="label">{tc("currency")}</span>
          <select className={input} value={currency} onChange={(e) => setCurrency(e.target.value)}>
            {CURRENCIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>
        {trackBalance ? (
          <label className="block">
            <span className="label">{t("initialBalance")}</span>
            <input className={input} placeholder="0" inputMode="decimal" value={initial} onChange={(e) => setInitial(e.target.value)} />
          </label>
        ) : (
          <div />
        )}
        {kind === "bank_card" && (
          <>
            <label className="block">
              <span className="label">{t("bankLabel")}</span>
              <input className={input} value={bankLabel} onChange={(e) => setBankLabel(e.target.value)} />
            </label>
            <label className="block">
              <span className="label">{t("last4")}</span>
              <input className={input} inputMode="numeric" value={last4} onChange={(e) => setLast4(e.target.value.replace(/\D/g, "").slice(0, 4))} />
            </label>
          </>
        )}
        <div className="md:col-span-2">
          <span className="label">{t("color")}</span>
          <Swatches value={color} onChange={setColor} label={t("color")} />
        </div>
        <label className="flex cursor-pointer items-center gap-3 text-sm md:col-span-2">
          <input type="checkbox" className="toggle" checked={trackBalance} onChange={(e) => setTrackBalance(e.target.checked)} />
          {t("trackBalance")}
        </label>
        {error && <p className="notice-error md:col-span-2">{error}</p>}
      </div>
      <div className="flex justify-end gap-3 border-t border-line bg-surface/50 px-8 py-4">
        <Link href={`/${locale}/accounts`} className="btn-ghost">
          {tc("cancel")}
        </Link>
        <button type="submit" className="btn-primary min-w-[160px]">
          {tc("save")}
        </button>
      </div>
    </form>
  );
}
