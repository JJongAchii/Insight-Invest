// 조건부 기준률 화면 문구와 축(설계 2026-12-10 regime base rates §4.6) — 순수 함수.
// 입력은 GET /regime/base-rates의 시장 보고(markets.kr·markets.us)이고, 비율(0.346 = 34.6%)로 온다.

const MINUS = "−";
const DASH = "—";

const finite = (value) => typeof value === "number" && Number.isFinite(value);

/** 판정 → 기호와 글자(색만으로 구분하지 않는다). */
export const VERDICTS = {
  higher: { symbol: "▲", word: "높음" },
  lower: { symbol: "▼", word: "낮음" },
  indistinct: { symbol: "―", word: "구별 안 됨" },
  insufficient: { symbol: "", word: "표본 부족" },
};

export function verdictText(verdict) {
  const entry = VERDICTS[verdict];
  if (!entry) return DASH;
  return entry.symbol ? `${entry.symbol} ${entry.word}` : entry.word;
}

/** 비율 → 부호 붙은 퍼센트: 0.346 → "+34.6%", −0.22 → "−22.0%". */
export function signedPct(value, digits = 1) {
  if (!finite(value)) return DASH;
  const text = Math.abs(value * 100).toFixed(digits);
  if (Number(text) === 0) return `${text}%`;
  return `${value > 0 ? "+" : MINUS}${text}%`;
}

/** 비율 → 부호 없는 퍼센트: 0.567 → "56.7%". */
export function plainPct(value, digits = 1) {
  return finite(value) ? `${(value * 100).toFixed(digits)}%` : DASH;
}

/** 중앙값 차이(비율) → "%p": 0.306 → "+30.6%p". */
export function diffText(value) {
  const text = signedPct(value);
  return text === DASH ? DASH : `${text}p`;
}

/** 오른 비율 → 정수 퍼센트: 0.7675 → "77%". */
export function upText(value) {
  return finite(value) ? `${Math.round(value * 100)}%` : DASH;
}

/** 백분위(0~100) → "하위 4%"·"상위 3%"·"중간" — 화면 percentileText와 같은 규칙. */
export function percentileWords(pctile) {
  if (!finite(pctile)) return DASH;
  if (pctile < 50) return `하위 ${Math.max(1, Math.round(pctile))}%`;
  if (pctile > 50) return `상위 ${Math.max(1, Math.round(100 - pctile))}%`;
  return "중간";
}

function dateParts(iso) {
  const [year, month, day] = String(iso ?? "").slice(0, 10).split("-").map(Number);
  return year && month && day ? { year, month, day } : null;
}

/** "2026-12-09" → "12월 9일"(relativeTo와 같은 해) 또는 "2025년 12월 9일". withYear면 늘 해를 붙인다. */
export function dateText(iso, { relativeTo, withYear = false } = {}) {
  const parts = dateParts(iso);
  if (!parts) return DASH;
  const sameYear = !withYear && (!relativeTo || String(relativeTo).slice(0, 4) === String(iso).slice(0, 4));
  return `${sameYear ? "" : `${parts.year}년 `}${parts.month}월 ${parts.day}일`;
}

/** 지역 → 그 시장의 보고. 보고가 없거나 시장이 빠졌으면 null. */
export function marketOf(report, region) {
  const market = report?.markets?.[region === "kr" ? "kr" : "us"];
  return market && Array.isArray(market.states) ? market : null;
}

/** 기간 라벨 묶음: ["1개월","3개월","6개월"] → "1·3·6개월". */
export function joinHorizons(labels) {
  const list = labels.filter(Boolean);
  if (list.length === 0) return "";
  const numbers = list.map((label) => String(label).replace(/개월$/, ""));
  return list.every((label) => /개월$/.test(label)) ? `${numbers.join("·")}개월` : list.join("·");
}

function horizonLabels(market) {
  const first = market?.states?.find((state) => Array.isArray(state.horizons) && state.horizons.length);
  return (first?.horizons ?? []).map((horizon) => horizon.label);
}

