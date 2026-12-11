"use client";

import React, { useId, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  InsightFlowsBrief,
  InsightFlowsBriefInvestor,
  InsightFlowsBriefResponse,
  InsightFlowsBriefStock,
  InsightMarket,
  useFetchInsightFlowsBriefQuery,
  useFetchMetaDataQuery,
} from "@/state/api";
import {
  ChartFrame,
  ClaimTag,
  CoverageLine,
  DASH,
  DataState,
  KpiTile,
  MethodNote,
  PanelChip,
  PanelHeader,
  PercentileCell,
  Sparkline,
  StreakBadge,
  fmtKrw,
  krwAxis,
  krwUnitsFor,
  fmtMonthDay,
  fmtSignedRatio,
  percentileText,
  toneOf,
} from "@/components/info";
import TimeSeriesChart from "@/components/charts/TimeSeriesChart";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import { pushQuery } from "@/lib/urlQuery";
import { signClass } from "./format";

const INVESTORS: { id: InsightFlowsBriefInvestor; label: string }[] = [
  { id: "frgn", label: "외국인" },
  { id: "inst", label: "기관" },
  { id: "indiv", label: "개인" },
];
const MARKETS: { id: InsightMarket; label: string }[] = [
  { id: "KOSPI", label: "코스피" },
  { id: "KOSDAQ", label: "코스닥" },
];
type Sort = "sell" | "buy";
const SORTS: { id: Sort; label: string }[] = [
  { id: "sell", label: "순매도 큰 순" },
  { id: "buy", label: "순매수 큰 순" },
];
const DIRECTION = { buy: "순매수", sell: "순매도" } as const;
const FIRST_ROWS = 15;
/** Sessions compared against the rest of the year in the chart title (about three months). */
const PACE_WINDOW = 60;
const MISSING_REASON =
  "2026년 9월 14일 애프터마켓 도입 뒤로 투자자 수급은 정규장 15시 40분 스냅샷으로만 받습니다. 스냅샷을 받지 못한 날(수집 실패, 수능 같은 지연 폐장일)은 정규장 값을 다시 얻을 방법이 없어 비워 둡니다. 합계·연속 일수는 수급이 있는 거래일만 셉니다.";

/** A built brief. `{as_of: null}` (and anything without a date) means no brief has been built yet. */
const isBuilt = (value: InsightFlowsBriefResponse | undefined): value is InsightFlowsBrief =>
  typeof value?.as_of === "string" && value.as_of.length > 0;

const investorLabel = (id: InsightFlowsBriefInvestor) => INVESTORS.find((o) => o.id === id)?.label ?? id;
const marketOf = (id: InsightMarket) => MARKETS.find((o) => o.id === id) ?? MARKETS[0];

/** The chart's conclusion: the year's total and whether the last 60 sessions ran faster or slower than before. */
function cumulativeTitle(points: InsightFlowsBrief["cumulative_1y"], market: InsightMarket): string {
  const values = points.map((point) => point[market]).filter((value): value is number => Number.isFinite(value));
  if (values.length === 0) return `${marketOf(market).label} 1년 누적 추이`;
  const total = values[values.length - 1];
  const head = `${marketOf(market).label} 1년 누적 ${fmtKrw(total)}`;
  if (values.length <= PACE_WINDOW * 2) return head;
  const pivot = values[values.length - 1 - PACE_WINDOW];
  const recent = (total - pivot) / PACE_WINDOW;
  const before = (pivot - values[0]) / (values.length - 1 - PACE_WINDOW);
  if (recent === 0) return head;
  const side = recent > 0 ? "매수" : "매도";
  if (before !== 0 && Math.sign(recent) !== Math.sign(before)) return `${head} · 최근 3개월은 순${side}로 돌아섰습니다`;
  const ratio = before === 0 ? Infinity : Math.abs(recent) / Math.abs(before);
  if (ratio >= 1.5) return `${head} · 최근 3개월 들어 ${side}가 빨라졌습니다`;
  if (ratio <= 0.5) return `${head} · 최근 3개월 들어 ${side}가 느려졌습니다`;
  return `${head} · 최근 3개월도 비슷한 속도로 순${side}했습니다`;
}

