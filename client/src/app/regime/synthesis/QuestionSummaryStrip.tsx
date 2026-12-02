// S1 질문별 요약 — 백엔드 summaries에 있는 질문마다 타일 하나. 갱신이 정상이고 판정이 있는 모델만 센 값이다.
import React from "react";
import type { QuestionScaleJson, QuestionSummary, RegimeQuestion } from "@/state/api";
import StatTile from "@/components/ui/StatTile";
import InfoTip from "@/components/ui/InfoTip";
import { decisionDay, unitStatusLabel } from "@/lib/regimeScale.mjs";
import { QUESTION_KO, stateLook } from "./parts";

/** 모델 id → 이름(보드 행, 행이 없으면 카탈로그). 카탈로그를 불러오는 중이면 null이다(useModelNames). */
export type ModelNameOf = (modelId: string) => string | null;

interface QuestionSummaryStripProps {
  questions: RegimeQuestion[];
  summaries: Partial<Record<RegimeQuestion, QuestionSummary>>;
  scales: Partial<Record<RegimeQuestion, QuestionScaleJson>>;
  /** 집계 제외 사유에 적을 모델 이름. */
  nameOf: ModelNameOf;
}

// 열 수는 질문 수를 따른다(Tailwind가 찾을 수 있게 클래스 이름을 그대로 적는다).
const COLUMNS: Record<number, string> = {
  1: "md:grid-cols-1",
  2: "md:grid-cols-2",
  3: "md:grid-cols-3",
  4: "md:grid-cols-2 xl:grid-cols-4",
};
// 좁은 화면에서는 타일이 세로로 쌓이므로 오른쪽 경계 대신 아래쪽 경계를 쓴다.
const STACKED_TILE = "max-md:!border-r-0 max-md:!border-b max-md:last:!border-b-0";

type Level = { code: string; label_ko: string; symbol: string };

/** 척도 순서의 값 목록. 척도가 없으면 counts의 코드를 그대로 쓴다. */
function levelsOf(scale: QuestionScaleJson | undefined, counts: Record<string, number>): Level[] {
  if (scale?.levels?.length) return scale.levels;
  return Object.keys(counts).map((code) => ({ code, label_ko: code, symbol: "" }));
}

const countOf = (counts: Record<string, number>, code: string) => counts[code] ?? 0;

function CountValue({ text }: { text: string }) {
  return <span className="text-lg leading-7 md:text-xl">{text}</span>;
}

function PhaseCounts({
  levels,
  counts,
  scale,
}: {
  levels: Level[];
  counts: Record<string, number>;
  scale: QuestionScaleJson | undefined;
}) {
  return (
    <span className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm font-medium">
      {levels.map((level) => {
        const look = stateLook("growth_inflation", scale, level.code);
        return (
          <span key={level.code} className="inline-flex min-w-0 items-center gap-1.5">
            <span
              aria-hidden
              className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-[11px] font-semibold text-ink"
              style={look.tint ? { backgroundColor: look.tint } : undefined}
            >
              {level.symbol}
            </span>
            <span className="truncate font-sans text-ink-secondary">{level.label_ko}</span>
            <span className="text-ink">{countOf(counts, level.code)}</span>
          </span>
        );
      })}
    </span>
  );
}

function ExcludedNote({
  question,
  excluded,
  nameOf,
}: {
  question: RegimeQuestion;
  excluded: QuestionSummary["excluded"];
  nameOf: ModelNameOf;
}) {
  return (
    <span className="inline-flex items-center gap-1">
      집계 제외 {excluded.length}개
      <InfoTip label={`${QUESTION_KO[question]} 집계 제외 사유`}>
        <span className="mb-1 block text-[13px] font-semibold text-ink">집계에서 뺀 모델</span>
        {excluded.map((item) => {
          // 판정 행이 없는 모델의 이름은 카탈로그에서 온다. 카탈로그를 쓸 수 없을 때만 모델 id다.
          const name = nameOf(item.model_id);
          return (
            <span key={item.model_id} className="flex gap-1.5">
              <span className={name === item.model_id ? "font-mono text-ink-secondary" : "text-ink-secondary"}>
                {name ?? "…"}
              </span>
              <span className="text-ink-muted">{unitStatusLabel(item.reason) || item.reason}</span>
            </span>
          );
        })}
        <span className="mt-1.5 block text-ink-muted">
          갱신이 정상이고 최근 판정이 있는 모델만 셉니다.
        </span>
      </InfoTip>
    </span>
  );
}

