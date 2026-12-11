// /insight 투자자 수급 in the eight devices (design spec 2026-12-10 §3, §6, §7). Run against a local production server
// built and started with SITE_ACCESS_HASH = sha256("insight-local-ui-review"); every backend request is answered here.
// The brief is synthetic unless FLOWS_BRIEF_REAL points at saved API payloads (see flowsBrief.fixtures.mjs).
import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { fixtureFor } from "./marketExperience.fixtures.mjs";
import { briefFor, byD5, isReal, metaRows } from "./flowsBrief.fixtures.mjs";
import { capture, krwIn, krwUnitOf, localBaseURL, newSmokeContext, noAsciiMinus, noOverflow, noSmallText, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL("http://127.0.0.1:3141");
const output = await outputDir("/tmp/insight-flows-brief-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const META = metaRows();
const results = [];
const errors = [];
const requests = [];
const shots = [];
let mode = "normal";
/** While set, brief requests wait for it — to see the loading state and the dimmed previous brief. */
let gate = null;

async function answer(path, url) {
  requests.push(`${path}${url.search}`);
  if (path === "insight/flows/brief") {
    if (gate) await gate;
    if (mode === "error") return { __status: 503, detail: "Synthetic failure" };
    if (mode === "empty") return { as_of: null };
    const brief = briefFor(url.searchParams.get("investor"), url.searchParams.get("market"));
    if (mode === "insufficient") brief.regime.survival = { ...brief.regime.survival, p: null, n: 12 };
    return brief;
  }
  if (path === "meta") return META;
  if (/^stock\/\d+$/.test(path)) {
    const row = META.find((item) => item.meta_id === Number(path.split("/")[1])) ?? META[0];
    return { meta: { ...row, security_type: "STOCK", exchange: "KOSPI" },
      summary: { latest_price: 70000, latest_date: "2026-12-09", metrics: {}, flows_recent: null }, in_watchlist: false, holding: null };
  }
  if (path.startsWith("price/")) return { prices: [], rows: [] };
  if (path === "watchlist") return { items: [] };
  if (path === "insight/factor-exposure") return { exposures: [], note: "UI fixture" };
  if (path.startsWith("insight/flows/ticker")) return { rows: [] };
  if (path.endsWith("/fundamentals")) return { available: false, note: "UI fixture" };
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
const section = (page) => page.getByTestId("flows-brief");
const heading = (page) => section(page).getByRole("heading", { level: 2 });
const table = (page) => section(page).locator("table");
const list = (page) => section(page).getByRole("list", { name: /종목별 .* 수급/ });
const qs = (page) => new URL(page.url()).searchParams;
const kpi = (page, name) => section(page).getByRole("group", { name, exact: true });
const amount = (value) => {
  const eok = Math.round(Math.abs(value) / 1e8);
  if (eok === 0) return "0억";
  const sign = value > 0 ? "+" : "−";
  return eok >= 1e4 ? `${sign}${(Math.round(Math.abs(value) / 1e11) / 10).toFixed(1)}조` : `${sign}${eok.toLocaleString("ko-KR")}억`;
};
async function waitForBrief(page, investor = "외국인", market = "코스피") {
  await heading(page).filter({ hasText: new RegExp(`^${investor}, ${market}에서 \\d+거래일째 순(매수|매도) 국면( · 5일 합은 \\d+거래일째 순(매수|매도))?$`) }).waitFor();
  await page.waitForFunction(() => document.querySelector('[data-testid="flows-brief"]')?.getAttribute("aria-busy") === "false");
}
async function noEnglishOrIsoDates(page) {
  const text = await section(page).innerText();
  assert.doesNotMatch(text, /\b(Name|Mkt|Net|Chg|Streak|Loading|No data)\b/, "No English labels remain");
  assert.doesNotMatch(text, /\d{4}-\d{2}-\d{2}|T00:00:00/, "Dates read as 'M월 D일'");
}

try {
  const desktop = await contextFor({ width: 1440, height: 1000 });
  const page = await desktop.newPage();
  const brief = briefFor("frgn", "KOSPI");
  const real = isReal("frgn", "KOSPI");
  await page.goto("/insight?tab=settled&section=flows");
  await waitForBrief(page);

  await check("The brief reads in the spec's order: headline, data state, baselines, rule sentences, chart, stocks, method", async () => {
    const order = await section(page).evaluate((root) => {
      const marks = {
        header: root.querySelector("h2"), state: root.querySelector('[aria-label="데이터 상태"]'),
        kpi: root.querySelector('[role="group"][aria-label="국면 지속"]'), rules: root.querySelector('[aria-label="규칙 요약"]'),
        chart: root.querySelector("figure"), stocks: root.querySelector("table"),
        method: [...root.querySelectorAll("details > summary")].find((node) => node.textContent === "방법과 범위"),
      };
      return Object.entries(marks).map(([key, node]) => [key, node ? node.getBoundingClientRect().top + scrollY : null]);
    });
    for (const [key, top] of order) assert.notEqual(top, null, `${key} is on the page`);
    const tops = order.map(([, top]) => top);
    assert.deepEqual([...tops].sort((a, b) => a - b), tops, `Top-to-bottom order ${order.map(([k]) => k).join(" → ")}`);
    if (!real) {
      assert.equal(await heading(page).innerText(), "외국인, 코스피에서 8거래일째 순매수 국면 · 5일 합은 2거래일째 순매도");
      assert.deepEqual(await section(page).getByRole("list", { name: "기준" }).getByRole("listitem").allInnerTexts(),
        ["단위 억·조원", "2006년부터", "정산 12월 9일", "순매도 전환 대기 2/3일"]);
    }
    await section(page).getByText("국면 판정 · 지속 기간의 과거 분포 · 업종과 종목").waitFor();
  });

  await check("Data state says final, as of when, from where, and which sessions are missing and why", async () => {
    const state = section(page).getByRole("region", { name: "데이터 상태" });
    const text = await state.innerText();
    assert.match(text, /확정\s+12월 9일 장 마감\s+·\s+KRX 투자자별 거래실적\s+·\s+매일 21시 갱신/);
    const { expected, collected } = briefFor("frgn", "KOSPI").data_state.sessions_1y;
    assert.match(text, new RegExp(`수집 최근 1년 ${expected}거래일 중 ${collected}거래일`));
    const gap = state.locator("summary");
    assert.equal((await gap.innerText()).replace(/\s*사유 보기$/, ""), "수급 미수집 3일 (10월 13일, 10월 14일, 11월 19일)");
    const reason = state.getByText("2026년 9월 14일 애프터마켓 도입 뒤로", { exact: false });
    assert.equal(await reason.isVisible(), false, "The reason waits behind the gap line");
    await gap.click();
    assert.equal(await reason.innerText(), "2026년 9월 14일 애프터마켓 도입 뒤로 투자자 수급은 정규장 15시 40분 스냅샷으로만 받습니다. "
      + "스냅샷을 받지 못한 날(수집 실패, 수능 같은 지연 폐장일)은 정규장 값을 다시 얻을 방법이 없어 비워 둡니다. 합계·연속 일수는 수급이 있는 거래일만 셉니다.");
  });

  await check("Each KPI carries its baselines, and the survival rate names its sample", async () => {
    const regime = await kpi(page, "국면 지속").innerText();
    assert.match(regime, new RegExp(`${brief.regime.sessions}거래일째 순(매수|매도)`));
    assert.match(regime, new RegExp(`2006년 이후 중앙값 ${brief.regime.history.median}일 · 길이 (하위|상위) \\d+%`));
    assert.match(regime, new RegExp(`끝난 국면 ${brief.regime.history.n.toLocaleString("ko-KR")}개`));
    for (const [name, sum] of [["5일 순매수", brief.sums.d5], ["20일 순매수", brief.sums.d20]]) {
      const tile = await kpi(page, name).innerText();
      assert.ok(tile.includes(amount(sum.value)), `${name} shows ${amount(sum.value)}`);
      assert.match(tile, /3주체 매수대금 대비 [+−]?\d+\.\d{2}%/);
      assert.match(tile, /2006년 이후 (하위|상위) \d+%|2006년 이후 중간/);
      assert.match(tile, /평소의 \d+\.\d배/);
    }
    if (!real) {
      assert.match(await kpi(page, "5일 순매수").innerText(), /−2\.7조[\s\S]*대비 −1\.23%[\s\S]*하위 9%[\s\S]*평소의 2\.1배/);
      assert.match(await kpi(page, "20일 순매수").innerText(), /\+1\.2조[\s\S]*대비 \+0\.11%[\s\S]*상위 39%[\s\S]*평소의 0\.4배/);
      const survival = await kpi(page, "국면이 3거래일 더 갈 확률").innerText();
      assert.match(survival, /73%[\s\S]*2006년 이후 8거래일 이상 이어진 순매수 국면 204개 기준[\s\S]*그중 11거래일 이상 이어진 비율/);
    }
  });

  await check("Every rule sentence is tagged as a computed fact", async () => {
    const rules = section(page).getByRole("region", { name: "규칙 요약" }).getByRole("listitem");
    assert.equal(await rules.count(), brief.sentences.length);
    for (let i = 0; i < brief.sentences.length; i += 1) {
      // innerText keeps the tag's screen-reader prefix ("주장 유형").
      const text = (await rules.nth(i).innerText()).replace(/\s+/g, " ");
      assert.match(text, /^(주장 유형 ?)?사실 /, `Sentence ${i + 1} starts with its tag`);
      assert.ok(text.endsWith(brief.sentences[i]), `Sentence ${i + 1} is the server's sentence`);
    }
  });

  await check("The cumulative chart has a conclusion title, reading caption, source and n", async () => {
    const figure = section(page).locator("figure");
    const title = await figure.getByRole("heading").innerText();
    assert.match(title, /^코스피 1년 누적 [+−]\d+\.\d조/);
    const text = await figure.innerText();
    assert.match(text, /읽는 법/);
    assert.match(text, /하루 순매수를 차례로 더한 선입니다/);
    // The window opens a year back, so its first day carries the year; the last does not.
    const [y0, m0, d0] = brief.cumulative_1y[0].date.split("-").map(Number);
    const opening = `${y0 === Number(brief.as_of.slice(0, 4)) ? "" : `${y0}년 `}${m0}월 ${d0}일`;
    assert.ok(text.includes(`${opening}부터`) && text.includes(`${opening}~`), `Opening day: ${opening}`);
    assert.match(text, new RegExp(`표본 ${brief.cumulative_1y.length}거래일`));
    assert.match(text, /자료 KRX 투자자별 거래실적/);
    // One market per chart: the two differ in scale, so the other one would draw flat on a shared axis.
    assert.equal(await figure.locator(".recharts-line").count(), 1);
    assert.equal(await figure.locator(".recharts-legend-item").count(), 0);
    assert.match(text, /한 축에 그리지 않습니다/);
  });

  await check("The stock table has Korean headers, 15 rows, both sorts and the full list", async () => {
    assert.deepEqual(await table(page).locator("thead th").allInnerTexts(), ["종목", "5일", "20일", "연속", "20년 위치", "20일 추이"]);
    const rows = table(page).locator("tbody tr");
    assert.equal(await rows.count(), 15);
    const bySell = [...brief.stocks.rows].sort(byD5("sell"));
    assert.match(await rows.first().innerText(), new RegExp(`^${bySell[0].name}`));
    const d5Unit = (sorted) => krwUnitOf(sorted.slice(0, 15).map((row) => row.d5));
    assert.ok((await rows.first().innerText()).includes(krwIn(bySell[0].d5, d5Unit(bySell))));
    const first = await rows.first().locator("td").nth(3).innerText();
    assert.match(first, bySell[0].streak > 0 ? /▲\d+/ : /▼\d+/, "The streak shows its direction as an arrow");
    await table(page).locator("tbody tr").first().getByText(/거래일 연속 순(매수|매도)/).waitFor({ state: "attached" });
    await section(page).getByRole("button", { name: "순매수 큰 순", exact: true }).click();
    await page.waitForURL((url) => url.searchParams.get("flows_sort") === "buy");
    const byBuy = [...brief.stocks.rows].sort(byD5("buy"));
    await rows.first().filter({ hasText: byBuy[0].ticker }).waitFor();
    assert.ok((await rows.first().innerText()).includes(krwIn(byBuy[0].d5, d5Unit(byBuy))));
    await section(page).getByRole("button", { name: `더 보기 · ${brief.stocks.rows.length - 15}종목`, exact: true }).click();
    await rows.nth(brief.stocks.rows.length - 1).waitFor();
    assert.equal(await rows.count(), brief.stocks.rows.length);
    // A stock with no value in the window (listed only now) sits last in either order and shows '—', never 0.
    // Real payloads may have none: untraded days inside recorded sessions are already 0.
    const halted = brief.stocks.rows.find((row) => row.d5 === null);
    if (halted) {
      const lastRow = rows.last();
      assert.match(await lastRow.innerText(), new RegExp(`^${halted.name}`));
      const cells = (await lastRow.locator("td").allInnerTexts()).map((cell) => cell.trim());
      assert.deepEqual(cells.slice(1, 3), ["—", "—"], "5일 and 20일");
      assert.ok(cells[3].startsWith("—") && cells[3].includes("연속 없음"), `연속: ${cells[3]}`);
      assert.ok(cells[4].startsWith("—") && cells[4].includes("이력 250거래일 미만"), `20년 위치: ${cells[4]}`);
      assert.equal(await lastRow.locator("svg").count(), 0, "No line without data");
    } else {
      assert.ok(real, "The synthetic brief keeps one stock without values");
    }
    await section(page).getByRole("button", { name: "접기", exact: true }).click();
    await rows.nth(15).waitFor({ state: "detached" });
    assert.equal(await rows.count(), 15);
    await section(page).getByRole("button", { name: "순매도 큰 순", exact: true }).click();
    await page.waitForURL((url) => !url.searchParams.has("flows_sort"));
    await rows.first().filter({ hasText: bySell[0].ticker }).waitFor();
    const coverage = `시총 상위 ${brief.stocks.universe}종목 · 시장 시총의 ${Math.round(brief.stocks.cap_share * 100)}% · 스팩·우선주 제외`;
    await section(page).getByText(coverage, { exact: true }).waitFor();
    await noEnglishOrIsoDates(page);
  });

  await check("A row opens the stock page through the ticker → meta_id lookup", async () => {
    const row = table(page).locator("tbody tr").first();
    const ticker = (await row.locator("td").first().locator(".num").innerText()).trim();
    const meta = META.find((item) => item.ticker === ticker);
    assert.equal(await row.locator("a").getAttribute("href"), `/stock/${meta.meta_id}`);
    await row.locator("td").nth(2).click();
    await page.waitForURL(`**/stock/${meta.meta_id}`);
    await page.goBack();
    await waitForBrief(page);
  });

  await check("The method note opens to definitions, including the missing-session rule", async () => {
    const method = section(page).locator("details").filter({ has: page.locator("summary", { hasText: "방법과 범위" }) });
    assert.equal(await method.getAttribute("open"), null, "Folded until asked");
    await method.locator("summary").click();
    await method.getByText("3주체(외국인·기관·개인) 매수대금 합으로 나눈 비율", { exact: false }).waitFor();
    await method.getByText("스냅샷을 받지 못한 날(수집 실패, 수능 같은 지연 폐장일)", { exact: false }).waitFor();
    await method.getByText("'—' 표시", { exact: false }).waitFor();
    await noOverflow(page);
    await shot(page, "flows-desktop-dark");
    await method.locator("summary").click();
  });

  await check("Text keeps the 12px floor and writes negatives with the true minus", async () => {
    await noSmallText(page);
    await noAsciiMinus(page);
  });

  await check("Light theme keeps the same reading", async () => {
    await setTheme(page, "light");
    await noOverflow(page);
    await shot(page, "flows-desktop-light");
    await setTheme(page, "dark");
  });

  await check("Investor and market selections live in the URL and survive reload and back", async () => {
    await section(page).getByRole("group", { name: "투자자" }).getByRole("button", { name: "기관", exact: true }).click();
    await page.waitForURL((url) => url.searchParams.get("investor") === "inst");
    await waitForBrief(page, "기관", "코스피");
    await section(page).getByRole("group", { name: "시장" }).getByRole("button", { name: "코스닥", exact: true }).click();
    await page.waitForURL((url) => url.searchParams.get("market") === "KOSDAQ");
    await waitForBrief(page, "기관", "코스닥");
    assert.ok(requests.includes("insight/flows/brief?investor=inst&market=KOSDAQ"));
    await page.reload();
    await waitForBrief(page, "기관", "코스닥");
    assert.equal(await section(page).getByRole("button", { name: "기관", exact: true }).getAttribute("aria-pressed"), "true");
    assert.equal(await section(page).getByRole("button", { name: "코스닥", exact: true }).getAttribute("aria-pressed"), "true");
    assert.equal(await table(page).locator("caption").innerText(), "코스닥 시총 상위 300종목의 기관 수급, 순매도 큰 순");
    await page.goBack();
    await waitForBrief(page, "기관", "코스피");
    assert.equal(qs(page).get("market"), null);
    await section(page).getByRole("button", { name: "개인", exact: true }).click();
    await waitForBrief(page, "개인", "코스피");
    await noEnglishOrIsoDates(page);
    await noOverflow(page);
  });

  await check("A small sample shows '표본 부족' instead of a rate", async () => {
    mode = "insufficient";
    await page.goto("/insight?tab=settled&section=flows&investor=frgn&market=KOSPI");
    await waitForBrief(page);
    const tile = kpi(page, "국면이 3거래일 더 갈 확률");
    const text = await tile.innerText();
    assert.match(text, /표본 부족/);
    assert.doesNotMatch(text, /\d+%/);
    assert.match(text, /국면 12개 기준[\s\S]*20개가 되지 않아 비율을 내지 않습니다/);
    await noOverflow(page);
    await shot(page, "flows-desktop-insufficient");
  });

  await check("An unbuilt brief explains itself and keeps the selectors", async () => {
    mode = "empty";
    await page.goto("/insight?tab=settled&section=flows&investor=inst&market=KOSDAQ");
    await section(page).getByText("수급 브리프가 아직 만들어지지 않았습니다").waitFor();
    assert.equal(await heading(page).innerText(), "기관 · 코스닥 투자자 수급");
    await section(page).getByText("첫 계산이 끝나기 전에는 숫자를 채우지 않습니다", { exact: false }).waitFor();
    assert.equal(await section(page).getByRole("group", { name: "투자자" }).getByRole("button").count(), 3);
    assert.equal(await section(page).locator("table").count(), 0);
    await noOverflow(page);
    await shot(page, "flows-desktop-empty");
  });

  await check("A failed request offers a retry that recovers", async () => {
    mode = "error";
    await page.goto("/insight?tab=settled&section=flows");
    await section(page).getByText("투자자 수급을 불러오지 못했습니다").waitFor();
    await noOverflow(page);
    await shot(page, "flows-desktop-error");
    mode = "normal";
    await section(page).getByRole("button", { name: "다시 시도" }).click();
    await waitForBrief(page);
  });
  await check("Loading shows a status first; a switch keeps the last brief dimmed until the next arrives", async () => {
    let release;
    gate = new Promise((resolve) => { release = resolve; });
    await page.goto("/insight?tab=settled&section=flows");
    await section(page).getByRole("status").getByText("투자자 수급을 불러오는 중…").waitFor();
    assert.equal(await heading(page).innerText(), "외국인 · 코스피 투자자 수급");
    release();
    await waitForBrief(page);
    const before = await heading(page).innerText();
    gate = new Promise((resolve) => { release = resolve; });
    await section(page).getByRole("button", { name: "기관", exact: true }).click();
    await page.waitForFunction(() => document.querySelector('[data-testid="flows-brief"]')?.getAttribute("aria-busy") === "true");
    assert.equal(await heading(page).innerText(), before, "The last brief stays while the next loads");
    assert.equal(await section(page).locator(".opacity-60").count(), 2, "Its headline and body are dimmed");
    gate = null;
    release();
    await waitForBrief(page, "기관", "코스피");
    assert.equal(await section(page).locator(".opacity-60").count(), 0);
  });
  await desktop.close();

  await check("Phone 390 in both themes and every state, and 320 without overflow", async () => {
    const mobile = await contextFor({ width: 390, height: 844 });
    const phone = await mobile.newPage();
    mode = "normal";
    await phone.goto("/insight?tab=settled&section=flows");
    await waitForBrief(phone);
    assert.equal(await table(phone).isVisible(), false, "Phones read cards, not the six-column table");
    assert.equal(await list(phone).getByRole("listitem").count(), 15);
    const card = await list(phone).getByRole("listitem").first().innerText();
    assert.match(card, /5일[\s\S]*20일[\s\S]*20년 위치/);
    await noOverflow(phone);
    await shot(phone, "flows-mobile-dark");
    await setTheme(phone, "light");
    await noOverflow(phone);
    await shot(phone, "flows-mobile-light");
    for (const state of ["insufficient", "empty", "error"]) {
      mode = state;
      await phone.reload();
      if (state === "insufficient") await waitForBrief(phone);
      else await section(phone).getByText(state === "empty" ? "수급 브리프가 아직" : "불러오지 못했습니다", { exact: false }).waitFor();
      await noOverflow(phone);
      await shot(phone, `flows-mobile-${state}`);
    }
    mode = "normal";
    await phone.reload();
    await waitForBrief(phone);
    await setTheme(phone, "dark");
    await phone.setViewportSize({ width: 320, height: 740 });
    await noOverflow(phone);
    await shot(phone, "flows-mobile-320");
    await mobile.close();
  });

  assert.deepEqual(errors, [], "No uncaught browser errors");
  await writeFile(`${output}/results.json`, JSON.stringify({
    syntheticFixtures: !isReal("frgn", "KOSPI"), passed: results, screenshots: shots, browserErrors: errors,
  }, null, 2));
  console.log(`${results.length} checks passed. Screenshots: ${output}`);
} finally {
  await browser.close();
}
