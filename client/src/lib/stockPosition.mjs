// 종목 위치 카드·종목 수급 열(/stock, 설계 2026-12-11 §2·§3)의 순수 함수 — 답의 상태, 위치·기준값의 말, 표본·창의
// 말, 수급 표의 칸. 숫자는 모두 GET /insight/stock-position/{ticker}의 답(server/module/stock_position.py)에서 오고,
// 여기서는 고르고 글로 옮기기만 한다. 반올림은 화면 Intl(정확한 값의 half-up)이고 서버 문장과 같은 자릿수다.

import { percentileWords } from "./baseRates.mjs";
import { fmtKrw, krwUnitFor } from "./money.mjs";

const DASH = "—";
const MINUS = "−";

/** @param {unknown} value @returns {value is number} */
const finite = (value) => typeof value === "number" && Number.isFinite(value);

/** 천 단위 쉼표와 고정 소수: grouped(7561.04, 1) → "7,561.0". */
const grouped = (/** @type {number} */ value, /** @type {number} */ digits) =>
  value.toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits });

export const RATIO_NAMES = /** @type {const} */ ({ per: "PER", pbr: "PBR" });
/** PER은 소수 한 자리, PBR은 두 자리(서버 RATIO_DIGITS와 같다). */
export const RATIO_DIGITS = /** @type {const} */ ({ per: 1, pbr: 2 });
export const FLOW_KEYS = /** @type {const} */ (["d1", "d5", "d20"]);
/** 규칙 꼬리표(§2.2): 늘 붙인다. */
export const PER_RULE = "후행 이익 기준(KRX 발표 PER)";

// ---------------------------------------------------------------- 답의 상태

/**
 * 화면이 고를 상태. `{as_of: null}`(첫 빌드 전)과 형식이 맞지 않는 답은 not_built, 파일에 없는 종목은 unknown,
 * 우선주·스팩은 excluded(수급만 보인다), 그 밖은 ready.
 * @param {any} data
 * @returns {"not_built" | "unknown" | "excluded" | "ready"}
 */
export function answerState(data) {
  if (!data || typeof data !== "object") return "not_built";
  if (data.status === "unknown") return "unknown";
  if (typeof data.as_of !== "string" || data.as_of.length === 0) return "not_built";
  if (!data.flows || !Array.isArray(data.flows.rows)) return "not_built";
  return data.status === "excluded" ? "excluded" : "ready";
}

// ---------------------------------------------------------------- 날짜

/**
 * "2026-12-09" → "12월 9일"(relativeTo와 같은 해) 또는 "2025년 12월 9일".
 * @param {string | null | undefined} iso @param {string | null | undefined} [relativeTo]
 */
export function dayText(iso, relativeTo) {
  if (!iso) return DASH;
  const [year, month, day] = iso.slice(0, 10).split("-").map(Number);
  if (!year || !month || !day) return DASH;
  const sameYear = relativeTo ? relativeTo.slice(0, 4) === iso.slice(0, 4) : false;
  return `${sameYear ? "" : `${year}년 `}${month}월 ${day}일`;
}

// ---------------------------------------------------------------- 수준과 위치의 말

/**
 * 원 단위 가격(서버가 100원 이상은 정수, 그 아래는 한 자리로 반올림해 보낸다): 54300 → "54,300원".
 * @param {number | null | undefined} value
 */
export function priceText(value) {
  if (!finite(value)) return DASH;
  return `${grouped(value, Number.isInteger(value) ? 0 : 1)}원`;
}

/**
 * PER·PBR 수준: ratioText("per", 27.1) → "27.1배", ratioText("pbr", 1.5) → "1.50배".
 * @param {"per" | "pbr"} metric @param {number | null | undefined} value
 */
export function ratioText(metric, value) {
  return finite(value) ? `${grouped(value, RATIO_DIGITS[metric])}배` : DASH;
}

/** @typedef {"ten_years" | "listing" | "spac_merger"} Basis */
const SINCE = { listing: "상장", spac_merger: "스팩 합병" };

/**
 * 위치의 창을 부르는 말: "10년 중" · "2019년 상장 이후" · "2020년 스팩 합병 이후".
 * @param {{ basis: Basis, origin: string | null }} price
 */
