"use client";

import React, { useEffect, useId, useRef, useState } from "react";
import type { InsightEtfFlowsBar } from "@/state/api";
import { fmtKrw } from "@/components/info";
import { axisLabel, axisMonth, barLayout, barPath, valueAxis, weekSpan } from "@/lib/etfFlows.mjs";

// One value axis, zero baseline, inflow above and outflow below. Bars are at most 24px with a 2px surface gap and
// a 4px rounded data end; the week still in progress is hatched at 45° and labelled 잠정 (dataviz mark specs).
const HEIGHT = 232;
const TOP = 20; // room for the 잠정 label over the last column
const BOTTOM = 22; // month labels
const LEFT = 54; // value labels
const RIGHT = 2;
const MONTH_GAP = 10; // minimum space between two month labels
const TOOLTIP_MAX = 176;
const TOOLTIP_GAP = 6;

function useElementWidth(ref: React.RefObject<HTMLDivElement | null>): number {
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const update = () => setWidth(element.clientWidth);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);
  return width;
}

const describe = (bar: InsightEtfFlowsBar, asOf: string) =>
  `${weekSpan(bar.start, bar.end, asOf)}${bar.provisional ? "(진행 중, 잠정)" : ""} · ${bar.sessions}거래일 · 순유입 ${fmtKrw(bar.flow)}`;

/** Rough width of a 10px axis label: a Hangul syllable is about one em, a digit or a space less. */
const labelWidth = (label: string) =>
  [...label].reduce((sum, char) => sum + (/[가-힣]/.test(char) ? 10 : /\d/.test(char) ? 6 : 3), 0);

/**
 * Months under the bars: the first bar of each month, centred under it (the first label may start at its bar).
 * A label that would crowd the previous one or run past the plot is skipped.
 */
function monthTicks(bars: InsightEtfFlowsBar[], asOf: string, slot: number, plotWidth: number) {
  const ticks: { index: number; label: string; x: number; anchor: "start" | "middle" }[] = [];
  let right = -Infinity;
  let lastMonth = "";
  bars.forEach((bar, index) => {
    const month = bar.end.slice(0, 7);
    if (month === lastMonth) return;
    lastMonth = month;
    const label = axisMonth(bar.end, asOf);
    const width = labelWidth(label);
    const center = (index + 0.5) * slot;
    const anchor = center - width / 2 < 0 ? "start" : "middle";
    const left = anchor === "start" ? index * slot : center - width / 2;
    if (left < right + MONTH_GAP || left + width > plotWidth) return;
    ticks.push({ index, label, x: anchor === "start" ? left : center, anchor });
    right = left + width;
  });
  return ticks;
}

export interface EtfWeeklyChartProps {
  bars: InsightEtfFlowsBar[];
  asOf: string;
}

