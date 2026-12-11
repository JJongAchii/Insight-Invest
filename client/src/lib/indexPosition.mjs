// 지수·업종 장기 위치표(/insight 지수·시장폭 탭)의 순수 함수 — 묶음 칩과 URL, 정렬, 표기, 추세 선의 기하,
// 섹터·테마 탭 연결. 숫자는 모두 보고서 JSON(GET /insight/index-position)에서 오고, 여기서는 고르고 늘어놓기만 한다.

import { percentileWords } from "./baseRates.mjs";

const DASH = "—";

/** URL에 고른 묶음을 적는 짧은 키: `?pos=market,size`. 키가 없으면 기본 묶음이다. */
export const GROUP_PARAM = "pos";

/** @typedef {{ id: string, default: boolean }} GroupLike */

/** @param {GroupLike[]} groups @param {Iterable<string>} ids */
const inReportOrder = (groups, ids) => {
  const wanted = new Set(ids);
  return groups.filter((group) => wanted.has(group.id)).map((group) => group.id);
};

/**
 * URL 값 → 고른 묶음 id(보고서 순서). 키가 없으면(null) 기본 묶음, 빈 값이면 아무것도 고르지 않은 것이다.
 * 모르는 id는 버린다.
 * @param {string | null} param
 * @param {GroupLike[]} groups
 * @returns {string[]}
 */
export function selectedGroups(param, groups) {
  if (param === null) return groups.filter((group) => group.default).map((group) => group.id);
  return inReportOrder(groups, param.split(",").map((id) => id.trim()));
}

/**
 * 고른 묶음 → URL 값. 기본 묶음과 같으면 null(키를 지운다), 하나도 없으면 빈 값.
 * @param {string[]} selected
 * @param {GroupLike[]} groups
 * @returns {string | null}
 */
export function groupParam(selected, groups) {
  const ordered = inReportOrder(groups, selected);
  const defaults = groups.filter((group) => group.default).map((group) => group.id);
  if (ordered.length === defaults.length && ordered.every((id, index) => id === defaults[index])) return null;
  return ordered.join(",");
}

/**
 * 칩 하나를 누른 뒤의 선택(보고서 순서).
 * @param {string[]} selected
 * @param {string} id
 * @param {GroupLike[]} groups
 */
export function toggleGroup(selected, id, groups) {
  return inReportOrder(groups, selected.includes(id) ? selected.filter((item) => item !== id) : [...selected, id]);
}

// ---------------------------------------------------------------- 정렬

/**
 * @typedef {{
 *   code: string, display_name: string, close: number, chg_1y: number | null, vs_mean: number | null,
 *   pctile: number | null, from_high: number, range52: number | null, chg_window: number, years: number,
 * }} SortableRow
 * @typedef {"name" | "close" | "chg_1y" | "vs_mean" | "pctile" | "from_high" | "range52" | "trend" | "sample"} SortKey
 * @typedef {{ key: SortKey, dir: "asc" | "desc" }} Sort
 */

/** 표의 열 순서이자 정렬 기준. 기준선(중앙값·하위 5% 선)은 열이 아니라 위치 막대와 펼친 행에 나온다. */
export const COLUMNS = /** @type {const} */ ([
  { key: "name", label: "지수" },
  { key: "close", label: "지금" },
  { key: "chg_1y", label: "1년 전 대비" },
  { key: "vs_mean", label: "10년 평균 대비" },
  { key: "pctile", label: "10년 중 위치" },
  { key: "from_high", label: "고점 대비" },
  { key: "range52", label: "52주 범위" },
  { key: "trend", label: "추세" },
  { key: "sample", label: "표본" },
]);

/** 기본 정렬 — 묶음 안 10년 중 위치 높은 순. @type {Sort} */
export const DEFAULT_SORT = { key: "pctile", dir: "desc" };

/** @type {Record<Exclude<SortKey, "name">, (row: SortableRow) => number | null>} */
const VALUE = {
  close: (row) => row.close,
  chg_1y: (row) => row.chg_1y,
  vs_mean: (row) => row.vs_mean,
  pctile: (row) => row.pctile,
  from_high: (row) => row.from_high,
  range52: (row) => row.range52,
  trend: (row) => row.chg_window,
  sample: (row) => row.years,
};