function SummaryTile({
  question,
  summary,
  scale,
  nameOf,
}: {
  question: RegimeQuestion;
  summary: QuestionSummary;
  scale: QuestionScaleJson | undefined;
  nameOf: ModelNameOf;
}) {
  const counts = summary.counts ?? {};
  const total = summary.n_models ?? 0;
  const excluded = Array.isArray(summary.excluded) ? summary.excluded : [];
  const levels = levelsOf(scale, counts);
  const label = (code: string) => levels.find((level) => level.code === code)?.label_ko ?? code;

  let value: React.ReactNode;
  let detail: string | null = null;
  if (question === "market") {
    value = (
      <CountValue
        text={`${levels.map((level) => `${level.label_ko} ${countOf(counts, level.code)}`).join(" · ")} / ${total}`}
      />
    );
  } else if (question === "stress") {
    value = <CountValue text={`${label("high")} ${countOf(counts, "high")} / ${total}`} />;
    detail = `${label("crisis")} ${countOf(counts, "crisis")}`;
  } else if (question === "growth_inflation") {
    value = <PhaseCounts levels={levels} counts={counts} scale={scale} />;
    detail = `모델 ${total}개`;
  } else {
    value = (
      <CountValue
        text={`${levels.map((level) => `${level.label_ko} ${countOf(counts, level.code)}`).join(" · ")} / ${total}`}
      />
    );
  }

  const day = summary.latest_decision ? decisionDay(summary.latest_decision) : null;
  const parts = [
    detail && <span key="detail">{detail}</span>,
    <span key="day" className="num">{day ? `기준 ${day}` : "집계한 판정 없음"}</span>,
    excluded.length > 0 && <ExcludedNote key="excluded" question={question} excluded={excluded} nameOf={nameOf} />,
  ].filter(Boolean);
  return (
    <StatTile
      label={QUESTION_KO[question]}
      value={value}
      className={STACKED_TILE}
      sub={
        <span className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
          {parts.map((part, index) => (
            <React.Fragment key={index}>
              {index > 0 && <span aria-hidden>·</span>}
              {part}
            </React.Fragment>
          ))}
        </span>
      }
    />
  );
}

/** S1 — `.metric-strip` 안 질문별 타일. */
export default function QuestionSummaryStrip({ questions, summaries, scales, nameOf }: QuestionSummaryStripProps) {
  const shown = questions.filter((question) => summaries[question]);
  if (shown.length === 0) return null;
  // 타일은 .metric-strip의 직계 자식이어야 띠 모양(경계·배경)을 받는다 — 감싸지 않는다.
  // overflow-visible: 집계 제외 사유 InfoTip(절대 위치)이 띠 밖으로 열려야 한다. 타일은 투명하고 모서리가 각져
  // 띠가 잘라 낼 것이 없다(가로 넘침은 앱 껍데기의 overflow-x-clip이 막는다).
  return (
    <div
      className={`metric-strip overflow-visible grid-cols-1 ${COLUMNS[shown.length] ?? "md:grid-cols-3"}`}
      role="group"
      aria-label="질문별 요약"
    >
      {shown.map((question) => (
        <SummaryTile
          key={question}
          question={question}
          summary={summaries[question] as QuestionSummary}
          scale={scales[question]}
          nameOf={nameOf}
        />
      ))}
    </div>
  );
}
