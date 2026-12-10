"use client";

// 국면 차트 — 가격(로그)·실시간 레인·사후 레인을 같은 연속 시간축(epoch ms, scale="time")에 쌓는다(설계 §9.4).
// 세 단은 같은 행(rows)·창·눈금·좌우 여백을 쓰고, syncId "regime"(index 동기화, 행이 같다)으로 커서와 툴팁이 함께
// 움직인다. 레인은 모델 상태마다 칸이고(이름은 stateLabels), 척도 강도(성장·물가는 사분면 색)로 칠해 상태가 시작되는
// 곳에 척도 기호를 적는다 — 색만으로 가르지 않는다. 레인 하나는 ReferenceArea 하나가 그린다(칸 수에 선형).
// lag_rule 구간(vintage_segments)은 pattern#regime-hatch 빗금이다. 공식 침체·약세장은 가격 단의 음영이고
// 침체 발표일은 점선과 "발표"다. 두 레인을 늘 그리되 시계열의 이력(series.mode)인 레인을 강조한다 — 제목에 "선택"
// 표시, 다른 레인은 흐리게. 단의 이름은 SVG <title>이 아니라 aria-label이다(<title>은 브라우저 기본 툴팁을 하나 더 띄운다).
import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { QuestionScaleJson, RegimeSeries, RegimeSeriesMode, Span } from "@/state/api";
import { lanesToAreas, mergeAreas, spansToAreas, timeDomain } from "@/lib/regimeScale.mjs";
import { stateLook, type StateLook } from "@/app/regime/synthesis/parts";
import EmptyState from "@/components/ui/EmptyState";

const DAY = 86_400_000;
/**
 * 가격 y축 폭 = 그림 영역의 왼쪽 시작(px). 레인은 같은 폭을 왼쪽 여백으로 비워 세 단의 그림 영역이 같은 x에서 시작한다.
 * 같은 x에 맞출 차트(지표 패널)는 YAxis width={AXIS_W}(축이 없으면 margin.left={AXIS_W})와 margin.right={RIGHT},
 * XAxis domain [lo, hi](regimeScale.mjs timeDomain)를 쓴다 — syncId "regime"에는 들어오지 않는다(RU9).
 */
export const AXIS_W = 48;
/** 오른쪽 여백(px) — 끝 눈금 글자가 들어갈 자리. 세 단이 같다. */
export const RIGHT = 16;
const LANE_H = 28;
const X_AXIS_H = 24;
/** 단 제목 줄 높이(가격·실시간·사후). height에서 뺀다. */
const HEADER_H = 20;
/** 가격 단 위 여백 — "발표" 글자가 가격 선과 겹치지 않게 그림 영역 위에 둔다. */
const PRICE_TOP = 16;
/** 가격 단 아래 여백 — 맨 아래 가격 눈금 글자가 잘리지 않게. */
const PRICE_BOTTOM = 8;
const MIN_PRICE_H = 120;
/** 가격이 없을 때 가격 단 높이 — 음영·발표선과 공유 툴팁이 들어갈 만큼. */
const NO_PRICE_H = 120;
/** 구간이 이만큼 넓을 때만 기호를 적는다(px). */
const SYMBOL_MIN_W = 14;
/** "발표" 글자끼리의 최소 간격(px). 더 가까우면 선만 긋는다. */
const LABEL_GAP = 28;
/** 가격이 없을 때 툴팁이 멈출 날짜 수(창을 고르게 나눈다). */
const GRID_ROWS = 600;
/** 시간 눈금 하나가 차지할 최소 폭(px) — 연("2024")과 월("2024-07") 글자. */
const TICK_ROOM = { year: 52, month: 72 };
/** 이보다 좁은 빈 구간은 화면에 보이지 않으므로 "상태 없음" 범례를 달지 않는다(px). */
const GAP_MIN_PX = 2;
/** 고르지 않은 이력 레인의 불투명도 — 흐리되 상태와 기호는 읽힌다. */
const DIMMED_LANE = 0.45;
const UNCONFIRMED_NOTE = "미확정 — 다음 자료로 바뀔 수 있음";
const MONTH_STEPS = [1, 2, 3, 6, 12, 24, 60, 120, 240, 600];
const LOG_STEPS = [[1], [1, 2, 5], [1, 2, 3, 5, 7], [1, 1.5, 2, 2.5, 3, 4, 5, 6, 7, 8, 9]];
// 순서가 없는 척도(주식–채권·위험선호)의 칸 — 국면 지도와 같은 중립색을 표면에 섞어 불투명하게 칠한다
// (빈 구간 점선이 비치지 않게).
const NEUTRAL_FILL = "color-mix(in srgb, rgb(var(--text-secondary-rgb)) 45%, var(--surface))";
// 사후 연표 음영 — 상태 강도(단일 색상)와 겹치지 않는 중립·하늘색(국면 지도와 같은 색 계열).
const SHADE = {
  recession: "rgb(var(--text-secondary-rgb) / 0.16)",
  bear: "rgb(var(--secondary-rgb) / 0.14)",
} as const;
const CURSOR = { stroke: "var(--text-secondary)", strokeWidth: 1 };
const TICK = { fill: "var(--text-muted)", fontSize: 11 };
const ACTIVE_DOT = { r: 3.5, fill: "var(--chart-1)", stroke: "var(--surface)", strokeWidth: 2 };

