import { ArrowRight, ChevronDown, ChevronRight } from "lucide-react";
import Link from "next/link";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";

import type {
  BriefingChange, BriefingDoc, BriefingForecast, BriefingTopic, BriefingView, Evidence,
} from "@/state/institutionsBriefing";

import ForecastCheckLine from "./ForecastCheckLine";
import { forecastValue, forecastWhen, formatKst, partLabel } from "./format";

const MARKS = ["●", "◐", "○"];
const DOC_LINK = "break-words text-ink underline-offset-4 hover:underline focus-visible:underline";

export function Panel({
  title,
  note,
  action,
  children,
}: {
  title: string;
  note?: string;
  /** A control beside the title, such as a topic's alert switch. */
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="min-w-0 overflow-hidden rounded-2xl border border-edge bg-surface">
      <header className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2 border-b border-edge px-4 py-3.5 sm:px-5">
        <div className="min-w-0">
          <h2 className="text-base font-semibold tracking-tight text-ink">{title}</h2>
          {note && <p className="mt-1 text-xs leading-5 text-ink-secondary">{note}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}

export function Quiet({ children }: { children: ReactNode }) {
  return <p className="px-4 py-5 text-sm leading-6 text-ink-secondary sm:px-5">{children}</p>;
}

function FirmLine({ doc }: { doc: BriefingDoc }) {
  return (
    <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-xs text-ink-secondary">
      <span>{doc.firm}{doc.division && doc.division !== doc.firm ? ` · ${doc.division}` : ""}</span>
      <time dateTime={doc.date} className="font-data tabular-nums text-ink-muted">{formatKst(doc.date, "date")}</time>
    </div>
  );
}

export function DocLink({ doc }: { doc: BriefingDoc }) {
  return <Link href={`/institutions/docs/${doc.doc_id}`} className={DOC_LINK}>{doc.title}</Link>;
}

export function DocList({ docs }: { docs: BriefingDoc[] }) {
  if (!docs.length) return <Quiet>이 조건에 해당하는 자료가 없습니다.</Quiet>;
  return (
    <ul className="divide-y divide-edge">
      {docs.map((doc) => (
        <li key={doc.doc_id} className="space-y-1 px-4 py-3 sm:px-5">
          <div className="text-sm font-medium"><DocLink doc={doc} /></div>
          <FirmLine doc={doc} />
        </li>
      ))}
    </ul>
  );
}

export function EvidenceBlock({ doc, evidence }: { doc: BriefingDoc; evidence: Evidence[] }) {
  return (
    <details className="group mt-2 rounded-lg border border-edge bg-canvas/40">
      <summary className="flex cursor-pointer list-none items-center gap-1.5 px-3 py-2 text-xs font-medium text-ink-secondary hover:text-ink">
        <ChevronDown size={14} aria-hidden className="group-open:rotate-180" /> 근거와 원문
      </summary>
      <div className="space-y-2.5 border-t border-edge px-3 py-2.5 text-xs leading-5">
        {evidence.map((line, index) => (
          <blockquote key={index} lang="en" className="break-words border-l border-edge-strong pl-2.5 text-ink-secondary">
            <span className="mr-1.5 font-data text-ink-muted">{partLabel(doc.format)} {line.page}</span>
            {line.text}
          </blockquote>
        ))}
        <DocLink doc={doc} />
        <FirmLine doc={doc} />
      </div>
    </details>
  );
}

function PointLabel({ view }: { view: BriefingView }) {
  return (
    <div className="min-w-0 space-y-0.5">
      <p className="break-words text-sm font-semibold text-ink">{view.doc.firm}</p>
      <p className="flex flex-wrap items-baseline gap-x-2 text-xs text-ink-secondary">
        <span>{view.stance}</span>
        <time dateTime={view.doc.date} className="font-data tabular-nums">{formatKst(view.doc.date, "date")}</time>
      </p>
    </div>
  );
}

export function TopicDistribution({ topic }: { topic: BriefingTopic }) {
  const root = useRef<HTMLDivElement>(null);
  const focusSource = useRef(false);
  const detailsId = useId();
  const [previewId, setPreviewId] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const preview = topic.points.find((view) => view.doc.doc_id === previewId);
  const selected = topic.points.find((view) => view.doc.doc_id === selectedId);
  const active = Boolean(preview || selected);

  useEffect(() => {
    if (!active) return;
    const dismiss = () => {
      setPreviewId(null);
      setSelectedId(null);
    };
    const outside = (event: MouseEvent) => {
      if (event.target instanceof Node && !root.current?.contains(event.target)) dismiss();
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      if (root.current?.contains(document.activeElement)) {
        root.current.querySelector<HTMLButtonElement>('button[aria-expanded="true"]')?.focus();
      }
      dismiss();
    };
    document.addEventListener("click", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("click", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [active]);

  return (
    <div
      ref={root}
      className="relative min-w-0"
      aria-label={`${topic.name}의 기관별 입장 분포`}
      onPointerLeave={() => setPreviewId(null)}
    >
      <div className="grid grid-cols-3 gap-2">
        {topic.stances.map((stance, index) => (
          <div key={stance} className="min-w-0 border-l border-edge pl-2.5">
            <div className="flex flex-wrap items-baseline gap-x-1.5 text-xs leading-4 text-ink-secondary">
              <span aria-hidden className="text-ink">{MARKS[index]}</span>
              <span>{stance}</span>
              <span className="font-data font-semibold text-ink">{topic.counts[index]}</span>
            </div>
            {topic.points.length > 0 && (
              <div className="mt-1 flex min-h-6 flex-wrap content-start gap-0.5">
                {topic.points.filter((view) => view.stance_index === index).map((view) => {
                  const id = view.doc.doc_id;
                  const expanded = id === selectedId;
                  return (
                    <button
                      key={view.doc.firm}
                      type="button"
                      aria-label={`${view.doc.firm} · ${view.stance} · ${formatKst(view.doc.date, "date")}`}
                      aria-expanded={expanded}
                      aria-controls={expanded ? detailsId : undefined}
                      className={`inline-grid size-8 shrink-0 place-items-center rounded text-sm leading-none text-ink hover:bg-raised focus-visible:bg-raised sm:size-6 ${
                        expanded ? "bg-raised ring-1 ring-inset ring-primary-400" : ""
                      }`}
                      onPointerEnter={(event) => {
                        if (event.pointerType !== "touch") setPreviewId(id);
                      }}
                      onFocus={(event) => {
                        if (event.currentTarget.matches(":focus-visible")) setPreviewId(id);
                      }}
                      onBlur={() => setPreviewId((current) => current === id ? null : current)}
                      onClick={(event) => {
                        focusSource.current = !expanded && event.detail === 0;
                        setPreviewId(null);
                        setSelectedId(expanded ? null : id);
                      }}
                    >
                      <span aria-hidden>{MARKS[index]}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        ))}
      </div>
      {preview && preview !== selected && (
        <div role="tooltip" className="absolute inset-x-0 bottom-full z-10 rounded-lg border border-edge-strong bg-raised px-3 py-2 shadow-lg">
          <PointLabel view={preview} />
        </div>
      )}
      {selected && (
        <div id={detailsId} className="mt-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-lg border border-edge-strong bg-raised px-3 py-2">
          <PointLabel view={selected} />
          <Link
            ref={(link) => {
              if (link && focusSource.current) {
                focusSource.current = false;
                link.focus();
              }
            }}
            href={`/institutions/docs/${selected.doc.doc_id}`}
            className="inline-flex min-h-8 items-center gap-1 text-xs font-medium text-ink underline-offset-4 hover:underline focus-visible:underline"
          >
            자료 열기 <ArrowRight size={13} aria-hidden />
          </Link>
        </div>
      )}
    </div>
  );
}

export function TopicRows({
  topics, topicHref, showMentions,
}: {
  topics: BriefingTopic[]; topicHref: (id: string) => string; showMentions?: boolean;
}) {
  return (
    <ul className="divide-y divide-edge">
      {topics.map((topic) => (
        <li key={topic.id} className="grid gap-2.5 px-4 py-3.5 sm:grid-cols-[minmax(9rem,1fr)_minmax(0,1.85fr)] sm:items-start sm:gap-4 sm:px-5">
          <div className="min-w-0">
            <Link href={topicHref(topic.id)} className="inline-flex items-baseline gap-1 text-sm font-semibold leading-5 text-ink hover:underline">
              <span>{topic.name}</span><ChevronRight size={14} className="shrink-0 self-center text-ink-muted" aria-hidden />
            </Link>
            <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-ink-secondary">
              <span>{topic.points.length ? `최신 입장 ${topic.points.length}곳` : "최근 입장 없음"}</span>
              {showMentions && <span>다룬 기관 {topic.firm_count}곳</span>}
              {topic.agreement && <span className="font-semibold text-ink">{topic.agreement === "consensus" ? "합의" : "이견 큼"}</span>}
              {topic.changes > 0 && <span className="font-medium text-primary-300">7일 변화 {topic.changes}건</span>}
              {showMentions && topic.last_change_at && (
                <span>최근 변화 {formatKst(topic.last_change_at, "monthday")}</span>
              )}
            </div>
          </div>
          <TopicDistribution topic={topic} />
        </li>
      ))}
    </ul>
  );
}

export function ViewRows({
  views, showTopic,
}: { views: BriefingView[]; showTopic?: boolean }) {
  if (!views.length) return <Quiet>이 조건에 해당하는 입장이 없습니다.</Quiet>;
  return (
    <ul className="divide-y divide-edge">
      {views.map((view) => (
        <li key={`${view.doc.doc_id}:${view.topic}:${view.stance_index}`} className="px-4 py-3.5 sm:px-5">
          <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
            {showTopic && <span className="text-sm font-medium text-ink">{view.topic_name}</span>}
            <span className="text-sm font-semibold text-ink">{MARKS[view.stance_index]} {view.stance}</span>
            {view.stale && <span className="text-xs text-ink-muted">최근 집계 기간 경과</span>}
          </div>
          <FirmLine doc={view.doc} />
          {view.reason && <p className="mt-1 text-sm leading-6 text-ink-secondary">{view.reason}</p>}
          <EvidenceBlock doc={view.doc} evidence={view.evidence} />
        </li>
      ))}
    </ul>
  );
}

export function ForecastRows({ forecasts }: { forecasts: BriefingForecast[] }) {
  if (!forecasts.length) return <Quiet>이 조건에 해당하는 전망이 없습니다.</Quiet>;
  return (
    <ul className="divide-y divide-edge">
      {forecasts.map((forecast, index) => (
        <li key={`${forecast.doc.doc_id}:${forecast.variable}:${forecast.period}:${forecast.basis}:${index}`} className="px-4 py-3 sm:px-5">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
            <span className="text-sm font-medium text-ink">{forecast.doc.firm}</span>
            <span className="font-data text-sm font-semibold tabular-nums text-ink">
              {forecastValue(forecast.value, forecast.value_high, forecast.unit)}
            </span>
          </div>
          <div className="mt-0.5 text-xs text-ink-secondary">
            {[forecast.variable_name, forecastWhen(forecast.period, forecast.basis), forecast.doc.division !== forecast.doc.firm && forecast.doc.division, !forecast.house && "개별 의견"].filter(Boolean).join(" · ")}
          </div>
          <ForecastCheckLine
            check={forecast.check}
            unit={forecast.unit}
            variable={forecast.variable}
            docDate={forecast.doc.date}
          />
          <EvidenceBlock doc={forecast.doc} evidence={forecast.evidence} />
        </li>
      ))}
    </ul>
  );
}

export function ChangeRows<T extends BriefingView | BriefingForecast>({
  events, label, value,
}: {
  events: BriefingChange<T>[]; label: (item: T) => string; value: (item: T) => string;
}) {
  if (!events.length) return <Quiet>이 기간에 확인된 변화가 없습니다.</Quiet>;
  return (
    <ul className="divide-y divide-edge">
      {events.map(({ before, after }, index) => (
        <li key={`${after.doc.doc_id}:${index}`} className="px-4 py-3 sm:px-5">
          <p className="text-xs text-ink-secondary">{after.doc.firm} · {label(after)}</p>
          <div className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-sm font-medium">
            {before ? <><span className="text-ink-secondary">{value(before)}</span><ArrowRight size={13} aria-label="에서" /></> : <span className="text-xs text-ink-muted">새 입장</span>}
            <span className="text-primary-300">{value(after)}</span>
            <time dateTime={after.doc.first_seen_at} className="ml-auto font-data text-xs tabular-nums text-ink-muted">
              {formatKst(after.doc.first_seen_at, "monthday")}
            </time>
          </div>
          <EvidenceBlock doc={after.doc} evidence={after.evidence} />
          {before && (
            <p className="mt-1.5 text-xs text-ink-secondary">
              이전 자료 <DocLink doc={before.doc} />
            </p>
          )}
        </li>
      ))}
    </ul>
  );
}
