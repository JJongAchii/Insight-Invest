"use client";

import React, { useId, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowDown, ArrowUp, ChevronDown } from "lucide-react";
import {
  InsightIndexPosition,
  InsightIndexPositionGroup,
  InsightIndexPositionResponse,
  InsightIndexPositionRow,
  useFetchInsightIndexPositionQuery,
  useFetchMarketGroupsQuery,
} from "@/state/api";
import {
  ClaimTag,
  DASH,
  DataState,
  MethodNote,
  PanelChip,
  PanelHeader,
  fmtMonthDay,
  fmtSignedRatio,
  percentileText,
} from "@/components/info";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import { pushQuery } from "@/lib/urlQuery";
import {
  COLUMNS,
  DEFAULT_SORT,
  GROUP_PARAM,
  columnWidth,
  firstSort,
  groupParam,
  levelText,
  nextSort,
  rangeText,
  sampleLabel,
  sectorHref,
  sectorIds,
  selectedGroups,
  sortRows,
  sortWords,
  sparkLayout,
  toggleGroup,
} from "@/lib/indexPosition.mjs";
import { signClass } from "./format";

// Spec 2026-12-11 index-stock-position §1: the long-run position of every KRX index, in groups. Every number and
// sentence comes from the report JSON (GET /insight/index-position); this file only picks, sorts and lays it out.
// Signed changes wear the up/down colours; the position is a magnitude in one hue (secondary), never up/down.

type Report = InsightIndexPosition;
type Row = InsightIndexPositionRow;
type Group = InsightIndexPositionGroup;
type SortKey = (typeof COLUMNS)[number]["key"];
type Sort = { key: SortKey; dir: "asc" | "desc" };
type SectorIds = { KOSPI?: Map<string, string>; KOSDAQ?: Map<string, string> };

/** A built report. `{as_of: null}` (and anything without a date) means none has been built yet. */
const isBuilt = (value: InsightIndexPositionResponse | undefined): value is Report =>
  typeof value?.as_of === "string" && value.as_of.length > 0;

const CHIPS: PanelChip[] = [{ label: "가격 지수(배당 제외)" }, { label: "발표일 전 시세 제외" }, { label: "종가 기준" }];
// Layer 2 type steps in px (meta 12, table 13, sentence 15): the app's root is 14px (html text-sm), so Tailwind's
// extra-small step would render at 10.5px.
const NUM = "num text-[13px] leading-5";

const day = (asOf: string, iso: string | null | undefined) => fmtMonthDay(iso, { relativeTo: asOf });
const changeText = (value: number | null) => fmtSignedRatio(value, 1);
/** Up/down colour only when the one-decimal text is not zero, so "0.0%" never reads as a gain. */
const changeClass = (value: number) => (Math.abs(value) < 0.0005 ? `${NUM} text-ink-secondary` : `${signClass(value)} text-[13px] leading-5`);
/** Layer 1 §3.4: one hue, deeper as the position rises. */
const barTint = (pctile: number) =>
  `color-mix(in srgb, var(--secondary) ${Math.round(35 + 0.65 * pctile)}%, var(--surface-raised))`;
const baseline = (row: Row) => `10년 중앙값 ${levelText(row.median)} · 하위 5% 선 ${levelText(row.p05)}`;
const toTop = () => window.scrollTo({ top: 0 });

function yearAgoMissing(row: Row, asOf: string) {
  const back = new Date(`${asOf}T00:00:00Z`);
  back.setUTCDate(back.getUTCDate() - 365);
  return row.launch > back.toISOString().slice(0, 10) ? "발표 1년 미만" : "1년 전 종가 없음";
}

function Missing({ label }: { label?: string }) {
  return (
    <span className="text-[13px] leading-5 text-ink-muted">
      <span aria-hidden>{DASH}</span>
      {label && <span className="sr-only">{label}</span>}
    </span>
  );
}

function Change({ value, missing }: { value: number | null; missing?: string }) {
  if (value === null) return <Missing label={missing} />;
  return <span className={changeClass(value)}>{changeText(value)}</span>;
}

