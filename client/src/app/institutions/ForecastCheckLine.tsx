import { checkChip, checkNote } from "@/lib/forecastChecks.mjs";
import type { ForecastCheck } from "@/state/api";

/**
 * Where our own data stands against one forecast (institutions spec 2026-12-10 §2.4): a chip in a symbol and words
 * (▲ 범위 위, ▼ 범위 아래, ● 범위 안) in the neutral ink, never an up/down or good/bad colour, then our value with
 * its date and the date of the document the forecast came from. Nothing for an API from before the checks.
 */
export default function ForecastCheckLine({
  check,
  unit,
  variable,
  docDate,
}: {
  check: ForecastCheck | undefined;
  unit: string;
  variable?: string | null;
  docDate?: string | null;
}) {
  const chip = checkChip(check, unit);
  if (!check || !chip) return null;
  const note = checkNote(check, { unit, variable, docDate, relativeTo: check.actual?.date ?? null });
  return (
    <span
      className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs leading-5"
      data-testid="forecast-check"
      data-state={check.state}
    >
      <span
        data-testid="check-chip"
        className="inline-flex items-center gap-1 rounded-md border border-edge-strong px-1.5 py-px font-medium text-ink"
      >
        {chip.lead}
        {chip.symbol && <span aria-hidden>{chip.symbol}</span>}
        {chip.text}
      </span>
      {note && <span className="break-keep text-ink-secondary">{note}</span>}
    </span>
  );
}