const collator = new Intl.Collator("ko");

/** @param {SortableRow} a @param {SortableRow} b */
const byName = (a, b) => collator.compare(a.display_name, b.display_name) || (a.code < b.code ? -1 : a.code > b.code ? 1 : 0);

/** @param {number | null | undefined} value */
const missing = (value) => value === null || value === undefined || !Number.isFinite(value);

/**
 * 묶음 안 정렬. 값이 없는 행(표본 부족의 위치, 발표 1년 미만의 1년 전 대비 등)은 방향과 상관없이 맨 뒤에 두고,
 * 같은 값은 이름 순으로 둔다.
 * @template {SortableRow} T
 * @param {T[]} rows
 * @param {Sort} sort
 * @returns {T[]}
 */
export function sortRows(rows, sort) {
  const sign = sort.dir === "asc" ? 1 : -1;
  if (sort.key === "name") return [...rows].sort((a, b) => sign * byName(a, b));
  const value = VALUE[sort.key];
  return [...rows].sort((a, b) => {
    const av = value(a);
    const bv = value(b);
    if (missing(av) || missing(bv)) return missing(av) && missing(bv) ? byName(a, b) : missing(av) ? 1 : -1;
    return sign * (/** @type {number} */ (av) - /** @type {number} */ (bv)) || byName(a, b);
  });
}

/**
 * 열을 처음 고를 때의 방향 — 이름은 가나다순, 숫자는 큰 값부터.
 * @param {SortKey} key
 * @returns {Sort}
 */
export function firstSort(key) {
  return { key, dir: key === "name" ? "asc" : "desc" };
}

/**
 * 열 머리를 누른 뒤의 정렬: 같은 열이면 방향을 뒤집고, 다른 열이면 그 열의 첫 방향.
 * @param {Sort} current
 * @param {SortKey} key
 * @returns {Sort}
 */
export function nextSort(current, key) {
  if (current.key === key) return { key, dir: current.dir === "asc" ? "desc" : "asc" };
  return firstSort(key);
}

/**
 * 정렬 방향을 말로: 이름은 가나다순·가나다 역순, 숫자는 큰 값부터·작은 값부터.
 * @param {Sort} sort
 */
export function sortWords(sort) {
  if (sort.key === "name") return sort.dir === "asc" ? "가나다순" : "가나다 역순";
  return sort.dir === "desc" ? "큰 값부터" : "작은 값부터";
}

// ---------------------------------------------------------------- 표기

/**
 * 지수 수준 — 소수 둘째 자리와 천 단위 쉼표: 2610.35 → "2,610.35". 값이 없으면 '—'.
 * @param {number | null | undefined} value
 */
