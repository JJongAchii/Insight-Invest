import React from "react";
import { DASH } from "./format";

export interface SparklineProps {
  values: number[];
  /** Accessible name: what the line shows, in words. */
  label: string;
  width?: number;
  height?: number;
  /** A hairline at this value (0 for flows), kept inside the drawn range. Null draws none. */
  baseline?: number | null;
  /** Line colour. Defaults to the sign of the last value against the baseline. */
  tone?: "gain" | "loss" | "neutral";
}

const STROKE = { gain: "var(--gains)", loss: "var(--losses)", neutral: "var(--text-secondary)" } as const;
const PAD = 2.5;

/** A word-sized line with no axes: shape only, the numbers live in the neighbouring cells. */
export default function Sparkline({ values, label, width = 96, height = 28, baseline = 0, tone }: SparklineProps) {
  const points = values.filter((value) => Number.isFinite(value));
  if (points.length < 2) {
    return (
      <span className="text-ink-muted">
        <span aria-hidden>{DASH}</span>
        <span className="sr-only">{label}</span>
      </span>
    );
  }
  const domain = baseline === null ? points : [...points, baseline];
  const min = Math.min(...domain);
  const max = Math.max(...domain);
  const span = max - min || 1;
  const x = (index: number) => PAD + (index / (points.length - 1)) * (width - PAD * 2);
  const y = (value: number) => PAD + (1 - (value - min) / span) * (height - PAD * 2);
  const path = points.map((value, index) => `${index ? "L" : "M"}${x(index).toFixed(1)} ${y(value).toFixed(1)}`).join("");
  const last = points[points.length - 1];
  const reference = baseline ?? points[0];
  const color = STROKE[tone ?? (last > reference ? "gain" : last < reference ? "loss" : "neutral")];

  return (
    <svg role="img" aria-label={label} width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="block shrink-0 overflow-visible">
      {baseline !== null && (
        <line x1={0} x2={width} y1={y(baseline)} y2={y(baseline)} stroke="var(--border-strong)" strokeWidth={1} />
      )}
      <path d={path} fill="none" stroke={color} strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round" />
      <circle cx={x(points.length - 1)} cy={y(last)} r={2.25} fill={color} />
    </svg>
  );
}
