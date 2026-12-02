// Synthetic UI fixtures for the regime lab screens (/regimes/*). These values are not observations or model results.
// Shapes follow the backend on this branch (server/module/regimes): the board is synthesis.build_board passed through
// api_view.board_view (counts zero-filled in scale order), the map is synthesis.build_map passed through
// api_view.map_view, and unavailable bodies are api_view.unavailable as the router returns them. Numbers, dates and
// states are placeholders; screen checks only look at strings and structure.
import { fixtureFor as shellFixture } from "./marketExperience.fixtures.mjs";

export const builtAt = "2026-11-28T21:30:00+09:00";
const REGION = { kr: "KR", us: "US" };
const QUESTIONS = ["cycle", "stress", "growth_inflation", "market", "stock_bond", "risk_appetite"];
const HORIZONS = ["leading", "coincident", "confirming", "market"];

// spec.QUESTION_SCALES — levels (code, label_ko, label_en, symbol) and [risk_off, middle, risk_on].
const SCALES = {
  cycle: [[["normal", "정상", "Normal", "○"], ["watch", "경계", "Watch", "◐"], ["signal", "신호", "Signal", "●"]],
    ["signal", "watch", "normal"]],
  stress: [[["low", "낮음", "Low", "○"], ["high", "높음", "High", "◐"], ["crisis", "위기", "Crisis", "●"]],
    ["crisis", "high", "low"]],
  growth_inflation: [[["goldilocks", "골디락스", "Goldilocks", "G"], ["reflation", "리플레이션", "Reflation", "R"],
    ["stagflation", "스태그플레이션", "Stagflation", "S"], ["deflation", "디플레이션", "Deflation", "D"]], [null, null, null]],
  market: [[["bull", "강세", "Bull", "▲"], ["uncertain", "불확실", "Uncertain", "◆"], ["bear", "약세", "Bear", "▼"]],
    ["bear", "uncertain", "bull"]],
  stock_bond: [[["negative", "음의 상관", "Negative", "−"], ["positive", "양의 상관", "Positive", "+"]], [null, null, null]],
  risk_appetite: [[["fear", "공포", "Fear", "▽"], ["neutral", "중립", "Neutral", "○"], ["euphoria", "과열", "Euphoria", "△"]],
    [null, null, null]],
};

/** spec.scale_json(question). */
export function scaleJson(question) {
  const [levels, [risk_off, middle, risk_on]] = SCALES[question];
  return {
    question,
    levels: levels.map(([code, label_ko, label_en, symbol]) => ({ code, label_ko, label_en, symbol })),
    risk_off,
    middle,
    risk_on,
  };
}

