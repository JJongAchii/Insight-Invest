import React from "react";
import { DASH } from "./format";

export interface StreakBadgeProps {
  /** Consecutive sessions (or `unit`s); the sign is the direction (+6 = six days of buying). */
  days: number;
  upLabel?: string;
  downLabel?: string;
  /** What one step of the streak is, for screen readers: "거래일" (default) or "주" for weekly series. */
  unit?: string;
}

/** ▲N / ▼N with the full phrase for screen readers: "6거래일 연속 순매도". */
export default function StreakBadge({ days, upLabel = "순매수", downLabel = "순매도", unit = "거래일" }: StreakBadgeProps) {
  if (!Number.isFinite(days) || days === 0) {
    return (
      <span className="text-ink-muted">
        <span aria-hidden>{DASH}</span>
        <span className="sr-only">연속 없음</span>
      </span>
    );
  }
  const up = days > 0;
  const count = Math.abs(days);
  return (
    <span className={`num inline-flex items-center whitespace-nowrap text-[13px] font-medium ${up ? "text-gains" : "text-losses"}`}>
      <span aria-hidden>{up ? "▲" : "▼"}{count}</span>
      <span className="sr-only">{count}{unit} 연속 {up ? upLabel : downLabel}</span>
    </span>
  );
}
