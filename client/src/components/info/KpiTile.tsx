import React from "react";

export interface KpiTileProps {
  label: string;
  /** The number, already formatted with its sign or direction word ("−2.7조", "8거래일째 순매수"). */
  value: React.ReactNode;
  /** Colours the value; the value text must carry the meaning on its own. */
  tone?: "gain" | "loss" | "neutral";
  /** Reference points read with the value: history position, typical size, sample size. */
  baselines: React.ReactNode[];
  /** The sample is too small to show a value; the tile says so instead of a number. */
  insufficient?: boolean;
  insufficientLabel?: string;
}

const TONE_COLOR = { gain: "var(--gains)", loss: "var(--losses)", neutral: "var(--text-primary)" } as const;

/** Device ②: a large value with the baselines that make it readable. */
export default function KpiTile({
  label,
  value,
  tone = "neutral",
  baselines,
  insufficient = false,
  insufficientLabel = "표본 부족",
}: KpiTileProps) {
  return (
    <div role="group" aria-label={label} className="flex min-w-0 flex-col rounded-xl border border-edge bg-surface p-3 sm:p-4">
      <p className="break-keep text-xs font-medium text-ink-secondary">{label}</p>
      {insufficient ? (
        <p className="mt-2 text-lg font-semibold leading-7 text-ink-muted sm:text-xl sm:leading-8">{insufficientLabel}</p>
      ) : (
        <p className="num mt-2 break-keep text-xl font-semibold leading-7 sm:text-2xl sm:leading-8" style={{ color: TONE_COLOR[tone] }}>
          {value}
        </p>
      )}
      {baselines.length > 0 && (
        <ul className="mt-2 space-y-1 border-t border-edge pt-2 text-[11px] leading-5 text-ink-secondary">
          {baselines.map((line, index) => (
            <li key={index} className="break-keep">{line}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
