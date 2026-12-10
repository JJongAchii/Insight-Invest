// 가상 응답 — /regime/base-rates·/regime/gauge·/regime/phase/performance (설계 2026-12-10 regime base rates §7).
// 숫자는 12-10 실데이터 계산의 모양을 따랐고, 표본 부족·지연·동률·입력 결측 같은 경우를 일부러 넣었다.

const line = (median, up, p10, p90, n) => ({ median, up, p10, p90, n });

function horizon(h, label, n, episodes, share, cond, all, diff, ci, verdict, insufficientShare = 0) {
  return { h, label, n, episodes, share, cond, all, diff, ci, insufficient_share: insufficientShare, verdict };
}

const KR_ALL = {
  20: line(0.0043, 0.5312, -0.0884, 0.0946, 9506),
  60: line(0.013041, 0.5481, -0.1374, 0.1702, 9466),
  120: line(0.019033, 0.5456, -0.1916, 0.2747, 9406),
  250: line(0.040089, 0.5823, -0.2547, 0.5045, 9276),
};

const krEpisodes = [
  ["1990-11-07", "1990-12-21", 32, 0.1213, 32],
  ["1992-07-01", "1992-08-24", 38, 0.5402, 38],
  ["1997-11-17", "1998-10-02", 201, 0.6611, 201],
  ["2000-09-18", "2001-04-17", 141, 0.3022, 141],
  ["2003-03-11", "2003-04-14", 21, 0.6534, 21],
  ["2008-10-08", "2009-03-31", 116, 0.4418, 116],
  ["2020-03-13", "2020-03-25", 9, 0.7341, 9],
  ["2022-09-26", "2022-10-14", 13, 0.2011, 13],
  ["2026-05-26", "2026-12-09", 148, null, 0],
].map(([start, end, days, median, n12], index, all) => ({
  start, end, days, median_12m: median, n_12m: n12, ongoing: index === all.length - 1,
}));

