"use client";

import React, { useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ChevronDown, ExternalLink } from "lucide-react";
import {
  InsightValueChain,
  InsightValueChainResponse,
  ValueChainChain,
  ValueChainPeriod,
  ValueChainPeriodId,
  ValueChainStage,
  ValueChainStock,
  useFetchInsightValueChainQuery,
  useFetchMetaDataQuery,
} from "@/state/api";
import {
  ClaimTag,
  CoverageLine,
  DataState,
  MethodNote,
  PanelHeader,
  StatusIcon,
  fmtKrw,
  fmtKrwChange,
  fmtKrwSize,
  fmtMonthDay,
  fmtRatioPct,
  fmtSignedRatio,
  krwUnitFor,
  type KrwUnit,
} from "@/components/info";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import { pushQuery } from "@/lib/urlQuery";
import {
  CHAIN_PARAM,
  PERIOD_PARAM,
  basisPlace,
  basisShareText,
  isWide,
  pickChain,
  pickPeriod,
  placeOf,
  railPart,
  revenueShareText,
  signOf,
  stageCandidatesText,
  statusLabel,
  stockHref,
  toggleStage,
  UNSTAGED_KEY,
  UNSTAGED_NAME,
  upCount,
  weightText,
} from "@/lib/valueChain.mjs";
import ValueChainNews from "./ValueChainNews";

// Spec 2026-12-11 value-chain §4: chain and period chips kept in the URL, the server's chain sentence as the headline
// (its divergence sentence under it), a station map of the stages in the report's order, a stock table under a station,
// and the data state, coverage and method. Every number and sentence comes from the report (GET /insight/value-chain);
// this file only picks, lays out and formats. Up/down colours go on signed changes only, chosen from the printed sign;
// the stage's share of the chain is a size bar in one hue; purple marks the selected chip and the open station.

type Report = InsightValueChain;
type Stock = ValueChainStock;

/** A built report. `{as_of: null}` (and anything without a date) means none has been built yet. */
const isBuilt = (value: InsightValueChainResponse | undefined): value is Report =>
  typeof value?.as_of === "string" && value.as_of.length > 0 && Array.isArray((value as Report).chains) &&
  (value as Report).chains.length > 0;

const day = (report: Report, iso: string | null | undefined) => fmtMonthDay(iso, { relativeTo: report.as_of });
const TONE = { 1: "metric-positive", [-1]: "metric-negative", 0: "num text-ink-secondary" } as const;
/** A signed change, coloured by the sign it prints with: '0.0%' and '0억' stay uncoloured. */
function Change({ text, className = "" }: { text: string; className?: string }) {
  return <span className={`${TONE[signOf(text)]} whitespace-nowrap ${className}`.trim()}>{text}</span>;
}
const returnText = (value: number | null | undefined) => fmtSignedRatio(value, 1);

/** Clear width of the map, measured before paint so the first frame already has the right layout. */
function useWide(ref: React.RefObject<HTMLDivElement | null>): boolean {
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    const update = () => setWidth(element.clientWidth);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);
  return isWide(width);
}

// ---------------------------------------------------------------- 상태 표시

function FewTag() {
  return (
    <span className="badge-warn">
      <StatusIcon level="warn" size={12} />
      종목 적음
    </span>
  );
}

/** 거래 적음 is a fact about a listed stock and stays quiet; 기준일 시세 없음 is a data gap and is marked. */
function StatusTag({ stock, report }: { stock: Stock; report: Report }) {
  if (stock.status === "aggregated") return null;
  const label = statusLabel(stock.status, report.method.statuses);
  if (stock.status === "thin") return <span className="badge-good" data-status="thin">{label}</span>;
  return (
    <span className="badge-warn" data-status={stock.status}>
      <StatusIcon level="warn" size={12} />
      {label}
    </span>
  );
}

// ---------------------------------------------------------------- 역

