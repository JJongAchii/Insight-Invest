"use client";

import React, { useRef, useState } from "react";
import type { BaseRateHorizon, BaseRateLine, BaseRateState } from "@/state/api";
import { axisScale, lineLabel, lineReadout, position, tickText } from "@/lib/baseRates.mjs";

// 점과 수염 그림(설계 §4.6, dataviz): 축 하나(카드 안에서 공유), 0 세로선, 조건 = --chart-1, 아무 날 = 중립 회색.
// 등락색은 쓰지 않는다. 계열은 범례와 첫 묶음의 직접 라벨로 이름을 붙이고, 줄마다 마우스·초점 툴팁을 단다.
const ROW = 24; // px — 줄 하나가 곧 툴팁의 맞힘 영역(24px 이상)
const GROUP_GAP = 10;
const COND = "var(--chart-1)";
const ALL = "var(--text-muted)";
// 표본 부족: 중앙값을 회색으로 두고(속 빈 점) 판정을 쓰지 않는다
const THIN = "color-mix(in srgb, var(--text-muted) 60%, transparent)";
const ZERO = "color-mix(in srgb, var(--text-muted) 70%, transparent)";
const TOOLTIP_WIDTH = 232;
const LABEL_ROOM = 35; // 직접 라벨을 붙일 빈 폭(축의 %) — 모자라면 범례만 둔다

type Which = "cond" | "all";
const NAMES: Record<Which, string> = { cond: "지금 같은 상태였던 날", all: "아무 날" };
const SHORT: Record<Which, string> = { cond: "같은 상태", all: "아무 날" };

/** 범례와 툴팁의 계열 표시: 짧은 선 + 점(마크와 같은 모양). */
const Key: React.FC<{ color: string; hollow?: boolean }> = ({ color, hollow = false }) => (
  <span aria-hidden className="relative inline-block h-2.5 w-4 shrink-0">
    <span className="absolute inset-x-0 top-1/2 h-0.5 -translate-y-1/2 rounded-full" style={{ backgroundColor: color }} />
    <span
      className="absolute left-1/2 top-1/2 h-2 w-2 -translate-x-1/2 -translate-y-1/2 rounded-full"
      style={{ backgroundColor: hollow ? "var(--surface)" : color, border: hollow ? `2px solid ${color}` : undefined }}
    />
  </span>
);

interface Active {
  index: number;
  which: Which;
  left: number;
}

interface ChartProps {
  state: BaseRateState;
}

export default function BaseRateChart({ state }: ChartProps) {
  const scale = axisScale(state);
  const plot = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState<Active | null>(null);
  const horizons = state.horizons;
  const height = horizons.length * 2 * ROW + Math.max(0, horizons.length - 1) * GROUP_GAP;
  const anyThin = horizons.some((horizon) => horizon.verdict === "insufficient");

  const show = (index: number, which: Which) => {
    const horizon = horizons[index];
    const line = which === "cond" ? horizon.cond : horizon.all;
    const width = plot.current?.clientWidth ?? TOOLTIP_WIDTH;
    const at = ((position(line.median, scale) ?? 50) / 100) * width;
    const box = Math.min(TOOLTIP_WIDTH, width);
    setActive({ index, which, left: Math.max(0, Math.min(width - box, at - box / 2)) });
  };

  return (
    <div className="min-w-0" data-testid="base-rate-chart">
      <ul className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-[11px] leading-5 text-ink-secondary" aria-label="범례">
        <li className="inline-flex items-center gap-1.5">
          <Key color={COND} />
          {NAMES.cond}
        </li>
        <li className="inline-flex items-center gap-1.5">
          <Key color={ALL} />
          {NAMES.all}
        </li>
        {anyThin && (
          <li className="inline-flex items-center gap-1.5">
            <Key color={THIN} hollow />
            표본 부족(판정 없음)
          </li>
        )}
      </ul>
      <div className="flex gap-2">
        <div className="w-10 shrink-0" aria-hidden>
          {horizons.map((horizon, index) => (
            <div
              key={horizon.h}
              className="flex items-center text-[11px] text-ink-secondary"
              style={{ height: 2 * ROW, marginTop: index ? GROUP_GAP : 0 }}
            >
              {horizon.label}
            </div>
          ))}
        </div>
        <div ref={plot} className="relative min-w-0 flex-1" onMouseLeave={() => setActive(null)}>
          <div className="pointer-events-none absolute inset-x-0 top-0" style={{ height }} aria-hidden>
            {scale.ticks.map((tick) => (
              <span
                key={tick}
                className="absolute top-0 h-full w-px"
                style={{ left: `${position(tick, scale)}%`, backgroundColor: tick === 0 ? ZERO : "var(--grid-line)" }}
              />
            ))}
          </div>
          {horizons.map((horizon, index) => (
            <div key={horizon.h} style={{ marginTop: index ? GROUP_GAP : 0 }}>
              {(["cond", "all"] as const).map((which) => (
                <Row
                  key={which}
                  horizon={horizon}
                  which={which}
                  scale={scale}
                  labelled={index === 0}
                  highlighted={active?.index === index && active.which === which}
                  onShow={() => show(index, which)}
                  onHide={() => setActive(null)}
                />
              ))}
            </div>
          ))}
          <div className="relative mt-1 h-4 text-[10px] leading-4 text-ink-muted num" aria-hidden>
            {scale.ticks.map((tick, index) => (
              <span
                key={tick}
                className="absolute top-0 whitespace-nowrap"
                style={{
                  left: `${position(tick, scale)}%`,
                  transform:
                    index === 0 ? "none" : index === scale.ticks.length - 1 ? "translateX(-100%)" : "translateX(-50%)",
                }}
              >
                {tickText(tick)}
              </span>
            ))}
          </div>
          {active && (
            <Tooltip
              horizon={horizons[active.index]}
              which={active.which}
              top={active.index * (2 * ROW + GROUP_GAP) + (active.which === "all" ? ROW : 0) + ROW + 2}
              left={active.left}
            />
          )}
        </div>
      </div>
    </div>
  );
}