const krStates = [
  {
    key: "drawdown", name: "고점 대비", value_key: "drawdown", value: -0.422804, pctile: 3.72, since: "1990-11-07",
    bin: "le30", label: "−30% 이하", title: "고점 대비 −30% 이하",
    bins: [
      { bin: "le30", label: "−30% 이하", days: 919, share: 0.1003 },
      { bin: "30to20", label: "−30~−20%", days: 1268, share: 0.1384 },
      { bin: "20to10", label: "−20~−10%", days: 2161, share: 0.2359 },
      { bin: "10to5", label: "−10~−5%", days: 1497, share: 0.1634 },
      { bin: "within5", label: "−5% 이내", days: 3317, share: 0.362 },
    ],
    available: true, days: 919, share: 0.0965,
    horizons: [
      horizon(20, "1개월", 899, 9, 0.0946, line(0.00773, 0.5239, -0.129475, 0.161279, 899), KR_ALL[20], 0.00343, [-0.02609, 0.030916], "indistinct"),
      horizon(60, "3개월", 877, 9, 0.0926, line(0.035249, 0.5964, -0.219018, 0.321704, 877), KR_ALL[60], 0.022208, [-0.021212, 0.070615], "indistinct"),
      horizon(120, "6개월", 869, 8, 0.0924, line(0.112171, 0.6145, -0.258061, 0.565329, 869), KR_ALL[120], 0.093137, [-0.064324, 0.24964], "indistinct"),
      horizon(250, "12개월", 869, 8, 0.0937, line(0.345876, 0.7675, -0.220379, 1.481747, 869), KR_ALL[250], 0.305787, [0.033865, 0.459721], "higher"),
    ],
    episode_count: krEpisodes.length, episode_list: krEpisodes,
  },
  {
    key: "trend", name: "200일선", value_key: "trend_gap", value: -0.19244, pctile: 5.03, since: "1990-09-04",
    bin: "below", label: "아래", title: "200일선 아래",
    bins: [
      { bin: "below", label: "아래", days: 4035, share: 0.4326 },
      { bin: "above", label: "위", days: 5292, share: 0.5674 },
    ],
    available: true, days: 4035, share: 0.4236,
    horizons: [
      horizon(20, "1개월", 4015, 25, 0.4224, line(0.003995, 0.5313, -0.088556, 0.092337, 4015), KR_ALL[20], -0.000305, [-0.004685, 0.00519], "indistinct"),
      horizon(60, "3개월", 3993, 25, 0.4218, line(0.012197, 0.5502, -0.130806, 0.171061, 3993), KR_ALL[60], -0.000844, [-0.013263, 0.014381], "indistinct"),
      horizon(120, "6개월", 3991, 24, 0.4243, line(0.016893, 0.5385, -0.193386, 0.280386, 3991), KR_ALL[120], -0.002141, [-0.032566, 0.021429], "indistinct"),
      horizon(250, "12개월", 3991, 24, 0.4303, line(0.045352, 0.6179, -0.227121, 0.536173, 3991), KR_ALL[250], 0.005262, [-0.028267, 0.036375], "indistinct"),
    ],
    episode_count: 25, episode_list: null,
  },
  {
    key: "volatility", name: "20일 변동성", value_key: "volatility", value: 0.567144, pctile: 96.92, since: "1990-01-29",
    bin: "top5", label: "상위 5%", title: "20일 변동성 상위 5%",
    bins: [
      { bin: "low50", label: "하위 50%", days: 4339, share: 0.4817 },
      { bin: "50to80", label: "백분위 50~80%", days: 2851, share: 0.3165 },
      { bin: "80to95", label: "백분위 80~95%", days: 1326, share: 0.1472 },
      { bin: "top5", label: "상위 5%", days: 491, share: 0.0545 },
    ],
    available: true, days: 491, share: 0.0515,
    horizons: [
      horizon(20, "1개월", 471, 11, 0.0495, line(0.009495, 0.5393, -0.161203, 0.199304, 471), KR_ALL[20], 0.005195, [-0.032558, 0.036865], "indistinct"),
      horizon(60, "3개월", 460, 11, 0.0486, line(0.014991, 0.5326, -0.235641, 0.384743, 460), KR_ALL[60], 0.00195, [-0.116951, 0.072062], "indistinct"),
      horizon(120, "6개월", 407, 11, 0.0433, line(0.00599, 0.5111, -0.378271, 0.528558, 407), KR_ALL[120], -0.013044, [-0.160064, 0.249522], "indistinct"),
      horizon(250, "12개월", 351, 10, 0.0378, line(0.091264, 0.5783, -0.302831, 1.22052, 351), KR_ALL[250], 0.051175, [-0.18677, 0.488693], "indistinct"),
    ],
    episode_count: 3,
    episode_list: [
      { start: "1997-12-02", end: "1998-07-10", days: 141, median_12m: 0.4122, n_12m: 141, ongoing: false },
      { start: "2008-10-01", end: "2008-12-30", days: 60, median_12m: 0.4391, n_12m: 60, ongoing: false },
      { start: "2026-11-10", end: "2026-12-09", days: 21, median_12m: null, n_12m: 0, ongoing: true },
    ],
  },
  {
    key: "return20", name: "20일 수익률", value_key: "return20", value: -0.021297, pctile: 32.68, since: "1990-01-29",
    bin: "20to80", label: "백분위 20~80%", title: "20일 수익률 백분위 20~80%",
    bins: [
      { bin: "bottom5", label: "하위 5%", days: 452, share: 0.0502 },
      { bin: "5to20", label: "백분위 5~20%", days: 1349, share: 0.1498 },
      { bin: "20to80", label: "백분위 20~80%", days: 5883, share: 0.6532 },
      { bin: "80to95", label: "백분위 80~95%", days: 1323, share: 0.1469 },
      { bin: "top5", label: "상위 5%", days: 0, share: 0 },
    ],
    available: true, days: 5883, share: 0.6176,
    horizons: [
      horizon(20, "1개월", 5877, 1, 0.6182, line(0.003692, 0.5287, -0.067601, 0.073678, 5877), KR_ALL[20], -0.000608, [-0.002927, 0.001472], "indistinct"),
      horizon(60, "3개월", 5862, 1, 0.6193, line(0.012659, 0.5594, -0.1156, 0.14487, 5862), KR_ALL[60], -0.000382, [-0.006219, 0.004341], "indistinct"),
      horizon(120, "6개월", 5844, 1, 0.6213, line(0.015594, 0.5477, -0.141181, 0.244993, 5844), KR_ALL[120], -0.00344, [-0.01344, 0.007918], "indistinct"),
      horizon(250, "12개월", 5809, 1, 0.6262, line(0.039879, 0.5912, -0.212409, 0.403017, 5809), KR_ALL[250], -0.000211, [-0.0165, 0.018797], "indistinct"),
    ],
    episode_count: 1, episode_list: null,
  },
];

