"use client";

import React from "react";
import { useFetchMacroDataQuery, useFetchMacroInfoQuery } from "@/state/api";
import MacroChart from "./MacroChart";
import StatTile from "@/components/ui/StatTile";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import { INDICATOR_CAPTIONS } from "@/content/indicatorCaptions";
import IndicatorCaption from "./IndicatorCaption";

interface MacroInfo {
  macro_id: string;
  fred: string;
  description: string;
}

interface MacroData {
  macro_id: string;
  base_date: string;
  value: number;
}

/** US macro tab: recession snapshot tiles + the five FRED indicator charts. */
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

  const findIndicator = (fred: string) => {
    const info =
      macroInfo?.find((macro: MacroInfo) => macro.fred === fred) ||
      ({} as Partial<MacroInfo>);
    const data =
      macroData?.filter((d: MacroData) => d.macro_id === info.macro_id).sort((a: MacroData, b: MacroData) => a.base_date.localeCompare(b.base_date)) || [];
    return { info, data };
  };

  const { info: recessionInfo, data: recessionData } = findIndicator("USRECD");
  const { info: t10y2yInfo, data: t10y2yData } = findIndicator("T10Y2Y");
  const { info: unemploymentInfo, data: unemploymentData } =
    findIndicator("UNRATE");
  const { info: employeesInfo, data: employeesData } = findIndicator("PAYEMS");
  const { info: fedFundInfo, data: fedFundData } = findIndicator("FEDFUNDS");
  const { data: cpiData } = findIndicator("CPIAUCSL");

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

  return (
    <div className="flex flex-col gap-6">
      {/* Current Regime Indicator */}
      <div className="card">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 className="section-header mb-0">미국 경제 지표 요약</h2>
          {/* NBER는 침체를 사후에 발표한다 — 최근 달의 0을 '침체 아님 확정'으로 읽지 않게 판정 주체와 시차를 적는다 */}
          <span className={!latestRecession ? "badge-neutral" : isRecession ? "badge-danger" : "badge-success"}>
            {!latestRecession ? "경기 관측값 없음" : isRecession ? "NBER 판정: 침체" : "NBER 판정: 침체 아님(사후 발표)"}
          </span>
        </div>
        <div className="mb-4">
          <IndicatorCaption caption={INDICATOR_CAPTIONS.usrecd} label="침체 표시(USRECD)" />
        </div>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <StatTile
            label="장단기 금리차 (10년−2년)"
            helpKey="macro.t10y2y"
            value={latestT10Y2Y ? `${latestT10Y2Y.value.toFixed(2)}%p` : "—"}
            sub={`${latestT10Y2Y?.base_date ?? "기준일 미확인"} · FRED`}
            deltaType={
              !latestT10Y2Y ? "neutral" : latestT10Y2Y.value >= 0 ? "gain" : "loss"
            }
          />
          <StatTile
            label="실업률"
            helpKey="macro.unrate"
            value={latestUnemployment ? `${latestUnemployment.value.toFixed(1)}%` : "—"}
            sub={`${latestUnemployment?.base_date ?? "기준일 미확인"} · FRED`}
          />
          <StatTile
            label="유효 연방기금금리"
            helpKey="macro.fedfunds"
            value={latestFedFund ? `${latestFedFund.value.toFixed(2)}%` : "—"}
            sub={`${latestFedFund?.base_date ?? "기준일 미확인"} · FRED`}
          />
          <StatTile
            label="침체 지표 기준월"
            value={latestRecession?.base_date?.slice(0, 7) ?? "—"}
          />
        </div>
      </div>

      {/* Charts Grid */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <MacroChart
          primaryData={t10y2yData}
          recessionData={recessionData}
          primaryLabel={t10y2yInfo.description ?? "T10Y2Y"}
          recessionLabel={recessionInfo.description ?? "US Recession"}
          title="미 국채 장단기 금리차 (%p)"
          helpKey="macro.t10y2y"
          caption={INDICATOR_CAPTIONS.t10y2y}
          baseline={0}
        />

        <MacroChart
          primaryData={unemploymentData}
          recessionData={recessionData}
          primaryLabel={unemploymentInfo.description ?? "Unemployment Rate"}
          recessionLabel={recessionInfo.description ?? "US Recession"}
          title="실업률 (%)"
          helpKey="macro.unrate"
          caption={INDICATOR_CAPTIONS.unrate}
          baseline={5}
        />

        <MacroChart
          primaryData={employeesData}
          recessionData={recessionData}
          primaryLabel={employeesInfo.description ?? "Nonfarm Payrolls"}
          recessionLabel={recessionInfo.description ?? "US Recession"}
          title="비농업 고용 (천 명)"
          helpKey="macro.payems"
          caption={INDICATOR_CAPTIONS.payems}
          baseline={150000}
        />

        <MacroChart
          primaryData={fedFundData}
          recessionData={recessionData}
          primaryLabel={fedFundInfo.description ?? "Federal Funds Rate"}
          recessionLabel={recessionInfo.description ?? "US Recession"}
          title="유효 연방기금금리 (%)"
          helpKey="macro.fedfunds"
          caption={INDICATOR_CAPTIONS.fedfunds}
        />

        <MacroChart
          primaryData={cpiData.map((point: MacroData) => ({ ...point, value: point.value * 100 }))}
          recessionData={recessionData}
          primaryLabel="CPI 전년동월 대비 (%)"
          recessionLabel={recessionInfo.description ?? "US Recession"}
          title="소비자물가 상승률 (전년동월 대비, %)"
          helpKey="macro.cpi"
          caption={INDICATOR_CAPTIONS.cpi}
          baseline={2}
        />
      </div>
    </div>
  );
};

export default USIndicators;
