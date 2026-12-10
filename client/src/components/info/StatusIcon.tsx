import { CircleCheck, CircleX, TriangleAlert } from "lucide-react";

export type StatusLevel = "good" | "warn" | "bad";

const ICON = { good: CircleCheck, warn: TriangleAlert, bad: CircleX } as const;
const COLOR = { good: "text-status-good", warn: "text-status-warn", bad: "text-status-bad" } as const;

export interface StatusIconProps {
  level: StatusLevel;
  size?: number;
  /** Inside a line of text: inline, set on the text's middle, with a small gap after it. */
  inline?: boolean;
  className?: string;
}

/**
 * The status symbol — ✓ good, ! warn, ✕ bad — in its status colour (design layer 1 §3.2). Decorative: the words next to
 * it say the status, so a status never rests on colour alone.
 */
export default function StatusIcon({ level, size = 14, inline = false, className = "" }: StatusIconProps) {
  const Icon = ICON[level];
  const place = inline ? "mr-1 inline-block align-[-0.15em]" : "shrink-0";
  return <Icon size={size} aria-hidden className={`${place} ${COLOR[level]} ${className}`.trim()} />;
}
