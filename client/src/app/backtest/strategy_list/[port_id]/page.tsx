"use client";

import {
  useFetchBmByIdQuery,
  useFetchStNavByIdQuery,
  useFetchStRebalByIdQuery,
  useFetchStrategyAnalyticsQuery,
  useFetchStrategyByIdQuery,
  useFetchStrategyLiveByIdQuery,
  useSetStrategyStatusMutation,
  NavPoint as LiveNavPoint,
} from "@/state/api";
import React, { use, useMemo } from "react";
import MetricSummary from "./MetricSummary";
import LineChart from "./LineChart";
import LiveMetricsTable from "./LiveMetricsTable";
import NextRebalCard from "./NextRebalCard";
import LiveHeadline from "./LiveHeadline";
import HoldingsNowCard from "./HoldingsNowCard";
import ExpectationCard from "./ExpectationCard";
import PremiseCard from "./analysis/PremiseCard";
import RollingCard from "./analysis/RollingCard";
import DrawdownCard from "./analysis/DrawdownCard";
import PhaseCrisisCard from "./analysis/PhaseCrisisCard";
import MonthlyStatsCard from "./analysis/MonthlyStatsCard";
import TradingRealityCard from "./analysis/TradingRealityCard";
import YearlyTable from "../../YearlyTable";
import Link from "next/link";
import { Activity, ArrowLeft, CircleCheck, Radio, ShieldAlert } from "lucide-react";
import PageHeader from "@/components/ui/PageHeader";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import StatusIcon from "@/components/info/StatusIcon";
import CaseSection from "@/components/ui/CaseSection";
import PeriodBarChart from "@/components/charts/PeriodBarChart";
import { calculatePeriodReturns, NavPoint } from "@/components/charts/returns";
import { benchmarkName, yearlySummary } from "@/lib/backtestCheck.mjs";

interface StrategyDetailProps {
  params: Promise<{ port_id: string }>;
}

interface ReturnBarRow {
  [series: string]: string | number | null;
  label: string;
  strategy: number | null;
  benchmark: number | null;
  /** null when no live series was supplied, or the period has no live data yet. */
  live: number | null;
}

/** strategy/benchmark 기간 수익률에 저장 후 라이브 구간(liveNav)의 같은 기간 수익률을
 *  "실전(저장 후)" 시리즈로 병기한다. 라이브 전용 신규 기간(백테스트 구간 밖)도 행으로 추가된다. */
const buildReturnData = (
  strategyNav: NavPoint[],
  bmNav: NavPoint[],
  period: "month" | "year",
  liveNav?: LiveNavPoint[]
): ReturnBarRow[] => {
  // The first period counts from the opening value; without it the year the strategy began goes missing.
  const strategyReturns = calculatePeriodReturns(strategyNav, period, strategyNav[0]?.value);
  const bmReturns = calculatePeriodReturns(bmNav, period, bmNav[0]?.value);
  const bmByPeriod = new Map(bmReturns.map((r) => [r.period, r.return]));

  const hasLive = !!liveNav && liveNav.length > 0;
  // liveNav[0] is the saved_at anchor (~1000 base) — pass it as initialRef so the
  // first (partial) period since save also gets a bar, not just subsequent ones.
  const liveReturns = hasLive
    ? calculatePeriodReturns(
        liveNav!.map((p) => ({ trade_date: p.date, value: p.value })),
        period,
        liveNav![0].value
      )
    : [];
  const liveByPeriod = new Map(liveReturns.map((r) => [r.period, r.return]));

  const rows: ReturnBarRow[] = strategyReturns.map((r) => ({
    label: r.period,
    strategy: r.return,
    benchmark: bmByPeriod.get(r.period) ?? null,
    live: hasLive ? liveByPeriod.get(r.period) ?? null : null,
  }));

  if (hasLive) {
    const covered = new Set(strategyReturns.map((r) => r.period));
    for (const r of liveReturns) {
      if (covered.has(r.period)) continue;
      rows.push({
        label: r.period,
        strategy: null,
        benchmark: bmByPeriod.get(r.period) ?? null,
        live: r.return,
      });
    }
    rows.sort((a, b) => a.label.localeCompare(b.label));
  }

  return rows;
};

