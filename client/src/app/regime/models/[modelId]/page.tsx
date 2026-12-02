"use client";

// 국면 모델 상세 /regime/models/[modelId] (설계 §9.4). 머리(이름·기관·충실도·증거·원문·지역·갱신, F3·F4면 대체 첫 줄)
// 다음에 CaseSection 다섯 개 — 01 지금 국면, 02 국면의 변화(가격·실시간/사후 레인), 03 판정 지표, 04 결과(탭을 처음 열 때
// 평가를 부른다), 05 규칙과 한계.
// - URL: ?region=kr|us(명세 regions만, 기본 us), ?mode=realtime|revised(기본 realtime). pushState로 바꾸므로 새로고침·
//   뒤로가기가 같은 상태를 되살린다. URL 지역을 다루지 않는 모델이면(unknown_region) 명세의 다른 지역을 쓴다.
// - 기간(5년·10년·전체 → 시계열 요청 from)은 이 화면의 상태다. 국면 차트와 판정 지표는 같은 from으로 x를 맞춘다.
// - 응답이 `{}`·available:false·오류여도 깨지지 않는다. 없는 모델(404)은 "없는 모델입니다"다. 문구는 관찰형이다(§9.5).
import React, { Suspense, use, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, ExternalLink } from "lucide-react";
import type {
  RegimeModelDetail,
  RegimeModelSpecJson,
  RegimeRegionParam,
  RegimeSeries,
  RegimeSeriesMode,
  RegimeUnavailable,
} from "@/state/api";
import { isAvailable, useFetchRegimeModelQuery, useFetchRegimeModelSeriesQuery } from "@/state/api";
import PageHeader from "@/components/ui/PageHeader";
import CaseSection from "@/components/ui/CaseSection";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import RegimeTimelineChart from "@/components/charts/RegimeTimelineChart";
import { pushQuery } from "@/lib/urlQuery";
import { decisionDay } from "@/lib/regimeScale.mjs";
import {
  CADENCE_KO,
  HORIZON_KO,
  REGION_KO,
  StateChip,
  UnitStatusBadge,
  decisionTime,
  formatScore,
  questionLabel,
} from "../../synthesis/parts";
import { strongestEvidence } from "../../catalog/RegimeCatalog";
import IndicatorPanels from "./IndicatorPanels";
import ResultTabs from "./ResultTabs";

const CATALOG_HREF = "/regime?section=models";
const FIDELITY_KO: Record<string, string> = {
  F1: "원형 재현",
  F2: "공표값 사용",
  F3: "대체 입력",
  F4: "한국 적용",
  F5: "Insight 자체",
};
const KIND_KO: Record<string, string> = { rule: "규칙", published: "공표값", estimated: "추정 모형" };
const QUALITY_NOTE: Record<string, string> = {
  market: "시장 가격 — 사후 수정이 없는 값으로 판정",
  vintage: "실제 빈티지 — 그날까지 공표된 값으로 판정",
  lag_rule: "당시 공표값이 아니라 최신 수정값으로 재현",
};
const MODES: { value: RegimeSeriesMode; label: string }[] = [
  { value: "realtime", label: "실시간" },
  { value: "revised", label: "사후" },
];
// 고른 이력의 설명(RU16). 실시간 이력은 시점 품질에 따라 다르다 — lag_rule 모델은 그날 공표된 값이 아니라 발표 시차 규칙만 쓴다.
const REALTIME_NOTE = "실시간 — 각 판정일에 그날까지 공표된 값만으로 다시 판정한 이력입니다.";
const REALTIME_LAG_RULE_NOTE =
  "실시간 — 판정일마다 발표 시차 규칙을 적용해 다시 판정한 이력입니다. 빗금 구간은 당시 공표값이 아니라 최신 수정값으로 재현했습니다.";
