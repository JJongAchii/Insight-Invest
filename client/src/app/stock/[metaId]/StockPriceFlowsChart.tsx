"use client";

import React, { useId, useMemo } from "react";
import {
  ResponsiveContainer,
  ComposedChart,
  Line,
  Bar,
  Cell,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  ReferenceLine,
} from "recharts";

import { InsightTickerFlowRow, PricePoint } from "@/state/api";
import { fmtKrwChange, krwAxis } from "@/components/info/format";
import { formatChartDate, formatDate } from "@/lib/market";
import StatusIcon from "@/components/info/StatusIcon";

interface StockPriceFlowsChartProps {
  prices: PricePoint[];
  /** KR daily investor flows, in KRW. Missing observations stay null. */
  flows: InsightTickerFlowRow[] | null;
  flowLoading?: boolean;
  flowError?: boolean;
  onRetryFlows?: () => void;
  showFrgn: boolean;
  showInst: boolean;
  isKr: boolean;
  height?: number;
}

interface ChartPoint {
  date: string;
  price: number | null;
  /** Daily net buys in 억 (KRW / 1e8). */
  frgn: number | null;
  inst: number | null;
}

const tooltipContentStyle: React.CSSProperties = {
  background: "var(--surface-overlay)",
  border: "1px solid var(--border)",
  borderRadius: 12,
  color: "var(--text-primary)",
};

const toEok = (value: number | null | undefined): number | null =>
  value == null || !Number.isFinite(value) ? null : value / 1e8;

/**
 * Stock detail centerpiece: adjusted close as a line on top and, for KR, daily
 * foreign/institution net buying as sign-colored bars in a second chart below.
 * Each chart keeps one y-axis (원 / 억 or 조); both share the date axis and a synced
 * tooltip. Token styling matches TimeSeriesChart.
 */
