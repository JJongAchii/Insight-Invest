// @ts-check
// /insight 수급 신호 탭의 과거 성적(설계 2026-12-30-flow-signal-record)의 순수 함수.
// 숫자와 문장은 서버(module/flow_signal_record.py)가 끝냈고, 여기서는 고르고 그릴 자리를 정한다.

/**
 * @typedef {{ signal: string, side: string, investor: string, horizon: number, low: number | null,
 *   high: number | null }} Row
 * @typedef {{ signal: string, investor: string, buy: string, sell: string, note: string | null }} Text
 */

/** 목록 탭의 이름 → 성적의 이름. */
const SIGNAL_OF = { streak: "streak", intensity: "strength", divergence: "divergence", amount: "amount" };

/**
 * 고른 신호와 투자자의 성적. 보고서에 없으면 null.
 * @template {Row} R
 * @template {Text} T
 * @param {{ rows: R[], texts: T[] }} report @param {keyof typeof SIGNAL_OF} type @param {string} investor
 */
export function pickRecord(report, type, investor) {
  const signal = SIGNAL_OF[type];
  const mine = report.rows.filter((row) => row.signal === signal && row.investor === investor);
  const text = report.texts.find((item) => item.signal === signal && item.investor === investor);
  if (!text || mine.length === 0) return null;
  /** @param {string} side */
  const side = (side) => mine.filter((row) => row.side === side).sort((a, b) => a.horizon - b.horizon);
  return { signal, text, buy: side("buy"), sell: side("sell") };
}

const STEPS = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50];

/**
 * 여섯 줄이 함께 쓰는 가로축. 0과 비용 선을 늘 담는다. at()은 왼쪽 끝에서의 거리(%).
 * @param {Row[]} rows @param {number} cost
 */
export function intervalScale(rows, cost) {
  const ends = rows.flatMap((row) => [row.low, row.high]).filter((value) => value !== null);
  const low = Math.min(0, ...ends);
  const high = Math.max(cost, ...ends);
  const step = STEPS.find((size) => (high - low) / size <= 4) ?? 100;
  const min = Math.floor(low / step) * step;
  const max = Math.ceil(high / step) * step;
  const ticks = [];
  for (let i = Math.round(min / step); i <= Math.round(max / step); i += 1) ticks.push(Number((i * step).toFixed(2)));
  /** @param {number} value */
  const at = (value) => (100 * (value - min)) / (max - min);
  return { min, max, ticks, at };
}

/** @param {string} side @param {"more" | "less" | "unclear" | "short"} outcome */
export function outcomeLabel(side, outcome) {
  if (outcome === "more") return side === "buy" ? "비용 빼고도 더 올랐다" : "오히려 더 올랐다";
  return { less: "덜 올랐다", unclear: "가르기 어렵다", short: "표본 부족" }[outcome];
}
