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

  await check("catalog lists implemented, not implemented and secondary groups", async () => {
    mode = "normal";
    await page.goto("/regime?section=models&region=kr");
    await visible(page, "구현 10개 · 구현하지 않음 4개 · 원문 확인 전 2개");
    assert.equal(await pressed(page.getByRole("button", { name: "국면 모델", exact: true })), "true");

    // Implemented models: cards with the strongest evidence tag, per-region state, status badge and a detail link.
    const cards = page.getByRole("list", { name: "구현된 모델" });
    assert.equal(await cards.getByRole("link").count(), 10);
    const lt = cards.getByRole("link", { name: /Lunde–Timmermann/ });
    assert.equal(await lt.getAttribute("href"), "/regime/models/lt_filter?region=kr");
    const ltText = await lt.innerText();
    assert.match(ltText, /충실도\s*F1\s*·\s*증거\s*원문\(사본\)/);
    assert.match(ltText, /한국[\s\S]*▼\s*약세[\s\S]*판정 2026-/);
    assert.match(ltText, /미국[\s\S]*판정 2026-/);
    const cgh = cards.getByRole("link", { name: /UP\/DOWN/ });
    assert.match(await cgh.innerText(), /증거\s*원문\(사본\)/, "Strongest of 2차 and 원문(사본)");
    const hmm = await cards.getByRole("link", { name: /Gaussian HMM/ }).innerText();
    assert.match(hmm, /입력 자료 없음/, "A non-ok unit shows its status label");
    const gauge = cards.getByRole("link", { name: /리스크오프 게이지/ });
    assert.equal(await gauge.getAttribute("href"), "/regime/models/insight_gauge?region=us", "US-only model links its region");
    const gaugeText = await gauge.innerText();
    assert.ok(!gaugeText.includes("한국"), "A region the model does not cover shows nothing");

    // Filters are component state (not the URL) and combine.
    const url = page.url();
    const evidence = page.getByRole("group", { name: "증거" });
    await evidence.getByRole("button", { name: "원문", exact: true }).click();
    assert.equal(await pressed(evidence.getByRole("button", { name: "원문", exact: true })), "true");
    assert.equal(await cards.getByRole("link").count(), 6);
    await page.getByRole("group", { name: "충실도" }).getByRole("button", { name: "F5" }).click();
    assert.equal(await cards.getByRole("link").count(), 2);
    await page.getByRole("group", { name: "질문" }).getByRole("button", { name: "금융 스트레스" }).click();
    assert.equal(await cards.getByRole("link").count(), 1);
    await page.getByRole("group", { name: "질문" }).getByRole("button", { name: "시장 국면" }).click();
    await page.getByText("조건에 맞는 모델이 없습니다").waitFor();
    assert.equal(page.url(), url, "Filter state stays out of the URL");
    for (const name of ["질문", "충실도", "증거"])
      await page.getByRole("group", { name }).getByRole("button", { name: "전체" }).click();
    assert.equal(await cards.getByRole("link").count(), 10);

    // §7.8 grouped tables and §7.9 table.
    for (const group of ["규칙 미공개", "모형 없음", "입력 전용·유료"])
      await page.getByRole("heading", { level: 3, name: new RegExp(group) }).waitFor();
    const reasons = page.getByRole("table", { name: /규칙 미공개/ });
    assert.ok((await reasons.getByRole("row").count()) >= 2);
    await reasons.getByText("J.P. Morgan Quant Macro Index").waitFor();
    // Row lines use the --border token. `edge` is a bare CSS variable, so an opacity variant (border-edge/60) builds no
    // rule and the line falls back to the bright default.
    const borderToken = await page.evaluate(() => {
      const probe = document.createElement("div");
      probe.style.borderColor = "var(--border)";
      document.body.append(probe);
      const color = getComputedStyle(probe).borderTopColor;
      probe.remove();
      return color;
    });
    assert.equal(await reasons.getByRole("row").nth(1).evaluate((row) => getComputedStyle(row).borderBottomColor),
      borderToken, "Catalog table rows draw the --border line");
    const secondary = page.getByRole("table", { name: "2차 자료로만 확인된 규칙" });
    await secondary.getByText("Citi US 주식 전략").waitFor();
    await secondary.getByText("원문 제목, 곡선의 만기 정의, 적중률 계산법").waitFor();
    assert.equal(await page.getByRole("list", { name: "2차 자료로만 확인된 규칙" }).isVisible(), false);
    await noOverflow(page);
    await capture(page, output, "regime-catalog-dark");
    await page.getByRole("button", { name: "라이트 모드로 전환" }).click();
    await capture(page, output, "regime-catalog-light");
    await page.getByRole("button", { name: "다크 모드로 전환" }).click();

    // US region follows ?region=.
    await page.getByRole("button", { name: "미국", exact: true }).click();
    await page.waitForURL((u) => u.searchParams.get("region") === "us");
    assert.equal(await cards.getByRole("link", { name: /Lunde–Timmermann/ }).getAttribute("href"), "/regime/models/lt_filter?region=us");

    // Empty, error and blank answers show a state, not a crash.
    for (const [fixture, text] of [["empty", "국면 모델 목록을 아직 만들지 않았습니다"], ["error", "국면 모델 목록을 불러오지 못했습니다"],
      ["blank", "국면 모델 목록을 아직 만들지 않았습니다"]]) {
      mode = fixture;
      await page.reload();
      await visible(page, text);
    }
    mode = "normal";

    // Narrow screens: cards and stacked secondary rows, no document scroll at 390 and 320 px.
    const mobile = await contextFor({ width: 390, height: 844 });
    const phone = await mobile.newPage();
    await phone.goto("/regime?section=models&region=kr");
    await visible(phone, "구현 10개 · 구현하지 않음 4개 · 원문 확인 전 2개");
    const stacked = phone.getByRole("list", { name: "2차 자료로만 확인된 규칙" });
    await stacked.waitFor();
    assert.equal(await phone.getByRole("table", { name: "2차 자료로만 확인된 규칙" }).count(), 0, "Rows stack on phones");
    await noOverflow(phone);
    await capture(phone, output, "regime-catalog-mobile-dark");
    await phone.setViewportSize({ width: 320, height: 740 });
    await noOverflow(phone);
    await capture(phone, output, "regime-catalog-320-dark");
    await phone.getByRole("button", { name: /라이트|밝은|light/i }).click();
    await noOverflow(phone);
    await capture(phone, output, "regime-catalog-320-light");
    await mobile.close();
  });

  /** /regimes/models/lt_filter/{part} requests seen so far (path + query). */
  const modelRequests = (part) =>
    requests.filter((request) => request.startsWith(`/api/backend/regimes/models/lt_filter/${part}?`));
  /** Plot box of the first chart grid in each scope — charts on one time axis share left and width. */
  const gridBox = (scope) =>
    scope.locator(".recharts-cartesian-grid").first().evaluate((element) => {
      const box = element.getBoundingClientRect();
      return { left: box.left, width: box.width };
    });
  /**
   * After a resize the charts re-measure their container (ResizeObserver → new svg width). Wait until every chart svg
   * matches its container — a full-page capture taken mid-relayout repeats the top of the page.
   */
  const chartsSettled = (target) =>
    target.waitForFunction(() => {
      const roots = [...document.querySelectorAll('[role="group"][aria-label*="국면 레인"], [data-indicator]')];
      const charts = roots.map((root) => [root, root.querySelector("svg.recharts-surface")]).filter(([, svg]) => svg);
      return charts.length > 0 &&
        charts.every(([root, svg]) => Math.abs(svg.getBoundingClientRect().width - root.getBoundingClientRect().width) < 1);
    });
  /** Clicks and returns the lt_filter series request the click sends. */
  const seriesAfter = async (target, click) => {
    const [request] = await Promise.all([
      target.waitForRequest((item) => item.url().includes("/api/backend/regimes/models/lt_filter/series?")),
      click(),
    ]);
    return new URL(request.url()).searchParams;
  };

  await check("model detail deep link with revised mode survives reload", async () => {
    mode = "normal";
    requests.length = 0;
    await page.goto("/regime/models/lt_filter?region=kr&mode=revised");
    await visible(page, "지금 데이터로 다시 그린 이력");
    const history = page.getByRole("group", { name: "이력 기준" });
    const revised = history.getByRole("button", { name: "사후", exact: true });
    const realtime = history.getByRole("button", { name: "실시간", exact: true });
    assert.equal(await pressed(revised), "true");
    assert.equal(await pressed(realtime), "false");

    // Head: name · institution (its year is not repeated), fidelity · evidence, the original, spec regions only.
    await page
      .getByRole("heading", { level: 1, name: "강세·약세 필터 (Lunde–Timmermann) · Lunde & Timmermann (2004, JBES)", exact: true })
      .waitFor();
    await page.getByText("F1 원형 재현", { exact: true }).waitFor();
    await page.getByText("증거 원문(사본)", { exact: true }).waitFor();
    const original = page.getByRole("link", { name: /2002-07-09 작업 논문판/ }).first();
    assert.equal(await original.getAttribute("rel"), "noopener noreferrer");
    assert.equal(await original.getAttribute("target"), "_blank");
    const regions = page.getByRole("group", { name: "모델 지역" });
    assert.equal(await regions.getByRole("button").count(), 2);
    assert.equal(await pressed(regions.getByRole("button", { name: "한국" })), "true");
    await page.getByText("갱신 일간 · 입력 KOSPI 일간 종가 2026-11-27까지").waitFor();
    assert.equal(await page.getByText(/^대체 · /).count(), 0, "F1 has no substitution line in the head");
    const toc = page.getByRole("navigation", { name: "모델 상세 목차" });
    assert.deepEqual(await toc.getByRole("link").evaluateAll((links) => links.map((link) => link.getAttribute("href"))),
      ["#regime-now", "#regime-change", "#regime-indicators", "#regime-results", "#regime-rules"]);

    // 01: symbol + label, score with unit and decimals, thresholds, decision date and reference period.
    const now = page.getByRole("region", { name: "지금 국면", exact: true });
    await now.getByText("마지막 실시간 판정은 약세입니다.").waitFor();
    assert.match(await now.innerText(), /▼\s*약세/);
    await now.getByText("약세 전환 -15.00% · 강세 전환 20.00%").waitFor();
    await now.getByText("2026-11-27 18:00 KST").waitFor();
    await now.getByText("시장 가격 — 사후 수정이 없는 값으로 판정").waitFor();

    // 02: both lanes under one axis; the series follows ?mode= and the 10-year window by default.
    const change = page.getByRole("region", { name: "국면의 변화", exact: true });
    const chart = change.getByRole("group", { name: /^KOSPI 가격과 실시간·사후 국면 레인/ });
    await chart.waitFor();
    const [series] = modelRequests("series");
    assert.match(series, /region=kr/);
    assert.match(series, /mode=revised/);
    assert.match(series, /from=\d{4}-\d{2}-\d{2}/);
    const periods = change.getByRole("group", { name: "기간" });
    assert.equal(await pressed(periods.getByRole("button", { name: "10년" })), "true");
    assert.equal(await change.getByText("시장 가격 모델이라 사후 수정이 없어 두 이력이 같습니다").count(), 0,
      "lt_filter backdates its revised history");

    // 03: one panel per indicator with its threshold line, on the chart's time axis (same plot left and width).
    const indicators = page.getByRole("region", { name: "판정 지표", exact: true });
    const panels = indicators.locator("[data-indicator]");
    await panels.first().locator(".recharts-cartesian-grid").waitFor();
    assert.deepEqual(await panels.evaluateAll((items) => items.map((item) => item.getAttribute("data-indicator"))),
      ["running_peak", "running_trough", "drawdown_pct", "rise_pct"]);
    await indicators.locator('[data-indicator="drawdown_pct"]').getByText("임계 약세 전환").waitFor();
    await indicators.locator('[data-indicator="rise_pct"]').getByText("임계 강세 전환").waitFor();
    const span = (await chart.getAttribute("aria-label")).match(/(\d{4}-\d{2}-\d{2})~(\d{4}-\d{2}-\d{2})$/);
    assert.equal(span[1], new URLSearchParams(series.split("?")[1]).get("from"), "The axis starts at the requested from");
    await indicators.getByText(`${span[1]} ~ ${span[2]}`, { exact: false }).waitFor();
    const [chartBox, panelBox] = await Promise.all([gridBox(chart), gridBox(panels.nth(2))]);
    assert.ok(Math.abs(chartBox.left - panelBox.left) < 1 && Math.abs(chartBox.width - panelBox.width) < 1,
      `Indicator panels share the chart's plot box (${JSON.stringify([chartBox, panelBox])})`);

    // Reload keeps the revised lane selected.
    await page.reload();
    await visible(page, "지금 데이터로 다시 그린 이력");
    assert.equal(await pressed(revised), "true");
    await chart.waitFor();

    // Toggle → ?mode=realtime and a realtime series; back restores revised.
    const realtimeQuery = await seriesAfter(page, () => realtime.click());
    assert.equal(realtimeQuery.get("mode"), "realtime");
    await page.waitForURL((url) => url.searchParams.get("mode") === "realtime");
    assert.equal(await pressed(realtime), "true");
    await chart.waitFor();
    await page.goBack();
    await page.waitForURL((url) => url.searchParams.get("mode") === "revised");
    assert.equal(await pressed(revised), "true");
    assert.equal(new URL(page.url()).searchParams.get("region"), "kr");
    await chart.waitFor();

    // Period chips change the requested window and the axis: 5년 sends a later from, 전체 sends none.
    const tenYears = new URLSearchParams(series.split("?")[1]).get("from");
    const fiveYears = (await seriesAfter(page, () => periods.getByRole("button", { name: "5년" }).click())).get("from");
    assert.ok(fiveYears > tenYears, `5년 (${fiveYears}) starts after 10년 (${tenYears})`);
    await change.getByRole("group", { name: new RegExp(`레인, ${fiveYears}~`) }).waitFor();
    assert.equal(await pressed(periods.getByRole("button", { name: "5년" })), "true");
    const everything = await seriesAfter(page, () => periods.getByRole("button", { name: "전체" }).click());
    assert.equal(everything.get("from"), null, "전체 sends no from");
    await change.getByText("5년 초과 구간은 주간 값", { exact: false }).waitFor();
    await chart.waitFor();

    // Region chips switch the unit and keep the mode.
    await regions.getByRole("button", { name: "미국" }).click();
    await page.waitForURL((url) => url.searchParams.get("region") === "us");
    await change.getByRole("group", { name: /^S&P 500 가격과 실시간·사후 국면 레인/ }).waitFor();
    assert.equal(new URL(page.url()).searchParams.get("mode"), "revised");
    await page.goBack();
    await page.waitForURL((url) => url.searchParams.get("region") === "kr");
    await chart.waitFor();

    // A TOC link scrolls to its section without a history entry of its own (a fragment entry has null state, which
    // Next ignores on popstate), so Back after a mode toggle still restores the mode.
    await page.goto("/regime/models/lt_filter?region=kr");
    await chart.waitFor();
    const entries = await page.evaluate(() => window.history.length);
    await toc.getByRole("link", { name: /국면의 변화/ }).click();
    await page.waitForFunction(() => window.location.hash === "#regime-change");
    assert.equal(await page.evaluate(() => window.history.length), entries, "A TOC link adds no history entry");
    assert.ok(await page.evaluate(() => {
      const top = document.getElementById("regime-change").getBoundingClientRect().top;
      return top >= 0 && top < 200;
    }), "The TOC link scrolls to its section");
    assert.equal((await seriesAfter(page, () => revised.click())).get("mode"), "revised");
    await page.waitForURL((url) => url.searchParams.get("mode") === "revised");
    await change.locator('[data-mode="revised"]').waitFor();
    await page.goBack();
    await page.waitForURL((url) => url.searchParams.get("mode") === null);
    assert.equal(await pressed(realtime), "true", "Back restores 실시간");
    await change.locator('[data-mode="realtime"]').waitFor();
    await change.getByText("실시간 — 각 판정일에 그날까지 공표된 값만으로 다시 판정한 이력입니다.", { exact: true }).waitFor();

    // A lag_rule model (insight_phase): the realtime note names the publication-lag rule and the hatch (RU16).
    await page.goto("/regime/models/insight_phase?region=us");
    await change.getByRole("group", { name: /^S&P 500 가격과 실시간·사후 국면 레인/ }).waitFor();
    assert.equal(await pressed(realtime), "true");
    await change.getByText(
      "실시간 — 판정일마다 발표 시차 규칙을 적용해 다시 판정한 이력입니다. 빗금 구간은 당시 공표값이 아니라 최신 수정값으로 재현했습니다.",
      { exact: true },
    ).waitFor();
    assert.equal(await change.getByText("실시간 — 각 판정일에 그날까지 공표된 값만으로 다시 판정한 이력입니다.").count(), 0);
    assert.ok((await change.locator("g[data-hatched]").count()) > 0, "lag_rule lanes are hatched");
    await page.goto("/regime/models/lt_filter?region=kr");
    await chart.waitFor();

    // 05: rule, state definitions, substitutions, limitations, sources with evidence and external links.
    const rules = page.getByRole("region", { name: "규칙과 한계", exact: true });
    await rules.getByText("최소 지속기간은 없다", { exact: false }).waitFor();
    const sources = rules.getByRole("list", { name: "출처" });
    assert.equal(await sources.getByRole("listitem").count(), 2);
    assert.match(await sources.innerText(), /2차[\s\S]*Duration Dependence[\s\S]*원문\(사본\)/);
    for (const link of await sources.getByRole("link").all()) {
      assert.equal(await link.getAttribute("rel"), "noopener noreferrer");
      assert.match(await link.getAttribute("href"), /^https:\/\//);
    }

    await noOverflow(page);
    await capture(page, output, "regime-detail-dark");
    await page.getByRole("button", { name: "라이트 모드로 전환" }).click();
    await capture(page, output, "regime-detail-light");
    await page.getByRole("button", { name: "다크 모드로 전환" }).click();

    // An unknown model is a 404: a plain empty state with a way back to the catalog.
    await page.goto("/regime/models/no_such_model?region=kr");
    await visible(page, "없는 모델입니다");
    assert.equal(await page.getByRole("link", { name: "국면 모델 목록" }).last().getAttribute("href"), "/regime?section=models");

    // Narrow screens: no document scroll at 390 and 320 px.
    const mobile = await contextFor({ width: 390, height: 844 });
    const phone = await mobile.newPage();
    await phone.goto("/regime/models/lt_filter?region=kr&mode=revised");
    await phone.getByRole("group", { name: /^KOSPI 가격과 실시간·사후 국면 레인/ }).waitFor();
    await phone.locator("[data-indicator] .recharts-cartesian-grid").first().waitFor();
    await chartsSettled(phone);
    await noOverflow(phone);
    await phone.setViewportSize({ width: 320, height: 740 });
    await chartsSettled(phone);
    await noOverflow(phone);
    await capture(phone, output, "regime-detail-320-dark");
    await phone.getByRole("button", { name: /라이트|밝은|light/i }).click();
    await noOverflow(phone);
    await capture(phone, output, "regime-detail-320-light");
    await mobile.close();
  });

  await check("result tabs load lazily and show unmeasured", async () => {
    mode = "normal";
    requests.length = 0;
    await page.goto("/regime/models/lt_filter?region=kr");
    const results = page.getByRole("region", { name: "결과", exact: true });
    await results.getByText("탭을 누르면 평가 결과를 불러옵니다", { exact: false }).waitFor();
    // Everything else has loaded (detail, series) and still no evaluation request.
    await page.getByRole("group", { name: /^KOSPI 가격과 실시간·사후 국면 레인/ }).waitFor();
    assert.ok(modelRequests("series").length >= 1);
    assert.equal(modelRequests("evaluation").length, 0, "No evaluation before a result tab opens");
    const tabs = results.getByRole("group", { name: "결과 항목" });
    assert.equal(await tabs.locator('[aria-pressed="true"]').count(), 0, "No tab is open on arrival");
    // The gate is closed: the E3 summary badge is the unmeasured one.
    assert.equal(await results.locator('[data-kind="unmeasured"]').innerText(), "누수 감사 전 — 미측정");

    await tabs.getByRole("button", { name: "국면별 이후 수익률(E2)" }).click();
    await results.getByText("미측정 — 누수 감사 전", { exact: true }).waitFor();
    assert.equal(modelRequests("evaluation").length, 1);
    assert.match(modelRequests("evaluation")[0], /region=kr/);
    // Only a short status line is live — a tab switch does not read the whole result body.
    assert.equal(await results.locator("#regime-results-panel").getAttribute("aria-live"), null);
    assert.equal(await results.locator("[aria-live]").count(), 1);
    await results.getByRole("status").filter({ hasText: "국면별 이후 수익률(E2) 결과를 표시했습니다" })
      .waitFor({ state: "attached" });
    await tabs.getByRole("button", { name: "신호 성적(E3)" }).click();
    await results.getByText("미측정 — 누수 감사 전", { exact: true }).waitFor();
    await tabs.getByRole("button", { name: "국면 통계(E1)" }).click();
    const stats = results.getByRole("table", { name: "상태별 시간 비중과 평균 지속" });
    await stats.waitFor();
    assert.match(await stats.innerText(), /▲\s*강세[\s\S]*▼\s*약세/);
    await results.getByRole("list", { name: "전이 확률" }).waitFor();
    await tabs.getByRole("button", { name: "재현 검증(E6)" }).click();
    await results.getByText("목표 없음", { exact: true }).waitFor();
    await results.getByText("원문은 US 자료만 다룬다 — KR 단위에는 대조할 원문 수치가 없다").waitFor();
    assert.equal(await pressed(tabs.getByRole("button", { name: "재현 검증(E6)" })), "true");
    assert.equal(modelRequests("evaluation").length, 1, "Every tab reads the one evaluation");

    // A model outside the market question has no E3 scoring: the summary line says so instead of a badge (RU17).
    await page.goto("/regime/models/insight_phase?region=us");
    await results.getByText("신호 성적: 시장 국면 모델에만 계산", { exact: true }).waitFor();
    assert.equal(await results.locator("[data-kind]").count(), 0, "No E3 badge for a non-market model");

    // The gate open (fixture mode measured): E2 table with the fixed entry note, a dimmed short-sample cell; E3 numbers.
    mode = "measured";
    await page.goto("/regime/models/lt_filter?region=us");
    await results.locator('[data-kind="measured"]').waitFor();
    await tabs.getByRole("button", { name: "국면별 이후 수익률(E2)" }).click();
    const e2 = results.getByRole("table", { name: "국면별 이후 수익률 — 상태 × 기간" });
    await e2.waitFor();
    assert.equal(await e2.getByRole("row").count(), 4, "Header, 강세, 약세, 전체");
    assert.equal(await e2.locator("[data-insufficient]").count(), 1);
    await e2.getByText("표본 부족").waitFor();
    await results.getByText("진입: 판정 다음 세션 종가 · 지수 가격수익률(배당 미포함) · 비용 미차감", { exact: true }).waitFor();
    await capture(page, output, "regime-detail-e2-dark");
    await tabs.getByRole("button", { name: "신호 성적(E3)" }).click();
    await results.getByText("4/4", { exact: true }).waitFor();
    assert.equal(await results.getByRole("table", { name: "사후 약세장별 포착" }).getByRole("row").count(), 5);
    await tabs.getByRole("button", { name: "재현 검증(E6)" }).click();
    await results.getByText("정성 비교", { exact: true }).waitFor();
    await results.getByText("필터 · 20-15 · 강세 구간 수").waitFor();

    // Narrow screens: the E2 table becomes per-state cards without document scroll.
    const mobile = await contextFor({ width: 320, height: 740 });
    const phone = await mobile.newPage();
    await phone.goto("/regime/models/lt_filter?region=us");
    const phoneResults = phone.getByRole("region", { name: "결과", exact: true });
    await phoneResults.getByRole("button", { name: "국면별 이후 수익률(E2)" }).click();
    await phoneResults.getByRole("list", { name: "국면별 이후 수익률" }).waitFor();
    assert.equal(await phoneResults.getByRole("table").count(), 0, "Cards on phones");
    await chartsSettled(phone);
    await noOverflow(phone);
    await capture(phone, output, "regime-detail-e2-320-dark");
    await mobile.close();
    mode = "normal";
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
