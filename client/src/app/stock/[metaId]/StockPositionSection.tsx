"use client";

import React, { useId } from "react";

import {
  useFetchInsightStockPositionQuery,
  type InsightStockFlowRow,
  type InsightStockForeign,
  type InsightStockPosition,
  type InsightStockPrice,
  type InsightStockRatio,
  type InsightStockSplit,
} from "@/state/api";
import { DataState, DASH, MethodNote, PanelHeader, StreakBadge, fmtSignedRatio, josa, percentileText } from "@/components/info";
import type { PanelChip } from "@/components/info";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import { signClass } from "../../insight/format";
import {
  PER_RULE,
  answerState,
  dayText,
  flowAmount,
  flowUnits,
  flowsNote,
  holdingBaseline,
  holdingStateText,
  holdingText,
  pointText,
  priceBaseline,
  priceText,
  rangeText,
  ratioBaseline,
  ratioDaysLine,
  ratioStateText,
  ratioText,
  shareText,
  shortDetail,
  spanWords,
  splitStateText,
  windowLine,
} from "@/lib/stockPosition.mjs";

// Stock position card and investor flow columns for a domestic stock (spec 2026-12-11 §2·§3·§5). Every number and
// both conclusion sentences come from GET /insight/stock-position/{ticker}; this file only lays them out.

const NUM = "num text-table leading-5";
const POSITION_CHIPS: PanelChip[] = [{ label: "수정주가 · 배당 제외" }, { label: PER_RULE }];
const NOT_BUILT_HINT = "정기 회차(21시) 뒤 다시 확인해 주세요. 첫 계산이 끝나기 전에는 숫자를 채우지 않습니다.";

/** Layer 1 §3.4: one hue, deeper as the position rises. A position is a magnitude, never a gain or a loss. */
const barTint = (pctile: number) =>
  `color-mix(in srgb, var(--secondary) ${Math.round(35 + 0.65 * pctile)}%, var(--surface-raised))`;
/** Up/down colour only when the one-decimal text is not zero, so "0.0%" never reads as a gain. */
const changeClass = (value: number) =>
  Math.abs(value) < 0.0005 ? `${NUM} text-ink-secondary` : `${signClass(value)} text-table leading-5`;
/** A shown amount takes the up/down colour only when its text carries a sign. */
const signedTextClass = (text: string, value: number | null) =>
  text.startsWith("+") || text.startsWith("−") ? `${signClass(value)} text-table leading-5` : `${NUM} text-ink-secondary`;

function Missing({ label }: { label: string }) {
  return (
    <span className="text-table leading-5 text-ink-muted">
      <span aria-hidden>{DASH}</span>
      <span className="sr-only">{label}</span>
    </span>
  );
}

function Bar({ pctile }: { pctile: number }) {
  const clamped = Math.min(100, Math.max(0, pctile));
  return (
    <span aria-hidden className="block h-1.5 w-full max-w-[16rem] overflow-hidden rounded-full bg-raised">
      <span
        className="block h-full rounded-full"
        data-bar=""
        style={{ width: `${Math.max(clamped, 3)}%`, backgroundColor: barTint(clamped) }}
      />
    </span>
  );
}

function ReadingLine({ children }: { children: React.ReactNode }) {
  return (
    <p className="break-keep rounded-xl border border-edge bg-raised/30 px-4 py-2.5 text-meta leading-5 text-ink-secondary">
      <span className="mr-1 rounded bg-raised px-1.5 py-px font-medium text-ink-muted">읽는 법</span> {children}
    </p>
  );
}

// ---------------------------------------------------------------- 위치 카드 (§2)