export interface RegimeTimelineChartProps {
  series: RegimeSeries;
  scale: QuestionScaleJson;
  question: string;
  /** 세 단(제목 줄·가격·두 레인·시간축)의 높이 합(px). 범례와 주석은 그 아래에 붙는다. */
  height?: number;
  /** 모델 상태 코드 → 이름(spec.states의 label_ko). 툴팁·범례가 척도 라벨 대신 모델 상태 이름을 쓴다(RU10). */
  stateLabels?: Record<string, string>;
  /** 요청한 창("YYYY-MM-DD", 포함). 주면 시간축이 이 창이고, 없는 쪽은 자료에서 정한다(timeDomain, RU11). */
  from?: string;
  to?: string;
}

/** lanesToAreas → mergeAreas를 거친 칸. state는 모델 상태 코드, scaleValue는 그 척도 값이다. */
interface MergedArea {
  x1: number;
  x2: number;
  state: string;
  scaleValue: string;
  hatched: boolean;
  /** 사후 이력 끝의 미확정 칸(flags unconfirmed — ps_dating·dd_proietti). 다음 자료로 바뀔 수 있다. */
  unconfirmed: boolean;
  /** 앞 칸에 잇닿는다. */
  touches: boolean;
  /** 상태가 바뀌거나 빈 곳 뒤에서 시작하는 칸 — 시작에 기호를 적는다(lag_rule 경계에서는 다시 적지 않는다). */
  starts: boolean;
}

interface LaneCell extends MergedArea {
  look: StateLook;
  fill: string;
  /** 모델 상태 이름(stateLabels), 없으면 척도 라벨. */
  label: string;
  /** 앞 칸과 상태는 다르지만 칠이 같다(조정→반등, 낮음→중립) — 시작에 1px 표면색 구분선(RU12). */
  divider: boolean;
}

/** 범례 항목 — 레인에 그려진 모델 상태(기호·칠·이름). */
interface LegendState {
  key: string;
  look: StateLook;
  fill: string;
  label: string;
}

interface Row {
  t: number;
  price: number | null;
}

interface ChartModel {
  from: string;
  to: string;
  /** 시간축 [lo, hi) — epoch ms, hi는 to 다음 날 0시. */
  lo: number;
  hi: number;
  /** 세 단이 함께 쓰는 행(가격 점, 가격이 없으면 고른 날짜). index 동기화라 셋이 같아야 한다. */
  rows: Row[];
  priceAt: Map<number, number | null>;
  hasPrice: boolean;
  priceName: string;
  priceDomain: [number, number];
  priceTicks: number[];
  realtime: LaneCell[];
  revised: LaneCell[];
  /** 시계열의 이력(series.mode) — 그 레인을 강조하고 다른 레인을 흐리게 그린다. */
  selected: RegimeSeriesMode;
  legend: LegendState[];
  /** 공식 침체 연표가 왔는가(official이 없는 옛·수작업 응답이면 음영도 범례도 없다). */
  recessionsKnown: boolean;
  recessions: { x1: number; x2: number }[];
  bears: { x1: number; x2: number }[];
  /** 약세장 연표를 판정했는가(R57). 값이 없는 옛 응답은 null — 음영도 주석도 없다. */
  bearsKnown: boolean | null;
  /** 창 안에 드는 침체 발표일(epoch ms). 구간이 창 밖이어도 발표일은 창 안일 수 있다. */
  announcements: number[];
  /** 두 레인에서 칸이 덮지 않는 가장 긴 구간(ms). */
  widestGap: number;
  hasHatch: boolean;
  weekly: boolean;
}

function list<T>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : [];
}

