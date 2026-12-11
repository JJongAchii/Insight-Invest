// @ts-check
// The /home devices as pure functions (home spec 2026-12-10 §4–§6): the indicator strip's baselines, the rule
// sentences above the market map, and the claim kinds. The screen formats and draws; nothing here fetches.
import { fmtAsOf, isMonthOnly, josa } from "./koText.mjs";

/** Sessions in the 52-week window of an index tile. */
export const SESSIONS_52W = 250;
const DAY_MS = 86_400_000;
/** @type {Record<"KOSPI" | "KOSDAQ", string>} */
const NAMES = { KOSPI: "코스피", KOSDAQ: "코스닥" };

/**
 * The market map table's signed number with the true minus: "+1.40", "−0.36" (design layer 2 §2). The rule
 * sentences use it so a number reads the same in a sentence and in the table below it (spec §6).
 * @param {number} value
 * @param {number} [digits]
 */
export const signed = (value, digits = 2) => {
  const text = Math.abs(value).toFixed(digits);
  return Number(text) === 0 ? text : `${value > 0 ? "+" : "−"}${text}`;
};

/**
 * "2026-12-09" moved by whole days and years, as "YYYY-MM-DD". 29 February a year away reads 28 February.
 * @param {string} iso
 * @param {{ days?: number, years?: number }} shift
 */
export function shiftDate(iso, { days = 0, years = 0 }) {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  let time = Date.UTC(y + years, m - 1, d);
  if (new Date(time).getUTCMonth() !== m - 1) time = Date.UTC(y + years, m, 0);
  return new Date(time + days * DAY_MS).toISOString().slice(0, 10);
}

/**
 * The last point dated on or before `date`. Points are sorted oldest first.
 * @template {{ date: string }} T
 * @param {T[]} points
 * @param {string} date
 * @returns {T | null}
 */
export function atOrBefore(points, date) {
  /** @type {T | null} */
  let found = null;
  for (const point of points) {
    if (point.date > date) break;
    found = point;
  }
  return found;
}

// ── Indicator strip (spec §4) ────────────────────────────────────────────────────────────────────────────────────

/**
 * @typedef {{ date: string, close: number }} Close
 * @typedef {{
 *   asOf: string,
 *   close: number,
 *   changePct: number | null,
 *   position: number | null,
 *   fromHigh: number | null,
 *   yearAgo: { date: string, close: number, change: number } | null,
 *   spark: number[],
 * }} IndexStats
 *   changePct: on the previous close, in percent. position: where the close sits in the last 250 sessions, 0 at the
 *   low and 100 at the high. fromHigh and yearAgo.change: fractions (−0.031 = −3.1%).
 */

/**
 * Baselines of an index tile from settled closes through `through` (inclusive; every close when omitted). The 52-week
 * range is the last 250 sessions; with fewer, the position and the distance from the high stay null ('—'). A year
 * back is that day a year before the last close, or the last session before it.
 * @param {Close[]} rows
 * @param {string} [through]
 * @returns {IndexStats | null}
 */
export function indexStats(rows, through) {
  const closes = rows
    .filter((row) => Number.isFinite(row.close) && row.close > 0 && (!through || row.date <= through))
    .sort((a, b) => a.date.localeCompare(b.date));
  const last = closes.at(-1);
  if (!last) return null;
  const previous = closes.at(-2);
  const window = closes.slice(-SESSIONS_52W).map((row) => row.close);
  const high = Math.max(...window);
  const low = Math.min(...window);
  const full = window.length >= SESSIONS_52W;
  const base = atOrBefore(closes, shiftDate(last.date, { years: -1 }));
  return {
    asOf: last.date,
    close: last.close,
    changePct: previous ? (last.close / previous.close - 1) * 100 : null,
    position: full && high > low ? ((last.close - low) / (high - low)) * 100 : null,
    fromHigh: full ? last.close / high - 1 : null,
    yearAgo: base ? { date: base.date, close: base.close, change: last.close / base.close - 1 } : null,
    spark: window,
  };
}

/**
 * @typedef {{
 *   active?: boolean,
 *   is_open?: boolean,
 *   trade_date?: string,
 *   as_of?: string,
 *   indices?: { key: string, level: number, chg_pct: number | null }[],
 * }} IntradayLike
 * @typedef {{
 *   value: number | null,
 *   changePct: number | null,
 *   asOf: string | null,
 *   live: boolean,
 *   open: boolean,
 *   stats: IndexStats | null,
 * }} IndexQuote
 *   live: the value is the delayed KRX snapshot rather than the settled close; open: the market was open at it.
 */

