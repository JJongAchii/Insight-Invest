// /insight 섹터·테마 탭의 가치사슬 절 (design spec 2026-12-11 value-chain §4, §7). Run against a local production server
// built and started with SITE_ACCESS_HASH = sha256("insight-local-ui-review"); every backend request is answered here,
// the report by the synthetic one in valueChain.fixtures.mjs (build_report's own output for made-up inputs).
import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { fixtureFor } from "./marketExperience.fixtures.mjs";
import { META, REPORT, reportFor } from "./valueChain.fixtures.mjs";
import { newsFor } from "./valueChainNews.fixtures.mjs";
import {
  CHAIN_PARAM, PERIOD_PARAM, WIDE_MIN, basisPlace, basisShareText, revenueShareText, statusLabel, stockHref, upCount,
  weightText,
} from "../src/lib/valueChain.mjs";
import { fmtKrw, fmtKrwChange, fmtKrwSize, krwUnitFor } from "../src/lib/money.mjs";
import { localBaseURL, newSmokeContext, noOverflow, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL("http://127.0.0.1:3163");
const output = await outputDir("/tmp/insight-value-chain-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const URL_PATH = "/insight?tab=settled&section=sectors";
const results = [];
const errors = [];
const shots = [];
let mode = "normal";
/** While set, report requests wait for it — to see the loading state. */
let gate = null;
/** GET /insight/value-chain requests answered: the chips pick from one report and never fetch again. */
let reportRequests = 0;
let metaRequests = 0;

async function answer(path, url) {
  if (path === "insight/value-chain") {
    reportRequests += 1;
    if (gate) await gate;
    if (mode === "error") return { __status: 503, detail: "Synthetic failure" };
    if (mode === "empty") return { as_of: null };
    return reportFor();
  }
  if (path === "insight/value-chain/news") return newsFor();
  if (path === "meta") {
    metaRequests += 1;
    return META;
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
// The market ticker and the phone navigation are fixed bars: hidden while a shot is taken (as smokeKit.capture does).
const FIXED_BARS = 'aside[aria-label="글로벌 시장 시세"], nav[aria-label="주요 탐색"] { display: none !important; }';
/**
 * The section alone, taken in a viewport as tall as the page. Not smokeKit.capture's full-page shot: Chrome's capture
 * beyond the viewport reports a zero width to the map's ResizeObserver for a frame, which flips the map to 'down' and
 * back and re-mounts the open panel, so its 판정 근거 would close before the picture is taken.
 */
async function shot(page, name) {
  const viewport = page.viewportSize();
  const height = await page.evaluate(async () => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    window.scrollTo(0, 0);
    await document.fonts.ready;
    return Math.ceil(document.documentElement.scrollHeight);
  });
  const open = () => page.getByTestId("value-chain-reason").count();
  const before = await open();
  await page.setViewportSize({ width: viewport.width, height: Math.max(height, viewport.height) });
  try {
    await page.getByTestId("value-chain").screenshot({ path: `${output}/${name}.png`, style: FIXED_BARS });
  } finally {
    await page.setViewportSize(viewport);
  }
  assert.equal(await open(), before, `${name}: the picture keeps the open 판정 근거`);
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

// ---------------------------------------------------------------- what the report says the screen shows

const CHAINS = REPORT.chains;
const PERIODS = REPORT.periods;
const chainOf = (key) => CHAINS.find((chain) => chain.key === key);
const periodOf = (key) => PERIODS.find((period) => period.key === key);
const stageOf = (chainKey, stageKey) => chainOf(chainKey).stages.find((stage) => stage.key === stageKey);
/** Every block a stock can sit in: the stations, then the chain's 단계 미정 block when it has one. */
const blocksOf = (chain) => [...chain.stages, ...(chain.unstaged ? [chain.unstaged] : [])];
const stockOf = (ticker) => CHAINS.flatMap((chain) => blocksOf(chain).flatMap((stage) => stage.stocks)).find((row) => row.ticker === ticker);
const KR_META = new Map(META.filter((row) => row.iso_code === "KR").map((row) => [row.ticker, row.meta_id]));
const FLOWS_KNOWN = REPORT.flows.start !== null;
const MINUS = "−";
const DASH = "—";
const grouped = (value, digits) => value.toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
/** fmtSignedRatio(value, digits) of components/info/format.ts: a change in percent, signed, zero without a sign. */
const signedRatio = (value, digits) => {
  if (value === null || value === undefined) return DASH;
  const text = grouped(Math.abs(value * 100), digits);
  if (Number(text.replace(/,/g, "")) === 0) return `${text}%`;
  return `${value > 0 ? "+" : MINUS}${text}%`;
};
/** fmtRatioPct(value, 0) for a share that is never negative. */
const ratioPct = (value) => (value === null ? DASH : `${grouped(value * 100, 0)}%`);
/** fmtMonthDay inside the report's year: '12월 8일'. */
const day = (iso) => {
  const [, month, date] = iso.split("-").map(Number);
  return `${month}월 ${date}일`;
};
const status = (row) => (row.status === "aggregated" ? "" : ` ${statusLabel(row.status, REPORT.method.statuses)}`);
const periodLine = (period) => {
  const { flows } = REPORT;
  const skipped = flows.missing_sessions.map(day);
  return `${period.label} 수익률 ${day(period.start)} → ${day(REPORT.as_of)}(${period.sessions}거래일) · 수급 `
    + `${day(flows.start)}~${day(flows.end)} ${flows.sessions}거래일${skipped.length ? ` · 수급 없는 날 ${skipped.join(", ")} 건너뜀` : ""}`;
};
/** A station as the map should read it for one period. */
function expectedStation(stage, periodKey) {
  const values = stage.periods[periodKey];
  const up = upCount(values.up_ratio, values.n);
  return {
    key: stage.key,
    name: stage.name,
    counts: `편입 ${stage.members} · 집계 ${stage.aggregated}`,
    // An empty station already says 편입 종목 없음; the 종목 적음 tag is only for stations with members.
    few: values.few && stage.members > 0 ? "종목 적음" : null,
    cap: `시총가중 ${signedRatio(values.cap_weighted, 1)}`,
    rows: {
      동일가중: signedRatio(values.equal_weighted, 1),
      "상승 비율": `${ratioPct(values.up_ratio)}${up === null ? "" : ` (${up}/${values.n})`}`,
      "체인 시총 비중": weightText(values.chain_weight),
      "외국인 5일": FLOWS_KNOWN ? fmtKrwChange(stage.flows.frgn) : DASH,
      "기관 5일": FLOWS_KNOWN ? fmtKrwChange(stage.flows.inst) : DASH,
      "합계 시총 대비": signedRatio(stage.flows.net_to_cap, 2),
      "시총 1위": values.top ? `${values.top.name} ${weightText(values.top.weight)}` : DASH,
    },
    button: stage.members > 0 ? `${stage.name} 종목 ${stage.members}개 보기` : null,
    empty: stage.members > 0 ? null : "편입 종목 없음",
  };
}
/** The open station's stocks as the wide table reads them: one unit per amount column over the stage's rows. */
function expectedTable(stage, periodKey) {
  const unit = {
    mktcap: krwUnitFor(stage.stocks.map((row) => row.mktcap)),
    frgn: krwUnitFor(stage.stocks.map((row) => row.flows.frgn)),
    inst: krwUnitFor(stage.stocks.map((row) => row.flows.inst)),
  };
  return stage.stocks.map((row) => [
    `${row.name} ${row.ticker}${status(row)}`,
    fmtKrwSize(row.mktcap, unit.mktcap),
    signedRatio(row.returns[periodKey], 1),
    fmtKrw(row.flows.frgn, unit.frgn),
    fmtKrw(row.flows.inst, unit.inst),
    revenueShareText(row.chain_share_pct, row.bounds),
    "공시 원문 판정 근거",
  ]);
}
/** The same rows as the phone list reads them: the name block, then label → value. */
function expectedList(stage, periodKey) {
  const label = `${periodOf(periodKey).label} 수익률`;
  return expectedTable(stage, periodKey).map(([name, mktcap, ret, frgn, inst, share, source]) => ({
    name, rows: { 시가총액: mktcap, [label]: ret, "외국인 5일": frgn, "기관 5일": inst, "체인 매출 비중": share, 근거: source },
  }));
}
const expectedReason = (row) => ({
  reason: row.reason,
  rows: row.basis.map((item) => `${item.item} ${basisShareText(item.share_pct)} · ${basisPlace(item, CHAINS)}`),
  filing: `${row.period} · 접수번호 ${row.rcept_no}`,
});

// ---------------------------------------------------------------- locators and readers

const section = (page) => page.getByTestId("value-chain");
const chainGroup = (page) => section(page).getByRole("group", { name: "체인", exact: true });
const periodGroup = (page) => section(page).getByRole("group", { name: "기간", exact: true });
const chainChip = (page, name) => chainGroup(page).getByRole("button", { name, exact: true });
const periodChip = (page, label) => periodGroup(page).getByRole("button", { name: label, exact: true });
const map = (page) => section(page).locator("section[data-layout]");
const station = (page, key) => map(page).locator(`li[data-stage="${key}"]`);
const stationButton = (page, key) => station(page, key).getByRole("button", { name: /종목 \d+개 (보기|접기)$/ });
const panel = (page, stage) => section(page).getByRole("region", { name: `${stage.name} 종목`, exact: true });
const stocks = (page) => section(page).getByTestId("value-chain-stocks");
const unstagedBox = (page) => section(page).getByTestId("value-chain-unstaged");
const reasonToggle = (page, row, open = false) =>
  section(page).getByRole("button", { name: `${row.name} 판정 근거 ${open ? "접기" : "보기"}`, exact: true });
const flat = (text) => text.replace(/\s+/g, " ").trim();
const query = (page) => new URL(page.url()).searchParams;
const headline = (page) => section(page).getByRole("heading", { level: 2 });
const divergence = (page) => section(page).getByTestId("value-chain-divergence");
/** The line under the headline: the period's dates and sessions, the flow window and its skipped days. */
const periodLineOf = (page) => section(page).locator("header").first().locator("xpath=..").locator(":scope > p").last();
/** What a sighted reader sees: innerText without the screen-reader-only phrases, whitespace collapsed. */
const seen = (locator) => locator.evaluate((node) => {
  const style = document.createElement("style");
  style.textContent = ".sr-only { display: none !important; }";
  document.head.append(style);
  const text = node.innerText;
  style.remove();
  return text.replace(/\s+/g, " ").trim();
});
const pressed = (group) => group.getByRole("button").evaluateAll((nodes) => nodes.map((node) => node.getAttribute("aria-pressed")));

/** Every station of the map: its name, counts, few tag, cap-weighted figure, label → value rows and button. */
const stationFacts = (page) => map(page).evaluate((root) => {
  const style = document.createElement("style");
  style.textContent = ".sr-only { display: none !important; }";
  document.head.append(style);
  const read = (node) => (node ? node.innerText.replace(/\s+/g, " ").trim() : null);
  const facts = [...root.querySelectorAll("ol > li[data-stage]")].map((li) => {
    const card = li.querySelector(":scope > div");
    return {
      key: li.dataset.stage,
      name: read(li.querySelector(":scope > h3")),
      counts: read(card.querySelector(":scope > p > span")),
      few: read(card.querySelector(":scope > p > .badge-warn")),
      cap: read(card.querySelector(":scope > div")),
      rows: Object.fromEntries([...card.querySelectorAll(":scope > dl > div")]
        .map((row) => [read(row.querySelector("dt")), read(row.querySelector("dd"))])),
      button: read(card.querySelector(":scope > button")),
      empty: read(card.querySelector(":scope > p:last-child:not(:first-child)")),
    };
  });
  style.remove();
  return facts;
});
/** The open table's rows: ticker and the seen text of each cell. */
const tableRows = (page) => stocks(page).evaluate((table) => {
  const style = document.createElement("style");
  style.textContent = ".sr-only { display: none !important; }";
  document.head.append(style);
  const rows = [...table.querySelectorAll("tbody > tr[data-ticker]")]
    .map((tr) => [...tr.querySelectorAll(":scope > td")].map((td) => td.innerText.replace(/\s+/g, " ").trim()));
  style.remove();
  return rows;
});
/** The open phone list's rows: the name block, then label → value. */
const listRows = (page) => stocks(page).evaluate((list) => {
  const style = document.createElement("style");
  style.textContent = ".sr-only { display: none !important; }";
  document.head.append(style);
  const read = (node) => node.innerText.replace(/\s+/g, " ").trim();
  const rows = [...list.querySelectorAll(":scope > li[data-ticker]")].map((li) => ({
    name: read(li.querySelector(":scope > span")),
    rows: Object.fromEntries([...li.querySelectorAll(":scope > dl > div")].map((row) => [read(row.querySelector("dt")), read(row.querySelector("dd"))])),
  }));
  style.remove();
  return rows;
});
const tickersIn = (page) => stocks(page).locator("[data-ticker]").evaluateAll((nodes) => nodes.map((node) => node.dataset.ticker));
/** The open 판정 근거 block: reason, revenue rows and the filing line. */
async function reasonFacts(page) {
  const block = section(page).getByTestId("value-chain-reason");
  return {
    reason: flat(await block.locator(":scope > p").first().innerText()),
    rows: (await block.locator("ul > li").allInnerTexts()).map(flat),
    filing: flat(await block.locator(":scope > p").last().innerText()),
  };
}

async function waitForReport(page) {
  await map(page).waitFor();
  await page.waitForFunction(() => document.querySelector('[data-testid="value-chain"]')?.getAttribute("aria-busy") === "false");
}
/** Waits until the map has measured its own width and settled on `layout`. */
const waitForLayout = (page, layout) => page.waitForFunction(
  (want) => document.querySelector('[data-testid="value-chain"] section[data-layout]')?.dataset.layout === want, layout);
/** Presses the chips that are not pressed yet and waits for that chain and period's headline. */
async function choose(page, chainKey, periodKey) {
  const chain = chainOf(chainKey);
  const period = periodOf(periodKey);
  for (const chip of [chainChip(page, chain.name), periodChip(page, period.label)]) {
    if ((await chip.getAttribute("aria-pressed")) !== "true") await chip.click();
  }
  await waitForHeadline(page, chain.periods[periodKey].sentence ?? `${chain.name} 체인`);
  assert.equal(await chainChip(page, chain.name).getAttribute("aria-pressed"), "true");
  assert.equal(await periodChip(page, period.label).getAttribute("aria-pressed"), "true");
}
const waitForHeadline = (page, text) =>
  page.waitForFunction((want) => document.querySelector('[data-testid="value-chain"] h2')?.textContent === want, text);
async function noPlaceholders(page) {
  const text = await seen(section(page));
  assert.doesNotMatch(text, /\b(undefined|NaN|null|Loading|No data|Infinity)\b/, "No placeholder or English state text");
  assert.doesNotMatch(text, /\d{4}-\d{2}-\d{2}|T00:00:00/, "Dates read as 'M월 D일'");
  assert.doesNotMatch(text, /(^|[^\p{L}\p{N}])-(?=\d)/u, "Negative numbers use the true minus (U+2212)");
}
/**
 * Layer 2: no text under 12px. The shared components/info pieces this section uses as they are (claim tag, data state
 * line, the method note's title) are layer 2's own work and are counted apart.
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
/**
 * Every box holds its text: no figure, name or revenue row runs out of its cell, station or panel (the 13px numbers in
 * a 168px station at 1280, the panel's two-column list at 320). Scroll containers are checked by `fits`.
 */
async function cellsHold(page) {
  assert.deepEqual(await spillOf(page), [], "No text runs out of its box");
}
/** The boxes whose content is wider than they are: 'tag@ticker-or-stage: text (content > box)'. */
const spillOf = (page) => section(page).evaluate((root) => {
  const out = [];
  for (const node of root.querySelectorAll("*")) {
    if (node.closest("svg") || node.closest(".sr-only") || node.getClientRects().length === 0) continue;
    const style = getComputedStyle(node);
    if (style.display === "inline" || style.display === "contents" || ["auto", "scroll"].includes(style.overflowX)) continue;
    if (node.scrollWidth > node.clientWidth + 1) {
      const where = node.closest("[data-ticker]")?.dataset.ticker ?? node.closest("[data-stage]")?.dataset.stage ?? "";
      out.push(`${node.tagName.toLowerCase()}${where ? `@${where}` : ""}: ${node.textContent.trim().slice(0, 30)} (${node.scrollWidth} > ${node.clientWidth})`);
    }
  }
  return out;
});
/** A table wider than its block would scroll inside the panel. */
async function fits(locator) {
  const [inner, outer] = await locator.evaluate((node) => [node.scrollWidth, node.parentElement.clientWidth]);
  assert.ok(inner <= outer + 1, `Table fits its block (${inner} ≤ ${outer})`);
}
/**
 * Up/down colours only on signed values, chosen by the printed sign: every coloured value prints its sign, every value
 * printed with a sign is coloured that way, and a printed zero or a dash stays in ink. Returns the uncoloured zeros.
 */
async function tones(page) {
  const { wrong, zeros } = await section(page).evaluate((root) => {
    const result = { wrong: [], zeros: [] };
    for (const node of root.querySelectorAll("*")) {
      if (node.closest(".sr-only") || node.getClientRects().length === 0) continue;
      const cls = node.getAttribute("class") ?? "";
      const up = /\bmetric-positive\b|\btext-gains\b/.test(cls);
      const down = /\bmetric-negative\b|\btext-losses\b/.test(cls);
      const own = [...node.childNodes].filter((child) => child.nodeType === Node.TEXT_NODE).map((child) => child.data).join("").trim();
      if ((up || down) && !own) result.wrong.push(`coloured without its own text: ${node.textContent.trim().slice(0, 30)}`);
      if (!own) continue;
      if (up && !own.startsWith("+")) result.wrong.push(`up colour on ${own}`);
      if (down && !own.startsWith("−")) result.wrong.push(`down colour on ${own}`);
      if (/^\+[\d,.]+(%|%p|억|조|만|원)$/.test(own) && !up) result.wrong.push(`${own} printed with a plus but not coloured up`);
      if (/^−[\d,.]+(%|%p|억|조|만|원)$/.test(own) && !down) result.wrong.push(`${own} printed with a minus but not coloured down`);
      if (/^0(\.0+)?(%|억|원)$/.test(own) || own === "—") {
        if (up || down) result.wrong.push(`colour on a printed zero or dash: ${own}`);
        else result.zeros.push(own);
      }
    }
    return result;
  });
  assert.deepEqual(wrong, [], "Colours follow the printed sign");
  return zeros;
}
const href = (locator) => locator.getAttribute("href");

try {
  const desktop = await contextFor({ width: 1280, height: 900 });
  const page = await desktop.newPage();
  await page.goto(URL_PATH);
  await waitForReport(page);
  await waitForLayout(page, "across");
  const semi = CHAINS[0];

  await check("The section closes the 섹터·테마 tab, under the sector map, and says what it groups", async () => {
    const order = await page.evaluate(() => {
      const groups = document.querySelector('[data-testid="market-groups"]');
      const chain = document.querySelector('[data-testid="value-chain"]');
      return {
        after: Boolean(groups.compareDocumentPosition(chain) & Node.DOCUMENT_POSITION_FOLLOWING),
        last: chain.parentElement.lastElementChild === chain,
        tab: chain.parentElement.getAttribute("aria-label"),
      };
    });
    assert.deepEqual(order, { after: true, last: true, tab: "섹터 · 테마" });
    assert.equal(await section(page).getAttribute("aria-label"), "가치사슬");
    assert.equal(flat(await section(page).locator(":scope > div").first().innerText()),
      "가치사슬 반도체·2차전지·조선·방산에서 체인 관련 매출이 절반 이상인 종목을 공급망 단계별로 묶었습니다.");
  });

  await check("Chips list the report's chains and periods; the defaults are the first chain and 1개월, with a clean URL", async () => {
    assert.deepEqual(await chainGroup(page).getByRole("button").allInnerTexts(), CHAINS.map((chain) => chain.name));
    assert.deepEqual(await chainGroup(page).getByRole("button").allInnerTexts(), ["반도체", "2차전지", "조선", "방산"]);
    assert.deepEqual(await pressed(chainGroup(page)), ["true", "false", "false", "false"]);
    assert.deepEqual(await periodGroup(page).getByRole("button").allInnerTexts(), ["1일", "1주", "1개월"]);
    assert.deepEqual(await pressed(periodGroup(page)), ["false", "false", "true"]);
    assert.equal(query(page).has(CHAIN_PARAM), false, "No chain key until a chip is pressed");
    assert.equal(query(page).has(PERIOD_PARAM), false, "No period key until a chip is pressed");
  });

  await check("The headline is the server's chain sentence, tagged as a fact, with the divergence sentence under it", async () => {
    const values = semi.periods["1m"];
    assert.ok(values.divergence, "The fixture's default view has a divergence");
    assert.equal(await headline(page).count(), 1);
    assert.equal(await headline(page).innerText(), values.sentence);
    assert.equal(await section(page).locator("header [data-claim]").getAttribute("data-claim"), "사실");
    assert.equal(await divergence(page).locator(":scope > span").last().innerText(), values.divergence.sentence);
    assert.equal(await divergence(page).locator("[data-claim]").getAttribute("data-claim"), "사실");
    const tops = await Promise.all([headline(page), divergence(page)].map((item) => item.evaluate((node) => node.getBoundingClientRect().top)));
    assert.ok(tops[0] < tops[1], "The divergence sits under the headline");
    assert.equal(await seen(periodLineOf(page)), periodLine(periodOf("1m")));
    assert.equal(await periodLineOf(page).evaluate((node) => node.previousElementSibling?.dataset.testid), "value-chain-divergence");
  });

  await check("Every chain and period shows the report's own sentences, and says so when a period has none", async () => {
    const before = reportRequests;
    for (const chain of CHAINS) {
      for (const period of PERIODS) {
        await choose(page, chain.key, period.key);
        const values = chain.periods[period.key];
        const label = `${chain.name} ${period.label}`;
        assert.equal(await headline(page).innerText(), values.sentence ?? `${chain.name} 체인`, label);
        assert.equal(await section(page).locator("header [data-claim]").count(), values.sentence ? 1 : 0, label);
        assert.equal(await section(page).getByText("이 기간에는 계산한 체인 수익률이 없습니다.", { exact: true }).count(),
          values.sentence ? 0 : 1, label);
        assert.equal(await divergence(page).count(), values.divergence ? 1 : 0, label);
        if (values.divergence) assert.equal(await divergence(page).locator(":scope > span").last().innerText(), values.divergence.sentence, label);
        assert.equal(await seen(periodLineOf(page)), periodLine(period), label);
      }
    }
    assert.equal(reportRequests, before, "Chips pick from the loaded report without fetching it again");
    // The fixture really covers what this walk claims to cover.
    const sentences = CHAINS.flatMap((chain) => Object.values(chain.periods));
    assert.ok(sentences.some((values) => values.sentence === null), "A period without a sentence");
    assert.ok(sentences.some((values) => values.divergence), "A divergence sentence");
    assert.ok(sentences.some((values) => values.cap_weighted < 0), "A falling chain");
    assert.equal(chainOf("defense").periods["1m"].sentence, null);
    await page.goto(URL_PATH);
    await waitForReport(page);
  });

  await check("Data state, the warning and the member without a price, coverage and method read from the report", async () => {
    assert.equal(flat(await section(page).getByRole("region", { name: "데이터 상태" }).first().innerText()),
      `확정 ${day(REPORT.as_of)} 장 마감 · KRX · 매일 21시 갱신`);
    const warnings = section(page).getByRole("region", { name: "확인할 점" });
    assert.deepEqual((await warnings.locator(":scope > ul > li").allInnerTexts()).map(flat), REPORT.coverage.warnings);
    assert.equal(REPORT.coverage.missing_members.length, 1);
    const [gone] = REPORT.coverage.missing_members;
    assert.equal(flat(await warnings.locator(":scope > div > p").innerText()), "기준일 시세 없는 편입 종목 1개");
    assert.deepEqual((await warnings.getByRole("list", { name: "기준일 시세 없는 편입 종목" }).getByRole("listitem").allInnerTexts()).map(flat),
      [`${gone.name} ${gone.ticker} 반도체 · 설계`]);
    const { coverage } = REPORT;
    const line = flat(await section(page).getByText("네 체인 편입", { exact: false }).innerText());
    assert.equal(line, `네 체인 편입 ${coverage.members}종목 · 집계 ${coverage.aggregated} · 거래 적음 ${coverage.thin} · 기준일 시세 없음 `
      + `${coverage.missing} · 분류표 ${coverage.classification_version} · 근거 ${coverage.basis_period}`);
    const details = section(page).locator("details");
    assert.equal(await details.getAttribute("open"), null, "Folded until asked");
    assert.equal(flat(await details.locator("summary").innerText()), "방법과 범위");
    await details.locator("summary").click();
    assert.deepEqual((await details.locator("li").allInnerTexts()).map(flat),
      [...REPORT.method.notes, "값이 없거나 계산할 수 없으면 0이 아니라 ‘—’로 둡니다."]);
    await details.locator("summary").click();
  });

  await check("At 1280 the station map lies across: the report's stages in order on one row, measured from the map's own width", async () => {
    assert.equal(await map(page).getAttribute("data-layout"), "across");
    assert.equal(await map(page).getAttribute("aria-label"), `${semi.name} 노선도`);
    const width = await map(page).locator("ol").evaluate((node) => node.parentElement.clientWidth);
    assert.ok(width >= WIDE_MIN, `The map's own width ${width} reaches ${WIDE_MIN}`);
    const keys = await map(page).locator("ol > li").evaluateAll((nodes) => nodes.map((node) => node.dataset.stage));
    assert.deepEqual(keys, semi.stages.map((stage) => stage.key));
    const tops = await map(page).locator("ol > li").evaluateAll((nodes) => nodes.map((node) => Math.round(node.getBoundingClientRect().top)));
    assert.equal(new Set(tops).size, 1, `One row: ${tops}`);
    const columns = await map(page).locator("ol").evaluate((node) => getComputedStyle(node).gridTemplateColumns.split(" ").length);
    assert.equal(columns, semi.stages.length);
  });

  await check("Each station reads its stage: counts, both returns, up ratio, chain weight, flows, top stock, 종목 적음, 편입 종목 없음", async () => {
    for (const chain of CHAINS) {
      for (const period of PERIODS) {
        await choose(page, chain.key, period.key);
        assert.deepEqual(await stationFacts(page), chain.stages.map((stage) => expectedStation(stage, period.key)), `${chain.name} ${period.label}`);
      }
    }
    // Spot values written out, so the expectation does not only repeat the formatters.
    await choose(page, "semiconductor", "1m");
    const [s1, , , s4, s5, s6] = await stationFacts(page);
    assert.deepEqual([s1.cap, s1.rows["상승 비율"], s1.rows["외국인 5일"], s1.rows["기관 5일"], s1.rows["합계 시총 대비"], s1.rows["시총 1위"]],
      ["시총가중 +4.0%", "67% (2/3)", "+110억", "−60.0억", "+0.35%", "합성설계1 59%"]);
    assert.deepEqual([s4.rows["외국인 5일"], s4.rows["기관 5일"], s4.few], ["−1.2조", "+4,000억", "종목 적음"]);
    assert.deepEqual([s5.cap, s5.rows["시총 1위"], s5.button, s5.empty], ["시총가중 —", "—", null, "편입 종목 없음"]);
    assert.deepEqual([s6.cap, s6.rows["기관 5일"]], ["시총가중 0.0%", "—"], "A tiny return prints 0.0%, a stage without rows —");
    const bars = await map(page).locator('li[data-stage="S4"] dl span[aria-hidden] > span').getAttribute("style");
    assert.match(bars, /width: 9[45](\.\d+)?%/, `The chain weight bar follows the weight (${bars})`);
  });

  await check("Signed values wear up/down colours from their printed sign; 0.0%, 0.00%, 0억 and — stay in ink", async () => {
    await choose(page, "shipbuilding", "1m");
    const zeros = await tones(page);
    assert.ok(zeros.includes("0.00%"), "H2's flows net to zero: '0.00%' in ink");
    await choose(page, "semiconductor", "1d");
    await stationButton(page, "S1").click();
    await stocks(page).waitFor();
    const opened = await tones(page);
    assert.ok(opened.includes("0.0%"), "Z10003's 1-day return prints 0.0% in ink");
    assert.ok(opened.includes("0억"), "Z10003's flows round to 0억 in ink");
    assert.ok(opened.includes("—"), "Z10002 has no institutional flows");
    const zero = stocks(page).locator('tr[data-ticker="Z10003"] td').nth(2).locator("span");
    assert.equal(await zero.innerText(), "0.0%");
    assert.match(await zero.getAttribute("class"), /text-ink-secondary/);
    const unsigned = await stocks(page).locator('tr[data-ticker="Z10001"] td').evaluateAll((cells) =>
      [1, 5].map((index) => cells[index].innerHTML));
    for (const html of unsigned) assert.doesNotMatch(html, /metric-|text-gains|text-losses/, "Cap and revenue share are levels");
    await stationButton(page, "S1").click();
  });

  await check("Stations open one at a time: aria-expanded, the panel under the map in the report's order, pressing again closes", async () => {
    await choose(page, "semiconductor", "1m");
    const s1 = stageOf("semiconductor", "S1");
    const s2 = stageOf("semiconductor", "S2");
    assert.equal(await stocks(page).count(), 0, "Nothing open at first");
    const first = stationButton(page, "S1");
    assert.equal(await first.innerText(), "설계 종목 4개 보기");
    assert.equal(await first.getAttribute("aria-expanded"), "false");
    assert.equal(await first.getAttribute("aria-controls"), null);
    await first.click();
    assert.equal(await first.getAttribute("aria-expanded"), "true");
    assert.equal(await first.innerText(), "설계 종목 4개 접기");
    assert.equal(await station(page, "S1").getAttribute("aria-current"), "true");
    const controls = await first.getAttribute("aria-controls");
    assert.equal(await page.evaluate((id) => document.getElementById(id)?.getAttribute("aria-label"), controls), "설계 종목");
    await panel(page, s1).waitFor();
    assert.deepEqual(await tickersIn(page), s1.stocks.map((row) => row.ticker));
    const [olBottom, panelTop] = await Promise.all([
      map(page).locator("ol").evaluate((node) => node.getBoundingClientRect().bottom),
      panel(page, s1).evaluate((node) => node.getBoundingClientRect().top),
    ]);
    assert.ok(panelTop > olBottom, "Across, the panel opens under the whole map");
    await stationButton(page, "S2").click();
    assert.equal(await first.getAttribute("aria-expanded"), "false", "Opening another station closes the first");
    assert.equal(await station(page, "S1").getAttribute("aria-current"), null);
    assert.equal(await stationButton(page, "S2").getAttribute("aria-expanded"), "true");
    assert.equal(await stocks(page).count(), 1, "One panel at a time");
    assert.deepEqual(await tickersIn(page), s2.stocks.map((row) => row.ticker));
    await stationButton(page, "S2").click();
    assert.equal(await stationButton(page, "S2").getAttribute("aria-expanded"), "false");
    assert.equal(await stocks(page).count(), 0, "Pressing the open station again closes it");
    await stationButton(page, "S1").click();
    await chainChip(page, "조선").click();
    await page.waitForFunction(() => new URL(location.href).searchParams.get("chain") === "shipbuilding");
    assert.equal(await stocks(page).count(), 0, "Another chain starts with every station closed");
    await chainChip(page, "반도체").click();
    await page.waitForFunction(() => new URL(location.href).searchParams.get("chain") === "semiconductor");
  });

  await check("The open station's table: columns, one unit per column, signed returns and flows, bounds, status tags", async () => {
    await choose(page, "semiconductor", "1m");
    const s1 = stageOf("semiconductor", "S1");
    await stationButton(page, "S1").click();
    await stocks(page).waitFor();
    assert.deepEqual((await stocks(page).locator("thead th").allInnerTexts()).map(flat),
      ["종목", "시가총액", "1개월 수익률", "외국인 5일", "기관 5일", "체인 매출 비중", "근거"]);
    assert.equal(flat(await panel(page, s1).locator("header h3").innerText()), "설계 종목 4개");
    assert.equal(flat(await panel(page, s1).locator("header p").innerText()),
      `1개월 수익률은 ${day(periodOf("1m").start)}부터 · 시가총액은 ${day(REPORT.as_of)} 기준 · 5일 수급은 `
      + `${day(REPORT.flows.start)}~${day(REPORT.flows.end)} · 체인 매출 비중은 ${REPORT.basis_period} 기준`);
    assert.deepEqual(await tableRows(page), expectedTable(s1, "1m"));
    assert.deepEqual((await tableRows(page)).map((cells) => cells.slice(1, 6)), [
      ["8,700억", "+6.2%", "+150억", "−60억", "89.6%"],
      ["3,950억", "−3.4%", "−40억", "—", "100%"],
      ["1,650억", "+11.8%", "0억", "0억", "50%"],
      ["—", "—", "—", "—", "82.5%"],
    ], "S1 written out");
    const gone = stocks(page).locator('tr[data-ticker="Z10004"] [data-status]');
    assert.equal(await gone.getAttribute("data-status"), "missing");
    assert.match(await gone.getAttribute("class"), /badge-warn/, "A missing price is marked as a data gap");
    await fits(stocks(page));
    await stationButton(page, "S2").click();
    const s2 = stageOf("semiconductor", "S2");
    assert.deepEqual(await tableRows(page), expectedTable(s2, "1m"));
    const thin = stocks(page).locator('tr[data-ticker="Z10013"] [data-status]');
    assert.deepEqual([await thin.getAttribute("data-status"), await thin.innerText()], ["thin", "거래 적음"]);
    assert.match(await thin.getAttribute("class"), /badge-good/, "거래 적음 is a quiet fact, not a warning");
    const share = stocks(page).locator('tr[data-ticker="Z10011"] td').nth(5);
    assert.equal(await seen(share), "60.5~75.3%");
    assert.equal(flat(await share.locator(".sr-only").textContent()), "(하한 60.5%, 상한 75.25%)");
    await stationButton(page, "S4").click();
    assert.deepEqual((await tableRows(page))[0].slice(1, 5), ["50.0조", "−4.1%", "−1.2조", "+4,000억"], "조 for the cap column, 억 under 1조");
    await fits(stocks(page));
    await stationButton(page, "S4").click();
  });

  await check("판정 근거 opens one stock's reason, revenue rows and filing under its row, one at a time, and closes", async () => {
    await choose(page, "semiconductor", "1m");
    await stationButton(page, "S1").click();
    await stocks(page).waitFor();
    const first = stockOf("Z10001");
    const toggle = reasonToggle(page, first);
    assert.equal(await toggle.innerText(), "판정 근거");
    assert.equal(await toggle.getAttribute("aria-expanded"), "false");
    assert.equal(await section(page).getByTestId("value-chain-reason").count(), 0);
    await toggle.click();
    const open = reasonToggle(page, first, true);
    assert.equal(await open.getAttribute("aria-expanded"), "true");
    const block = section(page).getByTestId("value-chain-reason");
    assert.equal(await open.getAttribute("aria-controls"), await block.getAttribute("id"));
    assert.deepEqual(await reasonFacts(page), expectedReason(first));
    assert.deepEqual((await reasonFacts(page)).rows,
      ["합성 설계 용역 71.43% · 반도체 · 설계", "합성 시험 소재 18.2% · 반도체 · 소재·부품", "기타 합성 매출 10.37% · 체인 비중에서 제외"]);
    assert.equal((await reasonFacts(page)).filing, "2026년 1~3분기 누계 · 접수번호 20261114000001");
    const next = await stocks(page).locator('tr[data-ticker="Z10001"]').evaluate((row) => row.nextElementSibling?.dataset.reasonFor);
    assert.equal(next, "Z10001", "The reason row sits right under its stock");
    assert.equal(await stocks(page).locator("tr[data-reason-for] td").getAttribute("colspan"), "7");
    await reasonToggle(page, stockOf("Z10002")).click();
    assert.equal(await reasonToggle(page, first).getAttribute("aria-expanded"), "false", "Another stock's reason closes the first");
    assert.equal(await section(page).getByTestId("value-chain-reason").count(), 1);
    assert.deepEqual(await reasonFacts(page), expectedReason(stockOf("Z10002")));
    await reasonToggle(page, stockOf("Z10002"), true).click();
    assert.equal(await section(page).getByTestId("value-chain-reason").count(), 0, "Pressing it again closes it");
    await stationButton(page, "S3").click();
    await reasonToggle(page, stockOf("Z10022")).click();
    assert.deepEqual((await reasonFacts(page)).rows,
      ["합성 식각 장비 64% · 반도체 · 전공정 장비·설비", "합성 2차전지 장비 20% · 2차전지 · 장비", "기타 16% · 체인 비중에서 제외"],
      "A row in another chain names that chain");
    await stationButton(page, "S3").click();
    assert.equal(await section(page).getByTestId("value-chain-reason").count(), 0, "Closing the station closes its reason");
  });

  await check("단계 미정 sits under the stations, apart from them, opens its stocks like a station and names the stage candidates", async () => {
    await choose(page, "shipbuilding", "1m");
    const ship = chainOf("shipbuilding");
    const block = ship.unstaged;
    assert.ok(block, "The synthetic report has a 단계 미정 member in 조선");
    const values = block.periods["1m"];
    const box = unstagedBox(page);
    await box.waitFor();
    assert.equal(await map(page).locator("ol > li[data-stage]").count(), ship.stages.length, "It is not a station");
    const [olBottom, boxTop] = await Promise.all([
      map(page).locator("ol").evaluate((node) => node.getBoundingClientRect().bottom),
      box.evaluate((node) => node.getBoundingClientRect().top),
    ]);
    assert.ok(boxTop > olBottom, "Under the whole map");
    assert.equal(flat(await box.getByRole("heading", { level: 3 }).innerText()), `단계 미정 ${block.members}개`);
    assert.equal(await seen(box.locator(":scope > div > p")),
      `시총가중 ${signedRatio(values.cap_weighted, 1)} 체인 시총 비중 ${weightText(values.chain_weight)}`);
    assert.equal(await seen(box.locator(":scope > p")), "체인에 드는 것은 공시로 확인했지만 단계별 매출 금액이 없어 가장 큰 몫의 단계를 "
      + "정하지 않은 종목입니다. 체인 수익률에는 넣고, 위 단계 값에서는 뺐습니다.");
    const button = box.getByRole("button");
    assert.equal(await button.innerText(), `단계 미정 종목 ${block.members}개 보기`);
    assert.equal(await button.getAttribute("aria-expanded"), "false");
    await button.click();
    assert.equal(await button.getAttribute("aria-expanded"), "true");
    assert.equal(await button.innerText(), `단계 미정 종목 ${block.members}개 접기`);
    await panel(page, block).waitFor();
    const controls = await button.getAttribute("aria-controls");
    assert.equal(await page.evaluate((id) => document.getElementById(id)?.getAttribute("aria-label"), controls), "단계 미정 종목");
    assert.equal(await stocks(page).locator("caption").textContent(), "단계 미정 종목, 집계 종목은 시가총액 순");
    assert.deepEqual(await tickersIn(page), block.stocks.map((row) => row.ticker));
    assert.deepEqual(await tableRows(page), expectedTable(block, "1m"));
    const row = stockOf("Z30031");
    await reasonToggle(page, row).click();
    assert.deepEqual(await reasonFacts(page), expectedReason(row));
    assert.deepEqual((await reasonFacts(page)).rows,
      ["합성 블록·선체 혼합 64% · 조선 · 단계 미정", "합성 선박 수리 6% · 조선 · 사후 서비스", "기타 30% · 체인 비중에서 제외"]);
    assert.equal(flat(await section(page).getByTestId("value-chain-stage-candidates").innerText()),
      "단계: 기자재 또는 조선소 — 공시에 단계별 매출 금액이 없어 정하지 않았습니다.");
    await noPlaceholders(page);
    await tones(page);
    await noOverflow(page);
    await shot(page, "value-chain-1280-unstaged");
    await stationButton(page, "H3").click();
    assert.equal(await button.getAttribute("aria-expanded"), "false", "Opening a station closes 단계 미정");
    assert.deepEqual(await tickersIn(page), stageOf("shipbuilding", "H3").stocks.map((item) => item.ticker));
    await stationButton(page, "H3").click();
    assert.equal(await stocks(page).count(), 0);
    for (const stage of ship.stages) {
      assert.ok(!stage.stocks.some((item) => item.ticker === "Z30031"), `${stage.key} does not list the 단계 미정 member`);
    }
    await choose(page, "semiconductor", "1m");
    assert.equal(await unstagedBox(page).count(), 0, "A chain without one shows no block");
  });

  await check("Names open the stock screen when the KR meta list knows the ticker, stock search otherwise; 공시 원문 opens DART in a new tab", async () => {
    await choose(page, "semiconductor", "1m");
    await stationButton(page, "S1").click();
    await stocks(page).waitFor();
    await page.waitForFunction(() =>
      document.querySelector('[data-testid="value-chain"] tr[data-ticker="Z10001"] td a')?.getAttribute("href") === "/stock/91001");
    assert.ok(metaRequests >= 1, "The panel reads the meta list");
    for (const row of stageOf("semiconductor", "S1").stocks) {
      const cells = stocks(page).locator(`tr[data-ticker="${row.ticker}"]`);
      assert.equal(await href(cells.getByRole("link", { name: row.name, exact: true })), stockHref(row.ticker, KR_META.get(row.ticker)), row.ticker);
      const source = cells.getByRole("link", { name: `${row.name} 근거 공시 원문(새 창)`, exact: true });
      assert.equal(await href(source), row.source_url);
      assert.equal(await source.getAttribute("target"), "_blank");
      assert.match(await source.getAttribute("rel"), /\bnoopener\b/);
      assert.match(await source.getAttribute("rel"), /\bnoreferrer\b/);
      assert.equal(flat(await source.innerText()), "공시 원문");
    }
    const links = await stocks(page).locator("tbody tr[data-ticker] td:first-child a").evaluateAll((nodes) => nodes.map((node) => node.getAttribute("href")));
    assert.deepEqual(links, ["/stock/91001", "/stocksearch?q=Z10002", "/stocksearch?q=Z10003", "/stocksearch?q=Z10004"],
      "A non-KR meta row does not link a KR stock");
    assert.equal(stockOf("Z10001").source_url, "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261114000001");
    await stationButton(page, "S1").click();
  });

  await check("No placeholder text, dates as 'M월 D일', the true minus, nothing under 12px, with a station and a reason open", async () => {
    await choose(page, "semiconductor", "1m");
    await stationButton(page, "S2").click();
    await reasonToggle(page, stockOf("Z10011")).click();
    await noPlaceholders(page);
    const { small, shared } = await smallText(page);
    assert.deepEqual(small, [], "No text under 12px outside the shared tag and chips");
    console.log(`  shared components still under 12px (layer 2): ${shared.length}`);
  });

  await check("1280 dark: nothing overflows the page, the map, the table or any cell", async () => {
    await noOverflow(page);
    await cellsHold(page);
    await fits(stocks(page));
    await shot(page, "value-chain-1280-dark");
  });

  await check("1280 light keeps the same reading, colours and layout", async () => {
    await setTheme(page, "light");
    assert.equal(await map(page).getAttribute("data-layout"), "across");
    await tones(page);
    await noOverflow(page);
    await cellsHold(page);
    await shot(page, "value-chain-1280-light");
    await setTheme(page, "dark");
  });

  await check("Chips round-trip through the URL: chain, period, reload, back and forward, other keys kept", async () => {
    await page.goto(URL_PATH);
    await waitForReport(page);
    const ship = chainOf("shipbuilding");
    const loaded = reportRequests;
    await chainChip(page, "조선").click();
    await page.waitForFunction(() => new URL(location.href).searchParams.get("chain") === "shipbuilding");
    assert.equal(await headline(page).innerText(), ship.periods["1m"].sentence);
    await periodChip(page, "1주").click();
    await page.waitForFunction(() => new URL(location.href).searchParams.get("chain_period") === "1w");
    assert.equal(await headline(page).innerText(), ship.periods["1w"].sentence);
    assert.equal(reportRequests, loaded, "Chips never refetch");
    assert.equal(query(page).has("period"), false, "The sector map's own period key is left alone");
    await page.reload();
    await waitForReport(page);
    assert.deepEqual(await pressed(chainGroup(page)), ["false", "false", "true", "false"]);
    assert.deepEqual(await pressed(periodGroup(page)), ["false", "true", "false"]);
    assert.equal(await headline(page).innerText(), ship.periods["1w"].sentence);
    assert.equal(await map(page).getAttribute("aria-label"), "조선 노선도");
    await page.goBack();
    await page.waitForFunction(() => !new URL(location.href).searchParams.has("chain_period"));
    await waitForHeadline(page, ship.periods["1m"].sentence);
    assert.deepEqual(await pressed(periodGroup(page)), ["false", "false", "true"]);
    await page.goBack();
    await page.waitForFunction(() => !new URL(location.href).searchParams.has("chain"));
    await waitForHeadline(page, semi.periods["1m"].sentence);
    assert.deepEqual(await pressed(chainGroup(page)), ["true", "false", "false", "false"]);
    await page.goForward();
    await page.waitForFunction(() => new URL(location.href).searchParams.get("chain") === "shipbuilding");
    await waitForHeadline(page, ship.periods["1m"].sentence);
    assert.equal(query(page).get("tab"), "settled", "Other keys stay");
    assert.equal(query(page).get("section"), "sectors", "Other keys stay");
  });

  await check("Unknown chain or period values fall back to the first chain and 1개월; the sector map's period does not move it", async () => {
    await page.goto(`${URL_PATH}&chain=aerospace&chain_period=3m`);
    await waitForReport(page);
    assert.deepEqual(await pressed(chainGroup(page)), ["true", "false", "false", "false"]);
    assert.deepEqual(await pressed(periodGroup(page)), ["false", "false", "true"]);
    assert.equal(await headline(page).innerText(), semi.periods["1m"].sentence);
    await page.goto(`${URL_PATH}&period=1w&chain=battery`);
    await waitForReport(page);
    assert.deepEqual(await pressed(periodGroup(page)), ["false", "false", "true"], "`period` belongs to the sector map");
    assert.equal(await headline(page).innerText(), chainOf("battery").periods["1m"].sentence);
  });

  await check("An unbuilt report explains itself", async () => {
    mode = "empty";
    await page.goto(URL_PATH);
    await section(page).getByText("가치사슬이 아직 만들어지지 않았습니다", { exact: true }).waitFor();
    await section(page).getByText("정기 회차(21시) 뒤 다시 확인해 주세요. 첫 계산이 끝나기 전에는 숫자를 채우지 않습니다.", { exact: true }).waitFor();
    assert.equal(await section(page).getByRole("status").count(), 1);
    assert.equal(await chainGroup(page).count(), 0, "No chips before the first build");
    assert.equal(await map(page).count(), 0);
    await noOverflow(page);
    mode = "normal";
  });

  await check("A failed request offers a retry that recovers", async () => {
    mode = "error";
    await page.goto(URL_PATH);
    await section(page).getByRole("alert").getByText("가치사슬을 불러오지 못했습니다", { exact: true }).waitFor();
    assert.equal(await map(page).count(), 0);
    await noOverflow(page);
    mode = "normal";
    await section(page).getByRole("button", { name: "다시 시도" }).click();
    await waitForReport(page);
    assert.equal(await headline(page).innerText(), semi.periods["1m"].sentence);
  });

  await check("Loading shows a status first", async () => {
    let release;
    gate = new Promise((resolve) => { release = resolve; });
    await page.goto(URL_PATH);
    await section(page).getByRole("status").getByText("가치사슬을 불러오는 중…", { exact: true }).waitFor();
    assert.equal(await section(page).getAttribute("aria-busy"), "true");
    gate = null;
    release();
    await waitForReport(page);
  });
  await desktop.close();

  const mobile = await contextFor({ width: 390, height: 844 });
  const phone = await mobile.newPage();

  await check("390: the map stacks, a station opens its list in place, 판정 근거 opens under its row, nothing overflows", async () => {
    await phone.goto(URL_PATH);
    await waitForReport(phone);
    await waitForLayout(phone, "down");
    const tops = await map(phone).locator("ol > li").evaluateAll((nodes) => nodes.map((node) => node.getBoundingClientRect().top));
    assert.ok(tops.every((top, index) => index === 0 || top > tops[index - 1]), `Stations stack top to bottom: ${tops}`);
    assert.deepEqual(await stationFacts(phone), semi.stages.map((stage) => expectedStation(stage, "1m")));
    const s2 = stageOf("semiconductor", "S2");
    await stationButton(phone, "S2").click();
    assert.equal(await stationButton(phone, "S2").getAttribute("aria-expanded"), "true");
    assert.equal(await station(phone, "S2").getByRole("region", { name: "소재·부품 종목", exact: true }).count(), 1,
      "Down, the panel opens inside its own station");
    assert.equal(await stocks(phone).evaluate((node) => node.tagName), "UL", "Phones read a list, not the seven-column table");
    assert.deepEqual(await tickersIn(phone), s2.stocks.map((row) => row.ticker));
    assert.deepEqual(await listRows(phone), expectedList(s2, "1m"));
    await reasonToggle(phone, stockOf("Z10011")).click();
    assert.deepEqual(await reasonFacts(phone), expectedReason(stockOf("Z10011")));
    assert.equal(await stocks(phone).locator('li[data-ticker="Z10011"] [data-reason-for="Z10011"]').count(), 1, "Under its own row");
    await noPlaceholders(phone);
    const { small } = await smallText(phone);
    assert.deepEqual(small, [], "No text under 12px on the phone either");
    await tones(phone);
    await noOverflow(phone);
    await cellsHold(phone);
    await shot(phone, "value-chain-390-dark");
    await setTheme(phone, "light");
    await tones(phone);
    await noOverflow(phone);
    await cellsHold(phone);
    await shot(phone, "value-chain-390-light");
  });

  await check("390: 단계 미정 opens its list in place, right under its block", async () => {
    await chainChip(phone, "조선").click();
    await phone.waitForFunction(() => new URL(location.href).searchParams.get("chain") === "shipbuilding");
    const block = chainOf("shipbuilding").unstaged;
    const box = unstagedBox(phone);
    await box.getByRole("button").click();
    await panel(phone, block).waitFor();
    assert.equal(await box.evaluate((node) => node.nextElementSibling?.getAttribute("aria-label")), "단계 미정 종목",
      "Down, the list opens right under the block");
    assert.deepEqual(await listRows(phone), expectedList(block, "1m"));
    await noPlaceholders(phone);
    await noOverflow(phone);
    await shot(phone, "value-chain-390-unstaged");
    await box.getByRole("button").click();
    assert.equal(await stocks(phone).count(), 0);
    await chainChip(phone, "반도체").click();
    await phone.waitForFunction(() => new URL(location.href).searchParams.get("chain") === "semiconductor");
  });

  await check("320: the longest names, revenue rows and places stay inside their boxes, in both themes", async () => {
    await phone.setViewportSize({ width: 320, height: 700 });
    await waitForLayout(phone, "down");
    const spills = [];
    // A long name and a long revenue row (semiconductor S3), then the longest stage name as a revenue row's place (B1).
    await stationButton(phone, "S3").click();
    assert.equal(await stationButton(phone, "S2").getAttribute("aria-expanded"), "false");
    await reasonToggle(phone, stockOf("Z10023")).click();
    assert.deepEqual(await reasonFacts(phone), expectedReason(stockOf("Z10023")));
    await noPlaceholders(phone);
    await tones(phone);
    await noOverflow(phone);
    spills.push(...await spillOf(phone));
    await shot(phone, "value-chain-320-light-s3");
    await chainChip(phone, "2차전지").click();
    await phone.waitForFunction(() => new URL(location.href).searchParams.get("chain") === "battery");
    assert.deepEqual(await stationFacts(phone), chainOf("battery").stages.map((stage) => expectedStation(stage, "1m")));
    await stationButton(phone, "B1").click();
    await reasonToggle(phone, stockOf("Z20001")).click();
    assert.deepEqual((await reasonFacts(phone)).rows,
      ["합성 전구체 66.67% · 2차전지 · 원료·전구체·재활용", "합성 리튬 가공 20% · 2차전지 · 원료·전구체·재활용", "기타 13.33% · 체인 비중에서 제외"]);
    await noPlaceholders(phone);
    await tones(phone);
    await noOverflow(phone);
    spills.push(...await spillOf(phone));
    await shot(phone, "value-chain-320-light");
    await setTheme(phone, "dark");
    await tones(phone);
    await noOverflow(phone);
    spills.push(...await spillOf(phone));
    await shot(phone, "value-chain-320-dark");
    assert.deepEqual([...new Set(spills)], [], "No text runs out of its box at 320");
  });
  await mobile.close();

  await check("No console errors or uncaught page errors", async () => {
    assert.deepEqual(errors, [], "No uncaught browser errors");
  });
  await writeFile(`${output}/results.json`, JSON.stringify({
    syntheticFixtures: true, passed: results, screenshots: shots, browserErrors: errors,
  }, null, 2));
  console.log(`${results.length} checks passed. Screenshots: ${output}`);
} finally {
  console.log(`Browser errors: ${errors.length ? JSON.stringify(errors) : "none"}`);
  console.log(`Screenshots taken: ${shots.length ? shots.join(", ") : "none"}`);
  await browser.close();
}
