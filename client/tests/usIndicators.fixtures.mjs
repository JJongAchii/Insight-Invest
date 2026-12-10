// 가상 응답 — 미국 경제 지표 탭(/regime/info · /regime/data · /regime/policy-rate). 값과 이력은 만든 것이고 FRED 관측이
// 아니다. 마지막 상태만 결함 보고의 장면을 따른다: 목표 범위 3.75~4.00%에서 4.00~4.25%로(새 범위는 12월 10일부터), 일간
// 실효금리 3.89%(12월 8일), 월평균 3.88%(11월분). /regime/data는 서버처럼 날짜를 ISO 시각("2026-12-08T00:00:00")으로 보낸다.

/** "YYYY-MM-DD" + n일. */
function addDays(day, n) {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + n);
  return date.toISOString().slice(0, 10);
}

/** from부터 to까지(둘 다 포함) 매일. */
function days(from, to) {
  const out = [];
  for (let day = from; day <= to; day = addDays(day, 1)) out.push(day);
  return out;
}

/** from부터 to까지(둘 다 포함) 매달 1일. */
function months(from, to) {
  const out = [];
  let [year, month] = from.split("-").map(Number);
  for (;;) {
    const day = `${year}-${String(month).padStart(2, "0")}-01`;
    if (day > to) return out;
    out.push(day);
    month += 1;
    if (month > 12) [year, month] = [year + 1, 1];
  }
}

const iso = (day) => `${day}T00:00:00`;
const round2 = (value) => Math.round(value * 100) / 100;

// 서버 카탈로그(datastore/catalog.py)의 영어 설명 — 화면은 이 글을 쓰지 않아야 한다.
export const ENGLISH = {
  USRECD: "Recession Indicators",
  T10Y2Y: "Interest Rate Spread(10Y-2Y)",
  UNRATE: "Unemployment Rate",
  PAYEMS: "All Employees(Nonfarm)",
  FEDFUNDS: "Fed Interest Rate",
  CPIAUCSL: "Consumer Price Index",
};

/** GET /regime/info */
export function macroInfo() {
  return Object.entries(ENGLISH).map(([fred, description], index) => ({ macro_id: index + 1, fred, description }));
}

// 목표 범위 상단의 가상 계단(효력일 → 상단). 하단 = 상단 − 0.25. 마지막 두 칸만 결함 보고의 장면이다.
const UPPER_STEPS = [
  ["2019-01-01", 1.5],
  ["2020-03-19", 0.25],
  ["2022-06-16", 1.25],
  ["2022-11-10", 2.75],
  ["2023-05-11", 4.5],
  ["2024-10-03", 4.75],
  ["2025-06-12", 4.5],
  ["2025-12-11", 4.25],
  ["2026-09-17", 4.0],
];
export const CHANGE_DAY = "2026-12-10";
export const TARGET_AS_OF = "2026-12-10";
export const DFF_LAST = "2026-12-08";

function upperOn(day, steps) {
  let value = null;
  for (const [from, upper] of steps) if (from <= day) value = upper;
  return value;
}

/** 일간 실효금리(가상): 하단 + 0.14%p. */
const effectiveOn = (day, steps) => round2(upperOn(day, steps) - 0.25 + 0.14);

/** GET /regime/data — USRECD·T10Y2Y는 일간, 나머지는 월간(그달 1일). CPIAUCSL은 서버처럼 전년동월 대비 비율이다. */
export function macroData() {
  const rows = [];
  const push = (macroId, day, value) => rows.push({ macro_id: macroId, base_date: iso(day), value });
  for (const day of days("2019-01-01", "2026-12-06")) push(1, day, day >= "2020-03-01" && day <= "2020-04-30" ? 1 : 0);
  days("2019-01-02", "2026-12-08").forEach((day, index) => push(2, day, round2(0.25 + 0.6 * Math.sin(index / 260))));
  months("2019-01-01", "2026-11-01").forEach((day, index) => push(3, day, round2(4 + 0.8 * Math.exp(-((index - 16) ** 2) / 6))));
  months("2019-01-01", "2026-11-01").forEach((day, index) => push(4, day, 150000 + index * 125));
  for (const day of months("2019-01-01", "2026-11-01")) push(5, day, day >= "2026-10-01" ? 3.88 : effectiveOn(addDays(day, 14), UPPER_STEPS));
  months("2019-01-01", "2026-10-01").forEach((day, index) => push(6, day, Math.round((0.022 + 0.012 * Math.sin(index / 9)) * 10000) / 10000));
  return rows;
}

/** 목표 범위의 마지막 관측일에서 5년 전까지의 금요일 + 마지막 관측일 — 서버 module/policy_rate.py _history와 같은 날짜. */
function historyDays() {
  const out = [];
  let day = "2021-12-10"; // 2026-12-10에서 5년 전 이후 첫 금요일
  while (day < TARGET_AS_OF) {
    out.push(day);
    day = addDays(day, 7);
  }
  out.push(TARGET_AS_OF);
  return out;
}

/**
 * GET /regime/policy-rate. mode: target(인상) · cut(인하) · noDff(일간 실효금리만 없음) · before(목표 범위가 레이크에 없음,
 * 지금 운영의 상태) · error(503) · absent(옛 서버의 404).
 */
export function policyRate(mode = "target") {
  if (mode === "error") return { __status: 503, detail: "Synthetic failure" };
  if (mode === "absent") return { __status: 404, detail: "Not Found" };
  const monthly = { value: 3.88, month: "2026-11" };
  if (mode === "before") {
    return { target: null, effective: null, monthly, history: [], missing: ["DFEDTARU", "DFEDTARL", "DFF"] };
  }
  const last = mode === "cut" ? 3.75 : 4.25;
  const steps = [...UPPER_STEPS, [CHANGE_DAY, last]];
  const history = historyDays().map((day) => {
    const upper = upperOn(day, steps);
    return { date: day, lower: upper - 0.25, upper, effective: day <= DFF_LAST && mode !== "noDff" ? effectiveOn(day, steps) : null };
  });
  return {
    target: {
      lower: last - 0.25,
      upper: last,
      as_of: TARGET_AS_OF,
      last_change: { date: CHANGE_DAY, delta: round2(last - 4.0), lower_before: 3.75, upper_before: 4.0 },
    },
    effective: mode === "noDff" ? null : { value: effectiveOn(DFF_LAST, steps), date: DFF_LAST },
    monthly,
    history,
    missing: mode === "noDff" ? ["DFF"] : [],
  };
}
