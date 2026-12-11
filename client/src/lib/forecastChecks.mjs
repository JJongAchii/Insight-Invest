// @ts-check
// Institutional forecasts against our own data (institutions spec 2026-12-10 §2.4): a forecast in words, the
// position chip beside it, the head sentences and the verdict line of the forecast screen, and the marks of its
// chart. Pure functions; the screens draw and nothing here fetches. The server judges (`check`); these only word it.
import { asOfParts, fmtAsOf, josa } from "./koText.mjs";

const MINUS = "−";
/** @type {Record<string, string>} */
const HALF = { H1: "상반기", H2: "하반기" };
/** @type {Record<string, string>} */
const UNIT_PREFIX = { usd: "$", usd_per_bbl: "$", usd_per_oz: "$" };
/** @type {Record<string, string>} */
const UNIT_SUFFIX = { pct: "%", krw: "원", jpy: "엔", usd_per_bbl: "/배럴", usd_per_oz: "/온스" };
/** Decimal places of our own value by unit; an index reads in whole points from 1,000 up. */
/** @type {Record<string, number>} */
const ACTUAL_DIGITS = { usd: 4, jpy: 2, krw: 1, pct: 2 };
/** Macro variables observed by quarter; the rest are monthly (FRED GDPC1 against CPIAUCSL). */
const QUARTERLY = new Set(["us_real_gdp"]);

/**
 * @typedef {"within" | "above" | "below"} Position
 * @typedef {{ value: number, date: string }} Observation
 * @typedef {{
 *   state: "open" | "ended" | "awaiting" | "basis_differs" | "observed_only" | "no_data",
 *   position: Position | null,
 *   distance: number | null,
 *   distance_unit: "pct" | "pp" | null,
 *   period_end: string | null,
 *   weekdays_left: number | null,
 *   actual: Observation | null,
 * }} ForecastCheck
 * @typedef {{
 *   doc: { firm: string, date: string },
 *   period: string,
 *   basis: string,
 *   value: number,
 *   value_high: number | null,
 *   unit: string,
 *   check?: ForecastCheck,
 * }} CheckedForecast
 * @typedef {{ period: string, basis: string, unit: string, min: number, max: number, items: CheckedForecast[] }} ForecastGroup
 * @typedef {{
 *   variable: string | null,
 *   kind: "level" | "macro" | "none",
 *   source: string | null,
 *   unit: string | null,
 *   latest: Observation | null,
 *   series: Observation[],
 * }} ForecastActual
 */

/** Digits with separators and the true minus: number(−0.5, 2) → "−0.5". */
const number = (/** @type {number} */ value, /** @type {number} */ digits) => {
  const text = Math.abs(value).toLocaleString("en-US", { maximumFractionDigits: digits });
  return value < 0 && Number(text.replace(/,/g, "")) !== 0 ? `${MINUS}${text}` : text;
};

/** @param {string} body @param {string} unit */
const withUnit = (body, unit) => `${UNIT_PREFIX[unit] ?? ""}${body}${UNIT_SUFFIX[unit] ?? ""}`;

/**
 * A forecast as a point or a range: forecastValue(7800, 8000, "index") → "7,800–8,000".
 * @param {number} value
 * @param {number | null | undefined} high
 * @param {string} unit
 */
export function forecastValue(value, high, unit) {
  const low = number(value, 2);
  const body = high === null || high === undefined ? low : `${low}–${number(high, 2)}`;
  return withUnit(body, unit);
}

/**
 * "2027년", "2027년 2분기" or "2027년 상반기" for a forecast period (2027, 2027-Q2, 2027-H1).
 * @param {string} period
 */
function periodLabel(period) {
  const match = /^(\d{4})(?:-(Q[1-4]|H[12]))?$/.exec(period);
  if (!match) return { label: period, year: period, part: "" };
  const [, year, part = ""] = match;
  const tail = part.startsWith("Q") ? ` ${part[1]}분기` : part ? ` ${HALF[part]}` : "";
  return { label: `${year}년${tail}`, year, part };
}

