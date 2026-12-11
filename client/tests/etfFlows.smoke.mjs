// /insight ETF 자금흐름 (design spec 2026-12-10 kr-etf-weekly-flows §6, §9). Run against a local production server
// built and started with SITE_ACCESS_HASH = sha256("insight-local-ui-review"); every backend request is answered here,
// the report by the synthetic one in etfFlows.fixtures.mjs.
import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { fixtureFor } from "./marketExperience.fixtures.mjs";
import { HEADLINE, LEVERAGE_SENTENCE, PARTIAL, REVERSALS, STREAKS, reportFor } from "./etfFlows.fixtures.mjs";
import { capture, krwIn, krwSizeIn, krwUnitOf, localBaseURL, newSmokeContext, noAsciiMinus, noOverflow, noSmallText, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL("http://127.0.0.1:3145");
const output = await outputDir("/tmp/insight-etf-flows-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const REPORT = reportFor();
const URL_PATH = "/insight?tab=settled&section=etf_flows";
const results = [];
const errors = [];
const shots = [];
let mode = "normal";
/** While set, report requests wait for it — to see the loading state. */
let gate = null;

async function answer(path, url) {
  if (path === "insight/etf-flows") {
    if (gate) await gate;
    if (mode === "error") return { __status: 503, detail: "Synthetic failure" };
    if (mode === "empty") return { as_of: null };
    return reportFor(mode);
  }
  return fixtureFor(path, url.searchParams, "normal");
}

async function contextFor(viewport) {
  const context = await newSmokeContext(browser, { baseURL, viewport, errors, answer });
  context.setDefaultTimeout(15000);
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

const section = (page) => page.getByTestId("etf-flows");
const heading = (page) => section(page).getByRole("heading", { level: 2 });
const region = (page, name) => section(page).getByRole("region", { name, exact: true });
const kpi = (page, name) => section(page).getByRole("group", { name, exact: true });
const chart = (page) => section(page).getByTestId("etf-weekly-chart");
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
const amount = (value) => {
  const eok = Math.round(Math.abs(value) / 1e8);
  if (eok === 0) return "0억";
  const sign = value > 0 ? "+" : "−";
  return eok >= 1e4 ? `${sign}${(Math.round(Math.abs(value) / 1e11) / 10).toFixed(1)}조` : `${sign}${eok.toLocaleString("ko-KR")}억`;
};
const size = (value) => {
  const eok = Math.round(Math.abs(value) / 1e8);
  return eok >= 1e4 ? `${(Math.round(Math.abs(value) / 1e11) / 10).toFixed(1)}조` : `${eok.toLocaleString("ko-KR")}억`;
};
const unitsOf = (rows, keys) => Object.fromEntries(keys.map((key) => [key, krwUnitOf(rows.map((row) => row[key]))]));
const BUCKET_LABELS = REPORT.buckets.map((row) => row.label);
const GROUP_LABELS = REPORT.leverage.map((row) => row.label);
const SECTION_TITLES = (word) => [
  `① ${word} 요약`,
  "② 자산군별 흐름",
  "③ 많이 들어오고 나간 ETF",
  "④ 레버리지·인버스 청산 진행도",
  "⑤ 다음에 볼 것 · 이번 달과 다음 달 만기 채권 ETF",
  "⑥ 방법·정의·커버리지",
];

async function waitForReport(page, headline = HEADLINE) {
  await heading(page).filter({ hasText: headline }).waitFor();
  await page.waitForFunction(() => document.querySelector('[data-testid="etf-flows"]')?.getAttribute("aria-busy") === "false");
}
async function noEnglishOrIsoDates(page) {
  const text = await section(page).innerText();
  assert.doesNotMatch(text, /\b(undefined|NaN|null|Loading|No data|Infinity)\b/, "No placeholder or English state text");
  assert.doesNotMatch(text, /\d{4}-\d{2}-\d{2}|T00:00:00/, "Dates read as 'M월 D일'");
}
/** A table that is wider than its card would be clipped by the card's rounded overflow. */
async function fits(locator) {
  const [inner, outer] = await locator.evaluate((table) => [table.scrollWidth, table.parentElement.clientWidth]);
  assert.ok(inner <= outer + 1, `Table fits its card (${inner} ≤ ${outer})`);
}
/** Bars of the chart: [fill, top, bottom] in SVG units, and the zero line's y. */
async function bars(page) {
  return chart(page).locator("svg").evaluate((svg) => {
    const zero = [...svg.querySelectorAll("line")].find((line) => line.getAttribute("stroke") === "var(--border-strong)");
    return {
      zero: Number(zero.getAttribute("y1")),
      bars: [...svg.querySelectorAll("path")].map((path) => {
        const box = path.getBBox();
        return [path.getAttribute("fill"), box.y, box.y + box.height];
      }),
    };
  });
}

try {
  const desktop = await contextFor({ width: 1440, height: 1000 });
  const page = await desktop.newPage();
  await page.goto(URL_PATH);
  await waitForReport(page);

  await check("The header is the server's headline, tagged as a fact, with scope and chips", async () => {
    assert.equal(await heading(page).innerText(), HEADLINE);
    const header = flat(await section(page).locator("header").innerText());
    assert.match(header, /^(주장 유형 ?)?사실 /, "The headline carries its claim tag");
    assert.ok(header.includes(`국내 상장 ETF ${REPORT.coverage.listed.toLocaleString("ko-KR")}개의 설정·환매를 자산군별로 봅니다.`));
    assert.deepEqual(await section(page).getByRole("list", { name: "기준" }).getByRole("listitem").allInnerTexts(),
      ["단위 억·조원", "2012년부터", "상장·폐지 포함", "주는 월~금"]);
  });

  await check("Data state names the confirmed week, the running week as provisional, the source and cadence", async () => {
    const text = flat(await region(page, "데이터 상태").innerText());
    assert.match(text, /확정 12월 4일 주간 · 잠정 12월 9일까지\(이번 주 3거래일\) · KRX · 매일 21시 갱신/);
  });

  await check("Sections ① to ⑥ are all there, top to bottom", async () => {
    const titles = section(page).getByRole("heading", { level: 3 });
    assert.deepEqual(await titles.allInnerTexts(), SECTION_TITLES("지난주"));
    const tops = await titles.evaluateAll((nodes) => nodes.map((node) => node.getBoundingClientRect().top + scrollY));
    assert.deepEqual([...tops].sort((a, b) => a - b), tops);
    for (const title of SECTION_TITLES("지난주")) assert.ok(await region(page, title).isVisible(), `${title} is visible`);
  });

  await check("The four KPIs carry ratio, percentile and the 52-week decomposition", async () => {
    const { total } = REPORT;
    const w1 = flat(await kpi(page, "지난주 순유입").innerText());
    assert.ok(w1.includes(amount(total.w1)), `지난주 ${amount(total.w1)}`);
    assert.ok(w1.includes("순자산 대비 −0.09% · 2012년 이후 하위 12%"), w1);
    assert.ok(flat(await kpi(page, "4주 누적").innerText()).includes(`${amount(total.w4)} 순자산 대비 −0.14% · 2012년 이후 하위 22%`));
    assert.ok(flat(await kpi(page, "13주 누적").innerText()).includes(`${amount(total.w13)} 순자산 대비 +0.34% · 2012년 이후 하위 30%`));
    const aum = flat(await kpi(page, "순자산").innerText());
    assert.ok(aum.includes(size(total.aum)), `순자산 ${size(total.aum)}`);
    assert.ok(aum.includes(`1년 전 ${size(total.aum_1y)} · 순유입 ${amount(total.w52)} · 가격 효과 ${amount(total.price_effect)}`), aum);
  });

  await check("Rule sentences are the server's, each tagged as a fact", async () => {
    const lines = region(page, "규칙 요약").getByRole("listitem");
    const expected = [...STREAKS, ...REVERSALS];
    assert.equal(await lines.count(), expected.length);
    for (let i = 0; i < expected.length; i += 1) {
      const text = flat(await lines.nth(i).innerText());
      assert.match(text, /^(주장 유형 ?)?사실 /);
      assert.ok(text.endsWith(expected[i]), `Sentence ${i + 1}: ${text}`);
    }
  });

  await check("The weekly chart: a conclusion title, one axis, inflow up and outflow down, the running week hatched as 잠정", async () => {
    const figure = section(page).locator("figure");
    const confirmed = REPORT.weekly.filter((bar) => !bar.provisional);
    const outflowWeeks = confirmed.filter((bar) => bar.flow < 0).length;
    assert.equal(await figure.getByRole("heading", { level: 4 }).innerText(), `${confirmed.length}주 중 유출 주는 ${outflowWeeks}주`);
    const text = flat(await figure.innerText());
    assert.ok(text.includes("막대 하나가 한 주의 순유입입니다. 위는 유입, 아래는 유출입니다."));
    assert.ok(text.includes("빗금 막대는 아직 끝나지 않은 이번 주(잠정)입니다."));
    assert.ok(text.includes("자료 KRX · 2025년 12월 8일~12월 4일 · 좌수 × NAV"), text);
    assert.ok(text.includes("표본 52주"));
    assert.equal(await figure.locator("svg").count(), 1, "One chart, no second axis");
    const ticks = await chart(page).locator('svg text[dominant-baseline="middle"]').evaluateAll((nodes) =>
      nodes.map((node) => [node.getAttribute("x"), node.textContent]));
    assert.equal(new Set(ticks.map(([x]) => x)).size, 1, "All value labels sit on one axis");
    assert.ok(ticks.some(([, label]) => label === "0"), "The axis includes 0");
    const { zero, bars: drawn } = await bars(page);
    assert.equal(drawn.length, REPORT.weekly.length, "A bar for every week, the running one included");
    const fills = drawn.map(([fill]) => fill);
    assert.equal(fills.filter((fill) => fill === "var(--losses)").length, outflowWeeks);
    assert.equal(fills.filter((fill) => fill === "var(--gains)").length, confirmed.length - outflowWeeks);
    const hatched = fills.filter((fill) => fill.startsWith("url(#"));
    assert.equal(hatched.length, 1, "Only the running week is hatched");
    assert.ok(hatched[0].endsWith(PARTIAL.flow > 0 ? "-gains)" : "-losses)"), "The hatch keeps the direction colour");
    for (const [fill, top, bottom] of drawn) {
      if (fill.includes("gains")) assert.ok(Math.abs(bottom - zero) < 0.6 && top < zero, "Inflow bars rise from 0");
      else assert.ok(Math.abs(top - zero) < 0.6 && bottom > zero, "Outflow bars hang from 0");
    }
    assert.equal(await chart(page).locator("svg text", { hasText: "잠정" }).count(), 1, "The running week is labelled 잠정");
  });

  await check("Hover and arrow keys read one week, with the value first and the tooltip beside the bar", async () => {
    const tooltip = chart(page).getByRole("tooltip");
    const week = REPORT.weekly.at(-2);
    const column = chart(page).locator(`rect[data-week="${week.end}"]`);
    await column.hover();
    await tooltip.waitFor();
    const text = flat(await tooltip.innerText());
    assert.ok(text.startsWith(amount(week.flow)), `Value leads: ${text}`);
    assert.ok(text.endsWith("11월 30일~12월 4일 · 5거래일"), text);
    const [tip, slot] = [await tooltip.boundingBox(), await column.boundingBox()];
    assert.ok(tip.x >= slot.x + slot.width || tip.x + tip.width <= slot.x, "The tooltip does not cover the hovered column");
    await chart(page).locator(`rect[data-week="${PARTIAL.end}"]`).hover();
    assert.equal(flat(await tooltip.innerText()), `${amount(PARTIAL.flow)} 12월 7일~9일 · 3거래일 · 잠정`);
    await page.mouse.move(5, 5);
    await tooltip.waitFor({ state: "detached" });
    const live = chart(page).locator("[aria-live]");
    await chart(page).focus();
    assert.equal(await live.innerText(), `12월 7일~9일(진행 중, 잠정) · 3거래일 · 순유입 ${amount(PARTIAL.flow)}`);
    await page.keyboard.press("ArrowLeft");
    assert.equal(await live.innerText(), `11월 30일~12월 4일 · 5거래일 · 순유입 ${amount(week.flow)}`);
    await page.keyboard.press("Home");
    assert.equal(await live.innerText(), `2025년 12월 8일~12일 · 5거래일 · 순유입 ${amount(REPORT.weekly[0].flow)}`);
    await chart(page).blur();
  });

  await check("The chart has a table twin, newest week first", async () => {
    const twin = section(page).locator("details").filter({ has: page.locator("summary", { hasText: "표로 보기" }) });
    await twin.locator("summary").click();
    const rows = twin.locator("tbody tr");
    assert.equal(await rows.count(), REPORT.weekly.length);
    assert.equal(flat(await rows.first().innerText()), `12월 7일~9일 · 잠정 3 ${amount(PARTIAL.flow)}`);
    assert.equal(flat(await rows.last().innerText()), `2025년 12월 8일~12일 5 ${amount(REPORT.weekly[0].flow)}`);
    await twin.locator("summary").click();
  });

  await check("The running week has its own line and stays out of the sums", async () => {
    const text = flat(await region(page, "① 지난주 요약").innerText());
    assert.ok(text.includes(`잠정 이번 주 진행분(3거래일, 잠정) · 12월 7일~9일 ${amount(PARTIAL.flow)} 누적·연속·백분위에는 넣지 않습니다.`), text);
  });

  await check("The bucket table has the spec's columns, the fixed twelve rows, streaks, percentiles and sparks", async () => {
    const table = section(page).getByTestId("etf-bucket-table");
    assert.deepEqual(await table.locator("thead th").allInnerTexts(),
      ["자산군", "지난주", "4주", "13주", "52주", "주간 비율과 백분위", "연속", "13주 누적 추이", "순자산"]);
    const rows = table.locator("tbody tr");
    assert.equal(await rows.count(), 12);
    const names = await rows.locator("th").evaluateAll((cells) => cells.map((cell) => cell.firstElementChild.textContent));
    assert.deepEqual(names, BUCKET_LABELS, "Rows keep the fixed reading order");
    const unit = unitsOf(REPORT.buckets, ["w1", "w4", "w13", "w52", "aum"]);
    assert.ok(Object.values(unit).includes("조") && Object.values(unit).includes("억"), "The fixture exercises both units");
    for (const [index, row] of REPORT.buckets.entries()) {
      const cells = rows.nth(index).locator("td");
      assert.equal(flat(await rows.nth(index).locator("th").innerText()), `${row.label} ETF ${row.etfs.toLocaleString("ko-KR")}개`);
      const sums = (await cells.allInnerTexts()).slice(0, 4).map(flat);
      assert.deepEqual(sums, ["w1", "w4", "w13", "w52"].map((key) => krwIn(row[key], unit[key])), `${row.label} sums`);
      assert.match(await seen(cells.nth(4)), /^([+−]?\d+\.\d{2}%|—) (상위 \d+%|하위 \d+%|중간|—)$/, `${row.label} ratio`);
      const arrow = `${row.streak > 0 ? "▲" : "▼"}${Math.abs(row.streak)}`;
      assert.equal(await seen(cells.nth(5)), row.streak === 0 ? "—" : arrow, `${row.label} streak`);
      assert.equal(await seen(cells.nth(7)), krwSizeIn(row.aum, unit.aum));
    }
    await rows.nth(0).getByText("4주 연속 유출", { exact: true }).waitFor({ state: "attached" });
    assert.equal(await seen(rows.nth(2).locator("td").nth(4)), "+0.16% 상위 38%");
    const currency = rows.nth(BUCKET_LABELS.indexOf("통화")).locator("td").nth(4);
    assert.equal(await seen(currency), "−0.23% —");
    await currency.getByText("표본 40주, 52주 미만", { exact: true }).waitFor({ state: "attached" });
    assert.equal(await table.getByRole("img", { name: /^13주 누적 추이, 유입 \d+주·유출 \d+주/ }).count(), 12);
    await fits(table);
    const reading = flat(await region(page, "② 자산군별 흐름").innerText());
    assert.ok(reading.includes("백분위는 지난주 순유입을 그 전 주말 순자산으로 나눈 값이 2012년 이후 같은 자산군의 주들 가운데 어디인지입니다."));
    assert.ok(reading.includes("순자산과 ETF 수는 12월 4일 기준입니다."));
  });

  await check("Top ETFs: ten each way with bucket, events and links to stock search", async () => {
    for (const side of ["inflow", "outflow"]) {
      const table = section(page).getByTestId(`etf-top-${side}`);
      assert.deepEqual(await table.locator("thead th").allInnerTexts(), ["ETF", "지난주", "순자산 대비", "4주", "연속"]);
      const rows = table.locator("tbody tr");
      assert.equal(await rows.count(), REPORT.top[side].length);
      const unit = unitsOf(REPORT.top[side], ["w1", "w4"]);
      for (const [index, row] of REPORT.top[side].entries()) {
        const link = rows.nth(index).getByRole("link");
        assert.equal(await link.innerText(), row.name);
        assert.equal(await link.getAttribute("href"), `/stocksearch?q=${row.ticker}`);
        const cells = (await rows.nth(index).locator("td").allInnerTexts()).map(flat);
        assert.equal(cells[1], krwIn(row.w1, unit.w1));
        assert.equal(cells[3], krwIn(row.w4, unit.w4));
      }
      await fits(table);
    }
    await region(page, "지난주 순유입 상위 10개").waitFor();
    await region(page, "지난주 순유출 상위 10개").waitFor();
    const listing = await seen(section(page).getByTestId("etf-top-inflow").locator("tbody tr").nth(2));
    assert.equal(listing, "TIGER 미국3개지수액티브 0273T0 해외 주식 신규 상장 +1,180억 — +1,180억 ▲1");
    const delisting = await seen(section(page).getByTestId("etf-top-outflow").locator("tbody tr").nth(2));
    assert.equal(delisting, "HK 26-11 회사채(AA-이상)액티브 0233L0 국내 채권 상장폐지 −920억 −100.00% −960억 ▼2");
  });

  await check("Leverage: the sentence, eight groups in order, the 52-week peak with its date, an empty group", async () => {
    const sentence = flat(await region(page, "청산 진행도 요약").innerText());
    assert.ok(sentence.endsWith(LEVERAGE_SENTENCE), sentence);
    const table = section(page).getByTestId("etf-leverage-table");
    assert.deepEqual(await table.locator("thead th").allInnerTexts(), ["묶음", "순자산", "지난주", "4주", "13주", "52주 고점 대비", "연속"]);
    const rows = table.locator("tbody tr");
    const names = await rows.locator("th").evaluateAll((cells) => cells.map((cell) => cell.firstElementChild.textContent));
    assert.deepEqual(names, GROUP_LABELS);
    assert.equal(await seen(rows.nth(0)),
      "코스피200 레버리지 KODEX 레버리지 · TIGER 레버리지 4.2조 −1,040억 +2,200억 +9,100억 −14.2% 고점 2025년 12월 19일 ▼2");
    // 순자산 reads in 조 down the column, so the empty group's zero does too; the flows stay in 억.
    assert.equal(await seen(rows.nth(2)), "단일종목 레버리지 상장 ETF 없음 0조 0억 0억 0억 — —");
    await fits(table);
    const reading = flat(await region(page, "④ 레버리지·인버스 청산 진행도").innerText());
    assert.ok(reading.includes("고점 대비는 좌수를 오늘 NAV로 환산한 규모의 52주 고점과 비교한 값입니다(12월 9일 기준). 가격이 아니라 설정·환매만 반영합니다."));
  });

  await check("Next to watch lists the maturing bond ETFs with month and size", async () => {
    const items = section(page).getByRole("list", { name: "만기가 다가온 채권 ETF" }).getByRole("listitem");
    assert.deepEqual((await items.allInnerTexts()).map(flat),
      ["KODEX 26-12 회사채(AA-이상)액티브 만기 12월 1,380억", "RISE 27-01 은행채액티브 만기 2027년 1월 740억"]);
    const text = flat(await region(page, SECTION_TITLES("지난주")[4]).innerText());
    assert.ok(text.includes("만기 때 남은 순자산이 환매로 잡혀 채권형 유출로 보입니다."));
    assert.ok(text.includes("2개 · 순자산 합 2,120억 · 12월 9일 기준"), text);
  });

  await check("Method: coverage lines and the definitions, folded until asked", async () => {
    const method = region(page, "⑥ 방법·정의·커버리지");
    const text = flat(await method.innerText());
    assert.ok(text.includes("상장 1,184개 모두 분류(기타 0) · 2012년 이후 신규 상장 1,341건·상장폐지 262건 반영 · 분할 방어 0건"), text);
    assert.ok(text.includes("NAV 없는 날 2건 제외"), text);
    const details = method.locator("details");
    assert.equal(await details.getAttribute("open"), null, "Folded until asked");
    await details.locator("summary").click();
    await details.getByText("(그날 상장좌수 − 전날 상장좌수) × 그날 NAV", { exact: false }).waitFor();
    await details.getByText("‘12월자동연장’ 같은 이름은 만기형이 아닙니다", { exact: false }).waitFor();
    await details.getByText("'—' 표시", { exact: false }).waitFor();
    await noEnglishOrIsoDates(page);
    await noOverflow(page);
    await shot(page, "etf-desktop-dark");
    await details.locator("summary").click();
  });

  await check("Text keeps the 12px floor and writes negatives with the true minus", async () => {
    await noSmallText(page);
    await noAsciiMinus(page);
  });

  await check("Light theme keeps the same reading", async () => {
    await setTheme(page, "light");
    await noOverflow(page);
    await shot(page, "etf-desktop-light");
    await setTheme(page, "dark");
  });

  await check("Friday data: the report week is 이번 주 and nothing is provisional", async () => {
    mode = "friday";
    await page.goto(URL_PATH);
    await waitForReport(page, HEADLINE.replace("지난주(", "이번 주("));
    assert.deepEqual(await section(page).getByRole("heading", { level: 3 }).allInnerTexts(), SECTION_TITLES("이번 주"));
    await kpi(page, "이번 주 순유입").waitFor();
    const state = flat(await region(page, "데이터 상태").innerText());
    assert.match(state, /확정 12월 4일 주간 · KRX · 매일 21시 갱신/);
    assert.doesNotMatch(state, /잠정/);
    const { bars: drawn } = await bars(page);
    assert.equal(drawn.length, 52);
    assert.equal(drawn.filter(([fill]) => fill.startsWith("url(#")).length, 0);
    assert.equal(await chart(page).locator("svg text", { hasText: "잠정" }).count(), 0);
    assert.doesNotMatch(flat(await section(page).innerText()), /이번 주 진행분|빗금 막대/);
    assert.equal(await section(page).getByTestId("etf-bucket-table").locator("thead th").nth(1).innerText(), "이번 주");
    await noOverflow(page);
    mode = "normal";
  });

  await check("An unbuilt report explains itself", async () => {
    mode = "empty";
    await page.goto(URL_PATH);
    await section(page).getByText("ETF 자금흐름이 아직 만들어지지 않았습니다").waitFor();
    assert.equal(await heading(page).innerText(), "국내 ETF 자금흐름");
    await section(page).getByText("정기 회차(21시) 뒤 다시 확인해 주세요.", { exact: false }).waitFor();
    assert.equal(await section(page).locator("table").count(), 0);
    await noOverflow(page);
    await shot(page, "etf-desktop-empty");
  });

  await check("A failed request offers a retry that recovers", async () => {
    mode = "error";
    await page.goto(URL_PATH);
    await section(page).getByText("ETF 자금흐름을 불러오지 못했습니다").waitFor();
    await noOverflow(page);
    await shot(page, "etf-desktop-error");
    mode = "normal";
    await section(page).getByRole("button", { name: "다시 시도" }).click();
    await waitForReport(page);
  });

  await check("Loading shows a status first", async () => {
    let release;
    gate = new Promise((resolve) => { release = resolve; });
    await page.goto(URL_PATH);
    await section(page).getByRole("status").getByText("ETF 자금흐름을 불러오는 중…").waitFor();
    assert.equal(await heading(page).innerText(), "국내 ETF 자금흐름");
    gate = null;
    release();
    await waitForReport(page);
  });
  await desktop.close();

  await check("Phone 390 in both themes and every state reads cards, and 320 has no overflow", async () => {
    const mobile = await contextFor({ width: 390, height: 844 });
    const phone = await mobile.newPage();
    mode = "normal";
    await phone.goto(URL_PATH);
    await waitForReport(phone);
    assert.equal(await section(phone).getByTestId("etf-bucket-table").isVisible(), false, "Phones read cards, not the nine-column table");
    const buckets = section(phone).getByRole("list", { name: "자산군별 흐름" }).getByRole("listitem");
    assert.equal(await buckets.count(), 12);
    assert.deepEqual(
      await buckets.evaluateAll((items) => items.map((item) => item.querySelector("p").textContent)),
      BUCKET_LABELS,
    );
    // Cards keep the table's column units: the flows in 억, 순자산 in 조.
    assert.match(await seen(buckets.first()), /^국내 주식 · 시장 대표 ETF 89개 · 순자산 74\.2조 ▼4 지난주 −3,870억 4주 [+−][\d,]+억 13주 [+−][\d,]+억 52주 \+241,000억 주간 비율과 백분위 −0\.52% 하위 18%$/);
    assert.equal(await section(phone).getByRole("list", { name: "레버리지·인버스 묶음" }).getByRole("listitem").count(), 8);
    assert.equal(await section(phone).getByRole("list", { name: "지난주 순유입 상위 10개" }).getByRole("listitem").count(), 10);
    const column = chart(phone).locator(`rect[data-week="${REPORT.weekly[20].end}"]`);
    await column.click();
    const tip = await chart(phone).getByRole("tooltip").boundingBox();
    assert.ok(tip.x >= 0 && tip.x + tip.width <= 390, "The tooltip stays on screen");
    await phone.mouse.move(1, 1);
    await noOverflow(phone);
    await shot(phone, "etf-mobile-dark");
    await setTheme(phone, "light");
    await noOverflow(phone);
    await shot(phone, "etf-mobile-light");
    for (const state of ["empty", "error"]) {
      mode = state;
      await phone.reload();
      await section(phone).getByText(state === "empty" ? "ETF 자금흐름이 아직" : "불러오지 못했습니다", { exact: false }).waitFor();
      await noOverflow(phone);
      await shot(phone, `etf-mobile-${state}`);
    }
    mode = "normal";
    await phone.reload();
    await waitForReport(phone);
    await phone.setViewportSize({ width: 320, height: 740 });
    await noOverflow(phone);
    // Amounts in one unit run long (+241,000억); on a 320 phone every card value still fits its own cell.
    for (const name of ["자산군별 흐름", "레버리지·인버스 묶음"]) {
      const spill = await section(phone).getByRole("list", { name }).locator("dd").evaluateAll((cells) =>
        cells.filter((cell) => cell.scrollWidth > cell.clientWidth + 1).map((cell) => cell.textContent));
      assert.deepEqual(spill, [], `${name}: card values fit at 320`);
    }
    await shot(phone, "etf-mobile-320-light");
    await setTheme(phone, "dark");
    await noOverflow(phone);
    await shot(phone, "etf-mobile-320-dark");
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
