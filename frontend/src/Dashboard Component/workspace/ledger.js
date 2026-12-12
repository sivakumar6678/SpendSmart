import { moneyValue } from './money';

const underlying = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });

// API money values are exact decimal strings (1C.1); normalize before
// formatting so Intl never receives a raw string or a drifted float chain.
export const money = {
  format: (value) => underlying.format(moneyValue(value)),
};

export function localDate(date = new Date()) {
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()]
    .map(part => String(part).padStart(2, '0')).join('-');
}
