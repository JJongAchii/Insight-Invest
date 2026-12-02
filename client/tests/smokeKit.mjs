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
