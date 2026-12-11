import { ArrowRight, ChevronDown, Database } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import ErrorState from "@/components/ui/ErrorState";
import LoadingState from "@/components/ui/LoadingState";
import StatusIcon, { type StatusLevel } from "@/components/info/StatusIcon";
import { type LakeStatusDataset, useFetchLakeStatusQuery } from "@/state/api";

const formatTime = (value: string | null) => value
  ? new Date(value).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })
  : "미확인";

const dateFallback = {
  observed: "미확인",
  unavailable: "미확인",
  reference: "해당 없음",
  unconfigured: "기준 미등록",
  unchecked: "확인 중",
};

const radarState: Record<string, { label: string; color: string; level?: StatusLevel }> = {
  ok: { label: "정상", color: "text-status-good", level: "good" },
  partial: { label: "부분 실패", color: "text-status-warn", level: "warn" },
  error: { label: "실패", color: "text-status-bad", level: "bad" },
  unknown: { label: "미확인", color: "text-ink-muted" },
};

const institutionState = {
  failed: "실패",
  overdue: "확인 지연",
  unreadable: "읽기 실패",
  stopped: "중단",
};

function DatasetRow({ item }: { item: LakeStatusDataset }) {
  return (
    <li className="grid gap-3 border-t border-edge px-5 py-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)] md:px-6">
      <div className="min-w-0">
        <p className="text-sm font-semibold text-ink">{item.label}</p>
        {item.dataset !== item.label && (
          <p className="mt-1 break-all font-mono text-meta text-ink-muted">{item.dataset}</p>
        )}
      </div>
      <dl className="grid grid-cols-2 gap-3 text-meta sm:grid-cols-[1fr_1.6fr_0.7fr]">
        <div>
          <dt className="text-ink-muted">{item.date_label ?? "데이터 기준일"}</dt>
          <dd className="num mt-1 text-ink">{item.as_of ?? dateFallback[item.date_state]}</dd>
        </div>
        <div>
          <dt className="text-ink-muted">S3 게시 시각</dt>
          <dd className="num mt-1 text-ink">{formatTime(item.published_at)}</dd>
        </div>
        <div>
          <dt className="text-ink-muted">행 수</dt>
          <dd className="num mt-1 text-ink">{item.row_count?.toLocaleString("ko-KR") ?? "—"}</dd>
        </div>
      </dl>
    </li>
  );
}

function DatasetGroup({ group, items }: { group: string; items: LakeStatusDataset[] }) {
  const [requested, setRequested] = useState(false);
  const { data, error, refetch } = useFetchLakeStatusQuery(group, { skip: !requested, refetchOnMountOrArgChange: 60 });

  return (
    <details className="group border-t border-edge" onToggle={(event) => {
      if (event.currentTarget.open) setRequested(true);
    }}>
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 bg-raised/40 px-5 py-3 text-sm md:px-6 [&::-webkit-details-marker]:hidden">
        <span className="font-semibold text-ink">{group} <span className="ml-1 text-meta font-normal text-ink-muted">{items.length}개</span></span>
        <ChevronDown size={16} aria-hidden className="shrink-0 text-ink-muted group-open:rotate-180" />
      </summary>
      {error && <ErrorState message="기준일을 확인하지 못했습니다" onRetry={refetch} />}
      <ul aria-busy={requested && !data && !error}>
        {(data?.datasets ?? items).map((item) => (
          <DatasetRow key={item.dataset} item={error && item.date_state === "unchecked" ? { ...item, date_state: "unavailable" } : item} />
        ))}
      </ul>
    </details>
  );
}

function RadarStatus() {
  const [requested, setRequested] = useState(false);
  const { data, error, refetch } = useFetchLakeStatusQuery("radar", { skip: !requested, refetchOnMountOrArgChange: 60 });
  const radar = data?.radar;
  const radarAttention = radar?.filter((source) => source.state !== "ok").length ?? 0;

  return (
    <details className="group border-t border-edge" onToggle={(event) => {
      if (event.currentTarget.open) setRequested(true);
    }}>
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 bg-raised/40 px-5 py-3 text-sm md:px-6 [&::-webkit-details-marker]:hidden">
        <span className="grid gap-1">
          <span className="font-semibold text-ink">연구 서재 출처</span>
          <span className="text-meta text-ink-muted">
            {radar?.length ? `${radar.length}개 출처 · 확인 필요 ${radarAttention}개` : "출처별 마지막 성공·시도"}
          </span>
        </span>
        <ChevronDown size={16} aria-hidden className="shrink-0 text-ink-muted group-open:rotate-180" />
      </summary>
      {error || (data && !radar) ? (
        <ErrorState message="연구 서재 출처 상태를 불러오지 못했습니다" onRetry={refetch} />
      ) : !data ? (
        <LoadingState label="출처별 수집 상태를 확인하는 중..." />
      ) : radar?.length ? (
        <ul>
          {radar.map((source) => {
            const state = radarState[source.state];
            return (
              <li key={source.source_id} className="grid gap-2 border-t border-edge px-5 py-3 text-meta md:grid-cols-2 md:px-6">
                <div className="flex flex-wrap items-baseline gap-2">
                  <span className="break-all font-mono text-ink">{source.source_id}</span>
                  <span className={`inline-flex items-center gap-1 ${state.color}`}>
                    {state.level && <StatusIcon level={state.level} size={12} />}
                    {state.label}
                  </span>
                </div>
                <p className="text-ink-muted">마지막 성공 {formatTime(source.last_success_at)} · 마지막 시도 {formatTime(source.last_attempt_at)}</p>
              </li>
            );
          })}
        </ul>
      ) : <p className="border-t border-edge px-5 py-3 text-meta text-ink-muted">게시된 출처가 없습니다.</p>}
    </details>
  );
}

