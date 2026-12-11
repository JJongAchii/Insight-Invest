"use client";

import React, { useMemo, useState } from "react";
import {
  RegimePhaseName,
  useFetchRegimePhasePerformanceQuery,
  useFetchRegimePhaseQuery,
} from "@/state/api";
import Card from "@/components/ui/Card";
import InfoTip from "@/components/ui/InfoTip";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import { monthEndText } from "@/lib/baseRates.mjs";
import { PHASE_COLORS, PHASE_ORDER, phaseLabel, phaseTint } from "./phases";

const MIN_MONTHS = 30; // 달 수 30 미만은 회색 + "N<30"(도움말 규칙)

const finite = (v: number | null | undefined): v is number => typeof v === "number" && Number.isFinite(v);

const pct = (v: number | null | undefined, digits = 2) =>
  finite(v) ? `${v < 0 ? "−" : ""}${Math.abs(v).toFixed(digits)}%` : "—";

const pp = (v: number | null | undefined) => {
  if (!finite(v)) return "—";
  const text = Math.abs(v).toFixed(2);
  return Number(text) === 0 ? `${text}%p` : `${v > 0 ? "+" : "−"}${text}%p`;
};

const retClass = (v: number | null | undefined, muted = false) =>
  muted || !finite(v) ? "num text-ink-muted" : v >= 0 ? "metric-positive" : "metric-negative";

const LIMIT_CAPTION =
  "과거 국면은 지금의 고쳐진 OECD 선행지수와 물가로 다시 매긴 것이라, 그때 실제로 알 수 있던 판정과 다를 수 있습니다. 국면 모델 랩이 시점 자료로 다시 감사하고 있습니다.";

/** Per-phase asset performance against an any-month baseline, with phase tabs (current phase first). */
const PhasePerformance: React.FC = () => {
  const { data, isLoading, error, refetch } =
    useFetchRegimePhasePerformanceQuery();
  const { data: phaseData } = useFetchRegimePhaseQuery();

  const currentPhase = phaseData?.current?.phase;

  // Current phase first, then canonical order; only phases present in data.
  const availablePhases = useMemo(() => {
    const present = PHASE_ORDER.filter(
      (p) => (data?.phases?.[p]?.length ?? 0) > 0
    );
    if (currentPhase && present.includes(currentPhase)) {
      return [currentPhase, ...present.filter((p) => p !== currentPhase)];
    }
    return present;
  }, [data, currentPhase]);

  const [selected, setSelected] = useState<RegimePhaseName | null>(null);
  const activePhase = selected ?? availablePhases[0] ?? null;
  const rows = activePhase ? (data?.phases?.[activePhase] ?? []) : [];
  const baseline = data?.baseline ?? {};

  return (
    <Card
      className="min-h-[18rem]"
      title={
        <span className="inline-flex items-center gap-1.5">
          국면별 자산 반응
          <InfoTip helpKey="regime.performance" />
        </span>
      }
      action={
        data?.as_of && (
          <span className="text-meta text-ink-muted">{monthEndText(data.as_of, new Date().toISOString())}</span>
        )
      }
    >
      {error ? (
        <ErrorState
          message="국면별 자산 반응을 불러오지 못했습니다"
          onRetry={refetch}
        />
      ) : isLoading || !data ? (
        <LoadingState label="국면별 성과 표본을 불러오는 중..." />
      ) : availablePhases.length === 0 ? (
        <EmptyState
          title="국면별 성과 표본이 없습니다"
          hint="계산이 완료되면 국면별 월 수익률과 표본 수가 표시됩니다"
        />
      ) : (
        <div className="flex flex-col gap-4">
          {/* Phase tabs */}
          <div className="flex flex-wrap items-center gap-2">
            {availablePhases.map((phase) => {
              const isActive = phase === activePhase;
              return (
                <button
                  key={phase}
                  onClick={() => setSelected(phase)}
                  aria-pressed={isActive}
                  className="px-3 py-1.5 rounded-lg text-meta font-medium border transition-colors"
                  style={
                    isActive
                      ? {
                          color: PHASE_COLORS[phase],
                          backgroundColor: phaseTint(phase, 12),
                          borderColor: PHASE_COLORS[phase],
                        }
                      : {
                          color: "var(--text-secondary)",
                          borderColor: "var(--border)",
                        }
                  }
                >
                  {phaseLabel(phase)}
                  {phase === currentPhase && (
                    <span className="ml-1.5 opacity-80">· 현재</span>
                  )}
                </button>
              );
            })}
          </div>

          {rows.length === 0 ? (
            <EmptyState title="이 국면의 표본이 없습니다" />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[19rem] text-meta sm:text-sm" data-testid="phase-performance-table">
                <thead>
                  {/* 폰: 머리글은 띄어쓰기에서만 줄을 바꾸고 글자·칸 여백을 줄여 390폭에서도 다섯 열이 카드 안에 든다 */}
                  <tr className="table-header break-keep">
                    <th className="rounded-l-lg px-2 py-2.5 text-left sm:px-4">자산</th>
                    <th className="px-2 py-2.5 text-right sm:px-4">
                      이 국면 평균 월수익
                      <span className="block text-meta font-normal">(오른 달 비율)</span>
                    </th>
                    <th className="px-2 py-2.5 text-right sm:px-4">
                      아무 달 평균 월수익
                      <span className="block text-meta font-normal">(오른 달 비율)</span>
                    </th>
                    <th className="whitespace-nowrap px-2 py-2.5 text-right sm:px-4">차이</th>
                    <th className="whitespace-nowrap rounded-r-lg px-2 py-2.5 text-right sm:px-4">달 수</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => {
                    const base = baseline[row.ticker];
                    const thin = row.n_months < MIN_MONTHS;
                    const diff =
                      finite(row.mean_monthly_ret) && finite(base?.mean_monthly_ret)
                        ? row.mean_monthly_ret - base.mean_monthly_ret
                        : null;
                    return (
                      <tr key={row.ticker} className="table-row">
                        <td className="table-cell px-2 font-medium sm:px-4">{row.ticker}</td>
                        <td className="table-cell px-2 text-right sm:px-4">
                          <span className={retClass(row.mean_monthly_ret, thin)}>{pct(row.mean_monthly_ret)}</span>
                          <span className="num block text-meta text-ink-muted">({pct(row.hit_rate, 1)})</span>
                        </td>
                        <td className="table-cell px-2 text-right sm:px-4">
                          <span className={retClass(base?.mean_monthly_ret)}>{pct(base?.mean_monthly_ret)}</span>
                          <span className="num block text-meta text-ink-muted">
                            ({pct(base?.hit_rate, 1)})
                          </span>
                        </td>
                        <td className="table-cell whitespace-nowrap px-2 text-right sm:px-4">
                          <span className={`num ${thin ? "text-ink-muted" : "text-ink"}`}>{pp(diff)}</span>
                        </td>
                        <td className="table-cell whitespace-nowrap px-2 text-right sm:px-4">
                          <span className="num text-ink-muted">{row.n_months}</span>
                          {thin && (
                            <span className="ml-1.5 rounded border border-edge-strong px-1 text-meta text-ink-muted">
                              N&lt;30
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          <p className="break-keep text-meta leading-5 text-ink-secondary" data-testid="phase-performance-limit">
            {LIMIT_CAPTION}
          </p>
          {Object.keys(baseline).length === 0 && (
            <p className="text-meta text-ink-muted">
              아무 달 기준선은 다음 정기 회차가 계산하면 표시됩니다.
            </p>
          )}
        </div>
      )}
    </Card>
  );
};

export default PhasePerformance;
