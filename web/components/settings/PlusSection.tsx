"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { toast } from "@/components/ui/Toast";
import { api } from "@/lib/api";
import { chip, errorText, primaryBtn } from "@/lib/format";

type State = {
  billing_enabled: boolean;
  status: string | null;
  current_period_end: string | null;
  cancel_at_period_end: boolean;
  grace_until: string | null;
  active: boolean;
  checkout_available: boolean;
  portal_available: boolean;
  cancel_available: boolean;
  features: Record<string, boolean>;
};

/** LedgerMind Plus: nothing to buy while billing is off (every feature is free). */
export function PlusSection() {
  const t = useTranslations("plus");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [state, setState] = useState<State | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<State>("/billing/subscription/").then(setState).catch(() => setState(null));
  }, []);

  async function upgrade() {
    setError("");
    try {
      const { url } = await api<{ url: string }>("/billing/checkout/", { method: "POST" });
      window.location.href = url; // the provider's hosted checkout: card details never pass through LedgerMind
    } catch (e) {
      setError(errorText(e, tc("failed")));
    }
  }

  // The provider's customer portal: card, invoices, cancel. Also a hosted page, so no card data here.
  async function portal() {
    setError("");
    try {
      const { url } = await api<{ url: string }>("/billing/portal/", { method: "POST" });
      window.location.href = url;
    } catch (e) {
      setError(errorText(e, tc("failed")));
    }
  }

  async function renewal(stop: boolean) {
    if (stop && !window.confirm(t("stopConfirm"))) return;
    setError("");
    try {
      setState(await api<State>("/billing/cancel/", { method: "POST", body: JSON.stringify({ cancel_at_period_end: stop }) }));
      toast(t(stop ? "stopped" : "resumed"));
    } catch (e) {
      setError(errorText(e, tc("failed")));
    }
  }

  if (!state) return null;
  if (!state.billing_enabled) return <p className="text-sm text-muted">{t("allFree")}</p>;
  const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(locale, { dateStyle: "medium" }) : null);
  const until = day(state.current_period_end);
  const grace = day(state.grace_until);
  return (
    <div className="space-y-2 text-sm">
      <p className={state.active ? "text-income" : "text-muted"}>
        {state.active ? (until ? t(state.cancel_at_period_end ? "endsOn" : "activeUntil", { date: until }) : t("active")) : t("inactive")}
      </p>
      {grace && <p className="notice-error text-xs">{t("grace", { date: grace })}</p>}
      <ul className="space-y-1 text-xs">
        {Object.entries(state.features).map(([feature, allowed]) => (
          <li key={feature} className="flex justify-between">
            <span>{t(`features.${feature}` as "features.agent")}</span>
            <span className={allowed ? "text-income" : "text-muted"}>{allowed ? "✓" : "🔒"}</span>
          </li>
        ))}
      </ul>
      {!state.active && state.checkout_available && (
        <button type="button" className={primaryBtn} onClick={upgrade}>
          {t("upgrade")}
        </button>
      )}
      {(state.portal_available || state.cancel_available) && (
        <div className="flex flex-wrap gap-2 pt-1">
          {state.portal_available && (
            <button type="button" className={chip} onClick={portal}>
              {t("manage")}
            </button>
          )}
          {state.cancel_available && state.active && (
            <button type="button" className={chip} onClick={() => renewal(!state.cancel_at_period_end)}>
              {t(state.cancel_at_period_end ? "resume" : "stop")}
            </button>
          )}
        </div>
      )}
      {error && <p className="text-xs text-expense">{error}</p>}
    </div>
  );
}
