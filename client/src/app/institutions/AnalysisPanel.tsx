"use client";

import {
  useFetchInstitutionAnalysisQuery,
  type InstitutionAnalysis,
  type InstitutionEvidence,
} from "@/state/api";

import { partLabel } from "./format";
import StanceMark from "./StanceMark";

const HORIZON: Record<string, string> = { tactical: "전술", strategic: "전략" };
const BASIS: Record<string, string> = {
  year_end: "연말",
  annual_average: "연평균",
  q4_over_q4: "4분기 대비 전년",
  next_12_months: "향후 12개월",
  unclear: "기준 불명 · 비교 제외",
};
const UNIT_PREFIX: Record<string, string> = { usd: "$", usd_per_bbl: "$", usd_per_oz: "$" };
const UNIT_SUFFIX: Record<string, string> = {
  pct: "%",
  krw: "원",
  jpy: "엔",
  usd_per_bbl: "/배럴",
  usd_per_oz: "/온스",
};
const STATUS_COPY: Partial<Record<InstitutionAnalysis["status"], string>> = {
  pending: "요점·시각은 다음 정리(최대 10분) 뒤에 만듭니다.",
  waiting_text: "요점·시각은 본문을 뽑은 뒤, 다음 정리(최대 10분) 뒤에 만듭니다.",
  waiting_budget: "이번 달 분석 예산을 다 써서 다음 달에 이어서 만듭니다.",
  failed: "요점을 만들다가 실패했습니다. 잠시 뒤 다시 시도합니다. 원문으로 보세요.",
  held: "요점을 여러 번 만들지 못해 멈췄습니다. 원문으로 보세요.",
  not_allowed: "AI 처리 불가 · 원문 보기",
};

