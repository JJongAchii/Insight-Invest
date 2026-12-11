// /insight 지수·시장폭 탭의 지수·업종 장기 위치표 (design spec 2026-12-11 index-stock-position §1.3–§1.6). Run against
// a local production server built and started with SITE_ACCESS_HASH = sha256("insight-local-ui-review"); every
// backend request is answered here, the report by the synthetic one in indexPosition.fixtures.mjs.
import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { fixtureFor } from "./marketExperience.fixtures.mjs";
import { AS_OF, EXCLUDED, GROUPS, METHOD_NOTES, ROWS, SECTOR_TAB, reportFor } from "./indexPosition.fixtures.mjs";
import { CARD_INDICES, DEFAULT_SORT, cardLine, levelText, sectorHref, sectorIds, sortRows } from "../src/lib/indexPosition.mjs";
import { capture, localBaseURL, newSmokeContext, noOverflow, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL("http://127.0.0.1:3156");
const output = await outputDir("/tmp/insight-index-position-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const URL_PATH = "/insight?tab=settled&section=overview";
const results = [];
const errors = [];
const shots = [];
let mode = "normal";
/** While set, report requests wait for it — to see the loading state. */
let gate = null;

async function answer(path, url) {
  if (path === "insight/index-position") {
    if (gate) await gate;
    if (mode === "error") return { __status: 503, detail: "Synthetic failure" };
    if (mode === "empty") return { as_of: null };
    return reportFor();
  }
  if (path === "insight/groups" && url.searchParams.get("kind") === "sector") {
    const market = url.searchParams.get("market");
    return { as_of: AS_OF, market_as_of: AS_OF, stale: false, rows: SECTOR_TAB[market] ?? [] };
  }
  return fixtureFor(path, url.searchParams, "normal");
}

async function contextFor(viewport) {
  const context = await newSmokeContext(browser, { baseURL, viewport, errors, answer });
  context.setDefaultTimeout(15000);
  // Keep the run hermetic: the market ticker's third-party widget is answered with nothing.
  await context.route("https://s3.tradingview.com/**", (route) => route.fulfill({ contentType: "application/javascript", body: "" }));
  context.on("page", (page) => page.on("console", (message) => {
    if (message.type() === "error" && !message.text().includes("Failed to load resource")) errors.push(message.text());
  }));
  return context;
}
async function check(name, callback) {
  await callback();
  results.push(name);
  console.log(`PASS ${name}`);
}
async function shot(page, name) {
  await page.evaluate(() => document.fonts.ready);
  await capture(page, output, name);
  shots.push(`${output}/${name}.png`);
}
const themeOf = (page) => page.evaluate(() => (document.documentElement.classList.contains("light") ? "light" : "dark"));
/** Switches the theme with the header toggle and waits for the page background to settle on the new canvas colour. */
async function setTheme(page, theme) {
  if ((await themeOf(page)) === theme) return;
  await page.getByRole("button", { name: theme === "light" ? "라이트 모드로 전환" : "다크 모드로 전환", exact: true }).click();
  await page.waitForFunction((next) => {
    if (!document.documentElement.classList.contains(next)) return false;
    const probe = document.createElement("div");
    probe.style.backgroundColor = "var(--canvas)";
    document.body.append(probe);
    const canvas = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return getComputedStyle(document.body).backgroundColor === canvas;
  }, theme);
}

const section = (page) => page.getByTestId("index-position");
const chips = (page) => section(page).getByRole("group", { name: "지수 묶음" }).getByRole("button");
const chip = (page, label) => section(page).getByRole("group", { name: "지수 묶음" }).getByRole("button", { name: new RegExp(`^${label} \\d+$`) });
const block = (page, id) => section(page).locator(`section[data-group="${id}"]`);
const table = (page, id) => section(page).getByTestId(`index-position-table-${id}`);
const list = (page, id) => section(page).getByTestId(`index-position-list-${id}`);
const flat = (text) => text.replace(/\s+/g, " ").trim();
/** What a sighted reader sees: innerText without the screen-reader-only phrases, whitespace collapsed. */
const seen = (locator) => locator.evaluate((node) => {
  const style = document.createElement("style");
  style.textContent = ".sr-only { display: none !important; }";
  document.head.append(style);
  const text = node.innerText;
  style.remove();
  return text.replace(/\s+/g, " ").trim();
});
const pctText = (value) => {
  const text = Math.abs(value * 100).toFixed(1);
  if (Number(text) === 0) return `${text}%`;
  return `${value > 0 ? "+" : "−"}${text}%`;
};
const positionText = (pctile) => (pctile < 50 ? `하위 ${Math.max(1, Math.round(pctile))}%` : pctile > 50
  ? `상위 ${Math.max(1, Math.round(100 - pctile))}%` : "중간");
const rowsOf = (group) => ROWS.filter((row) => row.group === group);
const LINKS = { KOSPI: sectorIds(SECTOR_TAB.KOSPI), KOSDAQ: sectorIds(SECTOR_TAB.KOSDAQ) };
const groupIds = (page) => section(page).locator("section[data-group]").evaluateAll((nodes) => nodes.map((node) => node.dataset.group));
const codesIn = (locator) => locator.locator("[data-code]").evaluateAll((nodes) => nodes.map((node) => node.dataset.code));
const query = (page) => new URL(page.url()).searchParams;

async function waitForReport(page) {
  await section(page).locator("section[data-group]").first().waitFor();
  await page.waitForFunction(() => document.querySelector('[data-testid="index-position"]')?.getAttribute("aria-busy") === "false");
}
async function noPlaceholders(page) {
  const text = await seen(section(page));
  assert.doesNotMatch(text, /\b(undefined|NaN|null|Loading|No data|Infinity)\b/, "No placeholder or English state text");
  assert.doesNotMatch(text, /\d{4}-\d{2}-\d{2}|T00:00:00/, "Dates read as 'M월 D일'");
  assert.doesNotMatch(text, /(^|[\s(])-\d/, "Negative numbers use the true minus (U+2212)");
}
/**
 * Layer 2: no text under 12px. The shared components/info pieces this section uses as they are (claim tag, header
 * chips, data state line, the method note's title) are layer 2's own work and are counted apart.
 */
async function smallText(page) {
  return section(page).evaluate((root) => {
    const small = [];
    const shared = [];
    for (const node of root.querySelectorAll("*")) {
      if (node.closest("svg") || node.closest(".sr-only") || node.closest("[hidden]")) continue;
      const own = [...node.childNodes].some((child) => child.nodeType === Node.TEXT_NODE && child.textContent.trim());
      if (!own || node.getClientRects().length === 0) continue;
      const size = parseFloat(getComputedStyle(node).fontSize);
      if (size >= 12) continue;
      const item = `${node.textContent.trim().slice(0, 20)} (${size}px)`;
      const sharedPiece = node.closest("[data-claim]") || node.closest('ul[aria-label="기준"]')
        || node.closest('section[aria-label="데이터 상태"]') || node.closest("details > summary");
      if (sharedPiece) shared.push(item);
      else small.push(item);
    }
    return { small, shared };
  });
}
/** Every cell holds its text: no figure runs into the next column (the 13px numbers at 320px, the table at 1280px). */
async function cellsHold(page) {
  const spill = await section(page).evaluate((root) => {
    const cells = [...root.querySelectorAll("td"), ...root.querySelectorAll("li > button > span")];
    return cells
      .filter((cell) => cell.getClientRects().length > 0 && cell.scrollWidth > cell.clientWidth + 1)
      .map((cell) => `${cell.closest("[data-code]")?.dataset.code}: ${cell.textContent.trim().slice(0, 24)}`);
  });
  assert.deepEqual(spill, [], "No cell text runs into the next column");
}
/** Row lines wear the border token, not the text colour a missing class falls back to. */
async function rowLines(page, rows) {
  const [line, edge] = await rows.nth(1).evaluate((node) => {
    const probe = document.createElement("div");
    probe.style.color = "var(--border)";
    document.body.append(probe);
    const token = getComputedStyle(probe).color;
    probe.remove();
    return [getComputedStyle(node).borderTopColor, token];
  });
  assert.equal(line, edge, "Row lines use --border");
}
/** A table wider than its block would be clipped. */
async function fits(locator) {
  const [inner, outer] = await locator.evaluate((node) => [node.scrollWidth, node.parentElement.clientWidth]);
  assert.ok(inner <= outer + 1, `Table fits its block (${inner} ≤ ${outer})`);
}

try {
  const desktop = await contextFor({ width: 1440, height: 1000 });
  const page = await desktop.newPage();
  await page.goto(URL_PATH);
  await waitForReport(page);

  await check("The section sits right under the index and breadth strip, before the breadth history", async () => {
    const tops = await Promise.all([
      page.getByRole("heading", { name: "KOSPI와 KOSDAQ 흐름" }).evaluate((node) => node.getBoundingClientRect().top),
      section(page).evaluate((node) => node.getBoundingClientRect().top),
      page.getByText("시장 참여 폭 추이", { exact: false }).first().evaluate((node) => node.getBoundingClientRect().top),
    ]);
    assert.ok(tops[0] < tops[1] && tops[1] < tops[2], `Order ${tops}`);
    assert.equal(await section(page).getByRole("heading", { level: 2 }).innerText(), "지수·업종 장기 위치");
    assert.deepEqual(await section(page).getByRole("list", { name: "기준" }).getByRole("listitem").allInnerTexts(),
      ["가격 지수(배당 제외)", "발표일 전 시세 제외", "종가 기준"]);
  });

  await check("The KOSPI·KOSDAQ card names each index's ten-year position and baselines from the same report", async () => {
    const card = page.getByRole("heading", { name: "KOSPI와 KOSDAQ 흐름" }).locator("xpath=ancestor::*[.//dl][1]");
    await card.getByText("10년 중 위치 · 12월 10일 종가 · 가격 지수", { exact: true }).waitFor();
    for (const { name, label } of CARD_INDICES) {
      const row = ROWS.find((item) => item.group === "market" && item.name === name);
      const line = card.locator("dl > div").filter({ hasText: label });
      assert.equal(flat(await line.locator("dd").innerText()), cardLine(row), label);
    }
    assert.equal(cardLine(ROWS.find((item) => item.name === "코스피")).startsWith("10년 중 상위 8% · 10년 중앙값 "), true);
  });

  await check("Data state names the confirmed close, KRX and the 21시 cadence", async () => {
    const text = flat(await section(page).getByRole("region", { name: "데이터 상태" }).innerText());
    assert.match(text, /확정 12월 10일 종가 · KRX · 매일 21시 갱신/);
  });

  await check("Chips list the eight groups with counts; the defaults are 시장, 코스피 업종, 코스닥 업종", async () => {
    assert.deepEqual(await chips(page).allInnerTexts(), GROUPS.map((group) => `${group.label} ${group.count}`));
    const pressed = await chips(page).evaluateAll((nodes) => nodes.map((node) => node.getAttribute("aria-pressed")));
    assert.deepEqual(pressed, GROUPS.map((group) => String(group.default)));
    assert.deepEqual(await groupIds(page), ["market", "kospi", "kosdaq"]);
    assert.equal(query(page).has("pos"), false, "The default view keeps the URL clean");
  });

  await check("Each group leads with the server's sentence, tagged as a fact, and its count line", async () => {
    for (const id of ["market", "kospi", "kosdaq"]) {
      const group = GROUPS.find((item) => item.id === id);
      assert.equal(await block(page, id).getByRole("heading", { level: 3 }).innerText(), group.sentence);
      assert.equal(await block(page, id).locator("[data-claim]").first().getAttribute("data-claim"), "사실");
    }
    assert.equal(flat(await block(page, "kospi").locator("p").first().innerText()), "코스피 업종 · 지수 4개 · 표본 부족 1개");
    assert.equal(flat(await block(page, "kosdaq").locator("p").first().innerText()), "코스닥 업종 · 지수 3개");
  });

  await check("The table has the spec's columns; rows sit by position, high to low, short samples last", async () => {
    const headers = await table(page, "market").locator("thead th button").allInnerTexts();
    assert.deepEqual(headers.map(flat),
      ["지수", "지금", "1년 전 대비", "10년 평균 대비", "10년 중 위치", "고점 대비", "52주 범위", "추세", "표본"]);
    assert.equal(flat(await table(page, "market").locator("thead th").nth(1).innerText()), "지금 12월 10일");
    for (const id of ["market", "kospi", "kosdaq"]) {
      assert.deepEqual(await codesIn(table(page, id)), sortRows(rowsOf(id), DEFAULT_SORT).map((row) => row.code), id);
      await fits(table(page, id));
    }
    const sorted = await table(page, "market").locator("thead th").evaluateAll((nodes) => nodes.map((node) => node.getAttribute("aria-sort")));
    assert.deepEqual(sorted, ["none", "none", "none", "none", "descending", "none", "none", "none", "none"]);
    await rowLines(page, table(page, "kospi").locator("tbody tr"));
    await cellsHold(page);
    assert.equal(await seen(table(page, "market").locator('tr[data-code="5300"] td').last()), "2025년 발표부터");
    const sampleLines = await table(page, "market").locator('tr[data-code="5300"] td').last().evaluate((node) => {
      const range = document.createRange();
      range.selectNodeContents(node);
      return new Set([...range.getClientRects()].map((rect) => Math.round(rect.top))).size;
    });
    assert.equal(sampleLines, 1, "'2025년 발표부터' stays on one line");
  });

  await check("A row reads close, signed changes in up/down colours, the position in words and one hue, range, trend, sample", async () => {
    const row = ROWS.find((item) => item.code === "1001");
    const cells = table(page, "market").locator('tr[data-code="1001"]').locator("th, td");
    const texts = await Promise.all([0, 1, 2, 3, 4, 5, 6, 8].map((index) => seen(cells.nth(index))));
    assert.deepEqual(texts, [
      "코스피", levelText(row.close), pctText(row.chg_1y), pctText(row.vs_mean), positionText(row.pctile),
      pctText(row.from_high), `${Math.round(row.range52 * 100)}%`, "10년",
    ]);
    assert.match(await cells.nth(2).locator("span").first().getAttribute("class"), /metric-positive/);
    assert.match(await cells.nth(5).locator("span").first().getAttribute("class"), /metric-negative/);
    const bar = cells.nth(4).locator("[data-bar]");
    assert.match(await bar.getAttribute("style"), /var\(--secondary\)/, "The position is tinted in the one hue");
    assert.doesNotMatch(await cells.nth(4).innerHTML(), /gains|losses|metric-/, "The position never wears up/down colours");
    const title = await cells.nth(4).locator("[title]").getAttribute("title");
    assert.equal(title, `10년 중 위치 ${row.pctile.toFixed(1)} · 10년 중앙값 ${levelText(row.median)} · 하위 5% 선 ${levelText(row.p05)}`);
    const trend = cells.nth(7).getByRole("img");
    assert.match(await trend.getAttribute("aria-label"), /^추세: 2016년 12월 10일 .+부터 [+−]\d+\.\d%, 최고 .+\(.+\), 최저 .+\(.+\)$/);
    assert.equal(await trend.locator('circle[data-mark="high"]').count(), 1);
    assert.equal(await trend.locator('circle[data-mark="low"]').count(), 1);
    const strokes = await trend.locator("path").evaluateAll((nodes) => [...new Set(nodes.map((node) => node.getAttribute("stroke")))]);
    assert.deepEqual(strokes, ["var(--text-secondary)"], "One series in a text ink, not a direction colour");
    assert.equal(await seen(table(page, "kospi").locator('tr[data-code="1013"] td').nth(4)), "0.0%", "At the high reads 0.0% in ink");
    assert.match(await table(page, "kospi").locator('tr[data-code="1013"] td').nth(4).locator("span").first().getAttribute("class"), /text-ink-secondary/);
  });

  await check("Short samples say 표본 부족, keep 1-year change and distance from the high, and name a later launch", async () => {
    const tmi = table(page, "market").locator('tr[data-code="5300"]').locator("td");
    assert.equal(await seen(tmi.nth(3)), "표본 부족");
    assert.equal(await seen(tmi.nth(2)), "—", "No 10-year mean for a short sample");
    assert.equal(await seen(tmi.nth(1)), pctText(0.124), "The 1-year change stays");
    assert.equal(await seen(tmi.nth(4)), pctText(-0.048), "The distance from the high stays");
    assert.equal(await seen(tmi.nth(7)), "2025년 발표부터");
    const young = table(page, "kospi").locator('tr[data-code="1045"]').locator("td");
    assert.equal(await seen(young.nth(1)), "—");
    await young.nth(1).getByText("발표 1년 미만").waitFor({ state: "attached" });
    assert.equal(await seen(young.nth(3)), "표본 부족");
  });

  await check("The same sector name in two markets stays two rows, each with its own numbers", async () => {
    const kospi = table(page, "kospi").locator('tr[data-code="1008"]');
    const kosdaq = table(page, "kosdaq").locator('tr[data-code="2065"]');
    assert.equal(await seen(kospi.locator("th")), "코스피 화학");
    assert.equal(await seen(kosdaq.locator("th")), "코스닥 화학");
    assert.equal(await seen(kospi.locator("td").nth(0)), levelText(4120.66));
    assert.equal(await seen(kosdaq.locator("td").nth(0)), levelText(3010.05));
    const names = await section(page).locator('table th[scope="row"]').allInnerTexts();
    assert.equal(names.filter((name) => name === "코스피 화학").length, 1);
    assert.equal(names.filter((name) => name === "코스닥 화학").length, 1);
    assert.equal(names.filter((name) => name === "화학").length, 0, "Never a bare name that could be either market");
  });

  await check("Every column sorts; a second click flips; missing values stay last", async () => {
    const header = (label) => table(page, "market").locator("thead th").filter({ has: page.getByRole("button", { name: label, exact: true }) });
    await header("1년 전 대비").getByRole("button").click();
    assert.equal(await header("1년 전 대비").getAttribute("aria-sort"), "descending");
    assert.deepEqual(await codesIn(table(page, "market")), sortRows(rowsOf("market"), { key: "chg_1y", dir: "desc" }).map((row) => row.code));
    assert.deepEqual(await codesIn(table(page, "kospi")), sortRows(rowsOf("kospi"), { key: "chg_1y", dir: "desc" }).map((row) => row.code),
      "One sort for every group");
    assert.equal((await codesIn(table(page, "kospi"))).at(-1), "1045", "No 1-year change sorts last");
    await header("1년 전 대비").getByRole("button").click();
    assert.equal(await header("1년 전 대비").getAttribute("aria-sort"), "ascending");
    assert.equal((await codesIn(table(page, "kospi"))).at(-1), "1045", "Still last when ascending");
    for (const [label, key] of [["지수", "name"], ["지금", "close"], ["10년 평균 대비", "vs_mean"], ["고점 대비", "from_high"],
      ["52주 범위", "range52"], ["추세", "trend"], ["표본", "sample"], ["10년 중 위치", "pctile"]]) {
      await header(label).getByRole("button").click();
      const dir = key === "name" ? "asc" : "desc";
      assert.equal(await header(label).getAttribute("aria-sort"), dir === "asc" ? "ascending" : "descending", label);
      assert.deepEqual(await codesIn(table(page, "market")), sortRows(rowsOf("market"), { key, dir }).map((row) => row.code), label);
    }
    assert.deepEqual(await codesIn(table(page, "market")), sortRows(rowsOf("market"), DEFAULT_SORT).map((row) => row.code));
  });

  await check("Chips round-trip through the URL: add, reload, go back, clear all, restore defaults", async () => {
    await chip(page, "규모").click();
    await page.waitForFunction(() => new URL(location.href).searchParams.get("pos") === "market,size,kospi,kosdaq");
    assert.deepEqual(await groupIds(page), ["market", "size", "kospi", "kosdaq"]);
    await chip(page, "테마").click();
    await page.waitForFunction(() => new URL(location.href).searchParams.get("pos") === "market,size,kospi,kosdaq,theme");
    await page.reload();
    await waitForReport(page);
    assert.deepEqual(await groupIds(page), ["market", "size", "kospi", "kosdaq", "theme"]);
    assert.equal(await chip(page, "테마").getAttribute("aria-pressed"), "true");
    assert.equal(await block(page, "theme").getByRole("heading", { level: 3 }).innerText(), GROUPS.find((g) => g.id === "theme").sentence);
    assert.equal(await seen(table(page, "theme").locator('tr[data-code="5480"] td').nth(3)), "표본 부족");
    await page.goBack();
    await page.waitForFunction(() => new URL(location.href).searchParams.get("pos") === "market,size,kospi,kosdaq");
    await waitForReport(page);
    await page.waitForFunction(() => document.querySelectorAll('[data-testid="index-position"] section[data-group]').length === 4);
    assert.deepEqual(await groupIds(page), ["market", "size", "kospi", "kosdaq"]);
    await chip(page, "규모").click();
    await page.waitForFunction(() => !new URL(location.href).searchParams.has("pos"));
    for (const label of ["시장", "코스피 업종", "코스닥 업종"]) await chip(page, label).click();
    await page.waitForFunction(() => new URL(location.href).searchParams.get("pos") === "");
    await section(page).getByText("고른 묶음이 없습니다").waitFor();
    await section(page).getByRole("button", { name: "기본 묶음 보기" }).click();
    await page.waitForFunction(() => !new URL(location.href).searchParams.has("pos"));
    assert.deepEqual(await groupIds(page), ["market", "kospi", "kosdaq"]);
    assert.equal(query(page).get("section"), "overview", "Other keys stay");
  });

  await check("Names link to the sectors tab only where that tab lists the same sector, and the note says so", async () => {
    for (const row of ROWS.filter((item) => ["market", "kospi", "kosdaq"].includes(item.group))) {
      const name = table(page, row.group).locator(`tr[data-code="${row.code}"] th`);
      const href = sectorHref(row, LINKS);
      assert.equal(await name.getByRole("link").count(), href ? 1 : 0, row.display_name);
      if (href) assert.equal(await name.getByRole("link").getAttribute("href"), href);
    }
    assert.equal(await table(page, "kospi").locator('tr[data-code="1013"] th a').getAttribute("href"),
      "/insight?tab=settled&section=sectors&kind=sector&market=KOSPI&group=%EC%A0%84%EA%B8%B0%C2%B7%EC%A0%84%EC%9E%90");
    assert.equal(await table(page, "kospi").locator('tr[data-code="1027"] th a').count(), 0, "No 제조 on the sectors tab");
    assert.equal(await table(page, "kosdaq").locator('tr[data-code="2030"] th a').count(), 0, "No KOSDAQ 전기·전자 there");
    const reading = flat(await section(page).getByText("읽는 법").locator("..").innerText());
    assert.ok(reading.includes("막대는 지난 10년(발표가 늦으면 발표 이후) 가운데 오늘 종가와 같거나 낮았던 날의 비율입니다."), reading);
    assert.ok(reading.includes("밑줄 친 코스피·코스닥 업종은 섹터·테마 탭의 같은 업종으로 이어집니다. 그 탭에 같은 업종이 없는 지수는 연결하지 않습니다."), reading);
  });

  await check("Coverage counts shown, excluded by reason and short; the method opens on definitions, rules and exclusions", async () => {
    const coverage = flat(await section(page).getByRole("region", { name: "커버리지" }).innerText());
    assert.ok(coverage.startsWith(`지수 ${ROWS.length + EXCLUDED.length}개 중 표시 ${ROWS.length}개, 뺀 2개(혼합 지수 1개, 단일 종목 지수 1개), 표본 부족 3개`), coverage);
    const details = section(page).locator("details");
    assert.equal(await details.getAttribute("open"), null, "Folded until asked");
    await details.locator("summary").click();
    for (const note of METHOD_NOTES) await details.getByText(note, { exact: true }).waitFor();
    await details.getByText("단일 종목 예시 지수 — 단일 종목 지수", { exact: true }).waitFor();
    assert.equal(await details.locator("li strong").count(), GROUPS.length, "Every group's rule");
    await noPlaceholders(page);
    const { small, shared } = await smallText(page);
    assert.deepEqual(small, [], "No text under 12px outside the shared tag and chips");
    console.log(`  shared components still under 12px (layer 2): ${shared.length}`);
    await noOverflow(page);
    await shot(page, "index-position-desktop-dark");
    await details.locator("summary").click();
  });

  await check("Light theme keeps the same reading", async () => {
    await setTheme(page, "light");
    await noOverflow(page);
    await shot(page, "index-position-desktop-light");
    await setTheme(page, "dark");
  });

  await check("An unbuilt report explains itself", async () => {
    mode = "empty";
    await page.goto(URL_PATH);
    await section(page).getByText("지수·업종 장기 위치가 아직 만들어지지 않았습니다").waitFor();
    await page.getByText("10년 중 위치는 첫 계산 전입니다.", { exact: true }).waitFor();
    await section(page).getByText("정기 회차(21시) 뒤 다시 확인해 주세요.", { exact: false }).waitFor();
    assert.equal(await section(page).locator("table").count(), 0);
    await noOverflow(page);
    mode = "normal";
  });

  await check("A failed request offers a retry that recovers", async () => {
    mode = "error";
    await page.goto(URL_PATH);
    await section(page).getByText("지수·업종 장기 위치를 불러오지 못했습니다").waitFor();
    await page.getByText("10년 중 위치를 불러오지 못했습니다.", { exact: true }).waitFor();
    await noOverflow(page);
    mode = "normal";
    await section(page).getByRole("button", { name: "다시 시도" }).click();
    await waitForReport(page);
  });

  await check("Loading shows a status first", async () => {
    let release;
    gate = new Promise((resolve) => { release = resolve; });
    await page.goto(URL_PATH);
    await section(page).getByRole("status").getByText("지수·업종 장기 위치를 불러오는 중…").waitFor();
    gate = null;
    release();
    await waitForReport(page);
  });
  await desktop.close();

  await check("Phones (390, then 320): four columns, a tap opens the rest, the sort menu covers every column, nothing overflows", async () => {
    const mobile = await contextFor({ width: 390, height: 844 });
    const phone = await mobile.newPage();
    await phone.goto(URL_PATH);
    await waitForReport(phone);
    assert.equal(await table(phone, "market").isVisible(), false, "Phones read the list, not the nine-column table");
    const header = list(phone, "kospi").locator("div[aria-hidden]").first();
    assert.deepEqual((await header.locator("span").allInnerTexts()).map(flat), ["지수", "지금", "10년 중 위치", "1년 전 대비"]);
    assert.deepEqual(await codesIn(list(phone, "kospi")), sortRows(rowsOf("kospi"), DEFAULT_SORT).map((row) => row.code));
    await rowLines(phone, list(phone, "kospi").locator("li"));
    await cellsHold(phone);
    const chemical = ROWS.find((item) => item.code === "1008");
    const button = list(phone, "kospi").locator('li[data-code="1008"] > button');
    assert.equal(await seen(button), `코스피 화학 ${levelText(chemical.close)} ${positionText(chemical.pctile)} ${pctText(chemical.chg_1y)}`);
    assert.equal(await button.getAttribute("aria-expanded"), "false");
    await button.click();
    assert.equal(await button.getAttribute("aria-expanded"), "true");
    const details = list(phone, "kospi").locator('li[data-code="1008"] [data-details]');
    await details.waitFor();
    const text = flat(await details.innerText());
    for (const label of ["10년 평균 대비", "기준선", "고점 대비", "52주 범위", "1년 전", "표본"]) assert.ok(text.includes(label), `${label}: ${text}`);
    assert.ok(text.includes(`10년 중앙값 ${levelText(chemical.median)} · 하위 5% 선 ${levelText(chemical.p05)}`), text);
    assert.ok(text.includes(`2025년 12월 10일 ${levelText(chemical.year_ago)}`), text);
    assert.equal(await details.getByRole("img").count(), 1, "The trend line opens with the row");
    assert.equal(await details.getByRole("link", { name: "섹터·테마 탭에서 화학 업종 보기" }).getAttribute("href"), sectorHref(chemical, LINKS));
    await noOverflow(phone);
    await shot(phone, "index-position-mobile-dark");
    await button.click();
    assert.equal(await button.getAttribute("aria-expanded"), "false");
    await details.waitFor({ state: "detached" });
    const menu = section(phone).getByLabel("정렬", { exact: true });
    assert.deepEqual(await menu.locator("option").allInnerTexts(),
      ["지수", "지금", "1년 전 대비", "10년 평균 대비", "10년 중 위치", "고점 대비", "52주 범위", "추세", "표본"]);
    await menu.selectOption("chg_1y");
    assert.deepEqual(await codesIn(list(phone, "kospi")), sortRows(rowsOf("kospi"), { key: "chg_1y", dir: "desc" }).map((item) => item.code));
    await section(phone).getByRole("button", { name: /^정렬 방향 큰 값부터/ }).click();
    assert.deepEqual(await codesIn(list(phone, "kospi")), sortRows(rowsOf("kospi"), { key: "chg_1y", dir: "asc" }).map((item) => item.code));
    await menu.selectOption("pctile");
    const short = list(phone, "market").locator('li[data-code="5300"] > button');
    assert.equal(await seen(short), `KRX TMI ${levelText(1532.4)} 표본 부족 ${pctText(0.124)}`);
    const { small } = await smallText(phone);
    assert.deepEqual(small, [], "No text under 12px on the phone either");
    await setTheme(phone, "light");
    await noOverflow(phone);
    await shot(phone, "index-position-mobile-light");
    await phone.setViewportSize({ width: 320, height: 740 });
    await list(phone, "kospi").locator('li[data-code="1008"] > button').click();
    await noOverflow(phone);
    await cellsHold(phone);
    const widths = await section(phone).locator("li > button").evaluateAll((nodes) => nodes.map((node) => node.scrollWidth - node.clientWidth));
    assert.ok(widths.every((extra) => extra <= 0), "No row is wider than the screen at 320");
    await shot(phone, "index-position-mobile-320-light");
    await setTheme(phone, "dark");
    await noOverflow(phone);
    await shot(phone, "index-position-mobile-320-dark");
    await mobile.close();
  });

  assert.deepEqual(errors, [], "No uncaught browser errors");
  await writeFile(`${output}/results.json`, JSON.stringify({
    syntheticFixtures: true, passed: results, screenshots: shots, browserErrors: errors,
  }, null, 2));
  console.log(`${results.length} checks passed. Screenshots: ${output}`);
} finally {
  await browser.close();
}
