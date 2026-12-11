import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { MODELS, fixtureFor } from "./regimeLab.fixtures.mjs";
import { capture, localBaseURL, newSmokeContext, noAsciiMinus, noOverflow, noSmallText, outputDir, visible } from "./smokeKit.mjs";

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
/** Backend requests seen (path + query) — the lazy-loading and region-fallback checks count them. */
const requests = [];
/** Screenshots written to the output directory. */
const captures = [];
// Fixture mode for /regimes paths: normal · measured · empty · stale · us_input_missing · error · blank
// (regimeLab.fixtures.mjs).
let mode = "normal";
/**
 * Answer for chosen paths in one step (`{}` or a 503 for one endpoint while the rest follow `mode`), called with the path
 * and the query; undefined → fixture.
 */
let override = null;

function contextFor(viewport) {
  return newSmokeContext(browser, {
    baseURL,
    viewport,
    errors,
    answer: (path, url) => {
      requests.push(url.pathname + url.search);
      return override?.(path, url.searchParams) ?? fixtureFor(path, url.searchParams, mode);
    },
  });
}
async function check(name, callback) {
  await callback();
  results.push(name);
  console.log(`PASS ${name}`);
}

const BOTTOM_NAV = ["브리핑", "공모주", "뉴스", "한국 시장", "경제"];
const UNMEASURED_LINE = "미측정 — 누수 감사 전";
const WEEKLY_NOTE = "5년 초과 구간은 주간 값";
// Notes beside the history toggle: the same-history note (RU13) and the realtime note (RU16), by vintage quality.
const SAME_MARKET = "시장 가격 모델이라 사후 수정이 없어 두 이력이 같습니다";
const SAME_LAG_RULE = "당시 공표값이 없어 최신 수정값으로 재현한 모델이라 두 이력이 같습니다";
const REALTIME_MARKET = "실시간 — 각 판정일에 그날까지 공표된 값만으로 다시 판정한 이력입니다.";
const REALTIME_LAG_RULE =
  "실시간 — 판정일마다 발표 시차 규칙을 적용해 다시 판정한 이력입니다. 빗금 구간은 당시 공표값이 아니라 최신 수정값으로 재현했습니다.";
const LT_SERIES = "regimes/models/lt_filter/series";
const UNCONFIRMED = "미확정 — 다음 자료로 바뀔 수 있음";
const SYNTHETIC_FAILURE = { __status: 503, detail: "Synthetic failure" };

const pressed = (locator) => locator.getAttribute("aria-pressed");
const queryOf = (page) => new URL(page.url()).searchParams;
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
async function shot(target, name) {
  await capture(target, output, name);
  captures.push(`${name}.png`);
}
const themeOf = (target) =>
  target.evaluate(() => (document.documentElement.classList.contains("light") ? "light" : "dark"));
/**
 * Switches the theme with the header toggle (its name is the target theme). Waits for <html> to take the class and for
 * the page background to finish its colour transition to the new --canvas, so a capture right after shows one theme.
 */
async function setTheme(target, theme) {
  if ((await themeOf(target)) === theme) return;
  const name = theme === "light" ? "라이트 모드로 전환" : "다크 모드로 전환";
  await target.getByRole("button", { name, exact: true }).click();
  await target.waitForFunction((next) => {
    if (!document.documentElement.classList.contains(next)) return false;
    const probe = document.createElement("div");
    probe.style.backgroundColor = "var(--canvas)";
    document.body.append(probe);
    const canvas = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return getComputedStyle(document.body).backgroundColor === canvas;
  }, theme);
}
/** /regimes/models/{id}/{part} requests seen so far (path + query). */
const modelRequests = (id, part) =>
  requests.filter((request) => request.startsWith(`/api/backend/regimes/models/${id}/${part}?`));
const regionOf = (request) => new URLSearchParams(request.split("?")[1]).get("region");
/** Plot box of the first chart grid in each scope — charts on one time axis share left and width. */
const gridBox = (scope) =>
  scope.locator(".recharts-cartesian-grid").first().evaluate((element) => {
    const box = element.getBoundingClientRect();
    return { left: box.left, width: box.width };
  });
/**
 * After a load or a resize the charts measure their container (ResizeObserver → new svg width). Wait until every chart
 * svg matches its container — a full-page capture taken mid-relayout repeats the top of the page.
 */
const chartsSettled = (target) =>
  target.waitForFunction(() => {
    const roots = [...document.querySelectorAll('[role="group"][aria-label*="국면 레인"], [data-indicator]')];
    const charts = roots.map((root) => [root, root.querySelector("svg.recharts-surface")]).filter(([, svg]) => svg);
    return charts.length > 0 &&
      charts.every(([root, svg]) => Math.abs(svg.getBoundingClientRect().width - root.getBoundingClientRect().width) < 1);
  });
/**
 * The lt_filter series with its last revised lane flagged `unconfirmed` — the flag ps_dating and dd_proietti put on the
 * end of their revised history (a turning point may still appear). lt_filter never sets it; its series only carries it.
 */
function withUnconfirmedTail(series) {
  const revised = series.lanes.revised.map((lane, i, all) =>
    (i === all.length - 1 ? { ...lane, flags: [...lane.flags, "unconfirmed"] } : lane));
  return { ...series, lanes: { ...series.lanes, revised } };
}
/** Which lane of the regime chart is marked as the selected history, and the drawn opacity of each lane. */
const laneState = (scope) =>
  scope.locator("[data-lane]").evaluateAll((lanes) => Object.fromEntries(lanes.map((lane) => [
    lane.getAttribute("data-lane"),
    { selected: lane.getAttribute("data-selected"), opacity: Number(getComputedStyle(lane.querySelector("g.regime-lane")).opacity),
      cells: lane.querySelectorAll("g[data-state]").length, marked: lane.textContent.includes("선택") },
  ])));
