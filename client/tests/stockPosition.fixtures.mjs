// Synthetic GET /insight/stock-position/{ticker} answers for stockPosition.smoke.mjs, in the shape
// server/module/stock_position.py writes. Names, tickers and every number are made up; the sentences are the ones the
// server's position_sentence and flows_sentence give for these numbers.

export const AS_OF = "2026-12-17";

export const METHOD_NOTES = [
  "주가 위치는 수정주가로 잽니다. 액면분할·무상증자 같은 주식 수 변화를 오늘 원화 단위로 맞춘 값이고, 배당은 더하지 않습니다. 지금 가격만 종가입니다.",
  "창은 상장일(스팩 합병 종목은 합병 뒤)과 10년 전 가운데 늦은 날부터 기준일까지입니다. 창이 3년보다 짧으면 위치·중앙값·하위 5% 선을 내지 않고 고점 대비·52주 범위·1년 전 대비만 냅니다.",
  "10년 중 위치는 창 안 거래일 가운데 값이 오늘 이하인 날의 비율입니다. 1년 전 대비는 365일 전 그날, 거래가 없었으면 그 전 마지막 거래일 종가와 비교합니다.",
  "PER·PBR은 KRX가 매일 내는 값으로, 지난 결산 이익·순자산 기준입니다. 컨센서스 선행 이익은 쓰지 않습니다. 적자로 PER이 없던 날과 자본이 0 이하로 PBR이 없던 날은 분포에서 뺍니다. 남은 날이 최근 3년 거래일 수보다 적으면 위치를 내지 않습니다.",
  "외국인 지분율은 KRX가 거래일마다 내는 값(외국인 보유 수량 ÷ 상장주식수, 소수 둘째 자리)입니다. 1년 전 대비는 두 지분율의 차이(%p)입니다. 창 안의 모든 거래일을 받기 전에는 위치·중앙값·하위 5% 선을 내지 않습니다. 하루만 3%p 넘게 튀었다가 돌아온 값은 비교에서 뺍니다. 주식 분할·병합 첫날 지분율도 1%p 넘게 움직였으면 그날은 지분율을 내지 않습니다. 보유 수량이 아직 새 주식 수에 맞춰지지 않은 값이 나오는 일이 있기 때문입니다.",
  "수급은 한국 시장 투자자 수급 탭의 표와 같은 정의입니다. 수급이 기록된 날만 세고, 기록이 통째로 빠진 날은 건너뜁니다. 기록된 날 그 종목·투자자의 행이 없으면 0으로 셉니다. 20일 시총 대비는 20일 합을 마지막 기록일 시총으로 나눈 값입니다. 연속은 같은 방향이 이어진 기록일 수이고 260일에서 멈춥니다.",
  "1년 전 대비를 이익과 PER로 나눈 값은 (1 + 주가) = (1 + 주당 이익) × (1 + PER)로 셉니다. 이익은 KRX가 PER에 쓰는 지난 사업연도 주당 이익이라 대부분 5월 첫 거래일에 한 번 바뀝니다. 한쪽이라도 PER이 없거나 200을 넘거나 주당 이익이 50원보다 적으면 나누지 않습니다. 권리락·분할로 기준가가 바뀐 날 KRX가 주당 이익을 같은 비율로 고치지 않은 종목도 나누지 않습니다. 없던 이익 변화가 생기기 때문입니다.",
  "우선주와 스팩은 위치를 내지 않습니다. 수급은 '우선주'·'스팩' 꼬리표를 붙여 보입니다.",
];

