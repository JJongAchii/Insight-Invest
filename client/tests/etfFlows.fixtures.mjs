// Synthetic UI fixture for GET /insight/etf-flows (design spec 2026-12-10 kr-etf-weekly-flows §5–§7). Every number
// here is generated, not observed; ETF names are real listings for realistic widths only. The report covers what the
// real one may not show: an outflow report week, a bucket whose percentile has too short a history, a flat week, a
// leverage group without listed ETFs, a listing and a delisting among the top ETFs, and a maturity next year.
// It is consistent with itself the way a built report is: the chart's last 13 bars are the bucket sparks summed,
// the totals are the bucket sums, the 52 bars add up to the 52-week total, and every sentence follows the §5 rules.

export const AS_OF = "2026-12-09";
const DAY = 86400000;

const iso = (time) => new Date(time).toISOString().slice(0, 10);
const eok = (value) => Math.round(value / 1e8) * 1e8; // whole 억, as the screen rounds
const sum = (values) => values.reduce((a, b) => a + b, 0);
/** Signed run at the end of a series (flows_brief.latest_streak): +3 = three inflow weeks, 0 after a flat week. */
export function streakOf(values) {
  const sign = Math.sign(values.at(-1) ?? 0);
  if (sign === 0) return 0;
  let run = 0;
  for (let i = values.length - 1; i >= 0 && Math.sign(values[i]) === sign; i -= 1) run += 1;
  return sign * run;
}

/** The 52 finished weeks, oldest first, ending with the report week (Monday 11-30 to Friday 12-04). */
const WEEKS = Array.from({ length: 52 }, (_, i) => {
  const friday = Date.parse("2026-12-04T00:00:00Z") - (51 - i) * 7 * DAY;
  return { start: iso(friday - 4 * DAY), end: iso(friday), sessions: 5 };
});

// [id, label, w1, streak, prior run before the streak, w52, ratio, pctile, sample, ETFs, net assets] in the fixed
// reading order. Only 레버리지 turned after a run of 4 or more, so it alone gets a reversal sentence.
const BUCKETS = [
  ["equity_kr_broad", "국내 주식 · 시장 대표", -3.87e11, -4, 2, 2.41e13, -0.00521, 18.4, 776, 89, 7.42e13],
  ["equity_kr_theme", "국내 주식 · 업종·테마", -1.12e11, -1, 2, 2.62e13, -0.00163, 31.0, 776, 318, 6.87e13],
  ["equity_foreign", "해외 주식", 1.98e11, 12, 1, 3.96e13, 0.00161, 61.7, 776, 384, 1.229e14],
  ["bond_kr", "국내 채권", -6.4e10, -3, 1, 1.9e12, -0.00272, 35.2, 776, 86, 2.35e13],
  ["bond_foreign", "해외 채권", 1.7e10, 1, 1, -1.4e12, 0.00266, 57.0, 379, 30, 6.4e12],
  ["money", "금리·단기자금", 2.14e11, 2, 3, 4.4e12, 0.00351, 66.1, 769, 60, 6.12e13],
  ["mixed", "혼합·자산배분", -2.9e10, -1, 3, 1.21e13, -0.0015, 22.5, 536, 84, 1.93e13],
  ["commodity", "원자재", -5.1e10, -5, 1, 1.8e12, -0.0087, 15.8, 774, 25, 5.8e12],
  ["reit", "리츠·부동산", 0, 0, 0, 6.1e11, 0, 47.0, 376, 13, 2.2e12],
  ["currency", "통화", -3e8, -1, 1, -2e9, -0.0023, null, 40, 3, 1.3e11],
  ["leverage", "레버리지", -1.65e11, -1, 7, 1.63e13, -0.01138, 28.3, 776, 62, 1.45e13],
  ["inverse", "인버스", 3.33e10, 1, 2, 1.9e12, 0.01148, 70.4, 776, 40, 2.9e12],
];

/** 13 weekly flows ending in w1: the streak, then the opposite run before it, then alternating weeks. */
function sparkOf(index, w1, streak, prior) {
  const size = Math.max(Math.abs(w1), 2e10);
  const sign = Math.sign(streak) || 1;
  const run = Math.abs(streak);
  return Array.from({ length: 13 }, (_, k) => {
    if (k === 12) return w1;
    const back = 12 - k; // weeks before the report week
    const magnitude = eok(size * (0.55 + 0.4 * Math.abs(Math.sin(index * 1.3 + k * 0.7))));
    if (back < run) return sign * magnitude;
    if (back < run + prior) return -sign * magnitude;
    return (back - run - prior) % 2 === 0 ? sign * magnitude : -sign * magnitude;
  });
}

const buckets = BUCKETS.map(([id, label, w1, streak, prior, w52, ratio, pctile, sample, etfs, aum], index) => {
  const spark = sparkOf(index, w1, streak, prior);
  return { id, label, etfs, aum, w1, w4: sum(spark.slice(-4)), w13: sum(spark), w52, ratio, pctile, sample, streak, spark };
});

