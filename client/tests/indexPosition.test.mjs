import test from "node:test";
import assert from "node:assert/strict";
import {
  CARD_INDICES, COLUMNS, DEFAULT_SORT, GROUP_PARAM, cardLine, columnWidth, firstSort, groupParam, levelText, monthX, nextSort, rangeText, sampleLabel,
  sectorHref, sectorIds, sectorKey, selectedGroups, sortRows, sortWords, sparkLayout, sparkSegments, textWidth, toggleGroup,
} from "../src/lib/indexPosition.mjs";

const GROUPS = [
  { id: "market", default: true },
  { id: "size", default: false },
  { id: "kospi", default: true },
  { id: "kosdaq", default: true },
  { id: "other", default: false },
];

test("chips read from the short URL key: absent means the defaults, empty means none, unknown ids drop", () => {
  assert.equal(GROUP_PARAM, "pos");
  assert.deepEqual(selectedGroups(null, GROUPS), ["market", "kospi", "kosdaq"]);
  assert.deepEqual(selectedGroups("", GROUPS), []);
  assert.deepEqual(selectedGroups("other,size,bogus", GROUPS), ["size", "other"], "Report order, not click order");
});

test("chips write the URL key back, and the defaults clear it", () => {
  assert.equal(groupParam(["kosdaq", "market", "kospi"], GROUPS), null);
  assert.equal(groupParam([], GROUPS), "");
  assert.equal(groupParam(["other", "market"], GROUPS), "market,other");
  const added = toggleGroup(["market", "kospi", "kosdaq"], "size", GROUPS);
  assert.deepEqual(added, ["market", "size", "kospi", "kosdaq"]);
  assert.equal(groupParam(added, GROUPS), "market,size,kospi,kosdaq");
  const removed = toggleGroup(added, "size", GROUPS);
  assert.equal(groupParam(removed, GROUPS), null, "Back to the defaults round-trips to no key");
  assert.deepEqual(selectedGroups(groupParam(added, GROUPS), GROUPS), added);
});

const row = (code, name, values = {}) => ({
  code, display_name: name, close: 100, chg_1y: 0, vs_mean: 0, pctile: 50, from_high: 0, range52: 0.5,
  chg_window: 0, years: 10, ...values,
});

test("the default sort is position high to low, with short samples last", () => {
  const rows = [
    row("a", "가", { pctile: 20 }),
    row("b", "나", { pctile: null }),
    row("c", "다", { pctile: 95 }),
    row("d", "라", { pctile: 60 }),
  ];
  assert.deepEqual(DEFAULT_SORT, { key: "pctile", dir: "desc" });
  assert.deepEqual(sortRows(rows, DEFAULT_SORT).map((item) => item.code), ["c", "d", "a", "b"]);
  assert.deepEqual(sortRows(rows, { key: "pctile", dir: "asc" }).map((item) => item.code), ["a", "d", "c", "b"],
    "Missing values stay last in either direction");
  assert.deepEqual(rows.map((item) => item.code), ["a", "b", "c", "d"], "The input is not reordered");
});

test("every column sorts, ties fall back to the name, and the trend sorts by the window change", () => {
  const rows = [
    row("2", "코스닥 화학", { close: 3000, chg_1y: null, chg_window: -0.2, years: 2.5, from_high: -0.3 }),
    row("1", "코스피 화학", { close: 3000, chg_1y: 0.1, chg_window: 0.4, years: 10, from_high: 0 }),
    row("3", "KRX 반도체", { close: 5000, chg_1y: -0.05, chg_window: 1.2, years: 10, from_high: -0.1 }),
  ];
  const codes = (sort) => sortRows(rows, sort).map((item) => item.code);
  assert.deepEqual(codes({ key: "name", dir: "asc" }), ["2", "1", "3"], "Korean collation: Hangul before Latin");
  assert.deepEqual(codes({ key: "close", dir: "desc" }), ["3", "2", "1"], "Equal closes read by name");
  assert.deepEqual(codes({ key: "chg_1y", dir: "desc" }), ["1", "3", "2"]);
  assert.deepEqual(codes({ key: "trend", dir: "desc" }), ["3", "1", "2"]);
  assert.deepEqual(codes({ key: "sample", dir: "asc" }), ["2", "1", "3"], "Equal samples read by name");
  assert.deepEqual(codes({ key: "from_high", dir: "desc" }), ["1", "3", "2"], "Nearest the high first");
  assert.deepEqual(COLUMNS.map((column) => column.key),
    ["name", "close", "chg_1y", "vs_mean", "pctile", "from_high", "range52", "trend", "sample"]);
});

