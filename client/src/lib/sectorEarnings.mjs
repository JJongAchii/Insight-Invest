// @ts-check
// /insight 밸류에이션 탭의 '업종: 이익과 PER로 나눈 주가'(설계 2026-12-30-sector-earnings §5)의 순수 함수.
// 숫자와 문장은 서버(module/sector_earnings.py)가 끝냈고, 여기서는 늘어놓고 그릴 자리를 정한다.

import { textWidth } from "./indexPosition.mjs";

/**
 * @typedef {{ state: string, base_date: string | null, price_chg: number | null, per_then: number | null,
 *   per_chg: number | null, eps_chg: number | null, quad: string | null }} Cell
 * @typedef {{ code: string, name: string, role: string, launch: string, per: number | null, pctile: number | null,
 *   horizons: Record<string, Cell> }} Row
 * @typedef {"price_chg" | "eps_chg" | "per_chg" | "per" | "pctile"} SortKey
 * @typedef {{ key: SortKey, dir: "asc" | "desc" }} Sort
 * @typedef {{ left: number, right: number, top: number, bottom: number }} Box
 */

/** @type {Sort} */
export const DEFAULT_SORT = { key: "price_chg", dir: "desc" };

/** 표 위에 고정하는 비교선의 순서. 나머지 역할은 함께 정렬한다. */
const PINNED = ["market", "aggregate"];

/** @param {Row} row @param {string} horizon @param {SortKey} key */
const valueOf = (row, horizon, key) => (key === "per" || key === "pctile" ? row[key] : row.horizons[horizon][key]);

/**
 * 비교선(시장, 제조)을 위에 두고 업종을 정렬한다. 값이 없는 업종은 방향과 상관없이 끝으로 간다.
 * @template {Row} T
 * @param {T[]} rows @param {string} horizon @param {Sort} sort
 * @returns {T[]}
 */
export function sortEarnings(rows, horizon, sort) {
  const pinned = PINNED.flatMap((role) => rows.filter((row) => row.role === role));
  const rest = rows.filter((row) => !PINNED.includes(row.role));
  const sign = sort.dir === "asc" ? 1 : -1;
  rest.sort((a, b) => {
    const [x, y] = [valueOf(a, horizon, sort.key), valueOf(b, horizon, sort.key)];
    if (x === null || y === null) return x === y ? a.code.localeCompare(b.code) : x === null ? 1 : -1;
    return sign * (x - y) || a.code.localeCompare(b.code);
  });
  return [...pinned, ...rest];
}

/**
 * 나누지 못한 까닭. 나눈 업종이면 null. PER이 없는 것을 적자라고 단정하지 않는다(설계 §2).
 * @param {Row} row @param {string} horizon
 */
export function cellNote(row, horizon) {
  const { state } = row.horizons[horizon];
  if (state === "no_per") return "거래소가 PER을 내지 않음";
  if (state === "tiny") return "이익이 아주 적어 나누지 않음";
  if (state === "new") return `${row.launch.slice(0, 4)}년 ${Number(row.launch.slice(5, 7))}월 발표`;
  return null;
}

