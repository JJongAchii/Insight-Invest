// 위험 압력 점수의 공개 문구(설계 2026-12-10 regime base rates §3.3·§3.4) — 순수 함수.
// 구간 경계는 API의 bands에서 읽는다: 여기에는 경계값 상수를 두지 않는다. 옛 응답(key·bands·cadence 없음)도 읽는다.

const MINUS = "−";
const DASH = "—";

const finite = (value) => typeof value === "number" && Number.isFinite(value);

/** 입력 key → 화면 이름·상태 줄의 짧은 이름·위험 쪽·도움말 key. */
export const GAUGE_INPUTS = {
  yield_curve: { name: "장단기 금리차(10년−2년)", short: "금리차", riskWhen: "low", helpKey: "gauge.yield_curve" },
  hy_credit: { name: "하이일드 상대성과", short: "HY", riskWhen: "low", helpKey: "gauge.hy" },
  vix: { name: "VIX", short: "VIX", riskWhen: "high", helpKey: "gauge.vix" },
  unemployment: { name: "실업률 상승폭", short: "실업률", riskWhen: "high", helpKey: "gauge.unemployment" },
};

/** 구간 이름 — 서버 gauge_label과 같은 세 이름(낮은 점수부터). */
export const BAND_NAMES = ["낮음", "중립", "높음"];

/** 동률 줄을 붙이는 기준: 지금 값과 같은 관측이 이력의 5% 이상. */
export const TIE_SHARE = 0.05;

/** 입력 key — 새 API는 key를 주고, 옛 응답은 영어 이름으로 짐작한다. 모르면 null. */
export function inputKey(component) {
  if (component?.key && GAUGE_INPUTS[component.key]) return component.key;
  const name = String(component?.name ?? "").toLowerCase();
  if (name.includes("high yield") || name.includes("credit") || name.includes("hy")) return "hy_credit";
  if (name.includes("yield")) return "yield_curve";
  if (name.includes("vix")) return "vix";
  if (name.includes("unemploy")) return "unemployment";
  return null;
}

function cadenceOf(component) {
  if (component?.cadence === "daily" || component?.cadence === "monthly") return component.cadence;
  return inputKey(component) === "unemployment" ? "monthly" : "daily";
}

const countUnit = (component) => (cadenceOf(component) === "monthly" ? "개월" : "일");

function validBands(bands) {
  return Array.isArray(bands) && bands.length === 2 && finite(bands[0]) && finite(bands[1]) && bands[0] < bands[1];
}

/** 점수의 구간 0·1·2 — 아래 경계 미만 0, 위 경계 이하 1, 그 위 2(서버 gauge_label과 같은 규칙). bands가 없으면 null. */
export function bandIndex(score, bands) {
  if (!validBands(bands) || !finite(score)) return null;
  if (score < bands[0]) return 0;
  if (score <= bands[1]) return 1;
  return 2;
}

/** 0–아래 경계–위 경계–100 눈금 막대의 구간 [{name, from, to}]. bands가 없으면 []. */
export function bandSegments(bands) {
  if (!validBands(bands)) return [];
  const [lo, hi] = bands;
  return [
    { name: BAND_NAMES[0], from: 0, to: lo },
    { name: BAND_NAMES[1], from: lo, to: hi },
    { name: BAND_NAMES[2], from: hi, to: 100 },
  ];
}

/** 부호는 음수에만: −0.25 → "−0.25", 0.18 → "0.18". */
function fixed(value, digits) {
  const text = Math.abs(value).toFixed(digits);
  return Number(text) === 0 || value > 0 ? text : `${MINUS}${text}`;
}

/**
 * 지금 값(올바른 단위): 금리차 "0.18%p", HY "−0.3% (OAS 3.63%p)", VIX "23.26", 실업률 상승폭 "0.00%p".
 * 점수에 쓰는 값(signal_value)을 앞에 두고, HY의 OAS처럼 표시용 값이 따로 있으면 괄호로 붙인다.
 */
export function inputValueText(component) {
  const key = inputKey(component);
  const unit = component?.signal_unit ?? (key === "hy_credit" ? "pct" : key === "vix" ? "pt" : "%p");
  const signal = finite(component?.signal_value) ? component.signal_value : component?.value;
  if (!finite(signal)) return DASH;
  if (unit === "pct") {
    const main = `${fixed(signal * 100, 1)}%`;
    const shown = component?.value;
    return finite(shown) && shown !== signal ? `${main} (OAS ${fixed(shown, 2)}%p)` : main;
  }
  return unit === "%p" ? `${fixed(signal, 2)}%p` : fixed(signal, 2);
}

/** 기준 표기: 일간은 날짜 "12월 8일", 월간은 "11월분". reference(계산 시각 ISO)와 해가 다르면 해를 붙인다. */
export function basisText(component, reference) {
  const iso = component?.as_of;
  if (!iso) return DASH;
  const [year, month, day] = iso.slice(0, 10).split("-").map(Number);
  if (!month) return DASH;
  const prefix = !reference || reference.slice(0, 4) === iso.slice(0, 4) ? "" : `${year}년 `;
  return cadenceOf(component) === "monthly" ? `${prefix}${month}월분` : `${prefix}${month}월 ${day}일`;
}

