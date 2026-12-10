// Display rules shared by the information components (design spec 2026-12-10 §7).
// Amounts are signed and use 조 (one decimal) from 1조, otherwise 억 with thousands separators.
// Dates show as 'M월 D일'. A value that is missing or cannot be computed shows as '—', never 0.

// The as-of format and the particles live with the other Korean text rules, as plain functions the unit tests run
// (home spec 2026-12-10 §6, §8).
export { fmtAsOf, josa } from "@/lib/koText.mjs";

export const MINUS = "−";
export const DASH = "—";

const missing = (value: number | null | undefined): value is null | undefined =>
  value === null || value === undefined || !Number.isFinite(value);

/** Signed number with the true minus: fmtSigned(−25.9, 1) → "−25.9", fmtSigned(0.25) → "+0.25". Zero has no sign. */
export function fmtSigned(value: number | null | undefined, digits = 2): string {
  if (missing(value)) return DASH;
  const text = Math.abs(value).toFixed(digits);
  if (Number(text) === 0) return text;
  return `${value > 0 ? "+" : MINUS}${text}`;
}

/** Signed KRW amount: "−2.7조", "+1,200억", "0억". Takes won, not 억. */
export function fmtKrw(value: number | null | undefined): string {
  if (missing(value)) return DASH;
  const eok = Math.round(Math.abs(value) / 1e8);
  if (eok === 0) return "0억";
  const sign = value > 0 ? "+" : MINUS;
  // Round the won amount once, to 천억 (toFixed alone would read 1.15조 as 1.1499…).
  if (eok >= 1e4) return `${sign}${(Math.round(Math.abs(value) / 1e11) / 10).toFixed(1)}조`;
  return `${sign}${eok.toLocaleString("ko-KR")}억`;
}

/** Unsigned KRW size, for net assets and market caps: "404.7조", "1,489억", "0억". Same rounding as fmtKrw. */
export function fmtKrwSize(value: number | null | undefined): string {
  if (missing(value)) return DASH;
  const eok = Math.round(Math.abs(value) / 1e8);
  if (eok >= 1e4) return `${(Math.round(Math.abs(value) / 1e11) / 10).toFixed(1)}조`;
  return `${eok.toLocaleString("ko-KR")}억`;
}

/** Signed percentage from a fraction: −0.0123 → "−1.23%". */
export function fmtSignedRatio(value: number | null | undefined, digits = 2): string {
  if (missing(value)) return DASH;
  const pct = value * 100;
  const text = Math.abs(pct).toFixed(digits);
  if (Number(text) === 0) return `${text}%`;
  return `${pct > 0 ? "+" : MINUS}${text}%`;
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