export function spanWords(price) {
  if (price.basis === "ten_years" || !price.origin) return "10년 중";
  return `${price.origin.slice(0, 4)}년 ${SINCE[price.basis]} 이후`;
}

/** 중앙값 앞의 창 이름: "10년" · "상장 이후" · "스팩 합병 이후". @param {Basis} basis */
export function medianSpan(basis) {
  return basis === "ten_years" ? "10년" : `${SINCE[basis]} 이후`;
}

/**
 * 주가 기준선: "10년 중앙값 60,260원 · 하위 5% 선 41,250원".
 * @param {{ basis: Basis, median: number | null, p05: number | null }} price
 */
export function priceBaseline(price) {
  return `${medianSpan(price.basis)} 중앙값 ${priceText(price.median)} · 하위 5% 선 ${priceText(price.p05)}`;
}

/**
 * PER·PBR 기준값 말(§2.2): "10년 중앙값 11.2배보다 낮음 · 하위 18%". 비교는 화면에 보이는 반올림 값끼리 하고(서버
 * 문장과 같다), 같거나 위치가 정확히 가운데("중간")면 "… 부근"이다.
 * @param {"per" | "pbr"} metric
 * @param {{ value: number | null, median: number | null, pctile: number | null }} ratio
 * @param {Basis} basis
 */
export function ratioBaseline(metric, ratio, basis) {
  return medianWords(ratio, RATIO_DIGITS[metric], "배", basis);
}

/**
 * @param {{ value: number | null, median: number | null, pctile: number | null }} position
 * @param {number} digits @param {string} unit @param {Basis} basis
 */
function medianWords(position, digits, unit, basis) {
  if (!finite(position.value) || !finite(position.median) || !finite(position.pctile)) return DASH;
  const today = grouped(position.value, digits);
  const median = grouped(position.median, digits);
  const gap = Number(today.replace(/,/g, "")) - Number(median.replace(/,/g, ""));
  const words = percentileWords(position.pctile);
  const relation = words === "중간" || gap === 0 ? " 부근" : gap < 0 ? "보다 낮음" : "보다 높음";
  return `${medianSpan(basis)} 중앙값 ${median}${unit}${relation} · ${words}`;
}

/**
 * 1년 변화를 이익과 PER로 나누지 않는 까닭. 오늘 PER이 없는 종목은 PER 줄이 이미 말하므로 null이다.
 * @param {{ state: string, end: "now" | "then" | "both" | null } | null | undefined} split
 * @returns {string | null}
 */
export function splitStateText(split) {
  if (!split || split.end === "now" || split.end === "both") return null;
  switch (split.state) {
    case "loss":
      return "1년 전 PER에 쓰던 결산이 적자라 이익과 PER로 나누지 않습니다.";
    case "unpublished":
      return "1년 전에는 KRX가 PER을 내지 않아 이익과 PER로 나누지 않습니다.";
    case "tiny":
      return "이익이 아주 적어 이익과 PER로 나누지 않습니다.";
    case "rebased":
      return "1년 사이 기준가가 바뀐 날 KRX가 주당 이익을 같은 비율로 고치지 않아, 이익과 PER로 나누지 않습니다.";
    case "awaiting":
      return "KRX가 오늘 주당 이익을 내면 이익과 PER로 나눠 보여 드립니다.";
    default:
      return null;
  }
}

// ---------------------------------------------------------------- 외국인 지분율 (§5)

/** KRX가 내는 자릿수 그대로: holdingText(50.57) → "50.57%". @param {number | null | undefined} value */
export function holdingText(value) {
  return finite(value) ? `${grouped(value, 2)}%` : DASH;
}

/** 두 지분율의 차이: "+1.20%p" · "−0.35%p" · "0.00%p". @param {number | null | undefined} value */
export function pointText(value) {
  if (!finite(value)) return DASH;
  const text = grouped(Math.abs(value), 2);
  return `${Number(text) === 0 ? "" : value > 0 ? "+" : MINUS}${text}%p`;
}

/**
 * "10년 중앙값 52.10%보다 낮음 · 하위 18%".
 * @param {{ value: number | null, median: number | null, pctile: number | null }} holding @param {Basis} basis
 */
export function holdingBaseline(holding, basis) {
  return medianWords(holding, 2, "%", basis);
}

