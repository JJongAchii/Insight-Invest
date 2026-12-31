import test from "node:test";
import assert from "node:assert/strict";
import { fmtKrwChange } from "../src/lib/money.mjs";
import {
  PER_RULE, answerState, dayText, flowAmount, flowUnit, flowUnits, flowsNote, holdingBaseline, holdingStateText, holdingText, medianSpan, pointText, priceBaseline, priceText,
  rangeText, ratioBaseline, ratioDaysLine, ratioStateText, ratioText, shareText, shortDetail, spanWords, splitStateText, windowLine,
} from "../src/lib/stockPosition.mjs";

const M = "−";

test("the answer's state: not built, unknown, excluded or ready", () => {
  assert.equal(answerState(undefined), "not_built");
  assert.equal(answerState({ as_of: null }), "not_built");
  assert.equal(answerState({}), "not_built", "Other smokes answer {} for paths they do not know");
  assert.equal(answerState({ as_of: "2026-12-17" }), "not_built", "A dated answer without flows is not a report");
  assert.equal(answerState({ as_of: null, ticker: "000060", status: "unknown" }), "unknown");
  assert.equal(answerState({ as_of: "2026-12-17", ticker: "000060", status: "unknown" }), "unknown");
  const report = { as_of: "2026-12-17", status: "ok", flows: { rows: [] } };
  assert.equal(answerState(report), "ready");
  assert.equal(answerState({ ...report, status: "excluded" }), "excluded");
});

test("dates read as month and day, with the year when it differs", () => {
  assert.equal(dayText("2026-12-03", "2026-12-17"), "12월 3일");
  assert.equal(dayText("2019-05-02", "2026-12-17"), "2019년 5월 2일");
  assert.equal(dayText("2019-05-02"), "2019년 5월 2일");
  assert.equal(dayText(null), "—");
});

test("why the year is not split: only what the PER row does not already say", () => {
  const why = (state, end = null) => splitStateText({ state, end });
  assert.equal(why("ok"), null);
  assert.equal(why("loss", "then"), "1년 전 PER에 쓰던 결산이 적자라 이익과 PER로 나누지 않습니다.");
  assert.equal(why("unpublished", "then"), "1년 전에는 KRX가 PER을 내지 않아 이익과 PER로 나누지 않습니다.");
  assert.equal(why("tiny"), "이익이 아주 적어 이익과 PER로 나누지 않습니다.");
  assert.equal(why("rebased"), "1년 사이 기준가가 바뀐 날 KRX가 주당 이익을 같은 비율로 고치지 않아, 이익과 PER로 나누지 않습니다.");
  assert.equal(why("awaiting"), "KRX가 오늘 주당 이익을 내면 이익과 PER로 나눠 보여 드립니다.");
  for (const end of ["now", "both"]) assert.equal(why("loss", end), null, "The PER row says it");
  assert.equal(why("new"), null, "The 1-year change itself is missing");
  assert.equal(splitStateText(undefined), null, "Files from before the split");
  assert.equal(splitStateText(null), null);
});

test("levels: won with separators, PER one decimal and PBR two", () => {
  assert.equal(priceText(54300), "54,300원");
  assert.equal(priceText(87.3), "87.3원");
  assert.equal(priceText(null), "—");
  assert.equal(ratioText("per", 27.1), "27.1배");
  assert.equal(ratioText("per", 7561), "7,561.0배");
  assert.equal(ratioText("pbr", 1.5), "1.50배");
  assert.equal(ratioText("pbr", null), "—");
});

test("the window is named by its basis", () => {
  assert.equal(spanWords({ basis: "ten_years", origin: null }), "10년 중");
  assert.equal(spanWords({ basis: "listing", origin: "2019-03-05" }), "2019년 상장 이후");
  assert.equal(spanWords({ basis: "spac_merger", origin: "2020-07-01" }), "2020년 스팩 합병 이후");
  assert.equal(medianSpan("ten_years"), "10년");
  assert.equal(medianSpan("listing"), "상장 이후");
  assert.equal(medianSpan("spac_merger"), "스팩 합병 이후");
});

