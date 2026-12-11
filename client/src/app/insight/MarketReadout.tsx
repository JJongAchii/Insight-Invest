"use client";

import Link from "next/link";
import React from "react";

import ErrorState from "@/components/ui/ErrorState";
import StatusIcon from "@/components/info/StatusIcon";
import { withMinus } from "@/components/info/format";
import { useFetchOverviewQuery } from "@/state/api";

/** KR insight page's compact interpretation layer; raw sections remain the evidence drill-down. */
const MarketReadout: React.FC = () => {
  const { data, error, refetch } = useFetchOverviewQuery();
  if (error) {
    return (
      <section className="rounded-2xl border border-edge bg-surface" aria-label="시장 참여 요약">
        <ErrorState message="시장폭·수급 요약을 불러오지 못했습니다" onRetry={refetch} />
      </section>
    );
  }
  if (!data) return null;

  const kr = data.evidence.filter((item) => item.key === "breadth" || item.key === "flow");
  if (kr.length === 0) return null;
  const positive = kr.filter((item) => item.tone === "positive").length;
  const negative = kr.filter((item) => item.tone === "negative").length;
  const reading =
    positive === kr.length
      ? "시장 참여 개선"
      : negative === kr.length
        ? "시장 참여 위축"
        : "수급과 시장폭 엇갈림";
  const toneLabel = {
    positive: "우호",
    neutral: "중립",
    negative: "경계",
  } as const;
  // A reading of the evidence is a status (design layer 1 §3.2): 우호 quiet with ✓, 경계 the bad status with ✕.
  const toneColor = {
    positive: "var(--status-good)",
    neutral: "var(--text-muted)",
    negative: "var(--status-bad)",
  } as const;
  const conflict = data.conflicts.some((text) => text.includes("KR"));

  return (
    <section className="relative overflow-hidden rounded-2xl border border-edge bg-surface">
      <div className="grid lg:grid-cols-[minmax(0,1fr)_15rem]">
        <div className="p-5 sm:p-6">
          <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
            <div>
              <p className="text-meta font-medium text-ink-muted">시장 참여</p>
              <h2 className="mt-1 text-section font-semibold tracking-[-0.02em] text-ink">{reading}</h2>
            </div>
            <span className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-meta font-medium ${conflict ? "border-status-warn/50 bg-status-warn/10 text-ink" : "border-edge text-ink-secondary"}`}>
              <StatusIcon level={conflict ? "warn" : "good"} size={12} />
              {conflict ? "근거 재확인" : "근거 일치"}
            </span>
          </div>
          <div className="divide-y divide-edge border-y border-edge">
            {kr.map((item) => (
              <article key={item.key} className="grid gap-2 py-4 sm:grid-cols-[5.5rem_minmax(0,1fr)_4.5rem] sm:items-start sm:gap-4">
                <div>
                  <p className="text-meta font-semibold text-ink">{item.key === "breadth" ? "시장폭" : "수급"}</p>
                  <p className="num mt-1 text-meta text-ink-muted">{item.as_of}</p>
                </div>
                <div>
                  <p className="text-sm font-semibold text-ink">{withMinus(item.title)}</p>
                  <p className="mt-1 text-meta leading-5 text-ink-secondary">{withMinus(item.detail)}</p>
                </div>
                <div className="flex items-center gap-1.5 text-meta sm:justify-end" style={{ color: toneColor[item.tone] }}>
                  {item.tone === "positive" ? (
                    <StatusIcon level="good" size={12} />
                  ) : item.tone === "negative" ? (
                    <StatusIcon level="bad" size={12} />
                  ) : (
                    <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden />
                  )}
                  {toneLabel[item.tone]}
                </div>
              </article>
            ))}
          </div>
        </div>
        <aside className="border-t border-edge bg-raised/30 p-5 lg:border-l lg:border-t-0">
          <p className="text-meta font-medium text-ink-muted">읽는 법</p>
          <p className="mt-3 text-sm leading-6 text-ink-secondary">
            지수가 올라도 상승 종목이 줄거나 수급이 약하면 시장 전체의 회복으로 해석하지 않습니다.
          </p>
          {conflict && (
            <p className="mt-3 text-meta leading-5 text-status-warn"><StatusIcon level="warn" size={12} inline />현재 관측이 엇갈립니다. 각 데이터의 기준일을 함께 확인하세요.</p>
          )}
          <Link href="/regime?section=phase" className="mt-5 inline-flex text-meta font-medium text-ink-secondary underline-offset-4 hover:text-ink hover:underline">
            글로벌 국면과 비교하기 →
          </Link>
        </aside>
      </div>
    </section>
  );
};

export default MarketReadout;
