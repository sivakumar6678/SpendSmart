import { formatMoney } from './money';

// AUDIT-R2: format through the exact integer-paise formatter so
// DECIMAL(18,2) maxima display without float64 drift.
export const money = {
  format: (value) => formatMoney(value),
};

export function localDate(date = new Date()) {
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()]
    .map(part => String(part).padStart(2, '0')).join('-');
}

export function inclusivePeriodEnd(endExclusive) {
  const end = new Date(`${endExclusive}T12:00:00Z`);
  end.setUTCDate(end.getUTCDate() - 1);
  return end.toISOString().slice(0, 10);
}
