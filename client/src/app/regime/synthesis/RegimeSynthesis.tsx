"use client";

// 국면 종합 — S1 질문별 요약, S2 국면 보드(md 이상 표 · 미만 카드), S3 국면 지도. 지역은 ?region= (설계 §9.2).
// 질문을 섞은 점수는 만들지 않는다. 문구는 관찰형이다(§9.5). 집계한 모델도 보드 행도 없으면(지역의 단위가 모두 입력
// 자료 없음 등) 세 구획 대신 빈 상태 하나가 집계 제외 사유를 묶어 보인다 — 0을 센 요약·빈 보드·빈 지도를 늘어놓지 않는다.
import React, { useMemo } from "react";
import type {
  BoardRow,
  QuestionSummary,
  RegimeBoard as RegimeBoardData,
  RegimeCatalog as RegimeCatalogData,
  RegimeRegionParam,
} from "@/state/api";
import { isAvailable, useFetchRegimesBoardQuery, useFetchRegimesCatalogQuery } from "@/state/api";
import Card from "@/components/ui/Card";
import InfoTip from "@/components/ui/InfoTip";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import { decisionDay, unitStatusLabel } from "@/lib/regimeScale.mjs";
import QuestionSummaryStrip, { type ModelNameOf } from "./QuestionSummaryStrip";
import RegimeBoardTable from "./RegimeBoardTable";
import RegimeBoardCards from "./RegimeBoardCards";
import RegimeMap from "./RegimeMap";
import { REGION_KO, UnitStatusBadge, orderedQuestions } from "./parts";

type Excluded = QuestionSummary["excluded"][number];

/** 집계 제외 사유 → 그 사유를 풀어 쓴 관찰형 문장(빈 상태의 사유 묶음). 사유 라벨(unitStatusLabel)은 배지로 따로 보인다. */
const REASON_NOTE: Record<string, string> = {
  input_missing: "판정에 쓰는 입력 자료가 아직 없습니다",
  rebuild_pending: "재구축 회차를 기다리는 중입니다",
  checkpoint: "재구축 회차가 계산을 이어 가는 중입니다",
  failed: "계산에 실패했고 이전 판정이 없습니다",
  skipped_budget: "회차의 시간 예산이 다해 계산하지 않았습니다",
  no_decision: "계산은 끝났지만 실시간 판정이 없습니다",
  unknown_state: "마지막 판정의 상태가 지금 명세에 없습니다",
};

/** "2026-11-28T21:30:00+09:00" → "2026-11-28 21:30" (KST로 적힌 값 그대로). */
function stamp(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const text = String(iso);
  return text.length >= 16 ? `${text.slice(0, 10)} ${text.slice(11, 16)}` : text;
}

function excludedOf(summary: QuestionSummary | undefined): Excluded[] {
  return Array.isArray(summary?.excluded) ? summary.excluded.filter((item) => item && item.model_id) : [];
}

/**
 * 모델 id → 이름. 보드 행의 이름이 먼저이고, 행이 없는 모델(집계 제외)은 카탈로그 명세의 이름이다 — 카탈로그(RTK 캐시)는
 * 그런 모델이 있을 때만 부른다. 카탈로그를 쓸 수 없으면(오류·available:false·`{}`) 모델 id, 불러오는 중이면 null이다.
 */
function useModelNames(rows: BoardRow[], ids: string[]): ModelNameOf {
  const fromBoard = useMemo(() => new Map(rows.map((row) => [row.model_id, row.name_ko])), [rows]);
  const needed = ids.some((id) => !fromBoard.get(id));
  const { currentData, isError } = useFetchRegimesCatalogQuery(undefined, { skip: !needed });
  const fromCatalog = useMemo(() => {
    if (!isAvailable<RegimeCatalogData>(currentData)) return null;
    const entries = Array.isArray(currentData.implemented) ? currentData.implemented : [];
    return new Map(
      entries
        .filter((entry) => typeof entry?.spec?.id === "string")
        .map((entry) => [entry.spec.id, entry.spec.name_ko || entry.spec.id]),
    );
  }, [currentData]);
  const pending = needed && currentData === undefined && !isError;
  return (id) => fromBoard.get(id) || fromCatalog?.get(id) || (pending ? null : id);
}

/**
 * 집계한 모델도 보드 행도 없을 때의 빈 상태 하나 — 집계 제외 사유를 사유별로 묶어(라벨·풀어 쓴 문장·모델 수·이름)
 * 보인다. 질문별 요약·국면 보드·국면 지도는 그리지 않는다(지도는 요청하지도 않는다).
 */