/** 하위 점수와 기여분: "77.5 × 25% = 19.4". */
export function contributionText(component) {
  const { score, weight } = component ?? {};
  if (!finite(score) || !finite(weight)) return DASH;
  const contribution = finite(component.contribution) ? component.contribution : score * weight;
  return `${score.toFixed(1)} × ${Math.round(weight * 100)}% = ${contribution.toFixed(1)}`;
}

/** 비교 기간: "1980년 이후 11,734일 중 22.5%가 지금보다 낮음". 옛 응답처럼 이력 정보가 없으면 null. */
export function historyText(component) {
  const { history_start: start, n_obs: n, percentile } = component ?? {};
  if (!start || !finite(n) || !finite(percentile)) return null;
  return `${start.slice(0, 4)}년 이후 ${n.toLocaleString("ko-KR")}${countUnit(component)} 중 ${percentile.toFixed(1)}%가 지금보다 낮음`;
}

/** 방향: "낮을수록 위험 점수 상승" 또는 "높을수록 위험 점수 상승". */
export function directionText(component) {
  const riskWhen = GAUGE_INPUTS[inputKey(component)]?.riskWhen;
  if (riskWhen === "low") return "낮을수록 위험 점수 상승";
  if (riskWhen === "high") return "높을수록 위험 점수 상승";
  return null;
}

/** 동률 공개: 같은 값이 이력의 5% 이상이면 "같은 값 227개월(41%) — 동률은 '지금보다 낮음'에 세지 않습니다." */
export function tieText(component) {
  const { n_equal: equal, n_obs: n } = component ?? {};
  if (!finite(equal) || !finite(n) || n <= 0 || equal / n < TIE_SHARE) return null;
  const share = Math.round((equal / n) * 100);
  return `같은 값 ${equal.toLocaleString("ko-KR")}${countUnit(component)}(${share}%) — 동률은 '지금보다 낮음'에 세지 않습니다.`;
}

/** 지연 표시: "지연 9일"·"지연 3개월". 지연이 아니면 null. */
export function staleText(component) {
  if (!component?.stale) return null;
  return finite(component.stale_by) ? `지연 ${component.stale_by}${countUnit(component)}` : "지연";
}

/** 데이터 상태 줄의 기준: "입력 기준 12월 8일(금리차)·12월 7일(HY·VIX)·11월분(실업률)" — 같은 기준끼리 묶는다. */
export function inputBasisLine(components, reference) {
  const groups = [];
  for (const component of components ?? []) {
    const basis = basisText(component, reference);
    const short = GAUGE_INPUTS[inputKey(component)]?.short ?? component?.name ?? DASH;
    const group = groups.find((item) => item.basis === basis);
    if (group) group.names.push(short);
    else groups.push({ basis, names: [short] });
  }
  if (groups.length === 0) return null;
  return `입력 기준 ${groups.map((group) => `${group.basis}(${group.names.join("·")})`).join("·")}`;
}

/** 계산 시각(KST): "계산 12월 10일 09:12". 읽지 못하면 null. */
export function calculatedText(iso) {
  const time = Date.parse(iso ?? "");
  if (!Number.isFinite(time)) return null;
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", {
      timeZone: "Asia/Seoul",
      month: "numeric",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    })
      .formatToParts(time)
      .map((part) => [part.type, part.value]),
  );
  return `계산 ${Number(parts.month)}월 ${Number(parts.day)}일 ${parts.hour}:${parts.minute}`;
}

/** 입력이 없어 점수를 내지 않았을 때의 문장: "VIX 값이 없어 점수를 내지 않았습니다". 빠진 입력이 없으면 null. */
export function missingText(missing) {
  const names = (Array.isArray(missing) ? missing : []).map((key) => GAUGE_INPUTS[key]?.name ?? key);
  return names.length ? `${names.join("·")} 값이 없어 점수를 내지 않았습니다` : null;
}

const COUNT_WORDS = { 2: "두", 3: "세", 4: "네", 5: "다섯" };

/**
 * 산식 한 줄과 0·100의 뜻 — 입력 수와 가중치는 응답에서 센다.
 * 네 입력 각 25%: ["점수 = 네 하위 점수의 평균(각 25%). …(백분위)입니다.", "0 = 네 입력 모두 … 100 = 모두 가장 위험한 쪽"]
 */
export function formulaLines(components) {
  const list = Array.isArray(components) ? components : [];
  if (list.length === 0) return [];
  const count = COUNT_WORDS[list.length] ?? `${list.length}개`;
  const weights = [...new Set(list.map((component) => component.weight))];
  const equal = weights.length === 1 && finite(weights[0]);
  const mean = equal ? `평균(각 ${Math.round(weights[0] * 100)}%)` : "가중 평균";
  return [
    `점수 = ${count} 하위 점수의 ${mean}. 하위 점수는 지금 값이 그 입력의 과거 관측 가운데 어디인지(백분위)입니다.`,
    `0 = ${count} 입력 모두 과거 가운데 가장 덜 위험한 쪽, 100 = 모두 가장 위험한 쪽`,
  ];
}