export function levelText(value) {
  if (missing(value)) return DASH;
  return /** @type {number} */ (value).toLocaleString("ko-KR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/**
 * 표본 열 — 창이 10년이면 "10년", 발표가 10년보다 늦으면 "2021년 발표부터".
 * @param {{ since_launch: boolean, launch: string, years: number }} row
 */
export function sampleLabel(row) {
  return row.since_launch ? `${row.launch.slice(0, 4)}년 발표부터` : `${Math.round(row.years)}년`;
}

/** 지수 카드(§1.6)에 붙이는 두 지수 — 위치표의 '시장' 묶음에서 이름으로 찾는다. */
export const CARD_INDICES = /** @type {const} */ ([
  { name: "코스피", label: "KOSPI" },
  { name: "코스닥", label: "KOSDAQ" },
]);

/**
 * 지수 카드 한 줄(§1.6): "10년 중 상위 4% · 10년 중앙값 2,610.35 · 하위 5% 선 1,960.12".
 * 발표가 10년보다 늦은 지수는 "2021년 발표 이후 상위 4% · 중앙값 … · 하위 5% 선 …"이고, 창이 3년보다 짧으면
 * 위치와 기준선이 없어 "표본 부족(3년 미만)"만 쓴다.
 * @param {{ short: boolean, pctile: number | null, median: number | null, p05: number | null,
 *   since_launch: boolean, launch: string }} row
 */
export function cardLine(row) {
  if (row.short || missing(row.pctile)) return "표본 부족(3년 미만)";
  const span = row.since_launch ? `${row.launch.slice(0, 4)}년 발표 이후` : "10년 중";
  const median = row.since_launch ? "중앙값" : "10년 중앙값";
  return `${span} ${percentileWords(row.pctile)} · ${median} ${levelText(row.median)} · 하위 5% 선 ${levelText(row.p05)}`;
}

/**
 * 52주 범위 안 오늘 위치 — 0.853 → "85%". 값이 없으면 '—'.
 * @param {number | null} value
 */
export function rangeText(value) {
  return missing(value) ? DASH : `${Math.round(/** @type {number} */ (value) * 100)}%`;
}

// 13px 표 숫자(Pretendard, 고정폭 숫자)의 글자 폭(px) — Chrome에서 잰 값보다 조금 크게 잡아, 이 폭으로 만든 열이
// 가장 긴 값을 자르지 않게 한다. 숫자 8.0, 쉼표·마침표 3.3, 부호 8.2, % 11.2, 빈칸 3.3, 한글 11.3, '—' 12.5.
const ADVANCE = { digit: 8.1, narrow: 3.4, sign: 8.3, percent: 11.4, space: 3.4, dash: 12.6, other: 11.4 };

/**
 * 13px 표 칸 글의 폭(px) 어림 — 좁은 화면 열 폭을 값에 맞추는 데 쓴다. 영문 등 나머지 글자는 한글 폭으로 센다.
 * @param {string} text
 */
export function textWidth(text) {
  let width = 0;
  for (const char of text) {
    if (char >= "0" && char <= "9") width += ADVANCE.digit;
    else if (char === "," || char === ".") width += ADVANCE.narrow;
    else if (char === "+" || char === "−" || char === "-") width += ADVANCE.sign;
    else if (char === "%") width += ADVANCE.percent;
    else if (char === " ") width += ADVANCE.space;
    else if (char === DASH) width += ADVANCE.dash;
    else width += ADVANCE.other;
  }
  return width;
}

/**
 * 모든 글이 한 줄에 들어가는 가장 좁은 열 폭(정수 px), `min`보다 좁지 않게.
 * @param {string[]} texts @param {number} [min]
 */
export function columnWidth(texts, min = 0) {
  return Math.max(min, Math.ceil(Math.max(0, ...texts.map(textWidth)) + 1));
}

// ---------------------------------------------------------------- 섹터·테마 탭 연결

/** 업종 이름 맞추기 — 가운뎃점과 빈칸을 지운다('전기전자' = '전기·전자'). @param {string} name */
export const sectorKey = (name) => name.replace(/[·\s]/g, "");

/**
 * 섹터·테마 탭(업종별 섹터)이 보여 줄 수 있는 업종: 맞춤 이름 → 묶음 id. rows는 GET /insight/groups(kind=sector) 행.
 * @param {{ id: string, name: string }[] | undefined} rows
 * @returns {Map<string, string>}
 */
export function sectorIds(rows) {
  return new Map((rows ?? []).map((row) => [sectorKey(row.name), row.id]));
}

/**
 * 코스피·코스닥 업종 지수가 섹터·테마 탭의 같은 업종으로 가는 주소. 그 탭에 같은 업종이 없거나 다른 묶음의
 * 지수면 null — 이름을 연결하지 않는다.
 * @param {{ group: string, name: string }} row
 * @param {{ KOSPI?: Map<string, string>, KOSDAQ?: Map<string, string> }} ids
 * @returns {string | null}
 */
export function sectorHref(row, ids) {
  const market = row.group === "kospi" ? "KOSPI" : row.group === "kosdaq" ? "KOSDAQ" : null;
  const id = market ? ids[market]?.get(sectorKey(row.name)) : undefined;
  if (!market || !id) return null;
  return `/insight?${new URLSearchParams({ tab: "settled", section: "sectors", kind: "sector", market, group: id })}`;
}

// ---------------------------------------------------------------- 추세 선

/** @param {string} iso */
const parts = (iso) => iso.slice(0, 10).split("-").map(Number);

/** @param {number} year @param {number} month 1–12 */
const daysIn = (year, month) => new Date(Date.UTC(year, month, 0)).getUTCDate();

/**
 * 날짜의 x — 창 첫 달 1일부터 센 달 수. 달 안에서는 날짜의 비율(그달 마지막 날이 다음 달 시작과 같다).
 * @param {string} iso
 * @param {string} start "YYYY-MM"
 */
export function monthX(iso, start) {
  const [year, month, day] = parts(iso);
  const [startYear, startMonth] = start.split("-").map(Number);
  return (year - startYear) * 12 + (month - startMonth) + day / daysIn(year, month);
}

/**
 * @typedef {{
 *   spark: { start: string, values: (number | null)[] },
 *   high: number, high_date: string, low: number, low_date: string,
 * }} SparkRow
 */

/**
 * 추세 선의 점 [x, 지수 수준]. 월말 종가는 그달 끝에, 마지막 점(기준일 종가)은 기준일에 두고, 창의 최고·최저 날을
 * 그 자리에 끼워 넣어 선이 두 점을 지나게 한다. 거래일이 없는 달(null)에서 선을 끊는다.
 * @param {SparkRow} row
 * @param {string} asOf
 * @returns {[number, number][][]}
 */
export function sparkSegments(row, asOf) {
  const { start, values } = row.spark;
  const last = values.length - 1;
  /** @type {[number, number | null][]} */
  const points = values.map((value, index) => [index === last ? monthX(asOf, start) : index + 1, value]);
  for (const [iso, value] of /** @type {[string, number][]} */ ([[row.high_date, row.high], [row.low_date, row.low]])) {
    const x = monthX(iso, start);
    // 그 날이 이미 점이면(기준일, 또는 달의 마지막 날) 덜 반올림된 최고·최저 값으로 바꾸기만 한다.
    const same = points.find(([px]) => px === x);
    if (same) same[1] = value;
    else points.push([x, value]);
  }
  points.sort((a, b) => a[0] - b[0]);
  /** @type {[number, number][][]} */
  const segments = [];
  /** @type {[number, number][]} */
  let current = [];
  for (const [x, value] of points) {
    if (value === null) {
      if (current.length) segments.push(current);
      current = [];
    } else current.push([x, value]);
  }
  if (current.length) segments.push(current);
  return segments;
}

/**
 * 추세 선의 SVG 기하 — 세로는 창의 최저~최고, 가로는 첫 점~기준일. pad만큼 안쪽에 그려 끝점 표시가 잘리지 않게 한다.
 * @param {SparkRow} row
 * @param {string} asOf
 * @param {number} width
 * @param {number} height
 * @param {number} [pad]
 */
export function sparkLayout(row, asOf, width, height, pad = 3) {
  const segments = sparkSegments(row, asOf);
  const xs = segments.flat().map(([x]) => x);
  const x0 = Math.min(...xs);
  const x1 = Math.max(...xs);
  const flat = row.high <= row.low;
  /** @param {number} x */
  const sx = (x) => (x1 > x0 ? pad + ((x - x0) / (x1 - x0)) * (width - 2 * pad) : width / 2);
  /** @param {number} y */
  const sy = (y) => (flat ? height / 2 : pad + (1 - (y - row.low) / (row.high - row.low)) * (height - 2 * pad));
  /** @param {number} value */
  const round = (value) => Math.round(value * 10) / 10;
  /** @param {[number, number]} point */
  const at = ([x, y]) => ({ x: round(sx(x)), y: round(sy(y)) });
  return {
    paths: segments.map((segment) =>
      segment.map((point, index) => `${index ? "L" : "M"}${at(point).x} ${at(point).y}`).join(" ")),
    high: at([monthX(row.high_date, row.spark.start), row.high]),
    low: at([monthX(row.low_date, row.spark.start), row.low]),
  };
}
