"use client";

// 03 판정 지표 — 지표마다 작은 선 차트(숫자형 시간축)와 임계선(설계 §9.4). 국면 차트와 같은 시간축(timeDomain)·그림
// 여백(AXIS_W·RIGHT)·눈금(timeAxis)을 써서 같은 날짜가 같은 x에 온다. syncId "regime"에는 들어가지 않는다 — 그 동기화는
// 행 번호로 맞추는데 패널의 행은 국면 차트의 행과 다르다(RU9). x 범위는 고정이고 allowDataOverflow라 창 밖 점이 범위를
// 넓히지 않는다(점도 [lo, hi)로 자른다). 임계선은 series.thresholds 가운데 indicator가 패널 id인 것이다.
import React, { useMemo, useRef } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, Tooltip, XAxis, YAxis } from "recharts";
import type { RegimeSeries, RegimeSeriesMode } from "@/state/api";
import { timeDomain } from "@/lib/regimeScale.mjs";
import {
  AXIS_W,
  RIGHT,
  timeAxis,
  useElementWidth,
  type TimeAxis,
} from "@/components/charts/RegimeTimelineChart";
import EmptyState from "@/components/ui/EmptyState";

const PLOT_H = 92;
const TOP = 8;
const X_AXIS_H = 22;
const PANEL_H = TOP + PLOT_H + X_AXIS_H;
const LINE = "var(--chart-2)";
const TICK = { fill: "var(--text-muted)", fontSize: 11 };
const CURSOR = { stroke: "var(--text-secondary)", strokeWidth: 1 };
const ACTIVE_DOT = { r: 3, fill: LINE, stroke: "var(--surface)", strokeWidth: 2 };

interface Row {
  t: number;
  v: number;
}

interface Panel {
  id: string;
  name: string;
  unit: string;
  rows: Row[];
  thresholds: { label: string; value: number }[];
  /** 값 표시 자릿수 — 패널 값이 모두 정수면 0, 1000 이상이면 0, 1 이상이면 2, 그보다 작으면 3. */
  digits: number;
}

function list<T>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : [];
}

