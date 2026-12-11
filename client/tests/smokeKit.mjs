// Shared Playwright helpers for the smoke scripts — the same context setup, visibility, overflow and capture steps
// as marketExperience.smoke.mjs. Run against a local production server built and started with
// SITE_ACCESS_HASH = sha256("insight-local-ui-review"); every backend request is answered by a fixture.
import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";

export const ACCESS_CODE = "insight-local-ui-review";

/** UI_BASE_URL or the default local server. Anything but a local host is refused. */
export function localBaseURL(fallback = "http://127.0.0.1:3107") {
  const baseURL = process.env.UI_BASE_URL || fallback;
  assert.ok(
    ["127.0.0.1", "localhost"].includes(new URL(baseURL).hostname),
    "Run against a local test server only",
  );
  return baseURL;
}

/** UI_OUTPUT_DIR or the fallback, created if missing. */
export async function outputDir(fallback) {
  const output = process.env.UI_OUTPUT_DIR || fallback;
  await mkdir(output, { recursive: true });
  return output;
}

/**
 * A browser context whose /api/backend/* requests are answered by `answer(path, url, request)` (path is the part
 * after /api/backend/). A payload with `__status` other than 200 is sent as that status with `{detail}`.
 * Uncaught page errors are pushed to `errors`.
 */
export async function newSmokeContext(browser, { baseURL, viewport, errors, answer }) {
  const context = await browser.newContext({
    baseURL,
    viewport,
    serviceWorkers: "block",
    reducedMotion: "reduce",
  });
  // Fixture requests must bypass the PWA cache. Represent an unsupported browser
  // instead of Playwright's blocked register() resolving with no registration.
  await context.addInitScript(() => {
    Reflect.deleteProperty(Navigator.prototype, "serviceWorker");
  });
  await context.addCookies([{ name: "ii_access", value: ACCESS_CODE, url: baseURL }]);
  await context.route("**/api/backend/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname.split("/api/backend/")[1];
    const payload = await answer(path, url, route.request());
    const status = payload?.__status ?? 200;
    await route.fulfill({
      status,
      contentType: "application/json",
      body: JSON.stringify(status === 200 ? payload : { detail: payload.detail }),
    });
  });
  context.on("page", (page) => {
    page.on("pageerror", (error) => errors.push(error.message));
  });
  return context;
}

export async function visible(page, text) {
  await page.getByText(text, { exact: false }).first().waitFor({ state: "visible" });
}

export async function noOverflow(page) {
  assert.ok(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    "Page must not scroll horizontally",
  );
}

// Design layer 2 (spec 2026-12-11 §1, §2, §6): no visible text under the 12px floor, and no negative number written
// with the ASCII hyphen-minus instead of "−". Text a reader cannot see (display: none, visibility: hidden, the
// one-pixel screen-reader text) is skipped; SVG chart text counts.
/**
 * KRW amounts in a table column read in one unit (design layer 2 §2): 조 when the column's largest amount reaches
 * 1조 and every amount that does not round to 0억 reads at least 0.1조, otherwise 억. Mirrors krwUnitFor.
 */
export function krwUnitOf(values) {
  const shown = values.filter((value) => value != null && Math.round(Math.abs(value) / 1e8) !== 0).map(Math.abs);
  return shown.length && Math.max(...shown) >= 1e12 && Math.min(...shown) >= 1e11 ? "조" : "억";
}

const krwDigits = (value, unit) =>
  unit === "조"
    ? (Math.round(Math.abs(value) / 1e11) / 10).toLocaleString("ko-KR", { minimumFractionDigits: 1, maximumFractionDigits: 1 })
    : Math.round(Math.abs(value) / 1e8).toLocaleString("ko-KR");

/** A signed amount as a cell of a column in `unit` shows it: "+26,000억", "−0.4조", "0억". */
export function krwIn(value, unit) {
  const digits = krwDigits(value, unit);
  return Number(digits.replace(/,/g, "")) === 0 ? `0${unit}` : `${value > 0 ? "+" : "−"}${digits}${unit}`;
}

/** An unsigned size as a cell of a column in `unit` shows it: "74.5조", "1,286억". */
export function krwSizeIn(value, unit) {
  const digits = krwDigits(value, unit);
  return `${Number(digits.replace(/,/g, "")) === 0 ? "0" : digits}${unit}`;
}

export const FLOOR_PX = 12;

/** Visible text in the page: each text node's parent with its font size, and the text of its direct text nodes. */
async function visibleText(page) {
  return page.evaluate(() => {
    const runs = new Map();
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const parent = node.parentElement;
      if (!node.data.trim() || !parent || runs.has(parent) || parent.closest("script, style, noscript, template")) continue;
      const style = getComputedStyle(parent);
      const rect = parent.getBoundingClientRect();
      if (style.visibility === "hidden" || parent.getClientRects().length === 0 || (rect.width <= 1 && rect.height <= 1)) continue;
      // React writes `{a}-{b}` as three text nodes; their parent's direct text reads them as one.
      const text = [...parent.childNodes].filter((child) => child.nodeType === Node.TEXT_NODE).map((child) => child.data).join("");
      runs.set(parent, { text: text.trim().replace(/\s+/g, " "), size: parseFloat(style.fontSize), tag: parent.tagName.toLowerCase() });
    }
    return [...runs.values()];
  });
}

/** Every visible text is at least `floor` px. Fails with the first ten that are not. */
export async function noSmallText(page, floor = FLOOR_PX) {
  const small = (await visibleText(page)).filter((run) => run.size < floor - 0.01);
  assert.deepEqual(small.slice(0, 10), [], `Visible text below ${floor}px`);
}

// A hyphen right before a digit with no letter or digit before it: " -3%", "(-0.2". Dates, codes and ranges
// (2026-12-11, 10-K, 1-3, D-3) have a letter or digit before the hyphen and pass.
const ASCII_MINUS = /(^|[^\p{L}\p{N}])-(?=\d)/u;

/** No visible number is written with the ASCII hyphen-minus as its sign. Fails with the first ten. */
export async function noAsciiMinus(page) {
  const found = (await visibleText(page)).filter((run) => ASCII_MINUS.test(run.text)).map((run) => run.text);
  assert.deepEqual(found.slice(0, 10), [], "Negative numbers written with the ASCII hyphen-minus");
}

// A full-page shot keeps fixed bars where the first viewport put them — the market ticker and the phone bottom
// navigation then cover the middle of the page. They are removed while the shot is taken so the content under them
// shows (fixed, so nothing else moves). `display` rather than `visibility`: the ticker's cross-origin TradingView frame
// keeps painting its caption under a hidden parent.
const FIXED_BARS = 'aside[aria-label="글로벌 시장 시세"], nav[aria-label="주요 탐색"] { display: none !important; }';

export async function capture(page, output, name) {
  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    window.scrollTo({ top: 0, behavior: "instant" });
  });
  await page.waitForFunction(() => window.scrollY === 0);
  await page.screenshot({ path: `${output}/${name}.png`, fullPage: true, style: FIXED_BARS });
}
