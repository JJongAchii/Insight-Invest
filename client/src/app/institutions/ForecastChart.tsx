"use client";

// Our own line against the institutions' period-end forecasts (institutions spec 2026-12-10 §2.4), drawn by hand in
// SVG so a range can stand at its period's last day beside the others. One axis in the variable's unit. The line is
// the neutral ink; each institution keeps one categorical colour (forecastChecks FIRM_SLOTS, validated in both
// modes) and its name in the legend, beside its marks where the name fits, in the tooltip and in the table view.
// Up/down colours are not used.
import { type PointerEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";

import ChartFrame from "@/components/info/ChartFrame";
import ClaimTag from "@/components/info/ClaimTag";
import {
  actualValue,
  dayText,
  type forecastChart,
  keepApart,
  niceScale,
  timeTicks,
} from "@/lib/forecastChecks.mjs";

type Chart = NonNullable<ReturnType<typeof forecastChart>>;
type Mark = Chart["marks"][number];
type Active = { kind: "line"; index: number } | { kind: "mark"; index: number } | null;

const PLOT_TOP = 18;
const AXIS_H = 24;
const BAR_W = 6;
/** Centre-to-centre distance of marks that share a day: the bar plus a surface gap wider than 2px. */
const STEP = BAR_W + 5;
const POINT_R = 4.5;
const LABEL_GAP = 13;
const HIT = 24;
const TICK = { fill: "var(--text-muted)", fontSize: 11 } as const;

const colorOf = (slot: number | null) => (slot ? `var(--chart-${slot})` : "var(--text-muted)");
/** Rough width of 11px text: Hangul is about a full em, Latin and digits about 0.58 em. */
const textWidth = (text: string) => [...text].reduce((sum, ch) => sum + (/[ㄱ-힝]/.test(ch) ? 11 : 6.4), 0);
const decimals = (values: number[]) =>
  Math.min(4, Math.max(0, ...values.map((value) => (String(value).split(".")[1] ?? "").length)));

function useWidth() {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const node = box.current;
    if (!node) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return [box, width] as const;
}

function Legend({ chart }: { chart: Chart }) {
  const points = new Set(chart.marks.filter((mark) => mark.point).map((mark) => mark.firm));
  const ranges = new Set(chart.marks.filter((mark) => !mark.point).map((mark) => mark.firm));
  return (
    <ul className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-secondary" data-testid="forecast-legend">
      <li className="inline-flex items-center gap-1.5">
        <svg width="16" height="8" aria-hidden>
          <line x1="1" x2="15" y1="4" y2="4" stroke="var(--text-secondary)" strokeWidth="2" strokeLinecap="round" />
        </svg>
        우리 자료
      </li>
      {chart.firms.map(({ firm, slot }) => (
        <li key={firm} className="inline-flex items-center gap-1.5">
          <svg width="10" height="12" aria-hidden>
            {ranges.has(firm) || !points.has(firm) ? (
              <rect x="2" y="0" width={BAR_W} height="12" rx={BAR_W / 2} fill={colorOf(slot)} />
            ) : (
              <circle cx="5" cy="6" r={POINT_R} fill={colorOf(slot)} />
            )}
          </svg>
          {firm}
        </li>
      ))}
    </ul>
  );
}

function Table({ chart, unit, id }: { chart: Chart; unit: string; id: string }) {
  const reference = chart.now.date;
  return (
    <div id={id} className="mt-3 space-y-3" data-testid="forecast-table">
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <caption className="sr-only">기관 전망</caption>
          <thead className="text-ink-muted">
            <tr className="border-b border-edge">
              <th scope="col" className="py-1.5 pr-3 font-medium">기관</th>
              <th scope="col" className="py-1.5 pr-3 font-medium">기간</th>
              <th scope="col" className="py-1.5 pr-3 font-medium">전망</th>
              <th scope="col" className="py-1.5 font-medium">자료 날짜</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-edge text-ink">
            {chart.marks.map((mark, index) => (
              <tr key={index}>
                <td className="py-1.5 pr-3">{mark.firm}</td>
                <td className="py-1.5 pr-3">{mark.when}</td>
                <td className="num py-1.5 pr-3 font-mono tabular-nums">{mark.value}</td>
                <td className="py-1.5">{dayText(mark.docDate, reference)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div
        className="max-h-56 overflow-y-auto rounded-lg border border-edge"
        tabIndex={0}
        role="region"
        aria-label="우리 자료 주간 값"
      >
        <table className="w-full text-left text-xs">
          <caption className="sr-only">우리 자료 주간 값</caption>
          <thead className="sticky top-0 bg-surface text-ink-muted">
            <tr className="border-b border-edge">
              <th scope="col" className="px-3 py-1.5 font-medium">날짜</th>
              <th scope="col" className="px-3 py-1.5 text-right font-medium">값</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-edge text-ink">
            {[...chart.line].reverse().map((point) => (
              <tr key={point.date}>
                <td className="px-3 py-1">{dayText(point.date, reference)}</td>
                <td className="num px-3 py-1 text-right font-mono tabular-nums">{actualValue(point.value, unit)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function ForecastChart({
  chart,
  unit,
  head,
  source,
}: {
  chart: Chart;
  unit: string;
  /** The head sentences: the chart's conclusion title. */
  head: string[];
  /** Our own data's source, "S&P 500 지수(^GSPC)". */
  source: string;
}) {
  const [box, width] = useWidth();
  const [active, setActive] = useState<Active>(null);
  const [table, setTable] = useState(false);
  const tableId = useId();
  const height = width && width < 480 ? 230 : 290;
  const reference = chart.now.date;

  const {
    domain: [y0, y1],
    ticks: yTicks,
  } = niceScale(chart.y[0], chart.y[1], height < 260 ? 3 : 4);
  const digits = decimals(yTicks);
  const tickText = (value: number) => actualValue(value, unit, digits);
  const left = Math.ceil(Math.max(...yTicks.map((value) => textWidth(tickText(value))))) + 10;
  const spread = Math.max(0, ...chart.marks.map((mark) => Math.abs(mark.offset))) * STEP + BAR_W;
  const right = Math.ceil(spread) + 4;
  const plotW = Math.max(1, width - left - right);
  const plotH = height - PLOT_TOP - AXIS_H;
  const [x0, x1] = chart.x;
  const x = (t: number) => left + ((t - x0) / (x1 - x0 || 1)) * plotW;
  const y = (value: number) => PLOT_TOP + (1 - (value - y0) / (y1 - y0 || 1)) * plotH;
  const markX = (mark: Mark) => x(mark.t) + mark.offset * STEP;
  const markY = (mark: Mark) => y((mark.low + mark.high) / 2);
  const xTicks = timeTicks(x0, x1, Math.max(2, Math.floor(plotW / 58)));

  const path = chart.line.map((point, index) => `${index ? "L" : "M"}${x(point.t).toFixed(1)},${y(point.value).toFixed(1)}`).join("");
  const now = { x: x(chart.now.t), y: y(chart.now.value) };
  const nowText = `지금 ${actualValue(chart.now.value, unit)}`;
  // The "지금" label ends just left of our last value, above the line where it passes under the label (below when
  // that would leave the chart), so it never sits on the line.
  const nowW = textWidth(nowText);
  const under = chart.line.filter((point, index) => {
    const next = chart.line[index + 1];
    return x(point.t) >= now.x - 6 - nowW - 2 || (next !== undefined && x(next.t) >= now.x - 6 - nowW - 2);
  });
  const lineTop = Math.min(...under.map((point) => y(point.value)));
  const lineBottom = Math.max(...under.map((point) => y(point.value)));
  const nowLabel = {
    x: now.x - 6,
    y: lineTop - 7 - 11 >= 0 ? lineTop - 7 : lineBottom + 17,
    w: nowW,
  };

  // Names beside their marks, on the side with room; a name that would leave the plot, cover the "지금" label or
  // crowd another name is left to the legend, the tooltip and the table.
  const labels = chart.marks
    .map((mark, index) => {
      const w = textWidth(mark.firm);
      const column = chart.marks.filter((other) => other.t === mark.t);
      const edge = Math.max(...column.map((other) => Math.abs(other.offset))) * STEP + BAR_W;
      const rightSide = x(mark.t) + edge + 4 + w <= width;
      const lx = rightSide ? x(mark.t) + edge + 4 : x(mark.t) - edge - 4;
      const [from, to] = rightSide ? [lx, lx + w] : [lx - w, lx];
      const ly = markY(mark) + 4;
      const coversNow = from < nowLabel.x && to > nowLabel.x - nowLabel.w && Math.abs(ly - nowLabel.y) < LABEL_GAP;
      // Names stay in the empty span after our last value, clear of the line.
      const coversLine = from < now.x + 4;
      return { index, x: lx, y: ly, anchor: rightSide ? "start" : "end", text: mark.firm, fits: !coversNow && !coversLine };
    })
    .filter((label) => label.fits);
  const shown = new Set(
    [...new Set(labels.map((label) => `${label.anchor}:${Math.round(label.x)}`))].flatMap((side) =>
      keepApart(labels.filter((label) => `${label.anchor}:${Math.round(label.x)}` === side), LABEL_GAP).map((label) => label.index),
    ),
  );

  function pick(event: PointerEvent<SVGSVGElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    const px = event.clientX - bounds.left;
    const py = event.clientY - bounds.top;
    let best: Active = null;
    let bestDistance = HIT;
    chart.marks.forEach((mark, index) => {
      const top = y(mark.high) - HIT / 2;
      const bottom = y(mark.low) + HIT / 2;
      const dx = Math.abs(px - markX(mark));
      if (dx <= HIT / 2 && py >= top && py <= bottom && dx < bestDistance) {
        best = { kind: "mark", index };
        bestDistance = dx;
      }
    });
    if (!best && px >= left && px <= now.x + HIT / 2) {
      const t = x0 + ((px - left) / plotW) * (x1 - x0);
      let nearest = 0;
      chart.line.forEach((point, index) => {
        if (Math.abs(point.t - t) < Math.abs(chart.line[nearest].t - t)) nearest = index;
      });
      best = { kind: "line", index: nearest };
    }
    setActive(best);
  }

  let tip: { x: number; y: number; value: string; label: string } | null = null;
  if (active?.kind === "line") {
    const point = chart.line[active.index];
    tip = { x: x(point.t), y: y(point.value), value: actualValue(point.value, unit), label: `우리 자료 · ${dayText(point.date, reference)}` };
  } else if (active?.kind === "mark") {
    const mark = chart.marks[active.index];
    tip = {
      x: markX(mark),
      y: y(mark.high),
      value: mark.value,
      label: `${mark.firm} · ${mark.when} · ${dayText(mark.docDate, reference)} 자료`,
    };
  }

  const title: ReactNode = (
    <span className="flex items-start gap-2" data-testid="forecast-head">
      <ClaimTag kind="사실" />
      <span className="space-y-1">
        {head.map((sentence) => (
          <span key={sentence} className="block">{sentence}</span>
        ))}
      </span>
    </span>
  );
  const pointNote = chart.marks.some((mark) => mark.point) ? " 점은 범위 없이 한 값을 밝힌 전망입니다." : "";

  return (
    <ChartFrame
      title={title}
      reading={`선은 우리 자료(${source})의 실제 값, 오른쪽 막대는 기관이 밝힌 기간 끝 전망 범위입니다.${pointNote}`}
      source={`우리 자료: ${source}, 주마다 마지막 값 ${dayText(chart.line[0].date, reference)}~${dayText(reference, reference)} · 기관 전망: 대표 자료의 연말 기준 전망`}
      n={`${chart.line.length}주`}
    >
      <Legend chart={chart} />
      <div ref={box} className="relative w-full" style={{ height }} data-testid="forecast-chart">
        {width > 0 && (
          <svg
            width={width}
            height={height}
            role="group"
            aria-label="우리 자료와 기관 전망 범위"
            className="block touch-pan-y select-none overflow-visible"
            onPointerMove={pick}
            onPointerDown={pick}
            onPointerLeave={() => setActive(null)}
          >
            {yTicks.map((value) => (
              <g key={value}>
                <line x1={left} x2={left + plotW} y1={y(value)} y2={y(value)} stroke="var(--border)" strokeWidth="1" />
                <text x={left - 6} y={y(value) + 4} textAnchor="end" {...TICK} className="tabular-nums">
                  {tickText(value)}
                </text>
              </g>
            ))}
            <line x1={left} x2={left + plotW} y1={PLOT_TOP + plotH} y2={PLOT_TOP + plotH} stroke="var(--border-strong)" strokeWidth="1" />
            {xTicks.map((tick) => (
              <text key={tick.t} x={x(tick.t)} y={PLOT_TOP + plotH + 16} textAnchor="middle" {...TICK}>
                {tick.label}
              </text>
            ))}
            <path d={path} fill="none" stroke="var(--text-secondary)" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
            {active?.kind === "line" && tip && (
              <line x1={tip.x} x2={tip.x} y1={PLOT_TOP} y2={PLOT_TOP + plotH} stroke="var(--text-muted)" strokeWidth="1" aria-hidden />
            )}
            <circle cx={now.x} cy={now.y} r="4" fill="var(--text-secondary)" stroke="var(--surface)" strokeWidth="2" />
            <text x={nowLabel.x} y={nowLabel.y} textAnchor="end" fontSize="11" fontWeight="600" fill="var(--text-primary)" data-testid="forecast-now">
              {nowText}
            </text>
            {active?.kind === "line" && tip && (
              <circle cx={tip.x} cy={tip.y} r="4" fill="var(--text-secondary)" stroke="var(--surface)" strokeWidth="2" aria-hidden />
            )}
            {chart.marks.map((mark, index) => {
              const cx = markX(mark);
              const on = active?.kind === "mark" && active.index === index;
              const name = `${mark.firm} ${mark.when} 전망 ${mark.value}, ${dayText(mark.docDate, reference)} 자료`;
              return (
                <g
                  key={index}
                  tabIndex={0}
                  role="img"
                  aria-label={name}
                  className="outline-none"
                  data-testid="forecast-mark"
                  onFocus={() => setActive({ kind: "mark", index })}
                  onBlur={() => setActive(null)}
                >
                  <rect x={cx - HIT / 2} y={y(mark.high) - HIT / 2} width={HIT} height={y(mark.low) - y(mark.high) + HIT} fill="transparent" />
                  {mark.point ? (
                    <circle
                      cx={cx}
                      cy={y(mark.low)}
                      r={POINT_R}
                      fill={colorOf(mark.slot)}
                      stroke={on ? "var(--text-primary)" : "var(--surface)"}
                      strokeWidth="2"
                    />
                  ) : (
                    <rect
                      x={cx - BAR_W / 2}
                      y={y(mark.high)}
                      width={BAR_W}
                      height={Math.max(BAR_W, y(mark.low) - y(mark.high))}
                      rx={BAR_W / 2}
                      fill={colorOf(mark.slot)}
                      stroke={on ? "var(--text-primary)" : "none"}
                      strokeWidth="1.5"
                    />
                  )}
                </g>
              );
            })}
            {labels
              .filter((label) => shown.has(label.index))
              .map((label) => (
                <text
                  key={label.index}
                  x={label.x}
                  y={label.y}
                  textAnchor={label.anchor as "start" | "end"}
                  fontSize="11"
                  fill="var(--text-secondary)"
                  data-testid="forecast-mark-label"
                  aria-hidden
                >
                  {label.text}
                </text>
              ))}
          </svg>
        )}
        {tip && (
          <div
            aria-hidden
            className="pointer-events-none absolute z-10 max-w-[15rem] rounded-lg border border-edge-strong bg-raised px-2.5 py-1.5 text-xs shadow-lg"
            style={{
              top: Math.max(0, tip.y - 44),
              ...(tip.x > width / 2 ? { right: Math.max(0, width - tip.x + 10) } : { left: tip.x + 10 }),
            }}
            data-testid="forecast-tooltip"
          >
            <p className="num font-mono font-semibold text-ink">{tip.value}</p>
            <p className="text-ink-secondary">{tip.label}</p>
          </div>
        )}
      </div>
      <button
        type="button"
        className="mt-2 text-xs font-medium text-ink-secondary underline-offset-4 hover:text-ink hover:underline"
        aria-expanded={table}
        aria-controls={tableId}
        onClick={() => setTable((open) => !open)}
      >
        {table ? "표 닫기" : "표로 보기"}
      </button>
      {table && <Table chart={chart} unit={unit} id={tableId} />}
    </ChartFrame>
  );
}
