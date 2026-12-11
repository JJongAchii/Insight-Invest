"use client";

import React, { useMemo } from "react";
import {
  InsightIndexResponse,
  InsightMarket,
  useFetchInsightIndexQuery,
  useFetchIntradayMarketQuery,
  useFetchRegimeKrQuery,
} from "@/state/api";
import {
  DASH,
  DataState,
  KpiTile,
  Sparkline,
  fmtAsOf,
  fmtSigned,
  fmtSignedRatio,
  percentileText,
  toneOf,
} from "@/components/info";
import { indexQuote, weeklySpark, weeklyStats } from "@/lib/homeDevices.mjs";

const MARKETS: { id: InsightMarket; label: string }[] = [
  { id: "KOSPI", label: "코스피" },
  { id: "KOSDAQ", label: "코스닥" },
];
const SPARK = { width: 76, height: 26 } as const;

type Quote = ReturnType<typeof indexQuote>;
type Weekly = NonNullable<ReturnType<typeof weeklyStats>>;

const level = (value: number, digits: number) =>
  value.toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
const closesOf = (data: InsightIndexResponse | undefined, market: InsightMarket) =>
  (data?.rows ?? []).filter((row) => row.index === market);
/** "2026-11-27" → "2026년 11월": the month a rate change took effect, always with its year (spec §4). */
const monthOf = (date: string) => `${Number(date.slice(0, 4))}년 ${Number(date.slice(5, 7))}월`;
const unit = (text: string) => <span className="ml-0.5 font-sans text-meta font-normal text-ink-muted">{text}</span>;

function Retry({ onRetry }: { onRetry: () => void }) {
  return (
    <button type="button" onClick={onRetry} className="text-left underline underline-offset-2 hover:text-ink">
      불러오지 못했습니다 · 다시 시도
    </button>
  );
}

interface QueryState {
  loading: boolean;
  failed: boolean;
  retry: () => void;
}

/** Loading, failure with its retry, or no observation — in place of a value that is not there. */
const placeholderOf = ({ loading, failed, retry }: QueryState) =>
  failed ? <Retry onRetry={retry} /> : loading ? "불러오는 중…" : "관측값 미확인";

function IndexTile({ label, market, quote, state }: { label: string; market: InsightMarket; quote: Quote; state: QueryState }) {
  const stats = quote.stats;
  // With the snapshot the baselines stand on the settled closes before today's session (spec §4).
  const basis = quote.live ? "정산 기준 " : "";
  const position = stats?.position == null ? DASH : `${Math.round(stats.position)}%`;
  // The snapshot can stand without the settled history; a failed or pending history must not read as a short one ('—').
  const history = state.failed ? [<Retry key="retry" onRetry={state.retry} />] : state.loading ? ["기준값 불러오는 중…"] : null;
  return (
    <KpiTile
      label={label}
      href={`/insight?tab=${quote.live ? "intraday" : "settled"}&market=${market}`}
      value={quote.value == null ? DASH : level(quote.value, 2)}
      placeholder={quote.value == null ? placeholderOf(state) : undefined}
      change={quote.changePct == null ? DASH : fmtSignedRatio(quote.changePct / 100)}
      changeTone={toneOf(quote.changePct)}
      changeLabel="전일 대비"
      chart={
        stats && (
          <Sparkline values={stats.spark} label={`${label} 최근 ${stats.spark.length}거래일 종가 추이`} baseline={null} {...SPARK} />
        )
      }
      baselines={
        quote.value == null
          ? []
          : history ?? [
              `${basis}52주 범위의 ${position} 지점 · 고점 대비 ${fmtSignedRatio(stats?.fromHigh, 1)}`,
              `${basis}1년 전보다 ${fmtSignedRatio(stats?.yearAgo?.change, 1)}`,
            ]
      }
    />
  );
}

function FxTile({ stats, state }: { stats: Weekly | null; state: QueryState }) {
  return (
    <KpiTile
      label="원/달러"
      href="/regime?country=kr"
      value={stats ? <>{level(stats.latest, 1)}{unit("원")}</> : DASH}
      placeholder={stats ? undefined : placeholderOf(state)}
      change={stats?.weekAgo ? `${fmtSigned(stats.weekAgo.change, 1)}원` : DASH}
      changeLabel="1주 전 대비"
      chart={<Sparkline values={weeklySpark(stats, 52)} label="원/달러 최근 52주 주간 추이" baseline={null} tone="neutral" {...SPARK} />}
      baselines={
        stats
          ? [
              stats.since === null ? `과거 위치 ${DASH}` : `${stats.since}년 이후 ${percentileText(stats.pctile)}`,
              `1년 전보다 ${stats.yearAgo ? `${fmtSigned(stats.yearAgo.change, 1)}원` : DASH}`,
            ]
          : []
      }
    />
  );
}