/** 머리말 칩: "1990년 이후 9,526거래일" · "가격 지수(배당 제외)" · "1·3·6·12개월 뒤". */
export function headerChips(market) {
  if (!market) return [];
  const chips = [];
  if (market.start && finite(market.n_days)) {
    chips.push(`${market.start.slice(0, 4)}년 이후 ${market.n_days.toLocaleString("ko-KR")}거래일`);
  }
  chips.push("가격 지수(배당 제외)");
  const horizons = joinHorizons(horizonLabels(market));
  if (horizons) chips.push(`${horizons} 뒤`);
  return chips;
}

/** 데이터 상태의 기준: 코스피 "기준 12월 9일 종가", S&P 500 "기준 12월 8일(미국) 종가". */
export function asOfText(market, today) {
  if (!market?.as_of) return DASH;
  const day = dateText(market.as_of, { relativeTo: today });
  return market.market === "us" ? `기준 ${day}(미국) 종가` : `기준 ${day} 종가`;
}

const TILE_LABELS = { drawdown: "고점 대비", trend: "200일선 거리", volatility: "20일 변동성", return20: "20일 수익률" };
// 등락 값(고점 대비·20일 수익률)만 상승·하락 색이다. 변동성과 200일선 거리는 중립 잉크다(설계 §4.6).
const SIGNED_TONE = new Set(["drawdown", "return20"]);

/** 구간 부제: 200일선은 "200일선 아래", 나머지는 "구간 −30% 이하". */
export function binText(state) {
  if (!state?.label) return null;
  return state.key === "trend" ? state.title ?? `200일선 ${state.label}` : `구간 ${state.label}`;
}

/** 백분위 부제: "1990년 이후 상위 3%". */
export function sinceText(state) {
  if (!state?.since || !finite(state.pctile)) return null;
  return `${state.since.slice(0, 4)}년 이후 ${percentileWords(state.pctile)}`;
}

/** 상태 띠의 타일 하나 — label·value·tone·baselines(구간 이름, 백분위). */
export function tileOf(state) {
  const key = state?.key;
  const value = state?.value;
  const text = key === "volatility" ? plainPct(value) : signedPct(value);
  const tone = SIGNED_TONE.has(key) && finite(value) && value !== 0 ? (value > 0 ? "gain" : "loss") : "neutral";
  const baselines = [binText(state), sinceText(state)].filter(Boolean);
  return {
    label: TILE_LABELS[key] ?? state?.name ?? DASH,
    value: text,
    tone,
    baselines: state?.available === false ? ["이력이 짧아 오늘 구간을 정하지 못했습니다"] : baselines,
  };
}

function range(values, format) {
  const list = values.filter(finite);
  if (list.length === 0) return DASH;
  const lo = Math.min(...list);
  const hi = Math.max(...list);
  return lo === hi ? format(lo) : `${format(lo)}~${format(hi)}`;
}

const count = (value) => value.toLocaleString("ko-KR");
const shareMode = (horizon) => finite(horizon?.share) && horizon.share >= 0.3;

/** 기간 하나의 표본: "869일 · 8개 구간" — 조건 날이 전체 날의 30% 이상이면 "7,872일 · 전체 날의 32%". */
export function horizonSample(horizon) {
  if (!horizon || !finite(horizon.n)) return DASH;
  return shareMode(horizon)
    ? `${count(horizon.n)}일 · 전체 날의 ${Math.round(horizon.share * 100)}%`
    : `${count(horizon.n)}일 · ${count(horizon.episodes ?? 0)}개 구간`;
}

/** 카드 머리의 표본 줄 — 기간마다 끝의 날이 빠져 수가 조금씩 달라 범위로 쓴다: "869~899일 · 8~9개 구간". */
export function sampleLine(state) {
  const horizons = Array.isArray(state?.horizons) ? state.horizons : [];
  if (horizons.length === 0) return "표본 없음";
  const days = `${range(horizons.map((horizon) => horizon.n), count)}일`;
  if (horizons.every(shareMode)) {
    return `${days} · 전체 날의 ${range(horizons.map((horizon) => Math.round(horizon.share * 100)), String)}%`;
  }
  return `${days} · ${range(horizons.map((horizon) => horizon.episodes), count)}개 구간`;
}

