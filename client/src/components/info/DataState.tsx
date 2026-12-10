import React from "react";
import { CircleCheck, CircleX, Clock, TriangleAlert } from "lucide-react";

export type DataStatus = "confirmed" | "provisional" | "delayed" | "failed";

export interface DataCoverage {
  collected: number;
  expected: number;
  /** The window the counts cover, e.g. "최근 1년". */
  period?: string;
  /** Display-ready dates of the sessions without data, e.g. ["10월 13일"]. */
  missing?: string[];
  /** Short name of the gap, e.g. "수급 미수집". Defaults to "미수집". */
  missingLabel?: string;
  /** Why the sessions are missing; shown when the reader opens the gap line. */
  note?: React.ReactNode;
}

export interface DataStateProps {
  status: DataStatus;
  /** Display-ready observation point, e.g. "12월 9일 장 마감". */
  asOf: string;
  source: string;
  /** Display-ready update cadence, e.g. "매일 21시 갱신". */
  cadence?: string;
  coverage?: DataCoverage;
  /**
   * Display-ready span that is still in progress past `asOf`, e.g. "12월 9일까지(이번 주 3거래일)". Shown after
   * `asOf` with its own 잠정 tag, so a confirmed weekly figure and the running week read apart.
   */
  provisional?: string;
}

const STATUS: Record<DataStatus, { label: string; className: string; Icon: typeof CircleCheck }> = {
  confirmed: { label: "확정", className: "border-edge-strong text-ink", Icon: CircleCheck },
  provisional: { label: "잠정", className: "border-warning/50 bg-warning/10 text-ink", Icon: Clock },
  delayed: { label: "지연", className: "border-warning/50 bg-warning/10 text-ink", Icon: TriangleAlert },
  failed: { label: "실패", className: "border-losses/50 bg-losses/10 text-ink", Icon: CircleX },
};
const UNKNOWN = { label: "상태 미확인", className: "border-warning/50 bg-warning/10 text-ink", Icon: TriangleAlert };
const SHOWN_DATES = 6;

/** Device ⑥: whether the numbers are final, what they stand on, and which sessions are missing. */
export default function DataState({ status, asOf, source, cadence, coverage, provisional }: DataStateProps) {
  // A status the screen does not know is never shown as confirmed.
  const state = STATUS[status] ?? UNKNOWN;
  const missing = coverage?.missing ?? [];
  const dates = missing.length > SHOWN_DATES
    ? `${missing.slice(0, SHOWN_DATES).join(", ")} 외 ${missing.length - SHOWN_DATES}일`
    : missing.join(", ");
  const gap = `${coverage?.missingLabel ?? "미수집"} ${missing.length}일 (${dates})`;

  return (
    <section aria-label="데이터 상태" className="rounded-xl border border-edge bg-surface px-4 py-3 text-xs leading-5 text-ink-secondary">
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-px font-medium ${state.className}`}>
          <state.Icon aria-hidden size={12} className="shrink-0" />
          {state.label}
        </span>
        <span className="text-ink">{asOf}</span>
        {provisional && (
          <>
            <span aria-hidden>·</span>
            <span className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-px font-medium ${STATUS.provisional.className}`}>
              <STATUS.provisional.Icon aria-hidden size={12} className="shrink-0" />
              {STATUS.provisional.label}
            </span>
            <span className="text-ink">{provisional}</span>
          </>
        )}
        <span aria-hidden>·</span>
        <span>{source}</span>
        {cadence && (
          <>
            <span aria-hidden>·</span>
            <span>{cadence}</span>
          </>
        )}
      </p>
      {coverage && (
        <div className="mt-1.5 space-y-1">
          <p>
            수집 {coverage.period && `${coverage.period} `}
            <span className="num text-ink">{coverage.expected.toLocaleString("ko-KR")}</span>거래일 중{" "}
            <span className="num text-ink">{coverage.collected.toLocaleString("ko-KR")}</span>거래일
          </p>
          {missing.length > 0 && (coverage.note ? (
            <details className="group">
              <summary className="cursor-pointer text-ink-secondary hover:text-ink">
                {gap}
                <span className="ml-1.5 text-ink-muted underline underline-offset-2 group-open:hidden">사유 보기</span>
              </summary>
              <p className="mt-1.5 max-w-3xl break-keep rounded-lg bg-raised px-3 py-2 leading-5 text-ink-secondary">{coverage.note}</p>
            </details>
          ) : (
            <p>{gap}</p>
          ))}
        </div>
      )}
    </section>
  );
}
