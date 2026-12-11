// Institutional forecasts against our own data (institutions spec 2026-12-10 §2.4, §7): chip words, head sentences,
// the verdict line and the chart's marks. Synthetic firms and numbers.
import test from "node:test";
import assert from "node:assert/strict";
import {
  FIRM_SLOTS, actualValue, checkChip, checkNote, distanceText, forecastChart, forecastValue, forecastWhen,
  headSentences, keepApart, kstDay, niceScale, observedPeriod, periodEnd, timeTicks, verdictLines,
} from "../src/lib/forecastChecks.mjs";

const NOW = { value: 7257.0801, date: "2026-12-08" };
const open = (position, distance, extra = {}) => ({
  state: "open", position, distance, distance_unit: "pct", period_end: "2026-12-31", weekdays_left: 17, actual: NOW,
  ...extra,
});
const item = (firm, value, high, check, extra = {}) => ({
  doc: { firm, date: "2026-11-27T08:12:20+00:00" }, period: "2026", basis: "year_end", value, value_high: high,
  unit: "index", check, ...extra,
});
const group = (items, extra = {}) => {
  const lows = items.map((i) => i.value);
  const highs = items.map((i) => i.value_high ?? i.value);
  return { period: "2026", basis: "year_end", unit: "index", min: Math.min(...lows), max: Math.max(...highs), items, ...extra };
};
const LEVEL = {
  variable: "sp500_level", kind: "level", source: "S&P 500 지수(^GSPC)", unit: "index", latest: NOW,
  series: [{ date: "2024-12-13", value: 6000 }, { date: "2025-06-13", value: 6500 }, NOW],
};

test("forecast words keep their old form", () => {
  assert.equal(forecastValue(7800, 8000, "index"), "7,800–8,000");
  assert.equal(forecastValue(4.25, null, "pct"), "4.25%");
  assert.equal(forecastValue(1.14, 1.18, "usd"), "$1.14–1.18");
  assert.equal(forecastValue(80, undefined, "usd_per_bbl"), "$80/배럴");
  assert.equal(forecastValue(-0.5, 1.25, "pct"), "\u22120.5–1.25%");
  assert.equal(forecastWhen("2027", "year_end"), "2027년 말");
  assert.equal(forecastWhen("2027-H1", "annual_average"), "2027년 상반기 평균");
  assert.equal(forecastWhen("2026", "q4_over_q4"), "2026년 4분기 · 전년 4분기 대비");
  assert.equal(forecastWhen("2027-Q2", "unclear"), "2027년 2분기 · 기준 불명");
});

test("period ends and our own values read like the server's", () => {
  assert.equal(periodEnd("2026"), "2026-12-31");
  assert.equal(periodEnd("2027-Q2"), "2027-06-30");
  assert.equal(periodEnd("2028-Q1"), "2028-03-31");
  assert.equal(periodEnd("2027-H1"), "2027-06-30");
  assert.equal(periodEnd("someday"), null);
  assert.equal(actualValue(7257.0801, "index"), "7,257");
  assert.equal(actualValue(812.345, "index"), "812.35");
  assert.equal(actualValue(5.01, "pct"), "5.01%");
  assert.equal(actualValue(1.0841, "usd"), "$1.0841");
  assert.equal(actualValue(160.55, "jpy"), "160.55엔");
  assert.equal(actualValue(1316.84, "krw"), "1,316.8원");
  assert.equal(actualValue(3.7173, "pct", 1), "3.7%");
  assert.equal(distanceText(7.4812, "pct"), "+7.5%");
  assert.equal(distanceText(-0.26, "pp"), "−0.26%p");
  assert.equal(distanceText(null, "pct"), "");
  assert.equal(kstDay("2026-11-27T20:30:00+00:00"), "2026-11-28", "a UTC evening is the next KST day");
});

test("the chip is a symbol and words, never a colour: the four kinds and the rest", () => {
  assert.deepEqual(checkChip(open("below", 7.4812), "index"), { lead: "", symbol: "▼", text: "범위 아래 · 하단까지 +7.5%" });
  assert.deepEqual(
    checkChip(open("above", -0.26, { distance_unit: "pp", actual: { value: 5.01, date: "2026-12-07" } }), "pct"),
    { lead: "", symbol: "▲", text: "범위 위 · 상단까지 −0.26%p" },
  );
  assert.deepEqual(checkChip(open("within", null), "index"), { lead: "", symbol: "●", text: "범위 안" });
  const ended = { ...open("below", -4.9744), state: "ended", weekdays_left: null, actual: { value: 7412, date: "2026-12-31" } };
  assert.deepEqual(checkChip(ended, "index"), { lead: "실제 7,412 · ", symbol: "▼", text: "범위 아래(−5.0%)" });
  const none = { state: "no_data", position: null, distance: null, distance_unit: null, period_end: null, weekdays_left: null, actual: null };
  assert.deepEqual(checkChip(none, "index"), { lead: "", symbol: "", text: "우리 자료에 없음" });
  assert.equal(checkChip({ ...none, state: "basis_differs", actual: NOW }, "index").text, "기준이 달라 판정 안 함");
  assert.equal(checkChip({ ...none, state: "observed_only" }, "pct").text, "직접 비교 아님");
  assert.equal(checkChip({ ...none, state: "awaiting" }, "index").text, "실제 값 대기");
  assert.equal(checkChip(undefined, "index"), null, "an API from before the checks shows no chip");
});

