"use client";

import React from "react";
import Link from "next/link";

import {
  SpotlightGroup,
  SpotlightItem,
  useFetchSpotlightQuery,
} from "@/state/api";
import ErrorState from "@/components/ui/ErrorState";
import { fmtSignedPct } from "@/components/info/format";

const MINE_LABEL: Record<string, string> = {
  holding: "보유",
  watchlist: "관심",
};

// 그룹별 대표 지표 한 줄 — 그 그룹에 의미 있는 컬럼만 고른다
const metricLine = (signalType: string, item: SpotlightItem): string => {
  if (signalType === "near_52w_high_hold") {
    return [
      item.hold_days != null ? `${item.hold_days}일째 유지` : "",
      item.dist_pct != null ? `고점 대비 ${fmtSignedPct(item.dist_pct, 1)}` : "",
    ]
      .filter(Boolean)
      .join(" · ");
  }
  if (signalType === "frgn_streak10") {
    return [
      item.streak != null ? `${item.streak}일 연속 순매수` : "",
      item.intensity_20d != null ? `강도 ${fmtSignedPct(item.intensity_20d, 1)}` : "",
    ]
      .filter(Boolean)
      .join(" · ");
  }
  return [
    item.intensity_20d != null ? `강도 ${fmtSignedPct(item.intensity_20d, 1)}` : "",
    item.ret_20d != null ? `20일 ${fmtSignedPct(item.ret_20d, 1)}` : "",
  ]
    .filter(Boolean)
    .join(" · ");
};

const SpotlightCard: React.FC<{ group: SpotlightGroup; item: SpotlightItem }> = ({
  group,
  item,
}) => {
  const body = (
    <>
      <div className="flex items-center gap-2 mb-1">
        <span className="text-sm font-semibold text-ink truncate">{item.name}</span>
        {item.mine && <span className="badge-neutral">{MINE_LABEL[item.mine]}</span>}
        {item.also_in.length > 0 && <span className="badge-neutral">복합</span>}
        <span
          className="ml-auto text-meta num shrink-0"
          style={{
            color: (item.chg_pct ?? 0) >= 0 ? "var(--gains)" : "var(--losses)",
          }}
        >
          {item.chg_pct != null ? fmtSignedPct(item.chg_pct, 1) : ""}
        </span>
      </div>
      <p className="text-meta text-ink-secondary">{metricLine(group.signal_type, item)}</p>
    </>
  );
  const cls =
    "group shrink-0 w-[240px] p-4 rounded-2xl border border-edge bg-surface " +
    "hover:border-edge-strong hover:bg-raised transition-all duration-200";
  return item.link ? (
    <Link href={item.link} className={cls}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
};

const SpotlightGroupBlock: React.FC<{ group: SpotlightGroup }> = ({ group }) => (
  <div>
    <div className="flex flex-wrap items-baseline gap-x-2 mb-2">
      <span className="text-sm font-medium text-ink">{group.title}</span>
      {group.evidence && (
        <span className="text-meta text-ink-muted">{group.evidence}</span>
      )}
    </div>
    <div className="flex gap-3 overflow-x-auto pb-2 -mx-1 px-1">
      {group.items.map((item) => (
        <SpotlightCard
          key={`${group.signal_type}-${item.ticker}`}
          group={group}
          item={item}
        />
      ))}
    </div>
  </div>
);

const HOW_TO_READ =
  "기준선 대비 %p는 신호가 난 종목과 유동성 종목 전체의 20거래일 뒤 초과수익 중앙값 " +
  "차이입니다. 초과수익은 같은 날 유동성 종목 동일가중 평균과 비교했습니다. 거래 비용 " +
  "차감 전이며, 같은 날 겹친 사건이 많아 건수만큼 독립적인 표본이 아닙니다.";

/** "오늘의 신호 종목" — 전시장 신호 스캔 (attention의 내 종목 트리아지와 별개).
 *  그룹 순서는 서버가 기준선 대비 우위 내림차순으로 준다. 과거 성적이 기준선
 *  이하인 그룹(edge false)은 후보에 두지 않고 접힌 관찰 블록으로 내린다. 실측이
 *  없는 그룹(null)은 판정하지 않고 후보에 남긴다. 로딩·빈 데이터면
 *  레인을 렌더하지 않는다 — 선택적 레인이라 스피너를 띄웠다 사라지는 것보다
 *  조용한 등장이 낫다 (스펙 §7의 미렌더 규칙; AttentionLane은 반대로 스피너를 쓴다).
 *  오류는 조용히 사라지지 않고 다시 시도를 둔다 (홈 스펙 2026-12-10 §7). */
const SpotlightLane: React.FC = () => {
  const { data, isLoading, error, refetch } = useFetchSpotlightQuery();
  if (isLoading) return null;
  if (error) {
    return (
      <div>
        <h2 className="text-sm font-semibold text-ink-secondary">오늘의 신호 후보</h2>
        <div className="mt-3 rounded-xl border border-edge bg-surface">
          <ErrorState message="신호 후보를 불러오지 못했습니다" onRetry={refetch} />
        </div>
      </div>
    );
  }
  const groups = (data?.groups ?? []).filter((g) => g.items.length > 0);
  if (groups.length === 0) return null;
  const candidates = groups.filter((g) => g.edge !== false);
  const watchOnly = groups.filter((g) => g.edge === false);

  return (
    <div className="flex flex-col gap-4">
      {candidates.length > 0 && (
        <div>
          <h2 className="text-sm font-semibold text-ink-secondary">
            오늘의 신호 후보
          </h2>
          <p className="mt-1 mb-3 text-meta text-ink-muted">{HOW_TO_READ}</p>
          <div className="flex flex-col gap-4">
            {candidates.map((g) => (
              <SpotlightGroupBlock key={g.signal_type} group={g} />
            ))}
          </div>
        </div>
      )}
      {watchOnly.length > 0 && (
        <details>
          <summary className="cursor-pointer text-meta font-medium text-ink-muted hover:text-ink-secondary">
            관찰만 · 과거 성적이 기준선보다 낮은 신호
          </summary>
          <p className="mt-2 mb-3 text-meta text-ink-muted">
            과거 20거래일 뒤 초과수익 중앙값이 기준선보다 낮아 후보에서 뺐습니다.
            {candidates.length === 0 && ` ${HOW_TO_READ}`}
          </p>
          <div className="flex flex-col gap-4">
            {watchOnly.map((g) => (
              <SpotlightGroupBlock key={g.signal_type} group={g} />
            ))}
          </div>
        </details>
      )}
    </div>
  );
};

export default SpotlightLane;
