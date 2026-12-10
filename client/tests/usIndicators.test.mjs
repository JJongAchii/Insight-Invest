import test from "node:test";
import assert from "node:assert/strict";
import {
  FRED_NAMES, dayText, deltaText, fullDayText, missingEffectiveText, monthText, newestDate, observedText, pointText,
  policyChartData, policySummary, policyTableRows, policyTile, policyTarget, rangeText, yearMonthText, yearStarts,
  yearText,
} from "../src/lib/usIndicators.mjs";

// 가상 응답 — GET /regime/policy-rate의 모양(서버 module/policy_rate.py). 값은 실제 관측이 아니다.
const hike = {
  target: {
    lower: 4.0, upper: 4.25, as_of: "2026-12-10",
    last_change: { date: "2026-12-10", delta: 0.25, lower_before: 3.75, upper_before: 4.0 },
  },
  effective: { value: 3.89, date: "2026-12-08" },
  monthly: { value: 3.88, month: "2026-11" },
  history: [
    { date: "2026-11-27", lower: 3.75, upper: 4.0, effective: 3.89 },
    { date: "2026-12-04", lower: 3.75, upper: 4.0, effective: 3.89 },
    { date: "2026-12-10", lower: 4.0, upper: 4.25, effective: null },
  ],
  missing: [],
};
const before = { target: null, effective: null, monthly: { value: 3.88, month: "2026-11" }, history: [],
  missing: ["DFEDTARU", "DFEDTARL", "DFF"] };
const fedfunds = { base_date: "2026-11-01T00:00:00", value: 3.88 };
const today = "2026-12-08T00:00:00"; // 탭의 가장 최근 관측일 — 해를 뺄지 정하는 기준

test("daily dates read as month and day, monthly ones as the month they cover", () => {
  assert.equal(dayText("2026-12-08T00:00:00", today), "12월 8일");
  assert.equal(dayText("2025-12-31", today), "2025년 12월 31일");
  assert.equal(monthText("2026-11-01T00:00:00", today), "11월분");
  assert.equal(monthText("2025-12-01T00:00:00", "2026-01-05"), "2025년 12월분");
  assert.equal(observedText("2026-12-08T00:00:00", "daily", today), "12월 8일");
  assert.equal(observedText("2026-11-01T00:00:00", "monthly", today), "11월분");
  for (const missing of [undefined, null, "", "2026"]) {
    assert.equal(dayText(missing, today), "—");
    assert.equal(monthText(missing, today), "—");
  }
});

test("the recession month, axis ticks and tooltip titles keep the year", () => {
  assert.equal(yearMonthText("2026-12-06T00:00:00"), "2026년 12월");
  assert.equal(yearMonthText(undefined), "—");
  assert.equal(fullDayText("2026-12-10"), "2026년 12월 10일");
  assert.equal(yearText("2022-01-07"), "2022년");
  assert.equal(pointText("1999-03-01T00:00:00", "monthly"), "1999년 3월분");
  assert.equal(pointText("1999-03-05T00:00:00", "daily"), "1999년 3월 5일");
  for (const text of [yearMonthText("2026-12-06T00:00:00"), fullDayText("2026-12-10T00:00:00"), pointText("2026-11-01T00:00:00", "monthly")]) {
    assert.doesNotMatch(text, /\d{4}-\d{2}/, "No ISO form");
  }
});

test("the newest date on the tab is the reference for leaving out the year", () => {
  assert.equal(newestDate(["2026-11-01T00:00:00", "2026-12-08T00:00:00", undefined, "2026-12-06"]), "2026-12-08");
  assert.equal(newestDate([undefined, null]), null);
});

test("chart names are Korean, keyed by FRED id", () => {
  for (const id of ["USRECD", "T10Y2Y", "UNRATE", "PAYEMS", "FEDFUNDS", "CPIAUCSL"]) {
    assert.match(FRED_NAMES[id], /[가-힣]/, `${id} has a Korean name`);
    assert.doesNotMatch(FRED_NAMES[id], /Rate|Index|Recession|Employees|Spread/);
  }
});

test("the target tile names the range, the day it took effect and the move, then the effective rate", () => {
  assert.deepEqual(policyTile(hike, fedfunds, today), {
    kind: "target",
    label: "연준 목표 범위",
    value: "4.00~4.25%",
    lines: ["12월 10일부터 +0.25%p · FRED", "실효금리 3.89% (12월 8일)"],
  });
});

