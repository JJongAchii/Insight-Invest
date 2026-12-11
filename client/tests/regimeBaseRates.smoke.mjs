// /regime 국면 종합 탭의 질문형 절·위험 압력 공개·조건부 기준률·국면 반응 기준선, 그리고 경제 지표 카드 캡션
// (설계 docs/superpowers/specs/2026-12-10-regime-base-rates-design.md §7 클라이언트 스모크). Run against a local
// production server built and started with SITE_ACCESS_HASH = sha256("insight-local-ui-review"); every backend
// request is answered here with synthetic payloads (regimeBaseRates.fixtures.mjs, the lab and app-shell fixtures).
import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { fixtureFor as labFixture } from "./regimeLab.fixtures.mjs";
import { fixtureFor as shellFixture } from "./marketExperience.fixtures.mjs";
import { baseRatesReport, gaugeFixture, phasePerformanceFixture } from "./regimeBaseRates.fixtures.mjs";
import { capture, localBaseURL, newSmokeContext, noAsciiMinus, noOverflow, noSmallText, outputDir } from "./smokeKit.mjs";

const baseURL = localBaseURL("http://127.0.0.1:3146");
const output = await outputDir("/tmp/insight-regime-base-rates-review");
const browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || "chrome", headless: true });
const results = [];
const errors = [];
const shots = [];
/** Per-endpoint modes, switched by the checks below. */
const modes = { gauge: "normal", baseRates: "normal", performance: "normal", recession: 0 };

async function answer(path, url) {
  const params = url.searchParams;
  if (path === "regime/base-rates") {
    if (modes.baseRates === "error") return { __status: 503, detail: "Synthetic failure" };
    if (modes.baseRates === "empty") return { as_of: null };
    return baseRatesReport();
  }
  if (path === "regime/gauge") {
    // legacy: the response before the disclosure keys (what the other smokes still send)
    if (modes.gauge === "legacy") return { score: 45, as_of: "2026-11-01", components: [] };
    return gaugeFixture(modes.gauge);
  }
  if (path === "regime/phase/performance") {
    const body = phasePerformanceFixture();
    if (modes.performance === "legacy") return { phases: body.phases, as_of: null };
    return body;
  }
  if (path === "regime/data") {
    const rows = shellFixture(path, params, "normal");
    return modes.recession === null
      ? rows
      : [...rows, { macro_id: "USRECD", base_date: "2026-11-01", value: modes.recession }];
  }
  // The lab above the four sections, the other regime/* screens and the shell's badge counts.
  return labFixture(path, params, "normal");
}

