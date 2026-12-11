// @ts-check
// Money in Korean units (design layer 2 §2). Won amounts read in 조 and 억, one unit per table column or chart
// axis; a change shown on its own never rounds a real change to 0; dollar amounts read the way Korean financial
// news writes them. Pure functions; components/info/format.ts re-exports them and the unit tests run them.

const MINUS = "−";
const DASH = "—";

/**
 * @param {number | null | undefined} value
 * @returns {value is null | undefined}
 */
const missing = (value) => value === null || value === undefined || !Number.isFinite(value);

/**
 * Digits with thousands separators and no sign: grouped(1234.5, 1) → "1,234.5".
 * @param {number} value
 * @param {number} digits
 */
const grouped = (value, digits) =>
  value.toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits });

/**
 * Whether `text` (from grouped) rounds to zero, so it takes no sign.
 * @param {string} text
 */
const roundsToZero = (text) => Number(text.replace(/,/g, "")) === 0;

/** @typedef {"조" | "억"} KrwUnit */

/**
 * The unit an amount takes on its own: 조 from 1조 (after rounding to 억), 억 below.
 * @param {number} value
 * @returns {KrwUnit}
 */
const ownKrwUnit = (value) => (Math.round(Math.abs(value) / 1e8) >= 1e4 ? "조" : "억");

/**
 * |value| in `unit`, grouped: 조 with one decimal, rounded once to 천억 (toFixed alone reads 1.15조 as 1.1499…);
 * 억 whole.
 * @param {number} value
 * @param {KrwUnit} unit
 */
const krwDigits = (value, unit) =>
  unit === "조" ? grouped(Math.round(Math.abs(value) / 1e11) / 10, 1) : grouped(Math.round(Math.abs(value) / 1e8), 0);

/**
 * One unit for a column of KRW amounts (design layer 2 §2: 억 and 조 never share a column): 조 when the largest
 * |value| reaches 1조 and every amount that does not round to 0억 still reads at least 0.1조, otherwise 억.
 * @param {Iterable<number | null | undefined>} values
 * @returns {KrwUnit}
 */
export function krwUnitFor(values) {
  let largest = 0;
  let smallest = Infinity;
  for (const value of values) {
    if (missing(value) || Math.round(Math.abs(value) / 1e8) === 0) continue;
    largest = Math.max(largest, Math.abs(value));
    smallest = Math.min(smallest, Math.abs(value));
  }
  return largest >= 1e12 && smallest >= 1e11 ? "조" : "억";
}

/**
 * krwUnitFor for several columns of the same rows: { w1: "억", aum: "조" }.
 * @template {string} K
 * @param {ReadonlyArray<Partial<Record<K, number | null | undefined>>>} rows
 * @param {readonly K[]} keys
 * @returns {Record<K, KrwUnit>}
 */
export function krwUnitsFor(rows, keys) {
  return /** @type {Record<K, KrwUnit>} */ (
    Object.fromEntries(keys.map((key) => [key, krwUnitFor(rows.map((row) => row[key]))]))
  );
}

/**
 * Signed KRW amount in a column: "−2.7조", "+1,200억", "0억". Takes won, not 억. Pass the column's unit
 * (krwUnitFor) in a table, so every cell of the column reads in it; on its own an amount takes 조 from 1조.
 * A change shown on its own, outside a column, takes fmtKrwChange, which keeps small amounts.
 * @param {number | null | undefined} value
 * @param {KrwUnit} [unit]
 * @returns {string}
 */
export function fmtKrw(value, unit) {
  if (missing(value)) return DASH;
  const shown = unit ?? ownKrwUnit(value);
  const text = krwDigits(value, shown);
  if (roundsToZero(text)) return `0${shown}`;
  return `${value > 0 ? "+" : MINUS}${text}${shown}`;
}

/**
 * |value| of a change in the largest unit that keeps it exact enough to read, or null when it rounds to 0원:
 * 조 with one decimal from 1조, whole 억 from 100억, 억 with one decimal from 1억, whole 만 from 100만, won below.
 * @param {number} abs
 * @returns {string | null}
 */
