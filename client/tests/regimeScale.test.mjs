import test from "node:test";
import assert from "node:assert/strict";
import {
  decisionDay, lanesToAreas, levelIndex, seriesWindow, spansToAreas, stateStyle, unitStatusLabel,
} from "../src/lib/regimeScale.mjs";

const market = { levels: [{ code: "bull", symbol: "▲", label_ko: "강세" }, { code: "uncertain", symbol: "◆", label_ko: "불확실" }, { code: "bear", symbol: "▼", label_ko: "약세" }],
                 risk_off: "bear", middle: "uncertain", risk_on: "bull" };

test("level index follows polarity", () => {
  assert.equal(levelIndex(market, "bull"), 0);
  assert.equal(levelIndex(market, "bear"), 2);
  assert.equal(levelIndex({ levels: [], risk_off: null }, "goldilocks"), null);
});

test("lanes clip to window and keep hatch", () => {
  const areas = lanesToAreas(
    [{ start: "2020-01-01", end: "2020-03-31", state: "bear", scale_value: "bear", flags: ["lag_rule"] }],
    { from: "2020-02-01", to: "2020-12-31" });
  assert.equal(areas.length, 1);
  assert.equal(areas[0].x1, Date.parse("2020-02-01"));
  assert.equal(areas[0].hatched, true);
});

test("decision day drops time and status labels are observational", () => {
  assert.equal(decisionDay("2008-11-01T07:00"), "2008-11-01");
  assert.equal(unitStatusLabel("rebuild_pending"), "재계산 대기");
});

test("RU2 status labels: S1 reasons mapped, unknown returned raw, ok empty", () => {
  assert.equal(unitStatusLabel("no_decision"), "최근 판정 없음");
  assert.equal(unitStatusLabel("unknown_state"), "상태 정의 변경 — 재계산 대기");
  assert.equal(unitStatusLabel("checkpoint"), "재계산 중 — 이어서 진행");
  assert.equal(unitStatusLabel("failed"), "갱신 실패 — 이전 판정");
  assert.equal(unitStatusLabel("input_missing"), "입력 자료 없음");
  assert.equal(unitStatusLabel("skipped_budget"), "예약 갱신 미확인");
  assert.equal(unitStatusLabel("ok"), "");
  assert.equal(unitStatusLabel("weird_new"), "weird_new");
});

test("RU6 lag_rule vintage segment splits a lane; only that part is hatched", () => {
  const areas = lanesToAreas(
    [{ start: "2020-01-01", end: "2020-12-31", state: "bear", scale_value: "bear", flags: [] }],
    { from: "2020-01-01", to: "2020-12-31", vintageSegments: [
      { start: "2020-01-01", end: "2020-03-31", quality: "vintage" },
      { start: "2020-04-01", end: "2020-06-30", quality: "lag_rule" }] });
  assert.equal(areas.length, 3);
  assert.deepEqual(areas.map((a) => a.hatched), [false, true, false]);
  assert.equal(areas[1].x1, Date.parse("2020-04-01"));
  assert.equal(areas[1].x2, Date.parse("2020-06-30") + 86400000);
  assert.equal(areas[0].x2, areas[1].x1);
  assert.equal(areas[2].x1, areas[1].x2);
});

test("lane end is inclusive: one-day lane has width", () => {
  const [a] = lanesToAreas([{ start: "2020-05-04", end: "2020-05-04", state: "x", scale_value: "bull", flags: [] }],
    { from: "2020-01-01", to: "2020-12-31" });
  assert.equal(a.x2 - a.x1, 86400000);
});

test("stateStyle returns the backend symbol; Q3 carries phase", () => {
  const s = stateStyle("stress", market, "bear");
  assert.equal(s.symbol, "▼");
  assert.equal(s.className, "regime-level-2");
  assert.equal(s.label, "약세");
  const q3 = { levels: [{ code: "goldilocks", symbol: "●", label_ko: "골디락스" }], risk_off: null, middle: null, risk_on: null };
  const p = stateStyle("growth_inflation", q3, "goldilocks");
  assert.equal(p.symbol, "●");
  assert.equal(p.phase, "Goldilocks");
});

