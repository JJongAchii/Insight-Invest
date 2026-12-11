import type { ReactNode } from "react";

interface CaseSectionProps {
  id: string;
  index: string;
  /** Optional words above the title; leave out when they would only repeat it. */
  eyebrow?: string;
  title: string;
  description: string;
  children: ReactNode;
}

/** Numbering reflects the actual review order of a saved strategy case file. */
export default function CaseSection({
  id,
  index,
  eyebrow,
  title,
  description,
  children,
}: CaseSectionProps) {
  return (
    <section id={id} className="scroll-mt-24" aria-labelledby={`${id}-title`}>
      <header className="mb-4 grid gap-2 border-t border-edge pt-6 md:grid-cols-[4rem_minmax(0,1fr)] md:gap-4">
        <span className="num text-meta font-semibold text-ink-muted">{index}</span>
        <div>
          {eyebrow && <p className="text-meta font-medium text-ink-muted">{eyebrow}</p>}
          <div className={`${eyebrow ? "mt-1 " : ""}flex flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between sm:gap-5`}>
            <h2 id={`${id}-title`} className="break-keep text-panel font-semibold tracking-[-0.025em] text-ink">
              {title}
            </h2>
            <p className="max-w-2xl break-keep text-body text-ink-muted">{description}</p>
          </div>
        </div>
      </header>
      <div className="space-y-6 md:pl-20">{children}</div>
    </section>
  );
}
