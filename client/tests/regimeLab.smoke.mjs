import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { fixtureFor } from "./regimeLab.fixtures.mjs";
import { capture, localBaseURL, newSmokeContext, noOverflow, outputDir, visible } from "./smokeKit.mjs";

// Regime lab screens (/regime 국면 종합 · 국면 모델 · 모델 상세) against synthetic /regimes fixtures.
// Start a local Next server with SITE_ACCESS_HASH = SHA256('insight-local-ui-review'); no production data is used.
const baseURL = localBaseURL();
const output = await outputDir("/tmp/insight-regime-lab-review");
const browser = await chromium.launch({
  channel: process.env.UI_BROWSER_CHANNEL || "chrome",
  headless: true,
});
const results = [];
const errors = [];
const requests = [];
// Fixture mode for /regimes paths: normal · empty · stale · error · blank (regimeLab.fixtures.mjs).
let mode = "normal";

function contextFor(viewport) {
  return newSmokeContext(browser, {
    baseURL,
    viewport,
    errors,
    answer: (path, url) => {
      requests.push(url.pathname + url.search);
      return fixtureFor(path, url.searchParams, mode);
    },
  });
}
async function check(name, callback) {
  await callback();
  results.push(name);
  console.log(`PASS ${name}`);
}
const pressed = (locator) => locator.getAttribute("aria-pressed");
/** Computed SVG fill — a token class missing from the build leaves the default black. */
const fillOf = (locator) => locator.evaluate((element) => getComputedStyle(element).fill);
/** Whether the element's centre is really painted — not clipped by an ancestor or covered (unlike Playwright's visible). */
const onScreen = (locator) =>
  locator.evaluate((element) => {
    const box = element.getBoundingClientRect();
    const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    return hit !== null && element.contains(hit);
  });
/** Viewport clip around the given boxes, for a screenshot of an open popover (a full-page shot would close it). */
function around(boxes, pad = 12) {
  const x = Math.max(0, Math.min(...boxes.map((box) => box.x)) - pad);
  const y = Math.max(0, Math.min(...boxes.map((box) => box.y)) - pad);
  const right = Math.max(...boxes.map((box) => box.x + box.width)) + pad;
  const bottom = Math.max(...boxes.map((box) => box.y + box.height)) + pad;
  return { x, y, width: right - x, height: bottom - y };
}

