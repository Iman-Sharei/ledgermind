export const CURRENCIES = ["AMD", "EUR", "USD", "GBP", "RUB"] as const;

/** Brand palette for charts and for the colour pickers of accounts and categories. */
export const PALETTE = ["#E36A2E", "#2A5F8F", "#1F8A5B", "#C9A227", "#6B4E9B", "#3D8FA6", "#C45C3E", "#8C6A4F"];

export const today = () => new Date().toISOString().slice(0, 10);

export const errorText = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);

/** Money in, out, or moved between the user's own accounts (party transfers can go either way). */
export function flow(txn: { type: string; source_type?: string | null }): { sign: string; tone: string } {
  if (txn.type === "expense" || (txn.type === "party_transfer" && txn.source_type === "party_pay")) {
    return { sign: "−", tone: "text-expense" };
  }
  if (txn.type === "transfer") return { sign: "⇄ ", tone: "text-muted" };
  return { sign: "+", tone: "text-income" };
}

/** Amount for display: thousands separators in the reader's locale, cents only when there are some. */
export function money(value: string | number | null | undefined, locale = "en"): string {
  const n = Number(value ?? 0);
  if (!Number.isFinite(n)) return String(value ?? "");
  const cents = Math.round(Math.abs(n) * 100) % 100 !== 0;
  return n.toLocaleString(locale, { minimumFractionDigits: cents ? 2 : 0, maximumFractionDigits: 2 });
}

/** A calendar day (YYYY-MM-DD) as "5 Dec" (year added when it is not this year). */
export function shortDate(iso: string, locale = "en"): string {
  if (!/^\d{4}-\d{2}-\d{2}/.test(iso)) return iso;
  const d = new Date(`${iso.slice(0, 10)}T00:00:00`);
  const sameYear = d.getFullYear() === new Date().getFullYear();
  return d.toLocaleDateString(locale, { day: "numeric", month: "short", ...(sameYear ? {} : { year: "numeric" }) });
}

/** Fired by the top-bar search so an open transactions page re-runs its query. */
export const SEARCH_EVENT = "ledgermind:search";

// Class names of the shared desktop components (app/globals.css).
export const input = "field";
export const primaryBtn = "btn-primary w-full";
export const chip = "btn-chip";
export const dangerBtn = "btn-danger";
