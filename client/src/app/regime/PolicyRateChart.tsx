"use client";

import React, { useMemo, useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import InfoTip from "@/components/ui/InfoTip";
import { INDICATOR_CAPTIONS } from "@/content/indicatorCaptions";
import type { RegimePolicyRateResponse } from "@/state/api";
import {
  dayText,
  fullDayText,
  missingEffectiveText,
  policyChartData,
  policySummary,
  policyTableRows,
  policyTarget,
  rangeText,
  rateText,
  yearStarts,
  yearText,
  type PolicyChartPoint,
} from "@/lib/usIndicators.mjs";
import IndicatorCaption from "./IndicatorCaption";

// 계단 띠 = 연준 목표 범위(범주 색 --chart-1의 옅은 칠과 가장자리 선), 선 = 일간 실효금리(중립 잉크 2px).
// 축은 하나(%)이고 등락색은 쓰지 않는다. 마우스·키보드 초점에 세로 기준선과 툴팁, 그림 아래에 표 보기(dataviz).
const BAND = "var(--chart-1)";
const BAND_WASH = "color-mix(in srgb, var(--chart-1) 16%, transparent)";
const INK = "var(--text-primary)";
const AXIS_TICK = { fill: "var(--text-muted)", fontSize: 11 };
const AXIS_LINE = { stroke: "var(--border)" };

/** 범례·툴팁의 띠 표시 — 마크처럼 위아래 가장자리 선이 있는 옅은 칠. */
const BandKey: React.FC = () => (
  <span
    aria-hidden
    className="inline-block h-2.5 w-4 shrink-0 border-y"
    style={{ borderColor: BAND, backgroundColor: BAND_WASH }}
  />
);

/** 범례·툴팁의 선 표시 — 짧은 2px 선. */
const LineKey: React.FC = () => (
  <span aria-hidden className="relative inline-block h-2.5 w-4 shrink-0">
    <span className="absolute inset-x-0 top-1/2 h-0.5 -translate-y-1/2 rounded-full" style={{ backgroundColor: INK }} />
  </span>
);

/** 툴팁 — 날짜, 그다음 값이 앞서고 이름이 뒤따른다. 실효금리가 없으면 그 사유(발표 전·자료 없음). */
function PolicyTooltip({ point, effective }: { point: PolicyChartPoint; effective: RegimePolicyRateResponse["effective"] }) {
  return (
    <div
      className="rounded-lg border border-edge bg-overlay px-3 py-2 text-[11px] leading-5 shadow-lg"
      data-testid="policy-rate-tooltip"
    >
      <p className="text-ink-secondary">{fullDayText(point.date)}</p>
      <p className="flex items-center gap-1.5">
        <BandKey />
        <span className="num text-sm font-semibold text-ink">{rangeText(point.lower, point.upper)}</span>
        <span className="text-ink-muted">목표 범위</span>
      </p>
      <p className="flex items-center gap-1.5">
        <LineKey />
        {point.effective === null ? (
          <span className="text-ink-secondary">실효금리 {missingEffectiveText(point.date, effective)}</span>
        ) : (
          <>
            <span className="num text-sm font-semibold text-ink">{rateText(point.effective)}</span>
            <span className="text-ink-muted">실효금리</span>
          </>
        )}
      </p>
    </div>
  );
}

/** 표 보기 — 차트의 주간 값 전부(최근 주 먼저). 범위가 바뀐 주에는 범위 아래에 그 폭을 적는다. 열 때만 그린다. */
function PolicyTable({ points }: { points: PolicyChartPoint[] }) {
  const [open, setOpen] = useState(false);
  const rows = useMemo(() => (open ? policyTableRows(points) : []), [open, points]);
  const head = "sticky top-0 whitespace-nowrap bg-surface py-1.5 font-medium";
  return (
    <details className="mt-3 text-xs" data-testid="policy-rate-table" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer text-ink-secondary hover:text-ink">표로 보기</summary>
      {open && (
        <div className="mt-2 max-h-72 overflow-auto rounded-lg border border-edge">
          <table className="w-full text-[11px]">
            <caption className="sr-only">
              연준 목표 범위와 실효금리 — 주간(금요일) 값, 최근 주부터. 범위가 바뀐 주에는 바뀐 폭을 함께 적었습니다.
            </caption>
            <thead>
              <tr className="text-ink-muted">
                <th scope="col" className={`${head} pl-2 pr-2 text-left`}>날짜</th>
                <th scope="col" className={`${head} px-1.5 text-right`}>목표 범위</th>
                <th scope="col" className={`${head} pl-1.5 pr-2 text-right`}>실효금리</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.date} className="border-t border-edge align-top">
                  <th scope="row" className="whitespace-nowrap py-1 pl-2 pr-2 text-left font-normal text-ink-secondary">
                    {row.day}
                  </th>
                  <td className="num whitespace-nowrap px-1.5 py-1 text-right text-ink">
                    {row.range}
                    {row.change && (
                      <span className="block text-[10px] text-ink-muted">
                        {row.change} <span className="font-sans">변경</span>
                      </span>
                    )}
                  </td>
                  <td className="num whitespace-nowrap py-1 pl-1.5 pr-2 text-right text-ink">{row.effective}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </details>
  );
}

interface PolicyRateChartProps {
  policy: RegimePolicyRateResponse;
  /** Newest date on the tab; a date in another year keeps its year. */
  relativeTo?: string | null;
}

/** 연준 목표 범위(계단 띠)와 일간 실효금리(선), 최근 5년 주간 — GET /regime/policy-rate에 목표 범위가 있을 때만 그린다. */
const PolicyRateChart: React.FC<PolicyRateChartProps> = ({ policy, relativeTo }) => {
  const points = useMemo(() => policyChartData(policy.history), [policy.history]);
  const ticks = useMemo(() => yearStarts(points.map((point) => point.date)), [points]);
  const target = policyTarget(policy);
  if (!target || points.length < 2) return null;

  return (
    <div className="card" data-testid="policy-rate-chart">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-64">
          <h3 className="text-base font-semibold text-ink">
            <span className="inline-flex items-center gap-1.5">
              연준 목표 범위와 실효금리 (%)
              <InfoTip helpKey="macro.fedfunds" />
            </span>
          </h3>
          <div className="mt-1">
            <IndicatorCaption caption={INDICATOR_CAPTIONS.fed_target} />
          </div>
          <p className="mt-0.5 text-xs text-ink-muted" data-testid="policy-rate-reading">
            띠는 연준 목표 범위, 선은 실제 거래된 실효금리입니다. 최근 5년을 주마다(금요일) 찍었습니다.
          </p>
        </div>
        <span className="num text-sm font-medium text-ink-secondary">
          {rangeText(target.lower, target.upper)}
          <span className="mt-1 block font-sans text-[11px] text-ink-muted">{dayText(target.as_of, relativeTo)} 기준</span>
        </span>
      </div>
      <ul className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] leading-5 text-ink-secondary" aria-label="범례">
        <li className="inline-flex items-center gap-1.5">
          <BandKey />
          연준 목표 범위
        </li>
        <li className="inline-flex items-center gap-1.5">
          <LineKey />
          실효금리(일간)
        </li>
      </ul>
      <ResponsiveContainer width="100%" height={280}>
        <ComposedChart
          data={points}
          margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
          title="연준 목표 범위와 실효금리"
          desc={policySummary(policy, points, relativeTo)}
        >
          <CartesianGrid stroke="var(--grid-line)" vertical={false} />
          <XAxis
            dataKey="date"
            ticks={ticks}
            interval="preserveStartEnd"
            minTickGap={8}
            tickFormatter={(value) => yearText(String(value))}
            tick={AXIS_TICK}
            axisLine={AXIS_LINE}
            tickLine={AXIS_LINE}
          />
          <YAxis
            width={32}
            domain={[0, (dataMax: number) => Math.max(1, Math.ceil(dataMax + 0.5))]}
            allowDecimals={false}
            tick={AXIS_TICK}
            axisLine={AXIS_LINE}
            tickLine={AXIS_LINE}
          />
          <Tooltip
            cursor={{ stroke: "var(--text-muted)", strokeOpacity: 0.6, strokeWidth: 1 }}
            isAnimationActive={false}
            content={({ active, payload }) => {
              const point = payload?.[0]?.payload as PolicyChartPoint | undefined;
              return active && point ? <PolicyTooltip point={point} effective={policy.effective} /> : null;
            }}
          />
          <Area
            type="stepAfter"
            dataKey="range"
            name="연준 목표 범위"
            stroke={BAND}
            strokeWidth={1.5}
            fill={BAND}
            fillOpacity={0.16}
            dot={false}
            activeDot={false}
            isAnimationActive={false}
          />
          <Line
            type="linear"
            dataKey="effective"
            name="실효금리"
            stroke={INK}
            strokeWidth={2}
            dot={false}
            activeDot={{ r: 4, fill: INK, stroke: "var(--surface)", strokeWidth: 2 }}
            connectNulls={false}
            isAnimationActive={false}
          />
        </ComposedChart>
      </ResponsiveContainer>
      <PolicyTable points={points} />
    </div>
  );
};

export default PolicyRateChart;