function NoDecisionState({
  region,
  excluded,
  nameOf,
  built,
}: {
  region: RegimeRegionParam;
  excluded: Excluded[];
  nameOf: ModelNameOf;
  built: string | null;
}) {
  const groups = useMemo(() => {
    const byReason = new Map<string, string[]>();
    for (const item of excluded) {
      const reason = String(item.reason ?? "");
      byReason.set(reason, [...(byReason.get(reason) ?? []), item.model_id]);
    }
    return [...byReason].map(([reason, ids]) => ({ reason, ids: [...new Set(ids)] }));
  }, [excluded]);
  const total = groups.reduce((sum, group) => sum + group.ids.length, 0);
  const title = `${REGION_KO[region]} 국면 판정이 아직 없습니다`;
  return (
    <section aria-labelledby="regime-empty-title">
      <Card>
        <h2 id="regime-empty-title" className="text-lg font-semibold text-ink">
          {title}
        </h2>
        <p className="mt-1 text-sm leading-6 text-ink-secondary">
          {total > 0
            ? `모델 ${total}개 모두 집계할 판정이 아직 없습니다. 판정이 생기면 질문별 요약·국면 보드·국면 지도가 여기에 나옵니다.`
            : "모델이 판정을 내면 질문별 요약·국면 보드·국면 지도가 여기에 나옵니다."}
        </p>
        {groups.length > 0 && (
          <ul className="mt-4 space-y-3" aria-label="집계에서 뺀 모델과 사유">
            {groups.map(({ reason, ids }) => {
              const names = ids.map((id) => ({ id, name: nameOf(id) }));
              const pending = names.some((item) => item.name === null);
              const note = Object.hasOwn(REASON_NOTE, reason) ? REASON_NOTE[reason] : null;
              return (
                <li key={reason} className="rounded-xl border border-edge bg-raised/40 p-3.5">
                  <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <UnitStatusBadge status={reason} />
                    <span className="num text-meta text-ink-muted">모델 {ids.length}개</span>
                  </p>
                  {note && <p className="mt-1.5 text-sm leading-6 text-ink-secondary">{note}</p>}
                  {pending ? (
                    <p className="mt-2 text-meta text-ink-muted">모델 이름을 불러오는 중…</p>
                  ) : (
                    <ul
                      className="mt-2 grid gap-x-4 gap-y-1 text-meta leading-5 text-ink-secondary sm:grid-cols-2 xl:grid-cols-3"
                      aria-label={`${unitStatusLabel(reason) || reason} 모델`}
                    >
                      {names.map(({ id, name }) => (
                        <li key={id} className={`min-w-0 break-words ${name === id ? "font-mono" : ""}`}>
                          {name}
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              );
            })}
          </ul>
        )}
        {built && <p className="num mt-4 text-meta text-ink-muted">보드 {built} KST</p>}
      </Card>
    </section>
  );
}

function SynthesisBody({ board, region }: { board: RegimeBoardData; region: RegimeRegionParam }) {
  const summaries = board.summaries ?? {};
  const scales = board.scales ?? {};
  const rows = useMemo(() => (Array.isArray(board.rows) ? board.rows : []), [board.rows]);
  const questions = orderedQuestions(Object.keys(summaries));
  const excluded = questions.flatMap((question) => excludedOf(summaries[question]));
  const nameOf = useModelNames(rows, excluded.map((item) => item.model_id));
  const market = summaries.market;
  const marketCounted = market?.n_models ?? 0;
  const lagRuleShown = rows.some((row) => row.vintage_quality === "lag_rule");
  const built = stamp(board.built_at);

  // 어느 질문도 모델을 세지 않았고 행도 없다 — 0을 센 요약·빈 보드·빈 지도 대신 사유를 묶은 빈 상태 하나.
  if (rows.length === 0 && !questions.some((question) => (summaries[question]?.n_models ?? 0) > 0)) {
    return <NoDecisionState region={region} excluded={excluded} nameOf={nameOf} built={built} />;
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
          {market && marketCounted > 0 && (
            <p className="mt-1 text-sm leading-6 text-ink-secondary">
              시장 국면 모델 {marketCounted}개 가운데 {market.counts?.bear ?? 0}개가 약세
              {market.latest_decision && (
                <span className="num text-ink-muted"> · 기준 {decisionDay(market.latest_decision)}</span>
              )}
            </p>
          )}
          <p className="mt-0.5 text-meta text-ink-muted">
            {REGION_KO[region]} · 질문마다 갱신이 정상인 모델의 마지막 실시간 판정을 셉니다
            {built && <span className="num whitespace-nowrap"> · 보드 {built} KST</span>}
          </p>
        </div>
        <QuestionSummaryStrip questions={questions} summaries={summaries} scales={scales} nameOf={nameOf} />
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
            <EmptyState title="보드에 판정 행이 없습니다" hint="모델이 판정을 내면 여기에 모델별로 표시됩니다." />
          ) : (
            <>
              <div className="hidden md:block">
                <RegimeBoardTable rows={rows} scales={scales} region={region} />
              </div>
              <div className="md:hidden">
                <RegimeBoardCards rows={rows} scales={scales} region={region} />
              </div>
              <p className="mt-4 text-meta leading-5 text-ink-muted">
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
