"use client";

import { ChevronDown, Inbox, RefreshCw, Search, SearchX, X } from "lucide-react";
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

function parseKorea(value: string | null): "" | "true" | "false" {
  return value === "true" || value === "false" ? value : "";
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
  const [topic, setTopic] = useState("");
  const [korea, setKorea] = useState<ReturnType<typeof parseKorea>>("");
  const [includeData, setIncludeData] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [docState, setDocState] = useState<InstitutionDocState>("all");
  const [searchInput, setSearchInput] = useState("");
  const [composing, setComposing] = useState(false);
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [initialized, setInitialized] = useState(false);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const initialQuery = params.get("q")?.trim() ?? "";
    setFirm(params.get("firm") ?? "");
    setSeries(params.get("series") ?? "");
    setTopic(params.get("topic") ?? "");
    setKorea(parseKorea(params.get("korea")));
    setIncludeData(params.get("data") === "1");
    setDocState(parseState(params.get("state")));
    setSearchInput(initialQuery);
    setQuery(initialQuery);
    setOffset(parseOffset(params.get("page")));
    setInitialized(true);
  }, []);

  useEffect(() => {
    if (!initialized || composing || searchInput.trim() === query) return;
    const timer = window.setTimeout(() => {
      const nextQuery = searchInput.trim();
      setQuery(nextQuery);
      setOffset(0);
      replaceUrl({ q: nextQuery, page: "" });
    }, 250);
    return () => window.clearTimeout(timer);
  }, [composing, initialized, query, searchInput]);

  const { data, currentData, isLoading, error, refetch, isFetching } = useFetchInstitutionDocsQuery(
    {
      firm: firm || undefined,
      series: series || undefined,
      topic: topic || undefined,
      korea: korea ? korea === "true" : undefined,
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
  const selectTopic = (value: string) => {
    setTopic(value);
    setOffset(0);
    replaceUrl({ topic: value, page: "" });
  };
  const selectKorea = (value: string) => {
    setKorea(parseKorea(value));
    setOffset(0);
    replaceUrl({ korea: value, page: "" });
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
  const activeFilters = [firm, series, topic, korea, docState !== "all", includeData].filter(Boolean).length;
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
      <div className="grid gap-5 lg:grid-cols-[15rem_minmax(0,1fr)] lg:items-start">
        <div className="min-w-0 rounded-2xl border border-edge bg-surface p-3 lg:col-start-2 lg:row-start-1">
          <div className="relative">
            <label htmlFor="institutions-search" className="sr-only">기관 자료 검색</label>
            <Search
              size={18}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-muted"
              aria-hidden
            />
            <input
              id="institutions-search"
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              onCompositionStart={() => setComposing(true)}
              onCompositionEnd={(event) => {
                setSearchInput(event.currentTarget.value);
                setComposing(false);
              }}
              className="input w-full border-transparent bg-raised/70 pl-10 pr-10"
              placeholder="제목·기관·요점·본문 검색"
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
          </div>
          {query && currentData?.body_search_ready === false && (
            <p className="mt-2 text-meta text-ink-muted" role="status">
              본문 검색을 준비 중입니다. 제목과 기관으로 검색할 수 있습니다.
            </p>
          )}
        </div>
        <aside className="rounded-2xl border border-edge bg-surface p-4 lg:sticky lg:top-28 lg:col-start-1 lg:row-start-1 lg:row-span-2">
          <button
            type="button"
            aria-expanded={filtersOpen}
            aria-controls="institutions-filters"
            onClick={() => setFiltersOpen(!filtersOpen)}
            className="flex w-full items-center justify-between gap-2 rounded text-sm font-medium text-ink lg:hidden"
          >
            <span>필터·알림{activeFilters > 0 && <span className="ml-2 text-meta text-ink-muted">{activeFilters}개 적용</span>}</span>
            <ChevronDown size={16} className={filtersOpen ? "rotate-180" : ""} aria-hidden />
          </button>
          <div
            id="institutions-filters"
            className={filtersOpen ? "mt-4 space-y-4 lg:mt-0" : "hidden space-y-4 lg:block"}
          >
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
            <label className="block text-meta font-medium text-ink-muted">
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
            <label className="block text-meta font-medium text-ink-muted">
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
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-1">
              <label className="block min-w-0 text-meta font-medium text-ink-muted">
                주제
                <select
                  value={topic}
                  onChange={(event) => selectTopic(event.target.value)}
                  className="input mt-1.5 w-full"
                  data-testid="institutions-topic"
                  disabled={data?.facets.topics === undefined}
                >
                  <option value="">모든 주제</option>
                  {(data?.facets.topics ?? []).map((entry) => (
                    <option key={entry.id} value={entry.id}>
                      {entry.name} ({entry.count})
                    </option>
                  ))}
                </select>
              </label>
              <label className="block min-w-0 text-meta font-medium text-ink-muted">
                한국 언급
                <select
                  value={korea}
                  onChange={(event) => selectKorea(event.target.value)}
                  className="input mt-1.5 w-full"
                  data-testid="institutions-korea"
                  disabled={data?.facets.topics === undefined}
                >
                  <option value="">전체</option>
                  <option value="true">언급 있음</option>
                  <option value="false">언급 없음</option>
                </select>
              </label>
            </div>
            <div>
              <button
                type="button"
                className="filter-chip"
                aria-pressed={includeData}
                onClick={toggleData}
              >
                데이터 파일 포함
              </button>
              <p className="mt-2 text-meta leading-5 text-ink-muted">
                CSV·JSON 같은 데이터 파일은 매일 새 판이 쌓여 기본 목록에서 뺍니다.
              </p>
            </div>
            <AlertsPanel />
          </div>
        </aside>
        <section className="min-w-0 space-y-4 lg:col-start-2 lg:row-start-2" aria-labelledby="institutions-results-title">
          <div className="flex items-end justify-between gap-3">
            <h2 id="institutions-results-title" className="text-base font-semibold text-ink">
              자료
            </h2>
            <p className="text-meta text-ink-muted">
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
                hint="검색어를 바꾸거나 필터를 줄여 보세요."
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
                  <span className="num text-meta text-ink-muted">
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
