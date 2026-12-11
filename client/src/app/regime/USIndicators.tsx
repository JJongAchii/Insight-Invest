"use client";

import React from "react";
import { CircleCheck, CircleX } from "lucide-react";
import {
  useFetchMacroDataQuery,
  useFetchMacroInfoQuery,
  useFetchRegimePolicyRateQuery,
} from "@/state/api";
import {
  FRED_CADENCE,
  FRED_NAMES,
  newestDate,
  observedText,
  policyTarget,
  policyTile,
  yearMonthText,
} from "@/lib/usIndicators.mjs";
import MacroChart from "./MacroChart";
import PolicyRateChart from "./PolicyRateChart";
import StatTile from "@/components/ui/StatTile";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import { INDICATOR_CAPTIONS } from "@/content/indicatorCaptions";
import IndicatorCaption from "./IndicatorCaption";
import { fmtAxis, fmtKoCount, fmtNumber, fmtPct } from "@/components/info/format";

// FRED PAYEMS counts thousands of people: 159,209 → "1억 5,921만 명" (design layer 2 §2), ticks in 억 ("1.5억").
const payrolls = (thousands: number) => `${fmtKoCount(thousands * 1000)} 명`;
const payrollsAxis = (thousands: number) => `${fmtAxis((thousands * 1000) / 1e8, 2)}억`;
const pp = (value: number) => `${fmtNumber(value, 2)}%p`;
const pct2 = (value: number) => fmtPct(value, 2);
/** The unemployment rate is published to one decimal; the chart says it as the tile does (4.0%, not 4.00%). */
const pct1 = (value: number) => fmtPct(value, 1);

interface MacroInfo {
  macro_id: string;
  fred: string;
}

interface MacroData {
  macro_id: string;
  base_date: string;
  value: number;
}

/** "4.00~4.25%" — 좁은 타일(320~390폭)에서는 물결표 뒤에서만 줄을 바꾼다. */
const RangeValue: React.FC<{ text: string }> = ({ text }) => {
  const at = text.indexOf("~");
  if (at < 0) return <>{text}</>;
  return (
    <>
      <span className="whitespace-nowrap">{text.slice(0, at + 1)}</span>
      <wbr />
      <span className="whitespace-nowrap">{text.slice(at + 1)}</span>
    </>
  );
};

/**
 * US macro tab: recession snapshot tiles + the five FRED indicator charts. Names come from FRED_NAMES (Korean, keyed by
 * FRED id), not the catalog's English descriptions; dates read "12월 8일" (daily) or "11월분" (monthly). The policy-rate
 * tile and chart show the Fed's target range when /regime/policy-rate has it, and otherwise the FEDFUNDS monthly average
 * under its own name.
 */
