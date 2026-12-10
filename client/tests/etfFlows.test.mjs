import test from "node:test";
import assert from "node:assert/strict";
import {
  accumulate, axisLabel, axisMonth, barLayout, barPath, chartTitle, monthLabel, niceStep, sparkLabel, valueAxis,
  weekSpan,
} from "../src/lib/etfFlows.mjs";

test("week spans read like the server sentence and keep a foreign year", () => {
  assert.equal(weekSpan("2026-11-30", "2026-12-04", "2026-12-09"), "11월 30일~12월 4일");
  assert.equal(weekSpan("2026-12-07", "2026-12-09", "2026-12-09"), "12월 7일~9일");
  assert.equal(weekSpan("2025-12-29", "2026-01-02", "2026-01-07"), "2025년 12월 29일~1월 2일");
  assert.equal(weekSpan("2025-12-08", "2025-12-12", "2026-12-09"), "2025년 12월 8일~12일");
});

test("maturity and axis months add the year only when it differs", () => {
  assert.equal(monthLabel("2026-12", "2026-12-09"), "12월");
  assert.equal(monthLabel("2027-01", "2026-12-09"), "2027년 1월");
  assert.equal(axisMonth("2025-12-12", "2026-12-09"), "2025년 12월");
  assert.equal(axisMonth("2026-06-05", "2026-12-09"), "6월");
});

test("the chart title counts confirmed outflow weeks only", () => {
  const bars = [
    { flow: 5, provisional: false },
    { flow: -1, provisional: false },
    { flow: 0, provisional: false },
    { flow: -3, provisional: false },
    { flow: -9, provisional: true },
  ];
  assert.equal(chartTitle(bars), "4주 중 유출 주는 2주");
});

test("the value axis always holds zero on nice steps", () => {
  assert.equal(niceStep(10, 4), 5);
  assert.equal(niceStep(7.3e12, 4), 2e12);
  assert.equal(niceStep(4e12, 4), 1e12);
  const axis = valueAxis([4.13e12, -5.1e11, 1.28e11, -5.09e11]);
  assert.deepEqual(axis.ticks, [-1e12, 0, 1e12, 2e12, 3e12, 4e12, 5e12]);
  assert.equal(axis.min, -1e12);
  assert.equal(axis.max, 5e12);
  assert.deepEqual(valueAxis([3e9, 1e9]).ticks, [0, 1e9, 2e9, 3e9]);
  assert.deepEqual(valueAxis([]).ticks, [0]);
  assert.deepEqual(valueAxis([-2e10, -1e10]).ticks, [-2e10, -1.5e10, -1e10, -5e9, 0]);
});

test("axis labels are signed with the minus sign and switch to 조 at one trillion", () => {
  assert.equal(axisLabel(0), "0");
  assert.equal(axisLabel(2e12), "+2조");
  assert.equal(axisLabel(-1.5e12), "−1.5조");
  assert.equal(axisLabel(5e11), "+5,000억");
  assert.equal(axisLabel(-2e10), "−200억");
});

test("bars are capped at 24px, centred in their slot and keep a 2px gap", () => {
  const wide = barLayout(10, 400);
  assert.equal(wide.slot, 40);
  assert.equal(wide.bar, 24);
  assert.equal(wide.x(0), 8);
  const narrow = barLayout(53, 212);
  assert.equal(narrow.bar, 2);
  assert.ok(narrow.x(1) - (narrow.x(0) + narrow.bar) >= 2 - 1e-9, "Neighbouring bars keep the surface gap");
  assert.equal(barLayout(53, 50).bar, 1);
});

test("bar paths round the data end and stay square on the baseline", () => {
  assert.equal(barPath(10, 12, 100, 40), "M10 100V44Q10 40 14 40H18Q22 40 22 44V100Z");
  assert.equal(barPath(10, 12, 100, 160), "M10 100V156Q10 160 14 160H18Q22 160 22 156V100Z");
  // A bar shorter than the radius shrinks the curve instead of overshooting the baseline.
  assert.equal(barPath(0, 12, 100, 98), "M0 100V100Q0 98 2 98H10Q12 98 12 100V100Z");
});

test("spark helpers accumulate weekly flows and describe them in words", () => {
  assert.deepEqual(accumulate([1, -2, 3, Number.NaN, 4]), [1, -1, 2, 2, 6]);
  assert.equal(sparkLabel([1, -2, 3, 0]), "4주 누적 추이, 유입 2주·유출 1주·흐름 없음 1주");
  assert.equal(sparkLabel([1, 2]), "2주 누적 추이, 유입 2주·유출 0주");
});
