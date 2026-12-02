// 국면 상태 표현 — 순수 함수. 색만으로 상태를 구분하지 않도록 척도의 symbol을 함께 돌려준다.

const DAY_MS = 86400000;

/** 척도 값 → 0(risk_on) | 1(middle) | 2(risk_off) | null. 순서형 척도의 단일 색상 강도 인덱스다. */
export function levelIndex(scale, scaleValue) {
  if (!scale || scaleValue == null) return null;
  if (scale.risk_on != null && scaleValue === scale.risk_on) return 0;
  if (scale.middle != null && scaleValue === scale.middle) return 1;
  if (scale.risk_off != null && scaleValue === scale.risk_off) return 2;
  return null;
}

const PHASE_BY_CODE = {
  goldilocks: "Goldilocks",
  reflation: "Reflation",
  stagflation: "Stagflation",
  deflation: "Deflation",
};

/**
 * 상태 표시 스타일. Q3(growth_inflation)는 className "regime-phase"와 phase를 돌려주며,
 * 색은 호출 쪽이 PHASE_COLORS[phase]로 입힌다. 그 외 척도는 regime-level-0/1/2 클래스다.
 */
export function stateStyle(question, scale, scaleValue) {
  const level = (scale?.levels ?? []).find((l) => l.code === scaleValue);
  const symbol = level?.symbol ?? "";
  const label = level?.label_ko ?? (scaleValue ?? "");
  if (question === "growth_inflation") {
    return { className: "regime-phase", symbol, label, phase: PHASE_BY_CODE[String(scaleValue).toLowerCase()] ?? null };
  }
  const idx = levelIndex(scale, scaleValue);
  return { className: idx == null ? "" : `regime-level-${idx}`, symbol, label };
}

function parseStart(iso) {
  return Date.parse(iso);
}

/** 종료일은 그날을 포함한다. "YYYY-MM"이면 그 달 말일까지 포함한다. */
function parseEndExclusive(iso) {
  if (/^\d{4}-\d{2}$/.test(iso)) {
    const [y, m] = iso.split("-").map(Number);
    return Date.UTC(y, m, 1);
  }
  return Date.parse(iso) + DAY_MS;
}

/**
 * 구간의 배타적 끝. 끝을 읽지 못하면(null·잘못된 값) 진행 중으로 보고 창의 끝(hi)까지, 창의 끝도 없으면 시작한 날
 * 하루다 — 끝을 모르는 구간도 사라지지 않는다.
 */
function endOr(iso, start, hi) {
  const end = parseEndExclusive(iso);
  if (Number.isFinite(end)) return end;
  return Number.isFinite(hi) ? hi : start + DAY_MS;
}

function list(value) {
  return Array.isArray(value) ? value : [];
}

/**
 * 레인 → 차트 영역. x는 epoch ms이고 [x1, x2) 반개구간이다(레인 end는 그날을 포함하므로 x2 = end + 1일).
 * [from, to]로 자르고(to도 포함), lag_rule 구간(vintageSegments)에서 경계를 나눠 그 부분만 빗금 처리한다.
 * flags에 lag_rule 토큰이 있으면 레인 전체를 빗금 처리한다. 끝을 읽지 못하는 레인·구간은 창의 끝(to)까지다.
 * state는 모델 상태 코드다(척도 값이 같은 상태도 가른다). 상태가 없는 레인은 척도 값을 쓴다.
 * unconfirmed는 flags의 unconfirmed 토큰이다 — 사후 이력의 끝(ps_dating·dd_proietti)은 다음 자료로 바뀔 수 있다.
 */
