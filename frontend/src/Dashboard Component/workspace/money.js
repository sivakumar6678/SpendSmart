// Exact money helpers (AUDIT-R2).
//
// API money values arrive as exact decimal strings (Checkpoint 1C.1,
// two fraction digits). All arithmetic now runs in integer minor
// units (paise) held in BigInt, so values up to DECIMAL(18,2) maximum
// (9999999999999999.99 = 999999999999999999 paise, beyond float64's
// exact-integer range) stay exact through sums, differences and
// formatting. Floats enter only at display/chart boundaries:
// formatMoney converts to a Number only after the exact integer-paise
// total is formatted via Intl on a decimal string, and moneyValue
// (kept for chart/percentage call sites) is documented as lossy.

// Parse an API money value (decimal string, number, or null/empty)
// into exact integer paise (BigInt). Strings are parsed digit-by-digit
// so no float ever touches the amount; numbers go through their
// shortest decimal representation first.
export function toMinorUnits(value) {
  if (value === null || value === undefined || value === '') return 0n;
  if (typeof value === 'bigint') return value;
  const text = typeof value === 'number'
    ? (Number.isFinite(value) ? String(value) : '0')
    : String(value).trim();
  const match = /^([+-]?)(\d*)(?:\.(\d*))?$/.exec(text);
  if (!match || (match[2] === '' && !match[3])) return 0n;
  const sign = match[1] === '-' ? -1n : 1n;
  const whole = BigInt(match[2] === '' ? '0' : match[2]);
  const fraction = match[3] || '';
  // Pad/truncate beyond 2 fraction digits with round-half-up on the
  // third digit (API values are always exactly 2dp; this only guards
  // legacy numeric inputs).
  const paiseDigits = (fraction + '00').slice(0, 2);
  let paise = whole * 100n + BigInt(paiseDigits);
  if (fraction.length > 2 && fraction[2] >= '5') paise += 1n;
  return sign * paise;
}

// Format exact integer paise (BigInt) as INR. Grouping is done
// manually on the exact decimal digits (Indian system: last 3 digits,
// then pairs) so no float ever touches the amount — Intl on a Number
// would drift beyond float64's exact-integer range.
export function formatMinorUnits(minor) {
  const negative = minor < 0n;
  const absolute = negative ? -minor : minor;
  const whole = (absolute / 100n).toString();
  const paise = (absolute % 100n).toString().padStart(2, '0');
  let grouped = whole;
  if (whole.length > 3) {
    const lastThree = whole.slice(-3);
    let rest = whole.slice(0, -3);
    const pairs = [];
    while (rest.length > 2) {
      pairs.unshift(rest.slice(-2));
      rest = rest.slice(0, -2);
    }
    if (rest.length > 0) pairs.unshift(rest);
    grouped = `${pairs.join(',')},${lastThree}`;
  }
  return `${negative ? '-₹' : '₹'}${grouped}.${paise}`;
}

export function formatMoney(value) {
  return formatMinorUnits(toMinorUnits(value));
}

// Exact decimal-string arithmetic. Results are decimal strings with
// two fraction digits, matching the API contract, so they can be
// stored back into state and summed again without loss.
export function minorToDecimalString(minor) {
  const negative = minor < 0n;
  const absolute = negative ? -minor : minor;
  return `${negative ? '-' : ''}${(absolute / 100n).toString()}.${(absolute % 100n).toString().padStart(2, '0')}`;
}

export function sumMoney(...values) {
  return minorToDecimalString(values.reduce((total, value) => total + toMinorUnits(value), 0n));
}

export function differenceMoney(left, right) {
  return minorToDecimalString(toMinorUnits(left) - toMinorUnits(right));
}

// LOSSY boundary helper: converts to a JS number for charts and
// percentages, where float64 is acceptable (chart libraries take
// numbers). Never use for totals, comparisons, or formatting money
// that must stay exact — use sumMoney/formatMoney instead.
export function moneyValue(value) {
  if (value === null || value === undefined || value === '') return 0;
  const parsed = typeof value === 'number' ? value : Number.parseFloat(String(value));
  return Number.isFinite(parsed) ? parsed : 0;
}
