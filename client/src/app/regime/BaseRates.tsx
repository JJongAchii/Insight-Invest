"use client";

import React from "react";
import type { BaseRateMarket, BaseRateState, BaseRateVerdict, RegimeBaseRatesResponse } from "@/state/api";
import { useFetchRegimeBaseRatesQuery } from "@/state/api";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import { ChartFrame, ClaimTag, CoverageLine, DataState, KpiTile, MethodNote, PanelHeader } from "@/components/info";
import type { KpiTileProps } from "@/components/info";
import {
  asOfText,
  conclusion,
  coverageParts,
  diffText,
  episodeRows,
  headerChips,
  horizonSample,
  lineReadout,
  marketOf,
  missingDays,
  sampleLine,
  signedPct,
  tileOf,
  upText,
  VERDICTS,
  verdictText,
} from "@/lib/baseRates.mjs";
import BaseRateChart from "./BaseRateChart";

const TITLE = "지금 같은 시장 상태 뒤에는 대개 어땠나?";
const SUBTITLE = "오늘 종가로 본 시장 상태 네 가지마다, 과거 같은 상태였던 날 뒤의 수익률을 아무 날과 견줍니다.";
const READING = "점은 중앙값, 선은 하위 10%~상위 10%입니다. 위 줄이 지금 같은 상태였던 날, 아래 줄이 아무 날입니다.";

interface EpisodeRow {
  from: string;
  to: string;
  key: string;
  period: string;
  days: string;
  median: string;
  tone: "gain" | "loss" | "neutral";
  note: string | null;
  ongoing: boolean;
}

const toneClass = (value: number | null | undefined, muted = false) =>
  muted || value === null || value === undefined || value === 0
    ? "text-ink-muted"
    : value > 0
      ? "text-gains"
      : "text-losses";

/** "중앙값(오른 비율)" — 좁은 폭에서는 괄호 앞에서만 줄을 바꾼다(낱말 중간에서 끊지 않는다). */
const MedianHeader = () => (
  <span className="block font-normal">
    <span className="whitespace-nowrap">중앙값</span>
    <wbr />
    <span className="whitespace-nowrap">(오른 비율)</span>
  </span>
);

/** 판정 — 기호와 글자. 360폭 미만에서만 기호 뒤에서 줄을 바꾼다(글자 중간에서는 끊지 않는다). */
function Verdict({ verdict }: { verdict: BaseRateVerdict }) {
  const entry = VERDICTS[verdict as keyof typeof VERDICTS];
  if (!entry?.symbol) return <span className="whitespace-nowrap">{verdictText(verdict)}</span>;
  return (
    <>
      <span className="whitespace-nowrap">{entry.symbol}</span> <span className="whitespace-nowrap">{entry.word}</span>
    </>
  );
}

/**
 * 기간별 표: 기간 · 같은 상태 중앙값(오른 비율) · 아무 날 중앙값(오른 비율) · 차이 · 판정.
 * 폰(640 미만)에서는 글자와 칸 여백을 줄여 320폭에서도 다섯 열이 카드 안에 든다.
 */
