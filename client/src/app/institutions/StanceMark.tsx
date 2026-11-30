/**
 * A stance told by shape, not colour (spec §7.6): filled, half-filled and empty circles for a
 * topic's first, middle and last stance name. Decorative; the stance name beside it is the label.
 */
export default function StanceMark({ index }: { index: number }) {
  return (
    <svg
      data-stance={index}
      aria-hidden
      viewBox="0 0 14 14"
      width={14}
      height={14}
      className="shrink-0 text-ink"
    >
      <circle cx={7} cy={7} r={5.5} fill={index === 0 ? "currentColor" : "none"} stroke="currentColor" strokeWidth={1.5} />
      {index === 1 && <path d="M7 1.5 A5.5 5.5 0 0 0 7 12.5 Z" fill="currentColor" />}
    </svg>
  );
}