/**
 * Null while the history holds no confirmed regime yet; the section then keeps its plain title.
 * The regime is confirmed three sessions late, so while the 5-day sum already points the other way the title
 * says so first — otherwise a "순매수 국면" headline sits over a red 5-day tile with nothing to reconcile them.
 */
const headline = ({ investor, market, regime }: InsightFlowsBrief) => {
  if (!regime.direction || regime.sessions === null) return null;
  const base = `${investorLabel(investor)}, ${marketOf(market).label}에서 ${regime.sessions}거래일째 ${DIRECTION[regime.direction]} 국면`;
  const flip = regime.pending_flip;
  return flip ? `${base} · 5일 합은 ${flip.days}거래일째 ${DIRECTION[flip.direction]}` : base;
};
const plainTitle = (investor: InsightFlowsBriefInvestor, market: InsightMarket) =>
  `${investorLabel(investor)} · ${marketOf(market).label} 투자자 수급`;

function chipsOf(brief: InsightFlowsBrief): PanelChip[] {
  const flip = brief.regime.pending_flip;
  return [
    { label: "단위 억·조원" },
    { label: "2006년부터" },
    { label: `정산 ${fmtMonthDay(brief.as_of)}` },
    ...(flip ? [{ label: `${DIRECTION[flip.direction]} 전환 대기 ${flip.days}/${flip.needed}일`, tone: "warn" as const }] : []),
  ];
}

const sumBaselines = (sum: InsightFlowsBrief["sums"]["d5"]) => [
  `3주체 매수대금 대비 ${fmtSignedRatio(sum.ratio)}`,
  `2006년 이후 ${percentileText(sum.pctile)}`,
  sum.vs_typical === null ? `평소 대비 ${DASH}` : `평소의 ${sum.vs_typical.toFixed(1)}배`,
];
const days = (value: number | null) => (value === null ? DASH : `${value.toLocaleString("ko-KR")}일`);

function Kpis({ brief }: { brief: InsightFlowsBrief }) {
  const { regime, sums } = brief;
  const direction = regime.direction ? DIRECTION[regime.direction] : null;
  const { history, survival } = regime;
  return (
    <div className="grid grid-cols-2 gap-2 sm:gap-3 xl:grid-cols-4">
      <KpiTile
        label="국면 지속"
        value={direction && regime.sessions !== null ? <>{regime.sessions}<span className="font-sans">거래일째 {direction}</span></> : DASH}
        tone={regime.direction === "buy" ? "gain" : regime.direction === "sell" ? "loss" : "neutral"}
        baselines={[
          `2006년 이후 중앙값 ${days(history.median)} · 길이 ${percentileText(history.pctile)}`,
          `끝난 국면 ${history.n.toLocaleString("ko-KR")}개 · 90%가 ${days(history.p90)} 이내 · 최장 ${days(history.max)}`,
        ]}
      />
      <KpiTile label="5일 순매수" value={fmtKrw(sums.d5.value)} tone={toneOf(sums.d5.value)} baselines={sumBaselines(sums.d5)} />
      <KpiTile label="20일 순매수" value={fmtKrw(sums.d20.value)} tone={toneOf(sums.d20.value)} baselines={sumBaselines(sums.d20)} />
      <KpiTile
        label={`국면이 ${survival.extra}거래일 더 갈 확률`}
        value={survival.p === null ? null : `${Math.round(survival.p * 100)}%`}
        insufficient={survival.p === null}
        baselines={
          direction && regime.sessions !== null
            ? [
                `2006년 이후 ${regime.sessions}거래일 이상 이어진 ${direction} 국면 ${survival.n.toLocaleString("ko-KR")}개 기준`,
                survival.p === null
                  ? "20개가 되지 않아 비율을 내지 않습니다"
                  : `그중 ${regime.sessions + survival.extra}거래일 이상 이어진 비율`,
              ]
            : ["확정된 국면이 아직 없습니다"]
        }
      />
    </div>
  );
}

