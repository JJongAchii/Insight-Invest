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
// lt_filter's E3 badge as the synthesis wrote it — the measured E3 below (evaluationFixture) gives the same figures.
const LT_BADGE = {
  kr: measured("약세장 4/4 포착 · 오경보 3 · 평균 지연 3.5개월", "2001-02", "2026-10", 7),
  us: measured("약세장 4/4 포착 · 오경보 3 · 평균 지연 3.5개월", "2000-02", "2026-10", 7),
};

// The last realtime row per model: [state, score, decision_date, ref_period, vintage_quality, last_change, badge].
// A model missing here and in unitRow() has no realtime row; its unit status comes from UNITS (run.json, default ok).
// lt_filter and insight_phase are not here: their rows come from the synthetic units of the model detail (unitRow).
const LAST = {
  kr: {
    cgh_state: ["up", 18.42, "2026-10-30T18:00", "2026-10", "market", ["2023-06-30T18:00", "down"],
      measured("약세장 2/3 포착 · 오경보 1 · 평균 지연 8.5개월", "2004-01", "2026-10", 4)],
    dd_proietti: ["bear", null, "2026-11-27T18:00", "2026-11-27", "market", ["2026-09-14T18:00", "bull"], UNMEASURED],
    dm_bear: ["normal", 12.41, "2026-10-30T18:00", "2026-10", "market", ["2023-11-30T18:00", "bear"],
      measured("약세장 3/4 포착 · 오경보 2 · 평균 지연 6.0개월", "2003-01", "2026-10", 6)],
    ghm_cycle: ["correction", null, "2026-10-30T18:00", "2026-10", "market", ["2026-08-31T18:00", "bull_phase"],
      MEASURED_NO_EVENT],
    ps_dating: ["bull", null, "2026-10-30T18:00", "2026-10", "market", ["2023-01-31T18:00", "bear"], NO_RECORD],
    tsmom: ["down", -3.27, "2026-10-30T18:00", "2026-10", "lag_rule", ["2026-10-30T18:00", "up"], UNMEASURED],
  },
  us: {
    insight_gauge: ["neutral", 41.3, "2026-11-28T07:00", "2026-11-27", "lag_rule", ["2026-10-21T07:00", "high"],
      NO_RECORD],
    cgh_state: ["up", 31.06, "2026-10-31T07:00", "2026-10", "market", ["2023-04-01T07:00", "down"],
      measured("약세장 3/4 포착 · 오경보 2 · 평균 지연 9.0개월", "2003-01", "2026-10", 5)],
    dd_proietti: ["bull", null, "2026-11-28T07:00", "2026-11-27", "market", ["2022-10-14T07:00", "bear"], UNMEASURED],
    dm_bear: ["normal", 24.8, "2026-10-31T07:00", "2026-10", "market", ["2023-09-01T07:00", "bear"],
      measured("약세장 3/4 포착 · 오경보 3 · 평균 지연 9.3개월", "2002-01", "2026-10", 6)],
    ghm_cycle: ["correction", null, "2026-10-31T07:00", "2026-10", "market", ["2026-10-01T07:00", "bull_phase"],
      UNMEASURED],
    jpm_hmm: ["up", 0.734, "2026-11-28T07:00", "2026-11-27", "market", ["2026-11-03T07:00", "down"], UNMEASURED],
    ps_dating: ["bull", null, "2026-10-31T07:00", "2026-10", "market", ["2022-11-01T07:00", "bear"], NO_RECORD],
    tsmom: ["down", -1.84, "2026-10-31T07:00", "2026-10", "market", ["2026-10-31T07:00", "up"], UNMEASURED],
  },
};
// run.json unit statuses that are not ok. jpm_hmm KR has no input yet, so it has no row and is excluded from S1.
const UNITS = { kr: { jpm_hmm: "input_missing" }, us: {} };

/**
 * Fixture mode us_input_missing — the production state while the US index backfill has not landed: every US unit is
 * input_missing and has never been computed. The US board has no rows and counts nothing (each question lists its
 * models as excluded), every US map question has no months (build_map over empty daily states), the catalog's US
 * regions read input_missing without a state, and lt_filter·insight_phase US answer with that status. KR is normal.
 */
const allInputMissing = (region, mode) => mode === "us_input_missing" && region === "us";
// The loader's InputMissing message for the first input each unit reads (pit/loaders.py) — run.json keeps it.
const INPUT_MISSING_MESSAGE = {
  lt_filter: "spx_daily: ^GSPC 시세 없음",
  insight_phase: "cli_usa_monthly: OECD CLI USA 값 없음",
};

/**
 * The unit status in run.json now (api_view.unit_record) — what the catalog and the model detail show. stale: lt_filter
 * waits for a rebuild; its board row is the one the synthesis wrote earlier, when the unit had failed.
 */
function runStatus(region, id, mode) {
  if (allInputMissing(region, mode)) return "input_missing";
  if (mode === "stale" && id === "lt_filter") return "rebuild_pending";
  return UNITS[region][id] ?? "ok";
}

/**
 * Models whose leak audit has not passed in the fixture story (every mode but measured): the router shows their measured
 * badges as the unmeasured one, on the board (api_view.board_view) as on the model detail (_gated_badge).
 */
const gateClosed = (mode) => (mode === "measured" ? [] : ["lt_filter"]);

/**
 * The board row of a model with a synthetic unit (lt_filter KR·US, insight_phase US) is that unit's current row — the
 * row synthesis._board_row writes from the same timeline — so the board, the catalog and the model detail tell one
 * story: the same state, score, decision, since date and badge.
 */
function unitRow(region, id) {
  if (id === "lt_filter") return ltUnit(region).current;
  if (id === "insight_phase" && region === "us") return phaseUnit().current;
  return null;
}

function regionModels(region, question) {
  return Object.keys(MODELS)
    .filter((id) => MODELS[id].question === question && MODELS[id].regions.includes(REGION[region]))
    .sort();
}

