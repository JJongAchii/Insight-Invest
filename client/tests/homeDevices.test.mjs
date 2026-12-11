// /home devices (spec 2026-12-10 §4–§8): one as-of format, particles, indicator baselines, map sentences, claim kinds.
import test from "node:test";
import assert from "node:assert/strict";
import { fmtAsOf, josa } from "../src/lib/koText.mjs";
import {
  PLACE_CLAIMS, asOfText, claimOf, indexQuote, indexStats, mapSentences, newestAsOf, sentenceText, shiftDate, signed,
  weeklySpark, weeklyStats,
} from "../src/lib/homeDevices.mjs";

test("fmtAsOf writes every as-of the one way (spec §8 table)", () => {
  assert.equal(fmtAsOf("2026-12-08"), "12월 8일");
  assert.equal(fmtAsOf("2026-12-09T15:55:00+09:00"), "12월 9일 15:55");
  assert.equal(fmtAsOf("2026-12-09 15:55"), "12월 9일 15:55");
  assert.equal(fmtAsOf("2026-11"), "11월");
  assert.equal(fmtAsOf("2025-11-03", { relativeTo: "2026-12-09" }), "2025년 11월 3일");
  assert.equal(fmtAsOf("2025-11", { relativeTo: "2026-12-09" }), "2025년 11월");
  assert.equal(fmtAsOf("2026-11-03", { relativeTo: "2026-12-09T10:00:00+09:00" }), "11월 3일");
});

test("fmtAsOf reads offsets in KST, keeps naive stamps as KST and never shows a bare midnight", () => {
  assert.equal(fmtAsOf("2026-12-10T00:43:55.398056Z"), "12월 10일 09:43");
  assert.equal(fmtAsOf("2026-12-09T21:40:00Z"), "12월 10일 06:40", "A UTC evening is the next KST morning");
  assert.equal(fmtAsOf("2026-12-09T15:55:00+0900"), "12월 9일 15:55");
  assert.equal(fmtAsOf("2026-12-09T00:00:00"), "12월 9일", "A date that went through a datetime column");
  assert.equal(fmtAsOf("2026-12-09T09:05"), "12월 9일 09:05");
  assert.equal(fmtAsOf("2026-12-31T16:00:00Z", { relativeTo: "2026-12-31" }), "2027년 1월 1일 01:00");
});

test("fmtAsOf writes '—' for what it cannot read", () => {
  for (const value of [null, undefined, "", "미확인", "2026-13-01", "2026-12-32", "12/9", "2026-12-09T25:00"]) {
    assert.equal(fmtAsOf(value), "—", String(value));
  }
});

test("josa picks the particle by the final sound, past parentheticals, digits and letters", () => {
  assert.equal(josa("코스피", "은/는"), "는");
  assert.equal(josa("코스닥", "은/는"), "은");
  assert.equal(josa("SK하이닉스", "이/가"), "가");
  assert.equal(josa("LG에너지솔루션", "이/가"), "이");
  assert.equal(josa("삼성전자(우선주)", "이/가"), "가", "The parenthetical does not take the particle");
  assert.equal(josa("HMM", "이/가"), "이", "엠 ends in a consonant");
  assert.equal(josa("JTC", "이/가"), "가", "씨 ends in a vowel");
  assert.equal(josa("1,021", "이/가"), "이", "일");
  assert.equal(josa("612", "이/가"), "가", "이");
  assert.equal(josa("서울", "으로/로"), "로", "ㄹ takes 로");
  assert.equal(josa("부산", "으로/로"), "으로");
  assert.equal(josa("에코프로", "을/를"), "를");
  assert.equal(josa("", "이/가"), "가");
});

/** Weekdays from `start` through `end`, skipping `holidays`. */
function sessions(start, end, holidays = []) {
  const days = [];
  for (let day = start; day <= end; day = shiftDate(day, { days: 1 })) {
    const weekday = new Date(`${day}T00:00:00Z`).getUTCDay();
    if (weekday !== 0 && weekday !== 6 && !holidays.includes(day)) days.push(day);
  }
  return days;
}

// 2025-12-09 is a holiday, so the year-back close is the session before it. The 52-week low and high sit inside the
// last 250 sessions; the year-back close (80) sits outside them.
const CLOSES = sessions("2025-11-03", "2026-12-09", ["2025-12-09"]).map((date) => ({
  date,
  close: { "2025-12-08": 80, "2026-03-02": 50, "2026-06-01": 200, "2026-12-08": 100, "2026-12-09": 125 }[date] ?? 100,
}));

