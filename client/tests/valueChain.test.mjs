import test from "node:test";
import assert from "node:assert/strict";
import {
  CHAIN_PARAM,
  basisPlace,
  basisShareText,
  DEFAULT_PERIOD,
  PERIOD_PARAM,
  WIDE_MIN,
  isWide,
  pickChain,
  pickPeriod,
  placeOf,
  railPart,
  revenueShareText,
  stageCandidatesText,
  signOf,
  statusLabel,
  stockHref,
  toggleStage,
  UNSTAGED_KEY,
  UNSTAGED_NAME,
  upCount,
  weightText,
} from "../src/lib/valueChain.mjs";
import { REPORT } from "./valueChain.fixtures.mjs";

const CHAINS = [
  { key: "semiconductor", name: "반도체", stages: [{ key: "S1", name: "설계" }, { key: "S4", name: "소자" }] },
  { key: "battery", name: "2차전지", stages: [{ key: "B6", name: "셀" }] },
  { key: "shipbuilding", name: "조선", stages: [{ key: "H3", name: "조선소" }] },
];
const PERIODS = [{ key: "1d" }, { key: "1w" }, { key: "1m" }];

test("chips keep their own URL keys, apart from the sector map's period", () => {
  assert.equal(CHAIN_PARAM, "chain");
  assert.equal(PERIOD_PARAM, "chain_period");
  assert.notEqual(PERIOD_PARAM, "period");
  assert.equal(DEFAULT_PERIOD, "1m");
});

test("the chain chip reads the URL, and an absent or unknown key falls back to the report's first chain", () => {
  assert.equal(pickChain(CHAINS, "battery"), "battery");
  assert.equal(pickChain(CHAINS, null), "semiconductor");
  assert.equal(pickChain(CHAINS, ""), "semiconductor");
  assert.equal(pickChain(CHAINS, "aerospace"), "semiconductor");
  assert.equal(pickChain([], "battery"), null);
});

test("the period chip reads the URL and defaults to 1개월", () => {
  assert.equal(pickPeriod(PERIODS, "1w"), "1w");
  assert.equal(pickPeriod(PERIODS, null), "1m");
  assert.equal(pickPeriod(PERIODS, "3m"), "1m", "A period the report does not have is not shown");
  assert.equal(pickPeriod([{ key: "1d" }, { key: "1w" }], null), "1w", "Without 1개월, the longest period");
  assert.equal(pickPeriod([], "1w"), null);
});

test("the station map lies across from 720px of its own width, and stacks below", () => {
  assert.equal(WIDE_MIN, 720);
  assert.equal(isWide(719.5), false);
  assert.equal(isWide(720), true);
  assert.equal(isWide(1126), true);
  assert.equal(isWide(0), false, "Before the first measurement the map stacks");
});

test("the rail runs from the first station's mark to the last one's", () => {
  assert.equal(railPart(0, 1), "only");
  assert.equal(railPart(0, 4), "first");
  assert.equal(railPart(1, 4), "middle");
  assert.equal(railPart(2, 4), "middle");
  assert.equal(railPart(3, 4), "last");
});

test("one station opens at a time, and pressing the open one closes it", () => {
  assert.equal(toggleStage(null, "S1"), "S1");
  assert.equal(toggleStage("S1", "S4"), "S4");
  assert.equal(toggleStage("S4", "S4"), null);
});

test("up/down colour follows the printed sign, so a value printed as zero stays uncoloured", () => {
  assert.equal(signOf("+12.0%"), 1);
  assert.equal(signOf("−3.5%"), -1);
  assert.equal(signOf("0.0%"), 0, "A tiny positive return printed as 0.0% is not green");
  assert.equal(signOf("0억"), 0);
  assert.equal(signOf("0원"), 0);
  assert.equal(signOf("−230만"), -1);
  assert.equal(signOf("—"), 0);
  assert.equal(signOf("-1.0%"), 0, "An ASCII hyphen is not the minus this screen writes");
});

test("status words come from the report, with the server's words when it has none", () => {
  const statuses = [
    { id: "aggregated", label: "집계" },
    { id: "thin", label: "거래 적음" },
    { id: "missing", label: "기준일 시세 없음" },
  ];
  assert.equal(statusLabel("thin", statuses), "거래 적음");
  assert.equal(statusLabel("missing", [{ id: "missing", label: "시세 없음(기준일)" }]), "시세 없음(기준일)");
  assert.equal(statusLabel("missing", []), "기준일 시세 없음");
  assert.equal(statusLabel("thin", undefined), "거래 적음");
  assert.equal(statusLabel("aggregated", undefined), "집계");
});