const COMMON = {
  as_of: AS_OF,
  calculation_version: "kr_stock_position_v3",
  data_state: {
    status: "confirmed",
    source: "KRX",
    cadence: "매일 21시",
    fundamental_as_of: AS_OF,
    foreign_as_of: "2026-12-16",
    flows_as_of: AS_OF,
    flows_source: "KRX 투자자별 거래실적",
  },
  flows_missing: [],
  coverage: {
    listed: 1200, common: 1100, preferred: 60, spac: 40, short: 150, ten_years: 700, listing: 350, spac_merger: 50,
    per: { ok: 600, short: 100, loss: 380, no_book: 0, unpublished: 10, missing: 10 },
    pbr: { ok: 958, short: 120, loss: 0, no_book: 2, unpublished: 10, missing: 10 },
    foreign: { ok: 940, short: 150, collecting: 0, awaiting: 0, missing: 10 },
  },
  method: { notes: METHOD_NOTES },
};

const row = (investor, d1, d5, d20, pct20, streak) => ({
  investor, name: { frgn: "외국인", inst: "기관", indiv: "개인" }[investor], d1, d5, d20, pct20, streak,
});
const TEN_YEARS = { basis: "ten_years", origin: null, window_start: "2016-12-19", years: 10, sessions: 2450, short: false };
const HELD = { state: "ok", value: null, pctile: null, median: null, p05: null, days: 2449, year_ago_date: "2025-12-16", year_ago: null, chg_1y: null };
// (1 + 주당 이익) × (1 + PER) = 1 + 1년 전 대비
const SPLIT = { state: "ok", end: null, base_date: "2025-12-17", eps_chg: null, per_chg: null, per_now: null, per_then: null, sentence: null };
const ABSENT = { value: null, pctile: null, median: null, p05: null, days: null, dropped: null, short_reason: null };

