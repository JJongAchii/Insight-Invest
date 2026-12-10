// @ts-check
// 미국 경제 지표 탭의 이름·날짜·정책금리 문구 — 순수 함수(tests/usIndicators.test.mjs).
// 날짜는 ISO 시각("2026-12-08T00:00:00")으로 와도 날짜 부분만 읽는다. 해는 기준일(relativeTo)과 다를 때만 붙인다.
import { asOfParts, fmtAsOf } from "./koText.mjs";

const MINUS = "−";
const DASH = "—";

/** @param {unknown} value @returns {value is number} */
const finite = (value) => typeof value === "number" && Number.isFinite(value);

/** @typedef {"daily" | "monthly"} Cadence */

/**
 * FRED id → 화면 이름. 서버 카탈로그(datastore/catalog.py)의 영어 설명 대신 쓴다.
 * CPIAUCSL은 지수가 아니라 화면이 그리는 전년동월 대비 상승률의 이름이다.
 * @type {Record<string, string>}
 */
export const FRED_NAMES = {
  USRECD: "NBER 침체 기간",
  T10Y2Y: "미 국채 10년−2년 금리차",
  UNRATE: "실업률",
  PAYEMS: "비농업 고용자 수",
  FEDFUNDS: "실효 연방기금금리 월평균",
  CPIAUCSL: "소비자물가 전년동월 대비",
  DFF: "실효 연방기금금리",
};

/**
 * FRED id → 관측 주기. 월간 시리즈의 관측일은 그 값이 대표하는 달의 1일이다(FEDFUNDS 2026-11-01 = 11월 평균).
 * @type {Record<string, Cadence>}
 */
export const FRED_CADENCE = {
  USRECD: "daily",
  T10Y2Y: "daily",
  UNRATE: "monthly",
  PAYEMS: "monthly",
  FEDFUNDS: "monthly",
  CPIAUCSL: "monthly",
  DFF: "daily",
};

/** @type {Record<Cadence, string>} */
export const CADENCE_WORDS = { daily: "일간", monthly: "월간" };

/** "2026-12-08"·"2026-12-08T00:00:00" → "2026-12-08". 날짜가 아니면 null. @param {unknown} value */
const dayOf = (value) => (typeof value === "string" && /^\d{4}-\d{2}-\d{2}/.test(value) ? value.slice(0, 10) : null);

/** "2026-11"·"2026-11-01T00:00:00" → "2026-11". 아니면 null. @param {unknown} value */
const monthOf = (value) => (typeof value === "string" && /^\d{4}-\d{2}/.test(value) ? value.slice(0, 7) : null);

/**
 * 일간 관측일: "12월 8일" — relativeTo와 해가 다르면 "2025년 12월 8일".
 * @param {unknown} value @param {string | null | undefined} [relativeTo]
 */
export function dayText(value, relativeTo) {
  const day = dayOf(value);
  return day ? fmtAsOf(day, { relativeTo }) : DASH;
}

/**
 * 월: "11월" — relativeTo와 해가 다르면 "2025년 12월".
 * @param {unknown} value @param {string | null | undefined} [relativeTo]
 */
export function monthNameText(value, relativeTo) {
  const month = monthOf(value);
  return month ? fmtAsOf(month, { relativeTo }) : DASH;
}

/**
 * 월간 관측(그달 1일)이 대표하는 달: "11월분" — 해가 다르면 "2025년 12월분".
 * @param {unknown} value @param {string | null | undefined} [relativeTo]
 */
export function monthText(value, relativeTo) {
  const name = monthNameText(value, relativeTo);
  return name === DASH ? DASH : `${name}분`;
}

/**
 * 관측 주기에 맞춘 시점: 일간 "12월 8일", 월간 "11월분".
 * @param {unknown} value @param {Cadence} cadence @param {string | null | undefined} [relativeTo]
 */
export function observedText(value, cadence, relativeTo) {
  return cadence === "monthly" ? monthText(value, relativeTo) : dayText(value, relativeTo);
}

/** 해를 늘 붙인 "2026년 12월" — 침체 지표 기준월, 몇십 년짜리 차트의 축 눈금. @param {unknown} value */
export function yearMonthText(value) {
  const parts = asOfParts(monthOf(value));
  return parts ? `${parts.year}년 ${parts.month}월` : DASH;
}

/** 해를 늘 붙인 "2026년 12월 8일" — 몇 년에 걸친 차트의 툴팁과 표. @param {unknown} value */
export function fullDayText(value) {
  const parts = asOfParts(dayOf(value));
  return parts && parts.day !== null ? `${parts.year}년 ${parts.month}월 ${parts.day}일` : DASH;
}

