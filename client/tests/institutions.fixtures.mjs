// Fixtures for the institutions library smoke (shapes of the /institutions API, ADR-0038).
export const GS = "1".repeat(64);
export const WMR_OLD = "2".repeat(64);
export const WMR_NEW = "3".repeat(64);
export const VIX = "4".repeat(64);
export const SPARK = "5".repeat(64);
export const SPARK_TITLE = "Rates Are Still Restrictive";
// Stage 1-C: an article and a podcast episode read as text parts, and a PDF cut at the page cap.
export const ARTICLE = "6".repeat(64);
export const ARTICLE_TITLE = "Why Bonds Still Diversify";
export const ARTICLE_MARKUP = "<b>not bold</b>"; // text that looks like markup stays text
export const EPISODE = "7".repeat(64);
export const EPISODE_TITLE = "Giving Thanks After a Bumpy Year in Markets";
export const EPISODE_AUDIO = "https://cdn.example.com/the-markets/ep-1.mp3";
export const LONG_PDF = "8".repeat(64);
// A series with more than one page of documents, reached only through its series filter.
export const PAGED_SERIES = "pimco-insights";
export const PAGED_COUNT = 60;
// Stage 2-A: extracted key points, views and forecasts (ADR-0040).
export const ANALYSIS_MARKUP = "<i>overweight</i>";
export const ANALYSIS_PENDING = "다음 정리(최대 10분) 뒤에 만듭니다.";
export const ANALYSIS_NOT_ALLOWED = "AI 처리 불가 · 원문 보기";
export const HTML_EMPTY =
  "이 페이지에서 본문을 찾지 못했습니다(화면을 스크립트로 그리는 페이지일 수 있습니다). 원문으로 보세요.";
export const ARCHIVE_URL =
  "https://insight-invest-datalake.s3.ap-northeast-2.amazonaws.com/institutions/raw/jpm-am-weekly-market-recap/2026/11/fixture.pdf?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Expires=300&X-Amz-Signature=fixture";
export const GS_TITLE =
  "Market Monitor — The Short and Long | Weekly view of global markets and the policy path, November 27, 2026";
export const ARCHIVE_NOTE = "이 주소는 지금 더 새 호를 보여 줍니다. 이 호는 수집본으로 보세요.";

// "normal": the poller checked a minute ago; "stale": its last check was three hours ago;
// "counts": also series waiting for their first visit and health files that could not be read.
// alertsMode "legacy": the alerts API of the release before topic and outlook alerts.
export const fixtureClock = { statusMode: "normal", archiveMode: "ok", alertsMode: "current" };

// Alert settings as the API keeps them (stage 1-C, then topics and annual outlooks): all off.
export const alertState = { collection: false, series: [], topics: [], outlooks: false };
export function resetAlerts() {
  alertState.collection = false;
  alertState.series = [];
  alertState.topics = [];
  alertState.outlooks = false;
}
export const ARCHIVE_MISSING = "수집본 파일을 찾지 못했습니다. 원문으로 보세요.";

const minutesAgo = (minutes) => new Date(Date.now() - minutes * 60_000).toISOString();

const item = (doc_id, extra) => ({
  doc_id,
  division: "Asset Management",
  title_source: "series",
  format: "pdf",
  is_data: false,
  issue_date: null,
  published_at: null,
  backfill: false,
  url: "https://am.jpmorgan.com/weekly_market_recap.pdf",
  text_status: "ok",
  text_error: "",
  pages: 25,
  revision_count: 1,
  ...extra,
});