/**
 * What an index tile shows. The delayed intraday snapshot wins while its day is newer than the last settled close,
 * or is the same day with the market open; a delayed snapshot never overwrites a newer settled close. With the
 * snapshot the baselines stand on the settled closes before its day, which the tile says ('정산 기준').
 * @param {Close[]} rows settled closes of this index
 * @param {IntradayLike | null | undefined} intraday
 * @param {string} market
 * @returns {IndexQuote}
 */
export function indexQuote(rows, intraday, market) {
  const settled = indexStats(rows);
  const snapshot = intraday?.active
    ? intraday.indices?.find((index) => index.key === market && Number.isFinite(index.level))
    : undefined;
  const day = intraday?.trade_date;
  if (snapshot && day && (!settled || day > settled.asOf || (day === settled.asOf && intraday?.is_open))) {
    return {
      value: snapshot.level,
      changePct: snapshot.chg_pct ?? null,
      asOf: intraday?.as_of ?? day,
      live: true,
      open: Boolean(intraday?.is_open),
      stats: indexStats(rows, shiftDate(day, { days: -1 })),
    };
  }
  return {
    value: settled?.close ?? null,
    changePct: settled?.changePct ?? null,
    asOf: settled?.asOf ?? null,
    live: false,
    open: false,
    stats: settled,
  };
}

/**
 * @typedef {{ date: string, value: number }} Point
 * @typedef {{ data?: Point[] | null, latest?: number | null, as_of?: string | null }} WeeklySeries
 * @typedef {{ date: string, value: number, change: number }} Comparison
 * @typedef {{
 *   latest: number,
 *   asOf: string | null,
 *   since: number | null,
 *   pctile: number | null,
 *   weekAgo: Comparison | null,
 *   yearAgo: Comparison | null,
 *   lastChange: { date: string, delta: number } | null,
 *   points: Point[],
 * }} WeeklyStats
 *   since: the year of the first point. pctile: share of the weekly points at or below today's value, 0–100.
 *   change: today's value minus the compared point's. lastChange: the first week with the current value.
 */

/**
 * Baselines of a weekly ECOS series. Its points are labelled by the week's Friday, so the last label can fall after
 * `as_of`; every comparison therefore takes the last point on or before its date counted back from `as_of`.
 * @param {WeeklySeries | null | undefined} series
 * @returns {WeeklyStats | null}
 */
export function weeklyStats(series) {
  const points = (series?.data ?? [])
    .filter((point) => Number.isFinite(point.value) && typeof point.date === "string")
    .sort((a, b) => a.date.localeCompare(b.date));
  const given = series?.latest;
  const latest = typeof given === "number" && Number.isFinite(given) ? given : points.at(-1)?.value;
  if (latest === undefined) return null;
  const asOf = series?.as_of ?? null;
  const day = asOf && /^\d{4}-\d{2}-\d{2}/.test(asOf) ? asOf.slice(0, 10) : null;
  /** @param {string} date @returns {Comparison | null} */
  const compare = (date) => {
    const point = atOrBefore(points, date);
    return point ? { date: point.date, value: point.value, change: latest - point.value } : null;
  };
  /** @type {{ date: string, delta: number } | null} */
  let lastChange = null;
  for (let i = points.length - 1; i > 0; i -= 1) {
    if (points[i].value !== points[i - 1].value) {
      lastChange = { date: points[i].date, delta: points[i].value - points[i - 1].value };
      break;
    }
  }
  return {
    latest,
    asOf,
    since: points.length ? Number(points[0].date.slice(0, 4)) : null,
    pctile: points.length ? (points.filter((point) => point.value <= latest).length / points.length) * 100 : null,
    weekAgo: day ? compare(shiftDate(day, { days: -7 })) : null,
    yearAgo: day ? compare(shiftDate(day, { years: -1 })) : null,
    lastChange,
    points,
  };
}

/**
 * The small line of a weekly tile: the weekly values of the last `weeks` weeks through as_of, ending on today's value.
 * @param {WeeklyStats | null} stats
 * @param {number} weeks
 * @returns {number[]}
 */
