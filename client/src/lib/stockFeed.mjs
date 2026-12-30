// 종목 '뉴스·공시' 묶음(/stock, 설계 2026-12-11 §4)의 순수 함수 — 모은 기간과 건수의 말, 공시 고르기.
// 자료는 모두 GET /insight/stock-feed/{ticker}의 답에서 온다.

const DAY_MS = 86_400_000;
const parts = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

/** @param {string} iso @returns {Record<string, string>} */
const seoul = (iso) => Object.fromEntries(parts.formatToParts(new Date(iso)).map((part) => [part.type, part.value]));

/** 한국 시각: "12월 30일 10:05". @param {string | null | undefined} iso */
export function stampText(iso) {
  if (!iso) return "—";
  const at = seoul(iso);
  return `${at.month}월 ${at.day}일 ${at.hour}:${at.minute}`;
}

/**
 * 모은 기간. 한 달을 다 모으기 전에는 언제부터인지 밝힌다 — 빈 날을 '소식 없음'으로 읽지 않게.
 * @param {{ since: string | null, checked_at: string | null, days: number }} news
 */
export function newsSpan({ since, checked_at: checkedAt, days }) {
  if (!since || !checkedAt) return `최근 ${days}일`;
  const kept = new Date(checkedAt).getTime() - new Date(since).getTime();
  if (kept >= days * DAY_MS) return `최근 ${days}일`;
  const from = seoul(since);
  return `${from.month}월 ${from.day}일부터`;
}

/** @param {{ since: string | null, checked_at: string | null, days: number, items: { kind: string }[] }} news */
export function newsHeading(news) {
  const span = newsSpan(news);
  const articles = news.items.filter((item) => item.kind === "news").length;
  const notes = news.items.length - articles;
  if (!news.items.length) return `${span} 이 종목이 제목에 나온 뉴스가 없습니다`;
  if (!articles) return `${span} 장중 노트 ${notes}건, 제목에 나온 뉴스는 없음`;
  return `${span} 제목에 나온 뉴스 ${articles}건${notes ? `, 장중 노트 ${notes}건` : ""}`;
}

/**
 * 임원·주요주주 보고처럼 수가 많은 지분공시는 고를 때만 섞는다. 그것뿐이면 그대로 보인다.
 * @template {{ ownership: boolean }} T
 * @param {T[]} filings @param {boolean} withOwnership @returns {T[]}
 */
export function filingsShown(filings, withOwnership) {
  const others = filings.filter((filing) => !filing.ownership);
  return withOwnership || !others.length ? filings : others;
}

/** @param {Record<string, number>} counts @returns {{ label: string }[]} */
export function countChips(counts) {
  return Object.entries(counts)
    .sort(([a, x], [b, y]) => y - x || a.localeCompare(b, "ko"))
    .map(([type, count]) => ({ label: `${type} ${count.toLocaleString("ko-KR")}건` }));
}