// The registered models (registry.all_models()): name, question, regions, horizon, cadence, fidelity, strongest
// source evidence (synthesis._evidence), states (code → label_ko, scale value) and the score definition.
const market = { question: "market", regions: ["KR", "US"], horizon: "market", fidelity: "F1" };
export const MODELS = {
  cgh_state: { ...market, name_ko: "시장 상태 UP/DOWN (과거 36개월 수익)", cadence: "monthly", evidence: "원문(사본)",
    states: { up: ["상승 시장", "bull"], down: ["하락 시장", "bear"] },
    score: { label_ko: "과거 36개월 누적수익", unit: "%", decimals: 2 } },
  dd_proietti: { ...market, name_ko: "낙폭 기반 강세·약세 연표 (Proietti)", cadence: "daily", evidence: "원문(사본)",
    states: { bull: ["강세", "bull"], bear: ["약세", "bear"] }, score: null },
  dm_bear: { ...market, name_ko: "약세 상태 (과거 24개월 누적수익)", cadence: "monthly", evidence: "원문",
    states: { bear: ["약세", "bear"], normal: ["평시", "bull"] },
    score: { label_ko: "과거 24개월 누적수익", unit: "%", decimals: 2 } },
  ghm_cycle: { ...market, name_ko: "모멘텀 전환점 4국면 (12개월·1개월 초과수익 부호)", cadence: "monthly", evidence: "원문",
    states: { bull_phase: ["강세", "bull"], correction: ["조정", "uncertain"], bear_phase: ["약세", "bear"],
      rebound: ["반등", "uncertain"] }, score: null },
  insight_gauge: { question: "stress", regions: ["US"], horizon: "coincident", fidelity: "F5",
    name_ko: "리스크오프 게이지 (Insight 현행)", cadence: "daily", evidence: "원문",
    states: { low: ["낮음", "low"], neutral: ["중립", "low"], high: ["높음", "high"] },
    score: { label_ko: "리스크오프 게이지(구성요소 백분위 점수의 동일가중 평균)", unit: "점", decimals: 1 } },
  insight_phase: { question: "growth_inflation", regions: ["US"], horizon: "coincident", fidelity: "F5",
    name_ko: "성장×물가 4국면 (Insight 현행)", cadence: "monthly", evidence: "원문",
    states: { goldilocks: ["골디락스", "goldilocks"], reflation: ["리플레이션", "reflation"],
      stagflation: ["스태그플레이션", "stagflation"], deflation: ["디플레이션", "deflation"] }, score: null },
  jpm_hmm: { ...market, name_ko: "2상태 Gaussian HMM (월말 재추정)", cadence: "daily", evidence: "원문(사본)",
    states: { up: ["상승 상태", "bull"], down: ["하락 상태", "bear"] },
    score: { label_ko: "상승 상태 확률 P(Up) (0~1)", unit: "", decimals: 3 } },
  lt_filter: { ...market, name_ko: "강세·약세 필터 (Lunde–Timmermann)", cadence: "daily", evidence: "원문(사본)",
    states: { bull: ["강세", "bull"], bear: ["약세", "bear"] },
    score: { label_ko: "고점 대비 낙폭(강세)·저점 대비 상승폭(약세)", unit: "%", decimals: 2 } },
  ps_dating: { ...market, name_ko: "강세·약세 연표 (Pagan–Sossounov)", cadence: "monthly", evidence: "원문",
    states: { bull: ["강세", "bull"], bear: ["약세", "bear"] }, score: null },
  tsmom: { ...market, name_ko: "시계열 모멘텀 (과거 12개월 초과수익)", cadence: "monthly", evidence: "원문",
    states: { up: ["상승 추세", "bull"], down: ["하락 추세", "bear"] },
    score: { label_ko: "과거 12개월 누적 초과수익", unit: "%", decimals: 2 } },
};

// E3 badges (synthesis._badge): measured text + evidence window and episode count, the unmeasured gate text, or
// no_record. A measured E3 with no bear event keeps the measured kind with the no-record text (ruling RU3).
const measured = (text, start, end, episodes) =>
  ({ kind: "measured", text_ko: `${text} · 근거 ${start}~${end} · 신호 ${episodes}회` });
const UNMEASURED = { kind: "unmeasured", text_ko: "누수 감사 전 — 미측정" };
const NO_RECORD = { kind: "no_record", text_ko: "실시간 기록 없음" };
const MEASURED_NO_EVENT = { kind: "measured", text_ko: "실시간 기록 없음" };

