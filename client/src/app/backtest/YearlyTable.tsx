import React from "react";
import type { YearlyReturns } from "@/state/api";
import { DASH, fmtSignedPct, fmtSignedPp } from "@/components/info/format";

const HEAD = "px-2 py-2 text-right text-meta font-medium text-ink-muted sm:px-4";
const CELL = "num whitespace-nowrap px-2 py-2 text-right sm:px-4";
const tone = (value: number | null) => (!value ? "text-ink-secondary" : value > 0 ? "text-gains" : "text-losses");

/** Every year of the run, the losing ones and the unfinished ones included (spec 2026-12-30 backtest-check §4). */
export default function YearlyTable({ yearly, benchmark }: { yearly: YearlyReturns; benchmark: string }) {
  const compared = yearly.rows.some((row) => row.benchmark !== null);
  const unfinished = yearly.rows.some((row) => row.partial);
  return (
    <div data-testid="yearly-table">
      <table className="w-full max-w-2xl text-table">
        <caption className="sr-only">{compared ? "연도별 수익률과 비교 기준과의 차이" : "연도별 수익률"}</caption>
        <thead>
          <tr className="border-b border-edge">
            <th scope="col" className={HEAD.replace("text-right", "text-left")}>연도</th>
            <th scope="col" className={HEAD}>전략</th>
            {compared && <th scope="col" className={HEAD}>{benchmark}</th>}
            {compared && <th scope="col" className={HEAD}>차이</th>}
          </tr>
        </thead>
        <tbody>
          {yearly.rows.map((row) => (
            <tr key={row.label} className="border-b border-edge" data-year={row.label}>
              <th scope="row" className="num whitespace-nowrap px-2 py-2 text-left font-normal text-ink sm:px-4">
                {row.label}
                {row.partial && <span className="text-meta text-ink-muted"> 일부</span>}
              </th>
              <td className={`${CELL} ${tone(row.strategy)}`}>{fmtSignedPct(row.strategy)}</td>
              {compared && <td className={`${CELL} text-ink-secondary`}>{row.benchmark === null ? DASH : fmtSignedPct(row.benchmark)}</td>}
              {compared && <td className={`${CELL} ${tone(row.gap)}`}>{row.gap === null ? DASH : fmtSignedPp(row.gap)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
      {unfinished && (
        <p className="mt-3 break-keep text-meta leading-5 text-ink-muted">
          &lsquo;일부&rsquo;는 한 해를 다 채우지 못한 해입니다. 횟수에는 넣지 않습니다.
        </p>
      )}
    </div>
  );
}
