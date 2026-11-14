"use client";

import { FormEvent, useEffect, useState } from "react";
import { useLocale } from "next-intl";
import { api } from "@/lib/api";

type Tab = "hub" | "debts" | "notes" | "cheques" | "installments";

function ChequeForm({ onCreated }: { onCreated: () => void }) {
  const [party, setParty] = useState("");
  const [amount, setAmount] = useState("");
  const [direction, setDirection] = useState("payable");
  const [dueDate, setDueDate] = useState(() => new Date().toISOString().slice(0, 10));

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    await api("/dues/cheques/", {
      method: "POST",
      body: JSON.stringify({
        party,
        amount,
        currency: "AMD",
        direction,
        due_date: dueDate,
        status: "pending",
      }),
    });
    setParty("");
    setAmount("");
    onCreated();
  }

  return (
    <form onSubmit={onSubmit} className="space-y-2 rounded-2xl bg-white p-4">
      <input
        className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
        placeholder="Party"
        value={party}
        onChange={(e) => setParty(e.target.value)}
        required
      />
      <input
        className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
        placeholder="Amount"
        value={amount}
        onChange={(e) => setAmount(e.target.value)}
        required
      />
      <select
        className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
        value={direction}
        onChange={(e) => setDirection(e.target.value)}
      >
        <option value="payable">Payable</option>
        <option value="receivable">Receivable</option>
      </select>
      <input
        type="date"
        className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
        value={dueDate}
        onChange={(e) => setDueDate(e.target.value)}
      />
      <button type="submit" className="w-full rounded-xl bg-apricot py-2 text-sm font-semibold text-white">
        Add cheque
      </button>
    </form>
  );
}

function InstallmentForm({ onCreated }: { onCreated: () => void }) {
  const [title, setTitle] = useState("");
  const [amount, setAmount] = useState("");
  const [count, setCount] = useState("12");
  const [startDate, setStartDate] = useState(() => new Date().toISOString().slice(0, 10));

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    await api("/dues/installments/", {
      method: "POST",
      body: JSON.stringify({
        title,
        installment_amount: amount,
        currency: "AMD",
        count: Number(count),
        paid_count: 0,
        start_date: startDate,
      }),
    });
    setTitle("");
    setAmount("");
    onCreated();
  }

  return (
    <form onSubmit={onSubmit} className="space-y-2 rounded-2xl bg-white p-4">
      <input
        className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
        placeholder="Title"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        required
      />
      <input
        className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
        placeholder="Installment amount"
        value={amount}
        onChange={(e) => setAmount(e.target.value)}
        required
      />
      <input
        className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
        placeholder="Count"
        value={count}
        onChange={(e) => setCount(e.target.value)}
        required
      />
      <input
        type="date"
        className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
        value={startDate}
        onChange={(e) => setStartDate(e.target.value)}
      />
      <button type="submit" className="w-full rounded-xl bg-apricot py-2 text-sm font-semibold text-white">
        Add installment plan
      </button>
    </form>
  );
}