test("every check names our observation date and the forecast's document date", () => {
  const docDate = "2026-11-27T08:12:20+00:00";
  assert.equal(checkNote(open("below", 7.48), { unit: "index", docDate }), "지금 7,257(12월 8일) · 11월 27일 자료");
  const ended = { ...open("below", -4.97), state: "ended", actual: { value: 7412, date: "2026-12-31" } };
  assert.equal(checkNote(ended, { unit: "index", docDate, relativeTo: "2027-01-05" }), "2026년 12월 31일 관측 · 2026년 11월 27일 자료");
  const macro = { ...open(null, null), state: "observed_only", position: null, actual: { value: 3.7173, date: "2026-09-01" } };
  assert.equal(
    checkNote(macro, { unit: "pct", variable: "us_cpi", docDate, relativeTo: "2026-12-08" }),
    "최근 관측 9월 전년비 3.7% · 11월 27일 자료",
  );
  assert.equal(observedPeriod("us_real_gdp", "2026-07-01", "2026-12-08"), "3분기");
  assert.equal(observedPeriod("us_cpi", "2025-12-01", "2026-12-08"), "2025년 12월");
  const waiting = { ...open(null, null), state: "awaiting", position: null, actual: null };
  assert.equal(checkNote(waiting, { unit: "index", docDate, relativeTo: "2027-01-02" }), "2026년 12월 31일 값이 아직 없음 · 2026년 11월 27일 자료");
  assert.equal(checkNote({ ...waiting, state: "no_data", period_end: null }, { unit: "index", docDate }), "");
});

test("one institution: the head sentence names the firm, the document date, our value and its date", () => {
  const groups = [group([item("Firm A", 7800, 8000, open("below", 7.4812))])];
  assert.deepEqual(headSentences({ name: "S&P 500 지수", variable: "sp500_level", groups, actual: LEVEL }), [
    "2026년 말 S&P 500 지수 — Firm A 7,800–8,000(11월 27일 자료). 지금 7,257(12월 8일)로 범위 아래, 하단까지 +7.5%, 남은 평일 17일.",
  ]);
});

test("several institutions: the range of all, the document dates and how many hold our value, nearest period first", () => {
  const later = (position, distance, firm, value, high, date) =>
    item(firm, value, high, open(position, distance, { period_end: "2027-12-31", weekdays_left: 276 }), {
      period: "2027", doc: { firm, date },
    });
  const y2027 = group(
    [later("below", 19.88, "Firm B", 8700, null, "2026-12-03T07:00:00+00:00"), later("below", 12.99, "Firm A", 8200, 8400, "2026-12-08T12:00:00+00:00")],
    { period: "2027" },
  );
  const y2026 = group([item("Firm A", 7800, 8000, open("below", 7.48))]);
  const [first, second] = headSentences({ name: "S&P 500 지수", variable: "sp500_level", groups: [y2027, y2026], actual: LEVEL });
  assert.match(first, /^2026년 말 S&P 500 지수 — Firm A/);
  assert.equal(
    second,
    "2027년 말 S&P 500 지수 — 기관 2곳 범위 8,200–8,700(12월 3일~12월 8일 자료). 지금 7,257(12월 8일)은 2곳 모두의 범위 아래, 남은 평일 276일.",
  );
  const rate = { ...LEVEL, variable: "us_10y", unit: "pct", latest: { value: 5.01, date: "2026-12-07" } };
  const at = (position, distance, firm, value, high) =>
    item(firm, value, high, open(position, distance, { distance_unit: "pp", actual: rate.latest }), { unit: "pct" });
  const mixed = group([at("above", -0.41, "Firm C", 4.6, null), at("within", null, "Firm A", 5, 5.5)], { unit: "pct" });
  assert.equal(
    headSentences({ name: "미국 10년 금리", variable: "us_10y", groups: [mixed], actual: rate })[0],
    "2026년 말 미국 10년 금리 — 기관 2곳 범위 4.6–5.5%(11월 27일 자료). 지금 5.01%(12월 7일)는 2곳 중 1곳의 범위 안, 남은 평일 17일.",
  );
});

