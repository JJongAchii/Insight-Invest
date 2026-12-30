"use client";

import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp } from "lucide-react";
import {
  InsightSectorEarnings,
  InsightSectorEarningsHorizon,
  InsightSectorEarningsRow,
  useFetchInsightSectorEarningsQuery,
} from "@/state/api";
import {
  DASH,
  DataState,
  MethodNote,
  PanelChip,
  PanelHeader,
  PercentileCell,
  fmtMonthDay,
  fmtSignedRatio,
  percentileText,
} from "@/components/info";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import {
  DEFAULT_SORT,
  cellNote,
  heatStrength,
  nearestPoint,
  perText,
  scatterLayout,
  sortEarnings,
} from "@/lib/sectorEarnings.mjs";
import { Segmented } from "./format";

// Spec 2026-12-30 sector-earnings §5. Every number and sentence comes from the report JSON
// (GET /insight/sector-earnings); this file only sorts and lays it out.

type Row = InsightSectorEarningsRow;
type Horizon = InsightSectorEarningsHorizon;
type Market = Row["market"];
type Sort = typeof DEFAULT_SORT;
type SortKey = Sort["key"];

const CHIPS: PanelChip[] = [{ label: "최근 네 분기 이익 기준" }, { label: "가격 지수(배당 제외)" }];
const MARKETS: { id: Market; label: string }[] = [
  { id: "KOSPI", label: "코스피" },
  { id: "KOSDAQ", label: "코스닥" },
];
const COLUMNS: { key: SortKey; label: string; wide?: boolean }[] = [
  { key: "price_chg", label: "주가" },
  { key: "eps_chg", label: "이익" },
  { key: "per_chg", label: "PER 변화" },
  { key: "per", label: "PER", wide: true },
  { key: "pctile", label: "PER의 10년 중 위치", wide: true },
];
const change = (value: number | null) => fmtSignedRatio(value, 1);

/** A signed change on a tint of its up/down colour; the tint is full at a doubling or a halving. */
function HeatCell({ value }: { value: number | null }) {
  const flat = value === null || Math.abs(value) < 0.0005;
  const hue = value !== null && value > 0 ? "var(--gains)" : "var(--losses)";
  return (
    <span
      className="num inline-block whitespace-nowrap rounded-md px-1 py-0.5 sm:min-w-[4rem] sm:px-1.5 text-right text-table leading-5 text-ink"
      style={flat ? undefined : { backgroundColor: `color-mix(in srgb, ${hue} ${Math.round(6 + 26 * heatStrength(value))}%, var(--surface-raised))` }}
    >
      {value === null ? DASH : change(value)}
    </span>
  );
}

// ---------------------------------------------------------------- 산점도

/** Drawn at the measured width, one unit per pixel, so its 12px text stays 12px on every screen. */
function Plot({ rows, horizon, label }: { rows: Row[]; horizon: Horizon; label: string }) {
  const frame = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    if (!frame.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(frame.current);
    return () => observer.disconnect();
  }, []);
  return (
    <div ref={frame} className="relative" style={{ height: width < 480 ? 340 : 440 }} data-testid="sector-earnings-plot">
      {width >= 200 && <Dots rows={rows} horizon={horizon} width={width} height={width < 480 ? 340 : 440} label={label} />}
    </div>
  );
}

