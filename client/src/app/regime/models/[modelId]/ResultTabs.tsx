"use client";

// 04 결과 — 탭 넷(국면 통계 E1 · 국면별 이후 수익률 E2 · 신호 성적 E3 · 재현 검증 E6). 첫 화면에는 숫자를 싣지 않고, 탭을
// 처음 열 때 평가(evaluation)를 한 번 부른다(skip). 연 뒤에는 탭을 바꿔도 같은 응답을 쓴다(설계 §9.4).
// - 누수 감사 관문(guard)이 measured가 아니면 E2·E3 본문은 "미측정 — 누수 감사 전" 한 줄이다(ADR-0041 E0.6). E3가
//   대상 아님(not_applicable — 기준 사건이 정해진 시장 국면 모델만 계산)이면 관문과 무관하게 그렇게 적는다.
// - E1은 관문 밖이다. lag_rule 블록은 E1만 "최신 수정값 구간(사후값 기반)"으로 따로 보이고 E2·E3는 그리지 않는다(RU4).
// - 모든 수치 옆에 표본·기간·진입 규칙을 붙인다. 문구는 관찰형이다(§9.5).
import React, { useState } from "react";
import type {
  BoardRow,
  QuestionScaleJson,
  RegimeE1Summary,
  RegimeE2Cell,
  RegimeE2Cells,
  RegimeE2Horizon,
  RegimeE2Measured,
  RegimeE3Measured,
  RegimeE6Result,
  RegimeEvaluation,
  RegimeModelSpecJson,
  RegimeRegionParam,
} from "@/state/api";
import { isAvailable, useFetchRegimeModelEvaluationQuery } from "@/state/api";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import StatusIcon from "@/components/info/StatusIcon";
import { ResultBadge, StateChip } from "../../synthesis/parts";

const TABS = [
  { key: "e1", label: "국면 통계(E1)" },
  { key: "e2", label: "국면별 이후 수익률(E2)" },
  { key: "e3", label: "신호 성적(E3)" },
  { key: "e6", label: "재현 검증(E6)" },
] as const;
type TabKey = (typeof TABS)[number]["key"];

const UNMEASURED_LINE = "미측정 — 누수 감사 전";
const E2_ENTRY_NOTE = "진입: 판정 다음 세션 종가 · 지수 가격수익률(배당 미포함) · 비용 미차감";
const NO_BASIS_ROWS = "실제 빈티지·시장 가격 구간의 실시간 판정이 없어 계산하지 않았습니다";
const HORIZONS: { key: RegimeE2Horizon; label: string }[] = [
  { key: "21", label: "1개월" },
  { key: "63", label: "3개월" },
  { key: "126", label: "6개월" },
  { key: "252", label: "12개월" },
];
const ASSET_KO: Record<string, string> = { kospi_daily: "KOSPI", spx_daily: "S&P 500" };
const QUALITY_KO: Record<string, string> = {
  market: "시장 가격",
  vintage: "실제 빈티지",
  lag_rule: "최신 수정값(공표 시차 규칙)",
};
const DURATION_KO: Record<string, string> = { days: "일", months: "개월" };
const E6_STATUS: Record<RegimeE6Result["status"], { label: string; tone: string }> = {
  pass: { label: "통과", tone: "border border-edge bg-raised text-ink" },
  mismatch: { label: "불일치", tone: "gap-1 border border-status-warn/50 bg-status-warn/10 text-ink" },
  qualitative: { label: "정성 비교", tone: "border border-edge text-ink-secondary" },
  no_target: { label: "목표 없음", tone: "border border-edge text-ink-muted" },
  unmeasured: { label: "미측정", tone: "border border-dashed border-edge-strong text-ink-muted" },
};
// 재현 목표 값의 키 → 이름. 없는 키는 그대로 보인다.
const KEY_KO: Record<string, string> = {
  sample: "표본",
  window: "창",
  months: "개월 수",
  days: "거래일 수",
  filters: "필터",
  spells: "강세 구간 수",
  bear_spells: "약세 구간 수",
  mean_bull_weeks: "강세 평균 지속(주)",
  mean_bear_weeks: "약세 평균 지속(주)",
  mean_bull_months: "강세 평균 지속(개월)",
  mean_bear_months: "약세 평균 지속(개월)",
  n_bull: "강세 국면 수",
  n_bear: "약세 국면 수",
  turning_points: "전환점",
  turns: "계산한 전환점",
  bear_days: "약세 거래일 수",
  bear_share_pct: "약세 비중(%)",
  up: "UP 개월",
  down: "DOWN 개월",
  up_months: "상승 개월",
  down_pct: "DOWN 비중(%)",
  volatility_pct: "변동성(%)",
  max_drawdown_pct: "최대 낙폭(%)",
  long_only: "보유",
  timing: "국면 타이밍",
  market_sharpe: "시장 샤프 비율",
  med_sharpe: "MED 샤프 비율",
  mismatches: "불일치 수",
  first_mismatch: "첫 불일치",
  month: "월",
  model: "모델 값",
  screen: "현행 화면 값",
  last_score: "마지막 점수",
  realtime_checked: "대조한 실시간 행",
  realtime_mismatches: "실시간 불일치",
};
const TURN_KO: Record<string, string> = { peak: "정점", trough: "저점" };