const total = (key) => sum(buckets.map((row) => row[key]));
const W1 = total("w1");
const W4 = total("w4");
const W13 = total("w13");
const W52 = total("w52");
const AUM = total("aum");
const AUM_1Y = 2.711e14;

// The last 13 bars are the bucket weeks summed; the 39 before them follow a smooth inflow pattern with a few outflow
// weeks, scaled so all 52 bars add up to the 52-week total.
const recent = Array.from({ length: 13 }, (_, k) => sum(buckets.map((row) => row.spark[k])));
const pattern = Array.from({ length: 39 }, (_, i) => 1 + 0.8 * Math.sin(i * 0.42) + 0.5 * Math.cos(i * 1.9));
const scale = (W52 - W13) / sum(pattern);
const earlier = pattern.map((value) => eok(value * scale));
earlier[20] += W52 - W13 - sum(earlier); // rounding residue
const FLOWS = [...earlier, ...recent];

export const PARTIAL = { start: "2026-12-07", end: "2026-12-09", sessions: 3, flow: 2.15e11 };

const TOP = {
  inflow: [
    ["0091P0", "TIGER 미국S&P500", "equity_foreign", 1.62e11, 0.0119, 4.1e11, 12, null],
    ["0101Q0", "KODEX 머니마켓액티브", "money", 1.41e11, 0.0213, 2.9e11, 2, null],
    ["0273T0", "TIGER 미국3개지수액티브", "equity_foreign", 1.18e11, null, 1.18e11, 1, "listing"],
    ["0114B0", "KODEX CD1년금리플러스액티브(합성)", "money", 9.6e10, 0.0094, 1.7e11, 3, null],
    ["0143C0", "ACE 미국나스닥100", "equity_foreign", 7.4e10, 0.0061, 2.3e11, 5, null],
    ["0165D0", "RISE 미국S&P500엔화노출(합성 H)", "equity_foreign", 5.9e10, 0.0348, 9.1e10, 4, null],
    ["0172E0", "TIGER 코리아배당다우존스위클리커버드콜", "equity_kr_theme", 4.4e10, 0.0127, 6.6e10, 2, null],
    ["0188F0", "KODEX 200선물인버스2X", "inverse", 3.9e10, 0.0412, -2.2e10, 1, null],
    ["0199G0", "ACE KRX금현물", "commodity", 2.8e10, 0.0081, -4.4e10, 1, null],
    ["0205H0", "SOL 미국30년국채액티브(H)", "bond_foreign", 2.1e10, 0.0187, 3.3e10, 1, null],
  ],
  outflow: [
    ["0211J0", "KODEX 200", "equity_kr_broad", -2.46e11, -0.0198, -5.2e11, -4, null],
    ["0222K0", "KODEX 레버리지", "leverage", -1.31e11, -0.0307, 6.4e10, -1, null],
    ["0233L0", "HK 26-11 회사채(AA-이상)액티브", "bond_kr", -9.2e10, -1.0, -9.6e10, -2, "delisting"],
    ["0244M0", "TIGER 200", "equity_kr_broad", -8.8e10, -0.0141, -1.9e11, -3, null],
    ["0255N0", "KODEX 반도체", "equity_kr_theme", -6.1e10, -0.0233, -1.1e11, -2, null],
    ["0266P0", "RISE 머니마켓액티브", "money", -5.7e10, -0.0172, 3.1e10, -1, null],
    ["0277Q0", "KODEX WTI원유선물(H)", "commodity", -3.9e10, -0.0461, -8.8e10, -5, null],
    ["0288R0", "TIGER 2차전지테마", "equity_kr_theme", -3.4e10, -0.0129, -7.5e10, -3, null],
    ["0299S0", "KODEX 혼합자산배분TDF2040액티브", "mixed", -2.6e10, -0.0098, -2.9e10, -1, null],
    ["0300T0", "PLUS 고배당주", "equity_kr_theme", -2.2e10, -0.0076, -4.1e10, -2, null],
  ],
};
const top = Object.fromEntries(Object.entries(TOP).map(([side, rows]) => [
  side,
  rows.map(([ticker, name, bucket, w1, ratio, w4, streak, event]) => ({ ticker, name, bucket, w1, ratio, w4, streak, event })),
]));