const StockPriceFlowsChart: React.FC<StockPriceFlowsChartProps> = ({
  prices,
  flows,
  flowLoading = false,
  flowError = false,
  onRetryFlows,
  showFrgn,
  showInst,
  isKr,
  height = 360,
}) => {
  const syncId = useId();
  const data = useMemo<ChartPoint[]>(() => {
    const flowByDate = new Map<string, InsightTickerFlowRow>();
    // Price dates can include T00:00:00; flows use YYYY-MM-DD. These are
    // exchange trading dates, so match their date text without timezone shifts.
    for (const row of flows ?? []) flowByDate.set(row.date.slice(0, 10), row);
    return prices.map((p) => {
      const date = p.trade_date.slice(0, 10);
      const flow = flowByDate.get(date);
      return {
        date,
        price: p.value ?? p.adj_close,
        frgn: toEok(flow?.frgn_net),
        inst: toEok(flow?.inst_net),
      };
    });
  }, [prices, flows]);

  const frgnVisible = isKr && showFrgn && data.some((row) => row.frgn != null);
  const instVisible = isKr && showInst && data.some((row) => row.inst != null);
  const observed = data.filter((row) =>
    (frgnVisible && row.frgn != null) || (instVisible && row.inst != null)
  );
  const latest = observed.at(-1);
  // One unit on the flow axis: 조 when the largest bar reaches 1조, 억 from 1억, 만 below (design layer 2 §2).
  const flowAxis = useMemo(() => {
    const largest = Math.max(0, ...data.flatMap((row) => [row.frgn, row.inst]).map((eok) => Math.abs(eok ?? 0)));
    const axis = krwAxis(largest * 1e8);
    return (eok: number) => axis(eok * 1e8);
  }, [data]);
  // Net buys get their own chart under the price; together they keep the old total height.
  const flowChartVisible = frgnVisible || instVisible;
  const flowChartHeight = Math.round(height / 3);
  const priceChartHeight = flowChartVisible ? height - flowChartHeight : height;

  const priceFormatter = (value: number): string =>
    isKr
      ? `${Math.round(value).toLocaleString()}`
      : `$${value.toLocaleString(undefined, { maximumFractionDigits: 0 })}`;

  const tooltipFormatter = (
    value: unknown,
    name: unknown
  ): [string, string] => {
    const seriesName = String(name ?? "");
    if (typeof value !== "number") return [String(value ?? "—"), seriesName];
    if (seriesName === "종가") {
      const formatted = isKr
        ? `${Math.round(value).toLocaleString()}원`
        : `$${value.toLocaleString(undefined, {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
          })}`;
      return [formatted, seriesName];
    }
    // Flow bars are denominated in 억; a small net buy keeps its digits ("−4,000만", not "0억").
    return [fmtKrwChange(value * 1e8), seriesName];
  };

  return (
    <div className="min-w-0 space-y-3">
      {isKr && <section aria-label="투자자 수급 정보" aria-live="polite" className="space-y-2 text-meta">
        {flowError ? (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-edge bg-raised px-3 py-2">
            <span className="text-status-warn"><StatusIcon level="warn" size={12} inline />수급 데이터를 불러오지 못했습니다.</span>
            <button type="button" className="btn-secondary" onClick={onRetryFlows}>수급 다시 시도</button>
          </div>
        ) : flowLoading && !flows ? (
          <p className="text-ink-muted">수급 데이터를 불러오는 중…</p>
        ) : !latest ? (
          <p className="text-ink-muted">선택 기간에 제공되는 {showFrgn && showInst ? "외국인·기관" : showFrgn ? "외국인" : "기관"} 수급 데이터가 없습니다.</p>
        ) : null}
        {latest && <>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-ink-secondary">
            <span>최근 수급 · {formatDate(latest.date)}</span>
            {showFrgn && <span>외국인 <strong className="num text-ink">{latest.frgn == null ? "미제공" : fmtKrwChange(latest.frgn * 1e8)}</strong></span>}
            {showInst && <span>기관 <strong className="num text-ink">{latest.inst == null ? "미제공" : fmtKrwChange(latest.inst * 1e8)}</strong></span>}
          </div>
          <p className="text-ink-muted">
            선: 가격 · 막대: 일별 순매수 · 양수는 순매수, 음수는 순매도
          </p>
          <p className="text-ink-muted">수급 표시 구간 {formatDate(observed[0].date)} ~ {formatDate(latest.date)} · 결측일은 비워 둡니다.</p>
        </>}
      </section>}
      <div className="min-w-0">
        {isKr && <p className="mb-1 text-meta text-ink-muted">가격(원)</p>}
        <ResponsiveContainer width="100%" height={priceChartHeight}>
          <ComposedChart data={data} syncId={syncId} margin={{ top: 8, right: 0, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--grid-line)" vertical={false} />
            {/* With the net-buy chart below, dates show once on its axis; the band
                scale puts each price point over the matching bar. */}
            <XAxis
              dataKey="date"
              scale={flowChartVisible ? "band" : "auto"}
              hide={flowChartVisible}
              tick={{ fill: "var(--text-muted)", fontSize: 12 }}
              axisLine={{ stroke: "var(--border)" }}
              tickLine={{ stroke: "var(--border)" }}
              minTickGap={40}
              tickFormatter={formatChartDate}
            />
            <YAxis
              domain={["auto", "auto"]}
              tick={{ fill: "var(--text-muted)", fontSize: 12 }}
              axisLine={{ stroke: "var(--border)" }}
              tickLine={{ stroke: "var(--border)" }}
              tickFormatter={priceFormatter}
              width={64}
            />
            <Tooltip
              contentStyle={tooltipContentStyle}
              labelStyle={{ color: "var(--text-secondary)" }}
              formatter={tooltipFormatter}
              labelFormatter={(label) => formatDate(String(label))}
            />
            <Line
              type="monotone"
              dataKey="price"
              name="종가"
              stroke="var(--chart-1)"
              strokeWidth={1.8}
              dot={false}
              connectNulls
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      {flowChartVisible && (
        <div className="min-w-0">
          <p className="mb-1 text-meta text-ink-muted">일별 순매수</p>
          <ResponsiveContainer width="100%" height={flowChartHeight}>
            <ComposedChart data={data} syncId={syncId} margin={{ top: 8, right: 0, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="var(--grid-line)" vertical={false} />
              <XAxis
                dataKey="date"
                tick={{ fill: "var(--text-muted)", fontSize: 12 }}
                axisLine={{ stroke: "var(--border)" }}
                tickLine={{ stroke: "var(--border)" }}
                minTickGap={40}
                tickFormatter={formatChartDate}
              />
              <YAxis
                tick={{ fill: "var(--text-muted)", fontSize: 12 }}
                axisLine={{ stroke: "var(--border)" }}
                tickLine={{ stroke: "var(--border)" }}
                tickFormatter={flowAxis}
                width={64}
              />
              <Tooltip
                contentStyle={tooltipContentStyle}
                labelStyle={{ color: "var(--text-secondary)" }}
                formatter={tooltipFormatter}
                labelFormatter={(label) => formatDate(String(label))}
              />
              <ReferenceLine y={0} stroke="var(--text-muted)" strokeDasharray="4 4" />
              {frgnVisible && (
                <Bar
                  dataKey="frgn"
                  name="외국인 순매수"
                  fillOpacity={0.5}
                  isAnimationActive={false}
                >
                  {data.map((d) => (
                    <Cell
                      key={`frgn-${d.date}`}
                      fill={(d.frgn ?? 0) >= 0 ? "var(--gains)" : "var(--losses)"}
                    />
                  ))}
                </Bar>
              )}
              {instVisible && (
                <Bar
                  dataKey="inst"
                  name="기관 순매수"
                  fillOpacity={0.3}
                  isAnimationActive={false}
                >
                  {data.map((d) => (
                    <Cell
                      key={`inst-${d.date}`}
                      fill={(d.inst ?? 0) >= 0 ? "var(--gains)" : "var(--losses)"}
                    />
                  ))}
                </Bar>
              )}
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
};

export default StockPriceFlowsChart;
