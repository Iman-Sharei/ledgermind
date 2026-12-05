"use client";

import { FormEvent, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import Link from "next/link";
import { useRouter } from "next/navigation";

import { Icon } from "@/components/ui/Icon";
import { toast } from "@/components/ui/Toast";
import { api } from "@/lib/api";
import { errorText, input, money, today } from "@/lib/format";
import { evalAmount, isSum } from "@/lib/calc";

type Account = { id: number; name: string; currency: string };
type Category = { id: number; name: string; kind: string; children?: { id: number; name: string }[] };
type CategorySuggestion = { category_id: number; name: string; confidence: number; source: string };
type FxRate = { rate: string; as_of: string };

export default function NewTransactionPage() {
  const t = useTranslations("common");
  const router = useRouter();
  const tn = useTranslations("newTxn");
  const tAgent = useTranslations("agent");
  const locale = useLocale();
  const [mode, setMode] = useState<"expense" | "income" | "transfer">("expense");
  const [amount, setAmount] = useState("");
  const [accountId, setAccountId] = useState<number | "">("");
  const [fromId, setFromId] = useState<number | "">("");
  const [toId, setToId] = useState<number | "">("");
  const [categoryId, setCategoryId] = useState<number | "">("");
  const [title, setTitle] = useState("");
  const [note, setNote] = useState("");
  const [occurredOn, setOccurredOn] = useState(today);
  const [toAmount, setToAmount] = useState("");
  const [rate, setRate] = useState("");
  const [fee, setFee] = useState("");
  const [storedRate, setStoredRate] = useState<FxRate | null>(null);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [error, setError] = useState("");
  const [suggestions, setSuggestions] = useState<CategorySuggestion[]>([]);

  useEffect(() => {
    api<Account[]>("/ledger/accounts/").then((a) => {
      setAccounts(a);
      if (a[0]) {
        setAccountId(a[0].id);
        setFromId(a[0].id);
        if (a[1]) setToId(a[1].id);
      }
    });
    api<Category[]>("/ledger/categories/").then(setCategories).catch(() => undefined);
  }, []);

  const filteredCats = categories.filter((c) => c.kind === mode);
  const from = accounts.find((a) => a.id === fromId);
  const to = accounts.find((a) => a.id === toId);
  const crossCurrency = mode === "transfer" && !!from && !!to && from.currency !== to.currency;
  const pair = crossCurrency && from && to ? `${from.currency}:${to.currency}` : "";

  // Cross-currency: suggest the stored rate (the user can still type what really arrived).
  useEffect(() => {
    setStoredRate(null);
    if (!pair) return;
    const [base, quote] = pair.split(":");
    api<FxRate>(`/ledger/fx-rate/?base=${base}&quote=${quote}`).then(setStoredRate).catch(() => undefined);
  }, [pair]);

  // Assist only: suggests a category for the title the user typed; the user still saves the transaction.
  useEffect(() => {
    const text = title.trim();
    if (mode === "transfer" || text.length < 3) {
      setSuggestions([]);
      return;
    }
    const handle = setTimeout(() => {
      api<CategorySuggestion[]>("/agent/categorize/", { method: "POST", body: JSON.stringify({ title: text, type: mode }) })
        .then(setSuggestions)
        .catch(() => setSuggestions([])); // agent disabled: the form works without it
    }, 400);
    return () => clearTimeout(handle);
  }, [title, mode]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    const total = evalAmount(amount);
    if (total === null) {
      setError(tn("badAmount"));
      return;
    }
    try {
      if (mode === "transfer") {
        const fx = crossCurrency ? { ...(toAmount ? { to_amount: toAmount } : {}), ...(rate ? { fx_rate: rate } : {}) } : {};
        await api("/ledger/transfers/", {
          method: "POST",
          body: JSON.stringify({
            amount: total,
            from_account_id: fromId,
            to_account_id: toId,
            title,
            note,
            occurred_on: occurredOn,
            ...fx,
            ...(fee ? { fee } : {}),
          }),
        });
      } else {
        await api("/ledger/transactions/", {
          method: "POST",
          body: JSON.stringify({
            type: mode,
            amount: total,
            account_id: accountId,
            category_id: categoryId || null,
            title,
            note,
            occurred_on: occurredOn,
          }),
        });
      }
      toast(t("saved"));
      router.push(`/${locale}`);
    } catch (err) {
      setError(errorText(err, t("failed")));
    }
  }

  const accountOptions = accounts.map((a) => (
    <option key={a.id} value={a.id}>
      {a.name} ({a.currency})
    </option>
  ));

  const current = mode === "transfer" ? from : accounts.find((a) => a.id === accountId);
  const tone = mode === "expense" ? "text-expense" : mode === "income" ? "text-income" : "text-transfer";

  return (
    <form onSubmit={onSubmit} className="mx-auto max-w-3xl">
      <div className="card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-line px-8 py-5">
          <h2 className="font-display text-lg font-bold">{tn("title")}</h2>
          <div className="seg">
            {(["expense", "income", "transfer"] as const).map((k) => (
              <button key={k} type="button" aria-pressed={mode === k} onClick={() => setMode(k)}>
                {t(k)}
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-6 px-8 py-7">
          {accounts.length === 0 && <p className="notice-error">{tn("noAccounts")}</p>}
          <label className="block">
            <span className="label">{t("amount")}</span>
            <div className="flex items-baseline gap-3 rounded-2xl border border-line bg-surface/60 px-5 py-4 focus-within:border-apricot/60 focus-within:ring-4 focus-within:ring-apricot/10">
              <span className={`font-display text-3xl font-bold ${tone}`}>{mode === "expense" ? "−" : mode === "income" ? "+" : "⇄"}</span>
              <input
                className={`amount w-full bg-transparent font-display text-4xl font-bold outline-none placeholder:text-muted/40 ${tone}`}
                placeholder="0.00"
                inputMode="decimal"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                onBlur={() => isSum(amount) && setAmount((v) => evalAmount(v) ?? v)}
                required
                autoFocus
              />
              <span className="text-sm font-bold text-muted">{current?.currency ?? ""}</span>
            </div>
            <span className={`mt-1.5 block text-xs ${isSum(amount) && evalAmount(amount) === null ? "text-expense" : "text-muted"}`}>
              {isSum(amount) ? (evalAmount(amount) === null ? tn("badAmount") : `= ${money(evalAmount(amount), locale)}`) : tn("calcHint")}
            </span>
          </label>

          <div className="grid gap-5 md:grid-cols-2">
            <label className="block md:col-span-2">
              <span className="label">{t("title")}</span>
              <input className={input} placeholder={t("title")} value={title} onChange={(e) => setTitle(e.target.value)} />
              {mode !== "transfer" && suggestions.length > 0 && (
                <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
                  <span className="inline-flex items-center gap-1 font-semibold text-agent">
                    <Icon name="sparkles" className="h-3.5 w-3.5" />
                    {tAgent("suggested")}
                  </span>
                  {suggestions.map((s) => (
                    <button
                      key={s.category_id}
                      type="button"
                      onClick={() => setCategoryId(s.category_id)}
                      className={`rounded-lg px-2.5 py-1 font-semibold transition ${categoryId === s.category_id ? "bg-agent-deep text-white" : "bg-agent-soft text-agent hover:bg-agent/15"}`}
                    >
                      {s.name}
                    </button>
                  ))}
                </div>
              )}
            </label>
            {mode === "transfer" ? (
              <>
                <label className="block">
                  <span className="label">{tn("from")}</span>
                  <select className={input} value={fromId} onChange={(e) => setFromId(Number(e.target.value))}>
                    {accountOptions}
                  </select>
                </label>
                <label className="block">
                  <span className="label">{tn("to")}</span>
                  <select className={input} value={toId} onChange={(e) => setToId(Number(e.target.value))}>
                    {accountOptions}
                  </select>
                </label>
                {crossCurrency && from && to && (
                  <div className="grid gap-3 rounded-2xl border border-transfer/15 bg-transfer/[0.05] p-4 md:col-span-2 md:grid-cols-2">
                    <p className="text-xs text-muted md:col-span-2">
                      {storedRate
                        ? tn("storedRate", { base: from.currency, quote: to.currency, rate: String(Number(storedRate.rate)), date: storedRate.as_of })
                        : tn("noRate")}
                    </p>
                    <input
                      className={input}
                      inputMode="decimal"
                      placeholder={tn("received", { currency: to.currency })}
                      value={toAmount}
                      onChange={(e) => setToAmount(e.target.value)}
                    />
                    <input
                      className={input}
                      inputMode="decimal"
                      placeholder={tn("rate", { base: from.currency, quote: to.currency })}
                      value={rate}
                      onChange={(e) => setRate(e.target.value)}
                    />
                  </div>
                )}
                <label className="block">
                  <span className="label">{tn("fee", { currency: from?.currency ?? "" })}</span>
                  <input className={input} inputMode="decimal" placeholder="0" value={fee} onChange={(e) => setFee(e.target.value)} />
                </label>
              </>
            ) : (
              <>
                <label className="block">
                  <span className="label">{t("account")}</span>
                  <select className={input} value={accountId} onChange={(e) => setAccountId(Number(e.target.value))}>
                    {accountOptions}
                  </select>
                </label>
                <label className="block">
                  <span className="label">{t("category")}</span>
                  <select className={input} value={categoryId} onChange={(e) => setCategoryId(e.target.value ? Number(e.target.value) : "")}>
                    <option value="">{t("noCategory")}</option>
                    {filteredCats.map((c) => [
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>,
                      ...(c.children ?? []).map((ch) => (
                        <option key={ch.id} value={ch.id}>
                          {`  — ${ch.name}`}
                        </option>
                      )),
                    ])}
                  </select>
                </label>
              </>
            )}
            <label className="block">
              <span className="label">{t("date")}</span>
              <input type="date" className={input} value={occurredOn} onChange={(e) => setOccurredOn(e.target.value)} />
            </label>
            <label className="block md:col-span-2">
              <span className="label">{t("note")}</span>
              <textarea className={input} placeholder={t("note")} rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
            </label>
          </div>
          {error && <p className="notice-error">{error}</p>}
        </div>

        <div className="flex items-center justify-end gap-3 border-t border-line bg-surface/50 px-8 py-4">
          <Link href={`/${locale}`} className="btn-ghost">
            {t("cancel")}
          </Link>
          <button type="submit" className="btn-primary min-w-[160px]">
            <Icon name="check" className="h-4 w-4" strokeWidth={2.4} />
            {t("save")}
          </button>
        </div>
      </div>
    </form>
  );
}
