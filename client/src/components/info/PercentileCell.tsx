import React from "react";
import { DASH, percentileText } from "./format";

export interface PercentileCellProps {
  /** Percentile 0–100, or null when the history is too short. */
  value: number | null;
  /** Screen-reader text for a missing value, e.g. "이력 250거래일 미만". */
  emptyLabel?: string;
}

/** Tint at the top of the range, in percent of the sky hue. Text stays in the text colour. */
const MAX_TINT = 36;

/**
 * One hue, deeper as the position rises: none at 0, MAX_TINT at 100. A position in its own history is a magnitude,
 * not a gain or a loss, so it never wears the up/down colours; the words ("상위 18%") say which end it is near.
 */
export function percentileTint(value: number): string {
  const strength = Math.round((Math.min(100, Math.max(0, value)) / 100) * MAX_TINT);
  if (strength === 0) return "var(--surface-raised)";
  return `color-mix(in srgb, var(--secondary) ${strength}%, var(--surface-raised))`;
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
      className="num inline-flex min-w-[4.75rem] justify-center whitespace-nowrap rounded-md border border-edge px-2 py-0.5 text-meta text-ink"
      style={{ backgroundColor: percentileTint(clamped) }}
      title={`백분위 ${clamped.toFixed(1)}`}
    >
      {percentileText(clamped)}
    </span>
  );
}