const COUNT_WORDS = { 1: "한", 2: "두", 3: "세", 4: "네", 5: "다섯" };

/** 그림의 결론 제목 — 판정만 옮긴다(원인 해석 없음). */
export function conclusion(state) {
  const horizons = Array.isArray(state?.horizons) ? state.horizons : [];
  if (horizons.length === 0) return "이력이 짧아 견줄 수 없습니다";
  const of = (verdict) => horizons.filter((horizon) => horizon.verdict === verdict).map((horizon) => horizon.label);
  const higher = joinHorizons(of("higher"));
  const lower = joinHorizons(of("lower"));
  const thin = of("insufficient").length;
  const every = COUNT_WORDS[horizons.length] ?? `${horizons.length}개`;
  if (higher && lower) return `${higher} 뒤는 아무 날보다 높았고, ${lower} 뒤는 낮았습니다`;
  if (higher) return `${higher} 뒤가 아무 날보다 높았습니다`;
  if (lower) return `${lower} 뒤가 아무 날보다 낮았습니다`;
  if (thin === horizons.length) return `${every} 기간 모두 표본이 부족했습니다`;
  if (thin > 0) return `${every} 기간 모두 아무 날과 구별되지 않았거나 표본이 부족했습니다`;
  return `${every} 기간 모두 아무 날과 구별되지 않았습니다`;
}

function niceStep(raw) {
  if (!(raw > 0)) return 0.1;
  const power = 10 ** Math.floor(Math.log10(raw));
  const fraction = raw / power;
  const nice = fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 2.5 ? 2.5 : fraction <= 5 ? 5 : 10;
  return nice * power;
}

const tidy = (value) => Number(value.toFixed(10));

/**
 * 카드 안에서 공유하는 가로축 — 모든 기간의 하위 10%·상위 10%와 0을 담는다. {lo, hi, ticks}(비율).
 * 눈금은 4칸 안팎의 깔끔한 간격(1·2·2.5·5 × 10^k)이다.
 */
export function axisScale(state) {
  const values = [0];
  for (const horizon of state?.horizons ?? []) {
    for (const line of [horizon.cond, horizon.all]) {
      if (finite(line?.p10)) values.push(line.p10);
      if (finite(line?.p90)) values.push(line.p90);
    }
  }
  let lo = Math.min(...values);
  let hi = Math.max(...values);
  if (lo === hi) {
    lo -= 0.05;
    hi += 0.05;
  }
  const step = niceStep((hi - lo) / 4);
  const first = tidy(Math.floor(lo / step) * step);
  const last = tidy(Math.ceil(hi / step) * step);
  const ticks = [];
  for (let tick = first; tick <= last + step / 2; tick = tidy(tick + step)) ticks.push(tick);
  return { lo: first, hi: last, ticks };
}

/** 축 위 위치(0~100%). */
export function position(value, scale) {
  if (!finite(value) || !scale || scale.hi === scale.lo) return null;
  return ((value - scale.lo) / (scale.hi - scale.lo)) * 100;
}

/** 눈금 글자: 0.4 → "+40%", 0 → "0%", −0.05 → "−5%", 0.025 → "+2.5%". */
export function tickText(value) {
  const pct = tidy(value * 100);
  const text = Number.isInteger(pct) ? String(Math.abs(pct)) : Math.abs(pct).toFixed(1);
  if (pct === 0) return "0%";
  return `${pct > 0 ? "+" : MINUS}${text}%`;
}

/** 점 하나의 읽을거리(툴팁·초점 이름): 값이 앞, 이름이 뒤. */
export function lineReadout(line) {
  return {
    median: signedPct(line?.median),
    up: upText(line?.up),
    spread: `${signedPct(line?.p10)} ~ ${signedPct(line?.p90)}`,
    n: finite(line?.n) ? `${count(line.n)}일` : DASH,
  };
}