test("a header click flips the same column and starts a new one at its first direction", () => {
  assert.deepEqual(nextSort(DEFAULT_SORT, "pctile"), { key: "pctile", dir: "asc" });
  assert.deepEqual(nextSort({ key: "pctile", dir: "asc" }, "pctile"), { key: "pctile", dir: "desc" });
  assert.deepEqual(nextSort(DEFAULT_SORT, "chg_1y"), { key: "chg_1y", dir: "desc" });
  assert.deepEqual(nextSort(DEFAULT_SORT, "name"), { key: "name", dir: "asc" });
  assert.deepEqual(firstSort("trend"), { key: "trend", dir: "desc" }, "The phone's sort menu starts like a header click");
  assert.equal(sortWords(DEFAULT_SORT), "큰 값부터");
  assert.equal(sortWords({ key: "name", dir: "asc" }), "가나다순");
});

test("levels, ranges and samples read the way the table writes them", () => {
  assert.equal(levelText(2610.35), "2,610.35");
  assert.equal(levelText(48123.4), "48,123.40");
  assert.equal(levelText(null), "—");
  assert.equal(rangeText(0.853), "85%");
  assert.equal(rangeText(0), "0%");
  assert.equal(rangeText(null), "—");
  assert.equal(sampleLabel({ since_launch: false, launch: "1983-01-04", years: 10 }), "10년");
  assert.equal(sampleLabel({ since_launch: true, launch: "2021-03-15", years: 5.7 }), "2021년 발표부터");
});

test("phone columns are as wide as their widest value, never narrower than what Chrome draws", () => {
  // Widths Chrome drew at 13px for these texts (Pretendard, tabular figures).
  const drawn = { "48,123.45": 62.5, "123,456.78": 70.48, "+123.4%": 54.61, "−58.4%": 46.59, "하위 33%": 52.92, "표본 부족": 48.22 };
  for (const [text, width] of Object.entries(drawn)) {
    assert.ok(textWidth(text) >= width && textWidth(text) <= width + 3, `${text}: ${textWidth(text)} vs ${width}`);
  }
  assert.equal(columnWidth(["2,610.35", "48,123.45", "—"]), Math.ceil(textWidth("48,123.45") + 1));
  assert.equal(columnWidth(["1.00"], 40), 40, "Never under the floor");
  assert.equal(columnWidth([]), 1);
});

test("names link to the sectors tab only for a KOSPI or KOSDAQ sector that tab can show", () => {
  assert.equal(sectorKey("전기·전자"), sectorKey("전기전자"));
  const ids = {
    KOSPI: sectorIds([{ id: "전기·전자", name: "전기·전자" }, { id: "화학", name: "화학" }]),
    KOSDAQ: sectorIds([{ id: "화학", name: "화학" }]),
  };
  assert.equal(sectorHref({ group: "kospi", name: "전기전자" }, ids),
    "/insight?tab=settled&section=sectors&kind=sector&market=KOSPI&group=%EC%A0%84%EA%B8%B0%C2%B7%EC%A0%84%EC%9E%90");
  assert.equal(sectorHref({ group: "kosdaq", name: "화학" }, ids),
    "/insight?tab=settled&section=sectors&kind=sector&market=KOSDAQ&group=%ED%99%94%ED%95%99");
  assert.equal(sectorHref({ group: "kospi", name: "제조" }, ids), null, "No such sector on that tab");
  assert.equal(sectorHref({ group: "k200", name: "화학" }, ids), null, "Other groups never link");
  assert.equal(sectorHref({ group: "kosdaq", name: "화학" }, { KOSPI: ids.KOSPI }), null, "Unknown list, no link");
  assert.equal(sectorIds(undefined).size, 0);
});

