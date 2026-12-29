// 테크 피드 탭의 합성 응답(GET /market-desk/tech). 화면의 시계는 NOW에 맞춘다.
export const NOW = "2026-12-29T14:50:00+09:00";
export const LAST_VISIT = "2026-12-29T11:00:00+09:00";
const CHECKED = "2026-12-29T14:45:25+09:00";

const post = (source, title, received_at, { published_at = received_at, summary = "", path = title } = {}) => ({
  source, title, summary, received_at, published_at, url: `https://example.com/${encodeURIComponent(path)}`,
});
export const LONG_WORD = "https://example.com/" + "unbroken-path-segment".repeat(12);

/** 받은 시각 내림차순. 지난 방문(11:00) 뒤에 받은 글은 두 건이다. */
export const posts = [
  // 오전 9시 발행으로 적혔지만 피드에는 오후에 나타난 글: 맨 위에 새 글로 온다.
  post("openai", "Introducing a new open-weight model", "2026-12-29T14:31:00+09:00",
    { published_at: "2026-12-29T00:00:00+00:00", summary: "A smaller model that runs on a laptop.", path: "open-weight" }),
  post("geeknews", "카카오클라우드, 관리자 계정 탈취로 개인정보 유출", "2026-12-29T11:28:00+09:00",
    { published_at: "2026-12-29T11:20:00+09:00", summary: "카카오엔터프라이즈가 운영하는 카카오클라우드에서…", path: "kakao" }),
  post("openai", "How we monitor internal coding agents", "2026-12-29T02:10:00+09:00",
    { published_at: "2026-12-28T00:00:00+00:00", path: "agents" }),
  post("geeknews", `Show GN: ${LONG_WORD}`, "2026-12-28T23:50:00+09:00", { summary: LONG_WORD, path: "long" }),
  post("toss-tech", "페이퍼 제로 #6: 서류를 읽고 옮겨 적는 OCR", "2026-12-28T14:38:00+09:00",
    { published_at: "2026-12-28T14:32:00+09:00", summary: "증빙 서류를 사람이 옮겨 적던 일을 줄인 이야기입니다.", path: "toss" }),
];
const source = (id, publisher, last_success = CHECKED, stopped = false) => ({ id, publisher, last_success, stopped });
export const sources = [
  source("geeknews", "GeekNews"),
  source("github-engineering", "GitHub Engineering", "2026-12-02T02:32:43+09:00", true),
  source("new-blog", "새로 등록한 블로그", null, true),
  source("openai", "OpenAI"),
  source("postgresql", "PostgreSQL"),
  source("toss-tech", "토스 기술 블로그"),
];

export const techFeed = (over = {}) => ({
  state: "ready", checked_at: CHECKED, items: posts, sources, seen_through: LAST_VISIT, ...over,
});
export const AWAITING = { state: "awaiting", checked_at: null, items: [], sources: [], seen_through: null };
