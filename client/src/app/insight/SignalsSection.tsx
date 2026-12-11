"use client";

import React, { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  InsightInvestor,
  InsightSignalRow,
  InsightSignalType,
  SignalStudyRow,
  SignalStudyType,
  useFetchInsightSignalsQuery,
  useFetchInsightSignalStudyQuery,
  useFetchMetaDataQuery,
} from "@/state/api";
import Card from "@/components/ui/Card";
import InfoTip from "@/components/ui/InfoTip";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import { fmtNumber, fmtPct as fmtLevelPct, fmtSignedPp, krwUnitFor } from "@/components/info/format";
import {
  fmtEok,
  fmtJo,
  fmtPct,
  MarketBadge,
  Segmented,
  signClass,
} from "./format";

const MAX_ROWS = 30;

const TYPE_OPTIONS: { id: InsightSignalType; label: string }[] = [
  { id: "streak", label: "연속" },
  { id: "intensity", label: "강도" },
  { id: "divergence", label: "괴리" },
];

const INVESTOR_OPTIONS: { id: InsightInvestor; label: string }[] = [
  { id: "frgn", label: "외국인" },
  { id: "inst", label: "기관" },
];

const HELP_KEYS: Record<InsightSignalType, string> = {
  streak: "signal.streak",
  intensity: "signal.intensity",
  divergence: "signal.divergence",
};

const CAPTIONS: Record<InsightSignalType, string> = {
  streak: "동일 투자자가 여러 거래일 연속으로 순매수/순매도 중인 종목",
  intensity: "최근 20일 순매수 금액을 시가총액으로 나눈 수급 강도 상위 종목",
  divergence:
    "매집형: 주가는 내렸지만 수급이 유입 · 이탈형: 주가는 올랐지만 수급이 이탈",
};

/** Signal-tab → event-study signal_type. */
const STUDY_TYPE: Record<InsightSignalType, SignalStudyType> = {
  streak: "frgn_streak10",
  intensity: "high_intensity",
  divergence: "bull_divergence",
};

const STUDY_HORIZONS: (5 | 20 | 60)[] = [5, 20, 60];

/**
 * Honest historical track record: forward excess return vs the equal-weight
 * cross-sectional mean at 5/20/60d. The absolute medians are negative even for
 * the unconditional baseline (the benchmark is a mean, returns are right-skewed),
 * so the only readable number is the delta vs baseline — that's what's emphasized.
 */
const TrackRecordStrip: React.FC<{
  rows: SignalStudyRow[];
  baseline: SignalStudyRow[];
}> = ({ rows, baseline }) => {
  const byHorizon = new Map(rows.map((r) => [r.horizon, r]));
  const baseByHorizon = new Map(baseline.map((r) => [r.horizon, r]));
  const h20 = byHorizon.get(20);
  const b20 = baseByHorizon.get(20);
  // baseline 행이 없는 구 parquet에서는 경고를 띄우지 않는다 — 비교 근거가 없다.
  const showWarning =
    h20 !== undefined &&
    b20 !== undefined &&
    h20.median_excess < b20.median_excess;
  // 경고 트리거(median_excess)와 배지에 보여줄 근거를 일치시킨다 — hit_rate만
  // 보여주면 median은 기준선보다 낮은데 hit_rate는 높은 경우 경고 문구가
  // 스스로 모순될 수 있다.
  const delta20 =
    h20 !== undefined && b20 !== undefined
      ? h20.median_excess - b20.median_excess
      : null;

  return (
    <div className="rounded-xl border border-edge bg-raised p-3 flex flex-col gap-2.5">
      <div className="flex items-center gap-1.5">
        <span className="text-meta font-semibold text-ink-secondary">
          과거 성과 ·{" "}
          {b20 ? "동일가중 평균 대비" : "이전 비교 기준 · 집계 갱신 대기"}{" "}
          (2016~)
        </span>
        <InfoTip helpKey="signal.study" />
      </div>
      <div className="grid grid-cols-3 gap-2">
        {STUDY_HORIZONS.map((h) => {
          const r = byHorizon.get(h);
          const b = baseByHorizon.get(h);
          const delta =
            r !== undefined && b !== undefined
              ? r.median_excess - b.median_excess
              : null;
          return (
            <div
              key={h}
              className="rounded-lg border border-edge bg-surface px-3 py-2"
            >
              <p className="text-meta text-ink-muted">{h}일 뒤 초과수익</p>
              {r ? (
                <>
                  {delta !== null && (
                    <p className="mt-0.5">
                      <span className="text-meta text-ink-muted">
                        기준선 대비{" "}
                      </span>
                      <span className={`${signClass(delta)} font-semibold num`}>
                        {fmtSignedPp(delta, 2)}
                      </span>
                    </p>
                  )}
                  <p className="text-meta text-ink-muted num mt-0.5">
                    중앙값 {fmtPct(r.median_excess)} · 히트율{" "}
                    {fmtLevelPct(r.hit_rate, 0)}
                  </p>
                  <p className="text-meta text-ink-muted num mt-0.5">
                    표본 {fmtNumber(r.n_events)}건
                  </p>
                </>
              ) : (
                <p className="mt-0.5 num text-ink-muted">—</p>
              )}
            </div>
          );
        })}
      </div>
      {showWarning && h20 && b20 && delta20 !== null && (
        <p className="text-meta text-status-warn">
          ⚠ 이 신호는 아무 종목이나 골랐을 때보다 20일 성과가 낮았습니다 —
          중앙값 기준선 대비 {fmtSignedPp(delta20, 2)}, 승률{" "}
          {fmtLevelPct(h20.hit_rate, 1)}(기준선 {fmtLevelPct(b20.hit_rate, 1)}).
        </p>
      )}
    </div>
  );
};

