"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import PageHeader from "@/components/ui/PageHeader";
import LoadingState from "@/components/ui/LoadingState";
import { pushQuery } from "@/lib/urlQuery";
import PhaseQuadrant from "./PhaseQuadrant";
import RiskGauge from "./RiskGauge";
import PhaseTimeline from "./PhaseTimeline";
import PhasePerformance from "./PhasePerformance";
import USIndicators from "./USIndicators";
import KoreaMacro from "./KoreaMacro";
import RegimeSynthesis from "./synthesis/RegimeSynthesis";
import RegimeCatalog from "./catalog/RegimeCatalog";

function RegimeContent() {
  const params = useSearchParams();
  const sectionParam = params.get("section");
  const section =
    sectionParam === "phase" || sectionParam === "models"
      ? sectionParam
      : "indicators";
  const country = params.get("country") === "kr" ? "kr" : "us";
  const region = params.get("region") === "kr" ? "kr" : "us";
  // 아래 Insight 자체 모델 블록(좌표·위험 압력·관측 이력·자산 반응)은 미국 입력만 쓴다 —
  // 한국을 골랐을 때 한국 판정으로 읽히지 않게 "미국 기준"을 붙인다.
  const usBasisBadge =
    region === "kr" ? <span className="badge-neutral">미국 기준</span> : null;
  const [historyOpen, setHistoryOpen] = useState(false);
  const updateView = pushQuery;

  return (
    <div className="flex flex-col gap-6 pb-10">
      <PageHeader
        title="경제 · 매크로"
        description="금리·물가·고용·환율의 관측값과 흐름을 확인하고, 경기 국면의 해석으로 연결합니다."
      />
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-edge pb-4">
        <div className="segmented-control" aria-label="경제 분석 항목">
          <button
            type="button"
            aria-pressed={section === "indicators"}
            onClick={() => updateView({ section: "indicators" })}
          >
            경제 지표
          </button>
          <button
            type="button"
            aria-pressed={section === "phase"}
            onClick={() => updateView({ section: "phase" })}
          >
            국면 종합
          </button>
          <button
            type="button"
            aria-pressed={section === "models"}
            onClick={() => updateView({ section: "models" })}
          >
            국면 모델
          </button>
        </div>
        {section === "indicators" && (
          <div className="flex gap-2" aria-label="경제 지표 국가">
            <button
              type="button"
              className="filter-chip"
              aria-pressed={country === "us"}
              onClick={() => updateView({ country: "us" })}
            >
              미국 · FRED
            </button>
            <button
              type="button"
              className="filter-chip"
              aria-pressed={country === "kr"}
              onClick={() => updateView({ country: "kr" })}
            >
              한국 · ECOS / OECD
            </button>
          </div>
        )}
        {section !== "indicators" && (
          <div className="flex gap-2" role="group" aria-label="국면 지역">
            <button
              type="button"
              className="filter-chip"
              aria-pressed={region === "kr"}
              onClick={() => updateView({ region: "kr" })}
            >
              한국
            </button>
            <button
              type="button"
              className="filter-chip"
              aria-pressed={region === "us"}
              onClick={() => updateView({ region: "us" })}
            >
              미국
            </button>
          </div>
        )}
      </div>
      {section === "indicators" ? (
        <>
          <p className="text-sm leading-6 text-ink-secondary">
            지표마다 발표 주기가 다릅니다. 기준일과 단위를 함께 확인하세요.
          </p>
          {country === "us" ? <USIndicators /> : <KoreaMacro />}
        </>
      ) : section === "models" ? (
        <RegimeCatalog region={region} />
      ) : (
        <>
          <RegimeSynthesis region={region} />
          <section className="space-y-4" aria-labelledby="regime-current">
            <div>
              <p className="text-xs font-medium text-ink-muted">
                Insight 자체 모델
              </p>
              <h2
                id="regime-current"
                className="flex flex-wrap items-center gap-2 text-lg font-semibold"
              >
                성장·물가와 위험 압력
                {usBasisBadge}
              </h2>
              <p className="mt-1 text-sm leading-6 text-ink-secondary">
                성장과 물가의 방향으로 경기의 위치를 보고, 시장 위험 지표를 함께
                살펴봅니다.
                {usBasisBadge &&
                  " 한국을 골라도 아래 블록은 미국 경기선행지수·물가와 미국 시장 위험 지표로 계산합니다."}
              </p>
            </div>
            <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-3">
              <PhaseQuadrant className="lg:col-span-2" />
              <RiskGauge />
            </div>
          </section>
          <section className="space-y-4" aria-labelledby="regime-history">
            <h2
              id="regime-history"
              className="flex flex-wrap items-center gap-2 text-lg font-semibold"
            >
              경기 국면의 변화
              {usBasisBadge}
            </h2>
            <PhaseTimeline />
          </section>
          <details
            className="rounded-xl border border-edge bg-surface p-5"
            onToggle={(event) => setHistoryOpen(event.currentTarget.open)}
          >
            <summary className="cursor-pointer text-sm font-medium text-ink-secondary">
              과거 같은 국면의 자산 흐름 살펴보기
              {usBasisBadge && <span className="ml-2">{usBasisBadge}</span>}
            </summary>
            {historyOpen && (
              <div className="mt-5">
                <p className="mb-4 text-xs leading-6 text-ink-muted">
                  과거 같은 국면에 해당했던 달의 통계입니다. 표본 수를 함께
                  확인하세요.
                </p>
                <PhasePerformance />
              </div>
            )}
          </details>
        </>
      )}
    </div>
  );
}

export default function Regime() {
  return (
    <Suspense fallback={<LoadingState label="경제 화면을 준비하는 중…" />}>
      <RegimeContent />
    </Suspense>
  );
}
