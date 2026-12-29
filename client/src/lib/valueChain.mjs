// @ts-check
// 가치사슬 절(/insight 섹터·테마 탭)의 순수 함수 — 체인·기간 칩과 URL, 노선도 배치, 상태 말과 비중 표기, 종목 링크.
// 숫자와 문장은 모두 보고서 JSON(GET /insight/value-chain, server/module/value_chain.py)에서 온다. 여기서는 고르고
// 늘어놓고 글자로 옮기기만 하며, 문장을 새로 짓지 않는다.

const DASH = "—";
/** 공시에 단계별 금액이 없어 단계를 정하지 않은 종목을 모은 칸의 key와 이름(서버 module/value_chain.UNSTAGED·UNSTAGED_NAME). */
export const UNSTAGED_KEY = "unstaged";
export const UNSTAGED_NAME = "단계 미정";

/** 체인 칩의 URL 키(보고서의 체인 key가 값이다). */
export const CHAIN_PARAM = "chain";
/** 기간 칩의 URL 키. 섹터 지도가 이미 `period`를 쓰므로 따로 둔다. */
export const PERIOD_PARAM = "chain_period";
/** 키가 없을 때의 기간 — 1개월. */
export const DEFAULT_PERIOD = "1m";
/** 노선도가 가로로 놓이는 가장 좁은 폭(px). 화면 폭이 아니라 노선도가 놓인 칸의 폭이다(사이드바를 뺀 폭). */
export const WIDE_MIN = 720;

/** 서버(module/value_chain.STATUSES)와 같은 상태 말 — 보고서에 statuses가 없을 때만 쓴다. */
const STATUS_WORDS = /** @type {const} */ ({ aggregated: "집계", thin: "거래 적음", missing: "기준일 시세 없음" });

/**
 * URL 값 → 고른 체인 key. 값이 없거나 보고서에 없는 체인이면 첫 체인(보고서 순서). 체인이 없으면 null.
 * @param {ReadonlyArray<{ key: string }>} chains
 * @param {string | null | undefined} param
 * @returns {string | null}
 */
export function pickChain(chains, param) {
  return chains.find((chain) => chain.key === param)?.key ?? chains[0]?.key ?? null;
}

/**
 * URL 값 → 고른 기간 key. 값이 없거나 보고서에 없는 기간이면 1개월, 1개월도 없으면 보고서의 마지막(가장 긴) 기간.
 * @param {ReadonlyArray<{ key: string }>} periods
 * @param {string | null | undefined} param
 * @returns {string | null}
 */
export function pickPeriod(periods, param) {
  const known = (/** @type {string | null | undefined} */ key) => periods.some((period) => period.key === key);
  if (known(param)) return /** @type {string} */ (param);
  if (known(DEFAULT_PERIOD)) return DEFAULT_PERIOD;
  return periods[periods.length - 1]?.key ?? null;
}

/**
 * 노선도 칸의 폭 → 가로로 놓을지. 재기 전(0)에는 세로다.
 * @param {number} width
 */
export const isWide = (width) => width >= WIDE_MIN;

/**
 * 역 사이를 잇는 선의 자리 — 첫 역은 표지에서 시작하고 마지막 역은 표지에서 끝난다. 역이 하나면 선이 없다.
 * @param {number} index
 * @param {number} count
 * @returns {"only" | "first" | "middle" | "last"}
 */
export function railPart(index, count) {
  if (count <= 1) return "only";
  if (index === 0) return "first";
  return index === count - 1 ? "last" : "middle";
}

/**
 * 역 펼침 — 한 번에 한 역만 열고, 열린 역을 다시 누르면 닫는다.
 * @param {string | null} current
 * @param {string} key
 * @returns {string | null}
 */
export const toggleStage = (current, key) => (current === key ? null : key);

/**
 * 화면에 찍힌 변화 글자의 부호 → 1·−1·0. 등락색은 이것으로 고른다: 반올림해 '0.0%'·'0억'으로 찍힌 값은 부호도
 * 색도 없다(값이 아주 작게 양수여도 초록으로 칠하지 않는다).
 * @param {string} text fmtSignedRatio·fmtKrw·fmtKrwChange가 쓴 글자
 * @returns {1 | -1 | 0}
 */
export function signOf(text) {
  if (text.startsWith("+")) return 1;
  return text.startsWith("−") ? -1 : 0;
}

/**
 * 종목 상태 id → 화면 말. 보고서의 method.statuses를 먼저 보고, 없으면 서버와 같은 말.
 * @param {string} id
 * @param {ReadonlyArray<{ id: string, label: string }> | undefined} statuses
 * @returns {string}
 */
export function statusLabel(id, statuses) {
  return statuses?.find((status) => status.id === id)?.label ?? STATUS_WORDS[/** @type {keyof typeof STATUS_WORDS} */ (id)] ?? id;
}

/**
 * 시총 비중(분수) → 서버 문장과 같은 글자(module/value_chain.share_text): 1% 이상은 정수 '72%', 그 아래는 소수
 * 첫째 자리 '0.4%', 0.05% 아래는 '0.1% 미만'. 반올림은 값의 이진 표현 그대로 half-up(toFixed)이다.
 * @param {number | null | undefined} weight
 * @returns {string}
 */