test("dates sit on a month axis that starts at the window's first month", () => {
  assert.equal(monthX("2026-01-31", "2026-01"), 1);
  assert.equal(monthX("2026-02-14", "2026-01"), 1.5);
  assert.equal(monthX("2027-01-31", "2026-01"), 13);
});

const SPARK = {
  spark: { start: "2026-01", values: [110, null, 120, 115] },
  high: 130, high_date: "2026-03-10",
  low: 90, low_date: "2026-01-05",
};

test("the trend line keeps a gap month empty, passes through the window's high and low, and ends on as-of", () => {
  const segments = sparkSegments(SPARK, "2026-04-15");
  assert.equal(segments.length, 2, "The empty February splits the line");
  assert.deepEqual(segments[0], [[5 / 31, 90], [1, 110]], "The low on 5 January comes before the January close");
  assert.deepEqual(segments[1], [[2 + 10 / 31, 130], [3, 120], [3.5, 115]], "The high and the as-of close");
});

test("an extreme on a point's own day replaces that point instead of adding one", () => {
  const segments = sparkSegments({ ...SPARK, high: 115.4, high_date: "2026-04-15" }, "2026-04-15");
  assert.deepEqual(segments.at(-1), [[3, 120], [3.5, 115.4]], "No second point on 15 April");
  assert.equal(segments.flat().length, 4);
});

test("the layout puts the high at the top, the low at the bottom, inside the padding", () => {
  const layout = sparkLayout(SPARK, "2026-04-15", 112, 28, 3);
  assert.deepEqual(layout.high, { x: Math.round((3 + ((2 + 10 / 31 - 5 / 31) / (3.5 - 5 / 31)) * 106) * 10) / 10, y: 3 });
  assert.deepEqual(layout.low, { x: 3, y: 25 });
  assert.equal(layout.paths.length, 2);
  assert.match(layout.paths[1], /L109 /, "The as-of point sits at the right edge");
  const flat = sparkLayout({ spark: { start: "2026-01", values: [100] }, high: 100, high_date: "2026-01-20", low: 100,
    low_date: "2026-01-20" }, "2026-01-20", 112, 28);
  assert.deepEqual(flat.high, { x: 56, y: 14 }, "One flat point sits in the middle");
});

test("the index card line reads the position and both baselines, and says when the sample is short", () => {
  const ten = { short: false, pctile: 96.2, median: 2610.35, p05: 1960.1, since_launch: false, launch: "1983-01-04" };
  assert.equal(cardLine(ten), "10년 중 상위 4% · 10년 중앙값 2,610.35 · 하위 5% 선 1,960.10");
  assert.equal(cardLine({ ...ten, pctile: 0.2 }), "10년 중 하위 1% · 10년 중앙값 2,610.35 · 하위 5% 선 1,960.10", "Never 0%");
  assert.equal(cardLine({ ...ten, pctile: 50 }), "10년 중 중간 · 10년 중앙값 2,610.35 · 하위 5% 선 1,960.10");
  assert.equal(
    cardLine({ ...ten, since_launch: true, launch: "2021-02-15" }),
    "2021년 발표 이후 상위 4% · 중앙값 2,610.35 · 하위 5% 선 1,960.10",
  );
  assert.equal(cardLine({ ...ten, short: true, pctile: null, median: null, p05: null }), "표본 부족(3년 미만)");
  assert.deepEqual(CARD_INDICES.map((index) => index.name), ["코스피", "코스닥"]);
});