function isoDay(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

function fillOf(look: StateLook): string {
  if (look.level != null) return `var(--regime-level-${look.level})`;
  return look.tint ?? NEUTRAL_FILL;
}

/** 강한 칸(2단계) 위 글자는 표면색, 그 밖은 기본 잉크색이다(국면 지도와 같다). */
function inkOn(look: StateLook): string {
  return look.level === 2 ? "var(--surface)" : "var(--text-primary)";
}

/**
 * 레인 영역 → 칸(mergeAreas: 같은 모델 상태·빗금이 잇닿으면 합친다). 칠과 기호는 척도 값에서, 이름은 모델 상태에서
 * 온다. 앞 칸과 상태는 다른데 칠이 같으면 구분선을 단다.
 */
function laneCells(
  areas: unknown,
  question: string,
  scale: QuestionScaleJson | undefined,
  stateLabels: Record<string, string> | undefined,
): LaneCell[] {
  const looks = new Map<string, StateLook>();
  const cells: LaneCell[] = [];
  for (const area of mergeAreas(areas) as MergedArea[]) {
    const scaleValue = String(area.scaleValue ?? "");
    const state = String(area.state ?? scaleValue);
    let look = looks.get(scaleValue);
    if (!look) {
      look = stateLook(question, scale, scaleValue);
      looks.set(scaleValue, look);
    }
    const fill = fillOf(look);
    const previous = cells[cells.length - 1];
    cells.push({
      ...area,
      state,
      scaleValue,
      unconfirmed: Boolean(area.unconfirmed),
      look,
      fill,
      label: stateLabels?.[state] || look.label || state,
      divider: area.touches && area.starts && previous?.fill === fill,
    });
  }
  return cells;
}

/**
 * 범례 — 레인에 그려진 모델 상태를 기호·칠·이름으로. 척도 순서(위험 낮은 쪽부터), 같은 척도 값 안에서는 stateLabels
 * 순서(명세 순서), 그다음 처음 나온 순서다. 이름·칠·기호가 같은 항목은 하나로 둔다.
 */
function legendStates(
  cells: LaneCell[],
  scale: QuestionScaleJson | undefined,
  stateLabels: Record<string, string> | undefined,
): LegendState[] {
  const levelRank = new Map((scale?.levels ?? []).map((level, i) => [level.code, i]));
  const stateRank = new Map(Object.keys(stateLabels ?? {}).map((code, i) => [code, i]));
  const seen = new Map<string, LegendState & { rank: [number, number, number] }>();
  cells.forEach((cell, i) => {
    const key = `${cell.label}|${cell.fill}|${cell.look.symbol}`;
    if (seen.has(key)) return;
    const rank: [number, number, number] = [
      levelRank.get(cell.scaleValue) ?? levelRank.size,
      stateRank.get(cell.state) ?? stateRank.size,
      i,
    ];
    seen.set(key, { key, look: cell.look, fill: cell.fill, label: cell.label, rank });
  });
  return [...seen.values()]
    .sort((a, b) => a.rank[0] - b.rank[0] || a.rank[1] - b.rank[1] || a.rank[2] - b.rank[2])
    .map(({ key, look, fill, label }) => ({ key, look, fill, label }));
}

/** t가 든 칸. 레인 끝은 다음 레인 시작과 하루 겹치므로 늦게 시작한 칸(그날 바뀐 상태)이 앞선다. */
function cellAt(cells: LaneCell[], t: number): LaneCell | null {
  let low = 0;
  let high = cells.length - 1;
  let found = -1;
  while (low <= high) {
    const mid = (low + high) >> 1;
    if (cells[mid].x1 <= t) {
      found = mid;
      low = mid + 1;
    } else {
      high = mid - 1;
    }
  }
  for (const i of [found, found - 1]) if (i >= 0 && t < cells[i].x2) return cells[i];
  return null;
}

/** 창 [lo, hi) 안에서 칸이 덮지 않는 가장 긴 구간(ms) — 보일 만큼 넓으면 "상태 없음" 범례를 붙인다. */
function widestGap(cells: LaneCell[], lo: number, hi: number): number {
  let covered = lo;
  let widest = 0;
  for (const cell of cells) {
    widest = Math.max(widest, cell.x1 - covered);
    covered = Math.max(covered, cell.x2);
  }
  return Math.max(widest, hi - covered);
}

/** 가격 점 → 행. 창 안의 양수 종가만(로그 눈금), 날짜 순, 같은 날은 마지막 값. */
function pricePoints(points: unknown, lo: number, hi: number): Row[] {
  const rows: Row[] = [];
  for (const point of list<unknown>(points)) {
    if (!Array.isArray(point)) continue;
    const t = Date.parse(String(point[0]));
    const price = point[1];
    if (typeof price === "number" && Number.isFinite(price) && price > 0 && t >= lo && t < hi) {
      rows.push({ t, price });
    }
  }
  rows.sort((a, b) => a.t - b.t);
  return rows.filter((row, i) => rows[i + 1]?.t !== row.t);
}

/** 가격이 없을 때의 행 — 창을 고르게 나눈 날짜와 상태가 시작되는 날. 툴팁이 레인 상태를 읽을 자리다. */
function gridRows(lo: number, hi: number, cells: LaneCell[]): Row[] {
  const step = Math.max(DAY, Math.ceil((hi - lo) / GRID_ROWS / DAY) * DAY);
  const days = new Set<number>();
  for (let t = lo; t < hi; t += step) days.add(t);
  days.add(hi - DAY);
  for (const cell of cells) if (cell.x1 >= lo && cell.x1 < hi) days.add(cell.x1);
  return [...days].sort((a, b) => a - b).map((t) => ({ t, price: null }));
}

function logDomain(rows: Row[]): [number, number] {
  let min = Infinity;
  let max = -Infinity;
  for (const { price } of rows) {
    if (price == null) continue;
    min = Math.min(min, price);
    max = Math.max(max, price);
  }
  const pad = max > min ? 1.04 : 1.2;
  return [min / pad, max * pad];
}

/**
 * 로그 눈금 — 1·2·5(모자라면 더 촘촘한) × 10^k 가운데 범위 안의 값. 로그 거리로 솎아 다섯 개 안팎으로 두고, 셋 이상이
 * 범위의 절반 이상에 걸칠 때까지 더 촘촘한 묶음으로 내려간다(아래쪽에만 몰리지 않게).
 */
function logTicks([low, high]: [number, number]): number[] {
  const range = Math.log10(high / low);
  let ticks: number[] = [];
  for (const steps of LOG_STEPS) {
    const values: number[] = [];
    for (let power = Math.floor(Math.log10(low)); power <= Math.ceil(Math.log10(high)); power += 1) {
      for (const step of steps) {
        const value = Number((step * 10 ** power).toPrecision(6));
        if (value >= low && value <= high) values.push(value);
      }
    }
    ticks = [];
    for (const value of values) {
      const last = ticks[ticks.length - 1];
      if (last === undefined || Math.log10(value / last) >= range / 5) ticks.push(value);
    }
    const spread = ticks.length >= 2 ? Math.log10(ticks[ticks.length - 1] / ticks[0]) / range : 0;
    if (ticks.length >= 3 && spread >= 0.5) break;
  }
  if (ticks.length < 2) {
    ticks = [1, 2, 3].map((k) => Number((low * (high / low) ** (k / 4)).toPrecision(2)));
  }
  return ticks;
}

function formatAxisPrice(value: number): string {
  return value.toLocaleString("ko-KR", { maximumFractionDigits: value >= 10 ? 0 : 2 });
}

function formatClose(value: number): string {
  return value.toLocaleString("ko-KR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/** 오름차순 x(px)마다 글자를 달지 — 앞서 단 글자와 gap 이상 떨어진 것만 단다. */
function spacedOut(xs: number[], gap: number): boolean[] {
  const out: boolean[] = [];
  let last = -Infinity;
  for (const x of xs) {
    const keep = x - last >= gap;
    if (keep) last = x;
    out.push(keep);
  }
  return out;
}

/** 창 안의 침체 발표일 — 시작·끝 발표 모두. 구간이 창 밖이어도 발표일만 창 안일 수 있다. */
function announcementDays(spans: Span[], lo: number, hi: number): number[] {
  const days = new Set<number>();
  for (const span of spans) {
    for (const day of [span?.announced_start, span?.announced_end]) {
      const t = typeof day === "string" ? Date.parse(day) : NaN;
      if (t >= lo && t < hi) days.add(t);
    }
  }
  return [...days].sort((a, b) => a - b);
}

function buildChart(
  series: RegimeSeries | undefined,
  scale: QuestionScaleJson | undefined,
  question: string,
  stateLabels: Record<string, string> | undefined,
  requested: { from?: string; to?: string },
): ChartModel | null {
  const domain = timeDomain(series, requested);
  if (!domain) return null;
  const { lo, hi } = domain;
  const range = { from: domain.from, to: domain.to };
  // lag_rule 구간은 vintage_segments만 알린다(RU6). 시점 품질은 날짜(입력 빈티지 유무)의 성질이라 두 레인에 같이 댄다.
  const laneWindow = { ...range, vintageSegments: series?.vintage_segments };
  const realtime = laneCells(lanesToAreas(series?.lanes?.realtime, laneWindow), question, scale, stateLabels);
  const revised = laneCells(lanesToAreas(series?.lanes?.revised, laneWindow), question, scale, stateLabels);
  const prices = pricePoints(series?.price?.points, lo, hi);
  const hasPrice = series?.price?.available !== false && prices.length > 0;
  const rows = hasPrice ? prices : gridRows(lo, hi, [...realtime, ...revised]);
  const official = series?.official;
  const bearsKnown =
    typeof official?.bear_markets_available === "boolean" ? official.bear_markets_available : null;
  const recessionSpans = list<Span>(official?.recessions);
  const priceDomain = hasPrice ? logDomain(prices) : ([1, 10] as [number, number]);
  return {
    from: range.from,
    to: range.to,
    lo,
    hi,
    rows,
    priceAt: new Map(rows.map((row) => [row.t, row.price])),
    hasPrice,
    priceName: String(series?.price?.name_ko ?? "") || "지수",
    priceDomain,
    priceTicks: hasPrice ? logTicks(priceDomain) : [],
    realtime,
    revised,
    selected: series?.mode === "revised" ? "revised" : "realtime",
    legend: legendStates([...realtime, ...revised], scale, stateLabels),
    recessionsKnown: Array.isArray(official?.recessions),
    recessions: spansToAreas(recessionSpans, range),
    bears: bearsKnown ? spansToAreas(list<Span>(official?.bear_markets), range) : [],
    bearsKnown,
    announcements: announcementDays(recessionSpans, lo, hi),
    widestGap: Math.max(widestGap(realtime, lo, hi), widestGap(revised, lo, hi)),
    hasHatch: realtime.some((cell) => cell.hatched) || revised.some((cell) => cell.hatched),
    weekly: series?.downsampled === "weekly",
  };
}

export interface TimeAxis {
  ticks: number[];
  format: (t: number) => string;
}

/**
 * 시간 눈금 — 달 시작(1·2·3·6개월, 1·2·5·10·20·50년 간격) 가운데 그림 폭에 들어가는 가장 촘촘한 간격. 세 단이 같은
 * 눈금을 쓴다. 오른쪽 끝에서 글자가 잘리는 눈금은 뺀다. 같은 x에 맞춘 차트(지표 패널)도 같은 [lo, hi)·그림 폭으로
 * 불러 같은 눈금을 쓴다.
 */
export function timeAxis(lo: number, hi: number, plotWidth: number): TimeAxis {
  const start = new Date(lo);
  const first = start.getUTCFullYear() * 12 + start.getUTCMonth() + (start.getUTCDate() > 1 ? 1 : 0);
  const span = hi - lo;
  let ticks: number[] = [];
  let yearly = true;
  for (const step of MONTH_STEPS) {
    yearly = step >= 12;
    const half = yearly ? 14 : 24; // 글자 폭의 절반
    ticks = [];
    for (let index = Math.ceil(first / step) * step; ; index += step) {
      const t = Date.UTC(Math.floor(index / 12), index % 12, 1);
      if (t >= hi) break;
      if (((t - lo) / span) * plotWidth + half <= plotWidth + RIGHT - 2) ticks.push(t);
    }
    const room = Math.max(2, Math.floor(plotWidth / (yearly ? TICK_ROOM.year : TICK_ROOM.month)));
    if (ticks.length <= room) break;
  }
  if (ticks.length === 0) ticks = [lo];
  return {
    ticks,
    format: (t: number) => {
      const day = isoDay(t);
      if (yearly && day.endsWith("-01-01")) return day.slice(0, 4);
      return day.endsWith("-01") ? day.slice(0, 7) : day;
    },
  };
}

/** 요소의 안쪽 폭(px, 정수). 크기가 바뀌면 다시 잰다. */
export function useElementWidth(ref: React.RefObject<HTMLDivElement | null>): number {
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const update = () => setWidth(Math.floor(element.clientWidth));
    update();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);
  return width;
}

/** lag_rule 빗금 — 두 레인이 fill="url(#regime-hatch)"로 쓴다. 줄무늬는 .regime-hatch와 같은 글자색 35%다. */
function HatchPattern() {
  return (
    <svg width={0} height={0} aria-hidden focusable="false" className="absolute">
      <defs>
        <pattern id="regime-hatch" patternUnits="userSpaceOnUse" width={7} height={7} patternTransform="rotate(45)">
          <rect width={3} height={7} fill="rgb(var(--text-primary-rgb) / 0.35)" />
        </pattern>
      </defs>
    </svg>
  );
}

/** ReferenceArea가 shape에 넘기는 사각형(그림 좌표). */
interface AreaShapeProps {
  x?: number;
  y?: number;
  width?: number;
  height?: number;
  clipPath?: string;
}

/**
 * 레인 한 줄 — 창 전체를 덮는 ReferenceArea 하나의 shape다. 칸마다 ReferenceArea를 두면 Recharts가 칸마다 store에
 * 등록해 칸 수의 제곱으로 느려지므로, 받은 x·width(= 축의 [lo, hi])에 칸의 날짜를 선형으로 옮겨 한 번에 그린다
 * (scale="time"은 ms에 선형이라 축과 같은 x다). 아래부터 상태 없음 점선, 칸 칠, lag_rule 빗금, 상태가 바뀐 곳의
 * 1px 표면색 구분선(칠이 같을 때), 상태가 시작되는 칸의 기호다. 고르지 않은 이력의 레인은 통째로 흐리다(dimmed).
 */
function LaneShape({ x = 0, y = 0, width = 0, height = 0, clipPath, cells, lo, hi, dimmed }: AreaShapeProps & {
  cells: LaneCell[];
  lo: number;
  hi: number;
  dimmed: boolean;
}) {
  if (!(width > 0 && height > 0 && hi > lo)) return <g />;
  const k = width / (hi - lo);
  const mid = y + height / 2;
  return (
    <g clipPath={clipPath} className="regime-lane" opacity={dimmed ? DIMMED_LANE : undefined}>
      <line x1={x} x2={x + width} y1={mid} y2={mid} stroke="var(--border-strong)" strokeDasharray="2 3" />
      {cells.map((cell, i) => {
        const cx = x + (cell.x1 - lo) * k;
        const cw = (cell.x2 - cell.x1) * k;
        return (
          <g
            key={i}
            data-state={cell.state}
            data-scale-value={cell.scaleValue}
            data-hatched={cell.hatched || undefined}
            data-unconfirmed={cell.unconfirmed || undefined}
          >
            <rect x={cx} y={y} width={cw} height={height} fill={cell.fill} shapeRendering="crispEdges" />
            {cell.hatched && (
              <rect x={cx} y={y} width={cw} height={height} fill="url(#regime-hatch)" shapeRendering="crispEdges" />
            )}
            {cell.divider && (
              <rect
                x={cx - 0.5}
                y={y}
                width={1}
                height={height}
                fill="var(--surface)"
                shapeRendering="crispEdges"
                data-divider
              />
            )}
            {cell.starts && cell.look.symbol && cw >= SYMBOL_MIN_W && (
              <text
                x={cx + 4}
                y={mid}
                dominantBaseline="central"
                fontSize={11}
                fontWeight={600}
                fill={inkOn(cell.look)}
                pointerEvents="none"
              >
                {cell.look.symbol}
              </text>
            )}
          </g>
        );
      })}
    </g>
  );
}

/** 상태 표시(기호 + 이름) — 칸과 같은 칠 위의 척도 기호, 이름은 글자색. 범례와 툴팁이 쓴다. */
function StateKey({ look, fill, label, hatched = false }: {
  look: StateLook;
  fill: string;
  label: string;
  hatched?: boolean;
}) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span
        aria-hidden
        className={`inline-flex h-4 min-w-[1.25rem] items-center justify-center rounded-sm px-1 text-[11px] font-semibold leading-none ${hatched ? "regime-hatch" : ""}`}
        style={{ backgroundColor: fill, color: inkOn(look) }}
      >
        {look.symbol}
      </span>
      <span>{label}</span>
    </span>
  );
}

