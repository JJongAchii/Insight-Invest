// Display rules shared by the information components (design spec 2026-12-10 §7, design layer 2 §2).
// Amounts are signed and use 조 (one decimal) from 1조, otherwise 억 with thousands separators.
// Dates show as 'M월 D일'. A value that is missing or cannot be computed shows as '—', never 0.
// A negative number always shows the true minus (U+2212). Only changes carry a sign: flows, price and return
// changes, deltas (fmtSigned, fmtSignedPct, fmtSignedRatio, fmtKrw). Levels — volatility, ratios, rates, prices —
// never take a plus (fmtNumber, fmtPct, fmtRatioPct, fmtKrwSize). Thousands always carry separators.

// The as-of format and the particles live with the other Korean text rules, as plain functions the unit tests run
// (home spec 2026-12-10 §6, §8).
export { fmtAsOf, josa } from "@/lib/koText.mjs";

export const MINUS = "−";
export const DASH = "—";

const missing = (value: number | null | undefined): value is null | undefined =>
  value === null || value === undefined || !Number.isFinite(value);

/** Digits with thousands separators and no sign: grouped(1234.5, 1) → "1,234.5". */
const grouped = (value: number, digits: number): string =>
  value.toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits });

/** Whether `text` (from grouped) rounds to zero, so it takes no sign. */
const roundsToZero = (text: string): boolean => Number(text.replace(/,/g, "")) === 0;

/**
 * A level with the true minus and no plus: fmtNumber(−0.34, 2) → "−0.34", fmtNumber(159209) → "159,209".
 * For prices, ratios, rates, scores and counts — anything that is not a change.
 */
export function fmtNumber(value: number | null | undefined, digits = 0): string {
  if (missing(value)) return DASH;
  const text = grouped(Math.abs(value), digits);
  return value < 0 && !roundsToZero(text) ? `${MINUS}${text}` : text;
}

/** A level in percent units (77.1 = 77.1%), no plus: fmtPct(77.1, 1) → "77.1%", fmtPct(−0.4, 1) → "−0.4%". */
export function fmtPct(value: number | null | undefined, digits = 2): string {
  return missing(value) ? DASH : `${fmtNumber(value, digits)}%`;
}

/** A level given as a fraction (0.771 = 77.1%), no plus: fmtRatioPct(0.771, 1) → "77.1%". */
export function fmtRatioPct(value: number | null | undefined, digits = 2): string {
  return missing(value) ? DASH : fmtPct(value * 100, digits);
}

/** Signed number with the true minus: fmtSigned(−25.9, 1) → "−25.9", fmtSigned(0.25) → "+0.25". Zero has no sign. */
export function fmtSigned(value: number | null | undefined, digits = 2): string {
  if (missing(value)) return DASH;
  const text = grouped(Math.abs(value), digits);
  if (roundsToZero(text)) return text;
  return `${value > 0 ? "+" : MINUS}${text}`;
}

/** A change in percent units (1.24 = 1.24%), signed: fmtSignedPct(−1.24) → "−1.24%". */
export function fmtSignedPct(value: number | null | undefined, digits = 2): string {
  return missing(value) ? DASH : `${fmtSigned(value, digits)}%`;
}

/** A change in percentage points, signed: fmtSignedPp(0.25) → "+0.25%p". */
export function fmtSignedPp(value: number | null | undefined, digits = 2): string {
  return missing(value) ? DASH : `${fmtSigned(value, digits)}%p`;
}

/** An axis tick or tooltip number: up to `maxDigits` decimals, separators, the true minus. fmtAxis(−0.5) → "−0.5". */
export function fmtAxis(value: number, maxDigits = 2): string {
  if (!Number.isFinite(value)) return DASH;
  const text = Math.abs(value).toLocaleString("ko-KR", { maximumFractionDigits: maxDigits });
  return value < 0 && !roundsToZero(text) ? `${MINUS}${text}` : text;
}

