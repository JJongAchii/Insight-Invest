"use client";

import React from "react";
import { TriangleAlert } from "lucide-react";
import { RegimeGaugeComponent, RegimeGaugeResponse, useFetchRegimeGaugeQuery } from "@/state/api";
import Card from "@/components/ui/Card";
import InfoTip from "@/components/ui/InfoTip";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import { DataState } from "@/components/info";
import {
  GAUGE_INPUTS,
  bandIndex,
  bandSegments,
  basisText,
  calculatedText,
  contributionText,
  directionText,
  formulaLines,
  historyText,
  inputBasisLine,
  inputKey,
  inputValueText,
  missingText,
  staleText,
  tieText,
} from "@/lib/riskGauge.mjs";

// 위험 압력은 0~100의 크기다(디자인 층 1 §3.4). 등락색 대신 국면 척도와 같은 한 색의 농도로 구간을 가른다 —
// 낮음 30%, 중립 60%, 높음 100%. 구간 이름과 숫자가 늘 함께 있다.
// 경계값은 API bands에서 읽는다 — bands가 없는 옛 응답이면 중립 잉크로 둔다.
const BAND_COLORS = ["var(--regime-level-0)", "var(--regime-level-1)", "var(--regime-level-2)"];
const NEUTRAL = "var(--text-primary)";
const TRACK = "color-mix(in srgb, var(--text-muted) 18%, transparent)";

const scoreColor = (score: number, bands?: [number, number]) => {
  const band = bandIndex(score, bands);
  return band === null ? NEUTRAL : BAND_COLORS[band];
};

const ARC_R = 80;
const ARC_CX = 100;
const ARC_CY = 100;
const ARC_LEN = Math.PI * ARC_R;
// 바늘은 가운데에서 떨어진 띠(반지름 46~86)에만 긋는다. 점수 숫자는 반지름 약 36 안에 있어 어느 점수에서도
// 바늘이 숫자를 가리지 않는다(디자인 층 1 §4).
const NEEDLE_FROM = 46;
const NEEDLE_TO = ARC_R + 6;

/** Semicircle SVG gauge: 0 (left) → 100 (right), higher = market risk. The score sits in the middle, clear of the needle. */
const GaugeArc: React.FC<{ score: number; color: string }> = ({ score, color }) => {
  const clamped = Math.max(0, Math.min(100, score));
  // Needle: 180° at score 0 → 0° at score 100.
  const angle = Math.PI * (1 - clamped / 100);
  const point = (radius: number) => [ARC_CX + radius * Math.cos(angle), ARC_CY - radius * Math.sin(angle)];
  const [x1, y1] = point(NEEDLE_FROM);
  const [x2, y2] = point(NEEDLE_TO);

  return (
    <svg viewBox="0 0 200 112" className="block w-full">
      <title>시장 위험 점수 {Math.round(clamped)}점</title>
      {/* Track */}
      <path
        d={`M ${ARC_CX - ARC_R} ${ARC_CY} A ${ARC_R} ${ARC_R} 0 0 1 ${ARC_CX + ARC_R} ${ARC_CY}`}
        fill="none"
        stroke={TRACK}
        strokeWidth="12"
        strokeLinecap="round"
      />
      {/* Filled arc up to score */}
      <path
        d={`M ${ARC_CX - ARC_R} ${ARC_CY} A ${ARC_R} ${ARC_R} 0 0 1 ${ARC_CX + ARC_R} ${ARC_CY}`}
        fill="none"
        stroke={color}
        strokeWidth="12"
        strokeLinecap="round"
        strokeDasharray={`${(clamped / 100) * ARC_LEN} ${ARC_LEN}`}
        style={{ transition: "stroke-dasharray 0.6s ease, stroke 0.3s ease" }}
      />
      {/* Needle */}
      <line data-testid="gauge-needle" x1={x1} y1={y1} x2={x2} y2={y2} stroke="var(--text-primary)" strokeWidth="2.5" strokeLinecap="round" />
    </svg>
  );
};

