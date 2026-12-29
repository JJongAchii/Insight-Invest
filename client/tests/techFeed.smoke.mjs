// 뉴스 화면의 테크 피드 탭 (design spec 2026-12-29 tech-feed-tab §4). Run against a local production server built and
// started with SITE_ACCESS_HASH = sha256("insight-local-ui-review"); every backend request is answered here.
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { fixtureFor } from "./marketExperience.fixtures.mjs";
import { AWAITING, LAST_VISIT, NOW, posts, sources, techFeed } from "./techFeed.fixtures.mjs";
import { capture, localBaseURL, newSmokeContext, noOverflow, noSmallText, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL();
const output = await outputDir("/tmp/insight-tech-feed-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const errors = [];
const results = [];
/** What the API answers next. A recorded visit moves its marker, as the server does. */
let feed;
let failure = false;
let failNextRecord = false;
let calls = [];
const visits = () => calls.filter((call) => call.path === "market-desk/tech/seen").map((call) => call.through);

async function answer(path, url, request) {
  const through = request.method() === "PUT" ? request.postDataJSON().through : undefined;
  calls.push({ method: request.method(), path, through });
  if (path === "market-desk/tech/seen") {
    if (failNextRecord) {
      failNextRecord = false;
      return { __status: 503, detail: "Synthetic failure" };
    }
    feed = { ...feed, seen_through: through };
    return { seen_through: through };
  }
  if (path === "market-desk/tech") return failure ? { __status: 503, detail: "Synthetic failure" } : feed;
  return fixtureFor(path, url.searchParams, "normal");
}

async function open(viewport, address, response) {
  feed = response;
  calls = [];
  const context = await newSmokeContext(browser, { baseURL, viewport, errors, answer });
  context.setDefaultTimeout(12000);
  await context.route("https://s3.tradingview.com/**", (route) => route.fulfill({ contentType: "application/javascript", body: "" }));
  await context.route("https://example.com/**", (route) => route.fulfill({ contentType: "text/html", body: "원문" }));
  const page = await context.newPage();
  // The clock starts at NOW and runs: a second read of the feed must carry a later time, as it does in use.
  await page.clock.install({ time: new Date(NOW) });
  await page.goto(address);
  return page;
}
async function check(name, callback) {
  await callback();
  results.push(name);
  console.log(`PASS ${name}`);
}

const DESKTOP = { width: 1440, height: 1000 };
const tabs = (page) => page.getByRole("navigation", { name: "뉴스 화면" });
const list = (page) => page.getByRole("region", { name: "테크 피드 목록" });
const rows = (page) => list(page).getByRole("listitem");
const row = (page, title) => rows(page).filter({ hasText: title });
const text = async (locator) => (await locator.innerText()).replace(/\s+/g, " ").trim();
const refocus = (page) => page.evaluate(() => window.dispatchEvent(new Event("focus")));

try {
  await check("The news page has two tabs, and the tech tab leaves the news unread", async () => {
    const page = await open(DESKTOP, "/home", techFeed());
    const menu = page.getByRole("region", { name: "매일 확인" });
    await menu.getByRole("link", { name: /^뉴스/ }).click();
    await page.getByRole("heading", { name: "뉴스", level: 1, exact: true }).waitFor();
    assert.deepEqual(await tabs(page).getByRole("link").allTextContents(), ["주요 뉴스", "테크 피드"]);
    assert.equal(await text(tabs(page).locator('[aria-current="page"]')), "주요 뉴스");
    await page.getByRole("region", { name: "뉴스 목록" }).getByText("최근 뉴스 5건").waitFor();
    assert.equal(calls.some((call) => call.path.startsWith("market-desk/tech")), false, "The news tab does not read the tech feed");
    calls = [];
    await tabs(page).getByRole("link", { name: "테크 피드" }).click();
    await page.waitForURL((url) => url.pathname === "/news" && url.searchParams.get("tab") === "tech");
    await rows(page).first().waitFor();
    assert.equal(await text(tabs(page).locator('[aria-current="page"]')), "테크 피드");
    assert.equal(await page.getByRole("region", { name: "뉴스 목록" }).count(), 0);
    await page.goBack();
    await page.getByRole("region", { name: "뉴스 목록" }).waitFor();
    await page.context().close();
    const direct = await open(DESKTOP, "/news?tab=tech", techFeed());
    await rows(direct).first().waitFor();
    await direct.waitForTimeout(500);
    assert.equal(calls.some((call) => call.path === "market-desk/news/seen"), false, "Reading tech posts is not reading the news");
    assert.equal(await direct.getByRole("region", { name: "매일 확인" }).getByLabel("새 뉴스 4개").count(), 1);
    await direct.context().close();
  });

  await check("Posts are listed by delivery with the publisher's own title, text and link", async () => {
    const page = await open(DESKTOP, "/news?tab=tech", techFeed());
    await rows(page).first().waitFor();
    assert.deepEqual(await rows(page).getByRole("link").allTextContents(), posts.map((post) => post.title));
    assert.deepEqual(await list(page).getByRole("heading", { level: 2 }).allTextContents(),
      ["오늘 · 12월 29일 화요일3건", "어제 · 12월 28일 월요일2건"]);
    // The time is when the feed delivered it; the publisher's date is added only when it is another day.
    assert.equal(await text(row(page, "Introducing")),
      "14:31 새 글 OpenAI Introducing a new open-weight model A smaller model that runs on a laptop.");
    assert.equal(await text(row(page, "coding agents")), "02:10 OpenAI 12월 28일 발행 How we monitor internal coding agents");
    const link = row(page, "카카오클라우드").getByRole("link");
    assert.equal(await link.getAttribute("href"), posts[1].url);
    assert.equal(await link.getAttribute("target"), "_blank");
    assert.match(await link.getAttribute("rel"), /noopener/);
    // Like a news row, the whole row is the target: a tap on the description opens the original too.
    const summary = await row(page, "카카오클라우드").locator("p").boundingBox();
    const [original] = await Promise.all([page.waitForEvent("popup"), page.mouse.click(summary.x + 5, summary.y + 5)]);
    await original.waitForURL(posts[1].url);
    await original.close();
    await list(page).getByText("최근 7일 5건").waitFor();
    assert.match(await text(list(page).locator("header")), /마지막 확인 12\. 29\. 14:45 KST$/);
    await noSmallText(page);
    await noOverflow(page);
    await capture(page, output, "desktop-tech");
    await page.context().close();
  });

  await check("What arrived after the last visit is marked, and the visit is recorded once through the newest post", async () => {
    const page = await open(DESKTOP, "/news?tab=tech", techFeed());
    await list(page).getByText("새 글 2건").waitFor();
    assert.deepEqual(await rows(page).filter({ has: page.getByText("새 글", { exact: true }) }).getByRole("link").allTextContents(),
      posts.slice(0, 2).map((post) => post.title));
    await page.waitForTimeout(500);
    assert.deepEqual(visits(), [posts[0].received_at], "Recorded through what was shown, not through the present");
    // A post that arrives while the tab is open is shown as new and recorded in its turn.
    const arrived = { ...posts[1], title: "방금 도착한 글", url: "https://example.com/arrived", received_at: "2026-12-29T14:49:00+09:00" };
    feed = { ...feed, items: [arrived, ...posts] };
    await refocus(page);
    await list(page).getByText("새 글 3건").waitFor();
    await page.waitForTimeout(500);
    assert.deepEqual(visits(), [posts[0].received_at, arrived.received_at]);
    await page.reload();
    await rows(page).first().waitFor();
    assert.equal(await list(page).getByText(/^새 글( \d+건)?$/).count(), 0, "A later visit starts with nothing new");
    await page.waitForTimeout(500);
    assert.equal(visits().length, 2);
    await page.context().close();
  });

  await check("A failed record is tried again at the next read, not in a loop", async () => {
    failNextRecord = true;
    const page = await open(DESKTOP, "/news?tab=tech", techFeed());
    await rows(page).first().waitFor();
    await page.waitForTimeout(800);
    assert.equal(visits().length, 1);
    await refocus(page);
    await page.waitForTimeout(800);
    assert.equal(visits().length, 2);
    assert.equal(feed.seen_through, posts[0].received_at);
    await page.context().close();
  });

  for (const [name, seen_through] of [["first", null], ["long ago", "2000-01-01T00:00:00+00:00"]]) {
    await check(`When every post is new (${name}) the count says so and no row is dotted`, async () => {
      const page = await open(DESKTOP, "/news?tab=tech", techFeed({ seen_through }));
      await list(page).getByText("새 글 5건").waitFor();
      assert.equal(await list(page).getByText("새 글", { exact: true }).count(), 0);
      await page.context().close();
    });
  }

  await check("A source chip keeps only its posts, and an emptied source falls back to everything", async () => {
    const page = await open(DESKTOP, "/news?tab=tech", techFeed());
    const chips = list(page).getByRole("group", { name: "테크 피드 소스" }).getByRole("button");
    await chips.first().waitFor();
    // Most posts first; a source without a post this week has no chip.
    assert.deepEqual(await chips.allTextContents(), ["전체 5", "GeekNews 2", "OpenAI 2", "토스 기술 블로그 1"]);
    await chips.filter({ hasText: "토스" }).click();
    assert.equal(await chips.filter({ hasText: "토스" }).getAttribute("aria-pressed"), "true");
    assert.deepEqual(await rows(page).getByRole("link").allTextContents(), [posts[4].title]);
    feed = { ...feed, items: posts.slice(0, 4) };
    await refocus(page);
    await list(page).getByText("최근 7일 4건").waitFor();
    assert.equal(await rows(page).count(), 4);
    await page.context().close();
  });

  await check("Stopped sources and a late collection are said on the screen", async () => {
    const page = await open(DESKTOP, "/news?tab=tech", techFeed());
    const notice = list(page).getByText("새 글을 받지 못하는 소스", { exact: false });
    await notice.waitFor();
    assert.equal(await text(notice), "새 글을 받지 못하는 소스: GitHub Engineering(12월 2일 02:32부터), 새로 등록한 블로그(아직 받은 적 없음)");
    await page.context().close();
    const late = await open(DESKTOP, "/news?tab=tech", techFeed({ state: "stale", sources: sources.map((s) => ({ ...s, stopped: false })) }));
    await list(late).getByText("갱신 지연 · 마지막 확인", { exact: false }).waitFor();
    assert.equal(await list(late).getByText("새 글을 받지 못하는 소스", { exact: false }).count(), 0);
    await late.context().close();
  });

  await check("Before the first publication, and after a failure, the tab says so and recovers", async () => {
    const page = await open(DESKTOP, "/news?tab=tech", AWAITING);
    await list(page).getByText("아직 받은 글이 없습니다.", { exact: false }).waitFor();
    assert.deepEqual(visits(), []);
    // The collector stopped more than a week ago: late, and nothing from the week.
    feed = techFeed({ state: "stale", items: [], checked_at: "2026-12-20T09:00:00+09:00" });
    await page.reload();
    await list(page).getByText("최근 7일 동안 받은 글이 없습니다.").waitFor();
    await list(page).getByText("갱신 지연 · 마지막 확인", { exact: false }).waitFor();
    failure = true;
    await page.reload();
    await list(page).getByText("테크 피드를 불러오지 못했습니다.", { exact: false }).waitFor();
    failure = false;
    feed = techFeed();
    await list(page).getByRole("button", { name: "다시 불러오기" }).click();
    await rows(page).first().waitFor();
    await page.context().close();
  });

  await check("Phones reach the tab from the bottom bar, and long words never widen the page", async () => {
    const page = await open({ width: 390, height: 844 }, "/home", techFeed());
    await page.locator("nav.fixed").getByRole("link", { name: /뉴스/ }).click();
    await tabs(page).getByRole("link", { name: "테크 피드" }).click();
    await rows(page).first().waitFor();
    const [time, title] = await Promise.all([row(page, "카카오클라우드").locator("time").boundingBox(),
      row(page, "카카오클라우드").getByRole("link").boundingBox()]);
    assert.ok(title.y >= time.y + time.height - 1 && title.x <= time.x + 1, "The title takes the full width under the time");
    const summary = await row(page, "Show GN").locator("p").boundingBox();
    assert.ok(summary.height < 50, "A long description is cut at two lines on a phone");
    await noOverflow(page);
    await noSmallText(page);
    await capture(page, output, "mobile-tech");
    await page.getByRole("button", { name: "라이트 모드로 전환", exact: true }).click();
    await capture(page, output, "mobile-tech-light");
    await page.setViewportSize({ width: 320, height: 740 });
    await noOverflow(page);
    await capture(page, output, "narrow-tech");
    await page.context().close();
  });

  assert.equal(LAST_VISIT < posts[1].received_at, true);
  assert.deepEqual(errors, [], "No uncaught browser errors");
  console.log(`\n${results.length} checks passed. Screens: ${output}`);
} finally {
  await browser.close();
}
