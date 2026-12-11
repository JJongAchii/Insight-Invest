import React from "react";
import InfoTip from "@/components/ui/InfoTip";
import EmptyState from "@/components/ui/EmptyState";
import StatusIcon from "@/components/info/StatusIcon";
import { fmtNumber, fmtPct, fmtSigned, fmtSignedPp } from "@/components/info/format";
import { MetricSet, StrategyLiveResponse } from "@/state/api";

interface MetricRowDef {
  key: keyof MetricSet;
  label: string;
  format: "pct" | "num";
  /** Direction in which a larger value is better (MDD is negative → larger = shallower = better). */
  higherIsBetter: boolean;
}

const ROWS: MetricRowDef[] = [
  { key: "ann_ret", label: "연환산 수익률", format: "pct", higherIsBetter: true },
  { key: "ann_vol", label: "변동성", format: "pct", higherIsBetter: false },
  { key: "sharpe", label: "샤프 비율", format: "num", higherIsBetter: true },
  { key: "sortino", label: "소르티노 비율", format: "num", higherIsBetter: true },
  { key: "mdd", label: "최대 낙폭(MDD)", format: "pct", higherIsBetter: true },
];

// Levels: no plus, the true minus (design layer 2 §2).
const formatValue = (value: unknown, format: "pct" | "num"): string => {
  if (typeof value !== "number" || Number.isNaN(value)) return "—";
  return format === "pct" ? fmtPct(value, 2) : fmtNumber(value, 2);
};

// The gap between two percentages is in points.
const formatDelta = (value: number, format: "pct" | "num"): string =>
  format === "pct" ? fmtSignedPp(value, 2) : fmtSigned(value, 2);

/** 벤치마크 metrics(JSON 문자열, 서버 키명이 MetricSet과 다름)를 행 키로 매핑.
 *  벤치마크는 백테스트 구간 기준이다 — 라이브 구간 BM은 서버 확장 후속(스펙 §8 ④). */
const parseBmMetrics = (
  raw?: string
): { name: string; values: Partial<Record<keyof MetricSet, number>> } | null => {
  if (!raw) return null;
  try {
    const first = (JSON.parse(raw) as Record<string, unknown>[])[0];
    if (!first) return null;
    const num = (v: unknown) => (typeof v === "number" ? v : undefined);
    return {
      name: typeof first.strategy === "string" ? first.strategy : "비교 기준",
      values: {
        // 서버 경로별 키가 다르다: 실시간 계산(ann_volatilities…) vs 저장본(ann_vol…)
        ann_ret: num(first.ann_returns),
        ann_vol: num(first.ann_volatilities) ?? num(first.ann_vol),
        sharpe: num(first.sharpe_ratios) ?? num(first.sharpe),
        sortino: num(first.sortino_ratios),
        mdd: num(first.max_drawdowns) ?? num(first.mdd),
      },
    };
  } catch {
    return null;
  }
};

/** 저장일 이후 실전(Live) 지표 vs 백테스트·벤치마크 지표 비교 테이블. */
const LiveMetricsTable = ({
  live,
  bmMetrics,
}: {
  live?: StrategyLiveResponse;
  bmMetrics?: string;
}) => {
  const nav = live?.nav ?? [];
  const bm = parseBmMetrics(bmMetrics);
  const bmLive = live?.bm_live?.metrics ?? null;
  const bmLiveName = live?.bm_live
    ? `${live.bm_live.name}${live.bm_live.recorded === false ? " · 기본값" : ""}`
    : undefined;

  return (
    <div className="card">
      <div className="flex items-center justify-between mb-4">
        <h4 className="text-section font-semibold text-ink">
          <span className="inline-flex items-center gap-1.5">
            지표 비교 — 백테스트와 저장 후 실전
            <InfoTip helpKey="bt.live" />
          </span>
        </h4>
        {nav.length > 0 && (
          <span className="text-meta text-ink-muted">
            저장 후 {nav.length}일{live?.as_of ? ` · ${live.as_of} 기준` : ""}
          </span>
        )}
      </div>

      {nav.length === 0 ? (
        <EmptyState
          title="실전 추적 준비 중"
          hint="다음 데일리 파이프라인 실행 후 표시됩니다"
        />
      ) : (
        <div
          className="overflow-x-auto"
          role="region"
          aria-label="백테스트와 저장 후 지표 비교표"
          tabIndex={0}
        >
          <table className="w-full text-sm">
            <thead>
              <tr className="table-header">
                <th className="py-2.5 px-4 text-left rounded-l-lg">지표</th>
                <th className="py-2.5 px-4 text-right">백테스트</th>
                {bm && (
                  <th className="py-2.5 px-4 text-right">{bm.name} (백테스트 구간)</th>
                )}
                <th className="py-2.5 px-4 text-right">저장 후 실전</th>
                {bmLive && (
                  <th className="py-2.5 px-4 text-right">
                    {bmLiveName ?? "비교 기준"} (저장 후)
                  </th>
                )}
                <th className="py-2.5 px-4 text-right rounded-r-lg">차이</th>
              </tr>
            </thead>
            <tbody>
              {ROWS.map((row) => {
                const bt = live?.metrics_backtest?.[row.key];
                const lv = live?.metrics_live?.[row.key];
                const hasDelta =
                  typeof bt === "number" &&
                  typeof lv === "number" &&
                  !Number.isNaN(bt) &&
                  !Number.isNaN(lv);
                const delta = hasDelta ? lv - bt : null;
                // Live worse than backtest is a judgement, not a sign: the bad status with ✕ and words (better stays
                // quiet in ink). The sign of the delta alone would read a rise in volatility as good.
                const worse =
                  delta !== null &&
                  (row.higherIsBetter ? delta < 0 : delta > 0);
                const deltaClass =
                  delta === null || delta === 0
                    ? "num text-ink-muted"
                    : worse
                      ? "num inline-flex items-center gap-1 text-status-bad"
                      : "num text-ink";
                return (
                  <tr key={row.key} className="table-row">
                    <td className="table-cell font-medium">{row.label}</td>
                    <td className="table-cell text-right">
                      <span className="num text-ink-secondary">
                        {formatValue(bt, row.format)}
                      </span>
                    </td>
                    {bm && (
                      <td className="table-cell text-right">
                        <span className="num text-ink-muted">
                          {formatValue(bm.values[row.key], row.format)}
                        </span>
                      </td>
                    )}
                    <td className="table-cell text-right">
                      <span className="num text-ink">
                        {formatValue(lv, row.format)}
                      </span>
                    </td>
                    {bmLive && (
                      <td className="table-cell text-right">
                        <span className="num text-ink-muted">
                          {formatValue(bmLive[row.key], row.format)}
                        </span>
                      </td>
                    )}
                    <td className="table-cell text-right">
                      <span className={deltaClass}>
                        {worse && <StatusIcon level="bad" size={11} />}
                        {delta === null
                          ? "—"
                          : formatDelta(delta, row.format)}
                        {worse && <span className="sr-only"> 백테스트보다 나쁨</span>}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="mt-2 text-meta text-ink-muted">
            <StatusIcon level="bad" size={11} inline />는 저장 후 값이 백테스트보다 나쁜 지표입니다.
          </p>
        </div>
      )}
    </div>
  );
};

export default LiveMetricsTable;
