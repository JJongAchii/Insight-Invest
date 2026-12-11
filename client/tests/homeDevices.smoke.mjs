// /home in the eight devices (home spec 2026-12-10 §3–§9): the indicator strip, the claim tags, the rule sentences
// above the market map, the three small fixes and the one as-of format. Run against a local production server built
// and started with SITE_ACCESS_HASH = sha256("insight-local-ui-review"); every backend request is answered here.
import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { fixtureFor } from "./marketExperience.fixtures.mjs";
import {
  EXPECTED, SENTENCES, deskFor, indexRows, intradayFor, macro, overview, spotlight, strategies, strategyNav,
} from "./homeDevices.fixtures.mjs";
import { capture, localBaseURL, newSmokeContext, noAsciiMinus, noOverflow, noSmallText, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL("http://127.0.0.1:3144");
const output = await outputDir("/tmp/insight-home-devices-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const results = [];
const errors = [];
const requests = [];
const shots = [];
const FAIL = { __status: 503, detail: "Synthetic failure" };
/**
 * strip: settled (after the close) | intraday (mid-session snapshot) | error (index, snapshot and ECOS fail) |
 * history-error (only the settled closes fail). map: up | down | theme | previous. desk: note | lead.
 */
const state = { strip: "settled", map: "up", desk: "note", spotlight: "ready" };

async function answer(path, url) {
  requests.push(`${path}${url.search}`);
  if (path === "insight/index") return ["error", "history-error"].includes(state.strip) ? FAIL : { rows: indexRows(state.strip) };
  if (path === "intraday/market") {
    if (state.strip === "error") return FAIL;
    return intradayFor(state.strip === "history-error" ? "intraday" : state.strip);
  }
  if (path === "regime/kr") return state.strip === "error" ? FAIL : macro;
  if (path === "market-desk") return deskFor({ map: state.map, session: state.strip === "settled" ? "closed" : "open", desk: state.desk });
  if (path === "overview") return overview;
  if (path === "insight/spotlight") return state.spotlight === "error" ? FAIL : spotlight;
  if (path === "backtest/strategy") return strategies;
  if (path === "backtest/strategy/monthlynav") return strategyNav;
  if (path.startsWith("backtest/strategy/live/")) return { nav: [] };
  if (path === "holdings") return FAIL;
  if (path === "watchlist") return { items: [] };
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

const flat = (text) => text.replace(/\s+/g, " ").trim();
/** Drops the claim tag's leading words; innerText may keep the screen-reader prefix ("주장 유형"). */
const untagged = (text, kind) => {
  const plain = flat(text);
  const match = plain.match(new RegExp(`^(주장 유형 ?)?${kind} `));
  assert.ok(match, `"${plain}" starts with its ${kind} tag`);
  return plain.slice(match[0].length);
};
const strip = (page) => page.getByRole("region", { name: "주요 지수와 경제 지표" });
const tile = (page, name) => strip(page).getByRole("group", { name, exact: true });
const marketMap = (page) => page.getByRole("region", { name: "지금 시장" });
const rules = (page) => marketMap(page).getByRole("list", { name: "지도 요약" }).getByRole("listitem");
const folded = (page) => page.locator("main details").filter({ has: page.locator("summary", { hasText: "시간축별 흐름 · 수급 상위 · 신호 후보" }) });
const claimsIn = (locator) => locator.evaluateAll((nodes) => nodes.map((node) => node.getAttribute("data-claim")));

async function openFolded(page) {
  const details = folded(page);
  if ((await details.getAttribute("open")) === null) await details.locator("summary").click();
  await page.getByRole("region", { name: "시간축별 시장 흐름" }).waitFor();
}
/** The page clips sideways, so noOverflow alone misses a child pushed past the column: every block must end inside it. */
async function foldedFits(page) {
  const overshoot = await folded(page).evaluate((details) => {
    const right = details.getBoundingClientRect().right;
    return [...details.querySelectorAll(":scope > div > *")].map((child) => Math.round(child.getBoundingClientRect().right - right));
  });
  assert.ok(overshoot.length > 0 && overshoot.every((px) => px <= 1), `Folded blocks end inside the column (overshoot ${overshoot})`);
}
async function waitForStrip(page, mode) {
  await tile(page, "코스피").getByText(EXPECTED[mode].KOSPI.value, { exact: true }).waitFor();
  await tile(page, "원/달러").getByText(EXPECTED.fx.lines[0], { exact: true }).waitFor();
}
/** The tile reads label, value, change with what it is measured against, then the two baselines. */
async function tileText(page, name) {
  return flat(await tile(page, name).innerText());
}
async function assertStrip(page, mode) {
  for (const [market, label] of [["KOSPI", "코스피"], ["KOSDAQ", "코스닥"]]) {
    const want = EXPECTED[mode][market];
    assert.equal(await tileText(page, label), `${label} ${want.value} ${want.change} 전일 대비 ${want.lines.join(" ")}`);
    assert.equal(await tile(page, label).getByRole("link").getAttribute("href"),
      `/insight?tab=${mode === "intraday" ? "intraday" : "settled"}&market=${market}`);
    await tile(page, label).getByRole("img", { name: `${label} 최근 250거래일 종가 추이` }).waitFor();
  }
  assert.equal(await tileText(page, "원/달러"), `원/달러 ${EXPECTED.fx.value} ${EXPECTED.fx.change} 1주 전 대비 ${EXPECTED.fx.lines.join(" ")}`);
  assert.equal(await tileText(page, "기준금리"), `기준금리 ${EXPECTED.rate.value} ${EXPECTED.rate.lines.join(" ")}`);
  for (const name of ["원/달러", "기준금리"]) assert.equal(await tile(page, name).getByRole("link").getAttribute("href"), "/regime?country=kr");
  await tile(page, "원/달러").getByRole("img", { name: "원/달러 최근 52주 주간 추이" }).waitFor();
  await tile(page, "기준금리").getByRole("img", { name: "기준금리 최근 3년 주간 추이" }).waitFor();
  assert.equal(flat(await strip(page).getByRole("region", { name: "데이터 상태" }).innerText()), EXPECTED[mode].state);
  // The weekly label after as_of (9월 4일) is never an observation date, and no date is left in ISO form.
  assert.doesNotMatch(await strip(page).innerText(), /9월 4일|\d{4}-\d{2}-\d{2}/);
}
async function assertSentences(page, kind, time) {
  const items = rules(page);
  await items.first().waitFor();
  const want = SENTENCES[kind];
  assert.equal(await items.count(), want.length, `${kind}: ${want.length} sentences`);
  for (let i = 0; i < want.length; i += 1) {
    assert.equal(untagged(await items.nth(i).innerText(), "사실"), `${want[i]} KRX ${time}`, `${kind} sentence ${i + 1}`);
  }
  assert.deepEqual(await claimsIn(items.locator("[data-claim]")), want.map(() => "사실"));
}

try {
  const desktop = await contextFor({ width: 1440, height: 1000 });
  const page = await desktop.newPage();
  await page.goto("/home");
  await waitForStrip(page, "settled");

  await check("The strip opens the home under the masthead, outside the folded section, as one row of four", async () => {
    const boxes = await Promise.all(["코스피", "코스닥", "원/달러", "기준금리"].map((name) => tile(page, name).boundingBox()));
    assert.ok(boxes.every((box) => box && Math.abs(box.y - boxes[0].y) < 2), "Desktop: one row");
    const masthead = await page.getByRole("heading", { name: "시장 브리핑", exact: true }).boundingBox();
    const stripBox = await strip(page).boundingBox();
    const note = await page.getByRole("region", { name: "장중 노트 · 오전" }).boundingBox();
    assert.ok(masthead.y < stripBox.y && stripBox.y + stripBox.height <= note.y, "Masthead → strip → note");
    assert.equal(await folded(page).getAttribute("open"), null, "The folded section stays closed");
    assert.equal(await folded(page).locator("[aria-label='주요 지수와 경제 지표']").count(), 0, "The tiles left the folded section");
    assert.ok(requests.includes("insight/index?days=400"), "Index history: 400 days");
  });

  await check("Each tile carries its change, two baselines, a small line and its link", async () => {
    await assertStrip(page, "settled");
  });

  await check("Rule sentences: both indices up, the bigger move first, then the most crowded trading", async () => {
    await assertSentences(page, "up", "15:30");
    const first = rules(page).first();
    assert.equal(await first.getByRole("link", { name: "레인보우로보틱스 오늘 기사 1건 · 최근 기사 열기" }).getAttribute("href"),
      "/news?item=market");
    const list = await marketMap(page).getByRole("list", { name: "지도 요약" }).boundingBox();
    const movers = await marketMap(page).getByRole("heading", { name: "지수를 움직인 종목" }).boundingBox();
    assert.ok(list.y + list.height <= movers.y, "The sentences sit above the first block");
    // The index row left the map for the strip.
    assert.doesNotMatch(await marketMap(page).innerText(), /4,794\.49|692\.99/);
    await marketMap(page).getByText("장 마감 · KRX 15:30 기준").waitFor();
  });

  await check("The link under the sentences leads down to the press reports, clear of the sticky header", async () => {
    // The arrow is decoration (aria-hidden), not part of the link's name.
    await marketMap(page).getByRole("link", { name: "이 흐름을 다룬 시황 기사 2건", exact: true }).click();
    await page.waitForURL((url) => url.hash === "#market-reports");
    await page.waitForFunction(() => {
      const top = document.getElementById("market-reports")?.getBoundingClientRect().top ?? -1;
      return top >= 60 && top < window.innerHeight / 2;
    });
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
  });

  await check("Note claims read as 사실·해석·전망 with their origin beside the tag", async () => {
    const note = page.getByRole("region", { name: "장중 노트 · 오전" });
    const drivers = note.locator("ol li");
    assert.deepEqual(await claimsIn(drivers.locator("[data-claim]")), ["사실", "사실", "해석"]);
    assert.match(flat(await drivers.nth(0).innerText()), /올랐다 (주장 유형 ?)?사실 KRX$/);
    assert.match(flat(await drivers.nth(1).innerText()), /발동됐다 (주장 유형 ?)?사실 시황통신$/);
    assert.equal(await drivers.nth(1).getByRole("link", { name: "시황통신 원문 · 코스닥 매수 사이드카 발동" }).getAttribute("href"),
      "https://example.org/sidecar");
    assert.match(flat(await drivers.nth(2).innerText()), /보인다 (주장 유형 ?)?해석$/);
    const stock = note.locator("li").filter({ hasText: "레인보우로보틱스" });
    assert.deepEqual(await claimsIn(stock.locator("[data-claim]")), ["해석"]);
    const watch = note.locator("li").filter({ hasText: "사이드카 뒤 상승폭이 유지되는지" });
    assert.deepEqual(await claimsIn(watch.locator("[data-claim]")), ["전망"]);
    assert.equal(await note.locator("[data-label]").count(), 0, "No source-kind label is left as a tag");
    await note.getByText("11:09 작성 · KRX 11:05 기준").waitFor();
  });

  await check("The folded section is named after its contents; horizon cards state their as-of once", async () => {
    await openFolded(page);
    const cards = page.getByRole("region", { name: "시간축별 시장 흐름" }).locator("article");
    await cards.nth(2).waitFor();
    assert.equal(await cards.count(), 3);
    assert.deepEqual((await cards.locator("header span").evaluateAll((nodes) => nodes.map((node) => node.textContent)))
      .filter((text) => text.includes("기준")), [
      "당일 스냅샷 · 기준 9월 7일", "최근 20거래일 · 기준 9월 7일", "월간 경기 지표 · 기준 8월 월간",
    ]);
    // Summary 해석, every observation 사실.
    assert.deepEqual(await claimsIn(cards.nth(0).locator("[data-claim]")), ["해석", "사실"]);
    assert.deepEqual(await claimsIn(cards.nth(1).locator("[data-claim]")), ["해석", "사실", "사실", "사실"]);
    assert.deepEqual(await claimsIn(cards.nth(2).locator("[data-claim]")), ["해석", "사실", "사실"]);
    const evidence = (card, title) => cards.nth(card).locator("li").filter({ hasText: title });
    assert.doesNotMatch(await evidence(0, "지수와 시장 참여의 동반 상승").innerText(), /기준/);
    assert.match(flat(await evidence(1, "외국인 매수세와 기관 매도세").innerText()), /기준 9월 4일/);
    assert.doesNotMatch(await evidence(1, "20일 이동평균 위 종목 비중 확대").innerText(), /기준/);
    assert.match(flat(await evidence(2, "성장 둔화와 물가 압력").innerText()), /기준 2025년 12월 월간/);
    assert.doesNotMatch(await evidence(2, "시장 위험 압력 관측").innerText(), /기준/);
    const method = page.getByRole("region", { name: "시간축별 시장 흐름" }).locator("details").filter({ hasText: "요약 기준" });
    await method.locator("summary").click();
    await method.getByText("요약 생성 9월 7일 20:00 · 관측 기준일은 카드 머리에 한 번 쓰고, 그와 다른 근거에만 따로 씁니다.").waitFor();
    assert.doesNotMatch(await page.getByRole("region", { name: "시간축별 시장 흐름" }).innerText(), /\d{4}-\d{2}/);
  });

  await check("Net flows name the amount by side and read their as-of in the one format", async () => {
    const flows = page.locator(".card").filter({ has: page.getByLabel("수급 투자자", { exact: true }) });
    await flows.getByText("9월 7일 기준 · 상위 5종목", { exact: true }).waitFor();
    assert.equal(await flows.locator("thead th").nth(1).innerText(), "순매수액");
    await flows.getByRole("button", { name: "순매도", exact: true }).click();
    await flows.getByText("순매도 예시 기업").waitFor();
    assert.equal(await flows.locator("thead th").nth(1).innerText(), "순매도액");
    await flows.getByRole("button", { name: "순매수", exact: true }).click();
    await page.getByRole("heading", { name: "오늘의 신호 후보" }).waitFor();
    await page.getByText("52주 신고가 근접 유지", { exact: true }).waitFor();
  });

  await check("Desktop 1440 in dark and light without overflow", async () => {
    await foldedFits(page);
    await noOverflow(page);
    await shot(page, "home-desktop-dark");
    await setTheme(page, "light");
    await noOverflow(page);
    await shot(page, "home-desktop-light");
    await setTheme(page, "dark");
  });

  await check("Text keeps the 12px floor and writes negatives with the true minus", async () => {
    await noSmallText(page);
    await noAsciiMinus(page);
  });

  await check("The strategy table reads its columns in Korean", async () => {
    const personal = page.locator("main details").filter({ has: page.locator("summary", { hasText: "개인 투자 도구" }) }).last();
    await personal.locator("summary").click();
    const table = page.locator("table").filter({ hasText: "예시 전략" });
    await table.waitFor();
    assert.deepEqual((await table.locator("thead th").allInnerTexts()).map((text) => text.trim()), ["전략", "연환산 수익률", "샤프 비율", "기준가 추이"]);
    await personal.locator("summary").click();
  });

  await check("Mid-session: the snapshot shows, the baselines say they stand on settled closes", async () => {
    state.strip = "intraday";
    await page.reload();
    await waitForStrip(page, "intraday");
    await assertStrip(page, "intraday");
    await assertSentences(page, "up", "11:05");
    await shot(page, "home-desktop-intraday");
  });

  await check("Rule sentences: an index down while more of its stocks rose", async () => {
    state.strip = "settled";
    state.map = "down";
    await page.reload();
    await assertSentences(page, "down", "15:30");
    await shot(page, "home-desktop-down");
  });

  await check("Rule sentences: nothing crowded, so the theme that moved together", async () => {
    state.map = "theme";
    await page.reload();
    await assertSentences(page, "theme", "15:30");
  });

  await check("The last session's map before today's open writes no sentences and dates itself once", async () => {
    state.map = "previous";
    await page.reload();
    await marketMap(page).getByText("지난 거래일 9월 4일 기준").waitFor();
    assert.equal(await marketMap(page).getByRole("list", { name: "지도 요약" }).count(), 0);
    state.map = "up";
  });

  await check("The closing reading tags its passages 해석 and what to watch 전망", async () => {
    state.desk = "lead";
    await page.reload();
    const lead = page.getByRole("region", { name: "한국 증시 마감 해설" });
    await lead.getByText("다음 거래일 외국인 수급을 확인합니다.", { exact: true }).waitFor();
    assert.deepEqual(await claimsIn(lead.locator("[data-claim]")), ["해석", "해석", "전망"]);
    state.desk = "note";
  });

  await check("Failures: each tile offers a retry, the signal lane no longer vanishes", async () => {
    state.strip = "error";
    state.spotlight = "error";
    await page.reload();
    const retries = strip(page).getByRole("button", { name: "불러오지 못했습니다 · 다시 시도" });
    await retries.first().waitFor();
    assert.equal(await retries.count(), 4);
    assert.equal(await strip(page).getByRole("region", { name: "데이터 상태" }).count(), 0);
    await openFolded(page);
    const lane = page.getByRole("alert").filter({ hasText: "신호 후보를 불러오지 못했습니다" });
    await lane.waitFor();
    await noOverflow(page);
    await shot(page, "home-desktop-error");
    state.spotlight = "ready";
    await lane.getByRole("button", { name: "다시 시도" }).click();
    await page.getByText("52주 신고가 근접 유지", { exact: true }).waitFor();
    state.strip = "settled";
    await tile(page, "코스피").getByRole("button", { name: "불러오지 못했습니다 · 다시 시도" }).click();
    await tile(page, "원/달러").getByRole("button", { name: "불러오지 못했습니다 · 다시 시도" }).click();
    await waitForStrip(page, "settled");
    await assertStrip(page, "settled");
  });

  await check("A failed history beside a snapshot keeps its retry instead of reading as '—'", async () => {
    state.strip = "history-error";
    await page.reload();
    const kospi = tile(page, "코스피");
    await kospi.getByText(EXPECTED.intraday.KOSPI.value, { exact: true }).waitFor();
    assert.equal(await tileText(page, "코스피"), `코스피 ${EXPECTED.intraday.KOSPI.value} ${EXPECTED.intraday.KOSPI.change} 전일 대비 불러오지 못했습니다 · 다시 시도`);
    state.strip = "intraday";
    await kospi.getByRole("button", { name: "불러오지 못했습니다 · 다시 시도" }).click();
    await kospi.getByText(EXPECTED.intraday.KOSPI.lines[0], { exact: true }).waitFor();
    await assertStrip(page, "intraday");
    state.strip = "settled";
  });
  await desktop.close();

  await check("Phone 390 reads the strip as 2×2 in both themes; 320 has no overflow", async () => {
    const mobile = await contextFor({ width: 390, height: 844 });
    const phone = await mobile.newPage();
    await phone.goto("/home");
    await waitForStrip(phone, "settled");
    const [a, b, c, d] = await Promise.all(["코스피", "코스닥", "원/달러", "기준금리"].map((name) => tile(phone, name).boundingBox()));
    assert.ok(Math.abs(a.y - b.y) < 2 && Math.abs(c.y - d.y) < 2 && c.y > a.y + a.height - 1, "Two rows of two");
    await assertStrip(phone, "settled");
    await assertSentences(phone, "up", "15:30");
    await openFolded(phone);
    await phone.getByText("52주 신고가 근접 유지", { exact: true }).waitFor();
    await foldedFits(phone);
    await noOverflow(phone);
    await shot(phone, "home-mobile-dark");
    await setTheme(phone, "light");
    await noOverflow(phone);
    await shot(phone, "home-mobile-light");
    await setTheme(phone, "dark");
    await phone.setViewportSize({ width: 320, height: 740 });
    await foldedFits(phone);
    await noOverflow(phone);
    await shot(phone, "home-mobile-320");
    await mobile.close();
  });

  assert.deepEqual(errors, [], "No uncaught browser errors");
  await writeFile(`${output}/results.json`, JSON.stringify({ syntheticFixtures: true, passed: results, screenshots: shots, browserErrors: errors }, null, 2));
  console.log(`${results.length} checks passed. Screenshots: ${output}`);
} finally {
  await browser.close();
}