test("a cut carries a true minus; a range that never moved says as of when", () => {
  const cut = { ...hike, target: { lower: 3.5, upper: 3.75, as_of: "2026-12-10",
    last_change: { date: "2026-12-10", delta: -0.25, lower_before: 3.75, upper_before: 4.0 } } };
  assert.equal(policyTile(cut, fedfunds, today).lines[0], "12월 10일부터 −0.25%p · FRED");
  assert.equal(deltaText(-0.5), "−0.50%p");
  assert.equal(deltaText(0.25), "+0.25%p");
  assert.equal(deltaText(0), "0.00%p");
  const flat = { ...hike, target: { ...hike.target, last_change: null } };
  assert.equal(policyTile(flat, fedfunds, today).lines[0], "12월 10일 기준 · FRED");
  // A change in an earlier year keeps its year.
  const old = { ...hike, target: { ...hike.target, last_change: { ...hike.target.last_change, date: "2025-09-18" } } };
  assert.equal(policyTile(old, fedfunds, today).lines[0], "2025년 9월 18일부터 +0.25%p · FRED");
});

test("without the daily effective rate the target tile falls back to the monthly average line", () => {
  const noDff = { ...hike, effective: null, missing: ["DFF"] };
  assert.deepEqual(policyTile(noDff, fedfunds, today).lines, ["12월 10일부터 +0.25%p · FRED", "실효금리 11월 평균 3.88%"]);
  assert.deepEqual(policyTile({ ...noDff, monthly: null }, null, today).lines, ["12월 10일부터 +0.25%p · FRED"]);
});

test("without the target the tile shows the monthly average under its own name", () => {
  const expected = {
    kind: "monthly",
    label: "실효 연방기금금리 (월평균)",
    value: "3.88%",
    lines: ["11월 평균 · 다음 달 초 발표 · FRED"],
  };
  assert.deepEqual(policyTile(before, fedfunds, today), expected);
  // A failed request, an older server (404) and the smoke fixtures' `{}` all fall back to /regime/data.
  assert.deepEqual(policyTile(undefined, fedfunds, today), expected);
  assert.deepEqual(policyTile({}, fedfunds, today), expected);
  assert.deepEqual(policyTile({}, null, today), { ...expected, value: "—", lines: ["기준월 미확인 · FRED"] });
  assert.equal(policyTarget({ target: { lower: null, upper: 4.25 } }), null);
});

test("chart points carry the band as [lower, upper]; the axis ticks are the first point of each new year", () => {
  const points = policyChartData([
    { date: "2021-12-10", lower: 0, upper: 0.25, effective: 0.08 },
    { date: "2021-12-31", lower: 0, upper: 0.25, effective: null },
    { date: "2022-01-07", lower: 0, upper: 0.25, effective: 0.08 },
    { date: "2023-01-06", lower: 4.25, upper: 4.5, effective: 4.33 },
    { date: "bad", lower: 1, upper: 2, effective: 1 },
    { date: "2023-01-13", lower: null, upper: 4.5, effective: 4.33 },
  ]);
  assert.deepEqual(points.map((point) => point.date), ["2021-12-10", "2021-12-31", "2022-01-07", "2023-01-06"]);
  assert.deepEqual(points[0].range, [0, 0.25]);
  assert.equal(points[1].effective, null);
  assert.deepEqual(yearStarts(points.map((point) => point.date)), ["2022-01-07", "2023-01-06"]);
  assert.deepEqual(policyChartData(undefined), []);
});

test("the table view lists the newest week first and marks the week the range moved", () => {
  const rows = policyTableRows(policyChartData(hike.history));
  assert.deepEqual(rows.map((row) => [row.day, row.range, row.effective, row.change]), [
    ["2026년 12월 10일", "4.00~4.25%", "—", "+0.25%p"],
    ["2026년 12월 4일", "3.75~4.00%", "3.89%", ""],
    ["2026년 11월 27일", "3.75~4.00%", "3.89%", ""],
  ]);
});

test("a point without the effective rate says whether it is not yet published or absent", () => {
  assert.equal(missingEffectiveText("2026-12-10", hike.effective), "발표 전");
  assert.equal(missingEffectiveText("2026-12-04", hike.effective), "자료 없음");
  assert.equal(missingEffectiveText("2026-12-10", null), "자료 없음");
});

test("the screen-reader summary states the span, the range and the effective rate", () => {
  const points = policyChartData(hike.history);
  assert.equal(
    policySummary(hike, points, today),
    "2026년 11월 27일부터 2026년 12월 10일까지 주간 값입니다. 지금 목표 범위는 4.00~4.25%(12월 10일부터 +0.25%p)입니다. 실효금리는 3.89%(12월 8일)입니다.",
  );
  assert.equal(policySummary(before, [], today), "");
  assert.equal(rangeText(4, undefined), "—");
});
