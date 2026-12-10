"use client";

import Link from "next/link";

import { pageHref, pageLabel, pageRefs } from "@/lib/institutionsNotes.mjs";
import {
  useFetchInstitutionAnalysisQuery,
  type InstitutionAnalysis,
  type InstitutionEvidence,
} from "@/state/api";

import ForecastCheckLine from "./ForecastCheckLine";
import { coveragePercent, forecastValue, forecastWhen, isWebFormat } from "./format";
import StanceRail from "./StanceRail";

/** The document the reading aid belongs to: where its page notes go and the date its forecasts are from. */
export interface AnalysisSource {
  docId: string;
  format: string;
  url: string | null;
  /** The text can be read in the app (docs/{id}/read); otherwise notes go to the original. */
  reader: boolean;
  /** The document's date, as the briefing dates it (the earlier of first seen and published). */
  date: string;
}

const STATUS_COPY: Partial<Record<InstitutionAnalysis["status"], string>> = {
  pending: "요점·시각은 다음 정리(최대 10분) 뒤에 만듭니다.",
  waiting_text: "요점·시각은 본문을 뽑은 뒤, 다음 정리(최대 10분) 뒤에 만듭니다.",
  waiting_budget: "이번 달 분석 예산을 다 써서 다음 달에 이어서 만듭니다.",
  failed: "요점을 만들다가 실패했습니다. 잠시 뒤 다시 시도합니다. 원문으로 보세요.",
  held: "요점을 여러 번 만들지 못해 멈췄습니다. 원문으로 보세요.",
  not_allowed: "AI 처리 불가 · 원문 보기",
};

type View = InstitutionAnalysis["views"][number];

/**
 * Page notes at the end of a sentence (spec 2026-12-10 §3): up to three small grey links, "p.4" or "부분 4", to the
 * reader at that page, or to the original when the reader cannot open it. The quoted sentences are never shown.
 */
function PageNotes({ evidence, source }: { evidence?: InstitutionEvidence[]; source?: AnalysisSource }) {
  const pages = source ? pageRefs(evidence) : [];
  if (!source || !pages.length) return null;
  return (
    <span data-testid="page-notes" className="ml-1.5 inline-flex flex-wrap gap-x-1.5 align-baseline">
      {pages.map((page) => {
        const label = pageLabel(source.format, page);
        const name = `원문 ${isWebFormat(source.format) ? `부분 ${page}` : `${page}쪽`} 보기`;
        const href = pageHref(page, source);
        const look =
          "num font-mono text-[11px] font-normal leading-none text-ink-muted underline-offset-2 hover:text-ink hover:underline focus-visible:underline";
        if (!href) return <span key={page} className={look}>{label}</span>;
        return source.reader ? (
          <Link key={page} href={href} aria-label={name} className={look}>{label}</Link>
        ) : (
          <a key={page} href={href} target="_blank" rel="noopener noreferrer" aria-label={name} className={look}>
            {label}
          </a>
        );
      })}
    </span>
  );
}

function Dot() {
  return <span aria-hidden className="mt-[0.7rem] h-1.5 w-1.5 shrink-0 rounded-full bg-ink-muted" />;
}

function Tag({ children }: { children: React.ReactNode }) {
  return (
    <span className="rounded-md bg-ink/5 px-1.5 py-0.5 text-[11px] font-normal text-ink-secondary">
      {children}
    </span>
  );
}

function Section({
  title,
  count,
  testId,
  children,
}: {
  title: string;
  count?: number;
  testId: string;
  children: React.ReactNode;
}) {
  return (
    <section className="space-y-2" data-testid={testId}>
      <h3 className="flex items-baseline gap-1.5 text-sm font-semibold text-ink">
        {title}
        {count !== undefined && (
          <span className="num font-mono text-xs font-normal text-ink-muted">{count}</span>
        )}
      </h3>
      {children}
    </section>
  );
}

