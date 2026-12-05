"use client";

import { useLocale } from "next-intl";
import type { ReactNode } from "react";

import { CountUp } from "@/components/ui/CountUp";
import { Skeleton } from "@/components/ui/Skeleton";
import { PALETTE, money } from "@/lib/format";

export type Slice = { category_id: number | null; name: string; amount: string; percent: number };

export const sliceColor = (i: number) => PALETTE[i % PALETTE.length];

/** A row of headline numbers; `amount` (instead of a preformatted `value`) counts up to the figure. */
export function Kpis({
  items,
}: {
  items: { label: string; value?: string; amount?: string | number; unit?: string; sub?: ReactNode; tone?: string }[];
}) {
  return (
    <div className="stagger grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {items.map((k) => (
        <div key={k.label} className="card-pad p-5">
          <p className="eyebrow">{k.label}</p>
          <p className={`amount mt-2 font-display text-2xl font-bold tracking-tight ${k.tone ?? ""}`}>
            {k.amount !== undefined ? <CountUp value={k.amount} /> : k.value} {k.unit ? <span className="text-sm font-semibold text-muted">{k.unit}</span> : null}
          </p>
          {k.sub ? <div className="mt-1 text-xs text-muted">{k.sub}</div> : null}
        </div>
      ))}
    </div>
  );
}

/** Report layout in grey while the first figures load. */
export function ReportSkeleton() {
  return (
    <div className="space-y-6" role="status" aria-busy>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-[104px] rounded-2xl" />
        ))}
      </div>
      <div className="grid gap-6 xl:grid-cols-12">
        <Skeleton className="h-80 rounded-2xl xl:col-span-8" />
        <Skeleton className="h-80 rounded-2xl xl:col-span-4" />
      </div>
    </div>
  );
}

/** Vertical bars with a hover value; labels only where `label` is set. */
export function Bars({
  points,
  tone,
  height = "h-56",
  showValues = false,
}: {
  points: { key: string; label?: string; value: number; title: string }[];
  tone: string;
  height?: string;
  showValues?: boolean;
}) {
  const locale = useLocale();
  const max = Math.max(1, ...points.map((p) => p.value));
  return (
    <div>
      <div className={`relative flex ${height} items-end gap-[3px] border-b border-line`}>
        {[0.25, 0.5, 0.75].map((f) => (
          <span key={f} className="pointer-events-none absolute inset-x-0 border-t border-dashed border-line" style={{ bottom: `${f * 100}%` }} />
        ))}
        {points.map((p, i) => (
          <div key={p.key} className="group relative flex h-full flex-1 flex-col items-center justify-end">
            {showValues && p.value > 0 && <span className="amount mb-1 text-[11px] font-semibold text-muted">{money(p.value, locale)}</span>}
            <div
              className={`w-full max-w-[56px] origin-bottom animate-grow-y rounded-t-md transition-[height,opacity] duration-500 group-hover:opacity-80 ${tone}`}
              style={{
                height: `${(p.value / max) * (showValues ? 85 : 100)}%`,
                minHeight: p.value > 0 ? 3 : 0,
                animationDelay: `${Math.min(i * 18, 400)}ms`,
              }}
            />
            {!showValues && (
              <span className="pointer-events-none absolute bottom-full mb-1 hidden whitespace-nowrap rounded-lg bg-navy px-2 py-1 text-[11px] font-semibold text-white shadow-lift group-hover:block">
                {p.title}
              </span>
            )}
          </div>
        ))}
      </div>
      <div className="mt-2 flex gap-[3px]">
        {points.map((p) => (
          <span key={p.key} className="flex-1 text-center text-[10.5px] text-muted">
            {p.label ?? ""}
          </span>
        ))}
      </div>
    </div>
  );
}

/** Donut + list of categories; a row opens its drill-down when `onPick` is given. */
export function Breakdown({
  slices,
  total,
  currency,
  onPick,
  emptyText,
}: {
  slices: Slice[];
  total: string;
  currency: string;
  onPick?: (categoryId: number | null) => void;
  emptyText: string;
}) {
  const locale = useLocale();
  if (slices.length === 0) return <p className="py-8 text-center text-sm text-muted">{emptyText}</p>;
  let acc = 0;
  const stops = slices
    .map((s, i) => {
      const from = acc;
      acc += Math.max(0, s.percent);
      return `${sliceColor(i)} ${from}% ${Math.min(100, acc)}%`;
    })
    .join(", ");
  return (
    <div className="space-y-5">
      <div className="relative mx-auto h-44 w-44">
        <div className="donut-sweep h-full w-full rounded-full" style={{ background: `conic-gradient(${stops}, rgb(var(--line)) ${Math.min(100, acc)}% 100%)` }} />
        <div className="absolute inset-[22%] flex flex-col items-center justify-center rounded-full bg-raised text-center shadow-card">
          <span className="amount font-display text-lg font-bold leading-tight">
            <CountUp value={total} />
          </span>
          <span className="text-[11px] font-semibold text-muted">{currency}</span>
        </div>
      </div>
      <ul className="stagger space-y-1">
        {slices.map((s, i) => (
          <li key={`${s.category_id}-${s.name}`}>
            <button
              type="button"
              disabled={!onPick || s.category_id === null}
              onClick={() => onPick?.(s.category_id)}
              className="flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left text-sm transition enabled:hover:bg-surface disabled:cursor-default"
            >
              <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: sliceColor(i) }} />
              <span className="min-w-0 flex-1 truncate font-medium">{s.name}</span>
              <span className="amount whitespace-nowrap font-semibold">{money(s.amount, locale)}</span>
              <span className="w-10 text-right text-xs text-muted">{s.percent.toFixed(0)}%</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
