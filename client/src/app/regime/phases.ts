import { RegimePhaseName } from "@/state/api";

/**
 * Fixed phase → color mapping (entity-stable, never reassigned). Phases are categories, so they take chart colours,
 * not the up/down colours (design layer 1 §3.3); the name and the arrows always come with the colour.
 */
export const PHASE_COLORS: Record<RegimePhaseName, string> = {
  Goldilocks: "var(--chart-5)",
  Reflation: "var(--chart-4)",
  Stagflation: "var(--chart-3)",
  Deflation: "var(--chart-2)",
};

/** Canonical display order for legends/tabs. */
export const PHASE_ORDER: RegimePhaseName[] = [
  "Goldilocks",
  "Reflation",
  "Stagflation",
  "Deflation",
];

/** Growth/inflation direction caption per phase. */
export const PHASE_AXES: Record<RegimePhaseName, string> = {
  Goldilocks: "성장 ↑ · 물가 ↓",
  Reflation: "성장 ↑ · 물가 ↑",
  Stagflation: "성장 ↓ · 물가 ↑",
  Deflation: "성장 ↓ · 물가 ↓",
};

/** color-mix tint helper for phase backgrounds. */
export const phaseTint = (phase: RegimePhaseName, pct: number) =>
  `color-mix(in srgb, ${PHASE_COLORS[phase]} ${pct}%, transparent)`;
