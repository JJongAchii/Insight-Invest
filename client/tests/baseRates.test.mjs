import test from "node:test";
import assert from "node:assert/strict";
import {
  asOfText, axisScale, binText, conclusion, coverageParts, dateText, diffText, episodeRows, headerChips, horizonSample,
  joinHorizons, lineLabel, marketOf, missingDays, monthEndText, position, sampleLine, signedPct, sinceText, tickText,
  tileOf, upText, verdictText,
} from "../src/lib/baseRates.mjs";
import { baseRatesReport } from "./regimeBaseRates.fixtures.mjs";

const report = baseRatesReport();
const kr = marketOf(report, "kr");
const us = marketOf(report, "us");
const [drawdown, trend, volatility, return20] = kr.states;

test("the region picks the market; a missing report or market reads as none", () => {
  assert.equal(kr.name, "코스피");
  assert.equal(us.name, "S&P 500");
  assert.equal(marketOf({ as_of: null }, "kr"), null);
  assert.equal(marketOf({}, "us"), null);
  assert.equal(marketOf(undefined, "us"), null);
});

test("header chips and data-state basis follow spec §4.6", () => {
  assert.deepEqual(headerChips(kr), ["1990년 이후 9,526거래일", "가격 지수(배당 제외)", "1·3·6·12개월 뒤"]);
  assert.deepEqual(headerChips(us), ["1927년 이후 24,852거래일", "가격 지수(배당 제외)", "1·3·6·12개월 뒤"]);
  assert.equal(asOfText(kr, "2026-12-10"), "기준 12월 9일 종가");
  assert.equal(asOfText(us, "2026-12-10"), "기준 12월 8일(미국) 종가");
  assert.equal(asOfText(kr, "2027-01-02"), "기준 2026년 12월 9일 종가");
  assert.deepEqual(missingDays(kr), ["7월 28일"]);
  assert.deepEqual(missingDays(us), []);
});

test("tiles: signed moves wear up/down tones, volatility and the 200-day distance stay neutral", () => {
  assert.deepEqual(tileOf(drawdown), {
    label: "고점 대비", value: "−42.3%", tone: "loss", baselines: ["구간 −30% 이하", "1990년 이후 하위 4%"],
  });
  assert.deepEqual(tileOf(trend), {
    label: "200일선 거리", value: "−19.2%", tone: "neutral", baselines: ["200일선 아래", "1990년 이후 하위 5%"],
  });
  assert.deepEqual(tileOf(volatility), {
    label: "20일 변동성", value: "56.7%", tone: "neutral", baselines: ["구간 상위 5%", "1990년 이후 상위 3%"],
  });
  assert.deepEqual(tileOf(return20), {
    label: "20일 수익률", value: "−2.1%", tone: "loss", baselines: ["구간 백분위 20~80%", "1990년 이후 하위 33%"],
  });
  const short = tileOf({ key: "volatility", value: null, available: false });
  assert.equal(short.value, "—");
  assert.deepEqual(short.baselines, ["이력이 짧아 오늘 구간을 정하지 못했습니다"]);
  assert.equal(binText({ key: "trend", label: "위" }), "200일선 위");
  assert.equal(sinceText({ since: "1928-01-30", pctile: 89.57 }), "1928년 이후 상위 10%");
});

test("sample lines: episodes, or the share of all days from 30%", () => {
  assert.equal(sampleLine(drawdown), "869~899일 · 8~9개 구간");
  assert.equal(sampleLine(trend), "3,991~4,015일 · 전체 날의 42~43%");
  assert.equal(horizonSample(drawdown.horizons[3]), "869일 · 8개 구간");
  assert.equal(horizonSample(us.states[1].horizons[1]), "7,872일 · 전체 날의 32%");
  assert.equal(sampleLine({ horizons: [] }), "표본 없음");
});

test("verdicts are symbol and word, never color alone", () => {
  assert.deepEqual(
    ["higher", "lower", "indistinct", "insufficient", "other"].map(verdictText),
    ["▲ 높음", "▼ 낮음", "― 구별 안 됨", "표본 부족", "—"],
  );
});

test("numbers: signed percent, %p differences and the share up", () => {
  assert.equal(signedPct(0.345876), "+34.6%");
  assert.equal(signedPct(-0.220379), "−22.0%");
  assert.equal(signedPct(-0.0004), "0.0%");
  assert.equal(signedPct(null), "—");
  assert.equal(diffText(0.305787), "+30.6%p");
  assert.equal(diffText(-0.003406), "−0.3%p");
  assert.equal(diffText(undefined), "—");
  assert.equal(upText(0.7675), "77%");
});