export default function QuantDataStatus() {
  const { data, error, refetch } = useFetchLakeStatusQuery(undefined, { refetchOnMountOrArgChange: 60 });
  const groups = new Map<string, LakeStatusDataset[]>();
  for (const item of data?.datasets ?? []) {
    const rows = groups.get(item.group);
    if (rows) rows.push(item);
    else groups.set(item.group, [item]);
  }
  const institutions = data?.institutions;
  const series = institutions?.series;
  const counts = series ? [
    { label: "정상", count: series.ok },
    { label: "확인 지연", count: series.overdue },
    { label: "실패", count: series.failed },
    { label: "중단", count: series.stopped },
    { label: "첫 확인 대기", count: series.waiting ?? 0 },
    { label: "읽기 실패", count: series.unreadable ?? 0 },
  ] : [];

  return (
    <section className="overflow-hidden rounded-2xl border border-edge bg-surface" aria-labelledby="quant-data-title">
      <header className="flex flex-wrap items-start justify-between gap-3 px-5 py-5 md:px-6">
        <div className="flex items-start gap-3">
          <Database size={18} className="mt-1 text-ink-secondary" aria-hidden />
          <div>
            <h2 id="quant-data-title" className="text-section font-semibold text-ink">퀀트 데이터 수집 현황</h2>
            <p className="mt-1 text-meta leading-5 text-ink-muted">기준일은 데이터별 최근 날짜, 게시 시각은 S3 파일 교체 시각입니다.</p>
          </div>
        </div>
        {data && (
          <p className="text-meta text-ink-muted">테이블 {data.datasets.length}개 · {formatTime(data.checked_at)} 확인 (KST)</p>
        )}
      </header>

      {error ? (
        <ErrorState message="퀀트 데이터 상태를 불러오지 못했습니다" onRetry={refetch} />
      ) : !data ? (
        <LoadingState label="퀀트 데이터 목록을 확인하는 중..." />
      ) : (
        <>
          <div className="border-t border-edge px-5 py-4 md:px-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-ink">기관 리서치 {series ? `· ${series.total}개 시리즈` : ""}</h3>
              <Link href="/institutions" prefetch={false} className="inline-flex items-center gap-1 text-meta text-ink-secondary underline-offset-4 hover:text-ink hover:underline">기관 리서치 보기 <ArrowRight size={12} aria-hidden /></Link>
            </div>
            {series ? (
              <>
                <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-2 text-meta">
                  {counts.map(({ label, count }) => (
                    <div key={label} className="flex items-baseline gap-1">
                      <dt className="text-ink-muted">{label}</dt>
                      <dd className="num text-ink">{count}</dd>
                    </div>
                  ))}
                </dl>
                <p className="mt-2 text-meta leading-5 text-ink-muted">
                  마지막 수집 {formatTime(institutions?.last_collected_at ?? null)} · 상태 확인 {formatTime(institutions?.checked_at ?? null)}
                </p>
                {!!institutions?.attention.length && (
                  <details className="mt-2 text-meta">
                    <summary className="cursor-pointer text-status-warn"><StatusIcon level="warn" size={12} inline />확인할 시리즈 {institutions.attention.length}개</summary>
                    <ul className="mt-2 grid gap-2 sm:grid-cols-2">
                      {institutions.attention.map(({ series_id, state }) => (
                        <li key={`${series_id}:${state}`} className="break-all text-ink-muted">
                          {series_id} · {institutionState[state]}
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </>
            ) : <p className="mt-2 text-meta text-ink-muted">수집 상태 미확인</p>}
          </div>
          <RadarStatus />
          {groups.size === 0 && <p className="border-t border-edge px-5 py-4 text-sm text-ink-muted">게시된 테이블이 없습니다.</p>}
          {[...groups].map(([group, items]) => (
            <DatasetGroup key={group} group={group} items={items} />
          ))}
        </>
      )}
    </section>
  );
}
