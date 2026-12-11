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
  /** Small line above the title naming the source or model: "조건부 기준률 · 코스피". */
  eyebrow?: React.ReactNode;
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
  /** "section" sets the title at section size, for a page that stacks several panels under one page title. */
  size?: "panel" | "section";
  /** The headline is itself a claim (a computed sentence): its kind is tagged beside it. */
  claim?: ClaimKind;
}

/** Device ①: a conclusion headline, the panel's scope and meta chips. */
export default function PanelHeader({
  title,
  eyebrow,
  subtitle,
  chips,
  actions,
  level = 2,
  id,
  busy = false,
  size = "panel",
  claim,
}: PanelHeaderProps) {
  const Heading = `h${level}` as "h2" | "h3";
  // Title steps (design layer 2 §1): a section in a page 17px, a panel 20px.
  const titleSize = size === "section" ? "text-section" : "text-panel";
  return (
    <header className="flex min-w-0 flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
      <div className={`min-w-0 space-y-2 transition-opacity ${busy ? "opacity-60" : ""}`} aria-busy={busy || undefined}>
        {eyebrow && <p className="break-keep text-meta font-medium text-ink-muted">{eyebrow}</p>}
        {claim ? (
          <div className="flex items-start gap-2.5">
            <span className="shrink-0 pt-1"><ClaimTag kind={claim} /></span>
            <Heading id={id} className={`min-w-0 break-keep font-semibold tracking-tight text-ink ${titleSize}`}>
              {title}
            </Heading>
          </div>
        ) : (
          <Heading id={id} className={`break-keep font-semibold tracking-tight text-ink ${titleSize}`}>
            {title}
          </Heading>
        )}
        {subtitle && <p className="break-keep text-body text-ink-secondary">{subtitle}</p>}
        {chips && chips.length > 0 && (
          <ul className="flex flex-wrap gap-1.5" aria-label="기준">
            {chips.map((chip) => (
              <li
                key={chip.label}
                className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-meta leading-5 ${
                  chip.tone === "warn"
                    ? "border-status-warn/50 bg-status-warn/10 text-ink"
                    : "border-edge bg-raised text-ink-secondary"
                }`}
              >
                {chip.tone === "warn" && <TriangleAlert aria-hidden size={12} className="shrink-0 text-status-warn" />}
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