function CumulativeChart({ brief }: { brief: InsightFlowsBrief }) {
  const points = brief.cumulative_1y;
  const selected = marketOf(brief.market);
  // The window starts a year back, so its first day keeps its year ("2025년 12월 3일").
  const day = (iso: string | undefined) => fmtMonthDay(iso, { relativeTo: brief.as_of });
  const first = day(points[0]?.date);
  const last = day(points[points.length - 1]?.date);
  // One unit on the axis: 조 once the line reaches 1조, otherwise 억 — never "−225.0조 … 0억" (design layer 2 §2).
  const largest = Math.max(0, ...points.map((point) => Math.abs(Number(point[selected.id] ?? 0))));
  return (
    <ChartFrame
      title={cumulativeTitle(points, brief.market)}
      reading={`${first}부터 ${investorLabel(brief.investor)}의 하루 순매수를 차례로 더한 선입니다. 선이 내려가면 순매도가, 올라가면 순매수가 쌓인 것이고 기울기가 가파를수록 속도가 빠릅니다. 두 시장은 규모가 달라 한 축에 그리지 않습니다 — 위에서 시장을 바꿔 보세요.`}
      source={`자료 ${brief.data_state.source} · ${first}~${last} · 수급 미수집일은 건너뜁니다`}
      n={`${points.length}거래일`}
    >
      {points.length < 2 ? (
        <p className="py-12 text-center text-meta text-ink-muted">누적 추이를 그릴 거래일이 부족합니다.</p>
      ) : (
        <TimeSeriesChart
          data={points}
          series={[{ key: selected.id, name: selected.label, color: "var(--chart-1)", strokeWidth: 2.5 }]}
          height={280}
          yFormatter={krwAxis(largest)}
          valueFormatter={fmtKrw}
          xFormatter={(date) => fmtMonthDay(date)}
          xLabelFormatter={day}
          baseline={0}
        />
      )}
    </ChartFrame>
  );
}

/** Running total of the daily values, so the line ends at the 20-day sum. A day without a row adds nothing. */
const accumulate = (values: (number | null)[]) => {
  if (values.every((value) => value === null)) return [];
  let total = 0;
  return values.map((value) => (total += value ?? 0));
};
const sparkLabel = (spark: (number | null)[]) => {
  const known = spark.filter((value): value is number => value !== null);
  const buys = known.filter((v) => v > 0).length;
  const sells = known.filter((v) => v < 0).length;
  const gaps = spark.length - known.length;
  return `${spark.length}거래일 누적 추이, 순매수한 날 ${buys}일·순매도한 날 ${sells}일${gaps ? `·수급 없는 날 ${gaps}일` : ""}`;
};
/** 5-day order for the chosen side; a stock without a 5-day value goes last either way. */
const byD5 = (sort: Sort) => (a: InsightFlowsBriefStock, b: InsightFlowsBriefStock) => {
  if (a.d5 === null || b.d5 === null) return Number(a.d5 === null) - Number(b.d5 === null) || a.ticker.localeCompare(b.ticker);
  return (sort === "sell" ? a.d5 - b.d5 : b.d5 - a.d5) || a.ticker.localeCompare(b.ticker);
};

