export function formatAmount(value: string | number | null | undefined, currency?: string) {
  const n = Number(value ?? 0);
  const formatted = Number.isFinite(n)
    ? n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : String(value ?? '0');
  return currency ? `${formatted} ${currency}` : formatted;
}

export function signedAmount(type: string, amount: string, currency: string) {
  const abs = formatAmount(amount, currency);
  if (type === 'income') return `+${abs}`;
  if (type === 'expense') return `−${abs}`;
  return abs;
}

export function txnColor(type: string, tokens: { income: string; expense: string; transfer: string }) {
  if (type === 'income') return tokens.income;
  if (type === 'expense') return tokens.expense;
  return tokens.transfer;
}

export function todayISO() {
  return new Date().toISOString().slice(0, 10);
}

export function currentYearMonth() {
  const d = new Date();
  return { year: d.getFullYear(), month: d.getMonth() + 1 };
}

export function monthLabel(year: number, month: number) {
  return new Date(year, month - 1, 1).toLocaleString(undefined, {
    month: 'long',
    year: 'numeric',
  });
}