function TooltipLane({ name, cell }: { name: string; cell: LaneCell | null }) {
  return (
    <>
      <dt className="text-ink-muted">{name}</dt>
      <dd className="flex flex-col items-end gap-0.5 font-semibold text-ink">
        {cell ? <StateKey look={cell.look} fill={cell.fill} label={cell.label} hatched={cell.hatched} /> : (
          <span className="font-normal text-ink-muted">상태 없음</span>
        )}
        {cell?.hatched && <span className="text-[10px] font-normal text-ink-muted">최신 수정값 재현</span>}
      </dd>
      {/* 두 열에 걸친 줄 — 값 열을 넓히지 않아 좁은 화면에서도 툴팁이 차트 안에 든다. */}
      {cell?.unconfirmed && <dd className="col-span-2 -mt-0.5 text-right text-[10px] text-status-warn">{UNCONFIRMED_NOTE}</dd>}
    </>
  );
}

interface TimelineTooltipProps {
  chart: ChartModel;
  /** Recharts가 넣는다. */
  active?: boolean;
  label?: string | number;
}

/** 공유 툴팁 — 날짜 · 가격 · 실시간 상태 · 사후 상태. 어느 단에 올려도 가격 단에 뜬다(syncId). */
function TimelineTooltip({ chart, active, label }: TimelineTooltipProps) {
  const t = Number(label);
  if (!active || label == null || !Number.isFinite(t)) return null;
  const price = chart.priceAt.get(t) ?? null;
  return (
    <div className="min-w-[11rem] rounded-xl border border-edge bg-overlay px-3 py-2 text-xs text-ink shadow-lg">
      <p className="num text-ink-secondary">{isoDay(t)}</p>
      <dl className="mt-1.5 grid grid-cols-[auto_1fr] items-center gap-x-3 gap-y-1">
        <dt className="text-ink-muted">{chart.priceName} 종가</dt>
        <dd className="num text-right font-semibold text-ink">
          {price == null ? <span className="font-normal text-ink-muted">가격 자료 없음</span> : formatClose(price)}
        </dd>
        <TooltipLane name="실시간" cell={cellAt(chart.realtime, t)} />
        <TooltipLane name="사후" cell={cellAt(chart.revised, t)} />
      </dl>
    </div>
  );
}