function MetricRow({
  label,
  value,
  valueNote,
  children,
  testId,
}: {
  label: string;
  value: string;
  valueNote?: string;
  children: React.ReactNode;
  testId: string;
}) {
  return (
    <div
      role="group"
      aria-label={`${label} 위치`}
      data-row={testId}
      className="grid min-w-0 gap-x-4 gap-y-1.5 py-3 sm:grid-cols-[6.5rem_minmax(0,1fr)]"
    >
      <div className="flex min-w-0 items-baseline gap-2 sm:block">
        <p className="text-meta leading-5 text-ink-muted">{label}</p>
        {value === DASH ? (
          <p className="text-body leading-6 text-ink-muted">
            <span aria-hidden>{DASH}</span>
            <span className="sr-only">오늘 {label} 없음</span>
          </p>
        ) : (
          <p className="num text-body font-semibold leading-6 text-ink">
            <span className="whitespace-nowrap">{value}</span>
            {valueNote && <span className="text-meta font-normal text-ink-muted"> {valueNote}</span>}
          </p>
        )}
      </div>
      <div className="min-w-0 space-y-1.5">{children}</div>
    </div>
  );
}

function PriceFacts({ price }: { price: InsightStockPrice }) {
  const since = price.basis === "ten_years" ? "" : price.basis === "spac_merger" ? "합병 이후 " : "상장 이후 ";
  const range = `52주 최저 ${priceText(price.range52_low)} · 최고 ${priceText(price.range52_high)}${
    price.range52_since_origin ? (price.basis === "spac_merger" ? " · 합병 이후" : " · 상장 이후") : ""
  }`;
  return (
    <dl className="flex flex-wrap gap-x-4 gap-y-1 text-meta leading-5">
      <div className="flex items-baseline gap-1.5">
        <dt className="text-ink-muted">{since}고점 대비</dt>
        <dd>
          {price.from_high === null ? (
            <Missing label="고점 없음" />
          ) : (
            <span className={changeClass(price.from_high)}>{fmtSignedRatio(price.from_high, 1)}</span>
          )}
        </dd>
      </div>
      <div className="flex items-baseline gap-1.5" title={range}>
        <dt className="text-ink-muted">52주 범위</dt>
        <dd>
          {price.range52 === null ? (
            <Missing label="52주 최고와 최저가 같음" />
          ) : (
            <span className={`${NUM} text-ink`}>
              {rangeText(price.range52)}
              <span className="sr-only">, {range}</span>
            </span>
          )}
        </dd>
      </div>
      <div className="flex items-baseline gap-1.5">
        <dt className="text-ink-muted">1년 전 대비</dt>
        <dd>
          {price.chg_1y === null ? (
            <Missing label="상장 1년 미만" />
          ) : (
            <span className={changeClass(price.chg_1y)}>{fmtSignedRatio(price.chg_1y, 1)}</span>
          )}
        </dd>
      </div>
    </dl>
  );
}

/** The 1-year change above, split into earnings and PER, or one line on why it is not. */
function YearSplit({ split }: { split: InsightStockSplit | null | undefined }) {
  const why = splitStateText(split);
  if (why) {
    return (
      <p className="break-keep text-meta leading-5 text-ink-muted" data-split={split?.state}>
        {why}
      </p>
    );
  }
  if (!split || split.state !== "ok" || split.eps_chg === null || split.per_chg === null) return null;
  return (
    <div data-split="ok">
      <dl className="flex flex-wrap gap-x-4 gap-y-1 text-meta leading-5">
        <div className="flex items-baseline gap-1.5">
          <dt className="text-ink-muted">1년 변화를 나누면 주당 이익</dt>
          <dd>
            <span className={changeClass(split.eps_chg)}>{fmtSignedRatio(split.eps_chg, 1)}</span>
          </dd>
        </div>
        <div className="flex items-baseline gap-1.5">
          <dt className="text-ink-muted">PER</dt>
          <dd className="flex flex-wrap items-baseline gap-x-1.5">
            <span className={changeClass(split.per_chg)}>{fmtSignedRatio(split.per_chg, 1)}</span>
            <span className="num whitespace-nowrap text-meta leading-5 text-ink-muted">
              {ratioText("per", split.per_then)} → {ratioText("per", split.per_now)}
            </span>
          </dd>
        </div>
      </dl>
      <p className="break-keep text-meta leading-5 text-ink-secondary">
        {split.sentence} <span className="text-ink-muted">KRX가 PER에 쓰는 지난 사업연도 이익 기준입니다.</span>
      </p>
    </div>
  );
}

