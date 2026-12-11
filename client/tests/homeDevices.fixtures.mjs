// Synthetic fixtures for the home's eight devices (home spec 2026-12-10 §4–§8). These values are not observations:
// the closes and the weekly series are shaped so each baseline comes out as a round, hand-checked number (EXPECTED).
import assert from "node:assert/strict";
import { date, fixtureFor, intraday as closedSnapshot, marketMap, overview as baseOverview } from "./marketExperience.fixtures.mjs";

export { date }; // 2026-09-07, a Monday

const DAY_MS = 86_400_000;
const dayOf = (time) => new Date(time).toISOString().slice(0, 10);
function days(from, to, keep) {
  const out = [];
  for (let time = Date.parse(`${from}T00:00:00Z`); time <= Date.parse(`${to}T00:00:00Z`); time += DAY_MS) {
    if (keep(new Date(time).getUTCDay())) out.push(dayOf(time));
  }
  return out;
}

// ── Index closes (spec §4) ──────────────────────────────────────────────────────────────────────────────────────
// Weekdays stand in for sessions. A wave fills the history; the 52-week low and high, the closes a year back and the
// last two sessions are pinned so the baselines read as round numbers.
const SESSIONS = days("2025-06-02", date, (weekday) => weekday > 0 && weekday < 6);
const PINNED = {
  KOSPI: { "2025-09-04": 2500, "2025-09-05": 2400, "2026-04-06": 2000, "2026-07-01": 3000, "2026-09-04": 2650, [date]: 2700 },
  KOSDAQ: { "2025-09-04": 950, "2025-09-05": 900, "2026-02-02": 700, "2026-06-15": 1000, "2026-09-04": 820, [date]: 800 },
};
const WAVE = { KOSPI: { centre: 2500, swing: 200, period: 9 }, KOSDAQ: { centre: 850, swing: 60, period: 7 } };
for (const pinned of Object.values(PINNED)) {
  for (const day of Object.keys(pinned)) assert.ok(SESSIONS.includes(day), `${day} is a fixture session`);
}
// The 52-week window ending on the session before today must still hold every pinned low and high; 2026-02-02 is the
// earliest of them.
assert.ok(SESSIONS.slice(-251, -1).includes("2026-02-02"), "The pinned lows and highs sit inside the 52-week window");

/** Settled closes; "intraday" drops today's row, which only exists once the session has settled. */
export function indexRows(mode) {
  const through = mode === "intraday" ? "2026-09-04" : date;
  return ["KOSPI", "KOSDAQ"].flatMap((index) => {
    const { centre, swing, period } = WAVE[index];
    return SESSIONS.filter((day) => day <= through).map((day, i) => ({
      index,
      date: day,
      close: PINNED[index][day] ?? Math.round((centre + swing * Math.sin(i / period)) * 100) / 100,
    }));
  });
}

/**
 * The delayed KRX snapshot: in "settled" the one taken at the close, which the same day's settled close outranks; in
 * "intraday" one taken mid-session on a day with no settled close yet.
 */
export function intradayFor(mode) {
  if (mode !== "intraday") return closedSnapshot;
  return {
    active: true,
    is_open: true,
    trade_date: date,
    as_of: `${date} 11:05`,
    indices: [
      { key: "KOSPI", level: 2671.12, chg_pct: 0.8, sparkline: [] },
      { key: "KOSDAQ", level: 812.56, chg_pct: -0.91, sparkline: [] },
    ],
    breadth: { advancers: 1400, decliners: 980, unchanged: 120 },
  };
}

// ── Weekly ECOS series (spec §4) ────────────────────────────────────────────────────────────────────────────────
// Points are labelled by Friday, so the last label (9월 4일) falls after as_of; the screen must never read it as the
// observation date.
const FRIDAYS = days("2010-01-01", "2026-09-04", (weekday) => weekday === 5);
/** The last 105 weeks sit above today's 1,324.5원; every earlier week below it. */
const FX_HIGH_WEEKS = 105;
const FX_PINNED = { "2026-08-21": 1350.4, "2025-08-29": 1390 };
const usdkrw = {
  name: "달러/원 환율",
  latest: 1324.5,
  as_of: "2026-09-03",
  frequency: "weekly",
  source: "ECOS",
  data: FRIDAYS.map((day, i) => ({
    date: day,
    value: FX_PINNED[day] ?? (i < FRIDAYS.length - FX_HIGH_WEEKS
      ? Math.round((1050 + 120 * Math.sin(i / 17)) * 10) / 10
      : Math.round((1400 + 40 * Math.sin(i / 3)) * 10) / 10),
  })),
};
const RATE_STEPS = [
  ["2010-01-01", 2], ["2016-06-10", 1.25], ["2020-03-20", 0.5], ["2022-01-14", 1.25], ["2023-01-13", 3.5],
  ["2024-10-11", 3], ["2025-05-30", 2.5], ["2026-07-17", 2.25],
];
const base_rate = {
  name: "한국 기준금리",
  latest: 2.25,
  as_of: "2026-09-02",
  frequency: "weekly",
  source: "ECOS",
  data: FRIDAYS.map((day) => ({ date: day, value: RATE_STEPS.filter(([from]) => from <= day).at(-1)[1] })),
};
export const macro = { ...fixtureFor("regime/kr", new URLSearchParams(), "normal"), usdkrw, base_rate };