/**
 * A head count in 억 and 만, for numbers too long to read as digits: fmtKoCount(159_209_000) → "1억 5,921만",
 * fmtKoCount(48_300) → "4만 8,300"; below 1만 it is plain digits ("8,300"). Rounds to 만 from 1억.
 */
export function fmtKoCount(value: number | null | undefined): string {
  if (missing(value)) return DASH;
  const sign = value < 0 ? MINUS : "";
  const abs = Math.abs(value);
  if (abs < 1e4) return `${sign}${grouped(Math.round(abs), 0)}`;
  if (abs < 1e8) {
    const man = Math.floor(abs / 1e4);
    const rest = Math.round(abs - man * 1e4);
    return `${sign}${grouped(man, 0)}만${rest ? ` ${grouped(rest, 0)}` : ""}`;
  }
  let eok = Math.floor(abs / 1e8);
  let man = Math.round((abs - eok * 1e8) / 1e4);
  if (man === 1e4) {
    eok += 1;
    man = 0;
  }
  return `${sign}${grouped(eok, 0)}억${man ? ` ${grouped(man, 0)}만` : ""}`;
}

/**
 * Dollar amounts in Korean units, the way Korean financial news writes them:
 * fmtUsdKo(1.21e12) → "1.21조 달러", fmtUsdKo(3.508e10) → "350.8억 달러", fmtUsdKo(4.56e7) → "4,560만 달러".
 */
export function fmtUsdKo(value: number | null | undefined): string {
  if (missing(value)) return DASH;
  const abs = Math.abs(value);
  const [scaled, digits, unit] =
    abs >= 1e12 ? [abs / 1e12, 2, "조 달러"] : abs >= 1e8 ? [abs / 1e8, 1, "억 달러"] : abs >= 1e4 ? [abs / 1e4, 0, "만 달러"] : [abs, 0, "달러"];
  const text = grouped(scaled, digits);
  return `${value < 0 && !roundsToZero(text) ? MINUS : ""}${text}${unit}`;
}