type Spec = RegimeModelSpecJson;
type StatusBody = { status?: unknown };

function list<T>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : [];
}

function statusOf(value: unknown): string | null {
  return typeof value === "object" && value !== null && typeof (value as StatusBody).status === "string"
    ? String((value as StatusBody).status)
    : null;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function finite(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function fixed(value: number, digits: number): string {
  return value.toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** 부호를 붙인 %(2자리). */
function signedPct(value: unknown): string {
  if (!finite(value)) return "—";
  return `${value > 0 ? "+" : ""}${fixed(value, 2)}%`;
}

function pct1(value: unknown): string {
  return finite(value) ? `${fixed(value, 1)}%` : "—";
}

function count(value: unknown): string {
  return finite(value) ? value.toLocaleString("ko-KR") : "—";
}

/** "2026-11-28T21:12:40.5+09:00" → "2026-11-28 21:12" (KST로 적힌 값 그대로). */
function stamp(iso: unknown): string | null {
  const text = typeof iso === "string" ? iso : "";
  return text.length >= 16 ? `${text.slice(0, 10)} ${text.slice(11, 16)}` : text || null;
}

function detailOf(value: unknown): string | undefined {
  return isObject(value) && typeof value.detail === "string" ? value.detail : undefined;
}

interface StateRef {
  code: string;
  label: string;
  scaleValue: string;
}

/** 상태 코드 → 이름·척도 값(명세). 명세에 없는 코드는 코드 그대로다. */
function stateRef(spec: RegimeModelSpecJson, code: string): StateRef {
  if (code === "all") return { code, label: "전체(모든 판정)", scaleValue: "" };
  const state = list<Spec["states"][number]>(spec.states).find((item) => item?.code === code);
  return { code, label: state?.label_ko || code, scaleValue: state?.scale_value ?? "" };
}

/** 명세 순서대로, 명세에 없는 키는 그 뒤에 처음 나온 순서로. */
function orderedStates(spec: RegimeModelSpecJson, keys: string[]): string[] {
  const known = list<Spec["states"][number]>(spec.states).map((state) => state?.code).filter((code) => keys.includes(code));
  return [...known, ...keys.filter((key) => !known.includes(key))];
}

function StateName({ spec, code }: { spec: RegimeModelSpecJson; code: string }) {
  const state = stateRef(spec, code);
  if (code === "all") return <span className="text-xs font-semibold text-ink">{state.label}</span>;
  return (
    <StateChip question={spec.question} scale={spec.scale} scaleValue={state.scaleValue} label={state.label} />
  );
}

/** 기호 + 이름 글자(칩이 아닌 곳 — 전이 목록). */
function stateText(spec: RegimeModelSpecJson, code: string): string {
  const state = stateRef(spec, code);
  const symbol = list<QuestionScaleJson["levels"][number]>(spec.scale?.levels).find((level) => level?.code === state.scaleValue)?.symbol;
  return symbol ? `${symbol} ${state.label}` : state.label;
}

function OneLine({ children }: { children: React.ReactNode }) {
  return <p className="rounded-xl border border-dashed border-edge-strong px-4 py-3 text-sm text-ink-secondary">{children}</p>;
}

// ---- E1 ---------------------------------------------------------------------------------------------

function E1Block({ e1, spec }: { e1: RegimeE1Summary | null | undefined; spec: RegimeModelSpecJson }) {
  if (!e1 || !finite(e1.n) || e1.n === 0) {
    return <p className="text-sm text-ink-muted">이 구간에 실시간 판정이 없습니다.</p>;
  }
  const share: Record<string, unknown> = isObject(e1.time_share) ? e1.time_share : {};
  const duration: Record<string, unknown> = isObject(e1.mean_duration) ? e1.mean_duration : {};
  const matrix: Record<string, unknown> = isObject(e1.transition_matrix) ? e1.transition_matrix : {};
  const codes = orderedStates(spec, [...new Set([...Object.keys(share), ...Object.keys(duration), ...Object.keys(matrix)])]);
  const unit = DURATION_KO[e1.duration_unit] ?? "";
  return (
    <div className="space-y-4">
      <p className="num text-xs text-ink-muted">
        판정 {count(e1.n)}개 · 참조 {e1.start ?? "—"}~{e1.end ?? "—"}
      </p>
      <table className="w-full table-fixed border-collapse text-left text-sm">
        <caption className="sr-only">상태별 시간 비중과 평균 지속</caption>
        <thead>
          <tr className="border-b border-edge text-xs text-ink-muted">
            <th scope="col" className="w-2/5 py-1.5 pr-3 font-medium">상태</th>
            <th scope="col" className="py-1.5 pr-3 text-right font-medium">시간 비중</th>
            <th scope="col" className="py-1.5 text-right font-medium">평균 지속</th>
          </tr>
        </thead>
        <tbody>
          {codes.map((code) => (
            <tr key={code} className="border-b border-edge">
              <th scope="row" className="py-2 pr-3 font-normal">
                <StateName spec={spec} code={code} />
              </th>
              <td className="num py-2 pr-3 text-right text-ink">{pct1(share[code])}</td>
              <td className="num py-2 text-right text-ink">
                {finite(duration[code]) ? `${fixed(duration[code] as number, 1)}${unit}` : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="text-xs leading-5 text-ink-secondary">
        연간 전환 <span className="num text-ink">{finite(e1.transitions_per_year) ? `${fixed(e1.transitions_per_year, 2)}회` : "—"}</span>
        {e1.duration_unit === "days" && <span className="text-ink-muted"> · 일간 모델의 지속은 판정일(거래일) 수입니다</span>}
        {finite(e1.rcm) && (
          <>
            {" "}· 분류 선명도 RCM <span className="num text-ink">{fixed(e1.rcm, 1)}</span>
            <span className="text-ink-muted"> (0 = 늘 한쪽 확률 1, 100 = 늘 반반)</span>
          </>
        )}
      </p>
      {e1.note === "single_state" && <p className="text-xs text-ink-muted">표본 기간 동안 상태가 하나뿐입니다.</p>}
      {Object.keys(matrix).length > 0 && (
        <div>
          <p className="text-xs font-medium text-ink-secondary">다음 판정의 상태(전이 확률)</p>
          <ul className="mt-1.5 space-y-1.5 text-xs leading-5" aria-label="전이 확률">
            {codes
              .filter((code) => isObject(matrix[code]))
              .map((code) => {
                const row = matrix[code] as Record<string, number | null>;
                const targets = orderedStates(spec, Object.keys(row));
                return (
                  <li key={code} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
                    <span className="font-medium text-ink">{stateText(spec, code)} →</span>
                    {targets.map((target) => (
                      <span key={target} className="text-ink-secondary">
                        {stateText(spec, target)}{" "}
                        <span className="num text-ink">{finite(row[target]) ? `${fixed((row[target] as number) * 100, 1)}%` : "—"}</span>
                      </span>
                    ))}
                  </li>
                );
              })}
          </ul>
        </div>
      )}
    </div>
  );
}

function SampleLine({ evaluation }: { evaluation: RegimeEvaluation }) {
  const sample = evaluation.sample;
  if (!sample) return null;
  const segments = Array.isArray(sample.quality_segments) ? sample.quality_segments : [];
  return (
    <p className="num text-xs leading-5 text-ink-muted">
      평가 표본 {sample.start ?? "—"}~{sample.end ?? "—"} · 실시간 판정 {count(sample.n_decisions)}개
      {segments.map((segment, i) => (
        <span key={`${segment.quality}-${segment.start}-${i}`}>
          {" "}· {QUALITY_KO[segment.quality] ?? segment.quality} {segment.start}~{segment.end} ({count(segment.n_decisions)}개)
        </span>
      ))}
    </p>
  );
}

function E1Tab({ evaluation, spec }: { evaluation: RegimeEvaluation; spec: RegimeModelSpecJson }) {
  const lagRule = isObject(evaluation.lag_rule) ? evaluation.lag_rule : null;
  return (
    <div className="space-y-5">
      <SampleLine evaluation={evaluation} />
      <p className="text-xs leading-5 text-ink-muted">
        실제 빈티지·시장 가격 구간의 실시간 판정으로 셉니다.
      </p>
      <E1Block e1={evaluation.e1} spec={spec} />
      {lagRule && (
        <section
          aria-labelledby="regime-e1-lag-rule"
          className="rounded-xl border border-dashed border-edge-strong p-4"
        >
          <h4 id="regime-e1-lag-rule" className="flex items-center gap-2 text-sm font-semibold text-ink">
            <span aria-hidden className="regime-hatch h-3 w-5 rounded-sm border border-edge" />
            최신 수정값 구간(사후값 기반)
          </h4>
          <p className="mt-1 text-xs leading-5 text-ink-muted">
            당시 공표값이 아니라 최신 수정값으로 재현한 구간이라 따로 셉니다. 보드의 과거 성적 배지에는 섞지 않습니다.
          </p>
          <div className="mt-3">
            <E1Block e1={lagRule.e1} spec={spec} />
          </div>
        </section>
      )}
    </div>
  );
}

// ---- E2 ---------------------------------------------------------------------------------------------

function E2CellView({ cell }: { cell: RegimeE2Cell | undefined }) {
  if (!isObject(cell)) return <span className="text-xs text-ink-muted">—</span>;
  const ci = Array.isArray(cell.ci90) && cell.ci90.length === 2 && cell.ci90.every(finite)
    ? `[${signedPct(cell.ci90[0])}, ${signedPct(cell.ci90[1])}]`
    : "—";
  return (
    <div className="text-xs leading-5" data-insufficient={cell.insufficient || undefined}>
      <dl className={`grid grid-cols-[auto_minmax(0,1fr)] gap-x-2 ${cell.insufficient ? "opacity-60" : ""}`}>
        <dt className="text-ink-muted">평균</dt>
        <dd className="num text-right text-ink">{signedPct(cell.mean)}</dd>
        <dt className="text-ink-muted">중앙값</dt>
        <dd className="num text-right text-ink">{signedPct(cell.median)}</dd>
        <dt className="text-ink-muted">상승 확률</dt>
        <dd className="num text-right text-ink">{pct1(cell.hit_rate)}</dd>
        <dt className="text-ink-muted">90% 구간</dt>
        <dd className="num break-words text-right text-ink">{ci}</dd>
        <dt className="text-ink-muted">표본</dt>
        <dd className="num text-right text-ink">{count(cell.n_obs)}</dd>
        <dt className="text-ink-muted">에피소드</dt>
        <dd className="num text-right text-ink">{count(cell.n_episodes)}</dd>
      </dl>
      {cell.insufficient && (
        <span className="mt-1 inline-block rounded border border-dashed border-edge-strong px-1.5 text-[11px] text-ink-muted">
          표본 부족
        </span>
      )}
    </div>
  );
}

function e2Rows(e2: RegimeE2Measured, spec: RegimeModelSpecJson): { code: string; cells: RegimeE2Cells }[] {
  const keys = Object.keys(e2).filter((key) => key !== "all" && isObject(e2[key]));
  const rows = orderedStates(spec, keys).map((code) => ({ code, cells: e2[code] as RegimeE2Cells }));
  return isObject(e2.all) ? [...rows, { code: "all", cells: e2.all }] : rows;
}

function E2Tab({ evaluation, spec }: { evaluation: RegimeEvaluation; spec: RegimeModelSpecJson }) {
  const e2 = evaluation.e2;
  const status = statusOf(e2);
  if (status === "not_applicable") return <OneLine>이 모델에는 해당하지 않습니다</OneLine>;
  if (evaluation.guard?.status !== "measured" || status === "unmeasured") return <OneLine>{UNMEASURED_LINE}</OneLine>;
  if (status !== "measured" || !isObject(e2)) return <OneLine>{NO_BASIS_ROWS}</OneLine>;
  const measured = e2 as RegimeE2Measured;
  const rows = e2Rows(measured, spec);
  const asset = ASSET_KO[measured.asset] ?? measured.asset;
  return (
    <div className="space-y-4">
      <SampleLine evaluation={evaluation} />
      {/* 칸마다 여섯 줄이라 표는 lg부터다 — md(사이드바가 있는 768~1023px)에서는 다섯 열이 카드 폭을 넘는다. */}
      <table className="hidden w-full table-fixed border-collapse text-left lg:table">
        <caption className="sr-only">국면별 이후 수익률 — 상태 × 기간</caption>
        <thead>
          <tr className="border-b border-edge text-xs text-ink-muted">
            <th scope="col" className="w-[18%] py-1.5 pr-3 font-medium">상태</th>
            {HORIZONS.map((horizon) => (
              <th key={horizon.key} scope="col" className="py-1.5 pr-3 font-medium">
                {horizon.label} <span className="num font-normal">({horizon.key}세션)</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.code} className="border-b border-edge align-top">
              <th scope="row" className="py-3 pr-3 font-normal">
                <StateName spec={spec} code={row.code} />
              </th>
              {HORIZONS.map((horizon) => (
                <td key={horizon.key} className="py-3 pr-3">
                  <E2CellView cell={row.cells?.[horizon.key]} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <ul className="space-y-4 lg:hidden" aria-label="국면별 이후 수익률">
        {rows.map((row) => (
          <li key={row.code} className="rounded-xl border border-edge bg-raised/40 p-3.5">
            <StateName spec={spec} code={row.code} />
            <div className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-2">
              {HORIZONS.map((horizon) => (
                <div key={horizon.key}>
                  <p className="mb-1 text-xs font-medium text-ink-secondary">
                    {horizon.label} <span className="num font-normal text-ink-muted">({horizon.key}세션)</span>
                  </p>
                  <E2CellView cell={row.cells?.[horizon.key]} />
                </div>
              ))}
            </div>
          </li>
        ))}
      </ul>
      <div className="space-y-1 text-xs leading-5 text-ink-muted">
        <p className="text-ink-secondary">{E2_ENTRY_NOTE}</p>
        <p>
          평가 자산 {asset} · 수익률은 진입 세션에서 21·63·126·252세션 뒤 종가까지 · 90% 구간은 블록 부트스트랩 ·
          에피소드(같은 상태가 이어진 구간)가 3개 미만인 칸은 흐리게 두고 표본 부족을 붙입니다.
        </p>
        {measured.note === "single_state" && <p>표본에 상태가 하나뿐입니다.</p>}
      </div>
    </div>
  );
}

// ---- E3 ---------------------------------------------------------------------------------------------

function delayText(delay: unknown): string {
  if (!finite(delay)) return "—";
  if (delay < 0) return `${fixed(-delay, 0)}개월 앞섬`;
  return `${fixed(delay, 0)}개월`;
}

function E3Tab({ evaluation, spec }: { evaluation: RegimeEvaluation; spec: RegimeModelSpecJson }) {
  const e3 = evaluation.e3;
  const status = statusOf(e3);
  if (status === "not_applicable") {
    return <OneLine>신호 성적은 기준 사건(사후 약세장 연표)을 정한 시장 국면 모델만 계산합니다</OneLine>;
  }
  if (evaluation.guard?.status !== "measured" || status === "unmeasured") return <OneLine>{UNMEASURED_LINE}</OneLine>;
  if (status !== "measured" || !isObject(e3)) return <OneLine>{NO_BASIS_ROWS}</OneLine>;
  const result = e3 as RegimeE3Measured;
  const events = Array.isArray(result.per_event) ? result.per_event : [];
  const riskOff = stateText(spec, list<Spec["states"][number]>(spec.states).find((state) => state?.scale_value === result.risk_off)?.code ?? result.risk_off);
  const facts: [string, string][] = [
    ["약세장 포착", `${count(result.caught)}/${count(result.n_events)}`],
    ["놓침", count(result.missed)],
    ["오경보", count(result.false_alarms)],
    ["추가 신호", count(result.extra_signals)],
    ["평균 지연", finite(result.mean_delay) ? `${fixed(result.mean_delay, 1)}개월` : "—"],
    ["지연 중앙값", finite(result.median_delay) ? `${fixed(result.median_delay, 1)}개월` : "—"],
  ];
  return (
    <div className="space-y-4">
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-3 lg:grid-cols-6">
        {facts.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs text-ink-muted">{label}</dt>
            <dd className="num text-base font-semibold text-ink">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="text-xs leading-5 text-ink-muted">
        평가 표본 <span className="num">{result.start}~{result.end}</span> · 신호 에피소드 {count(result.n_episodes)}개 ·
        신호는 {riskOff} 판정이 있는 달의 연속 구간 · 포착은 정점 {count(result.pre_months)}개월 전부터 저점 사이에 신호가
        시작한 경우 · 지연은 첫 신호 달 − 정점 달 · 표본과 겹치지 않아 뺀 사건 {count(result.events_outside_sample)}개
      </p>
      {events.length > 0 && (
        <>
          <table className="hidden w-full table-fixed border-collapse text-left text-sm md:table">
            <caption className="sr-only">사후 약세장별 포착</caption>
            <thead>
              <tr className="border-b border-edge text-xs text-ink-muted">
                {["정점", "저점", "포착", "첫 신호", "지연"].map((label) => (
                  <th key={label} scope="col" className="py-1.5 pr-3 font-medium">{label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {events.map((event, i) => (
                <tr key={`${event.peak}-${i}`} className="border-b border-edge">
                  <th scope="row" className="num py-2 pr-3 font-normal text-ink">{event.peak}</th>
                  <td className="num py-2 pr-3 text-ink">{event.trough ?? "진행 중"}</td>
                  <td className="py-2 pr-3 text-ink">{event.caught ? "포착" : "놓침"}</td>
                  <td className="num py-2 pr-3 text-ink">{event.first_signal ?? "—"}</td>
                  <td className="num py-2 text-ink">{delayText(event.delay)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <ul className="space-y-2 md:hidden" aria-label="사후 약세장별 포착">
            {events.map((event, i) => (
              <li key={`${event.peak}-${i}`} className="rounded-xl border border-edge bg-raised/40 px-3.5 py-2.5 text-xs leading-5">
                <p className="num font-medium text-ink">
                  정점 {event.peak} → 저점 {event.trough ?? "진행 중"}
                </p>
                <p className="text-ink-secondary">
                  {event.caught ? "포착" : "놓침"}
                  {event.first_signal && <> · 첫 신호 <span className="num">{event.first_signal}</span></>}
                  {finite(event.delay) && <> · 지연 <span className="num">{delayText(event.delay)}</span></>}
                </p>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

// ---- E6 ---------------------------------------------------------------------------------------------

function keyLabel(path: string[]): string {
  return path.map((key) => KEY_KO[key] ?? key).join(" · ") || "값";
}

function turnText(item: Record<string, unknown>): string {
  const kind = TURN_KO[String(item.kind)] ?? String(item.kind ?? "");
  let text = `${kind} ${item.month ?? ""}`.trim();
  if (typeof item.nearest === "string") {
    const diff = finite(item.diff_months) ? ` (${item.diff_months > 0 ? "+" : ""}${item.diff_months}개월)` : "";
    text += ` → ${item.nearest}${diff}`;
  }
  return text;
}

function valueText(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return value ? "예" : "아니오";
  if (typeof value === "number") return value.toLocaleString("ko-KR", { maximumFractionDigits: 4 });
  if (Array.isArray(value)) {
    if (value.length === 0) return "없음";
    return value
      .map((item) => (isObject(item) && "kind" in item && "month" in item ? turnText(item) : isObject(item) ? Object.values(item).map(valueText).join(" ") : valueText(item)))
      .join(", ");
  }
  if (isObject(value)) return Object.entries(value).map(([key, item]) => `${KEY_KO[key] ?? key} ${valueText(item)}`).join(" · ");
  return String(value);
}

/** 중첩된 객체를 경로 → 값으로 편다(배열은 한 값). 값이 없으면(null — 미측정·목표 없음) 행도 없다. */
function flatten(value: unknown, path: string[] = []): [string[], unknown][] {
  if (value === null || value === undefined) return path.length ? [[path, value]] : [];
  if (isObject(value)) {
    const entries = Object.entries(value);
    return entries.length ? entries.flatMap(([key, item]) => flatten(item, [...path, key])) : [[path, value]];
  }
  return [[path, value]];
}

/** 계산값·원문값의 같은 경로를 한 행으로. 계산값 순서가 먼저다 — 원문의 키는 모두 계산값에도 있고(reproduce.py), 계산값에만
 * 있는 키(약세 구간 수 등)가 같은 묶음 옆에 온다. 계산값이 없으면(미측정) 원문 순서다. */
function E6Values({ computed, expected }: { computed: unknown; expected: unknown }) {
  const rows = new Map<string, { path: string[]; computed: unknown; expected: unknown }>();
  for (const [path, value] of flatten(computed)) rows.set(path.join("\u0000"), { path, computed: value, expected: undefined });
  for (const [path, value] of flatten(expected)) {
    const key = path.join("\u0000");
    const row = rows.get(key);
    if (row) row.expected = value;
    else rows.set(key, { path, computed: undefined, expected: value });
  }
  if (rows.size === 0) return null;
  return (
    <div className="mt-3 text-xs leading-5">
      <div className="hidden grid-cols-[minmax(0,2fr)_minmax(0,3fr)_minmax(0,3fr)] gap-x-3 border-b border-edge pb-1 text-ink-muted md:grid">
        <span>항목</span>
        <span>계산값</span>
        <span>원문값</span>
      </div>
      <dl className="divide-y divide-edge">
        {[...rows.values()].map((row) => (
          <div
            key={row.path.join("/")}
            className="grid grid-cols-2 gap-x-3 gap-y-0.5 py-1.5 md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)_minmax(0,3fr)]"
          >
            <dt className="col-span-2 break-words font-medium text-ink-secondary md:col-span-1">{keyLabel(row.path)}</dt>
            <dd className="min-w-0 break-words text-ink">
              <span className="text-ink-muted md:hidden">계산 </span>
              <span className={typeof row.computed === "number" ? "num" : undefined}>{valueText(row.computed)}</span>
            </dd>
            <dd className="min-w-0 break-words text-ink">
              <span className="text-ink-muted md:hidden">원문 </span>
              <span className={typeof row.expected === "number" ? "num" : undefined}>{valueText(row.expected)}</span>
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function noteText(note: string | null | undefined): string | null {
  if (!note) return null;
  return note === "leak_audit_pending" ? "누수 감사 전이라 계산값을 보이지 않습니다." : note;
}

function E6Tab({ evaluation, spec }: { evaluation: RegimeEvaluation; spec: RegimeModelSpecJson }) {
  const results = Array.isArray(evaluation.e6) ? evaluation.e6.filter(isObject) : [];
  if (results.length === 0) return <OneLine>재현 결과가 없습니다</OneLine>;
  return (
    <div className="space-y-4">
      {results.map((result, i) => {
        const target = list<Spec["fidelity_targets"][number]>(spec.fidelity_targets).find((item) => item?.id === result.target_id);
        const status = E6_STATUS[result.status] ?? { label: String(result.status ?? ""), tone: "border border-edge text-ink-muted" };
        const tolerance = result.tolerance_ko ?? target?.tolerance_ko;
        const note = noteText(result.note);
        return (
          <article key={`${result.target_id ?? "none"}-${i}`} className="rounded-xl border border-edge p-4" data-status={result.status}>
            <div className="flex flex-wrap items-center gap-2">
              <span className={`badge ${status.tone}`}>
                {result.status === "mismatch" && <StatusIcon level="warn" size={12} />}
                {status.label}
              </span>
              {result.target_id && <span className="font-mono text-[11px] text-ink-muted">{result.target_id}</span>}
            </div>
            {target?.description_ko && <p className="mt-2 text-sm leading-6 text-ink">{target.description_ko}</p>}
            {tolerance && <p className="mt-1 text-xs leading-5 text-ink-muted">허용 오차 · {tolerance}</p>}
            <E6Values computed={result.computed} expected={result.expected} />
            {note && <p className="mt-3 text-xs leading-5 text-ink-muted">{note}</p>}
          </article>
        );
      })}
    </div>
  );
}

// ---- 탭 --------------------------------------------------------------------------------------------

function EvaluationMeta({ evaluation }: { evaluation: RegimeEvaluation }) {
  const counts = evaluation.counts;
  return (
    <p className="num text-[11px] leading-5 text-ink-muted">
      평가 {stamp(evaluation.computed_at) ?? "—"} KST · 규약 {evaluation.protocol ?? "—"} v{evaluation.protocol_version ?? "—"} ·
      모델 버전 {evaluation.model_version ?? "—"}
      {evaluation.variant && <> · 기본 변형 {evaluation.variant}</>}
      {isObject(counts) && (
        <> · 이번 회차 평가 대상 모델 {count(counts.models)}개 · 지역 {count(counts.regions)}개 · 변형 {count(counts.variants)}개</>
      )}
    </p>
  );
}

interface ResultTabsProps {
  modelId: string;
  region: RegimeRegionParam;
  spec: RegimeModelSpecJson;
  /** 모델 상세의 E3 요약 배지(evaluation_summary.e3_badge) — 백엔드 문구 그대로. */
  badge: BoardRow["badge"] | null | undefined;
}

/** 결과 탭 — 처음에는 아무 탭도 열려 있지 않고 평가를 부르지 않는다. 탭을 처음 누를 때 한 번 부른다. */
export default function ResultTabs({ modelId, region, spec, badge }: ResultTabsProps) {
  const [tab, setTab] = useState<TabKey | null>(null);
  const { currentData, error, isFetching, refetch } = useFetchRegimeModelEvaluationQuery(
    { id: modelId, region },
    { skip: tab === null },
  );

  // 화면 낭독기에는 짧은 상태 한 줄만 알린다 — 탭 본문(E2는 4×4칸에 여섯 값)을 통째로 읽지 않게. 불러오는 중은
  // LoadingState가, 실패는 ErrorState(alert)가 스스로 알린다.
  let status = "";
  let body: React.ReactNode = null;
  if (tab === null) {
    body = <p className="text-sm text-ink-muted">탭을 누르면 평가 결과를 불러옵니다. 첫 화면에는 수치를 싣지 않습니다.</p>;
  } else if (error && !isFetching) {
    body = <ErrorState message="평가 결과를 불러오지 못했습니다" onRetry={refetch} />;
  } else if (!currentData) {
    body = <LoadingState label="평가 결과를 불러오는 중…" />;
  } else if (!isAvailable<RegimeEvaluation>(currentData)) {
    status = "평가 결과가 아직 없습니다";
    body = <EmptyState title="평가 결과가 아직 없습니다" hint={detailOf(currentData)} />;
  } else {
    const evaluation = currentData;
    status = `${TABS.find((item) => item.key === tab)?.label ?? ""} 결과를 표시했습니다`;
    body = (
      <div className="space-y-4">
        {tab === "e1" && <E1Tab evaluation={evaluation} spec={spec} />}
        {tab === "e2" && <E2Tab evaluation={evaluation} spec={spec} />}
        {tab === "e3" && <E3Tab evaluation={evaluation} spec={spec} />}
        {tab === "e6" && <E6Tab evaluation={evaluation} spec={spec} />}
        <EvaluationMeta evaluation={evaluation} />
      </div>
    );
  }

  return (
    <div className="card space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-xs text-ink-muted">
        {/* E3(신호 성적)는 기준 사건이 정해진 시장 국면 모델만 계산한다 — 그 밖의 모델에는 "실시간 기록 없음" 배지 대신 그렇게 적는다(RU17). */}
        {spec.question === "market" ? (
          <>
            <span>신호 성적 요약</span>
            <ResultBadge badge={badge} />
          </>
        ) : (
          <span>신호 성적: 시장 국면 모델에만 계산</span>
        )}
      </div>
      <div className="segmented-control grid grid-cols-2 sm:flex sm:flex-wrap" role="group" aria-label="결과 항목">
        {TABS.map((item) => (
          <button
            key={item.key}
            type="button"
            aria-pressed={tab === item.key}
            aria-controls="regime-results-panel"
            onClick={() => setTab(item.key)}
          >
            {item.label}
          </button>
        ))}
      </div>
      <p role="status" aria-live="polite" className="sr-only">
        {status}
      </p>
      <div id="regime-results-panel" aria-busy={tab !== null && isFetching}>
        {body}
      </div>
    </div>
  );
}
