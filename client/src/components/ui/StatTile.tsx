import React from "react";
import InfoTip from "./InfoTip";

interface StatTileProps {
  label: React.ReactNode;
  value: React.ReactNode;
  delta?: React.ReactNode;
  deltaType?: "gain" | "loss" | "neutral";
  sub?: React.ReactNode;
  /** INDICATOR_HELP key; renders an InfoTip next to the label. */
  helpKey?: string;
  /** Background for a position tile: one hue deepening with the position, e.g. percentileTint(value) (design layer 1 §3.4). */
  tint?: string;
  className?: string;
}

/** Metric tile: a 12px label, a tabular value, optional coloured delta and a 13px sub line. */
const StatTile: React.FC<StatTileProps> = ({
  label,
  value,
  delta,
  deltaType = "neutral",
  sub,
  helpKey,
  tint,
  className = "",
}) => {
  const deltaClass =
    deltaType === "gain"
      ? "metric-positive"
      : deltaType === "loss"
        ? "metric-negative"
        : "num text-ink-secondary font-medium";

  // When no separate delta is provided, a non-neutral deltaType colors the value itself.
  const valueClass =
    delta === undefined && deltaType === "gain"
      ? "metric-value text-gains"
      : delta === undefined && deltaType === "loss"
        ? "metric-value text-losses"
        : "metric-value";

  return (
    <div
      className={`metric-tile rounded-xl border border-edge bg-raised p-4 ${className}`.trim()}
      style={tint ? { backgroundColor: tint } : undefined}
    >
      <p className="metric-label mb-1 flex items-center gap-1">
        <span className="break-keep">{label}</span>
        {helpKey && <InfoTip helpKey={helpKey} />}
      </p>
      <div className="flex items-baseline gap-2">
        <p className={valueClass}>{value}</p>
        {delta !== undefined && delta !== null && (
          <span className={`text-body ${deltaClass}`}>{delta}</span>
        )}
      </div>
      {sub && <p className="mt-1 break-keep text-table text-ink-muted">{sub}</p>}
    </div>
  );
};

export default StatTile;