/**
 * A forecast's period and basis in words: "2027년 말", "향후 12개월", "2027년 · 기준 불명".
 * @param {string} period
 * @param {string} basis
 */
export function forecastWhen(period, basis) {
  const { label, year, part } = periodLabel(period);
  switch (basis) {
    case "year_end":
      return `${label} 말`;
    case "annual_average":
      return `${label} 평균`;
    case "q4_over_q4":
      return `${part === "Q4" ? label : `${year}년 4분기`} · 전년 4분기 대비`;
    case "next_12_months":
      return "향후 12개월";
    default:
      return `${label} · 기준 불명`;
  }
}

/**
 * The last day of a forecast period, as the server counts it: "2026" → "2026-12-31", "2027-Q2" → "2027-06-30".
 * @param {string} period
 * @returns {string | null}
 */
export function periodEnd(period) {
  const match = /^(20\d{2})(?:-(Q[1-4]|H[12]))?$/.exec(period);
  if (!match) return null;
  const [, year, part] = match;
  const month = !part ? 12 : part[0] === "Q" ? Number(part[1]) * 3 : part === "H1" ? 6 : 12;
  const day = new Date(Date.UTC(Number(year), month, 0)).getUTCDate();
  return `${year}-${String(month).padStart(2, "0")}-${day}`;
}

/**
 * Our own value in the forecast's unit: 7,257 (an index from 1,000 up), 5.01%, $1.0841, 160.55엔.
 * @param {number} value
 * @param {string} unit
 * @param {number} [digits] decimal places instead of the unit's own
 */
export function actualValue(value, unit, digits) {
  const places = digits ?? (unit === "index" ? (Math.abs(value) >= 1000 ? 0 : 2) : ACTUAL_DIGITS[unit] ?? 2);
  return withUnit(number(value, places), unit);
}

/** @param {number} value @param {number} digits */
function signed(value, digits) {
  const text = Math.abs(value).toFixed(digits);
  if (Number(text) === 0) return text;
  return `${value > 0 ? "+" : MINUS}${text}`;
}

/**
 * The change still needed, or the miss: "+7.5%" for a level, "−0.26%p" for a rate in points.
 * @param {number | null | undefined} distance
 * @param {"pct" | "pp" | null | undefined} unit
 */
export function distanceText(distance, unit) {
  if (distance === null || distance === undefined || !Number.isFinite(distance)) return "";
  return unit === "pp" ? `${signed(distance, 2)}%p` : `${signed(distance, 1)}%`;
}

/**
 * The date of a timestamp or a date in KST, as "YYYY-MM-DD". Unreadable values give "".
 * @param {string | null | undefined} value
 */
export function kstDay(value) {
  const parts = asOfParts(value);
  if (!parts || parts.day === null) return "";
  const pad = (/** @type {number} */ n) => String(n).padStart(2, "0");
  return `${parts.year}-${pad(parts.month)}-${pad(parts.day)}`;
}

/**
 * "11월 27일" for a document's date, the year added outside the year of `relativeTo`.
 * @param {string | null | undefined} value
 * @param {string | null} [relativeTo]
 */
export function dayText(value, relativeTo) {
  return fmtAsOf(kstDay(value), { relativeTo: kstDay(relativeTo) || null });
}

const MARK = /** @type {const} */ ({ within: "●", above: "▲", below: "▼" });
const PLACE = /** @type {const} */ ({ within: "범위 안", above: "범위 위", below: "범위 아래" });
const EDGE = /** @type {const} */ ({ within: "", above: "상단까지", below: "하단까지" });
const UNJUDGED = /** @type {const} */ ({
  awaiting: "실제 값 대기",
  basis_differs: "기준이 달라 판정 안 함",
  observed_only: "직접 비교 아님",
  no_data: "우리 자료에 없음",
});

/**
 * The chip beside a forecast's value (spec §2.4): a symbol and words, never a colour. `lead` comes before the
 * symbol ("실제 7,412 · "), `text` after it. Null without a check (an API from before the checks).
 * @param {ForecastCheck | null | undefined} check
 * @param {string} unit the forecast's unit, for the value an ended period settled at
 * @returns {{ lead: string, symbol: string, text: string } | null}
 */