function PriceRow({ price, split }: { price: InsightStockPrice; split: InsightStockSplit | null | undefined }) {
  return (
    <MetricRow label="주가" value={priceText(price.close)} valueNote="종가" testId="price">
      {price.short || price.pctile === null ? (
        <p className="break-keep text-table leading-5 text-ink-secondary" data-short="">
          표본 부족 <span className="text-meta text-ink-muted">· {shortDetail(price)}</span>
        </p>
      ) : (
        <>
          <p className={`${NUM} text-ink`} title={`위치 ${price.pctile.toFixed(1)}`}>
            {spanWords(price)} {percentileText(price.pctile)}
          </p>
          <Bar pctile={price.pctile} />
          <p className="break-keep text-meta leading-5 text-ink-secondary">{priceBaseline(price)}</p>
        </>
      )}
      <PriceFacts price={price} />
      <YearSplit split={split} />
    </MetricRow>
  );
}

function RatioRow({ metric, ratio, price }: { metric: "per" | "pbr"; ratio: InsightStockRatio; price: InsightStockPrice }) {
  const label = metric === "per" ? "PER" : "PBR";
  if (ratio.state !== "ok" || ratio.pctile === null) {
    const why = ratioStateText(metric, ratio, price);
    return (
      <MetricRow label={label} value={ratioText(metric, ratio.value)} testId={metric}>
        <p className="break-keep text-table leading-5 text-ink-secondary" data-state={ratio.state}>
          {why.title}
        </p>
        {why.detail && <p className="break-keep text-meta leading-5 text-ink-muted">{why.detail}</p>}
      </MetricRow>
    );
  }
  return (
    <MetricRow label={label} value={ratioText(metric, ratio.value)} testId={metric}>
      <p className={`${NUM} break-keep text-ink`} title={`위치 ${ratio.pctile.toFixed(1)}`}>
        {ratioBaseline(metric, ratio, price.basis)}
      </p>
      <Bar pctile={ratio.pctile} />
      <p className="break-keep text-meta leading-5 text-ink-secondary">하위 5% 선 {ratioText(metric, ratio.p05)}</p>
    </MetricRow>
  );
}

function ForeignRow({ holding, price }: { holding: InsightStockForeign; price: InsightStockPrice }) {
  const why = holding.state === "ok" && holding.pctile !== null ? null : holdingStateText(holding, price);
  return (
    <MetricRow label="외국인 지분율" value={holdingText(holding.value)} testId="foreign">
      {why ? (
        <>
          <p className="break-keep text-table leading-5 text-ink-secondary" data-state={holding.state}>
            {why.title}
          </p>
          <p className="break-keep text-meta leading-5 text-ink-muted">{why.detail}</p>
        </>
      ) : (
        <>
          <p className={`${NUM} break-keep text-ink`} title={`위치 ${holding.pctile?.toFixed(1)}`}>
            {holdingBaseline(holding, price.basis)}
          </p>
          <Bar pctile={holding.pctile ?? 0} />
        </>
      )}
      {holding.value !== null && (
        <dl className="flex flex-wrap gap-x-4 gap-y-1 text-meta leading-5">
          {holding.p05 !== null && (
            <div className="flex items-baseline gap-1.5">
              <dt className="text-ink-muted">하위 5% 선</dt>
              <dd className={`${NUM} text-ink`}>{holdingText(holding.p05)}</dd>
            </div>
          )}
          <div className="flex items-baseline gap-1.5" title={holding.year_ago === null ? undefined : `1년 전 ${holdingText(holding.year_ago)}`}>
            <dt className="text-ink-muted">1년 전 대비</dt>
            <dd>
              {holding.chg_1y === null ? (
                <Missing label="1년 전 지분율 없음" />
              ) : (
                <span className={signedTextClass(pointText(holding.chg_1y), holding.chg_1y)}>{pointText(holding.chg_1y)}</span>
              )}
            </dd>
          </div>
        </dl>
      )}
    </MetricRow>
  );
}