const ITEMS = [
  item(GS, {
    series_id: "gsam-weekly-market-monitor",
    firm: "Goldman Sachs",
    series_title: "Market Monitor",
    title: GS_TITLE,
    topics: [{ id: "inflation", name: "인플레이션" }],
    korea: true,
    title_source: "pdf_metadata",
    first_seen_at: "2026-11-30T07:30:00+00:00",
    issue_date: "2026-11-27",
    url: "https://am.gs.com/market_monitor_112726.pdf",
    channel: "dated_url",
  }),
  item(WMR_NEW, {
    series_id: "jpm-am-weekly-market-recap",
    firm: "J.P. Morgan",
    series_title: "Weekly Market Recap",
    title: "Weekly Market Recap",
    first_seen_at: "2026-11-30T07:25:00+00:00",
    channel: "fixed_snapshot",
  }),
  item(EPISODE, {
    series_id: "gs-the-markets",
    firm: "Goldman Sachs",
    division: "Goldman Sachs",
    series_title: "The Markets",
    title: EPISODE_TITLE,
    title_source: "listing",
    format: "podcast",
    pages: 1,
    published_at: "2026-11-29T15:00:00+00:00",
    first_seen_at: "2026-11-29T16:00:00+00:00",
    url: "https://www.goldmansachs.com/insights/the-markets/giving-thanks",
    channel: "podcast",
    media_url: EPISODE_AUDIO,
    media_type: "audio/mpeg",
  }),
  item(ARTICLE, {
    series_id: "aqr-perspectives",
    firm: "AQR",
    division: "AQR",
    series_title: "Perspectives",
    title: ARTICLE_TITLE,
    title_source: "listing",
    format: "html",
    pages: 2,
    published_at: "2026-11-29T13:00:00+00:00",
    first_seen_at: "2026-11-29T14:00:00+00:00",
    url: "https://www.aqr.com/Insights/Perspectives/why-bonds-still-diversify",
    channel: "sitemap",
  }),
  item(LONG_PDF, {
    series_id: "bofa-year-ahead",
    firm: "Bank of America",
    division: "Global Research",
    series_title: "Year Ahead",
    title: "Year Ahead 2027",
    pages: 300,
    first_seen_at: "2026-11-29T12:00:00+00:00",
    url: "https://business.bofa.com/year-ahead-2027.pdf",
    channel: "dated_url",
  }),
  item(VIX, {
    series_id: "cboe-vix-history",
    firm: "Cboe",
    division: "Cboe",
    series_title: "VIX index history (CSV)",
    title: "VIX index history (CSV)",
    format: "csv",
    is_data: true,
    pages: 1,
    first_seen_at: "2026-11-29T02:11:00+00:00",
    channel: "fixed_snapshot",
  }),
  // A feed article that was already listed when its series was first read (stage 1-B).
  item(SPARK, {
    series_id: "apollo-daily-spark",
    firm: "Apollo",
    division: "Apollo Academy",
    series_title: "The Daily Spark",
    title: SPARK_TITLE,
    title_source: "listing",
    format: "html",
    text_status: "empty", // a page drawn by scripts: no article text
    pages: null,
    published_at: "2026-11-27T13:00:00+00:00",
    backfill: true,
    first_seen_at: "2026-11-28T10:00:00+00:00",
    url: "https://www.apolloacademy.com/rates-are-still-restrictive/",
    channel: "feed",
  }),
  item(WMR_OLD, {
    series_id: "jpm-am-weekly-market-recap",
    firm: "J.P. Morgan",
    series_title: "Weekly Market Recap",
    title: "Weekly Market Recap",
    first_seen_at: "2026-11-27T08:12:20+00:00",
    channel: "fixed_snapshot",
  }),
];

const PUBLIC = (doc, state) => {
  const { channel, ...rest } = doc; // channel is a detail-only field
  void channel;
  const marks = state.get(doc.doc_id) ?? { read: doc.doc_id === WMR_OLD, saved: false };
  return { ...rest, read: marks.read, saved: marks.saved };
};

function pagedSeries() {
  return Array.from({ length: PAGED_COUNT }, (_, i) =>
    item(`9${String(i).padStart(63, "0")}`, {
      series_id: PAGED_SERIES,
      firm: "PIMCO",
      division: "PIMCO",
      series_title: "PIMCO Insights",
      title: `PIMCO Insights ${i + 1}`,
      title_source: "listing",
      format: "html",
      pages: 1,
      first_seen_at: new Date(Date.UTC(2026, 10, 20, 0, 0) - i * 3_600_000).toISOString(),
      url: `https://www.pimco.com/us/en/insights/${i + 1}`,
      channel: "sitemap",
    }),
  );
}

