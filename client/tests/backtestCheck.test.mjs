import assert from "node:assert/strict";
import test from "node:test";
import { benchmarkName, chanceScale, costCase, yearlySummary } from "../src/lib/backtestCheck.mjs";

test("축은 구간과 점과 0을 모두 담는다", () => {
  for (const [low, high, point] of [[3, 9, 6], [3, 9, 20], [-14, -2, -8], [0, 0, 0]]) {
    const scale = chanceScale(low, high, point);
    for (const value of [scale.at(low), scale.at(high), scale.at(point), scale.zero]) assert.ok(value > 0 && value < 100, `${value}`);
    assert.ok(scale.at(low) <= scale.at(high));
  }
});

test("연도 요약은 센 수를 그대로 말한다", () => {
  const all = { full: 17, lost: 3, compared: 17, behind: 13 };
  assert.equal(yearlySummary(all, "SPY"), "다 찬 17년 가운데 손실이 난 해가 3번, SPY보다 못한 해가 13번입니다.");
  assert.equal(yearlySummary({ ...all, compared: 8, behind: 2 }, "SPY"), "다 찬 17년 가운데 손실이 난 해가 3번, 견줄 수 있는 8년 가운데 SPY보다 못한 해가 2번입니다.");
  assert.equal(yearlySummary({ ...all, compared: 0, behind: 0 }, "SPY"), "다 찬 17년 가운데 손실이 난 해가 3번입니다.");
  assert.equal(yearlySummary({ full: 0, lost: 0, compared: 0, behind: 0 }, "SPY"), "한 해를 다 채운 기록이 없습니다.");
});

test("고른 비용이 없으면 설정한 비용을 보인다", () => {
  const cases = [{ cost_bps: 0 }, { cost_bps: 10 }, { cost_bps: 30 }];
  assert.equal(costCase(cases, null, 10)?.cost_bps, 10);
  assert.equal(costCase(cases, 0, 10)?.cost_bps, 0);
  assert.equal(costCase(cases, 45, 10)?.cost_bps, 10);
  assert.equal(costCase(null, 0, 10), null);
  assert.equal(costCase(undefined, 0, undefined), null);
});

test("60/40의 이름", () => {
  assert.equal(benchmarkName("60_40"), "60/40");
  assert.equal(benchmarkName("KOSPI"), "KOSPI");
});
