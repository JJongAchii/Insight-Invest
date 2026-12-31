// /stock/[metaId] 종목 위치 카드와 투자자별 수급 열 (design spec 2026-12-11 index-stock-position §2·§3). Run against a
// local production server built and started with SITE_ACCESS_HASH = sha256("insight-local-ui-review"); every backend
// request is answered here, the report by the synthetic ones in stockPosition.fixtures.mjs.
import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { fixtureFor } from "./marketExperience.fixtures.mjs";
import { METHOD_NOTES, STOCKS, answerFor } from "./stockPosition.fixtures.mjs";
import { localBaseURL, newSmokeContext, noAsciiMinus, noOverflow, noSmallText, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL("http://127.0.0.1:3171");
const output = await outputDir("/tmp/insight-stock-position-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const results = [];
const errors = [];
const shots = [];
/** Requests for the report, to see that US stocks and ETFs never ask. */
const asked = [];
let mode = "normal";
/** While set, report requests wait for it — to see the loading state. */
let gate = null;

const ETF = 7008;
const US = 9001;
const DATES = Array.from({ length: 23 }, (_, i) => new Date(Date.UTC(2026, 10, 17 + i)))
  .filter((day) => day.getUTCDay() % 6 !== 0)
  .map((day) => day.toISOString().slice(0, 10));

function metaFor(id) {
  if (id === US) return { meta_id: id, ticker: "TEST", name: "US 검증 종목", iso_code: "US", security_type: "STOCK", marketcap: 5e11 };
  if (id === ETF) return { meta_id: id, ticker: "000080", name: "가나200 ETF", iso_code: "KR", security_type: "ETF", marketcap: 3e11 };
  const stock = STOCKS[id];
  return { meta_id: id, ticker: stock.meta.ticker, name: stock.meta.name, iso_code: "KR", security_type: "STOCK", marketcap: 1e12 };
}

async function answer(path, url) {
  const report = path.match(/^insight\/stock-position\/(.+)$/);
  if (report) {
    asked.push(decodeURIComponent(report[1]));
    if (gate) await gate;
    if (mode === "error") return { __status: 503, detail: "Synthetic failure" };
    if (mode === "empty") return { as_of: null };
    return answerFor(decodeURIComponent(report[1]), { missing: mode === "missing" ? ["2026-12-03"] : [] });
  }
  const detail = path.match(/^stock\/(\d+)$/);
  if (detail) {
    const meta = metaFor(Number(detail[1]));
    return {
      meta,
      summary: {
        latest_price: 54300, latest_date: "2026-12-17", metrics: {},
        flows_recent: meta.iso_code === "KR" ? { frgn_net_20d: 1.2e10, inst_net_20d: -3.4e9 } : null,
      },
      in_watchlist: false, holding: null,
    };
  }
  const price = path.match(/^price\/(\d+)$/);
  if (price) {
    const start = url.searchParams.get("start_date") ?? "";
    return {
      meta: metaFor(Number(price[1])),
      prices: DATES.filter((date) => date >= start).map((date, i) => ({
        trade_date: `${date}T00:00:00`, value: 50000 + i * 200, adj_close: 50000 + i * 200, gross_return: 0.004,
      })),
    };
  }
  if (path.startsWith("insight/flows/ticker/")) {
    return {
      ticker: path.split("/").pop(), as_of: "2026-12-17",
      rows: DATES.map((date, i) => ({ date, frgn_net: (i % 2 ? -1 : 1) * (i + 1) * 1e8, inst_net: (i % 3 ? 1 : -1) * 2e8, indiv_net: 0 })),
    };
  }
  if (path === "insight/factor-exposure") return { exposures: [], note: "UI fixture" };
  if (path.endsWith("/fundamentals")) return { available: false, note: "UI fixture" };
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

// Fixed bars (the side and phone navigation, the market ticker) and the sticky top bar would cover the section in a
// shot. The shot is a full-page capture clipped to the section, taken from the top of the page with the fixed bars
// hidden and the sticky one back in the flow (it keeps its room, so nothing moves).
const PINNED = '[data-shot-pinned="fixed"] { display: none !important; } [data-shot-pinned="sticky"] { position: static !important; }';
async function shot(page, name, locator = section(page)) {
  await page.evaluate(async () => {
    await document.fonts.ready;
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    window.scrollTo({ top: 0, behavior: "instant" });
    for (const node of document.querySelectorAll("body *")) {
      const { position } = getComputedStyle(node);
      if (position === "fixed" || position === "sticky") node.setAttribute("data-shot-pinned", position);
    }
  });
  const clip = await locator.evaluate((node) => {
    const box = node.getBoundingClientRect();
    return { x: box.left + window.scrollX, y: box.top + window.scrollY, width: box.width, height: box.height };
  });
  const path = `${output}/${name}.png`;
  await page.screenshot({ path, fullPage: true, clip, style: PINNED });
  await page.evaluate(() => document.querySelectorAll("[data-shot-pinned]").forEach((node) => node.removeAttribute("data-shot-pinned")));
  shots.push(path);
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

const section = (page) => page.getByTestId("stock-position");
const flowsCard = (page) => page.getByTestId("stock-flows-card");
const positionCard = (page) => page.getByTestId("stock-position-card");
const oldCard = (page) => page.locator("h3", { hasText: "최근 수급 · 20거래일" });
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

async function open(page, id) {
  await page.goto(`/stock/${id}`);
  await page.getByRole("heading", { level: 1 }).first().waitFor();
}
async function waitForReport(page) {
  await page.locator('[data-testid="stock-position"][data-state]').waitFor();
  await page.waitForFunction(() => document.querySelector('[data-testid="stock-position"]')?.getAttribute("aria-busy") === "false");
}
async function noPlaceholders(page) {
  const text = await seen(section(page));
  assert.doesNotMatch(text, /\b(undefined|NaN|null|Loading|No data|Infinity)\b/, "No placeholder or English state text");
  assert.doesNotMatch(text, /\d{4}-\d{2}-\d{2}|T00:00:00/, "Dates read as 'M월 D일'");
  assert.doesNotMatch(text, /(^|[\s(])-\d/, "Negative numbers use the true minus (U+2212)");
}
/** Every cell holds its text: no figure runs into the next column. */
async function cellsHold(page) {
  const spill = await section(page).evaluate((root) => [...root.querySelectorAll("td, th, dd")]
    .filter((cell) => cell.getClientRects().length > 0 && cell.scrollWidth > cell.clientWidth + 1)
    .map((cell) => cell.textContent.trim().slice(0, 24)));
  assert.deepEqual(spill, [], "No cell text runs into the next column");
}
/** The page's own checks: 12px floor, true minus, no horizontal scroll, no placeholders. */
async function readable(page) {
  await noSmallText(page);
  await noAsciiMinus(page);
  await noOverflow(page);
  await noPlaceholders(page);
  await cellsHold(page);
}
/** The table rows as a reader sees them: [name, 1일, 5일, 20일, 시총 대비, 연속]. */
const tableRows = (page) => flowsCard(page).locator("table tbody tr").evaluateAll((rows) => rows.map((row) => {
  const style = document.createElement("style");
  style.textContent = ".sr-only { display: none !important; }";
  document.head.append(style);
  const cells = [...row.querySelectorAll("th, td")].map((cell) => cell.innerText.replace(/\s+/g, " ").trim());
  style.remove();
  return cells;
}));
const metric = (page, id) => positionCard(page).locator(`[data-row="${id}"]`);

try {
  const desktop = await contextFor({ width: 1280, height: 1000 });
  const page = await desktop.newPage();
  await open(page, 7001);
  await waitForReport(page);

  await check("The section sits right under the price and flows chart; flows first, then the position", async () => {
    const chart = await page.getByRole("heading", { name: "가격 · 투자자 수급", exact: true }).boundingBox();
    const flows = await flowsCard(page).boundingBox();
    const position = await positionCard(page).boundingBox();
    assert.ok(chart.y < flows.y, "Below the chart");
    assert.ok(flows.y + flows.height <= position.y, "Stacked at 1280, flows first");
    assert.equal(await section(page).getAttribute("data-state"), "ready");
    assert.equal(await oldCard(page).count(), 0, "The old 20-session card gives way to the flow table");
    assert.deepEqual(asked, ["000010"], "One request for the two cards and the page");
  });

  await check("Flows: the server sentence as a fact, the data state, one unit per column, signed colours, streaks", async () => {
    const { flows } = STOCKS[7001].report;
    assert.equal(await flowsCard(page).getByRole("heading", { level: 2 }).innerText(), flows.sentence);
    assert.equal(await flowsCard(page).locator("[data-claim]").first().getAttribute("data-claim"), "사실");
    assert.equal(flat(await flowsCard(page).getByRole("region", { name: "데이터 상태" }).innerText()),
      "확정 12월 17일 기준 · KRX 투자자별 거래실적 · 매일 21시 갱신");
    assert.deepEqual((await flowsCard(page).locator("table thead th").allInnerTexts()).map(flat),
      ["투자자", "1일", "5일", "20일", "20일 시총 대비", "연속"]);
    assert.deepEqual(await tableRows(page), [
      ["외국인", "−312억", "−1,874억", "−1.4조", "−0.42%", "▼6"],
      ["기관", "+186억", "+512억", "+0.6조", "+0.18%", "▲3"],
      ["개인", "+126억", "+1,362억", "+0.8조", "+0.24%", "▲2"],
    ]);
    const foreign = flowsCard(page).locator('tr[data-investor="frgn"] td');
    assert.match(await foreign.nth(0).locator("span").first().getAttribute("class"), /metric-negative/);
    assert.match(await flowsCard(page).locator('tr[data-investor="inst"] td').nth(2).locator("span").first().getAttribute("class"), /metric-positive/);
    assert.equal(await foreign.nth(4).getByText("6거래일 연속 순매도").count(), 1, "The streak reads in words too");
    const reading = flat(await flowsCard(page).getByText("읽는 법").locator("..").innerText());
    assert.ok(reading.includes("1·5·20일은 수급이 기록된 최근 거래일 수입니다. 그날 거래하지 않은 투자자는 0으로 셉니다."), reading);
    assert.equal(await flowsCard(page).locator("[data-flow-list]").isVisible(), false, "The table, not the phone list");
  });

  await check("Position: the sentence as a fact, the PER rule chip, price·PER·PBR rows with one-hue bars and signed facts", async () => {
    const { report } = STOCKS[7001];
    assert.equal(await positionCard(page).getByRole("heading", { level: 2 }).innerText(), report.sentence);
    assert.equal(await positionCard(page).locator("[data-claim]").first().getAttribute("data-claim"), "사실");
    assert.deepEqual(await positionCard(page).getByRole("list", { name: "기준" }).getByRole("listitem").allInnerTexts(),
      ["수정주가 · 배당 제외", "후행 이익 기준(KRX 발표 PER)"]);
    assert.equal(flat(await positionCard(page).getByRole("region", { name: "데이터 상태" }).innerText()),
      "확정 12월 17일 종가 · KRX · 12월 16일 기준 · KRX 외국인 보유 · 매일 21시 갱신");
    assert.equal(await seen(metric(page, "price")),
      "주가 54,300원 종가 10년 중 상위 18% 10년 중앙값 41,250원 · 하위 5% 선 30,120원 고점 대비 −12.1% 52주 범위 61% 1년 전 대비 +35.2% "
      + "1년 변화를 나누면 주당 이익 +50.0% PER −9.8% 10.9배 → 9.8배 주가가 이익이 는 만큼은 오르지 않았습니다. KRX가 PER에 쓰는 지난 사업연도 이익 기준입니다.");
    const split = metric(page, "price").locator("[data-split] dl > div");
    assert.match(await split.nth(0).locator("dd span").first().getAttribute("class"), /metric-positive/);
    assert.match(await split.nth(1).locator("dd span").first().getAttribute("class"), /metric-negative/);
    assert.equal(await seen(metric(page, "per")), "PER 9.8배 10년 중앙값 11.2배보다 낮음 · 하위 18% 하위 5% 선 7.4배");
    assert.equal(await seen(metric(page, "pbr")), "PBR 1.50배 10년 중앙값 1.32배보다 높음 · 상위 39% 하위 5% 선 0.91배");
    assert.equal(await seen(metric(page, "foreign")),
      "외국인 지분율 50.57% 10년 중앙값 54.20%보다 낮음 · 하위 18% 하위 5% 선 47.10% 1년 전 대비 +1.20%p");
    assert.match(await metric(page, "foreign").locator("dl > div").nth(1).locator("dd span").first().getAttribute("class"), /metric-positive/);
    for (const id of ["price", "per", "pbr", "foreign"]) {
      const bar = metric(page, id).locator("[data-bar]");
      assert.match(await bar.getAttribute("style"), /var\(--secondary\)/, `${id}: the position is tinted in the one hue`);
      assert.doesNotMatch(await bar.locator("..").innerHTML(), /gains|losses|metric-/, `${id}: never up/down colours`);
    }
    const facts = metric(page, "price").locator("dl dd span").first();
    assert.match(await facts.getAttribute("class"), /metric-negative/, "Below the high in the down colour");
    assert.match(await metric(page, "price").locator("dl > div").nth(2).locator("dd span").first().getAttribute("class"), /metric-positive/);
    assert.equal(await metric(page, "price").locator("dl > div").nth(1).locator("dd span").first().getAttribute("class").then((c) => /metric-/.test(c)), false,
      "The 52-week range is a place, not a change");
    const coverage = flat(await positionCard(page).getByRole("region", { name: "커버리지" }).innerText());
    assert.equal(coverage, "창 2016년 12월 19일 ~ 2026년 12월 17일 · 2,450거래일 · 값이 있는 날 PER 2,450일 · PBR 2,380일(값이 없던 70일 제외)");
    const reading = flat(await positionCard(page).getByText("읽는 법").locator("..").innerText());
    assert.ok(reading.startsWith("읽는 법 막대는 지난 10년(상장이 늦으면 상장 이후) 가운데 오늘 값과 같거나 낮았던 날의 비율입니다."), reading);
  });

  await check("The method note opens on the server's definitions and the coverage counts", async () => {
    const details = section(page).locator("details").last();
    assert.equal(await details.getAttribute("open"), null, "Folded until asked");
    await details.locator("summary").click();
    for (const note of METHOD_NOTES) await details.getByText(note, { exact: true }).waitFor();
    await details.getByText("계산 kr_stock_position_v3 · 국내 종목 1,200개 중 위치를 낸 보통주 950개, 표본 부족 150개, 우선주 60개·스팩 40개 제외", { exact: true }).waitFor();
    await readable(page);
    await shot(page, "stock-position-1280-dark");
    await details.locator("summary").click();
  });

  await check("Light theme keeps the same reading", async () => {
    await setTheme(page, "light");
    await readable(page);
    await shot(page, "stock-position-1280-light");
    await setTheme(page, "dark");
  });

  await check("A short sample says 표본 부족 with its listing date, keeps the high and 1-year facts; small flows read in 만", async () => {
    await open(page, 7002);
    await waitForReport(page);
    const { report } = STOCKS[7002];
    assert.equal(await positionCard(page).getByRole("heading", { level: 2 }).innerText(), report.sentence);
    assert.equal(await seen(metric(page, "price")),
      "주가 12,850원 종가 표본 부족 · 2024년 6월 3일 상장 · 3년 미만 상장 이후 고점 대비 −30.2% 52주 범위 40% 1년 전 대비 +14.7% "
      + "1년 전 PER에 쓰던 결산이 적자라 이익과 PER로 나누지 않습니다.");
    assert.equal(await metric(page, "price").locator("[data-bar]").count(), 0, "No bar without a position");
    assert.equal(await seen(metric(page, "per")), "PER 31.2배 표본 부족 상장 3년 미만");
    assert.equal(await seen(metric(page, "pbr")), "PBR 2.41배 표본 부족 상장 3년 미만");
    assert.equal(await seen(metric(page, "foreign")), "외국인 지분율 3.40% 표본 부족 상장 3년 미만 1년 전 대비 −0.35%p");
    assert.equal(flat(await positionCard(page).getByRole("region", { name: "커버리지" }).innerText()),
      "창 2024년 6월 3일 ~ 2026년 12월 17일 · 626거래일 · 값이 있는 날 PER 412일(값이 없던 214일 제외) · PBR 626일");
    assert.equal(await flowsCard(page).getByRole("heading", { level: 2 }).innerText(), report.flows.sentence);
    assert.deepEqual(await tableRows(page), [
      ["외국인", "+230만", "−1,840만", "+4,120만", "+0.03%", "▲2"],
      ["기관", "0만", "−260만", "−1,150만", "−0.01%", "▼3"],
      ["개인", "−230만", "+2,100만", "−2,970만", "−0.02%", "▼1"],
    ]);
    assert.doesNotMatch(await seen(flowsCard(page)), /(^|[^\d.,])0억/, "Small amounts never read 0억");
    assert.match(await flowsCard(page).locator('tr[data-investor="inst"] td').nth(0).locator("span").first().getAttribute("class"), /text-ink-secondary/,
      "A true zero stays in ink");
    await readable(page);
    await shot(page, "stock-position-short-1280-dark");
  });

  await check("A loss-making stock says 적자라 PER 없음, never 0, and leads with the PBR position", async () => {
    await open(page, 7003);
    await waitForReport(page);
    const { report } = STOCKS[7003];
    assert.equal(await positionCard(page).getByRole("heading", { level: 2 }).innerText(), report.sentence);
    assert.equal(await seen(metric(page, "per")), "PER — 적자라 PER 없음 직전 결산이 적자라 KRX가 PER을 내지 않습니다.");
    await metric(page, "per").getByText("오늘 PER 없음").waitFor({ state: "attached" });
    assert.equal(await metric(page, "per").locator("[data-bar]").count(), 0);
    assert.equal(await seen(metric(page, "pbr")), "PBR 0.48배 10년 중앙값 0.86배보다 낮음 · 하위 3% 하위 5% 선 0.50배");
    assert.equal(await seen(metric(page, "foreign")),
      "외국인 지분율 8.02% 과거 기록을 모으는 중 창 안의 모든 거래일을 받은 뒤에 위치와 중앙값을 냅니다. 1년 전 대비 —");
    assert.equal(await metric(page, "foreign").locator("[data-bar]").count(), 0, "No position on part of the window");
    assert.equal(await seen(metric(page, "price")),
      "주가 8,420원 종가 10년 중 하위 13% 10년 중앙값 11,850원 · 하위 5% 선 7,980원 고점 대비 −60.7% 52주 범위 18% 1년 전 대비 −16.8%");
    assert.equal(flat(await positionCard(page).getByRole("region", { name: "커버리지" }).innerText()),
      "창 2016년 12월 19일 ~ 2026년 12월 17일 · 2,450거래일 · 값이 있는 날 PBR 2,450일");
    assert.deepEqual(await tableRows(page), [
      ["외국인", "−1.2억", "−5.6억", "−34.4억", "−0.61%", "▼9"],
      ["기관", "+0.4억", "+1.1억", "+12.7억", "+0.23%", "▲1"],
      ["개인", "+0.8억", "+4.3억", "+20.6억", "+0.36%", "▲2"],
    ]);
    await readable(page);
    await shot(page, "stock-position-loss-1280-dark");
  });

  await check("A SPAC and a preferred share say why there is no position and keep their tagged flows", async () => {
    for (const [id, tag, particle] of [[7004, "스팩", "은"], [7005, "우선주", "는"]]) {
      await open(page, id);
      await waitForReport(page);
      const { report } = STOCKS[id];
      assert.equal(await section(page).getAttribute("data-state"), "excluded");
      assert.equal(await positionCard(page).getByRole("heading", { level: 2 }).innerText(), report.sentence);
      assert.deepEqual(await positionCard(page).getByRole("list", { name: "기준" }).getByRole("listitem").allInnerTexts(), [tag]);
      assert.equal(await positionCard(page).locator("[data-row]").count(), 0, "No position rows");
      assert.equal(await positionCard(page).locator("[data-claim]").count(), 0, "A rule, not a computed claim");
      assert.deepEqual(await flowsCard(page).getByRole("list", { name: "기준" }).getByRole("listitem").allInnerTexts(), [tag]);
      assert.equal(await flowsCard(page).getByRole("heading", { level: 2 }).innerText(), report.flows.sentence);
      const reading = flat(await flowsCard(page).getByText("읽는 법").locator("..").innerText());
      assert.ok(reading.endsWith(`${tag}${particle} 한국 시장 투자자 수급 탭의 종목 표에서는 빠지지만 여기서는 그대로 보입니다.`), reading);
      assert.equal(await oldCard(page).count(), 0);
      await readable(page);
      await shot(page, `stock-position-${id === 7004 ? "spac" : "preferred"}-1280-dark`);
    }
    assert.deepEqual(await tableRows(page), [
      ["외국인", "+3.1억", "+9.4억", "+47.1억", "+0.41%", "▲3"],
      ["기관", "−1.2억", "−2.2억", "−10.9억", "−0.10%", "▼2"],
      ["개인", "−1.8억", "−7.1억", "−35.2억", "−0.31%", "▼3"],
    ]);
    await open(page, 7004);
    await waitForReport(page);
    assert.deepEqual(await tableRows(page), [
      ["외국인", "0만", "0만", "0만", "0.00%", "—"],
      ["기관", "0만", "+100만", "+100만", "+0.01%", "—"],
      ["개인", "−110만", "−420만", "−980만", "−0.10%", "▼2"],
    ]);
  });

  await check("Four sessions after listing: sums over those days, no 1-year change, no KRX ratios yet", async () => {
    await open(page, 7007);
    await waitForReport(page);
    const { report } = STOCKS[7007];
    assert.equal(await flowsCard(page).getByRole("heading", { level: 2 }).innerText(), report.flows.sentence);
    await flowsCard(page).getByText("상장 뒤 수급 기록일이 4일이라 5·20일 합은 그 날들만 더했습니다.", { exact: true }).waitFor();
    assert.equal(await seen(metric(page, "price")),
      "주가 23,900원 종가 표본 부족 · 2026년 12월 14일 상장 · 3년 미만 상장 이후 고점 대비 −8.1% 52주 범위 31% 1년 전 대비 —");
    await metric(page, "price").getByText("상장 1년 미만").waitFor({ state: "attached" });
    assert.equal(await metric(page, "price").locator('[title*="상장 이후"]').count(), 1, "The 52-week range says it starts at the listing");
    for (const id of ["per", "pbr"]) assert.match(await seen(metric(page, id)), /^(PER|PBR) — KRX 발표값 없음 결산 전 신규 상장이거나/);
    assert.equal(flat(await positionCard(page).getByRole("region", { name: "커버리지" }).innerText()), "창 2026년 12월 14일 ~ 12월 17일 · 4거래일");
    assert.equal(await seen(metric(page, "foreign")),
      "외국인 지분율 — 수집 준비 중 첫 수집이 끝나면 지금 지분율과 10년 중 위치를 보여 드립니다.", "A file built before the holdings were collected");
    await readable(page);
  });

  await check("A flow day missing from the lake is named in the data state and skipped, not zero", async () => {
    mode = "missing";
    await open(page, 7001);
    await waitForReport(page);
    const state = flat(await flowsCard(page).getByRole("region", { name: "데이터 상태" }).innerText());
    assert.ok(state.includes("수집 20일 합 구간 21거래일 중 20거래일"), state);
    assert.ok(state.includes("수급 미수집 1일 (12월 3일)"), state);
    await flowsCard(page).getByText("수급이 통째로 빠진 12월 3일은 건너뛰고 앞 기록일로 20일을 채웠습니다.", { exact: true }).waitFor();
    await readable(page);
    await shot(page, "stock-position-missing-day-1280-dark", flowsCard(page));
    mode = "normal";
  });

  await check("Before the first build: a plain empty state, and the old 20-session card stays", async () => {
    mode = "empty";
    await open(page, 7001);
    await section(page).getByText("종목 위치·수급이 아직 만들어지지 않았습니다").waitFor();
    await section(page).getByText("정기 회차(21시) 뒤 다시 확인해 주세요. 첫 계산이 끝나기 전에는 숫자를 채우지 않습니다.").waitFor();
    assert.equal(await section(page).locator("table").count(), 0);
    await oldCard(page).waitFor();
    await readable(page);
    await shot(page, "stock-position-not-built-1280-dark");
    mode = "normal";
  });

  await check("A ticker outside the file says so; the old card stays", async () => {
    await open(page, 7006);
    await section(page).getByText("이 종목은 위치·수급을 계산하지 않았습니다").waitFor();
    await section(page).getByText("기준일(12월 17일)에 KRX 종목 시세가 없는 종목은 계산하지 않습니다.").waitFor();
    await oldCard(page).waitFor();
    await readable(page);
  });

  await check("A failed request offers a retry that recovers; the old card covers the gap", async () => {
    mode = "error";
    await open(page, 7001);
    await section(page).getByText("종목 위치·수급을 불러오지 못했습니다").waitFor();
    await oldCard(page).waitFor();
    await readable(page);
    await shot(page, "stock-position-error-1280-dark");
    mode = "normal";
    await section(page).getByRole("button", { name: "다시 시도" }).click();
    await waitForReport(page);
    assert.equal(await oldCard(page).count(), 0);
  });

  await check("Loading shows a status first and holds the old card back", async () => {
    let release;
    gate = new Promise((resolve) => { release = resolve; });
    await open(page, 7003);
    await section(page).getByRole("status").getByText("종목 위치·수급을 불러오는 중…").waitFor();
    assert.equal(await oldCard(page).count(), 0, "No flash of the old card while the table loads");
    await shot(page, "stock-position-loading-1280-dark");
    gate = null;
    release();
    await waitForReport(page);
  });

  await check("A wide screen (1600) sets the two cards side by side; every cell still holds its figure", async () => {
    await page.setViewportSize({ width: 1600, height: 1000 });
    await open(page, 7001);
    await waitForReport(page);
    const flows = await flowsCard(page).boundingBox();
    const position = await positionCard(page).boundingBox();
    assert.ok(flows.x < position.x && Math.abs(flows.y - position.y) < 2, "Side by side, flows on the left");
    await readable(page);
    await shot(page, "stock-position-1600-dark");
    await page.setViewportSize({ width: 1280, height: 1000 });
  });

  await check("US stocks and KR ETFs get nothing new and never ask for the report", async () => {
    const before = asked.length;
    await open(page, US);
    await page.getByRole("heading", { name: "가격 흐름", exact: true }).waitFor();
    assert.equal(await section(page).count(), 0);
    await open(page, ETF);
    await page.getByRole("heading", { name: "가격 · 투자자 수급", exact: true }).waitFor();
    await oldCard(page).waitFor();
    assert.equal(await section(page).count(), 0);
    assert.equal(asked.length, before);
  });
  await desktop.close();

  await check("Phones (390, then 320): the flow list replaces the table, rows stack, nothing overflows, both themes", async () => {
    const mobile = await contextFor({ width: 390, height: 844 });
    const phone = await mobile.newPage();
    await open(phone, 7001);
    await waitForReport(phone);
    assert.equal(await flowsCard(phone).locator("table").isVisible(), false, "Phones read the list");
    const list = flowsCard(phone).locator("[data-flow-list]");
    assert.equal(await seen(list.locator('li[data-investor="frgn"]')), "외국인 연속 ▼6 1일 −312억 5일 −1,874억 20일 −1.4조 20일 시총 대비 −0.42%");
    const tops = await positionCard(phone).evaluate((card) => card.getBoundingClientRect().top);
    assert.ok((await flowsCard(phone).evaluate((card) => card.getBoundingClientRect().bottom)) <= tops, "Flows above the position");
    await readable(phone);
    await shot(phone, "stock-position-390-dark");
    await setTheme(phone, "light");
    await readable(phone);
    await shot(phone, "stock-position-390-light");
    for (const id of [7002, 7004]) {
      await open(phone, id);
      await waitForReport(phone);
      await readable(phone);
    }
    await phone.setViewportSize({ width: 320, height: 740 });
    for (const id of [7001, 7003, 7007]) {
      await open(phone, id);
      await waitForReport(phone);
      await readable(phone);
      const wide = await section(phone).evaluate((root) => [...root.querySelectorAll("*")]
        .filter((node) => node.getClientRects().length > 0 && node.getBoundingClientRect().right > window.innerWidth + 0.5)
        .map((node) => `${node.tagName} ${node.textContent.trim().slice(0, 20)}`));
      assert.deepEqual(wide, [], `Nothing past the right edge at 320 (${id})`);
    }
    await shot(phone, "stock-position-320-light");
    await setTheme(phone, "dark");
    await open(phone, 7001);
    await waitForReport(phone);
    await readable(phone);
    await shot(phone, "stock-position-320-dark");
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
