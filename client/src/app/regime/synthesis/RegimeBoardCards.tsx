// S2 국면 보드(md 미만) — 질문별 카드 목록. 카드 전체가 모델 상세 링크다.
import React from "react";
import Link from "next/link";
import type { BoardRow, QuestionScaleJson, RegimeQuestion, RegimeRegionParam } from "@/state/api";
import { decisionDay } from "@/lib/regimeScale.mjs";
import {
  CADENCE_KO,
  HORIZON_KO,
  LagRuleNote,
  ResultBadge,
  StateChip,
  UnitStatusBadge,
  formatScore,
  modelHref,
  orderedQuestions,
  questionLabel,
} from "./parts";

interface RegimeBoardCardsProps {
  rows: BoardRow[];
  scales: Partial<Record<RegimeQuestion, QuestionScaleJson>>;
  region: RegimeRegionParam;
}

function BoardCard({
  row,
  scale,
  region,
}: {
  row: BoardRow;
  scale: QuestionScaleJson | undefined;
  region: RegimeRegionParam;
}) {
  const lagRule = row.vintage_quality === "lag_rule";
  return (
    <Link
      prefetch={false}
      href={modelHref(row.model_id, region)}
      className="block rounded-xl border border-edge bg-raised/40 p-3.5 transition-colors hover:border-edge-strong hover:bg-raised"
    >
      <span className="flex items-start justify-between gap-3">
        <span className="min-w-0 font-medium leading-5 text-ink">{row.name_ko}</span>
        <StateChip
          question={row.question}
          scale={scale}
          scaleValue={row.state?.scale_value}
          symbol={row.state?.symbol}
          label={row.state?.label_ko}
          hatched={lagRule}
        />
      </span>
      {row.score && (
        <span className="mt-1.5 block text-meta leading-5 text-ink-muted">
          {row.score.label_ko} <span className="num text-ink">{formatScore(row.score)}</span>
        </span>
      )}
      {/* 단위 상태 배지는 판정일 옆이다(설계 §9.2) — 표의 판정일·참조 칸과 같다. */}
      <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-meta leading-5 text-ink-muted">
        <span className="num">
          판정 {decisionDay(row.decision_date)} · 참조 {row.ref_period}
          {row.last_change?.decision_date && <> · {decisionDay(row.last_change.decision_date)}부터</>}
        </span>
        <UnitStatusBadge status={row.unit_status} />
      </span>
      <span className="mt-2 flex flex-wrap items-center gap-2">
        <ResultBadge badge={row.badge} />
      </span>
      <span className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-meta text-ink-muted">
        <span>
          {HORIZON_KO[row.horizon] ?? row.horizon} · {CADENCE_KO[row.cadence] ?? row.cadence} 판정 ·{" "}
          <span className="num">{row.fidelity}</span> {row.evidence}
        </span>
        {lagRule && <LagRuleNote />}
      </span>
    </Link>
  );
}

export default function RegimeBoardCards({ rows, scales, region }: RegimeBoardCardsProps) {
  const questions = orderedQuestions(rows.map((row) => row.question));
  return (
    <div className="flex flex-col gap-5">
      {questions.map((question) => {
        const members = rows.filter((row) => row.question === question);
        const label = questionLabel(question);
        return (
          <div key={question}>
            <h3 className="text-meta font-semibold text-ink-secondary">
              {label}
              <span className="ml-1 font-normal text-ink-muted">· {members.length}개</span>
            </h3>
            <ul className="mt-2 flex flex-col gap-2" aria-label={`${label} 모델`}>
              {members.map((row) => (
                <li key={row.model_id}>
                  <BoardCard row={row} scale={scales[question]} region={region} />
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </div>
  );
}