test("a macro variable says what was observed and why it is not compared; a missing one says it is not ours", () => {
  const cpi = { variable: "us_cpi", kind: "macro", source: "FRED CPIAUCSL", unit: "pct", latest: { value: 3.7173, date: "2026-09-01" }, series: [] };
  const groups = [group([item("Firm A", 3, null, { state: "observed_only" }, { unit: "pct" })], { basis: "q4_over_q4", unit: "pct" })];
  assert.deepEqual(headSentences({ name: "미국 CPI", variable: "us_cpi", groups, actual: cpi }), [
    "미국 CPI의 최근 관측은 9월 전년비 3.7%입니다.",
    "전망은 4분기 대비 4분기, 관측은 그달 전년비라 직접 비교가 아닙니다.",
  ]);
  const none = { variable: "wti", kind: "none", source: null, unit: "usd_per_bbl", latest: null, series: [] };
  assert.deepEqual(headSentences({ name: "WTI", variable: "wti", groups: [], actual: none }), [
    "WTI는 우리 자료에 없는 변수라 지금 값과 비교하지 않습니다.",
  ]);
  assert.deepEqual(headSentences({ name: "WTI", variable: "wti", groups: [], actual: undefined }), []);
});

test("ended periods add a verdict line once the year is over, the waiting ones counted apart", () => {
  const ended = (position) => ({ ...open(position, null), state: "ended" });
  const groups = [
    group([item("Firm A", 7800, 8000, ended("below")), item("Firm B", 7300, 7500, ended("within")), item("Firm C", 7000, null, { ...open(null, null), state: "awaiting", position: null })]),
    group([item("Firm A", 8200, 8400, open("below", 12.99))], { period: "2027" }),
  ];
  assert.deepEqual(verdictLines(groups), ["2026년 말 판정: 2건 중 범위 안 1건 · 실제 값 대기 1건"]);
  assert.deepEqual(verdictLines([groups[1]]), []);
});

test("the chart puts each firm's range at its period's last day, side by side, in a fixed colour order", () => {
  const groups = [
    group([item("Firm B", 8700, null, open("below", 19.9, { period_end: "2027-12-31" }), { period: "2027" }), item("Firm A", 8200, 8400, open("below", 13, { period_end: "2027-12-31" }), { period: "2027" })], { period: "2027" }),
    group([item("Firm A", 7800, 8000, open("below", 7.5))]),
    group([item("Firm Z", 7000, null, { state: "basis_differs" })], { basis: "annual_average" }),
  ];
  const chart = forecastChart({ actual: LEVEL, groups });
  assert.deepEqual(chart.firms, [{ firm: "Firm A", slot: 1 }, { firm: "Firm B", slot: 3 }], "colour follows the firm, by name");
  const at2027 = chart.marks.filter((mark) => mark.end === "2027-12-31").map((m) => [m.firm, m.offset, m.point, m.low, m.high]);
  assert.deepEqual(at2027, [["Firm B", 0.5, true, 8700, 8700], ["Firm A", -0.5, false, 8200, 8400]]);
  assert.equal(chart.marks.length, 3, "an annual average has no period-end mark");
  assert.equal(chart.x[1], Date.UTC(2027, 11, 31));
  assert.deepEqual(chart.y, [Math.min(...LEVEL.series.map((point) => point.value)), 8700], "the data's span, line and marks");
  assert.deepEqual(chart.now, { t: Date.UTC(2026, 11, 8), date: "2026-12-08", value: 7257.0801 });
  assert.equal(forecastChart({ actual: { ...LEVEL, kind: "macro" }, groups }), null);
  assert.deepEqual(FIRM_SLOTS.slice(0, 2), [1, 3]);
});

test("ticks are round, time ticks fit their room, and colliding labels give way", () => {
  assert.deepEqual(niceScale(5900, 8700, 4), { domain: [5000, 9000], ticks: [5000, 6000, 7000, 8000, 9000] });
  assert.deepEqual(niceScale(4.1, 5.5, 4), { domain: [4, 5.5], ticks: [4, 4.5, 5, 5.5] });
  assert.deepEqual(niceScale(6000, 8000, 4), { domain: [6000, 8000], ticks: [6000, 6500, 7000, 7500, 8000] }, "a span already on round values stays");
  assert.deepEqual(niceScale(5, 5, 4).domain, [4.6, 5.4], "one value gets room around it");
  const t0 = Date.UTC(2024, 11, 13);
  const t1 = Date.UTC(2027, 11, 31);
  assert.deepEqual(timeTicks(t0, t1, 3).map((tick) => tick.label), ["2025년", "2026년", "2027년"]);
  assert.deepEqual(timeTicks(t0, t1, 8).map((tick) => tick.label), ["2025년", "7월", "2026년", "7월", "2027년", "7월"]);
  assert.deepEqual(
    timeTicks(Date.UTC(2025, 0, 10), t1, 8).map((tick) => tick.label),
    ["2025년 7월", "2026년", "7월", "2027년", "7월"],
    "a July before the first January names its year",
  );
  assert.deepEqual(keepApart([{ y: 10, id: "a" }, { y: 14, id: "b" }, { y: 40, id: "c" }], 12).map((l) => l.id), ["a", "c"]);
});