const REVISED_NOTE = "사후 — 지금 데이터로 다시 그린 이력입니다. 과거로 소급하는 모델은 사후 레인이 더 일찍 바뀝니다.";
const SAME_MARKET = "시장 가격 모델이라 사후 수정이 없어 두 이력이 같습니다";
const SAME_LAG_RULE = "당시 공표값이 없어 최신 수정값으로 재현한 모델이라 두 이력이 같습니다";
// 판정이 아직 없을 때의 설명 — 단위 상태가 원인을 알리면 그 원인을 적는다(입력 자료 없음은 재구축이 아니라 자료를 기다린다).
const NO_DECISION_NOTE: Record<string, string> = {
  input_missing: "판정에 쓰는 입력 자료가 아직 없어 이 지역의 판정을 계산하지 못했습니다.",
};
const NO_DECISION_DEFAULT = "재구축 회차가 이 모델의 판정을 만들면 마지막 실시간 판정이 여기에 표시됩니다.";
const PERIODS = [
  { key: "5y", label: "5년", years: 5 },
  { key: "10y", label: "10년", years: 10 },
  { key: "all", label: "전체", years: null },
] as const;
type PeriodKey = (typeof PERIODS)[number]["key"];
const SECTIONS = [
  ["regime-now", "01", "지금 국면"],
  ["regime-change", "02", "국면의 변화"],
  ["regime-indicators", "03", "판정 지표"],
  ["regime-results", "04", "결과"],
  ["regime-rules", "05", "규칙과 한계"],
] as const;

type Spec = RegimeModelSpecJson;

function list<T>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : [];
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function regionParam(value: unknown): RegimeRegionParam | null {
  const text = String(value ?? "").toLowerCase();
  return text === "kr" || text === "us" ? text : null;
}

/** RTK Query 오류가 404(없는 모델)인가. */
function isNotFound(error: unknown): boolean {
  return isObject(error) && error.status === 404;
}

/** 사용할 수 없음 본문({available:false, reason, detail})의 글자 필드. 없으면 undefined. */
function fieldOf(value: unknown, key: "detail" | "reason"): string | undefined {
  return isObject(value) && typeof value[key] === "string" ? (value[key] as string) : undefined;
}

/** 명세 없이 온 상세(`{}`·모양이 다른 본문)는 쓰지 않는다. */
function usableDetail(value: RegimeModelDetail | RegimeUnavailable | undefined): RegimeModelDetail | null {
  return isAvailable<RegimeModelDetail>(value) && isObject(value.spec) ? value : null;
}

/** 오늘(브라우저 날짜)에서 years년 앞의 날("YYYY-MM-DD"). 전체면 undefined — from을 보내지 않는다. */
function periodFrom(period: PeriodKey): string | undefined {
  const years = PERIODS.find((item) => item.key === period)?.years;
  if (years == null) return undefined;
  const day = new Date();
  day.setFullYear(day.getFullYear() - years);
  const month = String(day.getMonth() + 1).padStart(2, "0");
  return `${day.getFullYear()}-${month}-${String(day.getDate()).padStart(2, "0")}`;
}

/** "{기관} ({연도})" — 기관 문자열에 연도가 이미 있으면("Lunde & Timmermann (2004, JBES)") 다시 붙이지 않는다. */
function institutionText(spec: Spec): string {
  const institution = String(spec.institution ?? "").trim();
  const year = spec.year ? String(spec.year) : "";
  if (!year || institution.includes(year)) return institution;
  return institution ? `${institution} (${year})` : year;
}

function stateLabel(spec: Spec, code: string | null | undefined): string {
  if (!code) return "—";
  return list<Spec["states"][number]>(spec.states).find((state) => state?.code === code)?.label_ko || code;
}

function formatNumber(value: number, decimals: number | undefined, unit: string | undefined): string {
  const digits = Math.min(6, Math.max(0, Math.trunc(decimals ?? 2)));
  return `${value.toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits })}${unit ?? ""}`;
}

/** 명세 점수의 임계([이름, 값]) 가운데 수가 있는 것. */
function scoreThresholds(score: Spec["score"] | undefined): [string, number][] {
  return list<[string, number]>(score?.thresholds).filter(
    (item) => Array.isArray(item) && typeof item[1] === "number" && Number.isFinite(item[1]),
  );
}

/** "약세 전환 -15.00% · 강세 전환 20.00%" — 이름은 본문 글꼴, 값만 고정폭이다. */
function ThresholdText({ score }: { score: Spec["score"] | undefined }) {
  return (
    <>
      {scoreThresholds(score).map(([name, value], i) => (
        <React.Fragment key={`${name}-${value}`}>
          {i > 0 && " · "}
          {name} <span className="num">{formatNumber(value, score?.decimals, score?.unit)}</span>
        </React.Fragment>
      ))}
    </>
  );
}