test("a lane or lag_rule segment without a readable end runs to the window end, one day without one", () => {
  const lanes = [{ start: "2020-03-02", end: null, state: "bear", scale_value: "bear", flags: [] },
    { start: "2020-01-01", end: "garbage", state: "bull", scale_value: "bull", flags: [] }];
  const areas = lanesToAreas(lanes, { from: "2020-01-01", to: "2020-06-30" });
  assert.deepEqual(areas.map((a) => [a.scaleValue, a.x2]),
    [["bear", Date.UTC(2020, 6, 1)], ["bull", Date.UTC(2020, 6, 1)]]);
  const [open] = lanesToAreas([lanes[0]], {});
  assert.equal(open.x2 - open.x1, 86400000);
  const split = lanesToAreas([{ start: "2020-01-01", end: "2020-12-31", state: "x", scale_value: "bull", flags: [] }],
    { from: "2020-01-01", to: "2020-12-31", vintageSegments: [{ start: "2020-07-01", end: null, quality: "lag_rule" }] });
  assert.deepEqual(split.map((a) => [a.x1, a.x2, a.hatched]),
    [[Date.UTC(2020, 0, 1), Date.UTC(2020, 6, 1), false], [Date.UTC(2020, 6, 1), Date.UTC(2021, 0, 1), true]]);
});

test("official spans cover whole months, run to the window end while ongoing, and drop outside the window", () => {
  const spans = [
    { start: "2007-12", end: "2009-06", announced_start: "2008-12-01", announced_end: "2010-09-20" },
    { start: "1990-07", end: "1991-03", announced_start: null, announced_end: null },
    { start: "2026-08", end: null, announced_start: null, announced_end: null },
  ];
  assert.deepEqual(spansToAreas(spans, { from: "2008-06-15", to: "2026-11-28" }).map((a) => [a.x1, a.x2]), [
    [Date.UTC(2008, 5, 15), Date.UTC(2009, 6, 1)],
    [Date.UTC(2026, 7, 1), Date.UTC(2026, 10, 29)],
  ]);
  assert.deepEqual(spansToAreas(undefined, { from: "2020-01-01", to: "2020-12-31" }), []);
});

test("series window: clipped points set the left edge, not the lanes that overlap it; lanes reach the build day", () => {
  const lane = (start, end) => ({ start, end, state: "bull", scale_value: "bull", flags: [] });
  // 5-year window: the current lane began before the window and runs to the build day after the last close.
  assert.deepEqual(seriesWindow({
    price: { points: [["2021-12-02", 4500], ["2026-11-27", 6000]], available: true },
    indicators: [{ id: "x", points: [["2021-11-30", 1]] }],
    lanes: { realtime: [lane("2019-03-01", "2026-11-28")], revised: [] },
    vintage_segments: [{ start: "2019-03-01", end: "2026-11-28", quality: "market" }],
  }), { from: "2021-11-30", to: "2026-11-28" });
  // Whole history: a model younger than the index starts at its first (revised, backdated) lane.
  assert.deepEqual(seriesWindow({
    price: { points: [["1990-01-02", 300], ["2026-11-27", 6000]], available: true },
    indicators: [],
    lanes: { realtime: [lane("2000-02-16", "2026-11-28")], revised: [lane("2000-01-06", "2026-11-28")] },
  }), { from: "2000-01-06", to: "2026-11-28" });
  // No price and no indicator points: the lanes alone.
  assert.deepEqual(seriesWindow({ price: { points: [], available: false }, lanes: { realtime: [lane("2020-01-01", null)] } }),
    { from: "2020-01-01", to: "2020-01-01" });
  assert.equal(seriesWindow({}), null);
  assert.equal(seriesWindow(undefined), null);
  assert.equal(seriesWindow({ price: { points: [["bad", 1]] }, lanes: { realtime: [], revised: [] } }), null);
});
