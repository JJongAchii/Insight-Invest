// 국면 종합 화면(질문별 요약·보드 표/카드·지도)이 함께 쓰는 이름·서식·작은 표시 조각.
// 상태는 색만으로 구분하지 않는다 — 척도 기호와 라벨을 늘 함께 보인다(설계 §9.2).
import React from "react";
import type {
  BoardRow,
  QuestionScaleJson,
  RegimeCadence,
  RegimeHorizon,
  RegimePhaseName,
  RegimeQuestion,
  RegimeRegionParam,
} from "@/state/api";
import { levelIndex, stateStyle, unitStatusLabel } from "@/lib/regimeScale.mjs";
import { PHASE_COLORS } from "../phases";
import StatusIcon from "@/components/info/StatusIcon";

/** 질문 Q1~Q6 순서(백엔드 Question 선언 순서). */
export const QUESTION_ORDER: RegimeQuestion[] = [
  "cycle",
  "stress",
  "growth_inflation",
  "market",
  "stock_bond",
  "risk_appetite",
];

export const QUESTION_KO: Record<RegimeQuestion, string> = {
  cycle: "경기 순환·침체",
  stress: "금융 스트레스",
  growth_inflation: "성장·물가",
  market: "시장 국면",
  stock_bond: "주식–채권",
  risk_appetite: "위험선호·심리",
};

export const HORIZON_KO: Record<RegimeHorizon, string> = {
  leading: "선행",
  coincident: "동행",
  confirming: "확인",
  market: "시장",
};

export const CADENCE_KO: Record<RegimeCadence, string> = {
  daily: "일간",
  weekly: "주간",
  monthly: "월간",
  quarterly: "분기",
};

export const REGION_KO: Record<RegimeRegionParam, string> = { kr: "한국", us: "미국" };

/** 알려진 질문만 Q1~Q6 순서로. */
export function orderedQuestions(keys: Iterable<string>): RegimeQuestion[] {
  const present = new Set(keys);
  return QUESTION_ORDER.filter((question) => present.has(question));
}

export function questionLabel(question: string): string {
  return QUESTION_KO[question as RegimeQuestion] ?? question;
}

export function modelHref(modelId: string, region: RegimeRegionParam): string {
  return `/regime/models/${encodeURIComponent(modelId)}?${new URLSearchParams({ region })}`;
}

/** 판정 시각("YYYY-MM-DDTHH:MM", KST)의 시:분. */
export function decisionTime(iso: string | null | undefined): string {
  return String(iso ?? "").slice(11, 16);
}