function krwChangeDigits(abs) {
  // Each tier is chosen by the rounding the tier below would show, so 99.94억 stays "99.9억" and 99.96억 reads "100억".
  const eok = Math.round(abs / 1e8);
  if (eok >= 1e4) return `${grouped(Math.round(abs / 1e11) / 10, 1)}조`;
  const tenths = Math.round(abs / 1e7) / 10;
  if (tenths >= 100) return `${grouped(eok, 0)}억`;
  if (tenths >= 1) return `${grouped(tenths, 1)}억`;
  const man = Math.round(abs / 1e4);
  if (man >= 100) return `${grouped(man, 0)}만`;
  const won = Math.round(abs);
  return won >= 1 ? `${grouped(won, 0)}원` : null;
}

/**
 * A signed KRW change shown on its own — a tooltip, a summary line, a day's profit or loss — that never rounds a
 * real change to 0 (design layer 2 §2: a small value gains digits): "+1.2조", "−8,120억", "+12.3억", "−230만",
 * "+153,000원", and "0원" only when it rounds to 0원. Takes won, not 억. A table column takes fmtKrw with krwUnitFor
 * instead, so the column reads in one unit.
 * @param {number | null | undefined} value
 * @returns {string}
 */
export function fmtKrwChange(value) {
  if (missing(value)) return DASH;
  const text = krwChangeDigits(Math.abs(value));
  if (text === null) return "0원";
  return `${value > 0 ? "+" : MINUS}${text}`;
}

/**
 * Axis ticks for KRW amounts with one unit per axis (design layer 2 §2): 조 when the largest |value| on the axis
 * reaches 1조, 억 from 1억, 만 below. A label keeps every digit its tick has, up to three decimals: recharts can
 * space ticks 0.35조 apart, and a label rounded to one decimal would read −1.1조 for a gridline at −1.05조.
 * Signed like fmtKrw; zero reads "0".
 * @param {number} maxAbs
 * @returns {(value: number) => string}
 */
export function krwAxis(maxAbs) {
  const scale = Number.isFinite(maxAbs) ? Math.abs(maxAbs) : 0;
  const [divisor, unit] = scale >= 1e12 ? [1e12, "조"] : scale >= 1e8 ? [1e8, "억"] : [1e4, "만"];
  return (value) => {
    if (!Number.isFinite(value)) return DASH;
    const text = (Math.abs(value) / divisor).toLocaleString("ko-KR", { maximumFractionDigits: 3 });
    if (roundsToZero(text)) return "0";
    return `${value > 0 ? "+" : MINUS}${text}${unit}`;
  };
}

/**
 * Unsigned KRW size, for net assets and market caps: "1,100.3조", "1,489억", "0억". Same rounding and unit as fmtKrw.
 * @param {number | null | undefined} value
 * @param {KrwUnit} [unit]
 * @returns {string}
 */
export function fmtKrwSize(value, unit) {
  if (missing(value)) return DASH;
  const shown = unit ?? ownKrwUnit(value);
  const text = krwDigits(value, shown);
  return `${roundsToZero(text) ? "0" : text}${shown}`;
}

/**
 * Dollar amounts in Korean units, the way Korean financial news writes them, keeping about three significant
 * digits so an actual and an estimate a few percent apart read apart: fmtUsdKo(1.21e12) → "1.21조 달러",
 * fmtUsdKo(3.508e10) → "350.8억 달러", fmtUsdKo(4.61e8) → "4.61억 달러", fmtUsdKo(4.56e7) → "4,560만 달러",
 * fmtUsdKo(45_600) → "45,600달러". A level: the true minus for a loss, never a plus.
 * @param {number | null | undefined} value
 * @returns {string}
 */
export function fmtUsdKo(value) {
  if (missing(value)) return DASH;
  const abs = Math.abs(value);
  const tenths = Math.round(abs / 1e7) / 10; // 억 with one decimal
  const hundredths = Math.round(abs / 1e6) / 100; // 억 with two decimals
  const man = Math.round(abs / 1e4);
  const text =
    tenths >= 1e4
      ? `${grouped(Math.round(abs / 1e10) / 100, 2)}조 달러`
      : tenths >= 100
        ? `${grouped(tenths, 1)}억 달러`
        : hundredths >= 1
          ? `${grouped(hundredths, 2)}억 달러`
          : man >= 100
            ? `${grouped(man, 0)}만 달러`
            : `${grouped(Math.round(abs), 0)}달러`;
  return `${value < 0 && Math.round(abs) >= 1 ? MINUS : ""}${text}`;
}
