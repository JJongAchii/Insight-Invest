// /regime 경제 지표 · 미국 탭 — 정책금리 타일과 차트(목표 범위가 있을 때와 없을 때), 한국어 날짜·이름, 320~1440폭.
// Run against a local production server built and started with SITE_ACCESS_HASH = sha256("insight-local-ui-review");
// every backend request is answered here with synthetic payloads (usIndicators.fixtures.mjs and the app-shell fixtures).
import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { fixtureFor as labFixture } from "./regimeLab.fixtures.mjs";
import { ENGLISH, macroData, macroInfo, policyRate } from "./usIndicators.fixtures.mjs";
import { capture, localBaseURL, newSmokeContext, noAsciiMinus, noOverflow, noSmallText, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL("http://127.0.0.1:3146");
const output = await outputDir("/tmp/insight-us-indicators-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const results = [];
const errors = [];
const shots = [];
const modes = { policy: "target" };
const DATA = macroData();

async function answer(path, url) {
  if (path === "regime/info") return macroInfo();
  if (path === "regime/data") return DATA;
  if (path === "regime/policy-rate") return policyRate(modes.policy);
  // The app shell's badge counts and the other regime screens.
  return labFixture(path, url.searchParams, "normal");
}

async function contextFor(viewport) {
  const context = await newSmokeContext(browser, { baseURL, viewport, errors, answer });
  context.setDefaultTimeout(20000);
  // Keep the run hermetic: the market ticker's third-party widget is answered with nothing.
  await context.route("https://s3.tradingview.com/**", (route) => route.fulfill({ contentType: "application/javascript", body: "" }));
  await context.route("https://www.tradingview-widget.com/**", (route) => route.fulfill({ contentType: "text/html", body: "" }));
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
/** A crop of one card; the sticky top bar and the fixed ticker are hidden so they do not cover it. */
async function crop(locator, name) {
  await locator.screenshot({
    path: `${output}/${name}.png`,
    style: 'aside[aria-label="글로벌 시장 시세"], nav[aria-label="주요 탐색"] { display: none !important; } header.sticky { visibility: hidden !important; }',
  });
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

const summary = (page) => page.locator(".card").filter({ has: page.getByRole("heading", { name: "미국 경제 지표 요약" }) });
/** A summary tile by its label. */
const tile = (page, label) => summary(page).locator(".metric-tile").filter({ has: page.locator(".metric-label", { hasText: label }) });
const tileSub = (page, label) => tile(page, label).locator("p.text-table");
const chartCard = (page, title) => page.locator(".card").filter({ has: page.getByRole("heading", { name: title }) });
const policyChart = (page) => page.getByTestId("policy-rate-chart");

/** The US tab with the summary, the six captions and every chart drawn. */
async function openUs(page) {
  await page.goto("/regime?section=indicators&country=us");
  await page.getByTestId("indicator-caption").nth(5).waitFor();
  await page.locator(".recharts-surface").nth(4).waitFor();
}
/** Text of the tab, axis ticks included, read for ISO dates and the catalog's English names. */
async function readsInKorean(page) {
  const text = await page.locator("main").innerText();
  assert.doesNotMatch(text, /\d{4}-\d{2}-\d{2}|T00:00/, "Dates read in Korean, never ISO");
  for (const english of [...Object.values(ENGLISH), "US Recession", "Federal Funds Rate"]) {
    assert.ok(!text.includes(english), `No catalog English: ${english}`);
  }
  const ticks = await page.locator("main .recharts-cartesian-axis-tick-value").allTextContents();
  assert.ok(ticks.length >= 10, "Axis ticks are drawn");
  for (const tick of ticks) assert.doesNotMatch(tick, /\d{4}-\d{2}|T\d{2}:/, `Axis tick ${tick} is not ISO`);
}
/** Band = --chart-1, line = neutral ink, in the current theme; neither is a gain/loss colour. */
async function neutralMarks(chart) {
  const colors = await chart.evaluate((root) => {
    const probe = (value) => {
      const node = document.createElement("span");
      node.style.color = value;
      root.append(node);
      const color = getComputedStyle(node).color;
      node.remove();
      return color;
    };
    return {
      band: getComputedStyle(root.querySelector(".recharts-area-curve")).stroke,
      line: getComputedStyle(root.querySelector(".recharts-line-curve")).stroke,
      chart1: probe("var(--chart-1)"),
      ink: probe("var(--text-primary)"),
      gains: probe("var(--gains)"),
      losses: probe("var(--losses)"),
    };
  });
  assert.equal(colors.band, colors.chart1);
  assert.equal(colors.line, colors.ink);
  for (const tone of [colors.gains, colors.losses]) assert.ok(![colors.band, colors.line].includes(tone));
  return colors;
}
/** Hovers the weekly point `back` steps before the newest one and waits for the readout to name its day. */
async function hoverPoint(page, chart, back, day) {
  await chart.locator(".recharts-cartesian-grid").scrollIntoViewIfNeeded();
  const plot = await chart.locator(".recharts-cartesian-grid").boundingBox();
  const step = plot.width / (policyRate("target").history.length - 1);
  await page.mouse.move(plot.x + plot.width - 0.5 - back * step, plot.y + plot.height / 2);
  const tip = chart.getByTestId("policy-rate-tooltip");
  await tip.getByText(day, { exact: true }).waitFor();
  return tip;
}

try {
  const desktop = await contextFor({ width: 1440, height: 1000 });
  const page = await desktop.newPage();
  await openUs(page);

  await check("Target range: the tile names the range, the day it took effect, the move and the effective rate", async () => {
    const card = tile(page, "연준 목표 범위");
    assert.equal(await card.locator(".metric-value").innerText(), "4.00~4.25%");
    assert.deepEqual((await tileSub(page, "연준 목표 범위").innerText()).split("\n"),
      ["12월 10일부터 +0.25%p · FRED", "실효금리 3.89% (12월 8일)"]);
    // Neutral ink, never the gain/loss colours.
    assert.equal(await card.locator(".text-gains, .text-losses, .metric-positive, .metric-negative").count(), 0);
    assert.equal(await summary(page).getByText("유효 연방기금금리").count(), 0, "The old label is gone");
    // The 10y−2y spread's sign is not good or bad (design layer 1 §3.5): ink, and below 0 the word for it.
    const spread = tile(page, "장단기 금리차");
    assert.equal(await spread.locator(".text-gains, .text-losses, .metric-positive, .metric-negative").count(), 0);
    assert.equal(await spread.locator(".metric-value").innerText(), "\u22120.34%p");
    assert.match(await spread.innerText(), /역전/);
  });

  await check("Daily dates read '12월 8일', monthly ones '11월분', the recession month '2026년 12월'", async () => {
    assert.equal(await tileSub(page, "장단기 금리차").innerText(), "12월 8일 · FRED");
    assert.equal(await tileSub(page, "실업률").innerText(), "11월분 · FRED");
    assert.equal(await tile(page, "침체 지표 기준월").locator(".metric-value").innerText(), "2026년 12월");
    const curve = chartCard(page, "미 국채 장단기 금리차 (%p)");
    assert.equal(await curve.locator("span.num > span").innerText(), "12월 8일 기준");
    const cpi = chartCard(page, "소비자물가 상승률 (전년동월 대비, %)");
    assert.equal(await cpi.locator("span.num > span").innerText(), "10월분");
    assert.equal(await cpi.locator(".num").count(), 1, "The CPI card keeps a single value");
  });

  await check("Chart subtitles are Korean names keyed by FRED id; no ISO strings on axes or anywhere on the tab", async () => {
    const subtitle = (title) => chartCard(page, title).locator("p.text-meta.text-ink-muted").last();
    assert.equal(await subtitle("미 국채 장단기 금리차 (%p)").innerText(), "미 국채 10년−2년 금리차 · 일간 · 음영: NBER 침체 기간");
    assert.equal(await subtitle("실업률 (%)").innerText(), "실업률 · 월간 · 음영: NBER 침체 기간");
    assert.equal(await subtitle("비농업 고용 (명)").innerText(), "비농업 고용자 수 · 월간 · 음영: NBER 침체 기간");
    assert.equal(await subtitle("소비자물가 상승률 (전년동월 대비, %)").innerText(), "소비자물가 전년동월 대비 · 월간 · 음영: NBER 침체 기간");
    await readsInKorean(page);
    await noSmallText(page);
    await noAsciiMinus(page);
    // A long chart's tooltip title carries the year and the cadence.
    const curve = chartCard(page, "미 국채 장단기 금리차 (%p)").locator("svg.recharts-surface").first();
    const box = await curve.boundingBox();
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 3);
    const label = chartCard(page, "미 국채 장단기 금리차 (%p)").locator(".recharts-tooltip-label");
    await label.waitFor();
    assert.match(await label.innerText(), /^\d{4}년 \d{1,2}월 \d{1,2}일$/);
    await page.mouse.move(0, 0);
  });

  await check("Fed chart: a step band for the range and a neutral line for the effective rate on one axis", async () => {
    const chart = policyChart(page);
    await chart.scrollIntoViewIfNeeded();
    assert.equal(await chart.getByRole("heading", { level: 3 }).innerText(), "연준 목표 범위와 실효금리 (%)");
    assert.match(await chart.getByTestId("policy-rate-reading").innerText(), /^띠는 연준 목표 범위, 선은 실제 거래된 실효금리입니다\./);
    assert.deepEqual(await chart.getByRole("list", { name: "범례" }).getByRole("listitem").allInnerTexts(), ["연준 목표 범위", "실효금리(일간)"]);
    assert.match(await chart.getByTestId("indicator-caption").innerText(), /목표 범위와, 그 안에서 실제로 거래된 금리\(실효금리\)입니다\./);
    assert.match(await chart.locator("span.num").first().innerText(), /^4\.00~4\.25%\s*12월 10일 기준$/);
    assert.equal(await chart.locator(".recharts-area").count(), 1);
    assert.equal(await chart.locator(".recharts-line").count(), 1);
    assert.equal(await chart.locator(".recharts-yAxis").count(), 1, "One axis");
    const ticks = await chart.locator(".recharts-xAxis-tick-labels .recharts-cartesian-axis-tick-value").allTextContents();
    assert.ok(ticks.length >= 3 && ticks.every((tick) => /^20\d\d년$/.test(tick)), `Year ticks: ${ticks}`);
    await neutralMarks(chart);
    await crop(chart, "crop-policy-chart-1440-dark");
  });

  await check("Fed chart: hover and keyboard readouts, 'not yet published' at the last point, and the table view", async () => {
    const chart = policyChart(page);
    let tip = await hoverPoint(page, chart, 0, "2026년 12월 10일");
    assert.match(await tip.innerText(), /4\.00~4\.25%\s*목표 범위/);
    assert.match(await tip.innerText(), /실효금리 발표 전/);
    tip = await hoverPoint(page, chart, 1, "2026년 12월 4일");
    assert.match(await tip.innerText(), /3\.75~4\.00%\s*목표 범위\s*3\.89%\s*실효금리/);
    await crop(chart, "crop-policy-chart-hover-1440-dark");
    await page.mouse.move(0, 0);
    // Keyboard: the chart takes focus and the arrow keys move the readout.
    await chart.locator("svg.recharts-surface").focus();
    await page.keyboard.press("ArrowRight");
    await chart.getByTestId("policy-rate-tooltip").waitFor();
    assert.match(await chart.getByTestId("policy-rate-tooltip").innerText(), /^2021년 12월/);
    await chart.locator("svg.recharts-surface").blur();
    // The table twin: every weekly point, newest first, the week the range moved marked.
    const table = chart.getByTestId("policy-rate-table");
    await table.getByText("표로 보기", { exact: true }).click();
    const rows = table.locator("tbody tr");
    await rows.first().waitFor();
    assert.equal(await rows.count(), policyRate("target").history.length);
    assert.deepEqual((await rows.first().locator("th, td").allInnerTexts()).map((text) => text.trim()),
      ["2026년 12월 10일", "4.00~4.25%\n+0.25%p 변경", "—"]);
    assert.deepEqual((await rows.nth(1).locator("th, td").allInnerTexts()).map((text) => text.trim()),
      ["2026년 12월 4일", "3.75~4.00%", "3.89%"]);
    await noOverflow(page);
    await crop(chart, "crop-policy-chart-table-1440-dark");
    await table.getByText("표로 보기", { exact: true }).click();
    await shot(page, "us-indicators-target-1440-dark");
  });

  await check("A cut carries a true minus; without DFF the second line is the monthly average", async () => {
    modes.policy = "cut";
    await openUs(page);
    assert.equal(await tile(page, "연준 목표 범위").locator(".metric-value").innerText(), "3.50~3.75%");
    assert.equal((await tileSub(page, "연준 목표 범위").innerText()).split("\n")[0], "12월 10일부터 −0.25%p · FRED");
    modes.policy = "noDff";
    await openUs(page);
    assert.deepEqual((await tileSub(page, "연준 목표 범위").innerText()).split("\n"),
      ["12월 10일부터 +0.25%p · FRED", "실효금리 11월 평균 3.88%"]);
    const tip = await hoverPoint(page, policyChart(page), 1, "2026년 12월 4일");
    assert.match(await tip.innerText(), /실효금리 자료 없음/);
    await page.mouse.move(0, 0);
    modes.policy = "target";
  });

  await check("Fallback: before the target series exist, the monthly average keeps its own name", async () => {
    for (const mode of ["before", "error", "absent"]) {
      modes.policy = mode;
      await openUs(page);
      const card = tile(page, "실효 연방기금금리 (월평균)");
      assert.equal(await card.locator(".metric-value").innerText(), "3.88%", mode);
      assert.equal(await tileSub(page, "실효 연방기금금리 (월평균)").innerText(), "11월 평균 · 다음 달 초 발표 · FRED", mode);
      assert.equal(await summary(page).getByText("연준 목표 범위").count(), 0, mode);
      assert.equal(await policyChart(page).count(), 0, mode);
      const monthly = chartCard(page, "실효 연방기금금리 월평균 (%)");
      assert.equal(await monthly.locator("p.text-meta.text-ink-muted").last().innerText(),
        "실효 연방기금금리 월평균 · 월간 · 음영: NBER 침체 기간", mode);
      assert.equal(await monthly.locator("span.num").innerText(), "3.88%\n11월분", mode);
      assert.match(await monthly.getByTestId("indicator-caption").innerText(), /다음 달 첫 영업일에 발표합니다\./);
      await readsInKorean(page);
    }
    await crop(summary(page), "crop-summary-fallback-1440-dark");
    await crop(chartCard(page, "실효 연방기금금리 월평균 (%)"), "crop-fedfunds-fallback-1440-dark");
    await shot(page, "us-indicators-fallback-1440-dark");
    modes.policy = "target";
  });

  await check("Desktop light theme keeps the same reading", async () => {
    await openUs(page);
    const dark = await neutralMarks(policyChart(page));
    await setTheme(page, "light");
    await noOverflow(page);
    assert.equal(await tile(page, "연준 목표 범위").locator(".metric-value").innerText(), "4.00~4.25%");
    const light = await neutralMarks(policyChart(page));
    assert.notEqual(light.band, dark.band, "The light theme draws with its own --chart-1 step");
    await shot(page, "us-indicators-target-1440-light");
    await crop(summary(page), "crop-summary-target-1440-light");
    await crop(policyChart(page), "crop-policy-chart-1440-light");
    modes.policy = "before";
    await openUs(page);
    assert.equal(await tile(page, "실효 연방기금금리 (월평균)").locator(".metric-value").innerText(), "3.88%");
    await crop(summary(page), "crop-summary-fallback-1440-light");
    await setTheme(page, "dark");
    modes.policy = "target";
    await openUs(page);
    await crop(summary(page), "crop-summary-target-1440-dark");
  });
  await desktop.close();

  await check("Phones at 390 and 320 in both themes: tiles and the Fed chart fit, nothing scrolls sideways", async () => {
    for (const width of [390, 320]) {
      const phoneContext = await contextFor({ width, height: 844 });
      const phone = await phoneContext.newPage();
      for (const theme of ["dark", "light"]) {
        modes.policy = "target";
        await openUs(phone);
        await setTheme(phone, theme);
        await noOverflow(phone);
        // Every tile value sits inside its tile.
        const fits = await summary(phone).locator(".metric-tile").evaluateAll((nodes) => nodes.map((node) => {
          const value = node.querySelector(".metric-value");
          const box = node.getBoundingClientRect();
          const inner = value.getBoundingClientRect();
          return value.scrollWidth <= value.clientWidth + 1 && inner.right <= box.right + 0.5 && inner.left >= box.left - 0.5;
        }));
        assert.deepEqual(fits, [true, true, true, true], `Tile values fit at ${width}`);
        const chart = policyChart(phone);
        const [chartBox, svgBox] = await Promise.all([chart.boundingBox(), chart.locator("svg.recharts-surface").boundingBox()]);
        assert.ok(svgBox.x >= chartBox.x && svgBox.x + svgBox.width <= chartBox.x + chartBox.width + 1, "Chart stays in its card");
        await shot(phone, `us-indicators-target-${width}-${theme}`);
        await crop(summary(phone), `crop-summary-target-${width}-${theme}`);
        await crop(chart, `crop-policy-chart-${width}-${theme}`);
        // A tap opens the readout inside the card; the table fits its own box and the page never scrolls sideways.
        const box = await chart.locator("svg.recharts-surface").boundingBox();
        await phone.mouse.click(box.x + box.width * 0.6, box.y + box.height / 2);
        await chart.getByTestId("policy-rate-tooltip").waitFor();
        await noOverflow(phone);
        await chart.getByText("표로 보기", { exact: true }).click();
        await chart.getByTestId("policy-rate-table").locator("tbody tr").first().waitFor();
        await noOverflow(phone);
        const tableBox = chart.getByTestId("policy-rate-table").locator("div.overflow-auto");
        assert.ok(await tableBox.evaluate((node) => node.scrollWidth <= node.clientWidth + 1), `The table fits its box at ${width}`);
        await crop(chart, `crop-policy-chart-table-${width}-${theme}`);
        modes.policy = "before";
        await openUs(phone);
        await noOverflow(phone);
        await shot(phone, `us-indicators-fallback-${width}-${theme}`);
        await crop(summary(phone), `crop-summary-fallback-${width}-${theme}`);
      }
      await phoneContext.close();
    }
    modes.policy = "target";
  });

  assert.deepEqual(errors, [], "No uncaught browser errors");
  await writeFile(`${output}/results.json`, JSON.stringify({ passed: results, screenshots: shots, browserErrors: errors }, null, 2));
  console.log(`${results.length} checks passed. Screenshots: ${output}`);
} finally {
  await browser.close();
}
