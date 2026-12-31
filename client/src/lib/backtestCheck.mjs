// @ts-check
// 백테스트 점검(설계 2026-12-30-backtest-check)의 순수 함수. 숫자와 문장은 서버(module/backtest_check.py)가 끝냈다.

/** @param {string} name */
export const benchmarkName = (name) => (name === "60_40" ? "60/40" : name);

/** 구간 막대의 자리(%). 전략의 점과 0도 늘 축 안에 둔다.
 * @param {number} low @param {number} high @param {number} point */
export function chanceScale(low, high, point) {
  const min = Math.min(low, point, 0);
  const max = Math.max(high, point, 0);
  const pad = (max - min) * 0.06 || 1;
  /** @param {number} value */
  const at = (value) => (100 * (value - min + pad)) / (max - min + 2 * pad);
  return { at, zero: at(0) };
}

/** "다 찬 17년 가운데 손실이 난 해 3번, 비교 기준보다 못한 해 13번"
 * @param {{ full: number, lost: number, compared: number, behind: number }} yearly @param {string} benchmark */
export function yearlySummary(yearly, benchmark) {
  if (yearly.full === 0) return "한 해를 다 채운 기록이 없습니다.";
  const lost = `다 찬 ${yearly.full}년 가운데 손실이 난 해가 ${yearly.lost}번`;
  if (yearly.compared === 0) return `${lost}입니다.`;
  const among = yearly.compared < yearly.full ? `견줄 수 있는 ${yearly.compared}년 가운데 ` : "";
  return `${lost}, ${among}${benchmark}보다 못한 해가 ${yearly.behind}번입니다.`;
}

/** 고른 비용의 결과. 고른 적이 없거나 새 결과에 없는 비용이면 설정한 비용의 결과.
 * @template {{ cost_bps: number }} C
 * @param {C[] | null | undefined} cases @param {number | null} picked @param {number | null | undefined} set */
export function costCase(cases, picked, set) {
  if (!cases?.length) return null;
  return cases.find((item) => item.cost_bps === picked) ?? cases.find((item) => item.cost_bps === set) ?? null;
}
