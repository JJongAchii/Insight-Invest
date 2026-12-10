// @ts-check
// Page notes on a document's reading aid, the reader's first chunk, and the conclusion headings of the institutions
// overview (institutions spec 2026-12-10 §3, §4). Pure functions; the screens draw.
import { josa } from "./koText.mjs";

/**
 * Articles (html) and podcast episodes are read as text parts, with no archived file to open.
 * @param {string | null | undefined} format
 */
export function isWebFormat(format) {
  return format === "html" || format === "podcast";
}

/**
 * Up to `max` distinct pages an item's evidence cites, in page order. The quoted sentences are never shown.
 * @param {{ page?: number | null }[] | null | undefined} evidence
 * @param {number} [max]
 * @returns {number[]}
 */
export function pageRefs(evidence, max = 3) {
  const pages = (evidence ?? [])
    .map((line) => line?.page)
    .filter((page) => typeof page === "number" && Number.isInteger(page) && page >= 1);
  return [...new Set(/** @type {number[]} */ (pages))].sort((a, b) => a - b).slice(0, max);
}

/**
 * A page note's words: "p.4" for a PDF page, "부분 4" for a part of an article's or episode's text.
 * @param {string | null | undefined} format
 * @param {number} page
 */
export function pageLabel(format, page) {
  return isWebFormat(format) ? `부분 ${page}` : `p.${page}`;
}

/**
 * Where a page note goes: the reader in the app when the text can be read there, otherwise the original (a PDF at
 * its page). Null when there is nowhere to go.
 * @param {number} page
 * @param {{ docId: string, reader: boolean, url?: string | null, format?: string | null }} doc
 */
export function pageHref(page, { docId, reader, url, format }) {
  if (reader) return `/institutions/docs/${docId}/read?page=${page}`;
  if (!url) return null;
  return isWebFormat(format) ? url : `${url.split("#")[0]}#page=${page}`;
}

/**
 * ?page=N of the reader as a page number, or null for anything but a whole number from 1.
 * @param {string | string[] | null | undefined} value
 */
export function readerPage(value) {
  const text = Array.isArray(value) ? value[0] : value;
  if (typeof text !== "string" || !/^\d{1,6}$/.test(text.trim())) return null;
  const page = Number(text);
  return page >= 1 ? page : null;
}

/**
 * The first page of the reader's chunk that holds `page` (chunks of `size` from page 1).
 * @param {number | null | undefined} page
 * @param {number} size
 */
export function chunkStart(page, size) {
  if (!page || page < 1) return 1;
  return Math.floor((page - 1) / size) * size + 1;
}

/**
 * The earlier of when a document was first seen and when it says it was published, as the briefing dates it.
 * @param {{ first_seen_at: string, published_at?: string | null, issue_date?: string | null }} doc
 */
export function documentDate(doc) {
  const published = doc.published_at || doc.issue_date;
  if (!published) return doc.first_seen_at;
  const seen = Date.parse(doc.first_seen_at);
  const stated = Date.parse(published);
  if (Number.isNaN(stated)) return doc.first_seen_at;
  return Number.isNaN(seen) || stated < seen ? published : doc.first_seen_at;
}

/**
 * @typedef {{
 *   name: string,
 *   stances: string[],
 *   counts: number[],
 *   agreement: "consensus" | "disagreement" | null,
 * }} SummaryTopic
 */

/**
 * The sentences above the overview's latest stances (spec §4), numbers only: up to two agreeing topics with at
 * least four institutions, the most institutions first, then the most divided topic.
 * "미국 주식은 9곳 중 7곳이 '확대'입니다." "미국 경기는 견조 4·둔화 4로 엇갈립니다." None when neither exists.
 * @param {SummaryTopic[]} topics
 * @returns {string[]}
 */
export function overviewSentences(topics) {
  const sized = topics.map((topic) => ({ topic, n: topic.counts.reduce((sum, count) => sum + count, 0) }));
  const byCount = (/** @type {{ n: number }} */ a, /** @type {{ n: number }} */ b) => b.n - a.n;
  const agreeing = sized
    .filter(({ topic, n }) => topic.agreement === "consensus" && n >= 4)
    .sort(byCount)
    .slice(0, 2);
  const divided = sized
    .filter(({ topic, n }) => topic.agreement === "disagreement" && n > 0)
    .sort(byCount)
    .slice(0, 1);
  const lines = agreeing.map(({ topic, n }) => {
    const most = Math.max(...topic.counts);
    const stance = topic.stances[topic.counts.indexOf(most)];
    const subject = `${topic.name}${josa(topic.name, "은/는")}`;
    return most === n ? `${subject} ${n}곳 모두 '${stance}'입니다.` : `${subject} ${n}곳 중 ${most}곳이 '${stance}'입니다.`;
  });
  for (const { topic } of divided) {
    const parts = topic.counts.flatMap((count, index) => (count > 0 ? [`${topic.stances[index]} ${count}`] : []));
    const last = parts[parts.length - 1];
    lines.push(`${topic.name}${josa(topic.name, "은/는")} ${parts.join("·")}${josa(last, "으로/로")} 엇갈립니다.`);
  }
  return lines;
}

/**
 * The changes panel's title (spec §4): "이번 주 바뀐 것 · 입장 3건 · 전망 2건", a part left out at zero.
 * @param {number} views
 * @param {number} forecasts
 */
export function changesTitle(views, forecasts) {
  const parts = ["이번 주 바뀐 것"];
  if (views > 0) parts.push(`입장 ${views}건`);
  if (forecasts > 0) parts.push(`전망 ${forecasts}건`);
  return parts.join(" · ");
}