function docs(params, state) {
  if (params.get("series") === PAGED_SERIES) {
    const offset = Number(params.get("offset") ?? 0);
    const limit = Number(params.get("limit") ?? 50);
    const list = pagedSeries();
    return {
      state: "ready",
      total: list.length,
      offset,
      limit,
      items: list.slice(offset, offset + limit).map((d) => PUBLIC(d, state)),
      facets: { firms: [{ firm: "PIMCO", count: list.length }], series: [{ series_id: PAGED_SERIES, title: "PIMCO Insights", firm: "PIMCO", count: list.length }] },
    };
  }
  const format = params.get("format") ?? "documents";
  let list = ITEMS.filter((d) => (format === "all" ? true : d.is_data === (format === "data")));
  const facetsSource = list;
  const firm = params.get("firm");
  const series = params.get("series");
  const view = params.get("state");
  const q = (params.get("q") ?? "").toLowerCase();
  const topic = params.get("topic");
  const korea = params.get("korea");
  if (topic) list = list.filter((d) => d.topics?.some((tag) => tag.id === topic));
  if (korea !== null) list = list.filter((d) => d.korea === (korea === "true"));
  if (firm) list = list.filter((d) => d.firm === firm);
  if (series) list = list.filter((d) => d.series_id === series);
  if (view === "unread") list = list.filter((d) => !PUBLIC(d, state).read);
  if (view === "saved") list = list.filter((d) => PUBLIC(d, state).saved);
  if (q) {
    list = list.filter((d) =>
      (d.doc_id === GS && ["core pce", "근원 pce"].includes(q)) ||
      [d.title, d.firm, d.series_title].join(" ").toLowerCase().includes(q)
    );
  }
  const offset = Number(params.get("offset") ?? 0);
  const limit = Number(params.get("limit") ?? 50);
  const firms = new Map();
  const seriesMap = new Map();
  for (const d of facetsSource) {
    firms.set(d.firm, (firms.get(d.firm) ?? 0) + 1);
    const entry = seriesMap.get(d.series_id) ?? { series_id: d.series_id, title: d.series_title, firm: d.firm, count: 0 };
    entry.count += 1;
    seriesMap.set(d.series_id, entry);
  }
  return {
    state: "ready",
    total: list.length,
    offset,
    limit,
    items: list.slice(offset, offset + limit).map((d) => PUBLIC(d, state)),
    facets: {
      firms: [...firms].map(([name, count]) => ({ firm: name, count })).sort((a, b) => b.count - a.count || a.firm.localeCompare(b.firm)),
      series: [...seriesMap.values()],
      topics: [{ id: "inflation", name: "인플레이션", count: 1 }],
    },
  };
}

function detail(docId, state) {
  const doc = ITEMS.find((d) => d.doc_id === docId);
  if (!doc) return { __status: 404, detail: "자료를 찾지 못했습니다." };
  const sameSeries = ITEMS.filter((d) => d.series_id === doc.series_id);
  const newer = sameSeries.some((d) => d.first_seen_at > doc.first_seen_at);
  const archiveFirst = doc.channel === "fixed_snapshot" && newer;
  return {
    ...PUBLIC(doc, state),
    channel: doc.channel,
    display: "full",
    revisions: [{ sha256: "a".repeat(64), seen_at: doc.first_seen_at, bytes: 231398 }],
    open_default: archiveFirst ? "archive" : "original",
    original_note: archiveFirst ? ARCHIVE_NOTE : "",
    previous: sameSeries.filter((d) => d.first_seen_at < doc.first_seen_at).map((d) => PUBLIC(d, state)),
  };
}

