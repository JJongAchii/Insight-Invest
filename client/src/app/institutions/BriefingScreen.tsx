"use client";

import { ArrowLeft, ChevronRight } from "lucide-react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import type { ReactNode } from "react";

import ClaimTag from "@/components/info/ClaimTag";
import ErrorState from "@/components/ui/ErrorState";
import LoadingState from "@/components/ui/LoadingState";
import { forecastChart, headSentences, verdictLines } from "@/lib/forecastChecks.mjs";
import { changesTitle, overviewSentences } from "@/lib/institutionsNotes.mjs";
import {
  type BriefingFilters,
  type BriefingForecast,
  type BriefingForecasts,
  type BriefingStatus,
  useFetchInstitutionsFirmQuery,
  useFetchInstitutionsFirmsQuery,
  useFetchInstitutionsForecastsQuery,
  useFetchInstitutionsOverviewQuery,
  useFetchInstitutionsTopicQuery,
  useFetchInstitutionsTopicsQuery,
} from "@/state/institutionsBriefing";

import {
  ChangeRows, DocList, EvidenceBlock, ForecastRows, Panel, Quiet, TopicDistribution, TopicRows, ViewRows,
} from "./BriefingPanels";
import ForecastChart from "./ForecastChart";
import { forecastValue, forecastWhen, formatKst, isNotFound } from "./format";
import InstitutionsHeader, { type InstitutionScreen } from "./InstitutionsHeader";
import TopicAlertButton from "./TopicAlertButton";

export type BriefingScreenName = Exclude<InstitutionScreen, "library">;
type Href = (screen: BriefingScreenName, values?: Record<string, string>) => string;

const POLL = { pollingInterval: 60_000, refetchOnFocus: true, refetchOnReconnect: true };
const FORECAST_NAME = (f: BriefingForecast) => f.variable_name;
const FORECAST_VALUE = (f: BriefingForecast) => forecastValue(f.value, f.value_high, f.unit);
const STACKS = "grid min-w-0 items-start gap-5 lg:grid-cols-[minmax(0,1.65fr)_minmax(17rem,1fr)]";
const CHANNEL: Record<string, string> = {
  rss: "RSS", atom: "Atom", landing: "발행 페이지", pdf: "PDF", sitemap: "사이트맵",
  feed: "피드", inbox: "메일함", listing: "발행 목록", manual: "수동 수집",
};

function Load<T extends BriefingStatus>({
  query, children, missing,
}: {
  query: { currentData?: T; error?: unknown; refetch: () => unknown };
  children: (data: T) => ReactNode;
  missing?: ReactNode;
}) {
  const data = query.currentData;
  if (query.error && !data) {
    if (missing && isNotFound(query.error)) return missing;
    return <ErrorState message="기관 리서치 집계를 불러오지 못했습니다." onRetry={() => query.refetch()} />;
  }
  if (!data) return <LoadingState label="기관 리서치 집계를 불러오는 중" />;
  return (
    <>
      {data.state !== "ready" && (
        <p role="status" className="rounded-xl border border-edge bg-surface p-3 text-sm text-ink-secondary">
          {data.state === "awaiting"
            ? "첫 집계를 준비 중입니다. 다음 수집 뒤에 입장과 전망이 표시됩니다."
            : "새 분석을 반영 중입니다. 변경 이력은 집계가 끝나면 표시됩니다."}
        </p>
      )}
      {query.error && (
        <p role="status" className="text-sm text-ink-secondary">
          마지막으로 불러온 집계입니다.{" "}
          <button type="button" className="underline" onClick={() => query.refetch()}>다시 시도</button>
        </p>
      )}
      {children(data)}
    </>
  );
}

/** Conclusion sentences, marked as facts computed from the data (device ⑤). */
function Facts({ lines, testId }: { lines: string[]; testId: string }) {
  return (
    <p data-testid={testId} className="flex items-start gap-2 text-sm leading-6 text-ink">
      <ClaimTag kind="사실" />
      <span className="break-keep">{lines.join(" ")}</span>
    </p>
  );
}

function Back({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link href={href} className="inline-flex w-fit items-center gap-1.5 text-sm text-ink-secondary hover:text-ink">
      <ArrowLeft size={15} aria-hidden /> {children}
    </Link>
  );
}