/** 0–35–65–100 가로 눈금 막대: 구간마다 제 농도, 구간 이름과 지금 점수의 위치. 경계는 API bands. */
const BandScale: React.FC<{ score: number; bands: [number, number] }> = ({ score, bands }) => {
  const segments = bandSegments(bands);
  const active = bandIndex(score, bands);
  const at = Math.max(0, Math.min(100, score));
  const ticks = [0, bands[0], bands[1], 100];
  return (
    <figure className="m-0" data-testid="gauge-bands">
      <figcaption className="sr-only">
        구간 눈금: {segments.map((segment) => `${segment.name} ${segment.from}~${segment.to}`).join(", ")}. 지금{" "}
        {Math.round(score)}점은 {active === null ? "—" : segments[active].name} 구간입니다.
      </figcaption>
      <div className="relative h-3" aria-hidden>
        {segments.map((segment, index) => (
          <span
            key={segment.name}
            className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full"
            style={{
              // 구간 사이 2px 틈(표면색) — 선을 긋지 않고 빈칸으로 가른다
              left: index === 0 ? `${segment.from}%` : `calc(${segment.from}% + 1px)`,
              width: `calc(${segment.to - segment.from}% - ${index === 0 || index === segments.length - 1 ? 1 : 2}px)`,
              backgroundColor: BAND_COLORS[index] ?? TRACK,
            }}
          />
        ))}
        <span
          className="absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full"
          style={{ left: `${at}%`, backgroundColor: "var(--text-primary)", boxShadow: "0 0 0 2px var(--surface)" }}
        />
      </div>
      <div className="relative mt-1 h-4 text-meta leading-4 text-ink-muted num" aria-hidden>
        {ticks.map((tick, index) => (
          <span
            key={tick}
            className="absolute top-0"
            style={{
              left: `${tick}%`,
              transform: index === 0 ? "none" : index === ticks.length - 1 ? "translateX(-100%)" : "translateX(-50%)",
            }}
          >
            {tick}
          </span>
        ))}
      </div>
      <div
        className="grid text-center text-meta leading-5"
        style={{ gridTemplateColumns: segments.map((segment) => `${segment.to - segment.from}fr`).join(" ") }}
        aria-hidden
      >
        {segments.map((segment, index) => (
          <span key={segment.name} className={index === active ? "font-semibold text-ink" : "text-ink-muted"}>
            {segment.name}
          </span>
        ))}
      </div>
    </figure>
  );
};

/** One input: name · value · basis · direction · sub-score × weight = contribution · history · ties · stale. */
const InputRow: React.FC<{
  component: RegimeGaugeComponent;
  bands?: [number, number];
  reference?: string;
}> = ({ component, bands, reference }) => {
  const key = inputKey(component);
  const meta = key ? GAUGE_INPUTS[key as keyof typeof GAUGE_INPUTS] : undefined;
  const color = scoreColor(component.score, bands);
  const width = Math.max(0, Math.min(100, component.score));
  const stale = staleText(component);
  const history = historyText(component);
  const direction = directionText(component);
  const tie = tieText(component);
  return (
    <li className="py-3" data-testid="gauge-input">
      <div className="flex items-start justify-between gap-3">
        <span className="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-1">
          <span className="break-keep text-sm font-medium text-ink">{meta?.name ?? component.value_label ?? component.name}</span>
          {meta?.helpKey && <InfoTip helpKey={meta.helpKey} />}
          {stale && (
            <span className="inline-flex items-center gap-1 rounded-md border border-status-warn/50 bg-status-warn/10 px-1.5 text-meta leading-5 text-ink">
              <TriangleAlert aria-hidden size={12} className="shrink-0 text-status-warn" />
              {stale}
            </span>
          )}
        </span>
        <span className="num shrink-0 text-right text-sm text-ink">{inputValueText(component)}</span>
      </div>
      <p className="mt-0.5 break-keep text-meta leading-5 text-ink-muted">
        {basisText(component, reference)}
        {direction && ` · ${direction}`}
      </p>
      <div className="mt-1.5 flex items-center gap-2">
        <div className="h-1.5 min-w-[3rem] flex-1 overflow-hidden rounded-full" style={{ backgroundColor: TRACK }} aria-hidden>
          <div
            className="h-full rounded-full"
            style={{ width: `${width}%`, backgroundColor: color, transition: "width 0.6s ease" }}
          />
        </div>
        <span className="shrink-0 text-xs text-ink-secondary">
          하위 점수 <span className="num text-ink">{contributionText(component)}</span>
        </span>
      </div>
      {history && <p className="mt-1 break-keep text-meta leading-5 text-ink-secondary">{history}</p>}
      {tie && <p className="break-keep text-meta leading-5 text-ink-secondary">{tie}</p>}
    </li>
  );
};

