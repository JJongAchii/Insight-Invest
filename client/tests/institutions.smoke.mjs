import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";

import {
  ANALYSIS_MARKUP,
  ANALYSIS_NOT_ALLOWED,
  ANALYSIS_PENDING,
  ARCHIVE_MISSING,
  ARCHIVE_NOTE,
  ARCHIVE_URL,
  ARTICLE,
  ARTICLE_MARKUP,
  ARTICLE_TITLE,
  EPISODE,
  EPISODE_AUDIO,
  EPISODE_TITLE,
  GS,
  GS_TITLE,
  HTML_EMPTY,
  LONG_PDF,
  PAGED_SERIES,
  SPARK,
  SPARK_TITLE,
  WMR_NEW,
  WMR_OLD,
  fixtureClock,
  institutionsFixture,
  resetAlerts,
} from "./institutions.fixtures.mjs";
import { fixtureFor as shellFixture } from "./marketExperience.fixtures.mjs";

// Run a local Next production server built and started with
// SITE_ACCESS_HASH = sha256("insight-local-ui-review"). Every backend request is intercepted.
const baseURL = process.env.UI_BASE_URL || "http://127.0.0.1:3127";
assert.ok(["127.0.0.1", "localhost"].includes(new URL(baseURL).hostname));
const output = process.env.UI_OUTPUT_DIR || "/tmp/insight-institutions-review";
await mkdir(output, { recursive: true });

const browser = await chromium.launch({ channel: "chrome", headless: true });
const context = await browser.newContext({
  baseURL,
  viewport: { width: 1440, height: 1000 },
  serviceWorkers: "block",
  reducedMotion: "reduce",
});
context.setDefaultTimeout(12000);
await context.addInitScript(() => Reflect.deleteProperty(Navigator.prototype, "serviceWorker"));
await context.addCookies([{ name: "ii_access", value: "insight-local-ui-review", url: baseURL }]);

// The app shell's TradingView ticker is replaced by a local stand-in, as in stockFlows.smoke.mjs.
await context.route("https://s3.tradingview.com/external-embedding/embed-widget-ticker-tape.js", (route) =>
  route.fulfill({
    contentType: "application/javascript",
    body: `(() => { const host=document.currentScript.parentElement; const frame=document.createElement('iframe'); frame.src='https://www.tradingview-widget.com/embed-widget/ticker-tape/'; frame.style.cssText='height:46px;width:100%;border:0;display:block';host.style.height='78px';host.prepend(frame);host.querySelector('.tradingview-widget-copyright').style.cssText='height:32px;text-align:center;font-size:12px;line-height:32px'; })();`,
  }),
);
await context.route("https://www.tradingview-widget.com/embed-widget/ticker-tape/", (route) =>
  route.fulfill({
    contentType: "text/html; charset=utf-8",
    body: '<html><body style="margin:0;background:#101726;color:#94a3b8;font:12px sans-serif;padding:14px">화면 검증용 시세 영역<script>parent.postMessage({name:"tv-widget-resize-iframe"},"*")</script></body></html>',
  }),
);

const marks = new Map();
const errors = [];
const requests = []; // "METHOD path" of every backend call, for checks on what was (not) asked
await context.route("**/api/backend/**", async (route) => {
  const request = route.request();
  const url = new URL(request.url());
  const path = url.pathname.split("/api/backend/")[1];
  requests.push(`${request.method()} ${path}`);
  let body = null;
  try {
    body = request.postDataJSON();
  } catch {
    body = null;
  }
  const payload = path.startsWith("institutions")
    ? institutionsFixture(path, url.searchParams, { method: request.method(), body, state: marks })
    : shellFixture(path, url.searchParams, "normal");
  const status = payload?.__status ?? 200;
  await route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(status === 200 ? payload : { detail: payload.detail }),
  });
});