const fxBelow = usdkrw.data.filter((point) => point.value <= usdkrw.latest).length;
assert.equal(Math.round(100 - (fxBelow / usdkrw.data.length) * 100), 12, "The won sits in the top 12% since 2010");

/** What each tile and the data-state line must read (computed by hand from the pinned values above). */
export const EXPECTED = {
  settled: {
    KOSPI: { value: "2,700.00", change: "+1.89%", lines: ["52주 범위의 70% 지점 · 고점 대비 −10.0%", "1년 전보다 +12.5%"] },
    KOSDAQ: { value: "800.00", change: "−2.44%", lines: ["52주 범위의 33% 지점 · 고점 대비 −20.0%", "1년 전보다 −11.1%"] },
    state: "확정 코스피·코스닥 9월 7일 장 마감 · KRX · 원/달러 9월 3일 · 기준금리 9월 2일 · ECOS",
  },
  intraday: {
    KOSPI: { value: "2,671.12", change: "+0.80%", lines: ["정산 기준 52주 범위의 65% 지점 · 고점 대비 −11.7%", "정산 기준 1년 전보다 +6.0%"] },
    KOSDAQ: { value: "812.56", change: "−0.91%", lines: ["정산 기준 52주 범위의 40% 지점 · 고점 대비 −18.0%", "정산 기준 1년 전보다 −13.7%"] },
    state: "잠정 코스피·코스닥 9월 7일 11:05 장중 · 약 20분 지연 · KRX · 원/달러 9월 3일 · 기준금리 9월 2일 · ECOS",
  },
  fx: { value: "1,324.5원", change: "−25.9원", lines: ["2010년 이후 상위 12%", "1년 전보다 −65.5원"] },
  rate: { value: "2.25%", lines: ["마지막 변경: 2026년 7월 −0.25%p", "1년 전 2.50%"] },
};

// ── The market map in the three sentence cases (spec §6) ────────────────────────────────────────────────────────
const clone = (value) => structuredClone(value);
/** Both indices up, trading crowded in one stock: the fixture map built from a real 11:05 snapshot. */
const upMap = clone(marketMap);
/** 코스피 down while more of its stocks rose; 코스닥 down with its stocks. A stock crowded trading. */
const downMap = clone(marketMap);
downMap.indices = { KOSPI: { level: 2671.12, chg_pct: -0.85 }, KOSDAQ: { level: 812.56, chg_pct: -0.4 } };
Object.assign(downMap.markets.KOSPI, { approx_chg_pct: -0.85, top10_share: 0.62 });
Object.assign(downMap.markets.KOSPI.breadth, { up: 520, down: 380 });
downMap.markets.KOSPI.contributors.down = [
  { ticker: "000660", name: "SK하이닉스", sector: "전기·전자", chg_pct: -3.21, value: 1.2e12, contrib_pp: -0.41 },
  ...downMap.markets.KOSPI.contributors.down,
];
Object.assign(downMap.markets.KOSDAQ, { approx_chg_pct: -0.4, top10_share: null });
Object.assign(downMap.markets.KOSDAQ.breadth, { up: 400, down: 1200 });
downMap.markets.KOSDAQ.contributors.down = [
  { ticker: "196170", name: "알테오젠", sector: "제약", chg_pct: -2.3, value: 4.1e11, contrib_pp: -0.18 },
  ...downMap.markets.KOSDAQ.contributors.down,
];
downMap.value_spikes = [
  { ticker: "086520", name: "에코프로", sector: "화학", chg_pct: 12.3, value: 9.2e11, market: "KOSDAQ", multiple: 6.2 },
  ...downMap.value_spikes,
];
/** No stock crowded trading, so the first theme that moved together speaks. */
const themeMap = clone(marketMap);
themeMap.value_spikes = [];