export function lanesToAreas(lanes, { from, to, vintageSegments } = {}) {
  const lo = from ? parseStart(from) : -Infinity;
  const hi = to ? parseEndExclusive(to) : Infinity;
  const lag = list(vintageSegments)
    .filter((s) => s?.quality === "lag_rule")
    .map((s) => {
      const start = parseStart(s.start);
      return [start, endOr(s.end, start, hi)];
    })
    .filter(([s, e]) => Number.isFinite(s) && e > s);
  const out = [];
  for (const lane of list(lanes)) {
    const start = parseStart(lane?.start);
    if (!Number.isFinite(start)) continue; // 시작을 모르면 놓을 자리가 없다
    const a = Math.max(start, lo);
    const b = Math.min(endOr(lane.end, start, hi), hi);
    if (!(b > a)) continue;
    const state = lane.state ?? lane.scale_value;
    const flags = list(lane.flags);
    const unconfirmed = flags.includes("unconfirmed");
    if (flags.includes("lag_rule")) {
      out.push({ x1: a, x2: b, state, scaleValue: lane.scale_value, hatched: true, unconfirmed });
      continue;
    }
    const cuts = new Set([a, b]);
    for (const [s, e] of lag) {
      if (s > a && s < b) cuts.add(s);
      if (e > a && e < b) cuts.add(e);
    }
    const xs = [...cuts].sort((p, q) => p - q);
    for (let i = 0; i + 1 < xs.length; i++) {
      const mid = xs[i];
      out.push({
        x1: xs[i], x2: xs[i + 1], state, scaleValue: lane.scale_value,
        hatched: lag.some(([s, e]) => mid >= s && mid < e), unconfirmed,
      });
    }
  }
  return out;
}

/**
 * lanesToAreas의 영역 → 그릴 칸. x1 순으로 놓고, 잇닿거나 겹친(레인 끝과 다음 시작은 하루 겹친다) 영역 가운데 상태·
 * 빗금·미확정이 같은 것을 하나로 합친다 — peak·trough 같은 flags로만 나뉜 레인이다. 척도 값이 같아도 상태가 다르면
 * (조정→반등, 낮음→중립) 합치지 않는다. 미확정(unconfirmed) 꼬리도 따로 두어 툴팁이 칸마다 읽는다. 칸마다
 * touches(앞 칸에 잇닿음)와 starts(상태가 바뀌거나 빈 곳 뒤에서 시작해 기호를 적을 칸)를 단다. lag_rule·미확정
 * 경계에서 나뉜 같은 상태의 칸은 starts가 아니다.
 */
export function mergeAreas(areas) {
  const merged = [];
  for (const area of [...list(areas)].sort((a, b) => a.x1 - b.x1)) {
    const last = merged[merged.length - 1];
    if (last && last.state === area.state && last.hatched === area.hatched
      && Boolean(last.unconfirmed) === Boolean(area.unconfirmed) && area.x1 <= last.x2) {
      last.x2 = Math.max(last.x2, area.x2);
    } else {
      merged.push({ ...area });
    }
  }
  return merged.map((area, i) => {
    const previous = merged[i - 1];
    const touches = Boolean(previous && previous.x2 >= area.x1);
    return { ...area, touches, starts: !(touches && previous.state === area.state) };
  });
}

/**
 * 사후 연표 구간(공식 침체·약세장) → 차트 영역 [x1, x2). start·end가 "YYYY-MM"이면 그 달 전체이고, 진행 중(end
 * null)이면 창의 끝(to)까지다. [from, to]로 자르고 창 밖 구간은 뺀다. 발표일 선은 구간이 창 밖이어도 창 안에 올 수
 * 있으므로 호출 쪽이 구간 전체에서 따로 고른다.
 */
export function spansToAreas(spans, { from, to } = {}) {
  const lo = from ? parseStart(from) : -Infinity;
  const hi = to ? parseEndExclusive(to) : Infinity;
  const out = [];
  for (const span of list(spans)) {
    const start = parseStart(span?.start);
    if (!Number.isFinite(start)) continue;
    const a = Math.max(start, lo);
    const b = Math.min(endOr(span.end, start, hi), hi);
    if (b > a) out.push({ x1: a, x2: b });
  }
  return out;
}

function isoDay(ms) {
  return new Date(ms).toISOString().slice(0, 10);
}