function Overview({ filters, href }: { filters: BriefingFilters; href: Href }) {
  const query = useFetchInstitutionsOverviewQuery(filters, POLL);
  return (
    <Load query={query}>
      {(data) => {
        // Where the firms agree or split, in numbers only (spec 2026-12-10 §4).
        const summary = overviewSentences(data.topics);
        const viewCount = data.view_change_count ?? data.view_changes.length;
        const forecastCount = data.forecast_change_count ?? data.forecast_changes.length;
        const cut = viewCount > data.view_changes.length || forecastCount > data.forecast_changes.length;
        return (
          <div className={STACKS} data-testid="institutions-overview">
            <Panel
              title="기관별 최신 입장"
              note={`점 하나는 기관 한 곳입니다. 점을 누르면 기관과 날짜를 볼 수 있습니다. 최근 ${filters.horizon === "tactical" ? "90" : "400"}일의 하우스뷰를 집계합니다.`}
            >
              {summary.length > 0 && (
                <div className="border-b border-edge px-4 py-3 sm:px-5">
                  <Facts lines={summary} testId="overview-summary" />
                </div>
              )}
              <TopicRows topics={data.topics} topicHref={(topic) => href("topics", { topic })} />
            </Panel>
            <div className="grid min-w-0 gap-5">
              <Panel
                title={changesTitle(viewCount, forecastCount)}
                note={`최근 7일에 확인한 입장과 전망 개정${cut ? ` · 종류마다 최근 ${Math.max(data.view_changes.length, data.forecast_changes.length)}건까지 보입니다` : ""}`}
              >
                <ChangeRows
                  events={data.view_changes}
                  label={(view) => view.topic_name}
                  value={(view) => view.stance}
                />
                {data.forecast_changes.length > 0 && (
                  <div className="border-t border-edge">
                    <ChangeRows events={data.forecast_changes} label={FORECAST_NAME} value={FORECAST_VALUE} />
                  </div>
                )}
              </Panel>
              <Panel title="새 주요 자료" note="최근 7일에 수집한 대표 자료">
                <DocList docs={data.recent} />
              </Panel>
              <Panel title="한국 언급" note="최근 14일">
                {data.korea.length ? (
                  <ul className="divide-y divide-edge">
                    {data.korea.map((item, index) => (
                      <li key={`${item.doc.doc_id}:${index}`} className="space-y-1 px-4 py-3 sm:px-5">
                        <p className="text-meta text-ink-secondary">{item.doc.firm} · {formatKst(item.doc.date, "monthday")}</p>
                        <p className="text-sm leading-6 text-ink">{item.text}</p>
                        <EvidenceBlock doc={item.doc} evidence={item.evidence} />
                      </li>
                    ))}
                  </ul>
                ) : <Quiet>최근 14일에 확인된 한국 언급이 없습니다.</Quiet>}
              </Panel>
            </div>
          </div>
        );
      }}
    </Load>
  );
}

function Topics({ filters, href, topic }: { filters: BriefingFilters; href: Href; topic: string }) {
  const list = useFetchInstitutionsTopicsQuery(filters, { ...POLL, skip: !!topic });
  const detail = useFetchInstitutionsTopicQuery({ ...filters, topic }, { ...POLL, skip: !topic });
  if (!topic) {
    return (
      <Load query={list}>
        {(data) => (
          <Panel title="주제별 기관 입장" note="주제를 선택하면 기관별 근거와 변화 이력을 볼 수 있습니다.">
            <TopicRows topics={data.topics} topicHref={(id) => href("topics", { topic: id })} showMentions />
          </Panel>
        )}
      </Load>
    );
  }
  return (
    <>
      <Back href={href("topics")}>전체 주제</Back>
      <Load query={detail} missing={<Panel title="주제"><Quiet>이 주제를 찾지 못했습니다.</Quiet></Panel>}>
        {(data) => (
          <div className={STACKS} data-testid="institutions-topic-detail">
            <div className="grid min-w-0 gap-5">
              <Panel
                title={data.topic.name}
                note={`다룬 기관 ${data.topic.firm_count}곳 · 최신 집계 ${data.topic.points.length}곳`}
                action={<TopicAlertButton topic={data.topic.id} />}
              >
                <div className="p-4 sm:px-5"><TopicDistribution topic={data.topic} /></div>
              </Panel>
              <Panel title="기관·부문별 입장">
                {data.views.length ? data.topic.stances.map((stance, index) => {
                  const views = data.views.filter((view) => view.stance_index === index);
                  return views.length ? (
                    <section key={stance} className="border-b border-edge last:border-b-0">
                      <h3 className="bg-raised/60 px-4 py-2 text-meta font-medium text-ink-secondary sm:px-5">{stance}</h3>
                      <ViewRows views={views} />
                    </section>
                  ) : null;
                }) : <Quiet>이 조건에 해당하는 기관 입장이 없습니다.</Quiet>}
              </Panel>
              {data.opinions.length > 0 && <Panel title="개별 의견"><ViewRows views={data.opinions} /></Panel>}
            </div>
            <div className="grid min-w-0 gap-5">
              <Panel title="입장 변화">
                <ChangeRows events={data.changes} label={(view) => view.doc.division || data.topic.name} value={(view) => view.stance} />
              </Panel>
              {data.forecasts.length > 0 && <Panel title="관련 전망"><ForecastRows forecasts={data.forecasts} /></Panel>}
              <Panel title="관련 자료"><DocList docs={data.recent} /></Panel>
            </div>
          </div>
        )}
      </Load>
    </>
  );
}

