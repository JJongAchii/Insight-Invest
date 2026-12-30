// Synthetic GET /insight/stock-feed/{ticker} answers for stockFeed.smoke.mjs, in the shape
// server/app/routers/insight.py get_stock_feed returns. Companies, articles and filings are made up.
const at = (day, time) => `2026-12-${day}T${time}:00+09:00`;

const NEWS = [
  { id: "a", kind: "news", title: "가나전자, 새 공정 가동…수주 확대 기대", publisher: "합성일보", url: "https://example.test/news/a",
    headline: "합성일보: 가나전자, 12월 새 공정 가동", update: false, published_at: at(17, "10:02") },
  { id: "n1:000010", kind: "note", title: "지수 하락 기여가 가장 커 약세의 중심에 있다.", label: "데이터", headline: "반도체가 지수를 끌어내린다",
    chg_pct: -2.8, sources: [], published_at: at(17, "09:31") },
  { id: "n0:000010", kind: "note", title: "증설 소식이 상승에 힘을 보탠 것으로 보인다.", label: "해석", headline: "대형주가 강하다", chg_pct: 1.4,
    sources: [{ title: "가나전자 증설", publisher: "합성경제", url: "https://example.test/news/n0", published_at: at(16, "13:00") }],
    published_at: at(16, "14:00") },
  { id: "b", kind: "news", title: "가나전자 배당 확대", publisher: "합성경제", url: "https://example.test/news/b",
    headline: "가나전자 배당 확대", update: true, published_at: at(15, "08:10") },
];

const filing = (day, i, extra = {}) => ({
  id: `202612${day}0000${String(i).padStart(2, "0")}`, date: `2026-12-${day}`, type: "거래소공시", ownership: false,
  title: "단일판매·공급계약체결", detail: null, marks: [], filer: null,
  url: `https://dart.fss.or.kr/dsaf001/main.do?rcpNo=202612${day}0000${String(i).padStart(2, "0")}`, ...extra,
});
const owned = (day, i) => filing(day, i, { type: "지분공시", ownership: true, title: "임원·주요주주특정증권등소유상황보고서", filer: "홍합성" });

const FILINGS = [
  owned(17, 1), filing(16, 2, { marks: ["기재정정"], detail: "합성 장비 공급(2차)" }), owned(16, 1), filing(15, 1, { marks: ["이후 정정됨"], title: "현금·현물배당결정" }),
  ...Array.from({ length: 9 }, (_, i) => filing("0" + (9 - i), 1, { type: "주요사항보고", title: `합성 결정 ${i + 1}` })),
];

export const FEED = {
  news: { state: "ready", since: at("01", "09:00"), checked_at: at(17, "10:05"), days: 30, items: NEWS },
  filings: {
    state: "ready", as_of: "2026-12-17", period: "최근 1년", ticker: "000010",
    sentence: "최근 30일 공시 13건(지분공시 2건 포함). 지분공시를 빼면 가장 최근은 12월 16일 단일판매·공급계약체결 기재정정입니다.",
    counts: { 거래소공시: 14, 정기공시: 4, 주요사항보고: 9, 지분공시: 1204 }, filings: FILINGS,
  },
};

export const EMPTY_FEED = {
  news: { ...FEED.news, items: [] },
  filings: { ...FEED.filings, state: "none", sentence: null, counts: {}, filings: [] },
};

// The first year is still being collected: only what came after the last missing day is listed.
export const PARTIAL_FEED = {
  news: FEED.news,
  filings: { ...FEED.filings, period: "12월 10일부터", counts: { 거래소공시: 2, 지분공시: 2 }, filings: FILINGS.slice(0, 4),
    sentence: "12월 10일부터 공시 4건(지분공시 2건 포함). 지분공시를 빼면 가장 최근은 12월 16일 단일판매·공급계약체결 기재정정입니다." },
};
export const PARTIAL_EMPTY = { news: FEED.news, filings: { ...EMPTY_FEED.filings, period: "12월 10일부터" } };

export const WAITING_FEED = {
  news: { state: "awaiting", since: null, checked_at: null, days: 30, items: [] }, filings: { state: "awaiting" },
};

export const OWNERSHIP_ONLY = {
  news: { ...FEED.news, state: "stale", checked_at: at(17, "02:00"), items: NEWS.slice(1, 2) },
  filings: { ...FEED.filings, sentence: "최근 30일 공시 2건은 모두 지분공시입니다.", counts: { 지분공시: 2 }, filings: [owned(17, 1), owned(16, 1)] },
};