export function weeklySpark(stats, weeks) {
  if (!stats) return [];
  const end = stats.asOf?.slice(0, 10) ?? stats.points.at(-1)?.date;
  if (!end) return [stats.latest];
  const start = shiftDate(end, { days: -7 * weeks });
  const shown = stats.points.filter((point) => point.date > start && point.date <= end);
  const values = shown.map((point) => point.value);
  return shown.at(-1)?.date === end ? values : [...values, stats.latest];
}

// ── Rule sentences above the market map (spec §6) ───────────────────────────────────────────────────────────────

/**
 * @typedef {{ name: string, chg_pct: number, contrib_pp?: number, multiple?: number }} MapStockLike
 * @typedef {{
 *   top10_share: number | null,
 *   breadth: { up: number, down: number },
 *   contributors: { up: MapStockLike[], down: MapStockLike[] },
 * }} MapMarketLike
 * @typedef {{
 *   state?: string,
 *   indices?: Partial<Record<"KOSPI" | "KOSDAQ", { level: number | null, chg_pct: number | null }>>,
 *   markets?: Partial<Record<"KOSPI" | "KOSDAQ", MapMarketLike>>,
 *   value_spikes?: MapStockLike[],
 *   value_spikes_state?: string,
 *   groups?: { name: string, direction: "up" | "down", members: unknown[] }[],
 * }} MapLike
 * @typedef {string | { stock: string }} SentencePart
 *   A stock is its own part so the screen can link the day's article on it after the sentence.
 * @typedef {{ id: string, parts: SentencePart[] }} MapSentence
 */

/** Map states whose numbers are today's session. "previous" is the last session before today's open. */
const TODAY = new Set(["latest", "delayed", "closed"]);
const count = (/** @type {number} */ n) => n.toLocaleString("ko-KR");

/**
 * The rule sentences above the market map, made from the map alone with fixed templates — no model.
 * 1. For each market, the bigger move first: the index change and the stock that moved it most, then the top-10 share.
 * 2. Only where the index and the counts of rising and falling stocks point opposite ways: that split.
 * 3. The stock where trading crowded most against its usual day; with none, the first theme that moved together.
 * Nothing when today's market has not opened or there is no map.
 * @param {MapLike | null | undefined} map
 * @returns {MapSentence[]}
 */
export function mapSentences(map) {
  if (!map?.markets || !map.indices || (map.state && !TODAY.has(map.state))) return [];
  /** @type {{ key: "KOSPI" | "KOSDAQ", name: string, change: number, market: MapMarketLike }[]} */
  const moves = [];
  for (const key of /** @type {const} */ (["KOSPI", "KOSDAQ"])) {
    const change = map.indices[key]?.chg_pct;
    const market = map.markets[key];
    if (market && typeof change === "number" && Number.isFinite(change)) moves.push({ key, name: NAMES[key], change, market });
  }
  moves.sort((a, b) => Math.abs(b.change) - Math.abs(a.change));

  /** @type {MapSentence[]} */
  const sentences = [];
  for (const { key, name, change, market } of moves) {
    const head = `${name}${josa(name, "은/는")} ${signed(change)}%입니다.`;
    const share = market.top10_share;
    const top10 = typeof share === "number" && Number.isFinite(share)
      ? `지수 움직임의 ${Math.round(share * 100)}%가 상위 10종목에서 나왔습니다.`
      : null;
    const lead = change > 0 ? market.contributors.up[0] : change < 0 ? market.contributors.down[0] : undefined;
    if (lead) {
      // The verb carries the direction, so the size goes without a sign: '0.79%p 끌어올려'.
      const pp = lead.contrib_pp;
      const moved = typeof pp === "number" && Number.isFinite(pp)
        ? `${josa(lead.name, "이/가")} 지수를 ${Math.abs(pp).toFixed(2)}%p ${change > 0 ? "끌어올려" : "끌어내려"} 기여가 가장 컸`
        : "의 기여가 가장 컸";
      sentences.push({
        id: `lead-${key}`,
        parts: [`${head} `, { stock: lead.name }, `(${signed(lead.chg_pct)}%)${moved}${top10 ? `고, ${top10}` : "습니다."}`],
      });
    } else {
      sentences.push({ id: `lead-${key}`, parts: [top10 ? `${head} ${top10}` : head] });
    }
  }

  for (const { key, name, change, market } of moves) {
    const { up, down } = market.breadth;
    const topic = `${name}${josa(name, "은/는")}`;
    if (change > 0 && down > up) {
      sentences.push({
        id: `split-${key}`,
        parts: [`${topic} 지수가 올랐지만 내린 종목(${count(down)})이 오른 종목(${count(up)})보다 많습니다 — 소수 대형주가 지수를 끌어올렸습니다.`],
      });
    } else if (change < 0 && up > down) {
      sentences.push({
        id: `split-${key}`,
        parts: [`${topic} 지수가 내렸지만 오른 종목(${count(up)})이 내린 종목(${count(down)})보다 많습니다 — 소수 대형주가 지수를 끌어내렸습니다.`],
      });
    }
  }

  /** @type {(MapStockLike & { multiple: number }) | undefined} */
  let crowded;
  if (map.value_spikes_state === "ready") {
    for (const stock of map.value_spikes ?? []) {
      const multiple = stock.multiple;
      if (typeof multiple === "number" && Number.isFinite(multiple) && (!crowded || multiple > crowded.multiple)) {
        crowded = { ...stock, multiple };
      }
    }
  }
  const theme = map.groups?.[0];
  if (crowded) {
    sentences.push({
      id: "crowd",
      parts: [
        "평소보다 거래가 가장 몰린 종목은 ",
        { stock: crowded.name },
        `(평소 하루치의 ${crowded.multiple.toFixed(1)}배, ${signed(crowded.chg_pct)}%)입니다.`,
      ],
    });
  } else if (theme) {
    // The map groups a theme at ±7% or more (server GROUP_MOVE_PCT), so the sentence says 이상 like the map's chip.
    sentences.push({
      id: "theme",
      parts: [`${theme.name} ${theme.members.length}종목이 함께 7% 이상 ${theme.direction === "up" ? "올랐습니다" : "내렸습니다"}.`],
    });
  }
  return sentences;
}

