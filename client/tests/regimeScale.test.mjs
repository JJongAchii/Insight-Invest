import test from "node:test";
import assert from "node:assert/strict";
import { decisionDay, lanesToAreas, levelIndex, stateStyle, unitStatusLabel } from "../src/lib/regimeScale.mjs";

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