/**
 * 단 제목 줄. selected는 레인만 받는다 — 고른 이력이면 제목을 진하게 하고 "선택" 표시를 붙이며(색만으로 가르지
 * 않는다), 고르지 않은 이력이면 제목을 흐리게 한다.
 */
function TierHeader({ title, note, aside, selected }: {
  title: string;
  note?: string;
  aside?: string;
  selected?: boolean;
}) {
  const tone = selected === undefined
    ? "font-medium text-ink-secondary"
    : selected
      ? "font-semibold text-ink"
      : "font-medium text-ink-muted";
  return (
    <div className="flex min-h-5 flex-wrap items-baseline justify-between gap-x-3 text-xs leading-5">
      <p className="min-w-0">
        <span className={tone}>{title}</span>
        {selected && (
          <span className="ml-1.5 inline-flex items-center gap-1 rounded border border-primary-300/50 px-1 text-[10px] font-semibold leading-4 text-primary-300">
            <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-primary-300" />
            선택
          </span>
        )}
        {note && <span className="ml-2 text-ink-muted">{note}</span>}
      </p>
      {aside && <span className="num text-[11px] text-ink-muted">{aside}</span>}
    </div>
  );
}

interface TierProps {
  chart: ChartModel;
  width: number;
  plotWidth: number;
  axis: TimeAxis;
}