/** 줄 하나의 접근 이름: "12개월 뒤 · 같은 상태였던 날: 중앙값 +34.6%, 오른 비율 77%, 하위 10%~상위 10% −22.0% ~ +148.2%, 869일". */
export function lineLabel(horizon, which) {
  const line = which === "cond" ? horizon?.cond : horizon?.all;
  const readout = lineReadout(line);
  const name = which === "cond" ? "같은 상태였던 날" : "아무 날";
  return `${horizon?.label ?? DASH} 뒤 · ${name}: 중앙값 ${readout.median}, 오른 비율 ${readout.up}, 하위 10%~상위 10% ${readout.spread}, ${readout.n}`;
}

/** 구간 목록의 행 — 기간·날 수·12개월 뒤 중앙값(진행 중이면 표시). 목록이 없으면 []. */
export function episodeRows(state) {
  const list = Array.isArray(state?.episode_list) ? state.episode_list : [];
  return list.map((episode) => ({
    key: episode.start,
    period: `${dateText(episode.start, { withYear: true })}~${dateText(episode.end, { withYear: true })}`,
    // 좁은 폭에서 날짜 중간이 아니라 '~' 뒤에서 줄을 바꾸도록 두 끝을 따로도 준다
    from: dateText(episode.start, { withYear: true }),
    to: dateText(episode.end, { withYear: true }),
    days: `${count(episode.days)}일`,
    median: signedPct(episode.median_12m),
    tone: finite(episode.median_12m) && episode.median_12m !== 0 ? (episode.median_12m > 0 ? "gain" : "loss") : "neutral",
    // 12개월이 지나지 않은 날은 빠진다 — 그 구간의 일부 날만으로 낸 중앙값이면 몇 날로 냈는지 적는다
    note: !finite(episode.median_12m)
      ? "아직 12개월이 지나지 않았습니다"
      : episode.n_12m < episode.days
        ? `${count(episode.n_12m)}일로 계산`
        : null,
    ongoing: Boolean(episode.ongoing),
  }));
}

/**
 * 커버리지 한 줄의 조각(CoverageLine에 넘긴다): label "코스피 1990년 1월 3일~2026년 12월 9일", covered 9526, unit "거래일",
 * extra "빠진 거래일 1일(2026년 7월 28일) 건너뜀 · 부트스트랩 500회". method는 보고의 method다.
 */
export function coverageParts(market, method) {
  if (!market || !finite(market.n_days)) return null;
  const period = `${dateText(market.start, { withYear: true })}~${dateText(market.as_of, { withYear: true })}`;
  const missing = Array.isArray(market.missing_days) ? market.missing_days : [];
  const gap = market.missing_checked === false
    ? "빠진 거래일 점검 안 함(같은 원천의 대조 지수 없음)"
    : missing.length
      ? `빠진 거래일 ${missing.length}일(${missing.map((day) => dateText(day, { withYear: true })).join(", ")}) 건너뜀`
      : "빠진 거래일 없음";
  const runs = finite(method?.bootstrap_n) ? ` · 부트스트랩 ${count(method.bootstrap_n)}회` : "";
  return { label: `${market.name} ${period}`, covered: market.n_days, unit: "거래일", extra: `${gap}${runs}` };
}

/** 데이터 상태에 보일 빠진 거래일: ["7월 28일"](기준일과 같은 해면 해를 뺀다). */
export function missingDays(market) {
  const missing = Array.isArray(market?.missing_days) ? market.missing_days : [];
  return missing.map((day) => dateText(day, { relativeTo: market.as_of }));
}

/** 월말 기준일 → "11월 말까지"(today와 해가 다르면 "2025년 11월 말까지"). 국면별 자산 반응의 자료 끝을 쓴다. */
export function monthEndText(iso, today) {
  const parts = dateParts(iso);
  if (!parts) return DASH;
  const sameYear = !today || String(today).slice(0, 4) === String(iso).slice(0, 4);
  return `${sameYear ? "" : `${parts.year}년 `}${parts.month}월 말까지`;
}