function Firms({ filters, href, firm }: { filters: BriefingFilters; href: Href; firm: string }) {
  const list = useFetchInstitutionsFirmsQuery(filters, { ...POLL, skip: !!firm });
  const detail = useFetchInstitutionsFirmQuery({ ...filters, firm }, { ...POLL, skip: !firm });
  if (!firm) {
    return (
      <Load query={list}>
        {(data) => (
          <Panel title="기관별 자료와 입장">
            {data.firms.length ? (
              <ul className="divide-y divide-edge">
                {data.firms.map((entry) => (
                  <li key={entry.name}>
                    <Link href={href("firms", { firm: entry.name })} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3.5 hover:bg-raised sm:px-5">
                      <span className="mr-auto text-sm font-semibold text-ink">{entry.name}</span>
                      <span className="text-meta text-ink-secondary">입장 {entry.view_count}건</span>
                      {entry.issue_count > 0 && <span className="text-meta text-ink-secondary">수집 확인 {entry.issue_count}개</span>}
                      <time dateTime={entry.latest} className="num text-meta text-ink-muted">{formatKst(entry.latest, "date")}</time>
                      <ChevronRight size={15} aria-hidden className="text-ink-muted" />
                    </Link>
                  </li>
                ))}
              </ul>
            ) : <Quiet>이 조건에 해당하는 기관 자료가 없습니다.</Quiet>}
          </Panel>
        )}
      </Load>
    );
  }
  return (
    <>
      <Back href={href("firms")}>전체 기관</Back>
      <Load query={detail} missing={<Panel title={firm}><Quiet>이 조건에 해당하는 기관 자료가 없습니다.</Quiet></Panel>}>
        {(data) => (
          <div className={STACKS} data-testid="institutions-firm-detail">
            <div className="grid min-w-0 gap-5">
              <Panel title={data.name} note={data.primary_division ? `집계 기준 부문 · ${data.primary_division}` : undefined}>
                <ViewRows views={data.views} showTopic />
              </Panel>
              {data.forecasts.length > 0 && <Panel title="기관 전망"><ForecastRows forecasts={data.forecasts} /></Panel>}
            </div>
            <div className="grid min-w-0 gap-5">
              <Panel title="입장 변화"><ChangeRows events={data.changes} label={(v) => v.topic_name} value={(v) => v.stance} /></Panel>
              <Panel title="최근 자료"><DocList docs={data.recent} /></Panel>
              <Panel title="수집 시리즈">
                <ul className="divide-y divide-edge">
                  {data.series.map((series) => (
                    <li key={series.id} className="space-y-0.5 px-4 py-3 sm:px-5">
                      <Link
                        href={`/institutions?${new URLSearchParams({ firm, series: series.id, ...(filters.korea ? { korea: "true" } : {}) })}`}
                        className="text-sm font-medium text-ink hover:underline"
                      >
                        {series.title}
                      </Link>
                      <p className="text-meta text-ink-secondary">
                        {[
                          series.division,
                          series.channel && (CHANNEL[series.channel] ?? series.channel),
                          formatKst(series.latest, "date"),
                          series.status,
                        ].filter(Boolean).join(" · ")}
                      </p>
                    </li>
                  ))}
                </ul>
              </Panel>
            </div>
          </div>
        )}
      </Load>
    </>
  );
}

/**
 * The forecast screen's head (spec 2026-12-10 §2.4): the verdicts of ended periods first, then the conclusion
 * sentences, with our own line and the period-end forecasts when the variable is a level we have.
 */
function ForecastHead({ data }: { data: BriefingForecasts }) {
  const { actual, variable } = data;
  // A variable without forecasts reads nothing (the server skips its source), and an older API sends no actual.
  if (!actual || !variable || !(data.groups.length || data.other.length)) return null;
  const name = data.variables.find((option) => option.id === variable)?.name ?? variable;
  const verdicts = verdictLines(data.groups);
  const head = headSentences({ name, variable, groups: data.groups, actual });
  const chart = forecastChart({ actual, groups: data.groups });
  return (
    <>
      {verdicts.length > 0 && (
        <section className="card" aria-label="지난 기간 판정">
          <Facts lines={verdicts} testId="forecast-verdicts" />
        </section>
      )}
      {chart && actual.unit ? (
        <ForecastChart chart={chart} unit={actual.unit} head={head} source={actual.source ?? ""} />
      ) : (
        head.length > 0 && (
          <section className="card">
            <Facts lines={head} testId="forecast-head" />
          </section>
        )
      )}
    </>
  );
}

