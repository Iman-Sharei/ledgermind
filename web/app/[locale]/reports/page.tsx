"use client";

import { useEffect, useState } from "react";
import { api, downloadFile } from "@/lib/api";

type Report = {
  total: string;
  net: string;
  income_total: string;
  expense_total: string;
  transaction_count: number;
  breakdown: { name: string; amount: string; percent: number }[];
  compare_months: { month: number; year: number; total: string }[];
};

export default function ReportsPage() {
  const now = new Date();
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [kind, setKind] = useState<"expense" | "income">("expense");
  const [report, setReport] = useState<Report | null>(null);
  const [busy, setBusy] = useState("");

  useEffect(() => {
    api<Report>(`/reports/month/?year=${year}&month=${month}&kind=${kind}`)
      .then(setReport)
      .catch(console.error);
  }, [kind, year, month]);

  async function exportFmt(fmt: "pdf" | "xlsx") {
    setBusy(fmt);
    try {
      await downloadFile(
        `/reports/export/${fmt}/?year=${year}&month=${month}`,
        `ledgermind-statement-${year}-${String(month).padStart(2, "0")}.${fmt === "pdf" ? "pdf" : "xlsx"}`
      );
    } catch (e) {
      alert(e instanceof Error ? e.message : "Export failed");
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="space-y-4">
      <h1 className="font-display text-xl font-bold">Reports</h1>

      <div className="flex gap-2">
        <select
          className="flex-1 rounded-xl border border-slate/10 bg-white px-3 py-2 text-sm"
          value={month}
          onChange={(e) => setMonth(Number(e.target.value))}
        >
          {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => (
            <option key={m} value={m}>
              {new Date(2000, m - 1, 1).toLocaleString("en", { month: "long" })}
            </option>
          ))}
        </select>
        <select
          className="w-28 rounded-xl border border-slate/10 bg-white px-3 py-2 text-sm"
          value={year}
          onChange={(e) => setYear(Number(e.target.value))}
        >
          {[year - 1, year, year + 1].map((y) => (
            <option key={y} value={y}>
              {y}
            </option>
          ))}
        </select>
      </div>

      <div className="flex gap-2">
        <button
          type="button"
          disabled={!!busy}
          onClick={() => exportFmt("pdf")}
          className="flex-1 rounded-xl bg-slate py-2.5 text-sm font-semibold text-white disabled:opacity-60"
        >
          {busy === "pdf" ? "…" : "Download PDF"}
        </button>
        <button
          type="button"
          disabled={!!busy}
          onClick={() => exportFmt("xlsx")}
          className="flex-1 rounded-xl border border-slate/20 bg-white py-2.5 text-sm font-semibold disabled:opacity-60"
        >
          {busy === "xlsx" ? "…" : "Download Excel"}
        </button>
      </div>
      <p className="text-xs text-muted">
        Statement includes person details, accounts, category breakdown, and every transaction for the month.
      </p>

      <div className="flex gap-2">
        {(["expense", "income"] as const).map((k) => (
          <button
            key={k}
            onClick={() => setKind(k)}
            className={`flex-1 rounded-xl py-2 text-sm font-semibold capitalize ${
              kind === k ? "bg-apricot text-white" : "bg-white text-slate"
            }`}
          >
            {k}
          </button>
        ))}
      </div>

      {report && (
        <div className="rounded-2xl bg-white p-4">
          <p className="text-xs text-muted">Net</p>
          <p className="amount text-2xl font-bold">{report.net}</p>
          <div className="mt-2 grid grid-cols-2 gap-2 text-sm">
            <div>
              <span className="text-muted">Income </span>
              <span className="amount text-income">{report.income_total}</span>
            </div>
            <div>
              <span className="text-muted">Expense </span>
              <span className="amount text-expense">{report.expense_total}</span>
            </div>
          </div>
          <p className="mt-1 text-sm text-muted">{report.transaction_count} transactions</p>
          <p className="mt-3 font-semibold capitalize">
            {kind}: {report.total}
          </p>
          <ul className="mt-3 space-y-2">
            {report.breakdown.map((b) => (
              <li key={b.name} className="flex justify-between text-sm">
                <span>{b.name}</span>
                <span className="amount">
                  {b.amount} ({b.percent.toFixed(0)}%)
                </span>
              </li>
            ))}
          </ul>
          {report.compare_months?.length > 0 && (
            <div className="mt-4 border-t border-slate/10 pt-3">
              <p className="mb-2 text-xs uppercase tracking-wide text-muted">Compare</p>
              <ul className="space-y-1 text-sm">
                {report.compare_months.map((c) => (
                  <li key={`${c.year}-${c.month}`} className="flex justify-between">
                    <span className="text-muted">
                      {c.year}-{String(c.month).padStart(2, "0")}
                    </span>
                    <span className="amount">{c.total}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
