// Synthetic UI fixtures for GET /insight/flows/brief (design spec 2026-12-10 §5.2). These values are generated, not
// observations. The KOSPI foreign brief copies the spec's 12-09 example; the other five combinations are plausible
// variations, and indiv × KOSPI has too few comparable regimes for the survival rate (p = null).
//
// FLOWS_BRIEF_REAL=<dir> replaces them with API payloads saved as <dir>/{investor}_{market}.json where present.
import { existsSync, readFileSync } from "node:fs";

export const AS_OF = "2026-12-09";
export const MISSING = ["2026-10-13", "2026-10-14", "2026-11-19"];
const SOURCE = "KRX 투자자별 거래실적";

// Weekday closures of the KRX between December 2025 and December 2026 (approximate is fine for a fixture).
const HOLIDAYS = new Set([
  "2025-12-25", "2025-12-31", "2026-01-01", "2026-02-16", "2026-02-17", "2026-02-18", "2026-03-02", "2026-05-01",
  "2026-05-05", "2026-05-25", "2026-06-03", "2026-08-17", "2026-09-24", "2026-09-25", "2026-10-05", "2026-10-09",
]);

/** The last 250 KRX sessions up to AS_OF. */
export const SESSIONS = (() => {
  const out = [];
  const day = new Date(`${AS_OF}T00:00:00Z`);
  while (out.length < 250) {
    const iso = day.toISOString().slice(0, 10);
    if (day.getUTCDay() % 6 !== 0 && !HOLIDAYS.has(iso)) out.unshift(iso);
    day.setUTCDate(day.getUTCDate() - 1);
  }
  return out;
})();
/** Sessions with flows: the three missing days have no row anywhere. */
export const COLLECTED = SESSIONS.filter((date) => !MISSING.includes(date));

