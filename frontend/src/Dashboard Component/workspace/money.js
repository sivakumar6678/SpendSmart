const numberFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

// Money arrives from the API as an exact decimal string (Checkpoint 1C.1).
// Formatters accept that string (or a legacy number) without float drift at
// display time; arithmetic should go through sumMoney/differenceMoney.
export function moneyValue(value) {
  if (value === null || value === undefined || value === '') return 0;
  const parsed = typeof value === 'number' ? value : Number.parseFloat(String(value));
  return Number.isFinite(parsed) ? parsed : 0;
}

export function formatMoney(value) {
  return numberFormatter.format(moneyValue(value));
}

export function sumMoney(...values) {
  return values.reduce((total, value) => total + moneyValue(value), 0);
}

export function differenceMoney(left, right) {
  return moneyValue(left) - moneyValue(right);
}
