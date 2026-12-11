// Synthetic UI fixture for GET /insight/index-position (design spec 2026-12-11 index-stock-position §1). Every number
// here is generated, not observed; index names follow the exchange's naming for realistic widths only. The report
// covers what the real one may not show at once: the same sector name in two markets, a short sample in three groups,
// a sector launched less than a year ago (no '1 year ago'), a sector launched within ten years ('2021년 발표부터'), an
// index at its window high, a group with one index, and the sectors tab listing only some of the sectors.

export const AS_OF = "2026-12-10";
const TEN_YEARS_BACK = "2016-12-10";
const YEAR_BACK = "2025-12-10";

const round = (value, digits) => Math.round(value * 10 ** digits) / 10 ** digits;
const sig4 = (value) => Number(value.toPrecision(4));
const days = (from, to) => (Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86400000;
const monthKey = (iso) => iso.slice(0, 7);
function monthsBetween(start, end) {
  const [y0, m0] = start.split("-").map(Number);
  const [y1, m1] = end.split("-").map(Number);
  return (y1 - y0) * 12 + (m1 - m0) + 1;
}
function addMonths(month, count) {
  const [year, value] = month.split("-").map(Number);
  const total = year * 12 + value - 1 + count;
  return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, "0")}`;
}

// [code, name, market, group, launch, close, pctile (null = short), chg_1y, from_high, range52]
const SPEC = [
  ["1001", "코스피", "KOSPI", "market", "1983-01-04", 2610.35, 91.7, 0.184, -0.031, 0.86],
  ["2001", "코스닥", "KOSDAQ", "market", "1997-01-03", 742.18, 36.4, -0.062, -0.412, 0.21],
  ["1028", "코스피 200", "KOSPI", "market", "1994-06-15", 352.61, 90.6, 0.192, -0.027, 0.88],
  ["5300", "KRX TMI", "KRX", "market", "2025-03-17", 1532.4, null, 0.124, -0.048, 0.74],
  ["1002", "코스피 대형주", "KOSPI", "size", "2003-02-17", 2511.2, 89.2, 0.201, -0.022, 0.9],
  ["2004", "코스닥 소형주", "KOSDAQ", "size", "2003-02-17", 1890.75, 9.6, -0.143, -0.388, 0.12],
  ["1013", "전기전자", "KOSPI", "kospi", "1980-01-04", 48123.45, 97.3, 0.312, 0, 1],
  ["1008", "화학", "KOSPI", "kospi", "1980-01-04", 4120.66, 11.8, -0.087, -0.452, 0.28],
  ["1027", "제조", "KOSPI", "kospi", "1980-01-04", 6380.2, 88.4, 0.221, -0.025, 0.87],
  ["1045", "부동산", "KOSPI", "kospi", "2026-03-02", 1012.3, null, null, -0.054, 0.62],
  ["2065", "화학", "KOSDAQ", "kosdaq", "1997-01-03", 3010.05, 3.2, -0.236, -0.584, 0.05],
  ["2026", "기계·장비", "KOSDAQ", "kosdaq", "1997-01-03", 2210.4, 90.5, 0.274, -0.041, 0.8],
  ["2030", "전기전자", "KOSDAQ", "kosdaq", "1997-01-03", 3644.9, 73.2, 0.083, -0.157, 0.66],
  ["1155", "코스피 200 정보기술", "KOSPI", "k200", "2011-04-01", 2950.8, 95.8, 0.41, -0.012, 0.95],
  ["5044", "KRX 반도체", "KRX", "krx", "2006-01-23", 5321.7, 86.9, 0.388, -0.033, 0.84],
  ["5049", "KRX K콘텐츠", "KRX", "krx", "2021-05-24", 612.3, 2.7, -0.198, -0.553, 0.03],
  ["5412", "KRX 2차전지 TOP 10 지수", "테마", "theme", "2020-09-07", 2410.9, 15.1, -0.122, -0.611, 0.22],
  ["5480", "KRX 조선 TOP10 지수", "테마", "theme", "2025-06-30", 1387.6, null, 0.512, -0.06, 0.81],
  ["2203", "코스닥 150 정보기술", "KOSDAQ", "other", "2015-07-13", 1876.2, 92.2, 0.153, -0.044, 0.79],
];

const MARKET_WORD = { KOSPI: "코스피", KOSDAQ: "코스닥" };
const displayName = (name, market) =>
  MARKET_WORD[market] && !name.startsWith(MARKET_WORD[market]) ? `${MARKET_WORD[market]} ${name}` : name;

/** Month-end closes from the window's first month to as-of: a drift from `first` to `close` with a wiggle. */
function series(index, start, first, close, high) {
  const count = monthsBetween(monthKey(start), monthKey(AS_OF));
  return Array.from({ length: count }, (_, i) => {
    if (i === count - 1) return close;
    const t = count > 1 ? i / (count - 1) : 1;
    const value = first + (close - first) * t + 0.12 * close * Math.sin(index + i * 0.45) * (1 - t);
    return Math.min(value, high * 0.995);
  });
}

function rowOf([code, name, market, group, launch, close, pctile, chg1y, fromHigh, range52], index) {
  const sinceLaunch = launch > TEN_YEARS_BACK;
  const start = sinceLaunch ? launch : TEN_YEARS_BACK;
  const years = round(days(start, AS_OF) / 365.25, 1);
  const short = pctile === null;
  const high = round(close / (1 + fromHigh), 2);
  const first = round(close / (1.1 + 0.25 * Math.sin(index)), 2);
  const values = series(index, start, first, close, high);
  const monthly = values.slice(0, -1);
  const peak = monthly.length ? monthly.indexOf(Math.max(...monthly)) : 0;
  const trough = values.indexOf(Math.min(...values));
  const low = round(Math.min(...values) * 0.985, 2);
  const startMonth = monthKey(start);
  const sorted = [...values].sort((a, b) => a - b);
  const mean = values.reduce((sum, value) => sum + value, 0) / values.length;
  const median = sorted[Math.floor(sorted.length / 2)];
  const yearAgo = launch > YEAR_BACK || chg1y === null ? null : round(close / (1 + chg1y), 2);
  const span = close * 0.4; // 52-week low to high
  const low52 = round(close - range52 * span, 2);
  // A day inside month `index` of the window, never before the window's first day.
  const dayIn = (index, day) => (index === 0 ? start : `${addMonths(startMonth, index)}-${day}`);
  return {
    code,
    name,
    display_name: displayName(name, market),
    market,
    group,
    launch,
    close,
    window_start: start,
    since_launch: sinceLaunch,
    cut: sinceLaunch,
    years,
    sessions: Math.round(years * 245),
    short,
    pctile,
    mean: short ? null : round(mean, 2),
    median: short ? null : round(median, 2),
    p05: short ? null : round(sorted[Math.floor(sorted.length * 0.05)], 2),
    vs_mean: short ? null : round(close / mean - 1, 6),
    first,
    first_date: start,
    chg_window: round(close / first - 1, 6),
    high: fromHigh === 0 ? close : high,
    high_date: fromHigh === 0 ? AS_OF : dayIn(peak, "14"),
    low,
    low_date: dayIn(trough === values.length - 1 ? Math.max(0, trough - 1) : trough, "13"),
    from_high: fromHigh,
    year_ago_date: yearAgo === null ? null : YEAR_BACK,
    year_ago: yearAgo,
    chg_1y: yearAgo === null ? null : chg1y,
    range52,
    range52_low: low52,
    range52_high: round(low52 + span, 2),
    range52_since_launch: launch > "2025-12-11",
    spark: { start: startMonth, values: values.map(sig4) },
  };
}

export const ROWS = SPEC.map(rowOf);

const GROUP_SPEC = [
  ["market", "시장", "시장 지수", true, "시장 대표 지수",
    "시장 지수 3개 중 2개가 10년 범위 상위 20%에 있습니다. 하위 20%에 있는 지수는 없습니다."],
  ["size", "규모", "규모 지수", false, "대형·중형·소형 지수",
    "규모 지수 2개 중 1개가 10년 범위 상위 20%에 있습니다. 하위 20%는 코스닥 소형주 1개입니다."],
  ["kospi", "코스피 업종", "코스피 업종", true, "코스피 시장의 업종 지수",
    "코스피 업종 3개 중 2개가 10년 범위 상위 20%에 있습니다. 하위 20%는 화학 1개입니다."],
  ["kosdaq", "코스닥 업종", "코스닥 업종", true, "코스닥 시장의 업종 지수",
    "코스닥 업종 3개 중 1개가 10년 범위 상위 20%에 있습니다. 하위 20%는 화학 1개입니다."],
  ["k200", "코스피 200 섹터", "코스피 200 섹터", false, "코스피 200 섹터 지수",
    "코스피 200 섹터 1개 중 1개가 10년 범위 상위 20%에 있습니다. 하위 20%에 있는 지수는 없습니다."],
  ["krx", "KRX 업종", "KRX 업종", false, "KRX 업종 지수",
    "KRX 업종 2개 중 1개가 10년 범위 상위 20%에 있습니다. 하위 20%는 KRX K콘텐츠 1개입니다."],
  ["theme", "테마", "테마 지수", false, "거래소가 테마로 분류한 지수",
    "테마 지수 1개 중 10년 범위 상위 20%에 있는 지수는 없습니다. 하위 20%는 KRX 2차전지 TOP 10 지수 1개입니다."],
  ["other", "기타", "기타 지수", false, "위 규칙에 맞지 않는 지수",
    "기타 지수 1개 중 1개가 10년 범위 상위 20%에 있습니다. 하위 20%에 있는 지수는 없습니다."],
];

export const GROUPS = GROUP_SPEC.map(([id, label, noun, isDefault, rule, sentence]) => {
  const members = ROWS.filter((row) => row.group === id);
  return {
    id, label, noun, default: isDefault, rule, sentence,
    count: members.length,
    short: members.filter((row) => row.short).length,
    top: members.filter((row) => row.pctile !== null && row.pctile > 50 && Math.round(100 - row.pctile) <= 20).length,
    bottom: members.filter((row) => row.pctile !== null && row.pctile < 50 && Math.round(row.pctile) <= 20).length,
  };
});

export const EXCLUDED = [
  { code: "9001", name: "단일 종목 예시 지수", market: "KRX", reason: "single_stock" },
  { code: "9002", name: "혼합 예시 지수", market: "테마", reason: "mixed" },
];

export const METHOD_NOTES = [
  "창은 max(발표일, 기준일 − 10년)부터 기준일까지의 거래일입니다. 발표일 전 시세는 어디에도 쓰지 않습니다.",
  "10년 중 위치는 창 안 거래일 가운데 종가가 오늘 종가와 같거나 낮았던 날의 비율입니다(오늘 포함).",
  "KRX 지수는 모두 가격 지수라 배당이 빠져 있습니다.",
];

/** Sectors the sectors tab lists (GET /insight/groups?kind=sector): KOSDAQ has no 전기·전자, KOSPI no 제조. */
export const SECTOR_TAB = {
  KOSPI: [{ id: "전기·전자", name: "전기·전자" }, { id: "화학", name: "화학" }, { id: "부동산", name: "부동산" }],
  KOSDAQ: [{ id: "화학", name: "화학" }, { id: "기계·장비", name: "기계·장비" }],
};

export function reportFor() {
  return {
    as_of: AS_OF,
    data_state: { status: "confirmed", source: "KRX", cadence: "매일 21시" },
    groups: GROUPS,
    rows: ROWS,
    excluded: EXCLUDED,
    coverage: {
      master: ROWS.length + EXCLUDED.length,
      master_asof: AS_OF,
      shown: ROWS.length,
      excluded: { mixed: 1, single_stock: 1, no_constituents: 0, no_launch: 0, no_price: 0 },
      short: ROWS.filter((row) => row.short).length,
      cut_before_launch: ROWS.filter((row) => row.cut).length,
      prices_without_master: 0,
      invalid_closes: 0,
    },
    method: {
      window_years: 10,
      min_years: 3,
      year_ago_days: 365,
      range_weeks: 52,
      edge: 20,
      exclusions: [
        { id: "mixed", label: "혼합 지수" },
        { id: "single_stock", label: "단일 종목 지수" },
        { id: "no_constituents", label: "구성 종목 없는 지수" },
        { id: "no_launch", label: "발표일 없는 지수" },
        { id: "no_price", label: "기준일 종가 없는 지수" },
      ],
      notes: METHOD_NOTES,
    },
  };
}
