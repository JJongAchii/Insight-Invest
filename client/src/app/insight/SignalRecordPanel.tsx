"use client";

import React, { useMemo } from "react";
import {
  FlowRecordRow,
  FlowSignalRecord,
  InsightInvestor,
  InsightSignalType,
  useFetchFlowSignalRecordQuery,
} from "@/state/api";
import { DASH, MethodNote, fmtAxis, fmtMonthDay, fmtNumber, fmtSignedPp } from "@/components/info";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import { intervalScale, outcomeLabel, pickRecord } from "@/lib/flowSignalRecord.mjs";
import { signClass } from "./format";

// Spec 2026-12-30 flow-signal-record. Every number and sentence comes from the report JSON
// (GET /insight/signals/record); this file only picks the shown signal and lays it out.

type Scale = ReturnType<typeof intervalScale>;

const HEAD = "px-1.5 py-2 align-bottom text-meta font-medium leading-5 text-ink-muted sm:px-3";
const CELL = "px-1.5 py-2 text-table leading-5 sm:px-3";
const WIDE = "max-lg:hidden";

/** The 95% interval as a bar, the mean as a dot, on the axis all six rows share. */
function Interval({ row, scale, cost }: { row: FlowRecordRow; scale: Scale; cost: number | null }) {
  const strong = row.outcome === "more" || row.outcome === "less";
  const tone = strong ? "bg-ink" : "bg-ink-muted";
  return (
    <div className="relative h-5 min-w-[5rem]" aria-hidden data-testid="signal-record-interval">
      <span className="absolute inset-y-0 w-px bg-ink-muted" style={{ left: `${scale.at(0)}%` }} />
      {cost !== null && (
        <span className="absolute inset-y-0 border-l border-dashed border-ink-secondary" style={{ left: `${scale.at(cost)}%` }} data-cost />
      )}
      {row.low !== null && row.high !== null && row.mean !== null && (
        <>
          <span
            data-bar
            className={`absolute top-1/2 h-1 -translate-y-1/2 rounded-full ${tone} ${strong ? "opacity-60" : "opacity-50"}`}
            style={{ left: `${scale.at(row.low)}%`, width: `${scale.at(row.high) - scale.at(row.low)}%` }}
          />
          <span
            data-dot
            className={`absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-[var(--surface-raised)] ${tone}`}
            style={{ left: `${scale.at(row.mean)}%` }}
          />
        </>
      )}
    </div>
  );
}

function Axis({ scale }: { scale: Scale }) {
  const last = scale.ticks.length - 1;
  return (
    <div className="relative h-5 min-w-[5rem]" aria-hidden>
      {scale.ticks.map((tick, i) => (
        <span
          key={tick}
          className={`num absolute bottom-0 whitespace-nowrap text-meta text-ink-muted ${i === 0 ? "" : i === last ? "-translate-x-full" : "-translate-x-1/2"} ${i === 0 || i === last || tick === 0 ? "" : WIDE}`}
          style={{ left: `${scale.at(tick)}%` }}
        >
          {tick === 0 && i !== 0 && i !== last && Math.min(scale.at(0), 100 - scale.at(0)) < 25 ? "" : fmtAxis(tick, 1)}
        </span>
      ))}
    </div>
  );
}

function SideRows({ rows, side, sentence, scale, report }: {
  rows: FlowRecordRow[];
  side: "buy" | "sell";
  sentence: string;
  scale: Scale;
  report: FlowSignalRecord;
}) {
  const cost = side === "buy" ? report.cost.round_trip : null;
  const judged = (row: FlowRecordRow) => row.outcome === "more" || row.outcome === "less";
  const columns = 6 + Object.keys(report.labels.periods).length + 1;
  return (
    <tbody data-side={side}>
      <tr className="border-t border-edge">
        <th scope="rowgroup" colSpan={columns} className="break-keep px-1.5 pb-1 pt-3 text-left text-table font-medium leading-6 text-ink sm:px-3">
          {sentence}
        </th>
      </tr>
      {rows.map((row) => (
        <tr key={row.horizon} data-horizon={row.horizon}>
          <th scope="row" className={`${CELL} num whitespace-nowrap text-left font-normal text-ink-secondary`}>
            {row.horizon}일 뒤
          </th>
          <td className={`${CELL} break-keep sm:whitespace-nowrap ${row.outcome === "less" ? "min-[360px]:whitespace-nowrap" : ""} ${judged(row) ? "font-medium text-ink" : "text-ink-muted"}`}>
            {outcomeLabel(side, row.outcome)}
          </td>
          <td className={`${CELL} whitespace-nowrap text-right`}>
            <span className={judged(row) ? signClass(row.mean) : "num text-ink-secondary"}>{fmtSignedPp(row.mean, 2)}</span>
          </td>
          <td className={`${CELL} w-full`}>
            <Interval row={row} scale={scale} cost={cost} />
            {row.low !== null && <span className="sr-only">95% 구간 {fmtSignedPp(row.low, 2)}에서 {fmtSignedPp(row.high, 2)}</span>}
          </td>
          <td className={`${CELL} ${WIDE} num whitespace-nowrap text-right text-ink-secondary`}>{row.net === null ? DASH : fmtSignedPp(row.net, 2)}</td>
          {row.periods.map((period) => (
            <td key={period.id} className={`${CELL} ${WIDE} num whitespace-nowrap text-right text-ink-secondary`}>
              {fmtSignedPp(period.mean, 2)}
            </td>
          ))}
          <td className={`${CELL} ${WIDE} num whitespace-nowrap text-right text-ink-secondary`}>{fmtSignedPp(row.median_vs_all, 2)}</td>
          <td className={`${CELL} ${WIDE} num whitespace-nowrap text-right text-ink-secondary`}>{fmtNumber(row.closed)}</td>
        </tr>
      ))}
    </tbody>
  );
}

