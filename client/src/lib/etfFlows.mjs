// 국내 ETF 자금흐름 화면(/insight · ETF 자금흐름)의 순수 함수 — 날짜 표기와 주간 막대 차트의 기하.
// 숫자는 모두 보고서 JSON(GET /insight/etf-flows)에서 오고, 여기서는 모양만 정한다.

const MINUS = "−";

/** @param {string} iso "YYYY-MM-DD" @returns {{ year: number, month: number, day: number }} */
function dateParts(iso) {
  const [year, month, day] = iso.slice(0, 10).split("-").map(Number);
  return { year, month, day };
}

/**
 * 주의 첫·마지막 거래일 → "11월 30일~12월 4일", 같은 달이면 "12월 7일~9일". asOf와 해가 다른 날에는 해를
 * 붙인다("2025년 12월 29일~1월 2일"). 서버 문장(module/etf_flows.week_span)과 같은 표기다.
 * @param {string} start
 * @param {string} end
 * @param {string} [asOf]
 */
export function weekSpan(start, end, asOf) {
  const a = dateParts(start);
  const b = dateParts(end);
  const year = asOf ? dateParts(asOf).year : b.year;
  const head = `${a.year !== year ? `${a.year}년 ` : ""}${a.month}월 ${a.day}일`;
  if (a.year === b.year && a.month === b.month) return `${head}~${b.day}일`;
  return `${head}~${b.year !== year ? `${b.year}년 ` : ""}${b.month}월 ${b.day}일`;
}

/**
 * 만기 "YYYY-MM" → "12월", asOf와 해가 다르면 "2027년 1월".
 * @param {string} month
 * @param {string} asOf
 */
export function monthLabel(month, asOf) {
  const [year, value] = month.split("-").map(Number);
  return `${year !== dateParts(asOf).year ? `${year}년 ` : ""}${value}월`;
}

/**
 * 차트 축 아래의 달 표기 — 막대(주)의 마지막 거래일이 속한 달. asOf와 해가 다르면 해를 붙인다.
 * @param {string} end
 * @param {string} asOf
 */
export function axisMonth(end, asOf) {
  const { year, month } = dateParts(end);
  return `${year !== dateParts(asOf).year ? `${year}년 ` : ""}${month}월`;
}

/**
 * 결론형 차트 제목. 확정된 주(잠정 막대 제외)만 센다: "52주 중 유출 주는 9주".
 * @param {{ flow: number, provisional: boolean }[]} bars
 */
export function chartTitle(bars) {
  const confirmed = bars.filter((bar) => !bar.provisional);
  const outflow = confirmed.filter((bar) => bar.flow < 0).length;
  return `${confirmed.length}주 중 유출 주는 ${outflow}주`;
}

/**
 * 1·2·5 × 10^k 가운데 span을 count칸 이하로 나누는 가장 작은 간격.
 * @param {number} span
 * @param {number} count
 */
export function niceStep(span, count) {
  if (!(span > 0) || !(count > 0)) return 1;
  const raw = span / count;
  const power = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 5, 10].map((m) => m * power).find((candidate) => candidate >= raw * (1 - 1e-9)) ?? 10 * power;
}

/**
 * 세로 축 — 0을 반드시 포함하고 위아래를 nice 간격의 배수로 넓힌다. 축은 하나뿐이다.
 * @param {number[]} values
 * @param {number} [count] 눈금 칸 수의 목표
 * @returns {{ min: number, max: number, ticks: number[] }}
 */
export function valueAxis(values, count = 5) {
  const finite = values.filter((value) => Number.isFinite(value));
  const low = Math.min(0, ...finite);
  const high = Math.max(0, ...finite);
  if (low === high) return { min: 0, max: 1, ticks: [0] };
  const step = niceStep(high - low, count);
  const first = Math.floor(low / step);
  const last = Math.ceil(high / step);
  const ticks = [];
  // Whole multiples of the step, so 0 is exact and repeated addition never drifts.
  for (let k = first; k <= last; k += 1) ticks.push(k === 0 ? 0 : k * step);
  return { min: first * step, max: last * step, ticks };
}

/**
 * 축 눈금 글자 — 부호를 붙이고 1조 이상은 '조', 그 아래는 '억'. 0은 "0".
 * @param {number} value 원
 */
export function axisLabel(value) {
  if (value === 0) return "0";
  const sign = value > 0 ? "+" : MINUS;
  const size = Math.abs(value);
  if (size >= 1e12) return `${sign}${Number((size / 1e12).toFixed(1)).toLocaleString("ko-KR")}조`;
  return `${sign}${Math.round(size / 1e8).toLocaleString("ko-KR")}억`;
}

/**
 * 막대 가로 배치. 칸(slot)은 너비를 막대 수로 나눈 것이고, 막대는 칸에서 gap만큼 띄운 너비(최대 maxBar)로 칸
 * 가운데에 놓인다. 칸이 아주 좁으면 막대는 1px까지 줄어든다.
 * @param {number} count
 * @param {number} width
 * @param {{ maxBar?: number, gap?: number }} [options]
 * @returns {{ slot: number, bar: number, x: (index: number) => number }} x는 막대의 왼쪽 끝
 */
export function barLayout(count, width, { maxBar = 24, gap = 2 } = {}) {
  const slot = count > 0 ? width / count : 0;
  const bar = Math.max(1, Math.min(maxBar, slot - gap));
  return { slot, bar, x: (index) => index * slot + (slot - bar) / 2 };
}

/**
 * 데이터 쪽 끝만 둥근 막대의 SVG 경로. 기준선 쪽은 각지다. 막대가 짧거나 좁으면 반지름을 줄인다.
 * @param {number} x 왼쪽 끝
 * @param {number} width
 * @param {number} base 기준선(0)의 y
 * @param {number} tip 값의 y. base보다 위(작은 y)면 유입 막대다.
 * @param {number} [radius]
 */
export function barPath(x, width, base, tip, radius = 4) {
  const height = Math.abs(base - tip);
  const r = Math.max(0, Math.min(radius, width / 2, height));
  const right = x + width;
  const f = (value) => Number(value.toFixed(2));
  if (tip <= base) {
    return `M${f(x)} ${f(base)}V${f(tip + r)}Q${f(x)} ${f(tip)} ${f(x + r)} ${f(tip)}H${f(right - r)}`
      + `Q${f(right)} ${f(tip)} ${f(right)} ${f(tip + r)}V${f(base)}Z`;
  }
  return `M${f(x)} ${f(base)}V${f(tip - r)}Q${f(x)} ${f(tip)} ${f(x + r)} ${f(tip)}H${f(right - r)}`
    + `Q${f(right)} ${f(tip)} ${f(right)} ${f(tip - r)}V${f(base)}Z`;
}

/**
 * 주간 흐름 → 누적 합(첫 주부터 차례로 더함). 13주 누적 추이 스파크라인이 쓴다.
 * @param {number[]} values
 */
export function accumulate(values) {
  let total = 0;
  return values.map((value) => (total += Number.isFinite(value) ? value : 0));
}

/**
 * 스파크라인의 접근 가능한 이름: "13주 누적 추이, 유입 9주·유출 4주".
 * @param {number[]} values
 */
export function sparkLabel(values) {
  const inflow = values.filter((value) => value > 0).length;
  const outflow = values.filter((value) => value < 0).length;
  const flat = values.length - inflow - outflow;
  return `${values.length}주 누적 추이, 유입 ${inflow}주·유출 ${outflow}주${flat ? `·흐름 없음 ${flat}주` : ""}`;
}