function Position({ row }: { row: Row }) {
  if (row.pctile === null) {
    return (
      <span className="block break-keep text-[13px] leading-5 text-ink-secondary" data-short="">
        표본 부족
        <span className="sr-only">: 창 {row.years}년, 3년이 안 돼 10년 중 위치를 내지 않음</span>
      </span>
    );
  }
  const pctile = Math.min(100, Math.max(0, row.pctile));
  return (
    <span className="flex w-full flex-col gap-1" title={`10년 중 위치 ${pctile.toFixed(1)} · ${baseline(row)}`}>
      <span className={`${NUM} whitespace-nowrap text-ink`}>{percentileText(pctile)}</span>
      <span aria-hidden className="block h-1.5 w-full overflow-hidden rounded-full bg-raised">
        <span
          className="block h-full rounded-full"
          data-bar=""
          style={{ width: `${Math.max(pctile, 3)}%`, backgroundColor: barTint(pctile) }}
        />
      </span>
      <span className="sr-only">, {baseline(row)}</span>
    </span>
  );
}

function Range52({ row }: { row: Row }) {
  if (row.range52 === null) return <Missing label="52주 최고와 최저가 같음" />;
  const where = Math.min(1, Math.max(0, row.range52));
  const span = `52주 최저 ${levelText(row.range52_low)} · 최고 ${levelText(row.range52_high)}${
    row.range52_since_launch ? " · 발표 이후" : ""
  }`;
  return (
    <span className="flex w-full flex-col gap-1" title={span}>
      <span className={`${NUM} text-ink`}>{rangeText(where)}</span>
      <span aria-hidden className="relative block h-1.5 w-full rounded-full bg-raised">
        <span
          className="absolute top-1/2 h-2.5 w-0.5 -translate-y-1/2 rounded-full bg-ink-secondary"
          style={{ left: `calc(${where * 100}% - 1px)` }}
        />
      </span>
      <span className="sr-only">, {span}</span>
    </span>
  );
}

function trendLabel(row: Row, asOf: string) {
  return (
    `추세: ${day(asOf, row.first_date)} ${levelText(row.first)}부터 ${changeText(row.chg_window)}, ` +
    `최고 ${levelText(row.high)}(${day(asOf, row.high_date)}), 최저 ${levelText(row.low)}(${day(asOf, row.low_date)})`
  );
}

/** One series of month-end closes; the filled dot is the window's high, the hollow dot its low. */
function Trend({ row, asOf, width = 96, height = 28 }: { row: Row; asOf: string; width?: number; height?: number }) {
  const layout = useMemo(() => sparkLayout(row, asOf, width, height, 3), [row, asOf, width, height]);
  const label = trendLabel(row, asOf);
  return (
    <svg
      role="img"
      aria-label={label}
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className="block max-w-full overflow-visible"
      data-trend=""
    >
      <title>{label}</title>
      {layout.paths.map((path, index) => (
        <path
          key={index}
          d={path}
          fill="none"
          stroke="var(--text-secondary)"
          strokeWidth={1.25}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ))}
      <circle data-mark="high" cx={layout.high.x} cy={layout.high.y} r={2.75} fill="var(--secondary)" stroke="var(--surface)" strokeWidth={1} />
      <circle data-mark="low" cx={layout.low.x} cy={layout.low.y} r={2.25} fill="var(--surface)" stroke="var(--secondary)" strokeWidth={1.5} />
    </svg>
  );
}

function Name({ row, href }: { row: Row; href: string | null }) {
  if (!href) return <span className="break-keep font-medium text-ink [overflow-wrap:anywhere]">{row.display_name}</span>;
  return (
    <Link
      href={href}
      onClick={toTop}
      className="break-keep font-medium text-ink underline decoration-edge-strong underline-offset-4 [overflow-wrap:anywhere] hover:decoration-ink"
    >
      {row.display_name}
    </Link>
  );
}

// ---------------------------------------------------------------- 표 (넓은 화면)

