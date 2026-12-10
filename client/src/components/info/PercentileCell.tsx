import React from "react";
import { DASH, percentileText } from "./format";

export interface PercentileCellProps {
  /** Percentile 0–100, or null when the history is too short. */
  value: number | null;
  /** Screen-reader text for a missing value, e.g. "이력 250거래일 미만". */
  emptyLabel?: string;
}

/** Strongest tint at the tails, in percent of the token colour. Text stays in the text colour. */
const MAX_TINT = 36;

/** Diverging tint around 50: toward --losses near 0, toward --gains near 100, neutral in the middle. */
export function percentileTint(value: number): string {
  const strength = Math.round((Math.abs(value - 50) / 50) * MAX_TINT);
  if (strength === 0) return "var(--surface-raised)";
  const hue = value < 50 ? "var(--losses)" : "var(--gains)";
  return `color-mix(in srgb, ${hue} ${strength}%, var(--surface-raised))`;
}

/** History-table preset: where today's value sits in its own history, in tint and in words. */
export default function PercentileCell({ value, emptyLabel = "값 없음" }: PercentileCellProps) {
  if (value === null || !Number.isFinite(value)) {
    return (
      <span className="text-ink-muted">
        <span aria-hidden>{DASH}</span>
        <span className="sr-only">{emptyLabel}</span>
      </span>
    );
  }
  const clamped = Math.min(100, Math.max(0, value));
  return (
    <span
      className="num inline-flex min-w-[4.75rem] justify-center whitespace-nowrap rounded-md border border-edge px-2 py-0.5 text-xs text-ink"
      style={{ backgroundColor: percentileTint(clamped) }}
      title={`백분위 ${clamped.toFixed(1)}`}
    >
      {percentileText(clamped)}
    </span>
  );
}