const US_ALL = {
  20: line(0.009946, 0.5873, -0.0571, 0.0712, 24832),
  60: line(0.024295, 0.6206, -0.0891, 0.1235, 24792),
  120: line(0.046553, 0.6435, -0.1301, 0.1912, 24732),
  250: line(0.095091, 0.6788, -0.1784, 0.3121, 24602),
};

const usStates = [
  {
    key: "drawdown", name: "고점 대비", value_key: "drawdown", value: -0.071858, pctile: 35.66, since: "1928-12-28",
    bin: "10to5", label: "−10~−5%", title: "고점 대비 −10~−5%", bins: [], available: true, days: 4285, share: 0.1724,
    horizons: [
      horizon(20, "1개월", 4270, 106, 0.172, line(0.011117, 0.6091, -0.049426, 0.05646, 4270), US_ALL[20], 0.00117, [-0.00214, 0.004029], "indistinct"),
      horizon(60, "3개월", 4268, 105, 0.1722, line(0.021244, 0.6029, -0.087633, 0.108979, 4268), US_ALL[60], -0.003051, [-0.013436, 0.006593], "indistinct"),
      horizon(120, "6개월", 4268, 105, 0.1726, line(0.029973, 0.597, -0.124605, 0.174533, 4268), US_ALL[120], -0.01658, [-0.034146, 0.002289], "indistinct"),
      horizon(250, "12개월", 4254, 104, 0.1729, line(0.084447, 0.6519, -0.159814, 0.27087, 4254), US_ALL[250], -0.010644, [-0.041963, 0.014156], "indistinct"),
    ],
    episode_count: 106, episode_list: null,
  },
  {
    key: "trend", name: "200일선", value_key: "trend_gap", value: -0.015445, pctile: 26.86, since: "1928-10-16",
    bin: "below", label: "아래", title: "200일선 아래", bins: [], available: true, days: 7884, share: 0.3172,
    horizons: [
      horizon(20, "1개월", 7872, 65, 0.317, line(0.00654, 0.5485, -0.073896, 0.072258, 7872), US_ALL[20], -0.003406, [-0.006367, -0.000559], "lower"),
      horizon(60, "3개월", 7872, 65, 0.3175, line(0.011482, 0.5432, -0.126085, 0.131698, 7872), US_ALL[60], -0.012813, [-0.022516, -0.002287], "lower"),
      horizon(120, "6개월", 7872, 65, 0.3183, line(0.024141, 0.555, -0.181031, 0.206082, 7872), US_ALL[120], -0.022412, [-0.044468, -0.003452], "lower"),
      horizon(250, "12개월", 7859, 64, 0.3194, line(0.101714, 0.6444, -0.263703, 0.339774, 7859), US_ALL[250], 0.006624, [-0.042174, 0.035593], "indistinct"),
    ],
    episode_count: 66, episode_list: null,
  },
  {
    // 표본 부족 칸을 보이려고 12개월만 다시 뽑은 회차의 14%가 조건 날 30일 미만이었다고 둔다(가상)
    key: "volatility", name: "20일 변동성", value_key: "volatility", value: 0.264828, pctile: 89.57, since: "1928-01-30",
    bin: "80to95", label: "백분위 80~95%", title: "20일 변동성 백분위 80~95%", bins: [], available: true, days: 2786, share: 0.1121,
    horizons: [
      horizon(20, "1개월", 2766, 42, 0.1114, line(0.014235, 0.5846, -0.077678, 0.081509, 2766), US_ALL[20], 0.004289, [-0.002284, 0.00989], "indistinct"),
      horizon(60, "3개월", 2763, 41, 0.1114, line(0.034242, 0.6374, -0.129157, 0.143709, 2763), US_ALL[60], 0.009946, [-0.005164, 0.022327], "indistinct"),
      horizon(120, "6개월", 2763, 41, 0.1117, line(0.060492, 0.624, -0.180407, 0.230383, 2763), US_ALL[120], 0.013939, [-0.029296, 0.046497], "indistinct"),
      horizon(250, "12개월", 2761, 40, 0.1122, line(0.120406, 0.6378, -0.31841, 0.344055, 2761), US_ALL[250], 0.025316, [-0.074272, 0.064128], "insufficient", 0.14),
    ],
    episode_count: 42, episode_list: null,
  },
  {
    key: "return20", name: "20일 수익률", value_key: "return20", value: -0.03879, pctile: 14.05, since: "1928-01-30",
    bin: "5to20", label: "백분위 5~20%", title: "20일 수익률 백분위 5~20%", bins: [], available: true, days: 3062, share: 0.1232,
    horizons: [
      horizon(20, "1개월", 3050, 117, 0.1228, line(0.013259, 0.5993, -0.068938, 0.073429, 3050), US_ALL[20], 0.003312, [-0.000197, 0.006697], "indistinct"),
      horizon(60, "3개월", 3045, 116, 0.1228, line(0.02496, 0.6161, -0.105585, 0.125611, 3045), US_ALL[60], 0.000665, [-0.008069, 0.008026], "indistinct"),
      horizon(120, "6개월", 3044, 116, 0.1231, line(0.044402, 0.6048, -0.171879, 0.209026, 3044), US_ALL[120], -0.002151, [-0.0211, 0.012966], "indistinct"),
      horizon(250, "12개월", 3031, 115, 0.1232, line(0.096876, 0.6552, -0.241101, 0.323654, 3031), US_ALL[250], 0.001785, [-0.026697, 0.023223], "indistinct"),
    ],
    episode_count: 117, episode_list: null,
  },
];

