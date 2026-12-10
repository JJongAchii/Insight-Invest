// Synthetic responses for the institutions stage-5 smoke (institutions spec 2026-12-10 §2–§5): forecast checks and
// our own line, page notes on a document's reading aid, the overview's conclusion headings and the research library's
// question-then-answer notes. Firms, documents, numbers and sentences are invented.
export const DOC_PDF = "d".repeat(64);
export const DOC_HTML = "e".repeat(64);
export const DOC_NO_TEXT = "f".repeat(64);
export const NO_TEXT_URL = "https://example.com/research/synthetic-outlook.pdf";
export const FINDING =
  "저자들은 금리가 오르는 국면에서 가치 요인의 초과수익이 평균보다 크고, 금리가 내리는 국면에서는 그 차이가 사라졌다고 보고합니다.";

/** current: 2026-12-08, both periods running. ended: 2027-01-05, the 2026 year-end forecasts judged. */
export const forecastState = { mode: "current" };
/** summary: agreements and a split; quiet: no agreement either way and no forecast changes. */
export const overviewState = { mode: "summary" };

const DAY = 86_400_000;
const iso = (t) => new Date(t).toISOString().slice(0, 10);

/** Weekly closes: each week's last day, two years back from `last`, with a smooth invented path. */
function weekly(last, first, end, wobble) {
  const lastT = Date.parse(`${last}T00:00:00Z`);
  const fridays = [];
  for (let t = lastT - DAY; fridays.length < 104; t -= DAY) {
    if (new Date(t).getUTCDay() === 5) fridays.unshift(t);
  }
  const days = [...fridays, lastT];
  return days.map((t, i) => {
    const share = i / (days.length - 1);
    const value = i === days.length - 1 ? end : first + (end - first) * share + wobble * Math.sin(i / 5);
    return { date: iso(t), value: Number(value.toFixed(4)) };
  });
}

const doc = (id, firm, date, extra = {}) => ({
  doc_id: id,
  firm,
  division: firm,
  title: `${firm} Synthetic Outlook`,
  series_title: "Synthetic Outlook",
  format: "pdf",
  first_seen_at: date,
  date,
  ...extra,
});
const EV = [{ page: 3, text: "A synthetic sentence." }];
const FIRM_A = doc("1a".repeat(32), "Alpha Bank", "2026-11-27T08:12:20+00:00");
const FIRM_B = doc("1b".repeat(32), "Beta Securities", "2026-12-03T07:28:33+00:00");
const FIRM_C = doc("1c".repeat(32), "Gamma Capital", "2026-12-08T12:03:32+00:00");
const FIRM_D = doc("1d".repeat(32), "Delta Advisors", "2026-12-01T09:00:00+00:00");

const check = (state, extra = {}) => ({
  state,
  position: null,
  distance: null,
  distance_unit: null,
  period_end: null,
  weekdays_left: null,
  actual: null,
  ...extra,
});
const forecast = (docRef, variable, name, unit, period, basis, value, high, checked) => ({
  doc: docRef,
  variable,
  variable_name: name,
  period,
  basis,
  value,
  value_high: high,
  unit,
  house: true,
  evidence: EV,
  check: checked,
});
const VARIABLES = [
  ["sp500_level", "S&P 500 지수"], ["us_cpi", "미국 CPI"], ["us_10y", "미국 10년 금리"], ["wti", "WTI"], ["kospi", "KOSPI"],
].map(([id, name]) => ({ id, name, available: id !== "kospi" }));
const STATUS = { state: "ready", generated_at: "2026-12-08T22:00:00+00:00" };

function group(items, period, basis, unit) {
  const points = items.filter((item) => item.value_high === null).map((item) => item.value).sort((a, b) => a - b);
  return {
    period,
    basis,
    unit,
    median: points.length ? points[Math.floor(points.length / 2)] : null,
    min: Math.min(...items.map((item) => item.value)),
    max: Math.max(...items.map((item) => item.value_high ?? item.value)),
    items: [...items].sort((a, b) => a.doc.firm.localeCompare(b.doc.firm)),
  };
}

