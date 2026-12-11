"use client";

import React, { useMemo } from "react";
import {
  ResponsiveContainer,
  ScatterChart,
  Scatter,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
} from "recharts";
import { EfficientFrontierResponse } from "@/state/api";
import { fmtAxis, fmtNumber, fmtPct } from "@/components/info/format";

// Axis ticks carry their own "%" and the true minus; no Recharts unit, so the tooltip shows "%" once.
const pctTick = (value: number) => `${fmtAxis(value)}%`;

interface EfficientFrontierChartProps {
  data: EfficientFrontierResponse;
}

interface FrontierPoint {
  x: number;
  y: number;
  label?: string;
}

const EfficientFrontierChart: React.FC<EfficientFrontierChartProps> = ({
  data,
}) => {
  const { frontierPoints, assetPoints, maxSharpePoint, minVolPoint } =
    useMemo(() => {
      const frontierPoints: FrontierPoint[] = data.frontier_points.map((p) => ({
        x: p.volatility * 100,
        y: p.return * 100,
      }));

      const assetPoints: FrontierPoint[] = Object.entries(data.asset_stats).map(
        ([ticker, stats]) => ({
          x: stats.volatility * 100,
          y: stats.expected_return * 100,
          label: ticker,
        })
      );

      const maxSharpePoint: FrontierPoint[] = [
        {
          x: data.max_sharpe.volatility * 100,
          y: data.max_sharpe.expected_return * 100,
          label: "최대 샤프 비율",
        },
      ];

      const minVolPoint: FrontierPoint[] = [
        {
          x: data.min_volatility.volatility * 100,
          y: data.min_volatility.expected_return * 100,
          label: "최소 변동성",
        },
      ];

      return { frontierPoints, assetPoints, maxSharpePoint, minVolPoint };
    }, [data]);

  return (
    <div className="card">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
        <h3 className="text-section font-semibold text-ink">효율적 투자선</h3>
        <p className="text-meta text-ink-muted">오른쪽 위일수록 기대수익과 변동성이 함께 큽니다.</p>
      </div>
      <div style={{ height: 400 }}>
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 8, right: 8, bottom: 16, left: 8 }}>
            <CartesianGrid stroke="var(--grid-line)" />
            <XAxis
              type="number"
              dataKey="x"
              name="변동성"
              domain={["auto", "auto"]}
              tickFormatter={pctTick}
              tick={{ fill: "var(--text-muted)", fontSize: 12 }}
              axisLine={{ stroke: "var(--border)" }}
              tickLine={{ stroke: "var(--border)" }}
              label={{
                value: "변동성 (%)",
                position: "insideBottom",
                offset: -8,
                fill: "var(--text-secondary)",
                fontSize: 12,
              }}
            />
            <YAxis
              type="number"
              dataKey="y"
              name="기대수익률"
              domain={["auto", "auto"]}
              tickFormatter={pctTick}
              tick={{ fill: "var(--text-muted)", fontSize: 12 }}
              axisLine={{ stroke: "var(--border)" }}
              tickLine={{ stroke: "var(--border)" }}
              label={{
                value: "기대수익률 (%)",
                angle: -90,
                position: "insideLeft",
                fill: "var(--text-secondary)",
                fontSize: 12,
              }}
            />
            <Tooltip
              cursor={{ strokeDasharray: "3 3", stroke: "var(--border-strong)" }}
              contentStyle={{
                background: "var(--surface-overlay)",
                border: "1px solid var(--border)",
                borderRadius: 12,
                color: "var(--text-primary)",
              }}
              formatter={(value, name) => [
                typeof value === "number" ? fmtPct(value, 2) : String(value ?? "—"),
                String(name),
              ]}
              // eslint-disable-next-line @typescript-eslint/no-explicit-any
              labelFormatter={(_label: unknown, payload: any) =>
                payload?.[0]?.payload?.label ?? ""
              }
            />
            <Legend
              wrapperStyle={{ fontSize: 12, color: "var(--text-secondary)" }}
              iconSize={8}
            />
            <Scatter
              name="효율적 투자선"
              data={frontierPoints}
              fill="var(--chart-1)"
              line={{ stroke: "var(--chart-1)", strokeWidth: 1.8 }}
              shape="circle"
            />
            <Scatter
              name="개별 자산"
              data={assetPoints}
              fill="var(--text-muted)"
            />
            <Scatter
              name="최대 샤프 비율"
              data={maxSharpePoint}
              fill="var(--chart-2)"
              shape="diamond"
            />
            <Scatter
              name="최소 변동성"
              data={minVolPoint}
              fill="var(--chart-4)"
              shape="triangle"
            />
          </ScatterChart>
        </ResponsiveContainer>
      </div>
      <div className="mt-4 flex flex-wrap gap-x-6 gap-y-2 text-meta text-ink-muted">
        <span className="flex items-center gap-2">
          <span
            className="w-3 h-3 rotate-45"
            style={{ backgroundColor: "var(--chart-2)" }}
          ></span>
          최대 샤프 비율{" "}
          <span className="num">{fmtNumber(data.max_sharpe.sharpe_ratio, 2)}</span>
        </span>
        <span className="flex items-center gap-2">
          <span
            className="w-0 h-0 border-l-[6px] border-r-[6px] border-b-[10px] border-l-transparent border-r-transparent"
            style={{ borderBottomColor: "var(--chart-4)" }}
          ></span>
          최소 변동성{" "}
          <span className="num">{fmtPct(data.min_volatility.volatility * 100, 2)}</span>
        </span>
      </div>
    </div>
  );
};

export default EfficientFrontierChart;