export function checkChip(check, unit) {
  if (!check) return null;
  const { state, position } = check;
  if ((state === "open" || state === "ended") && position) {
    const distance = position === "within" ? "" : distanceText(check.distance, check.distance_unit);
    if (state === "open") {
      const text = distance ? `${PLACE[position]} · ${EDGE[position]} ${distance}` : PLACE[position];
      return { lead: "", symbol: MARK[position], text };
    }
    const lead = check.actual ? `실제 ${actualValue(check.actual.value, unit)} · ` : "";
    return { lead, symbol: MARK[position], text: distance ? `${PLACE[position]}(${distance})` : PLACE[position] };
  }
  return { lead: "", symbol: "", text: state in UNJUDGED ? UNJUDGED[/** @type {keyof UNJUDGED} */ (state)] : UNJUDGED.no_data };
}

/**
 * "9월" or "3분기" for a macro observation's period (CPI by month, GDP by quarter).
 * @param {string | null} variable
 * @param {string} date
 * @param {string | null} [relativeTo]
 */
export function observedPeriod(variable, date, relativeTo) {
  const parts = asOfParts(date);
  if (!parts) return "";
  const reference = asOfParts(kstDay(relativeTo) || null);
  const year = reference && reference.year !== parts.year ? `${parts.year}년 ` : "";
  if (variable && QUARTERLY.has(variable)) return `${year}${Math.ceil(parts.month / 3)}분기`;
  return `${year}${parts.month}월`;
}

/**
 * The words after the chip: our value and its date, then the date of the document the forecast came from.
 * "지금 7,257(12월 8일) · 11월 27일 자료". Nothing for a variable we do not have.
 * @param {ForecastCheck | null | undefined} check
 * @param {{ unit: string, variable?: string | null, docDate?: string | null, relativeTo?: string | null }} context
 */
export function checkNote(check, { unit, variable = null, docDate = null, relativeTo = null }) {
  if (!check || check.state === "no_data") return "";
  const reference = kstDay(relativeTo) || null;
  const parts = [];
  const actual = check.actual;
  if (check.state === "observed_only" && actual) {
    parts.push(`최근 관측 ${observedPeriod(variable, actual.date, reference)} 전년비 ${actualValue(actual.value, unit, 1)}`);
  } else if (check.state === "ended" && actual) {
    parts.push(`${fmtAsOf(actual.date, { relativeTo: reference })} 관측`);
  } else if (check.state === "awaiting") {
    parts.push(`${fmtAsOf(check.period_end, { relativeTo: reference })} 값이 아직 없음`);
  } else if (actual) {
    parts.push(`지금 ${actualValue(actual.value, unit)}(${fmtAsOf(actual.date, { relativeTo: reference })})`);
  }
  if (docDate) parts.push(`${dayText(docDate, reference)} 자료`);
  return parts.join(" · ");
}

const BASIS_WORDS = /** @type {Record<string, string>} */ ({
  year_end: "연말 기준",
  annual_average: "연평균",
  q4_over_q4: "4분기 대비 4분기",
  next_12_months: "향후 12개월",
});

/**
 * "12월 3일~12월 8일" for the dates of several documents, one date when they agree.
 * @param {string[]} dates
 * @param {string | null} relativeTo
 */
function dateSpan(dates, relativeTo) {
  const days = [...new Set(dates.map((date) => kstDay(date)).filter(Boolean))].sort();
  if (!days.length) return "";
  const first = fmtAsOf(days[0], { relativeTo });
  const last = fmtAsOf(days[days.length - 1], { relativeTo });
  return first === last ? first : `${first}~${last}`;
}

/** @param {ForecastGroup} group */
const groupEnd = (group) => group.items.find((item) => item.check?.period_end)?.check?.period_end ?? periodEnd(group.period) ?? "";