const NameCell: React.FC<{ row: InsightSignalRow }> = ({ row }) => (
  <td className="table-cell">
    <span className="font-medium text-ink">{row.name}</span>
    <span className="ml-1.5 text-meta text-ink-muted num">{row.ticker}</span>
  </td>
);

/** Flow signal tables: consecutive-day streaks, 20d intensity, price/flow divergence. */
const SignalsSection: React.FC = () => {
  const router = useRouter();
  const [type, setType] = useState<InsightSignalType>("streak");
  const [investor, setInvestor] = useState<InsightInvestor>("frgn");

  const { data, isLoading, error, refetch } = useFetchInsightSignalsQuery({
    type,
    investor,
  });

  const rows = (
    type === "divergence"
      ? (data?.rows ?? []).filter((r) => r.divergence !== null)
      : (data?.rows ?? [])
  ).slice(0, MAX_ROWS);
  const mktcapUnit = krwUnitFor(rows.map((row) => row.mktcap));

  // Event-study track record for the active signal tab (one fetch, all types).
  const { data: studyData } = useFetchInsightSignalStudyQuery();
  const studyRows = useMemo(
    () =>
      (studyData?.rows ?? []).filter(
        (r) => r.signal_type === STUDY_TYPE[type]
      ),
    [studyData, type]
  );
  // 비교 기준 — 조건 없는 유동성 전 종목-일. 구 parquet에는 없을 수 있다.
  const baselineRows = useMemo(
    () => (studyData?.rows ?? []).filter((r) => r.signal_type === "baseline"),
    [studyData]
  );

  // Signal rows only carry tickers; resolve meta_id via the cached meta list.
  const { data: metaData } = useFetchMetaDataQuery({});
  const tickerToMetaId = useMemo(() => {
    const map = new Map<string, number>();
    const metaRows =
      (metaData as { ticker: string; meta_id: number }[] | undefined) ?? [];
    for (const row of metaRows) map.set(row.ticker, row.meta_id);
    return map;
  }, [metaData]);

  const goToStock = (row: InsightSignalRow) => {
    const metaId = tickerToMetaId.get(row.ticker);
    if (metaId !== undefined) {
      router.push(`/stock/${metaId}`);
    } else {
      router.push(`/stocksearch?q=${encodeURIComponent(row.name)}`);
    }
  };

  return (
    <Card
      title="수급 신호"
      action={
        <div className="flex flex-wrap items-center gap-3">
          {data?.as_of && (
            <span className="text-meta text-ink-muted num">
              기준 {data.as_of}
            </span>
          )}
          <Segmented
            options={INVESTOR_OPTIONS}
            value={investor}
            onChange={setInvestor}
          />
          <Segmented options={TYPE_OPTIONS} value={type} onChange={setType} />
        </div>
      }
    >
      {error ? (
        <ErrorState message="수급 신호를 불러오지 못했습니다" onRetry={refetch} />
      ) : isLoading || !data ? (
        <LoadingState label="수급 신호를 불러오는 중..." />
      ) : rows.length === 0 ? (
        <EmptyState
          title="조건에 맞는 신호가 없습니다"
          hint="조건을 충족하는 종목이 없습니다"
        />
      ) : (
        <div className="flex flex-col gap-3">
          {investor === "frgn" && studyRows.length > 0 && (
            <TrackRecordStrip rows={studyRows} baseline={baselineRows} />
          )}
          {investor === "frgn" && studyData?.execution_rule && (
            <p className="rounded-lg bg-raised px-3 py-2 text-meta text-ink-secondary">
              <span className="font-semibold text-ink">체결 방식</span> · 신호일 종가 확정 후 다음 거래일 시가에 진입하고, 표시된 거래일 뒤 시가에 청산한 가격수익률입니다.
              {studyData.calculation_version && <span className="ml-2 text-ink-muted num">{studyData.calculation_version}</span>}
            </p>
          )}
          <p className="text-meta text-ink-muted flex items-center gap-1.5">
            <span>{CAPTIONS[type]}</span>
            <InfoTip helpKey={HELP_KEYS[type]} />
          </p>
          <div className="overflow-x-auto">
            {type === "streak" && (
              <table className="w-full text-sm">
                <thead>
                  <tr className="table-header">
                    <th className="py-2.5 px-3 text-left rounded-l-lg">종목</th>
                    <th className="py-2.5 px-3 text-left">시장</th>
                    <th className="py-2.5 px-3 text-right">연속</th>
                    <th className="py-2.5 px-3 text-right">20일 순매수</th>
                    <th className="py-2.5 px-3 text-right rounded-r-lg">등락</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr
                      key={row.ticker}
                      className="table-row cursor-pointer"
                      onClick={() => goToStock(row)}
                    >
                      <NameCell row={row} />
                      <td className="table-cell">
                        <MarketBadge market={row.market} />
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.streak)}>
                          {row.streak > 0
                            ? `${row.streak}일 연속 순매수`
                            : `${Math.abs(row.streak)}일 연속 순매도`}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.net_20d)}>
                          {fmtEok(row.net_20d)}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.chg_pct)}>
                          {fmtPct(row.chg_pct)}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {type === "intensity" && (
              <table className="w-full text-sm">
                <thead>
                  <tr className="table-header">
                    <th className="py-2.5 px-3 text-left rounded-l-lg">종목</th>
                    <th className="py-2.5 px-3 text-left">시장</th>
                    <th className="py-2.5 px-3 text-right">20일 강도</th>
                    <th className="py-2.5 px-3 text-right">20일 순매수</th>
                    <th className="py-2.5 px-3 text-right">시가총액</th>
                    <th className="py-2.5 px-3 text-right rounded-r-lg">등락</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr
                      key={row.ticker}
                      className="table-row cursor-pointer"
                      onClick={() => goToStock(row)}
                    >
                      <NameCell row={row} />
                      <td className="table-cell">
                        <MarketBadge market={row.market} />
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.intensity_20d)}>
                          {fmtPct(row.intensity_20d)}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.net_20d)}>
                          {fmtEok(row.net_20d)}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className="num text-ink-secondary">
                          {fmtJo(row.mktcap, mktcapUnit)}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.chg_pct)}>
                          {fmtPct(row.chg_pct)}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {type === "divergence" && (
              <table className="w-full text-sm">
                <thead>
                  <tr className="table-header">
                    <th className="py-2.5 px-3 text-left rounded-l-lg">종목</th>
                    <th className="py-2.5 px-3 text-left">시장</th>
                    <th className="py-2.5 px-3 text-left">신호</th>
                    <th className="py-2.5 px-3 text-right">20일 수익률</th>
                    <th className="py-2.5 px-3 text-right">20일 강도</th>
                    <th className="py-2.5 px-3 text-right rounded-r-lg">
                      20일 순매수
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr
                      key={row.ticker}
                      className="table-row cursor-pointer"
                      onClick={() => goToStock(row)}
                    >
                      <NameCell row={row} />
                      <td className="table-cell">
                        <MarketBadge market={row.market} />
                      </td>
                      <td className="table-cell">
                        {row.divergence === "bull" ? (
                          <span className="badge-neutral">매집형</span>
                        ) : (
                          <span className="badge-neutral">이탈형</span>
                        )}
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.ret_20d)}>
                          {fmtPct(row.ret_20d)}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.intensity_20d)}>
                          {fmtPct(row.intensity_20d)}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.net_20d)}>
                          {fmtEok(row.net_20d)}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}
    </Card>
  );
};

export default SignalsSection;