/** The stocks of the run: meta id → the detail page's meta and the report. */
export const STOCKS = {
  // A large common stock with every position: 억 and 조 columns.
  7001: {
    meta: { ticker: "000010", name: "가나전자", market: "KOSPI" },
    report: {
      kind: "common", tag: null, status: "ok",
      sentence: "주가는 10년 중 상위 18%, PER은 10년 중앙값 11.2배보다 낮은 하위 18%입니다.",
      price: {
        close: 54300, ...TEN_YEARS, pctile: 82.4, median: 41250, p05: 30120, high: 61800, high_date: "2026-06-18",
        from_high: -0.121359, range52: 0.612, range52_low: 38200, range52_high: 61800, range52_since_origin: false,
        year_ago_date: "2025-12-17", year_ago: 40150, chg_1y: 0.352428,
      },
      split: {
        ...SPLIT, eps_chg: 0.5, per_chg: -0.098381, per_now: 9.8, per_then: 10.9,
        sentence: "주가가 이익이 는 만큼은 오르지 않았습니다.",
      },
      per: { state: "ok", value: 9.8, pctile: 18.2, median: 11.2, p05: 7.4, days: 2450, dropped: 0, short_reason: null },
      pbr: { state: "ok", value: 1.5, pctile: 61.0, median: 1.32, p05: 0.91, days: 2380, dropped: 70, short_reason: null },
      foreign: { ...HELD, value: 50.57, pctile: 17.6, median: 54.2, p05: 47.1, year_ago: 49.37, chg_1y: 1.2 },
      flows: {
        as_of: AS_OF, observed: 20,
        rows: [
          row("frgn", -3.12e10, -1.874e11, -1.43e12, -0.004213, -6),
          row("inst", 1.86e10, 5.12e10, 6.27e11, 0.001847, 3),
          row("indiv", 1.26e10, 1.362e11, 8.03e11, 0.002366, 2),
        ],
        sentence: "최근 20거래일 개인이 +8,030억(시총의 0.24%) 순매수, 외국인이 −1.4조(시총의 0.42%) 순매도했습니다. 외국인은 6거래일째 순매도 중입니다.",
      },
    },
  },
  // Listed in 2024: no position, still the distance from the high and the 1-year change. Flows under 1억 read in 만.
  7002: {
    meta: { ticker: "000020", name: "다라바이오", market: "KOSDAQ" },
    report: {
      kind: "common", tag: null, status: "ok",
      sentence: "상장한 지 3년이 안 돼 10년 중 위치를 내지 않습니다. 상장 이후 고점 대비 −30.2%, 1년 전 대비 +14.7%입니다.",
      price: {
        close: 12850, basis: "listing", origin: "2024-06-03", window_start: "2024-06-03", years: 2.54, sessions: 626,
        short: true, pctile: null, median: null, p05: null, high: 18400, high_date: "2025-03-12", from_high: -0.30163,
        range52: 0.402, range52_low: 9800, range52_high: 17390, range52_since_origin: false,
        year_ago_date: "2025-12-17", year_ago: 11200, chg_1y: 0.147321,
      },
      split: { ...SPLIT, state: "loss", end: "then" },
      per: { state: "short", value: 31.2, pctile: null, median: null, p05: null, days: 412, dropped: 214, short_reason: "listing" },
      pbr: { state: "short", value: 2.41, pctile: null, median: null, p05: null, days: 626, dropped: 0, short_reason: "listing" },
      foreign: { ...HELD, state: "short", value: 3.4, days: null, year_ago: 3.75, chg_1y: -0.35 },
      flows: {
        as_of: AS_OF, observed: 20,
        rows: [
          row("frgn", 2.3e6, -1.84e7, 4.12e7, 0.000316, 2),
          row("inst", 0, -2.6e6, -1.15e7, -0.000088, -3),
          row("indiv", -2.3e6, 2.1e7, -2.97e7, -0.000228, -1),
        ],
        sentence: "최근 20거래일 외국인이 +4,120만(시총의 0.03%) 순매수, 개인이 −2,970만(시총의 0.02%) 순매도했습니다. 기관은 3거래일째 순매도 중입니다.",
      },
    },
  },
  // Loss-making: no PER today, the PBR position leads. Flows between 1억 and 100억 read in 억 with one decimal.
  7003: {
    meta: { ticker: "000030", name: "마바소재", market: "KOSPI" },
    report: {
      kind: "common", tag: null, status: "ok",
      sentence: "주가는 10년 중 하위 13%, PBR은 10년 중앙값 0.86배보다 낮은 하위 3%입니다. 적자라 PER은 없습니다.",
      price: {
        close: 8420, ...TEN_YEARS, pctile: 12.6, median: 11850, p05: 7980, high: 21400, high_date: "2021-07-06",
        from_high: -0.606542, range52: 0.183, range52_low: 7610, range52_high: 12030, range52_since_origin: false,
        year_ago_date: "2025-12-17", year_ago: 10120, chg_1y: -0.167984,
      },
      per: { state: "loss", ...ABSENT },
      pbr: { state: "ok", value: 0.48, pctile: 3.1, median: 0.86, p05: 0.5, days: 2450, dropped: 0, short_reason: null },
      foreign: { ...HELD, state: "collecting", value: 8.02, days: null, year_ago_date: null },
      flows: {
        as_of: AS_OF, observed: 20,
        rows: [
          row("frgn", -1.2e8, -5.6e8, -3.44e9, -0.006104, -9),
          row("inst", 4e7, 1.1e8, 1.27e9, 0.002253, 1),
          row("indiv", 8.3e7, 4.3e8, 2.06e9, 0.003648, 2),
        ],
        sentence: "최근 20거래일 개인이 +20.6억(시총의 0.36%) 순매수, 외국인이 −34.4억(시총의 0.61%) 순매도했습니다. 외국인은 9거래일째 순매도 중입니다.",
      },
    },
  },
  // A SPAC: no position, the flows with their tag. Some investors did not trade at all.
  7004: {
    meta: { ticker: "000040", name: "사아제1호스팩", market: "KOSDAQ" },
    report: {
      kind: "spac", tag: "스팩", status: "excluded",
      sentence: "스팩은 합병 전까지 공모가 부근에 묶여 있어 위치를 내지 않습니다.",
      price: null, per: null, pbr: null,
      flows: {
        as_of: AS_OF, observed: 20,
        rows: [
          row("frgn", 0, 0, 0, 0, 0),
          row("inst", 0, 1e6, 1e6, 0.0001, 0),
          row("indiv", -1.1e6, -4.2e6, -9.8e6, -0.00098, -2),
        ],
        sentence: "최근 20거래일 기관이 +100만(시총의 0.01%) 순매수, 개인이 −980만(시총의 0.10%) 순매도했습니다.",
      },
    },
  },
  // A preferred share.
  7005: {
    meta: { ticker: "000015", name: "가나전자우", market: "KOSPI" },
    report: {
      kind: "preferred", tag: "우선주", status: "excluded",
      sentence: "우선주라 위치를 내지 않습니다. 이 카드는 국내 보통주만 계산합니다.",
      price: null, per: null, pbr: null,
      flows: {
        as_of: AS_OF, observed: 20,
        rows: [
          row("frgn", 3.1e8, 9.4e8, 4.71e9, 0.00412, 3),
          row("inst", -1.2e8, -2.2e8, -1.09e9, -0.000953, -2),
          row("indiv", -1.8e8, -7.1e8, -3.52e9, -0.003079, -3),
        ],
        sentence: "최근 20거래일 외국인이 +47.1억(시총의 0.41%) 순매수, 개인이 −35.2억(시총의 0.31%) 순매도했습니다. 외국인은 3거래일째 순매수 중입니다.",
      },
    },
  },
  // Not in the file (a ticker without a price on the as-of date).
  7006: { meta: { ticker: "000060", name: "아자정리", market: "KOSDAQ" }, report: { as_of: AS_OF, ticker: "000060", status: "unknown" } },
  // Listed four sessions ago: no 1-year change, no KRX ratios yet, 5- and 20-session sums over the four days.
  7007: {
    meta: { ticker: "000070", name: "자차신규", market: "KOSDAQ" },
    report: {
      kind: "common", tag: null, status: "ok",
      sentence: "상장한 지 3년이 안 돼 10년 중 위치를 내지 않습니다. 상장 이후 고점 대비 −8.1%입니다.",
      price: {
        close: 23900, basis: "listing", origin: "2026-12-14", window_start: "2026-12-14", years: 0.01, sessions: 4,
        short: true, pctile: null, median: null, p05: null, high: 26000, high_date: "2026-12-15", from_high: -0.080769,
        range52: 0.31, range52_low: 22950, range52_high: 26000, range52_since_origin: true,
        year_ago_date: null, year_ago: null, chg_1y: null,
      },
      per: { state: "unpublished", ...ABSENT },
      pbr: { state: "unpublished", ...ABSENT },
      flows: {
        as_of: AS_OF, observed: 4,
        rows: [
          row("frgn", 3.1e8, 1.42e9, 1.42e9, 0.0071, 4),
          row("inst", -1.2e8, -6.3e8, -6.3e8, -0.00315, -2),
          row("indiv", -1.9e8, -7.9e8, -7.9e8, -0.00397, -4),
        ],
        sentence: "상장 뒤 4거래일 외국인이 +14.2억(시총의 0.71%) 순매수, 개인이 −7.9억(시총의 0.40%) 순매도했습니다. 외국인은 4거래일째 순매수 중입니다.",
      },
    },
  },
};

/** The answer for a ticker: the report merged with the common block, like the API's `merge`. */
export function answerFor(ticker, { missing = [] } = {}) {
  const stock = Object.values(STOCKS).find((item) => item.meta.ticker === ticker);
  if (!stock) return { as_of: AS_OF, ticker, status: "unknown" };
  if (stock.report.status === "unknown") return structuredClone(stock.report);
  return structuredClone({ ...COMMON, flows_missing: missing, ticker, name: stock.meta.name, market: stock.meta.market, ...stock.report });
}