function random(seedText) {
  let seed = [...seedText].reduce((h, c) => Math.imul(h ^ c.charCodeAt(0), 2654435761) >>> 0, 2166136261);
  return () => {
    seed = (seed + 0x6d2b79f5) >>> 0;
    let t = seed;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const normal = (rand) => Math.sqrt(-2 * Math.log(1 - rand())) * Math.cos(2 * Math.PI * rand());
const normCdf = (z) => 1 / (1 + Math.exp(-1.702 * z));
const sum = (values) => values.reduce((a, b) => a + b, 0);
const round1 = (value) => Math.round(value * 10) / 10;

const MARKETS = ["KOSPI", "KOSDAQ"];
const INVESTOR_NAME = { frgn: "외국인", inst: "기관", indiv: "개인" };
const MARKET_NAME = { KOSPI: "코스피", KOSDAQ: "코스닥" };
const DIRECTION = { buy: "순매수", sell: "순매도" };

/** One-year cumulative totals (won) and how much faster the second half ran than the first. */
const CUMULATIVE = {
  frgn: { KOSPI: [-2.16e14, 2.6, 9e11], KOSDAQ: [-8.4e12, 1.3, 1.4e11] },
  inst: { KOSPI: [3.1e13, 0.7, 5e11], KOSDAQ: [-2.6e12, 1.1, 7e10] },
  indiv: { KOSPI: [1.84e14, 2.4, 8e11], KOSDAQ: [1.1e13, 1.2, 1.6e11] },
};

function cumulative(investor) {
  const series = Object.fromEntries(MARKETS.map((market) => {
    const [total, accel, noise] = CUMULATIVE[investor][market];
    const rand = random(`cum-${investor}-${market}`);
    const n = COLLECTED.length - 1;
    const half = Math.floor(n / 2);
    const early = total / (half + accel * (n - half));
    const daily = Array.from({ length: n }, (_, i) => (i < half ? early : early * accel) + normal(rand) * noise);
    const drift = (total - sum(daily)) / n;
    let running = 0;
    return [market, [0, ...daily.map((value) => (running += value + drift))]];
  }));
  return COLLECTED.map((date, i) => ({ date, KOSPI: Math.round(series.KOSPI[i]), KOSDAQ: Math.round(series.KOSDAQ[i]) }));
}

/** Regime of each combination; `start` is counted back over sessions with flows. */
const REGIMES = {
  "frgn|KOSPI": { direction: "buy", sessions: 8, pending_flip: { direction: "sell", days: 2, needed: 3 },
    history: { n: 338, median: 10, p75: 20, p90: 31, max: 105, pctile: 44.1 }, survival: { extra: 3, p: 0.73, n: 204 } },
  "frgn|KOSDAQ": { direction: "sell", sessions: 16, pending_flip: null,
    history: { n: 379, median: 9, p75: 17, p90: 27, max: 88, pctile: 71.2 }, survival: { extra: 3, p: 0.58, n: 109 } },
  "inst|KOSPI": { direction: "sell", sessions: 10, pending_flip: { direction: "buy", days: 1, needed: 3 },
    history: { n: 385, median: 8, p75: 15, p90: 28, max: 96, pctile: 58.3 }, survival: { extra: 3, p: 0.66, n: 162 } },
  "inst|KOSDAQ": { direction: "buy", sessions: 5, pending_flip: null,
    history: { n: 402, median: 7, p75: 13, p90: 24, max: 71, pctile: 31.5 }, survival: { extra: 3, p: 0.81, n: 251 } },
  "indiv|KOSPI": { direction: "buy", sessions: 61, pending_flip: null,
    history: { n: 301, median: 11, p75: 22, p90: 37, max: 118, pctile: 97.6 }, survival: { extra: 3, p: null, n: 12 } },
  "indiv|KOSDAQ": { direction: "buy", sessions: 22, pending_flip: null,
    history: { n: 356, median: 10, p75: 19, p90: 33, max: 102, pctile: 77.9 }, survival: { extra: 3, p: 0.62, n: 61 } },
};

const SUMS = {
  "frgn|KOSPI": { d5: { value: -2.6968e12, ratio: -0.0123, pctile: 9.1, vs_typical: 2.1 },
    d20: { value: 1.15e12, ratio: 0.0011, pctile: 61.0, vs_typical: 0.4 } },
  "frgn|KOSDAQ": { d5: { value: -3.42e11, ratio: -0.0061, pctile: 18.4, vs_typical: 1.3 },
    d20: { value: -1.28e12, ratio: -0.0057, pctile: 14.2, vs_typical: 1.6 } },
  "inst|KOSPI": { d5: { value: -9.8e11, ratio: -0.0045, pctile: 24.7, vs_typical: 1.1 },
    d20: { value: -2.31e12, ratio: -0.0026, pctile: 27.3, vs_typical: 0.9 } },
  "inst|KOSDAQ": { d5: { value: 2.07e11, ratio: 0.0037, pctile: 83.5, vs_typical: 1.4 },
    d20: { value: 1.6e11, ratio: 0.0007, pctile: 58.8, vs_typical: 0.3 } },
  "indiv|KOSPI": { d5: { value: 3.41e12, ratio: 0.0156, pctile: 96.2, vs_typical: 2.4 },
    d20: { value: 4.9e12, ratio: 0.0049, pctile: 88.1, vs_typical: 1.2 } },
  "indiv|KOSDAQ": { d5: { value: 1.84e11, ratio: 0.0033, pctile: 71.4, vs_typical: 0.8 },
    d20: { value: 1.12e12, ratio: 0.0050, pctile: 84.6, vs_typical: 1.5 } },
};

const SECTORS = {
  KOSPI: ["전기·전자", "금융", "운송장비·부품", "화학", "제약", "기계·장비", "IT 서비스", "보험", "건설", "철강·금속"],
  KOSDAQ: ["전기·전자", "제약", "기계·장비", "IT 서비스", "화학", "의료·정밀기기", "오락·문화", "운송장비·부품", "금융", "유통"],
};

// Real large-cap names and tickers for realistic widths; every number attached to them is synthetic.
const NAMES = {
  KOSPI: [
    ["005930", "삼성전자"], ["000660", "SK하이닉스"], ["373220", "LG에너지솔루션"], ["207940", "삼성바이오로직스"],
    ["005380", "현대차"], ["000270", "기아"], ["068270", "셀트리온"], ["105560", "KB금융"], ["035420", "NAVER"],
    ["055550", "신한지주"], ["012330", "현대모비스"], ["028260", "삼성물산"], ["006400", "삼성SDI"], ["051910", "LG화학"],
    ["035720", "카카오"], ["012450", "한화에어로스페이스"], ["329180", "HD현대중공업"], ["086790", "하나금융지주"],
    ["032830", "삼성생명"], ["015760", "한국전력"], ["138040", "메리츠금융지주"], ["000810", "삼성화재"],
    ["316140", "우리금융지주"], ["034020", "두산에너빌리티"], ["009540", "HD한국조선해양"], ["042660", "한화오션"],
    ["011200", "HMM"], ["066570", "LG전자"], ["003550", "LG"], ["017670", "SK텔레콤"], ["096770", "SK이노베이션"],
    ["010130", "고려아연"], ["033780", "KT&G"], ["323410", "카카오뱅크"], ["259960", "크래프톤"], ["018260", "삼성에스디에스"],
    ["024110", "기업은행"], ["047810", "한국항공우주"], ["010140", "삼성중공업"], ["267260", "HD현대일렉트릭"],
    ["402340", "SK스퀘어"], ["034730", "SK"], ["030200", "KT"], ["009150", "삼성전기"], ["003670", "포스코퓨처엠"],
    ["005490", "POSCO홀딩스"], ["090430", "아모레퍼시픽"], ["000100", "유한양행"], ["064350", "현대로템"],
    ["042700", "한미반도체"], ["006800", "미래에셋증권"], ["071050", "한국금융지주"], ["011070", "LG이노텍"],
    ["028050", "삼성E&A"], ["010950", "S-Oil"], ["326030", "SK바이오팜"], ["047050", "포스코인터내셔널"],
  ],
  KOSDAQ: [
    ["247540", "에코프로비엠"], ["086520", "에코프로"], ["196170", "알테오젠"], ["028300", "HLB"], ["263750", "펄어비스"],
    ["141080", "리가켐바이오"], ["058470", "리노공업"], ["357780", "솔브레인"], ["145020", "휴젤"], ["039030", "이오테크닉스"],
    ["277810", "레인보우로보틱스"], ["214150", "클래시스"], ["293490", "카카오게임즈"], ["035900", "JYP Ent."],
    ["041510", "에스엠"], ["240810", "원익IPS"], ["403870", "HPSP"], ["067310", "하나마이크론"], ["095340", "ISC"],
    ["112040", "위메이드"], ["214450", "파마리서치"], ["348370", "엔켐"], ["064760", "티씨케이"], ["213420", "덕산네오룩스"],
    ["078600", "대주전자재료"], ["036930", "주성엔지니어링"], ["950160", "코오롱티슈진"], ["237690", "에스티팜"],
    ["222080", "씨아이에스"], ["108490", "로보티즈"], ["053800", "안랩"], ["298380", "에이비엘바이오"], ["310210", "보로노이"],
    ["445680", "큐리옥스바이오시스템즈"], ["095610", "테스"], ["086900", "메디톡스"], ["060280", "큐렉소"],
  ],
};
const SYLLABLES = ["가람", "누리", "다온", "라온", "마루", "바름", "새벽", "아라", "자람", "하람", "한결", "나래", "도담", "미르", "보람"];
const TRADES = ["전자", "소재", "바이오", "정밀", "시스템", "에너지", "테크", "케미칼", "로보틱스", "머티리얼즈", "파마", "건설"];

function universeOf(market) {
  const rows = [...NAMES[market]];
  for (let i = rows.length; i < 300; i += 1) {
    const name = `${SYLLABLES[i % SYLLABLES.length]}${TRADES[Math.floor(i / SYLLABLES.length) % TRADES.length]}`;
    const ticker = `${market === "KOSPI" ? 9 : 8}${String(i).padStart(4, "0")}0`;
    rows.push([ticker, rows.some(([, n]) => n === name) ? `${name} ${i}` : name]);
  }
  return rows;
}

// A day without a flow row is null: sums skip it, a streak stops at it (as module/flows_brief.py does).
const sumKnown = (values) => (values.some((v) => v !== null) ? sum(values.filter((v) => v !== null)) : null);

function streakOf(spark) {
  const last = Math.sign(spark[spark.length - 1] ?? 0);
  if (last === 0) return 0;
  let days = 0;
  for (let i = spark.length - 1; i >= 0 && Math.sign(spark[i]) === last; i -= 1) days += 1;
  return last * days;
}

// The spec's example row: d5 −4.12e11, d20 −9.87e11, six selling days in a row, 20-year position 4.0.
const SAMSUNG_SPARK = [0.3, -0.5, -0.8, 0.2, -0.6, -0.4, 0.5, -0.7, -0.9, 0.1, -0.6, -0.9, -0.9, 0.4, -0.95, -0.6, -0.9,
  -0.7, -1.1, -0.82].map((v) => Math.round(v * 1e11));
const BIAS = { frgn: -0.12, inst: 0.02, indiv: 0.1 };

function stockRows(investor, market) {
  const rand = random(`stocks-${investor}-${market}`);
  const rows = universeOf(market).map(([ticker, name], rank) => {
    const scale = (market === "KOSPI" ? 9e10 : 1.6e10) / Math.pow(rank + 1, 0.75);
    const drift = (rand() - 0.5 + BIAS[investor]) * scale * 0.8;
    const spark = ticker === "005930" && investor === "frgn"
      ? SAMSUNG_SPARK
      : Array.from({ length: 20 }, () => Math.round((drift + normal(rand) * scale) / 1e6) * 1e6);
    // The last stock was halted for the whole window; two others lack a row on one day.
    if (rank === 299) spark.fill(null);
    if (rank === 41 || rank === 42) spark[rank === 41 ? 17 : 8] = null;
    const d20 = sumKnown(spark);
    const z = (d20 ?? 0) / (scale * Math.sqrt(20) * 0.7);
    const pctile20 = ticker === "005930" && investor === "frgn" ? 4.0
      : d20 === null || rand() < 0.07 ? null : round1(100 * normCdf(z));
    return { ticker, name, d5: sumKnown(spark.slice(-5)), d20, streak: streakOf(spark), pctile20, spark };
  });
  // The server sends the most-sold stocks first, and stocks without a 5-day value last.
  return rows.sort(byD5("sell"));
}

/** The table's order: 5-day net value for the side, nulls last, then ticker. */
export const byD5 = (side) => (a, b) => {
  if (a.d5 === null || b.d5 === null) return Number(a.d5 === null) - Number(b.d5 === null) || a.ticker.localeCompare(b.ticker);
  return (side === "sell" ? a.d5 - b.d5 : b.d5 - a.d5) || a.ticker.localeCompare(b.ticker);
};

const josa = (word, withFinal, withoutFinal) => {
  const code = word.charCodeAt(word.length - 1) - 0xac00;
  return code >= 0 && code <= 11171 && code % 28 !== 0 ? withFinal : withoutFinal;
};
const eok = (value) => {
  const abs = Math.round(Math.abs(value) / 1e8);
  const sign = value > 0 ? "+" : "−";
  return abs >= 1e4 ? `${sign}${(Math.round(abs / 1e3) / 10).toFixed(1)}조` : `${sign}${abs.toLocaleString("ko-KR")}억`;
};
const monthDay = (iso) => `${Number(iso.slice(5, 7))}월 ${Number(iso.slice(8, 10))}일`;

function sentences({ investor, market, regime, sums, sectors, streaks }) {
  const who = INVESTOR_NAME[investor];
  const first = `${who}${josa(who, "은", "는")} ${MARKET_NAME[market]}에서 ${monthDay(regime.start)}부터 ${regime.sessions}거래일째 ${DIRECTION[regime.direction]} 국면입니다.`;
  const flip = regime.pending_flip;
  const left = flip && flip.needed - flip.days;
  const regimeLine = flip
    ? `${first} 다만 최근 ${flip.days}거래일 5일 합이 ${DIRECTION[flip.direction]}로 돌아, ${left === 1 ? "하루" : `${left}거래일`} 더 이어지면 ${DIRECTION[flip.direction]} 국면으로 바뀝니다.`
    : first;
  const side = sums.d5.value < 0 ? "sell" : "buy";
  const lead = sectors.lead[0];
  const sectorLine = `이번 5거래일 ${DIRECTION[side]}는 ${lead.sector}${josa(lead.sector, "이", "가")} 이끕니다(${eok(lead.d5)}).`
    + (sectors.counter ? ` 반대로 ${DIRECTION[side === "sell" ? "buy" : "sell"]}가 가장 큰 업종은 ${sectors.counter.sector}입니다(${eok(sectors.counter.d5)}).` : "");
  const streakLine = `3거래일 이상 연속 순매도한 종목이 ${streaks.sell_3plus}개, 연속 순매수는 ${streaks.buy_3plus}개입니다(시총 100억 이상 ${streaks.universe.toLocaleString("ko-KR")}종목 중).`;
  return [regimeLine, sectorLine, streakLine];
}

function syntheticBrief(investor, market) {
  const key = `${investor}|${market}`;
  const rand = random(`brief-${key}`);
  const base = REGIMES[key];
  const regime = { ...base, start: COLLECTED[COLLECTED.length - base.sessions] };
  const sums = SUMS[key];
  const names = [...SECTORS[market]].sort(() => rand() - 0.5);
  const side = sums.d5.value < 0 ? -1 : 1;
  const size = Math.abs(sums.d5.value);
  const sectors = key === "frgn|KOSPI"
    ? { lead: [{ sector: "전기·전자", d5: -6.8e11 }, { sector: "운송장비·부품", d5: -3.1e11 }, { sector: "화학", d5: -1.4e11 }],
      counter: { sector: "금융", d5: 1.2e11 } }
    : { lead: names.slice(0, 3).map((sector, i) => ({ sector, d5: Math.round(side * size * (0.42 - i * 0.12) / 1e8) * 1e8 })),
      counter: { sector: names[3], d5: Math.round(-side * size * 0.08 / 1e8) * 1e8 } };
  const universe = market === "KOSPI" ? 812 : 1600;
  const streaks = key === "frgn|KOSPI" ? { buy_3plus: 12, sell_3plus: 31, universe: 2412 }
    : { buy_3plus: Math.round(universe * (0.03 + rand() * 0.05)), sell_3plus: Math.round(universe * (0.03 + rand() * 0.05)), universe };
  const brief = {
    as_of: AS_OF, investor, market, regime, sums, sectors, streaks,
    data_state: { status: "confirmed", source: SOURCE, cadence: "매일 21시",
      sessions_1y: { expected: SESSIONS.length, collected: COLLECTED.length, missing: MISSING } },
    cumulative_1y: cumulative(investor),
    stocks: { universe: 300, cap_share: market === "KOSPI" ? 0.87 : 0.64, rows: stockRows(investor, market) },
  };
  return { ...brief, sentences: sentences(brief) };
}

const cache = new Map();
/** The brief the API would send for this investor and market. */
export function briefFor(investor, market) {
  const key = `${investor}_${market}`;
  if (!cache.has(key)) {
    const real = process.env.FLOWS_BRIEF_REAL && `${process.env.FLOWS_BRIEF_REAL}/${key}.json`;
    // A saved payload may be brief_json alone (without the two query fields the API adds).
    cache.set(key, real && existsSync(real)
      ? { investor, market, ...JSON.parse(readFileSync(real, "utf8")) }
      : syntheticBrief(investor, market));
  }
  return structuredClone(cache.get(key));
}

/** Whether a real payload backs this combination. */
export const isReal = (investor, market) =>
  Boolean(process.env.FLOWS_BRIEF_REAL && existsSync(`${process.env.FLOWS_BRIEF_REAL}/${investor}_${market}.json`));

/** /meta rows for every stock in any brief, so a table row resolves to its stock page. */
export function metaRows() {
  const seen = new Map();
  for (const investor of Object.keys(INVESTOR_NAME)) {
    for (const market of MARKETS) {
      for (const row of briefFor(investor, market).stocks.rows) {
        if (!seen.has(row.ticker)) seen.set(row.ticker, { meta_id: 20000 + seen.size, ticker: row.ticker, name: row.name, iso_code: "KR" });
      }
    }
  }
  return [...seen.values()];
}