/**
 * The forecast screen's head (spec §2.4): one conclusion sentence per comparable year-end period that is still
 * running, nearest first. "2026년 말 S&P 500 지수 — Firm A 7,800–8,000(11월 27일 자료). 지금 7,257(12월 8일)로
 * 범위 아래, 하단까지 +7.5%, 남은 평일 15일." A macro variable says what was observed and why it is not compared; a
 * variable we do not have says so. Numbers only: no causes.
 * @param {{ name: string, variable: string | null, groups: ForecastGroup[], actual: ForecastActual | null | undefined }} input
 * @returns {string[]}
 */
export function headSentences({ name, variable, groups, actual }) {
  if (!actual) return [];
  const subject = `${name}${josa(name, "은/는")}`;
  if (actual.kind === "none" || !actual.latest) return [`${subject} 우리 자료에 없는 변수라 지금 값과 비교하지 않습니다.`];
  const latest = actual.latest;
  const reference = latest.date;
  const unit = actual.unit ?? "";
  if (actual.kind === "macro") {
    const observed = `${name}의 최근 관측은 ${observedPeriod(variable, latest.date, reference)} 전년비 ${actualValue(latest.value, unit, 1)}입니다.`;
    const bases = [...new Set(groups.map((group) => BASIS_WORDS[group.basis]).filter(Boolean))];
    const per = variable && QUARTERLY.has(variable) ? "그 분기" : "그달";
    return [
      observed,
      bases.length
        ? `전망은 ${bases.join("·")}, 관측은 ${per} 전년비라 직접 비교가 아닙니다.`
        : `전망과 관측의 기준이 달라 직접 비교가 아닙니다.`,
    ];
  }
  const sentences = [];
  const running = groups
    .filter((group) => group.basis === "year_end")
    .map((group) => ({ group, checks: group.items.flatMap((item) => (item.check?.state === "open" ? [item.check] : [])) }))
    .filter(({ checks }) => checks.length)
    .sort((a, b) => groupEnd(a.group).localeCompare(groupEnd(b.group)));
  for (const { group, checks } of running) {
    const first = checks[0];
    if (!first.actual) continue;
    const when = `${forecastWhen(group.period, group.basis)} ${name}`;
    const now = `${actualValue(first.actual.value, unit)}(${fmtAsOf(first.actual.date, { relativeTo: reference })})`;
    const left = first.weekdays_left === null ? "" : `, 남은 평일 ${first.weekdays_left}일`;
    if (group.items.length === 1 && checks.length === 1) {
      const [item] = group.items;
      const distance = distanceText(first.distance, first.distance_unit);
      const position = /** @type {Position} */ (first.position);
      const place = position === "within" || !distance ? PLACE[position] : `${PLACE[position]}, ${EDGE[position]} ${distance}`;
      const doc = `${forecastValue(item.value, item.value_high, item.unit)}(${dayText(item.doc.date, reference)} 자료)`;
      sentences.push(`${when} — ${item.doc.firm} ${doc}. 지금 ${now}${josa(now, "으로/로")} ${place}${left}.`);
      continue;
    }
    const n = checks.length;
    const inside = checks.filter((check) => check.position === "within").length;
    const where =
      inside === n ? `${n}곳 모두의 범위 안`
      : inside > 0 ? `${n}곳 중 ${inside}곳의 범위 안`
      : checks.every((check) => check.position === "below") ? `${n}곳 모두의 범위 아래`
      : checks.every((check) => check.position === "above") ? `${n}곳 모두의 범위 위`
      : `${n}곳 어느 범위에도 들지 않음`;
    const range = forecastValue(group.min, group.min === group.max ? null : group.max, group.unit);
    const dates = dateSpan(group.items.map((item) => item.doc.date), reference);
    sentences.push(
      `${when} — 기관 ${group.items.length}곳 범위 ${range}(${dates} 자료). 지금 ${now}${josa(now, "은/는")} ${where}${left}.`,
    );
  }
  if (!sentences.length) {
    const now = `${actualValue(latest.value, unit)}(${fmtAsOf(latest.date, { relativeTo: reference })})`;
    sentences.push(`지금 ${subject} ${now}입니다.`);
  }
  return sentences;
}