/** One row per view: the topic, where its stance sits among the three, and why. */
function Views({
  title,
  testId,
  views,
  source,
}: {
  title: string;
  testId: string;
  views: View[];
  source?: AnalysisSource;
}) {
  if (!views.length) return null;
  return (
    <Section title={title} count={views.length} testId={testId}>
      <ul className="divide-y divide-edge">
        {views.map((view, index) => (
          <li
            key={`${view.topic}-${index}`}
            className="grid gap-x-5 gap-y-2 py-3 first:pt-1 sm:grid-cols-[minmax(7rem,9.5rem)_15rem_minmax(0,1fr)] sm:items-center"
          >
            <p className="flex flex-wrap items-center gap-1.5 text-sm font-semibold text-ink">
              {view.topic_name}
              {view.horizon === "strategic" && <Tag>장기</Tag>}
              {view.speaker === "author" && <Tag>저자 의견</Tag>}
            </p>
            {/* An API from before the stance rail sends no stances: the name alone still reads. */}
            {view.stances?.length === 3 ? (
              <StanceRail stances={view.stances} index={view.stance_index} />
            ) : (
              <p className="text-sm font-semibold text-ink">{view.stance}</p>
            )}
            {/* Beside the rail only on wide screens; below it, full width, under the sidebar. */}
            <p className="text-sm leading-6 text-ink-secondary sm:col-span-3 xl:col-span-1">
              {view.reason}
              <PageNotes evidence={view.evidence} source={source} />
            </p>
          </li>
        ))}
      </ul>
    </Section>
  );
}

/**
 * What a document says, read at a glance (ADR-0040): its conclusion first, then where it stands
 * on each topic and the numbers it forecasts. Quoted evidence is not shown; until the prompt
 * version passes the quality acceptance the card says so.
 */
