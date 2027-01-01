import { toMinorUnits } from './money.js';

// Each list explicitly exposes only fields that are safe to search and sort.
export function recordPage(rows, { text, group, date, amount }, filters) {
  const { query, selected, from, to, order, page, size } = filters;
  const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const matches = rows.filter(row => {
    if (group && selected && group(row) !== selected) return false;
    if (date && (from || to)) {
      const day = date(row)?.slice(0, 10);
      if (!day || (from && day < from) || (to && day > to)) return false;
    }
    if (!terms.length) return true;
    const label = text(row).join(' ').toLowerCase();
    return terms.every(term => label.includes(term));
  });
  if (order === 'name') matches.sort((a, b) => String(text(a)[0]).localeCompare(String(text(b)[0])));
  if (date && ['earliest', 'latest'].includes(order)) {
    matches.sort((a, b) => {
      const left = date(a), right = date(b);
      if (!left || !right) return Number(!left) - Number(!right);
      return left.localeCompare(right) * (order === 'earliest' ? 1 : -1);
    });
  }
  if (amount && ['highest', 'lowest'].includes(order)) {
    matches.sort((a, b) => {
      const left = amount(a), right = amount(b);
      if (left == null || right == null) return Number(left == null) - Number(right == null);
      const diff = toMinorUnits(left) - toMinorUnits(right);
      return (diff < 0n ? -1 : diff > 0n ? 1 : 0) * (order === 'lowest' ? 1 : -1);
    });
  }
  const pages = Math.max(1, Math.ceil(matches.length / size));
  const current = Math.min(page, pages);
  const start = (current - 1) * size;
  return { items: matches.slice(start, start + size), count: matches.length, current, start, pages };
}