/**
 * 시계열 응답(RegimeSeries)이 그릴 시간 창 { from, to }("YYYY-MM-DD", 둘 다 포함). 응답에는 요청한 창이 없어 자료에서
 * 정한다. 그릴 날짜가 없으면 null이다.
 * - 왼쪽 끝: 가격·지표 점의 첫 날과 레인의 첫 시작 가운데 늦은 날. 점은 서버가 요청 창으로 자르지만 레인은 창과
 *   겹치면 자르지 않고 오므로(5년 창의 지금 레인이 7년 전에 시작했을 수 있다) 레인만으로는 창을 넓히지 않는다.
 *   거꾸로 지수 이력이 모델보다 길면 모델의 첫 판정부터다(사후 레인은 소급해 더 일찍 시작할 수 있다).
 *   점이 없으면 레인만, 레인이 없으면 점만 쓴다.
 * - 오른쪽 끝: 점의 마지막 날과 레인 끝 가운데 늦은 날(마지막 레인은 산출물을 쓴 날까지 이어진다).
 */
export function seriesWindow(series) {
  let pointLo = Infinity;
  let pointHi = -Infinity;
  for (const points of [series?.price?.points, ...list(series?.indicators).map((item) => item?.points)]) {
    for (const point of list(points)) {
      const t = parseStart(Array.isArray(point) ? point[0] : undefined);
      if (!Number.isFinite(t)) continue;
      pointLo = Math.min(pointLo, t);
      pointHi = Math.max(pointHi, t);
    }
  }
  let laneLo = Infinity;
  let laneHi = -Infinity;
  for (const lane of [...list(series?.lanes?.realtime), ...list(series?.lanes?.revised)]) {
    const start = parseStart(lane?.start);
    if (!Number.isFinite(start)) continue;
    laneLo = Math.min(laneLo, start);
    laneHi = Math.max(laneHi, endOr(lane.end, start, NaN));
  }
  const lo = Math.max(pointLo === Infinity ? -Infinity : pointLo, laneLo === Infinity ? -Infinity : laneLo);
  const hi = Math.max(pointHi + DAY_MS, laneHi); // 배타적 끝
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return null;
  return { from: isoDay(lo), to: isoDay(Math.max(hi, lo + DAY_MS) - DAY_MS) };
}

/**
 * 국면 차트의 시간축 { from, to, lo, hi }. 요청한 창(from·to, "YYYY-MM-DD", 포함)이 있으면 그것을, 없는 쪽은 자료의 창
 * (seriesWindow)을 쓴다. lo·hi는 epoch ms이고 hi는 to 다음 날 0시(배타)다 — XAxis domain [lo, hi].
 * 그릴 자료가 없거나 창이 뒤집히면 null. 지표 패널처럼 국면 차트와 x를 맞출 차트가 같은 값을 쓴다.
 */
export function timeDomain(series, { from, to } = {}) {
  const data = seriesWindow(series);
  if (!data) return null;
  const start = Number.isFinite(parseStart(from)) ? from : data.from;
  const end = Number.isFinite(parseStart(to)) ? to : data.to;
  const lo = parseStart(start);
  const hi = parseEndExclusive(end);
  if (!(hi > lo)) return null;
  return { from: start, to: end, lo, hi };
}

/** KST 판정 시각("YYYY-MM-DDTHH:MM")에서 날짜만. */
export function decisionDay(iso) {
  return String(iso ?? "").slice(0, 10);
}

const UNIT_STATUS = {
  rebuild_pending: "재계산 대기",
  checkpoint: "재계산 중 — 이어서 진행",
  failed: "갱신 실패 — 이전 판정",
  input_missing: "입력 자료 없음",
  skipped_budget: "예약 갱신 미확인",
  no_decision: "최근 판정 없음",
  unknown_state: "상태 정의 변경 — 재계산 대기",
  ok: "",
};

/** 단위 상태 → 관찰형 문구. 매핑에 없는 값은 숨기지 않고 원문을 돌려준다. */
export function unitStatusLabel(status) {
  return Object.hasOwn(UNIT_STATUS, status) ? UNIT_STATUS[status] : String(status ?? "");
}