const GaugeBody: React.FC<{ data: RegimeGaugeResponse & { score: number } }> = ({ data }) => {
  const bands = bandSegments(data.bands).length ? data.bands : undefined;
  const color = scoreColor(data.score, bands);
  const components = Array.isArray(data.components) ? data.components : [];
  const formula = formulaLines(components);
  const basisLine = inputBasisLine(components, data.calculated_at);
  const calculated = calculatedText(data.calculated_at);
  const staleCount = data.stale_count ?? components.filter((component) => component.stale).length;
  return (
    <div className="flex flex-col gap-4">
      <div
        role="meter"
        aria-label="시장 위험 압력"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(data.score)}
        aria-valuetext={data.label ? `${data.label}, ${Math.round(data.score)}점` : `${Math.round(data.score)}점`}
      >
        <div className="relative mx-auto w-full max-w-[280px]">
          <GaugeArc score={data.score} color={color} />
          {/* 이 절의 결론 숫자 — 잉크로, 바늘이 닿지 않는 가운데에 */}
          <p
            data-testid="gauge-score"
            className="metric-hero pointer-events-none absolute inset-x-0 bottom-[7%] text-center text-ink"
          >
            {Math.round(data.score)}
          </p>
        </div>
        {/* Scale ends under the arc ends (x 20 and 180 of 200), in HTML so they keep the 12px floor at any gauge width. */}
        <div aria-hidden className="num relative mx-auto h-4 w-full max-w-[280px] text-meta text-ink-muted">
          <span className="absolute left-[10%] top-0 -translate-x-1/2">0</span>
          <span className="absolute left-[90%] top-0 -translate-x-1/2">100</span>
        </div>
        <p className="mt-0.5 text-center text-meta uppercase tracking-[0.16em] text-ink-muted">risk pressure</p>
      </div>
      {data.label && (
        <div className="-mt-1 flex items-center justify-center">
          <span className="badge gap-1.5 border border-edge text-ink">
            <span aria-hidden className="h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: color }} />
            {data.label}
          </span>
        </div>
      )}
      {bands && <BandScale score={data.score} bands={bands} />}
      {formula.length > 0 && (
        <div className="space-y-1 rounded-lg bg-raised px-3 py-2 text-xs leading-5 text-ink-secondary" data-testid="gauge-formula">
          {formula.map((line) => (
            <p key={line} className="break-keep">
              {line}
            </p>
          ))}
        </div>
      )}
      {components.length > 0 && (
        <ul className="divide-y divide-edge border-t border-edge" aria-label="하위 점수">
          {components.map((component) => (
            <InputRow key={component.key ?? component.name} component={component} bands={bands} reference={data.calculated_at} />
          ))}
        </ul>
      )}
      {basisLine && (
        <DataState
          status={staleCount > 0 ? "delayed" : "confirmed"}
          statusLabel={staleCount > 0 ? `지연 ${staleCount}개` : undefined}
          asOf={basisLine}
          source="FRED·HYG/IEF"
          cadence={calculated ?? undefined}
        />
      )}
    </div>
  );
};

/** Risk-pressure card: score, bands, formula and every sub-score with its comparison window (spec §3.3). */
const RiskGauge: React.FC<{ className?: string }> = ({ className = "" }) => {
  const { data, isLoading, error, refetch } = useFetchRegimeGaugeQuery();
  const missing = missingText(data?.missing);
  const score = typeof data?.score === "number" && Number.isFinite(data.score) ? data.score : null;

  return (
    <Card
      title={
        <span className="inline-flex items-center gap-1.5">
          위험 압력
          <InfoTip helpKey="regime.gauge" />
        </span>
      }
      className={className}
    >
      {error ? (
        <ErrorState message="위험 압력을 불러오지 못했습니다" onRetry={refetch} />
      ) : isLoading || !data ? (
        <LoadingState label="위험 압력을 계산하는 중..." />
      ) : score === null ? (
        <div role="status">
          <EmptyState
            title={missing ?? "위험 압력 점수가 아직 없습니다"}
            hint={missing ? "네 입력이 모두 있어야 점수를 냅니다. 오류가 아니라 입력을 기다리는 상태입니다." : undefined}
          />
        </div>
      ) : (
        <GaugeBody data={{ ...data, score }} />
      )}
    </Card>
  );
};

export default RiskGauge;