/** Weekly net creations of all KRX-listed ETFs; a hover or arrow key shows one week's value. */
export default function EtfWeeklyChart({ bars, asOf }: EtfWeeklyChartProps) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const width = useElementWidth(wrapRef);
  const [active, setActive] = useState<number | null>(null);
  const uid = useId().replace(/[^a-zA-Z0-9_-]/g, "");

  const plotWidth = Math.max(0, width - LEFT - RIGHT);
  const plotHeight = HEIGHT - TOP - BOTTOM;
  const axis = valueAxis(bars.map((bar) => bar.flow));
  const y = (value: number) => TOP + ((axis.max - value) / (axis.max - axis.min)) * plotHeight;
  const layout = barLayout(bars.length, plotWidth);
  const zero = y(0);
  const months = monthTicks(bars, asOf, layout.slot, plotWidth);
  const last = bars.length - 1;
  const provisional = bars[last]?.provisional ? last : null;
  const current = active !== null ? bars[active] : null;

  const onKeyDown = (event: React.KeyboardEvent) => {
    const moves: Record<string, (index: number) => number> = {
      ArrowLeft: (index) => Math.max(0, index - 1),
      ArrowRight: (index) => Math.min(last, index + 1),
      Home: () => 0,
      End: () => last,
    };
    const move = moves[event.key];
    if (!move) return;
    event.preventDefault();
    setActive((index) => move(index ?? last));
  };

  // The tooltip sits beside the hovered column, on the side with more room, so it never covers the bar being read.
  let tooltipStyle: React.CSSProperties = {};
  if (active !== null) {
    const slotLeft = LEFT + active * layout.slot;
    const slotRight = slotLeft + layout.slot;
    tooltipStyle =
      slotLeft + layout.slot / 2 < width / 2
        ? { left: slotRight + TOOLTIP_GAP, maxWidth: Math.min(TOOLTIP_MAX, width - slotRight - TOOLTIP_GAP) }
        : { right: width - slotLeft + TOOLTIP_GAP, maxWidth: Math.min(TOOLTIP_MAX, slotLeft - TOOLTIP_GAP) };
  }

  return (
    <div className="space-y-3">
      <div
        ref={wrapRef}
        role="group"
        tabIndex={0}
        aria-label={`주간 순유입 막대 ${bars.length}개. 왼쪽·오른쪽 화살표로 주를 고르면 그 주의 값을 읽어 줍니다.`}
        className="relative rounded-lg"
        style={{ height: HEIGHT }}
        onKeyDown={onKeyDown}
        onFocus={() => setActive((index) => index ?? last)}
        onBlur={() => setActive(null)}
        // A tap ends with pointerleave on touch screens; the tapped week stays until another bar is tapped.
        onPointerLeave={(event) => event.pointerType !== "touch" && setActive(null)}
        data-testid="etf-weekly-chart"
      >
        {width > 0 && (
          <svg width={width} height={HEIGHT} viewBox={`0 0 ${width} ${HEIGHT}`} className="block" aria-hidden>
            <defs>
              {(["gains", "losses"] as const).map((tone) => (
                <pattern
                  key={tone}
                  id={`${uid}-${tone}`}
                  patternUnits="userSpaceOnUse"
                  width={5}
                  height={5}
                  patternTransform="rotate(45)"
                >
                  <rect width={5} height={5} fill={`var(--${tone})`} fillOpacity={0.16} />
                  <line x1={0} y1={0} x2={0} y2={5} stroke={`var(--${tone})`} strokeWidth={2.5} />
                </pattern>
              ))}
            </defs>
            {axis.ticks.map((tick) => (
              <g key={tick}>
                {tick !== 0 && (
                  <line x1={LEFT} x2={LEFT + plotWidth} y1={y(tick)} y2={y(tick)} stroke="var(--grid-line)" strokeWidth={1} />
                )}
                <text
                  x={LEFT - 8}
                  y={y(tick)}
                  textAnchor="end"
                  dominantBaseline="middle"
                  fontSize={10}
                  fill="var(--text-muted)"
                  style={{ fontVariantNumeric: "tabular-nums" }}
                >
                  {axisLabel(tick)}
                </text>
              </g>
            ))}
            {bars.map((bar, index) => {
              if (bar.flow === 0) return null;
              const tone = bar.flow > 0 ? "gains" : "losses";
              const fill = bar.provisional ? `url(#${uid}-${tone})` : `var(--${tone})`;
              const dimmed = active !== null && active !== index;
              return (
                <path
                  key={bar.start}
                  d={barPath(LEFT + layout.x(index), layout.bar, zero, y(bar.flow))}
                  fill={fill}
                  opacity={dimmed ? 0.45 : 1}
                />
              );
            })}
            <line x1={LEFT} x2={LEFT + plotWidth} y1={zero} y2={zero} stroke="var(--border-strong)" strokeWidth={1} />
            {provisional !== null && (
              <text
                x={Math.min(LEFT + layout.x(provisional) + layout.bar, LEFT + plotWidth)}
                y={TOP - 8}
                textAnchor="end"
                fontSize={10}
                fontWeight={600}
                fill="var(--text-secondary)"
              >
                잠정
              </text>
            )}
            {months.map(({ index, label, x, anchor }) => (
              <text
                key={index}
                x={LEFT + x}
                y={HEIGHT - 6}
                textAnchor={anchor}
                fontSize={10}
                fill="var(--text-muted)"
              >
                {label}
              </text>
            ))}
            {bars.map((bar, index) => (
              <rect
                key={bar.start}
                x={LEFT + index * layout.slot}
                y={TOP}
                width={layout.slot}
                height={plotHeight}
                fill="transparent"
                data-week={bar.end}
                onPointerEnter={() => setActive(index)}
                onPointerMove={() => setActive(index)}
                onPointerDown={() => setActive(index)}
              />
            ))}
          </svg>
        )}
        {current && (
          <div
            role="tooltip"
            className="pointer-events-none absolute top-0 z-10 w-max rounded-lg border border-edge-strong bg-raised px-2.5 py-1.5 shadow-lg"
            style={tooltipStyle}
          >
            <p className="flex items-center gap-1.5">
              <span
                aria-hidden
                className="inline-block h-0.5 w-3 rounded-full"
                style={{ backgroundColor: current.flow > 0 ? "var(--gains)" : current.flow < 0 ? "var(--losses)" : "var(--text-muted)" }}
              />
              <span className="num text-sm font-semibold text-ink">{fmtKrw(current.flow)}</span>
            </p>
            <p className="mt-0.5 break-keep text-[11px] leading-4 text-ink-secondary">
              {weekSpan(current.start, current.end, asOf)} · {current.sessions}거래일
              {current.provisional && <span className="font-medium text-ink"> · 잠정</span>}
            </p>
          </div>
        )}
        <p className="sr-only" aria-live="polite">
          {current ? describe(current, asOf) : ""}
        </p>
      </div>
      <details className="text-xs text-ink-secondary">
        <summary className="cursor-pointer text-ink-secondary hover:text-ink">표로 보기</summary>
        <div className="mt-2 max-h-72 overflow-y-auto rounded-lg border border-edge">
          <table className="w-full text-xs">
            <caption className="sr-only">주간 순유입, 최근 주부터</caption>
            <thead className="sticky top-0 bg-raised text-[11px] text-ink-secondary">
              <tr>
                <th scope="col" className="px-3 py-2 text-left font-medium">주</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">거래일</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">순유입</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-edge">
              {[...bars].reverse().map((bar) => (
                <tr key={bar.start}>
                  <td className="px-3 py-1.5 text-left text-ink">
                    {weekSpan(bar.start, bar.end, asOf)}
                    {bar.provisional && <span className="text-ink-muted"> · 잠정</span>}
                  </td>
                  <td className="num px-3 py-1.5 text-right">{bar.sessions}</td>
                  <td className="num px-3 py-1.5 text-right text-ink">{fmtKrw(bar.flow)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