const ALIGN: Partial<Record<SortKey, "right">> = { close: "right", chg_1y: "right", vs_mean: "right", from_high: "right" };
// Fixed widths keep the columns of every group's table in line; the name takes the rest. A width includes the cell's
// 7px padding on each side: 지금 holds "123,456.78", 표본 "2025년 발표부터", 추세 the 96px line.
const WIDTH: Record<SortKey, string> = {
  name: "",
  close: "w-[6.5rem]",
  chg_1y: "w-[5.5rem]",
  vs_mean: "w-[6rem]",
  pctile: "w-[6.5rem]",
  from_high: "w-[5.5rem]",
  range52: "w-[5.5rem]",
  trend: "w-[8rem]",
  sample: "w-[7.75rem]",
};

function SortHeader({
  column,
  sort,
  onSort,
  sub,
}: {
  column: (typeof COLUMNS)[number];
  sort: Sort;
  onSort: (key: SortKey) => void;
  sub?: string;
}) {
  const active = sort.key === column.key;
  const right = ALIGN[column.key] === "right";
  const Arrow = sort.dir === "asc" ? ArrowUp : ArrowDown;
  return (
    <th
      scope="col"
      aria-sort={active ? (sort.dir === "asc" ? "ascending" : "descending") : "none"}
      className={`${WIDTH[column.key]} px-2 py-2 align-bottom font-medium ${right ? "text-right" : "text-left"}`}
    >
      <button
        type="button"
        onClick={() => onSort(column.key)}
        className={`inline-flex items-center gap-1 rounded text-[12px] leading-5 hover:text-ink ${right ? "flex-row-reverse" : ""} ${
          active ? "text-ink" : "text-ink-muted"
        }`}
      >
        <span className={`break-keep ${right ? "text-right" : "text-left"}`}>{column.label}</span>
        {active ? <Arrow aria-hidden size={12} className="shrink-0" /> : <span aria-hidden className="w-3 shrink-0" />}
      </button>
      {sub && <span className="block text-[12px] font-normal leading-5 text-ink-muted">{sub}</span>}
    </th>
  );
}

