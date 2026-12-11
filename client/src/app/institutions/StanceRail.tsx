/**
 * A topic's three stances in order with the stated one filled: where a stance sits among its
 * alternatives, told by position, fill and name rather than colour (spec §7.6).
 */
export default function StanceRail({ stances, index }: { stances: string[]; index: number }) {
  return (
    <div
      data-testid="stance-rail"
      role="img"
      aria-label={`${stances[index]} (${stances.join(" · ")} 중)`}
      className="grid w-full max-w-[15rem] grid-cols-3 overflow-hidden rounded-lg border border-edge text-center text-meta"
    >
      {stances.map((name, position) => (
        <span
          key={name}
          aria-hidden
          data-on={position === index}
          className={`whitespace-nowrap px-1 py-1.5 leading-4 ${
            position > 0 ? "border-l border-edge" : ""
          } ${position === index ? "bg-ink font-semibold text-surface" : "text-ink-muted"}`}
        >
          {name}
        </span>
      ))}
    </div>
  );
}