/** 축 눈금 "2026년". @param {unknown} value */
export function yearText(value) {
  const month = monthOf(value);
  return month ? `${month.slice(0, 4)}년` : DASH;
}

/**
 * 시계열 툴팁 제목: 일간 "2026년 12월 8일", 월간 "2026년 11월분".
 * @param {unknown} value @param {Cadence} cadence
 */
export function pointText(value, cadence) {
  if (cadence === "daily") return fullDayText(value);
  const month = yearMonthText(value);
  return month === DASH ? DASH : `${month}분`;
}

/**
 * 가장 최근 날짜 — 화면에서 해를 뺄지 정하는 기준(relativeTo). 날짜가 하나도 없으면 null.
 * @param {Array<unknown>} values
 */
export function newestDate(values) {
  const days = values.map(dayOf).filter((day) => day !== null);
  return days.length ? days.reduce((a, b) => (a > b ? a : b)) : null;
}

/** 금리 "3.89%". @param {unknown} value */
export function rateText(value) {
  return finite(value) ? `${value.toFixed(2)}%` : DASH;
}

/** 목표 범위 "4.00~4.25%". @param {unknown} lower @param {unknown} upper */
export function rangeText(lower, upper) {
  return finite(lower) && finite(upper) ? `${lower.toFixed(2)}~${upper.toFixed(2)}%` : DASH;
}

/** 범위가 움직인 폭에 부호: 0.25 → "+0.25%p", −0.25 → "−0.25%p"(참 마이너스). @param {unknown} delta */
export function deltaText(delta) {
  if (!finite(delta)) return DASH;
  const text = Math.abs(delta).toFixed(2);
  if (Number(text) === 0) return `${text}%p`;
  return `${delta > 0 ? "+" : MINUS}${text}%p`;
}

/**
 * @typedef {{ date: string, delta: number, lower_before: number, upper_before: number }} PolicyChange
 * @typedef {{ lower: number, upper: number, as_of: string, last_change: PolicyChange | null }} PolicyTarget
 * @typedef {{ date: string, lower: number, upper: number, effective: number | null }} PolicyPoint
 * @typedef {{
 *   target?: PolicyTarget | null,
 *   effective?: { value: number, date: string } | null,
 *   monthly?: { value: number, month: string } | null,
 *   history?: PolicyPoint[],
 *   missing?: string[],
 * }} PolicyRate
 * @typedef {{ kind: "target" | "monthly", label: string, value: string, lines: string[] }} PolicyTile
 */

/**
 * 목표 범위 — 상단·하단이 모두 숫자일 때만. 다른 경로(옛 서버의 404, 스모크의 `{}`)에서는 null.
 * @param {PolicyRate | null | undefined} policy
 * @returns {PolicyTarget | null}
 */
export function policyTarget(policy) {
  const target = policy?.target;
  return target && finite(target.lower) && finite(target.upper) ? target : null;
}

/**
 * 목표 범위가 효력을 가진 날부터의 변화: "12월 10일부터 +0.25%p". 바뀐 적이 없으면 "12월 10일 기준".
 * FRED의 날짜는 새 범위가 적용된 첫날이다(FOMC 결정 다음 날) — 회의 날짜로 쓰지 않는다.
 * @param {PolicyTarget} target @param {string | null | undefined} [relativeTo]
 */
export function targetChangeText(target, relativeTo) {
  const change = target.last_change;
  if (change && dayOf(change.date) && finite(change.delta)) {
    return `${dayText(change.date, relativeTo)}부터 ${deltaText(change.delta)}`;
  }
  return `${dayText(target.as_of, relativeTo)} 기준`;
}

/**
 * 정책금리 타일. 목표 범위가 있으면 '연준 목표 범위'와 바뀐 날·폭, 실효금리. 없으면 실효금리 월평균을 이름 그대로
 * 보여 준다 — 월평균은 다음 달 초에 나와 결정이 한두 달 늦게 보이므로 '정책 금리'라고 부르지 않는다.
 * @param {PolicyRate | null | undefined} policy  GET /regime/policy-rate — 불러오는 중이거나 실패면 undefined
 * @param {{ base_date: string, value: number } | null | undefined} fedfunds  /regime/data의 FEDFUNDS 마지막 관측(대체)
 * @param {string | null | undefined} [relativeTo]
 * @returns {PolicyTile}
 */