function pdfPages(n) {
  return Array.from({ length: n }, (_, i) => `Page ${i + 1} text.\nMarkets rose on softer inflation.`);
}

const TEXTS = {
  [ARTICLE]: {
    parser_version: "trafilatura-2.0.0+1",
    pages: [
      `Bonds and stocks moved together in 2022, and ${ARTICLE_MARKUP} is how it was typed.`,
      "Over longer horizons the correlation has been negative more often than not.",
    ],
  },
  [EPISODE]: {
    parser_version: "podcast+1",
    pages: ["The hosts look back on a bumpy year for rates, credit and equities."],
  },
  [LONG_PDF]: { parser_version: "pypdf-6.18.0+1", pages: pdfPages(300), source_pages: 340 },
};

function text(docId, params) {
  const start = Number(params.get("start") ?? 1);
  const count = Number(params.get("count") ?? 10);
  if (docId === SPARK) {
    return { status: "empty", error: "", parser_version: "trafilatura-2.0.0+1", total_pages: 0, source_pages: 0, start, pages: [] };
  }
  const { parser_version, pages, source_pages } = TEXTS[docId] ?? { parser_version: "pypdf-6.18.0+1", pages: pdfPages(25) };
  return {
    status: "ok",
    error: "",
    parser_version,
    total_pages: pages.length,
    source_pages: source_pages ?? pages.length,
    start,
    pages: pages.slice(start - 1, start - 1 + count).map((t, i) => ({ n: start + i, text: t })),
  };
}

const NO_ANALYSIS = {
  verified: false,
  prompt_version: null,
  scope: null,
  source_chars: 0,
  analyzed_chars: 0,
  pages: [],
  analyzed_at: null,
  summary: [],
  views: [],
  mentions: [],
  forecasts: [],
  korea_mentions: [],
};
const ev = (page, text) => [{ page, text }];

function analysis(docId) {
  if (docId === WMR_NEW) {
    return {
      ...NO_ANALYSIS,
      status: "ok",
      prompt_version: "institution-views-v2",
      scope: "full",
      source_chars: 14934,
      analyzed_chars: 14934,
      pages: [1, 6],
      analyzed_at: "2026-12-01T09:05:00+00:00",
      summary: [
        { text: "미국 주식 비중 확대를 유지한다.", evidence: ev(3, "We stay overweight U.S. equities over the next 12 months.") },
        { text: `금리는 범위에 머물고 이익이 주가를 이끈다 ${ANALYSIS_MARKUP}`, evidence: ev(4, "Rates hold in a range while earnings lead.") },
      ],
      // In topic order, as the API serves them; the fixture mixes kinds to show both sections.
      views: [
        { topic: "us_equities", topic_name: "미국 주식", stances: ["확대", "중립", "축소"], stance: "확대", stance_index: 0, horizon: "tactical", speaker: "house", kind: "house", reason: "이익 성장이 고르게 이어진다.", evidence: ev(3, "Earnings growth stays broad across sectors.") },
        { topic: "us_10y", topic_name: "미국 장기금리(10년)", stances: ["상승", "횡보", "하락"], stance: "횡보", stance_index: 1, horizon: "strategic", speaker: "author", kind: "individual", reason: "재정 적자가 상단을 막지 못한다.", evidence: ev(4, "Ten-year yields should hold in a range.") },
        { topic: "fed_policy", topic_name: "연준 정책", stances: ["인하 지속", "동결", "인상 쪽"], stance: "동결", stance_index: 1, horizon: "tactical", speaker: "house", kind: "house", reason: "한 번 더 올린 뒤 오래 멈춘다.", evidence: ev(4, "One more hike, then a long hold.") },
      ],
      mentions: [{ topic: "ai_cycle", topic_name: "AI 투자 사이클", evidence: ev(5, "AI capex remains a theme for next year.") }],
      forecasts: [
        { variable: "sp500_level", variable_name: "S&P 500 지수", period: "2027", basis: "year_end", comparable: true, value: 7400, value_high: null, unit: "index", speaker: "house", evidence: ev(2, "We expect the S&P 500 to end 2027 at 7,400.") },
        { variable: "us_10y", variable_name: "미국 10년 금리", period: "2027", basis: "unclear", comparable: false, value: 4, value_high: 4.25, unit: "pct", speaker: "house", evidence: ev(4, "We see 10-year yields between 4% and 4.25%.") },
        { variable: "us_real_gdp", variable_name: "미국 실질 GDP", period: "2026-Q4", basis: "q4_over_q4", comparable: true, value: 2.1, value_high: null, unit: "pct", speaker: "house", evidence: ev(1, "In the fourth quarter we expect growth of about 2.1%.") },
      ],
      korea_mentions: [{ text: "한국 수출 기업이 AI 투자의 수혜를 본다.", evidence: ev(5, "Korean exporters benefit from the AI build-out.") }],
    };
  }
  if (docId === LONG_PDF) {
    return {
      ...NO_ANALYSIS,
      status: "ok",
      prompt_version: "institution-views-v2",
      scope: "excerpt",
      source_chars: 340000,
      analyzed_chars: 48000,
      pages: [1, 12],
      analyzed_at: "2026-12-01T09:15:00+00:00",
      summary: [{ text: "2027년 성장은 둔화하지만 침체는 피한다.", evidence: ev(2, "Growth slows in 2027 but a recession is avoided.") }],
      // An API from before the stance rail: no stances; a v1 result: Korea without a Korean line.
      views: [{ topic: "us_economy", topic_name: "미국 경기", stance: "둔화", stance_index: 1, horizon: "tactical", speaker: "house", kind: "house", reason: "재정 지원이 줄어든다.", evidence: ev(2, "Less fiscal support slows growth.") }],
      korea_mentions: [{ evidence: ev(9, "Korean exporters face a slower 2027.") }],
    };
  }
  if (docId === GS) return { ...NO_ANALYSIS, status: "not_allowed" };
  if (docId === SPARK) return { ...NO_ANALYSIS, status: "no_text" };
  return { ...NO_ANALYSIS, status: "pending" };
}

