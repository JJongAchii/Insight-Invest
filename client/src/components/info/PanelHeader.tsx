import React from "react";
import { TriangleAlert } from "lucide-react";
import ClaimTag, { type ClaimKind } from "./ClaimTag";

export interface PanelChip {
  label: string;
  /** "warn" marks a chip the reader should notice, such as a pending change. */
  tone?: "default" | "warn";
}

export interface PanelHeaderProps {
  /** The conclusion, written as a headline: "외국인, 코스피에서 8거래일째 순매수 국면". */
  title: React.ReactNode;
  /** What the panel covers. */
  subtitle?: React.ReactNode;
  /** Unit, history start, settlement date and similar facts about the numbers below. */
  chips?: PanelChip[];
  /** Controls that change what the panel shows; they sit beside the title, or under it on phones. */
  actions?: React.ReactNode;
  level?: 2 | 3;
  id?: string;
  /** New data is loading: the headline and chips still describe the previous view, so they are dimmed. */
  busy?: boolean;
  /** The headline is itself a claim (a computed sentence): its kind is tagged beside it. */
  claim?: ClaimKind;
}

/** Device ①: a conclusion headline, the panel's scope and meta chips. */
export default function PanelHeader({ title, subtitle, chips, actions, level = 2, id, busy = false, claim }: PanelHeaderProps) {
  const Heading = `h${level}` as "h2" | "h3";
  return (
    <header className="flex min-w-0 flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
      <div className={`min-w-0 space-y-2 transition-opacity ${busy ? "opacity-60" : ""}`} aria-busy={busy || undefined}>
        {claim ? (
          <div className="flex items-start gap-2.5">
            <span className="shrink-0 pt-1 md:pt-1.5"><ClaimTag kind={claim} /></span>
            <Heading id={id} className="min-w-0 break-keep text-xl font-semibold leading-snug tracking-tight text-ink md:text-2xl">
              {title}
            </Heading>
          </div>
        ) : (
          <Heading id={id} className="break-keep text-xl font-semibold leading-snug tracking-tight text-ink md:text-2xl">
            {title}
          </Heading>
        )}
        {subtitle && <p className="break-keep text-sm leading-6 text-ink-secondary">{subtitle}</p>}
        {chips && chips.length > 0 && (
          <ul className="flex flex-wrap gap-1.5" aria-label="기준">
            {chips.map((chip) => (
              <li
                key={chip.label}
                className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] leading-5 ${
                  chip.tone === "warn"
                    ? "border-warning/50 bg-warning/10 text-ink"
                    : "border-edge bg-raised text-ink-secondary"
                }`}
              >
                {chip.tone === "warn" && <TriangleAlert aria-hidden size={12} className="shrink-0 text-warning" />}
                {chip.label}
              </li>
            ))}
          </ul>
        )}
      </div>
      {actions && <div className="flex min-w-0 shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}
