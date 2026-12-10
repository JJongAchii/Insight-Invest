"use client";

import React, { useId } from "react";

export interface ChartFrameProps {
  /** The chart's conclusion: "코스피 1년 누적 −216.0조 · 최근 3개월 들어 매도가 빨라졌습니다". */
  title: React.ReactNode;
  /** How to read the chart, in full sentences. */
  reading: React.ReactNode;
  /** Data source and period. */
  source: React.ReactNode;
  /** Sample size, e.g. "247거래일". */
  n?: React.ReactNode;
  level?: 2 | 3 | 4;
  /** "plain" drops the card surface, for a chart that sits inside a card already. */
  surface?: "card" | "plain";
  children: React.ReactNode;
}

/** Devices ② and ③ around a chart: conclusion title, reading caption, source line and n. */
export default function ChartFrame({ title, reading, source, n, level = 3, surface = "card", children }: ChartFrameProps) {
  const titleId = useId();
  const Heading = `h${level}` as "h2" | "h3" | "h4";
  return (
    <figure aria-labelledby={titleId} className={`${surface === "card" ? "card " : ""}m-0 min-w-0`}>
      <figcaption className="mb-4 space-y-2">
        <Heading id={titleId} className="break-keep text-base font-semibold leading-snug text-ink">
          {title}
        </Heading>
        <p className="max-w-3xl break-keep text-xs leading-5 text-ink-secondary">
          <span className="mr-1.5 rounded bg-raised px-1.5 py-px text-[10px] font-medium text-ink-muted">읽는 법</span>
          {reading}
        </p>
      </figcaption>
      <div className="min-w-0">{children}</div>
      <p className="mt-3 flex flex-wrap justify-between gap-x-4 gap-y-1 border-t border-edge pt-3 text-[11px] leading-5 text-ink-muted">
        <span className="break-keep">{source}</span>
        {n !== undefined && n !== null && <span>표본 <span className="num">{n}</span></span>}
      </p>
    </figure>
  );
}