function sp500() {
  const ended = forecastState.mode === "ended";
  const now = ended ? { value: 7400, date: "2027-01-05" } : { value: 7257.0801, date: "2026-12-08" };
  const series = weekly(now.date, 5900, now.value, 140);
  // The week of New Year's Day closes on December 31, the period's settled value.
  if (ended) series[series.findIndex((point) => point.date === "2027-01-01")] = { date: "2026-12-31", value: 7412 };
  const sp = (docRef, period, value, high, checked) =>
    forecast(docRef, "sp500_level", "S&P 500 지수", "index", period, "year_end", value, high, checked);
  const run = (position, distance, period_end, weekdays_left) =>
    check("open", { position, distance, distance_unit: "pct", period_end, weekdays_left, actual: now });
  const y2026 = ended
    ? [
        sp(FIRM_A, "2026", 7800, 8000, check("ended", { position: "below", distance: -4.9744, distance_unit: "pct", period_end: "2026-12-31", actual: { value: 7412, date: "2026-12-31" } })),
        sp(FIRM_D, "2026", 7300, 7500, check("ended", { position: "within", distance_unit: "pct", period_end: "2026-12-31", actual: { value: 7412, date: "2026-12-31" } })),
      ]
    : [sp(FIRM_A, "2026", 7800, 8000, run("below", 7.4812, "2026-12-31", 17))];
  const y2027 = [
    sp(FIRM_B, "2027", 8700, null, run("below", ended ? 17.5676 : 19.8829, "2027-12-31", ended ? 259 : 278)),
    sp(FIRM_C, "2027", 8200, 8400, run("below", ended ? 10.8108 : 12.9931, "2027-12-31", ended ? 259 : 278)),
  ];
  return {
    ...STATUS,
    variable: "sp500_level",
    variables: VARIABLES,
    groups: [group(y2027, "2027", "year_end", "index"), group(y2026, "2026", "year_end", "index")],
    other: [
      sp(FIRM_B, "2027-Q2", 8300, null, check("basis_differs", { period_end: "2027-06-30", actual: now })),
    ].map((item) => ({ ...item, basis: "unclear" })),
    changes: [],
    actual: { variable: "sp500_level", kind: "level", source: "S&P 500 지수(^GSPC)", unit: "index", latest: now, series },
  };
}

function us10y() {
  const now = { value: 5.01, date: "2026-12-07" };
  const rate = (docRef, period, value, high, position, distance, period_end, weekdays_left) =>
    forecast(docRef, "us_10y", "미국 10년 금리", "pct", period, "year_end", value, high,
      check("open", { position, distance, distance_unit: "pp", period_end, weekdays_left, actual: now }));
  return {
    ...STATUS,
    variable: "us_10y",
    variables: VARIABLES,
    groups: [
      group([rate(FIRM_B, "2027", 4.6, null, "above", -0.41, "2027-12-31", 278), rate(FIRM_C, "2027", 5, 5.5, "within", null, "2027-12-31", 278)], "2027", "year_end", "pct"),
      group([rate(FIRM_A, "2026", 4.25, 4.75, "above", -0.26, "2026-12-31", 17)], "2026", "year_end", "pct"),
    ],
    other: [],
    changes: [],
    actual: { variable: "us_10y", kind: "level", source: "FRED DGS10", unit: "pct", latest: now, series: weekly(now.date, 4.1, now.value, 0.12) },
  };
}

function usCpi() {
  const latest = { value: 3.7173, date: "2026-09-01" };
  return {
    ...STATUS,
    variable: "us_cpi",
    variables: VARIABLES,
    groups: [
      group([forecast(FIRM_C, "us_cpi", "미국 CPI", "pct", "2027", "q4_over_q4", 3, null, check("observed_only", { period_end: "2027-12-31", actual: latest }))], "2027", "q4_over_q4", "pct"),
    ],
    other: [],
    changes: [],
    actual: { variable: "us_cpi", kind: "macro", source: "FRED CPIAUCSL", unit: "pct", latest, series: [] },
  };
}

