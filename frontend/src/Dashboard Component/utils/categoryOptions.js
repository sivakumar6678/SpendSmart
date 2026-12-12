// Checkpoint 2.2: single source of truth for predefined expense
// categories and income sources. Previously copy-pasted (and able to
// drift) across TransactionForm, AdvancedFilters, BudgetForm, Expense
// and Income forms. Values are unchanged; custom free-text values are
// still accepted by the backend (trimmed, max 100 chars).
export const expenseCategories = [
  'Food',
  'Transport',
  'Entertainment',
  'Shopping',
  'Bills',
  'Health',
  'Education',
  'Others',
];

export const incomeSources = [
  'Salary',
  'Freelance',
  'Investments',
  'Business',
  'Gift',
  'Bonus',
  'From Person',
  'Other',
];

// Predefined options plus any custom value already in use (existing
// entries, filters, or the value being edited), de-duplicated. The
// backend trims on write, so options render exactly as stored.
export function withCustomOptions(predefined, ...values) {
  return [...new Set([...predefined, ...values.map(value => value?.trim?.() ?? value).filter(Boolean)])];
}