/**
 * A sentence as plain text, stock names included.
 * @param {MapSentence} sentence
 */
export const sentenceText = (sentence) =>
  sentence.parts.map((part) => (typeof part === "string" ? part : part.stock)).join("");

// ── Claim kinds (spec §5) ───────────────────────────────────────────────────────────────────────────────────────

/** @typedef {"사실" | "추정" | "전망" | "해석"} ClaimKind */

// The note generator labels evidence by where it came from (데이터·보도·해석). The home shows what kind of claim it
// is and moves the origin beside the tag: KRX for data, the publishers' links for reports. 추정 has no writer yet;
// when the generator starts to write it, it arrives through this line.
/** @type {Record<string, { kind: ClaimKind, krx: boolean }>} */
const NOTE_CLAIMS = {
  데이터: { kind: "사실", krx: true },
  보도: { kind: "사실", krx: false },
  해석: { kind: "해석", krx: false },
  추정: { kind: "추정", krx: false },
};

/**
 * The claim kind of a note's evidence label, and whether its origin reads 'KRX'. A label the screen does not know is
 * never shown as a fact.
 * @param {string} label
 * @returns {{ kind: ClaimKind, krx: boolean }}
 */
export function claimOf(label) {
  return NOTE_CLAIMS[label] ?? { kind: "해석", krx: false };
}

/**
 * Claim kinds given by place rather than by a label (spec §5; the closing reading's passages are interpretations
 * written from press reports, like the note's 해석).
 * @type {Readonly<Record<"watch" | "mapSentence" | "horizonSummary" | "horizonEvidence" | "leadPassage", ClaimKind>>}
 */
export const PLACE_CLAIMS = Object.freeze({
  watch: "전망",
  mapSentence: "사실",
  horizonSummary: "해석",
  horizonEvidence: "사실",
  leadPassage: "해석",
});

// ── Time-horizon cards (spec §8) ────────────────────────────────────────────────────────────────────────────────

/**
 * The as-of a time-horizon card states once in its head: the newest among its evidence. A month ("2026-11") counts
 * as that month, so a daily 12월 9일 is newer than the November release. Null when none is known.
 * @param {(string | null | undefined)[]} values
 * @returns {string | null}
 */
export function newestAsOf(values) {
  /** @type {string | null} */
  let newest = null;
  for (const value of values) if (typeof value === "string" && value && (!newest || value > newest)) newest = value;
  return newest;
}

/**
 * An as-of in a card: the one date format, with '월간' after a month so a monthly release does not read as a day
 * in that month ("11월 월간"). "미확인" when the value is missing.
 * @param {string | null | undefined} value
 * @param {{ relativeTo?: string | null }} [options]
 */
export function asOfText(value, options) {
  if (!value) return "미확인";
  return `${fmtAsOf(value, options)}${isMonthOnly(value) ? " 월간" : ""}`;
}
