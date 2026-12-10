import React from "react";
import StatTile from "@/components/ui/StatTile";
import WeightBar from "@/components/charts/WeightBar";

interface InfoData {
  port_name: string;
  ann_ret: number;
  ann_vol: number;
  mdd: number;
}

interface RebalData {
  rebal_date: string;
  port_id: number;
  ticker: string;
  name: string;
  weight: number;
}

interface BmData {
  strategy: string;
  ann_returns: number;
}

const MetricSummary = ({
  strategyInfo,
  rebalWeight,
  bmMetrics,
  bmName,
  bmRecorded = true,
}: {
  strategyInfo: InfoData;
  rebalWeight: RebalData[];
  bmMetrics: string;
  /** 비교할 벤치마크 이름. null이면 비교하지 않는다. */
  bmName: string | null;
  /** false면 저장 당시 기록이 없어 기본값과 비교한다 — 타일 아래에 출처를 적는다. */
  bmRecorded?: boolean;
}) => {
  const bmData: BmData[] = bmMetrics ? JSON.parse(bmMetrics) : [];
  // 서버는 기록된 벤치마크 한 행만 준다 — 이름("BM(SPY)")으로 고르지 않는다.
  const benchmarkData = bmName ? bmData[0] : undefined;
  const excessReturn =
    typeof benchmarkData?.ann_returns === "number"
      ? parseFloat((strategyInfo.ann_ret - benchmarkData.ann_returns).toFixed(2))
      : null;

  const lastDate =
    rebalWeight && rebalWeight.length > 0
      ? rebalWeight.reduce(
          (latest, item) =>
            item.rebal_date > latest ? item.rebal_date : latest,
          rebalWeight[0].rebal_date
        )
      : null;
  const recentRebalData = lastDate
    ? rebalWeight?.filter((item) => item.rebal_date === lastDate)
    : [];

  // Sort by weight descending for better visualization
  const sortedRebalData = [...recentRebalData].sort(
    (a, b) => b.weight - a.weight
  );

  return (
    <div className="card">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h2 className="text-xl font-semibold text-ink">
            {strategyInfo.port_name}
          </h2>
          <p className="text-sm text-ink-muted">Performance Summary</p>
        </div>
      </div>

      {/* Key Metrics Strip */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
        <StatTile
          label="Annual Return"
          value={`${strategyInfo.ann_ret >= 0 ? "+" : ""}${strategyInfo.ann_ret}%`}
          deltaType={strategyInfo.ann_ret >= 0 ? "gain" : "loss"}
        />
        <StatTile
          label="vs Benchmark"
          value={
            !bmName
              ? "벤치마크 없음"
              : excessReturn === null
                ? "—"
                : `${excessReturn >= 0 ? "+" : ""}${excessReturn}%`
          }
          deltaType={
            excessReturn === null ? "neutral" : excessReturn >= 0 ? "gain" : "loss"
          }
          sub={
            bmName && !bmRecorded
              ? `기본값 ${bmName} · 저장 당시 기록 없음`
              : undefined
          }
        />
        <StatTile label="Volatility" value={`${strategyInfo.ann_vol}%`} />
        <StatTile
          label="Max Drawdown"
          value={`${strategyInfo.mdd}%`}
          deltaType="loss"
        />
      </div>

      {/* 백테스트 최종 배분 - Horizontal Bars */}
      <div>
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-sm font-semibold text-ink-secondary">
            백테스트 최종 배분
          </h3>
          {lastDate && (
            <span className="text-xs text-ink-muted">
              as of {lastDate} — 백테스트 종료 시점의 목표 배분입니다
            </span>
          )}
        </div>

        <WeightBar
          items={sortedRebalData.map((item) => ({
            label: item.ticker,
            value: item.weight,
            sub: item.name,
          }))}
        />

        {/* Total check */}
        {sortedRebalData.length > 0 && (
          <div className="mt-4 pt-3 border-t border-edge flex items-center justify-between">
            <span className="text-xs text-ink-muted">Total Allocation</span>
            <span className="num text-sm font-semibold text-ink-secondary">
              {(
                sortedRebalData.reduce((sum, item) => sum + item.weight, 0) * 100
              ).toFixed(1)}
              %
            </span>
          </div>
        )}
      </div>
    </div>
  );
};

export default MetricSummary;