function RecordView({ report, type, investor }: { report: FlowSignalRecord; type: InsightSignalType; investor: InsightInvestor }) {
  const picked = useMemo(() => pickRecord(report, type, investor), [report, type, investor]);
  const scale = useMemo(
    () => (picked ? intervalScale([...picked.buy, ...picked.sell], report.cost.round_trip) : null),
    [picked, report.cost.round_trip]
  );
  if (!picked || !scale) return null;
  const { labels } = report;
  const caption = `${labels.investors[investor]} ${labels.signals[picked.signal as keyof typeof labels.signals]} 신호가 나온 뒤 평균과의 차이`;
  return (
    <>
      <p className="break-keep text-meta leading-5 text-ink-secondary">
        {labels.investors[investor]}이 {labels.conditions[picked.signal as keyof typeof labels.conditions]}이 그 뒤 같은 날 전체 종목의 평균보다 더 올랐는지
        봅니다. {report.start.slice(0, 4)}년부터 {fmtMonthDay(report.as_of, { relativeTo: report.start })}까지의 기록입니다.
      </p>
      <table className="w-full" data-testid="signal-record-table">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            <th scope="col" className={`${HEAD} text-left`}>기간</th>
            <th scope="col" className={`${HEAD} text-left`}>결과</th>
            <th scope="col" className={`${HEAD} whitespace-nowrap text-right`}>평균과 차이</th>
            <th scope="col" className={`${HEAD} text-left`}>
              <span className="sr-only">95% 구간</span>
              <Axis scale={scale} />
            </th>
            <th scope="col" className={`${HEAD} ${WIDE} whitespace-nowrap text-right`}>비용 뺀 차이</th>
            {Object.entries(labels.periods).map(([id, label]) => (
              <th key={id} scope="col" className={`${HEAD} ${WIDE} num whitespace-nowrap text-right`}>{label}</th>
            ))}
            <th scope="col" className={`${HEAD} ${WIDE} whitespace-nowrap text-right`}>중앙값 차이</th>
            <th scope="col" className={`${HEAD} ${WIDE} whitespace-nowrap text-right`}>신호 수</th>
          </tr>
        </thead>
        <SideRows rows={picked.buy} side="buy" sentence={picked.text.buy} scale={scale} report={report} />
        <SideRows rows={picked.sell} side="sell" sentence={picked.text.sell} scale={scale} report={report} />
      </table>
      {picked.text.note && <p className="break-keep text-meta leading-5 text-ink-secondary" data-testid="signal-record-note">{picked.text.note}</p>}
      <p className="break-keep text-meta leading-5 text-ink-muted">
        점은 평균(%p), 막대는 95% 구간, 세로 실선은 0, 산 종목의 점선은 왕복 비용 {report.cost.round_trip}%입니다.
      </p>
      <MethodNote title="방법과 비용">
        <ul className="list-disc space-y-2 pl-4 text-meta marker:text-ink-muted">
          {report.method.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      </MethodNote>
    </>
  );
}

/** What followed the shown flow signal in the past, on the bought and the sold side (spec 2026-12-30 flow-signal-record). */
const SignalRecordPanel: React.FC<{ type: InsightSignalType; investor: InsightInvestor }> = ({ type, investor }) => {
  const { data, error, refetch } = useFetchFlowSignalRecordQuery();
  return (
    <section aria-label="이 신호의 과거 성적" className="flex min-w-0 flex-col gap-3 rounded-xl border border-edge bg-raised p-3 sm:p-4" data-testid="signal-record">
      <h3 className="text-body font-semibold text-ink">이 신호 뒤에 주가가 어땠나</h3>
      {!data && error ? (
        <ErrorState message="과거 성적을 불러오지 못했습니다" onRetry={refetch} />
      ) : !data ? (
        <LoadingState label="과거 성적을 불러오는 중…" />
      ) : data.as_of === null ? (
        <p className="break-keep text-meta leading-5 text-ink-secondary" role="status">
          과거 성적이 아직 만들어지지 않았습니다. 정기 회차(21시) 뒤 다시 확인해 주세요.
        </p>
      ) : (
        <>
          <p className="break-keep text-table leading-6 text-ink-secondary" data-testid="signal-record-headline">
            <span className="font-medium text-ink">신호 네 가지 × 투자자 둘 × 기간 셋을 모두 보면,</span> {data.headline}
          </p>
          <RecordView report={data} type={type} investor={investor} />
        </>
      )}
    </section>
  );
};

export default SignalRecordPanel;