function number(value: number): string {
  return value.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

function forecastValue(value: number, high: number | null, unit: string): string {
  const body = high === null ? number(value) : `${number(value)}–${number(high)}`;
  return `${UNIT_PREFIX[unit] ?? ""}${body}${UNIT_SUFFIX[unit] ?? ""}`;
}

/** The cited sentences of the original, as text only, behind a native disclosure. */
function Evidence({ items, unit }: { items: InstitutionEvidence[]; unit: string }) {
  return (
    <details className="mt-1 text-xs text-ink-muted">
      <summary className="w-fit cursor-pointer select-none hover:text-ink">근거</summary>
      <ul className="mt-1.5 space-y-1.5 border-l border-edge pl-3">
        {items.map((item, index) => (
          <li key={index} className="break-words leading-5">
            <span className="num mr-1.5 font-mono text-[11px]">
              {unit} {item.page}
            </span>
            <span className="text-ink-secondary">{item.text}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

function Section({
  title,
  testId,
  children,
}: {
  title: string;
  testId: string;
  children: React.ReactNode;
}) {
  return (
    <section className="space-y-2" data-testid={testId}>
      <h3 className="text-xs font-semibold text-ink-secondary">{title}</h3>
      {children}
    </section>
  );
}

function Views({
  title,
  testId,
  views,
  unit,
}: {
  title: string;
  testId: string;
  views: InstitutionAnalysis["views"];
  unit: string;
}) {
  if (!views.length) return null;
  return (
    <Section title={title} testId={testId}>
      <ul className="space-y-3">
        {views.map((view, index) => (
          <li key={`${view.topic}-${index}`} className="text-sm">
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="font-semibold text-ink">{view.topic_name}</span>
              <span className="inline-flex items-center gap-1.5 text-ink">
                <StanceMark index={view.stance_index} />
                {view.stance}
              </span>
              <span className="rounded-md border border-edge px-1.5 py-0.5 text-[10px] text-ink-muted">
                {HORIZON[view.horizon] ?? view.horizon}
              </span>
              {view.speaker === "author" && (
                <span className="text-[11px] text-ink-muted">저자 의견</span>
              )}
            </p>
            <p className="mt-1 leading-6 text-ink-secondary">{view.reason}</p>
            <Evidence items={view.evidence} unit={unit} />
          </li>
        ))}
      </ul>
    </Section>
  );
}

/**
 * Extracted key points, views and forecasts of a document (ADR-0040). Until the prompt version
 * passes the quality acceptance it says so: every stance and number comes with its evidence.
 */
export default function AnalysisPanel({ docId, format }: { docId: string; format: string }) {
  const { data, isError } = useFetchInstitutionAnalysisQuery(docId);
  const unit = partLabel(format);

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
      <h2 className="text-sm font-semibold text-ink">읽기 도움</h2>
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

  const [first, last] = data.pages;
  const pages = first === last ? `${unit} ${first}` : `${unit} ${first}–${last}`;
  const house = data.views.filter((view) => view.kind === "house");
  const individual = data.views.filter((view) => view.kind !== "house");
  return (
    <section className="card space-y-5" data-testid="analysis-panel">
      <div className="space-y-1">
        {title}
        {!data.verified && (
          <p className="text-xs leading-5 text-ink-muted">
            품질 확인 전입니다. 입장과 숫자는 근거 문장과 원문으로 확인하세요.
          </p>
        )}
        <p data-testid="analysis-scope" className="text-xs text-ink-muted">
          {data.scope === "excerpt" ? `발췌 · ${pages}` : "전문"}
        </p>
      </div>

      {data.summary.length > 0 && (
        <Section title="요점" testId="analysis-summary">
          <ul className="space-y-3">
            {data.summary.map((point, index) => (
              <li key={index} className="text-sm leading-6 text-ink">
                {point.text}
                <Evidence items={point.evidence} unit={unit} />
              </li>
            ))}
          </ul>
        </Section>
      )}

      <Views title="하우스뷰" testId="analysis-house-views" views={house} unit={unit} />
      <Views title="개별 의견" testId="analysis-individual-views" views={individual} unit={unit} />

      {data.mentions.length > 0 && (
        <Section title="다룸" testId="analysis-mentions">
          <p className="flex flex-wrap gap-1.5">
            {data.mentions.map((mention, index) => (
              <span
                key={`${mention.topic}-${index}`}
                className="rounded-md border border-edge px-2 py-0.5 text-xs text-ink-secondary"
              >
                {mention.topic_name}
              </span>
            ))}
          </p>
        </Section>
      )}

      {data.forecasts.length > 0 && (
        <Section title="전망 숫자" testId="analysis-forecasts">
          <ul className="space-y-3">
            {data.forecasts.map((forecast, index) => (
              <li key={`${forecast.variable}-${index}`} className="text-sm">
                <p className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                  <span className="text-ink">
                    {forecast.variable_name} · {forecast.period} ·{" "}
                    <span className={forecast.comparable ? undefined : "text-ink-muted"}>
                      {BASIS[forecast.basis] ?? forecast.basis}
                    </span>
                  </span>
                  <span className="num font-mono font-semibold text-ink">
                    {forecastValue(forecast.value, forecast.value_high, forecast.unit)}
                  </span>
                </p>
                <Evidence items={forecast.evidence} unit={unit} />
              </li>
            ))}
          </ul>
        </Section>
      )}

      {data.korea_mentions.length > 0 && (
        <Section title="한국 언급" testId="analysis-korea">
          <ul className="space-y-1.5">
            {data.korea_mentions.map((mention, index) => (
              <li key={index} className="break-words text-sm leading-6 text-ink-secondary">
                {mention.evidence.map((item) => (
                  <span key={item.page + item.text} className="block">
                    <span className="num mr-1.5 font-mono text-[11px] text-ink-muted">
                      {unit} {item.page}
                    </span>
                    {item.text}
                  </span>
                ))}
              </li>
            ))}
          </ul>
        </Section>
      )}
    </section>
  );
}