const USIndicators: React.FC = () => {
  const {
    data: macroInfo,
    error: infoError,
    refetch: refetchInfo,
  } = useFetchMacroInfoQuery({});
  const {
    data: macroData,
    error: dataError,
    refetch: refetchData,
  } = useFetchMacroDataQuery({});
  // 실패하거나 아직이면 undefined — 타일과 차트는 /regime/data의 FEDFUNDS 월평균으로 물러난다(오류 표시 없음).
  const { data: policy } = useFetchRegimePolicyRateQuery();

  const seriesOf = (fred: string): MacroData[] => {
    const macroId = macroInfo?.find((macro: MacroInfo) => macro.fred === fred)?.macro_id;
    return (
      macroData
        ?.filter((d: MacroData) => d.macro_id === macroId)
        .sort((a: MacroData, b: MacroData) => a.base_date.localeCompare(b.base_date)) || []
    );
  };

  const recessionData = seriesOf("USRECD");
  const t10y2yData = seriesOf("T10Y2Y");
  const unemploymentData = seriesOf("UNRATE");
  const employeesData = seriesOf("PAYEMS");
  const fedFundData = seriesOf("FEDFUNDS");
  const cpiData = seriesOf("CPIAUCSL");

  if (infoError || dataError) {
    return (
      <div className="card">
        <ErrorState
          message="미국 경제 지표를 불러오지 못했습니다"
          onRetry={() => {
            refetchInfo();
            refetchData();
          }}
        />
      </div>
    );
  }

  if (!macroInfo || !macroData) {
    return (
      <div className="card">
        <LoadingState label="미국 경제 지표를 불러오는 중…" />
      </div>
    );
  }

  // Get latest recession indicator value
  const latestRecession = recessionData?.[recessionData.length - 1];
  const isRecession = latestRecession?.value === 1;

  // Get latest values for key indicators
  const latestT10Y2Y = t10y2yData?.[t10y2yData.length - 1];
  const latestUnemployment = unemploymentData?.[unemploymentData.length - 1];
  const latestFedFund = fedFundData?.[fedFundData.length - 1];
  const latestCpi = cpiData?.[cpiData.length - 1];
  const latestEmployees = employeesData?.[employeesData.length - 1];

  // 해를 뺄지 정하는 기준 — 이 탭에서 가장 최근 관측일(다른 해의 날짜에는 해를 붙인다).
  const relativeTo = newestDate([
    latestRecession?.base_date,
    latestT10Y2Y?.base_date,
    latestUnemployment?.base_date,
    latestEmployees?.base_date,
    latestFedFund?.base_date,
    latestCpi?.base_date,
    policy?.target?.as_of,
    policy?.effective?.date,
  ]);
  const policyCard = policyTile(policy, latestFedFund, relativeTo);
  const hasTarget = policyTarget(policy) !== null && (policy?.history?.length ?? 0) > 1;
  const recessionName = FRED_NAMES.USRECD;

  return (
    <div className="flex flex-col gap-6">
      {/* Current Regime Indicator */}
      <div className="card">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 className="section-header mb-0">미국 경제 지표 요약</h2>
          {/* NBER는 침체를 사후에 발표한다 — 최근 달의 0을 '침체 아님 확정'으로 읽지 않게 판정 주체와 시차를 적는다 */}
          <span className={!latestRecession ? "badge-neutral" : isRecession ? "badge-bad" : "badge-good"}>
            {latestRecession && (isRecession ? <CircleX size={12} aria-hidden /> : <CircleCheck size={12} aria-hidden />)}
            {!latestRecession ? "경기 관측값 없음" : isRecession ? "NBER 판정: 침체" : "NBER 판정: 침체 아님(사후 발표)"}
          </span>
        </div>
        <div className="mb-4">
          <IndicatorCaption caption={INDICATOR_CAPTIONS.usrecd} label="침체 표시(USRECD)" />
        </div>
        {/* 320 폭의 두 칸 타일에는 '−0.34%p'가 들어가지 않는다: 360 미만에서는 한 줄에 하나씩 둔다. */}
        <div className="grid grid-cols-1 gap-4 min-[360px]:grid-cols-2 md:grid-cols-4">
          <StatTile
            label="장단기 금리차 (10년−2년)"
            helpKey="macro.t10y2y"
            value={latestT10Y2Y ? pp(latestT10Y2Y.value) : "—"}
            sub={`${latestT10Y2Y ? observedText(latestT10Y2Y.base_date, FRED_CADENCE.T10Y2Y, relativeTo) : "기준일 미확인"} · FRED`}
            // 금리차의 부호는 좋고 나쁨이 아니다(디자인 층 1 §3.5): 잉크로 쓰고, 0 아래면 '역전'을 말로 단다.
            delta={latestT10Y2Y && latestT10Y2Y.value < 0 ? "역전" : undefined}
          />
          <StatTile
            label="실업률"
            helpKey="macro.unrate"
            value={latestUnemployment ? fmtPct(latestUnemployment.value, 1) : "—"}
            sub={`${latestUnemployment ? observedText(latestUnemployment.base_date, FRED_CADENCE.UNRATE, relativeTo) : "기준월 미확인"} · FRED`}
          />
          {/* 정책 결정은 목표 범위다. 범위가 없을 때 보이는 FEDFUNDS는 다음 달 초에 나오는 월평균이라 이름을 그대로 쓴다 */}
          <StatTile
            label={<span className="break-keep [overflow-wrap:anywhere]">{policyCard.label}</span>}
            helpKey="macro.fedfunds"
            value={<RangeValue text={policyCard.value} />}
            sub={policyCard.lines.map((line) => (
              <span key={line} className="block break-keep">
                {line}
              </span>
            ))}
          />
          <StatTile label="침체 지표 기준월" value={yearMonthText(latestRecession?.base_date)} />
        </div>
      </div>

      {/* Charts Grid */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <MacroChart
          primaryData={t10y2yData}
          recessionData={recessionData}
          primaryLabel={FRED_NAMES.T10Y2Y}
          recessionLabel={recessionName}
          cadence={FRED_CADENCE.T10Y2Y}
          relativeTo={relativeTo}
          title="미 국채 장단기 금리차 (%p)"
          helpKey="macro.t10y2y"
          caption={INDICATOR_CAPTIONS.t10y2y}
          baseline={0}
          formatValue={pp}
        />

        <MacroChart
          primaryData={unemploymentData}
          recessionData={recessionData}
          primaryLabel={FRED_NAMES.UNRATE}
          recessionLabel={recessionName}
          cadence={FRED_CADENCE.UNRATE}
          relativeTo={relativeTo}
          title="실업률 (%)"
          helpKey="macro.unrate"
          caption={INDICATOR_CAPTIONS.unrate}
          baseline={5}
          formatValue={pct1}
        />

        <MacroChart
          primaryData={employeesData}
          recessionData={recessionData}
          primaryLabel={FRED_NAMES.PAYEMS}
          recessionLabel={recessionName}
          cadence={FRED_CADENCE.PAYEMS}
          relativeTo={relativeTo}
          title="비농업 고용 (명)"
          helpKey="macro.payems"
          caption={INDICATOR_CAPTIONS.payems}
          baseline={150000}
          formatValue={payrolls}
          formatAxis={payrollsAxis}
        />

        {hasTarget && policy ? (
          <PolicyRateChart policy={policy} relativeTo={relativeTo} />
        ) : (
          <MacroChart
            primaryData={fedFundData}
            recessionData={recessionData}
            primaryLabel={FRED_NAMES.FEDFUNDS}
            recessionLabel={recessionName}
            cadence={FRED_CADENCE.FEDFUNDS}
            relativeTo={relativeTo}
            title="실효 연방기금금리 월평균 (%)"
            helpKey="macro.fedfunds"
            caption={INDICATOR_CAPTIONS.fedfunds}
            formatValue={pct2}
          />
        )}

        <MacroChart
          primaryData={cpiData.map((point: MacroData) => ({ ...point, value: point.value * 100 }))}
          recessionData={recessionData}
          primaryLabel={FRED_NAMES.CPIAUCSL}
          recessionLabel={recessionName}
          cadence={FRED_CADENCE.CPIAUCSL}
          relativeTo={relativeTo}
          title="소비자물가 상승률 (전년동월 대비, %)"
          helpKey="macro.cpi"
          caption={INDICATOR_CAPTIONS.cpi}
          baseline={2}
          formatValue={pct2}
        />
      </div>
    </div>
  );
};

export default USIndicators;