/**
 * 지분율 위치를 내지 않는 까닭.
 * @param {{ state: string }} holding @param {{ basis: Basis }} price
 * @returns {{ title: string, detail: string }}
 */
export function holdingStateText(holding, price) {
  switch (holding.state) {
    case "collecting":
      return { title: "과거 기록을 모으는 중", detail: "창 안의 모든 거래일을 받은 뒤에 위치와 중앙값을 냅니다." };
    case "short":
      return { title: "표본 부족", detail: price.basis === "spac_merger" ? "스팩 합병 3년 미만" : "상장 3년 미만" };
    case "rebased":
      return { title: "주식 수가 바뀐 날", detail: "KRX 지분율이 새 주식 수에 맞춰지면 보여 드립니다." };
    case "missing":
      return { title: "KRX 발표값 없음", detail: "KRX가 이 종목의 외국인 보유를 내지 않았습니다." };
    default:
      return { title: "수집 준비 중", detail: "첫 수집이 끝나면 지금 지분율과 10년 중 위치를 보여 드립니다." };
  }
}

/**
 * 위치를 내지 않는 PER·PBR의 말 — title은 칸에, detail은 그 아래 작은 글에 쓴다.
 * @param {"per" | "pbr"} metric
 * @param {{ state: string, days: number | null, short_reason: "listing" | "days" | null }} ratio
 * @param {{ basis: Basis }} [price]
 * @returns {{ title: string, detail: string }}
 */
export function ratioStateText(metric, ratio, price) {
  const name = RATIO_NAMES[metric];
  switch (ratio.state) {
    case "loss":
      return { title: "적자라 PER 없음", detail: "직전 결산이 적자라 KRX가 PER을 내지 않습니다." };
    case "no_book":
      return { title: "자본이 0 이하라 PBR 없음", detail: "순자산이 0 이하라 KRX가 PBR을 내지 않습니다." };
    case "unpublished":
      return {
        title: "KRX 발표값 없음",
        detail: "결산 전 신규 상장이거나 자본잠식 등으로 KRX가 오늘 PER·PBR을 내지 않았습니다.",
      };
    case "missing":
      return { title: "KRX 발표값 없음", detail: "리츠·인프라펀드·외국 기업처럼 KRX가 PER·PBR을 내지 않는 종목입니다." };
    case "short":
      if (ratio.short_reason === "days") {
        const days = finite(ratio.days) ? `${grouped(ratio.days, 0)}일` : DASH;
        return { title: "표본 부족", detail: `${name}이 있던 날 ${days} · 3년치 거래일 미만` };
      }
      return {
        title: "표본 부족",
        detail: price?.basis === "spac_merger" ? "스팩 합병 3년 미만" : "상장 3년 미만",
      };
    default:
      return { title: DASH, detail: "" };
  }
}

/**
 * 주가 표본 부족의 말: "2024년 6월 3일 상장 · 3년 미만".
 * @param {{ basis: Basis, origin: string | null }} price
 */
export function shortDetail(price) {
  const since = price.basis === "spac_merger" ? "스팩 합병" : "상장";
  return `${dayText(price.origin)} ${since} · 3년 미만`;
}

/**
 * 52주 범위 안 오늘 위치: 0.853 → "85%".
 * @param {number | null | undefined} value
 */
export function rangeText(value) {
  return finite(value) ? `${Math.round(value * 100)}%` : DASH;
}

/**
 * 창의 말(커버리지 줄): "2016년 12월 19일 ~ 12월 17일 · 2,450거래일".
 * @param {{ window_start: string, sessions: number }} price @param {string} asOf
 */
export function windowLine(price, asOf) {
  return `${dayText(price.window_start)} ~ ${dayText(asOf, price.window_start)} · ${grouped(price.sessions, 0)}거래일`;
}

/**
 * PER·PBR 분포의 말(커버리지 줄): "PER 1,429일(값이 없던 485일 제외)". 뺀 날은 KRX가 '-'(0)로 낸 날 — 적자·자본
 * 0 이하가 대부분이지만 결산 전 신규 상장 같은 날도 섞이므로 이유는 붙이지 않는다. 위치가 없으면 null.
 * @param {"per" | "pbr"} metric @param {{ days: number | null, dropped: number | null }} ratio
 */