function Dots({ rows, horizon, width, height, label }: { rows: Row[]; horizon: Horizon; width: number; height: number; label: string }) {
  const [active, setActive] = useState<string | null>(null);
  const plot = useMemo(() => scatterLayout(rows, horizon, width, height), [rows, horizon, width, height]);
  if (!plot) return null;
  const { area, zero, diagonal } = plot;
  const point = plot.points.find((p) => p.code === active) ?? null;
  const pick = (event: React.PointerEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const near = nearestPoint(plot.points, event.clientX - box.left, event.clientY - box.top);
    setActive(near?.code ?? null);
  };
  const corner = "fill-[var(--text-muted)] text-[12px]";
  return (
    <>
      <svg
        width={width}
        height={height}
        className="block touch-pan-y select-none"
        role="img"
        aria-label={label}
        onPointerMove={pick}
        onPointerDown={pick}
        onPointerLeave={() => setActive(null)}
      >
        {plot.xTicks.map((tick) => (
          <g key={`x${tick.value}`}>
            <line x1={tick.at} x2={tick.at} y1={area.top} y2={area.bottom} stroke="var(--border)" strokeWidth={1} opacity={0.6} />
            <text x={tick.at} y={area.bottom + 16} textAnchor="middle" className="num fill-[var(--text-muted)] text-[12px]">
              {tick.value === 0 ? "0%" : fmtSignedRatio(tick.value, 0)}
            </text>
          </g>
        ))}
        {plot.yTicks.map((tick) => (
          <g key={`y${tick.value}`}>
            <line x1={area.left} x2={area.right} y1={tick.at} y2={tick.at} stroke="var(--border)" strokeWidth={1} opacity={0.6} />
            <text x={area.left - 6} y={tick.at + 4} textAnchor="end" className="num fill-[var(--text-muted)] text-[12px]">
              {tick.value === 0 ? "0%" : fmtSignedRatio(tick.value, 0)}
            </text>
          </g>
        ))}
        <line x1={zero.x} x2={zero.x} y1={area.top} y2={area.bottom} stroke="var(--text-muted)" strokeWidth={1} />
        <line x1={area.left} x2={area.right} y1={zero.y} y2={zero.y} stroke="var(--text-muted)" strokeWidth={1} />
        <line {...diagonal} stroke="var(--secondary)" strokeWidth={1.5} strokeDasharray="4 4" />
        <text x={area.left} y={14} className={corner}>
          ↑ 주가 변화
        </text>
        <text x={area.right} y={height - 6} textAnchor="end" className={corner}>
          이익 변화 →
        </text>
        {plot.points.map((p) => (
          <circle
            key={p.code}
            data-code={p.code}
            cx={p.x}
            cy={p.y}
            r={p.code === active ? plot.radius + 2 : plot.radius}
            fill="var(--text-primary)"
            stroke="var(--surface)"
            strokeWidth={2}
          />
        ))}
        {plot.points.map(
          (p) =>
            p.label && (
              <text key={p.code} x={p.label.left} y={p.label.top + 12} className="fill-[var(--text-secondary)] text-[12px]" stroke="var(--surface)" strokeWidth={4} paintOrder="stroke" data-label={p.code}>
                {p.row.name}
              </text>
            ),
        )}
      </svg>
      {point && (
        <div
          className="pointer-events-none absolute z-10 w-max max-w-[14rem] rounded-lg border border-edge bg-surface px-3 py-2 text-meta leading-5 text-ink-secondary shadow-lg"
          style={{
            left: point.x,
            top: point.y,
            transform: `translate(${point.x > width / 2 ? "calc(-100% - 12px)" : "12px"}, ${point.y > height / 2 ? "calc(-100% - 8px)" : "8px"})`,
          }}
          data-testid="sector-earnings-tip"
        >
          <p className="font-medium text-ink">{point.row.name}</p>
          <p className="num">주가 {change(point.cell.price_chg)}</p>
          <p className="num">이익 {change(point.cell.eps_chg)}</p>
          <p className="num">PER {perText(point.row, horizon)}</p>
        </div>
      )}
    </>
  );
}

// ---------------------------------------------------------------- 표