// A group with no listed ETF comes out as the builder writes it: zeros, no peak and no examples.
const GROUPS = [
  ["k200_lev", "코스피200 레버리지", 8, 4.15e12, -1.04e11, 2.2e11, 9.1e11, -2, -0.142, "2025-12-19", ["KODEX 레버리지", "TIGER 레버리지"]],
  ["kq150_lev", "코스닥150 레버리지", 5, 3.31e12, -4.1e10, 5.6e11, 8.8e11, -1, -0.051, "2026-11-26", ["KODEX 코스닥150레버리지", "TIGER 코스닥150레버리지"]],
  ["single_lev", "단일종목 레버리지", 0, 0, 0, 0, 0, 0, null, null, []],
  ["other_lev", "업종·해외 레버리지", 49, 7.04e12, -2e10, 1.9e11, 7.2e11, -1, -0.024, "2026-11-30", ["KODEX 2차전지산업레버리지", "TIGER 미국나스닥100레버리지(합성)"]],
  ["k200_inv", "코스피200 인버스", 6, 8.1e11, 2.4e10, -1.7e10, -1.2e11, 1, -0.312, "2026-06-24", ["KODEX 인버스", "TIGER 인버스"]],
  ["k200_inv2x", "코스피200 인버스2X", 5, 8.7e11, 3.9e10, -1.3e11, -1.6e11, 2, -0.276, "2026-06-25", ["KODEX 200선물인버스2X", "TIGER 200선물인버스2X"]],
  ["kq150_inv", "코스닥150 인버스", 4, 1.8e11, 1.2e10, 2.9e10, 5.1e10, 1, -0.351, "2026-03-12", ["KODEX 코스닥150선물인버스", "TIGER 코스닥150선물인버스"]],
  ["other_inv", "그 밖의 인버스(채권·달러·원유·해외·단일종목)", 25, 9.1e11, -4.2e10, -6.1e10, 5.5e10, -1, -0.298, "2026-06-25", ["KODEX 미국달러선물인버스2X", "KODEX WTI원유선물인버스(H)"]],
];
const leverage = GROUPS.map(([id, label, etfs, aum, w1, w4, w13, streak, peak_change, peak_date, examples]) => ({
  id, label, etfs, aum, w1, w4, w13, streak, peak_change, peak_date, examples,
}));

// §5 sentences for the numbers above. Inflow leader 금리·단기자금 (2 weeks) gets no streak sentence; outflow leader
// 시장 대표 (4 weeks) does. The leverage sentence compares the groups of 1,000억 or more.
export const HEADLINE = "지난주(11월 30일~12월 4일) 국내 ETF에서 −3,460억 순유출. 금리·단기자금 +2,140억, 국내 주식 · 시장 대표 −3,870억.";
export const STREAKS = ["국내 주식 · 시장 대표는 4주 연속 유출입니다."];
export const REVERSALS = ["레버리지가 7주 연속 유입 뒤 유출로 돌았습니다."];
export const LEVERAGE_SENTENCE = "코스닥150 인버스는 좌수가 52주 고점(3월 12일)보다 35.1% 적고, 업종·해외 레버리지는 고점 근처(−2.4%)입니다.";

/**
 * The report as the API returns it. `friday`: the data ends on the report week's Friday, so there is no week in
 * progress and the report week reads '이번 주'.
 */
export function reportFor(mode = "normal") {
  const friday = mode === "friday";
  const weekly = WEEKS.map((week, i) => ({ ...week, flow: FLOWS[i], provisional: false }));
  return structuredClone({
    as_of: friday ? "2026-12-04" : AS_OF,
    week: { ...WEEKS[51], word: friday ? "이번 주" : "지난주" },
    partial: friday ? null : PARTIAL,
    data_state: { status: "confirmed", source: "KRX", cadence: "매일 21시" },
    total: {
      w1: W1,
      w4: W4,
      w13: W13,
      w52: W52,
      ratio: { w1: -0.000873, w4: -0.0014, w13: 0.00339 },
      pctile: { w1: 12.3, w4: 21.6, w13: 30.2 },
      sample: { w1: 776, w4: 773, w13: 764 },
      streak: streakOf(FLOWS),
      aum: AUM,
      aum_1y: AUM_1Y,
      aum_1y_date: "2025-12-05",
      price_effect: AUM - AUM_1Y - W52,
    },
    weekly: friday ? weekly : [...weekly, { ...PARTIAL, provisional: true }],
    buckets,
    top,
    leverage,
    maturing: [
      { ticker: "0311U0", name: "KODEX 26-12 회사채(AA-이상)액티브", month: "2026-12", aum: 1.38e11 },
      { ticker: "0322V0", name: "RISE 27-01 은행채액티브", month: "2027-01", aum: 7.4e10 },
    ],
    sentences: {
      headline: friday ? HEADLINE.replace("지난주(", "이번 주(") : HEADLINE,
      streaks: STREAKS,
      reversals: REVERSALS,
      leverage: LEVERAGE_SENTENCE,
    },
    coverage: {
      since: "2012-01-02",
      listed: 1184,
      unclassified: 0,
      listings: 1341,
      delistings: 262,
      split_guard: 0,
      nav_missing: 2,
      prices_without_meta: 0,
    },
  });
}
