// 가치사슬 '단계별 보도' (design spec 2026-12-11 value-chain §5). Run like valueChain.smoke.mjs: a local production
// server built with the review access hash; the answers are synthetic (valueChainNews.fixtures.mjs).
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { fixtureFor } from "./marketExperience.fixtures.mjs";
import { META, reportFor } from "./valueChain.fixtures.mjs";
import { newsFor } from "./valueChainNews.fixtures.mjs";
import { localBaseURL, newSmokeContext, noOverflow, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL("http://127.0.0.1:3163");
const output = await outputDir("/tmp/insight-value-chain-news-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const HOME = "/insight?tab=settled&section=sectors";
const errors = [];
let passed = 0;
let mode = "normal";

function answer(path, url) {
  if (path === "insight/value-chain") return reportFor();
  if (path === "meta") return META;
  if (path === "insight/value-chain/news") {
    if (mode === "error") return { __status: 503, detail: "Synthetic failure" };
    if (mode === "unavailable" || mode === "awaiting") return { ...newsFor(), state: mode, periods: {} };
    if (mode === "empty") return { as_of: null };
    const news = newsFor();
    if (mode === "stale") news.state = "stale";
    if (mode === "other-day") news.as_of = "2026-12-09";
    if (mode === "just-started") {
      news.since = "2026-12-11T13:29:29+09:00";
      for (const part of Object.values(news.periods)) Object.assign(part, { covered: "none", chains: {} });
    }
    return news;
  }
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
  passed += 1;
  console.log(`PASS ${name}`);
}
const block = (page) => page.getByTestId("value-chain-news");
const flat = (text) => text.replace(/\s+/g, " ").trim();
async function open(page, query = "") {
  await page.goto(`${HOME}${query}`);
  await page.locator('[data-testid="value-chain-news"]:not([data-state="loading"])').waitFor();
}
const stages = (page) => block(page).locator("ol > li").evaluateAll((nodes) => nodes.map((node) => node.dataset.stage));
const shot = (page, name) => block(page).screenshot({ path: `${output}/${name}.png` });

try {
  const desktop = await contextFor({ width: 1280, height: 1400 });
  const page = await desktop.newPage();

  await check("Under the station map: stages in the map's order, each with the publisher's own title", async () => {
    await open(page, "&chain_period=1w");
    const below = await page.evaluate(() => {
      const map = document.querySelector('[aria-label="반도체 노선도"]');
      const news = document.querySelector('[data-testid="value-chain-news"]');
      return map.nextElementSibling === news;
    });
    assert.ok(below, "Right under the map");
    assert.deepEqual(await stages(page), ["S1", "S4"]);
    assert.equal(await block(page).getByRole("heading", { level: 3 }).innerText(), "설계 · 소자 종목이 보도에 나왔습니다");
    const first = block(page).locator('[data-stage="S1"]');
    assert.equal(flat(await first.locator("p").first().innerText()), "설계 4건");
    assert.deepEqual((await first.locator("ul > li").allInnerTexts()).map(flat), [
      "합성설계1, 차량용 칩 설계 계약…내년 상반기 공급 합성설계1 +1.8% · 합성일보 · 12월 10일 14:05",
      "합성설계3 신임 대표 선임 합성설계3 +4.1% · 합성일보 · 12월 3일 11:00",
    ]);
    const original = first.getByRole("link", { name: /차량용 칩/ });
    assert.equal(await original.getAttribute("href"), "https://news.example.test/1");
    assert.equal(await original.getAttribute("target"), "_blank");
    assert.match(await first.getByRole("link", { name: "합성설계1", exact: true }).getAttribute("href"), /^\/stock/);
    assert.equal(await block(page).getByTestId("value-chain-news-coverage").count(), 0, "The week was collected in full");
  });

  await check("It never calls an article the cause, and says when it last looked", async () => {
    const text = flat(await block(page).innerText());
    assert.ok(text.includes("같은 때 나온 글일 뿐, 움직인 까닭으로 확인한 것은 아닙니다."), text);
    assert.ok(text.includes("12월 10일 22:28까지 확인"), text);
    assert.ok(text.includes("1주 수익률과 같은 기간"), text);
    await shot(page, "chain-news-1280-dark");
  });

  await check("The chips move it: another period, another chain, 단계 미정 last, no stage without news", async () => {
    await page.getByRole("button", { name: "1개월", exact: true }).last().click();
    await block(page).locator('[data-stage="S6"]').waitFor();
    assert.deepEqual(await stages(page), ["S1", "S4", "S6"]);
    assert.equal(await block(page).getByTestId("value-chain-news-coverage").innerText(),
      "11월 20일 09:00부터 모은 뉴스입니다. 이 기간에서 그 전에 나온 글은 빠졌을 수 있습니다.");
    await page.getByRole("button", { name: "조선", exact: true }).click();
    await block(page).locator('[data-stage="unstaged"]').waitFor();
    assert.deepEqual(await stages(page), ["H3", "unstaged"]);
    await page.getByRole("button", { name: "방산", exact: true }).click();
    await block(page).getByRole("heading", { name: "이 기간 방산 체인 종목이 나온 보도가 없습니다" }).waitFor();
    assert.deepEqual(await stages(page), []);
  });

  await check("Before the collection reached the window it says so instead of 'no news'", async () => {
    mode = "just-started";
    await open(page);
    await block(page).getByRole("heading", { name: "이 기간의 뉴스는 아직 없습니다" }).waitFor();
    assert.equal(await block(page).getByTestId("value-chain-news-coverage").innerText(),
      "이 기간의 뉴스는 모으지 않았습니다. 12월 11일 13:29부터 모으기 시작했습니다.");
  });

  await check("A late check, a different base date and nothing collected yet each say what happened", async () => {
    mode = "stale";
    await open(page);
    await block(page).getByText("확인 지연", { exact: true }).waitFor();
    mode = "other-day";
    await open(page);
    await block(page).getByText("보도와 노선도의 기준일이 다릅니다", { exact: true }).waitFor();
    for (const empty of ["awaiting", "empty"]) {
      mode = empty;
      await open(page);
      await block(page).getByText("단계별 보도를 아직 모으지 않았습니다", { exact: true }).waitFor();
    }
  });

  await check("A failure leaves the map alone and offers a retry that recovers", async () => {
    for (const failure of ["error", "unavailable"]) {
      mode = failure;
      await open(page);
      await block(page).getByRole("alert").getByText("단계별 보도를 불러오지 못했습니다", { exact: true }).waitFor();
      assert.equal(await page.getByRole("region", { name: "반도체 노선도" }).count(), 1);
      mode = "normal";
      await block(page).getByRole("button", { name: "다시 시도" }).click();
      await block(page).locator('[data-stage="S1"]').waitFor();
    }
  });
  await desktop.close();

  await check("Phones (390, 320), both themes: long titles wrap inside the card", async () => {
    for (const width of [390, 320]) {
      const mobile = await contextFor({ width, height: 844 });
      const phone = await mobile.newPage();
      await open(phone);
      await noOverflow(phone);
      const spill = await block(phone).evaluate((root) => [...root.querySelectorAll("a, p, span, h3")]
        .filter((node) => node.getBoundingClientRect().right > root.getBoundingClientRect().right + 0.5).map((node) => node.textContent.slice(0, 30)));
      assert.deepEqual(spill, [], `${width}: nothing runs out of the card`);
      await shot(phone, `chain-news-${width}-dark`);
      await phone.getByRole("button", { name: "라이트 모드로 전환", exact: true }).click();
      await phone.waitForFunction(() => document.documentElement.classList.contains("light"));
      await shot(phone, `chain-news-${width}-light`);
      await mobile.close();
    }
  });

  await check("No console errors", async () => assert.deepEqual(errors, []));
  console.log(`${passed} checks passed. Screenshots: ${output}`);
} finally {
  await browser.close();
}