function HorizonTable({ state }: { state: BaseRateState }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[15rem] text-[11px] sm:text-xs" data-testid="base-rate-table">
        <caption className="sr-only">{state.title} — 기간별 중앙값과 판정</caption>
        <thead>
          <tr className="border-b border-edge text-[11px] text-ink-muted">
            <th scope="col" className="py-1.5 pr-1.5 text-left font-medium sm:pr-2">기간</th>
            <th scope="col" className="px-1 py-1.5 text-right font-medium sm:px-1.5">
              <span className="block whitespace-nowrap">같은 상태</span>
              <MedianHeader />
            </th>
            <th scope="col" className="px-1 py-1.5 text-right font-medium sm:px-1.5">
              <span className="block whitespace-nowrap">아무 날</span>
              <MedianHeader />
            </th>
            <th scope="col" className="px-1 py-1.5 text-right font-medium sm:px-1.5">차이</th>
            <th scope="col" className="py-1.5 pl-1 text-right font-medium sm:pl-1.5">판정</th>
          </tr>
        </thead>
        <tbody>
          {state.horizons.map((horizon) => {
            const thin = horizon.verdict === "insufficient";
            return (
              <tr key={horizon.h} className="border-b border-edge last:border-0 align-top">
                <th scope="row" className="whitespace-nowrap py-2 pr-1.5 text-left font-medium text-ink sm:pr-2">
                  {horizon.label}
                  <span className="block whitespace-normal break-keep text-[10px] font-normal leading-4 text-ink-muted">
                    {horizonSample(horizon)}
                  </span>
                </th>
                <td className="px-1 py-2 text-right sm:px-1.5">
                  <span className={`num ${toneClass(horizon.cond.median, thin)}`}>{signedPct(horizon.cond.median)}</span>
                  <span className="num block text-[10px] text-ink-muted">({upText(horizon.cond.up)})</span>
                </td>
                <td className="px-1 py-2 text-right sm:px-1.5">
                  <span className={`num ${toneClass(horizon.all.median)}`}>{signedPct(horizon.all.median)}</span>
                  <span className="num block text-[10px] text-ink-muted">({upText(horizon.all.up)})</span>
                </td>
                <td className={`num whitespace-nowrap px-1 py-2 text-right sm:px-1.5 ${thin ? "text-ink-muted" : "text-ink"}`}>
                  {diffText(horizon.diff)}
                </td>
                <td
                  className={`py-2 pl-1 text-right min-[360px]:whitespace-nowrap sm:pl-1.5 ${
                    thin ? "text-ink-muted" : "font-medium text-ink"
                  }`}
                >
                  <Verdict verdict={horizon.verdict} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** 그림의 표 보기 — 툴팁에만 있는 하위 10%·상위 10%와 날 수도 여기서 읽는다. */
function FiguresTable({ state }: { state: BaseRateState }) {
  return (
    <details className="group text-xs">
      <summary className="cursor-pointer text-ink-secondary hover:text-ink">그림 수치 보기</summary>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full min-w-[22rem] whitespace-nowrap text-[11px]">
          <caption className="sr-only">{state.title} — 그림의 점과 선 수치</caption>
          <thead>
            <tr className="whitespace-nowrap border-b border-edge text-ink-muted">
              <th scope="col" className="py-1 pr-2 text-left font-medium">기간 · 줄</th>
              <th scope="col" className="px-1.5 py-1 text-right font-medium">중앙값</th>
              <th scope="col" className="px-1.5 py-1 text-right font-medium">오른 비율</th>
              <th scope="col" className="px-1.5 py-1 text-right font-medium">하위 10%</th>
              <th scope="col" className="px-1.5 py-1 text-right font-medium">상위 10%</th>
              <th scope="col" className="py-1 pl-1.5 text-right font-medium">날 수</th>
            </tr>
          </thead>
          <tbody>
            {state.horizons.flatMap((horizon) =>
              (["cond", "all"] as const).map((which) => {
                const line = which === "cond" ? horizon.cond : horizon.all;
                const readout = lineReadout(line);
                return (
                  <tr key={`${horizon.h}-${which}`} className="border-b border-edge last:border-0">
                    <th scope="row" className="whitespace-nowrap py-1 pr-2 text-left font-normal text-ink-secondary">
                      {horizon.label} · {which === "cond" ? "같은 상태" : "아무 날"}
                    </th>
                    <td className="num px-1.5 py-1 text-right text-ink">{readout.median}</td>
                    <td className="num px-1.5 py-1 text-right text-ink">{readout.up}</td>
                    <td className="num px-1.5 py-1 text-right text-ink">{signedPct(line.p10)}</td>
                    <td className="num px-1.5 py-1 text-right text-ink">{signedPct(line.p90)}</td>
                    <td className="num py-1 pl-1.5 text-right text-ink">{readout.n}</td>
                  </tr>
                );
              }),
            )}
          </tbody>
        </table>
      </div>
    </details>
  );
}

/** 구간 목록 — 한두 구간이 결과를 끄는지 보이게(15개 이하일 때). */
function EpisodeList({ state }: { state: BaseRateState }) {
  const rows: EpisodeRow[] = episodeRows(state);
  if (rows.length === 0) return null;
  return (
    <details className="group text-xs" data-testid="base-rate-episodes">
      <summary className="cursor-pointer text-ink-secondary hover:text-ink">구간 {rows.length}개 보기</summary>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full min-w-[17rem] text-[11px]">
          <caption className="sr-only">{state.title} — 같은 상태였던 구간</caption>
          <thead>
            <tr className="break-keep border-b border-edge text-ink-muted">
              <th scope="col" className="py-1 pr-2 text-left font-medium">구간</th>
              <th scope="col" className="px-1.5 py-1 text-right font-medium">상태였던 날</th>
              <th scope="col" className="py-1 pl-1.5 text-right font-medium">12개월 뒤 중앙값</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.key} className="border-b border-edge last:border-0 align-top">
                <th scope="row" className="py-1.5 pr-2 text-left font-normal text-ink-secondary">
                  <span className="whitespace-nowrap">{row.from}~</span>
                  <wbr />
                  <span className="whitespace-nowrap">{row.to}</span>
                  {row.ongoing && (
                    <span className="ml-1.5 inline-block rounded border border-edge-strong px-1 text-[10px] leading-4 text-ink">
                      진행 중
                    </span>
                  )}
                </th>
                <td className="num px-1.5 py-1.5 text-right text-ink">{row.days}</td>
                <td className="py-1.5 pl-1.5 text-right">
                  <span className={`num ${row.tone === "gain" ? "text-gains" : row.tone === "loss" ? "text-losses" : "text-ink-muted"}`}>
                    {row.median}
                  </span>
                  {row.note && <span className="block break-keep text-[10px] text-ink-muted">{row.note}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function StateCard({ state, market }: { state: BaseRateState; market: BaseRateMarket }) {
  const id = `base-rate-${market.market}-${state.key}`;
  return (
    <article className="card min-w-0 space-y-4" aria-labelledby={id} data-testid="base-rate-card">
      <header>
        <h3 id={id} className="break-keep text-base font-semibold text-ink">
          {state.title ?? state.name}
        </h3>
        <p className="mt-0.5 text-xs text-ink-secondary">{sampleLine(state)}</p>
      </header>
      {state.available && state.horizons.length > 0 ? (
        <>
          <ChartFrame
            surface="plain"
            level={4}
            title={conclusion(state)}
            reading={READING}
            source={`${market.source} 종가 · ${market.start.slice(0, 4)}년 이후 · 판정은 블록 부트스트랩 90% 구간`}
          >
            <BaseRateChart state={state} />
          </ChartFrame>
          <HorizonTable state={state} />
          <FiguresTable state={state} />
          <EpisodeList state={state} />
        </>
      ) : (
        <p className="text-sm text-ink-muted">이력이 짧아 오늘 구간을 정하지 못했습니다.</p>
      )}
    </article>
  );
}

function Method({ market, method }: { market: BaseRateMarket; method: RegimeBaseRatesResponse["method"] }) {
  const runs = method?.bootstrap_n ?? 500;
  const gap = method?.episode_gap ?? 60;
  return (
    <MethodNote title="방법·정의·한계">
      <p>
        <strong className="text-ink">상태(그날 종가까지의 자료만 씁니다).</strong> 고점 대비는 종가 ÷ 최근 250거래일 최고 종가
        − 1이고, 구간은 −5% 이내 · −10~−5% · −20~−10% · −30~−20% · −30% 이하입니다(경계값은 더 깊은 쪽 구간에 넣습니다: −20%는
        −30~−20%). 200일선은 종가 ≥ 200거래일 단순이동평균이면 위, 아니면 아래입니다. 20일 변동성은 20일 로그수익률 표준편차 ×
        √250이고, 20일 수익률은 종가 ÷ 20거래일 전 종가 − 1입니다. 이 둘은 그날까지의 이력만으로 낸 백분위(관측 500개부터)로
        구간을 나눕니다 — 전체 이력으로 내면 과거 날에 미래 정보가 섞이기 때문입니다.
      </p>
      <p>
        <strong className="text-ink">비교.</strong> 앞날 수익률은 h거래일 뒤 종가 ÷ 그날 종가 − 1이고, h는 20·60·120·250거래일(1·3·6·12개월)입니다.
        끝의 h일은 값이 없어 뺍니다. 같은 상태는 오늘과 같은 구간이었던 날, 아무 날은 앞날 수익률이 있는 모든 날입니다. 각각
        중앙값, 오른 비율, 하위 10%, 상위 10%를 냅니다.
      </p>
      <p>
        <strong className="text-ink">판정.</strong> 원형 블록 부트스트랩({runs.toLocaleString("ko-KR")}회, 덩어리 길이 max(h, 20)거래일,
        시드 고정)으로 중앙값(같은 상태) − 중앙값(아무 날)의 90% 구간을 냅니다. 0보다 위면 ▲ 높음, 아래면 ▼ 낮음, 0을 포함하면
        ― 구별 안 됨입니다. 다시 뽑은 이력에 같은 상태의 날이 30일 미만인 회차가 10%를 넘으면 표본 부족이고, 그때는 판정을
        쓰지 않습니다.
      </p>
      <p>
        <strong className="text-ink">겹침.</strong> 붙어 있는 날들은 앞날 기간이 겹쳐 서로 독립이 아닙니다. 그래서 날 수보다
        구간 수(두 날 사이가 {gap}거래일보다 멀면 새 구간)가 실제 표본 크기에 가깝습니다. 같은 상태의 날이 전체 날의 30% 이상이면
        구간 수 대신 비율을 적습니다.
      </p>
      <p>
        <strong className="text-ink">여러 번 비교.</strong> 상태 4개 × 기간 4개를 함께 보므로, 차이가 없어도 한두 칸은 우연히
        높음/낮음으로 나올 수 있습니다.
      </p>
      <p>
        <strong className="text-ink">가격 지수.</strong> {market.name}
        {market.market === "us" ? "은" : "는"} 배당을 뺀 가격 지수입니다. 배당을 더한 총수익보다
        수익률이 낮게 나오며, 같은 상태와 아무 날 모두 같은 지수로 견줍니다.
        {market.missing_checked
          ? market.missing_days.length > 0
            ? " 레이크에 없는 거래일은 건너뛴 채 거래일 순서로 셉니다."
            : ""
          : " S&P 500은 같은 원천에서 대조할 지수가 없어 빠진 거래일을 점검하지 않았습니다."}
      </p>
      {market.states.some((state) => state.bins.length > 0) && (
        <div>
          <p className="font-medium text-ink">구간 전체 표(상태였던 날 수)</p>
          <ul className="mt-1 space-y-1">
            {market.states
              .filter((state) => state.bins.length > 0)
              .map((state) => (
                <li key={state.key} className="break-keep">
                  <span className="text-ink">{state.name}</span>:{" "}
                  {state.bins
                    .map((bin) => `${bin.label} ${bin.days.toLocaleString("ko-KR")}일${bin.bin === state.bin ? "(오늘)" : ""}`)
                    .join(" · ")}
                </li>
              ))}
          </ul>
        </div>
      )}
      <p>과거 기준률이며 예측이 아닙니다.</p>
    </MethodNote>
  );
}

function Body({ market, method }: { market: BaseRateMarket; method: RegimeBaseRatesResponse["method"] }) {
  const missing = missingDays(market);
  const coverage = coverageParts(market, method);
  return (
    <div className="space-y-4">
      <DataState
        status="confirmed"
        asOf={asOfText(market, new Date().toISOString())}
        source={market.source}
        coverage={
          missing.length > 0
            ? {
                collected: market.n_days,
                expected: market.n_days + missing.length,
                missing,
                missingLabel: "레이크에 없는 거래일",
                note: "같은 원천의 다른 지수에는 있는 거래일인데 이 지수의 종가가 레이크에 없습니다. 그날은 건너뛴 채 계산했습니다.",
              }
            : undefined
        }
      />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" aria-label="오늘 상태">
        {market.states.map((state) => {
          const tile = tileOf(state);
          const tone = tile.tone as KpiTileProps["tone"];
          return <KpiTile key={state.key} label={tile.label} value={tile.value} tone={tone} baselines={tile.baselines} />;
        })}
      </div>
      <div className="card space-y-2" data-testid="base-rate-sentences">
        <div className="flex items-start gap-2">
          <ClaimTag kind="사실" />
          <div className="min-w-0 space-y-1.5 break-keep text-sm leading-6 text-ink">
            {market.sentences.map((sentence) => (
              <p key={sentence}>{sentence}</p>
            ))}
          </div>
        </div>
        <p className="text-xs text-ink-muted">{market.tail}</p>
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {market.states.map((state) => (
          <StateCard key={state.key} state={state} market={market} />
        ))}
      </div>
      <Method market={market} method={method} />
      {coverage && <CoverageLine label={coverage.label} covered={coverage.covered} unit={coverage.unit} extra={coverage.extra} />}
    </div>
  );
}

/** 절 3 — 조건부 기준률. 지역을 따른다: 한국은 코스피, 미국은 S&P 500. 앱 화면 전용이다(외부로 내보내지 않음). */
export default function BaseRates({ region }: { region: "kr" | "us" }) {
  const { data, isLoading, error, refetch } = useFetchRegimeBaseRatesQuery();
  const market = marketOf(data, region);
  const name = region === "kr" ? "코스피" : "S&P 500";

  let body: React.ReactNode;
  if (error) {
    body = (
      <div className="card">
        <ErrorState message="조건부 기준률을 불러오지 못했습니다" onRetry={refetch} />
      </div>
    );
  } else if (isLoading) {
    body = (
      <div className="card">
        <LoadingState label="조건부 기준률을 불러오는 중…" />
      </div>
    );
  } else if (!market) {
    body = (
      <div className="card" role="status">
        <EmptyState title="조건부 기준률이 아직 만들어지지 않았습니다" hint="정기 회차(21시) 뒤 다시 확인" />
      </div>
    );
  } else {
    body = <Body market={market} method={data?.method} />;
  }

  return (
    <section className="space-y-4" aria-labelledby="regime-base-rates" data-testid="regime-base-rates">
      <PanelHeader
        id="regime-base-rates"
        size="section"
        eyebrow={`조건부 기준률 · ${name}`}
        title={TITLE}
        subtitle={SUBTITLE}
        chips={market ? headerChips(market).map((label: string) => ({ label })) : undefined}
      />
      {body}
    </section>
  );
}
