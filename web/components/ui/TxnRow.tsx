"use client";

import { useLocale } from "next-intl";

import { Icon } from "@/components/ui/Icon";
import { flow, money, shortDate } from "@/lib/format";

export type TxnLike = { id: number; type: string; amount: string; currency: string; title: string; occurred_on?: string; source_type?: string | null };

/** One money movement: a tinted direction icon, title + date, signed amount. */
export function TxnRow({
  txn,
  fallbackTitle,
  meta,
  onClick,
  active = false,
}: {
  txn: TxnLike;
  fallbackTitle?: string;
  meta?: string;
  /** Makes the row a button (e.g. quick edit on the home page). */
  onClick?: () => void;
  active?: boolean;
}) {
  const locale = useLocale();
  const { sign, tone } = flow(txn);
  const out = sign.startsWith("−");
  const moved = txn.type === "transfer";
  const body = (
    <>
      <span
        className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
          moved ? "bg-transfer/10 text-transfer" : out ? "bg-expense/10 text-expense" : "bg-income/10 text-income"
        }`}
      >
        <Icon name={moved ? "swap" : out ? "up" : "downLeft"} className="h-[18px] w-[18px]" />
      </span>
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-semibold">{txn.title || fallbackTitle || txn.type}</div>
        <div className="truncate text-xs text-muted">{[txn.occurred_on ? shortDate(txn.occurred_on, locale) : "", meta].filter(Boolean).join(" · ")}</div>
      </div>
      <div className={`amount whitespace-nowrap text-sm font-bold ${tone}`}>
        {moved ? "" : sign}
        {money(txn.amount, locale)} <span className="text-[11px] font-semibold text-muted">{txn.currency}</span>
      </div>
    </>
  );
  const row = `flex w-full items-center gap-4 px-5 py-3.5 text-left transition hover:bg-surface/60 ${active ? "bg-surface/60" : ""}`;
  return (
    <li>
      {onClick ? (
        <button type="button" className={row} onClick={onClick} aria-expanded={active}>
          {body}
        </button>
      ) : (
        <div className={row}>{body}</div>
      )}
    </li>
  );
}
