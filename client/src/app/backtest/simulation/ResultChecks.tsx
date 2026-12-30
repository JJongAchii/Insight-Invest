import React from "react";
import { Minus } from "lucide-react";
import type { BacktestChance, BacktestCheck, BacktestRunResult } from "@/state/api";
import StatusIcon from "@/components/info/StatusIcon";
import { benchmarkName, chanceScale } from "@/lib/backtestCheck.mjs";
import { josa } from "@/lib/koText.mjs";

// Spec 2026-12-30 backtest-check. The server computes every number and sentence for this run.

const STATUS = { ok: "문제 없음", caution: "주의", na: "해당 없음" } as const;

function CheckRow({ row }: { row: BacktestCheck }) {
  return (
    <li className="flex gap-2.5 border-t border-edge py-3" data-check={row.key} data-status={row.status}>
      <span className="mt-1 shrink-0">
        {row.status === "na" ? (
          <Minus size={14} aria-hidden className="text-ink-muted" />
        ) : (
          <StatusIcon level={row.status === "ok" ? "good" : "warn"} />
        )}
      </span>
      <div className="min-w-0">
        <p className="text-sm font-medium text-ink">
          {row.label}
          <span className="sr-only"> — {STATUS[row.status]}</span>
        </p>
        <p className="mt-0.5 break-keep text-table leading-6 text-ink-secondary">{row.text}</p>
      </div>
    </li>
  );
}

/** The 95% interval as a bar, the strategy as a dot, a thin line at zero. The sentence says the same in words. */
function Bar({ low, high, point }: { low: number; high: number; point: number }) {
  const scale = chanceScale(low, high, point);
  return (
    <div className="relative mt-3 h-5" aria-hidden data-testid="chance-bar">
      <span className="absolute inset-y-0 w-px bg-edge-strong" style={{ left: `${scale.zero}%` }} data-zero />
      <span
        className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-ink-muted opacity-60"
        style={{ left: `${scale.at(low)}%`, width: `${scale.at(high) - scale.at(low)}%` }}
        data-band
      />
      <span
        className="absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-ink ring-2 ring-[var(--surface)]"
        style={{ left: `${scale.at(point)}%` }}
        data-dot
      />
    </div>
  );
}

function Chance({ id, title, item }: { id: string; title: string; item: BacktestChance | null | undefined }) {
  const point = item?.strategy_pct ?? item?.mean_pct;
  return (
    <div className="border-t border-edge py-3" data-chance={id}>
      <h4 className="text-sm font-medium text-ink">{title}</h4>
      <p className="mt-0.5 break-keep text-table leading-6 text-ink-secondary">{item ? item.text : "계산하지 못했습니다."}</p>
      {item && item.low_pct != null && item.high_pct != null && point != null && (
        <Bar low={item.low_pct} high={item.high_pct} point={point} />
      )}
    </div>
  );
}

/** What this run can and cannot tell. Hidden for results kept in the browser from before the checks existed. */
export default function ResultChecks({ result }: { result: BacktestRunResult }) {
  if (result.checks === undefined) return null;
  const cautions = result.checks?.filter((row) => row.status === "caution").length ?? 0;
  const benchmark = benchmarkName(result.benchmark.name);
  const drawn = [result.random_pick, result.excess].some((item) => item?.low_pct != null);
  return (
    <section className="card" aria-labelledby="backtest-checks" data-testid="backtest-checks">
      <h3 id="backtest-checks" className="text-section font-semibold text-ink">
        이 결과를 믿기 전에
      </h3>
      <div className="mt-4 grid gap-x-10 gap-y-6 lg:grid-cols-2">
        <div>
          <p className="mb-2 text-meta text-ink-muted">
            {result.checks ? `점검 ${result.checks.length}가지 가운데 주의 ${cautions}가지` : "점검"}
          </p>
          {result.checks ? (
            <ul>
              {result.checks.map((row) => (
                <CheckRow key={row.key} row={row} />
              ))}
            </ul>
          ) : (
            <p className="border-t border-edge py-3 text-table text-ink-secondary">점검을 계산하지 못했습니다.</p>
          )}
        </div>
        <div>
          <p className="mb-2 text-meta text-ink-muted">우연과 견주기</p>
          <Chance id="random_pick" title="아무렇게나 골랐다면" item={result.random_pick} />
          <Chance id="excess" title={`${benchmark}${josa(benchmark, "과/와")}의 차이`} item={result.excess} />
          <p className="border-t border-edge pt-3 break-keep text-meta leading-5 text-ink-muted">
            {drawn && "막대는 95% 구간, 점은 이 전략, 세로선은 0입니다. "}
            조건을 바꿔 여러 번 돌린 뒤 가장 좋은 것을 골랐다면 실제 구간은 이보다 넓습니다.
          </p>
        </div>
      </div>
    </section>
  );
}