/** Clicks and returns the query of the lt_filter series request the click sends. */
const seriesAfter = async (target, click) => {
  const [request] = await Promise.all([
    target.waitForRequest((item) => item.url().includes(`/api/backend/${LT_SERIES}?`)),
    click(),
  ]);
  return new URL(request.url()).searchParams;
};
/** The phone bottom navigation keeps its five labels (digits are unread badges), with 경제 current on every regime page. */
async function bottomNav(target) {
  const nav = target.getByRole("navigation", { name: "주요 탐색" });
  const labels = await nav.getByRole("link").allTextContents();
  assert.deepEqual(labels.map((text) => text.replace(/\d/g, "").trim()), BOTTOM_NAV);
  assert.equal(await nav.getByRole("link", { name: "경제", exact: true }).getAttribute("aria-current"), "page");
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
    await noSmallText(page);
    await noAsciiMinus(page);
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
    await shot(page, "regime-synthesis-us-dark");
  });

  await check("every US unit without input reads as one empty state with its reasons", async () => {
    // The production state before the US index backfill: every US unit is input_missing, so the US board has no rows and
    // counts nothing. The home and insight links open /regime?section=phase, whose region is us by default.
    mode = "us_input_missing";
    const usModels = Object.entries(MODELS).filter(([, model]) => model.regions.includes("US"));
    for (const [width, height] of [[1440, 1000], [320, 740]]) {
      const context = await contextFor({ width, height });
      const target = await context.newPage();
      requests.length = 0;
      await target.goto("/regime?section=phase");
      const empty = target.getByRole("region", { name: "미국 국면 판정이 아직 없습니다" });
      await empty.waitFor();
      // The reasons grouped under their status label, every excluded model by its catalog name — never by id.
      const group = empty.getByRole("listitem").filter({ hasText: "입력 자료 없음" });
      await group.getByText("판정에 쓰는 입력 자료가 아직 없습니다", { exact: false }).waitFor();
      await group.getByText(`모델 ${usModels.length}개`, { exact: false }).waitFor();
      for (const [, model] of usModels) await group.getByText(model.name_ko, { exact: true }).waitFor();
      const text = await empty.innerText();
      for (const [id] of usModels) assert.ok(!text.includes(id), `${id} reads by name`);
      assert.ok(requests.some((request) => request.startsWith("/api/backend/regimes/catalog")), "Names come from the catalog");
      // Nothing that reads as a count or a cause it does not have: no "0개 가운데" headline, no zero tiles, no board
      // hint, no exclusion popover (the reasons are inline), and the collapsed map is not even asked for.
      assert.equal(await target.getByText(/시장 국면 모델 \d+개 가운데/).count(), 0, "No headline without counted models");
      assert.equal(await target.getByRole("group", { name: "질문별 요약" }).count(), 0, "No zero tiles");
      assert.equal(await target.getByRole("region", { name: "국면 보드" }).count(), 0, "The board collapses");
      assert.equal(await target.getByRole("region", { name: "국면 지도" }).count(), 0, "The map collapses");
      assert.equal(await target.getByRole("button", { name: /집계 제외/ }).count(), 0, "No exclusion popover");
      assert.ok(!requests.some((request) => request.startsWith("/api/backend/regimes/map")), "No map request");
      // The Insight models below the lab still render.
      await target.getByRole("heading", { name: "경기는 어디쯤이고, 시장은 위험을 얼마나 경계하나?" }).waitFor();
      await noOverflow(target);
      await shot(target, `regime-synthesis-us-input-missing-${width}-dark`);
      await context.close();
    }

    // KR still counts its models; the one without a row (jpm_hmm, input_missing) is named in the exclusion popover by its
    // catalog name, behind a trigger that says what it opens.
    await page.goto("/regime?section=phase&region=kr");
    await visible(page, "시장 국면 모델 7개 가운데 3개가 약세");
    const reasons = page.getByRole("group", { name: "질문별 요약" }).getByRole("button", { name: "시장 국면 집계 제외 사유" });
    await reasons.hover();
    const tooltip = page.getByRole("tooltip");
    const name = tooltip.getByText(MODELS.jpm_hmm.name_ko, { exact: true });
    await name.waitFor();
    assert.ok(await onScreen(name), "The excluded model's name is painted");
    assert.ok(!(await tooltip.innerText()).includes("jpm_hmm"), "No raw id in the popover");
    await page.mouse.move(0, 0);
    await tooltip.waitFor({ state: "detached" });
    mode = "normal";
  });

  await check("region and section are shareable and back works", async () => {
    mode = "normal";
    const button = (name) => page.getByRole("button", { name, exact: true });
    await page.goto("/regime?section=phase&region=kr");
    await visible(page, "시장 국면 모델 7개 가운데 3개가 약세");

    // The region chip writes ?region= and keeps the section; the section button writes ?section= and keeps the region.
    await button("미국").click();
    await page.waitForURL((url) => url.searchParams.get("region") === "us");
    assert.equal(queryOf(page).get("section"), "phase");
    await visible(page, "시장 국면 모델 8개 가운데 2개가 약세");
    await button("국면 모델").click();
    await page.waitForURL((url) => url.searchParams.get("section") === "models");
    assert.equal(queryOf(page).get("region"), "us");
    await visible(page, "구현 10개 · 구현하지 않음 4개 · 원문 확인 전 2개");
    assert.equal(await pressed(button("국면 모델")), "true");
    assert.equal(await pressed(button("미국")), "true");

    // Back walks the same steps: section=phase (still US), then region=kr; forward returns to US.
    await page.goBack();
    await page.waitForURL((url) => url.searchParams.get("section") === "phase");
    assert.equal(queryOf(page).get("region"), "us");
    assert.equal(await pressed(button("국면 종합")), "true");
    await visible(page, "시장 국면 모델 8개 가운데 2개가 약세");
    await page.goBack();
    await page.waitForURL((url) => url.searchParams.get("region") === "kr");
    assert.equal(await pressed(button("한국")), "true");
    await visible(page, "시장 국면 모델 7개 가운데 3개가 약세");
    await page.goForward();
    await page.waitForURL((url) => url.searchParams.get("region") === "us");
    await visible(page, "시장 국면 모델 8개 가운데 2개가 약세");

    // Shareable: the URL opened in a new tab shows the same section and region.
    const shared = await desktop.newPage();
    await shared.goto("/regime?section=models&region=us");
    await visible(shared, "구현 10개 · 구현하지 않음 4개 · 원문 확인 전 2개");
    assert.equal(await pressed(shared.getByRole("button", { name: "국면 모델", exact: true })), "true");
    assert.equal(await pressed(shared.getByRole("button", { name: "미국", exact: true })), "true");
    const sharedCard = shared.getByRole("list", { name: "구현된 모델" }).getByRole("link", { name: /Lunde–Timmermann/ });
    assert.equal(await sharedCard.getAttribute("href"), "/regime/models/lt_filter?region=us");
    assert.match(await sharedCard.innerText(), /Lunde & Timmermann \(2004, JBES\)/, "The catalog shows the detail's spec");
    await shared.close();

    // A board row opens its model in the board's region and the detail tells the same story (since date, E3 badge kind);
    // Back returns to the board with its query.
    await page.goto("/regime?section=phase&region=kr");
    const row = page.getByRole("region", { name: "국면 보드" }).getByRole("row").filter({ hasText: "Lunde–Timmermann" });
    await row.waitFor();
    const since = (await row.innerText()).match(/(\d{4}-\d{2}-\d{2})부터/)?.[1];
    assert.ok(since, "The board row shows when its state began");
    const kind = await row.locator("[data-kind]").getAttribute("data-kind");
    await row.getByRole("link").click();
    await page.waitForURL((url) => url.pathname === "/regime/models/lt_filter" && url.searchParams.get("region") === "kr");
    const now = page.getByRole("region", { name: "지금 국면", exact: true });
    await now.getByText("마지막 실시간 판정은 약세입니다.").waitFor();
    assert.match(await now.innerText(), new RegExp(`이 상태가 시작된 판정일\\s*${since} · 이전 강세`));
    const results = page.getByRole("region", { name: "결과", exact: true });
    assert.equal(await results.locator("[data-kind]").getAttribute("data-kind"), kind, "One E3 badge story on both pages");
    await page.goBack();
    await page.waitForURL((url) => url.pathname === "/regime" && url.searchParams.get("section") === "phase");
    assert.equal(queryOf(page).get("region"), "kr");
    await visible(page, "시장 국면 모델 7개 가운데 3개가 약세");
  });

  await check("catalog lists implemented, not implemented and secondary groups", async () => {
    mode = "normal";
    await page.goto("/regime?section=models&region=kr");
    await visible(page, "구현 10개 · 구현하지 않음 4개 · 원문 확인 전 2개");
    assert.equal(await pressed(page.getByRole("button", { name: "국면 모델", exact: true })), "true");
    const regionChips = page.getByRole("group", { name: "국면 지역" });
    assert.equal(await pressed(regionChips.getByRole("button", { name: "한국", exact: true })), "true");

    // Implemented models of the page's region only (design §9.3: 지역 is a filter) — the head sentence keeps the totals.
    // Cards carry the strongest evidence tag, per-region state, status badge and a detail link.
    const cards = page.getByRole("list", { name: "구현된 모델" });
    const covering = (region) => Object.keys(MODELS).filter((id) => MODELS[id].regions.includes(region));
    const usOnly = [MODELS.insight_gauge.name_ko, MODELS.insight_phase.name_ko];
    assert.equal(await cards.getByRole("link").count(), covering("KR").length);
    await page.getByText(`한국을 다루는 모델 ${covering("KR").length}개`).waitFor();
    for (const name of usOnly)
      assert.equal(await cards.getByRole("link", { name }).count(), 0, `${name} (US only) is not listed under 한국`);
    assert.deepEqual(await page.getByRole("group", { name: "질문" }).getByRole("button").allInnerTexts(), ["전체", "시장 국면"],
      "Question chips offer the region's questions");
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
    await shot(page, "regime-catalog-dark");
    await setTheme(page, "light");
    await shot(page, "regime-catalog-light");
    await setTheme(page, "dark");

    // 미국 (the region chip writes ?region=) lists the US-only Insight models too.
    await regionChips.getByRole("button", { name: "미국", exact: true }).click();
    await page.waitForURL((u) => u.searchParams.get("region") === "us");
    assert.equal(await cards.getByRole("link").count(), covering("US").length);
    await page.getByText(`미국을 다루는 모델 ${covering("US").length}개`).waitFor();
    for (const name of usOnly) await cards.getByRole("link", { name }).waitFor();
    assert.equal(await cards.getByRole("link", { name: /Lunde–Timmermann/ }).getAttribute("href"), "/regime/models/lt_filter?region=us");
    const gauge = cards.getByRole("link", { name: /리스크오프 게이지/ });
    assert.equal(await gauge.getAttribute("href"), "/regime/models/insight_gauge?region=us", "US-only model links its region");
    const gaugeText = await gauge.innerText();
    assert.ok(!gaugeText.includes("한국"), "A region the model does not cover shows nothing");

    // Filters are component state (not the URL) and combine over the region's models.
    const url = page.url();
    const evidence = page.getByRole("group", { name: "증거" });
    await evidence.getByRole("button", { name: "원문", exact: true }).click();
    assert.equal(await pressed(evidence.getByRole("button", { name: "원문", exact: true })), "true");
    assert.equal(await cards.getByRole("link").count(), 6);
    await page.getByText(`미국을 다루는 모델 ${covering("US").length}개 가운데 6개 표시`).waitFor();
    await page.getByRole("group", { name: "충실도" }).getByRole("button", { name: "F5" }).click();
    assert.equal(await cards.getByRole("link").count(), 2);
    await page.getByRole("group", { name: "질문" }).getByRole("button", { name: "금융 스트레스" }).click();
    assert.equal(await cards.getByRole("link").count(), 1);
    await page.getByRole("group", { name: "질문" }).getByRole("button", { name: "시장 국면" }).click();
    await page.getByText("조건에 맞는 모델이 없습니다").waitFor();
    assert.equal(page.url(), url, "Filter state stays out of the URL");
    for (const name of ["충실도", "증거"])
      await page.getByRole("group", { name }).getByRole("button", { name: "전체" }).click();
    // A question the other region does not have is dropped there: 금융 스트레스 under 미국, then 한국 lists its 8.
    await page.getByRole("group", { name: "질문" }).getByRole("button", { name: "금융 스트레스" }).click();
    assert.equal(await cards.getByRole("link").count(), 1);
    await regionChips.getByRole("button", { name: "한국", exact: true }).click();
    await page.waitForURL((u) => u.searchParams.get("region") === "kr");
    assert.equal(await cards.getByRole("link").count(), covering("KR").length);
    assert.equal(await pressed(page.getByRole("group", { name: "질문" }).getByRole("button", { name: "전체" })), "true");
    for (const name of usOnly) assert.equal(await cards.getByRole("link", { name }).count(), 0);

    // A card opens a region where the model has a decision: with every US unit input_missing, 미국 still lists
    // lt_filter (it covers US) but its card opens KR, which has one; a US-only model without any decision opens US.
    mode = "us_input_missing";
    await page.goto("/regime?section=models&region=us");
    await cards.getByRole("link", { name: /Lunde–Timmermann/ }).waitFor();
    assert.equal(await cards.getByRole("link").count(), covering("US").length);
    assert.equal(await cards.getByRole("link", { name: /Lunde–Timmermann/ }).getAttribute("href"),
      "/regime/models/lt_filter?region=kr");
    assert.equal(await cards.getByRole("link", { name: /리스크오프 게이지/ }).getAttribute("href"),
      "/regime/models/insight_gauge?region=us");
    mode = "normal";
  });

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
    await now.getByText("약세 전환 \u221215.00% · 강세 전환 20.00%").waitFor();
    await now.getByText("2026-11-27 18:00 KST").waitFor();
    await now.getByText("시장 가격 — 사후 수정이 없는 값으로 판정").waitFor();

    // 02: both lanes under one axis; the series follows ?mode= and the 10-year window by default.
    const change = page.getByRole("region", { name: "국면의 변화", exact: true });
    const chart = change.getByRole("group", { name: /^KOSPI 가격과 실시간·사후 국면 레인/ });
    await chart.waitFor();
    // The selected history's lane (사후) is marked 선택 at full opacity; the realtime lane stays drawn, dimmed.
    await change.locator('[data-lane="revised"][data-selected="true"]').waitFor();
    let lanes = await laneState(change);
    assert.deepEqual([lanes.revised.selected, lanes.revised.marked, lanes.revised.opacity], ["true", true, 1]);
    assert.deepEqual([lanes.realtime.selected, lanes.realtime.marked], ["false", false]);
    assert.ok(lanes.realtime.opacity < 1 && lanes.realtime.cells > 0, `The other lane is dimmed yet drawn (${JSON.stringify(lanes)})`);
    const [series] = modelRequests("lt_filter", "series");
    assert.match(series, /region=kr/);
    assert.match(series, /mode=revised/);
    assert.match(series, /from=\d{4}-\d{2}-\d{2}/);
    const periods = change.getByRole("group", { name: "기간" });
    assert.equal(await pressed(periods.getByRole("button", { name: "10년" })), "true");
    // lt_filter backdates its revised history (revised_policy "separate"): no same-history note of either kind (RU13).
    for (const note of [SAME_MARKET, SAME_LAG_RULE])
      assert.equal(await change.getByText(note).count(), 0, "lt_filter backdates its revised history");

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
    // Chart and panel names are aria-labels: an SVG <title> would open a second, native tooltip beside the custom one.
    assert.deepEqual([...new Set(await page.locator("svg.recharts-surface > title").allTextContents())], [""],
      "No chart names itself with an SVG <title>");
    await change.getByRole("img", { name: "실시간 국면 레인", exact: true }).waitFor();
    await change.getByRole("img", { name: "사후 국면 레인 — 지금 데이터로 다시 그린 이력", exact: true }).waitFor();
    assert.match(await chart.locator("svg.recharts-surface").first().getAttribute("aria-label"), /^KOSPI 종가\(로그 눈금\) \d{4}-/);
    assert.match(await panels.first().locator("svg.recharts-surface").getAttribute("aria-label"), /^구간 최고가 \d{4}-/);

    // Reload keeps the revised lane selected.
    await page.reload();
    await visible(page, "지금 데이터로 다시 그린 이력");
    assert.equal(await pressed(revised), "true");
    await chart.waitFor();

    // Toggle → ?mode=realtime and a realtime series, which moves the emphasis to the realtime lane; back restores revised.
    const realtimeQuery = await seriesAfter(page, () => realtime.click());
    assert.equal(realtimeQuery.get("mode"), "realtime");
    await page.waitForURL((url) => url.searchParams.get("mode") === "realtime");
    assert.equal(await pressed(realtime), "true");
    await chart.waitFor();
    await change.locator('[data-lane="realtime"][data-selected="true"]').waitFor();
    lanes = await laneState(change);
    assert.ok(lanes.realtime.marked && lanes.realtime.opacity === 1 && !lanes.revised.marked && lanes.revised.opacity < 1,
      `The toggle moves the emphasis (${JSON.stringify(lanes)})`);
    await page.goBack();
    await page.waitForURL((url) => url.searchParams.get("mode") === "revised");
    assert.equal(await pressed(revised), "true");
    assert.equal(queryOf(page).get("region"), "kr");
    await chart.waitFor();

    // Period chips change the requested window and the axis. The weekly note follows the series' `downsampled` (the
    // backend's rule: weekly once the points span more than five years) in the chart caption and the indicator header:
    // on for 10년, off for 5년, on again for 전체.
    const weeklyNotes = [change.getByText(WEEKLY_NOTE, { exact: false }), indicators.getByText(`${WEEKLY_NOTE}입니다.`)];
    const tenYears = new URLSearchParams(series.split("?")[1]);
    assert.equal(fixtureFor(LT_SERIES, tenYears, mode).downsampled, "weekly");
    for (const note of weeklyNotes) await note.waitFor();
    const fiveQuery = await seriesAfter(page, () => periods.getByRole("button", { name: "5년" }).click());
    const fiveYears = fiveQuery.get("from");
    assert.ok(fiveYears > tenYears.get("from"), `5년 (${fiveYears}) starts after 10년 (${tenYears.get("from")})`);
    assert.equal(fixtureFor(LT_SERIES, fiveQuery, mode).downsampled, "daily");
    await change.getByRole("group", { name: new RegExp(`레인, ${fiveYears}~`) }).waitFor();
    await indicators.getByText(`${fiveYears} ~`, { exact: false }).waitFor();
    assert.equal(await pressed(periods.getByRole("button", { name: "5년" })), "true");
    for (const note of weeklyNotes) assert.equal(await note.count(), 0, "A daily series has no weekly note");
    const everything = await seriesAfter(page, () => periods.getByRole("button", { name: "전체" }).click());
    assert.equal(everything.get("from"), null, "전체 sends no from");
    assert.equal(fixtureFor(LT_SERIES, everything, mode).downsampled, "weekly");
    for (const note of weeklyNotes) await note.waitFor();
    await chart.waitFor();

    // Region chips switch the unit and keep the mode.
    await regions.getByRole("button", { name: "미국" }).click();
    await page.waitForURL((url) => url.searchParams.get("region") === "us");
    await change.getByRole("group", { name: /^S&P 500 가격과 실시간·사후 국면 레인/ }).waitFor();
    assert.equal(queryOf(page).get("mode"), "revised");
    await page.goBack();
    await page.waitForURL((url) => url.searchParams.get("region") === "kr");
    await chart.waitFor();

    // A TOC link scrolls to its section without a history entry of its own (a fragment entry has null state, which
    // Next ignores on popstate), so Back after a mode toggle still restores the mode. The scroll may still be moving or
    // the page settling when the hash changes, so the position and the focus are polled.
    await page.goto("/regime/models/lt_filter?region=kr");
    await chart.waitFor();
    const entries = await page.evaluate(() => window.history.length);
    await toc.getByRole("link", { name: /국면의 변화/ }).click();
    await page.waitForFunction(() => window.location.hash === "#regime-change");
    assert.equal(await page.evaluate(() => window.history.length), entries, "A TOC link adds no history entry");
    await page.waitForFunction(() => {
      const top = document.getElementById("regime-change").getBoundingClientRect().top;
      return top >= 0 && top < 200;
    });
    await page.waitForFunction(() => document.activeElement?.id === "regime-change-title");
    assert.equal((await seriesAfter(page, () => revised.click())).get("mode"), "revised");
    await page.waitForURL((url) => url.searchParams.get("mode") === "revised");
    await change.locator('[data-mode="revised"]').waitFor();
    await page.goBack();
    await page.waitForURL((url) => url.searchParams.get("mode") === null);
    assert.equal(await pressed(realtime), "true", "Back restores 실시간");
    await change.locator('[data-mode="realtime"]').waitFor();
    await change.getByText(REALTIME_MARKET, { exact: true }).waitFor();

    // A model that does not cover the URL's region (insight_phase is US-only): the page asks once more for its region,
    // leaves the URL as given (a reload reproduces it) and sends the series request for that region only. A lag_rule
    // model: both notes name the reproduction from revised values (RU13 same history, RU16 realtime) and lanes are hatched.
    requests.length = 0;
    await page.goto("/regime/models/insight_phase?region=kr");
    await change.getByRole("group", { name: /^S&P 500 가격과 실시간·사후 국면 레인/ }).waitFor();
    const covered = page.getByRole("group", { name: "모델 지역" }).getByRole("button");
    assert.deepEqual(await covered.allInnerTexts(), ["미국"]);
    assert.equal(await pressed(covered.first()), "true");
    assert.equal(queryOf(page).get("region"), "kr", "The URL is not rewritten");
    const detailRegions = requests
      .filter((request) => request.startsWith("/api/backend/regimes/models/insight_phase?"))
      .map(regionOf);
    assert.deepEqual([...new Set(detailRegions)], ["kr", "us"], "The detail is asked again for the covered region");
    const seriesRegions = modelRequests("insight_phase", "series").map(regionOf);
    assert.ok(seriesRegions.length > 0 && seriesRegions.every((region) => region === "us"), `Series for US only: ${seriesRegions}`);
    assert.equal(await pressed(realtime), "true");
    await change.getByText(SAME_LAG_RULE, { exact: true }).waitFor();
    assert.equal(await change.getByText(SAME_MARKET).count(), 0);
    await change.getByText(REALTIME_LAG_RULE, { exact: true }).waitFor();
    assert.equal(await change.getByText(REALTIME_MARKET).count(), 0);
    assert.ok((await change.locator("g[data-hatched]").count()) > 0, "lag_rule lanes are hatched");
    await now.getByText("당시 공표값이 아니라 최신 수정값으로 재현").waitFor();
    assert.equal(await now.locator("[data-hatched]").count(), 1, "The lag_rule state chip is hatched");

    // 05: rule, state definitions, substitutions, limitations, sources with evidence and external links.
    await page.goto("/regime/models/lt_filter?region=kr");
    await chart.waitFor();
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

    // A revised tail flagged unconfirmed stays its own cell and reads 미확정 in the shared tooltip; a confirmed day does not.
    override = (path, params) => (path === LT_SERIES ? withUnconfirmedTail(fixtureFor(path, params, mode)) : undefined);
    await page.goto("/regime/models/lt_filter?region=kr&mode=revised");
    await chart.waitFor();
    await chartsSettled(page);
    assert.ok((await change.locator('[data-lane="revised"] g[data-unconfirmed]').count()) > 0, "The unconfirmed tail is a cell");
    assert.equal(await change.locator('[data-lane="realtime"] g[data-unconfirmed]').count(), 0);
    await chart.scrollIntoViewIfNeeded();
    const plot = await chart.locator(".recharts-cartesian-grid").first().boundingBox();
    const tip = chart.locator(".recharts-tooltip-wrapper").filter({ hasText: "사후" });
    await page.mouse.move(plot.x + plot.width - 1, plot.y + plot.height / 2);
    await tip.getByText(UNCONFIRMED, { exact: true }).waitFor();
    assert.equal(await tip.getByText("미확정").count(), 1, "Only the revised lane is unconfirmed");
    const lastDay = await tip.locator("p").first().innerText();
    await page.mouse.move(plot.x + 2, plot.y + plot.height / 2);
    await tip.getByText(lastDay, { exact: true }).waitFor({ state: "detached" });
    await tip.getByText("사후", { exact: true }).waitFor();
    assert.equal(await tip.getByText("미확정").count(), 0, "A confirmed day reads no 미확정");
    await page.mouse.move(0, 0);
    override = null;

    // An unknown model is a 404: a plain empty state with a way back to the catalog.
    await page.goto("/regime/models/no_such_model?region=kr");
    await visible(page, "없는 모델입니다");
    assert.equal(await page.getByRole("link", { name: "국면 모델 목록" }).last().getAttribute("href"), "/regime?section=models");
  });

  await check("result tabs load lazily and show unmeasured", async () => {
    mode = "normal";
    requests.length = 0;
    await page.goto("/regime/models/lt_filter?region=kr");
    const results = page.getByRole("region", { name: "결과", exact: true });
    await results.getByText("탭을 누르면 평가 결과를 불러옵니다", { exact: false }).waitFor();
    // Everything else has loaded (detail, series) and still no evaluation request.
    await page.getByRole("group", { name: /^KOSPI 가격과 실시간·사후 국면 레인/ }).waitFor();
    assert.ok(modelRequests("lt_filter", "series").length >= 1);
    assert.equal(modelRequests("lt_filter", "evaluation").length, 0, "No evaluation before a result tab opens");
    const tabs = results.getByRole("group", { name: "결과 항목" });
    assert.equal(await tabs.locator('[aria-pressed="true"]').count(), 0, "No tab is open on arrival");
    // The gate is closed: the E3 summary badge is the unmeasured one.
    assert.equal(await results.locator('[data-kind="unmeasured"]').innerText(), "누수 감사 전 — 미측정");

    await tabs.getByRole("button", { name: "국면별 이후 수익률(E2)" }).click();
    await results.getByText(UNMEASURED_LINE, { exact: true }).waitFor();
    assert.equal(modelRequests("lt_filter", "evaluation").length, 1);
    assert.match(modelRequests("lt_filter", "evaluation")[0], /region=kr/);
    // Only a short status line is live — a tab switch does not read the whole result body.
    assert.equal(await results.locator("#regime-results-panel").getAttribute("aria-live"), null);
    assert.equal(await results.locator("[aria-live]").count(), 1);
    await results.getByRole("status").filter({ hasText: "국면별 이후 수익률(E2) 결과를 표시했습니다" })
      .waitFor({ state: "attached" });
    await tabs.getByRole("button", { name: "신호 성적(E3)" }).click();
    await results.getByText(UNMEASURED_LINE, { exact: true }).waitFor();
    await tabs.getByRole("button", { name: "국면 통계(E1)" }).click();
    const stats = results.getByRole("table", { name: "상태별 시간 비중과 평균 지속" });
    await stats.waitFor();
    assert.match(await stats.innerText(), /▲\s*강세[\s\S]*▼\s*약세/);
    await results.getByRole("list", { name: "전이 확률" }).waitFor();
    await tabs.getByRole("button", { name: "재현 검증(E6)" }).click();
    await results.getByText("목표 없음", { exact: true }).waitFor();
    await results.getByText("원문은 US 자료만 다룬다 — KR 단위에는 대조할 원문 수치가 없다").waitFor();
    assert.equal(await pressed(tabs.getByRole("button", { name: "재현 검증(E6)" })), "true");
    assert.equal(modelRequests("lt_filter", "evaluation").length, 1, "Every tab reads the one evaluation");

    // A lag_rule model outside the market question (insight_phase): a summary line instead of an E3 badge (RU17); E1 has
    // no vintage·market rows (n = 0) and counts its lag_rule rows in a separate block (RU4); E2 sits behind the gate; E3
    // is not applicable — not the gate line (RU14); E6 compares with the current screen.
    const phase = fixtureFor("regimes/models/insight_phase/evaluation", new URLSearchParams("region=us"), mode);
    await page.goto("/regime/models/insight_phase?region=us");
    await results.getByText("신호 성적: 시장 국면 모델에만 계산", { exact: true }).waitFor();
    assert.equal(await results.locator("[data-kind]").count(), 0, "No E3 badge for a non-market model");
    await tabs.getByRole("button", { name: "국면 통계(E1)" }).click();
    await results.getByText("이 구간에 실시간 판정이 없습니다.", { exact: true }).waitFor();
    const { start, end, n_decisions: decisions } = phase.sample;
    await results.getByText(`평가 표본 ${start}~${end} · 실시간 판정 ${decisions}개 · 최신 수정값(공표 시차 규칙) ${start}~${end} (${decisions}개)`)
      .waitFor();
    const lag = results.getByRole("region", { name: "최신 수정값 구간(사후값 기반)" });
    await lag.getByText(`판정 ${phase.lag_rule.e1.n}개 · 참조 ${start}~${end}`).waitFor();
    const lagStats = await lag.getByRole("table", { name: "상태별 시간 비중과 평균 지속" }).innerText();
    assert.match(lagStats, /골디락스[\s\S]*리플레이션[\s\S]*스태그플레이션[\s\S]*디플레이션/);
    assert.match(lagStats, /\d개월/, "Monthly spells last months");
    await lag.getByRole("list", { name: "전이 확률" }).waitFor();
    await tabs.getByRole("button", { name: "국면별 이후 수익률(E2)" }).click();
    await results.getByText(UNMEASURED_LINE, { exact: true }).waitFor();
    await tabs.getByRole("button", { name: "신호 성적(E3)" }).click();
    await results.getByText("신호 성적은 기준 사건(사후 약세장 연표)을 정한 시장 국면 모델만 계산합니다", { exact: true }).waitFor();
    assert.equal(await results.getByText(UNMEASURED_LINE).count(), 0, "Not applicable is not the gate line");
    await tabs.getByRole("button", { name: "재현 검증(E6)" }).click();
    const target = results.locator('article[data-status="pass"]');
    await target.getByText("통과", { exact: true }).waitFor();
    await target.getByText("current_regime_phase", { exact: true }).waitFor();
    assert.equal(modelRequests("insight_phase", "evaluation").length, 1);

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
    await shot(page, "regime-detail-e2-dark");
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
    await shot(phone, "regime-detail-e2-320-dark");
    await mobile.close();
    mode = "normal";
  });

  await check("stale and failed units are labelled", async () => {
    // stale: the board row of lt_filter is the earlier, failed one; run.json now waits for a rebuild.
    mode = "stale";
    await page.goto("/regime?section=phase&region=kr");
    // S1 leaves the failed unit out (6 of 7 rows count); the row stays on the board with its previous decision.
    await visible(page, "시장 국면 모델 6개 가운데 2개가 약세");
    const summary = page.getByRole("group", { name: "질문별 요약" });
    await summary.getByText("강세 3 · 불확실 1 · 약세 2 / 6").waitFor();
    await summary.getByText("집계 제외 2개").waitFor();
    const board = page.getByRole("region", { name: "국면 보드" });
    const row = board.getByRole("row").filter({ hasText: "Lunde–Timmermann" });
    await row.getByText("갱신 실패 — 이전 판정", { exact: true }).waitFor();
    assert.match(await row.innerText(), /▼\s*약세/, "A failed unit keeps its previous decision on the board");
    assert.equal(await board.getByRole("table").getByText("갱신 실패 — 이전 판정", { exact: true }).count(), 1,
      "Only the failed unit");

    // Exclusion reasons open outside the strip, upward and downward, in both themes, observational wording. The trigger
    // names what it opens (not the generic "지표 설명").
    const reasons = summary.getByRole("button", { name: "시장 국면 집계 제외 사유" });
    const tooltip = page.getByRole("tooltip");
    for (const theme of ["dark", "light"]) {
      await setTheme(page, theme);
      // InfoTip opens downward when its trigger is within 260 px of the viewport top.
      for (const [direction, top] of [["up", 480], ["down", 140]]) {
        await reasons.evaluate(
          (element, y) => window.scrollBy({ top: element.getBoundingClientRect().top - y, behavior: "instant" }),
          top,
        );
        await reasons.hover();
        const [missing, failed] = ["입력 자료 없음", "갱신 실패 — 이전 판정"].map((text) => tooltip.getByText(text));
        await missing.waitFor();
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
        assert.ok(await onScreen(missing), `First reason shown (${direction}, ${theme})`);
        assert.ok(await onScreen(failed), `Failed unit's reason shown (${direction}, ${theme})`);
        // jpm_hmm has no board row: its name comes from the catalog.
        assert.ok(await onScreen(tooltip.getByText(MODELS.jpm_hmm.name_ko, { exact: true })), `Rowless model named (${direction})`);
        const name = `regime-summary-exclusions-${direction}-${theme}`;
        await page.screenshot({ path: `${output}/${name}.png`, clip: around([tip, strip]) });
        captures.push(`${name}.png`);
        await page.mouse.move(0, 0);
        await tooltip.waitFor({ state: "detached" });
      }
    }
    await setTheme(page, "dark");

    // Model detail: 재계산 대기 with its message; the last decision still shows; the series and the evaluation wait too.
    await page.goto("/regime/models/lt_filter?region=kr");
    const now = page.getByRole("region", { name: "지금 국면", exact: true });
    await now.getByText("재계산 대기", { exact: true }).waitFor();
    await now.getByText("명세 버전이 바뀌어 다음 재구축 회차를 기다린다", { exact: true }).waitFor();
    await now.getByText("마지막 실시간 판정은 약세입니다.").waitFor();
    const pending = "재계산 대기 — 명세 버전이 바뀌어 다음 재구축 회차를 기다린다";
    const change = page.getByRole("region", { name: "국면의 변화", exact: true });
    await change.getByText("국면 이력을 그릴 수 없습니다").waitFor();
    await change.getByText(pending).waitFor();
    await page.getByRole("region", { name: "판정 지표", exact: true }).getByText(pending).waitFor();
    const results = page.getByRole("region", { name: "결과", exact: true });
    await results.getByRole("button", { name: "국면 통계(E1)" }).click();
    await results.locator("#regime-results-panel").getByText("평가 결과가 아직 없습니다").waitFor();
    await results.getByText(pending).waitFor();

    // Catalog: each region shows run.json's status — the same 재계산 대기 as the detail.
    await page.goto("/regime?section=models&region=kr");
    const lt = page.getByRole("list", { name: "구현된 모델" }).getByRole("link", { name: /Lunde–Timmermann/ });
    assert.match(await lt.innerText(), /한국[\s\S]*재계산 대기[\s\S]*미국[\s\S]*재계산 대기/);
    mode = "normal";
  });

  await check("a unit without input names that cause on its detail", async () => {
    // Every US unit input_missing: 01 says the input data is not there yet (not that a rebuild will make the decision),
    // beside the status badge and run.json's message; 02 shows the series' input_missing detail.
    mode = "us_input_missing";
    await page.goto("/regime/models/lt_filter?region=us");
    const now = page.getByRole("region", { name: "지금 국면", exact: true });
    await now.getByText("아직 판정이 없습니다").waitFor();
    await now.getByText("입력 자료 없음", { exact: true }).waitFor();
    await now.getByText("spx_daily: ^GSPC 시세 없음", { exact: true }).waitFor();
    await now.getByText("판정에 쓰는 입력 자료가 아직 없어 이 지역의 판정을 계산하지 못했습니다.", { exact: true }).waitFor();
    assert.equal(await now.getByText("재구축 회차", { exact: false }).count(), 0, "No rebuild promised for missing input");
    const change = page.getByRole("region", { name: "국면의 변화", exact: true });
    await change.getByText("국면 이력을 그릴 수 없습니다").waitFor();
    await change.getByText("입력 자료 없음 — spx_daily: ^GSPC 시세 없음").waitFor();
    // A unit that waits for a rebuild keeps the rebuild wording (fixture mode empty: no run.json yet).
    mode = "empty";
    await page.goto("/regime/models/lt_filter?region=kr");
    await now.getByText("재구축 회차가 이 모델의 판정을 만들면 마지막 실시간 판정이 여기에 표시됩니다.", { exact: true }).waitFor();
    mode = "normal";
  });

  await check("phase section survives {} responses", async () => {
    // blank: every /regimes path answers `{}`.
    mode = "blank";
    const before = errors.length;
    await page.goto("/regime?section=phase&region=kr");
    await visible(page, "국면 보드를 아직 만들지 않았습니다");
    assert.equal(await page.getByRole("button", { name: "다시 시도" }).count(), 0, "`{}` is not an error");
    assert.equal(await page.getByRole("region", { name: "국면 지도" }).count(), 0, "No map without a board");
    // The rest of the section (the existing Insight models) still renders.
    await page.getByRole("heading", { name: "경기는 어디쯤이고, 시장은 위험을 얼마나 경계하나?" }).waitFor();
    await page.getByRole("button", { name: "국면 모델", exact: true }).click();
    await visible(page, "국면 모델 목록을 아직 만들지 않았습니다");
    await page.goto("/regime/models/lt_filter?region=kr");
    await visible(page, "모델 정보를 아직 만들지 않았습니다");

    // One endpoint at a time answers `{}` while the rest is normal: the map, then the series and the evaluation.
    mode = "normal";
    override = (path) => (path === "regimes/map" ? {} : undefined);
    await page.goto("/regime?section=phase&region=kr");
    await visible(page, "시장 국면 모델 7개 가운데 3개가 약세");
    await page.getByRole("region", { name: "국면 지도" }).getByText("국면 지도를 아직 만들지 않았습니다").waitFor();
    override = (path) => (/^regimes\/models\/lt_filter\/(series|evaluation)$/.test(path) ? {} : undefined);
    await page.goto("/regime/models/lt_filter?region=kr");
    await page.getByRole("region", { name: "지금 국면", exact: true }).getByText("마지막 실시간 판정은 약세입니다.").waitFor();
    await page.getByRole("region", { name: "국면의 변화", exact: true }).getByText("국면 이력을 그릴 수 없습니다").waitFor();
    await page.getByRole("region", { name: "판정 지표", exact: true }).getByText("판정 지표를 그릴 수 없습니다").waitFor();
    const results = page.getByRole("region", { name: "결과", exact: true });
    await results.getByRole("button", { name: "국면 통계(E1)" }).click();
    await results.locator("#regime-results-panel").getByText("평가 결과가 아직 없습니다").waitFor();
    override = null;
    assert.deepEqual(errors.slice(before), [], "No page errors with `{}` responses");
  });

  await check("empty and error states", async () => {
    // available:false — each screen names what is missing, with the backend's detail.
    mode = "empty";
    await page.goto("/regime?section=phase&region=kr");
    await visible(page, "국면 보드를 아직 만들지 않았습니다");
    await visible(page, "국면 보드를 아직 만들지 않았다 — 다음 국면 회차가 만든다");
    await page.getByRole("button", { name: "국면 모델", exact: true }).click();
    await visible(page, "국면 모델 목록을 아직 만들지 않았습니다");
    await page.goto("/regime/models/lt_filter?region=kr");
    const now = page.getByRole("region", { name: "지금 국면", exact: true });
    await now.getByText("아직 판정이 없습니다").waitFor();
    await now.getByText("재계산 대기", { exact: true }).waitFor();
    await now.getByText("계산 기록 없음 — 재구축 대기").waitFor();
    const change = page.getByRole("region", { name: "국면의 변화", exact: true });
    await change.getByText("국면 이력을 그릴 수 없습니다").waitFor();
    await change.getByText("국면 산출물이 아직 없다 — 첫 재구축 회차가 만든다").waitFor();
    const results = page.getByRole("region", { name: "결과", exact: true });
    await results.getByRole("button", { name: "국면 통계(E1)" }).click();
    await results.locator("#regime-results-panel").getByText("평가 결과가 아직 없습니다").waitFor();
    await results.getByText("국면 산출물이 아직 없다 — 첫 재구축 회차가 만든다").waitFor();

    // 503 on every /regimes path: ErrorState with 다시 시도 — which recovers once the backend answers.
    const failure = (scope, message) => scope.getByRole("alert").filter({ hasText: message });
    mode = "error";
    await page.goto("/regime?section=phase&region=kr");
    const boardError = failure(page, "국면 보드를 불러오지 못했습니다");
    await boardError.waitFor();
    mode = "normal";
    await boardError.getByRole("button", { name: "다시 시도" }).click();
    await visible(page, "시장 국면 모델 7개 가운데 3개가 약세");
    // The recovered board asked for the catalog (a rowless model's name), so the catalog error needs a fresh page load.
    mode = "error";
    await page.goto("/regime?section=models&region=kr");
    await failure(page, "국면 모델 목록을 불러오지 못했습니다").getByRole("button", { name: "다시 시도" }).waitFor();
    await page.goto("/regime/models/lt_filter?region=kr");
    const detailError = failure(page, "모델 정보를 불러오지 못했습니다");
    await detailError.getByRole("button", { name: "다시 시도" }).waitFor();
    mode = "normal";
    await detailError.getByRole("button", { name: "다시 시도" }).click();
    await now.getByText("마지막 실시간 판정은 약세입니다.").waitFor();

    // One endpoint failing while the rest answers: the map; the series (02 retries, 03 says why) and the evaluation.
    override = (path) => (path === "regimes/map" ? SYNTHETIC_FAILURE : undefined);
    await page.goto("/regime?section=phase&region=kr");
    await visible(page, "시장 국면 모델 7개 가운데 3개가 약세");
    const mapError = failure(page.getByRole("region", { name: "국면 지도" }), "국면 지도를 불러오지 못했습니다");
    await mapError.getByRole("button", { name: "다시 시도" }).waitFor();
    override = (path) => (/^regimes\/models\/lt_filter\/(series|evaluation)$/.test(path) ? SYNTHETIC_FAILURE : undefined);
    await page.goto("/regime/models/lt_filter?region=kr");
    const seriesError = failure(change, "국면 이력을 불러오지 못했습니다");
    await seriesError.getByRole("button", { name: "다시 시도" }).waitFor();
    await page.getByRole("region", { name: "판정 지표", exact: true })
      .getByText("국면 이력을 불러오지 못해 판정 지표를 그리지 않았습니다", { exact: false }).waitFor();
    await results.getByRole("button", { name: "국면 통계(E1)" }).click();
    const evaluationError = failure(results, "평가 결과를 불러오지 못했습니다");
    await evaluationError.getByRole("button", { name: "다시 시도" }).waitFor();
    override = null;
    await seriesError.getByRole("button", { name: "다시 시도" }).click();
    await change.getByRole("group", { name: /^KOSPI 가격과 실시간·사후 국면 레인/ }).waitFor();
    await evaluationError.getByRole("button", { name: "다시 시도" }).click();
    await results.getByRole("table", { name: "상태별 시간 비중과 평균 지속" }).waitFor();
  });

  await check("mobile 390 and 320 have no horizontal scroll", async () => {
    mode = "normal";
    const mobile = await contextFor({ width: 390, height: 844 });
    const phone = await mobile.newPage();
    for (const [width, height] of [[390, 844], [320, 740]]) {
      await phone.setViewportSize({ width, height });

      // 국면 종합: question cards instead of the table; only the map container scrolls sideways. Phone locators stay in
      // the card list — the hidden desktop table has the same names.
      await phone.goto("/regime?section=phase&region=kr");
      const cards = phone.getByRole("list", { name: "시장 국면 모델" });
      const card = cards.getByRole("link", { name: /Lunde–Timmermann/ });
      await card.waitFor();
      assert.equal(await card.getAttribute("href"), "/regime/models/lt_filter?region=kr");
      assert.match(await card.innerText(), /▼\s*약세/);
      assert.equal(await phone.getByRole("region", { name: "국면 보드" }).getByRole("table").count(), 0);
      const phoneMap = phone.getByRole("region", { name: "국면 지도" }).locator("[data-pull-refresh-ignore]");
      await phoneMap.locator("svg").waitFor();
      assert.ok(await phoneMap.evaluate((element) => element.scrollWidth > element.clientWidth),
        "The map scrolls inside its own container");
      await noOverflow(phone);
      await bottomNav(phone);

      // 국면 모델: cards and stacked secondary rows.
      await phone.goto("/regime?section=models&region=kr");
      await visible(phone, "구현 10개 · 구현하지 않음 4개 · 원문 확인 전 2개");
      await phone.getByRole("list", { name: "2차 자료로만 확인된 규칙" }).waitFor();
      assert.equal(await phone.getByRole("table", { name: "2차 자료로만 확인된 규칙" }).count(), 0, "Rows stack on phones");
      await noOverflow(phone);
      await bottomNav(phone);
      if (width === 390) await shot(phone, "regime-catalog-mobile-dark");
      if (width === 320) {
        await shot(phone, "regime-catalog-320-dark");
        await setTheme(phone, "light");
        await noOverflow(phone);
        await shot(phone, "regime-catalog-320-light");
        await setTheme(phone, "dark");
      }

      // 모델 상세: chart and indicator panels fit the width once they have measured it.
      await phone.goto("/regime/models/lt_filter?region=kr&mode=revised");
      await phone.getByRole("group", { name: /^KOSPI 가격과 실시간·사후 국면 레인/ }).waitFor();
      await phone.locator("[data-indicator] .recharts-cartesian-grid").first().waitFor();
      await chartsSettled(phone);
      await noOverflow(phone);
      await bottomNav(phone);
      if (width === 320) {
        await shot(phone, "regime-detail-320-dark");
        await setTheme(phone, "light");
        await noOverflow(phone);
        await shot(phone, "regime-detail-320-light");
        await setTheme(phone, "dark");
      }
    }
    await mobile.close();
  });

  await check("dark and light captures", async () => {
    mode = "normal";
    const background = (target) => target.evaluate(() => getComputedStyle(document.body).backgroundColor);
    /** Captures `name`-dark and `name`-light with the header toggle; the page background changes with the theme. */
    async function bothThemes(target, name) {
      assert.equal(await themeOf(target), "dark");
      const dark = await background(target);
      await shot(target, `${name}-dark`);
      await setTheme(target, "light");
      assert.notEqual(await background(target), dark, "The light theme repaints the page");
      await shot(target, `${name}-light`);
      await setTheme(target, "dark");
    }

    // 국면 종합 (desktop): board with the hatched lag_rule chip, map with its shading.
    await page.goto("/regime?section=phase&region=kr");
    const board = page.getByRole("region", { name: "국면 보드" });
    await board.getByRole("row").filter({ hasText: "시계열 모멘텀" }).locator(".regime-hatch").waitFor();
    await page.getByRole("region", { name: "국면 지도" }).getByRole("img", { name: /^시장 국면 국면 지도/ }).waitFor();
    await bothThemes(page, "regime-synthesis");

    // 모델 상세 (desktop): price and both lanes on one axis, indicator panels below.
    await page.goto("/regime/models/lt_filter?region=kr");
    await page.getByRole("group", { name: /^KOSPI 가격과 실시간·사후 국면 레인/ }).waitFor();
    await page.locator("[data-indicator] .recharts-cartesian-grid").first().waitFor();
    await chartsSettled(page);
    await bothThemes(page, "regime-detail");
    // The hatch of lag_rule lanes (insight_phase) in both themes.
    await page.goto("/regime/models/insight_phase?region=us");
    await page.locator("g[data-hatched]").first().waitFor();
    await chartsSettled(page);
    await bothThemes(page, "regime-detail-lag-rule");

    // 국면 종합 on a phone, dark.
    const mobile = await contextFor({ width: 390, height: 844 });
    const phone = await mobile.newPage();
    await phone.goto("/regime?section=phase&region=kr");
    await phone.getByRole("list", { name: "시장 국면 모델" }).getByRole("link", { name: /Lunde–Timmermann/ }).waitFor();
    await phone.getByRole("region", { name: "국면 지도" }).locator("svg").first().waitFor();
    assert.equal(await themeOf(phone), "dark");
    await shot(phone, "regime-synthesis-mobile-dark");
    await setTheme(phone, "light");
    await shot(phone, "regime-synthesis-mobile-light");
    await mobile.close();
    for (const name of ["regime-synthesis-dark", "regime-synthesis-light", "regime-detail-dark", "regime-detail-light",
      "regime-synthesis-mobile-dark"])
      assert.ok(captures.includes(`${name}.png`), `${name} captured`);
  });

  assert.deepEqual(errors, [], "No uncaught browser errors");
  await writeFile(
    `${output}/results.json`,
    JSON.stringify({ syntheticFixtures: true, passed: results, captures, browserErrors: errors }, null, 2),
  );
  console.log(`${results.length} checks passed. Screenshots (${captures.length}): ${output}`);
} finally {
  await browser.close();
}
