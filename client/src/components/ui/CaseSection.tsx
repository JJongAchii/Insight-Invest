import type { ReactNode } from "react";

interface CaseSectionProps {
  id: string;
  index: string;
  eyebrow: string;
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
        <span className="font-mono text-xs font-semibold text-primary-300">{index}</span>
        <div>
          <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-ink-muted">
            {eyebrow}
          </p>
          <div className="mt-1 flex flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between sm:gap-5">
            <h2 id={`${id}-title`} className="text-xl font-semibold tracking-[-0.025em] text-ink">
              {title}
            </h2>
            <p className="max-w-2xl text-sm leading-6 text-ink-muted">{description}</p>
          </div>
        </div>
      </header>
      <div className="space-y-6 md:pl-20">{children}</div>
    </section>
  );
}
