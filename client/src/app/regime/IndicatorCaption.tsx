import React from "react";
import type { IndicatorCaptionText } from "@/content/indicatorCaptions";

/** 지표 카드 제목 아래 회색 두 줄 — 역할, 그리고 '방향 → 의미'. label은 카드가 그 지표만의 것이 아닐 때 붙인다. */
export default function IndicatorCaption({ caption, label }: { caption: IndicatorCaptionText; label?: string }) {
  return (
    <div className="space-y-0.5 text-meta leading-5 text-ink-muted" data-testid="indicator-caption">
      <p className="break-keep">
        {label && <span className="font-medium text-ink-secondary">{label} · </span>}
        {caption.role}
      </p>
      <p className="break-keep">{caption.direction}</p>
    </div>
  );
}