test("cap weights read as the server's sentences write them", () => {
  // module/value_chain.share_text: whole percent from 1%, one decimal below, and '0.1% 미만' under 0.05%.
  assert.equal(weightText(0.7234), "72%");
  assert.equal(weightText(0.725), "73%");
  assert.equal(weightText(0.006), "1%");
  assert.equal(weightText(0.004), "0.4%");
  assert.equal(weightText(0.0003), "0.1% 미만");
  assert.equal(weightText(1), "100%");
  assert.equal(weightText(null), "—");
});

test("the chain revenue share keeps one decimal at most and shows the bounds when the rows were mixed", () => {
  assert.equal(revenueShareText(92.4, null), "92.4%");
  assert.equal(revenueShareText(78, null), "78%");
  assert.equal(revenueShareText(50, null), "50%");
  assert.equal(revenueShareText(60, { lower: 60, upper: 75 }), "60~75%");
  assert.equal(revenueShareText(60.5, { lower: 60.5, upper: 75.25 }), "60.5~75.3%");
  assert.equal(revenueShareText(null, null), "—");
});

test("the rising count is the up ratio of the stocks the period counted", () => {
  assert.equal(upCount(0.333333, 3), 1);
  assert.equal(upCount(0.666667, 3), 2);
  assert.equal(upCount(0.5, 2), 1);
  assert.equal(upCount(0, 4), 0);
  assert.equal(upCount(null, 3), null);
  assert.equal(upCount(0.5, 0), null);
});

test("a name opens the stock screen when its meta id is known, and stock search otherwise", () => {
  assert.equal(stockHref("Q10001", 42), "/stock/42");
  assert.equal(stockHref("Q10001", undefined), "/stocksearch?q=Q10001");
  assert.equal(stockHref("Q1000A", null), "/stocksearch?q=Q1000A");
});

test("a member without a price is placed by its chain and stage names", () => {
  assert.equal(placeOf({ chain: "semiconductor", stage: "S4" }, CHAINS), "반도체 · 소자");
  assert.equal(placeOf({ chain: "battery", stage: "B9" }, CHAINS), "2차전지 · B9");
  assert.equal(placeOf({ chain: "rail", stage: "R1" }, CHAINS), "rail · R1");
});

test("revenue rows keep two decimals at most, so they add up to the printed chain share", () => {
  assert.equal(basisShareText(33.07), "33.07%");
  assert.equal(basisShareText(20.45), "20.45%");
  assert.equal(basisShareText(10.5), "10.5%");
  assert.equal(basisShareText(100), "100%");
  assert.equal(basisShareText(0.004), "0%");
  assert.equal(basisShareText(null), "—");
  assert.equal(basisShareText(Number.NaN), "—");
});

test("a revenue row is placed by its chain and stage names, and a row outside every chain says so", () => {
  assert.equal(basisPlace({ chain: "shipbuilding", stage: "H3" }, CHAINS), "조선 · 조선소");
  assert.equal(basisPlace({ chain: null, stage: null }, CHAINS), "체인 비중에서 제외");
  assert.equal(basisPlace({ chain: "aerospace", stage: "A1" }, CHAINS), "aerospace · A1");
});

test("a member whose stage the filing cannot settle is placed by its chain and '단계 미정'", () => {
  assert.equal(placeOf({ chain: "semiconductor", stage: null }, CHAINS), "반도체 · 단계 미정");
  assert.equal(basisPlace({ chain: "semiconductor", stage: null }, CHAINS), "반도체 · 단계 미정");
});

test("stage candidates read as the chain's stage names joined by 또는, or listed with 중 하나 past two", () => {
  const chain = { stages: [{ key: "S1", name: "설계" }, { key: "S2", name: "소재·부품" }, { key: "S4", name: "소자" }] };
  assert.equal(stageCandidatesText(["S1", "S4"], chain), "설계 또는 소자");
  assert.equal(stageCandidatesText(["S1", "S2", "S4"], chain), "설계, 소재·부품, 소자 중 하나");
  assert.equal(stageCandidatesText(["S1", "S9"], chain), "설계 또는 S9");
  assert.equal(stageCandidatesText(null, chain), "—");
  assert.equal(stageCandidatesText([], chain), "—");
});

test("the 단계 미정 block keeps the server's key and name", () => {
  const block = REPORT.chains.find((chain) => chain.unstaged)?.unstaged;
  assert.ok(block, "The synthetic report (build_report's own output) has a 단계 미정 block");
  assert.equal(UNSTAGED_KEY, block.key);
  assert.equal(UNSTAGED_NAME, block.name);
});