/** The model's last realtime row on the board, or null when it has none. */
function boardRow(region, id, status) {
  const unit = unitRow(region, id);
  if (unit) return { ...structuredClone(unit), unit_status: status };
  if (!LAST[region][id]) return null;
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

/**
 * RegimeBoard as the router answers (api_view.board_view): mode "stale" marks lt_filter failed — its row stays (previous
 * decision) and S1 excludes it; outside mode "measured" lt_filter's measured badge reads as the unmeasured one; mode
 * "us_input_missing" leaves the US board without rows (no unit has a timeline) and every US model excluded.
 */
export function boardFixture(region, mode = "normal") {
  const missing = allInputMissing(region, mode);
  const units = { ...UNITS[region], ...(mode === "stale" ? { lt_filter: "failed" } : {}) };
  const gated = gateClosed(mode);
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
      const status = missing ? "input_missing" : (units[id] ?? "ok");
      const row = missing ? null : boardRow(region, id, status);
      if (row && gated.includes(id)) row.badge = gatedBadge(row.badge);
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

// insight_phase phases by reference month (the map and the model detail share them); null leaves the months empty.
const PHASE_RUNS = [["2015-01", "goldilocks"], ["2016-03", "reflation"], ["2018-11", "deflation"],
  ["2019-08", "goldilocks"], ["2020-03", null], ["2020-05", "deflation"], ["2020-11", "reflation"],
  ["2021-09", "stagflation"], ["2023-04", "deflation"], ["2024-02", "goldilocks"], ["2026-06", "reflation"]];

function mapValues(region, question, id, months) {
  if (question === "market") return marketValues(region, id, months);
  if (id === "insight_gauge")
    return runs(months, [["2023-01", "low"], ["2023-03", "high"], ["2023-06", "low"], ["2025-04", "high"],
      ["2025-06", "low"]]);
  return runs(months, PHASE_RUNS);
}

/**
 * RegimeMap for a question, or the router's unavailable body when the region has no map for it. us_input_missing: no US
 * unit has daily states, so build_map writes no months and every model with no values.
 */
export function mapFixture(region, question, mode = "normal") {
  const range = MAP_MONTHS[region]?.[question];
  if (mode === "empty")
    return { available: false, reason: "missing", detail: "국면 지도를 아직 만들지 않았다 — 다음 국면 회차가 만든다" };
  if (!range)
    return { available: false, reason: "missing", detail: `${REGION[region]} 국면 지도에 이 질문(${question})의 모델이 없다` };
  const months = allInputMissing(region, mode) ? [] : monthRange(...range);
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

// Placeholder specs (models without a detail fixture): source evidence and institution.
const SOURCE_EVIDENCE = {
  cgh_state: ["2차", "원문(사본)"], dd_proietti: ["원문(사본)"], dm_bear: ["원문"], ghm_cycle: ["원문", "2차"],
  insight_gauge: ["원문"], jpm_hmm: ["원문(사본)"], ps_dating: ["원문"], tsmom: ["원문"],
};
const INSTITUTION = { jpm_hmm: ["J.P. Morgan Asset Management", 2018], insight_gauge: ["Insight Invest", 2025] };

/**
 * api_view.catalog_view — implemented in question → id order with per-region unit status (run.json) and board state.
 * The spec is spec.to_json(), the same body as the model detail's: verbatim for the two models with a detail fixture
 * (lt_filter, insight_phase), a reduced placeholder for the others.
 */
function catalogImplemented(mode) {
  const kr = boardFixture("kr", mode).rows;
  const us = boardFixture("us", mode).rows;
  const specs = { lt_filter: LT_SPEC, insight_phase: PHASE_SPEC };
  return QUESTIONS.flatMap((question) =>
    Object.keys(MODELS).filter((id) => MODELS[id].question === question).sort().map((id) => {
      const spec = MODELS[id];
      const [institution, year] = INSTITUTION[id] ?? ["Fixture Institute", 2000];
      return {
        spec: specs[id] ? structuredClone(specs[id]) : {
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
          return { region, unit_status: runStatus(region.toLowerCase(), id, mode), state: row?.state ?? null,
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

// ---- model detail (lt_filter) ---------------------------------------------------------------------------
// GET /regimes/models/lt_filter · /series · /evaluation as api_view.model_detail · series_view · evaluation_view return
// them. The spec is LT_SPEC.to_json() verbatim (server/module/regimes/models/market.py). The index is a seeded daily walk
// whose drift turns negative inside the bear-market chronology above (MARKET_BEARS); the Lunde–Timmermann filter
// (market.lt_filter_path, ported below) runs on it, so lanes, indicators, thresholds, the current state and E1 agree with
// each other on screen. E2·E3·E6 numbers are placeholders shaped like evaluate/forward.py · signals.py · reproduce.py.

const LT_SPEC = {
  id: "lt_filter", version: "1", question: "market", regions: ["KR", "US"], horizon: "market", cadence: "daily",
  kind: "rule", name_ko: "강세·약세 필터 (Lunde–Timmermann)", name_en: "Bull/bear filter (Lunde–Timmermann)",
  institution: "Lunde & Timmermann (2004, JBES)", authors: "Asger Lunde, Allan Timmermann", year: 2004,
  sources: [
    { title: "Duration Dependence in Stock Prices: An Analysis of Bull and Bear Markets",
      url: "https://doi.org/10.1198/073500104000000136", evidence: "2차" },
    { title: "Duration Dependence in Stock Prices — 2002-07-09 작업 논문판(인터넷 아카이브 사본)",
      url: "https://web.archive.org/web/20030510125547/http://www.econ.ucsd.edu:80/~atimmerm/dur-14-2.pdf",
      evidence: "원문(사본)" },
  ],
  fidelity: "F1",
  substitutions: [
    "미국: 원문 배당 포함 일간 지수(Schwert 1885~1962 + CRSP S&P 500) 대신 S&P 500 가격지수(^GSPC)",
    "한국: KOSPI 가격지수(원문은 미국 자료만 쓴다)",
  ],
  states: [
    { code: "bull", label_ko: "강세", label_en: "Bull", scale_value: "bull",
      description_ko: "약세 구간 최저가 대비 λ₁(기본 20%)보다 더 오른 날부터, 강세 구간 최고가 대비 λ₂(기본 15%)보다 더 떨어지기 전까지" },
    { code: "bear", label_ko: "약세", label_en: "Bear", scale_value: "bear",
      description_ko: "강세 구간 최고가 대비 λ₂(기본 15%)보다 더 떨어진 날부터, 약세 구간 최저가 대비 λ₁(기본 20%)보다 더 오르기 전까지" },
  ],
  score: { name_ko: "고점 대비 낙폭(강세)·저점 대비 상승폭(약세)", unit: "%", decimals: 2,
    thresholds: [["약세 전환", -15.0], ["강세 전환", 20.0]] },
  inputs: [
    { id: "kospi_daily", source: "KOSPI 일간 종가", availability: "kr_close", transform_ko: "일간 종가 그대로" },
    { id: "spx_daily", source: "S&P 500 일간 종가", availability: "us_close", transform_ko: "일간 종가 그대로" },
  ],
  rule_ko: "강세 중에는 그 강세 구간의 최고가를 따라가다가 종가가 최고가 대비 λ₂보다 더 떨어지면(종가 < 최고가 × (1 − λ₂)) 그날 약세로 바꾼다. 약세 중에는 그 약세 구간의 최저가를 따라가다가 종가가 최저가 대비 λ₁보다 더 오르면(종가 > 최저가 × (1 + λ₁)) 그날 강세로 바꾼다. 종가가 임계와 꼭 같으면 바꾸지 않는다. 기본 (λ₁, λ₂)는 (20%, 15%)이고 원문 변형 (20, 10)·(15, 15)·(15, 10)도 함께 계산한다. 최소 지속기간은 없다. 실시간 이력은 발동일에 바뀌고, 사후 이력은 새 국면을 직전 최고가(약세로 바뀔 때) 또는 최저가(강세로 바뀔 때) 다음 거래일부터로 소급한다.",
  limitations_ko: [
    "시작 상태(설계 판단): 원문은 시작 상태를 정해 두고 출발한다. 여기서는 첫 관측 뒤 처음으로 종가가 첫 관측 이후 최저가 × (1 + λ₁)보다 높아지면 강세, 첫 관측 이후 최고가 × (1 − λ₂)보다 낮아지면 약세로 시작하고 그 전에는 판정하지 않는다. 사후 이력은 그 최저가(최고가) 다음 거래일부터다.",
    "^GSPC·KOSPI는 배당 미포함 가격지수(원문은 배당 포함)다. 원문 표본은 미국 1885~1997 일간 명목·실질 지수이고 ^GSPC는 1927년 말부터라, 원문 표 1과는 정성 비교만 한다.",
    "사후 이력의 마지막 구간은 잠정이다 — 다음 전환이 발동하면 마지막 극값 다음 날부터 소급해 바뀐다.",
    "규칙은 2002-07-09 작업 논문판(인터넷 아카이브 사본)의 식 (1)~(4)를 따랐다. 게재본(2004, JBES)의 본문·표와는 대조하지 않았다.",
  ],
  fidelity_targets: [
    { id: "lt2002_table1",
      description_ko: "Lunde & Timmermann (2002판) 표 1, 명목 1885~1997 일간: (20,15) 38구간·강세 평균 119.8주·약세 42.63주; (20,10) 66; (15,15) 48; (15,10) 86",
      tolerance_ko: "정성 비교(^GSPC는 1927년부터·배당 제외라 표본·입력이 다름)", kind: "descriptive" },
  ],
  variants: ["20-15", "20-10", "15-15", "15-10"],
  revised_policy: "separate",
  scale: scaleJson("market"),
};

const DAY_MS = 86_400_000;
const isoDay = (t) => new Date(t).toISOString().slice(0, 10);
const LAST_SESSION = "2026-11-27";
const BUILT_DAY = builtAt.slice(0, 10);
const INDEX_NAME = { kr: "KOSPI", us: "S&P 500" };
const INDEX_INPUT = { kr: "kospi_daily", us: "spx_daily" };
const NO_RUN = { available: false, reason: "missing", detail: "국면 산출물이 아직 없다 — 첫 재구축 회차가 만든다" };
const PENDING_MESSAGE = "명세 버전이 바뀌어 다음 재구축 회차를 기다린다";
// api_view.LAYOUTS["lt_filter"] — panel id, name, unit (threshold constants are not panels).
const LT_PANELS = [["running_peak", "구간 최고가", "pt"], ["running_trough", "구간 최저가", "pt"],
  ["drawdown_pct", "최고가 대비 낙폭", "%"], ["rise_pct", "최저가 대비 상승폭", "%"]];
const round = (value, digits) => Math.round(value * 10 ** digits) / 10 ** digits;

function sessions(first, last) {
  const days = [];
  for (let t = Date.parse(first); t <= Date.parse(last); t += DAY_MS) {
    const weekday = new Date(t).getUTCDay();
    if (weekday !== 0 && weekday !== 6) days.push(t);
  }
  return days;
}

function seeded(seed) {
  let state = seed >>> 0;
  return () => (state = (Math.imul(state, 1664525) + 1013904223) >>> 0) / 2 ** 32;
}

// Walk per region: start level, daily drift outside bear markets and seed — picked so the filter's turns follow the
// chronology above at index-like levels.
const WALK = { kr: { start: 640, drift: 0.0005, seed: 202 }, us: { start: 1230, drift: 0.0006, seed: 7 } };

/** Daily closes [t, close]: the region drift outside bear markets, −0.3 (log) spread over each bear span, 0.5% noise. */
function indexCloses(region) {
  const days = sessions("1999-01-04", LAST_SESSION);
  const after = days[days.length - 1] + DAY_MS;
  const bears = MARKET_BEARS[region].map(({ start, end }) => {
    const first = Date.parse(`${start}-01`);
    const [year, month] = (end ?? "").split("-").map(Number);
    const stop = end ? Date.UTC(year, month, 1) : after;
    const length = days.filter((t) => t >= first && t < stop).length;
    return { first, stop, drift: -0.3 / Math.max(length, 15) };
  });
  const walk = WALK[region];
  const random = seeded(walk.seed);
  let close = walk.start;
  return days.map((t) => {
    const drift = bears.find(({ first, stop }) => t >= first && t < stop)?.drift ?? walk.drift;
    const shock = Math.sqrt(-2 * Math.log(random() + 1e-12)) * Math.cos(2 * Math.PI * random());
    close *= Math.exp(drift + 0.005 * shock);
    return [t, close];
  });
}

/** market.lt_filter_path(close, 20, 15) — realtime and backdated revised states, running extremes and % moves. */
function ltPath(closes, rise = 20, fall = 15) {
  const n = closes.length;
  const pct = (price, base) => (100 * (price - base)) / base;
  const realtime = new Array(n).fill(null);
  const peaks = new Array(n).fill(NaN);
  const troughs = new Array(n).fill(NaN);
  const starts = [];
  let state = null;
  let peak = closes[0];
  let trough = closes[0];
  let peakAt = 0;
  let troughAt = 0;
  for (let t = 1; t < n; t += 1) {
    const price = closes[t];
    let switched = null;
    if (state === null) {
      if (pct(price, trough) > rise) switched = "bull";
      else if (pct(price, peak) < -fall) switched = "bear";
      else {
        if (price >= peak) {
          peak = price;
          peakAt = t;
        }
        if (price <= trough) {
          trough = price;
          troughAt = t;
        }
      }
    } else if (state === "bull") {
      if (price >= peak) {
        peak = price;
        peakAt = t;
      } else if (pct(price, peak) < -fall) switched = "bear";
    } else if (price <= trough) {
      trough = price;
      troughAt = t;
    } else if (pct(price, trough) > rise) switched = "bull";
    if (switched === "bull") {
      starts.push([troughAt + 1, "bull"]);
      peak = price;
      peakAt = t;
    } else if (switched === "bear") {
      starts.push([peakAt + 1, "bear"]);
      trough = price;
      troughAt = t;
    }
    state = switched ?? state;
    if (state !== null) {
      realtime[t] = state;
      peaks[t] = peak;
      troughs[t] = trough;
    }
  }
  const revised = new Array(n).fill(null);
  starts.forEach(([first, spell], i) => {
    for (let t = first; t < (starts[i + 1]?.[0] ?? n); t += 1) revised[t] = spell;
  });
  return {
    realtime,
    revised,
    running_peak: peaks,
    running_trough: troughs,
    drawdown_pct: closes.map((price, t) => pct(price, peaks[t])),
    rise_pct: closes.map((price, t) => pct(price, troughs[t])),
  };
}

/** series_view._lanes — runs of one state (daily rows always link); a lane ends where the next starts, the last on the
 * build day (run.json built_at). */
function historyLanes(rows) {
  const lanes = [];
  for (const row of rows) {
    const day = row.decision.slice(0, 10);
    const last = lanes[lanes.length - 1];
    if (last?.state === row.state) continue;
    if (last) last.end = day;
    lanes.push({ start: day, end: BUILT_DAY, state: row.state, scale_value: row.state, flags: [] });
  }
  return lanes;
}

/**
 * stats.state_stats(realtime, cadence, states=…) — E1 over the rows in decision order. Daily rows ([{ day, state }]) are
 * consecutive decisions; monthly rows ([{ ref, state }]) pair only neighbouring reference months — a missing month ends
 * the spell and makes no transition (R19).
 */
function stateStats(rows, states, cadence = "daily") {
  const n = rows.length;
  const duration_unit = cadence === "daily" ? "days" : "months";
  if (n === 0)
    return { time_share: null, mean_duration: null, duration_unit, transitions_per_year: null,
      transition_matrix: null, rcm: null, n: 0, start: null, end: null, note: null };
  const periods = rows.map((row) => (cadence === "daily" ? row.day : row.ref));
  const seen = rows.map((row) => row.state);
  const monthIndex = (ref) => Number(ref.slice(0, 4)) * 12 + Number(ref.slice(5, 7)) - 1;
  const adjacent = periods.slice(1).map((ref, i) => cadence === "daily" || monthIndex(ref) - monthIndex(periods[i]) === 1);
  const years = cadence === "daily"
    ? ((Date.parse(periods[n - 1]) - Date.parse(periods[0])) / DAY_MS + 1) / 365.25
    : (monthIndex(periods[n - 1]) - monthIndex(periods[0]) + 1) / 12;
  const order = [...new Set([...states, ...seen])];
  const observed = new Set(seen);
  const counts = Object.fromEntries(order.map((state) => [state, 0]));
  const spells = Object.fromEntries(order.map((state) => [state, []]));
  const pairs = Object.fromEntries(order.map((state) => [state, Object.fromEntries(order.map((next) => [next, 0]))]));
  let run = 1;
  let changes = 0;
  seen.forEach((state, i) => {
    counts[state] += 1;
    if (i === n - 1) return;
    const next = seen[i + 1];
    if (adjacent[i]) {
      pairs[state][next] += 1;
      if (state !== next) changes += 1;
    }
    if (adjacent[i] && state === next) run += 1;
    else {
      spells[state].push(run);
      run = 1;
    }
  });
  spells[seen[n - 1]].push(run);
  const mean = (values) => (values.length ? values.reduce((a, b) => a + b, 0) / values.length : null);
  return {
    time_share: Object.fromEntries(order.map((state) => [state, (100 * counts[state]) / n])),
    mean_duration: Object.fromEntries(order.map((state) => [state, mean(spells[state])])),
    duration_unit,
    transitions_per_year: years > 0 ? changes / years : null,
    transition_matrix: Object.fromEntries(order.map((state) => {
      const total = Object.values(pairs[state]).reduce((a, b) => a + b, 0);
      return [state, Object.fromEntries(order.map((next) => [next, total && observed.has(next) ? pairs[state][next] / total : null]))];
    })),
    rcm: null,
    n,
    start: periods[0],
    end: periods[n - 1],
    note: observed.size < 2 ? "single_state" : null,
  };
}

const UNITS_BY_REGION = new Map();

/** The synthetic lt_filter unit of a region: prices, both histories, lanes, indicators, current board row and E1. */
function ltUnit(region) {
  if (UNITS_BY_REGION.has(region)) return UNITS_BY_REGION.get(region);
  const closes = indexCloses(region);
  const path = ltPath(closes.map(([, close]) => close));
  // Decision (KST): a KOSPI close is known at 18:00 that day, an S&P 500 close at 07:00 the next calendar day.
  const decision = (t) => (region === "kr" ? `${isoDay(t)}T18:00` : `${isoDay(t + DAY_MS)}T07:00`);
  const history = (mode) =>
    closes.flatMap(([t], i) => (path[mode][i] ? [{ i, day: isoDay(t), decision: decision(t), state: path[mode][i] }] : []));
  const realtime = history("realtime");
  const revised = history("revised");
  const segment = (rows) => [{ start: rows[0].decision.slice(0, 10), end: BUILT_DAY, quality: "market" }];
  const last = realtime[realtime.length - 1];
  let since = realtime.length - 1;
  while (since > 0 && realtime[since - 1].state === last.state) since -= 1;
  const labels = Object.fromEntries(LT_SPEC.states.map((state) => [state.code, state.label_ko]));
  const symbols = Object.fromEntries(LT_SPEC.scale.levels.map((level) => [level.code, level.symbol]));
  const score = last.state === "bull" ? path.drawdown_pct[last.i] : path.rise_pct[last.i];
  const unit = {
    price: closes.map(([t, close]) => [isoDay(t), round(close, 4)]),
    lanes: { realtime: historyLanes(realtime), revised: historyLanes(revised) },
    segments: { realtime: segment(realtime), revised: segment(revised) },
    indicators: LT_PANELS.map(([id, name_ko, unit]) => ({
      id, name_ko, unit, points: realtime.map((row) => [row.day, round(path[id][row.i], 4)]),
    })),
    current: {
      model_id: "lt_filter", name_ko: LT_SPEC.name_ko, question: "market", horizon: "market", cadence: "daily",
      state: { code: last.state, label_ko: labels[last.state], scale_value: last.state, symbol: symbols[last.state] },
      score: { value: round(score, 2), unit: "%", decimals: 2, label_ko: LT_SPEC.score.name_ko },
      decision_date: last.decision,
      ref_period: last.day,
      vintage_quality: "market",
      last_change: since > 0 ? { decision_date: realtime[since].decision, from_state: realtime[since - 1].state } : null,
      badge: LT_BADGE[region],
      fidelity: "F1",
      evidence: "원문(사본)",
      unit_status: "ok",
    },
    e1: stateStats(realtime, ["bull", "bear"]),
    sample: {
      start: realtime[0].day, end: last.day, n_decisions: realtime.length,
      quality_segments: [{ quality: "market", start: realtime[0].day, end: last.day, n_decisions: realtime.length }],
    },
  };
  UNITS_BY_REGION.set(region, unit);
  return unit;
}

/** The gate closed (api_view._gated_badge): a measured badge reads as the unmeasured one. */
const gatedBadge = (badge) => (badge.kind === "measured" ? { ...UNMEASURED } : badge);

/**
 * RegimeModelDetail. normal: the leak gate is closed (measured badge → unmeasured); measured: it is open; stale: the
 * unit waits for a rebuild (the board row is the previous, failed one); empty: no run.json yet (current null).
 */
export function modelDetailFixture(region, mode = "normal") {
  if (mode === "empty")
    return { available: true, spec: structuredClone(LT_SPEC), region: REGION[region], unit_status: "rebuild_pending",
      unit_message: "계산 기록 없음 — 재구축 대기", inputs_as_of: {}, current: null,
      evaluation_summary: { e1: null, e3_badge: { ...NO_RECORD } } };
  const unit = ltUnit(region);
  const current = mode === "measured" ? unit.current : { ...unit.current, badge: gatedBadge(unit.current.badge) };
  const stale = mode === "stale";
  return {
    available: true,
    spec: structuredClone(LT_SPEC),
    region: REGION[region],
    unit_status: stale ? "rebuild_pending" : "ok",
    unit_message: stale ? PENDING_MESSAGE : null,
    inputs_as_of: { [INDEX_INPUT[region]]: LAST_SESSION },
    current: stale ? { ...current, unit_status: "failed" } : current,
    evaluation_summary: { e1: stale ? null : unit.e1, e3_badge: current.badge },
  };
}

/** Last observation of each W-FRI week (Sat–Fri), its own date kept — api_view._weekly. */
function weeklyPoints(points) {
  const week = (day) => Math.floor((Date.parse(day) / DAY_MS + 5) / 7);
  return points.filter((point, i) => i === points.length - 1 || week(points[i + 1][0]) !== week(point[0]));
}

/** RegimeSeries (series_view) for ?mode=&from=&to= — points inside the window, overlapping lanes and segments uncut,
 * weekly when the returned points span more than five calendar years. */
export function seriesFixture(region, params) {
  return seriesView(ltUnit(region), region, params, {
    revisedSame: false,
    thresholds: [
      { indicator: "drawdown_pct", label_ko: "약세 전환", value: -15.0 },
      { indicator: "rise_pct", label_ko: "강세 전환", value: 20.0 },
    ],
  });
}

/** series_view over a synthetic unit (price, lanes, segments and indicators by mode). */
function seriesView(unit, region, params, { revisedSame, thresholds }) {
  const mode = params.get("mode") === "revised" ? "revised" : "realtime";
  const [from, to] = [params.get("from"), params.get("to")];
  const inside = ([day]) => (!from || day >= from) && (!to || day <= to);
  const overlaps = ({ start, end }) => (!from || end >= from) && (!to || start <= to);
  let price = unit.price.filter(inside);
  let indicators = unit.indicators.map((item) => ({ ...item, points: item.points.filter(inside) }));
  const present = [price, ...indicators.map((item) => item.points)].filter((points) => points.length > 0);
  const first = Math.min(...present.map((points) => Date.parse(points[0][0])));
  const last = Math.max(...present.map((points) => Date.parse(points[points.length - 1][0])));
  const limit = new Date(first);
  limit.setUTCFullYear(limit.getUTCFullYear() + 5);
  const weekly = present.length > 0 && limit.getTime() < last;
  if (weekly) {
    price = weeklyPoints(price);
    indicators = indicators.map((item) => ({ ...item, points: weeklyPoints(item.points) }));
  }
  return {
    available: true,
    mode,
    revised_same_as_realtime: revisedSame,
    downsampled: weekly ? "weekly" : "daily",
    price: { name_ko: INDEX_NAME[region], points: price, available: true },
    lanes: { realtime: unit.lanes.realtime.filter(overlaps), revised: unit.lanes.revised.filter(overlaps) },
    indicators,
    thresholds,
    official: structuredClone(OFFICIAL[region]),
    vintage_segments: unit.segments[mode].filter(overlaps),
  };
}

// ---- model detail (insight_phase) — a lag_rule model ----------------------------------------------------
// PHASE_SPEC.to_json() verbatim (server/module/regimes/models/insight.py). Rows follow PHASE_RUNS for 2015-01~2026-10
// (no rows in 2020-03~04): reference month m is decided at 00:00 on the 20th of m+1 (MonthlyLag(20), the later of the
// two inputs), every row is lag_rule (no vintages before P1b) and the revised history is the realtime one
// (revised_policy "same"). The index is the US walk of lt_filter (one prices file per region). Indicator values are
// placeholders whose signs give the phase. The evaluation is runner._evaluate_unit's for these rows (phaseEvaluation).

const PHASE_SPEC = {
  id: "insight_phase", version: "1", question: "growth_inflation", regions: ["US"], horizon: "coincident",
  cadence: "monthly", kind: "rule", name_ko: "성장×물가 4국면 (Insight 현행)",
  name_en: "Growth × inflation four phases (Insight current)", institution: "Insight Invest", authors: "Insight Invest",
  year: 2026,
  sources: [{ title: "Insight Invest 현행 성장×물가 국면 판정 (module/regime.py phase_frame · /regime/phase)",
    url: "server/module/regime.py#phase_frame", evidence: "원문" }],
  fidelity: "F5",
  substitutions: [],
  states: [
    { code: "goldilocks", label_ko: "골디락스", label_en: "Goldilocks", scale_value: "goldilocks",
      description_ko: "CLI 3개월 변화가 양이고 CPI YoY 3개월 변화가 0 이하" },
    { code: "reflation", label_ko: "리플레이션", label_en: "Reflation", scale_value: "reflation",
      description_ko: "CLI 3개월 변화가 양이고 CPI YoY 3개월 변화도 양" },
    { code: "stagflation", label_ko: "스태그플레이션", label_en: "Stagflation", scale_value: "stagflation",
      description_ko: "CLI 3개월 변화가 0 이하이고 CPI YoY 3개월 변화가 양" },
    { code: "deflation", label_ko: "디플레이션", label_en: "Deflation", scale_value: "deflation",
      description_ko: "CLI 3개월 변화가 0 이하이고 CPI YoY 3개월 변화도 0 이하" },
  ],
  score: null,
  inputs: [
    { id: "cli_usa_monthly", source: "OECD CLI(미국, 진폭조정)", availability: "monthly_lag:20",
      transform_ko: "참조월 값과 3개월 전 값의 차이" },
    { id: "cpi_us_monthly", source: "FRED CPIAUCSL(미국 소비자물가지수)", availability: "monthly_lag:20",
      transform_ko: "전년 동월 대비 % 변화의 3개월 차이" },
  ],
  rule_ko: "참조월의 OECD 미국 CLI가 3개월 전보다 높으면 성장 상승, 소비자물가(CPIAUCSL)의 전년 동월 대비 변화율이 3개월 전 그 변화율보다 높으면 물가 상승으로 본다. 성장 상승·물가 하락은 골디락스, 성장 상승·물가 상승은 리플레이션, 성장 하락·물가 상승은 스태그플레이션, 성장 하락·물가 하락은 디플레이션이다(같거나 낮으면 하락). 변화·YoY는 월 위치 기준이고 두 입력이 모두 있는 달만 판정한다.",
  limitations_ko: [
    "최신 개정값에 공표 시차 규칙(참조월 다음 달 20일)을 씌운 자료다. 빈티지(당시 공표값) 자료는 P1b 전에는 없어 사후 이력도 실시간과 같고, 개정이 큰 CLI에서는 실제 당시 판정과 다를 수 있다. 미국 정부 셧다운(2013년·2025년)으로 BLS 소비자물가 공표가 늦어진 달은 어떤 고정 공표 규칙보다도 늦게 나왔다 — 그 달의 행은 실제 공표 전의 값을 쓸 수 있다.",
    "국면은 Insight 자체 휴리스틱(F5)이다. 두 지표의 3개월 변화 부호만 쓰므로 변화가 작은 달에는 부호가 자주 뒤집히고, 학술 문헌의 4국면 정의가 아니다.",
  ],
  fidelity_targets: [
    { id: "current_regime_phase", description_ko: "같은 입력에서 현행 화면(module.regime.phase_history)과 월별 국면이 모두 같다",
      tolerance_ko: "정확히 일치(참조월 기준, 화면은 +1개월 시프트)", kind: "descriptive" },
  ],
  variants: [],
  revised_policy: "same",
  scale: scaleJson("growth_inflation"),
};
// Sign of (cli_delta, cpi_yoy_delta) per phase — growth up/down × inflation up/down (zero counts as down).
const PHASE_SIGNS = { goldilocks: [1, -1], reflation: [1, 1], stagflation: [-1, 1], deflation: [-1, -1] };

let phaseCache = null;

/** The synthetic insight_phase unit (US): monthly lag_rule rows, lanes as series_view draws them, indicators. */
function phaseUnit() {
  if (phaseCache) return phaseCache;
  const months = monthRange("2015-01", "2026-10");
  const states = runs(months, PHASE_RUNS);
  const rows = months.flatMap((ref, i) => (states[i] ? [{ i, ref, state: states[i], day: `${shift(ref, 1)}-20` }] : []));
  // series_view._history: a row lasts to the next decision; a row with no next month (a gap, or the last row) stops at
  // the next month's due date (MonthlyLag(20) of m+1 — the 20th of m+2), the last also at the build day.
  const linked = rows.map((row, k) => k + 1 < rows.length && rows[k + 1].ref === shift(row.ref, 1));
  const ends = rows.map((row, k) => {
    const next = k + 1 < rows.length ? rows[k + 1].day : BUILT_DAY;
    return linked[k] ? next : [next, `${shift(row.ref, 2)}-20`].sort()[0];
  });
  const lanes = [];
  rows.forEach((row, k) => {
    const last = lanes[lanes.length - 1];
    if (last && k > 0 && linked[k - 1] && rows[k - 1].state === row.state) last.end = ends[k];
    else lanes.push({ start: row.day, end: ends[k], state: row.state, scale_value: row.state, flags: [] });
  });
  const segments = [{ start: rows[0].day, end: ends[ends.length - 1], quality: "lag_rule" }];
  const value = (sign, size) => round(sign * size, 4);
  const indicators = [
    ["cli_delta", "OECD CLI 3개월 변화", "", (row) => value(PHASE_SIGNS[row.state][0], 0.15 + 0.35 * Math.abs(Math.sin(row.i * 0.7)))],
    ["cpi_yoy_delta", "CPI 전년 동월 대비 변화율의 3개월 변화", "%p",
      (row) => value(PHASE_SIGNS[row.state][1], 0.1 + 0.4 * Math.abs(Math.cos(row.i * 0.5)))],
  ].map(([id, name_ko, unit, at]) => ({ id, name_ko, unit, points: rows.map((row) => [`${row.ref}-01`, at(row)]) }));
  const last = rows[rows.length - 1];
  let since = rows.length - 1;
  while (since > 0 && rows[since - 1].state === last.state) since -= 1;
  const labels = Object.fromEntries(PHASE_SPEC.states.map((state) => [state.code, state.label_ko]));
  const symbols = Object.fromEntries(PHASE_SPEC.scale.levels.map((level) => [level.code, level.symbol]));
  phaseCache = {
    rows,
    price: ltUnit("us").price,
    lanes: { realtime: lanes, revised: lanes },
    segments: { realtime: segments, revised: segments },
    indicators,
    current: {
      model_id: "insight_phase", name_ko: PHASE_SPEC.name_ko, question: "growth_inflation", horizon: "coincident",
      cadence: "monthly",
      state: { code: last.state, label_ko: labels[last.state], scale_value: last.state, symbol: symbols[last.state] },
      score: null,
      decision_date: `${last.day}T00:00`,
      ref_period: last.ref,
      vintage_quality: "lag_rule",
      last_change: since > 0 ? { decision_date: `${rows[since].day}T00:00`, from_state: rows[since - 1].state } : null,
      badge: { ...NO_RECORD },
      fidelity: "F5",
      evidence: "원문",
      unit_status: "ok",
    },
  };
  return phaseCache;
}

// reproduce._PHASE_NOTE verbatim.
const PHASE_NOTE = "같은 입력(cli_usa_monthly·cpi_us_monthly의 최신값)으로 현행 화면의 phase_frame(참조월 기준 — phase_history는 여기에 +1개월 시프트를 더한다)을 돌려 달마다 실시간 국면과 견준다. 한쪽에만 있는 달도 불일치다.";

/**
 * RegimeEvaluation of insight_phase (evaluation_view, gate closed until P1b). Every row is lag_rule, so the badge basis
 * (vintage · market rows) is empty: e1 has n = 0, e2 is the gate and e3 not_applicable (Q2 has no reference events, checked
 * before the gate); the lag_rule block counts the rows apart. E6: the current screen's phase_frame agrees every month.
 */
function phaseEvaluation() {
  const { rows } = phaseUnit();
  const states = PHASE_SPEC.states.map((state) => state.code);
  const lane = (members) =>
    ({ e1: stateStats(members, states, "monthly"), e2: { ...NOT_MEASURED }, e3: { status: "not_applicable" } });
  const [first, last] = [rows[0].ref, rows[rows.length - 1].ref];
  return {
    available: true,
    protocol: "ADR-0039",
    protocol_version: 1,
    model_id: "insight_phase",
    region: "US",
    model_version: "1",
    variant: null,
    computed_at: "2026-11-28T21:12:40.512301+09:00",
    guard: { ...NOT_MEASURED },
    sample: { start: first, end: last, n_decisions: rows.length,
      quality_segments: [{ quality: "lag_rule", start: first, end: last, n_decisions: rows.length }] },
    counts: { models: 10, regions: 2, variants: 26 },
    ...lane([]),
    lag_rule: lane(rows),
    e6: [{ target_id: "current_regime_phase", status: "pass",
      computed: { months: rows.length, mismatches: 0, first_mismatch: null }, expected: { months: rows.length, mismatches: 0 },
      tolerance_ko: PHASE_SPEC.fidelity_targets[0].tolerance_ko, note: PHASE_NOTE }],
  };
}

/** /regimes/models/insight_phase[/series|/evaluation] (US) — the same in every fixture mode but error and blank. */
function phaseFixture(part, params) {
  const unit = phaseUnit();
  if (part === "detail")
    return { available: true, spec: structuredClone(PHASE_SPEC), region: "US", unit_status: "ok", unit_message: null,
      inputs_as_of: { cli_usa_monthly: "2026-10-01", cpi_us_monthly: "2026-10-01" }, current: structuredClone(unit.current),
      evaluation_summary: { e1: phaseEvaluation().e1, e3_badge: { ...NO_RECORD } } };
  if (part === "series") return seriesView(unit, "us", params, { revisedSame: true, thresholds: [] });
  return phaseEvaluation();
}

const NOT_MEASURED = { status: "unmeasured", reason: "leak_audit_pending" };
const e2Cell = ([mean, median, hit_rate, std, diff_vs_all, ci90, n_obs, n_episodes]) =>
  ({ mean, median, hit_rate, std, diff_vs_all, ci90, n_obs, n_episodes, insufficient: n_episodes < 3 });
// Placeholder E2 cells per state at 21·63·126·252 sessions: mean, median, hit rate, std, diff vs all, ci90, entries,
// episodes. Bear at 252 sessions has two episodes: insufficient, no interval.
const E2_CELLS = {
  bull: [[1.08, 1.31, 61.4, 4.12, 0.29, [0.71, 1.46], 4818, 9], [3.02, 3.4, 66.8, 7.25, 0.84, [2.11, 3.9], 4776, 9],
    [5.87, 6.55, 70.2, 10.4, 1.62, [4.4, 7.31], 4713, 9], [11.32, 12.06, 75.9, 15.1, 3.07, [8.95, 13.6], 4590, 8]],
  bear: [[-0.61, -0.12, 47.9, 7.35, -1.4, [-2.07, 0.88], 1502, 8], [-1.12, 0.45, 51.3, 12.6, -3.3, [-4.25, 2.01], 1488, 8],
    [0.96, 2.2, 55.1, 17.3, -3.29, [-3.72, 5.4], 1460, 7], [4.92, 7.1, 58.3, 21.6, -3.85, null, 1340, 2]],
  all: [[0.79, 1.02, 58.2, 5.1, null, [0.41, 1.17], 6320, 17], [2.18, 2.66, 62.9, 8.9, null, [1.35, 3.0], 6264, 17],
    [4.25, 5.03, 66.4, 12.7, null, [3.0, 5.48], 6173, 16], [8.25, 9.81, 71.5, 17.9, null, [6.2, 10.2], 5930, 10]],
};
const horizonCells = (rows) => Object.fromEntries(["21", "63", "126", "252"].map((h, i) => [h, e2Cell(rows[i])]));
// Placeholder E3 events [peak, trough, first signal] — four caught bear markets, as the board badges say.
const E3_EVENTS = {
  kr: ["2001-02", "2026-10", [["2007-11", "2008-10", "2008-01"], ["2011-05", "2011-09", "2011-08"],
    ["2018-01", "2018-10", "2018-06"], ["2021-07", "2022-09", "2021-11"]]],
  us: ["2000-02", "2026-10", [["2000-08", "2002-09", "2000-11"], ["2007-10", "2009-02", "2008-02"],
    ["2020-02", "2020-03", "2020-03"], ["2022-01", "2022-09", "2022-07"]]],
};
const monthsBetween = (a, b) => {
  const [ya, ma] = a.split("-").map(Number);
  const [yb, mb] = b.split("-").map(Number);
  return (yb - ya) * 12 + (mb - ma);
};

function e3Measured(region) {
  const [start, end, events] = E3_EVENTS[region];
  const delays = events.map(([peak, , signal]) => monthsBetween(peak, signal));
  const sorted = [...delays].sort((a, b) => a - b);
  return {
    status: "measured", n_events: events.length, caught: events.length, missed: 0, false_alarms: 3, extra_signals: 0,
    delays, mean_delay: delays.reduce((a, b) => a + b, 0) / delays.length, median_delay: (sorted[1] + sorted[2]) / 2,
    per_event: events.map(([peak, trough, signal], i) =>
      ({ peak, trough, caught: true, first_signal: signal, delay: delays[i] })),
    start, end, pre_months: 3, risk_off: "bear", n_episodes: 7, events_outside_sample: 0,
  };
}

// reproduce.LT_EXPECTED["US"] and _LT_NOTE verbatim; the computed values are placeholders.
const LT_TARGET_US = {
  computed: {
    sample: "^GSPC 일간 종가 1928-01-03~1997-12-31(17,666거래일), 배당 제외",
    filters: {
      "20-15": { spells: 27, bear_spells: 27, mean_bull_weeks: 131.36, mean_bear_weeks: 41.95 },
      "20-10": { spells: 46, bear_spells: 46, mean_bull_weeks: 74.1, mean_bear_weeks: 33.82 },
      "15-15": { spells: 36, bear_spells: 36, mean_bull_weeks: 95.52, mean_bear_weeks: 31.07 },
      "15-10": { spells: 63, bear_spells: 63, mean_bull_weeks: 50.65, mean_bear_weeks: 24.31 },
    },
  },
  expected: {
    sample: "Schwert(1885~1962)·CRSP S&P 500(1962~1997) 명목 일간 지수(배당 포함), 1885-02-17~1997-12-31",
    filters: { "20-15": { spells: 38, mean_bull_weeks: 119.8, mean_bear_weeks: 42.63 }, "20-10": { spells: 66 },
      "15-15": { spells: 48 }, "15-10": { spells: 86 } },
  },
  note: "원문 표 1(명목 일간 1885-02-17~1997-12-31, 배당 포함)의 #dur.(spells)는 강세 구간 수다 — 강세·약세가 번갈아 약세 구간 수는 이와 같거나 하나 다르다. ^GSPC는 1927년 말부터·배당 제외라 1928~1997 창의 일간 종가만으로 네 필터를 다시 돌려 사후 구간(새 국면은 직전 극값 다음 날부터)을 센다. 첫 구간은 시작 규칙(설계 판단)이 처음 발동한 극값 다음 날부터, 마지막 구간은 1997-12-31에서 잘린 채로 센다 — 원문도 1990~1997 강세를 구간으로 센다. 주 = 거래일 ÷ 5. 표본·입력이 달라 나란히 보이기만 한다.",
};

/** reproduce._lt2002_table1 — qualitative for a US unit, no_target for KR (the source covers US data only). */
function ltTarget(region) {
  const tolerance_ko = LT_SPEC.fidelity_targets[0].tolerance_ko;
  if (region === "kr")
    return { target_id: "lt2002_table1", status: "no_target", computed: null, expected: null, tolerance_ko,
      note: "원문은 US 자료만 다룬다 — KR 단위에는 대조할 원문 수치가 없다" };
  const { computed, expected, note } = structuredClone(LT_TARGET_US);
  return { target_id: "lt2002_table1", status: "qualitative", computed, expected, tolerance_ko, note };
}

/** RegimeEvaluation (evaluation_view). normal: the gate is closed (guard, E2, E3 unmeasured); measured: it is open. */
export function evaluationFixture(region, mode = "normal") {
  const unit = ltUnit(region);
  const measured = mode === "measured";
  return {
    available: true,
    protocol: "ADR-0039",
    protocol_version: 1,
    model_id: "lt_filter",
    region: REGION[region],
    model_version: "1",
    variant: "20-15",
    computed_at: "2026-11-28T21:12:40.512301+09:00",
    guard: measured ? { status: "measured", reason: null } : { ...NOT_MEASURED },
    sample: structuredClone(unit.sample),
    counts: { models: 10, regions: 2, variants: 26 },
    e1: structuredClone(unit.e1),
    e2: measured
      ? { status: "measured", asset: INDEX_INPUT[region], bull: horizonCells(E2_CELLS.bull),
        bear: horizonCells(E2_CELLS.bear), all: horizonCells(E2_CELLS.all), entry_rule: "next_session_close",
        price_kind: "price_index", note: null }
      : { ...NOT_MEASURED },
    e3: measured ? e3Measured(region) : { ...NOT_MEASURED },
    lag_rule: null,
    e6: [ltTarget(region)],
  };
}

/**
 * A unit that has never been computed because an input is missing: model_detail with the run.json status and message
 * (no board row, so no current decision and the no-record badge), and unit_block's input_missing body for the series and
 * the evaluation (no artifact on disk).
 */
function inputMissingFixture(id, part) {
  const message = INPUT_MISSING_MESSAGE[id];
  if (part !== "detail") return { available: false, reason: "input_missing", detail: `입력 자료 없음 — ${message}` };
  return { available: true, spec: structuredClone(id === "lt_filter" ? LT_SPEC : PHASE_SPEC), region: "US",
    unit_status: "input_missing", unit_message: message, inputs_as_of: {}, current: null,
    evaluation_summary: { e1: null, e3_badge: { ...NO_RECORD } } };
}

/**
 * /regimes/models/{id}[/series|/evaluation] as the router answers: an unknown id is 404, a region the spec does not cover
 * is unknown_region; lt_filter and insight_phase have synthetic units (other registered models answer `{}`). For
 * lt_filter, empty: no run.json (series and evaluation missing); stale: the unit waits for a rebuild. us_input_missing:
 * both US units have never been computed (input_missing).
 */
function modelFixture(id, part, region, params, mode) {
  const spec = MODELS[id];
  if (!spec) return { __status: 404, detail: `알 수 없는 국면 모델: ${id}` };
  if (!spec.regions.includes(REGION[region]))
    return { available: false, reason: "unknown_region",
      detail: `${id}는 ${REGION[region]} 지역을 다루지 않는다(명세 지역: ${spec.regions.join(", ")})` };
  if (allInputMissing(region, mode) && Object.hasOwn(INPUT_MISSING_MESSAGE, id)) return inputMissingFixture(id, part);
  if (id === "insight_phase") return phaseFixture(part, params);
  if (id !== "lt_filter") return {};
  if (part === "detail") return modelDetailFixture(region, mode);
  if (mode === "empty") return { ...NO_RUN };
  if (mode === "stale") return { available: false, reason: "rebuild_pending", detail: `재계산 대기 — ${PENDING_MESSAGE}` };
  return part === "series" ? seriesFixture(region, params) : evaluationFixture(region, mode);
}

const MODEL_PATH = /^regimes\/models\/([^/]+)(?:\/(series|evaluation))?$/;
// Answered by the app-shell fixtures (marketExperience.fixtures.mjs): the existing regime/* screens below the board, and
// the badge counts every page's shell asks for — dashboardWrapper reads `actions.counts.badge` and throws on `{}`.
const SHELL_PATHS = new Set(["regime/phase", "regime/gauge", "regime/kr", "regime/info", "regime/data", "actions",
  "research/status", "market-desk/news/status"]);

/**
 * Backend answer for `path` (after /api/backend/). mode: normal · measured (as normal, with the leak gate open for
 * lt_filter) · empty (available:false) · stale (a failed board row, the unit waiting for a rebuild) · us_input_missing
 * (every US unit input_missing, KR normal — the production state before the US index backfill) · error (503 on every
 * regimes path) · blank (`{}` on every regimes path). The existing regime/* paths (phase · gauge · kr · info · data) and
 * the shell's badge counts use the app-shell fixtures; every other path is `{}`. A `__status` other than 200 is sent as
 * that HTTP status with `{detail}`.
 */
export function fixtureFor(path, params, mode = "normal") {
  if (SHELL_PATHS.has(path)) return shellFixture(path, params, "normal");
  if (!path.startsWith("regimes/")) return {};
  if (mode === "error") return { __status: 503, detail: "Synthetic failure" };
  if (mode === "blank") return {};
  const region = params.get("region") === "kr" ? "kr" : "us";
  const model = path.match(MODEL_PATH);
  if (model) return modelFixture(decodeURIComponent(model[1]), model[2] ?? "detail", region, params, mode);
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