function Forecasts({
  variable, korea, choose,
}: { variable: string; korea: boolean; choose: (value: string) => void }) {
  const query = useFetchInstitutionsForecastsQuery({ korea, variable: variable || undefined }, POLL);
  return (
    <>
      {query.data && (
          <label className="grid w-full gap-1.5 text-meta font-medium text-ink-secondary sm:max-w-xs">
            전망 변수
            <select className="input w-full" value={variable || query.data.variable || ""} onChange={(event) => choose(event.target.value)}>
              {!variable && !query.data.variable && <option value="">변수 선택</option>}
              {query.data.variables.map((option) => (
                <option key={option.id} value={option.id}>{option.name}{option.available ? "" : " (자료 없음)"}</option>
              ))}
            </select>
          </label>
      )}
      <Load
        query={query}
        missing={<Panel title="전망"><Quiet>이 전망 변수를 찾지 못했습니다. <button type="button" className="underline" onClick={() => choose("")}>전망 목록 열기</button></Quiet></Panel>}
      >
        {(data) => (
          <>
          <ForecastHead data={data} />
          <div className={STACKS} data-testid="institutions-forecasts">
            <div className="grid min-w-0 gap-5">
              {data.groups.length ? data.groups.map((group) => (
                <Panel
                  key={`${group.period}:${group.basis}:${group.unit}`}
                  title={forecastWhen(group.period, group.basis)}
                  note={[
                    `기관 ${group.items.length}곳`,
                    group.median !== null && `단일값 중앙값 ${forecastValue(group.median, null, group.unit)}`,
                    `범위 ${forecastValue(group.min, group.min === group.max ? null : group.max, group.unit)}`,
                  ].filter(Boolean).join(" · ")}
                >
                  <ForecastRows forecasts={group.items} />
                </Panel>
              )) : <Panel title="비교 가능한 전망"><Quiet>같은 기간과 기준으로 비교할 전망이 없습니다.</Quiet></Panel>}
            </div>
            <div className="grid min-w-0 gap-5">
              <Panel title="전망 개정">
                <ChangeRows events={data.changes} label={(f) => forecastWhen(f.period, f.basis)} value={FORECAST_VALUE} />
              </Panel>
              {data.other.length > 0 && (
                <Panel title="개별 전망 자료" note="기준이 불명확하거나 기간·부문이 다른 전망은 여기서 확인할 수 있습니다.">
                  <ForecastRows forecasts={data.other} />
                </Panel>
              )}
            </div>
          </div>
          </>
        )}
      </Load>
    </>
  );
}

export default function BriefingScreen({ screen }: { screen: BriefingScreenName }) {
  const params = useSearchParams();
  const pathname = usePathname();
  const filters: BriefingFilters = {
    horizon: params.get("horizon") === "strategic" ? "strategic" : "tactical",
    korea: params.get("korea") === "true",
  };
  const href: Href = (next, values) => {
    const query = new URLSearchParams(values);
    if (filters.horizon === "strategic" && next !== "forecasts") query.set("horizon", "strategic");
    if (filters.korea) query.set("korea", "true");
    return `/institutions/${next}${query.size ? `?${query}` : ""}`;
  };
  const select = (key: string, value: string) => {
    const query = new URLSearchParams(params.toString());
    if (value) query.set(key, value);
    else query.delete(key);
    window.history.replaceState(null, "", `${pathname}${query.size ? `?${query}` : ""}`);
  };
  return (
    <div className="flex min-w-0 flex-col gap-5 pb-20">
      <InstitutionsHeader active={screen} />
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2" aria-label="기관 리서치 집계 조건">
        {screen !== "forecasts" && (
          <div className="segmented-control w-fit" aria-label="입장 기간">
            <button type="button" aria-pressed={filters.horizon === "tactical"} onClick={() => select("horizon", "")}>전술</button>
            <button type="button" aria-pressed={filters.horizon === "strategic"} onClick={() => select("horizon", "strategic")}>전략</button>
          </div>
        )}
        <label className="inline-flex min-h-10 cursor-pointer items-center gap-2 text-sm text-ink-secondary">
          <input
            type="checkbox"
            className="size-4 accent-primary-500"
            checked={filters.korea}
            onChange={(event) => select("korea", event.target.checked ? "true" : "")}
          />
          한국 언급만
        </label>
      </div>
      {screen === "overview" && <Overview filters={filters} href={href} />}
      {screen === "topics" && <Topics filters={filters} href={href} topic={params.get("topic") ?? ""} />}
      {screen === "firms" && <Firms filters={filters} href={href} firm={params.get("firm") ?? ""} />}
      {screen === "forecasts" && <Forecasts korea={filters.korea} variable={params.get("variable") ?? ""} choose={(value) => select("variable", value)} />}
    </div>
  );
}
