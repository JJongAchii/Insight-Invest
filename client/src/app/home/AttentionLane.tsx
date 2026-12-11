"use client";

import React, { useMemo } from "react";
import Link from "next/link";
import StatusIcon from "@/components/info/StatusIcon";
import { categoryLabel } from "@/lib/categoryLabel";
import { withMinus } from "@/components/info/format";

import {
  AttentionItem,
  AttentionSeverity,
  useFetchAttentionQuery,
} from "@/state/api";

const SEVERITY_RANK: Record<AttentionSeverity, number> = {
  high: 0,
  medium: 1,
  low: 2,
};

// Severity is a status with its words: high = bad (✕), medium = warn (!), low = quiet. Never the up/down colours.
const SEVERITY_LABEL: Record<AttentionSeverity, string> = { high: "높음", medium: "보통", low: "참고" };

const AttentionCard: React.FC<{ item: AttentionItem }> = ({ item }) => (
  <Link
    href={item.link}
    className="group shrink-0 w-[280px] p-4 rounded-2xl border border-edge bg-surface
               hover:border-edge-strong hover:bg-raised transition-all duration-200"
  >
    <div className="flex items-center gap-2 mb-2">
      <span className="inline-flex shrink-0 items-center gap-1 text-meta text-ink-secondary">
        {item.severity === "high" ? (
          <StatusIcon level="bad" size={12} />
        ) : item.severity === "medium" ? (
          <StatusIcon level="warn" size={12} />
        ) : null}
        {SEVERITY_LABEL[item.severity]}
      </span>
      <span className="badge-neutral">{categoryLabel(item.category)}</span>
      {(item.ticker || item.name) && (
        <span className="ml-auto text-meta text-ink-muted num truncate">
          {item.ticker ?? item.name}
        </span>
      )}
    </div>
    <p className="text-sm font-semibold text-ink group-hover:text-ink line-clamp-2">
      {withMinus(item.title)}
    </p>
    <p className="text-meta text-ink-secondary mt-1 line-clamp-2">{withMinus(item.detail)}</p>
  </Link>
);

/** "오늘 주목" — attention items sorted high→low. Hidden on error. */
const AttentionLane: React.FC = () => {
  const { data, isLoading, error, refetch } = useFetchAttentionQuery();

  const items = useMemo(() => {
    // 매크로 국면·시장 위험도는 시간축 카드에서 한 번만 보여준다.
    const list = (data?.items ?? []).filter((item) => item.category !== "macro");
    return [...list].sort(
      (a, b) => SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity]
    );
  }, [data]);

  if (error) {
    return (
      <div className="rounded-xl border border-edge px-4 py-3 flex items-center justify-between gap-3">
        <p className="text-sm text-ink-muted">내 자산 확인점을 불러오지 못했습니다.</p>
        <button onClick={refetch} className="text-meta font-semibold text-ink underline underline-offset-4">
          다시 시도
        </button>
      </div>
    );
  }

  if (isLoading) {
    return (
      <div className="flex items-center gap-2 text-sm text-ink-muted">
        <span
          className="w-4 h-4 rounded-full animate-spin"
          style={{
            border: "2px solid var(--border)",
            borderTopColor: "var(--text-secondary)",
          }}
          aria-hidden
        />
        내 자산 확인점을 불러오는 중...
      </div>
    );
  }

  return (
    <div>
      <h2 className="text-sm font-semibold text-ink-secondary mb-3">
        내 자산에서 볼 것
      </h2>
      {items.length === 0 ? (
        <p className="text-sm text-ink-muted">
          보유·관심 종목에서 새로 확인할 예외가 없습니다.
        </p>
      ) : (
        <div className="flex gap-3 overflow-x-auto pb-2 -mx-1 px-1">
          {items.map((item, i) => (
            <AttentionCard key={`${item.category}-${item.ticker ?? i}`} item={item} />
          ))}
        </div>
      )}
    </div>
  );
};

export default AttentionLane;