function Table({ rows, horizon, caption }: { rows: Row[]; horizon: Horizon; caption: string }) {
  const [sort, setSort] = useState<Sort>(DEFAULT_SORT);
  const sorted = useMemo(() => sortEarnings(rows, horizon, sort), [rows, horizon, sort]);
  const onSort = (key: SortKey) =>
    setSort((now) => ({ key, dir: now.key === key && now.dir === "desc" ? "asc" : "desc" }));
  return (
    <table className="w-full" data-testid="sector-earnings-table">
      <caption className="sr-only">{caption}</caption>
      <thead>
        <tr className="border-b border-edge">
          <th scope="col" className="px-2 py-2 text-left align-middle text-meta font-medium leading-5 text-ink-muted sm:px-3">
            업종
          </th>
          {COLUMNS.map(({ key, label, wide }) => {
            const on = sort.key === key;
            const Arrow = sort.dir === "asc" ? ArrowUp : ArrowDown;
            return (
              <th
                key={key}
                scope="col"
                aria-sort={on ? (sort.dir === "asc" ? "ascending" : "descending") : "none"}
                className={`px-1 py-2 text-right align-middle text-meta font-medium leading-5 sm:px-3 ${wide ? "max-md:hidden" : ""}`}
              >
                <button
                  type="button"
                  onClick={() => onSort(key)}
                  className={`inline-flex items-center gap-1 break-keep rounded align-middle text-meta leading-5 hover:text-ink ${on ? "text-ink" : "text-ink-muted"}`}
                >
                  {on && <Arrow aria-hidden size={12} className="shrink-0" />}
                  {label}
                </button>
              </th>
            );
          })}
        </tr>
      </thead>
      <tbody>
        {sorted.map((row) => {
          const cell = row.horizons[horizon];
          const note = cellNote(row, horizon);
          const pinned = row.role === "market" || row.role === "aggregate";
          return (
            <tr key={row.code} data-code={row.code} data-role={row.role} className={`border-t border-edge ${pinned ? "bg-raised/40" : ""}`}>
              <th scope="row" className="px-2 py-2.5 text-left text-table font-medium leading-5 text-ink sm:px-3">
                <span className="break-keep">{row.role === "market" ? `${row.name} 전체` : row.name}</span>
                {row.role === "aggregate" && <span className="block text-meta font-normal text-ink-muted">여러 업종의 합계</span>}
                {row.role === "part" && <span className="block text-meta font-normal text-ink-muted">금융에 포함</span>}
                {note && <span className="block break-keep text-meta font-normal text-ink-muted">{note}</span>}
                <span className="num block text-meta font-normal leading-5 text-ink-muted md:hidden">
                  PER <span className="min-[360px]:whitespace-nowrap">{perText(row, horizon)}</span>
                  {(row.short || row.pctile !== null) && (
                    <>
                      {" "}
                      <span className="whitespace-nowrap">· {row.short ? "표본 부족" : percentileText(row.pctile)}</span>
                    </>
                  )}
                </span>
              </th>
              <td className="px-1 text-right sm:px-3">
                <HeatCell value={cell.price_chg} />
              </td>
              <td className="px-1 text-right sm:px-3">
                <HeatCell value={cell.eps_chg} />
              </td>
              <td className="px-1 text-right sm:px-3">
                <HeatCell value={cell.per_chg} />
              </td>
              <td className="num whitespace-nowrap px-3 text-right text-table leading-5 text-ink-secondary max-md:hidden">{perText(row, horizon)}</td>
              <td className="px-3 text-right max-md:hidden">
                {row.short ? <span className="text-meta text-ink-muted">표본 부족</span> : <PercentileCell value={row.pctile} emptyLabel="지금 PER 없음" />}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

// ---------------------------------------------------------------- 전체

function ReportView({ report }: { report: InsightSectorEarnings }) {
  const [market, setMarket] = useState<Market>("KOSPI");
  const [horizon, setHorizon] = useState<Horizon>("y1");
  const group = report.groups.find((g) => g.market === market);
  const rows = useMemo(() => report.rows.filter((row) => row.market === market), [report.rows, market]);
  const counted = useMemo(() => rows.filter((row) => row.role === "industry"), [rows]);
  const label = report.horizons.find((h) => h.id === horizon)?.label ?? "";
  const base = rows.find((row) => row.role === "market")?.horizons[horizon].base_date;
  const day = (iso: string | null | undefined) => fmtMonthDay(iso, { relativeTo: report.as_of });
  const summary = group?.horizons[horizon];
  const chart = `${group?.label ?? ""} 업종의 최근 ${label} 이익 변화(가로)와 주가 변화(세로). 값은 아래 표에 있습니다.`;
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <DataState
        status={report.data_state.status}
        asOf={`${day(report.as_of)} 종가와 PER`}
        source={report.data_state.source}
        cadence={`${report.data_state.cadence} 갱신`}
      />
      <div className="flex flex-wrap items-center gap-2">
        <div role="group" aria-label="시장">
          <Segmented options={MARKETS} value={market} onChange={setMarket} />
        </div>
        <div role="group" aria-label="기간">
          <Segmented options={report.horizons} value={horizon} onChange={setHorizon} />
        </div>
        <span className="num text-meta text-ink-muted">
          {day(base)} → {day(report.as_of)}
        </span>
      </div>
      {summary?.sentence && (
        <p className="break-keep text-body leading-7 text-ink" data-testid="sector-earnings-sentence">
          {summary.sentence}
        </p>
      )}
      <div className="card min-w-0 space-y-3 p-3 sm:p-5">
        {summary && summary.counted > 0 ? (
          <>
            <p className="break-keep text-meta leading-5 text-ink-secondary">
              점선은 PER이 그대로인 자리입니다. 점선보다 위에 있는 업종은 PER이 올랐고, 아래에 있는 업종은 내렸습니다. 눈금은
              로그라서 두 배와 절반의 거리가 같습니다.
            </p>
            <Plot rows={counted} horizon={horizon} label={chart} />
          </>
        ) : (
          <p className="text-meta text-ink-muted">이 기간에는 이익과 PER로 나눌 수 있는 업종이 없어 그림을 그리지 않았습니다.</p>
        )}
      </div>
      <div className="card min-w-0 p-0 sm:p-2">
        <Table rows={rows} horizon={horizon} caption={`${group?.label ?? ""} 업종의 최근 ${label} 주가, 이익, PER 변화`} />
      </div>
      <p className="break-keep text-meta leading-5 text-ink-secondary">
        PER이 왜 오르내렸는지는 이 자료로 알 수 없습니다. 앞으로의 이익 예상이 달라졌을 수도 있지만, 여기에는 이미 발표된 이익만
        들어 있습니다.
      </p>
      <MethodNote title="방법과 정의">
        <ul className="list-disc space-y-2 pl-4 text-meta marker:text-ink-muted">
          {report.method.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
          {report.missing.length > 0 && <li>기준일 종가가 없어 뺀 지수: {report.missing.map((item) => item.name).join(", ")}</li>}
        </ul>
      </MethodNote>
    </div>
  );
}

/** What moved each industry's price: earnings, or the multiple put on them (spec 2026-12-30 sector-earnings). */
const SectorEarningsSection: React.FC = () => {
  const titleId = useId();
  const { data, isFetching, error, refetch } = useFetchInsightSectorEarningsQuery();
  let body: React.ReactNode;
  if (!data && error) {
    body = (
      <div className="card">
        <ErrorState message="업종 이익·PER 분해를 불러오지 못했습니다" onRetry={refetch} />
      </div>
    );
  } else if (!data) {
    body = <LoadingState label="업종 이익·PER 분해를 불러오는 중…" />;
  } else if (data.as_of === null) {
    body = (
      <div className="card" role="status">
        <EmptyState
          title="업종 이익·PER 분해가 아직 만들어지지 않았습니다"
          hint="정기 회차(21시) 뒤 다시 확인해 주세요. 첫 계산이 끝나기 전에는 숫자를 채우지 않습니다."
        />
      </div>
    );
  } else {
    body = <ReportView report={data} />;
  }
  return (
    <section aria-labelledby={titleId} aria-busy={isFetching} className="flex min-w-0 flex-col gap-4" data-testid="sector-earnings">
      <PanelHeader
        id={titleId}
        size="section"
        title="업종 주가, 이익 때문인가 PER 때문인가"
        subtitle="업종 주가가 변한 만큼을 이익의 변화와, 같은 이익에 매기는 값(PER)의 변화로 나눕니다."
        chips={data && data.as_of !== null ? CHIPS : undefined}
      />
      {body}
    </section>
  );
};

export default SectorEarningsSection;
