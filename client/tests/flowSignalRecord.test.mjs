import assert from "node:assert/strict";
import test from "node:test";
import { intervalScale, outcomeLabel, pickRecord } from "../src/lib/flowSignalRecord.mjs";

const row = (side, horizon, low = -1, high = 1, signal = "strength", investor = "frgn") => ({ signal, side, investor, horizon, low, high });

test("목록의 '강도'는 성적의 strength를 고르고, 방향별로 짧은 기간부터 놓는다", () => {
  const text = { signal: "strength", investor: "frgn", buy: "산", sell: "판", note: null };
  const report = {
    texts: [{ ...text, investor: "inst" }, text],
    rows: [row("sell", 60), row("buy", 20), row("buy", 5), row("sell", 5), row("buy", 5, -1, 1, "streak"), row("buy", 5, -1, 1, "strength", "inst")],
  };
  const picked = pickRecord(report, "intensity", "frgn");
  assert.equal(picked.text, text);
  assert.deepEqual([picked.buy, picked.sell].map((rows) => rows.map((r) => r.horizon)), [[5, 20], [5, 60]]);
  assert.equal(pickRecord(report, "amount", "frgn"), null);
});

test("축은 0과 비용을 늘 담고 눈금은 다섯 칸을 넘지 않는다", () => {
  const far = intervalScale([row("sell", 60, -2.55, -0.98)], 0.43);
  assert.deepEqual([far.min, far.max, far.ticks], [-3, 1, [-3, -2, -1, 0, 1]]);
  assert.equal(far.at(0), 75);
  const near = intervalScale([row("buy", 5, 0.1, 0.2), row("buy", 20, null, null)], 0.43);
  assert.deepEqual(near.ticks, [0, 0.2, 0.4, 0.6]);
  for (const [low, high] of [[-0.04, 0.03], [-7.7, 3.1], [-31, 88], [0, 0]]) {
    const { min, max, ticks, at } = intervalScale([row("buy", 5, low, high)], 0.43);
    assert.ok(min <= Math.min(0, low) && max >= Math.max(0.43, high));
    assert.ok(ticks.length <= 7 && ticks.includes(0));
    assert.ok(at(low) >= 0 && at(high) <= 100);
  }
});

test("같은 결과라도 산 쪽과 판 쪽의 말이 다르다", () => {
  assert.equal(outcomeLabel("buy", "more"), "비용 빼고도 더 올랐다");
  assert.equal(outcomeLabel("sell", "more"), "오히려 더 올랐다");
  assert.equal(outcomeLabel("buy", "less"), outcomeLabel("sell", "less"));
  assert.equal(outcomeLabel("sell", "short"), "표본 부족");
});