/** @param {number | null} value */
const level = (value) =>
  value === null ? "—" : value.toLocaleString("ko-KR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/** "22.8 → 5.9" — 기간 시작의 PER과 지금 PER. 둘 다 없으면 "—". @param {Row} row @param {string} horizon */
export function perText(row, horizon) {
  const { per_then: then } = row.horizons[horizon];
  return then === null && row.per === null ? "—" : `${level(then)} → ${level(row.per)}`;
}

/** 칸 농도 0~1: 두 배와 절반이 같은 크기이고 거기서 가득 찬다. @param {number | null} change */
export const heatStrength = (change) =>
  change === null ? 0 : Math.min(1, Math.abs(Math.log(1 + change)) / Math.LN2);

// ---------------------------------------------------------------- 산점도

const TICKS = [-0.9, -0.8, -0.7, -0.6, -0.5, -0.4, -0.3, -0.2, -0.1, 0.1, 0.25, 0.5, 1, 2, 4, 9, 19, 49];
/** 0에서 가까운 것보다 먼저 놓는 눈금 — 절반, 두 배처럼 읽기 쉬운 값. */
const FIRST = [-0.5, 1, -0.2, 0.25, 4, -0.8, 0.5, -0.3, 2];

/**
 * 로그 눈금: 범위 안에서 0을 먼저, 그다음 읽기 쉬운 값부터 간격 gap(px)을 지키며 놓는다.
 * @param {number} low @param {number} high ln(1 + 변화)의 범위 @param {number} length px @param {number} gap px
 */
export function scatterTicks(low, high, length, gap) {
  const at = (/** @type {number} */ v) => ((Math.log(1 + v) - low) / (high - low)) * length;
  const chosen = [0];
  for (const tick of [...FIRST, ...TICKS.filter((t) => !FIRST.includes(t))]) {
    const inside = Math.log(1 + tick) >= low && Math.log(1 + tick) <= high;
    if (inside && chosen.every((other) => Math.abs(at(other) - at(tick)) >= gap)) chosen.push(tick);
  }
  return chosen.sort((a, b) => a - b);
}

const RADIUS = 5;
const LABEL_HEIGHT = 15;

/** @param {Box} a @param {Box} b */
const overlap = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;

/**
 * 가로 이익 변화, 세로 주가 변화(둘 다 로그 눈금). 나눌 수 있는 업종이 없으면 null.
 * 이름은 점의 오른쪽·왼쪽·위·아래 순으로 자리를 찾고, 다른 점·이름과 겹치거나 그림을 벗어나면 적지 않는다.
 * @template {Row} T
 * @param {T[]} rows 셀 수 있는 업종만 @param {string} horizon @param {number} width @param {number} height
 */
export function scatterLayout(rows, horizon, width, height) {
  const cells = rows.flatMap((row) => {
    const cell = row.horizons[horizon];
    return cell.eps_chg === null || cell.price_chg === null
      ? []
      : [{ row, cell, u: Math.log(1 + cell.eps_chg), v: Math.log(1 + cell.price_chg) }];
  });
  if (cells.length === 0) return null;
  const area = { left: 48, right: width - 10, top: 24, bottom: height - 42 };
  /** @param {number[]} values @returns {[number, number]} */
  const range = (values) => {
    const [low, high] = [Math.min(0, ...values), Math.max(0, ...values)];
    const pad = Math.max(0.08, (high - low) * 0.09);
    return [low - pad, high + pad];
  };
  const [xLow, xHigh] = range(cells.map((c) => c.u));
  const [yLow, yHigh] = range(cells.map((c) => c.v));
  const x = (/** @type {number} */ u) => area.left + ((u - xLow) / (xHigh - xLow)) * (area.right - area.left);
  const y = (/** @type {number} */ v) => area.bottom - ((v - yLow) / (yHigh - yLow)) * (area.bottom - area.top);
  const [from, to] = [Math.max(xLow, yLow), Math.min(xHigh, yHigh)];

  const dots = cells.map(({ row, cell, u, v }) => ({ row, cell, code: row.code, x: x(u), y: y(v), far: Math.hypot(u, v) }));
  const diverge = (/** @type {Cell} */ cell) => cell.quad === "up_down" || cell.quad === "down_up";
  const order = [...dots].sort((a, b) => Number(diverge(b.cell)) - Number(diverge(a.cell)) || b.far - a.far);
  /** @type {Box[]} */
  const taken = dots.map((d) => ({ left: d.x - RADIUS - 1, right: d.x + RADIUS + 1, top: d.y - RADIUS - 1, bottom: d.y + RADIUS + 1 }));
  /** @type {Map<string, Box>} */
  const labels = new Map();
  for (const dot of order) {
    const wide = textWidth(dot.row.name);
    const spots = [
      [dot.x + RADIUS + 3, dot.y - LABEL_HEIGHT / 2],
      [dot.x - RADIUS - 3 - wide, dot.y - LABEL_HEIGHT / 2],
      [dot.x - wide / 2, dot.y - RADIUS - 2 - LABEL_HEIGHT],
      [dot.x - wide / 2, dot.y + RADIUS + 2],
    ];
    for (const [left, top] of spots) {
      const box = { left, right: left + wide, top, bottom: top + LABEL_HEIGHT };
      const inside = box.left >= area.left && box.right <= area.right && box.top >= area.top && box.bottom <= area.bottom;
      if (inside && !taken.some((other) => overlap(box, other))) {
        taken.push(box);
        labels.set(dot.code, box);
        break;
      }
    }
  }
  return {
    area,
    radius: RADIUS,
    zero: { x: x(0), y: y(0) },
    diagonal: { x1: x(from), y1: y(from), x2: x(to), y2: y(to) },
    xTicks: scatterTicks(xLow, xHigh, area.right - area.left, 52).map((value) => ({ value, at: x(Math.log(1 + value)) })),
    yTicks: scatterTicks(yLow, yHigh, area.bottom - area.top, 34).map((value) => ({ value, at: y(Math.log(1 + value)) })),
    points: dots.map((d) => ({ ...d, label: labels.get(d.code) ?? null })),
  };
}

/**
 * 마우스에서 가장 가까운 점(24px 안). 없으면 null — 점을 정확히 짚지 않아도 읽힌다.
 * @template {{ x: number, y: number }} P
 * @param {P[]} points @param {number} px @param {number} py @returns {P | null}
 */
export function nearestPoint(points, px, py) {
  let best = null;
  let distance = 24;
  for (const point of points) {
    const d = Math.hypot(point.x - px, point.y - py);
    if (d <= distance) [best, distance] = [point, d];
  }
  return best;
}