/** The true minus for a number some other formatter wrote ("-1,234" from Intl → "−1,234"). Dates and codes untouched. */
export const withMinus = (text: string): string => text.replace(/^-(?=\d)/, MINUS).replace(/([\s(~])-(?=\d)/g, `$1${MINUS}`);

/** The unit a KRW amount reads in. */
export type KrwUnit = "조" | "억";

/** The unit an amount takes on its own: 조 from 1조 (after rounding to 억), 억 below. */
const ownKrwUnit = (value: number): KrwUnit => (Math.round(Math.abs(value) / 1e8) >= 1e4 ? "조" : "억");

/** |value| in `unit`, grouped: 조 with one decimal, rounded once to 천억 (toFixed alone reads 1.15조 as 1.1499…); 억 whole. */
const krwDigits = (value: number, unit: KrwUnit): string =>
  unit === "조" ? grouped(Math.round(Math.abs(value) / 1e11) / 10, 1) : grouped(Math.round(Math.abs(value) / 1e8), 0);

/**
 * One unit for a column of KRW amounts (design layer 2 §2: 억 and 조 never share a column): 조 when the largest
 * |value| reaches 1조 and every amount that does not round to 0억 still reads at least 0.1조, otherwise 억.
 */
export function krwUnitFor(values: Iterable<number | null | undefined>): KrwUnit {
  let largest = 0;
  let smallest = Infinity;
  for (const value of values) {
    if (missing(value) || Math.round(Math.abs(value) / 1e8) === 0) continue;
    largest = Math.max(largest, Math.abs(value));
    smallest = Math.min(smallest, Math.abs(value));
  }
  return largest >= 1e12 && smallest >= 1e11 ? "조" : "억";
}

/** krwUnitFor for several columns of the same rows: { w1: "억", aum: "조" }. */
export function krwUnitsFor<K extends string>(
  rows: ReadonlyArray<Partial<Record<K, number | null | undefined>>>,
  keys: readonly K[],
): Record<K, KrwUnit> {
  return Object.fromEntries(keys.map((key) => [key, krwUnitFor(rows.map((row) => row[key]))])) as Record<K, KrwUnit>;
}

/**
 * Signed KRW amount: "−2.7조", "+1,200억", "0억". Takes won, not 억. Pass the column's unit (krwUnitFor) in a
 * table, so every cell of the column reads in it; on its own an amount takes 조 from 1조.
 */
export function fmtKrw(value: number | null | undefined, unit?: KrwUnit): string {
  if (missing(value)) return DASH;
  const shown = unit ?? ownKrwUnit(value);
  const text = krwDigits(value, shown);
  if (roundsToZero(text)) return `0${shown}`;
  return `${value > 0 ? "+" : MINUS}${text}${shown}`;
}

/**
 * Axis ticks for KRW amounts with one unit per axis (design layer 2 §2): 조 with one decimal when the largest
 * |value| on the axis reaches 1조, otherwise 억. Signed like fmtKrw; zero reads "0".
 */
export function krwAxis(maxAbs: number): (value: number) => string {
  const jo = Number.isFinite(maxAbs) && Math.abs(maxAbs) >= 1e12;
  return (value) => {
    if (!Number.isFinite(value)) return DASH;
    // Ticks are round numbers: 조 keeps a decimal only when the tick has one ("+2.5조", "+75조").
    const text = jo
      ? (Math.round(Math.abs(value) / 1e11) / 10).toLocaleString("ko-KR", { maximumFractionDigits: 1 })
      : grouped(Math.round(Math.abs(value) / 1e8), 0);
    if (roundsToZero(text)) return "0";
    return `${value > 0 ? "+" : MINUS}${text}${jo ? "조" : "억"}`;
  };
}

/** Unsigned KRW size, for net assets and market caps: "1,100.3조", "1,489억", "0억". Same rounding and unit as fmtKrw. */
export function fmtKrwSize(value: number | null | undefined, unit?: KrwUnit): string {
  if (missing(value)) return DASH;
  const shown = unit ?? ownKrwUnit(value);
  const text = krwDigits(value, shown);
  return `${roundsToZero(text) ? "0" : text}${shown}`;
}

/** Signed percentage from a fraction: −0.0123 → "−1.23%". */
export function fmtSignedRatio(value: number | null | undefined, digits = 2): string {
  return missing(value) ? DASH : `${fmtSigned(value * 100, digits)}%`;
}

/**
 * "2026-12-09" (or an ISO timestamp) → "12월 9일". A date outside the year of `relativeTo` keeps its year:
 * fmtMonthDay("2025-12-09", { relativeTo: "2026-12-09" }) → "2025년 12월 9일".
 * (Options rather than a second string, so passing it straight to a callback that adds an index stays safe.)
 */
export function fmtMonthDay(iso: string | null | undefined, options?: { relativeTo?: string | null }): string {
  if (!iso) return DASH;
  const [year, month, day] = iso.slice(0, 10).split("-").map(Number);
  if (!month || !day) return DASH;
  const relativeTo = options?.relativeTo;
  const sameYear = !relativeTo || relativeTo.slice(0, 4) === iso.slice(0, 4);
  return `${sameYear ? "" : `${year}년 `}${month}월 ${day}일`;
}

/**
 * Position of a 0–100 percentile in words: 4 → "하위 4%", 82 → "상위 18%", 50 → "중간".
 * Never "0%": the tails read as 1% (the value lies within that 1%).
 */
export function percentileText(pctile: number | null | undefined): string {
  if (missing(pctile)) return DASH;
  if (pctile < 50) return `하위 ${Math.max(1, Math.round(pctile))}%`;
  if (pctile > 50) return `상위 ${Math.max(1, Math.round(100 - pctile))}%`;
  return "중간";
}

/** Signed tone of a number, for KpiTile, Sparkline and similar. */
export const toneOf = (value: number | null | undefined): "gain" | "loss" | "neutral" =>
  missing(value) || value === 0 ? "neutral" : value > 0 ? "gain" : "loss";