export function policyTile(policy, fedfunds, relativeTo) {
  const target = policyTarget(policy);
  const effective = policy?.effective && finite(policy.effective.value) ? policy.effective : null;
  const fromApi = policy?.monthly && finite(policy.monthly.value) ? policy.monthly : null;
  const monthly =
    fromApi ?? (fedfunds && finite(fedfunds.value) ? { value: fedfunds.value, month: monthOf(fedfunds.base_date) } : null);
  if (target) {
    const lines = [`${targetChangeText(target, relativeTo)} · FRED`];
    if (effective) lines.push(`실효금리 ${rateText(effective.value)} (${dayText(effective.date, relativeTo)})`);
    else if (monthly) lines.push(`실효금리 ${monthNameText(monthly.month, relativeTo)} 평균 ${rateText(monthly.value)}`);
    return { kind: "target", label: "연준 목표 범위", value: rangeText(target.lower, target.upper), lines };
  }
  return {
    kind: "monthly",
    label: "실효 연방기금금리 (월평균)",
    value: monthly ? rateText(monthly.value) : DASH,
    lines: [
      monthly && monthOf(monthly.month)
        ? `${monthNameText(monthly.month, relativeTo)} 평균 · 다음 달 초 발표 · FRED`
        : "기준월 미확인 · FRED",
    ],
  };
}

/**
 * @typedef {{ date: string, lower: number, upper: number, range: [number, number], effective: number | null }} PolicyChartPoint
 */

/**
 * 차트 점 — range는 계단 띠(recharts 범위 영역)의 [하단, 상단]. 날짜나 범위가 빠진 점은 버린다.
 * @param {unknown} history
 * @returns {PolicyChartPoint[]}
 */
export function policyChartData(history) {
  if (!Array.isArray(history)) return [];
  /** @type {PolicyChartPoint[]} */
  const points = [];
  for (const point of history) {
    const date = dayOf(point?.date);
    if (!date || !finite(point.lower) || !finite(point.upper)) continue;
    points.push({
      date,
      lower: point.lower,
      upper: point.upper,
      range: [point.lower, point.upper],
      effective: finite(point.effective) ? point.effective : null,
    });
  }
  return points;
}

/**
 * x축 눈금 — 해가 바뀐 뒤 첫 점의 날짜. 맨 앞 점은 해의 중간에서 시작할 수 있어 넣지 않는다.
 * @param {string[]} dates
 */
export function yearStarts(dates) {
  return dates.filter((date, index) => index > 0 && date.slice(0, 4) !== dates[index - 1].slice(0, 4));
}

/**
 * 실효금리가 없는 점의 사유: 일간 실효금리의 마지막 관측보다 뒤면 "발표 전", 아니면 "자료 없음".
 * @param {string} date @param {PolicyRate["effective"]} effective
 */
export function missingEffectiveText(date, effective) {
  const last = dayOf(effective?.date);
  return last && date > last ? "발표 전" : "자료 없음";
}

/**
 * 표 보기 행 — 최근 주가 먼저. change는 직전 점보다 상단이 바뀐 폭("+0.25%p"), 같으면 "".
 * @param {PolicyChartPoint[]} points
 */
export function policyTableRows(points) {
  return points
    .map((point, index) => {
      const before = index > 0 ? points[index - 1] : null;
      const moved = before !== null && Math.abs(point.upper - before.upper) > 1e-9;
      return {
        date: point.date,
        day: fullDayText(point.date),
        range: rangeText(point.lower, point.upper),
        effective: rateText(point.effective),
        change: moved && before ? deltaText(point.upper - before.upper) : "",
      };
    })
    .reverse();
}

/**
 * 차트의 글 요약(스크린 리더용 desc): 기간, 지금 범위와 바뀐 날, 실효금리.
 * @param {PolicyRate} policy @param {PolicyChartPoint[]} points @param {string | null | undefined} [relativeTo]
 */
export function policySummary(policy, points, relativeTo) {
  const target = policyTarget(policy);
  if (!target || points.length === 0) return "";
  const span = `${fullDayText(points[0].date)}부터 ${fullDayText(points[points.length - 1].date)}까지 주간 값입니다.`;
  const now = `지금 목표 범위는 ${rangeText(target.lower, target.upper)}(${targetChangeText(target, relativeTo)})입니다.`;
  const effective = policy.effective && finite(policy.effective.value)
    ? ` 실효금리는 ${rateText(policy.effective.value)}(${dayText(policy.effective.date, relativeTo)})입니다.`
    : "";
  return `${span} ${now}${effective}`;
}