export default function DuesPage() {
  const locale = useLocale();
  const [tab, setTab] = useState<Tab>("hub");
  const [hub, setHub] = useState<Record<string, number> | null>(null);
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [error, setError] = useState("");
  const [person, setPerson] = useState("");
  const [amount, setAmount] = useState("");
  const [direction, setDirection] = useState("i_owe");
  const [noteTitle, setNoteTitle] = useState("");
  const [noteBody, setNoteBody] = useState("");

  function loadHub() {
    api<Record<string, number>>("/dues/hub/").then(setHub).catch((e) => setError(e.message));
  }

  function loadList(path: string) {
    api<Record<string, unknown>[]>(path).then(setItems).catch((e) => setError(e.message));
  }

  useEffect(() => {
    loadHub();
  }, []);

  useEffect(() => {
    if (tab === "hub") return;
    const map: Record<Exclude<Tab, "hub">, string> = {
      debts: "/dues/debts/",
      notes: "/dues/notes/",
      cheques: "/dues/cheques/",
      installments: "/dues/installments/",
    };
    loadList(map[tab]);
  }, [tab]);

  async function addDebt(e: FormEvent) {
    e.preventDefault();
    await api("/dues/debts/", {
      method: "POST",
      body: JSON.stringify({ person_name: person, direction, amount, currency: "AMD" }),
    });
    setPerson("");
    setAmount("");
    loadList("/dues/debts/");
    loadHub();
  }

  async function addNote(e: FormEvent) {
    e.preventDefault();
    await api("/dues/notes/", {
      method: "POST",
      body: JSON.stringify({
        title: noteTitle,
        body: noteBody,
        occurred_on: new Date().toISOString().slice(0, 10),
      }),
    });
    setNoteTitle("");
    setNoteBody("");
    loadList("/dues/notes/");
    loadHub();
  }

  const tiles = [
    ["debts", "Debts"],
    ["notes", "Notes"],
    ["transactions", "Transactions"],
    ["installments", "Installments"],
    ["cheques", "Cheques"],
    ["accounts", "Accounts"],
  ] as const;

  return (
    <div className="space-y-4">
      <h1 className="font-display text-xl font-bold">Due</h1>
      <div className="flex flex-wrap gap-1">
        {(["hub", "debts", "notes", "cheques", "installments"] as Tab[]).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className={`rounded-full px-3 py-1.5 text-xs font-semibold capitalize ${
              tab === t ? "bg-apricot text-white" : "bg-white text-muted"
            }`}
          >
            {t}
          </button>
        ))}
      </div>

      {tab === "hub" && (
        <div className="grid grid-cols-2 gap-3">
          {tiles.map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => {
                if (key === "transactions") window.location.href = `/${locale}`;
                else if (key === "accounts") window.location.href = `/${locale}/accounts/new`;
                else if (key === "debts" || key === "notes" || key === "cheques" || key === "installments")
                  setTab(key);
              }}
              className="rounded-2xl bg-white p-4 text-left"
            >
              <div className="text-sm font-medium">{label}</div>
              <div className="amount mt-2 text-2xl font-bold">{hub?.[key] ?? 0}</div>
            </button>
          ))}
        </div>
      )}

      {tab === "debts" && (
        <>
          <form onSubmit={addDebt} className="space-y-2 rounded-2xl bg-white p-4">
            <input
              className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
              placeholder="Person"
              value={person}
              onChange={(e) => setPerson(e.target.value)}
              required
            />
            <select
              className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
              value={direction}
              onChange={(e) => setDirection(e.target.value)}
            >
              <option value="i_owe">I owe</option>
              <option value="they_owe">They owe</option>
            </select>
            <input
              className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
              placeholder="Amount"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              required
            />
            <button type="submit" className="w-full rounded-xl bg-apricot py-2 text-sm font-semibold text-white">
              Add debt
            </button>
          </form>
          <ul className="space-y-2">
            {items.map((d) => (
              <li key={String(d.id)} className="rounded-xl bg-white px-3 py-3 text-sm">
                <div className="font-medium">{String(d.person_name)}</div>
                <div className="text-muted">
                  {String(d.direction)} · {String(d.amount)} {String(d.currency)}
                </div>
              </li>
            ))}
          </ul>
        </>
      )}

      {tab === "notes" && (
        <>
          <form onSubmit={addNote} className="space-y-2 rounded-2xl bg-white p-4">
            <input
              className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
              placeholder="Title"
              value={noteTitle}
              onChange={(e) => setNoteTitle(e.target.value)}
              required
            />
            <textarea
              className="w-full rounded-xl border border-slate/10 px-3 py-2 text-sm"
              placeholder="Body"
              value={noteBody}
              onChange={(e) => setNoteBody(e.target.value)}
            />
            <button type="submit" className="w-full rounded-xl bg-apricot py-2 text-sm font-semibold text-white">
              Add note
            </button>
          </form>
          <ul className="space-y-2">
            {items.map((n) => (
              <li key={String(n.id)} className="rounded-xl bg-white px-3 py-3 text-sm">
                <div className="font-medium">{String(n.title)}</div>
                <div className="text-muted">{String(n.body || "")}</div>
              </li>
            ))}
          </ul>
        </>
      )}

      {tab === "cheques" && (
        <>
          <ChequeForm
            onCreated={() => {
              loadList("/dues/cheques/");
              loadHub();
            }}
          />
          <ul className="space-y-2">
            {items.map((c) => (
              <li key={String(c.id)} className="rounded-xl bg-white px-3 py-3 text-sm">
                <div className="font-medium">
                  {String(c.party)} · {String(c.amount)} {String(c.currency)}
                </div>
                <div className="text-muted">
                  {String(c.direction)} · due {String(c.due_date)} · {String(c.status)}
                </div>
              </li>
            ))}
          </ul>
        </>
      )}

      {tab === "installments" && (
        <>
          <InstallmentForm
            onCreated={() => {
              loadList("/dues/installments/");
              loadHub();
            }}
          />
          <ul className="space-y-2">
            {items.map((p) => (
              <li key={String(p.id)} className="rounded-xl bg-white px-3 py-3 text-sm">
                <div className="font-medium">{String(p.title)}</div>
                <div className="text-muted">
                  {String(p.installment_amount)} {String(p.currency)} × {String(p.paid_count)}/
                  {String(p.count)}
                </div>
              </li>
            ))}
          </ul>
        </>
      )}

      {error && <p className="text-sm text-expense">{error}</p>}
    </div>
  );
}