function wti() {
  return {
    ...STATUS,
    variable: "wti",
    variables: VARIABLES,
    groups: [
      group([forecast(FIRM_B, "wti", "WTI", "usd_per_bbl", "2026", "year_end", 80, null, check("no_data", { period_end: "2026-12-31" }))], "2026", "year_end", "usd_per_bbl"),
    ],
    other: [],
    changes: [],
    actual: { variable: "wti", kind: "none", source: null, unit: "usd_per_bbl", latest: null, series: [] },
  };
}

export function forecastsFixture(params) {
  const variable = params.get("variable") || "sp500_level";
  if (variable === "sp500_level") return sp500();
  if (variable === "us_10y") return us10y();
  if (variable === "us_cpi") return usCpi();
  if (variable === "wti") return wti();
  if (variable === "kospi") {
    return { ...STATUS, variable, variables: VARIABLES, groups: [], other: [], changes: [],
      actual: { variable, kind: "none", source: null, unit: "index", latest: null, series: [] } };
  }
  return { __status: 404, detail: "이 전망 변수를 찾지 못했습니다." };
}

// The overview: topics whose agreement the server has judged, and the week's changes.
const TOPICS = [
  ["ai_cycle", "AI 투자 사이클", ["확대", "중립", "축소"], [6, 1, 0], "consensus"],
  ["fed_policy", "연준 정책", ["인하 지속", "동결", "인상 쪽"], [0, 1, 5], "consensus"],
  ["credit", "크레딧", ["확대", "중립", "축소"], [4, 0, 0], "consensus"],
  ["us_economy", "미국 경기", ["견조", "둔화", "침체 위험"], [3, 3, 1], "disagreement"],
  ["em_equities", "신흥국 주식(한국 포함)", ["확대", "중립", "축소"], [2, 2, 0], "disagreement"],
  ["gold", "금", ["강세", "중립", "약세"], [3, 0, 0], "consensus"],
];
function view(topic, name, stances, index, n) {
  const firm = `Firm ${String.fromCharCode(65 + n)}`;
  const date = new Date(Date.UTC(2026, 10, 20 + (n % 15), 6)).toISOString();
  return {
    doc: doc(`${(n + 16).toString(16)}${topic.length.toString(16)}`.padEnd(64, "0"), firm, date),
    topic,
    topic_name: name,
    stance: stances[index],
    stance_index: index,
    reason: "합성 근거 문장입니다.",
    evidence: EV,
    house: true,
    stale: false,
    representative: true,
  };
}
export function overviewFixture() {
  const quiet = overviewState.mode === "quiet";
  const topics = TOPICS.map(([id, name, stances, counts, agreement]) => {
    let n = 0;
    const points = counts.flatMap((count, index) => Array.from({ length: count }, () => view(id, name, stances, index, n++)));
    return {
      id, name, stances, points, counts,
      agreement: quiet ? null : agreement,
      firm_count: points.length, changes: 0, last_change_at: null,
    };
  });
  const fed = topics[1];
  const views = [
    { before: { ...fed.points[0], stance: "동결", stance_index: 1 }, after: fed.points[1] },
    { before: null, after: topics[0].points[0] },
    { before: null, after: topics[3].points[0] },
  ];
  const sp = (docRef, value) => forecast(docRef, "sp500_level", "S&P 500 지수", "index", "2027", "year_end", value, null, undefined);
  const forecasts = quiet ? [] : [{ before: sp(FIRM_B, 8500), after: sp(FIRM_B, 8700) }, { before: null, after: sp(FIRM_C, 8300) }];
  return {
    ...STATUS,
    topics,
    view_changes: views,
    forecast_changes: forecasts,
    view_change_count: views.length,
    forecast_change_count: forecasts.length,
    recent: [FIRM_A, FIRM_B],
    korea: [],
  };
}

