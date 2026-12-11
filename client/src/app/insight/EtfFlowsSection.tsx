"use client";

import React, { useId } from "react";
import Link from "next/link";
import {
  InsightEtfFlows,
  InsightEtfFlowsBucket,
  InsightEtfFlowsGroup,
  InsightEtfFlowsResponse,
  InsightEtfFlowsTopRow,
  useFetchInsightEtfFlowsQuery,
} from "@/state/api";
import {
  ChartFrame,
  ClaimTag,
  CoverageLine,
  DataState,
  KpiTile,
  MethodNote,
  PanelChip,
  PanelHeader,
  PercentileCell,
  Sparkline,
  StreakBadge,
  fmtKrw,
  fmtKrwSize,
  fmtMonthDay,
  krwUnitFor,
  krwUnitsFor,
  fmtSignedRatio,
  percentileText,
  StatusIcon,
  toneOf,
  type KrwUnit,
} from "@/components/info";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import { accumulate, chartTitle, monthLabel, sparkLabel, weekSpan } from "@/lib/etfFlows.mjs";
import EtfWeeklyChart from "./EtfWeeklyChart";
import { signClass } from "./format";

// Spec 2026-12-10 kr-etf-weekly-flows §6: header, data state and six numbered sections. Every number comes from
// the report JSON; this file only formats and lays it out. Inflow wears --gains and outflow --losses (toneOf);
// buckets never get a colour of their own.

/** A built report. `{as_of: null}` (and anything without a date) means none has been built yet. */
const isBuilt = (value: InsightEtfFlowsResponse | undefined): value is InsightEtfFlows =>
  typeof value?.as_of === "string" && value.as_of.length > 0;

const READING_CHIP = "mr-1.5 rounded bg-raised px-1.5 py-px text-meta font-medium text-ink-muted";
const MIN_SAMPLE = 52;

const sinceYear = (report: InsightEtfFlows) => report.coverage.since.slice(0, 4);
const day = (report: InsightEtfFlows, iso: string | null | undefined) => fmtMonthDay(iso, { relativeTo: report.as_of });
const stockHref = (ticker: string) => `/stocksearch?q=${encodeURIComponent(ticker)}`;
const weeklyStreak = (weeks: number) => <StreakBadge days={weeks} upLabel="유입" downLabel="유출" unit="주" />;
const amount = (value: number | null, unit?: KrwUnit) => <span className={signClass(value)}>{fmtKrw(value, unit)}</span>;

function chipsOf(report: InsightEtfFlows): PanelChip[] {
  return [
    { label: "단위 억·조원" },
    { label: `${sinceYear(report)}년부터` },
    { label: "상장·폐지 포함" },
    { label: "주는 월~금" },
  ];
}

function SectionTitle({ id, children, note }: { id: string; children: React.ReactNode; note?: React.ReactNode }) {
  return (
    <div className="space-y-1">
      <h3 id={id} className="break-keep text-base font-semibold leading-snug text-ink">
        {children}
      </h3>
      {note && <p className="break-keep text-meta leading-5 text-ink-secondary">{note}</p>}
    </div>
  );
}

function Reading({ children }: { children: React.ReactNode }) {
  return (
    <p className="break-keep border-b border-edge bg-raised/30 px-4 py-2.5 text-meta leading-5 text-ink-secondary sm:px-5">
      <span className={READING_CHIP}>읽는 법</span>
      {children}
    </p>
  );
}