/** http(s) 주소만 바깥 링크로 둔다(명세의 코드 경로 같은 값은 글자로 보인다). */
function externalUrl(url: unknown): string | null {
  return typeof url === "string" && /^https?:\/\//i.test(url) ? url : null;
}

/** 고른 이력에 lag_rule(빈티지가 없어 최신 수정값으로 재현) 구간이 있는가 — 시계열이 오기 전에는 지금 판정의 시점 품질. */
function hasLagRule(series: RegimeSeries | null, detail: RegimeModelDetail | null): boolean {
  return series
    ? list<{ quality?: string }>(series.vintage_segments).some((segment) => segment?.quality === "lag_rule")
    : detail?.current?.vintage_quality === "lag_rule";
}

/** 두 이력이 같을 때의 주석 — 시장 가격 모델과, 빈티지가 없어 최신 수정값으로 재현한(lag_rule) 모델을 가른다. */
function sameHistoryNote(series: RegimeSeries | null, detail: RegimeModelDetail | null): string {
  return hasLagRule(series, detail) ? SAME_LAG_RULE : SAME_MARKET;
}

/** 고른 이력의 설명 한 줄(RU16). */
function modeNote(mode: RegimeSeriesMode, lagRule: boolean): string {
  if (mode === "revised") return REVISED_NOTE;
  return lagRule ? REALTIME_LAG_RULE_NOTE : REALTIME_NOTE;
}

/**
 * 목차 링크 — 그 구획으로 스크롤한다. 조각(#) 링크의 기본 이동은 상태가 null인 기록 항목을 만들고 Next는 그 popstate를
 * 무시하므로, 그 뒤 ?mode=를 바꾸고 뒤로 가면 주소만 돌아가고 화면(useSearchParams)은 그대로 남는다. 그래서 기본 이동을 막고,
 * 주소의 #구획은 Next가 감싼 replaceState로 바꾼다 — 라우터 상태를 옮겨 적고 기록 항목을 늘리지 않는다. 새 탭 열기 같은
 * 수정 키 클릭은 브라우저에 맡긴다. 포커스는 구획 제목으로 옮긴다(조각 이동이 하던 순차 탐색 시작점).
 */
function jumpToSection(event: React.MouseEvent<HTMLAnchorElement>, id: string) {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const section = document.getElementById(id);
  if (!section) return;
  event.preventDefault();
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  section.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
  window.history.replaceState(null, "", `#${id}`);
  const heading = document.getElementById(`${id}-title`);
  if (heading) {
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  }
}

// ---- 공용 조각 ------------------------------------------------------------------------------------------

function CatalogLink({ region }: { region: RegimeRegionParam }) {
  return (
    <Link
      prefetch={false}
      href={`${CATALOG_HREF}&region=${region}`}
      className="btn-ghost inline-flex items-center gap-2 text-sm"
    >
      <ArrowLeft size={16} aria-hidden />
      국면 모델 목록
    </Link>
  );
}

/** 상세를 그릴 수 없을 때(불러오는 중·없는 모델·오류·빈 응답)의 틀. */
function DetailShell({ modelId, region, children }: {
  modelId: string;
  region: RegimeRegionParam;
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-6 pb-16">
      <PageHeader eyebrow="국면 모델" title="모델 상세" meta={<span>{modelId}</span>} actions={<CatalogLink region={region} />} />
      <div className="card">{children}</div>
    </div>
  );
}

function SourceLink({ source }: { source: Spec["sources"][number] }) {
  const href = externalUrl(source?.url);
  const title = String(source?.title || source?.url || "");
  if (!href) {
    return (
      <span className="break-words text-ink">
        {title}
        {source?.url && source.url !== title && <span className="ml-1 break-all font-mono text-xs text-ink-muted">{source.url}</span>}
      </span>
    );
  }
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="break-words text-primary-300 underline-offset-2 hover:underline"
    >
      {title}
      <ExternalLink size={12} aria-hidden className="ml-1 inline-block align-baseline" />
      <span className="sr-only"> (새 창)</span>
    </a>
  );
}

// ---- 머리 ----------------------------------------------------------------------------------------------

