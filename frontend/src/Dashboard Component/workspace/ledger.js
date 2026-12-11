export const money = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });

export function localDate(date = new Date()) {
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()]
    .map(part => String(part).padStart(2, '0')).join('-');
}
