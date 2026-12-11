"use client";

import React, { useMemo } from "react";
import { KrMacroSeries, useFetchRegimeKrQuery } from "@/state/api";
import Card from "@/components/ui/Card";
import InfoTip from "@/components/ui/InfoTip";
import StatTile from "@/components/ui/StatTile";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import TimeSeriesChart from "@/components/charts/TimeSeriesChart";
import { INDICATOR_CAPTIONS, IndicatorCaptionText } from "@/content/indicatorCaptions";
import IndicatorCaption from "./IndicatorCaption";
import { fmtNumber } from "@/components/info/format";

const fmt = (v: number | undefined | null, digits = 2, suffix = "") =>
  v === undefined || v === null ? "—" : `${fmtNumber(v, digits)}${suffix}`;

const toChartData = (series: KrMacroSeries | undefined) =>
  (series?.data ?? []).map((d) => ({ date: d.date, value: d.value }));

/** Merge multiple {date,value} series into one date-keyed dataset. */
const mergeSeries = (
  inputs: { key: string; series: KrMacroSeries | undefined }[]
) => {
  const byDate = new Map<string, { date: string; [k: string]: number | string }>();
  for (const { key, series } of inputs) {
    for (const point of series?.data ?? []) {
      const row = byDate.get(point.date) ?? { date: point.date };
      row[key] = point.value;
      byDate.set(point.date, row);
    }
  }
  return Array.from(byDate.values()).sort((a, b) =>
    String(a.date).localeCompare(String(b.date))
  );
};

const asOf = (series?: KrMacroSeries) => {
  if (!series?.as_of) return "기준일 미확인";
  const period = series.frequency === "monthly" ? "기준월" : "관측";
  return `${series.as_of} ${period} · ${series.source ?? "출처 미확인"}`;
};

/** 카드 제목 바로 아래(본문 첫 줄)에 두는 역할·방향 두 줄. */
const CardCaption: React.FC<{ caption: IndicatorCaptionText }> = ({ caption }) => (
  <div className="-mt-2 mb-4">
    <IndicatorCaption caption={caption} />
  </div>
);

/** Korea macro tab: policy/market rates, FX, inflation, and OECD CLI. */
const KoreaMacro: React.FC = () => {
  const { data, isLoading, error, refetch } = useFetchRegimeKrQuery(undefined, {
    pollingInterval: 300_000,
    refetchOnMountOrArgChange: 300,
    refetchOnFocus: true,
    refetchOnReconnect: true,
  });

  const series = data;
  const baseRate = series?.base_rate;
  const ktb3y = series?.ktb_3y;
  const ktb10y = series?.ktb_10y;
  const usdkrw = series?.usdkrw;
  const cpiYoy = series?.cpi_yoy;
  const cliKor = series?.cli_kor;

  const ratesData = useMemo(
    () =>
      mergeSeries([
        { key: "base_rate", series: baseRate },
        { key: "ktb_3y", series: ktb3y },
        { key: "ktb_10y", series: ktb10y },
      ]),
    [baseRate, ktb3y, ktb10y]
  );

  if (error) {
    return (
      <div className="card">
        <ErrorState message="한국 경제 지표를 불러오지 못했습니다" onRetry={refetch} />
      </div>
    );
  }

  if (isLoading || !data) {
    return (
      <div className="card">
        <LoadingState label="한국 경제 지표를 불러오는 중…" />
      </div>
    );
  }

  if (!series || Object.keys(series).length === 0) {
    return (
      <div className="card">
        <EmptyState
          title="한국 경제 지표가 없습니다"
          hint="지표가 수집되면 금리·물가·환율을 확인할 수 있습니다."
        />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      {/* Latest snapshot */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <StatTile
          label={baseRate?.name ?? "기준금리"}
          value={fmt(baseRate?.latest, 2, "%")}
          sub={asOf(baseRate)}
        />
        <StatTile
          label={ktb3y?.name ?? "국고채 3년"}
          value={fmt(ktb3y?.latest, 2, "%")}
          sub={asOf(ktb3y)}
        />
        <StatTile
          label={usdkrw?.name ?? "USD/KRW"}
          value={fmt(usdkrw?.latest, 1)}
          sub={asOf(usdkrw)}
        />
        <StatTile
          label={cpiYoy?.name ?? "CPI 전년동월비"}
          value={fmt(cpiYoy?.latest, 2, "%")}
          sub={asOf(cpiYoy)}
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card
          title={
            <span className="inline-flex items-center gap-1.5">
              한국 금리 · 기준금리와 국고채
              <InfoTip helpKey="kr.rates" />
            </span>
          }
        >
          <CardCaption caption={INDICATOR_CAPTIONS.kr_rates} />
          <TimeSeriesChart
            data={ratesData}
            series={[
              {
                key: "base_rate",
                name: baseRate?.name ?? "기준금리",
                color: "var(--chart-1)",
              },
              {
                key: "ktb_3y",
                name: ktb3y?.name ?? "국고채 3Y",
                color: "var(--chart-2)",
              },
              {
                key: "ktb_10y",
                name: ktb10y?.name ?? "국고채 10Y",
                color: "var(--chart-3)",
              },
            ]}
            height={280}
            yFormatter={(v) => `${v.toFixed(1)}%`}
          />
        </Card>

        <Card
          title={
            <span className="inline-flex items-center gap-1.5">
              {usdkrw?.name ?? "USD/KRW"}
              <InfoTip helpKey="kr.usdkrw" />
            </span>
          }
        >
          <CardCaption caption={INDICATOR_CAPTIONS.usdkrw} />
          <TimeSeriesChart
            data={toChartData(usdkrw)}
            series={[
              {
                key: "value",
                name: usdkrw?.name ?? "USD/KRW",
                color: "var(--chart-6)",
              },
            ]}
            height={280}
            yFormatter={(v) => v.toFixed(0)}
          />
        </Card>

        <Card title={cpiYoy?.name ?? "CPI 전년동월비"}>
          <CardCaption caption={INDICATOR_CAPTIONS.kr_cpi} />
          <TimeSeriesChart
            data={toChartData(cpiYoy)}
            series={[
              {
                key: "value",
                name: cpiYoy?.name ?? "CPI 전년동월비",
                color: "var(--chart-5)",
              },
            ]}
            height={280}
            yFormatter={(v) => `${v.toFixed(1)}%`}
            baseline={2}
          />
        </Card>

        <Card title={cliKor?.name ?? "OECD 경기선행지수 (한국)"}>
          <CardCaption caption={INDICATOR_CAPTIONS.kr_cli} />
          <TimeSeriesChart
            data={toChartData(cliKor)}
            series={[
              {
                key: "value",
                name: cliKor?.name ?? "CLI",
                color: "var(--chart-4)",
              },
            ]}
            height={280}
            baseline={100}
          />
        </Card>
      </div>
    </div>
  );
};

export default KoreaMacro;
