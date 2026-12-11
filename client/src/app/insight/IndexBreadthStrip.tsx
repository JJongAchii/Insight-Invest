"use client";

import React, { useMemo } from "react";
import {
  InsightMarket,
  useFetchInsightBreadthQuery,
  useFetchInsightIndexPositionQuery,
  useFetchInsightIndexQuery,
} from "@/state/api";
import { fmtMonthDay } from "@/components/info";
import { CARD_INDICES, cardLine } from "@/lib/indexPosition.mjs";
import Card from "@/components/ui/Card";
import StatTile from "@/components/ui/StatTile";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import TimeSeriesChart from "@/components/charts/TimeSeriesChart";
import { Segmented } from "./format";

interface IndexBreadthStripProps {
  market: InsightMarket;
  onMarketChange: (market: InsightMarket) => void;
}

const MARKET_OPTIONS: { id: InsightMarket; label: string }[] = [
  { id: "KOSPI", label: "KOSPI" },
  { id: "KOSDAQ", label: "KOSDAQ" },
];

const SERIES_COLOR: Record<string, string> = { KOSPI: "var(--chart-1)", KOSDAQ: "var(--chart-2)" };

/**
 * Spec 2026-12-11 index-stock-position §1.6: each index's place in its own ten years, from the same report as the
 * position table further down the tab. Says so when that report is missing instead of leaving a silent gap.
 */