const TAIL = "과거 기준률이며 예측이나 매매 신호가 아닙니다.";

export function baseRatesReport() {
  return {
    as_of: "2026-12-09",
    calculation_version: "regime_base_rates_v1",
    horizons: [
      { h: 20, label: "1개월" }, { h: 60, label: "3개월" }, { h: 120, label: "6개월" }, { h: 250, label: "12개월" },
    ],
    method: {
      bootstrap_n: 500, seed: 11, level: 0.9, block_min: 20, min_resampled_days: 30, insufficient_share: 0.1,
      episode_gap: 60, episode_list_max: 15, share_cutoff: 0.3, min_history: 500,
    },
    markets: {
      kr: {
        market: "kr", name: "코스피", source: "KRX", as_of: "2026-12-09", start: "1990-01-03", n_days: 9526,
        missing_days: ["2026-07-28"], missing_checked: true,
        today: { close: 5260.88, high250: 9114.55, ma200: 6514.539, drawdown: -0.422804, trend_gap: -0.19244, volatility: 0.567144, return20: -0.021297 },
        states: krStates,
        sentences: [
          "코스피는 250일 고점보다 42.3% 낮고 200일선 아래입니다. 20일 변동성은 56.7%로 1990년 이후 상위 3%입니다.",
          "고점 대비 −30% 이하였던 날 12개월 뒤 중앙값은 +34.6%로 아무 날(+4.0%)보다 높았습니다(869일·8개 구간). 다만 하위 10%는 −22.0%였습니다.",
          "나머지 상태는 아무 날과 구별되지 않았습니다.",
        ],
        tail: TAIL,
      },
      us: {
        market: "us", name: "S&P 500", source: "S&P 500", as_of: "2026-12-08", start: "1927-12-30", n_days: 24852,
        missing_days: [], missing_checked: false,
        today: { close: 7257.08, high250: 7818.93, ma200: 7370.92, drawdown: -0.071858, trend_gap: -0.015445, volatility: 0.264828, return20: -0.03879 },
        states: usStates,
        sentences: [
          "S&P 500은 250일 고점보다 7.2% 낮고 200일선 아래입니다. 20일 변동성은 26.5%로 1928년 이후 상위 10%입니다.",
          "200일선 아래였던 날 6개월 뒤 중앙값은 +2.4%로 아무 날(+4.7%)보다 낮았습니다(7,872일·전체 날의 32%). 다만 하위 10%는 −18.1%였습니다.",
          "200일선 아래였던 날 3개월 뒤 중앙값은 +1.1%로 아무 날(+2.4%)보다 낮았습니다(7,872일·전체 날의 32%). 다만 하위 10%는 −12.6%였습니다.",
          "이 밖에 높음·낮음으로 판정된 칸 1개는 아래 상태별 표에 있습니다.",
          "나머지 상태는 아무 날과 구별되지 않았습니다.",
        ],
        tail: TAIL,
      },
    },
  };
}