// One topic of the views screens, enough for its detail page (fed_policy).
const FED_STANCES = ["인하 지속", "동결", "인상 쪽"];
function briefDoc(docId, firm, division, title, firstSeen) {
  return { doc_id: docId, firm, division, title, series_title: title, format: "pdf", first_seen_at: firstSeen, date: firstSeen };
}
function fedView(doc, index, reason) {
  return {
    doc,
    topic: "fed_policy",
    topic_name: "연준 정책",
    stance: FED_STANCES[index],
    stance_index: index,
    reason,
    evidence: [{ page: 2, text: "We expect the Fed to hold rates for now." }],
    house: true,
    stale: false,
    representative: true,
  };
}
function topicDetail(topicId) {
  if (topicId !== "fed_policy") return null;
  const jpm = briefDoc(WMR_NEW, "J.P. Morgan", "Asset Management", "Weekly Market Recap", minutesAgo(60));
  const jpmBefore = briefDoc(WMR_OLD, "J.P. Morgan", "Asset Management", "Weekly Market Recap", minutesAgo(60 * 24 * 5));
  const gs = briefDoc(GS, "Goldman Sachs", "", "Top of Mind", minutesAgo(60 * 24 * 2));
  const views = [fedView(jpm, 0, "물가가 내려가 인하를 이어 간다."), fedView(gs, 1, "한동안 금리를 묶어 둔다.")];
  return {
    state: "ready",
    generated_at: minutesAgo(5),
    topic: {
      id: "fed_policy",
      name: "연준 정책",
      stances: FED_STANCES,
      points: views,
      counts: [1, 1, 0],
      agreement: null,
      firm_count: 2,
      changes: 1,
      last_change_at: jpm.first_seen_at,
    },
    views,
    opinions: [],
    changes: [{ before: fedView(jpmBefore, 1, "한동안 묶어 둔다."), after: views[0] }],
    forecasts: [],
    recent: [jpm, gs],
  };
}