const passed = [];
const failed = [];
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
    fixtureClock.statusMode = "normal";
    fixtureClock.archiveMode = "ok";
    fixtureClock.alertsMode = "current";
  }
}
function watch(page) {
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error" && !message.text().includes("Failed to load resource")) {
      errors.push(message.text());
    }
  });
  return page;
}
async function until(predicate, describe, timeout = 5000) {
  const deadline = Date.now() + timeout;
  while (!predicate()) {
    if (Date.now() > deadline) throw new Error(describe());
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
}
async function noOverflow(page) {
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  const viewport = page.viewportSize().width;
  assert.ok(width <= viewport, `page is ${width}px wide in a ${viewport}px viewport`);
}

const page = watch(await context.newPage());
try {
  await check("List: publisher title first, firm second, data files hidden, status line", async () => {
    await page.goto("/institutions");
    const first = page.getByTestId("institution-row").first();
    await first.waitFor();
    assert.equal(await first.getByTestId("institution-row-title").innerText(), GS_TITLE);
    assert.equal(
      await first.getByTestId("institution-row-byline").innerText(),
      "Goldman Sachs · Asset Management · Market Monitor",
    );
    assert.equal(await page.getByText("VIX index history (CSV)").count(), 0);
    assert.match(await page.getByTestId("institutions-status").innerText(), /시리즈 38 · 정상 35 · 지연 2 · 멈춤 1/);
    const bar = page.getByRole("navigation", { name: "기관 리서치 화면" });
    assert.equal(await bar.getByRole("link", { name: "자료" }).getAttribute("aria-current"), "page");
    assert.equal(await bar.getByRole("link", { name: "한눈에" }).getAttribute("href"), "/institutions/overview");
    await page.screenshot({ path: `${output}/desktop-list.png`, fullPage: true });
  });

  await check("Firm filter is kept in the URL; data files appear on request", async () => {
    await page.getByTestId("institutions-firm").selectOption("J.P. Morgan");
    await page.waitForURL(/firm=J\.P\.(\+|%20)Morgan/);
    // RTK Query keeps the previous result on screen until the filtered one arrives.
    await page.waitForFunction(
      () => document.querySelectorAll('[data-testid="institution-row"]').length === 2,
    );
    await page.getByTestId("institutions-firm").selectOption("");
    await page.getByRole("button", { name: "데이터 파일 포함" }).click();
    await page
      .getByTestId("institution-row-title")
      .filter({ hasText: "VIX index history (CSV)" })
      .waitFor();
    assert.match(page.url(), /data=1/);
  });

  await check("Body search, reviewed topic and Korea filters compose and survive reload", async () => {
    await page.goto("/institutions?q=core+PCE&topic=inflation&korea=true");
    const search = page.getByRole("searchbox", { name: "기관 자료 검색" });
    const row = page.getByTestId("institution-row").first();
    await row.waitFor();
    assert.equal(await search.inputValue(), "core PCE");
    assert.equal(await page.getByTestId("institutions-topic").inputValue(), "inflation");
    assert.equal(await page.getByTestId("institutions-korea").inputValue(), "true");
    assert.match(await row.getByTestId("institution-row-topics").innerText(), /인플레이션/);
    assert.match(await row.getByTestId("institution-row-topics").innerText(), /한국 언급/);
    await search.fill("근원 PCE");
    await page.waitForURL((url) => url.searchParams.get("q") === "근원 PCE");
    await page.reload();
    await page.getByTestId("institution-row").first().waitFor();
    assert.equal(await search.inputValue(), "근원 PCE");
    await page.getByTestId("institutions-korea").selectOption("false");
    await page.waitForURL((url) => url.searchParams.get("korea") === "false");
    await page.getByText("조건에 맞는 자료가 없습니다.").waitFor();
  });

  await check("An overwritten fixed address opens the archive first and says why", async () => {
    await page.goto(`/institutions/docs/${WMR_OLD}`);
    const archive = page.getByTestId("open-archive");
    await archive.waitFor();
    assert.equal(await archive.getAttribute("href"), ARCHIVE_URL);
    assert.match(await archive.getAttribute("class"), /btn-primary/);
    assert.match(await page.getByTestId("open-original").getAttribute("class"), /btn-secondary/);
    assert.equal(await page.getByTestId("original-note").innerText(), ARCHIVE_NOTE);
    await page.screenshot({ path: `${output}/desktop-doc-archive-first.png`, fullPage: true });
  });

  await check("The newest issue opens the original first and lists the earlier issue", async () => {
    await page.goto(`/institutions/docs/${WMR_NEW}`);
    await page.getByTestId("open-original").waitFor();
    assert.match(await page.getByTestId("open-original").getAttribute("class"), /btn-primary/);
    assert.equal(await page.getByTestId("original-note").count(), 0);
    const previous = page.getByRole("region", { name: "같은 시리즈의 이전 호" });
    assert.equal(await previous.getByTestId("institution-row").count(), 1);
    await page.screenshot({ path: `${output}/desktop-doc.png`, fullPage: true });
  });

  await check("A missing archive says why instead of waiting", async () => {
    fixtureClock.archiveMode = "missing";
    await page.goto(`/institutions/docs/${WMR_NEW}`);
    await page.getByTestId("archive-error").waitFor();
    assert.equal(await page.getByTestId("archive-error").innerText(), ARCHIVE_MISSING);
    assert.equal(await page.getByTestId("open-archive").count(), 0);
    fixtureClock.archiveMode = "ok";
  });

  await check("The reader pages through text ten pages at a time", async () => {
    await page.goto(`/institutions/docs/${WMR_NEW}/read`);
    await page.getByText("p. 1", { exact: true }).waitFor();
    assert.equal(await page.getByTestId("reader-page").count(), 10);
    await page.getByRole("button", { name: "다음 10쪽" }).click();
    await page.getByText("p. 11", { exact: true }).waitFor();
    await page.screenshot({ path: `${output}/desktop-reader.png` });
  });

  await check("A stalled poller is called out in the header", async () => {
    fixtureClock.statusMode = "stale";
    await page.goto("/institutions");
    const status = page.getByTestId("institutions-status");
    await page.waitForFunction(
      () => /화면 정리가 3시간째 멈춰 있습니다/.test(document.querySelector('[data-testid="institutions-status"]')?.textContent ?? ""),
    );
    assert.match(await status.innerText(), /목록이 갱신되지 않을 수 있습니다/);
    fixtureClock.statusMode = "normal";
  });

  await check("Light mode keeps titles readable", async () => {
    await page.goto("/institutions");
    await page.getByTestId("institution-row").first().waitFor();
    await page.getByRole("button", { name: "라이트 모드로 전환" }).click();
    const colors = await page.evaluate(() => {
      const title = document.querySelector('[data-testid="institution-row-title"]');
      return {
        title: getComputedStyle(title).color,
        background: getComputedStyle(document.body).backgroundColor,
        light: document.documentElement.classList.contains("light"),
      };
    });
    assert.equal(colors.light, true);
    assert.notEqual(colors.title, colors.background);
    await page.screenshot({ path: `${output}/desktop-light.png`, fullPage: true });
    await page.getByRole("button", { name: "다크 모드로 전환" }).click();
  });

  await check("A listing article from the first read is marked as already published", async () => {
    await page.goto("/institutions");
    const row = page.getByTestId("institution-row").filter({ hasText: SPARK_TITLE });
    await row.waitFor();
    assert.equal(await row.getByTestId("institution-row-backfill").innerText(), "지난 글");
    assert.equal(await page.getByTestId("institution-row-backfill").count(), 1);
    assert.equal(
      await row.getByTestId("institution-row-byline").innerText(),
      "Apollo · Apollo Academy · The Daily Spark",
    );
    await page.goto(`/institutions/docs/${SPARK}`);
    await page.getByTestId("institution-doc-title").waitFor();
    assert.match(await page.getByTestId("institution-doc-published").innerText(), /발행 2026\.11\.27 22:00/);
  });

  await check("An article reads as text parts, with no archive download", async () => {
    requests.length = 0;
    await page.goto(`/institutions/docs/${ARTICLE}`);
    await page.getByTestId("institution-doc-title").waitFor();
    await page.getByTestId("open-reader").waitFor();
    assert.equal(await page.getByTestId("open-archive").count(), 0);
    assert.equal(await page.getByRole("button", { name: /수집본/ }).count(), 0);
    assert.match(await page.getByTestId("open-reader").getAttribute("class"), /btn-primary/);
    assert.match(await page.getByTestId("open-original").getAttribute("class"), /btn-secondary/);
    await page.getByTestId("open-reader").click();
    await page.getByText("부분 1", { exact: true }).waitFor();
    assert.equal(await page.getByText("p. 1", { exact: true }).count(), 0);
    assert.equal(await page.getByTestId("reader-page").count(), 2);
    assert.match(await page.getByTestId("reader-page").first().innerText(), new RegExp(ARTICLE_MARKUP));
    assert.equal(await page.locator('[data-testid="reader-page"] b').count(), 0);
    await until(
      () => requests.includes(`PUT institutions/docs/${ARTICLE}/read`),
      () => `no read mark: ${requests.join(", ")}`,
    );
    assert.equal(requests.filter((r) => r.includes(`${ARTICLE}/archive`)).length, 0);
    await page.screenshot({ path: `${output}/desktop-article-reader.png`, fullPage: true });
  });

  await check("A podcast episode shows its notes and an audio player", async () => {
    requests.length = 0;
    await page.goto(`/institutions/docs/${EPISODE}`);
    const audio = page.locator("audio");
    await audio.waitFor();
    assert.equal(await audio.getAttribute("src"), EPISODE_AUDIO);
    assert.equal(await audio.getAttribute("preload"), "none");
    assert.notEqual(await audio.getAttribute("controls"), null);
    assert.equal(
      await page.getByRole("link", { name: "음성 파일 열기" }).getAttribute("href"),
      EPISODE_AUDIO,
    );
    assert.equal(await page.getByTestId("open-archive").count(), 0);
    await page.screenshot({ path: `${output}/desktop-episode.png`, fullPage: true });
    await page.goto(`/institutions/docs/${EPISODE}/read`);
    await page.getByText("부분 1", { exact: true }).waitFor();
    assert.match(await page.getByTestId("reader-page").first().innerText(), /bumpy year for rates/);
    assert.equal(requests.filter((r) => r.includes(`${EPISODE}/archive`)).length, 0);
  });

  await check("A long PDF says where extraction stopped", async () => {
    await page.goto(`/institutions/docs/${LONG_PDF}/read`);
    await page.getByText("p. 1", { exact: true }).waitFor();
    assert.equal(
      await page.getByTestId("reader-truncated").innerText(),
      "원문 340쪽 가운데 앞 300쪽만 뽑았습니다.",
    );
    await page.goto(`/institutions/docs/${WMR_NEW}/read`);
    await page.getByText("p. 1", { exact: true }).waitFor();
    assert.equal(await page.getByTestId("reader-truncated").count(), 0);
  });

  await check("The document and reader screens show the collection status", async () => {
    await page.goto(`/institutions/docs/${WMR_NEW}`);
    await page.getByTestId("institution-doc-title").waitFor();
    await page.waitForFunction(() =>
      /시리즈 38/.test(document.querySelector('[data-testid="institutions-status"]')?.textContent ?? ""),
    );
    await page.goto(`/institutions/docs/${WMR_NEW}/read`);
    await page.getByText("p. 1", { exact: true }).waitFor();
    await page.waitForFunction(() =>
      /시리즈 38/.test(document.querySelector('[data-testid="institutions-status"]')?.textContent ?? ""),
    );
  });

  await check("An article without text says so and stays unread", async () => {
    requests.length = 0;
    await page.goto(`/institutions/docs/${SPARK}/read`);
    await page.getByTestId("reader-status").waitFor();
    const message = await page.getByTestId("reader-status").innerText();
    assert.ok(message.includes(HTML_EMPTY), message);
    await page.waitForTimeout(800); // the reader would mark it read right after the text arrives
    assert.equal(requests.filter((r) => r === `PUT institutions/docs/${SPARK}/read`).length, 0);
  });

  await check("The list page is kept in the URL", async () => {
    const rows = page.getByTestId("institution-row-title");
    const pager = page.getByRole("navigation", { name: "자료 페이지" });
    await page.goto(`/institutions?series=${PAGED_SERIES}&page=2`);
    await rows.filter({ hasText: /^PIMCO Insights 51$/ }).waitFor();
    assert.match(await pager.innerText(), /51–60 \/ 60/);
    await page.getByRole("button", { name: "이전 50건" }).click();
    await rows.filter({ hasText: /^PIMCO Insights 1$/ }).waitFor();
    assert.doesNotMatch(page.url(), /page=/);
    await page.getByRole("button", { name: "다음 50건" }).click();
    await page.waitForURL(/page=2/);
    // A link to a page that no longer exists lands on the last one.
    await page.goto(`/institutions?series=${PAGED_SERIES}&page=9`);
    await rows.filter({ hasText: /^PIMCO Insights 51$/ }).waitFor();
    await page.waitForURL(/page=2/);
  });

  await check("Articles show when they were published", async () => {
    await page.goto("/institutions");
    const row = page.getByTestId("institution-row").filter({ hasText: ARTICLE_TITLE });
    await row.waitFor();
    const published = row.getByTestId("institution-row-published");
    assert.equal(await published.innerText(), "발행 11.29");
    assert.equal(await published.getAttribute("title"), "발행일");
    const titles = await page.getByTestId("institution-row-title").allInnerTexts();
    assert.deepEqual(titles.slice(0, 4), [GS_TITLE, "Weekly Market Recap", EPISODE_TITLE, ARTICLE_TITLE]);
    const first = page.getByTestId("institution-row").first();
    assert.equal(await first.getByTestId("institution-row-published").count(), 0);
  });

  await check("Alerts are off by default and can be switched on", async () => {
    resetAlerts();
    requests.length = 0;
    await page.goto("/institutions");
    const panel = page.getByTestId("institutions-alerts");
    const toggle = panel.getByRole("button", { name: "수집이 멈추면 알림" });
    await toggle.waitFor();
    await page.waitForFunction(
      () => !document.querySelector('[data-testid="institutions-alerts"] button')?.disabled,
    );
    assert.equal(await toggle.getAttribute("aria-pressed"), "false");
    const text = await panel.innerText();
    assert.match(text, /새 호 알림 0개 시리즈/);
    assert.match(text, /이 기기에서 알림을 받으려면 알림 설정에서 먼저 켜세요/);
    assert.equal(await panel.getByRole("link", { name: "알림 설정" }).getAttribute("href"), "/actions");
    await toggle.click();
    await page.waitForFunction(
      () =>
        document
          .querySelector('[data-testid="institutions-alerts"] button')
          ?.getAttribute("aria-pressed") === "true",
    );
    assert.ok(requests.includes("PUT institutions/alerts/collection"), requests.join(", "));
    await page.screenshot({ path: `${output}/desktop-alerts.png`, fullPage: true });
  });

  await check("Following a series from a document", async () => {
    resetAlerts();
    await page.goto(`/institutions/docs/${ARTICLE}`);
    const follow = page.getByRole("button", { name: "이 시리즈 새 호 알림" });
    await follow.waitFor();
    await page.waitForFunction(
      () =>
        [...document.querySelectorAll("button")].some(
          (b) => b.textContent?.includes("이 시리즈 새 호 알림") && !b.disabled,
        ),
    );
    assert.equal(await follow.getAttribute("aria-pressed"), "false");
    assert.doesNotMatch(await follow.innerText(), /켜짐/);
    await follow.click();
    await page.waitForFunction(
      () =>
        [...document.querySelectorAll("button")].some(
          (b) => b.textContent?.includes("이 시리즈 새 호 알림") && b.getAttribute("aria-pressed") === "true",
        ),
    );
    // The state shows in words, not only in an icon's colour; the button's name stays the same.
    assert.match(await follow.innerText(), /켜짐/);
    assert.equal(await page.getByRole("button", { name: "이 시리즈 새 호 알림", exact: true }).count(), 1);
    await page.goto("/institutions");
    const panel = page.getByTestId("institutions-alerts");
    await panel.waitFor();
    await page.waitForFunction(() =>
      /새 호 알림 1개 시리즈/.test(document.querySelector('[data-testid="institutions-alerts"]')?.textContent ?? ""),
    );
  });

  await check("The status line counts waiting and unreadable series", async () => {
    fixtureClock.statusMode = "counts";
    await page.goto("/institutions");
    await page.waitForFunction(() =>
      /멈춤 1 · 대기 2 · 확인 불가 1/.test(
        document.querySelector('[data-testid="institutions-status"]')?.textContent ?? "",
      ),
    );
    fixtureClock.statusMode = "normal";
    await page.goto("/institutions");
    await page.waitForFunction(() =>
      /멈춤 1$/.test(document.querySelector('[data-testid="institutions-status"]')?.textContent ?? ""),
    );
  });

  await check("Alerts: annual outlooks switch on here, topics on the topic screen", async () => {
    resetAlerts();
    await page.goto("/institutions");
    const panel = page.getByTestId("institutions-alerts");
    const outlooks = panel.getByRole("button", { name: "새 연간 전망이 나오면 알림" });
    await outlooks.waitFor();
    assert.match(await panel.innerText(), /입장 변화 알림 0개 주제/);
    assert.match(await panel.innerText(), /주제 화면에서 주제마다 켭니다/);
    const pressed = (label) =>
      page.waitForFunction(
        (text) =>
          [...document.querySelectorAll("button")].some(
            (b) => b.textContent?.includes(text) && b.getAttribute("aria-pressed") === "true",
          ),
        label,
      );
    const enabled = (label) =>
      page.waitForFunction(
        (text) => [...document.querySelectorAll("button")].some((b) => b.textContent?.includes(text) && !b.disabled),
        label,
      );
    await enabled("새 연간 전망이 나오면 알림");
    await outlooks.click();
    await pressed("새 연간 전망이 나오면 알림");
    assert.ok(requests.includes("PUT institutions/alerts/outlooks"), requests.join(", "));

    await page.goto("/institutions/topics?topic=fed_policy");
    const bell = page.getByRole("button", { name: "이 주제 입장 변화 알림" });
    await bell.waitFor();
    await enabled("이 주제 입장 변화 알림");
    await bell.click();
    await pressed("이 주제 입장 변화 알림");
    assert.ok(requests.includes("PUT institutions/alerts/topics/fed_policy"), requests.join(", "));
    assert.match(await bell.innerText(), /켜짐/);
    await page.screenshot({ path: `${output}/desktop-topic-alert.png`, fullPage: true });

    await page.goto("/institutions");
    await page.waitForFunction(() =>
      /입장 변화 알림 1개 주제/.test(document.querySelector('[data-testid="institutions-alerts"]')?.textContent ?? ""),
    );
  });

  await check("The previous alerts API (no topics, no outlooks) still shows the panel and the topic screen", async () => {
    // The screens deploy before the API, so for a few minutes they meet the older response.
    resetAlerts();
    fixtureClock.alertsMode = "legacy";
    const before = errors.length;
    const enabled = (label) =>
      page.waitForFunction(
        (text) => [...document.querySelectorAll("button")].some((b) => b.textContent?.includes(text) && !b.disabled),
        label,
      );
    await page.goto("/institutions");
    await enabled("수집이 멈추면 알림"); // the settings have loaded
    const panel = page.getByTestId("institutions-alerts");
    assert.match(await panel.innerText(), /입장 변화 알림 0개 주제/);
    assert.equal(
      await panel.getByRole("button", { name: "새 연간 전망이 나오면 알림" }).getAttribute("aria-pressed"),
      "false",
    );
    await page.goto("/institutions/topics?topic=fed_policy");
    await enabled("이 주제 입장 변화 알림");
    const bell = page.getByRole("button", { name: "이 주제 입장 변화 알림" });
    assert.equal(await bell.getAttribute("aria-pressed"), "false");
    assert.deepEqual(errors.slice(before), []);
  });

  await check("A document reads as its conclusion, views on stance rails and plain-worded forecasts, marked unverified", async () => {
    await page.goto(`/institutions/docs/${WMR_NEW}`);
    const panel = page.getByTestId("analysis-panel");
    await panel.waitFor();
    assert.equal(await panel.getByTestId("analysis-unverified").innerText(), "검증 중");
    assert.match(await panel.innerText(), /품질 확인 전이라 입장·숫자가 틀릴 수 있습니다/);
    assert.equal(await panel.getByTestId("analysis-scope").innerText(), "원문 전체를 읽고 정리");
    assert.equal(await panel.getByTestId("analysis-lead").innerText(), "미국 주식 비중 확대를 유지한다.");
    const house = panel.getByTestId("analysis-house-views");
    const chosen = house.locator('[data-testid="stance-rail"] [data-on="true"]');
    assert.deepEqual(await chosen.allInnerTexts(), ["확대", "동결"]);
    assert.equal(await house.getByTestId("stance-rail").first().locator("[data-on]").count(), 3);
    assert.match(await house.innerText(), /미국 주식[\s\S]*이익 성장이 고르게 이어진다/);
    // Wide screens keep topic, rail and reason on one line.
    const row = house.locator("li").first();
    const rail = await row.getByTestId("stance-rail").boundingBox();
    const reason = await row.locator("p").last().boundingBox();
    assert.ok(rail && reason && reason.x >= rail.x + rail.width, JSON.stringify({ rail, reason }));
    const individual = await panel.getByTestId("analysis-individual-views").innerText();
    assert.ok(individual.includes("장기") && individual.includes("저자 의견"), individual);
    const forecasts = await panel.getByTestId("analysis-forecasts").innerText();
    assert.match(forecasts, /S&P 500 지수[\s\S]*2027년 말[\s\S]*7,400/);
    assert.match(forecasts, /미국 10년 금리[\s\S]*2027년 · 기준 불명[\s\S]*4–4\.25%/);
    assert.match(forecasts, /미국 실질 GDP[\s\S]*2026년 4분기 · 전년 4분기 대비[\s\S]*2\.1%/);
    assert.ok((await panel.getByTestId("analysis-korea").innerText()).includes("한국 수출 기업이 AI 투자의 수혜를 본다."));
    assert.match(await panel.getByTestId("analysis-mentions").innerText(), /다룬 주제[\s\S]*AI 투자 사이클/);
    assert.equal(await panel.locator("details").count(), 0);
    const text = await panel.innerText();
    assert.ok(!text.includes("근거") && !text.includes("Earnings growth stays broad"), "no quoted evidence");
    await page.screenshot({ path: `${output}/desktop-analysis.png`, fullPage: true });
  });

  await check("Model text that looks like markup stays text", async () => {
    await page.goto(`/institutions/docs/${WMR_NEW}`);
    const summary = page.getByTestId("analysis-summary");
    await summary.waitFor();
    assert.ok((await summary.innerText()).includes(ANALYSIS_MARKUP));
    assert.equal(await summary.locator("i").count(), 0);
  });

  await check("An excerpted analysis shows how much of the original it read", async () => {
    await page.goto(`/institutions/docs/${LONG_PDF}`);
    const panel = page.getByTestId("analysis-panel");
    await panel.waitFor();
    assert.equal(await panel.getByTestId("analysis-scope").innerText(), "원문의 14%를 골라 읽고 정리");
    const fill = panel.getByTestId("analysis-coverage-bar");
    assert.equal(await fill.evaluate((el) => el.style.width), "14%");
    assert.equal(await panel.getByTestId("analysis-lead").innerText(), "2027년 성장은 둔화하지만 침체는 피한다.");
    assert.equal(await panel.locator('[data-testid="analysis-summary"] li').count(), 0);
    // Served by an API from before the stance rail: the stance reads as a name, without a rail.
    const house = panel.getByTestId("analysis-house-views");
    assert.match(await house.innerText(), /미국 경기[\s\S]*둔화[\s\S]*재정 지원이 줄어든다/);
    assert.equal(await house.getByTestId("stance-rail").count(), 0);
    // A v1 Korea mention has no Korean line, so there is nothing to show.
    for (const id of ["analysis-individual-views", "analysis-forecasts", "analysis-korea", "analysis-mentions"]) {
      assert.equal(await panel.getByTestId(id).count(), 0, id);
    }
  });

  await check("768px: views keep their reasons readable beside the sidebar", async () => {
    await page.setViewportSize({ width: 768, height: 1000 });
    try {
      await page.goto(`/institutions/docs/${WMR_NEW}`);
      await page.getByTestId("analysis-panel").waitFor();
      const widths = await page
        .locator('[data-testid$="-views"] li > p:last-of-type')
        .evaluateAll((reasons) => reasons.map((reason) => reason.getBoundingClientRect().width));
      assert.ok(widths.length === 3 && Math.min(...widths) >= 300, JSON.stringify(widths));
      await page.screenshot({ path: `${output}/tablet-analysis.png`, fullPage: true });
    } finally {
      await page.setViewportSize({ width: 1440, height: 1000 });
    }
  });

  await check("A document without analysis says why", async () => {
    await page.goto(`/institutions/docs/${ARTICLE}`);
    await page.getByTestId("analysis-panel").waitFor();
    assert.ok((await page.getByTestId("analysis-panel").innerText()).includes(ANALYSIS_PENDING));
    await page.goto(`/institutions/docs/${GS}`);
    await page.getByTestId("analysis-panel").waitFor();
    assert.ok((await page.getByTestId("analysis-panel").innerText()).includes(ANALYSIS_NOT_ALLOWED));
    await page.goto(`/institutions/docs/${SPARK}`);
    await page.getByTestId("institution-doc-title").waitFor();
    await page.waitForTimeout(800); // the analysis request has answered by now
    assert.equal(await page.getByTestId("analysis-panel").count(), 0);
  });

  const phone = watch(await context.newPage());
  await phone.setViewportSize({ width: 390, height: 844 });
  await check("390px: list, document and reader fit the screen", async () => {
    await phone.goto("/institutions");
    await phone.getByTestId("institution-row").first().waitFor();
    await noOverflow(phone);
    // The current screen's tab must be on screen, not scrolled out of the bar.
    const current = await phone
      .getByRole("navigation", { name: "기관 리서치 화면" })
      .getByRole("link", { name: "자료" })
      .boundingBox();
    assert.ok(current && current.x >= 0 && current.x + current.width <= 390, JSON.stringify(current));
    const filters = phone.getByRole("button", { name: "필터·알림" });
    assert.equal(await filters.getAttribute("aria-expanded"), "false");
    assert.equal(await phone.getByTestId("institutions-korea").isVisible(), false);
    await filters.click();
    await phone.getByTestId("institutions-korea").waitFor();
    await noOverflow(phone);
    await filters.click();
    await phone.screenshot({ path: `${output}/mobile-list.png`, fullPage: true });
    await phone.goto(`/institutions/docs/${WMR_OLD}`);
    await phone.getByTestId("open-archive").waitFor();
    await noOverflow(phone);
    await phone.screenshot({ path: `${output}/mobile-doc.png`, fullPage: true });
    await phone.goto(`/institutions/docs/${WMR_NEW}/read`);
    await phone.getByText("p. 1", { exact: true }).waitFor();
    await noOverflow(phone);
  });

  await check("390px: the reading aid fits the screen", async () => {
    await phone.goto(`/institutions/docs/${WMR_NEW}`);
    await phone.getByTestId("analysis-panel").waitFor();
    await noOverflow(phone);
    const rail = await phone.getByTestId("stance-rail").first().boundingBox();
    assert.ok(rail && rail.x >= 0 && rail.x + rail.width <= 390, JSON.stringify(rail));
    // Every stance name fits its cell, the longest ("인하 지속", "인상 쪽") included: the cells
    // do not wrap, so a name that is too long would be cut off, not pushed to a second line.
    const clipped = await phone
      .locator('[data-testid="stance-rail"] [data-on]')
      .evaluateAll((cells) =>
        cells.filter((cell) => cell.scrollWidth > cell.clientWidth).map((cell) => cell.textContent),
      );
    assert.deepEqual(clipped, []);
    await phone.screenshot({ path: `${output}/mobile-analysis.png`, fullPage: true });
  });

  await check("390px: the topic alert switch fits the screen", async () => {
    await phone.goto("/institutions/topics?topic=fed_policy");
    await phone.getByRole("button", { name: "이 주제 입장 변화 알림" }).waitFor();
    await noOverflow(phone);
    await phone.screenshot({ path: `${output}/mobile-topic-alert.png`, fullPage: true });
  });

  assert.deepEqual(failed, [], `failed checks: ${failed.join(" | ")}`);
  assert.deepEqual(errors, []);
  console.log(`${passed.length} checks passed; screenshots in ${output}`);
} finally {
  await browser.close();
}