// Documents with a reading aid whose items cite pages; the quoted sentences must never reach the screen.
export const QUOTE = "A synthetic quoted sentence that the screen must not show.";
const ev = (...pages) => pages.map((page) => ({ page, text: QUOTE }));
const DOCS = {
  [DOC_PDF]: { format: "pdf", text_status: "ok", pages: 25, title: "Synthetic Year Ahead 2027", url: "https://example.com/research/year-ahead-2027.pdf" },
  [DOC_HTML]: { format: "html", text_status: "ok", pages: 3, title: "Synthetic Article on Rates", url: "https://example.com/research/rates-article" },
  [DOC_NO_TEXT]: { format: "pdf", text_status: "pending", pages: 12, title: "Synthetic Outlook Without Text", url: NO_TEXT_URL },
};
export function docFixture(docId) {
  const meta = DOCS[docId];
  if (!meta) return null;
  return {
    doc_id: docId,
    series_id: "synthetic-outlook",
    firm: "Alpha Bank",
    division: "Global Research",
    series_title: "Synthetic Outlook",
    title: meta.title,
    title_source: "series",
    format: meta.format,
    is_data: false,
    first_seen_at: "2026-12-03T07:28:33+00:00",
    issue_date: "2026-12-02",
    published_at: null,
    backfill: false,
    url: meta.url,
    text_status: meta.text_status,
    text_error: "",
    pages: meta.pages,
    revision_count: 1,
    read: true,
    saved: false,
    channel: "dated_url",
    display: "full",
    revisions: [{ sha256: "9".repeat(64), seen_at: "2026-12-03T07:28:33+00:00", bytes: 120000 }],
    open_default: "original",
    original_note: "",
    previous: [],
  };
}
export function textFixture(docId, params) {
  const meta = DOCS[docId];
  const start = Number(params.get("start") ?? 1);
  const count = Number(params.get("count") ?? 10);
  if (meta.text_status !== "ok") {
    return { status: "pending", error: "", parser_version: null, total_pages: 0, source_pages: 0, start, pages: [] };
  }
  const pages = Array.from({ length: meta.pages }, (_, i) => `Synthetic page ${i + 1}.\n`.repeat(12));
  return {
    status: "ok",
    error: "",
    parser_version: "synthetic+1",
    total_pages: pages.length,
    source_pages: pages.length,
    start,
    pages: pages.slice(start - 1, start - 1 + count).map((text, i) => ({ n: start + i, text })),
  };
}
const NOW_SP = { value: 7257.0801, date: "2026-12-08" };
export function analysisFixture(docId) {
  if (!DOCS[docId]) return null;
  const web = DOCS[docId].format === "html";
  return {
    status: "ok",
    verified: true,
    prompt_version: "institution-views-v4",
    scope: "full",
    source_chars: 20000,
    analyzed_chars: 20000,
    pages: [1, DOCS[docId].pages],
    analyzed_at: "2026-12-03T08:00:00+00:00",
    summary: [
      { text: "합성 결론: 내년 미국 주식 비중을 늘린다.", evidence: web ? ev(2) : ev(3, 1, 3) },
      { text: "합성 요점: 이익 성장이 고르게 이어진다.", evidence: ev(14, 4, 9, 21) },
      { text: "합성 요점: 근거 쪽이 없는 문장.", evidence: [] },
    ],
    views: [
      { topic: "us_equities", topic_name: "미국 주식", stances: ["확대", "중립", "축소"], stance: "확대", stance_index: 0, horizon: "tactical", speaker: "house", kind: "house", reason: "합성 이유: 이익이 늘어난다.", evidence: ev(5) },
      { topic: "us_10y", topic_name: "미국 장기금리(10년)", stances: ["상승", "횡보", "하락"], stance: "횡보", stance_index: 1, horizon: "tactical", speaker: "house", kind: "house", reason: "합성 이유: 재정 적자가 상단을 받친다.", evidence: ev(6, 7) },
    ],
    mentions: [],
    forecasts: [
      { variable: "sp500_level", variable_name: "S&P 500 지수", period: "2027", basis: "year_end", comparable: true, value: 8700, value_high: null, unit: "index", speaker: "house", evidence: ev(8),
        check: check("open", { position: "below", distance: 19.8829, distance_unit: "pct", period_end: "2027-12-31", weekdays_left: 278, actual: NOW_SP }) },
      { variable: "us_10y", variable_name: "미국 10년 금리", period: "2027", basis: "unclear", comparable: false, value: 4.75, value_high: 5.25, unit: "pct", speaker: "house", evidence: ev(8),
        check: check("basis_differs", { period_end: "2027-12-31", actual: { value: 5.01, date: "2026-12-07" } }) },
      { variable: "us_cpi", variable_name: "미국 CPI", period: "2027", basis: "q4_over_q4", comparable: true, value: 2.8, value_high: null, unit: "pct", speaker: "house", evidence: ev(10),
        check: check("observed_only", { period_end: "2027-12-31", actual: { value: 3.7173, date: "2026-09-01" } }) },
      { variable: "wti", variable_name: "WTI", period: "2026", basis: "year_end", comparable: true, value: 80, value_high: null, unit: "usd_per_bbl", speaker: "house", evidence: ev(11),
        check: check("no_data", { period_end: "2026-12-31" }) },
    ],
    korea_mentions: [{ text: "합성 한국 언급: 반도체 수출이 늘어난다.", evidence: ev(12) }],
  };
}

