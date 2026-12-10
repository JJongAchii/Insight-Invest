import test from "node:test";
import assert from "node:assert/strict";
import {
  bandIndex, bandSegments, basisText, calculatedText, contributionText, directionText, formulaLines, historyText,
  inputBasisLine, inputKey, inputValueText, missingText, staleText, tieText,
} from "../src/lib/riskGauge.mjs";

// /regime/gauge 입력 네 개 — 12-10 실데이터 모양(설계 §3.1), API가 반올림한 값.
const curve = {
  name: "Yield curve (10Y-2Y)", value: 0.18, unit: "%p", signal_value: 0.18, percentile: 22.5, score: 77.5, weight: 0.25,
  as_of: "2026-12-08", key: "yield_curve", cadence: "daily", signal_unit: "%p", history_start: "1980-01-02",
  n_obs: 11734, n_equal: 30, contribution: 19.38, stale: false, stale_by: null,
};
const hy = {
  name: "High yield credit", value: 3.63, unit: "%p", signal_value: -0.003012, percentile: 30.9, score: 69.1, weight: 0.25,
  as_of: "2026-12-07", key: "hy_credit", cadence: "daily", signal_unit: "pct", history_start: "2008-07-01",
  n_obs: 4640, n_equal: 0, contribution: 17.28, stale: false, stale_by: null,
};
const vix = {
  name: "VIX", value: 23.26, unit: "pt", signal_value: 23.26, percentile: 77.1, score: 77.1, weight: 0.25,
  as_of: "2026-12-07", key: "vix", cadence: "daily", signal_unit: "pt", history_start: "1990-01-02",
  n_obs: 9333, n_equal: 12, contribution: 19.28, stale: false, stale_by: null,
};
const unemployment = {
  name: "Unemployment momentum", value: 0, unit: "%p", signal_value: 0, percentile: 0, score: 0, weight: 0.25,
  as_of: "2026-11-01", key: "unemployment", cadence: "monthly", signal_unit: "%p", history_start: "1980-12-01",
  n_obs: 551, n_equal: 227, contribution: 0, stale: false, stale_by: null,
};
const all = [curve, hy, vix, unemployment];
const calculatedAt = "2026-12-10T09:12:33.123456+09:00";

test("values carry the unit the input is scored in", () => {
  assert.equal(inputValueText(curve), "0.18%p");
  assert.equal(inputValueText(hy), "−0.3% (OAS 3.63%p)");
  assert.equal(inputValueText(vix), "23.26");
  assert.equal(inputValueText(unemployment), "0.00%p");
  assert.equal(inputValueText({ ...curve, signal_value: -0.25, value: -0.25 }), "−0.25%p");
  // 옛 응답(signal_unit 없음)·OAS가 없어 표시값이 곧 상대수익인 경우
  assert.equal(inputValueText({ name: "High yield credit", value: -0.003, signal_value: -0.003 }), "−0.3%");
  assert.equal(inputValueText({ name: "VIX" }), "—");
});

test("daily inputs show a date and monthly inputs the reference month", () => {
  assert.equal(basisText(curve, calculatedAt), "12월 8일");
  assert.equal(basisText(unemployment, calculatedAt), "11월분");
  assert.equal(basisText({ ...curve, as_of: "2025-12-31" }, "2026-01-02T09:00:00+09:00"), "2025년 12월 31일");
  assert.equal(basisText({ name: "Unemployment momentum", as_of: "2026-10-01" }), "10월분"); // 옛 응답도 월간으로 읽는다
});

test("each row discloses sub-score, contribution, history, direction and ties", () => {
  assert.equal(contributionText(curve), "77.5 × 25% = 19.4");
  assert.equal(contributionText(unemployment), "0.0 × 25% = 0.0");
  assert.equal(historyText(curve), "1980년 이후 11,734일 중 22.5%가 지금보다 낮음");
  assert.equal(historyText(unemployment), "1980년 이후 551개월 중 0.0%가 지금보다 낮음");
  assert.equal(historyText({ name: "VIX", percentile: 77.1 }), null);
  assert.equal(directionText(curve), "낮을수록 위험 점수 상승");
  assert.equal(directionText(hy), "낮을수록 위험 점수 상승");
  assert.equal(directionText(vix), "높을수록 위험 점수 상승");
  assert.equal(tieText(unemployment), "같은 값 227개월(41%) — 동률은 '지금보다 낮음'에 세지 않습니다.");
  assert.equal(tieText(curve), null); // 30/11,734 < 5%
  assert.equal(tieText({ ...vix, n_equal: 467 }), "같은 값 467일(5%) — 동률은 '지금보다 낮음'에 세지 않습니다.");
});

test("stale inputs say by how much", () => {
  assert.equal(staleText(curve), null);
  assert.equal(staleText({ ...curve, stale: true, stale_by: 9 }), "지연 9일");
  assert.equal(staleText({ ...unemployment, stale: true, stale_by: 3 }), "지연 3개월");
});

test("the data-state line groups inputs by basis and states the KST calculation time", () => {
  assert.equal(inputBasisLine(all, calculatedAt), "입력 기준 12월 8일(금리차)·12월 7일(HY·VIX)·11월분(실업률)");
  assert.equal(inputBasisLine([], calculatedAt), null);
  assert.equal(calculatedText(calculatedAt), "계산 12월 10일 09:12");
  assert.equal(calculatedText("2026-12-10T00:12:00+00:00"), "계산 12월 10일 09:12");
  assert.equal(calculatedText(undefined), null);
});

test("bands come from the API and follow the server's inclusive-neutral rule", () => {
  const bands = [35, 65];
  assert.deepEqual([34.9, 35, 55.9, 65, 65.1].map((score) => bandIndex(score, bands)), [0, 1, 1, 1, 2]);
  assert.equal(bandIndex(50, undefined), null);
  assert.equal(bandIndex(null, bands), null);
  assert.deepEqual(bandSegments(bands), [
    { name: "낮음", from: 0, to: 35 },
    { name: "중립", from: 35, to: 65 },
    { name: "높음", from: 65, to: 100 },
  ]);
  assert.deepEqual(bandSegments([65, 35]), []);
  assert.deepEqual(bandSegments(undefined), []);
});

test("the formula line counts inputs and weights from the response", () => {
  assert.deepEqual(formulaLines(all), [
    "점수 = 네 하위 점수의 평균(각 25%). 하위 점수는 지금 값이 그 입력의 과거 관측 가운데 어디인지(백분위)입니다.",
    "0 = 네 입력 모두 과거 가운데 가장 덜 위험한 쪽, 100 = 모두 가장 위험한 쪽",
  ]);
  assert.deepEqual(formulaLines([]), []);
  assert.match(formulaLines([{ ...curve, weight: 0.5 }, { ...vix, weight: 0.5 }, { ...hy, weight: 0 }])[0], /세 하위 점수의 가중 평균\./);
});

test("missing inputs name what is absent; old responses map names to keys", () => {
  assert.equal(missingText(["vix"]), "VIX 값이 없어 점수를 내지 않았습니다");
  assert.equal(missingText(["hy_credit", "unemployment"]), "하이일드 상대성과·실업률 상승폭 값이 없어 점수를 내지 않았습니다");
  assert.equal(missingText([]), null);
  assert.equal(missingText(undefined), null);
  assert.deepEqual(
    ["Yield curve (10Y-2Y)", "High yield credit", "VIX", "Unemployment momentum", "Other"].map((name) => inputKey({ name })),
    ["yield_curve", "hy_credit", "vix", "unemployment", null],
  );
});
