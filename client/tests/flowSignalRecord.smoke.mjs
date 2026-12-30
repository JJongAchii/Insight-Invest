// /insight 수급 신호 탭의 과거 성적과 금액 목록 (design spec 2026-12-30 flow-signal-record). Run against a local production
// server built and started with SITE_ACCESS_HASH = sha256("insight-local-ui-review"); every backend request is answered here.
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { fixtureFor } from "./marketExperience.fixtures.mjs";
import { RECORD } from "./flowSignalRecord.fixtures.mjs";
import { capture, localBaseURL, newSmokeContext, noOverflow, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL("http://127.0.0.1:3156");
const output = await outputDir("/tmp/insight-flow-signal-record-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const NOTE = "60일 뒤에는 산 종목도 판 종목도 평균보다 덜 올랐습니다.";
const REPORT = { ...RECORD, texts: RECORD.texts.map((t) => (t.signal === "amount" && t.investor === "inst" ? { ...t, note: NOTE } : t)) };
const TABS = [["연속", "streak"], ["강도", "strength"], ["엇갈림", "divergence"], ["금액", "amount"]];
const PEOPLE = [["외국인", "frgn"], ["기관", "inst"]];
const errors = [];
const asked = [];
let mode = "normal";
let passed = 0;

const stock = (ticker, name, net_5d, mktcap) => ({
  ticker, name, market: "KOSPI", close: 1000, chg_pct: 1.5, mktcap, investor: "frgn", streak: 3, net_1d: 1e9, net_20d: 2e10,
  intensity_20d: 1.2, ret_20d: -4, divergence: "bull", net_5d, amount: net_5d > 0 ? "buy" : "sell",
});
const ROWS = [stock("900001", "가상전자", -9e10, 2e13), stock("900002", "가상화학", 4e10, 1e12)];

async function answer(path, url) {
  if (path === "insight/flows/signals") {
    asked.push(url.searchParams.get("type"));
    return { as_of: "2026-12-29", rows: ROWS };
  }
  if (path !== "insight/signals/record") return fixtureFor(path, url.searchParams, "normal");
  if (mode === "error") return { __status: 503, detail: "Synthetic failure" };
  return mode === "empty" ? { as_of: null } : REPORT;
}
async function check(name, callback) {
  await callback();
  passed += 1;
  console.log(`PASS ${name}`);
}
async function open(viewport) {
  const context = await newSmokeContext(browser, { baseURL, viewport, errors, answer });
  context.setDefaultTimeout(15000);
  await context.route("https://s3.tradingview.com/**", (route) => route.fulfill({ contentType: "application/javascript", body: "" }));
  const page = await context.newPage();
  await page.goto("/insight?tab=settled&section=signals");
  await page.getByTestId("signal-record").waitFor();
  return { context, page, box: page.getByTestId("signal-record") };
}
const flat = async (locator) => (await locator.innerText()).replace(/\s+/g, " ").trim();
const pp = (value) => (value === null ? "—" : `${Math.abs(value) < 0.005 ? "" : value > 0 ? "+" : "−"}${Math.abs(value).toFixed(2)}%p`);
const press = (page, name) => page.getByRole("button", { name, exact: true }).click();

{
  const { context, page, box } = await open({ width: 1440, height: 1100 });
  await check("네 신호와 두 투자자의 모든 숫자와 문장이 보고서와 같다", async () => {
    assert.ok((await flat(box.getByTestId("signal-record-headline"))).endsWith(REPORT.headline));
    let seen = 0;
    for (const [who, investor] of PEOPLE) {
      await press(page, who);
      for (const [tab, signal] of TABS) {
        await press(page, tab);
        const text = REPORT.texts.find((t) => t.signal === signal && t.investor === investor);
        for (const side of ["buy", "sell"]) {
          const group = box.locator(`tbody[data-side="${side}"]`);
          assert.equal(await flat(group.locator('th[scope="rowgroup"]')), text[side]);
          for (const row of REPORT.rows.filter((r) => r.signal === signal && r.investor === investor && r.side === side)) {
            const cells = (await group.locator(`tr[data-horizon="${row.horizon}"] > *`).allInnerTexts()).map((t) => t.replace(/\s+/g, " ").trim());
            assert.equal(cells[2], pp(row.mean));
            assert.deepEqual(cells.slice(4), [pp(row.net), ...row.periods.map((p) => pp(p.mean)), pp(row.median_vs_all), row.closed.toLocaleString("ko-KR")]);
            if (row.low !== null) assert.equal(cells[3], `95% 구간 ${pp(row.low)}에서 ${pp(row.high)}`);
            seen += 1;
          }
        }
      }
    }
    assert.equal(seen, REPORT.rows.length);
    assert.equal(await flat(box.getByTestId("signal-record-note")), NOTE);
  });
  await check("막대와 점이 축 안에 있고, 비용 선은 산 쪽에만 있다", async () => {
    await press(page, "기관");
    await press(page, "연속");
    const rows = await box.getByTestId("signal-record-interval").evaluateAll((nodes) => nodes.map((node) => {
      const outer = node.getBoundingClientRect();
      const at = (name) => node.querySelector(name)?.getBoundingClientRect();
      const [bar, dot] = [at("[data-bar]"), at("[data-dot]")];
      const middle = (dot.left + dot.right) / 2;
      return { inside: bar.left >= outer.left - 1 && bar.right <= outer.right + 1, between: middle >= bar.left && middle <= bar.right, cost: Boolean(at("[data-cost]")) };
    }));
    assert.deepEqual(rows, [true, true, true, false, false, false].map((cost) => ({ inside: true, between: true, cost })));
  });
  await check("금액 탭은 금액 목록을 묻고 5일 순매수와 시가총액 대비를 보인다", async () => {
    await press(page, "금액");
    const row = page.locator("tr", { hasText: "가상전자" });
    await row.waitFor();
    assert.match(await flat(row), /−900억 −0\.45%/);
    assert.ok(asked.includes("amount"));
    await page.getByText("30억 원과 시가총액의 0.2% 중 큰 금액을 넘은 종목입니다.", { exact: false }).waitFor();
  });
  await check("예전 표현이 남아 있지 않다", async () => {
    await press(page, "엇갈림");
    await page.getByText("내렸는데 샀음").first().waitFor();
    assert.doesNotMatch(await page.locator("main").innerText(), /매집형|이탈형|괴리|히트율|baseline|kr_/);
  });
  await page.evaluate(() => document.fonts.ready);
  await box.screenshot({ path: `${output}/desktop.png` });
  await context.close();
}
for (const width of [390, 320]) {
  const { context, page, box } = await open({ width, height: 844 });
  await check(`${width}px에서 넘치지 않고, 기간·결과·차이·구간이 한 줄에 보인다`, async () => {
    for (const [tab] of TABS) {
      await press(page, tab);
      await noOverflow(page);
      const table = box.getByTestId("signal-record-table");
      const fits = await table.evaluate((node) => node.scrollWidth <= node.parentElement.clientWidth + 1);
      assert.ok(fits, `${tab}: 표가 칸보다 넓다`);
      const shown = await table.locator('tbody[data-side="sell"] tr[data-horizon="60"] > *').evaluateAll((cells) => cells.filter((cell) => cell.offsetWidth > 0).length);
      assert.equal(shown, 4);
    }
  });
  await page.evaluate(() => document.fonts.ready);
  await box.screenshot({ path: `${output}/phone-${width}.png` });
  if (width === 390) await capture(page, output, "phone-page");
  await context.close();
}
await check("첫 계산 전과 실패를 숫자 없이 말하고, 목록은 그대로 보인다", async () => {
  mode = "empty";
  let view = await open({ width: 1280, height: 900 });
  await view.box.getByText("과거 성적이 아직 만들어지지 않았습니다", { exact: false }).waitFor();
  await view.page.getByText("가상전자").first().waitFor();
  await view.context.close();
  mode = "error";
  view = await open({ width: 1280, height: 900 });
  await view.box.getByText("과거 성적을 불러오지 못했습니다").waitFor();
  await view.page.getByText("가상전자").first().waitFor();
  await view.context.close();
  mode = "normal";
});
await browser.close();
const unexpected = errors.filter((message) => !/503|Failed to load resource/.test(String(message)));
assert.deepEqual(unexpected, []);
console.log(`${passed} checks passed`);