function GroupTable({
  group,
  rows,
  report,
  sort,
  onSort,
  links,
}: {
  group: Group;
  rows: Row[];
  report: Report;
  sort: Sort;
  onSort: (key: SortKey) => void;
  links: SectorIds;
}) {
  return (
    <table className="w-full table-fixed" data-testid={`index-position-table-${group.id}`}>
      <caption className="sr-only">
        {group.label} 지수 {rows.length}개 · {COLUMNS.find((column) => column.key === sort.key)?.label} {sortWords(sort)}
      </caption>
      <thead>
        <tr className="border-b border-edge">
          {COLUMNS.map((column) => (
            <SortHeader
              key={column.key}
              column={column}
              sort={sort}
              onSort={onSort}
              sub={column.key === "close" ? day(report.as_of, report.as_of) : undefined}
            />
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.code} data-code={row.code} className="border-t border-edge first:border-t-0">
            <th scope="row" className="px-2 py-2.5 text-left text-[13px] font-normal leading-5">
              <Name row={row} href={sectorHref(row, links)} />
            </th>
            <td className={`${NUM} px-2 text-right text-ink`}>{levelText(row.close)}</td>
            <td className="px-2 text-right">
              <Change value={row.chg_1y} missing={yearAgoMissing(row, report.as_of)} />
            </td>
            <td className="px-2 text-right">
              <Change value={row.vs_mean} missing="표본 부족" />
            </td>
            <td className="px-2">
              <Position row={row} />
            </td>
            <td className="px-2 text-right">
              <Change value={row.from_high} />
            </td>
            <td className="px-2">
              <Range52 row={row} />
            </td>
            <td className="px-2">
              <Trend row={row} asOf={report.as_of} />
            </td>
            <td className="break-keep px-2 text-[13px] leading-5 text-ink-secondary">{sampleLabel(row)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// ---------------------------------------------------------------- 목록 (좁은 화면, 누르면 펼침)

// The four columns a phone keeps: name, 지금, 10년 중 위치, 1년 전 대비. Each number column is as wide as the report's
// widest value (CSS variables from phoneColumns), so no figure runs into its neighbour at 320px.
const PHONE_GRID =
  "grid grid-cols-[minmax(0,1fr)_var(--ip-close)_var(--ip-pos)_var(--ip-chg)] gap-x-2 " +
  "sm:grid-cols-[minmax(0,1fr)_max(6rem,var(--ip-close))_max(7rem,var(--ip-pos))_max(6rem,var(--ip-chg))] sm:gap-x-3";

/** The phone columns' widths, from every row of the report so the groups line up with one another. */
function phoneColumns(rows: Row[]) {
  return {
    "--ip-close": `${columnWidth(rows.map((row) => levelText(row.close)))}px`,
    "--ip-pos": `${columnWidth(
      rows.map((row) => (row.pctile === null ? "표본 부족" : percentileText(Math.min(100, Math.max(0, row.pctile))))),
      40,
    )}px`,
    "--ip-chg": `${columnWidth(rows.map((row) => (row.chg_1y === null ? DASH : changeText(row.chg_1y))))}px`,
  } as React.CSSProperties;
}

function Details({ row, report, href }: { row: Row; report: Report; href: string | null }) {
  const asOf = report.as_of;
  const items: [string, React.ReactNode][] = [
    [
      "10년 평균 대비",
      row.vs_mean === null ? (
        "표본 부족"
      ) : (
        <>
          <Change value={row.vs_mean} /> <span className="text-ink-secondary">· 평균 {levelText(row.mean)}</span>
        </>
      ),
    ],
    ["기준선", row.pctile === null ? "표본 부족" : baseline(row)],
    [
      "고점 대비",
      <>
        <Change value={row.from_high} />{" "}
        <span className="text-ink-secondary">
          · 고점 {levelText(row.high)}({day(asOf, row.high_date)})
        </span>
      </>,
    ],
    [
      "52주 범위",
      row.range52 === null
        ? DASH
        : `${rangeText(row.range52)} 지점 · 최저 ${levelText(row.range52_low)} ~ 최고 ${levelText(row.range52_high)}${
            row.range52_since_launch ? " · 발표 이후" : ""
          }`,
    ],
    [
      "1년 전",
      row.year_ago === null ? yearAgoMissing(row, asOf) : `${day(asOf, row.year_ago_date)} ${levelText(row.year_ago)}`,
    ],
    ["표본", `${sampleLabel(row)} · ${row.sessions.toLocaleString("ko-KR")}거래일`],
  ];
  return (
    <div className="space-y-3 rounded-lg bg-raised/50 px-3 py-3" data-details="">
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1.5">
        {items.map(([label, value]) => (
          <React.Fragment key={label}>
            <dt className="text-[12px] leading-5 text-ink-muted">{label}</dt>
            <dd className="min-w-0 break-keep text-[13px] leading-5 text-ink [overflow-wrap:anywhere]">{value}</dd>
          </React.Fragment>
        ))}
      </dl>
      <figure className="space-y-1">
        <Trend row={row} asOf={asOf} width={200} height={36} />
        <figcaption className="break-keep text-[12px] leading-5 text-ink-muted">
          {day(asOf, row.first_date)}부터 월말 종가 {changeText(row.chg_window)} · 채운 점 최고, 빈 점 최저
        </figcaption>
      </figure>
      {href && (
        <Link
          href={href}
          onClick={toTop}
          className="inline-flex text-[12px] font-medium leading-5 text-ink underline decoration-edge-strong underline-offset-4 hover:decoration-ink"
        >
          섹터·테마 탭에서 {row.name} 업종 보기
        </Link>
      )}
    </div>
  );
}

function PhoneRow({ row, report, links }: { row: Row; report: Report; links: SectorIds }) {
  const [open, setOpen] = useState(false);
  const detailsId = useId();
  const href = sectorHref(row, links);
  return (
    <li className="border-t border-edge first:border-t-0" data-code={row.code}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={detailsId}
        onClick={() => setOpen((value) => !value)}
        className={`${PHONE_GRID} w-full items-start px-3 py-2.5 text-left hover:bg-raised/40 sm:px-5`}
      >
        <span className="min-w-0 break-keep text-[13px] font-medium leading-5 text-ink [overflow-wrap:anywhere]">
          {row.display_name}
          <ChevronDown
            aria-hidden
            size={12}
            className={`ml-1 inline-block align-[-1px] text-ink-muted transition-transform ${open ? "rotate-180" : ""}`}
          />
        </span>
        <span className={`${NUM} text-right text-ink`}>
          <span className="sr-only">지금 </span>
          {levelText(row.close)}
        </span>
        <span className="min-w-0">
          <span className="sr-only">10년 중 위치 </span>
          <Position row={row} />
        </span>
        <span className="text-right">
          <span className="sr-only">1년 전 대비 </span>
          <Change value={row.chg_1y} missing={yearAgoMissing(row, report.as_of)} />
        </span>
      </button>
      <div id={detailsId} hidden={!open} className="px-3 pb-3 sm:px-5">
        {open && <Details row={row} report={report} href={href} />}
      </div>
    </li>
  );
}

function GroupList({ group, rows, report, links }: { group: Group; rows: Row[]; report: Report; links: SectorIds }) {
  return (
    <div className="xl:hidden" data-testid={`index-position-list-${group.id}`}>
      <div aria-hidden className={`${PHONE_GRID} border-b border-edge px-3 py-2 text-[12px] leading-5 text-ink-muted sm:px-5`}>
        <span>지수</span>
        <span className="text-right">지금</span>
        <span className="break-keep">10년 중 위치</span>
        <span className="break-keep text-right">1년 전 대비</span>
      </div>
      <ul aria-label={`${group.label} 지수`}>
        {rows.map((row) => (
          <PhoneRow key={row.code} row={row} report={report} links={links} />
        ))}
      </ul>
    </div>
  );
}

// ---------------------------------------------------------------- 묶음

function GroupBlock({
  group,
  report,
  sort,
  onSort,
  links,
}: {
  group: Group;
  report: Report;
  sort: Sort;
  onSort: (key: SortKey) => void;
  links: SectorIds;
}) {
  const titleId = useId();
  const rows = useMemo(
    () => sortRows(report.rows.filter((row) => row.group === group.id), sort),
    [report.rows, group.id, sort],
  );
  return (
    <section
      aria-labelledby={titleId}
      className="min-w-0 overflow-hidden rounded-xl border border-edge bg-surface"
      data-group={group.id}
    >
      <div className="space-y-1.5 border-b border-edge px-3 py-3 sm:px-5">
        <p className="break-keep text-[12px] leading-5 text-ink-muted">
          {group.label} · 지수 {group.count}개{group.short > 0 && ` · 표본 부족 ${group.short}개`}
        </p>
        <div className="flex items-start gap-2.5">
          <span className="shrink-0 pt-0.5">
            <ClaimTag kind="사실" />
          </span>
          <h3 id={titleId} className="min-w-0 break-keep text-[15px] font-semibold leading-6 text-ink">
            {group.sentence ?? `${group.label} 묶음에 지수가 없습니다.`}
          </h3>
        </div>
      </div>
      <div className="hidden px-3 xl:block">
        <GroupTable group={group} rows={rows} report={report} sort={sort} onSort={onSort} links={links} />
      </div>
      <GroupList group={group} rows={rows} report={report} links={links} />
    </section>
  );
}

// ---------------------------------------------------------------- 방법·커버리지

function Coverage({ report }: { report: Report }) {
  const { coverage, method } = report;
  const dropped = Object.values(coverage.excluded).reduce((sum, count) => sum + count, 0);
  const reasons = method.exclusions
    .filter((item) => coverage.excluded[item.id] > 0)
    .map((item) => `${item.label} ${coverage.excluded[item.id]}개`)
    .join(", ");
  return (
    <section aria-label="커버리지" className="rounded-xl border border-edge bg-surface px-4 py-3 sm:px-5">
      <p className="break-keep text-[12px] leading-5 text-ink-secondary">
        지수 <span className="num text-ink">{coverage.master}</span>개 중 표시 <span className="num text-ink">{coverage.shown}</span>
        개, 뺀 <span className="num text-ink">{dropped}</span>개{reasons && `(${reasons})`}, 표본 부족{" "}
        <span className="num text-ink">{coverage.short}</span>개
      </p>
      <p className="break-keep text-[12px] leading-5 text-ink-muted">
        발표일 전 시세를 잘라 낸 지수 {coverage.cut_before_launch}개 · 지수 목록 기준일 {day(report.as_of, coverage.master_asof)}
      </p>
    </section>
  );
}

function Method({ report }: { report: Report }) {
  const words = Object.fromEntries(report.method.exclusions.map((item) => [item.id, item.label]));
  return (
    <MethodNote title="방법·정의·묶음 규칙">
      <div className="space-y-3 text-[12px]">
        <ul className="list-disc space-y-2 pl-4 marker:text-ink-muted">
          {report.method.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
        <div className="space-y-1">
          <p className="font-medium text-ink">묶음 규칙</p>
          <ul className="list-disc space-y-1 pl-4 marker:text-ink-muted">
            {report.groups.map((group) => (
              <li key={group.id}>
                <strong className="font-medium text-ink">{group.label}</strong> — {group.rule}
              </li>
            ))}
          </ul>
        </div>
        {report.excluded.length > 0 && (
          <div className="space-y-1">
            <p className="font-medium text-ink">뺀 지수</p>
            <ul className="list-disc space-y-1 pl-4 marker:text-ink-muted">
              {report.excluded.map((item) => (
                <li key={item.code}>
                  {item.name} — {words[item.reason] ?? item.reason}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </MethodNote>
  );
}

// ---------------------------------------------------------------- 전체

function ReportView({ report }: { report: Report }) {
  const params = useSearchParams();
  const sortId = useId();
  const [sort, setSort] = useState<Sort>(DEFAULT_SORT);
  const selected = selectedGroups(params.get(GROUP_PARAM), report.groups);
  const shown = report.groups.filter((group) => selected.includes(group.id));
  const wantsKospi = selected.includes("kospi");
  const wantsKosdaq = selected.includes("kosdaq");
  // A name links to the sectors tab only when that tab lists the same sector (spec §1.6 '있을 때만').
  const kospi = useFetchMarketGroupsQuery({ kind: "sector", market: "KOSPI", period: "1m" }, { skip: !wantsKospi });
  const kosdaq = useFetchMarketGroupsQuery({ kind: "sector", market: "KOSDAQ", period: "1m" }, { skip: !wantsKosdaq });
  const links = useMemo<SectorIds>(
    () => ({
      KOSPI: kospi.data ? sectorIds(kospi.data.rows) : undefined,
      KOSDAQ: kosdaq.data ? sectorIds(kosdaq.data.rows) : undefined,
    }),
    [kospi.data, kosdaq.data],
  );
  const linked = report.rows.some((row) => selected.includes(row.group) && sectorHref(row, links) !== null);
  const choose = (next: string[]) => pushQuery({ [GROUP_PARAM]: groupParam(next, report.groups) });
  const onSort = (key: SortKey) => setSort((current) => nextSort(current, key) as Sort);
  const columns = useMemo(() => phoneColumns(report.rows), [report.rows]);

  return (
    <div className="flex min-w-0 flex-col gap-4" style={columns}>
      <DataState
        status={report.data_state.status}
        asOf={`${day(report.as_of, report.as_of)} 종가`}
        source={report.data_state.source}
        cadence={`${report.data_state.cadence} 갱신`}
      />
      <div role="group" aria-label="지수 묶음" className="flex flex-wrap gap-2">
        {report.groups.map((group) => (
          <button
            key={group.id}
            type="button"
            className="filter-chip text-[12px]"
            aria-pressed={selected.includes(group.id)}
            onClick={() => choose(toggleGroup(selected, group.id, report.groups))}
          >
            {group.label} <span className="num">{group.count}</span>
          </button>
        ))}
      </div>
      <p className="break-keep rounded-xl border border-edge bg-raised/30 px-4 py-2.5 text-[12px] leading-5 text-ink-secondary sm:px-5">
        <span className="mr-1.5 rounded bg-raised px-1.5 py-px font-medium text-ink-muted">읽는 법</span>
        막대는 지난 10년(발표가 늦으면 발표 이후) 가운데 오늘 종가와 같거나 낮았던 날의 비율입니다. 10년 중앙값과 하위
        5% 선은 막대에 마우스를 올리거나 행을 펼치면 보입니다. 추세 선의 채운 점은 창의 최고, 빈 점은 최저입니다.
        {(wantsKospi || wantsKosdaq) &&
          (linked
            ? " 밑줄 친 코스피·코스닥 업종은 섹터·테마 탭의 같은 업종으로 이어집니다. 그 탭에 같은 업종이 없는 지수는 연결하지 않습니다."
            : " 섹터·테마 탭에서 같은 업종을 찾지 못해 업종 이름을 연결하지 않았습니다.")}
      </p>
      <div className="flex flex-wrap items-center gap-2 xl:hidden">
        <label htmlFor={sortId} className="text-[12px] leading-5 text-ink-muted">
          정렬
        </label>
        <select
          id={sortId}
          className="rounded-lg border border-edge bg-raised px-2 py-1.5 text-[13px] text-ink"
          value={sort.key}
          onChange={(event) => setSort(firstSort(event.target.value as SortKey) as Sort)}
        >
          {COLUMNS.map((column) => (
            <option key={column.key} value={column.key}>
              {column.label}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="filter-chip text-[12px]"
          aria-label={`정렬 방향 ${sortWords(sort)}, 눌러서 바꾸기`}
          onClick={() => onSort(sort.key)}
        >
          {sortWords(sort)}
        </button>
      </div>
      {shown.length === 0 ? (
        <div className="card" role="status">
          <EmptyState title="고른 묶음이 없습니다" hint="위 칩에서 묶음을 하나 이상 고르세요." />
          <div className="flex justify-center">
            <button type="button" className="btn-secondary" onClick={() => choose(selectedGroups(null, report.groups))}>
              기본 묶음 보기
            </button>
          </div>
        </div>
      ) : (
        shown.map((group) => (
          <GroupBlock key={group.id} group={group} report={report} sort={sort} onSort={onSort} links={links} />
        ))
      )}
      <Coverage report={report} />
      <Method report={report} />
    </div>
  );
}

/** Long-run position of KRX indices and sectors (spec 2026-12-11 index-stock-position §1). */
const IndexPositionSection: React.FC = () => {
  const titleId = useId();
  const { data, isFetching, error, refetch } = useFetchInsightIndexPositionQuery();
  const report = isBuilt(data) ? data : undefined;

  let body: React.ReactNode;
  if (!data && error) {
    body = (
      <div className="card">
        <ErrorState message="지수·업종 장기 위치를 불러오지 못했습니다" onRetry={refetch} />
      </div>
    );
  } else if (!data) {
    body = <LoadingState label="지수·업종 장기 위치를 불러오는 중…" />;
  } else if (!report) {
    body = (
      <div className="card" role="status">
        <EmptyState
          title="지수·업종 장기 위치가 아직 만들어지지 않았습니다"
          hint="정기 회차(21시) 뒤 다시 확인해 주세요. 첫 계산이 끝나기 전에는 숫자를 채우지 않습니다."
        />
      </div>
    );
  } else {
    body = <ReportView report={report} />;
  }

  return (
    <section
      aria-labelledby={titleId}
      aria-busy={isFetching}
      className="flex min-w-0 flex-col gap-4"
      data-testid="index-position"
    >
      <PanelHeader
        id={titleId}
        size="section"
        title="지수·업종 장기 위치"
        subtitle={
          report
            ? `KRX 지수 ${report.coverage.shown}개가 지난 10년(발표가 늦으면 발표 이후) 가운데 어디에 있는지 봅니다.`
            : "KRX 지수가 지난 10년(발표가 늦으면 발표 이후) 가운데 어디에 있는지 봅니다."
        }
        chips={report ? CHIPS : undefined}
      />
      {body}
    </section>
  );
};

export default IndexPositionSection;