test("index baselines: 52-week position and distance from the high over the last 250 sessions, and a year back", () => {
  const stats = indexStats([...CLOSES].reverse());
  assert.equal(stats.asOf, "2026-12-09");
  assert.equal(stats.close, 125);
  assert.equal(stats.changePct, 25);
  assert.equal(stats.position, 50, "(125 − 50) ÷ (200 − 50)");
  assert.equal(stats.fromHigh, -0.375, "125 ÷ 200 − 1");
  assert.deepEqual(stats.yearAgo, { date: "2025-12-08", close: 80, change: 0.5625 }, "The last session before the holiday");
  assert.equal(stats.spark.length, 250);
  assert.equal(stats.spark.at(-1), 125);
});

test("index baselines leave the 52-week figures empty below 250 sessions and the year back empty without history", () => {
  const short = indexStats(CLOSES.slice(-249));
  assert.equal(short.position, null);
  assert.equal(short.fromHigh, null);
  assert.equal(short.yearAgo, null, "The history starts after the date a year back");
  assert.equal(short.spark.length, 249, "The small line still draws");
  assert.equal(indexStats([]), null);
  assert.equal(indexStats(CLOSES, "2026-12-08").asOf, "2026-12-08", "`through` stops the history");
});

test("index quote: the snapshot wins only while it is newer, and its baselines stand on the settled closes before it", () => {
  const snapshot = (fields) => ({
    active: true, is_open: true, trade_date: "2026-12-10", as_of: "2026-12-10 10:45",
    indices: [{ key: "KOSPI", level: 130, chg_pct: 4 }], ...fields,
  });
  const live = indexQuote(CLOSES, snapshot({}), "KOSPI");
  assert.deepEqual({ value: live.value, changePct: live.changePct, asOf: live.asOf, live: live.live, open: live.open },
    { value: 130, changePct: 4, asOf: "2026-12-10 10:45", live: true, open: true });
  assert.equal(live.stats.asOf, "2026-12-09");
  assert.equal(live.stats.close, 125);

  const closing = indexQuote(CLOSES, snapshot({ is_open: false, as_of: "2026-12-10 15:30" }), "KOSPI");
  assert.equal(closing.live, true, "The closing snapshot leads until the settled close arrives");
  assert.equal(closing.open, false);

  const stale = indexQuote(CLOSES, snapshot({ trade_date: "2026-12-08" }), "KOSPI");
  assert.deepEqual([stale.live, stale.value, stale.asOf], [false, 125, "2026-12-09"], "A stale snapshot never wins");
  const settledSameDay = indexQuote(CLOSES, snapshot({ trade_date: "2026-12-09", is_open: false }), "KOSPI");
  assert.equal(settledSameDay.live, false, "Once the day is settled the settled close wins");
  const rerun = indexQuote(CLOSES, snapshot({ trade_date: "2026-12-09" }), "KOSPI");
  assert.equal(rerun.live, true, "The same day with the market open");
  assert.equal(rerun.stats.asOf, "2026-12-08", "Baselines stop at the session before the snapshot's day");
  assert.equal(indexQuote(CLOSES, snapshot({ active: false }), "KOSPI").live, false);
  assert.equal(indexQuote(CLOSES, snapshot({}), "KOSDAQ").live, false, "Each market reads its own snapshot");

  const empty = indexQuote([], undefined, "KOSPI");
  assert.deepEqual([empty.value, empty.changePct, empty.asOf, empty.stats], [null, null, null, null]);
});

// Weekly ECOS points labelled by Friday: the last label (12-11) is after as_of (12-09).
const USD = {
  latest: 1316.8,
  as_of: "2026-12-09",
  data: [
    { date: "2010-01-08", value: 1133.2 },
    { date: "2025-11-28", value: 1464.8 },
    { date: "2025-12-05", value: 1471.5 },
    { date: "2025-12-12", value: 1469.5 },
    { date: "2026-11-27", value: 1342.7 },
    { date: "2026-12-04", value: 1321.0 },
    { date: "2026-12-11", value: 1316.8 },
  ],
};
const RATE = {
  latest: 3.25,
  as_of: "2026-12-07",
  data: [
    { date: "2025-12-05", value: 2.5 },
    { date: "2026-07-10", value: 2.5 },
    { date: "2026-07-17", value: 2.75 },
    { date: "2026-08-28", value: 3.0 },
    { date: "2026-11-20", value: 3.0 },
    { date: "2026-11-27", value: 3.25 },
    { date: "2026-12-04", value: 3.25 },
    { date: "2026-12-11", value: 3.25 },
  ],
};