function isoDay(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

/** 창 [lo, hi) 안의 유한한 점 — 날짜 순, 같은 날은 마지막 값. */
function panelRows(points: unknown, lo: number, hi: number): Row[] {
  const rows: Row[] = [];
  for (const point of list<unknown>(points)) {
    if (!Array.isArray(point)) continue;
    const t = Date.parse(String(point[0]));
    const v = point[1];
    if (typeof v === "number" && Number.isFinite(v) && t >= lo && t < hi) rows.push({ t, v });
  }
  rows.sort((a, b) => a.t - b.t);
  return rows.filter((row, i) => rows[i + 1]?.t !== row.t);
}

function digitsOf(values: number[]): number {
  if (values.length === 0 || values.every(Number.isInteger)) return 0;
  const largest = Math.max(...values.map(Math.abs));
  return largest >= 1000 ? 0 : largest >= 1 ? 2 : 3;
}

function buildPanels(series: RegimeSeries, lo: number, hi: number): Panel[] {
  const thresholds = list<RegimeSeries["thresholds"][number]>(series?.thresholds);
  return list<RegimeSeries["indicators"][number]>(series?.indicators)
    .filter((item) => item && typeof item.id === "string")
    .map((item) => {
      const rows = panelRows(item.points, lo, hi);
      const lines = thresholds
        .filter((line) => line?.indicator === item.id && typeof line.value === "number" && Number.isFinite(line.value))
        .map((line) => ({ label: String(line.label_ko ?? ""), value: line.value }));
      return {
        id: item.id,
        name: String(item.name_ko || item.id),
        unit: String(item.unit ?? ""),
        rows,
        thresholds: lines,
        digits: digitsOf([...rows.map((row) => row.v), ...lines.map((line) => line.value)]),
      };
    });
}

function formatValue(value: number, digits: number, unit: string): string {
  const text = value.toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return `${text}${unit}`;
}

function formatTick(value: number): string {
  const size = Math.abs(value);
  return value.toLocaleString("ko-KR", { maximumFractionDigits: size >= 100 ? 0 : size >= 1 ? 1 : 3 });
}

interface PanelTooltipProps {
  unit: string;
  digits: number;
  /** Recharts가 넣는다. */
  active?: boolean;
  label?: string | number;
  payload?: ReadonlyArray<{ value?: unknown }>;
}

function PanelTooltip({ unit, digits, active, label, payload }: PanelTooltipProps) {
  const t = Number(label);
  const value = payload?.[0]?.value;
  if (!active || !Number.isFinite(t) || typeof value !== "number") return null;
  return (
    <div className="rounded-lg border border-edge bg-overlay px-2.5 py-1.5 text-xs text-ink shadow-lg">
      <span className="num text-ink-secondary">{isoDay(t)}</span>{" "}
      <span className="num font-semibold">{formatValue(value, digits, unit)}</span>
    </div>
  );
}

function PanelChart({ panel, width, lo, hi, axis, plotWidth }: {
  panel: Panel;
  width: number;
  lo: number;
  hi: number;
  axis: TimeAxis;
  plotWidth: number;
}) {
  const xOf = (t: number) => ((t - lo) / (hi - lo)) * plotWidth;
  // 이름은 SVG <title>이 아니라 aria-label이다 — <title>은 직접 만든 툴팁 옆에 브라우저 기본 툴팁을 하나 더 띄운다.
  return (
    <LineChart
      width={width}
      height={PANEL_H}
      data={panel.rows}
      margin={{ top: TOP, right: RIGHT, bottom: 0, left: 0 }}
      aria-label={`${panel.name} ${isoDay(lo)}~${isoDay(hi - 86_400_000)}`}
    >
      <CartesianGrid stroke="var(--grid-line)" verticalPoints={axis.ticks.map((t) => AXIS_W + xOf(t))} />
      <XAxis
        type="number"
        scale="time"
        dataKey="t"
        domain={[lo, hi]}
        allowDataOverflow
        ticks={axis.ticks}
        interval={0}
        tickFormatter={axis.format}
        height={X_AXIS_H}
        tick={TICK}
        tickLine={{ stroke: "var(--border)" }}
        axisLine={{ stroke: "var(--border)" }}
      />
      <YAxis
        width={AXIS_W}
        domain={["auto", "auto"]}
        tickCount={4}
        tickFormatter={formatTick}
        tick={TICK}
        axisLine={false}
        tickLine={false}
      />
      {panel.thresholds.map((line) => (
        <ReferenceLine
          key={`${line.label}-${line.value}`}
          y={line.value}
          stroke="var(--text-secondary)"
          strokeDasharray="4 3"
          ifOverflow="extendDomain"
        />
      ))}
      <Line
        type="linear"
        dataKey="v"
        name={panel.name}
        stroke={LINE}
        strokeWidth={1.4}
        dot={false}
        activeDot={ACTIVE_DOT}
        isAnimationActive={false}
      />
      <Tooltip
        content={<PanelTooltip unit={panel.unit} digits={panel.digits} />}
        cursor={CURSOR}
        isAnimationActive={false}
        wrapperStyle={{ zIndex: 20 }}
      />
    </LineChart>
  );
}

function ThresholdKey() {
  return (
    <svg width="18" height="6" aria-hidden className="shrink-0">
      <line x1="0" x2="18" y1="3" y2="3" stroke="var(--text-secondary)" strokeDasharray="4 3" />
    </svg>
  );
}

interface IndicatorPanelsProps {
  series: RegimeSeries;
  /** 요청한 창의 시작("YYYY-MM-DD") — 국면 차트에 준 값과 같아야 x가 맞는다. 전체면 없다. */
  from?: string;
  mode: RegimeSeriesMode;
}

/** 판정 지표 패널 묶음 — 국면 차트와 같은 폭의 카드 안에 세로로 쌓는다(같은 폭이라야 같은 x다). */
export default function IndicatorPanels({ series, from, mode }: IndicatorPanelsProps) {
  const rootRef = useRef<HTMLDivElement>(null);
  const width = useElementWidth(rootRef);
  const domain = useMemo(() => timeDomain(series, { from }), [series, from]);
  const panels = useMemo(() => (domain ? buildPanels(series, domain.lo, domain.hi) : []), [series, domain]);
  const plotWidth = Math.max(0, width - AXIS_W - RIGHT);
  const axis = useMemo(
    () => (domain ? timeAxis(domain.lo, domain.hi, plotWidth) : null),
    [domain, plotWidth],
  );

  if (list(series?.indicators).length === 0) {
    return (
      <div ref={rootRef} className="w-full min-w-0">
        <EmptyState title="이 모델은 따로 그릴 판정 지표가 없습니다" />
      </div>
    );
  }
  if (!domain || !axis) {
    return (
      <div ref={rootRef} className="w-full min-w-0">
        <EmptyState title="이 기간에 그릴 판정 지표가 없습니다" />
      </div>
    );
  }
  return (
    <div ref={rootRef} className="flex w-full min-w-0 flex-col gap-5">
      <p className="text-xs leading-5 text-ink-muted">
        {domain.from} ~ {domain.to}
        {mode === "revised"
          ? " · 사후 이력을 골랐습니다. 사후 값이 있는 지표만 사후 값으로 바뀝니다."
          : " · 실시간 이력의 값입니다."}
        {series.downsampled === "weekly" ? " 5년 초과 구간은 주간 값입니다." : ""}
      </p>
      {panels.map((panel) => {
        const last = panel.rows[panel.rows.length - 1];
        return (
          <section key={panel.id} aria-label={`${panel.name} 지표`} data-indicator={panel.id}>
            <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 text-xs leading-5">
              <p className="min-w-0">
                <span className="font-medium text-ink-secondary">{panel.name}</span>
                {panel.unit && <span className="ml-1 text-ink-muted">({panel.unit})</span>}
              </p>
              {last && (
                <p className="num text-ink-muted">
                  마지막 {isoDay(last.t)} · <span className="text-ink">{formatValue(last.v, panel.digits, panel.unit)}</span>
                </p>
              )}
            </div>
            {panel.thresholds.length > 0 && (
              <p className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] leading-5 text-ink-muted">
                {panel.thresholds.map((line) => (
                  <span key={`${line.label}-${line.value}`} className="inline-flex items-center gap-1.5">
                    <ThresholdKey />
                    임계 {line.label} <span className="num">{formatValue(line.value, panel.digits, panel.unit)}</span>
                  </span>
                ))}
              </p>
            )}
            <div className="relative mt-1" style={{ height: PANEL_H }}>
              {panel.rows.length === 0 ? (
                <p className="flex h-full items-center justify-center rounded-lg border border-dashed border-edge text-xs text-ink-muted">
                  이 기간에 값이 없습니다
                </p>
              ) : (
                width > 0 && (
                  <PanelChart
                    panel={panel}
                    width={width}
                    lo={domain.lo}
                    hi={domain.hi}
                    axis={axis}
                    plotWidth={plotWidth}
                  />
                )
              )}
            </div>
          </section>
        );
      })}
    </div>
  );
}