export default function AnalysisPanel({ docId, source }: { docId: string; source?: AnalysisSource }) {
  const { data, isError } = useFetchInstitutionAnalysisQuery(docId);

  if (isError) {
    return (
      <section className="card text-sm text-ink-muted" data-testid="analysis-panel">
        읽기 도움을 불러오지 못했습니다. 잠시 뒤 다시 열어 주세요.
      </section>
    );
  }
  if (!data || data.status === "not_applicable" || data.status === "no_text") return null;

  const title = (
    <header className="flex flex-wrap items-center gap-2">
      <h2 className="text-base font-semibold text-ink">읽기 도움</h2>
      {data.status === "ok" && !data.verified && (
        <span
          data-testid="analysis-unverified"
          className="rounded-md border border-edge px-1.5 py-0.5 text-[11px] text-ink-secondary"
        >
          검증 중
        </span>
      )}
    </header>
  );

  if (data.status !== "ok") {
    return (
      <section className="card space-y-2" data-testid="analysis-panel">
        {title}
        <p className="text-sm leading-6 text-ink-secondary">
          {STATUS_COPY[data.status] ?? STATUS_COPY.pending}
        </p>
      </section>
    );
  }

  // An excerpt is the head plus cue sentences from anywhere, so its page span says little.
  const percent = coveragePercent(data.analyzed_chars, data.source_chars);
  const [lead, ...points] = data.summary;
  const house = data.views.filter((view) => view.kind === "house");
  const individual = data.views.filter((view) => view.kind !== "house");
  const korea = data.korea_mentions.filter((mention) => mention.text?.trim());
  // A topic with a stance already has its row; the chips list the rest, once each.
  const viewed = new Set(data.views.map((view) => view.topic));
  const mentions = [
    ...new Map(
      data.mentions
        .filter((mention) => !viewed.has(mention.topic))
        .map((mention) => [mention.topic, mention]),
    ).values(),
  ];

  return (
    <section className="card space-y-7" data-testid="analysis-panel">
      <div className="space-y-2">
        {title}
        {!data.verified && (
          <p className="text-xs leading-5 text-ink-muted">
            품질 확인 전이라 입장·숫자가 틀릴 수 있습니다. 중요한 내용은 원문으로 확인하세요.
          </p>
        )}
        {data.scope === "excerpt" ? (
          <p className="flex items-center gap-2.5 text-xs text-ink-secondary">
            <span
              aria-hidden
              className="relative h-1.5 w-24 shrink-0 overflow-hidden rounded-full bg-ink/10"
            >
              <span
                data-testid="analysis-coverage-bar"
                className="absolute inset-y-0 left-0 rounded-full bg-ink-secondary"
                style={{ width: `${percent}%` }}
              />
            </span>
            <span data-testid="analysis-scope">원문의 {percent}%를 골라 읽고 정리</span>
          </p>
        ) : (
          <p data-testid="analysis-scope" className="text-xs text-ink-secondary">
            원문 전체를 읽고 정리
          </p>
        )}
      </div>

      {lead && (
        <div className="max-w-3xl space-y-3" data-testid="analysis-summary">
          <p className="text-base font-semibold leading-7 text-ink md:text-lg md:leading-8">
            <span data-testid="analysis-lead">{lead.text}</span>
            <PageNotes evidence={lead.evidence} source={source} />
          </p>
          {points.length > 0 && (
            <ul className="space-y-2">
              {points.map((point, index) => (
                <li key={index} className="flex gap-2.5 text-[15px] leading-7 text-ink">
                  <Dot />
                  <span>
                    {point.text}
                    <PageNotes evidence={point.evidence} source={source} />
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <Views title="하우스뷰" testId="analysis-house-views" views={house} source={source} />
      <Views title="개별 의견" testId="analysis-individual-views" views={individual} source={source} />

      {data.forecasts.length > 0 && (
        <Section title="전망 숫자" testId="analysis-forecasts">
          <ul className="max-w-lg divide-y divide-edge">
            {data.forecasts.map((forecast, index) => (
              <li
                key={`${forecast.variable}-${index}`}
                className="flex items-start justify-between gap-4 py-2.5 first:pt-1"
              >
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-ink">
                    {forecast.variable_name}
                  </span>
                  <span
                    className={`block text-xs ${
                      forecast.comparable ? "text-ink-secondary" : "text-ink-muted"
                    }`}
                  >
                    {forecastWhen(forecast.period, forecast.basis)}
                    <PageNotes evidence={forecast.evidence} source={source} />
                  </span>
                  <ForecastCheckLine
                    check={forecast.check}
                    unit={forecast.unit}
                    variable={forecast.variable}
                    docDate={source?.date}
                  />
                </span>
                <span className="num shrink-0 font-mono text-base font-semibold text-ink">
                  {forecastValue(forecast.value, forecast.value_high, forecast.unit)}
                </span>
              </li>
            ))}
          </ul>
          {data.forecasts.some((forecast) => forecast.check?.state === "no_data") && (
            <p className="mt-2 max-w-lg break-keep text-xs leading-5 text-ink-muted" data-testid="forecast-unchecked-note">
              판정 표시가 없는 숫자는 우리 자료에 없는 변수라 지금 값과 비교하지 않았습니다.
            </p>
          )}
        </Section>
      )}

      {korea.length > 0 && (
        <Section title="한국 언급" testId="analysis-korea">
          <ul className="max-w-3xl space-y-1.5">
            {korea.map((mention, index) => (
              <li key={index} className="flex gap-2.5 text-sm leading-6 text-ink">
                <span aria-hidden className="mt-[0.6rem] h-1.5 w-1.5 shrink-0 rounded-full bg-ink-muted" />
                <span>
                  {mention.text}
                  <PageNotes evidence={mention.evidence} source={source} />
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {mentions.length > 0 && (
        <p
          data-testid="analysis-mentions"
          className="flex flex-wrap items-center gap-1.5 text-xs text-ink-muted"
        >
          <span className="mr-1">다룬 주제</span>
          {mentions.map((mention) => (
            <span
              key={mention.topic}
              className="rounded-full border border-edge px-2.5 py-0.5 text-xs text-ink-secondary"
            >
              {mention.topic_name}
            </span>
          ))}
        </p>
      )}
    </section>
  );
}