// The research library: a note with every section, a partial one whose finding review held back, and a held note.
const point = (text, pages) => ({ text, pages });
export const LIBRARY = {
  papers: [],
  sources: [
    { id: "alpha-institute", name: "Alpha Research Institute", url: "https://example.org/research", scope: "합성 발행처", shelf: "institution", last_success: "2026-12-08T00:00:00Z", error: null, listed_count: 3, registered_count: 3, latest_issue: "2026-12-01" },
  ],
  arrivals: [
    {
      id: "synthetic-factor-rates", source: "alpha-institute", shelf: "institution",
      title: "Synthetic Factor Returns Across Rate Regimes", url: "https://example.org/research/factor-rates",
      pdf: "https://example.org/research/factor-rates.pdf", authors: "A. Author, B. Author", issued: "2026-12-01",
      added: "2026-12-02T01:00:00Z", analysis_status: "ready",
      analysis: {
        scope: "pdf_excerpt", url: "https://example.org/research/factor-rates.pdf", page_count: 40, sampled_pages: 12, status: "ready",
        draft_backend: "api", review_backend: "subscription",
        points: {
          why_read: point("합성 노트: 국면별 표를 먼저 읽어볼 만합니다.", [22]),
          limitation: point("합성 노트: 표본이 미국 주식에 한정됩니다.", [30]),
          method_data: point("합성 노트: 1970년부터의 월간 요인 수익률을 금리 국면으로 나눴습니다.", [5, 6]),
          finding: point(FINDING, [14]),
          question: point("합성 노트: 금리 국면에 따라 요인 수익률이 달라지는가?", [2]),
        },
      },
    },
    {
      id: "synthetic-partial", source: "alpha-institute", shelf: "institution",
      title: "Synthetic Partial Note", url: "https://example.org/research/partial", authors: "C. Author",
      issued: "2026-11-28", added: "2026-11-29T01:00:00Z", analysis_status: "partial",
      analysis: {
        scope: "abstract", url: "https://example.org/research/partial", page_count: 0, sampled_pages: 0, status: "partial",
        points: { question: point("합성 노트: 질문만 검수를 통과했습니다.", []), method_data: point("합성 노트: 방법.", []) },
      },
    },
    {
      id: "synthetic-held", source: "alpha-institute", shelf: "institution",
      title: "Synthetic Held Note", url: "https://example.org/research/held", authors: "D. Author",
      issued: "2026-11-20", added: "2026-11-21T01:00:00Z", analysis_status: "held",
    },
  ],
};
