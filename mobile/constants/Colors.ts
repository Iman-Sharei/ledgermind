import Tokens from './Tokens';

export default {
  light: {
    text: Tokens.ink,
    background: Tokens.surface,
    tint: Tokens.primary,
    tabIconDefault: Tokens.muted,
    tabIconSelected: Tokens.primary,
    card: Tokens.surfaceRaised,
    border: Tokens.border,
    muted: Tokens.muted,
    income: Tokens.income,
    expense: Tokens.expense,
  },
  // Product default is light European fintech; dark kept minimal.
  dark: {
    text: '#F5F7FA',
    background: '#0B1F33',
    tint: Tokens.primary,
    tabIconDefault: '#8A9AAB',
    tabIconSelected: Tokens.primary,
    card: '#14283C',
    border: '#1E3348',
    muted: '#8A9AAB',
    income: Tokens.income,
    expense: Tokens.expense,
  },
};
