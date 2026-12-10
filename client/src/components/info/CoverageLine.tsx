import React from "react";
import { TriangleAlert } from "lucide-react";

export interface CoverageLineProps {
  covered: number;
  total?: number;
  /** Counted thing, e.g. "종목". */
  unit: string;
  /** Leading words before the count, e.g. "시총 상위". */
  label?: string;
  /** Share of the whole the covered set stands for, as a fraction (0.87 = 87%). */
  share?: number;
  /** What the share is of, e.g. "시장 시총". */
  shareLabel?: string;
  /** Further scope notes, e.g. "스팩·우선주 제외". */
  extra?: string;
  /** Shown in the warning colour with an icon, e.g. a sample too small to trust. */
  warning?: string;
}

/** Device ⑦ in one line: how much of the universe a table or figure covers. */
export default function CoverageLine({ covered, total, unit, label, share, shareLabel = "전체", extra, warning }: CoverageLineProps) {
  return (
    <div className="space-y-1 text-[11px] leading-5 text-ink-muted">
      <p className="break-keep">
        {label && `${label} `}
        <span className="num text-ink-secondary">
          {covered.toLocaleString("ko-KR")}
          {total !== undefined && `/${total.toLocaleString("ko-KR")}`}
        </span>
        {unit}
        {share !== undefined && Number.isFinite(share) && (
          <>
            {" · "}{shareLabel}의 <span className="num text-ink-secondary">{Math.round(share * 100)}%</span>
          </>
        )}
        {extra && ` · ${extra}`}
      </p>
      {warning && (
        <p className="flex items-start gap-1.5 text-ink">
          <TriangleAlert aria-hidden size={12} className="mt-1 shrink-0 text-warning" />
          <span><span className="sr-only">주의 </span>{warning}</span>
        </p>
      )}
    </div>
  );
}
