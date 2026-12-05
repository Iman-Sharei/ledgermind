"use client";

import { Fragment, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";

import { TxnEditForm } from "@/components/TxnEditForm";
import { Icon, IconName } from "@/components/ui/Icon";
import { RowsSkeleton } from "@/components/ui/Skeleton";
import { toast } from "@/components/ui/Toast";
import { api } from "@/lib/api";
import { SEARCH_EVENT, errorText, flow, input, money, shortDate } from "@/lib/format";

type Txn = {
  id: number;
  type: string;
  amount: string;
  currency: string;
  account: number | null;
  account_name: string | null;
  category: number | null;
  category_name: string | null;
  party_name: string | null;
  title: string;
  note: string;
  occurred_on: string;
  source_type: string;
  to_amount: string | null;
};
type Page = { count: number; next: string | null; results: Txn[] };
type Account = { id: number; name: string; currency: string };
type Category = { id: number; name: string; kind: string; children?: { id: number; name: string }[] };

const TYPES = ["expense", "income", "transfer", "party_transfer", "initial"] as const;

export default function TransactionsPage() {
  const t = useTranslations("transactions");
  const tc = useTranslations("common");
  const tn = useTranslations("nav");
  const locale = useLocale();
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const [type, setType] = useState("");
  const [accountId, setAccountId] = useState("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState(""); // applied on Enter, not on every keystroke
  const [rows, setRows] = useState<Txn[] | null>(null);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [editing, setEditing] = useState<Txn | null>(null);
  const [notes, setNotes] = useState<{ id: number; title: string; body: string; occurred_on: string }[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(
    async (nextPage = 1) => {
      setError("");
      const params = new URLSearchParams({ page: String(nextPage) });
      if (month) params.set("month", month);
      if (type) params.set("type", type);
      if (accountId) params.set("account_id", accountId);
      if (query) params.set("q", query);
      try {
        const data = await api<Page>(`/ledger/transactions/?${params}`);
        setRows((prev) => (nextPage === 1 || !prev ? data.results : [...prev, ...data.results]));
        setCount(data.count);
        setPage(nextPage);
        setHasMore(Boolean(data.next));
      } catch (e) {
        setError(errorText(e, tc("failed")));
      }
    },
    [month, type, accountId, query, tc],
  );

  useEffect(() => {
    load(1);
  }, [load]);

  // The top-bar search lands here with ?q= (and searches every month); while this page is open it sends an event.
  useEffect(() => {
    const apply = (text: string | null | undefined) => {
      const value = text?.trim();
      if (!value) return;
      setQ(value);
      setQuery(value);
      setMonth("");
    };
    apply(new URLSearchParams(window.location.search).get("q"));
    const onSearch = (e: Event) => apply((e as CustomEvent<string>).detail);
    window.addEventListener(SEARCH_EVENT, onSearch);
    return () => window.removeEventListener(SEARCH_EVENT, onSearch);
  }, []);

  // Global search (Poolaki: transactions and notes): the same query also finds notes.
  useEffect(() => {
    if (!query) return setNotes([]);
    api<typeof notes>(`/dues/notes/?q=${encodeURIComponent(query)}`).then(setNotes).catch(() => setNotes([]));
  }, [query]);

  useEffect(() => {
    api<Account[]>("/ledger/accounts/").then(setAccounts).catch(() => undefined);
    api<Category[]>("/ledger/categories/").then(setCategories).catch(() => undefined);
  }, []);

  async function remove(txn: Txn) {
    if (!window.confirm(tc("confirmDelete"))) return;
    try {
      await api(`/ledger/transactions/${txn.id}/`, { method: "DELETE" });
      toast(tc("deleted"));
      load(1);
    } catch (e) {
      setError(errorText(e, tc("failed")));
    }
  }

  const typeIcon = (txn: Txn): IconName => (txn.type === "transfer" ? "swap" : flow(txn).sign.startsWith("−") ? "up" : "downLeft");
  const typeTint = (txn: Txn) =>
    txn.type === "transfer" ? "bg-transfer/10 text-transfer" : flow(txn).sign.startsWith("−") ? "bg-expense/10 text-expense" : "bg-income/10 text-income";

  return (
    <div className="space-y-6">
      <div className="page-head">
        <div>
          <h2 className="page-title">{t("title")}</h2>
          <p className="page-sub">{t("count", { count })}</p>
        </div>
        <Link href={`/${locale}/transactions/new`} className="btn-primary">
          <Icon name="plus" className="h-4 w-4" strokeWidth={2.4} />
          {tn("newTransaction")}
        </Link>
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          setQuery(q.trim());
        }}
        className="card grid gap-3 p-4 md:grid-cols-2 xl:grid-cols-[minmax(0,2fr)_repeat(3,minmax(0,1fr))]"
      >
        <div className="relative">
          <Icon name="search" className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
          <input className={`${input} pl-10`} placeholder={t("searchPlaceholder")} value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <input type="month" className={input} value={month} onChange={(e) => setMonth(e.target.value)} aria-label={t("month")} />
        <select className={input} value={type} onChange={(e) => setType(e.target.value)} aria-label={t("type")}>
          <option value="">{t("anyType")}</option>
          {TYPES.map((k) => (
            <option key={k} value={k}>
              {t(`types.${k}`)}
            </option>
          ))}
        </select>
        <select className={input} value={accountId} onChange={(e) => setAccountId(e.target.value)} aria-label={tc("account")}>
          <option value="">{t("anyAccount")}</option>
          {accounts.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name} ({a.currency})
            </option>
          ))}
        </select>
      </form>

      {error && <p className="notice-error">{error}</p>}

      {notes.length > 0 && (
        <section className="rounded-2xl border border-agent/15 bg-agent-soft/60 p-5 text-sm">
          <h3 className="eyebrow mb-3 text-agent">{t("notesMatching", { count: notes.length })}</h3>
          <ul className="grid gap-3 md:grid-cols-2">
            {notes.map((n) => (
              <li key={n.id} className="flex gap-3 rounded-xl bg-raised p-3">
                <Icon name="note" className="mt-0.5 h-4 w-4 shrink-0 text-agent" />
                <div className="min-w-0">
                  <span className="font-semibold">{n.title}</span> <span className="text-xs text-muted">{shortDate(n.occurred_on, locale)}</span>
                  {n.body ? <div className="truncate text-xs text-muted">{n.body}</div> : null}
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {rows === null ? (
        !error && (
          <div className="card overflow-hidden">
            <RowsSkeleton rows={8} />
          </div>
        )
      ) : rows.length === 0 ? (
        <p className="empty">{t("empty")}</p>
      ) : (
        <div className="card overflow-hidden">
          <table className="table">
            <thead>
              <tr>
                <th className="w-[120px]">{tc("date")}</th>
                <th>{tc("title")}</th>
                <th>{tc("category")}</th>
                <th>{tc("account")}</th>
                <th className="text-right">{tc("amount")}</th>
                <th className="w-[96px]" />
              </tr>
            </thead>
            <tbody className="stagger">
              {rows.map((txn) => (
                <Fragment key={txn.id}>
                  <tr className="group">
                    <td className="whitespace-nowrap text-muted">{shortDate(txn.occurred_on, locale)}</td>
                    <td>
                      <div className="flex items-center gap-3">
                        <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${typeTint(txn)}`}>
                          <Icon name={typeIcon(txn)} className="h-4 w-4" />
                        </span>
                        <div className="min-w-0">
                          <div className="truncate font-semibold">{txn.title || t(`types.${txn.type}` as "types.expense")}</div>
                          {txn.note || txn.party_name ? (
                            <div className="max-w-[320px] truncate text-xs text-muted">{[txn.party_name, txn.note].filter(Boolean).join(" · ")}</div>
                          ) : null}
                        </div>
                      </div>
                    </td>
                    <td>{txn.category_name ? <span className="badge bg-surface text-slate">{txn.category_name}</span> : <span className="text-muted">—</span>}</td>
                    <td className="text-muted">{txn.account_name ?? "⇄"}</td>
                    <td className={`amount whitespace-nowrap text-right font-bold ${flow(txn).tone}`}>
                      {txn.type === "transfer" ? "" : flow(txn).sign}
                      {money(txn.amount, locale)} <span className="text-[11px] font-semibold text-muted">{txn.currency}</span>
                      {txn.to_amount ? <div className="text-xs font-medium text-muted">→ {money(txn.to_amount, locale)}</div> : null}
                    </td>
                    <td>
                      <div className="flex justify-end gap-1 opacity-60 transition group-hover:opacity-100">
                        {(txn.type === "expense" || txn.type === "income") && (
                          <button type="button" className="icon-btn" title={tc("edit")} aria-label={tc("edit")} onClick={() => setEditing(editing?.id === txn.id ? null : txn)}>
                            <Icon name="pencil" className="h-4 w-4" />
                          </button>
                        )}
                        <button type="button" className="icon-btn hover:text-expense" title={tc("delete")} aria-label={tc("delete")} onClick={() => remove(txn)}>
                          <Icon name="trash" className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                  {editing?.id === txn.id && (
                    <tr>
                      <td colSpan={6} className="animate-pop bg-surface/60">
                        <TxnEditForm
                          txn={txn}
                          categories={categories}
                          onClose={() => setEditing(null)}
                          onSaved={() => {
                            setEditing(null);
                            toast(tc("saved"));
                            load(1);
                          }}
                        />
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {hasMore && (
        <div className="flex justify-center">
          <button type="button" className="btn-secondary" onClick={() => load(page + 1)}>
            {tc("more")}
          </button>
        </div>
      )}
    </div>
  );
}