/**
 * The verdicts of periods that have ended (spec §2.4), from the first data after the period's end:
 * "2026년 말 판정: 3건 중 범위 안 1건", plus "실제 값 대기 n건" while our data has not reached the end yet.
 * @param {ForecastGroup[]} groups
 * @returns {string[]}
 */
export function verdictLines(groups) {
  /** @type {Map<string, { ended: number, within: number, waiting: number }>} */
  const periods = new Map();
  for (const group of groups) {
    if (group.basis !== "year_end") continue;
    for (const item of group.items) {
      const state = item.check?.state;
      if (state !== "ended" && state !== "awaiting") continue;
      const tally = periods.get(group.period) ?? { ended: 0, within: 0, waiting: 0 };
      if (state === "awaiting") tally.waiting += 1;
      else {
        tally.ended += 1;
        if (item.check?.position === "within") tally.within += 1;
      }
      periods.set(group.period, tally);
    }
  }
  return [...periods.entries()]
    .sort(([a], [b]) => (periodEnd(a) ?? a).localeCompare(periodEnd(b) ?? b))
    .map(([period, { ended, within, waiting }]) => {
      const parts = [];
      if (ended) parts.push(`${ended}건 중 범위 안 ${within}건`);
      if (waiting) parts.push(`실제 값 대기 ${waiting}건`);
      return `${forecastWhen(period, "year_end")} 판정: ${parts.join(" · ")}`;
    });
}

/**
 * The chart's fixed categorical order of the --chart-N tokens (dataviz validator, 2026-12-10): slots 1 and 3 pass
 * every check in both modes, so the first two institutions read cleanly; from the third, dark mode's 2 and 4 sit
 * above the lightness band, which the direct labels, legend and table view relieve. A seventh institution and
 * beyond are not given a generated colour: they share the neutral "other" mark.
 */
export const FIRM_SLOTS = [1, 3, 2, 4, 5, 6];

/**
 * @typedef {{
 *   firm: string, slot: number | null, period: string, when: string, t: number, end: string,
 *   low: number, high: number, point: boolean, value: string, docDate: string, offset: number,
 * }} ChartMark
 */

/**
 * The forecast chart's data (spec §2.4): our weekly line and, at each year-end period's last day, a range or a
 * point per institution, side by side when they share a day. Null when there is no line to draw (a macro variable,
 * a variable we do not have, or too few points).
 * @param {{ actual: ForecastActual | null | undefined, groups: ForecastGroup[] }} input
 */
export function forecastChart({ actual, groups }) {
  if (!actual || actual.kind !== "level" || actual.series.length < 2) return null;
  const day = (/** @type {string} */ date) => Date.parse(`${date.slice(0, 10)}T00:00:00Z`);
  const line = actual.series.map((point) => ({ t: day(point.date), date: point.date, value: point.value }));
  const forecasts = groups
    .filter((group) => group.basis === "year_end" && group.unit === actual.unit)
    .flatMap((group) => group.items.map((item) => ({ group, item, end: item.check?.period_end ?? periodEnd(group.period) })))
    .filter(({ end }) => end);
  const firms = [...new Set(forecasts.map(({ item }) => item.doc.firm))].sort((a, b) => a.localeCompare(b));
  /** @type {ChartMark[]} */
  const marks = forecasts.map(({ group, item, end }) => {
    const high = item.value_high ?? item.value;
    const index = firms.indexOf(item.doc.firm);
    return {
      firm: item.doc.firm,
      slot: index < FIRM_SLOTS.length ? FIRM_SLOTS[index] : null,
      period: group.period,
      when: forecastWhen(group.period, group.basis),
      t: day(/** @type {string} */ (end)),
      end: /** @type {string} */ (end),
      low: Math.min(item.value, high),
      high: Math.max(item.value, high),
      point: item.value_high === null || item.value_high === undefined,
      value: forecastValue(item.value, item.value_high, item.unit),
      docDate: item.doc.date,
      offset: 0,
    };
  });
  // Marks on one day stand side by side in the institutions' order, centred on the day.
  for (const t of new Set(marks.map((mark) => mark.t))) {
    const same = marks.filter((mark) => mark.t === t).sort((a, b) => firms.indexOf(a.firm) - firms.indexOf(b.firm));
    same.forEach((mark, index) => {
      mark.offset = index - (same.length - 1) / 2;
    });
  }
  const values = [...line.map((point) => point.value), ...marks.flatMap((mark) => [mark.low, mark.high])];
  const last = line[line.length - 1];
  return {
    line,
    now: last,
    marks,
    firms: firms.map((firm, index) => ({ firm, slot: index < FIRM_SLOTS.length ? FIRM_SLOTS[index] : null })),
    x: /** @type {[number, number]} */ ([line[0].t, Math.max(last.t, ...marks.map((mark) => mark.t))]),
    /** The data's span; the chart widens it to round ticks (niceScale). */
    y: /** @type {[number, number]} */ ([Math.min(...values), Math.max(...values)]),
  };
}

