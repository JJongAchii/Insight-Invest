// /insight 밸류에이션 탭의 업종 이익·PER 분해 (design spec 2026-12-30 sector-earnings §5). Run against a local production
// server built and started with SITE_ACCESS_HASH = sha256("insight-local-ui-review"); every backend request is answered here.
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { fixtureFor } from "./marketExperience.fixtures.mjs";
import { REPORT } from "./sectorEarnings.fixtures.mjs";
import { capture, localBaseURL, newSmokeContext, noOverflow, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL("http://127.0.0.1:3156");
const output = await outputDir("/tmp/insight-sector-earnings-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const PATH = "/insight?tab=settled&section=valuation";
const errors = [];
let mode = "normal";
let passed = 0;

async function answer(path, url) {
  if (path !== "insight/sector-earnings") return fixtureFor(path, url.searchParams, "normal");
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
  await page.goto(PATH);
  await page.getByTestId("sector-earnings").waitFor();
  return { context, page, box: page.getByTestId("sector-earnings") };
}
const flat = async (locator) => (await locator.innerText()).replace(/\s+/g, " ").trim();
const pct = (value) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value * 100).toFixed(1).replace(/\B(?=(\d{3})+(?!\d))/g, ",")}%`;
const rowOf = (code) => REPORT.rows.find((row) => row.code === code);
const group = (market) => REPORT.groups.find((item) => item.market === market);

{
  const { context, page, box } = await open({ width: 1440, height: 1100 });
  await check("결론 문장이 서버 문장 그대로이고, 시장과 기간을 바꾸면 함께 바뀐다", async () => {
    const sentence = box.getByTestId("sector-earnings-sentence");
    assert.equal(await flat(sentence), group("KOSPI").horizons.y1.sentence);
    await box.getByRole("button", { name: "3개월", exact: true }).click();
    assert.equal(await flat(sentence), group("KOSPI").horizons.m3.sentence);
    await box.getByRole("button", { name: "코스닥", exact: true }).click();
    await box.getByRole("button", { name: "3년", exact: true }).click();
    assert.equal(await flat(sentence), group("KOSDAQ").horizons.y3.sentence);
    await box.getByRole("button", { name: "코스피", exact: true }).click();
    await box.getByRole("button", { name: "1년", exact: true }).click();
  });
  const table = box.getByTestId("sector-earnings-table");
  await check("표의 모든 숫자가 보고서와 같다", async () => {
    for (const row of REPORT.rows.filter((item) => item.market === "KOSPI")) {
      const text = await flat(table.locator(`tr[data-code="${row.code}"]`));
      const cell = row.horizons.y1;
      for (const value of [cell.price_chg, cell.eps_chg, cell.per_chg]) {
        if (value !== null) assert.ok(text.includes(pct(value)), `${row.name}: ${pct(value)} 없음 — ${text}`);
      }
    }
  });
  await check("비교선이 맨 위에 있고, 겹치는 업종과 나누지 못한 업종은 까닭을 적는다", async () => {
    const codes = await table.locator("tbody tr").evaluateAll((rows) => rows.map((row) => row.dataset.code));
    assert.deepEqual(codes.slice(0, 2), ["1001", "1027"]);
    assert.match(await flat(table.locator('tr[data-code="1025"]')), /금융에 포함/);
    assert.match(await flat(table.locator('tr[data-code="1007"]')), /거래소가 PER을 내지 않음/);
    assert.match(await flat(table.locator('tr[data-code="1008"]')), /이익이 아주 적어 나누지 않음/);
    assert.match(await flat(table.locator('tr[data-code="1046"]')), /표본 부족/);
    assert.doesNotMatch(await flat(table), /적자/);
  });
  await check("머리글을 누르면 정렬되고 값이 없는 업종은 끝에 남는다", async () => {
    for (const [dir, sign] of [["descending", -1], ["ascending", 1]]) {
      await table.getByRole("button", { name: "이익", exact: true }).click();
      assert.equal(await table.locator(`th[aria-sort="${dir}"]`).count(), 1);
      const codes = await table.locator("tbody tr").evaluateAll((rows) => rows.slice(2).map((row) => row.dataset.code));
      const values = codes.map((code) => rowOf(code).horizons.y1.eps_chg);
      const known = values.filter((value) => value !== null);
      assert.deepEqual(known, [...known].sort((a, b) => sign * (a - b)));
      assert.ok(values.slice(known.length).every((value) => value === null) && known.length < values.length);
    }
  });
  await check("적은 이름끼리 겹치지 않고, 머리글이 한 줄에 놓인다", async () => {
    const boxes = await box.locator("text[data-label]").evaluateAll((labels) => labels.map((label) => {
      const at = label.getBoundingClientRect();
      return [at.left, at.right, at.top + 1, at.bottom - 1];
    }));
    assert.ok(boxes.length >= 8);
    boxes.forEach((a, i) => boxes.slice(i + 1).forEach((b) => assert.ok(a[1] <= b[0] || b[1] <= a[0] || a[3] <= b[2] || b[3] <= a[2])));
    const tops = await table.locator("thead th button").evaluateAll((heads) => heads.map((head) => Math.round(head.getBoundingClientRect().top)));
    assert.equal(new Set(tops).size, 1);
  });
  await check("그림에는 셀 수 있는 업종만 있고, 점에 다가가면 값이 보인다", async () => {
    const plot = box.getByTestId("sector-earnings-plot");
    const codes = await plot.locator("circle").evaluateAll((dots) => dots.map((dot) => dot.dataset.code));
    const expected = REPORT.rows.filter((row) => row.market === "KOSPI" && row.role === "industry" && row.horizons.y1.state === "ok");
    assert.deepEqual([...codes].sort(), expected.map((row) => row.code).sort());
    await plot.locator('circle[data-code="1013"]').hover();
    const tip = await flat(box.getByTestId("sector-earnings-tip").first());
    const cell = rowOf("1013").horizons.y1;
    assert.equal(tip, `전기전자 주가 ${pct(cell.price_chg)} 이익 ${pct(cell.eps_chg)} PER 21.0 → 6.0`);
    await page.mouse.move(5, 5);
  });
  await page.evaluate(() => document.fonts.ready);
  await box.scrollIntoViewIfNeeded();
  await box.screenshot({ path: `${output}/desktop.png` });
  await context.close();
}
for (const width of [390, 320]) {
  const { context, page, box } = await open({ width, height: 844 });
  await check(`${width}px에서 넘치지 않고, 숨긴 두 열은 이름 아래에 적힌다`, async () => {
    await noOverflow(page);
    const table = box.getByTestId("sector-earnings-table");
    const fits = await table.evaluate((node) => node.getBoundingClientRect().right <= document.documentElement.clientWidth);
    assert.ok(fits, "표가 화면보다 넓다");
    assert.match(await flat(table.locator('tr[data-code="1013"]')), /PER 21\.0 → 6\.0 · 하위 \d+%/);
    assert.equal(await table.locator('tr[data-code="1007"] th span.num').innerText(), "PER —");
    const svg = await box.getByTestId("sector-earnings-plot").locator("svg").evaluate((node) => {
      const outer = node.parentElement.getBoundingClientRect();
      const inner = node.getBoundingClientRect();
      const labels = [...node.querySelectorAll("text")].every((text) => {
        const at = text.getBoundingClientRect();
        return at.left >= outer.left - 1 && at.right <= outer.right + 1;
      });
      return { fits: inner.width <= outer.width + 1, labels, size: getComputedStyle(node.querySelector("text")).fontSize };
    });
    assert.deepEqual(svg, { fits: true, labels: true, size: "12px" });
  });
  await page.evaluate(() => document.fonts.ready);
  await box.screenshot({ path: `${output}/phone-${width}.png` });
  if (width === 390) await capture(page, output, "phone-page");
  await context.close();
}
await check("첫 계산 전과 실패를 숫자 없이 말한다", async () => {
  mode = "empty";
  let view = await open({ width: 1280, height: 900 });
  await view.box.getByText("업종 이익·PER 분해가 아직 만들어지지 않았습니다").waitFor();
  await view.context.close();
  mode = "error";
  view = await open({ width: 1280, height: 900 });
  await view.box.getByText("업종 이익·PER 분해를 불러오지 못했습니다").waitFor();
  await view.context.close();
  mode = "normal";
});
await browser.close();
const unexpected = errors.filter((message) => !/503|Failed to load resource/.test(String(message)));
assert.deepEqual(unexpected, []);
console.log(`${passed} checks passed`);
