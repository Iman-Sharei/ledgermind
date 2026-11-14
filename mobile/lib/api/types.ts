export type Currency = 'AMD' | 'EUR' | 'USD' | 'GBP' | 'RUB';

export type TxnType = 'expense' | 'income' | 'transfer' | 'party_transfer';

export type Account = {
  id: number;
  kind: string;
  name: string;
  currency: Currency | string;
  balance: string;
  card_number_last4: string;
  bank_label: string;
  color: string;
  icon: string;
  track_balance: boolean;
  is_archived: boolean;
  created_at: string;
};

export type Transaction = {
  id: number;
  type: TxnType | string;
  amount: string;
  currency: Currency | string;
  account: number | null;
  from_account: number | null;
  to_account: number | null;
  category: number | null;
  party: number | null;
  title: string;
  note: string;
  occurred_on: string;
  source_type: string;
  source_id: number | null;
  created_at: string;
};

export type HomeSummary = {
  balances_by_currency: Record<string, string>;
  accounts: Account[];
  recent_transactions: Transaction[];
};

export type Category = {
  id: number;
  kind: 'expense' | 'income' | string;
  name: string;
  icon: string;
  color: string;
  parent: number | null;
  sort_order: number;
  children: Category[];
};

export type Asset = {
  id: number;
  name: string;
  asset_type: string;
  currency: string;
  current_value: string;
  note: string;
  created_at: string;
};

export type AssetSummary = {
  total_value: string;
  assets: Asset[];
};

export type MonthReport = {
  year: number;
  month: number;
  kind: string;
  total: string;
  income_total: string;
  expense_total: string;
  net: string;
  diff_vs_prev: string;
  transaction_count: number;
  daily_average: string;
  breakdown: { category_id: number; name: string; amount: string; percent: number }[];
  compare_months: { year: number; month: number; total: string }[];
};

export type BudgetRow = {
  id: number;
  category_id: number;
  category_name: string;
  account_id: number | null;
  account_name: string | null;
  limit_amount: string;
  spent: string;
  remaining: string;
  currency: string;
  progress: number;
};

export type DueHub = {
  debts: number;
  notes: number;
  transactions: number;
  installments: number;
  cheques: number;
  accounts: number;
  parties: number;
};

export type PartyList = {
  /** Null when parties span multiple currencies (see net_by_currency). */
  net_balance: string | null;
  net_by_currency: Record<string, string>;
  relation: string;
  count: number;
  results: {
    id: number;
    name: string;
    icon: string;
    note: string;
    currency: string;
    balance: string;
    relation: string;
    created_at: string;
  }[];
};

export type AgentStrip = {
  enabled: boolean;
  provider: string | null;
  suggestion: string | null;
  popup_available: boolean;
};

export type TokenPair = {
  access: string;
  refresh: string;
  user_id: number;
};