/**
 * The y axis: [lo, hi] widened to whole round steps (1, 2, 2.5 or 5 × a power of ten, about `count` of them), so the
 * highest and lowest marks sit under a labelled line. niceScale(5900, 8700, 4) → domain [5000, 9000], ticks every
 * 1,000.
 * @param {number} lo
 * @param {number} hi
 * @param {number} [count]
 * @returns {{ domain: [number, number], ticks: number[] }}
 */
export function niceScale(lo, hi, count = 5) {
  if (!(hi > lo)) {
    const pad = Math.abs(lo) * 0.05 || 1;
    return niceScale(lo - pad, hi + pad, count);
  }
  const raw = (hi - lo) / count;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? 10 * power;
  const ticks = [];
  const top = Math.ceil(hi / step - 1e-9) * step;
  for (let value = Math.floor(lo / step + 1e-9) * step; value <= top + step * 1e-9; value += step) {
    ticks.push(Number(value.toPrecision(12)));
  }
  return { domain: [ticks[0], ticks[ticks.length - 1]], ticks };
}

/**
 * Time ticks for [t0, t1] (epoch ms): each 1 January ("2026년"), with 1 July ("7월") between when the span is short
 * enough to hold them in `room` labels; a July before the first January names its year ("2025년 7월").
 * @param {number} t0
 * @param {number} t1
 * @param {number} room how many labels fit side by side
 * @returns {{ t: number, label: string }[]}
 */
export function timeTicks(t0, t1, room) {
  const first = new Date(t0).getUTCFullYear();
  const last = new Date(t1).getUTCFullYear();
  /** @type {{ t: number, label: string }[]} */
  const years = [];
  /** @type {{ t: number, label: string }[]} */
  const halves = [];
  for (let year = first; year <= last + 1; year += 1) {
    const jan = Date.UTC(year, 0, 1);
    const jul = Date.UTC(year, 6, 1);
    if (jan >= t0 && jan <= t1) years.push({ t: jan, label: `${year}년` });
    if (jul >= t0 && jul <= t1) halves.push({ t: jul, label: "7월" });
  }
  const both = [...years, ...halves].sort((a, b) => a.t - b.t);
  if (both.length > room) return years;
  return both.map((tick, index) =>
    index === 0 && tick.label === "7월" ? { ...tick, label: `${new Date(tick.t).getUTCFullYear()}년 7월` } : tick,
  );
}

/**
 * Which labels to keep where they would collide: walks them by position and keeps one only when it is at least
 * `gap` from the last kept one. The dropped ones stay in the tooltip and the table view.
 * @template {{ y: number }} T
 * @param {T[]} labels
 * @param {number} gap
 * @returns {T[]}
 */
export function keepApart(labels, gap) {
  /** @type {T[]} */
  const kept = [];
  for (const label of [...labels].sort((a, b) => a.y - b.y)) {
    const previous = kept[kept.length - 1];
    if (!previous || label.y - previous.y >= gap) kept.push(label);
  }
  return kept;
}