const MAPS = { up: upMap, down: downMap, theme: themeMap };
const SESSION = {
  closed: { state: "closed", observed_at: `${date}T15:30:00+09:00` },
  open: { state: "latest", observed_at: `${date}T11:05:00+09:00` },
};
/** What each case must read, before the 'KRX HH:MM' each sentence ends with. */
export const SENTENCES = {
  up: [
    "코스닥은 +5.69%입니다. 레인보우로보틱스(+12.21%)가 지수를 0.29%p 끌어올려 기여가 가장 컸고, 지수 움직임의 29%가 상위 10종목에서 나왔습니다. 기사 1",
    "코스피는 +1.77%입니다. 삼성전자(+1.40%)가 지수를 0.36%p 끌어올려 기여가 가장 컸고, 지수 움직임의 44%가 상위 10종목에서 나왔습니다.",
    "평소보다 거래가 가장 몰린 종목은 안랩(평소 하루치의 5.8배, +7.42%)입니다.",
  ],
  down: [
    "코스피는 −0.85%입니다. SK하이닉스(−3.21%)가 지수를 0.41%p 끌어내려 기여가 가장 컸고, 지수 움직임의 62%가 상위 10종목에서 나왔습니다.",
    "코스닥은 −0.40%입니다. 알테오젠(−2.30%)이 지수를 0.18%p 끌어내려 기여가 가장 컸습니다.",
    "코스피는 지수가 내렸지만 오른 종목(520)이 내린 종목(380)보다 많습니다 — 소수 대형주가 지수를 끌어내렸습니다.",
    "평소보다 거래가 가장 몰린 종목은 에코프로(평소 하루치의 6.2배, +12.30%)입니다.",
  ],
  theme: [
    "코스닥은 +5.69%입니다. 레인보우로보틱스(+12.21%)가 지수를 0.29%p 끌어올려 기여가 가장 컸고, 지수 움직임의 29%가 상위 10종목에서 나왔습니다. 기사 1",
    "코스피는 +1.77%입니다. 삼성전자(+1.40%)가 지수를 0.36%p 끌어올려 기여가 가장 컸고, 지수 움직임의 44%가 상위 10종목에서 나왔습니다.",
    "로봇·자동화 6종목이 함께 7% 이상 올랐습니다.",
  ],
};

/**
 * The desk with one of the maps: after the close (15:30) or mid-session (11:05), or the last session's map before
 * today's open. desk "lead" swaps the note for the representative closing reading.
 */
export function deskFor({ map = "up", session = "closed", desk = "note" } = {}) {
  const base = fixtureFor("market-desk", new URLSearchParams(), desk === "lead" ? "lead" : "normal");
  const shown = map === "previous"
    ? { ...upMap, state: "previous", trade_date: "2026-09-04", observed_at: "2026-09-04T15:30:00+09:00" }
    : { ...MAPS[map], ...SESSION[session] };
  return { ...base, map: shown };
}

// ── Time-horizon cards (spec §8) ────────────────────────────────────────────────────────────────────────────────
// A card states its newest as-of once; an observation repeats its own only where it differs, a month reads 'M월 월간'
// and another year keeps its year.
const asOf = { intraday: date, flow: "2026-09-04", breadth: date, extra: date, phase: "2025-12", gauge: "2026-08" };
export const overview = {
  ...baseOverview,
  horizons: baseOverview.horizons.map((horizon) => ({
    ...horizon,
    evidence: horizon.evidence.map((item) => ({ ...item, as_of: asOf[item.key] })),
  })),
};
overview.evidence = overview.horizons.flatMap((horizon) => horizon.evidence);

// ── Signal lane and the strategy table (spec §7) ────────────────────────────────────────────────────────────────
export const spotlight = {
  as_of: "2026-09-04",
  groups: [{
    signal_type: "near_52w_high_hold",
    title: "52주 신고가 근접 유지",
    evidence: "과거 1.2만건 · 20일 뒤 기준선 대비 +0.4%p",
    edge: true,
    stats: { horizon: 20, n_events: 12000, median_delta_pp: 0.4, hit_delta_pp: 2.1 },
    // More cards than a phone row holds: the row scrolls inside the lane instead of widening the folded column.
    items: Array.from({ length: 8 }, (_, i) => ({
      ticker: `00000${i + 1}`, name: i ? `신호 예시 기업 ${i + 1}` : "신호 예시 기업", market: "KOSPI", close: 58500, chg_pct: 0.52,
      streak: 3, intensity_20d: 1.2, ret_20d: 4.1, hold_days: 24 - i, dist_pct: -1.4, also_in: [], meta_id: null, link: null, mine: null,
    })),
  }],
};
export const strategies = [{ port_id: 1, port_name: "예시 전략", strategy_name: "모멘텀", ann_ret: 8.4, ann_vol: 14.2, sharpe: 0.59 }];
export const strategyNav = ["2026-06-30", "2026-07-31", "2026-08-31"].map((trade_date, i) => ({ port_id: 1, trade_date, value: 1000 + i * 12 }));
