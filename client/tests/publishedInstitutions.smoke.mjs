import assert from "node:assert/strict";
import { chromium } from "playwright";

const baseURL = "https://insight-invest-ten.vercel.app";
assert.ok(process.env.SITE_ACCESS_CODE, "A site login is required");

const browser = await chromium.launch();
try {
  const context = await browser.newContext({
    baseURL,
    serviceWorkers: "block",
    viewport: { width: 1440, height: 900 },
  });
  const login = await context.request.post("/api/auth/login", {
    data: { accessCode: process.env.SITE_ACCESS_CODE },
    maxRedirects: 0,
  });
  assert.equal(login.status(), 200, "Site login failed");
  assert.equal((await login.json()).authenticated, true);

  const page = await context.newPage();
  async function read(url, route, testId) {
    const [response, navigation] = await Promise.all([
      page.waitForResponse(
        (res) => decodeURIComponent(new URL(res.url()).pathname) === `/api/backend/institutions/${route}`,
        { timeout: 110_000 },
      ),
      page.goto(url, { waitUntil: "domcontentloaded" }),
    ]);
    assert.equal(navigation.status(), 200);
    assert.equal(response.status(), 200, `The screen could not read ${route}`);
    const data = await response.json();
    assert.ok(["ready", "updating"].includes(data.state), `The publisher has no snapshot for ${route}`);
    await page.getByTestId(testId).waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    return data;
  }

  const overview = await read("/institutions/overview", "overview", "institutions-overview");
  await page.getByRole("heading", { name: "기관별 최신 입장" }).waitFor();
  await page.getByRole("heading", { name: "이번 주 바뀐 것" }).waitFor();
  const topic = overview.topics.find((item) => item.points.length > 0);
  assert.ok(topic, "No accepted representative views reached the overview");

  const point = topic.points[0];
  const distributionLabel = `${topic.name}의 기관별 입장 분포`;
  const distribution = page.getByLabel(distributionLabel, { exact: true });
  const dot = distribution.getByRole("button").first();
  await dot.hover();
  const tooltip = distribution.getByRole("tooltip");
  await tooltip.getByText(point.doc.firm, { exact: true }).waitFor();
  await tooltip.getByText(point.stance, { exact: true }).waitFor();
  assert.equal(await tooltip.locator("time").getAttribute("datetime"), point.doc.date);
  await page.mouse.move(1, 1);
  await tooltip.waitFor({ state: "hidden" });
  await page.keyboard.press("Tab");
  await dot.focus();
  await tooltip.waitFor();
  await dot.press("Enter");
  const sourceLink = distribution.getByRole("link", { name: "자료 열기" });
  await sourceLink.waitFor();
  assert.ok(await sourceLink.evaluate((element) => element === document.activeElement));
  await page.keyboard.press("Escape");
  await sourceLink.waitFor({ state: "hidden" });
  assert.equal(await dot.getAttribute("aria-expanded"), "false");

  const touchContext = await browser.newContext({
    baseURL,
    storageState: await context.storageState(),
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
    serviceWorkers: "block",
  });
  const phone = await touchContext.newPage();
  await phone.goto("/institutions/overview", { waitUntil: "domcontentloaded" });
  const phoneDistribution = phone.getByLabel(distributionLabel, { exact: true });
  const phoneDot = phoneDistribution.getByRole("button").first();
  await phoneDot.tap();
  await phoneDistribution.getByText(point.doc.firm, { exact: true }).waitFor();
  assert.equal(new URL(phone.url()).pathname, "/institutions/overview");
  const phoneSource = phoneDistribution.getByRole("link", { name: "자료 열기" });
  assert.equal(await phoneSource.getAttribute("href"), `/institutions/docs/${point.doc.doc_id}`);
  assert.equal(await phoneDot.getAttribute("aria-expanded"), "true");
  assert.ok(await phone.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  await phoneDot.tap();
  await phoneSource.waitFor({ state: "hidden" });
  await touchContext.close();

  await page.setViewportSize({ width: 390, height: 844 });
  const detail = await read(`/institutions/topics?topic=${topic.id}`, `topics/${topic.id}`, "institutions-topic-detail");
  assert.ok(detail.views.length > 0);
  const evidence = page.getByTestId("institutions-topic-detail").locator("details").first();
  await evidence.locator("summary").click();
  await evidence.locator("blockquote").first().waitFor();
  assert.match(await evidence.getByRole("link").first().getAttribute("href"), /^\/institutions\/docs\/[0-9a-f]{64}$/);

  const firm = topic.points[0].doc.firm;
  const institution = await read(`/institutions/firms?firm=${encodeURIComponent(firm)}`, `firms/${firm}`, "institutions-firm-detail");
  assert.equal(institution.name, firm);
  await page.getByRole("heading", { name: firm, exact: true }).waitFor();

  const forecasts = await read("/institutions/forecasts?variable=us_core_pce", "forecasts", "institutions-forecasts");
  assert.equal(await page.getByLabel("전망 변수").inputValue(), "us_core_pce");
  assert.ok(forecasts.groups.length > 0, "No comparable Core PCE forecast reached the screen");
  for (const group of forecasts.groups) {
    assert.ok(group.items.every((f) => f.period === group.period && f.basis === group.basis && f.unit === group.unit));
  }

  console.log(JSON.stringify({
    topics: overview.topics.length,
    representative_views: overview.topics.reduce((count, item) => count + item.points.length, 0),
    topic_sources: detail.views.length,
    institution_series: institution.series.length,
    core_pce_groups: forecasts.groups.length,
    point_preview: ["mouse", "keyboard", "touch"],
  }));
} finally {
  await browser.close();
}