test("foreign holding reads in KRX's two decimals and percentage points", () => {
  assert.equal(holdingText(50.5), "50.50%");
  assert.equal(holdingText(0), "0.00%");
  assert.equal(holdingText(null), "—");
  assert.deepEqual([1.2, -0.35, 0, null].map(pointText), ["+1.20%p", `${M}0.35%p`, "0.00%p", "—"]);
  assert.equal(holdingBaseline({ value: 50.57, median: 54.2, pctile: 17.6 }, "ten_years"), "10년 중앙값 54.20%보다 낮음 · 하위 18%");
  assert.equal(holdingBaseline({ value: 3.1, median: 3.1, pctile: 61 }, "listing"), "상장 이후 중앙값 3.10% 부근 · 상위 39%");
  const listed = { basis: "listing" };
  assert.deepEqual(["collecting", "short", "rebased", "missing", "awaiting"].map((state) => holdingStateText({ state }, listed).title),
    ["과거 기록을 모으는 중", "표본 부족", "주식 수가 바뀐 날", "KRX 발표값 없음", "수집 준비 중"]);
  assert.equal(holdingStateText({ state: "short" }, { basis: "spac_merger" }).detail, "스팩 합병 3년 미만");
});

test("baselines read the way the spec writes them", () => {
  assert.equal(priceBaseline({ basis: "ten_years", median: 60260, p05: 41250 }), "10년 중앙값 60,260원 · 하위 5% 선 41,250원");
  assert.equal(
    ratioBaseline("per", { value: 9.8, median: 11.2, pctile: 18.2 }, "ten_years"),
    "10년 중앙값 11.2배보다 낮음 · 하위 18%",
    "Spec §2.2 example",
  );
  assert.equal(ratioBaseline("per", { value: 27.1, median: 15.4, pctile: 84.7 }, "ten_years"), "10년 중앙값 15.4배보다 높음 · 상위 15%");
  assert.equal(
    ratioBaseline("per", { value: 11.24, median: 11.21, pctile: 52 }, "listing"),
    "상장 이후 중앙값 11.2배 부근 · 상위 48%",
    "Equal once rounded to the shown digits",
  );
  assert.equal(ratioBaseline("pbr", { value: 0.9, median: 3.54, pctile: 0.5 }, "spac_merger"), "스팩 합병 이후 중앙값 3.54배보다 낮음 · 하위 1%");
  assert.equal(
    ratioBaseline("per", { value: 11.0, median: 11.2, pctile: 50 }, "ten_years"),
    "10년 중앙값 11.2배 부근 · 중간",
    "The server sentence calls the exact middle 부근 too",
  );
  assert.equal(ratioBaseline("per", { value: null, median: 11.2, pctile: null }, "ten_years"), "—");
});

test("a ratio without a position says why, never as 0", () => {
  assert.deepEqual(ratioStateText("per", { state: "loss", days: null, short_reason: null }).title, "적자라 PER 없음");
  assert.equal(ratioStateText("pbr", { state: "no_book", days: null, short_reason: null }).title, "자본이 0 이하라 PBR 없음");
  assert.equal(ratioStateText("per", { state: "unpublished", days: null, short_reason: null }).title, "KRX 발표값 없음");
  assert.match(ratioStateText("per", { state: "missing", days: null, short_reason: null }).detail, /리츠/);
  assert.deepEqual(ratioStateText("per", { state: "short", days: 403, short_reason: "days" }), {
    title: "표본 부족",
    detail: "PER이 있던 날 403일 · 3년치 거래일 미만",
  });
  assert.equal(ratioStateText("pbr", { state: "short", days: 500, short_reason: "listing" }, { basis: "listing" }).detail, "상장 3년 미만");
  assert.equal(ratioStateText("pbr", { state: "short", days: 500, short_reason: "listing" }, { basis: "spac_merger" }).detail, "스팩 합병 3년 미만");
  assert.equal(PER_RULE, "후행 이익 기준(KRX 발표 PER)");
});