function Facts({ lines, label }: { lines: string[]; label: string }) {
  if (lines.length === 0) return null;
  return (
    <section aria-label={label} className="rounded-xl border border-edge bg-surface px-4 py-3 sm:px-5">
      <ul className="space-y-2">
        {lines.map((line) => (
          <li key={line} className="flex items-start gap-2.5 break-keep text-sm leading-6 text-ink">
            <span className="pt-[3px]">
              <ClaimTag kind="사실" />
            </span>
            <span className="min-w-0">{line}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

// ---------------------------------------------------------------- ① 지난주 요약

const rankLine = (report: InsightEtfFlows, key: "w1" | "w4" | "w13") =>
  `순자산 대비 ${fmtSignedRatio(report.total.ratio[key])} · ${sinceYear(report)}년 이후 ${percentileText(report.total.pctile[key])}`;

function Kpis({ report }: { report: InsightEtfFlows }) {
  const { total } = report;
  return (
    // The week's net flow concludes the section, so it stands above the row of supporting tiles.
    <div className="grid grid-cols-2 gap-2 sm:gap-3 xl:grid-cols-3">
      <div className="col-span-2 grid xl:col-span-3">
        <KpiTile hero label={`${report.week.word} 순유입`} value={fmtKrw(total.w1)} tone={toneOf(total.w1)} baselines={[rankLine(report, "w1")]} />
      </div>
      <KpiTile label="4주 누적" value={fmtKrw(total.w4)} tone={toneOf(total.w4)} baselines={[rankLine(report, "w4")]} />
      <KpiTile label="13주 누적" value={fmtKrw(total.w13)} tone={toneOf(total.w13)} baselines={[rankLine(report, "w13")]} />
      <div className="col-span-2 grid xl:col-span-1">
        <KpiTile
          label="순자산"
          value={fmtKrwSize(total.aum)}
          baselines={[
            `1년 전 ${fmtKrwSize(total.aum_1y)} · 순유입 ${fmtKrw(total.w52)} · 가격 효과 ${fmtKrw(total.price_effect)}`,
          ]}
        />
      </div>
    </div>
  );
}

function Summary({ report }: { report: InsightEtfFlows }) {
  const titleId = useId();
  const { partial, weekly } = report;
  const confirmed = weekly.filter((bar) => !bar.provisional);
  const first = confirmed[0];
  const lastBar = confirmed[confirmed.length - 1];
  return (
    <section aria-labelledby={titleId} className="flex min-w-0 flex-col gap-4">
      <SectionTitle id={titleId}>① {report.week.word} 요약</SectionTitle>
      <Kpis report={report} />
      <Facts label="규칙 요약" lines={[...report.sentences.streaks, ...report.sentences.reversals]} />
      <ChartFrame
        level={4}
        title={chartTitle(weekly)}
        reading={
          <>
            막대 하나가 한 주의 순유입입니다. 위는 유입, 아래는 유출입니다.
            {partial && " 빗금 막대는 아직 끝나지 않은 이번 주(잠정)입니다."} 막대를 가리키거나 누르면 그 주의 값이 보이고, 화살표
            키로도 고를 수 있습니다.
          </>
        }
        source={`자료 ${report.data_state.source} · ${first ? weekSpan(first.start, lastBar.end, report.as_of) : "—"} · 좌수 × NAV`}
        n={`${confirmed.length}주`}
      >
        <EtfWeeklyChart bars={weekly} asOf={report.as_of} />
      </ChartFrame>
      {partial && (
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-xl border border-edge bg-surface px-4 py-2.5 text-meta text-ink-secondary sm:px-5">
          <span className="inline-flex items-center gap-1 rounded-md border border-status-warn/50 bg-status-warn/10 px-1.5 py-px font-medium text-ink">
            <StatusIcon level="warn" size={12} />
            잠정
          </span>
          <span>
            이번 주 진행분({partial.sessions}거래일, 잠정) · {weekSpan(partial.start, partial.end, report.as_of)}
          </span>
          <span className="font-semibold">{amount(partial.flow)}</span>
          <span className="text-ink-muted">누적·연속·백분위에는 넣지 않습니다.</span>
        </p>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- ② 자산군별 흐름

function ratioCell(row: InsightEtfFlowsBucket) {
  const empty =
    row.ratio === null
      ? "그 전 주말 순자산 없음"
      : row.sample < MIN_SAMPLE
        ? `표본 ${row.sample}주, 52주 미만`
        : "그 전 주말 순자산 1,000억 미만";
  return (
    <span className="inline-flex items-center justify-end gap-2">
      <span className={`whitespace-nowrap ${signClass(row.ratio)}`}>{fmtSignedRatio(row.ratio)}</span>
      <PercentileCell value={row.pctile} emptyLabel={empty} />
    </span>
  );
}

const bucketSpark = (row: InsightEtfFlowsBucket, width?: number) => (
  <Sparkline values={accumulate(row.spark)} label={sparkLabel(row.spark)} width={width} />
);

function BucketTable({ report }: { report: InsightEtfFlows }) {
  const titleId = useId();
  const word = report.week.word;
  const header = ["자산군", word, "4주", "13주", "52주", "주간 비율과 백분위", "연속", "13주 누적 추이", "순자산"];
  const unit = krwUnitsFor(report.buckets, ["w1", "w4", "w13", "w52", "aum"] as const);
  return (
    <section aria-labelledby={titleId} className="flex min-w-0 flex-col gap-3">
      <SectionTitle id={titleId}>② 자산군별 흐름</SectionTitle>
      <div className="min-w-0 overflow-hidden rounded-2xl border border-edge bg-surface">
        <Reading>
          백분위는 {word} 순유입을 그 전 주말 순자산으로 나눈 값이 {sinceYear(report)}년 이후 같은 자산군의 주들 가운데
          어디인지입니다. 순자산과 ETF 수는 {day(report, report.week.end)} 기준입니다. 행 순서는 매주 같습니다.
        </Reading>
        <div className="hidden xl:block">
          <table className="w-full text-sm" data-testid="etf-bucket-table">
            <caption className="sr-only">자산군별 순유입, 고정 순서</caption>
            <thead className="text-meta text-ink-secondary">
              <tr className="border-b border-edge bg-raised/35">
                {header.map((label, index) => (
                  <th
                    key={label}
                    scope="col"
                    className={`whitespace-nowrap px-3 py-2.5 font-medium ${index === 0 ? "pl-5 text-left" : "text-right"} ${
                      index === header.length - 1 ? "pr-5" : ""
                    }`}
                  >
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-edge">
              {report.buckets.map((row) => (
                <tr key={row.id}>
                  <th scope="row" className="px-3 py-2.5 pl-5 text-left font-normal">
                    <span className="block break-keep font-medium text-ink">{row.label}</span>
                    <span className="num block text-meta text-ink-muted">ETF {row.etfs.toLocaleString("ko-KR")}개</span>
                  </th>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right">{amount(row.w1, unit.w1)}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right">{amount(row.w4, unit.w4)}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right">{amount(row.w13, unit.w13)}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right">{amount(row.w52, unit.w52)}</td>
                  <td className="px-3 py-2.5 text-right">{ratioCell(row)}</td>
                  <td className="px-3 py-2.5 text-right">{weeklyStreak(row.streak)}</td>
                  <td className="px-3 py-2.5">
                    <span className="flex justify-end">{bucketSpark(row)}</span>
                  </td>
                  <td className="num whitespace-nowrap px-3 py-2.5 pr-5 text-right text-ink">{fmtKrwSize(row.aum, unit.aum)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <ul className="divide-y divide-edge xl:hidden" aria-label="자산군별 흐름">
          {report.buckets.map((row) => (
            <li key={row.id} className="px-4 py-3 sm:px-5">
              <div className="flex items-center gap-2">
                <div className="min-w-0 flex-1">
                  <p className="break-keep font-medium text-ink">{row.label}</p>
                  <p className="num text-meta text-ink-muted">
                    ETF {row.etfs.toLocaleString("ko-KR")}개 · <span className="whitespace-nowrap">순자산 {fmtKrwSize(row.aum, unit.aum)}</span>
                  </p>
                </div>
                {bucketSpark(row, 64)}
                <span className="w-9 shrink-0 text-right">{weeklyStreak(row.streak)}</span>
              </div>
              <dl className="mt-2 grid grid-cols-2 gap-2 text-meta min-[380px]:grid-cols-4">
                {(
                  [
                    [word, row.w1, unit.w1],
                    ["4주", row.w4, unit.w4],
                    ["13주", row.w13, unit.w13],
                    ["52주", row.w52, unit.w52],
                  ] as const
                ).map(([label, value, columnUnit]) => (
                  <div key={label} className="min-w-0">
                    <dt className="text-meta text-ink-muted">{label}</dt>
                    <dd className="mt-0.5 whitespace-nowrap">{amount(value, columnUnit)}</dd>
                  </div>
                ))}
              </dl>
              <div className="mt-2 flex items-center justify-between gap-2 text-meta">
                <span className="text-meta text-ink-muted">주간 비율과 백분위</span>
                {ratioCell(row)}
              </div>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- ③ 많이 들어오고 나간 ETF

const EVENT = { listing: "신규 상장", delisting: "상장폐지" } as const;

function EtfName({ row, bucket }: { row: InsightEtfFlowsTopRow; bucket: string }) {
  return (
    <span className="block min-w-0">
      <Link
        prefetch={false}
        href={stockHref(row.ticker)}
        className="break-keep break-words font-medium text-ink underline-offset-4 hover:underline"
      >
        {row.name}
      </Link>{" "}
      <span className="num text-meta text-ink-muted">{row.ticker}</span>
      <span className="mt-0.5 block text-meta text-ink-muted">
        {bucket}
        {row.event && (
          <>
            {" "}
            <span className="ml-0.5 rounded border border-edge px-1 py-px text-meta text-ink-secondary">{EVENT[row.event]}</span>
          </>
        )}
      </span>
    </span>
  );
}

function TopTable({ report, side }: { report: InsightEtfFlows; side: "inflow" | "outflow" }) {
  const titleId = useId();
  const rows = report.top[side];
  const labels = Object.fromEntries(report.buckets.map((row) => [row.id, row.label])) as Record<string, string>;
  const word = report.week.word;
  const title = side === "inflow" ? `${word} 순유입 상위 ${rows.length}개` : `${word} 순유출 상위 ${rows.length}개`;
  const unit = krwUnitsFor(rows, ["w1", "w4"] as const);
  return (
    <div className="min-w-0 overflow-hidden rounded-2xl border border-edge bg-surface" role="region" aria-labelledby={titleId}>
      <h4 id={titleId} className="border-b border-edge px-4 py-3 text-sm font-semibold text-ink sm:px-5">
        {title}
      </h4>
      {rows.length === 0 ? (
        <p className="px-5 py-8 text-center text-sm text-ink-muted">해당하는 ETF가 없습니다.</p>
      ) : (
        <>
          <div className="hidden lg:block">
            <table className="w-full table-fixed text-sm" data-testid={`etf-top-${side}`}>
              {/* Fixed number columns, so the inflow and outflow tables line up when stacked. */}
              <colgroup>
                <col />
                <col className="w-32" />
                <col className="w-32" />
                <col className="w-32" />
                <col className="w-24" />
              </colgroup>
              <thead className="text-meta text-ink-secondary">
                <tr className="border-b border-edge bg-raised/35">
                  <th scope="col" className="px-3 py-2.5 pl-5 text-left font-medium">ETF</th>
                  <th scope="col" className="whitespace-nowrap px-3 py-2.5 text-right font-medium">{word}</th>
                  <th scope="col" className="whitespace-nowrap px-3 py-2.5 text-right font-medium">순자산 대비</th>
                  <th scope="col" className="whitespace-nowrap px-3 py-2.5 text-right font-medium">4주</th>
                  <th scope="col" className="whitespace-nowrap px-3 py-2.5 pr-5 text-right font-medium">연속</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-edge">
                {rows.map((row) => (
                  <tr key={row.ticker}>
                    <td className="px-3 py-2.5 pl-5">
                      <EtfName row={row} bucket={labels[row.bucket] ?? row.bucket} />
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right">{amount(row.w1, unit.w1)}</td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right">
                      <span className={signClass(row.ratio)}>{fmtSignedRatio(row.ratio)}</span>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right">{amount(row.w4, unit.w4)}</td>
                    <td className="px-3 py-2.5 pr-5 text-right">{weeklyStreak(row.streak)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="divide-y divide-edge lg:hidden" aria-label={title}>
            {rows.map((row) => (
              <li key={row.ticker} className="px-4 py-3 sm:px-5">
                <div className="flex items-start gap-2">
                  <div className="min-w-0 flex-1">
                    <EtfName row={row} bucket={labels[row.bucket] ?? row.bucket} />
                  </div>
                  <span className="w-9 shrink-0 pt-0.5 text-right">{weeklyStreak(row.streak)}</span>
                </div>
                <dl className="mt-2 grid grid-cols-3 gap-2 text-meta">
                  <div>
                    <dt className="text-meta text-ink-muted">{word}</dt>
                    <dd className="mt-0.5 whitespace-nowrap">{amount(row.w1, unit.w1)}</dd>
                  </div>
                  <div>
                    <dt className="text-meta text-ink-muted">순자산 대비</dt>
                    <dd className={`mt-0.5 whitespace-nowrap ${signClass(row.ratio)}`}>{fmtSignedRatio(row.ratio)}</dd>
                  </div>
                  <div>
                    <dt className="text-meta text-ink-muted">4주</dt>
                    <dd className="mt-0.5 whitespace-nowrap">{amount(row.w4, unit.w4)}</dd>
                  </div>
                </dl>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

function TopEtfs({ report }: { report: InsightEtfFlows }) {
  const titleId = useId();
  return (
    <section aria-labelledby={titleId} className="flex min-w-0 flex-col gap-3">
      <SectionTitle
        id={titleId}
        note={`${weekSpan(report.week.start, report.week.end, report.as_of)} 순유입 기준입니다. 순자산 대비는 그 전 주말 순자산으로 나눈 값이고, 그 주에 상장한 ETF는 '—'입니다. 이름을 누르면 종목 검색으로 갑니다.`}
      >
        ③ 많이 들어오고 나간 ETF
      </SectionTitle>
      <div className="grid min-w-0 gap-3 2xl:grid-cols-2">
        <TopTable report={report} side="inflow" />
        <TopTable report={report} side="outflow" />
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- ④ 레버리지·인버스 청산 진행도

function Peak({ report, row }: { report: InsightEtfFlows; row: InsightEtfFlowsGroup }) {
  if (row.peak_change === null) return <span className="text-ink-muted">—</span>;
  return (
    <span className="inline-flex flex-col items-end">
      <span className="num whitespace-nowrap text-ink">{fmtSignedRatio(row.peak_change, 1)}</span>
      <span className="whitespace-nowrap text-meta text-ink-muted">고점 {day(report, row.peak_date)}</span>
    </span>
  );
}

function LeverageTable({ report }: { report: InsightEtfFlows }) {
  const titleId = useId();
  const word = report.week.word;
  const header = ["묶음", "순자산", word, "4주", "13주", "52주 고점 대비", "연속"];
  const unit = krwUnitsFor(report.leverage, ["aum", "w1", "w4", "w13"] as const);
  const sentence = report.sentences.leverage;
  return (
    <section aria-labelledby={titleId} className="flex min-w-0 flex-col gap-3">
      <SectionTitle id={titleId}>④ 레버리지·인버스 청산 진행도</SectionTitle>
      {sentence && <Facts label="청산 진행도 요약" lines={[sentence]} />}
      <div className="min-w-0 overflow-hidden rounded-2xl border border-edge bg-surface">
        <Reading>
          고점 대비는 좌수를 오늘 NAV로 환산한 규모의 52주 고점과 비교한 값입니다({day(report, report.as_of)} 기준). 가격이
          아니라 설정·환매만 반영합니다. 순자산과 흐름은 {day(report, report.week.end)}까지입니다.
        </Reading>
        <div className="hidden xl:block">
          <table className="w-full text-sm" data-testid="etf-leverage-table">
            <thead className="text-meta text-ink-secondary">
              <tr className="border-b border-edge bg-raised/35">
                {header.map((label, index) => (
                  <th
                    key={label}
                    scope="col"
                    className={`whitespace-nowrap px-3 py-2.5 font-medium ${index === 0 ? "pl-5 text-left" : "text-right"} ${
                      index === header.length - 1 ? "pr-5" : ""
                    }`}
                  >
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-edge">
              {report.leverage.map((row) => (
                <tr key={row.id}>
                  <th scope="row" className="max-w-[22rem] px-3 py-2.5 pl-5 text-left font-normal">
                    <span className="block break-keep font-medium text-ink">{row.label}</span>
                    <span className="block break-keep text-meta text-ink-muted">
                      {row.examples.length ? row.examples.join(" · ") : "상장 ETF 없음"}
                    </span>
                  </th>
                  <td className="num whitespace-nowrap px-3 py-2.5 text-right text-ink">{fmtKrwSize(row.aum, unit.aum)}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right">{amount(row.w1, unit.w1)}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right">{amount(row.w4, unit.w4)}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right">{amount(row.w13, unit.w13)}</td>
                  <td className="px-3 py-2.5 text-right">
                    <Peak report={report} row={row} />
                  </td>
                  <td className="px-3 py-2.5 pr-5 text-right">{weeklyStreak(row.streak)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <ul className="divide-y divide-edge xl:hidden" aria-label="레버리지·인버스 묶음">
          {report.leverage.map((row) => (
            <li key={row.id} className="px-4 py-3 sm:px-5">
              <div className="flex items-start gap-2">
                <div className="min-w-0 flex-1">
                  <p className="break-keep font-medium text-ink">{row.label}</p>
                  <p className="break-keep text-meta text-ink-muted">
                    {row.examples.length ? row.examples.join(" · ") : "상장 ETF 없음"}
                  </p>
                </div>
                <Peak report={report} row={row} />
              </div>
              <dl className="mt-2 grid grid-cols-2 gap-2 text-meta min-[380px]:grid-cols-4">
                <div className="min-w-0">
                  <dt className="text-meta text-ink-muted">순자산</dt>
                  <dd className="num mt-0.5 whitespace-nowrap text-ink">{fmtKrwSize(row.aum, unit.aum)}</dd>
                </div>
                {(
                  [
                    [word, row.w1, unit.w1],
                    ["4주", row.w4, unit.w4],
                    ["13주", row.w13, unit.w13],
                  ] as const
                ).map(([label, value, columnUnit]) => (
                  <div key={label} className="min-w-0">
                    <dt className="text-meta text-ink-muted">{label}</dt>
                    <dd className="mt-0.5 whitespace-nowrap">{amount(value, columnUnit)}</dd>
                  </div>
                ))}
              </dl>
              <p className="mt-1.5 flex items-center justify-between text-meta">
                <span className="text-meta text-ink-muted">연속</span>
                {weeklyStreak(row.streak)}
              </p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- ⑤ 다음에 볼 것

function Maturing({ report }: { report: InsightEtfFlows }) {
  const titleId = useId();
  const rows = report.maturing;
  const total = rows.reduce((sum, row) => sum + (row.aum ?? 0), 0);
  const aumUnit = krwUnitFor(rows.map((row) => row.aum));
  return (
    <section aria-labelledby={titleId} className="flex min-w-0 flex-col gap-3">
      <SectionTitle id={titleId} note="만기 때 남은 순자산이 환매로 잡혀 채권형 유출로 보입니다.">
        ⑤ 다음에 볼 것 · 이번 달과 다음 달 만기 채권 ETF
      </SectionTitle>
      <div className="min-w-0 overflow-hidden rounded-2xl border border-edge bg-surface">
        {rows.length === 0 ? (
          <p className="px-5 py-6 text-center text-sm text-ink-muted">이번 달과 다음 달에 만기가 오는 채권 ETF가 없습니다.</p>
        ) : (
          <>
            <ul className="divide-y divide-edge" aria-label="만기가 다가온 채권 ETF">
              {rows.map((row) => (
                <li key={row.ticker} className="flex items-center gap-3 px-4 py-2.5 text-sm sm:px-5">
                  <Link
                    prefetch={false}
                    href={stockHref(row.ticker)}
                    className="min-w-0 flex-1 break-keep font-medium text-ink underline-offset-4 hover:underline"
                  >
                    {row.name}
                  </Link>
                  <span className="shrink-0 whitespace-nowrap text-meta text-ink-secondary">만기 {monthLabel(row.month, report.as_of)}</span>
                  <span className="num w-20 shrink-0 text-right text-ink">{fmtKrwSize(row.aum, aumUnit)}</span>
                </li>
              ))}
            </ul>
            <p className="border-t border-edge px-4 py-2.5 text-meta text-ink-muted sm:px-5">
              <span className="num text-ink-secondary">{rows.length}</span>개 · 순자산 합{" "}
              <span className="num text-ink-secondary">{fmtKrwSize(total)}</span> · {day(report, report.as_of)} 기준
            </p>
          </>
        )}
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- ⑥ 방법·정의·커버리지

function Method({ report }: { report: InsightEtfFlows }) {
  const titleId = useId();
  const { coverage } = report;
  const since = sinceYear(report);
  const term = (text: string) => <strong className="font-medium text-ink">{text}</strong>;
  return (
    <section aria-labelledby={titleId} className="flex min-w-0 flex-col gap-3">
      <SectionTitle id={titleId}>⑥ 방법·정의·커버리지</SectionTitle>
      <div className="space-y-1 rounded-xl border border-edge bg-surface px-4 py-3 sm:px-5">
        <CoverageLine
          label="상장"
          covered={coverage.listed}
          unit={coverage.unclassified === 0 ? "개 모두 분류(기타 0)" : `개 중 기타 ${coverage.unclassified}개`}
          extra={`${since}년 이후 신규 상장 ${coverage.listings.toLocaleString("ko-KR")}건·상장폐지 ${coverage.delistings.toLocaleString("ko-KR")}건 반영 · 분할 방어 ${coverage.split_guard.toLocaleString("ko-KR")}건`}
          warning={coverage.unclassified > 0 ? "분류하지 못한 ETF는 자산군 표에 들어가지 않았습니다." : undefined}
        />
        <CoverageLine
          label="NAV 없는 날"
          covered={coverage.nav_missing}
          unit="건 제외"
          extra={coverage.prices_without_meta > 0 ? `상장 정보 없는 시세 ${coverage.prices_without_meta.toLocaleString("ko-KR")}건 제외` : undefined}
        />
      </div>
      <MethodNote>
        <ul className="list-disc space-y-2 pl-4 marker:text-ink-muted">
          <li>{term("순유입")} — 하루 순유입은 (그날 상장좌수 − 전날 상장좌수) × 그날 NAV입니다. 순자산은 상장좌수 × NAV입니다. 거래소 순자산총액 열은 2026년 7월 29일부터 비어 있어 쓰지 않고, 분배금 날 바뀌는 조정계수로 좌수를 고치지도 않습니다.</li>
          <li>{term("신규 상장")} — 상장 첫날의 좌수 × NAV 전체를 설정(유입)으로 셉니다. {day(report, coverage.since)}에 이미 있던 ETF는 상장으로 세지 않습니다.</li>
          <li>{term("상장폐지·만기")} — 마지막 날의 순자산을 다음 거래일의 환매(유출)로 셉니다.</li>
          <li>{term("분할 방어")} — 하루에 좌수가 1.8배 이상이 되고 NAV가 0.6배 이하가 되면(또는 그 반대) 분할·병합으로 보고 그날 흐름을 0으로 둡니다. 건수는 위 커버리지에 적습니다.</li>
          <li>{term("주와 보고 주")} — 주는 월~금입니다. 보고 주는 마지막으로 끝난 주입니다. 금요일 자료가 들어오면 그 주, 아니면 그 전 주이고, 금요일이 휴장인 주는 다음 주 첫 거래일 자료가 들어와야 끝납니다. 진행 중인 주는 빗금 막대와 &lsquo;이번 주 진행분&rsquo; 한 줄에만 나오고 누적·연속·백분위에는 넣지 않습니다.</li>
          <li>{term("자산군")} — 각 ETF의 최신 이름과 기초지수로 전체 이력을 나눕니다. 레버리지 → 인버스 → 금리·단기자금 → 혼합 → 채권(해외 낱말이 있으면 해외 채권) → 원자재 → 통화 → 리츠 → 해외 주식 → 시장 대표 순으로 처음 맞는 규칙을 쓰고, 남는 것은 업종·테마입니다. 시장 대표는 기초지수가 코스피 200·코스닥 150·코스피·코스닥·KRX 300 같은 시장 지수와 정확히 같거나 코스피 200·코스닥 150 커버드콜인 ETF입니다.</li>
          <li>{term("누적")} — 보고 주까지 1주·4주·13주·52주 순유입의 합입니다.</li>
          <li>{term("비율과 백분위")} — 비율은 순유입 ÷ 창 직전 주말 순자산입니다. 백분위는 {since}년 이후 같은 대상의 같은 창 비율 가운데 이번 값의 위치이고, 직전 주말 순자산이 1,000억 이상인 주만 셉니다(작은 바탕의 수백 % 잡음을 막기 위해). 보고 주는 분포에서 빼고, 표본이 52주 미만이면 &lsquo;—&rsquo;입니다.</li>
          <li>{term("연속")} — 보고 주부터 거꾸로 같은 방향이 이어진 주 수입니다(▲ 유입, ▼ 유출). 흐름이 0인 주에서 끊깁니다.</li>
          <li>{term("가격 효과")} — 52주 순자산 변화에서 같은 기간 순유입 합을 뺀 나머지입니다. 분배금도 여기에 들어갑니다.</li>
          <li>{term("레버리지·인버스 묶음")} — 기초지수 이름에서 공백·&lsquo;F-&rsquo;·&lsquo;선물&rsquo;·&lsquo;지수&rsquo;를 지운 뒤 코스피200·코스닥150과 같은지로 나눕니다. 이름에 &lsquo;단일종목&rsquo;이 있는 레버리지는 따로 묶습니다.</li>
          <li>{term("청산 진행도")} — 묶음의 좌수를 오늘 NAV로 환산한 규모(Σ 좌수 × 오늘 NAV, 그 전에 상장폐지된 ETF는 마지막 NAV)가 최근 52주 고점보다 얼마나 적은지입니다. 가격 변화를 빼고 설정·환매만 봅니다. 고점보다 5% 미만으로 줄었으면 문장에서 &lsquo;고점 근처&rsquo;라고 씁니다.</li>
          <li>{term("만기형 채권 ETF")} — 상장 중인 ETF 가운데 이름의 &lsquo;YY-MM&rsquo;(앞뒤가 숫자가 아님)이 이번 달이나 다음 달인 것입니다. &lsquo;12월자동연장&rsquo; 같은 이름은 만기형이 아닙니다.</li>
          <li>{term("문장")} — 계산한 숫자로 만든 문장만 씁니다(&lsquo;사실&rsquo;). 원인 해석이나 매수·매도 권유는 하지 않습니다.</li>
          <li>{term("'—' 표시")} — 값이 없거나 계산할 수 없으면 0이 아니라 &lsquo;—&rsquo;로 둡니다.</li>
        </ul>
      </MethodNote>
    </section>
  );
}

// ---------------------------------------------------------------- 전체

function ReportView({ report }: { report: InsightEtfFlows }) {
  const partial = report.partial;
  return (
    <div className="flex min-w-0 flex-col gap-8">
      <DataState
        status={report.data_state.status}
        asOf={`${day(report, report.week.end)} 주간`}
        provisional={partial ? `${day(report, partial.end)}까지(이번 주 ${partial.sessions}거래일)` : undefined}
        source={report.data_state.source}
        cadence={`${report.data_state.cadence} 갱신`}
      />
      <Summary report={report} />
      <BucketTable report={report} />
      <TopEtfs report={report} />
      <LeverageTable report={report} />
      <Maturing report={report} />
      <Method report={report} />
    </div>
  );
}

/** Korean ETF weekly flows (spec 2026-12-10 kr-etf-weekly-flows §6). */
const EtfFlowsSection: React.FC = () => {
  const { data, isFetching, error, refetch } = useFetchInsightEtfFlowsQuery();
  const report = isBuilt(data) ? data : undefined;

  let body: React.ReactNode;
  if (!data && error) {
    body = (
      <div className="card">
        <ErrorState message="ETF 자금흐름을 불러오지 못했습니다" onRetry={refetch} />
      </div>
    );
  } else if (!data) {
    body = <LoadingState label="ETF 자금흐름을 불러오는 중…" />;
  } else if (!report) {
    body = (
      <div className="card" role="status">
        <EmptyState
          title="ETF 자금흐름이 아직 만들어지지 않았습니다"
          hint="정기 회차(21시) 뒤 다시 확인해 주세요. 첫 계산이 끝나기 전에는 숫자를 채우지 않습니다."
        />
      </div>
    );
  } else {
    body = <ReportView report={report} />;
  }

  return (
    <div className="flex min-w-0 flex-col gap-5" aria-busy={isFetching} data-testid="etf-flows">
      <PanelHeader
        title={report ? report.sentences.headline : "국내 ETF 자금흐름"}
        claim={report ? "사실" : undefined}
        subtitle={
          report
            ? `국내 상장 ETF ${report.coverage.listed.toLocaleString("ko-KR")}개의 설정·환매를 자산군별로 봅니다.`
            : "국내 상장 ETF의 설정·환매를 자산군별로 봅니다."
        }
        chips={report ? chipsOf(report) : undefined}
      />
      {body}
    </div>
  );
};

export default EtfFlowsSection;