interface RowProps {
  horizon: BaseRateHorizon;
  which: Which;
  scale: ReturnType<typeof axisScale>;
  labelled: boolean;
  highlighted: boolean;
  onShow: () => void;
  onHide: () => void;
}

function Row({ horizon, which, scale, labelled, highlighted, onShow, onHide }: RowProps) {
  const line: BaseRateLine = which === "cond" ? horizon.cond : horizon.all;
  const thin = which === "cond" && horizon.verdict === "insufficient";
  const color = which === "cond" ? (thin ? THIN : COND) : ALL;
  const lo = position(line.p10, scale);
  const hi = position(line.p90, scale);
  const mid = position(line.median, scale);
  const dot = which === "cond" ? 10 : 8;
  // 직접 라벨: 첫 묶음에만, 수염 바깥에서 빈 폭이 넓은 쪽에(글자는 계열 색이 아니라 글자 잉크)
  const rightRoom = hi === null ? 0 : 100 - hi;
  const leftRoom = lo === null ? 0 : lo;
  const label = labelled && Math.max(rightRoom, leftRoom) >= LABEL_ROOM
    ? rightRoom >= leftRoom
      ? { style: { left: `calc(${hi}% + 8px)` } }
      : { style: { right: `calc(${100 - (lo ?? 0)}% + 8px)` } }
    : null;
  return (
    <div
      role="img"
      tabIndex={0}
      aria-label={lineLabel(horizon, which) + (thin ? ", 표본 부족" : "")}
      className="relative rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus)]"
      style={{
        height: ROW,
        backgroundColor: highlighted ? "color-mix(in srgb, var(--text-muted) 10%, transparent)" : undefined,
      }}
      onMouseEnter={onShow}
      onFocus={onShow}
      onBlur={onHide}
      data-testid={`base-rate-row-${horizon.h}-${which}`}
    >
      {lo !== null && hi !== null && (
        <span
          className="absolute top-1/2 h-0.5 -translate-y-1/2 rounded-full"
          style={{ left: `${lo}%`, width: `${Math.max(0, hi - lo)}%`, backgroundColor: color }}
        />
      )}
      {mid !== null && (
        <span
          className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full"
          style={{
            left: `${mid}%`,
            width: dot,
            height: dot,
            backgroundColor: thin ? "var(--surface)" : color,
            border: thin ? `2px solid ${color}` : undefined,
            boxShadow: "0 0 0 2px var(--surface)",
          }}
        />
      )}
      {label && (
        <span
          aria-hidden
          className="absolute top-1/2 -translate-y-1/2 whitespace-nowrap text-[10px] leading-none text-ink-muted"
          style={label.style}
        >
          {SHORT[which]}
        </span>
      )}
    </div>
  );
}

function Tooltip({ horizon, which, top, left }: { horizon: BaseRateHorizon; which: Which; top: number; left: number }) {
  const line = which === "cond" ? horizon.cond : horizon.all;
  const readout = lineReadout(line);
  const thin = which === "cond" && horizon.verdict === "insufficient";
  return (
    <div
      role="tooltip"
      className="pointer-events-none absolute z-20 rounded-lg border border-edge bg-overlay px-3 py-2 text-[11px] leading-5 shadow-lg"
      style={{ top, left, width: `min(${TOOLTIP_WIDTH}px, 100%)` }}
    >
      <p className="text-sm font-semibold text-ink">
        중앙값 <span className="num">{readout.median}</span>
      </p>
      <p className="text-ink-secondary">
        오른 비율 <span className="num text-ink">{readout.up}</span> · <span className="num text-ink">{readout.n}</span>
      </p>
      <p className="text-ink-secondary">
        하위 10%~상위 10% <span className="num text-ink">{readout.spread}</span>
      </p>
      <p className="mt-1 flex items-center gap-1.5 text-ink-muted">
        <Key color={which === "cond" ? (thin ? THIN : COND) : ALL} hollow={thin} />
        {horizon.label} 뒤 · {NAMES[which]}
        {thin && " · 표본 부족"}
      </p>
    </div>
  );
}
