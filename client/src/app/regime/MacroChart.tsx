"use client";

import React, { useMemo } from "react";
import TimeSeriesChart, {
  TimeSeriesReferenceArea,
} from "@/components/charts/TimeSeriesChart";
import InfoTip from "@/components/ui/InfoTip";
import type { IndicatorCaptionText } from "@/content/indicatorCaptions";
import { CADENCE_WORDS, observedText, pointText, yearMonthText, type Cadence } from "@/lib/usIndicators.mjs";
import IndicatorCaption from "./IndicatorCaption";
import { fmtNumber } from "@/components/info/format";

interface MacroData {
  macro_id: string;
  base_date: string;
  value: number;
}

interface MacroChartProps {
  primaryData: MacroData[];
  recessionData: MacroData[];
  primaryLabel: string;
  recessionLabel: string;
  title: string;
  subtitle?: string;
  baseline?: number;
  /** INDICATOR_HELP key; renders an InfoTip next to the chart title. */
  helpKey?: string;
  /** Role and direction lines under the title (spec 2026-12-10 regime base rates §6). */
  caption?: IndicatorCaptionText;
  /** Observation cadence of the primary series: its dates read "12월 8일" (daily) or "11월분" (monthly). */
  cadence: Cadence;
  /** Newest date on the tab; a date in another year keeps its year. */
  relativeTo?: string | null;
  /** Writes the latest value and the tooltip value, with its unit. Defaults to two decimals. */
  formatValue?: (value: number) => string;
  /** Writes the y-axis ticks when they need a shorter form than formatValue. */
  formatAxis?: (value: number) => string;
}

const twoDecimals = (value: number) => fmtNumber(value, 2);

const MacroChart: React.FC<MacroChartProps> = ({
  primaryData,
  recessionData,
  primaryLabel,
  recessionLabel,
  title,
  subtitle,
  baseline,
  helpKey,
  caption,
  cadence,
  relativeTo,
  formatValue = twoDecimals,
  formatAxis,
}) => {
  const { chartData, recessionAreas } = useMemo(() => {
    const data = (primaryData ?? []).map((d) => ({
      date: d.base_date,
      value: d.value,
    }));

    // Map recession values onto the primary series dates, then compute
    // contiguous ranges where the recession indicator === 1.
    const recessionByDate = new Map<string, number>(
      (recessionData ?? []).map((d) => [d.base_date, d.value])
    );

    const areas: TimeSeriesReferenceArea[] = [];
    let rangeStart: string | null = null;
    let prevDate: string | null = null;

    for (const point of data) {
      const inRecession = recessionByDate.get(point.date) === 1;
      if (inRecession && rangeStart === null) {
        rangeStart = point.date;
      } else if (!inRecession && rangeStart !== null) {
        areas.push({ x1: rangeStart, x2: prevDate ?? rangeStart });
        rangeStart = null;
      }
      prevDate = point.date;
    }
    if (rangeStart !== null && prevDate !== null) {
      areas.push({ x1: rangeStart, x2: prevDate });
    }

    return { chartData: data, recessionAreas: areas };
  }, [primaryData, recessionData]);

  const latest = primaryData?.[primaryData.length - 1];
  const latestValue = latest?.value;
  const latestWhen = observedText(latest?.base_date, cadence, relativeTo);

  return (
    <div className="card">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        {/* 제목·캡션 칸은 16rem 아래로 줄지 않는다 — 좁은 카드에서는 최신값이 캡션 옆에 끼지 않고 아래 줄로 내려간다 */}
        <div className="min-w-0 flex-1 basis-64">
          <h3 className="text-base font-semibold text-ink">
            <span className="inline-flex items-center gap-1.5">
              {title}
              {helpKey && <InfoTip helpKey={helpKey} />}
            </span>
          </h3>
          {caption && (
            <div className="mt-1">
              <IndicatorCaption caption={caption} />
            </div>
          )}
          <p className="text-meta text-ink-muted mt-0.5">
            {subtitle ?? `${primaryLabel} · ${CADENCE_WORDS[cadence]} · 음영: ${recessionLabel}`}
          </p>
        </div>
        {latestValue !== undefined && (
          <span className="num text-sm font-medium text-ink-secondary">
            {formatValue(latestValue)}
            <span className="mt-1 block font-sans text-meta text-ink-muted">
              {cadence === "daily" ? `${latestWhen} 기준` : latestWhen}
            </span>
          </span>
        )}
      </div>
      <TimeSeriesChart
        data={chartData}
        series={[{ key: "value", name: primaryLabel, color: "var(--chart-1)" }]}
        height={300}
        showBrush
        referenceAreas={recessionAreas}
        baseline={baseline}
        yFormatter={formatAxis}
        valueFormatter={formatValue}
        xFormatter={yearMonthText}
        xLabelFormatter={(date) => pointText(date, cadence)}
      />
    </div>
  );
};

export default MacroChart;