function ModelHeader({ spec, detail, region, onRegion }: {
  spec: Spec;
  /** 이 지역의 상세(입력 관측일) — 지역을 바꾸는 동안에는 없다. */
  detail: RegimeModelDetail | null;
  region: RegimeRegionParam;
  onRegion: (region: RegimeRegionParam) => void;
}) {
  const evidence = strongestEvidence(spec);
  const originals = list<Spec["sources"][number]>(spec.sources).filter((source) => source?.evidence === evidence);
  const regions = list<string>(spec.regions)
    .map(regionParam)
    .filter((code, i, all): code is RegimeRegionParam => code !== null && all.indexOf(code) === i);
  const inputs = list<Spec["inputs"][number]>(spec.inputs);
  const asOf = Object.entries(isObject(detail?.inputs_as_of) ? detail.inputs_as_of : {})
    .filter((entry): entry is [string, string] => typeof entry[1] === "string")
    .map(([key, day]) => ({ key, name: inputs.find((input) => input?.id === key)?.source || key, day }));
  const substitution = spec.fidelity === "F3" || spec.fidelity === "F4" ? list<string>(spec.substitutions)[0] : undefined;
  const institution = institutionText(spec);
  const cadence = spec.cadence ? (CADENCE_KO[spec.cadence] ?? spec.cadence) : "";
  const timing = [spec.horizon ? (HORIZON_KO[spec.horizon] ?? spec.horizon) : "", cadence && `${cadence} 판정`].filter(Boolean);
  const meta = [spec.id, spec.version ? `버전 ${spec.version}` : "", spec.kind ? (KIND_KO[spec.kind] ?? spec.kind) : ""].filter(Boolean);
  return (
    <>
      <PageHeader
        eyebrow={spec.question ? `국면 모델 · ${questionLabel(spec.question)}` : "국면 모델"}
        title={
          <>
            {spec.name_ko || spec.id}
            {institution && (
              <span className="text-lg font-medium tracking-[-0.02em] text-ink-secondary md:text-xl"> · {institution}</span>
            )}
          </>
        }
        description={spec.authors ? `저자 ${spec.authors}` : undefined}
        meta={meta.map((item, i) => (
          <React.Fragment key={item}>
            {i > 0 && <span>·</span>}
            <span>{item}</span>
          </React.Fragment>
        ))}
        actions={<CatalogLink region={region} />}
      />
      <div className="flex flex-col gap-3 rounded-2xl border border-edge bg-surface px-5 py-4">
        <div className="flex flex-wrap items-center gap-2">
          {spec.fidelity && (
            <span className="badge border border-edge bg-raised text-ink">
              {`${spec.fidelity} ${FIDELITY_KO[spec.fidelity] ?? ""}`.trim()}
            </span>
          )}
          <span className="badge border border-edge bg-raised text-ink-secondary">증거 {evidence}</span>
          {timing.length > 0 && <span className="text-xs text-ink-muted">{timing.join(" · ")}</span>}
        </div>
        {originals.length > 0 && (
          <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-xs leading-5">
            <span className="shrink-0 text-ink-muted">원문 링크</span>
            {originals.map((source, i) => (
              <span key={`${source.url}-${i}`} className="min-w-0">
                <SourceLink source={source} />
              </span>
            ))}
          </p>
        )}
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
          {regions.length > 0 && (
            <div role="group" aria-label="모델 지역" className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-xs text-ink-muted">지역</span>
              {regions.map((code) => (
                <button
                  key={code}
                  type="button"
                  className="filter-chip"
                  aria-pressed={region === code}
                  onClick={() => onRegion(code)}
                >
                  {REGION_KO[code]}
                </button>
              ))}
            </div>
          )}
          {(cadence || asOf.length > 0) && (
            <p className="text-xs leading-5 text-ink-muted">
              {cadence && `갱신 ${cadence}`}
              {asOf.map((item, i) => (
                <span key={item.key}>
                  {cadence || i > 0 ? " · " : ""}입력 {item.name} <span className="num">{item.day}</span>까지
                </span>
              ))}
            </p>
          )}
        </div>
        {substitution && (
          <p className="text-xs leading-5 text-ink-secondary">
            <span className="text-ink-muted">대체 · </span>
            {substitution}
          </p>
        )}
      </div>
    </>
  );
}

// ---- 01 지금 국면 -----------------------------------------------------------------------------------------

function Fact({ label, value, mono = false }: { label: string; value: React.ReactNode; mono?: boolean }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-ink-muted">{label}</dt>
      <dd className={`mt-0.5 break-words text-sm text-ink ${mono ? "num" : ""}`}>{value}</dd>
    </div>
  );
}

