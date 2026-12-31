import React, { useMemo } from "react";
import TimeSeriesChart from "@/components/charts/TimeSeriesChart";
import EmptyState from "@/components/ui/EmptyState";
import { fmtNumber } from "@/components/info/format";
import { benchmarkName } from "@/lib/backtestCheck.mjs";
import { NavPoint } from "@/state/api";

interface StrategyChartProps {
  strategyName: string;
  nav: NavPoint[] | null;
  benchmark: { name: string; nav: NavPoint[] } | null;
}

/** 전략 NAV + 벤치마크 NAV를 date 기준으로 병합해 라인차트로 그린다. */
const StrategyChart: React.FC<StrategyChartProps> = ({
  strategyName,
  nav,
  benchmark,
}) => {
  const { chartData, series } = useMemo(() => {
    if (!nav || nav.length === 0) {
      return { chartData: [], series: [] };
    }

    const merged = new Map<
      string,
      { date: string; strategy: number | null; benchmark: number | null }
    >();
    for (const point of nav) {
      merged.set(point.date, {
        date: point.date,
        strategy: point.value,
        benchmark: null,
      });
    }
    for (const point of benchmark?.nav ?? []) {
      const row = merged.get(point.date);
      if (row) {
        row.benchmark = point.value;
      } else {
        merged.set(point.date, {
          date: point.date,
          strategy: null,
          benchmark: point.value,
        });
      }
    }

    const chartData = Array.from(merged.values()).sort((a, b) =>
      a.date.localeCompare(b.date)
    );

    const series = [
      { key: "strategy", name: strategyName, color: "var(--chart-1)" },
      ...(benchmark && benchmark.nav.length > 0
        ? [
            {
              key: "benchmark",
              name: benchmarkName(benchmark.name),
              color: "var(--text-muted)",
            },
          ]
        : []),
    ];

    return { chartData, series };
  }, [nav, benchmark, strategyName]);

  if (chartData.length === 0) {
    return (
      <EmptyState
        title="누적 성과 데이터가 없습니다"
        hint="백테스트를 실행하면 전략과 비교 기준의 누적 가치가 표시됩니다"
      />
    );
  }

  return (
    <TimeSeriesChart
      data={chartData}
      series={series}
      height={400}
      yFormatter={(v) => fmtNumber(v, 0)}
    />
  );
};

export default StrategyChart;
