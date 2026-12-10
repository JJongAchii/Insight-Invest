import React from "react";
import Link from "next/link";
import { ArrowUpRight } from "lucide-react";

type Tone = "gain" | "loss" | "neutral";

export interface KpiTileProps {
  label: string;
  /** The number, already formatted with its sign or direction word ("−2.7조", "8거래일째 순매수"). */
  value: React.ReactNode;
  /** Colours the value; the value text must carry the meaning on its own. */
  tone?: Tone;
  /** Reference points read with the value: history position, typical size, sample size. */
  baselines: React.ReactNode[];
  /** The sample is too small to show a value; the tile says so instead of a number. */
  insufficient?: boolean;
  insufficientLabel?: string;
  /** The page the number comes from; the label becomes a link to it. */
  href?: string;
  /** The change next to the value, already signed ("+0.85%", "−25.9원"). */
  change?: React.ReactNode;
  /** Colours the change; its sign must carry the meaning on its own. */
  changeTone?: Tone;
  /** What the change is measured against, e.g. "전일 대비". */
  changeLabel?: string;
  /** A word-sized line of the recent history (Sparkline), beside the value. */
  chart?: React.ReactNode;
  /** Shown muted in place of the value while there is none to show: loading, a failure with its retry, no observation. */
  placeholder?: React.ReactNode;
  /** The one number that concludes its section, set in `.metric-hero`; never for a tile that sits in a row of tiles. */
  hero?: boolean;
}

const TONE_COLOR = { gain: "var(--gains)", loss: "var(--losses)", neutral: "var(--text-primary)" } as const;
const CHANGE_COLOR = { gain: "var(--gains)", loss: "var(--losses)", neutral: "var(--text-secondary)" } as const;

/** Device ②: a large value with the baselines that make it readable. */
export default function KpiTile({
  label,
  value,
  tone = "neutral",
  baselines,
  insufficient = false,
  insufficientLabel = "표본 부족",
  href,
  change,
  changeTone = "neutral",
  changeLabel,
  chart,
  placeholder,
  hero = false,
}: KpiTileProps) {
  let body: React.ReactNode;
  if (placeholder !== undefined && placeholder !== null) {
    body = <div className="mt-2 break-keep text-sm leading-6 text-ink-muted">{placeholder}</div>;
  } else if (insufficient) {
    body = <p className="mt-2 text-lg font-semibold leading-7 text-ink-muted sm:text-xl sm:leading-8">{insufficientLabel}</p>;
  } else {
    const number = (
      <p className={hero ? "metric-hero mt-2 break-keep" : "num mt-2 break-keep text-xl font-semibold leading-7 sm:text-2xl sm:leading-8"} style={{ color: TONE_COLOR[tone] }}>
        {value}
      </p>
    );
    body = change === undefined && !chart ? number : (
      <div className="flex flex-wrap items-end justify-between gap-x-3 gap-y-1">
        <div className="min-w-0">
          {number}
          {change !== undefined && (
            <p className="mt-0.5 flex flex-wrap items-baseline gap-x-1.5 text-xs">
              <span className="num font-medium" style={{ color: CHANGE_COLOR[changeTone] }}>{change}</span>
              {changeLabel && <span className="text-[11px] text-ink-muted">{changeLabel}</span>}
            </p>
          )}
        </div>
        {chart && <div className="mb-0.5 shrink-0">{chart}</div>}
      </div>
    );
  }
  return (
    <div role="group" aria-label={label} className="flex min-w-0 flex-col rounded-xl border border-edge bg-surface p-3 sm:p-4">
      {href ? (
        <Link
          href={href}
          className="flex items-center justify-between gap-2 break-keep text-xs font-medium text-ink-secondary transition-colors hover:text-ink"
        >
          {label}
          <ArrowUpRight aria-hidden size={14} className="shrink-0" />
        </Link>
      ) : (
        <p className="break-keep text-xs font-medium text-ink-secondary">{label}</p>
      )}
      {body}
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