export function ratioDaysLine(metric, ratio) {
  if (!finite(ratio.days)) return null;
  const dropped = finite(ratio.dropped) && ratio.dropped > 0 ? `(값이 없던 ${grouped(ratio.dropped, 0)}일 제외)` : "";
  return `${RATIO_NAMES[metric]} ${grouped(ratio.days, 0)}일${dropped}`;
}

// ---------------------------------------------------------------- 수급 열

/** @typedef {"조" | "억" | "억1" | "만"} FlowUnit */

/**
 * 금액 열 하나의 단위(설계 층 2 §2: 한 열에 단위 하나, 0으로 사라지는 작은 값은 자릿수나 단위를 바꾼다). 조를 쓸 만하면
 * 조(krwUnitFor), 아니면 열의 가장 큰 값이 100억 이상이면 억, 1억 이상이면 억 한 자리("억1"), 그보다 작으면 만이다.
 * 단계는 화면 fmtKrwChange와 같은 반올림으로 고른다(99.96억은 100억).
 * @param {Iterable<number | null | undefined>} values
 * @returns {FlowUnit}
 */
export function flowUnit(values) {
  const list = [...values].filter(finite);
  if (krwUnitFor(list) === "조") return "조";
  const largest = Math.max(0, ...list.map(Math.abs));
  const tenths = Math.round(largest / 1e7) / 10;
  if (tenths >= 100) return "억";
  if (tenths >= 1) return "억1";
  return largest > 0 ? "만" : "억";
}

/**
 * 투자자 행의 1·5·20일 열마다 단위: { d1: "만", d5: "억1", d20: "억" }.
 * @param {ReadonlyArray<{ d1: number | null, d5: number | null, d20: number | null }>} rows
 * @returns {Record<"d1" | "d5" | "d20", FlowUnit>}
 */
export function flowUnits(rows) {
  return /** @type {Record<"d1" | "d5" | "d20", FlowUnit>} */ (
    Object.fromEntries(FLOW_KEYS.map((key) => [key, flowUnit(rows.map((row) => row[key]))]))
  );
}

/**
 * 금액 칸: 조·억은 fmtKrw("+1,200억", "−2.7조"), 억1은 "+12.3억", 만은 "−2,300만". 반올림해 0이면 부호 없이 "0억"·
 * "0.0억"·"0만". 값이 없으면 '—'.
 * @param {number | null | undefined} value @param {FlowUnit} unit
 */
export function flowAmount(value, unit) {
  if (!finite(value)) return DASH;
  if (unit === "조" || unit === "억") return fmtKrw(value, unit);
  const text = unit === "억1"
    ? `${grouped(Math.round(Math.abs(value) / 1e7) / 10, 1)}억`
    : `${grouped(Math.round(Math.abs(value) / 1e4), 0)}만`;
  if (Number(text.replace(/[^0-9.]/g, "")) === 0) return text;
  return `${value > 0 ? "+" : MINUS}${text}`;
}

/**
 * 20일 순매수의 시총 대비(분수) → 부호 있는 %: 0.0016 → "+0.16%". 두 자리에서 0이 되는 작은 값은 세 자리
 * ("+0.004%"), 그래도 0이면 부호 없이 "0.00%".
 * @param {number | null | undefined} value
 */
export function shareText(value) {
  if (!finite(value)) return DASH;
  const percent = Math.abs(value * 100);
  let text = grouped(percent, 2);
  if (Number(text) === 0) text = grouped(percent, 3);
  if (Number(text) === 0) return "0.00%";
  return `${value > 0 ? "+" : MINUS}${text}%`;
}

/**
 * 수급 커버리지 줄: 상장 뒤 기록일이 20보다 적은 것과 건너뛴 날. 할 말이 없으면 null.
 * @param {{ observed: number, as_of: string }} flows @param {string[]} missing
 */
export function flowsNote(flows, missing) {
  const parts = [];
  if (flows.observed < 20) parts.push(`상장 뒤 수급 기록일이 ${flows.observed}일이라 5·20일 합은 그 날들만 더했습니다`);
  if (missing.length > 0) {
    const days = missing.map((day) => dayText(day, flows.as_of)).join(", ");
    parts.push(`수급이 통째로 빠진 ${days}은 건너뛰고 앞 기록일로 20일을 채웠습니다`);
  }
  return parts.length ? `${parts.join(". ")}.` : null;
}
