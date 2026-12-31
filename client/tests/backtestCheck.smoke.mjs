// /backtest/simulation 결과의 점검, 비용 바꿔 보기, 연도별 표 (design spec 2026-12-30 backtest-check). Run against a local
// production server built and started with SITE_ACCESS_HASH = sha256("insight-local-ui-review").
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { fixtureFor } from "./marketExperience.fixtures.mjs";
import { LATE_BENCHMARK, MOMENTUM, SHORT_FIXED } from "./backtestCheck.fixtures.mjs";
import { capture, localBaseURL, newSmokeContext, noOverflow, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL("http://127.0.0.1:3157");
const output = await outputDir("/tmp/insight-backtest-check-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const errors = [];
let passed = 0;

async function check(name, callback) {
  await callback();
  passed += 1;
  console.log(`PASS ${name}`);
}
async function open(result, viewport = { width: 1440, height: 1100 }) {
  const answer = (path, url) => (/^(meta|price|backtest)\b/.test(path) ? [] : fixtureFor(path, url.searchParams, "normal"));
  const context = await newSmokeContext(browser, { baseURL, viewport, errors, answer });
  context.setDefaultTimeout(15000);
  // The blank document a tab starts with has no storage.
  await context.addInitScript((value) => location.protocol === "http:" && localStorage.setItem("backtestResult", value), JSON.stringify(result));
  const page = await context.newPage();
  await page.goto("/backtest/simulation");
  await page.getByRole("heading", { name: result.strategy_name }).waitFor();
  return { context, page, panel: page.getByTestId("backtest-checks") };
}
const flat = async (locator) => (await locator.innerText()).replace(/\s+/g, " ").trim();
const signed = (value, unit = "%") => `${Math.abs(value) < 0.005 ? "" : value > 0 ? "+" : "−"}${Math.abs(value).toFixed(2)}${unit}`;
const level = (value, unit = "") => `${value < 0 ? "−" : ""}${Math.abs(value).toFixed(2)}${unit}`;

async function sameAs(page, item) {
  const strip = (await page.getByLabel("전략 핵심 지표").locator("dd").allInnerTexts()).map((t) => t.trim());
  assert.deepEqual(strip, [signed(item.ann_ret), level(item.ann_vol, "%"), level(item.sharpe), level(item.mdd, "%")]);
  const rows = await page.getByTestId("yearly-table").locator("tbody tr").all();
  assert.equal(rows.length, item.yearly.rows.length);
  for (const [i, row] of rows.entries()) {
    const want = item.yearly.rows[i];
    const cells = (await row.locator("th,td").allInnerTexts()).map((t) => t.replace(/\s+/g, " ").trim());
    assert.deepEqual(cells, [
      want.partial ? `${want.label} 일부` : want.label,
      signed(want.strategy),
      want.benchmark === null ? "—" : signed(want.benchmark),
      want.gap === null ? "—" : signed(want.gap, "%p"),
    ]);
  }
}

{
  const { context, page, panel } = await open(MOMENTUM);
  await check("점검의 상태와 문장이 서버와 같다", async () => {
    const rows = await panel.locator("[data-check]").all();
    assert.equal(rows.length, MOMENTUM.checks.length);
    for (const [i, row] of rows.entries()) {
      const want = MOMENTUM.checks[i];
      assert.equal(await row.getAttribute("data-status"), want.status);
      const text = await flat(row);
      assert.ok(text.startsWith(want.label) && text.endsWith(want.text), text);
    }
    const cautions = MOMENTUM.checks.filter((row) => row.status === "caution").length;
    assert.ok((await flat(panel)).includes(`점검 ${rows.length}가지 가운데 주의 ${cautions}가지`));
  });
  await check("우연과의 비교: 문장이 같고 막대·점·0이 상자 안에 있다", async () => {
    for (const id of ["random_pick", "excess"]) {
      const box = panel.locator(`[data-chance="${id}"]`);
      assert.ok((await flat(box)).endsWith(MOMENTUM[id].text));
      const frame = await box.getByTestId("chance-bar").boundingBox();
      for (const part of ["band", "dot", "zero"]) {
        const at = await box.locator(`[data-${part}]`).boundingBox();
        assert.ok(at.x >= frame.x - 1 && at.x + at.width <= frame.x + frame.width + 1, `${id} ${part}`);
      }
    }
    assert.ok((await flat(panel)).includes("60/40과의 차이"));
  });
  await check("비용을 바꾸면 네 지표와 연도별 표가 그 비용의 값이 된다", async () => {
    await page.getByRole("button", { name: "기간 수익" }).click();
    const box = page.getByTestId("cost-switch");
    await sameAs(page, MOMENTUM.cost_cases[1]);
    assert.ok(!(await flat(box)).includes("그대로입니다"));
    for (const [name, i] of [["없음", 0], ["30bp", 2], ["10bp · 설정", 1]]) {
      await box.getByRole("button", { name, exact: true }).click();
      await sameAs(page, MOMENTUM.cost_cases[i]);
      const { full, lost, behind } = MOMENTUM.cost_cases[i].yearly;
      assert.ok((await flat(box)).includes(`다 찬 ${full}년 가운데 손실이 난 해가 ${lost}번, 60/40보다 못한 해가 ${behind}번입니다.`));
      assert.equal((await flat(box)).includes("설정한 10bp 그대로입니다"), i !== 1);
    }
  });
  await check("비교 기준의 이름이 화면 어디서나 같다", async () => {
    assert.ok(!(await flat(page.locator("main"))).includes("60_40"));
  });
  await check("쓴 통화를 적는다", async () => {
    assert.ok((await flat(page.locator("header").filter({ hasText: "관측" }))).includes("원화 기준"));
  });
  await capture(page, output, "momentum-1440");
  await context.close();
}

{
  const { context, page, panel } = await open(SHORT_FIXED);
  await check("짧고 비용 없는 고정 비중: 막대 없이 까닭을 적는다", async () => {
    assert.equal(await panel.getByTestId("chance-bar").count(), 0);
    assert.ok((await flat(panel)).includes(SHORT_FIXED.random_pick.text));
    assert.ok((await flat(panel)).includes(SHORT_FIXED.excess.text));
    assert.ok(!(await flat(panel)).includes("막대는 95% 구간"));
    assert.ok(await page.getByRole("button", { name: "없음 · 설정" }).isVisible());
  });
  await context.close();
}

{
  const { context, page, panel } = await open(LATE_BENCHMARK);
  await check("비교 기준이 늦게 시작한 해는 빈칸이고, 견줄 수 있는 해만 센다", async () => {
    await page.getByRole("button", { name: "기간 수익" }).click();
    await sameAs(page, LATE_BENCHMARK.cost_cases[1]);
    const { yearly } = LATE_BENCHMARK.cost_cases[1];
    assert.ok(yearly.compared < yearly.full);
    assert.ok((await flat(page.getByTestId("cost-switch"))).includes(`견줄 수 있는 ${yearly.compared}년 가운데`));
    assert.equal(await panel.locator('[data-check="benchmark"]').getAttribute("data-status"), "caution");
  });
  await context.close();
}

{
  const broken = { ...MOMENTUM, checks: null, cost_cases: null, random_pick: null, excess: null };
  const { context, page, panel } = await open(broken);
  await check("서버가 점검을 못 하면 그렇다고 적고 결과는 그대로 보인다", async () => {
    assert.ok((await flat(panel)).includes("점검을 계산하지 못했습니다"));
    assert.equal(await page.getByTestId("cost-switch").count(), 0);
    const strip = await page.getByLabel("전략 핵심 지표").locator("dd").allInnerTexts();
    assert.equal(strip[0].trim(), signed(MOMENTUM.metrics.strategy.ann_ret));
  });
  await context.close();
}

{
  const old = Object.fromEntries(Object.entries(MOMENTUM).filter(([key]) => !["checks", "cost_cases", "random_pick", "excess", "currency", "cost_bps"].includes(key)));
  const { context, panel } = await open(old);
  await check("브라우저에 남은 옛 결과도 열린다", async () => {
    assert.equal(await panel.count(), 0);
  });
  await context.close();
}

for (const benchmarked of [true, false]) {
  const { yearly } = LATE_BENCHMARK.cost_cases[1];
  const alone = { ...yearly, compared: 0, behind: 0, rows: yearly.rows.map((row) => ({ ...row, benchmark: null, gap: null })) };
  const shown = benchmarked ? yearly : alone;
  const navOf = (points) => points.map((point) => ({ port_id: 1, trade_date: point.date, value: point.value }));
  const saved = {
    "backtest/strategy/1": [{ port_id: 1, port_name: "지어낸 전략", strategy_name: "eq", status: "saved", ...LATE_BENCHMARK.metrics.strategy }],
    "backtest/strategy/nav/1": navOf(LATE_BENCHMARK.nav),
    "backtest/strategy/rebal/1": [],
    "backtest/strategy/bm/1": { name: "KOSPI", recorded: true, nav: JSON.stringify(navOf(LATE_BENCHMARK.benchmark.nav)), metrics: "[]" },
    "backtest/strategy/live/1": { nav: [] },
    "backtest/strategy/analytics/1": { yearly: shown, notes: {}, as_of: "2024-08-30" },
  };
  const answer = (path, url) => saved[path] ?? (/^(meta|price|backtest)\b/.test(path) ? [] : fixtureFor(path, url.searchParams, "normal"));
  const context = await newSmokeContext(browser, { baseURL, viewport: { width: 1440, height: 1100 }, errors, answer });
  const page = await context.newPage();
  await page.goto("/backtest/strategy_list/1");
  const table = page.getByTestId("yearly-table");
  await table.waitFor();
  await check(`저장된 전략의 연도별 표: ${benchmarked ? "비교 기준이 있으면 네 열" : "없으면 두 열"}`, async () => {
    assert.equal(await table.locator("thead th").count(), benchmarked ? 4 : 2);
    assert.equal(await table.locator("tbody tr").count(), shown.rows.length);
    const summary = (await flat(page.locator("main"))).includes(`다 찬 ${shown.full}년 가운데 손실이 난 해가 ${shown.lost}번`);
    assert.ok(summary);
  });
  await context.close();
}

for (const width of [320, 390, 768]) {
  const { context, page } = await open(MOMENTUM, { width, height: 900 });
  await check(`${width}px: 가로로 넘치지 않는다`, async () => {
    await page.getByRole("button", { name: "기간 수익" }).click();
    await page.getByTestId("yearly-table").waitFor();
    await noOverflow(page);
    const table = await page.getByTestId("yearly-table").locator("table").boundingBox();
    assert.ok(table.x + table.width <= width);
  });
  await capture(page, output, `momentum-${width}`);
  await context.close();
}

await browser.close();
assert.deepEqual(errors, []);
console.log(`${passed} checks passed; screenshots in ${output}`);