function StockTable({ brief, sort }: { brief: InsightFlowsBrief; sort: Sort }) {
  const router = useRouter();
  const [expanded, setExpanded] = useState(false);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const tableId = useId();
  const listId = useId();
  // Brief rows carry tickers only; resolve meta_id through the cached meta list.
  const { data: metaData } = useFetchMetaDataQuery({});
  const tickerToMetaId = useMemo(() => {
    const map = new Map<string, number>();
    const rows = (metaData as { ticker: string; meta_id: number; iso_code?: string }[] | undefined) ?? [];
    for (const row of rows) if (row.iso_code === "KR") map.set(row.ticker, row.meta_id);
    return map;
  }, [metaData]);
  const rows = useMemo(() => [...brief.stocks.rows].sort(byD5(sort)), [brief.stocks.rows, sort]);
  const shown = expanded ? rows : rows.slice(0, FIRST_ROWS);
  const unit = krwUnitsFor(shown, ["d5", "d20"] as const);
  const investor = investorLabel(brief.investor);
  const market = marketOf(brief.market).label;
  const hrefFor = (row: InsightFlowsBriefStock) => {
    const metaId = tickerToMetaId.get(row.ticker);
    return metaId !== undefined ? `/stock/${metaId}` : `/stocksearch?q=${encodeURIComponent(row.name)}`;
  };
  // The whole row opens the stock; the name stays a real link for keyboard and screen readers.
  const openRow = (event: React.MouseEvent, row: InsightFlowsBriefStock) => {
    if ((event.target as HTMLElement).closest("a")) return;
    router.push(hrefFor(row));
  };
  const toggle = () => {
    if (expanded) requestAnimationFrame(() => headingRef.current?.scrollIntoView({ block: "start" }));
    setExpanded(!expanded);
  };
  const name = (row: InsightFlowsBriefStock) => (
    <span className="min-w-0">
      <Link prefetch={false} href={hrefFor(row)} className="break-keep break-words font-medium text-ink underline-offset-4 hover:underline">
        {row.name}
      </Link>
      <span className="num ml-1.5 text-meta text-ink-muted">{row.ticker}</span>
    </span>
  );
  const spark = (row: InsightFlowsBriefStock, width?: number) => (
    <Sparkline values={accumulate(row.spark)} label={sparkLabel(row.spark)} width={width} />
  );
  const position = (row: InsightFlowsBriefStock) => <PercentileCell value={row.pctile20} emptyLabel="이력 250거래일 미만" />;

  return (
    <section aria-labelledby={`${tableId}-title`} className="min-w-0 overflow-hidden rounded-2xl border border-edge bg-surface">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-edge px-4 py-4 sm:px-5">
        <div className="min-w-0">
          <h3 ref={headingRef} id={`${tableId}-title`} className="scroll-mt-24 font-semibold text-ink">
            {market} 종목별 {investor} 수급
          </h3>
          <p className="mt-1 text-meta text-ink-muted">5일 순매수 기준 정렬 · 종목을 누르면 상세 화면으로 이동합니다.</p>
        </div>
        <div role="group" aria-label="종목 정렬" className="flex gap-1.5">
          {SORTS.map((option) => (
            <button
              key={option.id}
              type="button"
              className="filter-chip"
              aria-pressed={sort === option.id}
              onClick={() => pushQuery({ flows_sort: option.id === "sell" ? null : option.id })}
            >
              {option.label}
            </button>
          ))}
        </div>
      </header>
      <p className="break-keep border-b border-edge bg-raised/30 px-4 py-2.5 text-meta leading-5 text-ink-secondary sm:px-5">
        <span className="mr-1.5 rounded bg-raised px-1.5 py-px text-meta font-medium text-ink-muted">읽는 법</span>
        5일·20일은 {investor} 순매수 금액입니다. 연속은 같은 방향으로 이어진 거래일 수(▲ 순매수, ▼ 순매도)이고, 20년 위치는
        20일 순매수를 시총으로 나눈 값이 그 종목의 과거 분포에서 어디쯤인지 보여 줍니다. 20일 추이는 일별 순매수를 차례로 더한
        선입니다.
      </p>
      {rows.length === 0 ? (
        <p className="px-5 py-12 text-center text-sm text-ink-muted">표에 올릴 종목이 없습니다.</p>
      ) : (
        <>
          <div className="hidden lg:block">
            <table className="w-full text-sm">
              <caption className="sr-only">
                {market} 시총 상위 {brief.stocks.universe}종목의 {investor} 수급, {SORTS.find((o) => o.id === sort)?.label}
              </caption>
              <thead className="text-meta text-ink-secondary">
                <tr className="border-b border-edge bg-raised/35">
                  <th scope="col" className="px-5 py-2.5 text-left font-medium">종목</th>
                  <th scope="col" className="px-3 py-2.5 text-right font-medium">5일</th>
                  <th scope="col" className="px-3 py-2.5 text-right font-medium">20일</th>
                  <th scope="col" className="px-3 py-2.5 text-right font-medium">연속</th>
                  <th scope="col" className="px-3 py-2.5 text-center font-medium">20년 위치</th>
                  <th scope="col" className="px-5 py-2.5 text-right font-medium">20일 추이</th>
                </tr>
              </thead>
              <tbody id={tableId} className="divide-y divide-edge">
                {shown.map((row) => (
                  <tr key={row.ticker} className="cursor-pointer transition-colors hover:bg-raised/40" onClick={(event) => openRow(event, row)}>
                    <td className="px-5 py-2.5">{name(row)}</td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right"><span className={signClass(row.d5)}>{fmtKrw(row.d5, unit.d5)}</span></td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right"><span className={signClass(row.d20)}>{fmtKrw(row.d20, unit.d20)}</span></td>
                    <td className="px-3 py-2.5 text-right"><StreakBadge days={row.streak} /></td>
                    <td className="px-3 py-2.5 text-center">{position(row)}</td>
                    <td className="px-5 py-2.5"><span className="flex justify-end">{spark(row)}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul id={listId} className="divide-y divide-edge lg:hidden" aria-label={`${market} 종목별 ${investor} 수급`}>
            {shown.map((row) => (
              <li key={row.ticker} className="cursor-pointer px-4 py-3 sm:px-5" onClick={(event) => openRow(event, row)}>
                <div className="flex items-center gap-2">
                  <div className="min-w-0 flex-1">{name(row)}</div>
                  {spark(row, 64)}
                  <span className="w-9 shrink-0 text-right"><StreakBadge days={row.streak} /></span>
                </div>
                <dl className="mt-2 grid grid-cols-3 gap-2 text-meta">
                  <div><dt className="text-meta text-ink-muted">5일</dt><dd className={`mt-0.5 ${signClass(row.d5)}`}>{fmtKrw(row.d5, unit.d5)}</dd></div>
                  <div><dt className="text-meta text-ink-muted">20일</dt><dd className={`mt-0.5 ${signClass(row.d20)}`}>{fmtKrw(row.d20, unit.d20)}</dd></div>
                  <div><dt className="text-meta text-ink-muted">20년 위치</dt><dd className="mt-0.5">{position(row)}</dd></div>
                </dl>
              </li>
            ))}
          </ul>
        </>
      )}
      <footer className="space-y-3 border-t border-edge px-4 py-3 sm:px-5">
        {rows.length > FIRST_ROWS && (
          <button
            type="button"
            className="btn-secondary w-full py-2 text-meta sm:w-auto"
            aria-expanded={expanded}
            aria-controls={`${tableId} ${listId}`}
            onClick={toggle}
          >
            {expanded ? "접기" : `더 보기 · ${rows.length - FIRST_ROWS}종목`}
          </button>
        )}
        <CoverageLine
          label="시총 상위"
          covered={brief.stocks.universe}
          unit="종목"
          share={brief.stocks.cap_share ?? undefined}
          shareLabel="시장 시총"
          extra="스팩·우선주 제외"
        />
      </footer>
    </section>
  );
}

function Method() {
  const term = (text: string) => <strong className="font-medium text-ink">{text}</strong>;
  return (
    <MethodNote>
      <ul className="list-disc space-y-2 pl-4 marker:text-ink-muted">
        <li>{term("국면")} — 5거래일 순매수 합의 부호가 같은 방향으로 3거래일 연속이면 그 방향의 국면으로 바뀝니다. 시작일은 그 3일 중 첫날이고, 지속은 시작일부터 오늘까지의 거래일 수입니다. 반대 부호가 1~2일째 이어지는 중이면 &lsquo;전환 대기&rsquo;로 표시합니다.</li>
        <li>{term("지속의 과거 분포")} — 2006년 이후 끝난 같은 시장·투자자 국면의 지속 일수입니다. &lsquo;길이 하위 44%&rsquo;는 끝난 국면 가운데 지속이 오늘 이하였던 비율이 44%라는 뜻입니다.</li>
        <li>{term("3거래일 더 갈 확률")} — 같은 방향으로 오늘만큼 이상 이어졌던 끝난 국면 가운데 3거래일 이상 더 이어진 비율입니다. 과거 빈도이며 예측이 아닙니다. 그런 국면이 20개가 되지 않으면 값을 내지 않고 &lsquo;표본 부족&rsquo;으로 씁니다.</li>
        <li>{term("정규화")} — 2026년 거래대금은 2025년의 약 세 배라, 원화 금액을 20년 분포에 그대로 대면 최근 값이 모두 &lsquo;역대급&rsquo;으로 나옵니다. 그래서 백분위와 &lsquo;평소&rsquo;는 같은 날 그 시장 3주체(외국인·기관·개인) 매수대금 합으로 나눈 비율로 재고, 화면에는 원화 금액을 함께 씁니다.</li>
        <li>{term("백분위")} — 2006년 이후 같은 시장·투자자의 정규화 5일(20일) 합 분포에서 오늘 값의 위치입니다. 부호를 포함하므로 &lsquo;하위&rsquo;는 순매도 쪽 끝, &lsquo;상위&rsquo;는 순매수 쪽 끝입니다.</li>
        <li>{term("평소")} — 직전 250거래일 동안 정규화 5일(20일) 합 절댓값의 중앙값입니다. &lsquo;평소의 2.1배&rsquo;는 오늘 크기가 그 중앙값의 2.1배라는 뜻입니다.</li>
        <li>{term("업종과 연속 종목 수")} — 업종은 최근 5거래일 종목별 순매수를 KRX 업종(최신 분류)으로 시장 안에서만 합합니다. 연속 종목 수는 시총 100억 이상 종목(스팩 제외) 가운데 같은 투자자의 연속 순매수·순매도가 3거래일 이상인 종목 수입니다.</li>
        <li>{term("종목 표")} — 그 시장 시총 상위 300종목이며 스팩과 우선주를 뺍니다. 20년 위치는 그 종목의 &lsquo;20일 순매수 ÷ 그날 시총&rsquo;이 2006년(또는 상장) 이후 분포에서 차지하는 백분위입니다. 이력이 250거래일 미만이면 &lsquo;—&rsquo;로 둡니다.</li>
        <li>{term("누적 차트 제목")} — 최근 60거래일의 하루 평균 순매수를 그 전 기간의 하루 평균과 비교합니다. 1.5배 이상이면 &lsquo;빨라졌습니다&rsquo;, 0.5배 이하면 &lsquo;느려졌습니다&rsquo;, 방향이 다르면 &lsquo;돌아섰습니다&rsquo;로 씁니다.</li>
        <li>{term("수급 미수집")} — {MISSING_REASON}</li>
        <li>{term("'—' 표시")} — 값이 없거나 계산할 수 없으면 0이 아니라 &lsquo;—&rsquo;로 둡니다.</li>
        <li>{term("범위")} — 장 마감 뒤 확정된 값만 씁니다. 장중 잠정 수급은 수집하지 않습니다. 문장은 관측과 과거 분포만 말하며 매수·매도를 권하지 않습니다.</li>
      </ul>
    </MethodNote>
  );
}

function BriefView({ brief, sort }: { brief: InsightFlowsBrief; sort: Sort }) {
  const sessions = brief.data_state.sessions_1y;
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <DataState
        status={brief.data_state.status}
        asOf={`${fmtMonthDay(brief.as_of)} 장 마감`}
        source={brief.data_state.source}
        cadence={`${brief.data_state.cadence} 갱신`}
        coverage={{
          period: "최근 1년",
          expected: sessions.expected,
          collected: sessions.collected,
          missing: sessions.missing.map((iso) => fmtMonthDay(iso, { relativeTo: brief.as_of })),
          missingLabel: "수급 미수집",
          note: MISSING_REASON,
        }}
      />
      <Kpis brief={brief} />
      {brief.sentences.length > 0 && (
        <section aria-label="규칙 요약" className="rounded-xl border border-edge bg-surface px-4 py-3 sm:px-5">
          <ul className="space-y-2">
            {brief.sentences.map((sentence) => (
              <li key={sentence} className="flex items-start gap-2.5 break-keep text-sm leading-6 text-ink">
                <span className="pt-[3px]"><ClaimTag kind="사실" /></span>
                <span className="min-w-0">{sentence}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <CumulativeChart brief={brief} />
      <StockTable key={`${brief.investor}-${brief.market}`} brief={brief} sort={sort} />
      <Method />
    </div>
  );
}

/** Investor flows in the eight devices: regime headline, data state, baselines, rule sentences, chart, stocks, method. */
const FlowsSection: React.FC = () => {
  const params = useSearchParams();
  const investor = INVESTORS.find((o) => o.id === params.get("investor"))?.id ?? "frgn";
  const market: InsightMarket = params.get("market") === "KOSDAQ" ? "KOSDAQ" : "KOSPI";
  const sort: Sort = params.get("flows_sort") === "buy" ? "buy" : "sell";
  const { data, currentData, isFetching, error, refetch } = useFetchInsightFlowsBriefQuery({ investor, market });
  // While another investor or market loads, the last brief stays on screen dimmed rather than a spinner flash.
  const brief = currentData ?? (isFetching ? data : undefined);
  const stale = brief !== undefined && brief !== currentData;
  const ready = isBuilt(brief) ? brief : undefined;

  const selectors = (
    <>
      <div role="group" aria-label="투자자" className="segmented-control">
        {INVESTORS.map((option) => (
          <button key={option.id} type="button" aria-pressed={investor === option.id} onClick={() => pushQuery({ investor: option.id })}>
            {option.label}
          </button>
        ))}
      </div>
      <div role="group" aria-label="시장" className="segmented-control">
        {MARKETS.map((option) => (
          <button key={option.id} type="button" aria-pressed={market === option.id} onClick={() => pushQuery({ market: option.id })}>
            {option.label}
          </button>
        ))}
      </div>
    </>
  );

  let body: React.ReactNode;
  if (!brief && error) {
    body = (
      <div className="card">
        <ErrorState message="투자자 수급을 불러오지 못했습니다" onRetry={refetch} />
      </div>
    );
  } else if (!brief) {
    body = <LoadingState label="투자자 수급을 불러오는 중…" />;
  } else if (!ready) {
    body = (
      <div className="card" role="status">
        <EmptyState
          title="수급 브리프가 아직 만들어지지 않았습니다"
          hint="매일 21시 정산 배치가 국면·기준값·종목 표를 계산합니다. 첫 계산이 끝나기 전에는 숫자를 채우지 않습니다."
        />
      </div>
    );
  } else {
    body = <BriefView brief={ready} sort={sort} />;
  }

  return (
    <div className="flex min-w-0 flex-col gap-5" aria-busy={isFetching} data-testid="flows-brief">
      <PanelHeader
        title={(ready && headline(ready)) || plainTitle(investor, market)}
        subtitle="국면 판정 · 지속 기간의 과거 분포 · 업종과 종목"
        chips={ready ? chipsOf(ready) : undefined}
        actions={selectors}
        busy={stale}
      />
      <div className={stale ? "pointer-events-none opacity-60 transition-opacity" : undefined}>{body}</div>
    </div>
  );
};

export default FlowsSection;