function timeXAxis({ chart, axis }: Pick<TierProps, "chart" | "axis">, shown: boolean) {
  return (
    <XAxis
      type="number"
      scale="time"
      dataKey="t"
      domain={[chart.lo, chart.hi]}
      allowDataOverflow
      ticks={axis.ticks}
      interval={0}
      tickFormatter={axis.format}
      hide={!shown}
      height={X_AXIS_H}
      tick={TICK}
      tickLine={{ stroke: "var(--border)" }}
      axisLine={{ stroke: "var(--border)" }}
    />
  );
}

/**
 * 선이 없는 단(레인, 가격 없는 가격 단)의 세로축 — 숨긴 [0, 1]. Recharts 3은 자료가 없는 축에 정한 범위를
 * allowDataOverflow 없이 받지 않아(축 척도가 없으면 음영·칸이 하나도 그려지지 않는다) 함께 준다.
 */
function BandYAxis() {
  return <YAxis hide domain={[0, 1]} allowDataOverflow />;
}

function PriceTier({ chart, width, plotWidth, axis, height }: TierProps & { height: number }) {
  const shading = useMemo(
    () => [
      ...chart.recessions.map((area) => (
        <ReferenceArea
          key={`recession-${area.x1}`}
          x1={area.x1}
          x2={area.x2}
          fill={SHADE.recession}
          fillOpacity={1}
          ifOverflow="hidden"
        />
      )),
      ...chart.bears.map((area) => (
        <ReferenceArea
          key={`bear-${area.x1}`}
          x1={area.x1}
          x2={area.x2}
          fill={SHADE.bear}
          fillOpacity={1}
          ifOverflow="hidden"
        />
      )),
    ],
    [chart],
  );
  const xOf = (t: number) => ((t - chart.lo) / (chart.hi - chart.lo)) * plotWidth;
  const labelled = spacedOut(chart.announcements.map(xOf), LABEL_GAP);
  const announcements = chart.announcements.map((t, i) => (
    <ReferenceLine
      key={`announced-${t}`}
      x={t}
      stroke="var(--text-muted)"
      strokeDasharray="3 3"
      ifOverflow="hidden"
      label={labelled[i] ? { value: "발표", position: "top", offset: 4, fill: "var(--text-muted)", fontSize: 10 } : undefined}
    />
  ));
  return (
    <LineChart
      width={width}
      height={height}
      data={chart.rows}
      syncId="regime"
      margin={{ top: PRICE_TOP, right: RIGHT, bottom: PRICE_BOTTOM, left: chart.hasPrice ? 0 : AXIS_W }}
      aria-label={`${chart.priceName} 종가(로그 눈금) ${chart.from}~${chart.to}`}
    >
      <CartesianGrid
        stroke="var(--grid-line)"
        horizontal={chart.hasPrice}
        verticalPoints={axis.ticks.map((t) => AXIS_W + xOf(t))}
      />
      {timeXAxis({ chart, axis }, false)}
      {chart.hasPrice ? (
        <YAxis
          scale="log"
          domain={chart.priceDomain}
          allowDataOverflow
          ticks={chart.priceTicks}
          interval={0}
          tickFormatter={formatAxisPrice}
          width={AXIS_W}
          tick={TICK}
          axisLine={false}
          tickLine={false}
        />
      ) : (
        <BandYAxis />
      )}
      {shading}
      {announcements}
      {/* 가격이 없어도 선을 둔다(값이 모두 null이라 그리지 않는다) — Recharts는 툴팁 payload가 비면 툴팁을 숨기므로
          filterNull={false}와 함께 공유 툴팁이 레인 상태를 보이게 한다. */}
      <Line
        type="linear"
        dataKey="price"
        name={`${chart.priceName} 종가`}
        stroke="var(--chart-1)"
        strokeWidth={1.6}
        dot={false}
        activeDot={chart.hasPrice ? ACTIVE_DOT : false}
        isAnimationActive={false}
      />
      <Tooltip
        content={<TimelineTooltip chart={chart} />}
        cursor={CURSOR}
        filterNull={false}
        isAnimationActive={false}
        wrapperStyle={{ zIndex: 20 }}
      />
    </LineChart>
  );
}