function NowCard({ detail, spec }: { detail: RegimeModelDetail; spec: Spec }) {
  const current = isObject(detail.current) ? detail.current : null;
  const status = detail.unit_status;
  const statusNote = status && status !== "ok" && detail.unit_message ? detail.unit_message : null;
  if (!current) {
    return (
      <div className="card space-y-3">
        <p className="text-base font-medium text-ink">아직 판정이 없습니다</p>
        <div className="flex flex-wrap items-center gap-2 text-xs text-ink-muted">
          <UnitStatusBadge status={status} />
          {statusNote && <span>{statusNote}</span>}
        </div>
        <p className="text-xs leading-5 text-ink-muted">
          {status && Object.hasOwn(NO_DECISION_NOTE, status) ? NO_DECISION_NOTE[status] : NO_DECISION_DEFAULT}
        </p>
      </div>
    );
  }
  const code = current.state?.code;
  const label = (code && stateLabel(spec, code)) || current.state?.label_ko || "—";
  const change = current.last_change;
  return (
    <div className="card space-y-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <StateChip
          question={spec.question}
          scale={spec.scale}
          scaleValue={current.state?.scale_value}
          symbol={current.state?.symbol}
          label={label}
          hatched={current.vintage_quality === "lag_rule"}
        />
        <p className="text-sm text-ink-secondary">
          마지막 실시간 판정은 <strong className="font-semibold text-ink">{label}</strong>입니다.
        </p>
        <UnitStatusBadge status={status} />
      </div>
      {statusNote && <p className="text-xs leading-5 text-ink-muted">{statusNote}</p>}
      <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
        {current.score && <Fact label={current.score.label_ko || "점수"} value={formatScore(current.score)} mono />}
        {scoreThresholds(spec.score).length > 0 && <Fact label="임계" value={<ThresholdText score={spec.score} />} />}
        <Fact
          label="판정일"
          value={`${decisionDay(current.decision_date)} ${decisionTime(current.decision_date)} KST`.trim()}
          mono
        />
        <Fact label="참조기간" value={current.ref_period || "—"} mono />
        {change?.decision_date && (
          <Fact
            label="이 상태가 시작된 판정일"
            value={
              <>
                <span className="num">{decisionDay(change.decision_date)}</span> · 이전 {stateLabel(spec, change.from_state)}
              </>
            }
          />
        )}
        <Fact label="시점 품질" value={QUALITY_NOTE[current.vintage_quality] ?? current.vintage_quality ?? "—"} />
      </dl>
      <p className="text-xs leading-5 text-ink-muted">
        판정일은 그 판정을 알 수 있었던 날(KST), 참조기간은 자료가 가리키는 기간입니다.
      </p>
    </div>
  );
}

// ---- 02 국면의 변화 · 03 판정 지표 ---------------------------------------------------------------------------

interface SeriesState {
  /** 이 요청의 응답(불러오는 중이면 undefined). */
  response: unknown;
  /** 그릴 수 있는 시계열. */
  series: RegimeSeries | null;
  failed: boolean;
  retry: () => void;
}