const RAIL_ACROSS = {
  only: "hidden",
  first: "left-2 right-0",
  middle: "left-0 right-0",
  last: "left-0 w-2",
} as const;
const RAIL_DOWN = {
  only: "hidden",
  first: "top-[11px] bottom-0",
  middle: "top-0 bottom-0",
  last: "top-0 h-[11px]",
} as const;

function Mark({ open, className }: { open: boolean; className: string }) {
  return (
    <span
      aria-hidden
      className={`block h-4 w-4 rounded-full border-2 ${open ? "border-primary-400 bg-primary-500" : "border-ink-muted bg-surface"} ${className}`}
    />
  );
}

interface StationProps {
  report: Report;
  stage: ValueChainStage;
  period: ValueChainPeriodId;
  index: number;
  count: number;
  wide: boolean;
  open: boolean;
  panelId: string;
  onToggle: () => void;
  children?: React.ReactNode;
}

function Station({ report, stage, period, index, count, wide, open, panelId, onToggle, children }: StationProps) {
  const values = stage.periods[period];
  const up = upCount(values.up_ratio, values.n);
  const part = railPart(index, count);
  const flowsKnown = report.flows.start !== null;
  const rows: { label: string; value: React.ReactNode; wideRow?: boolean }[] = [
    { label: "동일가중", value: <Change text={returnText(values.equal_weighted)} className="text-table" /> },
    {
      label: "상승 비율",
      value: (
        <span className="num whitespace-nowrap text-table text-ink">
          {fmtRatioPct(values.up_ratio, 0)}
          {up !== null && <span className="text-ink-muted"> ({up}/{values.n})</span>}
        </span>
      ),
    },
    {
      label: "체인 시총 비중",
      value: <span className="num text-table text-ink">{weightText(values.chain_weight)}</span>,
    },
    { label: "외국인 5일", value: <Change text={flowsKnown ? fmtKrwChange(stage.flows.frgn) : "—"} className="text-table" /> },
    { label: "기관 5일", value: <Change text={flowsKnown ? fmtKrwChange(stage.flows.inst) : "—"} className="text-table" /> },
    { label: "합계 시총 대비", value: <Change text={fmtSignedRatio(stage.flows.net_to_cap, 2)} className="text-table" /> },
    {
      label: "시총 1위",
      wideRow: true,
      value: values.top ? (
        <span className="text-table text-ink">
          <span className="break-keep break-words">{values.top.name}</span>{" "}
          <span className="num whitespace-nowrap text-ink-secondary">{weightText(values.top.weight)}</span>
        </span>
      ) : (
        <span className="text-table text-ink-muted">—</span>
      ),
    },
  ];
  const weight = values.chain_weight === null ? 0 : Math.min(1, Math.max(0, values.chain_weight));

  return (
    <li
      className={`relative min-w-0 ${wide ? "pr-3 last:pr-0" : "pb-5 pl-7 last:pb-0"}`}
      data-stage={stage.key}
      aria-current={open ? "true" : undefined}
    >
      {wide ? (
        <span aria-hidden className={`absolute top-[7px] h-0.5 bg-edge-strong ${RAIL_ACROSS[part]}`} />
      ) : (
        <span aria-hidden className={`absolute left-[7px] w-0.5 bg-edge-strong ${RAIL_DOWN[part]}`} />
      )}
      <Mark open={open} className={wide ? "relative" : "absolute left-0 top-[3px]"} />
      <h3 className={`break-keep break-words text-body font-semibold text-ink ${wide ? "mt-2" : ""}`}>{stage.name}</h3>
      <div
        className={`mt-2 rounded-lg border bg-raised/40 p-3 ${open ? "border-primary-400" : "border-edge"}`}
      >
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-meta text-ink-muted">
          <span className="whitespace-nowrap">
            편입 <span className="num text-ink-secondary">{stage.members}</span> · 집계{" "}
            <span className="num text-ink-secondary">{stage.aggregated}</span>
          </span>
          {values.few && stage.members > 0 && <FewTag />}
        </p>
        <div className="mt-2 flex flex-wrap items-baseline justify-between gap-x-2">
          <span className="text-meta text-ink-muted">시총가중</span>
          <Change text={returnText(values.cap_weighted)} className="text-section font-semibold" />
        </div>
        <dl className={`mt-1 grid gap-y-1.5 ${wide ? "grid-cols-1" : "grid-cols-2 gap-x-4"}`}>
          {rows.map((row) => (
            <div
              key={row.label}
              className={`flex min-w-0 flex-wrap items-baseline justify-between gap-x-2 ${!wide && row.wideRow ? "col-span-2" : ""}`}
            >
              <dt className="text-meta text-ink-muted">{row.label}</dt>
              <dd className="min-w-0 text-right">{row.value}</dd>
              {row.label === "체인 시총 비중" && (
                <span aria-hidden className="mt-1 block h-1 w-full overflow-hidden rounded-full bg-raised">
                  <span className="block h-full rounded-full bg-secondary-400" style={{ width: `${weight * 100}%` }} />
                </span>
              )}
            </div>
          ))}
        </dl>
        {stage.members > 0 ? (
          <button
            type="button"
            className={`mt-3 flex w-full items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-meta font-medium transition-colors ${
              open
                ? "border-primary-400 bg-primary-500/15 text-primary-300"
                : "border-edge text-ink-secondary hover:border-edge-strong hover:text-ink"
            }`}
            aria-expanded={open}
            aria-controls={open ? panelId : undefined}
            onClick={onToggle}
          >
            <span>
              {stage.name} 종목 {stage.members}개 {open ? "접기" : "보기"}
            </span>
            <ChevronDown aria-hidden size={14} className={`shrink-0 transition-transform ${open ? "rotate-180" : ""}`} />
          </button>
        ) : (
          <p className="mt-3 text-meta text-ink-muted">편입 종목 없음</p>
        )}
      </div>
      {children}
    </li>
  );
}

