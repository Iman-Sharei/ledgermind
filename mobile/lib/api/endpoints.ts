import { apiRequest } from '@/lib/api/client';
import type {
  AgentStrip,
  AssetSummary,
  BudgetRow,
  Category,
  DueHub,
  HomeSummary,
  MonthReport,
  PartyList,
  TokenPair,
  Transaction,
} from '@/lib/api/types';

export const authApi = {
  login: (email: string, password: string) =>
    apiRequest<TokenPair>('/api/auth/login/', {
      method: 'POST',
      body: { email, password },
      auth: false,
    }),
  register: (email: string, password: string, display_name = '') =>
    apiRequest<TokenPair>('/api/auth/register/', {
      method: 'POST',
      body: { email, password, display_name },
      auth: false,
    }),
  logout: () => apiRequest<void>('/api/auth/logout/', { method: 'POST' }),
};

export const ledgerApi = {
  home: () => apiRequest<HomeSummary>('/api/ledger/home/'),
  categories: (kind?: string) =>
    apiRequest<Category[]>('/api/ledger/categories/', { query: { kind } }),
  createExpenseIncome: (body: {
    type: 'expense' | 'income';
    amount: string;
    account_id: number;
    category_id?: number | null;
    title?: string;
    note?: string;
    occurred_on: string;
  }) =>
    apiRequest<Transaction>('/api/ledger/transactions/', {
      method: 'POST',
      body,
    }),
  createTransfer: (body: {
    amount: string;
    from_account_id: number;
    to_account_id: number;
    title?: string;
    note?: string;
    occurred_on: string;
  }) =>
    apiRequest<Transaction>('/api/ledger/transfers/', {
      method: 'POST',
      body,
    }),
};

export const assetsApi = {
  summary: () => apiRequest<AssetSummary>('/api/assets/summary/'),
};

export const reportsApi = {
  month: (year: number, month: number, kind: 'expense' | 'income' = 'expense') =>
    apiRequest<MonthReport>('/api/reports/month/', {
      query: { year, month, kind },
    }),
};

export const budgetApi = {
  month: (year: number, month: number) =>
    apiRequest<BudgetRow[]>('/api/budget/month/', { query: { year, month } }),
};

export const duesApi = {
  hub: () => apiRequest<DueHub>('/api/dues/hub/'),
  parties: () => apiRequest<PartyList>('/api/dues/parties/'),
};

export const agentApi = {
  strip: () => apiRequest<AgentStrip>('/api/agent/strip/'),
};
