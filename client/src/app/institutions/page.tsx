"use client";

import { Inbox, RefreshCw, Search, SearchX, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import EmptyState from "@/components/ui/EmptyState";
import ErrorState from "@/components/ui/ErrorState";
import LoadingState from "@/components/ui/LoadingState";
import {
  InstitutionDocState,
  useFetchInstitutionDocsQuery,
} from "@/state/api";

import AlertsPanel from "./AlertsPanel";
import DocumentRow from "./DocumentRow";
import InstitutionsHeader from "./InstitutionsHeader";

const PAGE_SIZE = 50;
const STATE_OPTIONS: { value: InstitutionDocState; label: string }[] = [
  { value: "all", label: "전체" },
  { value: "unread", label: "안 읽음" },
  { value: "saved", label: "보관" },
];

function parseState(value: string | null): InstitutionDocState {
  return value === "unread" || value === "saved" ? value : "all";
}

/** `page` in the URL counts from 1; anything else opens the first page. */
function parseOffset(value: string | null): number {
  const page = Number(value);
  return Number.isInteger(page) && page > 1 ? (page - 1) * PAGE_SIZE : 0;
}

function pageParam(offset: number): string {
  return offset > 0 ? String(offset / PAGE_SIZE + 1) : "";
}

function replaceUrl(next: Record<string, string>) {
  const url = new URL(window.location.href);
  for (const [key, value] of Object.entries(next)) {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  }
  window.history.replaceState(window.history.state, "", url);
}

export default function InstitutionsPage() {
  const [firm, setFirm] = useState("");
  const [series, setSeries] = useState("");
  const [includeData, setIncludeData] = useState(false);
  const [docState, setDocState] = useState<InstitutionDocState>("all");
  const [searchInput, setSearchInput] = useState("");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [initialized, setInitialized] = useState(false);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const initialQuery = params.get("q")?.trim() ?? "";
    setFirm(params.get("firm") ?? "");
    setSeries(params.get("series") ?? "");
    setIncludeData(params.get("data") === "1");
    setDocState(parseState(params.get("state")));
    setSearchInput(initialQuery);
    setQuery(initialQuery);
    setOffset(parseOffset(params.get("page")));
    setInitialized(true);
  }, []);

  useEffect(() => {
    if (!initialized || searchInput.trim() === query) return;
    const timer = window.setTimeout(() => {
      const nextQuery = searchInput.trim();
      setQuery(nextQuery);
      setOffset(0);
      replaceUrl({ q: nextQuery, page: "" });
    }, 250);
    return () => window.clearTimeout(timer);
  }, [initialized, query, searchInput]);

  const { data, currentData, isLoading, error, refetch, isFetching } = useFetchInstitutionDocsQuery(
    {
      firm: firm || undefined,
      series: series || undefined,
      format: includeData ? "all" : "documents",
      state: docState,
      query: query || undefined,
      offset,
      limit: PAGE_SIZE,
    },
    {
      skip: !initialized,
      pollingInterval: 60_000,
      refetchOnFocus: true,
      refetchOnReconnect: true,
    },
  );

  // A link to a page past the end (the list shrank since) lands on the last page.
  useEffect(() => {
    if (!currentData || currentData.total === 0 || offset < currentData.total) return;
    const last = Math.floor((currentData.total - 1) / PAGE_SIZE) * PAGE_SIZE;
    setOffset(last);
    replaceUrl({ page: pageParam(last) });
  }, [currentData, offset]);

  const goToOffset = (next: number) => {
    setOffset(next);
    replaceUrl({ page: pageParam(next) });
  };

  const seriesOptions = useMemo(
    () => (data?.facets.series ?? []).filter((entry) => !firm || entry.firm === firm),
    [data, firm],
  );

  const selectFirm = (value: string) => {
    setFirm(value);
    setSeries("");
    setOffset(0);
    replaceUrl({ firm: value, series: "", page: "" });
  };
  const selectSeries = (value: string) => {
    setSeries(value);
    setOffset(0);
    replaceUrl({ series: value, page: "" });
  };
  const selectState = (value: InstitutionDocState) => {
    setDocState(value);
    setOffset(0);
    replaceUrl({ state: value === "all" ? "" : value, page: "" });
  };
  const toggleData = () => {
    const next = !includeData;
    setIncludeData(next);
    setOffset(0);
    replaceUrl({ data: next ? "1" : "", page: "" });
  };
  const clearSearch = () => {
    setSearchInput("");
    setQuery("");
    setOffset(0);
    replaceUrl({ q: "", page: "" });
  };

  const total = data?.total ?? 0;
  return (
    <div className="flex flex-col gap-6 pb-20">
      <InstitutionsHeader
        active="library"
        actions={
          <button
            type="button"
            className="btn-secondary inline-flex items-center gap-1.5"
            onClick={() => refetch()}
            disabled={!initialized || isFetching}
          >
            <RefreshCw size={15} className={isFetching ? "animate-spin" : ""} />
            새로고침
          </button>
        }
      />
      <div className="grid gap-5 xl:grid-cols-[15rem_minmax(0,1fr)] xl:items-start">
        <aside className="space-y-4 rounded-2xl border border-edge bg-surface p-4 xl:sticky xl:top-28">
          <div className="segmented-control" role="group" aria-label="읽음 상태">
            {STATE_OPTIONS.map((option) => (
              <button
                key={option.value}
                type="button"
                aria-pressed={docState === option.value}
                onClick={() => selectState(option.value)}
              >
                {option.label}
              </button>
            ))}
          </div>
          <label className="block text-xs font-medium text-ink-muted">
            기관
            <select
              value={firm}
              onChange={(event) => selectFirm(event.target.value)}
              className="input mt-1.5 w-full"
              data-testid="institutions-firm"
            >
              <option value="">모든 기관</option>
              {(data?.facets.firms ?? []).map((entry) => (
                <option key={entry.firm} value={entry.firm}>
                  {entry.firm} ({entry.count})
                </option>
              ))}
            </select>
          </label>
          <label className="block text-xs font-medium text-ink-muted">
            시리즈
            <select
              value={series}
              onChange={(event) => selectSeries(event.target.value)}
              className="input mt-1.5 w-full"
            >
              <option value="">모든 시리즈</option>
              {seriesOptions.map((entry) => (
                <option key={entry.series_id} value={entry.series_id}>
                  {entry.title} ({entry.count})
                </option>
              ))}
            </select>
          </label>
          <div>
            <button
              type="button"
              className="filter-chip"
              aria-pressed={includeData}
              onClick={toggleData}
            >
              데이터 파일 포함
            </button>
            <p className="mt-2 text-xs leading-5 text-ink-muted">
              CSV·JSON 같은 데이터 파일은 매일 새 판이 쌓여 기본 목록에서 뺍니다.
            </p>
          </div>
          <AlertsPanel />
        </aside>
        <section className="min-w-0 space-y-4" aria-labelledby="institutions-results-title">
          <div className="rounded-2xl border border-edge bg-surface p-3">
            <label className="relative block">
              <span className="sr-only">기관 자료 검색</span>
              <Search
                size={18}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-muted"
                aria-hidden
              />
              <input
                type="search"
                value={searchInput}
                onChange={(event) => setSearchInput(event.target.value)}
                className="input w-full border-transparent bg-raised/70 pl-10 pr-10"
                placeholder="제목, 시리즈, 기관 검색 (예: 골드만, Outlook)"
                maxLength={200}
              />
              {searchInput && (
                <button
                  type="button"
                  onClick={clearSearch}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-ink-muted hover:text-ink"
                  aria-label="검색어 지우기"
                >
                  <X size={17} />
                </button>
              )}
            </label>
          </div>
          <div className="flex items-end justify-between gap-3">
            <h2 id="institutions-results-title" className="text-base font-semibold text-ink">
              자료
            </h2>
            <p className="text-xs text-ink-muted">
              결과 <strong className="num font-semibold text-ink">{total}</strong>건
            </p>
          </div>
          {error ? (
            <div className="card">
              <ErrorState
                message="자료 목록을 불러오지 못했습니다. 1분 뒤 자동으로 다시 시도합니다."
                onRetry={refetch}
              />
            </div>
          ) : isLoading || !initialized ? (
            <div className="card">
              <LoadingState label="기관 자료를 불러오는 중..." />
            </div>
          ) : data?.state === "awaiting" ? (
            <div className="card">
              <EmptyState
                icon={<Inbox size={28} />}
                title="아직 정리된 자료가 없습니다."
                hint="수집기가 10분마다 새 호를 확인하고, 이 목록은 그 뒤 몇 분 안에 갱신됩니다."
              />
            </div>
          ) : !data?.items.length ? (
            <div className="card">
              <EmptyState
                icon={<SearchX size={28} />}
                title="조건에 맞는 자료가 없습니다."
                hint="거르기를 줄이거나 '데이터 파일 포함'을 켜 보세요."
              />
            </div>
          ) : (
            <>
              <div className="divide-y divide-edge overflow-hidden rounded-2xl border border-edge bg-surface">
                {data.items.map((item) => (
                  <DocumentRow key={item.doc_id} item={item} />
                ))}
              </div>
              {total > PAGE_SIZE && (
                <nav
                  className="flex items-center justify-between gap-3 text-sm"
                  aria-label="자료 페이지"
                >
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={offset === 0}
                    onClick={() => goToOffset(Math.max(0, offset - PAGE_SIZE))}
                  >
                    이전 50건
                  </button>
                  <span className="num font-mono text-xs text-ink-muted">
                    {offset + 1}–{Math.min(offset + PAGE_SIZE, total)} / {total}
                  </span>
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={offset + PAGE_SIZE >= total}
                    onClick={() => goToOffset(offset + PAGE_SIZE)}
                  >
                    다음 50건
                  </button>
                </nav>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