export function institutionsFixture(path, params, { method, body, state }) {
  if (path === "institutions/status") {
    return {
      state: "ready",
      generated_at: minutesAgo(1),
      last_collected_at: minutesAgo(6),
      checked_at: minutesAgo(fixtureClock.statusMode === "stale" ? 180 : 1),
      // "normal" has the shape a poller before 1-C wrote: no waiting or unreadable counts.
      series:
        fixtureClock.statusMode === "counts"
          ? { total: 41, ok: 35, overdue: 2, stopped: 1, failed: 0, waiting: 2, unreadable: 1 }
          : { total: 38, ok: 35, overdue: 2, stopped: 1, failed: 0 },
      stopped: [{ series_id: "stifel-weekly-market-perspectives", status: "blocked", reason: "blocked with HTTP 403" }],
      documents: ITEMS.length,
    };
  }
  if (path === "institutions/docs") return docs(params, state);
  if (path === "institutions/alerts") {
    if (fixtureClock.alertsMode === "legacy") {
      return { collection: alertState.collection, series: alertState.series, push_ready: false };
    }
    return { ...alertState, push_ready: false };
  }
  if (path === "institutions/alerts/collection" && method === "PUT") {
    alertState.collection = Boolean(body?.enabled);
    return { ...alertState, push_ready: false };
  }
  if (path === "institutions/alerts/outlooks" && method === "PUT") {
    alertState.outlooks = Boolean(body?.enabled);
    return { ...alertState, push_ready: false };
  }
  const topicFollow = path.match(/^institutions\/alerts\/topics\/([a-z][a-z0-9_]{1,40})$/);
  if (topicFollow && method === "PUT") {
    const [, topicId] = topicFollow;
    if (body?.enabled && !topicDetail(topicId)) {
      return { __status: 404, detail: "이 주제를 찾지 못했습니다." };
    }
    alertState.topics = body?.enabled
      ? [...new Set([...alertState.topics, topicId])].sort()
      : alertState.topics.filter((t) => t !== topicId);
    return { ...alertState, push_ready: false };
  }
  const topicPage = path.match(/^institutions\/topics\/([a-z_]+)$/);
  if (topicPage) return topicDetail(topicPage[1]) ?? { __status: 404, detail: "이 주제를 찾지 못했습니다." };
  const follow = path.match(/^institutions\/alerts\/series\/([a-z0-9-]+)$/);
  if (follow && method === "PUT") {
    const [, seriesId] = follow;
    if (body?.enabled && !ITEMS.some((d) => d.series_id === seriesId)) {
      return { __status: 404, detail: "이 시리즈를 찾지 못했습니다." };
    }
    alertState.series = body?.enabled
      ? [...new Set([...alertState.series, seriesId])].sort()
      : alertState.series.filter((s) => s !== seriesId);
    return { ...alertState, push_ready: false };
  }
  const match = path.match(/^institutions\/docs\/([0-9a-f]{64})(?:\/(archive|text|read|saved|analysis))?$/);
  if (!match) return { __status: 404, detail: "unknown fixture path" };
  const [, docId, tail] = match;
  if (!tail) return detail(docId, state);
  if (tail === "archive") {
    if (fixtureClock.archiveMode === "missing") return { __status: 404, detail: ARCHIVE_MISSING };
    return { url: ARCHIVE_URL, expires_at: "2026-11-30T07:43:00+00:00", filename: "fixture.pdf", content_type: "application/pdf" };
  }
  if (tail === "text") return text(docId, params);
  if (tail === "analysis") return analysis(docId);
  if (method === "PUT") {
    const marks = state.get(docId) ?? { read: false, saved: false };
    if (tail === "read") marks.read = Boolean(body?.read);
    if (tail === "saved") marks.saved = Boolean(body?.saved);
    state.set(docId, marks);
    return { doc_id: docId, ...marks };
  }
  return { __status: 405, detail: "method" };
}