function ChangeControls({ mode, onMode, period, onPeriod, sameNote, note }: {
  mode: RegimeSeriesMode;
  onMode: (mode: RegimeSeriesMode) => void;
  period: PeriodKey;
  onPeriod: (period: PeriodKey) => void;
  sameNote: string | null;
  /** 고른 이력의 설명(modeNote). */
  note: string;
}) {
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2">
          <div className="segmented-control" role="group" aria-label="이력 기준">
            {MODES.map((item) => (
              <button key={item.value} type="button" aria-pressed={mode === item.value} onClick={() => onMode(item.value)}>
                {item.label}
              </button>
            ))}
          </div>
          {sameNote && <p className="min-w-0 text-xs leading-5 text-ink-muted">{sameNote}</p>}
        </div>
        <div role="group" aria-label="기간" className="flex flex-wrap items-center gap-1.5">
          {PERIODS.map((item) => (
            <button
              key={item.key}
              type="button"
              className="filter-chip"
              aria-pressed={period === item.key}
              onClick={() => onPeriod(item.key)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>
      <p className="text-xs leading-5 text-ink-secondary">{note}</p>
    </div>
  );
}

function ChangeChart({ state, spec, stateLabels, from }: {
  state: SeriesState;
  spec: Spec;
  stateLabels: Record<string, string>;
  from: string | undefined;
}) {
  let body: React.ReactNode;
  if (state.failed) {
    body = <ErrorState message="국면 이력을 불러오지 못했습니다" onRetry={state.retry} />;
  } else if (state.response === undefined) {
    body = <LoadingState label="국면 이력을 불러오는 중…" className="min-h-[22rem]" />;
  } else if (!state.series) {
    body = <EmptyState title="국면 이력을 그릴 수 없습니다" hint={fieldOf(state.response, "detail")} />;
  } else {
    body = (
      <RegimeTimelineChart
        series={state.series}
        scale={spec.scale}
        question={spec.question}
        stateLabels={stateLabels}
        from={from}
      />
    );
  }
  // data-mode: 그린 시계열의 이력(응답의 mode) — 스모크가 뒤로가기 뒤 어느 이력이 그려졌는지 본다.
  return <div className="card" data-mode={state.series?.mode}>{body}</div>;
}

function IndicatorCard({ state, from, mode }: { state: SeriesState; from: string | undefined; mode: RegimeSeriesMode }) {
  let body: React.ReactNode;
  if (state.failed) {
    body = (
      <p className="text-sm leading-6 text-ink-muted">
        국면 이력을 불러오지 못해 판정 지표를 그리지 않았습니다. 02 국면의 변화에서 다시 시도할 수 있습니다.
      </p>
    );
  } else if (state.response === undefined) {
    body = <LoadingState label="판정 지표를 불러오는 중…" />;
  } else if (!state.series) {
    body = <EmptyState title="판정 지표를 그릴 수 없습니다" hint={fieldOf(state.response, "detail")} />;
  } else {
    body = <IndicatorPanels series={state.series} from={from} mode={mode} />;
  }
  return <div className="card">{body}</div>;
}

// ---- 05 규칙과 한계 ---------------------------------------------------------------------------------------

function RuleBlock({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-2">
      <h3 className="text-sm font-semibold text-ink">{title}</h3>
      {children}
    </section>
  );
}

function RulesCard({ spec }: { spec: Spec }) {
  const states = list<Spec["states"][number]>(spec.states).filter(isObject);
  const inputs = list<Spec["inputs"][number]>(spec.inputs).filter(isObject);
  const substitutions = list<string>(spec.substitutions).filter((line) => typeof line === "string" && line);
  const limitations = list<string>(spec.limitations_ko).filter((line) => typeof line === "string" && line);
  const sources = list<Spec["sources"][number]>(spec.sources).filter(isObject);
  const variants = list<string>(spec.variants);
  const score = spec.score;
  return (
    <div className="card space-y-6">
      <RuleBlock title="규칙">
        <p className="text-sm leading-7 text-ink">{spec.rule_ko || "명세에 규칙 설명이 없습니다."}</p>
        {variants.length > 1 && (
          <p className="text-xs leading-5 text-ink-muted">
            기본 변형 <span className="num">{variants[0]}</span> · 함께 계산하는 변형{" "}
            <span className="num">{variants.slice(1).join(", ")}</span>
          </p>
        )}
      </RuleBlock>
      {states.length > 0 && (
        <RuleBlock title="상태 정의">
          <ul className="space-y-2.5">
            {states.map((state) => (
              <li key={state.code} className="flex flex-col gap-1.5 sm:flex-row sm:items-start sm:gap-3">
                <span className="shrink-0 sm:w-28">
                  <StateChip question={spec.question} scale={spec.scale} scaleValue={state.scale_value} label={state.label_ko} />
                </span>
                <p className="min-w-0 text-sm leading-6 text-ink-secondary">{state.description_ko || "—"}</p>
              </li>
            ))}
          </ul>
        </RuleBlock>
      )}
      {score && (
        <RuleBlock title="점수와 임계">
          <p className="text-sm leading-6 text-ink-secondary">
            {score.name_ko}
            {score.unit && <span className="text-ink-muted"> · 단위 {score.unit}</span>}
            <span className="text-ink-muted"> · 소수 {score.decimals}자리</span>
          </p>
          {scoreThresholds(score).length > 0 && (
            <p className="text-xs leading-5 text-ink-muted">
              임계 <ThresholdText score={score} />
            </p>
          )}
        </RuleBlock>
      )}
      {inputs.length > 0 && (
        <RuleBlock title="입력">
          <ul className="space-y-1 text-sm leading-6 text-ink-secondary">
            {inputs.map((input) => (
              <li key={input.id}>
                <span className="text-ink">{input.source || input.id}</span>
                {input.transform_ko && <span className="text-ink-muted"> · {input.transform_ko}</span>}
              </li>
            ))}
          </ul>
        </RuleBlock>
      )}
      <RuleBlock title="원문 대비 차이(대체·적용)">
        {substitutions.length > 0 ? (
          <ul className="list-disc space-y-1 pl-5 text-sm leading-6 text-ink-secondary">
            {substitutions.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-ink-muted">명세에 적힌 대체 내역이 없습니다.</p>
        )}
      </RuleBlock>
      <RuleBlock title="한계">
        {limitations.length > 0 ? (
          <ul className="list-disc space-y-1.5 pl-5 text-sm leading-6 text-ink-secondary">
            {limitations.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-ink-muted">명세에 적힌 한계가 없습니다.</p>
        )}
      </RuleBlock>
      <RuleBlock title="출처">
        {sources.length > 0 ? (
          <ul className="space-y-2" aria-label="출처">
            {sources.map((source, i) => (
              <li key={`${source.url}-${i}`} className="flex flex-col gap-1 text-sm leading-6 sm:flex-row sm:items-baseline sm:gap-3">
                <span className="badge w-fit shrink-0 border border-edge bg-raised text-ink-secondary">
                  {source.evidence || "미확인"}
                </span>
                <span className="min-w-0">
                  <SourceLink source={source} />
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-ink-muted">명세에 출처가 없습니다.</p>
        )}
      </RuleBlock>
    </div>
  );
}

// ---- 화면 ----------------------------------------------------------------------------------------------

function ModelDetail({ modelId }: { modelId: string }) {
  const params = useSearchParams();
  const urlRegion = regionParam(params.get("region")) ?? "us";
  const mode: RegimeSeriesMode = params.get("mode") === "revised" ? "revised" : "realtime";
  const [period, setPeriod] = useState<PeriodKey>("10y");
  const from = useMemo(() => periodFrom(period), [period]);

  // URL 지역을 다루지 않는 모델이면(unknown_region — 응답에 명세가 없다) 다른 지역으로 한 번 더 묻는다. 지역은 둘뿐이라
  // 그 지역이 명세의 첫(유일한) 지역이다.
  const primary = useFetchRegimeModelQuery({ id: modelId, region: urlRegion });
  const uncovered = fieldOf(primary.currentData, "reason") === "unknown_region";
  const otherRegion: RegimeRegionParam = urlRegion === "kr" ? "us" : "kr";
  const fallback = useFetchRegimeModelQuery({ id: modelId, region: otherRegion }, { skip: !uncovered });
  const answer = uncovered ? fallback : primary;
  // 지역을 바꾸는 동안에는 직전 지역의 상세로 틀(명세)을 유지하고, 지역마다 다른 곳(01·입력 관측일)만 기다린다.
  const fresh = usableDetail(answer.currentData);
  const frame = fresh ?? usableDetail(answer.data);
  const region = (fresh && regionParam(fresh.region)) || (uncovered ? otherRegion : urlRegion);
  const spec = frame?.spec ?? null;

  const seriesQuery = useFetchRegimeModelSeriesQuery({ id: modelId, region, mode, from }, { skip: !frame });
  const seriesResponse = seriesQuery.currentData;
  const seriesState: SeriesState = {
    response: seriesResponse,
    series: isAvailable<RegimeSeries>(seriesResponse) ? seriesResponse : null,
    failed: Boolean(seriesQuery.error) && !seriesQuery.isFetching,
    retry: seriesQuery.refetch,
  };
  // 국면 차트의 memo 의존성이라 명세가 바뀔 때만 새로 만든다.
  const stateLabels = useMemo(
    () =>
      Object.fromEntries(
        list<Spec["states"][number]>(spec?.states)
          .filter((state) => isObject(state) && typeof state.code === "string")
          .map((state) => [state.code, state.label_ko || state.code]),
      ),
    [spec],
  );

  if (answer.error && !answer.isFetching) {
    return (
      <DetailShell modelId={modelId} region={urlRegion}>
        {isNotFound(answer.error) ? (
          <EmptyState
            title="없는 모델입니다"
            hint={
              <>
                주소의 모델 이름을 확인하거나{" "}
                <Link prefetch={false} href={CATALOG_HREF} className="text-primary-300 underline-offset-2 hover:underline">
                  국면 모델 목록
                </Link>
                에서 고르세요.
              </>
            }
          />
        ) : (
          <ErrorState message="모델 정보를 불러오지 못했습니다" onRetry={answer.refetch} />
        )}
      </DetailShell>
    );
  }
  if (!frame || !spec) {
    const response: unknown = answer.currentData;
    return (
      <DetailShell modelId={modelId} region={urlRegion}>
        {response === undefined ? (
          <LoadingState label="모델 정보를 불러오는 중…" />
        ) : (
          <EmptyState title="모델 정보를 아직 만들지 않았습니다" hint={fieldOf(response, "detail")} />
        )}
      </DetailShell>
    );
  }

  const changeRegion = (next: RegimeRegionParam) => {
    if (next !== region) pushQuery({ region: next });
  };
  const changeMode = (next: RegimeSeriesMode) => {
    if (next !== mode) pushQuery({ mode: next });
  };
  const same = seriesState.series ? seriesState.series.revised_same_as_realtime === true : spec.revised_policy === "same";

  return (
    <div className="flex flex-col gap-6 pb-16">
      <ModelHeader spec={spec} detail={fresh} region={region} onRegion={changeRegion} />

      <nav aria-label="모델 상세 목차" className="flex flex-wrap gap-1 rounded-2xl border border-edge bg-surface p-1.5">
        {SECTIONS.map(([id, index, label]) => (
          <a
            key={id}
            href={`#${id}`}
            onClick={(event) => jumpToSection(event, id)}
            className="flex items-center gap-2 rounded-xl px-3 py-2 text-xs text-ink-secondary transition-colors hover:bg-raised hover:text-ink"
          >
            <span className="font-mono text-[10px] text-primary-300">{index}</span>
            {label}
          </a>
        ))}
      </nav>

      <CaseSection
        id="regime-now"
        index="01"
        eyebrow="Current state"
        title="지금 국면"
        description="보드에 오른 이 모델의 마지막 실시간 판정입니다."
      >
        {fresh ? <NowCard detail={fresh} spec={spec} /> : <div className="card"><LoadingState label="지금 국면을 불러오는 중…" /></div>}
      </CaseSection>

      <CaseSection
        id="regime-change"
        index="02"
        eyebrow="Regime history"
        title="국면의 변화"
        description="지수 가격과 실시간·사후 판정을 같은 시간축에 놓습니다. 레인은 판정일 기준입니다."
      >
        <ChangeControls
          mode={mode}
          onMode={changeMode}
          period={period}
          onPeriod={setPeriod}
          sameNote={same ? sameHistoryNote(seriesState.series, fresh) : null}
          note={modeNote(mode, hasLagRule(seriesState.series, fresh))}
        />
        <ChangeChart state={seriesState} spec={spec} stateLabels={stateLabels} from={from} />
      </CaseSection>

      <CaseSection
        id="regime-indicators"
        index="03"
        eyebrow="Decision inputs"
        title="판정 지표"
        description="판정에 쓰는 지표와 임계선입니다. 위 국면 차트와 같은 시간축입니다."
      >
        <IndicatorCard state={seriesState} from={from} mode={mode} />
      </CaseSection>

      <CaseSection
        id="regime-results"
        index="04"
        eyebrow="Evaluation"
        title="결과"
        description="과거 실시간 판정을 모아 낸 통계입니다. 탭을 열 때 평가를 불러오고, 수치마다 표본과 기간을 붙입니다."
      >
        <ResultTabs modelId={modelId} region={region} spec={spec} badge={fresh?.evaluation_summary?.e3_badge} />
      </CaseSection>

      <CaseSection
        id="regime-rules"
        index="05"
        eyebrow="Rules & limits"
        title="규칙과 한계"
        description="평이한 규칙, 상태 정의, 입력, 원문 대비 차이와 한계, 출처입니다."
      >
        <RulesCard spec={spec} />
      </CaseSection>
    </div>
  );
}

export default function RegimeModelPage({ params }: { params: Promise<{ modelId: string }> }) {
  const { modelId } = use(params);
  return (
    <Suspense fallback={<LoadingState label="모델 상세를 준비하는 중…" />}>
      <ModelDetail modelId={modelId} />
    </Suspense>
  );
}
