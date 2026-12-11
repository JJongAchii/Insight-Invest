"use client";

import React from "react";
import {
  ResponsiveContainer,
  LineChart,
  Line,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
  ReferenceArea,
  ReferenceLine,
  Brush,
} from "recharts";
import { fmtAxis, withMinus } from "@/components/info/format";

export interface TimeSeriesSeries {
  key: string;
  name?: string;
  color?: string;
  /** Line width; defaults to 1.8. */
  strokeWidth?: number;
  /** Line opacity (0–1); defaults to 1. Useful to mute non-highlighted series. */
  opacity?: number;
}

export interface TimeSeriesReferenceArea {
  x1: string;
  x2: string;
  color?: string;
}

export interface TimeSeriesReferenceLineX {
  /** Date (x-axis category) the vertical line is drawn at. */
  x: string;
  label?: string;
  color?: string;
}

export interface TimeSeriesChartProps {
  data: { date: string; [series: string]: number | string | null }[];
  series: TimeSeriesSeries[];
  height?: number;
  yFormatter?: (value: number) => string;
  /** Formats tooltip values when they need more than the axis ticks show; defaults to yFormatter. */
  valueFormatter?: (value: number) => string;
  /** Formats the date category on the x-axis ticks (and the tooltip title unless xLabelFormatter is given). */
  xFormatter?: (date: string) => string;
  /** Formats the date in the tooltip title, e.g. with the year the ticks leave out. */
  xLabelFormatter?: (date: string) => string;
  showBrush?: boolean;
  referenceAreas?: TimeSeriesReferenceArea[];
  /** Vertical dashed markers (e.g. strategy save date). */
  referenceLinesX?: TimeSeriesReferenceLineX[];
  baseline?: number;
}

const DEFAULT_COLORS = [
  "var(--chart-1)",
  "var(--chart-2)",
  "var(--chart-3)",
  "var(--chart-4)",
  "var(--chart-5)",
  "var(--chart-6)",
];

const tooltipContentStyle: React.CSSProperties = {
  background: "var(--surface-overlay)",
  border: "1px solid var(--border)",
  borderRadius: 12,
  color: "var(--text-primary)",
};

/** Token-themed recharts line chart for date-indexed series. */
const TimeSeriesChart: React.FC<TimeSeriesChartProps> = ({
  data,
  series,
  height = 320,
  yFormatter,
  valueFormatter,
  xFormatter,
  xLabelFormatter = xFormatter,
  showBrush = false,
  referenceAreas,
  referenceLinesX,
  baseline,
}) => {
  // Ticks and tooltip numbers always carry the true minus (design layer 2 §2), whatever the caller's formatter wrote.
  const formatY = (value: number) => withMinus(yFormatter ? yFormatter(value) : fmtAxis(value));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="var(--grid-line)" vertical={false} />
        <XAxis
          dataKey="date"
          tick={{ fill: "var(--text-muted)", fontSize: 12 }}
          axisLine={{ stroke: "var(--border)" }}
          tickLine={{ stroke: "var(--border)" }}
          minTickGap={40}
          tickFormatter={xFormatter ? (value) => xFormatter(String(value)) : undefined}
        />
        <YAxis
          tick={{ fill: "var(--text-muted)", fontSize: 12 }}
          axisLine={{ stroke: "var(--border)" }}
          tickLine={{ stroke: "var(--border)" }}
          tickFormatter={formatY}
          domain={["auto", "auto"]}
          width={56}
        />
        <Tooltip
          contentStyle={tooltipContentStyle}
          labelStyle={{ color: "var(--text-secondary)" }}
          labelFormatter={xLabelFormatter ? (label) => xLabelFormatter(String(label)) : undefined}
          formatter={(value) =>
            typeof value === "number"
              ? valueFormatter ? withMinus(valueFormatter(value)) : formatY(value)
              : Array.isArray(value)
                ? value.join(" – ")
                : String(value ?? "—")
          }
        />
        {series.length > 1 && (
          <Legend
            wrapperStyle={{ fontSize: 12, color: "var(--text-secondary)" }}
            iconType="circle"
            iconSize={8}
          />
        )}
        {referenceAreas?.map((area, i) => (
          <ReferenceArea
            key={`${area.x1}-${area.x2}-${i}`}
            x1={area.x1}
            x2={area.x2}
            fill={area.color ?? "var(--text-muted)"}
            fillOpacity={0.14}
            strokeOpacity={0}
          />
        ))}
        {referenceLinesX?.map((line, i) => (
          <ReferenceLine
            key={`${line.x}-${i}`}
            x={line.x}
            stroke={line.color ?? "var(--text-muted)"}
            strokeDasharray="4 4"
            label={
              line.label
                ? {
                    value: line.label,
                    position: "insideTopRight",
                    fill: line.color ?? "var(--text-muted)",
                    fontSize: 12,
                  }
                : undefined
            }
          />
        ))}
        {baseline !== undefined && (
          <ReferenceLine
            y={baseline}
            stroke="var(--text-muted)"
            strokeDasharray="4 4"
          />
        )}
        {series.map((s, i) => (
          <Line
            key={s.key}
            type="monotone"
            dataKey={s.key}
            name={s.name ?? s.key}
            stroke={s.color ?? DEFAULT_COLORS[i % DEFAULT_COLORS.length]}
            strokeWidth={s.strokeWidth ?? 1.8}
            strokeOpacity={s.opacity ?? 1}
            dot={false}
            connectNulls
          />
        ))}
        {showBrush && (
          <Brush
            dataKey="date"
            height={24}
            stroke="var(--border)"
            fill="var(--surface-raised)"
            travellerWidth={8}
            tickFormatter={() => ""}
          />
        )}
      </LineChart>
    </ResponsiveContainer>
  );
};

export default TimeSeriesChart;
