// Institutions stage 5 (institutions spec 2026-12-10 §2–§5): where our own data stands against each forecast, the
// forecast screen's conclusion and chart, page notes on a document's reading aid that open the reader at that page,
// the overview's conclusion headings and the research library's question-then-answer notes. Run against a local
// production server built and started with SITE_ACCESS_HASH = sha256("insight-local-ui-review"); every backend
// request is answered here with synthetic data.
import assert from "node:assert/strict";
import { chromium } from "playwright";

import { institutionsFixture } from "./institutions.fixtures.mjs";
import {
  DOC_HTML,
  DOC_NO_TEXT,
  DOC_PDF,
  FINDING,
  LIBRARY,
  NO_TEXT_URL,
  QUOTE,
  analysisFixture,
  docFixture,
  forecastState,
  forecastsFixture,
  overviewFixture,
  overviewState,
  textFixture,
} from "./institutionsChecks.fixtures.mjs";
import { fixtureFor as shellFixture } from "./marketExperience.fixtures.mjs";
import { capture, localBaseURL, newSmokeContext, noAsciiMinus, noOverflow, noSmallText, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL("http://127.0.0.1:3147");
const output = await outputDir("/tmp/insight-institutions-checks-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const errors = [];
const marks = new Map();
const passed = [];
const failed = [];
const shots = [];

function answer(path, url, request) {
  const params = url.searchParams;
  if (path === "institutions/forecasts") return forecastsFixture(params);
  if (path === "institutions/overview") return overviewFixture();
  if (path === "research/library") return LIBRARY;
  const doc = path.match(/^institutions\/docs\/([0-9a-f]{64})(?:\/(text|analysis|read|saved))?$/);
  if (doc && docFixture(doc[1])) {
    const [, docId, tail] = doc;
    if (!tail) return docFixture(docId);
    if (tail === "text") return textFixture(docId, params);
    if (tail === "analysis") return analysisFixture(docId);
    return { doc_id: docId, read: true, saved: false };
  }
  if (path.startsWith("institutions")) {
    let body = null;
    try {
      body = request.postDataJSON();
    } catch {
      body = null;
    }
    return institutionsFixture(path, params, { method: request.method(), body, state: marks });
  }
  return shellFixture(path, params, "normal");
}

const context = await newSmokeContext(browser, { baseURL, viewport: { width: 1440, height: 1000 }, errors, answer });
context.setDefaultTimeout(15000);
// Keep the run hermetic: the market ticker's third-party widget is answered with nothing.
await context.route("https://s3.tradingview.com/**", (route) => route.fulfill({ contentType: "application/javascript", body: "" }));
await context.route("https://www.tradingview-widget.com/**", (route) => route.fulfill({ contentType: "text/html", body: "" }));
const page = await context.newPage();

// Every check runs even after one fails, so a run lists all failures; fixture modes reset between.
async function check(name, callback) {
  const before = errors.length;
  try {
    await callback();
    passed.push(name);
    console.log(`PASS ${name}`);
  } catch (error) {
    failed.push(name);
    console.log(`FAIL ${name}\n  ${String(error?.message ?? error).split("\n").join("\n  ")}`);
    for (const seen of errors.slice(before)) console.log(`  page error: ${seen}`);
  } finally {
    forecastState.mode = "current";
    overviewState.mode = "summary";
  }
}
/** Rendered text, one string per element: cells, blocks and flex items apart by one space. */
const texts = (locator) => locator.evaluateAll((nodes) => nodes.map((node) => node.innerText.replace(/\s+/g, " ").trim()));
/** The characters as written, without layout: a chip's symbol stays against its word. */
const plain = (locator) => locator.evaluateAll((nodes) => nodes.map((node) => node.textContent.replace(/\s+/g, " ").trim()));
/** A check line: the chip, then the note after it. */
const parts = (locator) => locator.evaluateAll((nodes) =>
  nodes.map((node) => [...node.children].map((child) => child.textContent.replace(/\s+/g, " ").trim()).join(" ")));
/** A conclusion with its claim tag: the tag's kind and the sentences after it. */
const fact = (locator) => locator.first().evaluate((node) => ({
  claim: node.querySelector("[data-claim]")?.dataset.claim,
  text: node.lastElementChild.innerText.replace(/\s+/g, " ").trim(),
}));
const themeOf = () => page.evaluate(() => (document.documentElement.classList.contains("light") ? "light" : "dark"));
/** Waits until the page background has settled on the theme's canvas colour. */
async function settled(theme) {
  await page.waitForFunction((next) => {
    if (document.documentElement.classList.contains("light") !== (next === "light")) return false;
    const probe = document.createElement("div");
    probe.style.backgroundColor = "var(--canvas)";
    document.body.append(probe);
    const canvas = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return getComputedStyle(document.body).backgroundColor === canvas;
  }, theme);
}
async function setTheme(theme) {
  if ((await themeOf()) === theme) return;
  await page.getByRole("button", { name: theme === "light" ? "라이트 모드로 전환" : "다크 모드로 전환", exact: true }).click();
  await settled(theme);
}
async function shot(name) {
  await page.evaluate(() => document.fonts.ready);
  await capture(page, output, name);
  shots.push(`${output}/${name}.png`);
}
/** The colour text-ink paints, to show the position chips wear the text ink rather than a rise/fall colour. */
const inkColor = () => page.evaluate(() => {
  const probe = document.createElement("span");
  probe.className = "text-ink";
  document.body.append(probe);
  const color = getComputedStyle(probe).color;
  probe.remove();
  return color;
});

async function openForecasts(variable) {
  await page.goto(`/institutions/forecasts?variable=${variable}`);
  await page.getByTestId("institutions-forecasts").waitFor();
}

await check("The forecast screen opens with the conclusion and our line against the period-end forecasts", async () => {
  await openForecasts("sp500_level");
  const head = page.getByTestId("forecast-head");
  await head.waitFor();
  assert.deepEqual(await fact(head), {
    claim: "사실",
    text: "2026년 말 S&P 500 지수 — Alpha Bank 7,800–8,000(11월 27일 자료). 지금 7,257(12월 8일)로 범위 아래, 하단까지 +7.5%, 남은 평일 17일."
      + " 2027년 말 S&P 500 지수 — 기관 2곳 범위 8,200–8,700(12월 3일~12월 8일 자료). 지금 7,257(12월 8일)은 2곳 모두의 범위 아래, 남은 평일 278일.",
  });
  const figure = page.locator("figure").filter({ has: head });
  assert.match(await figure.innerText(), /읽는 법\s*선은 우리 자료\(S&P 500 지수\(\^GSPC\)\)의 실제 값, 오른쪽 막대는 기관이 밝힌 기간 끝 전망 범위입니다\. 점은 범위 없이 한 값을 밝힌 전망입니다\./);
  assert.match(await figure.innerText(), /표본 105주/);
  assert.deepEqual(await texts(page.getByTestId("forecast-legend").locator("li")), ["우리 자료", "Alpha Bank", "Beta Securities", "Gamma Capital"]);
  assert.equal(await page.getByTestId("forecast-now").textContent(), "지금 7,257");
  assert.equal(await page.getByTestId("forecast-mark").count(), 3);
  // One categorical colour per institution in a fixed order; the line is the neutral ink.
  const fills = await page.getByTestId("forecast-mark").evaluateAll((nodes) =>
    nodes.map((node) => node.querySelector("circle, rect:not([fill=transparent])").getAttribute("fill")));
  assert.deepEqual(fills, ["var(--chart-3)", "var(--chart-2)", "var(--chart-1)"]);
  assert.equal(await page.getByTestId("forecast-chart").locator("path").first().getAttribute("stroke"), "var(--text-secondary)");
  // Names beside the marks stay inside the chart and apart from each other and from the "지금" label.
  const boxes = await page.getByTestId("forecast-chart").evaluate((chart) => {
    const svg = chart.querySelector("svg").getBoundingClientRect();
    const labels = [...chart.querySelectorAll('[data-testid="forecast-mark-label"], [data-testid="forecast-now"]')].map((node) => {
      const box = node.getBoundingClientRect();
      return { text: node.textContent, left: box.left, right: box.right, top: box.top, bottom: box.bottom };
    });
    return { svg: { left: svg.left, right: svg.right }, labels };
  });
  assert.ok(boxes.labels.length >= 2, "the institutions' names stand beside their marks at 1440px");
  for (const label of boxes.labels) {
    assert.ok(label.left >= boxes.svg.left - 0.5 && label.right <= boxes.svg.right + 0.5, `${label.text} stays inside the chart`);
  }
  for (const [i, a] of boxes.labels.entries()) {
    for (const b of boxes.labels.slice(i + 1)) {
      const apart = a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top;
      assert.ok(apart, `${a.text} and ${b.text} must not overlap`);
    }
  }
});

await check("Hovering or focusing a mark names the institution, period and document date; the line reads our value", async () => {
  const tooltip = page.getByTestId("forecast-tooltip");
  const mark = page.getByTestId("forecast-mark").nth(2);
  const box = await mark.boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  assert.equal((await texts(tooltip))[0], "7,800–8,000 Alpha Bank · 2026년 말 · 11월 27일 자료");
  const chart = await page.getByTestId("forecast-chart").boundingBox();
  await page.mouse.move(chart.x + chart.width * 0.3, chart.y + chart.height / 2);
  assert.match((await texts(tooltip))[0], /^[\d,]+ 우리 자료 · (2025년 )?\d+월 \d+일$/);
  await page.mouse.move(chart.x + chart.width / 2, chart.y - 40);
  assert.equal(await tooltip.count(), 0);
  await page.getByTestId("forecast-mark").first().focus();
  assert.equal((await texts(tooltip))[0], "8,700 Beta Securities · 2027년 말 · 12월 3일 자료");
  await page.getByTestId("forecast-mark").first().blur();
});

await check("The table view lists every forecast and our weekly values", async () => {
  await page.getByRole("button", { name: "표로 보기" }).click();
  const table = page.getByTestId("forecast-table");
  await table.waitFor();
  const rows = await texts(table.locator("table").first().locator("tbody tr"));
  assert.deepEqual(rows, [
    "Beta Securities 2027년 말 8,700 12월 3일",
    "Gamma Capital 2027년 말 8,200–8,400 12월 8일",
    "Alpha Bank 2026년 말 7,800–8,000 11월 27일",
  ]);
  assert.equal(await table.locator("table").nth(1).locator("tbody tr").count(), 105);
  assert.equal((await texts(table.locator("table").nth(1).locator("tbody tr").first()))[0], "12월 8일 7,257");
  await page.getByRole("button", { name: "표 닫기" }).click();
});

await check("Each forecast row says where our value stands, in words and a symbol, in the text ink", async () => {
  const chips = await plain(page.getByTestId("check-chip"));
  assert.deepEqual(chips, [
    "▼범위 아래 · 하단까지 +19.9%",
    "▼범위 아래 · 하단까지 +13.0%",
    "▼범위 아래 · 하단까지 +7.5%",
    "기준이 달라 판정 안 함",
  ]);
  const lines = await parts(page.getByTestId("forecast-check"));
  assert.equal(lines[2], "▼범위 아래 · 하단까지 +7.5% 지금 7,257(12월 8일) · 11월 27일 자료");
  assert.equal(lines[3], "기준이 달라 판정 안 함 지금 7,257(12월 8일) · 12월 3일 자료");
  const ink = await inkColor();
  const colors = await page.getByTestId("check-chip").evaluateAll((nodes) => nodes.map((node) => getComputedStyle(node).color));
  assert.ok(colors.every((color) => color === ink), `chips wear the text ink: ${colors.join(", ")} vs ${ink}`);
  await shot("forecasts-sp500-1440-dark");
});

await check("An ended period gets its verdict line and each forecast its settled value", async () => {
  forecastState.mode = "ended";
  await openForecasts("sp500_level");
  assert.deepEqual(await fact(page.getByTestId("forecast-verdicts")), { claim: "사실", text: "2026년 말 판정: 2건 중 범위 안 1건" });
  const head = (await fact(page.getByTestId("forecast-head"))).text;
  assert.match(head, /^2027년 말 S&P 500 지수 — 기관 2곳 범위 8,200–8,700\(.+ 자료\)\. 지금 7,400\(1월 5일\)은 2곳 모두의 범위 아래, 남은 평일 259일\.$/);
  const chips = await plain(page.getByTestId("check-chip"));
  assert.ok(chips.includes("실제 7,412 · ▼범위 아래(−5.0%)"), chips.join(" | "));
  assert.ok(chips.includes("실제 7,412 · ●범위 안"), chips.join(" | "));
  const lines = await parts(page.getByTestId("forecast-check"));
  assert.ok(lines.includes("실제 7,412 · ▼범위 아래(−5.0%) 12월 31일 관측 · 11월 27일 자료"), lines.join(" | "));
  await shot("forecasts-sp500-ended-1440-dark");
});

await check("Rates count in percentage points and a split period says how many ranges hold our value", async () => {
  await openForecasts("us_10y");
  const head = (await fact(page.getByTestId("forecast-head"))).text;
  assert.equal(
    head,
    "2026년 말 미국 10년 금리 — Alpha Bank 4.25–4.75%(11월 27일 자료). 지금 5.01%(12월 7일)로 범위 위, 상단까지 −0.26%p, 남은 평일 17일."
      + " 2027년 말 미국 10년 금리 — 기관 2곳 범위 4.6–5.5%(12월 3일~12월 8일 자료). 지금 5.01%(12월 7일)는 2곳 중 1곳의 범위 안, 남은 평일 278일.",
  );
  const chips = await plain(page.getByTestId("check-chip"));
  assert.deepEqual(chips, ["▲범위 위 · 상단까지 −0.41%p", "●범위 안", "▲범위 위 · 상단까지 −0.26%p"]);
});

await check("A macro variable and a variable we do not have are described, not compared", async () => {
  await openForecasts("us_cpi");
  assert.deepEqual(await fact(page.getByTestId("forecast-head")), {
    claim: "사실",
    text: "미국 CPI의 최근 관측은 9월 전년비 3.7%입니다. 전망은 4분기 대비 4분기, 관측은 그달 전년비라 직접 비교가 아닙니다.",
  });
  assert.equal(await page.getByTestId("forecast-chart").count(), 0);
  assert.deepEqual(await parts(page.getByTestId("forecast-check")), ["직접 비교 아님 최근 관측 9월 전년비 3.7% · 12월 8일 자료"]);
  await openForecasts("wti");
  assert.deepEqual(await fact(page.getByTestId("forecast-head")), { claim: "사실", text: "WTI는 우리 자료에 없는 변수라 지금 값과 비교하지 않습니다." });
  assert.equal(await page.getByTestId("forecast-check").count(), 0, "the head sentence says it once; no chip per row");
  assert.equal(await page.getByTestId("forecast-chart").count(), 0);
  await openForecasts("kospi");
  assert.equal(await page.getByTestId("forecast-head").count(), 0);
  assert.equal(await page.getByTestId("forecast-verdicts").count(), 0);
});

const notesOf = (locator) => locator.getByTestId("page-notes").first().locator("a");

await check("A reading aid ends its points with page notes, never the quoted sentences", async () => {
  await page.goto(`/institutions/docs/${DOC_PDF}`);
  const panel = page.getByTestId("analysis-panel");
  await panel.getByTestId("analysis-summary").waitFor();
  const lead = panel.getByTestId("analysis-summary").locator("p").first();
  assert.deepEqual(await texts(notesOf(lead)), ["p.1", "p.3"]);
  const points = panel.getByTestId("analysis-summary").locator("li");
  assert.deepEqual(await texts(notesOf(points.nth(0))), ["p.4", "p.9", "p.14"]);
  assert.equal(await points.nth(1).getByTestId("page-notes").count(), 0);
  assert.deepEqual(await texts(notesOf(panel.getByTestId("analysis-house-views").locator("li").nth(1))), ["p.6", "p.7"]);
  assert.deepEqual(await texts(notesOf(panel.getByTestId("analysis-korea"))), ["p.12"]);
  const hrefs = await panel.getByTestId("page-notes").locator("a").evaluateAll((nodes) => nodes.map((node) => node.getAttribute("href")));
  assert.ok(hrefs.every((href) => href.startsWith(`/institutions/docs/${DOC_PDF}/read?page=`)), hrefs.join(" "));
  assert.equal(await notesOf(lead).first().getAttribute("aria-label"), "원문 1쪽 보기");
  assert.equal(await page.getByText(QUOTE).count(), 0);
  const chips = await plain(panel.getByTestId("check-chip"));
  assert.deepEqual(chips, ["▼범위 아래 · 하단까지 +19.9%", "기준이 달라 판정 안 함", "직접 비교 아님"]);
  assert.equal(await panel.getByTestId("forecast-check").count(), 3, "a variable we do not hold gets no chip");
  assert.equal((await panel.getByTestId("forecast-unchecked-note").innerText()).trim(),
    "판정 표시가 없는 숫자는 우리 자료에 없는 변수라 지금 값과 비교하지 않았습니다.");
  assert.equal((await parts(panel.getByTestId("forecast-check")))[0], "▼범위 아래 · 하단까지 +19.9% 지금 7,257(12월 8일) · 12월 2일 자료");
  const ink = await inkColor();
  const colors = await panel.getByTestId("check-chip").evaluateAll((nodes) => nodes.map((node) => getComputedStyle(node).color));
  assert.ok(colors.every((color) => color === ink));
  await shot("doc-pdf-1440-dark");
});

await check("A page note opens the reader at that page and outlines it for a moment", async () => {
  await page.getByTestId("analysis-summary").getByRole("link", { name: "원문 14쪽 보기" }).click();
  await page.waitForURL((url) => url.pathname === `/institutions/docs/${DOC_PDF}/read` && url.searchParams.get("page") === "14");
  const target = page.locator("#page-14");
  await target.waitFor();
  await page.waitForFunction(() => document.querySelector("#page-14")?.dataset.marked === "true");
  assert.equal(await page.locator("#page-11").count(), 1);
  assert.equal(await page.locator("#page-10").count(), 0);
  const placed = await page.evaluate(() => {
    const box = document.querySelector("#page-14").getBoundingClientRect();
    const header = document.querySelector("header.sticky").getBoundingClientRect();
    return { top: box.top, header: header.bottom, height: window.innerHeight };
  });
  assert.ok(placed.top >= placed.header && placed.top < placed.height / 2, `page 14 sits below the header: ${JSON.stringify(placed)}`);
  await page.screenshot({ path: `${output}/reader-page-14-1440-dark.png` });
  shots.push(`${output}/reader-page-14-1440-dark.png`);
  await page.waitForFunction(() => !document.querySelector("#page-14")?.dataset.marked, null, { timeout: 6000 });
});

await check("A page note link opened on its own (new tab, reload) lands on its page too", async () => {
  await page.goto(`/institutions/docs/${DOC_PDF}/read?page=7`);
  await page.waitForFunction(() => document.querySelector("#page-7")?.dataset.marked === "true");
  const placed = await page.evaluate(() => {
    const box = document.querySelector("#page-7").getBoundingClientRect();
    return { top: box.top, header: document.querySelector("header.sticky").getBoundingClientRect().bottom };
  });
  assert.ok(placed.top >= placed.header && placed.top < 500, JSON.stringify(placed));
  // The outline is a 2px ring in the primary colour.
  await page.waitForFunction(() => /rgb\(\d+, \d+, \d+\) 0px 0px 0px 2px/.test(getComputedStyle(document.querySelector("#page-7")).boxShadow));
});

await check("A page past the end of the text opens page 1", async () => {
  await page.goto(`/institutions/docs/${DOC_PDF}/read?page=999`);
  await page.locator("#page-1").waitFor();
  assert.equal(await page.locator("[data-marked]").count(), 0);
  await page.goto(`/institutions/docs/${DOC_PDF}/read?page=abc`);
  await page.locator("#page-1").waitFor();
});

await check("Web text is cited by part, and without a reader a note opens the original at its page", async () => {
  await page.goto(`/institutions/docs/${DOC_HTML}`);
  const lead = page.getByTestId("analysis-summary").locator("p").first();
  await lead.waitFor();
  assert.deepEqual(await texts(notesOf(lead)), ["부분 2"]);
  assert.equal(await notesOf(lead).first().getAttribute("href"), `/institutions/docs/${DOC_HTML}/read?page=2`);
  assert.equal(await notesOf(lead).first().getAttribute("aria-label"), "원문 부분 2 보기");
  await page.goto(`/institutions/docs/${DOC_NO_TEXT}`);
  const original = page.getByTestId("analysis-summary").locator("p").first();
  await original.waitFor();
  const links = notesOf(original);
  assert.deepEqual(
    await links.evaluateAll((nodes) => nodes.map((node) => [node.getAttribute("href"), node.getAttribute("target")])),
    [[`${NO_TEXT_URL}#page=1`, "_blank"], [`${NO_TEXT_URL}#page=3`, "_blank"]],
  );
});

await check("The overview leads with where the institutions agree and split, and counts the week's changes", async () => {
  await page.goto("/institutions/overview");
  const summary = page.getByTestId("overview-summary");
  await summary.waitFor();
  assert.deepEqual(await fact(summary), {
    claim: "사실",
    text: "AI 투자 사이클은 7곳 중 6곳이 '확대'입니다. 연준 정책은 6곳 중 5곳이 '인상 쪽'입니다. 미국 경기는 견조 3·둔화 3·침체 위험 1로 엇갈립니다.",
  });
  await page.getByRole("heading", { name: "이번 주 바뀐 것 · 입장 3건 · 전망 2건", exact: true }).waitFor();
  await shot("overview-1440-dark");
  overviewState.mode = "quiet";
  await page.reload();
  await page.getByRole("heading", { name: "이번 주 바뀐 것 · 입장 3건", exact: true }).waitFor();
  assert.equal(await page.getByTestId("overview-summary").count(), 0);
});

await check("A library note reads question, then answer, with the finding under the title", async () => {
  await page.goto("/research/library?paper=synthetic-factor-rates");
  const finding = page.getByTestId("library-finding");
  await finding.waitFor();
  assert.equal(await finding.textContent(), FINDING);
  assert.equal(await finding.evaluate((node) => getComputedStyle(node).fontWeight), "650");
  assert.deepEqual(await texts(page.locator("#arrival-analysis ~ section h4")), [
    "Q. 연구 질문", "A. 저자가 보고한 결과", "자료와 방법", "자료에 명시된 한계", "읽어볼 대목",
  ]);
  // Page links stay at the end of each section.
  assert.deepEqual(await texts(page.locator("#arrival-analysis ~ section").nth(1).locator("a")), ["PDF 14쪽"]);
  await shot("library-note-1440-dark");
  await page.goto("/research/library?paper=synthetic-partial");
  await page.locator("#arrival-analysis").waitFor();
  assert.equal(await page.getByTestId("library-finding").count(), 0);
  await page.goto("/research/library?paper=synthetic-held");
  await page.locator("h2").filter({ hasText: "Synthetic Held Note" }).waitFor();
  assert.equal(await page.getByTestId("library-finding").count(), 0);
});

await check("The library list shows the finding as one line", async () => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/research/library?section=new");
  const lines = page.getByTestId("library-finding-line");
  await lines.first().waitFor();
  assert.equal(await lines.count(), 1);
  const shape = await lines.first().evaluate((node) => {
    const style = getComputedStyle(node);
    return { height: node.getBoundingClientRect().height, line: parseFloat(style.lineHeight), cut: node.scrollWidth > node.clientWidth, ellipsis: style.textOverflow };
  });
  assert.ok(shape.height <= shape.line + 1, `one line: ${JSON.stringify(shape)}`);
  assert.equal(shape.ellipsis, "ellipsis");
  assert.equal(shape.cut, true);
  await page.setViewportSize({ width: 1440, height: 1000 });
});

const SCREENS = [
  ["forecasts-sp500", "/institutions/forecasts?variable=sp500_level", "forecast-chart"],
  ["forecasts-cpi", "/institutions/forecasts?variable=us_cpi", "forecast-head"],
  ["doc-pdf", `/institutions/docs/${DOC_PDF}`, "analysis-forecasts"],
  ["overview", "/institutions/overview", "overview-summary"],
  ["library-note", "/research/library?paper=synthetic-factor-rates", "library-finding"],
  ["library-list", "/research/library?section=new", "library-finding-line"],
];
await check("Text keeps the 12px floor and writes negatives with the true minus", async () => {
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: width === 1440 ? 1000 : 844 });
    for (const [, path, testId] of SCREENS) {
      await page.goto(path);
      await page.getByTestId(testId).first().waitFor();
      await noSmallText(page);
      await noAsciiMinus(page);
    }
  }
});
for (const theme of ["dark", "light"]) {
  await check(`No horizontal overflow at 1440, 390 and 320 in ${theme} mode`, async () => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto("/institutions/overview");
    await page.getByTestId("overview-summary").waitFor();
    await setTheme(theme);
    for (const width of [1440, 390, 320]) {
      await page.setViewportSize({ width, height: width === 1440 ? 1000 : 844 });
      for (const [name, path, testId] of SCREENS) {
        await page.goto(path);
        await page.getByTestId(testId).first().waitFor();
        await settled(theme);
        assert.equal(await themeOf(), theme);
        await noOverflow(page);
        if (name === "forecasts-sp500") {
          const chart = await page.getByTestId("forecast-chart").evaluate((node) => {
            const box = node.getBoundingClientRect();
            const svg = node.querySelector("svg").getBoundingClientRect();
            const now = node.querySelector('[data-testid="forecast-now"]').getBoundingClientRect();
            return { box: [box.left, box.right], svg: [svg.left, svg.right], now: [now.left, now.right] };
          });
          assert.ok(chart.svg[1] <= chart.box[1] + 0.5 && chart.now[0] >= chart.box[0] && chart.now[1] <= chart.box[1] + 0.5, JSON.stringify(chart));
          const ink = await inkColor();
          const colors = await page.getByTestId("check-chip").evaluateAll((nodes) => nodes.map((node) => getComputedStyle(node).color));
          assert.ok(colors.every((color) => color === ink));
        }
        await shot(`${name}-${width}-${theme}`);
      }
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
  });
}

await context.close();
await browser.close();

console.log(`\n${passed.length} passed, ${failed.length} failed`);
console.log(`screenshots: ${shots.length} in ${output}`);
if (errors.length) console.log(`page errors:\n  ${errors.join("\n  ")}`);
if (failed.length || errors.length) process.exit(1);