const NOT_COLLECTED: InsightStockForeign = {
  state: "awaiting", value: null, pctile: null, median: null, p05: null, days: null, year_ago_date: null, year_ago: null, chg_1y: null,
};

function PositionCard({ report }: { report: InsightStockPosition }) {
  const titleId = useId();
  const { price, per, pbr } = report;
  const fundamentalAsOf = report.data_state.fundamental_as_of;
  const foreignAsOf = report.data_state.foreign_as_of;
  const more = [
    ...(fundamentalAsOf && fundamentalAsOf !== report.as_of
      ? [{ asOf: `${dayText(fundamentalAsOf, report.as_of)} 발표`, source: "KRX PER·PBR" }]
      : []),
    ...(foreignAsOf && foreignAsOf !== report.as_of
      ? [{ asOf: `${dayText(foreignAsOf, report.as_of)} 기준`, source: "KRX 외국인 보유" }]
      : []),
  ];
  const days = price && per && pbr ? [ratioDaysLine("per", per), ratioDaysLine("pbr", pbr)].filter(Boolean) : [];
  return (
    <section
      aria-labelledby={titleId}
      className={`card min-w-0 space-y-4 ${report.status === "ok" ? "" : "2xl:self-start"}`}
      data-testid="stock-position-card"
    >
      <PanelHeader
        id={titleId}
        size="section"
        eyebrow="10년 중 위치 · 주가·PER·PBR·외국인 지분율"
        title={report.sentence}
        claim={report.status === "ok" ? "사실" : undefined}
        chips={report.status === "ok" ? POSITION_CHIPS : report.tag ? [{ label: report.tag }] : undefined}
      />
      <DataState
        status={report.data_state.status}
        asOf={`${dayText(report.as_of, report.as_of)} 종가`}
        source={report.data_state.source}
        more={more}
        cadence={`${report.data_state.cadence} 갱신`}
      />
      {price && per && pbr && (
        <>
          <ReadingLine>
            막대는 지난 10년(상장이 늦으면 상장 이후) 가운데 오늘 값과 같거나 낮았던 날의 비율입니다. 주가는 수정주가로
            재고, PER·PBR은 적자나 자본 0 이하로 값이 없던 날을 빼고 잽니다.
          </ReadingLine>
          <div className="divide-y divide-edge">
            <PriceRow price={price} split={report.split} />
            <RatioRow metric="per" ratio={per} price={price} />
            <RatioRow metric="pbr" ratio={pbr} price={price} />
            <ForeignRow holding={report.foreign ?? NOT_COLLECTED} price={price} />
          </div>
          <section aria-label="커버리지" className="space-y-0.5 text-meta leading-5 text-ink-muted">
            <p className="break-keep">
              창 <span className="num text-ink-secondary">{windowLine(price, report.as_of)}</span>
              {days.length > 0 && <> · 값이 있는 날 {days.join(" · ")}</>}
            </p>
          </section>
        </>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- 수급 열 (§3)

function Amount({ value, unit }: { value: number | null; unit: Parameters<typeof flowAmount>[1] }) {
  if (value === null) return <Missing label="상장 전" />;
  const text = flowAmount(value, unit);
  return <span className={`${signedTextClass(text, value)} whitespace-nowrap`}>{text}</span>;
}

function Share({ value }: { value: number | null }) {
  if (value === null) return <Missing label="시총 없음" />;
  const text = shareText(value);
  return <span className={`${signedTextClass(text, value)} whitespace-nowrap`}>{text}</span>;
}

const FLOW_HEADS = [
  { key: "d1", label: "1일" },
  { key: "d5", label: "5일" },
  { key: "d20", label: "20일" },
] as const;

function FlowTable({ rows }: { rows: InsightStockFlowRow[] }) {
  const units = flowUnits(rows);
  return (
    <>
      <table className="hidden w-full max-w-2xl table-fixed sm:table" data-flow-table="">
        <caption className="sr-only">투자자별 순매수 — 1·5·20 기록일 합, 20일 합의 시총 대비, 같은 방향 연속 일수</caption>
        <colgroup>
          <col className="w-[4.5rem]" />
          <col />
          <col />
          <col />
          <col className="w-[6.5rem]" />
          <col className="w-[3.5rem]" />
        </colgroup>
        <thead>
          <tr className="border-b border-edge text-meta leading-5 text-ink-muted">
            <th scope="col" className="py-2 pr-2 text-left font-medium">
              투자자
            </th>
            {FLOW_HEADS.map((head) => (
              <th key={head.key} scope="col" className="px-2 py-2 text-right font-medium">
                {head.label}
              </th>
            ))}
            <th scope="col" className="px-2 py-2 text-right font-medium">
              20일 시총 대비
            </th>
            <th scope="col" className="py-2 pl-2 text-right font-medium">
              연속
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.investor} className="border-b border-edge last:border-0" data-investor={row.investor}>
              <th scope="row" className="py-2.5 pr-2 text-left text-table font-medium leading-5 text-ink">
                {row.name}
              </th>
              {FLOW_HEADS.map((head) => (
                <td key={head.key} className="px-2 py-2.5 text-right">
                  <Amount value={row[head.key]} unit={units[head.key]} />
                </td>
              ))}
              <td className="px-2 py-2.5 text-right">
                <Share value={row.pct20} />
              </td>
              <td className="py-2.5 pl-2 text-right">
                <StreakBadge days={row.streak} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <ul className="divide-y divide-edge sm:hidden" aria-label="투자자별 순매수" data-flow-list="">
        {rows.map((row) => (
          <li key={row.investor} className="py-3" data-investor={row.investor}>
            <div className="flex items-center justify-between gap-3">
              <span className="text-table font-medium leading-5 text-ink">{row.name}</span>
              <span className="flex items-center gap-1.5 text-meta leading-5 text-ink-muted">
                연속 <StreakBadge days={row.streak} />
              </span>
            </div>
            <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-2">
              {FLOW_HEADS.map((head) => (
                <div key={head.key} className="min-w-0">
                  <dt className="text-meta leading-5 text-ink-muted">{head.label}</dt>
                  <dd>
                    <Amount value={row[head.key]} unit={units[head.key]} />
                  </dd>
                </div>
              ))}
              <div className="min-w-0">
                <dt className="text-meta leading-5 text-ink-muted">20일 시총 대비</dt>
                <dd>
                  <Share value={row.pct20} />
                </dd>
              </div>
            </dl>
          </li>
        ))}
      </ul>
    </>
  );
}

function FlowsCard({ report }: { report: InsightStockPosition }) {
  const titleId = useId();
  const { flows } = report;
  const missing = report.flows_missing;
  const note = flowsNote(flows, missing);
  const chips: PanelChip[] = report.tag ? [{ label: report.tag }] : [];
  return (
    <section aria-labelledby={titleId} className="card min-w-0 space-y-4" data-testid="stock-flows-card">
      <PanelHeader
        id={titleId}
        size="section"
        eyebrow="투자자별 수급 · 1·5·20일"
        title={flows.sentence ?? "아직 이 종목의 수급 기록이 없습니다."}
        claim={flows.sentence ? "사실" : undefined}
        chips={chips}
      />
      <DataState
        status={report.data_state.status}
        asOf={`${dayText(flows.as_of, report.as_of)} 기준`}
        source={report.data_state.flows_source}
        cadence={`${report.data_state.cadence} 갱신`}
        coverage={
          missing.length > 0
            ? {
                collected: 20,
                expected: 20 + missing.length,
                period: "20일 합 구간",
                missing: missing.map((day) => dayText(day, flows.as_of)),
                missingLabel: "수급 미수집",
                note: "정규장 수급 스냅샷이 없는 날은 레이크가 비워 둡니다. 그날은 0으로 채우지 않고 건너뜁니다.",
              }
            : undefined
        }
      />
      <ReadingLine>
        1·5·20일은 수급이 기록된 최근 거래일 수입니다. 그날 거래하지 않은 투자자는 0으로 셉니다. ▲는 같은 방향 순매수가
        이어진 일수, ▼는 순매도가 이어진 일수입니다.
        {report.tag && ` ${report.tag}${josa(report.tag, "은/는")} 한국 시장 투자자 수급 탭의 종목 표에서는 빠지지만 여기서는 그대로 보입니다.`}
      </ReadingLine>
      <FlowTable rows={flows.rows} />
      {note && <p className="break-keep text-meta leading-5 text-ink-muted">{note}</p>}
    </section>
  );
}

// ---------------------------------------------------------------- 전체

function Method({ report }: { report: InsightStockPosition }) {
  return (
    <MethodNote title="방법·정의(위치·수급)">
      <ul className="list-disc space-y-2 pl-4 text-meta marker:text-ink-muted">
        {report.method.notes.map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
      <p className="text-meta text-ink-muted">
        계산 {report.calculation_version} · 국내 종목 {report.coverage.listed.toLocaleString("ko-KR")}개 중 위치를 낸 보통주{" "}
        {(report.coverage.common - report.coverage.short).toLocaleString("ko-KR")}개, 표본 부족{" "}
        {report.coverage.short.toLocaleString("ko-KR")}개, 우선주 {report.coverage.preferred}개·스팩 {report.coverage.spac}개 제외
      </p>
    </MethodNote>
  );
}

function StatusCard({ children }: { children: React.ReactNode }) {
  return (
    <section aria-label="투자자별 수급과 10년 중 위치" className="card min-w-0" data-testid="stock-position">
      <PanelHeader size="section" title="투자자별 수급 · 10년 중 위치" />
      {children}
    </section>
  );
}

/** Investor flows and the ten-year position of a domestic stock (spec 2026-12-11 §2·§3). */
export default function StockPositionSection({ ticker }: { ticker: string }) {
  const { currentData, error, isFetching, refetch } = useFetchInsightStockPositionQuery(ticker, { skip: !ticker });
  const state = answerState(currentData);

  if (!currentData && error) {
    return (
      <StatusCard>
        <ErrorState message="종목 위치·수급을 불러오지 못했습니다" onRetry={refetch} />
      </StatusCard>
    );
  }
  if (!currentData) {
    return (
      <StatusCard>
        <LoadingState label="종목 위치·수급을 불러오는 중…" />
      </StatusCard>
    );
  }
  if (state === "not_built") {
    return (
      <StatusCard>
        <div role="status">
          <EmptyState title="종목 위치·수급이 아직 만들어지지 않았습니다" hint={NOT_BUILT_HINT} />
        </div>
      </StatusCard>
    );
  }
  if (state === "unknown") {
    const asOf = typeof currentData.as_of === "string" ? currentData.as_of : null;
    return (
      <StatusCard>
        <div role="status">
          <EmptyState
            title="이 종목은 위치·수급을 계산하지 않았습니다"
            hint={`${asOf ? `기준일(${dayText(asOf, asOf)})에 ` : "기준일에 "}KRX 종목 시세가 없는 종목은 계산하지 않습니다.`}
          />
        </div>
      </StatusCard>
    );
  }
  const report = currentData as InsightStockPosition;
  return (
    <section
      aria-label="투자자별 수급과 10년 중 위치"
      aria-busy={isFetching}
      className="grid min-w-0 gap-4 2xl:grid-cols-2"
      data-testid="stock-position"
      data-state={state}
    >
      <FlowsCard report={report} />
      <PositionCard report={report} />
      <div className="min-w-0 2xl:col-span-2">
        <Method report={report} />
      </div>
    </section>
  );
}