const gaugeComponents = (staleVix) => [
  {
    name: "Yield curve (10Y-2Y)", value: 0.18, value_label: "10Y-2Y 금리차", unit: "%p",
    signal: "금리차의 역사적 백분위 (낮을수록 위험 점수 상승)", signal_value: 0.18, percentile: 22.5, score: 77.5,
    as_of: "2026-12-08", key: "yield_curve", cadence: "daily", signal_unit: "%p", history_start: "1980-01-02",
    n_obs: 11734, n_equal: 30, weight: 0.25, contribution: 19.38, stale: false, stale_by: null,
  },
  {
    name: "High yield credit", value: 3.63, value_label: "미국 HY OAS 관측값", unit: "%p",
    signal: "HYG-IEF 126거래일 상대수익 (낮을수록 위험 점수 상승)", signal_value: -0.003012, percentile: 30.9, score: 69.1,
    as_of: "2026-12-07", key: "hy_credit", cadence: "daily", signal_unit: "pct", history_start: "2008-07-01",
    n_obs: 4640, n_equal: 0, weight: 0.25, contribution: 17.28, stale: false, stale_by: null,
  },
  {
    name: "VIX", value: 23.26, value_label: "VIX 지수", unit: "pt",
    signal: "VIX 역사적 백분위 (높을수록 위험 점수 상승)", signal_value: 23.26, percentile: 77.1, score: 77.1,
    as_of: staleVix ? "2026-11-28" : "2026-12-07", key: "vix", cadence: "daily", signal_unit: "pt", history_start: "1990-01-02",
    n_obs: 9333, n_equal: 12, weight: 0.25, contribution: 19.28, stale: staleVix, stale_by: staleVix ? 12 : null,
  },
  {
    name: "Unemployment momentum", value: 0, value_label: "12개월 저점 대비 실업률 상승폭", unit: "%p",
    signal: "상승폭의 역사적 백분위 (높을수록 위험 점수 상승)", signal_value: 0, percentile: 0, score: 0,
    as_of: "2026-11-01", key: "unemployment", cadence: "monthly", signal_unit: "%p", history_start: "1980-12-01",
    n_obs: 551, n_equal: 227, weight: 0.25, contribution: 0, stale: false, stale_by: null,
  },
];

/** mode: normal · stale(VIX가 12일 늦음) · missing(VIX 값 없음 — 점수 없음). */
export function gaugeFixture(mode = "normal") {
  if (mode === "missing") {
    return {
      score: null, label: null, bands: [35, 65], missing: ["vix"], stale_count: 0, as_of: null, complete_as_of: null,
      calculated_at: "2026-12-10T09:12:33.123456+09:00", components: [],
    };
  }
  const stale = mode === "stale";
  return {
    score: 55.91, as_of: "2026-11-01", complete_as_of: "2026-11-01", calculated_at: "2026-12-10T09:12:33.123456+09:00",
    components: gaugeComponents(stale), label: "중립", bands: [35, 65], missing: [], stale_count: stale ? 1 : 0,
  };
}

export function phasePerformanceFixture() {
  const row = (ticker, mean, hit, n) => ({
    ticker, mean_monthly_ret: mean, ann_ret: ((1 + mean / 100) ** 12 - 1) * 100, hit_rate: hit, n_months: n,
  });
  return {
    phases: {
      Goldilocks: [row("SPY", 1.21, 66.4, 113), row("TLT", 0.18, 52.2, 113), row("KOSPI", 1.05, 58.1, 24)],
      Reflation: [row("SPY", 0.72, 61.0, 82), row("TLT", -0.21, 45.1, 82), row("KOSPI", 0.4, 51.2, 41)],
    },
    baseline: {
      SPY: { mean_monthly_ret: 0.88, ann_ret: 11.1, hit_rate: 63.2, n_months: 334 },
      TLT: { mean_monthly_ret: 0.21, ann_ret: 2.55, hit_rate: 53.0, n_months: 334 },
      KOSPI: { mean_monthly_ret: 0.62, ann_ret: 7.7, hit_rate: 54.4, n_months: 118 },
    },
    as_of: "2026-11-30",
  };
}