function RateTile({ stats, state }: { stats: Weekly | null; state: QueryState }) {
  const change = stats?.lastChange;
  return (
    <KpiTile
      label="기준금리"
      href="/regime?country=kr"
      value={stats ? `${stats.latest.toFixed(2)}%` : DASH}
      placeholder={stats ? undefined : placeholderOf(state)}
      chart={<Sparkline values={weeklySpark(stats, 156)} label="기준금리 최근 3년 주간 추이" baseline={null} tone="neutral" {...SPARK} />}
      baselines={
        stats
          ? [
              `마지막 변경: ${change ? `${monthOf(change.date)} ${fmtSigned(change.delta, 2)}%p` : DASH}`,
              `1년 전 ${stats.yearAgo ? `${stats.yearAgo.value.toFixed(2)}%` : DASH}`,
            ]
          : []
      }
    />
  );
}

/** Spec §4: index, won/dollar and base rate with the baselines that say whether today's value is high or low. */
export default function IndicatorStrip() {
  const index = useFetchInsightIndexQuery({ days: 400 });
  const { data: intraday } = useFetchIntradayMarketQuery(undefined, {
    pollingInterval: 5 * 60 * 1000,
    skipPollingIfUnfocused: true,
  });
  const macro = useFetchRegimeKrQuery(undefined, {
    pollingInterval: 300_000,
    refetchOnMountOrArgChange: 300,
    refetchOnFocus: true,
    refetchOnReconnect: true,
  });

  const quotes = useMemo(
    () => MARKETS.map((market) => ({ ...market, quote: indexQuote(closesOf(index.data, market.id), intraday, market.id) })),
    [index.data, intraday],
  );
  const usd = useMemo(() => weeklyStats(macro.data?.usdkrw), [macro.data]);
  const rate = useMemo(() => weeklyStats(macro.data?.base_rate), [macro.data]);

  const indexState = { loading: index.isLoading, failed: Boolean(index.error) && !index.data, retry: () => void index.refetch() };
  const macroState = { loading: macro.isLoading, failed: Boolean(macro.error) && !macro.data, retry: () => void macro.refetch() };

  // One data-state line under the strip: the index observation first, then the ECOS dates (spec §4).
  const shown = quotes.find((item) => item.quote.asOf)?.quote;
  const relativeTo = shown?.asOf ?? usd?.asOf ?? rate?.asOf;
  const day = (value: string | null | undefined) => (value ? fmtAsOf(value, { relativeTo }) : "기준일 미확인");
  const parts: { asOf: string; source: string }[] = [];
  if (shown?.asOf) {
    parts.push({
      asOf: `코스피·코스닥 ${day(shown.asOf)} ${shown.live && shown.open ? "장중 · 약 20분 지연" : "장 마감"}`,
      source: "KRX",
    });
  }
  const macroDates = [usd && `원/달러 ${day(usd.asOf)}`, rate && `기준금리 ${day(rate.asOf)}`].filter(Boolean);
  if (macroDates.length) {
    parts.push({ asOf: macroDates.join(" · "), source: macro.data?.usdkrw?.source ?? macro.data?.base_rate?.source ?? "ECOS" });
  }

  return (
    <section aria-label="주요 지수와 경제 지표" className="flex min-w-0 flex-col gap-2">
      <div className="grid grid-cols-2 gap-2 sm:gap-3 lg:grid-cols-4">
        {quotes.map(({ id, label, quote }) => (
          <IndexTile key={id} label={label} market={id} quote={quote} state={indexState} />
        ))}
        <FxTile stats={usd} state={macroState} />
        <RateTile stats={rate} state={macroState} />
      </div>
      {parts.length > 0 && (
        <DataState
          compact
          // The delayed snapshot is not yet the settled close, during the session or after it.
          status={shown?.live ? "provisional" : "confirmed"}
          asOf={parts[0].asOf}
          source={parts[0].source}
          more={parts.slice(1)}
        />
      )}
    </section>
  );
}