function LaneTier({ chart, width, axis, cells, label, dimmed, withAxis }: TierProps & {
  cells: LaneCell[];
  /** 레인 그림의 접근 이름(role="img"). */
  label: string;
  dimmed: boolean;
  withAxis: boolean;
}) {
  const { lo, hi } = chart;
  // 레인 전체가 ReferenceArea 하나다(칸 수에 선형). 칸이 같으면 같은 요소라 크기 변화에도 store 등록을 다시 하지 않는다.
  const lane = useMemo(
    () => (
      <ReferenceArea
        x1={lo}
        x2={hi}
        ifOverflow="hidden"
        shape={(props: AreaShapeProps) => <LaneShape {...props} cells={cells} lo={lo} hi={hi} dimmed={dimmed} />}
      />
    ),
    [cells, lo, hi, dimmed],
  );
  return (
    <LineChart
      width={width}
      height={LANE_H + (withAxis ? X_AXIS_H : 0)}
      data={chart.rows}
      syncId="regime"
      margin={{ top: 0, right: RIGHT, bottom: 0, left: AXIS_W }}
      accessibilityLayer={false}
      role="img"
      aria-label={label}
    >
      {timeXAxis({ chart, axis }, withAxis)}
      <BandYAxis />
      {lane}
      <Tooltip content={() => null} cursor={CURSOR} isAnimationActive={false} />
    </LineChart>
  );
}

