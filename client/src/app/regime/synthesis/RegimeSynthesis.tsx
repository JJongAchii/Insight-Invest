"use client";

// 국면 종합 — S1 질문별 요약, S2 국면 보드(md 이상 표 · 미만 카드), S3 국면 지도. 지역은 ?region= (설계 §9.2).
// 질문을 섞은 점수는 만들지 않는다. 문구는 관찰형이다(§9.5).
import React from "react";
import type { RegimeBoard as RegimeBoardData, RegimeRegionParam } from "@/state/api";
import { isAvailable, useFetchRegimesBoardQuery } from "@/state/api";
import Card from "@/components/ui/Card";
import InfoTip from "@/components/ui/InfoTip";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import { decisionDay } from "@/lib/regimeScale.mjs";
import QuestionSummaryStrip from "./QuestionSummaryStrip";
import RegimeBoardTable from "./RegimeBoardTable";
import RegimeBoardCards from "./RegimeBoardCards";
import RegimeMap from "./RegimeMap";
import { REGION_KO, orderedQuestions } from "./parts";

/** "2026-11-28T21:30:00+09:00" → "2026-11-28 21:30" (KST로 적힌 값 그대로). */
function stamp(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const text = String(iso);
  return text.length >= 16 ? `${text.slice(0, 10)} ${text.slice(11, 16)}` : text;
}

function SynthesisBody({ board, region }: { board: RegimeBoardData; region: RegimeRegionParam }) {
  const summaries = board.summaries ?? {};
  const scales = board.scales ?? {};
  const rows = Array.isArray(board.rows) ? board.rows : [];
  const questions = orderedQuestions(Object.keys(summaries));
  const names = new Map(rows.map((row) => [row.model_id, row.name_ko]));
  const market = summaries.market;
  const lagRuleShown = rows.some((row) => row.vintage_quality === "lag_rule");
  const built = stamp(board.built_at);

  if (questions.length === 0) {
    return (
      <Card>
        <EmptyState
          title="이 지역의 국면 판정이 아직 없습니다"
          hint="재구축 회차가 모델별 판정을 만들면 여기에 질문별로 모입니다."
        />
      </Card>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <section aria-labelledby="regime-summary-title" className="space-y-3">
        <div>
          <div className="flex items-center gap-1.5">
            <h2 id="regime-summary-title" className="text-lg font-semibold">
              질문별 요약
            </h2>
            <InfoTip helpKey="regime.synthesis" />
          </div>
          {market && (
            <p className="mt-1 text-sm leading-6 text-ink-secondary">
              시장 국면 모델 {market.n_models ?? 0}개 가운데 {market.counts?.bear ?? 0}개가 약세
              {market.latest_decision && (
                <span className="num text-ink-muted"> · 기준 {decisionDay(market.latest_decision)}</span>
              )}
            </p>
          )}
          <p className="mt-0.5 text-xs text-ink-muted">
            {REGION_KO[region]} · 질문마다 갱신이 정상인 모델의 마지막 실시간 판정을 셉니다
            {built && <span className="num whitespace-nowrap"> · 보드 {built} KST</span>}
          </p>
        </div>
        <QuestionSummaryStrip questions={questions} summaries={summaries} scales={scales} names={names} />
      </section>

      <section aria-labelledby="regime-board-title">
        <Card
          headingLevel={2}
          title={
            <span className="inline-flex items-center gap-1.5">
              <span id="regime-board-title">국면 보드</span>
              <InfoTip helpKey="regime.board" />
            </span>
          }
        >
          {rows.length === 0 ? (
            <EmptyState
              title="보드에 판정 행이 없습니다"
              hint="재계산을 기다리는 모델은 판정이 생기면 여기에 표시됩니다."
            />
          ) : (
            <>
              <div className="hidden md:block">
                <RegimeBoardTable rows={rows} scales={scales} region={region} />
              </div>
              <div className="md:hidden">
                <RegimeBoardCards rows={rows} scales={scales} region={region} />
              </div>
              <p className="mt-4 text-xs leading-5 text-ink-muted">
                판정일은 그 판정을 알 수 있었던 날(KST), 참조는 자료가 가리키는 기간입니다.
                {lagRuleShown && " 빗금 칸은 당시 공표값이 아니라 최신 수정값으로 재현한 판정입니다."}
              </p>
            </>
          )}
        </Card>
      </section>

      <RegimeMap region={region} questions={questions} scales={scales} />
    </div>
  );
}

/** 국면 종합 — 보드가 없거나(available:false·`{}`) 불러오지 못해도 화면이 깨지지 않는다. */
export default function RegimeSynthesis({ region }: { region: RegimeRegionParam }) {
  const { currentData, error, isFetching, refetch } = useFetchRegimesBoardQuery({ region });

  if (error && !isFetching) {
    return (
      <Card>
        <ErrorState message="국면 보드를 불러오지 못했습니다" onRetry={refetch} />
      </Card>
    );
  }
  if (!currentData) {
    return (
      <Card>
        <LoadingState label="국면 보드를 불러오는 중…" />
      </Card>
    );
  }
  if (!isAvailable<RegimeBoardData>(currentData)) {
    const detail =
      "detail" in currentData && typeof currentData.detail === "string" ? currentData.detail : undefined;
    return (
      <Card>
        <EmptyState title="국면 보드를 아직 만들지 않았습니다" hint={detail} />
      </Card>
    );
  }
  return <SynthesisBody board={currentData} region={region} />;
}