// The last realtime row per model: [state, score, decision_date, ref_period, vintage_quality, last_change, badge].
// A model missing here has no realtime row; its unit status comes from UNITS (run.json, default ok).
const LAST = {
  kr: {
    cgh_state: ["up", 18.42, "2026-10-30T18:00", "2026-10", "market", ["2023-06-30T18:00", "down"],
      measured("약세장 2/3 포착 · 오경보 1 · 평균 지연 8.5개월", "2004-01", "2026-10", 4)],
    dd_proietti: ["bear", null, "2026-11-27T18:00", "2026-11-27", "market", ["2026-09-14T18:00", "bull"], UNMEASURED],
    dm_bear: ["normal", 12.41, "2026-10-30T18:00", "2026-10", "market", ["2023-11-30T18:00", "bear"],
      measured("약세장 3/4 포착 · 오경보 2 · 평균 지연 6.0개월", "2003-01", "2026-10", 6)],
    ghm_cycle: ["correction", null, "2026-10-30T18:00", "2026-10", "market", ["2026-08-31T18:00", "bull_phase"],
      MEASURED_NO_EVENT],
    lt_filter: ["bear", 6.15, "2026-11-27T18:00", "2026-11-27", "market", ["2026-09-22T18:00", "bull"],
      measured("약세장 4/4 포착 · 오경보 3 · 평균 지연 3.5개월", "2001-02", "2026-10", 7)],
    ps_dating: ["bull", null, "2026-10-30T18:00", "2026-10", "market", ["2023-01-31T18:00", "bear"], NO_RECORD],
    tsmom: ["down", -3.27, "2026-10-30T18:00", "2026-10", "lag_rule", ["2026-10-30T18:00", "up"], UNMEASURED],
  },
  us: {
    insight_gauge: ["neutral", 41.3, "2026-11-28T07:00", "2026-11-27", "lag_rule", ["2026-10-21T07:00", "high"],
      NO_RECORD],
    insight_phase: ["reflation", null, "2026-11-20T00:00", "2026-10", "lag_rule", ["2026-08-20T00:00", "goldilocks"],
      NO_RECORD],
    cgh_state: ["up", 31.06, "2026-10-31T07:00", "2026-10", "market", ["2023-04-01T07:00", "down"],
      measured("약세장 3/4 포착 · 오경보 2 · 평균 지연 9.0개월", "2003-01", "2026-10", 5)],
    dd_proietti: ["bull", null, "2026-11-28T07:00", "2026-11-27", "market", ["2022-10-14T07:00", "bear"], UNMEASURED],
    dm_bear: ["normal", 24.8, "2026-10-31T07:00", "2026-10", "market", ["2023-09-01T07:00", "bear"],
      measured("약세장 3/4 포착 · 오경보 3 · 평균 지연 9.3개월", "2002-01", "2026-10", 6)],
    ghm_cycle: ["correction", null, "2026-10-31T07:00", "2026-10", "market", ["2026-10-01T07:00", "bull_phase"],
      UNMEASURED],
    jpm_hmm: ["up", 0.734, "2026-11-28T07:00", "2026-11-27", "market", ["2026-11-03T07:00", "down"], UNMEASURED],
    lt_filter: ["bear", 5.05, "2026-11-28T07:00", "2026-11-27", "market", ["2026-10-09T07:00", "bull"],
      measured("약세장 4/4 포착 · 오경보 3 · 평균 지연 3.5개월", "2000-02", "2026-10", 7)],
    ps_dating: ["bull", null, "2026-10-31T07:00", "2026-10", "market", ["2022-11-01T07:00", "bear"], NO_RECORD],
    tsmom: ["down", -1.84, "2026-10-31T07:00", "2026-10", "market", ["2026-10-31T07:00", "up"], UNMEASURED],
  },
};
// run.json unit statuses that are not ok. jpm_hmm KR has no input yet, so it has no row and is excluded from S1.
const UNITS = { kr: { jpm_hmm: "input_missing" }, us: {} };

function regionModels(region, question) {
  return Object.keys(MODELS)
    .filter((id) => MODELS[id].question === question && MODELS[id].regions.includes(REGION[region]))
    .sort();
}

function boardRow(region, id, status) {
  const spec = MODELS[id];
  const [code, score, decision_date, ref_period, vintage_quality, change, badge] = LAST[region][id];
  const [label_ko, scale_value] = spec.states[code];
  const symbol = scaleJson(spec.question).levels.find((level) => level.code === scale_value).symbol;
  return {
    model_id: id,
    name_ko: spec.name_ko,
    question: spec.question,
    horizon: spec.horizon,
    cadence: spec.cadence,
    state: { code, label_ko, scale_value, symbol },
    score: spec.score && { value: score, unit: spec.score.unit, decimals: spec.score.decimals, label_ko: spec.score.label_ko },
    decision_date,
    ref_period,
    vintage_quality,
    last_change: change && { decision_date: change[0], from_state: change[1] },
    badge,
    fidelity: spec.fidelity,
    evidence: spec.evidence,
    unit_status: status,
  };
}

/** RegimeBoard — mode "stale" marks lt_filter failed: its row stays (previous decision) and S1 excludes it. */
export function boardFixture(region, mode = "normal") {
  const units = { ...UNITS[region], ...(mode === "stale" ? { lt_filter: "failed" } : {}) };
  const rows = [];
  const summaries = {};
  for (const question of QUESTIONS) {
    const members = regionModels(region, question);
    if (!members.length) continue;
    const summary = {
      n_models: 0,
      counts: {},
      by_horizon: Object.fromEntries(HORIZONS.map((horizon) => [horizon, { n: 0, risk_off: 0 }])),
      latest_decision: null,
      excluded: [],
    };
    const scale = scaleJson(question);
    for (const id of members) {
      const status = units[id] ?? "ok";
      const row = LAST[region][id] ? boardRow(region, id, status) : null;
      if (row) rows.push(row);
      if (row && status === "ok") {
        const value = row.state.scale_value;
        summary.n_models += 1;
        summary.counts[value] = (summary.counts[value] ?? 0) + 1;
        summary.by_horizon[row.horizon].n += 1;
        summary.by_horizon[row.horizon].risk_off += Number(value === scale.risk_off);
        if (row.decision_date > (summary.latest_decision ?? "")) summary.latest_decision = row.decision_date;
      } else {
        summary.excluded.push({ model_id: id, reason: status !== "ok" ? status : "no_decision" });
      }
    }
    summary.counts = Object.fromEntries(scale.levels.map((level) => [level.code, summary.counts[level.code] ?? 0]));
    summaries[question] = summary;
  }
  return {
    available: true,
    region: REGION[region],
    built_at: builtAt,
    engine_version: "1",
    summaries,
    scales: Object.fromEntries(Object.keys(summaries).map((question) => [question, scaleJson(question)])),
    rows,
  };
}