async function contextFor(viewport) {
  const context = await newSmokeContext(browser, { baseURL, viewport, errors, answer });
  context.setDefaultTimeout(20000);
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
/** A crop of one section; the sticky top bar and the fixed ticker are hidden so they do not cover it. */
async function crop(locator, name) {
  await locator.screenshot({
    path: `${output}/${name}.png`,
    style: 'aside[aria-label="글로벌 시장 시세"], nav[aria-label="주요 탐색"] { display: none !important; } header.sticky { visibility: hidden !important; }',
  });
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

const QUESTIONS = {
  "regime-current": "경기는 어디쯤이고, 시장은 위험을 얼마나 경계하나?",
  "regime-base-rates": "지금 같은 시장 상태 뒤에는 대개 어땠나?",
  "regime-history": "국면은 어떻게 바뀌어 왔나?",
  "regime-performance": "같은 국면일 때 자산은 아무 달보다 나았나?",
};
const section = (page, id) => page.locator(`section[aria-labelledby="${id}"]`);
const baseRates = (page) => page.getByTestId("regime-base-rates");
const cards = (page) => page.getByTestId("base-rate-card");
const gauge = (page) => page.locator(".card").filter({ has: page.getByRole("heading", { name: "위험 압력" }) });
/** The four state tiles (KpiTile groups) — scoped, since every <details> is a group too. */
const tiles = (page) => baseRates(page).locator('[aria-label="오늘 상태"] > [role="group"]');

/** The phase tab with every block of sections 2–5 drawn. */
async function openPhase(page, region) {
  await page.goto(`/regime?section=phase&region=${region}`);
  await page.locator("#regime-summary-title").waitFor();
  await cards(page).nth(3).waitFor();
  await page.getByTestId("gauge-input").nth(3).waitFor();
  await page.getByTestId("phase-performance-table").waitFor();
}
async function openIndicators(page, country) {
  await page.goto(`/regime?section=indicators&country=${country}`);
  await page.getByTestId("indicator-caption").nth(country === "us" ? 5 : 3).waitFor();
}
/** No dates left in ISO form and no English labels in the base-rate section. */
async function readsInKorean(page) {
  const text = await baseRates(page).innerText();
  assert.doesNotMatch(text, /\d{4}-\d{2}-\d{2}/, "Dates read as 'M월 D일'");
  assert.doesNotMatch(text, /\b(median|higher|lower|indistinct|insufficient|undefined|NaN|null)\b/i, "No raw keys");
}

try {
  const desktop = await contextFor({ width: 1440, height: 1000 });
  const page = await desktop.newPage();
  await openPhase(page, "kr");

  await check("Phase tab: the lab, then the four question sections in the spec's order (KR)", async () => {
    const tops = await page.evaluate((ids) => ids.map((id) => {
      const node = document.getElementById(id);
      return node ? node.getBoundingClientRect().top + scrollY : null;
    }), ["regime-summary-title", ...Object.keys(QUESTIONS)]);
    for (const top of tops) assert.notEqual(top, null, "Every section is on the page");
    assert.deepEqual([...tops].sort((a, b) => a - b), tops, "Lab → current → base rates → history → performance");
    for (const [id, question] of Object.entries(QUESTIONS)) {
      const heading = page.locator(`h2#${id}`);
      const text = (await heading.innerText()).replace(/\s+/g, " ").trim();
      if (id === "regime-base-rates") {
        // The first block that follows the region: no '미국 기준' badge.
        assert.equal(text, question);
        assert.equal(await section(page, id).locator("header p").first().innerText(), "조건부 기준률 · 코스피");
      } else {
        assert.equal(text, `${question} 미국 기준`, `${id} keeps the US-basis badge for KR`);
        assert.equal(await section(page, id).locator("header p").first().innerText(), "Insight 자체 모델 · 미국 입력");
      }
    }
    // Section 5 is open, not behind a <details>.
    assert.equal(await page.locator("details").filter({ has: page.getByTestId("phase-performance-table") }).count(), 0);
    await noOverflow(page);
  });

  await check("Risk pressure shows its formula, band scale, weights, ties and input dates", async () => {
    const card = gauge(page);
    const meter = card.getByRole("meter", { name: "시장 위험 압력" });
    assert.equal(await meter.getAttribute("aria-valuetext"), "중립, 56점");
    assert.equal(await card.locator(".badge").first().innerText(), "중립");
    // The score is the card's one hero number, in ink, and the needle never covers it (design layer 1 §1.2, §4).
    const score = card.getByTestId("gauge-score");
    assert.equal(await score.innerText(), "56");
    assert.match(await score.getAttribute("class"), /\bmetric-hero\b/);
    const covered = await meter.evaluate((root) => {
      const a = root.querySelector("[data-testid=gauge-needle]").getBoundingClientRect();
      const b = root.querySelector("[data-testid=gauge-score]").getBoundingClientRect();
      return !(a.right < b.left || b.right < a.left || a.bottom < b.top || b.bottom < a.top);
    });
    assert.equal(covered, false, "The needle stays clear of the score");
    // Sub-score bars are a magnitude in one hue, never the up/down colours (design layer 1 §3.4).
    const fills = await card.getByTestId("gauge-input").evaluateAll((rows) =>
      rows.map((row) => row.querySelector(".rounded-full > .rounded-full")?.style.backgroundColor ?? ""));
    assert.ok(fills.length === 4 && fills.every((fill) => /^var\(--regime-level-[012]\)$/.test(fill)), `Bar fills: ${fills}`);
    const bands = card.getByTestId("gauge-bands");
    assert.match(await bands.locator("figcaption").innerText(), /낮음 0~35, 중립 35~65, 높음 65~100\. 지금 56점은 중립 구간입니다\./);
    assert.match(await bands.innerText(), /0\s*35\s*65\s*100/);
    const formula = await card.getByTestId("gauge-formula").innerText();
    assert.match(formula, /점수 = 네 하위 점수의 평균\(각 25%\)/);
    assert.match(formula, /0 = 네 입력 모두 과거 가운데 가장 덜 위험한 쪽, 100 = 모두 가장 위험한 쪽/);
    const inputs = card.getByTestId("gauge-input");
    assert.equal(await inputs.count(), 4);
    assert.match(await inputs.nth(0).innerText(), /하위 점수\s*77\.5 × 25% = 19\.4/);
    assert.match(await inputs.nth(0).innerText(), /1980년 이후 11,734일 중 22\.5%가 지금보다 낮음/);
    // Ties only where they matter: the unemployment input, 227 of 551 months.
    assert.equal(await card.getByText("동률은 '지금보다 낮음'에 세지 않습니다", { exact: false }).count(), 1);
    assert.match(await inputs.nth(3).innerText(), /같은 값 227개월\(41%\) — 동률은 '지금보다 낮음'에 세지 않습니다\./);
    const state = card.getByRole("region", { name: "데이터 상태" });
    assert.match(await state.innerText(), /확정/);
    assert.match(await state.innerText(), /12월 8일\(금리차\)/);
    assert.equal(await card.getByText(/^지연/).count(), 0, "Nothing is late in the normal fixture");
  });

  await check("Base rates (KR): header, data state, four tiles and the rule sentences", async () => {
    const root = baseRates(page);
    assert.deepEqual(await root.getByRole("list", { name: "기준" }).getByRole("listitem").allInnerTexts(),
      ["1990년 이후 9,526거래일", "가격 지수(배당 제외)", "1·3·6·12개월 뒤"]);
    const state = await root.getByRole("region", { name: "데이터 상태" }).innerText();
    assert.match(state, /기준 (2026년 )?12월 9일 종가/);
    assert.match(state, /KRX/);
    assert.match(state, /레이크에 없는 거래일 1일/);
    const tile = tiles(page);
    assert.deepEqual(await tile.evaluateAll((nodes) => nodes.map((node) => node.getAttribute("aria-label"))),
      ["고점 대비", "200일선 거리", "20일 변동성", "20일 수익률"]);
    const values = await tile.evaluateAll((nodes) => nodes.map((node) => node.querySelector(".num")?.textContent?.trim()));
    assert.deepEqual(values, ["−42.3%", "−19.2%", "56.7%", "−2.1%"]);
    assert.match(await tile.nth(2).innerText(), /1990년 이후 상위 3%/);
    const sentences = root.getByTestId("base-rate-sentences");
    assert.deepEqual(await sentences.locator("p").evaluateAll((nodes) => nodes.slice(0, 3).map((node) => node.textContent)),
      baseRatesReport().markets.kr.sentences);
    assert.match(await sentences.innerText(), /사실/);
    assert.match(await sentences.innerText(), /과거 기준률이며 예측이나 매매 신호가 아닙니다\./);
  });

  await check("Base rates (KR): four state cards with one-axis charts, symbol-and-word verdicts and the episode list", async () => {
    assert.equal(await cards(page).count(), 4);
    const first = cards(page).first();
    assert.equal(await first.getByRole("heading", { level: 3 }).innerText(), "고점 대비 −30% 이하");
    assert.equal(await first.getByRole("heading", { level: 4 }).innerText(), "12개월 뒤가 아무 날보다 높았습니다");
    assert.match(await first.innerText(), /점은 중앙값, 선은 하위 10%~상위 10%입니다\. 위 줄이 지금 같은 상태였던 날, 아래 줄이 아무 날입니다\./);
    // One axis per card: eight rows (four horizons × condition/any day), a legend with both series and a zero line.
    assert.equal(await first.getByRole("img").count(), 8);
    assert.deepEqual(await first.getByRole("list", { name: "범례" }).getByRole("listitem").allInnerTexts(),
      ["지금 같은 상태였던 날", "아무 날"]);
    const verdicts = await first.getByTestId("base-rate-table").locator("tbody tr td:last-child").allInnerTexts();
    assert.deepEqual(verdicts.map((text) => text.trim()), ["― 구별 안 됨", "― 구별 안 됨", "― 구별 안 됨", "▲ 높음"]);
    // Hover and keyboard focus both open the tooltip: median first, then share up and n, then the spread.
    await first.getByTestId("base-rate-row-250-cond").hover();
    const tip = first.getByRole("tooltip");
    await tip.waitFor();
    assert.match(await tip.innerText(), /^중앙값 \+34\.6%/);
    assert.match(await tip.innerText(), /12개월 뒤 · 지금 같은 상태였던 날/);
    await page.mouse.move(0, 0);
    await first.getByTestId("base-rate-row-20-all").focus();
    assert.match(await first.getByRole("tooltip").innerText(), /1개월 뒤 · 아무 날/);
    await first.getByTestId("base-rate-row-20-all").blur();
    // The episode list: nine spans, the ongoing one tagged, dates in Korean.
    const episodes = first.getByTestId("base-rate-episodes");
    assert.equal(await episodes.locator("summary").innerText(), "구간 9개 보기");
    await episodes.locator("summary").click();
    assert.equal(await episodes.locator("tbody tr").count(), 9);
    assert.equal(await episodes.getByText("진행 중", { exact: true }).count(), 1);
    // Above the share cut-off there is no episode list (the 200-day card is 42% of all days).
    assert.equal(await cards(page).nth(1).getByTestId("base-rate-episodes").count(), 0);
    await baseRates(page).getByText("방법·정의·한계", { exact: true }).click();
    const method = await baseRates(page).innerText();
    assert.match(method, /상태 4개 × 기간 4개를 함께 보므로, 차이가 없어도 한두 칸은 우연히 높음\/낮음으로 나올 수 있습니다\./);
    assert.match(method, /과거 기준률이며 예측이 아닙니다\./);
    assert.match(method, /빠진 거래일 1일\(2026년 7월 28일\) 건너뜀 · 부트스트랩 500회/);
    await readsInKorean(page);
    await noOverflow(page);
  });

  await check("Asset reactions: the any-month baseline, the difference, thin rows and the revised-data caption", async () => {
    const perf = section(page, "regime-performance");
    const headers = (await perf.locator("thead th").allInnerTexts()).map((text) => text.replace(/\s+/g, " ").trim());
    assert.deepEqual(headers, ["자산", "이 국면 평균 월수익 (오른 달 비율)", "아무 달 평균 월수익 (오른 달 비율)", "차이", "달 수"]);
    const rows = perf.locator("tbody tr");
    assert.match((await rows.filter({ hasText: "SPY" }).innerText()).replace(/\s+/g, " "), /\+0\.33%p/);
    assert.match(await rows.filter({ hasText: "KOSPI" }).innerText(), /24\s*N<30/);
    assert.equal(await rows.filter({ hasText: "SPY" }).getByText("N<30").count(), 0);
    assert.match(await perf.getByTestId("phase-performance-limit").innerText(), /고쳐진 OECD 선행지수와 물가로 다시 매긴 것/);
    assert.match(await perf.innerText(), /11월 말까지/);
    await shot(page, "regime-phase-kr-1440-dark");
    await crop(section(page, "regime-current"), "crop-current-kr-1440-dark");
    await crop(baseRates(page), "crop-base-rates-kr-1440-dark");
    await crop(section(page, "regime-performance"), "crop-performance-kr-1440-dark");
  });

  await check("US region: S&P 500 base rates, a sample-short cell and no US-basis badges", async () => {
    await openPhase(page, "us");
    for (const id of Object.keys(QUESTIONS)) {
      assert.equal((await page.locator(`h2#${id}`).innerText()).trim(), QUESTIONS[id], `${id} has no badge for US`);
    }
    const root = baseRates(page);
    assert.equal(await section(page, "regime-base-rates").locator("header p").first().innerText(), "조건부 기준률 · S&P 500");
    assert.match(await root.getByRole("region", { name: "데이터 상태" }).innerText(), /기준 (2026년 )?12월 8일\(미국\) 종가/);
    assert.equal(await root.getByTestId("base-rate-sentences").locator("p").count(), 6, "Five sentences and the tail");
    const volatility = cards(page).nth(2);
    assert.equal(await volatility.getByRole("heading", { level: 3 }).innerText(), "20일 변동성 백분위 80~95%");
    const last = volatility.getByTestId("base-rate-table").locator("tbody tr").last();
    assert.equal((await last.locator("td").last().innerText()).trim(), "표본 부족");
    assert.deepEqual(await volatility.getByRole("list", { name: "범례" }).getByRole("listitem").allInnerTexts(),
      ["지금 같은 상태였던 날", "아무 날", "표본 부족(판정 없음)"]);
    assert.match(await volatility.getByTestId("base-rate-row-250-cond").getAttribute("aria-label"), /, 표본 부족$/);
    const trend = cards(page).nth(1).getByTestId("base-rate-table").locator("tbody tr td:last-child");
    assert.deepEqual((await trend.allInnerTexts()).map((text) => text.trim()), ["▼ 낮음", "▼ 낮음", "▼ 낮음", "― 구별 안 됨"]);
    await root.getByText("방법·정의·한계", { exact: true }).click();
    assert.match(await root.innerText(), /빠진 거래일 점검 안 함/);
    await readsInKorean(page);
    await noOverflow(page);
    await crop(baseRates(page), "crop-base-rates-us-1440-dark");
  });

  await check("Gauge states: late input, missing input and the response before the new keys", async () => {
    modes.gauge = "stale";
    await openPhase(page, "us");
    let card = gauge(page);
    assert.match(await card.getByTestId("gauge-input").nth(2).innerText(), /지연 12일/);
    assert.match(await card.getByRole("region", { name: "데이터 상태" }).innerText(), /지연 1개/);
    await crop(section(page, "regime-current"), "crop-current-us-stale");
    modes.gauge = "missing";
    await page.reload();
    card = gauge(page);
    const empty = card.getByRole("status").filter({ hasText: "VIX 값이 없어 점수를 내지 않았습니다" });
    await empty.waitFor();
    assert.match(await empty.innerText(), /오류가 아니라 입력을 기다리는 상태입니다/);
    assert.equal(await card.getByRole("meter").count(), 0, "No score without every input");
    assert.equal(await card.getByRole("button", { name: "다시 시도" }).count(), 0, "Missing input is not an error");
    await crop(section(page, "regime-current"), "crop-current-us-missing");
    modes.gauge = "legacy";
    await page.reload();
    card = gauge(page);
    await card.getByRole("meter").waitFor();
    assert.equal(await card.getByRole("meter").getAttribute("aria-valuetext"), "45점");
    assert.equal(await card.getByTestId("gauge-bands").count(), 0, "No band scale without bands from the API");
    modes.gauge = "normal";
  });

  await check("Base-rate section: not built yet, failed, and the asset table before the baseline", async () => {
    modes.baseRates = "empty";
    modes.performance = "legacy";
    await page.goto("/regime?section=phase&region=kr");
    const empty = baseRates(page).getByRole("status").filter({ hasText: "조건부 기준률이 아직 만들어지지 않았습니다" });
    await empty.waitFor();
    assert.match(await empty.innerText(), /정기 회차\(21시\) 뒤 다시 확인/);
    await page.getByTestId("phase-performance-table").waitFor();
    assert.match(await section(page, "regime-performance").innerText(), /아무 달 기준선은 다음 정기 회차가 계산하면 표시됩니다\./);
    assert.match(await page.getByTestId("phase-performance-table").locator("tbody tr").first().innerText(), /—/);
    await noOverflow(page);
    modes.baseRates = "error";
    await page.reload();
    await baseRates(page).getByText("조건부 기준률을 불러오지 못했습니다").waitFor();
    await baseRates(page).getByRole("button", { name: "다시 시도" }).waitFor();
    // The rest of the tab is untouched by the failure.
    await page.getByTestId("gauge-input").nth(3).waitFor();
    await crop(baseRates(page), "crop-base-rates-error");
    modes.baseRates = "normal";
    modes.performance = "normal";
  });

  await check("Indicator cards carry a role line and a direction line; the NBER badge names who dates a recession", async () => {
    await openIndicators(page, "us");
    const captions = page.getByTestId("indicator-caption");
    assert.equal(await captions.count(), 6, "Five charts and the recession flag");
    assert.match(await captions.first().innerText(), /침체 표시\(USRECD\) · NBER가 정한 미국 침체 기간입니다\./);
    assert.match(await captions.first().innerText(), /최근 달의 0은 '침체 아님 확정'이 아닙니다\./);
    const badge = page.getByText("NBER 판정: 침체 아님(사후 발표)", { exact: true });
    await badge.waitFor();
    // A status badge with its ✓ (design layer 1 §3.2), not the up colour.
    assert.match(await badge.getAttribute("class"), /\bbadge-good\b/);
    assert.equal(await badge.locator("svg").count(), 1);
    const t10 = page.locator(".card").filter({ has: page.getByRole("heading", { name: "미 국채 장단기 금리차 (%p)" }) });
    assert.match(await t10.getByTestId("indicator-caption").innerText(), /장기 금리에서 단기 금리를 뺀 값입니다\.\s*0 아래면 역전입니다\./);
    // The caption adds no number cell: the CPI card still has a single value (the market-experience smoke reads it).
    const cpi = page.locator(".card").filter({ has: page.getByRole("heading", { name: "소비자물가 상승률 (전년동월 대비, %)" }) });
    assert.equal(await cpi.locator(".num").count(), 1);
    assert.match(await cpi.getByTestId("indicator-caption").innerText(), /연준의 2% 목표는 PCE 물가 기준입니다\./);
    await noOverflow(page);
    await shot(page, "regime-indicators-us-1440-dark");
    modes.recession = 1;
    await page.reload();
    await page.getByText("NBER 판정: 침체", { exact: true }).waitFor();
    assert.match(await page.getByText("NBER 판정: 침체", { exact: true }).getAttribute("class"), /\bbadge-bad\b/);
    modes.recession = null;
    await page.reload();
    await page.getByText("경기 관측값 없음", { exact: true }).waitFor();
    modes.recession = 0;
    await openIndicators(page, "kr");
    const kr = page.getByTestId("indicator-caption");
    assert.equal(await kr.count(), 4);
    assert.match(await kr.first().innerText(), /기준금리는 한국은행 정책 금리입니다\./);
    assert.match(await kr.nth(3).innerText(), /장기 추세 = 100이 되도록 조정합니다\./);
    await noOverflow(page);
    await shot(page, "regime-indicators-kr-1440-dark");
  });

  await check("Text keeps the 12px floor and writes negatives with the true minus", async () => {
    for (const region of ["kr", "us"]) {
      await openPhase(page, region);
      await noSmallText(page);
      await noAsciiMinus(page);
      await openIndicators(page, region);
      await noSmallText(page);
      await noAsciiMinus(page);
    }
  });

  await check("Desktop light theme keeps the same reading", async () => {
    await openPhase(page, "kr");
    await setTheme(page, "light");
    await noOverflow(page);
    await shot(page, "regime-phase-kr-1440-light");
    await crop(baseRates(page), "crop-base-rates-kr-1440-light");
    await crop(section(page, "regime-current"), "crop-current-kr-1440-light");
    await openIndicators(page, "us");
    await noOverflow(page);
    await shot(page, "regime-indicators-us-1440-light");
    await setTheme(page, "dark");
  });
  await desktop.close();

  await check("Phones at 390 and 320 in both themes: cards stack and nothing scrolls sideways", async () => {
    for (const width of [390, 320]) {
      const phoneContext = await contextFor({ width, height: 844 });
      const phone = await phoneContext.newPage();
      for (const theme of ["dark", "light"]) {
        await openPhase(phone, "kr");
        await setTheme(phone, theme);
        const [one, two] = await Promise.all([cards(phone).nth(0).boundingBox(), cards(phone).nth(1).boundingBox()]);
        assert.ok(two.y >= one.y + one.height, "State cards stack on a phone");
        const widths = await tiles(phone).evaluateAll((nodes) => nodes.map((node) => node.getBoundingClientRect().width));
        assert.equal(widths.length, 4);
        assert.ok(widths.every((tileWidth) => tileWidth <= width / 2), "Tiles sit two by two");
        await noOverflow(phone);
        await shot(phone, `regime-phase-kr-${width}-${theme}`);
        // The folded figures and episode tables open inside the card; a wide one scrolls in its own box, not the page.
        await cards(phone).first().getByText("그림 수치 보기", { exact: true }).click();
        await cards(phone).first().getByText("구간 9개 보기", { exact: true }).click();
        await noOverflow(phone);
        await crop(baseRates(phone), `crop-base-rates-kr-${width}-${theme}`);
        await crop(section(phone, "regime-current"), `crop-current-kr-${width}-${theme}`);
        await crop(section(phone, "regime-performance"), `crop-performance-kr-${width}-${theme}`);
        // A tap focuses a chart row and opens its tooltip inside the card.
        const row = cards(phone).first().getByTestId("base-rate-row-250-cond");
        await row.focus();
        const tip = cards(phone).first().getByRole("tooltip");
        await tip.waitFor();
        const [tipBox, cardBox] = await Promise.all([tip.boundingBox(), cards(phone).first().boundingBox()]);
        assert.ok(tipBox.x >= cardBox.x && tipBox.x + tipBox.width <= cardBox.x + cardBox.width + 1, "Tooltip stays in the card");
        await row.blur();
        await noOverflow(phone);
        for (const country of ["us", "kr"]) {
          await openIndicators(phone, country);
          await noOverflow(phone);
          await shot(phone, `regime-indicators-${country}-${width}-${theme}`);
        }
      }
      await phoneContext.close();
    }
  });

  assert.deepEqual(errors, [], "No uncaught browser errors");
  await writeFile(`${output}/results.json`, JSON.stringify({ passed: results, screenshots: shots, browserErrors: errors }, null, 2));
  console.log(`${results.length} checks passed. Screenshots: ${output}`);
} finally {
  await browser.close();
}