test("sample and coverage lines", () => {
  assert.equal(shortDetail({ basis: "listing", origin: "2024-06-03" }), "2024년 6월 3일 상장 · 3년 미만");
  assert.equal(shortDetail({ basis: "spac_merger", origin: "2024-07-01" }), "2024년 7월 1일 스팩 합병 · 3년 미만");
  assert.equal(windowLine({ window_start: "2016-12-19", sessions: 2450 }, "2026-12-17"), "2016년 12월 19일 ~ 2026년 12월 17일 · 2,450거래일");
  assert.equal(windowLine({ window_start: "2026-03-02", sessions: 200 }, "2026-12-17"), "2026년 3월 2일 ~ 12월 17일 · 200거래일");
  assert.equal(ratioDaysLine("per", { days: 1429, dropped: 485 }), "PER 1,429일(값이 없던 485일 제외)");
  assert.equal(ratioDaysLine("pbr", { days: 2450, dropped: 0 }), "PBR 2,450일");
  assert.equal(ratioDaysLine("per", { days: null, dropped: null }), null);
  assert.equal(rangeText(0.853), "85%");
  assert.equal(rangeText(null), "—");
});

test("a flow column keeps one unit and small amounts do not vanish", () => {
  assert.equal(flowUnit([-2.95e12, 1.7e12, 1.25e12]), "조");
  assert.equal(flowUnit([-2.95e12, 3e10, 2e9]), "억", "A 300억 row keeps the column in 억");
  assert.equal(flowUnit([3.4e9, -2e7, null]), "억1");
  assert.equal(flowUnit([1.2e7, 0, -1.2e7]), "만");
  assert.equal(flowUnit([0, 0, null]), "억");
  assert.deepEqual(flowUnits([
    { d1: 1.2e7, d5: 3.4e8, d20: 2.3e10 },
    { d1: 0, d5: -2e7, d20: -1.1e9 },
    { d1: -1.2e7, d5: null, d20: 4e8 },
  ]), { d1: "만", d5: "억1", d20: "억" });
  assert.equal(flowAmount(-2.95e12, "조"), `${M}3.0조`);
  assert.equal(flowAmount(1.2e11, "억"), "+1,200억");
  assert.equal(flowAmount(3.44e9, "억1"), "+34.4억");
  assert.equal(flowAmount(-2e7, "억1"), `${M}0.2억`);
  assert.equal(flowAmount(4e6, "억1"), "0.0억");
  assert.equal(flowAmount(-1.234e7, "만"), `${M}1,234만`);
  assert.equal(flowAmount(0, "만"), "0만");
  assert.equal(flowAmount(null, "억"), "—");
});

test("the 20-session share of market cap keeps digits instead of reading 0", () => {
  assert.equal(shareText(0.0016), "+0.16%");
  assert.equal(shareText(-0.0028), `${M}0.28%`);
  assert.equal(shareText(0.00004), "+0.004%");
  assert.equal(shareText(0.0000004), "0.00%");
  assert.equal(shareText(null), "—");
});

test("server sentence amounts and the screen's change format are the same text", () => {
  // server/tests/test_stock_position.py::test_format_change_matches_the_screen
  const cases = [
    [1.15e12, "+1.2조"],
    [-2.9535e12, `${M}3.0조`],
    [-8.12e11, `${M}8,120억`],
    [9.996e9, "+100억"],
    [9.994e9, "+99.9억"],
    [1.234e9, "+12.3억"],
    [-9.4e7, `${M}9,400만`],
    [-2.3e6, `${M}230만`],
    [153_000, "+153,000원"],
    [0.4, "0원"],
  ];
  for (const [won, text] of cases) assert.equal(fmtKrwChange(won), text, String(won));
});

test("the flow note names a short history and the skipped days", () => {
  assert.equal(flowsNote({ observed: 20, as_of: "2026-12-17" }, []), null);
  assert.equal(
    flowsNote({ observed: 4, as_of: "2026-12-17" }, ["2026-12-03"]),
    "상장 뒤 수급 기록일이 4일이라 5·20일 합은 그 날들만 더했습니다. 수급이 통째로 빠진 12월 3일은 건너뛰고 앞 기록일로 20일을 채웠습니다.",
  );
});
