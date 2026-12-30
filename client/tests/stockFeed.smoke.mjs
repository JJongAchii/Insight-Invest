// /stock/[metaId] 뉴스·공시 묶음 (design spec 2026-12-11 index-stock-position §4). Run against a local production server
// built and started with SITE_ACCESS_HASH = sha256("insight-local-ui-review"); every backend request is answered here.
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { fixtureFor } from "./marketExperience.fixtures.mjs";
import { EMPTY_FEED, FEED, OWNERSHIP_ONLY, PARTIAL_EMPTY, PARTIAL_FEED, WAITING_FEED } from "./stockFeed.fixtures.mjs";
import { localBaseURL, newSmokeContext, noAsciiMinus, noOverflow, noSmallText, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL("http://127.0.0.1:3171");
const output = await outputDir("/tmp/insight-stock-feed-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const results = [];
const errors = [];
const shots = [];
const asked = [];
let feed = FEED;

const KR = 7001;
const PREFERRED = 7005;
const ETF = 7008;
const US = 9001;
const META = {
  [KR]: { ticker: "000010", name: "가나전자", iso_code: "KR", security_type: "STOCK" },
  [PREFERRED]: { ticker: "000015", name: "가나전자우", iso_code: "KR", security_type: "STOCK" },
  [ETF]: { ticker: "000080", name: "가나200 ETF", iso_code: "KR", security_type: "ETF" },
  [US]: { ticker: "TEST", name: "US 검증 종목", iso_code: "US", security_type: "STOCK" },
};
const metaFor = (id) => ({ meta_id: id, marketcap: 1e12, ...META[id] });

async function answer(path, url) {
  if (path.startsWith("insight/stock-feed/")) {
    asked.push(path.split("/").pop());
    return feed === null ? { __status: 503, detail: "Synthetic failure" } : { ticker: asked.at(-1), ...feed };
  }
  if (path.startsWith("insight/stock-position/")) return { as_of: null };
  const detail = path.match(/^stock\/(\d+)$/);
  if (detail) {
    return { meta: metaFor(Number(detail[1])), summary: { latest_price: 54300, latest_date: "2026-12-17", metrics: {}, flows_recent: null },
      in_watchlist: false, holding: null };
  }
  const price = path.match(/^price\/(\d+)$/);
  if (price) {
    return { meta: metaFor(Number(price[1])), prices: ["2026-12-15", "2026-12-16", "2026-12-17"].map((date, i) => ({
      trade_date: `${date}T00:00:00`, value: 50000 + i * 200, adj_close: 50000 + i * 200, gross_return: 0.004 })) };
  }
  if (path.startsWith("insight/flows/ticker/")) return { ticker: path.split("/").pop(), as_of: "2026-12-17", rows: [] };
  if (path === "insight/factor-exposure") return { exposures: [], note: "UI fixture" };
  if (path.endsWith("/fundamentals")) return { available: false, note: "UI fixture" };
  return fixtureFor(path, url.searchParams, "normal");
}

async function contextFor(viewport) {
  const context = await newSmokeContext(browser, { baseURL, viewport, errors, answer });
  context.setDefaultTimeout(15000);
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

const section = (page) => page.getByTestId("stock-feed");
const newsCard = (page) => page.getByTestId("stock-news-card");
const filingsCard = (page) => page.getByTestId("stock-filings-card");
const flat = (text) => text.replace(/\s+/g, " ").trim();
const rows = async (card, kind) => (await card.locator(`li[data-kind="${kind}"]`).allInnerTexts()).map(flat);

async function open(page, id) {
  await page.goto(`/stock/${id}`);
  await page.getByRole("heading", { level: 1 }).first().waitFor();
}
async function readable(page) {
  await noSmallText(page);
  await noAsciiMinus(page);
  await noOverflow(page);
  assert.doesNotMatch(flat(await section(page).innerText()), /\b(undefined|NaN|null|Infinity)\b|\d{4}-\d{2}-\d{2}/, "No placeholders or ISO dates");
}

try {
  const desktop = await contextFor({ width: 1280, height: 1000 });
  const page = await desktop.newPage();
  await open(page, KR);
  await newsCard(page).waitFor();

  await check("News: the original title first with its link, the desk's line under it, notes with their claim and sources", async () => {
    assert.equal(await newsCard(page).getByRole("heading", { level: 2 }).innerText(), "12월 1일부터 제목에 나온 뉴스 2건, 장중 노트 2건");
    assert.equal(flat(await newsCard(page).getByRole("region", { name: "데이터 상태" }).innerText()), "수집 중 12월 17일 10:05까지 확인 · 편집팀 뉴스·장중 노트");
    assert.deepEqual(await rows(newsCard(page), "news"), [
      "가나전자, 새 공정 가동…수주 확대 기대 합성일보: 가나전자, 12월 새 공정 가동 합성일보 · 12월 17일 10:02",
      "가나전자 배당 확대 합성경제 · 12월 15일 08:10"], "A headline equal to the title is not repeated");
    assert.equal(await newsCard(page).getByRole("link", { name: /새 공정 가동/ }).getAttribute("href"), "https://example.test/news/a");
    const notes = await rows(newsCard(page), "note");
    assert.match(notes[0], /^지수 하락 기여가 가장 커 약세의 중심에 있다\. −2\.80% .*사실 장중 노트 ‘반도체가 지수를 끌어내린다’ · 12월 17일 09:31 · KRX$/);
    assert.match(notes[1], /\+1\.40% .*해석 장중 노트 ‘대형주가 강하다’ · 12월 16일 14:00 · 합성경제$/);
    await readable(page);
  });

  await check("Filings: the sentence, a year's counts, links to DART, corrections; ownership filings only when asked", async () => {
    const card = filingsCard(page);
    assert.equal(await card.getByRole("heading", { level: 2 }).innerText(), FEED.filings.sentence);
    assert.deepEqual(await card.getByRole("list", { name: "기준" }).getByRole("listitem").allInnerTexts(),
      ["지분공시 1,204건", "거래소공시 14건", "주요사항보고 9건", "정기공시 4건"]);
    let list = await rows(card, "filing");
    assert.equal(list.length, 8, "The first eight");
    assert.equal(list[0], "단일판매·공급계약체결 합성 장비 공급(2차) 12월 16일 · 거래소공시 기재정정");
    assert.equal(list[1], "현금·현물배당결정 12월 15일 · 거래소공시 이후 정정됨");
    assert.equal(await card.locator('li[data-kind="filing"] a').first().getAttribute("href"), "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261216000002");
    await card.getByRole("button", { name: "나머지 3건 보기" }).click();
    assert.equal((await rows(card, "filing")).length, 11);
    await card.getByRole("button", { name: "전체", exact: true }).click();
    list = await rows(card, "filing");
    assert.equal(list[0], "임원·주요주주특정증권등소유상황보고서 12월 17일 · 지분공시 · 제출 홍합성");
    await card.getByRole("button", { name: "지분공시 제외" }).click();
    await readable(page);
    await shot(page, "stock-feed-1280-dark");
  });

  await check("Light theme and a wide screen keep the same reading", async () => {
    await setTheme(page, "light");
    await readable(page);
    await shot(page, "stock-feed-1280-light");
    await setTheme(page, "dark");
    await page.setViewportSize({ width: 1680, height: 1000 });
    const [news, filings] = [await newsCard(page).boundingBox(), await filingsCard(page).boundingBox()];
    assert.ok(Math.abs(news.y - filings.y) < 1 && news.x < filings.x, "Side by side");
    await shot(page, "stock-feed-1680-dark");
    await page.setViewportSize({ width: 1280, height: 1000 });
  });

  await check("A company nobody wrote about says since when, not that nothing happened", async () => {
    feed = EMPTY_FEED;
    await open(page, KR);
    await newsCard(page).waitFor();
    assert.equal(await newsCard(page).getByRole("heading", { level: 2 }).innerText(), "12월 1일부터 이 종목이 제목에 나온 뉴스가 없습니다");
    assert.equal(await filingsCard(page).getByRole("heading", { level: 2 }).innerText(), "최근 1년 접수된 공시가 없습니다");
    await readable(page);
  });

  await check("Until a year is collected the card says since when, and never calls it a year", async () => {
    for (const [answer, title] of [[PARTIAL_FEED, PARTIAL_FEED.filings.sentence], [PARTIAL_EMPTY, "12월 10일부터 접수된 공시가 없습니다"]]) {
      feed = answer;
      await open(page, KR);
      await filingsCard(page).waitFor();
      assert.equal(await filingsCard(page).getByRole("heading", { level: 2 }).innerText(), title);
      const text = flat(await filingsCard(page).innerText());
      assert.match(text, /공시 · 12월 10일부터/);
      assert.doesNotMatch(text, /1년/);
      await readable(page);
    }
  });

  await check("Before the first collection each card says it is waiting; only ownership filings are listed as they are", async () => {
    feed = WAITING_FEED;
    await open(page, KR);
    await page.getByText("뉴스를 아직 모으지 않았습니다").waitFor();
    await page.getByText("공시 목록을 아직 받지 않았습니다").waitFor();
    feed = OWNERSHIP_ONLY;
    await open(page, KR);
    await newsCard(page).waitFor();
    assert.match(flat(await newsCard(page).getByRole("region", { name: "데이터 상태" }).innerText()), /^확인 지연 12월 17일 02:00까지 확인/);
    assert.equal((await rows(filingsCard(page), "filing")).length, 2);
    assert.equal(await filingsCard(page).getByRole("group", { name: "공시 종류" }).count(), 0);
  });

  await check("One part failing leaves the other; a failed request offers a retry that works", async () => {
    feed = { ...FEED, news: { ...FEED.news, state: "unavailable", items: [] } };
    await open(page, KR);
    await page.getByText("뉴스 보관본을 읽지 못했습니다").waitFor();
    assert.equal(await filingsCard(page).getByRole("heading", { level: 2 }).innerText(), FEED.filings.sentence);
    feed = null;
    await open(page, KR);
    await section(page).getByText("뉴스와 공시를 불러오지 못했습니다").waitFor();
    feed = FEED;
    await section(page).getByRole("button", { name: "다시 시도" }).click();
    await newsCard(page).waitFor();
  });

  await check("A preferred share says it shows the common share's; ETFs and US stocks never ask", async () => {
    await open(page, PREFERRED);
    await page.getByText("우선주여서 같은 회사 보통주의 뉴스와 공시를 보여 줍니다.").waitFor();
    const before = asked.length;
    for (const id of [ETF, US]) {
      await open(page, id);
      await page.waitForLoadState("networkidle");
      assert.equal(await section(page).count(), 0);
    }
    assert.equal(asked.length, before);
  });

  const phone = await contextFor({ width: 390, height: 844 });
  await check("Phone: one column, nothing runs off the screen", async () => {
    const small = await phone.newPage();
    await open(small, KR);
    await newsCard(small).waitFor();
    await readable(small);
    await shot(small, "stock-feed-390-dark");
  });

  assert.deepEqual(errors, [], "No page or console errors");
  console.log(JSON.stringify({ passed: results.length, shots }, null, 1));
} finally {
  await browser.close();
}