test("weekly baselines compare with the last point on or before the date counted back from as_of", () => {
  const usd = weeklyStats(USD);
  assert.equal(usd.latest, 1316.8);
  assert.deepEqual(usd.weekAgo, { date: "2026-11-27", value: 1342.7, change: 1316.8 - 1342.7 },
    "12-09 − 7 days is 12-02, so the 12-04 label is too late");
  assert.deepEqual(usd.yearAgo, { date: "2025-12-05", value: 1471.5, change: 1316.8 - 1471.5 });
  assert.equal(usd.since, 2010);
  assert.equal(usd.pctile, (2 / 7) * 100, "Of the seven weekly points only 1133.2 and this week's 1316.8 are at or below today");
});

test("weekly baselines: the base rate's last change is the first week at the new value", () => {
  const rate = weeklyStats(RATE);
  assert.deepEqual(rate.lastChange, { date: "2026-11-27", delta: 0.25 });
  assert.deepEqual(rate.yearAgo, { date: "2025-12-05", value: 2.5, change: 0.75 });
  assert.equal(weeklyStats({ latest: 2.5, as_of: "2026-12-07", data: [{ date: "2026-12-04", value: 2.5 }] }).lastChange, null);
  assert.equal(weeklyStats({ data: [] }), null);
  assert.equal(weeklyStats({ latest: 1, data: [] }).pctile, null);
  assert.equal(weeklyStats({ latest: 1, as_of: null, data: [{ date: "2026-12-04", value: 1 }] }).yearAgo, null,
    "No as_of, no comparison date");
});

test("weekly small line ends on today's value without repeating a Friday as_of", () => {
  assert.deepEqual(weeklySpark(weeklyStats(USD), 52), [1469.5, 1342.7, 1321.0, 1316.8]);
  assert.deepEqual(weeklySpark(weeklyStats({ ...RATE, as_of: "2026-12-04" }), 156), [2.5, 2.5, 2.75, 3.0, 3.0, 3.25, 3.25]);
  assert.deepEqual(weeklySpark(null, 52), []);
});

const stock = (name, chg_pct, contrib_pp, extra = {}) => ({ ticker: name, name, sector: "", value: 1e11, chg_pct, contrib_pp, ...extra });
const market = ({ top10 = null, up = 500, down = 400, rising = [], falling = [] } = {}) => ({
  approx_chg_pct: 0, top10_share: top10, sectors: [],
  breadth: { up, down, flat: 50, median: 0, up10: 0, down10: 0, limit_up: [], limit_down: [] },
  contributors: { up: rising, down: falling },
});

test("map sentences when the index rose: the bigger move first, the lead stock and the top-10 share, then the crowd", () => {
  const map = {
    state: "latest",
    indices: { KOSPI: { level: 2700, chg_pct: 0.85 }, KOSDAQ: { level: 800, chg_pct: 0.2 } },
    markets: {
      KOSPI: market({ top10: 0.62, rising: [stock("SK하이닉스", 3.21, 0.41), stock("삼성전자", 1.1, 0.3)] }),
      KOSDAQ: market({ rising: [stock("알테오젠", 2.5, 0.05)] }),
    },
    value_spikes_state: "ready",
    value_spikes: [stock("한미반도체", 3, 0, { multiple: 3.1 }), stock("에코프로", 12.3, 0, { multiple: 6.2 })],
    groups: [{ name: "2차전지", direction: "up", members: [1, 2, 3] }],
  };
  const sentences = mapSentences(map);
  assert.deepEqual(sentences.map(sentenceText), [
    "코스피는 +0.85%입니다. SK하이닉스(+3.21%)가 지수를 0.41%p 끌어올려 기여가 가장 컸고, 지수 움직임의 62%가 상위 10종목에서 나왔습니다.",
    "코스닥은 +0.20%입니다. 알테오젠(+2.50%)이 지수를 0.05%p 끌어올려 기여가 가장 컸습니다.",
    "평소보다 거래가 가장 몰린 종목은 에코프로(평소 하루치의 6.2배, +12.30%)입니다.",
  ]);
  assert.deepEqual(sentences[0].parts[1], { stock: "SK하이닉스" }, "Stock names stay separate for the article link");
  assert.deepEqual(sentences[2].parts[1], { stock: "에코프로" });
});