function ChartLegend({ chart, plotWidth }: { chart: ChartModel; plotWidth: number }) {
  const gapShown = (chart.widestGap / (chart.hi - chart.lo)) * plotWidth >= GAP_MIN_PX;
  return (
    <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-ink-secondary">
      {chart.legend.map((item) => (
        <StateKey key={item.key} look={item.look} fill={item.fill} label={item.label} />
      ))}
      {gapShown && (
        <span className="inline-flex items-center gap-1.5">
          <svg width="18" height="6" aria-hidden>
            <line x1="0" x2="18" y1="3" y2="3" stroke="var(--border-strong)" strokeDasharray="2 3" />
          </svg>
          상태 없음
        </span>
      )}
      {chart.hasHatch && (
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden className="regime-hatch h-3 w-5 rounded-sm border border-edge" />
          당시 공표값이 아니라 최신 수정값으로 재현
        </span>
      )}
      {chart.recessionsKnown && (
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden className="h-3 w-5 rounded-sm border border-edge" style={{ backgroundColor: SHADE.recession }} />
          공식 침체
        </span>
      )}
      {chart.bearsKnown && (
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden className="h-3 w-5 rounded-sm border border-edge" style={{ backgroundColor: SHADE.bear }} />
          약세장 (지수 기준, 사후 판정)
        </span>
      )}
      {chart.announcements.length > 0 && (
        <span className="inline-flex items-center gap-1.5">
          <svg width="6" height="14" aria-hidden>
            <line x1="3" x2="3" y1="0" y2="14" stroke="var(--text-muted)" strokeDasharray="3 3" />
          </svg>
          발표 — 침체 시작·끝을 공식 발표한 날
        </span>
      )}
    </div>
  );
}

/**
 * 가격(로그)·실시간 레인·사후 레인을 한 시간축에 쌓은 국면 차트. 시간축은 요청한 창(from·to), 없는 쪽은 자료의 창이다
 * (timeDomain). 레인과 툴팁·범례는 모델 상태(stateLabels)로 이름을 단다. 가격이 없으면 선 없이 음영과 레인만 그리고,
 * 레인·점이 모두 없으면 빈 상태다.
 */
export default function RegimeTimelineChart({
  series,
  scale,
  question,
  height = 320,
  stateLabels,
  from,
  to,
}: RegimeTimelineChartProps) {
  const rootRef = useRef<HTMLDivElement>(null);
  const width = useElementWidth(rootRef);
  const chart = useMemo(
    () => buildChart(series, scale, question, stateLabels, { from, to }),
    [series, scale, question, stateLabels, from, to],
  );
  const plotWidth = Math.max(0, width - AXIS_W - RIGHT);
  const axis = useMemo(() => (chart ? timeAxis(chart.lo, chart.hi, plotWidth) : null), [chart, plotWidth]);

  if (!chart || !axis) {
    return (
      <div ref={rootRef} className="w-full min-w-0">
        <EmptyState title="이 기간에 그릴 가격과 국면 이력이 없습니다" />
      </div>
    );
  }
  const priceHeight = chart.hasPrice
    ? Math.max(MIN_PRICE_H, height - (3 * HEADER_H + 2 * LANE_H + X_AXIS_H))
    : NO_PRICE_H;
  const tier = { chart, width, plotWidth, axis };
  return (
    <div
      ref={rootRef}
      role="group"
      aria-label={`${chart.priceName} 가격과 실시간·사후 국면 레인, ${chart.from}~${chart.to}`}
      className="flex w-full min-w-0 flex-col"
    >
      <HatchPattern />
      <TierHeader
        title="가격"
        note={chart.hasPrice ? `${chart.priceName} 종가 · 로그 눈금` : chart.priceName}
        aside={`${chart.from} ~ ${chart.to}`}
      />
      <div className="relative" style={{ height: priceHeight }}>
        {width > 0 && <PriceTier {...tier} height={priceHeight} />}
        {!chart.hasPrice && (
          <p className="pointer-events-none absolute inset-0 flex items-center justify-center text-xs text-ink-muted">
            가격 자료 없음
          </p>
        )}
      </div>
      <div data-lane="realtime" data-selected={chart.selected === "realtime"}>
        <TierHeader
          title="실시간"
          note={chart.realtime.length > 0 ? undefined : "판정 없음"}
          selected={chart.selected === "realtime"}
        />
        <div style={{ height: LANE_H }}>
          {width > 0 && (
            <LaneTier
              {...tier}
              cells={chart.realtime}
              label="실시간 국면 레인"
              dimmed={chart.selected !== "realtime"}
              withAxis={false}
            />
          )}
        </div>
      </div>
      <div data-lane="revised" data-selected={chart.selected === "revised"}>
        <TierHeader
          title="사후"
          note={`지금 데이터로 다시 그린 이력${chart.revised.length > 0 ? "" : " · 판정 없음"}`}
          selected={chart.selected === "revised"}
        />
        <div style={{ height: LANE_H + X_AXIS_H }}>
          {width > 0 && (
            <LaneTier
              {...tier}
              cells={chart.revised}
              label="사후 국면 레인 — 지금 데이터로 다시 그린 이력"
              dimmed={chart.selected !== "revised"}
              withAxis
            />
          )}
        </div>
      </div>
      <p className="text-[11px] leading-5 text-ink-muted" style={{ paddingLeft: AXIS_W }}>
        레인은 판정일 기준{chart.weekly ? " · 5년 초과 구간은 주간 값" : ""}
      </p>
      <ChartLegend chart={chart} plotWidth={plotWidth} />
      {chart.bearsKnown === false && (
        <p className="mt-2 text-xs text-ink-muted">약세장 연표를 만들 지수 자료 없음</p>
      )}
    </div>
  );
}