/** 점수 — 명세 자릿수와 단위를 붙인다. 값이 없으면 "—". */
export function formatScore(score: BoardRow["score"] | undefined): string {
  if (!score || typeof score.value !== "number" || !Number.isFinite(score.value)) return "—";
  const digits = Math.min(6, Math.max(0, Math.trunc(score.decimals ?? 2)));
  const text = score.value.toLocaleString("ko-KR", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return `${text}${score.unit ?? ""}`;
}

/** 성장·물가 사분면을 칠할 때의 색 농도(표면과 섞는 비율). 글자는 기본 잉크색이 읽히는 농도다. */
const PHASE_TINT = 40;

export interface StateLook {
  /** 순서형 척도의 강도 클래스(regime-level-0/1/2). 그 밖은 "". */
  className: string;
  symbol: string;
  label: string;
  /** 순서형 강도 0~2, 순서가 없는 척도면 null. */
  level: number | null;
  /** 성장·물가 사분면이면 칠할 색(PHASE_COLORS를 표면과 섞은 값), 아니면 null. */
  tint: string | null;
}

/** 척도 값의 표시 — 기호·라벨과 칠(강도 클래스 또는 사분면 색). 알 수 없는 사분면 코드는 중립으로 둔다. */
export function stateLook(
  question: string,
  scale: QuestionScaleJson | undefined,
  scaleValue: string | null | undefined,
): StateLook {
  const style = stateStyle(question, scale, scaleValue) as {
    className?: string;
    symbol?: string;
    label?: string;
    phase?: string | null;
  };
  const phase = style.phase && Object.hasOwn(PHASE_COLORS, style.phase)
    ? (style.phase as RegimePhaseName)
    : null;
  const level = question === "growth_inflation" ? null : levelIndex(scale, scaleValue);
  return {
    className: level == null ? "" : String(style.className ?? ""),
    symbol: String(style.symbol ?? ""),
    label: String(style.label ?? ""),
    level,
    tint: phase ? `color-mix(in srgb, ${PHASE_COLORS[phase]} ${PHASE_TINT}%, var(--surface))` : null,
  };
}

interface StateChipProps {
  question: string;
  scale: QuestionScaleJson | undefined;
  scaleValue: string | null | undefined;
  /** 보드 행의 상태 기호·라벨(모델 상태 이름). 없으면 척도의 것을 쓴다. */
  symbol?: string;
  label?: string;
  /** lag_rule — 당시 공표값이 아니라 최신 수정값으로 재현한 판정. */
  hatched?: boolean;
}

/** 상태 칩 — 기호 + 라벨, 척도 강도(또는 사분면 색) 배경. */
export function StateChip({ question, scale, scaleValue, symbol, label, hatched = false }: StateChipProps) {
  const look = stateLook(question, scale, scaleValue);
  const tone = look.level != null
    ? `${look.className} ${look.level === 2 ? "text-surface" : "text-ink"}`
    : look.tint
      ? "text-ink"
      : "border border-edge bg-raised text-ink-secondary";
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-md px-2 py-0.5 text-xs font-semibold ${tone} ${hatched ? "regime-hatch" : ""}`}
      style={look.tint ? { backgroundColor: look.tint } : undefined}
      data-hatched={hatched || undefined}
    >
      <span aria-hidden>{symbol || look.symbol}</span>
      <span>{label || look.label}</span>
    </span>
  );
}

/** 단위 상태가 ok가 아니면 관찰형 배지(재계산 대기·갱신 실패 — 이전 판정 등). */
export function UnitStatusBadge({ status }: { status: string | null | undefined }) {
  const label = status ? unitStatusLabel(status) : "";
  if (!label) return null;
  return (
    <span className="badge gap-1 whitespace-nowrap border border-status-warn/50 bg-status-warn/10 text-ink">
      <StatusIcon level="warn" size={12} />
      {label}
    </span>
  );
}

const RESULT_STYLE: Record<BoardRow["badge"]["kind"], string> = {
  measured: "border border-edge bg-raised text-ink-secondary",
  unmeasured: "border border-dashed border-edge-strong text-ink-muted",
  no_record: "text-ink-muted",
};

/** 과거 성적 배지 — 백엔드 문구(text_ko) 그대로, 모양만 kind로 가른다(측정 실선·미측정 점선·기록 없음 테두리 없음). */
export function ResultBadge({ badge }: { badge: BoardRow["badge"] | null | undefined }) {
  if (!badge?.text_ko) return <span className="text-xs text-ink-muted">—</span>;
  const kind = Object.hasOwn(RESULT_STYLE, badge.kind) ? badge.kind : "no_record";
  return (
    <span
      className={`inline-block max-w-[18rem] whitespace-normal rounded-md text-xs leading-5 ${kind === "no_record" ? "" : "px-2 py-0.5"} ${RESULT_STYLE[kind]}`}
      data-kind={kind}
    >
      {badge.text_ko}
    </span>
  );
}

/** lag_rule 판정 표시 — 짧은 문구와 전체 설명(title). */
export function LagRuleNote() {
  return (
    <span className="text-[11px] text-ink-muted" title="당시 공표값이 아니라 최신 수정값으로 재현">
      최신 수정값 재현
    </span>
  );
}