try {
  const desktop = await contextFor({ width: 1440, height: 1000 });
  const page = await desktop.newPage();

  await check("synthesis renders summary, board and map", async () => {
    mode = "normal";
    await page.goto("/regime?section=phase&region=kr");
    await visible(page, "시장 국면 모델 7개 가운데 3개가 약세");
    assert.equal(await pressed(page.getByRole("button", { name: "국면 종합", exact: true })), "true");
    assert.equal(await pressed(page.getByRole("button", { name: "한국", exact: true })), "true");

    // S1: one tile per question on the board, backend counts verbatim, exclusions with observational reasons.
    const summary = page.getByRole("group", { name: "질문별 요약" });
    await summary.getByText("강세 3 · 불확실 1 · 약세 3 / 7").waitFor();
    await summary.getByText("기준 2026-11-27").waitFor();
    assert.equal(await summary.locator(".metric-tile").count(), 1);
    await summary.getByText("집계 제외 1개").waitFor();

    // S2: the desktop table groups rows by question; a row links to the model detail.
    const board = page.getByRole("region", { name: "국면 보드" });
    const row = board.getByRole("row").filter({ hasText: "Lunde–Timmermann" });
    await row.waitFor();
    assert.equal(await row.getByRole("link").getAttribute("href"), "/regime/models/lt_filter?region=kr");
    assert.match(await row.innerText(), /▼\s*약세/);
    const lagRule = board.getByRole("row").filter({ hasText: "시계열 모멘텀" });
    await lagRule.getByText("최신 수정값 재현").waitFor();
    assert.equal(await lagRule.locator(".regime-hatch").count(), 1);
    assert.equal(await board.locator('[data-kind="unmeasured"]').first().innerText(), "누수 감사 전 — 미측정");
    assert.equal(await board.getByRole("list").count(), 0, "Cards are for narrow screens");

    // S3: question control limited to the board, scrollable SVG grid with per-cell titles and official shading.
    const map = page.getByRole("region", { name: "국면 지도" });
    const scroller = map.locator("[data-pull-refresh-ignore]");
    await scroller.waitFor();
    assert.match(await scroller.getAttribute("class"), /overflow-x-auto/);
    assert.equal(await map.locator(".segmented-control button").count(), 1);
    assert.equal(await pressed(map.getByRole("button", { name: "시장 국면" })), "true");
    await map.getByRole("img", { name: "시장 국면 국면 지도, 2001-01~2026-10, 모델 8개" }).waitFor();
    const titles = await map.locator("svg rect > title").allTextContents();
    assert.ok(titles.includes("강세·약세 필터 (Lunde–Timmermann) 2026-10 약세"));
    assert.ok(titles.includes("공식 침체 2008-01~2009-02") && titles.includes("약세장 2026-08~진행 중"));
    const [calm, strong] = await Promise.all(
      ["regime-level-0", "regime-level-2"].map((name) => fillOf(map.locator(`svg rect.${name}`).first())),
    );
    assert.ok(calm !== strong && ![calm, strong].includes("rgb(0, 0, 0)"), "State token classes reach the build");
    await map.getByText("약세장", { exact: true }).waitFor();
    await capture(page, output, "regime-synthesis-dark");
    await page.getByRole("button", { name: "라이트 모드로 전환" }).click();
    await capture(page, output, "regime-synthesis-light");
    await page.getByRole("button", { name: "다크 모드로 전환" }).click();

    // Exclusion reasons (stale: two exclusions) open outside the strip, upward and downward, in both themes.
    mode = "stale";
    await page.reload();
    await summary.getByText("집계 제외 2개").waitFor();
    const reasons = summary.getByRole("button", { name: "지표 설명" });
    const tooltip = page.getByRole("tooltip");
    for (const theme of ["dark", "light"]) {
      // InfoTip opens downward when its trigger is within 260 px of the viewport top.
      for (const [direction, top] of [["up", 480], ["down", 140]]) {
        await reasons.evaluate(
          (element, y) => window.scrollBy({ top: element.getBoundingClientRect().top - y, behavior: "instant" }),
          top,
        );
        await reasons.hover();
        const firstReason = tooltip.getByText("입력 자료 없음");
        await firstReason.waitFor();
        const [tip, trigger, strip] = await Promise.all([
          tooltip.boundingBox(),
          reasons.boundingBox(),
          summary.boundingBox(),
        ]);
        assert.ok(
          direction === "up" ? tip.y + tip.height <= trigger.y + 1 : tip.y >= trigger.y + trigger.height - 1,
          `The reasons open ${direction}`,
        );
        assert.ok(await onScreen(tooltip.getByText("집계에서 뺀 모델")), `Reasons title shown (${direction}, ${theme})`);
        assert.ok(await onScreen(firstReason), `First reason shown (${direction}, ${theme})`);
        await page.screenshot({
          path: `${output}/regime-summary-exclusions-${direction}-${theme}.png`,
          clip: around([tip, strip]),
        });
        await page.mouse.move(0, 0);
        await tooltip.waitFor({ state: "detached" });
      }
      await page.getByRole("button", { name: theme === "dark" ? "라이트 모드로 전환" : "다크 모드로 전환" }).click();
    }
    mode = "normal";

    // US board: financial stress and growth–inflation tiles, symbols in wide cells, no bear-market chronology.
    await page.getByRole("button", { name: "미국", exact: true }).click();
    await page.waitForURL((url) => url.searchParams.get("region") === "us");
    await visible(page, "시장 국면 모델 8개 가운데 2개가 약세");
    await summary.getByText("높음 0 / 1").waitFor();
    assert.equal(await summary.locator(".metric-tile").count(), 3);
    await summary.getByText("리플레이션").waitFor();
    assert.equal(await map.locator(".segmented-control button").count(), 3);
    await map.getByRole("button", { name: "금융 스트레스" }).click();
    await map.getByRole("img", { name: "금융 스트레스 국면 지도, 2023-01~2026-10, 모델 1개" }).waitFor();
    assert.ok((await map.locator("svg text").allTextContents()).includes("◐"), "Wide cells carry the symbol");
    await map.getByText("약세장 연표를 만들 지수 자료가 없어 음영을 그리지 않았습니다").waitFor();
    await capture(page, output, "regime-synthesis-us-dark");

    // Narrow screens: question cards instead of the table; only the map scrolls sideways.
    const mobile = await contextFor({ width: 390, height: 844 });
    const phone = await mobile.newPage();
    await phone.goto("/regime?section=phase&region=kr");
    const cards = phone.getByRole("list", { name: "시장 국면 모델" });
    const card = cards.getByRole("link", { name: /Lunde–Timmermann/ });
    await card.waitFor();
    assert.equal(await card.getAttribute("href"), "/regime/models/lt_filter?region=kr");
    assert.equal(await phone.getByRole("region", { name: "국면 보드" }).getByRole("table").count(), 0);
    const phoneMap = phone.getByRole("region", { name: "국면 지도" }).locator("[data-pull-refresh-ignore]");
    await phoneMap.locator("svg").waitFor();
    assert.ok(await phoneMap.evaluate((element) => element.scrollWidth > element.clientWidth));
    await noOverflow(phone);
    await capture(phone, output, "regime-synthesis-mobile-dark");
    await phone.getByRole("button", { name: /라이트|밝은|light/i }).click();
    await capture(phone, output, "regime-synthesis-mobile-light");
    await phone.setViewportSize({ width: 320, height: 740 });
    await noOverflow(phone);
    await mobile.close();
  });

  assert.deepEqual(errors, [], "No uncaught browser errors");
  await writeFile(
    `${output}/results.json`,
    JSON.stringify({ syntheticFixtures: true, passed: results, browserErrors: errors }, null, 2),
  );
  console.log(`${results.length} checks passed. Screenshots: ${output}`);
} finally {
  await browser.close();
}