test("chart titles restate the verdicts in horizon order", () => {
  assert.equal(conclusion(drawdown), "12개월 뒤가 아무 날보다 높았습니다");
  assert.equal(conclusion(us.states[1]), "1·3·6개월 뒤가 아무 날보다 낮았습니다");
  assert.equal(conclusion(trend), "네 기간 모두 아무 날과 구별되지 않았습니다");
  assert.equal(conclusion(us.states[2]), "네 기간 모두 아무 날과 구별되지 않았거나 표본이 부족했습니다");
  const mixed = { horizons: drawdown.horizons.map((h, i) => ({ ...h, verdict: i === 0 ? "lower" : i === 3 ? "higher" : "indistinct" })) };
  assert.equal(conclusion(mixed), "12개월 뒤는 아무 날보다 높았고, 1개월 뒤는 낮았습니다");
  const thin = { horizons: drawdown.horizons.map((h) => ({ ...h, verdict: "insufficient" })) };
  assert.equal(conclusion(thin), "네 기간 모두 표본이 부족했습니다");
  assert.equal(joinHorizons(["1개월", "3개월", "6개월"]), "1·3·6개월");
});

test("the shared axis holds every p10–p90 and zero, on clean ticks", () => {
  const scale = axisScale(drawdown);
  assert.ok(scale.lo <= -0.258061 && scale.hi >= 1.481747);
  assert.deepEqual(scale.ticks.map(tickText), ["−50%", "0%", "+50%", "+100%", "+150%"]);
  assert.equal(position(0, scale), 25);
  assert.equal(position(scale.hi, scale), 100);
  const narrow = axisScale(return20);
  assert.ok(narrow.ticks.includes(0));
  assert.ok(narrow.lo <= -0.2547 && narrow.hi >= 0.5045);
  assert.equal(tickText(0.025), "+2.5%");
  assert.equal(tickText(-0.05), "−5%");
});

test("each dot has a readable name with median, share up, spread and n", () => {
  assert.equal(
    lineLabel(drawdown.horizons[3], "cond"),
    "12개월 뒤 · 같은 상태였던 날: 중앙값 +34.6%, 오른 비율 77%, 하위 10%~상위 10% −22.0% ~ +148.2%, 869일",
  );
  assert.match(lineLabel(drawdown.horizons[3], "all"), /^12개월 뒤 · 아무 날: 중앙값 \+4\.0%, 오른 비율 58%/);
});

test("episode rows flag the ongoing episode and medians from part of an episode", () => {
  const rows = episodeRows(drawdown);
  assert.equal(rows.length, 9);
  assert.deepEqual(rows[5], {
    key: "2008-10-08", period: "2008년 10월 8일~2009년 3월 31일", from: "2008년 10월 8일", to: "2009년 3월 31일",
    days: "116일", median: "+44.2%", tone: "gain", note: null, ongoing: false,
  });
  assert.equal(rows[8].ongoing, true);
  assert.equal(rows[8].median, "—");
  assert.equal(rows[8].note, "아직 12개월이 지나지 않았습니다");
  assert.equal(episodeRows({ episode_list: [{ start: "2020-01-02", end: "2020-03-02", days: 40, median_12m: -0.1, n_12m: 25 }] })[0].note, "25일로 계산");
  assert.deepEqual(episodeRows(trend), []);
});

test("coverage line: period, days, the skipped day and the bootstrap count", () => {
  assert.deepEqual(coverageParts(kr, report.method), {
    label: "코스피 1990년 1월 3일~2026년 12월 9일",
    covered: 9526,
    unit: "거래일",
    extra: "빠진 거래일 1일(2026년 7월 28일) 건너뜀 · 부트스트랩 500회",
  });
  assert.equal(coverageParts(us, report.method).extra, "빠진 거래일 점검 안 함(같은 원천의 대조 지수 없음) · 부트스트랩 500회");
  assert.equal(coverageParts(null, report.method), null);
  assert.equal(dateText("2026-07-28", { withYear: true }), "2026년 7월 28일");
});

test("phase performance reads its month-end basis in words", () => {
  assert.equal(monthEndText("2026-11-30", "2026-12-10"), "11월 말까지");
  assert.equal(monthEndText("2025-12-31", "2026-01-05"), "2025년 12월 말까지");
  assert.equal(monthEndText(null, "2026-12-10"), "—");
});