// ---- map (S3) -------------------------------------------------------------------------------------------

function monthRange(first, last) {
  const months = [];
  let [year, month] = first.split("-").map(Number);
  const [endYear, endMonth] = last.split("-").map(Number);
  while (year < endYear || (year === endYear && month <= endMonth)) {
    months.push(`${year}-${String(month).padStart(2, "0")}`);
    month += 1;
    if (month > 12) [year, month] = [year + 1, 1];
  }
  return months;
}

const shift = (ym, months) => {
  const [year, month] = ym.split("-").map(Number);
  const index = year * 12 + (month - 1) + months;
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, "0")}`;
};

const span = (start, end, announced_start = null, announced_end = null) =>
  ({ start, end, announced_start, announced_end });

// official_spans(): recessions from the reference chronology (NBER / 국가데이터처, with spans that start before the
// map and keep their announcement dates), bear markets from the index (no announcement, the last one still open).
const OFFICIAL = {
  kr: {
    recessions: [span("1996-03", "1998-08"), span("2000-08", "2001-07"), span("2002-12", "2005-04"),
      span("2008-01", "2009-02"), span("2011-08", "2013-03"), span("2017-09", "2020-05")],
    bear_markets: [span("2002-04", "2003-03"), span("2007-11", "2008-10"), span("2011-05", "2011-09"),
      span("2018-01", "2018-10"), span("2020-01", "2020-03"), span("2021-07", "2022-09"), span("2026-08", null)],
    bear_markets_available: true,
  },
  // The US index was not readable in this fixture run: no bear-market chronology (R57 "판정 못함").
  us: {
    recessions: [span("1990-07", "1991-03", "1991-04-25", "1992-12-22"),
      span("2001-03", "2001-11", "2001-11-26", "2003-07-17"), span("2007-12", "2009-06", "2008-12-01", "2010-09-20"),
      span("2020-02", "2020-04", "2020-06-08", "2021-07-19")],
    bear_markets: [],
    bear_markets_available: false,
  },
};

// Market lanes are drawn from a bear-market chronology with a per-model entry lag and exit hold (months). A model
// with `middle` reads 불확실 for its lag months before 약세. Placeholders shaped like real lanes, not model output.
const MARKET_BEARS = {
  kr: OFFICIAL.kr.bear_markets,
  us: [span("2000-03", "2002-10"), span("2007-10", "2009-03"), span("2011-05", "2011-10"), span("2015-08", "2016-02"),
    span("2018-10", "2018-12"), span("2020-02", "2020-03"), span("2022-01", "2022-10"), span("2026-09", null)],
};
const MARKET_LANES = {
  kr: { cgh_state: ["2004-01", 5, 6], dd_proietti: ["2001-01", 1, 1], dm_bear: ["2003-01", 4, 5],
    ghm_cycle: ["2002-01", 3, 2, true], lt_filter: ["2001-01", 1, 0], ps_dating: ["2005-01", 3, 3],
    tsmom: ["2002-01", 2, 2] },
  us: { cgh_state: ["2003-01", 5, 6], dd_proietti: ["2000-02", 2, 1], dm_bear: ["2002-01", 4, 5],
    ghm_cycle: ["2001-02", 3, 2, true], jpm_hmm: ["2006-01", 2, 1], lt_filter: ["2000-02", 1, 0],
    ps_dating: ["2004-01", 3, 3], tsmom: ["2001-02", 1, 2] },
};

function marketValues(region, id, months) {
  const lane = MARKET_LANES[region][id];
  if (!lane) return months.map(() => null);
  const [from, lag, hold, middle] = lane;
  const last = months[months.length - 1];
  return months.map((month) => {
    if (month < from) return null;
    for (const bear of MARKET_BEARS[region]) {
      const enter = shift(bear.start, lag);
      const exit = shift(bear.end ?? last, hold);
      if (middle && month >= bear.start && month < enter) return "uncertain";
      if (month >= enter && month <= exit) return "bear";
    }
    return "bull";
  });
}

function runs(months, pattern) {
  // pattern: [[first month, value], ...] — each value holds until the next entry; null leaves the month empty.
  return months.map((month) => pattern.filter(([start]) => start <= month).at(-1)?.[1] ?? null);
}

const MAP_MONTHS = {
  kr: { market: ["2001-01", "2026-10"] },
  us: { market: ["2000-02", "2026-10"], stress: ["2023-01", "2026-10"], growth_inflation: ["2015-01", "2026-10"] },
};

function mapValues(region, question, id, months) {
  if (question === "market") return marketValues(region, id, months);
  if (id === "insight_gauge")
    return runs(months, [["2023-01", "low"], ["2023-03", "high"], ["2023-06", "low"], ["2025-04", "high"],
      ["2025-06", "low"]]);
  return runs(months, [["2015-01", "goldilocks"], ["2016-03", "reflation"], ["2018-11", "deflation"],
    ["2019-08", "goldilocks"], ["2020-03", null], ["2020-05", "deflation"], ["2020-11", "reflation"],
    ["2021-09", "stagflation"], ["2023-04", "deflation"], ["2024-02", "goldilocks"], ["2026-06", "reflation"]]);
}

/** RegimeMap for a question, or the router's unavailable body when the region has no map for it. */
export function mapFixture(region, question, mode = "normal") {
  const range = MAP_MONTHS[region]?.[question];
  if (mode === "empty")
    return { available: false, reason: "missing", detail: "국면 지도를 아직 만들지 않았다 — 다음 국면 회차가 만든다" };
  if (!range)
    return { available: false, reason: "missing", detail: `${REGION[region]} 국면 지도에 이 질문(${question})의 모델이 없다` };
  const months = monthRange(...range);
  return {
    available: true,
    region: REGION[region],
    question,
    scale: scaleJson(question),
    months,
    models: regionModels(region, question).map((id) => ({
      model_id: id,
      name_ko: MODELS[id].name_ko,
      values: mapValues(region, question, id, months),
    })),
    shading: structuredClone(OFFICIAL[region]),
  };
}

// ---- catalog --------------------------------------------------------------------------------------------

const SOURCE_EVIDENCE = {
  cgh_state: ["2차", "원문(사본)"], dd_proietti: ["원문(사본)"], dm_bear: ["원문"], ghm_cycle: ["원문", "2차"],
  insight_gauge: ["원문"], insight_phase: ["원문"], jpm_hmm: ["원문(사본)"], lt_filter: ["원문(사본)", "2차"],
  ps_dating: ["원문"], tsmom: ["원문"],
};
const INSTITUTION = { jpm_hmm: ["J.P. Morgan Asset Management", 2018], insight_gauge: ["Insight Invest", 2025],
  insight_phase: ["Insight Invest", 2025] };

/** api_view.catalog_view — implemented in question → id order with per-region unit status and board state. */
function catalogImplemented(mode) {
  const kr = boardFixture("kr", mode).rows;
  const us = boardFixture("us", mode).rows;
  return QUESTIONS.flatMap((question) =>
    Object.keys(MODELS).filter((id) => MODELS[id].question === question).sort().map((id) => {
      const spec = MODELS[id];
      const [institution, year] = INSTITUTION[id] ?? ["Fixture Institute", 2000];
      return {
        spec: {
          id, version: "1", question, regions: spec.regions, horizon: spec.horizon, cadence: spec.cadence, kind: "rule",
          name_ko: spec.name_ko, name_en: id, institution, authors: "Fixture", year,
          sources: SOURCE_EVIDENCE[id].map((evidence, i) => ({ title: `Source ${i + 1}`, url: "https://example.invalid", evidence })),
          fidelity: spec.fidelity, substitutions: [],
          states: Object.entries(spec.states).map(([code, [label_ko, scale_value]]) =>
            ({ code, label_ko, label_en: code, scale_value, description_ko: "" })),
          score: null, inputs: [], rule_ko: "", limitations_ko: [], fidelity_targets: [], variants: ["default"],
          revised_policy: "same", scale: scaleJson(question),
        },
        regions: spec.regions.map((region) => {
          const row = (region === "KR" ? kr : us).find((item) => item.model_id === id);
          return { region, unit_status: row?.unit_status ?? UNITS[region.toLowerCase()][id] ?? "rebuild_pending", state: row?.state ?? null,
            decision_date: row?.decision_date ?? null };
        }),
      };
    }));
}

// unimplemented.json — three groups (long Korean reasons, as in the real file) and the secondary-only rows.
const NOT_IMPLEMENTED = [
  { group: "규칙 미공개", name: "J.P. Morgan Quant Macro Index",
    reason: "국면 규칙 미확인 — 2차 조사에서도 공개 자료 없음(7개 지표·50개 신호만). 구성의 출처 문서는 고객 전용" },
  { group: "규칙 미공개", name: "J.P. Morgan Private Bank 5요인 침체 확률",
    reason: "다섯 벡터의 입력은 원문에 다 있다: 곡선(2s10s·5s30s·3m3m18m 선도 스프레드, probit), 민간 부채상환비율(BIS), 경기 모멘텀. 곡선 말고는 모형 형태가 없고, 계수·시계·시장 벡터의 임계가 미공개이며, 공표 수치는 주관 조정값(2024-12 자료: 모형 30% 미만, 곡선 제외 12%, 주관 20%)" },
  { group: "모형 없음", name: "Marcellino–Stock–Watson 직접 예측",
    reason: "국면 판정이 아니라 지표 예측이라 상태 모형이 없다" },
  { group: "입력 전용·유료", name: "Bloomberg Recession Probability",
    reason: "입력 자료가 유료 단말 전용이라 재현할 수 없다" },
];
const SECONDARY_ONLY = [
  { name: 'Panic/Euphoria Model ("Levkovich Index")', institution: "Citi US 주식 전략",
    rule: "주간 9개 시장 심리 입력의 합성. Panic < −0.17, Euphoria > +0.45~+0.47(Citi 자체 2012-09·2013-02 차트 판독). 역발상: Euphoria 뒤 12개월 하락 확률 80~83%",
    source_type: 'Citi 원문 차트(2012-09·2013-02, "The Other PE", 1987-01부터)와 언론(CNBC 2016·2019)',
    blocked: "집계·가중·정규화(Citi 원문에도 공개 안 됨), 주간 이력, 유료 입력 둘(Investors Intelligence, CRB)" },
  { name: "침체 트리거 4개", institution: "Deutsche Bank Research (Jim Reid 팀, 2023-09)",
    rule: "단기금리 24개월 +2.5%p (3년 안 침체 적중 69%), 물가 24개월 +3%p (77%), 수익률곡선 역전 (74.1%), 유가 12개월 +25%·24개월 +50%",
    source_type: "언론(Fortune 2023-09-28, fetch 도구). DB 원문은 고객 전용",
    blocked: "원문 제목, 곡선의 만기 정의, 적중률 계산법" },
];

/** RegimeCatalog (api_view.catalog_view). */
export function catalogFixture(mode = "normal") {
  return { available: true, implemented: catalogImplemented(mode), not_implemented: NOT_IMPLEMENTED,
    secondary_only: SECONDARY_ONLY };
}

/**
 * Backend answer for `path` (after /api/backend/). mode: normal · empty (available:false) · stale (a failed unit) ·
 * error (503 on every regimes path) · blank (`{}` on every regimes path). Other paths use the app-shell fixtures,
 * including the existing regime/* (phase · gauge · kr · info · data); unknown paths are `{}`.
 * A `__status` other than 200 is sent as that HTTP status with `{detail}`.
 */
export function fixtureFor(path, params, mode = "normal") {
  if (!path.startsWith("regimes/")) return shellFixture(path, params, "normal");
  if (mode === "error") return { __status: 503, detail: "Synthetic failure" };
  if (mode === "blank") return {};
  const region = params.get("region") === "kr" ? "kr" : "us";
  if (path === "regimes/board")
    return mode === "empty"
      ? { available: false, reason: "missing", detail: "국면 보드를 아직 만들지 않았다 — 다음 국면 회차가 만든다" }
      : boardFixture(region, mode);
  if (path === "regimes/catalog")
    return mode === "empty"
      ? { available: false, reason: "missing", detail: "국면 모델 목록을 아직 만들지 않았다" }
      : catalogFixture(mode);
  if (path === "regimes/map") return mapFixture(region, params.get("question"), mode);
  return {};
}