export function weightText(weight) {
  if (weight === null || weight === undefined || !Number.isFinite(weight)) return DASH;
  const pct = Math.abs(weight * 100);
  const whole = pct.toFixed(0);
  if (Number(whole) >= 1) return `${whole}%`;
  const tenth = pct.toFixed(1);
  return Number(tenth) > 0 ? `${tenth}%` : "0.1% 미만";
}

/**
 * 퍼센트 값(92.4 = 92.4%) → 소수 첫째 자리까지, 끝의 0은 빼고: 92.4 → "92.4", 78 → "78".
 * @param {number} value
 */
const shareDigits = (value) => value.toLocaleString("ko-KR", { maximumFractionDigits: 1 });

/**
 * 체인 매출 비중 → '92.4%'. 섞인 행 때문에 하한·상한을 따로 구했으면 '60~75%'(분류표 bounds).
 * @param {number | null | undefined} pct
 * @param {{ lower: number, upper: number } | null | undefined} bounds
 * @returns {string}
 */
export function revenueShareText(pct, bounds) {
  if (bounds) return `${shareDigits(bounds.lower)}~${shareDigits(bounds.upper)}%`;
  if (pct === null || pct === undefined || !Number.isFinite(pct)) return DASH;
  return `${shareDigits(pct)}%`;
}

/**
 * 오른 종목 수 = 상승 비율 × 그 기간에 센 종목 수(반올림). 보고서의 비율은 6자리로 반올림돼 있다.
 * @param {number | null | undefined} upRatio
 * @param {number} n
 * @returns {number | null}
 */
export function upCount(upRatio, n) {
  if (upRatio === null || upRatio === undefined || !Number.isFinite(upRatio) || !(n > 0)) return null;
  return Math.round(upRatio * n);
}

/**
 * 종목 이름의 링크 — meta_id를 알면 종목 화면, 모르면 종목코드로 종목 검색.
 * @param {string} ticker
 * @param {number | null | undefined} metaId
 * @returns {string}
 */
export function stockHref(ticker, metaId) {
  return metaId === null || metaId === undefined ? `/stocksearch?q=${encodeURIComponent(ticker)}` : `/stock/${metaId}`;
}

/**
 * 기준일 시세 없는 편입 종목의 자리 → '반도체 · 설계'. 보고서에 없는 key는 그대로 둔다. 단계가 없으면(공시로
 * 단계를 정할 수 없는 종목) '반도체 · 단계 미정'.
 * @param {{ chain: string, stage: string | null }} member
 * @param {ReadonlyArray<{ key: string, name: string, stages: ReadonlyArray<{ key: string, name: string }> }>} chains
 * @returns {string}
 */
export function placeOf(member, chains) {
  const chain = chains.find((item) => item.key === member.chain);
  if (member.stage === null || member.stage === undefined) return `${chain?.name ?? member.chain} · ${UNSTAGED_NAME}`;
  const stage = chain?.stages.find((item) => item.key === member.stage);
  return `${chain?.name ?? member.chain} · ${stage?.name ?? member.stage}`;
}

/**
 * 단계 후보(공시로 어느 단계가 가장 큰지 가릴 수 없는 종목) → 그 체인의 단계 이름: 둘이면 '설계 또는 소자',
 * 셋 이상이면 '설계, 소재·부품, 소자 중 하나'. 체인에 없는 key는 그대로 둔다.
 * @param {ReadonlyArray<string> | null | undefined} candidates
 * @param {{ stages: ReadonlyArray<{ key: string, name: string }> }} chain
 * @returns {string}
 */
export function stageCandidatesText(candidates, chain) {
  if (!candidates || candidates.length === 0) return DASH;
  const names = candidates.map((key) => chain.stages.find((stage) => stage.key === key)?.name ?? key);
  return names.length === 2 ? `${names[0]} 또는 ${names[1]}` : `${names.join(", ")} 중 하나`;
}

/**
 * 매출 구성 행의 몫(퍼센트) → '33.07%'. 소수 둘째 자리까지, 끝의 0은 뺀다. 체인 매출 비중은 체인 행 몫의 합이라
 * 행을 비중과 같은 자릿수로 줄이면 더한 값이 비중과 어긋나 보일 수 있어 둘째 자리까지 둔다.
 * @param {number | null | undefined} pct
 * @returns {string}
 */
export function basisShareText(pct) {
  if (pct === null || pct === undefined || !Number.isFinite(pct)) return DASH;
  return `${pct.toLocaleString("ko-KR", { maximumFractionDigits: 2 })}%`;
}

/**
 * 매출 구성 행의 자리 → '조선 · 기자재'. 체인 비중에 세지 않은 행은 '체인 비중에서 제외' — 체인 밖 매출과,
 * 체인 밖 매출이 섞여 상한에만 센 행이 함께 여기 든다(어느 쪽인지는 행 이름이 말한다).
 * @param {{ chain: string | null, stage: string | null }} row
 * @param {ReadonlyArray<{ key: string, name: string, stages: ReadonlyArray<{ key: string, name: string }> }>} chains
 * @returns {string}
 */
export function basisPlace(row, chains) {
  if (!row.chain) return "체인 비중에서 제외";
  return placeOf({ chain: row.chain, stage: row.stage }, chains);
}
