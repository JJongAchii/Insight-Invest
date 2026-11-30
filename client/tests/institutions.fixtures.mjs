// Fixtures for the institutions library smoke (shapes of the /institutions API, ADR-0038).
export const GS = "1".repeat(64);
export const WMR_OLD = "2".repeat(64);
export const WMR_NEW = "3".repeat(64);
export const VIX = "4".repeat(64);
export const SPARK = "5".repeat(64);
export const SPARK_TITLE = "Rates Are Still Restrictive";
export const ARCHIVE_URL =
  "https://insight-invest-datalake.s3.ap-northeast-2.amazonaws.com/institutions/raw/jpm-am-weekly-market-recap/2026/11/fixture.pdf?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Expires=300&X-Amz-Signature=fixture";
export const GS_TITLE =
  "Market Monitor — The Short and Long | Weekly view of global markets and the policy path, November 27, 2026";
export const ARCHIVE_NOTE = "이 주소는 지금 더 새 호를 보여 줍니다. 이 호는 수집본으로 보세요.";

// "normal": the poller checked a minute ago; "stale": its last check was three hours ago.
export const fixtureClock = { statusMode: "normal", archiveMode: "ok" };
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
    text_status: "unsupported",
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

function docs(params, state) {
  const format = params.get("format") ?? "documents";
  let list = ITEMS.filter((d) => (format === "all" ? true : d.is_data === (format === "data")));
  const facetsSource = list;
  const firm = params.get("firm");
  const series = params.get("series");
  const view = params.get("state");
  const q = (params.get("q") ?? "").toLowerCase();
  if (firm) list = list.filter((d) => d.firm === firm);
  if (series) list = list.filter((d) => d.series_id === series);
  if (view === "unread") list = list.filter((d) => !PUBLIC(d, state).read);
  if (view === "saved") list = list.filter((d) => PUBLIC(d, state).saved);
  if (q) list = list.filter((d) => `${d.title} ${d.firm} ${d.series_title}`.toLowerCase().includes(q));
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

function text(params) {
  const start = Number(params.get("start") ?? 1);
  const count = Number(params.get("count") ?? 10);
  const pages = Array.from({ length: 25 }, (_, i) => `Page ${i + 1} text.\nMarkets rose on softer inflation.`);
  return {
    status: "ok",
    error: "",
    parser_version: "pypdf-6.18.0+1",
    total_pages: pages.length,
    start,
    pages: pages.slice(start - 1, start - 1 + count).map((t, i) => ({ n: start + i, text: t })),
  };
}

export function institutionsFixture(path, params, { method, body, state }) {
  if (path === "institutions/status") {
    return {
      state: "ready",
      generated_at: minutesAgo(1),
      last_collected_at: minutesAgo(6),
      checked_at: minutesAgo(fixtureClock.statusMode === "stale" ? 180 : 1),
      series: { total: 38, ok: 35, overdue: 2, stopped: 1, failed: 0 },
      stopped: [{ series_id: "stifel-weekly-market-perspectives", status: "blocked", reason: "blocked with HTTP 403" }],
      documents: ITEMS.length,
    };
  }
  if (path === "institutions/docs") return docs(params, state);
  const match = path.match(/^institutions\/docs\/([0-9a-f]{64})(?:\/(archive|text|read|saved))?$/);
  if (!match) return { __status: 404, detail: "unknown fixture path" };
  const [, docId, tail] = match;
  if (!tail) return detail(docId, state);
  if (tail === "archive") {
    if (fixtureClock.archiveMode === "missing") return { __status: 404, detail: ARCHIVE_MISSING };
    return { url: ARCHIVE_URL, expires_at: "2026-11-30T07:43:00+00:00", filename: "fixture.pdf", content_type: "application/pdf" };
  }
  if (tail === "text") return text(params);
  if (method === "PUT") {
    const marks = state.get(docId) ?? { read: false, saved: false };
    if (tail === "read") marks.read = Boolean(body?.read);
    if (tail === "saved") marks.saved = Boolean(body?.saved);
    state.set(docId, marks);
    return { doc_id: docId, ...marks };
  }
  return { __status: 405, detail: "method" };
}