// ---------------------------------------------------------------- 펼친 역의 종목 표

function StockPanel({
  report,
  chain,
  stage,
  period,
  wide,
  id,
  reasonOpen,
  onToggleReason,
}: {
  report: Report;
  chain: ValueChainChain;
  stage: ValueChainStage;
  period: ValueChainPeriod;
  wide: boolean;
  id: string;
  reasonOpen: string | null;
  onToggleReason: (ticker: string) => void;
}) {
  // Rows carry tickers only; the cached meta list turns them into stock-screen links (stock search otherwise).
  const { data: metaData } = useFetchMetaDataQuery({});
  const metaIds = useMemo(() => {
    const map = new Map<string, number>();
    const rows = (metaData as { ticker: string; meta_id: number; iso_code?: string }[] | undefined) ?? [];
    for (const row of rows) if (row.iso_code === "KR") map.set(row.ticker, row.meta_id);
    return map;
  }, [metaData]);
  const stocks = stage.stocks;
  // 판정 근거: one stock's revenue rows and reason at a time, under its row. The open row lives in StationMap so it
  // survives the panel moving between the across and down layouts.
  const reasonId = useId();
  // One unit per column over every row of the stage (design layer 2 §2).
  const unit: Record<"mktcap" | "frgn" | "inst", KrwUnit> = {
    mktcap: krwUnitFor(stocks.map((row) => row.mktcap)),
    frgn: krwUnitFor(stocks.map((row) => row.flows.frgn)),
    inst: krwUnitFor(stocks.map((row) => row.flows.inst)),
  };
  const flowsSpan = report.flows.start && report.flows.end
    ? `${day(report, report.flows.start)}~${day(report, report.flows.end)}`
    : "수급 없음";
  const returnLabel = `${period.label} 수익률`;
  const name = (row: Stock) => (
    <span className="block min-w-0">
      <Link
        prefetch={false}
        href={stockHref(row.ticker, metaIds.get(row.ticker))}
        className="break-keep break-words font-medium text-ink underline-offset-4 hover:underline"
      >
        {row.name}
      </Link>{" "}
      <span className="num text-meta text-ink-muted">{row.ticker}</span>
      {row.status !== "aggregated" && (
        <span className="mt-1 block">
          <StatusTag stock={row} report={report} />
        </span>
      )}
    </span>
  );
  const share = (row: Stock) => (
    <span className="num whitespace-nowrap text-ink">
      {revenueShareText(row.chain_share_pct, row.bounds)}
      {row.bounds && <span className="sr-only"> (하한 {row.bounds.lower}%, 상한 {row.bounds.upper}%)</span>}
    </span>
  );
  const source = (row: Stock) => (
    <a
      href={row.source_url}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={`${row.name} 근거 공시 원문(새 창)`}
      className="inline-flex items-center gap-1 whitespace-nowrap text-ink-secondary underline-offset-4 hover:text-ink hover:underline"
    >
      공시 원문
      <ExternalLink aria-hidden size={12} className="shrink-0" />
    </a>
  );

  const reasonToggle = (row: Stock) => {
    const open = reasonOpen === row.ticker;
    return (
      <button
        type="button"
        className="inline-flex items-center gap-1 whitespace-nowrap text-ink-secondary underline-offset-4 hover:text-ink hover:underline"
        aria-expanded={open}
        aria-controls={open ? `${reasonId}-${row.ticker}` : undefined}
        aria-label={`${row.name} 판정 근거 ${open ? "접기" : "보기"}`}
        onClick={() => onToggleReason(row.ticker)}
      >
        판정 근거
        <ChevronDown aria-hidden size={12} className={`shrink-0 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
    );
  };
  const reasonBody = (row: Stock) => (
    <div id={`${reasonId}-${row.ticker}`} className="max-w-3xl space-y-2 text-table leading-6" data-testid="value-chain-reason">
      <p className="break-keep text-ink">{row.reason}</p>
      {row.stage_candidates && (
        <p className="break-keep text-ink-secondary" data-testid="value-chain-stage-candidates">
          단계: {stageCandidatesText(row.stage_candidates, chain)} — 공시에 단계별 매출 금액이 없어 정하지 않았습니다.
        </p>
      )}
      <ul className="space-y-1 text-ink-secondary" aria-label={`${row.name} 매출 구성`}>
        {row.basis.map((item, index) => (
          <li key={`${index}-${item.item}`} className="flex flex-wrap items-baseline justify-between gap-x-3">
            <span className="min-w-0 break-keep break-words">{item.item}</span>
            <span className="min-w-0 break-keep break-words text-right">
              <span className="num whitespace-nowrap">{basisShareText(item.share_pct)}</span> ·{" "}
              {basisPlace(item, report.chains)}
            </span>
          </li>
        ))}
      </ul>
      <p className="break-keep text-meta text-ink-muted">
        {row.period} · 접수번호 <span className="num">{row.rcept_no}</span>
      </p>
    </div>
  );

  return (
    <section
      id={id}
      aria-label={`${stage.name} 종목`}
      className={`min-w-0 overflow-hidden rounded-xl border border-primary-400/60 bg-surface ${wide ? "mt-4" : "mt-3"}`}
    >
      <header className="space-y-1 border-b border-edge px-4 py-3">
        <h3 className="break-keep text-body font-semibold text-ink">
          {stage.name} 종목 <span className="num font-normal text-ink-muted">{stocks.length}개</span>
        </h3>
        <p className="break-keep text-meta leading-5 text-ink-muted">
          {returnLabel}은 {period.start ? `${day(report, period.start)}부터` : "시작일 없음"} · 시가총액은{" "}
          {day(report, report.as_of)} 기준 · 5일 수급은 {flowsSpan} · 체인 매출 비중은 {report.basis_period} 기준
        </p>
      </header>
      {wide ? (
        <div className="overflow-x-auto">
          <table className="w-full text-table" data-testid="value-chain-stocks">
            <caption className="sr-only">
              {stage.key === UNSTAGED_KEY ? `${stage.name} 종목` : `${stage.name} 단계 종목`}, 집계 종목은 시가총액 순
            </caption>
            <thead className="text-meta text-ink-secondary">
              <tr className="border-b border-edge bg-raised/35">
                <th scope="col" className="px-3 py-2.5 pl-4 text-left font-medium">종목</th>
                <th scope="col" className="whitespace-nowrap px-3 py-2.5 text-right font-medium">시가총액</th>
                <th scope="col" className="whitespace-nowrap px-3 py-2.5 text-right font-medium">{returnLabel}</th>
                <th scope="col" className="whitespace-nowrap px-3 py-2.5 text-right font-medium">외국인 5일</th>
                <th scope="col" className="whitespace-nowrap px-3 py-2.5 text-right font-medium">기관 5일</th>
                <th scope="col" className="whitespace-nowrap px-3 py-2.5 text-right font-medium">체인 매출 비중</th>
                <th scope="col" className="whitespace-nowrap px-3 py-2.5 pr-4 text-right font-medium">근거</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-edge">
              {stocks.map((row) => (
                <React.Fragment key={row.ticker}>
                  <tr data-ticker={row.ticker}>
                    <td className="max-w-[18rem] px-3 py-2.5 pl-4">{name(row)}</td>
                    <td className="num whitespace-nowrap px-3 py-2.5 text-right text-ink">{fmtKrwSize(row.mktcap, unit.mktcap)}</td>
                    <td className="px-3 py-2.5 text-right"><Change text={returnText(row.returns[period.key])} /></td>
                    <td className="px-3 py-2.5 text-right"><Change text={fmtKrw(row.flows.frgn, unit.frgn)} /></td>
                    <td className="px-3 py-2.5 text-right"><Change text={fmtKrw(row.flows.inst, unit.inst)} /></td>
                    <td className="px-3 py-2.5 text-right">{share(row)}</td>
                    <td className="px-3 py-2.5 pr-4 text-right">
                      <span className="flex flex-col items-end gap-1">
                        {source(row)}
                        {reasonToggle(row)}
                      </span>
                    </td>
                  </tr>
                  {reasonOpen === row.ticker && (
                    <tr className="bg-raised/25" data-reason-for={row.ticker}>
                      <td colSpan={7} className="px-4 py-3">{reasonBody(row)}</td>
                    </tr>
                  )}
                </React.Fragment>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <ul className="divide-y divide-edge" aria-label={`${stage.name} 종목`} data-testid="value-chain-stocks">
          {stocks.map((row) => (
            <li key={row.ticker} className="px-4 py-3" data-ticker={row.ticker}>
              {name(row)}
              <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-2 text-table">
                <div className="min-w-0">
                  <dt className="text-meta text-ink-muted">시가총액</dt>
                  <dd className="num mt-0.5 whitespace-nowrap text-ink">{fmtKrwSize(row.mktcap, unit.mktcap)}</dd>
                </div>
                <div className="min-w-0">
                  <dt className="text-meta text-ink-muted">{returnLabel}</dt>
                  <dd className="mt-0.5"><Change text={returnText(row.returns[period.key])} /></dd>
                </div>
                <div className="min-w-0">
                  <dt className="text-meta text-ink-muted">외국인 5일</dt>
                  <dd className="mt-0.5"><Change text={fmtKrw(row.flows.frgn, unit.frgn)} /></dd>
                </div>
                <div className="min-w-0">
                  <dt className="text-meta text-ink-muted">기관 5일</dt>
                  <dd className="mt-0.5"><Change text={fmtKrw(row.flows.inst, unit.inst)} /></dd>
                </div>
                <div className="min-w-0">
                  <dt className="text-meta text-ink-muted">체인 매출 비중</dt>
                  <dd className="mt-0.5">{share(row)}</dd>
                </div>
                <div className="min-w-0">
                  <dt className="text-meta text-ink-muted">근거</dt>
                  <dd className="mt-0.5 flex flex-col items-start gap-1">
                    {source(row)}
                    {reasonToggle(row)}
                  </dd>
                </div>
              </dl>
              {reasonOpen === row.ticker && (
                <div className="mt-3 rounded-lg border border-edge bg-raised/25 px-3 py-2.5" data-reason-for={row.ticker}>
                  {reasonBody(row)}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- 노선도

// 단계 미정 — 체인 편입은 공시로 확인했지만 단계별 매출 금액이 없어 가장 큰 몫의 단계를 정하지 않은 종목. 노선 위
// 어느 역에도 두지 않고(단계를 단정하지 않는다) 노선 아래 따로 둔다. 체인 수익률에는 들어 있다.
function UnstagedBlock({
  stage,
  period,
  open,
  panelId,
  onToggle,
}: {
  stage: ValueChainStage;
  period: ValueChainPeriodId;
  open: boolean;
  panelId: string;
  onToggle: () => void;
}) {
  const values = stage.periods[period];
  return (
    <div
      className={`mt-4 rounded-lg border bg-raised/40 p-3 ${open ? "border-primary-400" : "border-edge"}`}
      data-stage={stage.key}
      data-testid="value-chain-unstaged"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h3 className="break-keep text-body font-semibold text-ink">
          {UNSTAGED_NAME} <span className="num font-normal text-ink-muted">{stage.members}개</span>
        </h3>
        <p className="flex flex-wrap items-baseline gap-x-3 text-meta text-ink-muted">
          <span className="whitespace-nowrap">
            시총가중 <Change text={returnText(values.cap_weighted)} className="text-table" />
          </span>
          <span className="whitespace-nowrap">
            체인 시총 비중 <span className="num text-ink-secondary">{weightText(values.chain_weight)}</span>
          </span>
        </p>
      </div>
      <p className="mt-1 break-keep text-meta leading-5 text-ink-muted">
        체인에 드는 것은 공시로 확인했지만 단계별 매출 금액이 없어 가장 큰 몫의 단계를 정하지 않은 종목입니다. 체인
        수익률에는 넣고, 위 단계 값에서는 뺐습니다.
      </p>
      <button
        type="button"
        className={`mt-3 flex w-full items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-meta font-medium transition-colors ${
          open
            ? "border-primary-400 bg-primary-500/15 text-primary-300"
            : "border-edge text-ink-secondary hover:border-edge-strong hover:text-ink"
        }`}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={onToggle}
      >
        <span>
          {UNSTAGED_NAME} 종목 {stage.members}개 {open ? "접기" : "보기"}
        </span>
        <ChevronDown aria-hidden size={14} className={`shrink-0 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
    </div>
  );
}

function StationMap({ report, chainKey, period }: { report: Report; chainKey: string; period: ValueChainPeriod }) {
  const chain = report.chains.find((item) => item.key === chainKey) ?? report.chains[0];
  const wrapRef = useRef<HTMLDivElement>(null);
  const wide = useWide(wrapRef);
  const [openKey, setOpenKey] = useState<string | null>(null);
  const [reasonOpen, setReasonOpen] = useState<string | null>(null);
  const panelId = useId();
  const stages = chain.stages;
  const unstaged = chain.unstaged;
  const openStage = [...stages, ...(unstaged ? [unstaged] : [])].find((stage) => stage.key === openKey) ?? null;
  const panel = (stage: ValueChainStage) => (
    <StockPanel
      report={report}
      chain={chain}
      stage={stage}
      period={period}
      wide={wide}
      id={panelId}
      reasonOpen={reasonOpen}
      onToggleReason={(ticker) => setReasonOpen((current) => toggleStage(current, ticker))}
    />
  );

  return (
    <section
      aria-label={`${chain.name} 노선도`}
      className="min-w-0 overflow-hidden rounded-xl border border-edge bg-surface"
      data-layout={wide ? "across" : "down"}
    >
      <p className="break-keep border-b border-edge bg-raised/30 px-4 py-2.5 text-meta leading-5 text-ink-secondary">
        역은 앞 단계부터 완성 단계까지 순서대로입니다. 수익률은 {period.label}, 수급은 5거래일 합계이고, 종목 보기를 누르면 그
        단계의 종목과 근거 공시가 열립니다.
      </p>
      <div className="p-4">
        <div ref={wrapRef} className="min-w-0">
          <ol
            aria-label={`${chain.name} 단계`}
            className={wide ? "grid" : "flex flex-col"}
            style={wide ? { gridTemplateColumns: `repeat(${stages.length}, minmax(0, 1fr))` } : undefined}
          >
            {stages.map((stage, index) => (
              <Station
                key={stage.key}
                report={report}
                stage={stage}
                period={period.key}
                index={index}
                count={stages.length}
                wide={wide}
                open={openKey === stage.key}
                panelId={panelId}
                onToggle={() => {
                  setOpenKey((current) => toggleStage(current, stage.key));
                  setReasonOpen(null);
                }}
              >
                {!wide && openKey === stage.key && panel(stage)}
              </Station>
            ))}
          </ol>
          {unstaged && (
            <UnstagedBlock
              stage={unstaged}
              period={period.key}
              open={openKey === unstaged.key}
              panelId={panelId}
              onToggle={() => {
                setOpenKey((current) => toggleStage(current, unstaged.key));
                setReasonOpen(null);
              }}
            />
          )}
          {!wide && unstaged && openKey === unstaged.key && panel(unstaged)}
          {wide && openStage && panel(openStage)}
        </div>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- 보고서

function Warnings({ report }: { report: Report }) {
  const { warnings, missing_members: missing } = report.coverage;
  if (warnings.length === 0 && missing.length === 0) return null;
  return (
    <section
      aria-label="확인할 점"
      className="rounded-xl border border-status-warn/40 bg-status-warn/10 px-4 py-3 text-body leading-6 text-ink"
    >
      <ul className="space-y-1.5">
        {warnings.map((warning) => (
          <li key={warning} className="flex items-start gap-2 break-keep">
            <StatusIcon level="warn" size={14} className="mt-1" />
            <span className="min-w-0">{warning}</span>
          </li>
        ))}
      </ul>
      {missing.length > 0 && (
        <div className="mt-2 border-t border-status-warn/30 pt-2">
          <p className="text-meta font-medium text-ink-secondary">기준일 시세 없는 편입 종목 {missing.length}개</p>
          <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-table" aria-label="기준일 시세 없는 편입 종목">
            {missing.map((member) => (
              <li key={member.ticker} className="break-keep">
                {member.name} <span className="num text-meta text-ink-muted">{member.ticker}</span>{" "}
                <span className="text-meta text-ink-secondary">{placeOf(member, report.chains)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function ReportView({ report }: { report: Report }) {
  const params = useSearchParams();
  const chainKey = pickChain(report.chains, params.get(CHAIN_PARAM)) ?? report.chains[0].key;
  const periodKey = pickPeriod(report.periods, params.get(PERIOD_PARAM));
  const chain = report.chains.find((item) => item.key === chainKey) ?? report.chains[0];
  const period = report.periods.find((item) => item.key === periodKey) ?? report.periods[report.periods.length - 1];
  const summary = chain.periods[period.key];
  const { coverage } = report;
  const flows = report.flows;
  const skipped = flows.missing_sessions.map((iso) => day(report, iso));

  return (
    <div className="flex min-w-0 flex-col gap-5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div role="group" aria-label="체인" className="flex flex-wrap gap-1.5">
          {report.chains.map((item) => (
            <button
              key={item.key}
              type="button"
              className="filter-chip"
              aria-pressed={item.key === chain.key}
              onClick={() => pushQuery({ [CHAIN_PARAM]: item.key })}
            >
              {item.name}
            </button>
          ))}
        </div>
        <div role="group" aria-label="기간" className="flex flex-wrap gap-1.5">
          {report.periods.map((item) => (
            <button
              key={item.key}
              type="button"
              className="filter-chip"
              aria-pressed={item.key === period.key}
              onClick={() => pushQuery({ [PERIOD_PARAM]: item.key })}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>
      <div className="flex min-w-0 flex-col gap-3">
        <PanelHeader
          size="section"
          title={summary.sentence ?? `${chain.name} 체인`}
          claim={summary.sentence ? "사실" : undefined}
        />
        {!summary.sentence && (
          <p className="break-keep text-body text-ink-secondary">이 기간에는 계산한 체인 수익률이 없습니다.</p>
        )}
        {summary.divergence && (
          <p className="flex items-start gap-2.5 break-keep text-body text-ink-secondary" data-testid="value-chain-divergence">
            <span className="shrink-0 pt-0.5"><ClaimTag kind="사실" /></span>
            <span className="min-w-0">{summary.divergence.sentence}</span>
          </p>
        )}
        <p className="break-keep text-meta leading-5 text-ink-muted">
          {period.label} 수익률 {period.start ? `${day(report, period.start)} → ${day(report, report.as_of)}` : "시작일 없음"}(
          {period.sessions}거래일) · 수급{" "}
          {flows.start && flows.end ? `${day(report, flows.start)}~${day(report, flows.end)} ${flows.sessions}거래일` : "없음"}
          {skipped.length > 0 && ` · 수급 없는 날 ${skipped.join(", ")} 건너뜀`}
        </p>
      </div>
      <DataState
        status={report.data_state.status}
        asOf={`${day(report, report.as_of)} 장 마감`}
        source={report.data_state.source}
        cadence={`${report.data_state.cadence} 갱신`}
      />
      <Warnings report={report} />
      <StationMap key={chain.key} report={report} chainKey={chain.key} period={period} />
      <ValueChainNews chain={chain} period={period} asOf={report.as_of} />
      <div className="rounded-xl border border-edge bg-surface px-4 py-3">
        <CoverageLine
          label="네 체인 편입"
          covered={coverage.members}
          unit="종목"
          extra={`집계 ${coverage.aggregated} · 거래 적음 ${coverage.thin} · 기준일 시세 없음 ${coverage.missing} · 분류표 ${coverage.classification_version} · 근거 ${coverage.basis_period}`}
        />
      </div>
      <MethodNote>
        <ul className="list-disc space-y-2 pl-4 marker:text-ink-muted">
          {report.method.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
          <li>값이 없거나 계산할 수 없으면 0이 아니라 &lsquo;—&rsquo;로 둡니다.</li>
        </ul>
      </MethodNote>
    </div>
  );
}

/** Value chains on the /insight sectors tab (spec 2026-12-11 value-chain §4). */
export default function ValueChainSection() {
  const { data, isFetching, error, refetch } = useFetchInsightValueChainQuery();
  const report = isBuilt(data) ? data : undefined;

  let body: React.ReactNode;
  if (!data && error) {
    body = (
      <div className="card">
        <ErrorState message="가치사슬을 불러오지 못했습니다" onRetry={refetch} />
      </div>
    );
  } else if (!data) {
    body = <LoadingState label="가치사슬을 불러오는 중…" />;
  } else if (!report) {
    body = (
      <div className="card" role="status">
        <EmptyState
          title="가치사슬이 아직 만들어지지 않았습니다"
          hint="정기 회차(21시) 뒤 다시 확인해 주세요. 첫 계산이 끝나기 전에는 숫자를 채우지 않습니다."
        />
      </div>
    );
  } else {
    body = <ReportView report={report} />;
  }

  return (
    <section
      aria-label="가치사슬"
      aria-busy={isFetching}
      data-testid="value-chain"
      className="flex min-w-0 flex-col gap-4 border-t border-edge pt-8"
    >
      <div className="space-y-1">
        <p className="text-body font-semibold text-ink">가치사슬</p>
        <p className="break-keep text-meta leading-5 text-ink-muted">
          반도체·2차전지·조선·방산에서 체인 관련 매출이 절반 이상인 종목을 공급망 단계별로 묶었습니다.
        </p>
      </div>
      {body}
    </section>
  );
}