test("map sentences when the index fell and the counts point the other way", () => {
  const sentences = mapSentences({
    state: "delayed",
    indices: { KOSPI: { level: 2600, chg_pct: -1.2 }, KOSDAQ: { level: 800, chg_pct: 0.5 } },
    markets: {
      KOSPI: market({ up: 900, down: 500, falling: [stock("삼성전자", -2.1, -0.55)] }),
      KOSDAQ: market({ up: 612, down: 1021, top10: 0.35, rising: [stock("에코프로비엠", 4.4, 0.12)] }),
    },
    value_spikes_state: "unavailable",
    groups: [],
  });
  assert.deepEqual(sentences.map(sentenceText), [
    "코스피는 −1.20%입니다. 삼성전자(−2.10%)가 지수를 0.55%p 끌어내려 기여가 가장 컸습니다.",
    "코스닥은 +0.50%입니다. 에코프로비엠(+4.40%)이 지수를 0.12%p 끌어올려 기여가 가장 컸고, 지수 움직임의 35%가 상위 10종목에서 나왔습니다.",
    "코스피는 지수가 내렸지만 오른 종목(900)이 내린 종목(500)보다 많습니다 — 소수 대형주가 지수를 끌어내렸습니다.",
    "코스닥은 지수가 올랐지만 내린 종목(1,021)이 오른 종목(612)보다 많습니다 — 소수 대형주가 지수를 끌어올렸습니다.",
  ]);
});

test("map sentences fall back to the first theme when no trading crowded, and say nothing before today's map", () => {
  const map = {
    state: "closed",
    indices: { KOSPI: { level: 2600, chg_pct: 0 }, KOSDAQ: { level: null, chg_pct: null } },
    markets: { KOSPI: market({ top10: 0.5 }), KOSDAQ: market() },
    value_spikes_state: "ready",
    value_spikes: [],
    groups: [{ name: "2차전지", direction: "up", members: [1, 2, 3, 4, 5] }, { name: "방산", direction: "down", members: [1, 2, 3] }],
  };
  assert.deepEqual(mapSentences(map).map(sentenceText), [
    "코스피는 0.00%입니다. 지수 움직임의 50%가 상위 10종목에서 나왔습니다.",
    "2차전지 5종목이 함께 7% 이상 올랐습니다.",
  ], "A market without its index change has no sentence");
  assert.equal(sentenceText(mapSentences({ ...map, groups: [map.groups[1]] }).at(-1)), "방산 3종목이 함께 7% 이상 내렸습니다.");
  for (const state of ["previous", "awaiting", "unavailable"]) assert.deepEqual(mapSentences({ ...map, state }), [], state);
  assert.deepEqual(mapSentences(undefined), []);
  assert.deepEqual(mapSentences({ state: "latest" }), []);
});

test("signed matches the map table, with the true minus (design layer 2 §2)", () => {
  assert.equal(signed(1.4), "+1.40");
  assert.equal(signed(-0.36), "−0.36");
  assert.equal(signed(-0.001), "0.00", "A value that rounds to zero takes no sign");
  assert.equal(signed(0), "0.00");
  assert.equal(signed(6.24, 1), "+6.2");
});

test("claim kinds: the note's source labels become claims, and an unknown label is never a fact", () => {
  assert.deepEqual(claimOf("데이터"), { kind: "사실", krx: true });
  assert.deepEqual(claimOf("보도"), { kind: "사실", krx: false });
  assert.deepEqual(claimOf("해석"), { kind: "해석", krx: false });
  assert.deepEqual(claimOf("추정"), { kind: "추정", krx: false });
  assert.notEqual(claimOf("새 라벨").kind, "사실");
  assert.deepEqual({ ...PLACE_CLAIMS }, {
    watch: "전망", mapSentence: "사실", horizonSummary: "해석", horizonEvidence: "사실", leadPassage: "해석",
  });
});

test("time-horizon cards state the newest as-of once, and a month reads as a monthly release", () => {
  assert.equal(newestAsOf(["2026-11", "2026-12-09", null]), "2026-12-09");
  assert.equal(newestAsOf(["2026-11", undefined]), "2026-11");
  assert.equal(newestAsOf([null, ""]), null);
  assert.equal(asOfText("2026-11"), "11월 월간");
  assert.equal(asOfText("2026-12-09"), "12월 9일");
  assert.equal(asOfText("2025-11", { relativeTo: "2026-12-09" }), "2025년 11월 월간");
  assert.equal(asOfText(null), "미확인");
});