/** 보고서 한 부분의 요청이 실패했을 때 그 자리에 두는 오류 카드. */
const PartError = ({ message, onRetry }: { message: string; onRetry: () => void }) => (
  <div className="card">
    <ErrorState message={message} onRetry={onRetry} />
  </div>
);

/** 본문은 그대로 두고 일부 계열·열이 빠졌음을 알리는 한 줄 안내. */
const PartNotice = ({ message, onRetry }: { message: string; onRetry: () => void }) => (
  <div
    role="alert"
    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-edge bg-raised px-3 py-2 text-meta"
  >
    <span className="text-status-warn"><StatusIcon level="warn" size={12} inline />{message}</span>
    <button type="button" className="btn-secondary" onClick={onRetry}>
      다시 시도
    </button>
  </div>
);

const StrategyDetail = ({ params }: StrategyDetailProps) => {
  const { port_id: portIdParam } = use(params);
  const port_id = Number(portIdParam);
  const {
    data: strategyInfo,
    error: infoError,
    refetch: refetchInfo,
  } = useFetchStrategyByIdQuery(port_id);
  const {
    data: strategyNav,
    error: navError,
    refetch: refetchNav,
  } = useFetchStNavByIdQuery(port_id);
  const {
    data: strategyRebal,
    error: rebalError,
    refetch: refetchRebal,
  } = useFetchStRebalByIdQuery(port_id);
  const {
    data: bmDetails,
    error: bmError,
    refetch: refetchBm,
  } = useFetchBmByIdQuery(port_id);
  const {
    data: liveData,
    error: liveError,
    refetch: refetchLive,
  } = useFetchStrategyLiveByIdQuery(port_id);
  const {
    data: analytics,
    isLoading: analyticsLoading,
    isError: analyticsIsError,
    refetch: refetchAnalytics,
  } = useFetchStrategyAnalyticsQuery(port_id);
  const [setStatus, { isLoading: toggling, isError: statusError }] =
    useSetStrategyStatusMutation();

  const bmNavData: NavPoint[] = useMemo(
    () => (bmDetails?.nav ? JSON.parse(bmDetails.nav) : []),
    [bmDetails]
  );

  // 비교할 벤치마크 이름 — 저장 당시 기록한 것, 기록이 없으면 서버가 기본값 SPY를 준다(recorded=false).
  // null이면 비교하지 않는다. name 필드가 없는 이전 서버 응답은 bm nav 행의 bm_name("BM(SPY)")에서 읽는다.
  const bmName = useMemo((): string | null => {
    if (bmDetails && bmDetails.name !== undefined) return bmDetails.name;
    const raw = (bmNavData[0] as { bm_name?: string } | undefined)?.bm_name;
    if (!raw) return null;
    const m = raw.match(/^BM\((.+)\)$/);
    return m ? m[1] : raw;
  }, [bmDetails, bmNavData]);
  // 기록이 없어 기본값과 비교하는 전략은 범례·지표에 '기본값'을 붙여 출처를 밝힌다.
  const bmRecorded = bmDetails?.recorded !== false;
  // 차트 범례가 "Benchmark (SPY)"처럼 무엇과 비교 중인지 보이게 한다.
  const bmLabel = bmName
    ? `Benchmark (${bmName}${bmRecorded ? "" : " · 기본값"})`
    : undefined;

  const monthlyData = useMemo(
    () => buildReturnData(strategyNav ?? [], bmNavData, "month", liveData?.nav),
    [strategyNav, bmNavData, liveData?.nav]
  );
  const yearlyData = useMemo(
    () => buildReturnData(strategyNav ?? [], bmNavData, "year", liveData?.nav),
    [strategyNav, bmNavData, liveData?.nav]
  );

  // 제목·상태는 전략 정보가 있어야 그릴 수 있다. 나머지 요청은 따로 판정해, 일부만
  // 실패해도 보고서는 그리고 실패한 부분 자리에만 오류를 보여 준다.
  if (infoError) {
    return (
      <div className="card">
        <ErrorState message="전략 정보를 불러오지 못했습니다" onRetry={refetchInfo} />
      </div>
    );
  }
  if (!strategyInfo) {
    return (
      <div className="card">
        <LoadingState label="전략 보고서를 불러오는 중…" />
      </div>
    );
  }
  if (strategyInfo.length === 0) {
    return (
      <div className="card">
        <EmptyState
          title="전략을 찾을 수 없습니다"
          hint={
            <Link href="/backtest/strategy_list" className="text-ink underline underline-offset-4">
              결과 목록으로 돌아가기
            </Link>
          }
        />
      </div>
    );
  }

  const strategyName = strategyInfo[0].port_name;
  const strategyMethod = strategyInfo[0].strategy_name;
  const status = strategyInfo[0].status;
  const isActive = status === "active";
  const hasLiveNav = (liveData?.nav?.length ?? 0) > 0;
  const barSeries = [
    { key: "strategy", name: strategyName, color: "var(--chart-1)" },
    ...(bmNavData.length > 0
      ? [{ key: "benchmark", name: "비교 기준", color: "var(--chart-2)" }]
      : []),
    ...(hasLiveNav
      ? [{ key: "live", name: "실전(저장 후)", color: "var(--chart-3)" }]
      : []),
  ];

  // 분석 계층(6카드)은 하나의 analytics 응답을 공유한다 — 로딩·에러·부재 상태도 함께
  // 취급한다. saved 배치는 MetricSummary가 카드 사이에 끼어들어 그룹이 둘로 나뉘지만,
  // 각 그룹은 같은 판정을 그대로 재사용한다. 에러·부재 시 null을 반환하면 "백테스트
  // 분석" 구분 헤더만 빈 공간 위에 남으므로, 항상 카드(로딩/에러/부재/본문)를 반환한다.
  const analyticsEmpty = !analyticsLoading && !analyticsIsError && (!analytics || analytics.empty);
  const analyticsReady =
    !analyticsLoading && !analyticsIsError && !!analytics && !analytics.empty;
  const analyticsNotes = analytics?.notes;
  const bmNote = analyticsNotes?.["bm"];

  const renderAnalyticsGroup = (children: React.ReactNode): React.ReactNode => {
    if (analyticsLoading) {
      return (
        <div className="card">
          <LoadingState label="분석 지표를 불러오는 중..." />
        </div>
      );
    }
    // 로딩 분기와 같은 무제목 카드 — active 모드의 "백테스트 분석" h3와 제목이
    // 중복되지 않게 한다 (saved 모드에서 두 그룹이 각각 렌더될 때도 동일)
    if (analyticsIsError) {
      return (
        <div className="card">
          <ErrorState message="분석 지표를 불러오지 못했습니다" onRetry={refetchAnalytics} />
        </div>
      );
    }
    if (analyticsEmpty) {
      return (
        <div className="card">
          <p className="text-sm text-ink-muted">분석할 데이터가 없습니다</p>
        </div>
      );
    }
    if (!analyticsReady) return null;
    return children;
  };

  const premiseCard = (
    <PremiseCard premise={analytics?.premise ?? null} note={analyticsNotes?.["premise"]} />
  );
  const rollingCard = (
    <RollingCard
      rolling={analytics?.rolling ?? null}
      note={analyticsNotes?.["rolling"]}
      bmNote={bmNote}
    />
  );
  const drawdownCard = (
    <DrawdownCard drawdowns={analytics?.drawdowns ?? null} note={analyticsNotes?.["drawdowns"]} />
  );
  const phaseCrisisCard = (
    <PhaseCrisisCard
      phases={analytics?.phases ?? null}
      crisis={analytics?.crisis ?? []}
      phasesNote={analyticsNotes?.["phases"]}
      bmNote={bmNote}
    />
  );
  const yearlyBm = benchmarkName(bmName ?? "비교 기준");
  const yearlyCard = analytics?.yearly && (
    <div className="card">
      <h3 className="mb-4 text-section font-semibold text-ink">연도별 수익률</h3>
      <p className="mb-3 break-keep text-sm leading-6 text-ink">{yearlySummary(analytics.yearly, yearlyBm)}</p>
      <YearlyTable yearly={analytics.yearly} benchmark={yearlyBm} />
    </div>
  );
  const monthlyTradingRow = (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <MonthlyStatsCard
        monthly={analytics?.monthly ?? null}
        note={analyticsNotes?.["monthly"]}
        bmNote={bmNote}
      />
      <TradingRealityCard trading={analytics?.trading ?? null} note={analyticsNotes?.["trading"]} />
    </div>
  );

  const yearlyMonthlyReturns = (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div className="card">
        <h4 className="text-section font-semibold text-ink mb-4">
          연도별 수익률
        </h4>
        <PeriodBarChart
          data={yearlyData}
          series={barSeries}
          height={350}
          yFormatter={(v) => `${v.toFixed(2)}%`}
        />
      </div>
      <div className="card">
        <h4 className="text-section font-semibold text-ink mb-4">
          월별 수익률
        </h4>
        <PeriodBarChart
          data={monthlyData}
          series={barSeries}
          height={350}
          yFormatter={(v) => `${v.toFixed(2)}%`}
        />
      </div>
    </div>
  );

  const metricSummary =
    rebalError || bmError ? (
      <PartError
        message="성과 요약을 불러오지 못했습니다"
        onRetry={() => {
          if (rebalError) void refetchRebal();
          if (bmError) void refetchBm();
        }}
      />
    ) : !strategyRebal || !bmDetails ? (
      <div className="card">
        <LoadingState label="성과 요약을 불러오는 중…" />
      </div>
    ) : (
      <MetricSummary
        strategyInfo={strategyInfo[0]}
        rebalWeight={strategyRebal}
        bmMetrics={bmDetails.metrics}
        bmName={bmName}
        bmRecorded={bmRecorded}
      />
    );

  const returnPath =
    navError || bmError ? (
      <PartError
        message="수익 경로를 불러오지 못했습니다"
        onRetry={() => {
          if (navError) void refetchNav();
          if (bmError) void refetchBm();
        }}
      />
    ) : !strategyNav || !bmDetails ? (
      <div className="card">
        <LoadingState label="수익 경로를 불러오는 중…" />
      </div>
    ) : (
      <>
        {liveError && (
          <PartNotice
            message="저장 후 경로를 불러오지 못해 백테스트 구간만 표시합니다."
            onRetry={() => void refetchLive()}
          />
        )}
        <LineChart
          strategyName={strategyName}
          strategyNav={strategyNav}
          bmNav={bmDetails.nav}
          liveNav={liveData?.nav}
          savedAt={liveData?.saved_at}
          bmLiveNav={liveData?.bm_live?.nav}
          bmLabel={bmLabel}
        />
        {yearlyMonthlyReturns}
      </>
    );

  return (
    <div className="flex flex-col gap-6 pb-16">
      <PageHeader
        eyebrow="전략 검토 기록"
        title={
          <div className="flex flex-wrap items-center gap-3">
            <span>{strategyName}</span>
            {isActive && (
              <span className="badge-good">
                <CircleCheck size={12} aria-hidden />
                운영 추적 중
              </span>
            )}
          </div>
        }
        description={
          strategyMethod
            ? `${strategyMethod}의 전제, 역사적 증거, 저장 후 경로를 하나의 검토 순서로 읽습니다.`
            : "전제, 역사적 증거, 저장 후 경로를 하나의 검토 순서로 읽습니다."
        }
        meta={
          <>
            <span className="num">기록 #{port_id}</span>
            <span>·</span>
            <span>{isActive ? "추적 중" : "연구 전용"}</span>
            <span>·</span>
            <span>미검증</span>
          </>
        }
        actions={
          <div className="flex items-center gap-2">
            <Link
              href="/backtest/strategy_list"
              className="btn-ghost inline-flex items-center gap-2 text-sm"
            >
              <ArrowLeft size={16} aria-hidden />
              결과 목록
            </Link>
            <button
              type="button"
              onClick={() =>
                setStatus({
                  portId: port_id,
                  status: isActive ? "saved" : "active",
                })
              }
              disabled={toggling}
              aria-busy={toggling}
              className={`${isActive ? "btn-secondary" : "btn-primary"} inline-flex items-center gap-2 text-sm`}
            >
              {isActive ? <Activity size={15} aria-hidden /> : <Radio size={15} aria-hidden />}
              {toggling ? "변경 중…" : isActive ? "추적 중지" : "운영 추적 시작"}
            </button>
          </div>
        }
      />

      <aside className="relative overflow-hidden rounded-2xl border border-status-warn/40 bg-status-warn/10 px-5 py-4">
        <span aria-hidden className="absolute inset-y-0 left-0 w-px bg-status-warn" />
        <div className="flex items-start gap-3">
          <ShieldAlert size={18} className="mt-0.5 shrink-0 text-status-warn" aria-hidden />
          <div>
            <p className="text-sm font-semibold text-ink">검증되지 않은 연구 기록</p>
            <p className="mt-1 text-meta leading-5 text-ink-secondary">
              운영 추적은 저장 이후의 관찰을 시작할 뿐, 전략 승인이나 미래 성과 보장을 의미하지 않습니다.
            </p>
          </div>
        </div>
      </aside>

      {statusError && (
        <p role="alert" className="rounded-xl border border-status-bad/40 bg-status-bad/10 px-4 py-3 text-sm text-ink">
          <StatusIcon level="bad" inline />
          추적 상태를 변경하지 못했습니다. 연결을 확인한 뒤 다시 시도해 주세요.
        </p>
      )}

      <nav
        aria-label="전략 보고서 목차"
        className="scrollbar-hidden flex gap-1 overflow-x-auto rounded-2xl border border-edge bg-surface p-1.5"
      >
        {[
          ["#research-contract", "01", "연구 계약"],
          ["#historical-evidence", "02", "역사적 증거"],
          ["#return-path", "03", "수익 경로"],
          ...(isActive
            ? [
                ["#live-observation", "04", "저장 후 관찰"],
                ["#next-rebalance", "05", "다음 리밸런싱"],
              ]
            : []),
        ].map(([href, index, label]) => (
          <a
            key={href}
            href={href}
            className="flex shrink-0 items-center gap-2 rounded-xl px-3 py-2 text-meta text-ink-secondary transition-colors hover:bg-raised hover:text-ink"
          >
            <span className="num text-meta text-ink-muted">{index}</span>
            {label}
          </a>
        ))}
      </nav>

      <CaseSection
        id="research-contract"
        index="01"
        title="연구 계약"
        description="무엇을, 어느 구간에서, 어떤 비용과 실행 규칙으로 시험했는지 먼저 고정합니다."
      >
        {renderAnalyticsGroup(premiseCard)}
      </CaseSection>

      <CaseSection
        id="historical-evidence"
        index="02"
        title="역사적 증거"
        description="헤드라인 수치보다 기간 의존성·낙폭·국면·거래 현실을 함께 봅니다."
      >
        {metricSummary}
        {renderAnalyticsGroup(
          <>
            {rollingCard}
            {drawdownCard}
            {phaseCrisisCard}
            {yearlyCard}
            {monthlyTradingRow}
          </>
        )}
      </CaseSection>

      <CaseSection
        id="return-path"
        index="03"
        title="수익 경로"
        description="누적 성과와 월·연도별 분포를 비교 기준 및 저장 후 구간과 같은 축에서 확인합니다."
      >
        {returnPath}
      </CaseSection>

      {isActive && (
        <CaseSection
          id="live-observation"
          index="04"
          title="저장 후 관찰"
          description="백테스트와 실제 저장 이후의 경로 차이, 현재 보유 비중, 분포 내 위치를 분리해 읽습니다."
        >
          {liveError ? (
            <PartError
              message="저장 후 관찰 데이터를 불러오지 못했습니다"
              onRetry={() => void refetchLive()}
            />
          ) : !liveData ? (
            <div className="card">
              <LoadingState label="저장 후 관찰 데이터를 불러오는 중…" />
            </div>
          ) : (
            <>
              <LiveHeadline live={liveData} />
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <HoldingsNowCard weights={liveData.weights} />
                <ExpectationCard expectation={liveData.expectation} />
              </div>
              {bmError && (
                <PartNotice
                  message="비교 기준 지표를 불러오지 못해 비교표에서 비교 기준 열을 뺐습니다."
                  onRetry={() => void refetchBm()}
                />
              )}
              <LiveMetricsTable live={liveData} bmMetrics={bmDetails?.metrics} />
            </>
          )}
        </CaseSection>
      )}

      {isActive && (
        <CaseSection
          id="next-rebalance"
          index="05"
          title="다음 리밸런싱"
          description="예상일과 목표 비중은 실행 확정값이 아니라 전일 저녁 계산될 관찰 대상입니다."
        >
          <NextRebalCard portId={port_id} isActive={isActive} />
        </CaseSection>
      )}
    </div>
  );
};

export default StrategyDetail;