const LongRunLines: React.FC = () => {
  const { data, isLoading, error } = useFetchInsightIndexPositionQuery();
  if (isLoading) return null;
  const built = data && typeof data.as_of === "string" && "rows" in data ? data : null;
  if (error || !built) {
    return (
      <p className="mt-3 text-meta text-ink-muted">
        {error ? "10년 중 위치를 불러오지 못했습니다." : "10년 중 위치는 첫 계산 전입니다."}
      </p>
    );
  }
  const lines = CARD_INDICES.map((index) => ({
    ...index,
    row: built.rows.find((row) => row.group === "market" && row.name === index.name),
  })).filter((line) => line.row);
  if (lines.length === 0) return null;
  return (
    <div className="mt-3 border-t border-edge pt-3">
      <p className="text-meta text-ink-muted">
        10년 중 위치 · {fmtMonthDay(built.as_of)} 종가 · 가격 지수
      </p>
      <dl className="mt-1 space-y-1">
        {lines.map((line) => (
          <div key={line.label} className="flex flex-wrap items-baseline gap-x-2 text-meta">
            <dt className="flex items-center gap-1.5 font-medium text-ink">
              <span
                aria-hidden
                className="inline-block h-2 w-2 shrink-0 rounded-full"
                style={{ background: SERIES_COLOR[line.label] }}
              />
              {line.label}
            </dt>
            <dd className="num text-ink-secondary">
              {/* Each part stays on one line ("하위 5% 선 2,216.28"); the break falls between parts. */}
              {cardLine(line.row!)
                .split(" · ")
                .map((part, index) => (
                  <React.Fragment key={part}>
                    {index > 0 && " · "}
                    <span className="whitespace-nowrap">{part}</span>
                  </React.Fragment>
                ))}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
};

/** KOSPI/KOSDAQ indexed performance (1Y, base 100) + latest breadth stat tiles. */
const IndexBreadthStrip: React.FC<IndexBreadthStripProps> = ({
  market,
  onMarketChange,
}) => {
  const {
    data: indexData,
    isLoading: indexLoading,
    error: indexError,
    refetch: refetchIndex,
  } = useFetchInsightIndexQuery({ days: 365 });
  const {
    data: breadthData,
    isLoading: breadthLoading,
    error: breadthError,
    refetch: refetchBreadth,
  } = useFetchInsightBreadthQuery({ days: 30, market });

  // Pivot index rows to {date, KOSPI, KOSDAQ}, each normalized to 100 at range start.
  const chartData = useMemo(() => {
    const rows = indexData?.rows ?? [];
    if (rows.length === 0) return [];
    const base: Partial<Record<InsightMarket, number>> = {};
    const byDate = new Map<string, { KOSPI?: number; KOSDAQ?: number }>();
    const sorted = [...rows].sort((a, b) => a.date.localeCompare(b.date));
    for (const r of sorted) {
      if (base[r.index] === undefined && r.close) base[r.index] = r.close;
      const b = base[r.index];
      if (!b) continue;
      const g = byDate.get(r.date) ?? {};
      g[r.index] = (r.close / b) * 100;
      byDate.set(r.date, g);
    }
    return Array.from(byDate.entries())
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([date, g]) => ({
        date,
        KOSPI: g.KOSPI ?? null,
        KOSDAQ: g.KOSDAQ ?? null,
      }));
  }, [indexData]);

  const latest = breadthData?.rows?.length
    ? breadthData.rows[breadthData.rows.length - 1]
    : null;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <Card
        headingLevel={2}
        title="KOSPI와 KOSDAQ 흐름"
        action={
          <span className="text-meta text-ink-muted">1년 · 시작값 100</span>
        }
      >
        {indexError ? (
          <ErrorState message="지수 흐름을 불러오지 못했습니다" onRetry={refetchIndex} />
        ) : indexLoading || !indexData ? (
          <LoadingState label="지수 흐름을 불러오는 중..." />
        ) : chartData.length === 0 ? (
          <EmptyState title="지수 데이터가 없습니다" />
        ) : (
          <TimeSeriesChart
            data={chartData}
            series={[
              { key: "KOSPI", color: "var(--chart-1)" },
              { key: "KOSDAQ", color: "var(--chart-2)" },
            ]}
            height={280}
            yFormatter={(v) => v.toFixed(0)}
            showBrush={false}
          />
        )}
        <LongRunLines />
      </Card>

      <Card
        headingLevel={2}
        title="시장 참여 폭"
        action={
          <div className="flex items-center gap-3">
            {breadthData?.as_of && (
              <span className="text-meta text-ink-muted num">
                기준 {breadthData.as_of}
              </span>
            )}
            <Segmented
              options={MARKET_OPTIONS}
              value={market}
              onChange={onMarketChange}
            />
          </div>
        }
      >
        {breadthError ? (
          <ErrorState
            message="시장폭 데이터를 불러오지 못했습니다"
            onRetry={refetchBreadth}
          />
        ) : breadthLoading || !breadthData ? (
          <LoadingState label="시장 참여 폭을 계산하는 중..." />
        ) : !latest ? (
          <EmptyState title="시장폭 데이터가 없습니다" />
        ) : (
          <div className="grid grid-cols-2 gap-4">
            <StatTile
              label="상승 / 하락"
              helpKey="breadth.ad"
              value={
                <>
                  <span className="text-gains">
                    {latest.advances.toLocaleString()}
                  </span>
                  <span className="text-ink-muted"> / </span>
                  <span className="text-losses">
                    {latest.declines.toLocaleString()}
                  </span>
                </>
              }
              sub={`보합 ${latest.unchanged.toLocaleString()}`}
            />
            <StatTile
              label="52주 신고가 / 신저가"
              helpKey="breadth.high_low"
              value={
                <>
                  <span className="text-gains">{latest.new_high_52w}</span>
                  <span className="text-ink-muted"> / </span>
                  <span className="text-losses">{latest.new_low_52w}</span>
                </>
              }
            />
            <StatTile
              label="상한가"
              helpKey="breadth.limit"
              value={latest.limit_up}
              sub={`하한가 ${latest.limit_down}`}
            />
            <StatTile
              label="20일선 상회 비율"
              helpKey="breadth.ma20"
              value={`${latest.pct_above_ma20.toFixed(1)}%`}
            />
          </div>
        )}
      </Card>
    </div>
  );
};

export default IndexBreadthStrip;
