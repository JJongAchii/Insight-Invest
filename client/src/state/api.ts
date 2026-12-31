import { createApi, fetchBaseQuery } from "@reduxjs/toolkit/query/react";
import type { ReadingLibraryResponse } from "@/lib/readingLibrary";

export interface DeskArticle {
  id: string;
  origin?: "desk" | "reporter";
  kind: "move" | "filing" | "news";
  status: "unconfirmed" | "analysis" | "reported";
  headline: string;
  fact: string;
  interpretation: string;
  watch: string;
  published_at: string;
  observed_at: string | null;
  observation: string;
  sources: { title: string; publisher: string; url: string; published_at: string; license_url?: string | null; license_name?: string | null }[];
  followups?: DeskArticle["sources"];
}

export interface DeskBrief {
  id: string;
  kind: "am" | "pm";
  published_at: string;
  as_of: string;
  body: string;
}

export interface DeskLead {
  phase: "intraday" | "close";
  trade_date: string;
  as_of: string;
  cutoff: string;
  close_at: string;
  published_at: string;
  headline: string;
  reading: { text: string; sources: DeskArticle["sources"] };
  qualification: { text: string; sources: DeskArticle["sources"] };
  watch: string;
  comparison?: { index: string; previous_points: number; current_points: number; share_pct: number } | null;
}

export interface MapStock {
  ticker: string;
  name: string;
  sector: string;
  chg_pct: number;
  value: number;
  contrib_pp?: number;
  multiple?: number;
  market?: string;
}

export interface MapMarket {
  approx_chg_pct: number;
  /** 기여 절댓값 합 가운데 상위 10종목의 비중(0~1). */
  top10_share: number | null;
  breadth: {
    up: number; down: number; flat: number; median: number; up10: number; down10: number;
    limit_up: MapStock[]; limit_down: MapStock[];
  };
  contributors: { up: MapStock[]; down: MapStock[] };
  sectors: { sector: string; contrib_pp: number; median: number; n: number }[];
}

/** 장중 시장 지도 — KRX 같은 시각 스냅샷으로 계산, 모델 없음(스펙 2026-11-27 §5). */
export interface MarketMap {
  state: "latest" | "delayed" | "closed" | "previous" | "awaiting" | "unavailable";
  trade_date?: string;
  observed_at?: string;
  indices?: Record<"KOSPI" | "KOSDAQ", { level: number | null; chg_pct: number | null }>;
  markets?: Record<"KOSPI" | "KOSDAQ", MapMarket>;
  value_spikes?: MapStock[];
  value_spikes_state?: "ready" | "unavailable";
  groups?: { id: string; name: string; direction: "up" | "down"; members: { ticker: string; name: string; chg_pct: number }[] }[];
}

export type EvidenceLabel = "데이터" | "보도" | "해석";

export interface DeskNote {
  id: string;
  kind: "scheduled" | "urgent";
  slot: "open" | "morning" | "afternoon" | "preclose" | "close" | null;
  trigger: { kind: string; title?: string } | null;
  observed_at: string;
  published_at: string;
  headline: string;
  drivers: { text: string; label: EvidenceLabel; sources: DeskArticle["sources"] }[];
  stocks: { name: string; ticker: string | null; chg_pct: number | null; reason: string; label: EvidenceLabel; sources: DeskArticle["sources"] }[];
  since_last: string;
  watch: string[];
  sources: DeskArticle["sources"];
}

export interface SinceNote {
  from: string;
  to: string;
  indices: Record<string, { from: number; to: number; delta: number }>;
  new_limit_up: { ticker: string; name: string }[];
  new_limit_down: { ticker: string; name: string }[];
  new_leaders: { ticker: string; name: string }[];
  new_spikes: { ticker: string; name: string }[];
}

export interface MarketDeskResponse {
  state: "ready" | "awaiting" | "stale" | "unavailable";
  map: MarketMap;
  notes: DeskNote[];
  since_note: SinceNote | null;
  lead?: DeskLead | null;
  today: string;
  session: {
    observed_at: string;
    headline: string;
    market: string;
    sectors: string;
    watch: string;
  } | null;
  session_state: "latest" | "delayed" | "previous" | "awaiting" | "unavailable";
  policy_coverage: { headline: string; source: DeskArticle["sources"][number] }[];
  board: {
    checked_at: string;
    monitoring: boolean;
    market_at: string | null;
    filings_at: string | null;
    issues: DeskArticle[];
    briefings: DeskBrief[];
    market_reports?: DeskArticle["sources"];
  } | null;
}

/** 편집팀이 원문을 확인해 발행한 뉴스 한 건. 지수·업종 변동 해설은 포함하지 않는다. */
export interface DeskNewsItem {
  id: string;
  kind: "news" | "filing";
  origin: "desk" | "reporter";
  status: DeskArticle["status"];
  /** 편집기가 쓴 제목. 목록에는 title(원문 기사 제목)을 쓴다. */
  headline: string;
  /** 원문 기사 제목. 쓸 만한 원문 제목이 없으면 편집기 제목에서 언론사 표기를 뺀 것. */
  title: string;
  publisher: string | null;
  published_at: string;
  category: string | null;
  priority: "major" | "urgent" | null;
  update: boolean;
  attribution: string | null;
  summary: string;
  significance: string;
  change: string;
  interpretation: string;
  watch: string;
  /** 구조화하지 못한 발행 원문. 있으면 summary 대신 그대로 보여준다. */
  body: string | null;
  sources: DeskArticle["sources"];
  followups: DeskArticle["sources"];
  licenses: { url: string; name: string }[];
}

export interface DeskNewsStatus {
  unseen: number;
  latest_at: string | null;
  seen_through: string | null;
}

export interface DeskNewsResponse {
  state: "ready" | "awaiting" | "stale";
  checked_at: string | null;
  items: DeskNewsItem[];
  /** stopped: 거래일에 30분 넘게 기업 공시를 받지 못했다. */
  filings: { stopped: boolean; last_success: string | null };
  seen_through: string | null;
  unseen: number;
}

/** 기술 블로그·커뮤니티 글 한 건. 제목과 설명은 피드의 원문 그대로다. */
export interface TechPost {
  source: string;
  title: string;
  summary: string;
  url: string;
  published_at: string;
  /** 피드에서 받은 시각. 목록의 순서와 새 글은 이 시각으로 정한다. */
  received_at: string;
}

export interface TechFeedResponse {
  state: "ready" | "awaiting" | "stale";
  checked_at: string | null;
  items: TechPost[];
  /** stopped: 다른 소스는 받아지는데 하루 넘게 받지 못한 소스. */
  sources: { id: string; publisher: string; last_success: string | null; stopped: boolean }[];
  seen_through: string | null;
}


// Types for price/stock search operations
export interface StockMetrics {
  ytd_return: number | null;
  return_1y: number | null;
  return_3m: number | null;
  volatility: number | null;
  sharpe: number | null;
  mdd: number | null;
}

export interface PricePoint {
  trade_date: string;
  /** Canonical series value for display; use this instead of the compatibility adj_close alias. */
  value?: number | null;
  adj_close: number | null;
  gross_return: number | null;
}

export interface PriceSeriesContract {
  series_type: "raw_close" | "split_adjusted_price" | "krx_reference_price_adjusted" | "total_return_index";
  label: "Raw Price" | "Adjusted Price" | "KRX Adjusted Price" | "Total Return";
  return_basis: string;
  capital_actions: string;
  cash_distributions: "included" | "excluded" | "implicit_in_reference_price";
  calculation_version: string;
  warning: string | null;
}

export interface StockMeta {
  meta_id: number;
  ticker: string;
  name: string | null;
  sector: string | null;
  iso_code: string;
  marketcap: number | null;
}

export interface PriceHistoryResponse {
  prices: PricePoint[];
  meta: StockMeta;
  series_contract?: PriceSeriesContract;
}

export interface PriceSummaryFlows {
  /** 20-day cumulative foreign net buying, KRW. */
  frgn_net_20d: number;
  /** 20-day cumulative institution net buying, KRW. */
  inst_net_20d: number;
}

export interface PriceSummaryResponse {
  meta_id: number;
  ticker: string;
  name: string | null;
  metrics: StockMetrics;
  latest_price: number | null;
  latest_date: string | null;
  /** Latest daily traded value, KRW (KR only). */
  value: number | null;
  /** Market cap, KRW (KR only). */
  mktcap: number | null;
  per: number | null;
  pbr: number | null;
  /** Dividend yield, %. */
  div: number | null;
  flows_recent: PriceSummaryFlows | null;
  series_contract?: PriceSeriesContract;
  valuation?: {
    status: "ok" | "unavailable" | "not_applicable";
    as_of: string | null;
    price_as_of: string | null;
    fundamental_as_of: string | null;
    source: string;
    calculation_version: string;
    per_status: string;
    pbr_status: string;
    dividend_yield_status: string;
    missing_reasons: string[];
    inputs: Record<string, number | null> | null;
    checks: Record<string, number | null> | null;
  } | null;
}

export interface SparklineResponse {
  sparklines: Record<string, number[]>;
}

// Types for stock detail / watchlist operations
export interface StockDetailMeta {
  meta_id: number;
  ticker: string;
  name: string | null;
  sector: string | null;
  iso_code: string;
  security_type: string | null;
  security_subtype?: string | null;
  marketcap: number | null;
  marketcap_source?: string | null;
  marketcap_as_of?: string | null;
  shares_outstanding?: number | null;
  weighted_shares_outstanding?: number | null;
  fund_size?: number | null;
  fund_size_source?: string | null;
  fund_size_as_of?: string | null;
  reference_as_of?: string | null;
}

/** Current holding attached to a stock detail response (null when not held). */
export interface StockHolding {
  shares: number;
  avg_cost: number;
  currency: string;
  latest_price?: number | null;
  market_value_native?: number;
  cost_value_native?: number;
  unrealized_pnl_native?: number;
  /** Fraction, e.g. 0.12 = +12%. */
  unrealized_pnl_pct?: number | null;
}

export interface StockDetailResponse {
  meta: StockDetailMeta;
  summary: PriceSummaryResponse;
  in_watchlist: boolean;
  /** Current position for this stock, or null when not held. */
  holding: StockHolding | null;
}

export interface StockFundamentalFact {
  key: "revenue" | "net_income" | "assets" | "equity" | "operating_cash_flow";
  value: number;
  yoy_pct: number | null;
  period: string;
  filed: string;
  unit: string;
  tag: string;
}

export interface StockFundamentalsResponse {
  available: boolean;
  ticker?: string;
  cik?: number;
  as_of?: string;
  facts?: StockFundamentalFact[];
  note: string;
}

export interface WatchlistItem {
  meta_id: number;
  ticker: string;
  name: string | null;
  iso_code: string;
  security_type: string | null;
  added_at: string | null;
  note: string | null;
  thesis: string | null;
  catalyst: string | null;
  invalidation: string | null;
  review_date: string | null;
  latest_price: number | null;
  previous_price: number | null;
  chg_pct: number | null;
  price_as_of: string | null;
  frgn_net_20d: number | null;
  inst_net_20d: number | null;
  alerts_enabled: boolean;
  alert_price_above: number | null;
  alert_price_below: number | null;
  alert_change_pct: number | null;
}

export interface WatchlistResponse {
  items: WatchlistItem[];
}

export interface WatchlistMutationResponse {
  count: number;
}

export interface UpdateWatchlistPayload {
  meta_id: number;
  note?: string;
  thesis?: string;
  catalyst?: string;
  invalidation?: string;
  review_date?: string | null;
  alerts_enabled?: boolean;
  alert_price_above?: number | null;
  alert_price_below?: number | null;
  alert_change_pct?: number | null;
}

// Types for holdings (real positions) operations
export interface HoldingPosition {
  meta_id: number;
  ticker: string;
  name: string | null;
  iso_code: string;
  security_type: string | null;
  sector: string | null;
  shares: number;
  avg_cost: number;
  currency: string;
  latest_price: number | null;
  /** Day change, %. */
  day_chg_pct: number | null;
  market_value_native: number | null;
  cost_value_native: number;
  unrealized_pnl_native: number | null;
  /** Fraction, e.g. 0.12 = +12%. */
  unrealized_pnl_pct: number | null;
  market_value_krw: number | null;
  /** Fraction of total portfolio value (0..1). */
  weight: number | null;
  /** Optional target within invested assets, fraction (0..1). */
  target_weight: number | null;
  /** Actual minus target, percentage points. */
  drift_pp: number | null;
  thesis: string;
  invalidation: string;
  review_date: string | null;
}

export interface HoldingsSectorAlloc {
  sector: string;
  /** Fraction (0..1). */
  weight: number;
}

export interface HoldingsMarketAlloc {
  label: string;
  /** Fraction (0..1). */
  weight: number;
}

export interface HoldingsSummary {
  total_value_krw: number;
  total_cost_krw: number;
  total_pnl_krw: number;
  /** Fraction, e.g. 0.12 = +12%. */
  total_pnl_pct: number | null;
  day_pnl_krw: number;
  n_positions: number;
  priced_positions: number;
  unpriced_positions: number;
  valuation_complete: boolean;
  sector_alloc: HoldingsSectorAlloc[];
  market_alloc: HoldingsMarketAlloc[];
  asset_alloc: HoldingsMarketAlloc[];
  /** Largest single-position weight, fraction (0..1). */
  top_weight: number | null;
  /** Sum of the three largest priced positions, fraction (0..1). */
  top3_weight: number | null;
  /** Herfindahl index Σ(weight²), 0..1. */
  hhi: number | null;
  /** 1 / HHI; equally weighted equivalent number of positions. */
  effective_positions: number | null;
  /** Sum of configured target weights; null when no targets are set. */
  target_total: number | null;
}

export interface HoldingsResponse {
  positions: HoldingPosition[];
  summary: HoldingsSummary;
}

export type LedgerEventType = "BUY" | "SELL" | "DEPOSIT" | "WITHDRAW" | "DIVIDEND" | "FEE" | "FX";

export interface LedgerEvent {
  event_id: string;
  occurred_at: string;
  created_at: string;
  event_type: LedgerEventType;
  meta_id: number | null;
  ticker: string | null;
  name: string | null;
  shares: number | null;
  price: number | null;
  currency: "KRW" | "USD";
  amount: number | null;
  fees: number;
  counter_currency: "KRW" | "USD" | null;
  counter_amount: number | null;
  realized_pnl_native: number | null;
  note: string;
}

export interface LedgerSummary {
  events_count: number;
  started_at: string | null;
  cash_balances: Record<string, number>;
  cash_value_krw: number | null;
  realized_pnl: Record<string, number>;
  opening_positions: number;
  twr: number | null;
  twr_as_of: string | null;
  twr_periods: number;
  twr_note: string;
  cost_basis: string;
}

export interface PortfolioLedgerResponse {
  events: LedgerEvent[];
  summary: LedgerSummary;
}

export interface AddLedgerEventPayload {
  idempotency_key: string;
  event_type: LedgerEventType;
  occurred_at: string;
  meta_id?: number;
  shares?: number;
  price?: number;
  currency: "KRW" | "USD";
  amount?: number;
  fees?: number;
  counter_currency?: "KRW" | "USD";
  counter_amount?: number;
  note?: string;
  thesis?: string;
  invalidation?: string;
  review_date?: string;
}

export interface AddHoldingPayload {
  meta_id: number;
  shares: number;
  avg_cost: number;
  currency?: string;
  note?: string;
  target_weight?: number | null;
  thesis?: string;
  invalidation?: string;
  review_date?: string | null;
}

export interface UpdateHoldingMetadataPayload {
  meta_id: number;
  note?: string;
  target_weight?: number | null;
  thesis: string;
  invalidation: string;
  review_date?: string | null;
}

export interface HoldingMutationResponse {
  n_positions: number;
}

// Types for the portfolio risk card (GET /holdings/risk)
export interface RiskScenario {
  key: string;
  label: string;
  ret_pct: number | null;
  start: string | null;
  end: string | null;
  note: string | null;
}

export interface RiskWarning {
  kind: string;
  ticker: string | null;
  detail: string;
}

export interface RiskCorr {
  tickers: string[];
  names: string[];
  values: (number | null)[][];
}

export interface RiskContribution {
  ticker: string;
  name: string;
  /** Current portfolio weight, fraction. */
  weight: number;
  /** Standalone annualized volatility, %. */
  asset_ann_vol: number;
  /** Component variance divided by portfolio variance, fraction. */
  risk_share: number;
  /** Contribution to annualized portfolio volatility, percentage points. */
  risk_contribution_pct: number;
}

export interface HoldingsRiskResponse {
  empty?: boolean;
  reason?: string;
  insufficient?: boolean;
  overlap_days?: number;
  ann_vol?: number | null;
  max_drawdown?: number | null;
  mdd_from?: string;
  mdd_to?: string;
  avg_pair_corr?: number | null;
  diversification_ratio?: number | null;
  risk_contributions?: RiskContribution[];
  corr?: RiskCorr | null;
  scenarios?: RiskScenario[];
  warnings?: RiskWarning[];
  coverage?: {
    n_assets: number;
    total_assets: number;
    weight: number;
  };
  basis?: {
    n_assets: number;
    total_assets: number;
    coverage_weight: number;
    weights_as_of: string;
    overlap_days: number;
    window: { start: string; end: string };
    return_basis: "split_adjusted_price_return_ex_cash_distributions_krw";
  };
}

// Types for the home decision overview (GET /overview)
export type OverviewTone = "risk_on" | "risk_off" | "mixed";
export type EvidenceTone = "positive" | "negative" | "neutral";
export type DataHealthLevel = "ok" | "warn" | "error" | "unknown";

export interface OverviewEvidence {
  key: string;
  tone: EvidenceTone;
  title: string;
  detail: string;
  as_of: string | null;
  link: string;
  changed: boolean;
}

export interface DataHealthItem {
  dataset: string;
  label: string;
  level: DataHealthLevel;
  as_of: string | null;
  age_days: number | null;
  market_sessions_old: number | null;
  detail: string;
  built_at: string | null;
  row_count: number | null;
  message: string | null;
  build_version: string | null;
  expected_lag_sessions: number;
  /** 홈 요약에도 나오는 핵심 산출물인가(전체 표에서만 옴). */
  core?: boolean;
  /** 허용 경과의 단위 — 월간 자료는 일수로 센다. */
  lag_unit?: "sessions" | "days";
}

export interface DataStatusOrphan {
  dataset: string;
  as_of: string | null;
  built_at: string | null;
  detail: string;
}

/** 앱 산출물 전체의 신선도. orphans는 상태표에만 남고 더 이상 갱신되지 않는 행이다. */
export interface DataStatusResponse {
  rows: DataHealthItem[];
  orphans: DataStatusOrphan[];
}

export interface LakeStatusDataset {
  dataset: string;
  label: string;
  group: string;
  published_at: string | null;
  date_label: string | null;
  as_of: string | null;
  row_count: number | null;
  date_state: "observed" | "unavailable" | "reference" | "unconfigured" | "unchecked";
}

export interface LakeStatusResponse {
  checked_at: string;
  datasets: LakeStatusDataset[];
  institutions: Pick<InstitutionStatusResponse, "checked_at" | "last_collected_at"> & {
    series: InstitutionSeriesCounts | null;
    attention: { series_id: string; state: "failed" | "overdue" | "unreadable" | "stopped" }[];
  } | null;
  radar: {
    source_id: string;
    state: "ok" | "partial" | "error" | "unknown";
    last_attempt_at: string | null;
    last_success_at: string | null;
  }[] | null;
}

export interface CalculationContract {
  key: string;
  label: string;
  version: string;
  basis: string;
  execution: string | null;
  coverage: string;
  detail: string;
}

export interface OverviewHorizon {
  key: "intraday" | "tactical" | "structural";
  label: string;
  window: string;
  tone: EvidenceTone;
  summary: string;
  evidence: OverviewEvidence[];
}

export interface OverviewResponse {
  generated_at: string;
  tone: OverviewTone;
  tone_label: string;
  horizons: OverviewHorizon[];
  evidence: OverviewEvidence[];
  conflicts: string[];
  data_status: DataHealthItem[];
  calculation_contracts: CalculationContract[];
  method: string;
}

export type DecisionHorizon = "intraday" | "tactical" | "structural";

export interface JournalEntry {
  entry_id: string;
  created_at: string;
  observation: string;
  interpretation: string;
  decision: string;
  horizon: DecisionHorizon;
  confidence: number;
  counter_evidence: string;
  invalidation: string;
  review_date: string;
  evidence_snapshot: Partial<OverviewResponse> & { source_event?: Partial<ActionItem> };
  reviewed_at: string | null;
  outcome: string | null;
  lesson: string | null;
}

export interface JournalResponse {
  items: JournalEntry[];
  count: number;
}

export interface CreateJournalPayload {
  observation: string;
  interpretation: string;
  decision: string;
  horizon: DecisionHorizon;
  confidence: number;
  counter_evidence?: string;
  invalidation?: string;
  review_date: string;
  source_event_id?: string;
  source_event?: Partial<ActionItem>;
}

// Types for the "오늘 주목" attention lane
export type AttentionSeverity = "high" | "medium" | "low";

export interface AttentionItem {
  severity: AttentionSeverity;
  category: string;
  ticker?: string;
  name?: string;
  meta_id?: number;
  title: string;
  detail: string;
  link: string;
}

export interface AttentionResponse {
  as_of: string;
  items: AttentionItem[];
}

export type ActionState = "new" | "read" | "snoozed" | "dismissed";
export type ActionKind =
  | "attention"
  | "alert"
  | "review"
  | "rebalance"
  | "data"
  | "system"
  | "event"
  | "ipo_buy"
  | "ipo_sell"
  | "ipo_listing";

export interface ActionResultMetric {
  label: string;
  unit: string;
  actual: number | null;
  estimate: number | null;
  previous: number | null;
  actual_period: string | null;
  previous_period: string | null;
  frequency: "monthly" | "quarterly" | "fiscal";
  comparison: "previous" | "estimate";
  difference: number | null;
  difference_unit: string;
  source_url: string;
  status: "released" | "scheduled" | "pending" | "unavailable";
  note: string | null;
}

export interface ActionResultSummary {
  status: "released" | "partial" | "scheduled" | "pending" | "unavailable";
  source: string;
  available_at: string;
  note: string;
  metrics: ActionResultMetric[];
}

export interface ActionItem {
  event_id: string;
  kind: ActionKind;
  category: string;
  severity: AttentionSeverity;
  title: string;
  detail: string;
  link: string;
  meta_id: number | null;
  ticker: string | null;
  name: string | null;
  market: string | null;
  scope: "market" | "portfolio" | "watchlist" | null;
  event_status: "confirmed" | "projected" | "observed" | null;
  result_summary?: ActionResultSummary | null;
  occurred_at: string | null;
  available_at: string;
  data_as_of: string | null;
  scheduled_for: string | null;
  source: string;
  actions: string[];
  state: ActionState;
  snoozed_until: string | null;
}

export interface ExternalEventSource {
  provider: string;
  label: string;
  status: "ok" | "preserved" | "configuration_required" | "upgrade_required" | "unavailable";
  data_as_of: string | null;
  available_at: string;
  coverage: string | null;
  message: string | null;
}

export interface ActionCenterResponse {
  generated_at: string;
  data_as_of: string | null;
  items: ActionItem[];
  calendar: ActionItem[];
  sources: ExternalEventSource[];
  counts: {
    total: number;
    actionable: number;
    high: number;
    new: number;
    badge: number;
    scheduled: number;
    external: number;
  };
}

// 공모주 신호 화면(GET /ipo). 저녁 배치 산출을 그대로 읽으므로 모든 필드가 비어 있을 수 있다.
export type IpoPosition =
  | "signal"
  | "holding"
  | "sold"
  | "unfilled"
  | "awaiting_listing_data";

/** 사용자가 직접 입력한 체결·매도. 서버는 null이 아닌 항목만 저장한다. */
export interface IpoUserInput {
  filled?: boolean | null;
  entry_price?: number | null;
  quantity?: number | null;
  exit_price?: number | null;
  exit_date?: string | null;
  note?: string | null;
  updated_at?: string | null;
}

export interface IpoRule {
  spec?: string | null;
  /** 규칙의 검증 단계(예: 개발 구간 후보 · 순방향 확증 전). */
  stage?: string | null;
  /** 진입 규칙(지정가 배수·체결 방식) 이름과 단계. */
  entry_spec?: string | null;
  entry_stage?: string | null;
  entry?: string | null;
  exit?: string | null;
  stop_loss?: null;
  sizing?: string | null;
}

export interface IpoUpcoming {
  event_id: string;
  corp_name?: string | null;
  market?: string | null;
  planned_listing_date?: string | null;
  final_price?: number | null;
  decided?: boolean | null;
}

export type IpoStage =
  | "filed"
  | "bookbuilding"
  | "priced"
  | "subscription"
  | "paid"
  | "listing_scheduled";

/** 진행 중(상장 전) 공모주 한 건의 일정. 날짜는 "YYYY-MM-DD" 또는 null. */
export interface IpoCalendarItem {
  event_id: string;
  corp_name?: string | null;
  market?: string | null;
  stage?: IpoStage | null;
  stage_label?: string | null;
  bookbuild_start?: string | null;
  bookbuild_end?: string | null;
  price_announce_date?: string | null;
  subscription_start?: string | null;
  subscription_end?: string | null;
  payment_date?: string | null;
  planned_listing_date?: string | null;
  band_low?: number | null;
  band_high?: number | null;
  final_price?: number | null;
  /** 상장 전 거래일 밤(신호 계산). 상장일 공시 전이면 null. */
  decision_night?: string | null;
  /** 신호 계산 밤이 지났는데 결정이 없고 아직 매수 주문을 낼 수 있다(API가 기준일로 판단). */
  decision_missing?: boolean | null;
  /** 상장일 동시호가 매수. */
  buy_session?: string | null;
  /** 다음 거래일 종가 매도. */
  sell_session?: string | null;
  decided?: boolean | null;
  /** 결정한 경우: 매수 여부·주문 가격·배수·보완 매수 여부·이유(쉬운 문장). */
  buy?: boolean | null;
  limit_price?: number | null;
  limit_mult?: number | null;
  additional_buy?: boolean | null;
  explain?: string | null;
  /** 상장일 동시호가(09:00)가 지나 이미 상장한 종목(API가 한국 시간으로 판단) — 목록에서 뺀다. */
  listed?: boolean | null;
}

export type IpoCalendarEventKind =
  | "bookbuild"
  | "price"
  | "subscription"
  | "payment"
  | "listing"
  | "decision"
  | "buy"
  | "sell";

/** 날짜별 일정 평면 목록(기준일 7일 전 ~ 60일 뒤). */
export interface IpoCalendarEvent {
  date: string;
  event_id: string;
  corp_name?: string | null;
  kind: IpoCalendarEventKind;
  label?: string | null;
}

/** 배치 산출이 없으면 `problems`만 온다. */
export interface IpoStatus {
  as_of?: string | null;
  generated_at?: string | null;
  next_session?: string | null;
  rule?: IpoRule | null;
  upcoming?: IpoUpcoming[] | null;
  calendar?: IpoCalendarItem[] | null;
  calendar_events?: IpoCalendarEvent[] | null;
  problems?: string[] | null;
  /** 저녁 배치가 반영되지 않았다 — next_session이 지났거나 그날 밤 마감이 지났다(API가 판단). */
  stale?: boolean | null;
  /** next_session이 오늘이고 장전 동시호가가 끝났다 — 그 주문은 지난 일이고 다음 신호는 저녁 배치 뒤다. */
  session_passed?: boolean | null;
}

export interface IpoRow {
  event_id: string;
  corp_name?: string | null;
  market?: string | null;
  listing_date?: string | null;
  status?: "decided" | "not_eligible" | null;
  reason?: string | null;
  buy?: boolean | null;
  offer_price?: number | null;
  limit_price?: number | null;
  score?: number | null;
  threshold?: number | null;
  spec?: string | null;
  /** t12: 원래 t01이 패스한 사건을 체결 상태 보완으로 산 경우. */
  additional_buy?: boolean | null;
  decision_reason?: string | null;
  /** 매수·패스 이유(쉬운 문장, 배치가 점수·문턱에서 만든다). */
  explain?: string | null;
  /** 주문 지정가 배수(1차 1.5, 보완 1.25). */
  limit_mult?: number | null;
  /** 진입 규칙(2026-11-03부터 entry-t12-v1-t06). 그 전 결정은 null. */
  entry_spec?: string | null;
  /** 체결 방식: open-only(시가에만, 9시 미체결 취소) · gfd(당일 유효 지정가). */
  fill_rule?: "open-only" | "gfd" | null;
  order_method?: string | null;
  decided_at?: string | null;
  decision_session?: string | null;
  position?: IpoPosition | null;
  sell_on?: string | null;
  sell_plan?: string | null;
  filled_estimate?: boolean | null;
  entry_price?: number | null;
  exit_date?: string | null;
  exit_price?: number | null;
  rolls?: number | null;
  /** 비용 차감 수익(분수, 0.05 = 5%). */
  net_base?: number | null;
  net_stress?: number | null;
  ticker?: string | null;
  as_of?: string | null;
  user?: IpoUserInput | null;
}

export interface IpoResponse {
  status?: IpoStatus | null;
  open?: IpoRow[] | null;
  history?: IpoRow[] | null;
}

/** PUT /ipo/positions/{event_id}. 모든 값을 null로 보내면 입력을 지운다. */
export interface IpoPositionInput {
  filled: boolean | null;
  entry_price: number | null;
  quantity: number | null;
  exit_price: number | null;
  exit_date: string | null;
  note: string | null;
}

export type ResearchEvidenceDimension = "method" | "data" | "validation" | "result";

export interface ResearchBriefPoint {
  text_ko: string;
  evidence: string;
  evidence_excerpts?: string[];
}

export interface ResearchAnalysis {
  fingerprint: string;
  model: string;
  analyzed_chars: number;
  analyzed_at: string;
  scope: string;
  brief: {
    title_ko: string;
    content_kind?: "research" | "practitioner" | "market_commentary" | "other";
    question: ResearchBriefPoint | null;
    method_data: ResearchBriefPoint | null;
    finding: ResearchBriefPoint | null;
    why_read: ResearchBriefPoint | null;
    limitation: ResearchBriefPoint | null;
    reviewer_note: string;
    quant_relevant: boolean;
    substantive: boolean;
  };
}

export interface ResearchEntry {
  entry_id: string;
  source_id: string;
  source_name: string;
  title: string;
  summary: string;
  authors: string[];
  url: string;
  published_at: string;
  discovered_at: string;
  record_schema_version: 1 | 2 | 3 | 4;
  quality_profile: string;
  summary_kind?: string;
  research_lane: "core" | "discovery" | "updates" | "context";
  relevance_reason: string;
  relevance_terms: string[];
  notification_eligible: boolean;
  item_type?: "evidence_update" | "research_article" | "research_paper" | "preprint" | "research_digest";
  content_provenance?: "release_detail" | "full_body" | "full_article" | "full_pdf" | "pdf_excerpt" | "abstract";
  pdf_url?: string;
  access_status?: "open_full" | "open_pdf" | "abstract_only";
  publisher?: string;
  original_access_status?: string;
  discovered_by?: { provider: string; provider_work_id: string; query_id: string; query_version: string; discovered_at: string }[];
  updated_at?: string;
  arxiv_version?: string;
  date_precision?: "day" | "month";
  analysis_status?: string;
  editorial_review_status?: "pending" | "accepted" | "rejected";
  editorial_selection_status?: "pending" | "core" | "context" | "held";
  analysis?: ResearchAnalysis;
  duplicate_of?: string;
  reading_brief?: {
    policy_version: string;
    source_digest: string;
    draft_digest: string;
    status: "ready" | "partial";
    title_ko: string;
    analyzed_chars: number;
    points: Pick<ResearchAnalysis["brief"], "question" | "method_data" | "finding" | "why_read" | "limitation">;
    held_fields: Partial<Record<"question" | "method_data" | "finding" | "why_read" | "limitation", string>>;
    metadata_held: boolean;
  } | null;
  evidence_dimensions?: ResearchEvidenceDimension[];
  evidence_excerpts?: Partial<Record<ResearchEvidenceDimension, string[]>>;
  source_digest?: string;
  resolution_status?:
    | "maintainer_published"
    | "maintainer_confirmed"
    | "commit_linked"
    | "unresolved";
  quality_gates?: Record<"transport" | "content" | "topic" | "evidence" | "notification", boolean>;
  is_read: boolean;
  is_saved: boolean;
}

export interface ResearchSource {
  source_id: string;
  source_name: string;
  count: number;
}

export interface ResearchFeedResponse {
  schema_version: 1;
  generated_at: string | null;
  editorial_enabled?: boolean;
  total: number;
  unread: number;
  read: number;
  saved: number;
  view: ResearchView;
  lane: ResearchLane;
  lane_counts: Record<"core" | "discovery" | "updates" | "context" | "all", number>;
  query: string;
  offset: number;
  limit: number;
  sources: ResearchSource[];
  items: ResearchEntry[];
}

export interface ResearchStatusResponse {
  schema_version: 1;
  initialized: boolean;
  unseen: number;
  generated_at: string | null;
  seen_through: string | null;
}

export type ResearchView = "all" | "unread" | "read" | "saved";
export type ResearchLane = "core" | "discovery" | "context" | "updates" | "all";

export interface ResearchFeedParams {
  sourceId?: string;
  view?: ResearchView;
  lane?: ResearchLane;
  query?: string;
  entryId?: string;
  offset?: number;
  limit?: number;
}

export type EarningsScope = "all" | "mine" | "portfolio" | "watchlist" | "leaders";
export type EarningsResultSignal = "beat" | "miss" | "mixed" | "in_line" | null;
export type EarningsDisplayStatus =
  | "upcoming"
  | "awaiting_results"
  | "result_unavailable"
  | "reported";

export interface EarningsEvent {
  event_id: string;
  identity_quality: "fiscal_period" | "release_date";
  meta_id: number;
  ticker: string;
  name: string | null;
  cik: string | null;
  scope: "market" | "portfolio" | "watchlist";
  is_market_leader: boolean;
  marketcap_rank: number;
  fiscal_year: number | null;
  fiscal_quarter: number | null;
  release_date: string;
  release_timing: "bmo" | "amc" | "dmh" | "tbd" | string;
  schedule_status: "estimated";
  lifecycle: "scheduled" | "reported";
  eps_actual: number | null;
  eps_estimate: number | null;
  eps_surprise_pct: number | null;
  revenue_actual: number | null;
  revenue_estimate: number | null;
  revenue_surprise_pct: number | null;
  result_signal: EarningsResultSignal;
  official_result_status: "filed" | null;
  official_result_source: "sec" | null;
  official_result_form: string | null;
  official_result_url: string | null;
  official_result_filed_at: string | null;
  official_result_detected_at: string | null;
  official_actual_status?: "extracted" | "not_found" | "ambiguous" | "unsupported" | "fetch_failed" | null;
  official_actual_url?: string | null;
  official_actual_extracted_at?: string | null;
  official_eps_gaap_actual?: number | null;
  official_eps_adjusted_actual?: number | null;
  official_revenue_actual?: number | null;
  eps_actual_source?: "finnhub" | "sec" | null;
  eps_actual_basis?: "provider_standardized" | "non_gaap_diluted" | "gaap_diluted" | null;
  revenue_actual_source?: "finnhub" | "sec" | null;
  actual_reconciliation_status?: "standardized" | "official_only" | "matched" | "differs" | null;
  source: "finnhub";
  source_url: string | null;
  stock_link: string;
  call_time: string | null;
  webcast_url: string | null;
  transcript_status: "not_available" | "available";
  release_window_at: string;
  display_status: EarningsDisplayStatus;
  first_seen_at: string;
  available_at: string;
  data_as_of: string;
  universe_as_of: string;
}

export interface EarningsRevision {
  revision_id: string;
  event_id: string;
  ticker: string;
  fiscal_year: number | null;
  fiscal_quarter: number | null;
  previous_release_date: string;
  release_date: string;
  observed_at: string;
  source: string;
}

export interface EarningsResponse {
  generated_at: string;
  data_as_of: string | null;
  scope: EarningsScope;
  query: string;
  summary: {
    this_week: number;
    upcoming: number;
    awaiting_results: number;
    official_results_available: number;
    reported_recently: number;
    my_coverage: number;
  };
  coverage: {
    universe_total: number;
    market_leaders?: number;
    filtered_universe: number;
    events_total: number;
    filtered_events: number;
    invalid_release_dates?: number;
    history_start: string | null;
    forward_days?: number;
    results_days?: number;
  };
  upcoming: EarningsEvent[];
  pending_results: EarningsEvent[];
  recent_results: EarningsEvent[];
  revisions: EarningsRevision[];
  source: {
    provider: string;
    label?: string;
    status: "ok" | "preserved" | "configuration_required" | "unavailable";
    freshness?: "ready" | "stale" | "attention";
    expected_as_of?: string | null;
    age_sessions?: number | null;
    data_as_of?: string | null;
    available_at?: string;
    message?: string | null;
    universe_total?: number;
    market_leaders?: number;
    tracked_us?: number;
    matched_tracked_us?: number;
    reference_match_pct?: number;
    cik_coverage_pct?: number;
  } | null;
}

export interface NotificationConfigResponse {
  enabled: boolean;
  public_key: string | null;
  subscriptions: number;
}

export interface PushSubscriptionPayload {
  endpoint: string;
  keys: { p256dh: string; auth: string };
  user_agent: string;
}

// Types for the "오늘의 신호 종목" market spotlight lane
export interface SpotlightItem {
  ticker: string;
  name: string;
  market: string;
  close: number | null;
  chg_pct: number | null;
  streak: number | null;
  intensity_20d: number | null;
  ret_20d: number | null;
  hold_days: number | null;
  dist_pct: number | null;
  also_in: string[];
  meta_id: number | null;
  link: string | null;
  mine: "holding" | "watchlist" | null;
}

// 20거래일 뒤 초과수익의 기준선 대비 차이 (비용 차감 전, 겹친 사건 포함)
export interface SpotlightStats {
  horizon: number;
  n_events: number;
  median_delta_pp: number;
  hit_delta_pp: number;
}

export interface SpotlightGroup {
  signal_type: string;
  title: string;
  evidence: string | null;
  // 기준선 대비 중앙값 > 0이면 true. false면 후보가 아니라 관찰, 실측이 없으면 null
  edge: boolean | null;
  stats: SpotlightStats | null;
  items: SpotlightItem[];
}

export interface SpotlightResponse {
  as_of: string | null;
  groups: SpotlightGroup[];
}

/** 종목 비교 지표 — 모두 선택 기간 창 안의 가격으로 계산한다. 창이 덮지 못하는 기간
 *  수익률(1년·3개월·연초 이후)은 null이다. */
export interface CompareMetrics extends StockMetrics {
  /** 선택 기간 첫 가격 → 마지막 가격 수익률. */
  period_return: number | null;
}

export interface CompareStock {
  meta_id: number;
  ticker: string;
  name: string | null;
  sector: string | null;
  iso_code: string;
  metrics: CompareMetrics;
}

export interface NormalizedPricePoint {
  date: string;
  [ticker: string]: string | number; // ticker -> normalized price
}

export interface CompareResponse {
  stocks: CompareStock[];
  normalized_prices: NormalizedPricePoint[];
}

export interface PriceCoverageAsset {
  meta_id: number;
  ticker: string | null;
  iso_code: string | null;
  start: string | null;
  end: string | null;
  rows: number;
}

export interface PriceCoverageResponse {
  assets: PriceCoverageAsset[];
  effective_start: string | null;
  effective_end: string | null;
  complete: boolean;
  price_field: "adj_close";
  note: string;
}

// Types for backtest operations (API v2)
export type RebalFreq = "M" | "Q" | "Y";
export type BenchmarkName = "SPY" | "KOSPI" | "KOSDAQ" | "60_40";
export type BacktestCurrency = "USD" | "KRW";

export type BacktestParams =
  | { top_n?: number; lookback_months?: number }
  | { weights: Record<string, number> };

export interface BacktestPayload {
  strategy_name: string;
  meta_id: number[];
  algorithm: string | undefined;
  startDate: string;
  endDate: string;
  rebal_freq?: RebalFreq;
  cost_bps?: number;
  benchmark?: BenchmarkName;
  currency?: BacktestCurrency;
  params?: BacktestParams;
}

export interface FromWeightsPayload {
  strategy_name: string;
  weights: Record<string, number>;
  startDate: string;
  endDate: string;
  rebal_freq?: RebalFreq;
  cost_bps?: number;
  benchmark?: BenchmarkName;
  currency?: BacktestCurrency;
}

export interface NavPoint {
  date: string;
  value: number;
}

export interface WeightPoint {
  date: string;
  signal_date?: string | null;
  execution_date?: string;
  execution_price?: "close";
  ticker: string;
  weight: number;
}

export interface BacktestCalculationContract {
  calculation_version: string;
  return_basis: string;
  signal_rule: string;
  execution_rule: string;
  execution_price: "close";
  cash_distributions: "included" | "not_exactly_included";
}

export interface MetricSet {
  ann_ret: number | null;
  ann_vol: number | null;
  sharpe: number | null;
  sortino: number | null;
  calmar: number | null;
  omega: number | null;
  mdd: number | null;
  skew: number | null;
  kurt: number | null;
  var: number | null;
  cvar: number | null;
}

export interface PeriodReturnPoint {
  label: string;
  strategy: number | null;
  benchmark: number | null;
  /** The period is not whole: the strategy began or ended inside it. */
  partial?: boolean;
}

/** Yearly returns of one run; the counts cover whole years only. */
export interface YearlyReturns {
  rows: { label: string; strategy: number; benchmark: number | null; gap: number | null; partial: boolean }[];
  full: number;
  lost: number;
  /** Whole years with a benchmark value, and those where the strategy fell behind it. */
  compared: number;
  behind: number;
}

export interface BacktestCheck {
  key: string;
  label: string;
  status: "ok" | "caution" | "na";
  text: string;
}

export interface BacktestCostCase {
  cost_bps: number;
  final: number;
  ann_ret: number;
  ann_vol: number;
  sharpe: number;
  mdd: number;
  yearly: YearlyReturns;
}

/** A 95% interval and where the strategy stands. `verdict` null: nothing to compare, `text` says why. */
export interface BacktestChance {
  verdict: "above" | "below" | "inside" | null;
  text: string;
  low_pct?: number | null;
  high_pct?: number | null;
  /** random_pick: the strategy's own yearly return. */
  strategy_pct?: number;
  /** excess: the mean yearly difference from the benchmark. */
  mean_pct?: number | null;
}

export interface ContributionPoint {
  ticker: string;
  value: number;
}

export interface CrisisWindow {
  name: string;
  start: string;
  end: string;
  ret: number;
  mdd: number;
  recovery_days: number | null;
}

export interface BacktestAnalytics {
  /** Drawdown series in % (negative values). */
  drawdown: NavPoint[];
  rolling_sharpe: NavPoint[];
  /** Period returns in %. */
  yearly_returns: PeriodReturnPoint[];
  monthly_returns: PeriodReturnPoint[];
  /** Per-ticker contribution in %. */
  contribution: ContributionPoint[];
  crisis: CrisisWindow[];
}

export interface BacktestRunResult {
  result_token: string;
  strategy_name: string;
  calculation_contract?: BacktestCalculationContract;
  /** Results kept in the browser from before 2026-12-30 have none of the next six. null: the server could not compute it. */
  currency?: BacktestCurrency;
  cost_bps?: number;
  checks?: BacktestCheck[] | null;
  cost_cases?: BacktestCostCase[] | null;
  random_pick?: BacktestChance | null;
  excess?: BacktestChance | null;
  nav: NavPoint[];
  benchmark: { name: string; nav: NavPoint[] };
  weights: WeightPoint[];
  metrics: {
    strategy: MetricSet;
    benchmark: Partial<MetricSet>;
  };
  analytics: BacktestAnalytics;
}

// 저장은 실행 응답의 result_token을 반드시 동반한다 (Lambda 컨테이너 간 상태 공유 불가)
export type SaveStrategyPayload = BacktestPayload & { result_token: string };

export interface SaveStrategyResponse {
  message: string;
}

/** 저장 전략의 벤치마크. nav·metrics는 JSON 문자열(pandas to_json).
 *  name은 저장 당시 기록한 벤치마크이고, 기록이 없으면 저장 흐름의 기본값 SPY다(recorded=false).
 *  name이 null이면 비교하지 않는다. name이 없으면 이전 서버 응답이다. */
export interface StrategyBenchmarkResponse {
  name?: string | null;
  /** false면 저장 당시 기록이 없어 기본값(SPY)과 비교한다. 없으면 이전 서버 응답. */
  recorded?: boolean;
  nav: string;
  metrics: string;
}

/** 실전 추적(라이브) 응답 — 저장일 이후 out-of-sample NAV와 지표. */
export interface StrategyLiveResponse {
  port_id: number;
  /** 전략 저장일 (YYYY-MM-DD). 추적 미시작이면 null. */
  saved_at: string | null;
  /** 라이브 지표 계산 기준일. */
  as_of: string | null;
  /** 저장일 ~1000 기준 NAV. 추적 데이터가 없으면 []. */
  nav: NavPoint[];
  metrics_live: Partial<MetricSet>;
  metrics_backtest: Partial<MetricSet>;
  weights?: LiveWeightRow[] | null;
  expectation?: LiveExpectation | null;
  /** 저장 후 구간 벤치마크(기록한 것, 기록이 없으면 SPY·recorded=false) — 라이브 nav 와 같은
   *  규약(첫 관측=1000). 실패하면 null. */
  bm_live?: {
    name: string;
    recorded?: boolean;
    nav: NavPoint[];
    metrics?: Partial<MetricSet>;
  } | null;
}

// Types for analytics operations (Phase 1)
export interface AnalyticsPremise {
  algorithm: string | null;
  rebal_freq: string | null;
  cost_bps: number | null;
  currency: string | null;
  return_basis?: string | null;
  execution_rule?: string | null;
  calculation_version?: string | null;
  universe_n: number;
  saved_at: string | null;
  bt_start: string;
  bt_end: string;
  bt_days: number;
  n_rebals: number | null;
  cost_warning: boolean;
}

export interface AnalyticsRollingRow {
  date: string;
  roll_ret: number;
  roll_sharpe: number;
}

export interface AnalyticsRolling {
  window: number;
  rows: AnalyticsRollingRow[];
  bm_rows: AnalyticsRollingRow[] | null;
}

export interface DrawdownEpisode {
  depth_pct: number;
  peak: string;
  trough: string;
  recover: string | null;
  days_to_recover: number | null;
}

export interface AnalyticsDrawdowns {
  underwater: { date: string; dd_pct: number }[];
  episodes: DrawdownEpisode[];
}

export interface AnalyticsPhaseRow {
  phase: string;
  mean_ret_pct: number;
  n_months: number;
  bm_mean_ret_pct: number | null;
}

export interface AnalyticsCrisisRow {
  key: string;
  ret_pct: number | null;
  note: string | null;
}

export interface AnalyticsMonthly {
  win_rate: number | null;
  win_rate_vs_bm: number | null;
  best: { month: string; ret_pct: number }[];
  worst: { month: string; ret_pct: number }[];
}

export interface AnalyticsTrading {
  n_rebals: number;
  rebals_per_year: number | null;
  avg_turnover: number | null;
  cost_drag_pct_10bps: number | null;
  cost_drag_pct_30bps: number | null;
}

export interface StrategyAnalyticsResponse {
  empty?: boolean;
  premise?: AnalyticsPremise | null;
  rolling?: AnalyticsRolling | null;
  drawdowns?: AnalyticsDrawdowns | null;
  phases?: { rows: AnalyticsPhaseRow[] } | null;
  crisis?: AnalyticsCrisisRow[];
  monthly?: AnalyticsMonthly | null;
  yearly?: YearlyReturns | null;
  trading?: AnalyticsTrading | null;
  notes?: Record<string, string>;
  as_of?: string | null;
}

export interface LiveExpectation {
  n_days: number;
  live_ret_pct: number;
  ret_percentile: number;
  live_dd_pct: number;
  dd_percentile: number;
}

export interface LiveWeightRow {
  trade_date: string;
  ticker: string;
  weight: number;
}

// Types for regime operations
export type RegimePhaseName =
  | "Goldilocks"
  | "Reflation"
  | "Stagflation"
  | "Deflation";

export interface RegimePhaseCurrent {
  phase: RegimePhaseName;
  growth_dir: string;
  inflation_dir: string;
  as_of: string;
  cli: number;
  cli_delta: number;
  cpi_yoy: number;
  cpi_yoy_delta: number;
}

export interface RegimePhaseHistoryPoint {
  month: string; // "YYYY-MM"
  phase: RegimePhaseName;
  cli: number;
  cli_delta: number;
  cpi_yoy: number;
  cpi_yoy_delta: number;
}

export interface RegimePhaseResponse {
  current: RegimePhaseCurrent;
  history: RegimePhaseHistoryPoint[];
  methodology?: {
    release_lag: string;
    vintage: "latest";
    warning: string;
  };
}

export type RegimeGaugeInputKey = "yield_curve" | "hy_credit" | "vix" | "unemployment";

export interface RegimeGaugeComponent {
  name: string;
  value: number;
  value_label?: string;
  unit?: string;
  signal?: string;
  signal_value?: number;
  percentile: number;
  score: number;
  weight: number;
  /** Latest observation used by this component. */
  as_of: string;
  // Disclosure keys (spec 2026-12-10 regime base rates §3.5) — absent from responses built before them.
  key?: RegimeGaugeInputKey;
  cadence?: "daily" | "monthly";
  /** Unit of signal_value: "pct" is a fraction (−0.003 = −0.3%), "%p" percentage points, "pt" index points. */
  signal_unit?: "pct" | "%p" | "pt";
  /** First observation of the history the percentile compares against. */
  history_start?: string | null;
  n_obs?: number;
  /** Observations equal to today's value; ties do not count as "lower". */
  n_equal?: number;
  /** score × weight. */
  contribution?: number;
  stale?: boolean;
  /** Days (daily) or months (monthly) behind, when stale. */
  stale_by?: number | null;
}

export interface RegimeGaugeResponse {
  /** 0-100, higher = risk-off. null when an input has no value at all — see missing. */
  score: number | null;
  as_of: string | null;
  complete_as_of?: string | null;
  calculated_at?: string;
  components: RegimeGaugeComponent[];
  /** Band name of the score: 낮음 · 중립 · 높음. */
  label?: string | null;
  /** Band boundaries [low, high]: below low 낮음, up to high 중립, above 높음. */
  bands?: [number, number];
  /** Inputs with no value at all; the score is withheld while any is missing. */
  missing?: RegimeGaugeInputKey[];
  stale_count?: number;
}

export interface KrMacroPoint {
  date: string;
  value: number;
}

export interface KrMacroSeries {
  name: string;
  data: KrMacroPoint[];
  latest: number | null;
  as_of?: string;
  frequency?: "daily" | "monthly";
  source?: "ECOS" | "OECD";
}

export type RegimeKrResponse = Record<string, KrMacroSeries | undefined>

// US policy rate (GET /regime/policy-rate): the Fed's target range is the decision; FEDFUNDS is the monthly average of
// the effective rate, published early the next month. A part whose FRED series is absent is null (history []), and
// `missing` lists those series ids. Dates are "YYYY-MM-DD"; `month` is "YYYY-MM", the month the average covers.
export interface PolicyRateChange {
  /** First day the new range applied (the day after the FOMC decision). */
  date: string;
  /** Change of the upper limit, percentage points: +0.25 for a hike, −0.25 for a cut. */
  delta: number;
  lower_before: number;
  upper_before: number;
}

export interface PolicyRateTarget {
  lower: number;
  upper: number;
  as_of: string;
  last_change: PolicyRateChange | null;
}

export interface PolicyRatePoint {
  /** A Friday, or the last observation of the target range. */
  date: string;
  lower: number;
  upper: number;
  /**
   * Daily effective rate (DFF) as of that date; null after its last observation, across a gap of over 7 days, or
   * when DFF is absent.
   */
  effective: number | null;
}

export interface RegimePolicyRateResponse {
  target: PolicyRateTarget | null;
  effective: { value: number; date: string } | null;
  monthly: { value: number; month: string } | null;
  history: PolicyRatePoint[];
  missing: string[];
}

export interface PhasePerformanceRow {
  ticker: string;
  mean_monthly_ret: number;
  ann_ret: number;
  hit_rate: number;
  n_months: number;
}

export interface PhaseBaselineRow {
  mean_monthly_ret: number | null;
  ann_ret: number | null;
  hit_rate: number | null;
  n_months: number;
}

export interface RegimePhasePerformanceResponse {
  phases: Record<string, PhasePerformanceRow[]>;
  /** '아무 달' 기준선(국면 라벨이 붙은 같은 달들 전체), 자산별. 기준선이 없는 옛 파일이면 {}. */
  baseline?: Record<string, PhaseBaselineRow>;
  as_of: string | null;
}

// Conditional base rates (GET /regime/base-rates, spec 2026-12-10 §4) — fractions: 0.346 = 34.6%.
export type BaseRateVerdict = "higher" | "lower" | "indistinct" | "insufficient";
export type BaseRateStateKey = "drawdown" | "trend" | "volatility" | "return20";

export interface BaseRateLine {
  median: number | null;
  /** Share of days with a positive forward return. */
  up: number | null;
  p10: number | null;
  p90: number | null;
  n: number;
}

export interface BaseRateHorizon {
  /** Trading days ahead: 20 · 60 · 120 · 250. */
  h: number;
  label: string;
  /** Days in today's state with a forward return. */
  n: number;
  /** Runs of state days, split where two are more than 60 trading days apart. */
  episodes: number;
  /** n over every day with a forward return. */
  share: number | null;
  cond: BaseRateLine;
  all: BaseRateLine;
  /** median(cond) − median(all). */
  diff: number | null;
  /** 90% block-bootstrap interval of diff. */
  ci: [number | null, number | null];
  insufficient_share: number | null;
  verdict: BaseRateVerdict;
}

export interface BaseRateEpisode {
  start: string;
  end: string;
  days: number;
  median_12m: number | null;
  n_12m: number;
  ongoing: boolean;
}

export interface BaseRateState {
  key: BaseRateStateKey;
  name: string;
  value_key: string;
  /** Today's value; the 200-day state uses the distance close ÷ average − 1. */
  value: number | null;
  /** Today's 0–100 percentile in the history since `since`. */
  pctile: number | null;
  since: string | null;
  bin: string | null;
  label: string | null;
  title: string | null;
  bins: { bin: string; label: string; days: number; share: number | null }[];
  available: boolean;
  days: number;
  share: number | null;
  horizons: BaseRateHorizon[];
  episode_count: number;
  /** Listed when there are 15 runs or fewer and the state covers under 30% of days; null otherwise. */
  episode_list: BaseRateEpisode[] | null;
}

export interface BaseRateMarket {
  market: "kr" | "us";
  name: string;
  source: string;
  as_of: string;
  start: string;
  n_days: number;
  /** Trading days the lake lacks for this index (skipped in the calculation). */
  missing_days: string[];
  /** false when there is no same-source index to check missing days against. */
  missing_checked: boolean;
  today: Record<string, number | null>;
  states: BaseRateState[];
  sentences: string[];
  tail: string;
}

export interface RegimeBaseRatesResponse {
  /** null until the first build. */
  as_of: string | null;
  calculation_version?: string;
  horizons?: { h: number; label: string }[];
  method?: {
    bootstrap_n: number;
    seed: number;
    level: number;
    block_min: number;
    min_resampled_days: number;
    insufficient_share: number;
    episode_gap: number;
    episode_list_max: number;
    share_cutoff: number;
    min_history: number;
  };
  markets?: Partial<Record<"kr" | "us", BaseRateMarket>>;
}

// Types for the regime model lab (GET /regimes/*) — 백엔드 계획 "API 계약"에 실제 응답의 추가 필드를 더한 모양.
// 모든 응답은 200이고, 산출물이 없거나 쓸 수 없으면 RegimeUnavailable이다(없는 모델은 404, 잘못된 쿼리는 422).
/** 응답의 지역 값(대문자). */
export type RegimeRegion = "KR" | "US";
/** 요청 쿼리의 지역 값(소문자). */
export type RegimeRegionParam = "kr" | "us";
/** 질문 Q1~Q6(계약의 Question). */
export type RegimeQuestion =
  | "cycle"
  | "stress"
  | "growth_inflation"
  | "market"
  | "stock_bond"
  | "risk_appetite";
export type RegimeHorizon = "leading" | "coincident" | "confirming" | "market";
export type RegimeCadence = "daily" | "weekly" | "monthly" | "quarterly";
/** run.json의 단위 상태. 기록이 없는 단위도 rebuild_pending이다. */
export type RegimeUnitStatus =
  | "ok"
  | "rebuild_pending"
  | "checkpoint"
  | "failed"
  | "skipped_budget"
  | "input_missing";
export type RegimeVintageQuality = "vintage" | "lag_rule" | "market";
export type RegimeFidelity = "F1" | "F2" | "F3" | "F4" | "F5";
export type RegimeEvidence = "원문" | "원문(사본)" | "2차" | "미확인";
export type RegimeSeriesMode = "realtime" | "revised";

/** 산출물이 없거나 쓸 수 없다. reason: missing · rebuild_pending · failed · input_missing · unknown_region. */
export interface RegimeUnavailable {
  available: false;
  reason: string;
  detail: string;
}

/** 질문 척도. risk_off·middle·risk_on은 척도 값 코드이고, 방향이 없는 척도면 null이다. */
export interface QuestionScaleJson {
  question: RegimeQuestion;
  levels: { code: string; label_ko: string; label_en: string; symbol: string }[];
  risk_off: string | null;
  middle: string | null;
  risk_on: string | null;
}

/** S1 질문별 요약. 단위 상태가 ok이고 판정이 있는 모델만 센다. */
export interface QuestionSummary {
  n_models: number;
  /** 척도 값 코드 → 개수. 척도의 모든 값을 척도 순서로 싣는다(0 포함). */
  counts: Record<string, number>;
  by_horizon: Record<RegimeHorizon, { n: number; risk_off: number }>;
  /** 집계 모델 가운데 가장 늦은 판정일("YYYY-MM-DDTHH:MM", KST). */
  latest_decision: string | null;
  /** 집계에서 뺀 모델. reason은 단위 상태 코드 또는 no_decision · unknown_state다. */
  excluded: { model_id: string; reason: string }[];
}

/** S2 보드 행 — 모델 단위의 마지막 실시간 판정. */
export interface BoardRow {
  model_id: string;
  name_ko: string;
  question: RegimeQuestion;
  horizon: RegimeHorizon;
  cadence: RegimeCadence;
  state: { code: string; label_ko: string; scale_value: string; symbol: string };
  /** 명세에 점수가 없으면 null. value는 명세 decimals로 반올림한 값이다. */
  score: { value: number | null; unit: string; decimals: number; label_ko: string } | null;
  /** "YYYY-MM-DDTHH:MM"(KST). */
  decision_date: string;
  ref_period: string;
  vintage_quality: RegimeVintageQuality;
  /** 마지막 상태가 시작된 판정일과 그 전 상태. 바뀐 적이 없으면 null. */
  last_change: { decision_date: string; from_state: string } | null;
  /** E3 요약 배지. text_ko는 백엔드 문구 그대로 보인다. */
  badge: { kind: "measured" | "unmeasured" | "no_record"; text_ko: string };
  fidelity: RegimeFidelity;
  evidence: RegimeEvidence;
  unit_status: RegimeUnitStatus;
}

/** GET /regimes/board?region= */
export interface RegimeBoard {
  available: true;
  region: RegimeRegion;
  built_at: string;
  engine_version: string;
  /** 그 지역에 모델이 없는 질문은 키가 없다. */
  summaries: Partial<Record<RegimeQuestion, QuestionSummary>>;
  /** summaries와 같은 키. */
  scales: Partial<Record<RegimeQuestion, QuestionScaleJson>>;
  /** 질문 → 모델 id 순. */
  rows: BoardRow[];
}

/** 모델 명세(계약의 ModelSpecJson = ModelSpec.to_json). scale은 그 질문의 척도다. */
export interface RegimeModelSpecJson {
  id: string;
  version: string;
  question: RegimeQuestion;
  regions: RegimeRegion[];
  horizon: RegimeHorizon;
  cadence: RegimeCadence;
  kind: "rule" | "published" | "estimated";
  name_ko: string;
  name_en: string;
  institution: string;
  authors: string;
  year: number;
  sources: { title: string; url: string; evidence: RegimeEvidence }[];
  fidelity: RegimeFidelity;
  substitutions: string[];
  states: {
    code: string;
    label_ko: string;
    label_en: string;
    scale_value: string;
    description_ko: string;
  }[];
  /** thresholds는 [이름, 값] 쌍이다. */
  score: { name_ko: string; unit: string; decimals: number; thresholds: [string, number][] } | null;
  inputs: { id: string; source: string; availability: string; transform_ko: string }[];
  rule_ko: string;
  limitations_ko: string[];
  fidelity_targets: {
    id: string;
    description_ko: string;
    tolerance_ko: string;
    kind: "descriptive" | "performance";
  }[];
  /** 첫 원소가 기본 변형이다. */
  variants: string[];
  /** same이면 사후 이력이 실시간과 같다. */
  revised_policy: "same" | "separate";
  scale: QuestionScaleJson;
}

/** GET /regimes/catalog */
export interface RegimeCatalog {
  available: true;
  /** 질문(Q1~Q6) → 모델 id 순. regions는 명세의 지역 순이다. */
  implemented: {
    spec: RegimeModelSpecJson;
    regions: {
      region: RegimeRegion;
      unit_status: RegimeUnitStatus;
      state: BoardRow["state"] | null;
      decision_date: string | null;
    }[];
  }[];
  /** 설계 §7.8. */
  not_implemented: { group: string; name: string; reason: string }[];
  /** 설계 §7.9. */
  secondary_only: {
    name: string;
    institution: string;
    rule: string;
    source_type: string;
    blocked: string;
  }[];
}

/** E1 국면 통계(계약의 E1Summary). 키는 상태 코드다. 판정 행이 없으면 n = 0이고 duration_unit 밖의 값은 null이다. */
export interface RegimeE1Summary {
  /** 상태 → 시간 비중(%). */
  time_share: Record<string, number> | null;
  /** 상태 → 평균 지속기간(duration_unit). 그 상태의 구간이 없으면 null. */
  mean_duration: Record<string, number | null> | null;
  duration_unit: "days" | "months";
  transitions_per_year: number | null;
  /** 앞 상태 → 다음 상태 → 전이 확률(0~1). */
  transition_matrix: Record<string, Record<string, number | null>> | null;
  /** RCM(0~100) — 2상태 확률 모형(jpm_hmm)만. */
  rcm: number | null;
  n: number;
  start: string | null;
  end: string | null;
  /** "single_state"(상태가 하나뿐) 또는 null. */
  note: string | null;
}

/** GET /regimes/models/{id}?region= */
export interface RegimeModelDetail {
  available: true;
  spec: RegimeModelSpecJson;
  region: RegimeRegion;
  unit_status: RegimeUnitStatus;
  unit_message: string | null;
  /** 입력 키 → 마지막 관측일. */
  inputs_as_of: Record<string, string>;
  /** 첫 재구축 전이거나 보드에 행이 없으면 null. */
  current: BoardRow | null;
  evaluation_summary: { e1: RegimeE1Summary | null; e3_badge: BoardRow["badge"] };
}

/**
 * 같은 상태가 이어진 구간. start·end는 판정일("YYYY-MM-DD", KST)이다.
 * flags는 peak · trough · unconfirmed · window_lag_8m 같은 토큰이다(key=value 기록 토큰은 빠진다).
 * lag_rule 구간은 flags가 아니라 RegimeSeries.vintage_segments가 알린다.
 */
export interface Lane {
  start: string;
  end: string;
  state: string;
  scale_value: string;
  flags: string[];
}

/** 사후 연표 구간. start·end는 "YYYY-MM"(진행 중이면 end null), 발표일은 "YYYY-MM-DD" 또는 null이다. */
export interface Span {
  start: string;
  end: string | null;
  announced_start: string | null;
  announced_end: string | null;
}

/** 공식 사후 연표(지도 음영). bear_markets_available이 false면 bear_markets []는 "판정 못함"이다. */
export interface RegimeOfficialSpans {
  recessions: Span[];
  bear_markets: Span[];
  bear_markets_available: boolean;
}

/** GET /regimes/models/{id}/series?region=&mode=&from=&to= */
export interface RegimeSeries {
  available: true;
  mode: RegimeSeriesMode;
  revised_same_as_realtime: boolean;
  /** 가격·지표 점이 5년을 넘게 걸치면 weekly(주마다 마지막 관측)다. */
  downsampled: "daily" | "weekly";
  /** points는 [날짜, 종가]. 지수 종가 파일이 없으면 points []와 available false다. */
  price: { name_ko: string; points: [string, number][]; available: boolean };
  /** 두 레인을 늘 담는다(revised_policy same이면 같다). 창과 겹치는 레인은 자르지 않고 싣는다. */
  lanes: { realtime: Lane[]; revised: Lane[] };
  indicators: { id: string; name_ko: string; unit: string; points: [string, number][] }[];
  /** indicator는 선을 그을 지표 패널의 id다(점수면 "score"). */
  thresholds: { indicator: string; label_ko: string; value: number }[];
  official: RegimeOfficialSpans;
  vintage_segments: { start: string; end: string; quality: RegimeVintageQuality }[];
}

/** 수치가 없는 e2·e3 — 누수 감사 전(unmeasured, reason "leak_audit_pending") 또는 대상 아님(not_applicable, e3만). */
export interface RegimeEvalNoFigures {
  status: "unmeasured" | "not_applicable";
  reason?: string;
}

/** E2 칸 — 판정 다음 세션 종가에 들어가 h세션 뒤의 수익률(%). mean·median·std·diff_vs_all·ci90은 2자리다. */
export interface RegimeE2Cell {
  mean: number | null;
  median: number | null;
  /** 상승(r > 0) 비율(%). */
  hit_rate: number | null;
  std: number | null;
  /** 상태 평균 − all 평균. all 칸이거나 진입이 있는 상태가 둘 미만이면 null. */
  diff_vs_all: number | null;
  /** 90% 구간 [하한, 상한]. 진입 수가 블록 길이 이하이면 null. */
  ci90: [number, number] | null;
  n_obs: number;
  n_episodes: number;
  /** n_episodes < 3. */
  insufficient: boolean;
}
/** E2 기간(세션 수). JSON 키라 문자열이다("21" ≈ 1개월 … "252" ≈ 12개월). */
export type RegimeE2Horizon = "21" | "63" | "126" | "252";
export type RegimeE2Cells = Partial<Record<RegimeE2Horizon, RegimeE2Cell>>;

/** 측정한 E2. 상태 코드(명세 순서) → 기간별 칸이 아래 키와 같은 층에 있어 값을 객체로 좁혀 읽는다. */
export interface RegimeE2Measured {
  status: "measured";
  /** 평가 자산(같은 지역 지수 가격). */
  asset: string;
  all: RegimeE2Cells;
  entry_rule: string;
  price_kind: string;
  note: string | null;
  [state: string]: RegimeE2Cells | string | null;
}

/** 측정한 E3 — Q4(시장) 모델의 사후 약세장 포착. 월은 "YYYY-MM", 지연은 개월(음수 = 선행)이다. */
export interface RegimeE3Measured {
  status: "measured";
  n_events: number;
  caught: number;
  missed: number;
  false_alarms: number;
  extra_signals: number;
  delays: number[];
  mean_delay: number | null;
  median_delay: number | null;
  per_event: {
    peak: string;
    trough: string | null;
    caught: boolean;
    first_signal: string | null;
    delay: number | null;
  }[];
  start: string;
  end: string;
  pre_months: number;
  risk_off: string;
  n_episodes: number;
  events_outside_sample: number;
}

/** e2·e3 값 — 측정값, 수치 없음, 또는 그 품질의 실시간 행이 없을 때 null. */
export type RegimeE2 = RegimeE2Measured | RegimeEvalNoFigures | null;
export type RegimeE3 = RegimeE3Measured | RegimeEvalNoFigures | null;

/** E6 재현 목표 하나. computed·expected는 키를 맞춘 객체다(미측정·목표 없음이면 null일 수 있다). */
export interface RegimeE6Result {
  target_id: string | null;
  status: "pass" | "mismatch" | "qualitative" | "no_target" | "unmeasured";
  computed: Record<string, unknown> | null;
  expected: Record<string, unknown> | null;
  tolerance_ko: string | null;
  note: string | null;
}

/** evaluation.json(계약의 EvaluationJson). e1·e2·e3는 vintage·market 실시간 행으로 낸 값이다. */
export interface RegimeEvaluationJson {
  protocol: string;
  protocol_version: number;
  model_id: string;
  region: RegimeRegion;
  model_version: string;
  variant: string | null;
  computed_at: string;
  /** measured가 아니면 E2·E3 수치를 보이지 않는다. */
  guard: { status: "measured" | "unmeasured"; reason: string | null };
  sample: {
    start: string | null;
    end: string | null;
    n_decisions: number;
    quality_segments: {
      quality: RegimeVintageQuality;
      start: string;
      end: string;
      n_decisions: number;
    }[];
  };
  counts: { models: number; regions: number; variants: number };
  e1: RegimeE1Summary;
  e2: RegimeE2;
  e3: RegimeE3;
  /** lag_rule 실시간 행으로 따로 낸 E1·E2·E3("사후값 기반"). 그 행이 없으면 null. */
  lag_rule: { e1: RegimeE1Summary; e2: RegimeE2; e3: RegimeE3 } | null;
  e6: RegimeE6Result[];
}

/** GET /regimes/models/{id}/evaluation?region= */
export interface RegimeEvaluation extends RegimeEvaluationJson {
  available: true;
}

/** GET /regimes/map?region=&question= — S3 월말 국면 지도. */
export interface RegimeMap {
  available: true;
  region: RegimeRegion;
  question: RegimeQuestion;
  scale: QuestionScaleJson;
  /** "YYYY-MM". */
  months: string[];
  /** values는 months와 같은 길이의 척도 값 코드다(상태가 없는 달은 null). */
  models: { model_id: string; name_ko: string; values: (string | null)[] }[];
  shading: RegimeOfficialSpans;
}

/** /regimes 응답이 쓸 수 있는 본문인가 — available이 true일 때만 참이다. available:false · `{}` · undefined는 거짓이다. */
export function isAvailable<T extends { available: true }>(
  x: T | RegimeUnavailable | object | undefined
): x is T {
  return typeof x === "object" && x !== null && "available" in x && x.available === true;
}

// Types for optimization operations
export interface OptimizationPayload {
  meta_id: number[];
  start_date?: string;
  end_date?: string;
  lookback_period?: number;
  risk_free_rate?: number;
  min_weight?: number;
  max_weight?: number;
  n_points?: number;
}

export interface OptimizedPortfolio {
  weights: Record<string, number>;
  expected_return: number;
  volatility: number;
  sharpe_ratio: number;
  risk_contributions: Record<string, number>;
}

export interface FrontierPoint {
  return: number;
  volatility: number;
  sharpe_ratio: number;
  weights: Record<string, number>;
}

export interface AssetStats {
  expected_return: number;
  volatility: number;
}

export interface EfficientFrontierResponse {
  frontier_points: FrontierPoint[];
  max_sharpe: OptimizedPortfolio;
  min_volatility: OptimizedPortfolio;
  asset_stats: Record<string, AssetStats>;
}

// Types for correlation analysis
export interface CorrelationPayload {
  meta_id: number[];
  lookback_days?: number;
  /** [meta_id_a, meta_id_b] for the rolling correlation series. */
  rolling_pair?: number[];
}

export interface CorrelationRollingPoint {
  date: string;
  value: number;
}

export interface CorrelationRolling {
  pair: [string, string];
  series: CorrelationRollingPoint[];
}

export interface CorrelationResponse {
  tickers: string[];
  matrix: (number | null)[][];
  rolling: CorrelationRolling | null;
  as_of: string;
}

// Types for KR insight operations (수급·시장폭·신호)
export type InsightWindow = "1d" | "1w" | "1m";
export type InsightInvestor = "frgn" | "inst";
export type InsightMarket = "KOSPI" | "KOSDAQ";
export type InsightSignalType = "streak" | "intensity" | "divergence" | "amount";

export interface InsightFlowTopRow {
  rank: number;
  ticker: string;
  name: string;
  market: string;
  /** Net traded value in KRW (display as 억 = /1e8). */
  net_value: number;
  net_volume: number;
  close: number;
  chg_pct: number;
  mktcap: number;
}

export interface InsightFlowsTopResponse {
  window: InsightWindow;
  investor: InsightInvestor;
  as_of: string;
  buys: InsightFlowTopRow[];
  sells: InsightFlowTopRow[];
}

export interface InsightMarketFlowRow {
  date: string;
  market: InsightMarket | "ALL";
  investor: InsightInvestor | "indiv";
  net_value: number;
}

export interface InsightFlowsMarketResponse {
  as_of: string;
  rows: InsightMarketFlowRow[];
}

export interface InsightTickerFlowRow {
  date: string;
  frgn_net: number | null;
  inst_net: number | null;
  indiv_net: number | null;
}

export interface InsightFlowsTickerResponse {
  ticker: string;
  as_of: string | null;
  rows: InsightTickerFlowRow[];
}

// GET /insight/flows/brief (design spec 2026-12-10 §5.2). Amounts are KRW, percentiles 0–100 with one
// decimal, ratios fractions (−0.0123 = −1.23%). Everything is computed in the batch; the screen only formats.
// A value the batch could not compute (short history, a day without data) is null, never 0.
export type InsightFlowsBriefInvestor = "frgn" | "inst" | "indiv";
export type InsightFlowsDirection = "buy" | "sell";

export interface InsightFlowsBriefSum {
  value: number | null;
  /** Net value over the same days' buy value of the three investor groups. */
  ratio: number | null;
  /** Position of the normalized sum in its distribution since 2006, sign included. */
  pctile: number | null;
  /** |normalized sum| over the median |normalized sum| of the prior 250 sessions. */
  vs_typical: number | null;
}

export interface InsightFlowsBriefStock {
  ticker: string;
  name: string;
  /** Null when the stock has no flow row in the window. */
  d5: number | null;
  d20: number | null;
  /** Consecutive sessions; the sign is the direction. */
  streak: number;
  /** Percentile of 20-day net value / market cap in the stock's own history; null under 250 sessions. */
  pctile20: number | null;
  /** The last 20 sessions' daily net value, oldest first; null on a day without a row. */
  spark: (number | null)[];
}

export interface InsightFlowsBrief {
  as_of: string;
  investor: InsightFlowsBriefInvestor;
  market: InsightMarket;
  regime: {
    /** Null only while no regime has been confirmed in the history. */
    direction: InsightFlowsDirection | null;
    start: string | null;
    sessions: number | null;
    /** Opposite 5-day sums for 1–2 sessions; null when none. */
    pending_flip: { direction: InsightFlowsDirection; days: number; needed: number } | null;
    /** Durations of ended regimes since 2006 (both directions); pctile = share lasting no longer than today. */
    history: {
      n: number;
      median: number | null;
      p75: number | null;
      p90: number | null;
      max: number | null;
      pctile: number | null;
    };
    /** p is null when fewer than 20 ended regimes qualify (n < 20). */
    survival: { extra: number; p: number | null; n: number };
  };
  sums: { d5: InsightFlowsBriefSum; d20: InsightFlowsBriefSum };
  sectors: {
    lead: { sector: string; d5: number | null }[];
    counter: { sector: string; d5: number | null } | null;
  };
  streaks: { buy_3plus: number; sell_3plus: number; universe: number };
  data_state: {
    status: "confirmed";
    source: string;
    cadence: string;
    sessions_1y: { expected: number; collected: number; missing: string[] };
  };
  /** The investor's cumulative net value in both markets, whatever market is selected; starts at 0. */
  cumulative_1y: { date: string; KOSPI: number | null; KOSDAQ: number | null }[];
  stocks: { universe: number; cap_share: number | null; rows: InsightFlowsBriefStock[] };
  sentences: string[];
}

/** Before the first build the API answers 200 with only a null date. */
export type InsightFlowsBriefResponse = InsightFlowsBrief | { as_of: null };

// GET /insight/etf-flows (design spec 2026-12-10 kr-etf-weekly-flows §4–§7). Weekly creations and redemptions of
// every KRX-listed ETF, measured as Δshares × NAV. Amounts are KRW, ratios fractions, percentiles 0–100 with one
// decimal. Weeks run Monday–Friday and are identified by their first and last session. The batch computes every
// number and sentence; the screen only formats. A value it could not compute is null, never 0.
export type InsightEtfBucketId =
  | "equity_kr_broad"
  | "equity_kr_theme"
  | "equity_foreign"
  | "bond_kr"
  | "bond_foreign"
  | "money"
  | "mixed"
  | "commodity"
  | "reit"
  | "currency"
  | "leverage"
  | "inverse";
export type InsightEtfGroupId =
  | "k200_lev"
  | "kq150_lev"
  | "single_lev"
  | "other_lev"
  | "k200_inv"
  | "k200_inv2x"
  | "kq150_inv"
  | "other_inv";

export interface InsightEtfFlowsWeek {
  start: string;
  end: string;
  sessions: number;
  /** "지난주", or "이번 주" when the data ends on the report week's Friday. */
  word: string;
}

/** The week still in progress: shown only as one provisional line and a hatched bar. */
export interface InsightEtfFlowsPartial {
  start: string;
  end: string;
  sessions: number;
  flow: number;
}

export interface InsightEtfFlowsBar extends InsightEtfFlowsPartial {
  provisional: boolean;
}

export interface InsightEtfFlowsBucket {
  id: InsightEtfBucketId;
  label: string;
  /** ETFs listed on the report week's last session. */
  etfs: number;
  /** Net assets (shares × NAV) on the report week's last session. */
  aum: number;
  w1: number;
  w4: number;
  w13: number;
  w52: number;
  /** Report-week flow over the prior week-end net assets; null without a base. */
  ratio: number | null;
  /** Position of the ratio among the bucket's weeks since 2012 with a base of 1,000억 or more; null under 52. */
  pctile: number | null;
  sample: number;
  /** Consecutive weeks; the sign is the direction (+ inflow, − outflow). */
  streak: number;
  /** The last 13 weekly flows, oldest first. */
  spark: number[];
}

export interface InsightEtfFlowsTopRow {
  ticker: string;
  name: string;
  bucket: InsightEtfBucketId;
  w1: number;
  /** Over the ETF's prior week-end net assets; null when it listed in the report week. */
  ratio: number | null;
  w4: number;
  streak: number;
  event: "listing" | "delisting" | null;
}

export interface InsightEtfFlowsGroup {
  id: InsightEtfGroupId;
  label: string;
  etfs: number;
  aum: number;
  w1: number;
  w4: number;
  w13: number;
  streak: number;
  /** Shares valued at the as-of NAV over their 52-week high, minus one; null without shares in the window. */
  peak_change: number | null;
  peak_date: string | null;
  /** The two largest members by net assets. */
  examples: string[];
}

export interface InsightEtfFlowsMaturing {
  ticker: string;
  name: string;
  /** "YYYY-MM" from the name's YY-MM. */
  month: string;
  aum: number | null;
}

export interface InsightEtfFlows {
  as_of: string;
  week: InsightEtfFlowsWeek;
  partial: InsightEtfFlowsPartial | null;
  data_state: { status: "confirmed"; source: string; cadence: string };
  total: {
    w1: number;
    w4: number;
    w13: number;
    w52: number;
    ratio: { w1: number | null; w4: number | null; w13: number | null };
    pctile: { w1: number | null; w4: number | null; w13: number | null };
    sample: { w1: number; w4: number; w13: number };
    streak: number;
    aum: number;
    /** Net assets at the week-end 52 weeks before; null without that much history. */
    aum_1y: number | null;
    aum_1y_date: string | null;
    /** 52-week net asset change minus the 52-week flows (distributions included); null with aum_1y. */
    price_effect: number | null;
  };
  /** The last 52 finished weeks, oldest first, then the provisional week when one is in progress. */
  weekly: InsightEtfFlowsBar[];
  /** Always the twelve buckets in the fixed reading order. */
  buckets: InsightEtfFlowsBucket[];
  top: { inflow: InsightEtfFlowsTopRow[]; outflow: InsightEtfFlowsTopRow[] };
  /** Always the eight groups in a fixed order. */
  leverage: InsightEtfFlowsGroup[];
  maturing: InsightEtfFlowsMaturing[];
  sentences: { headline: string; streaks: string[]; reversals: string[]; leverage: string | null };
  coverage: {
    since: string;
    listed: number;
    unclassified: number;
    listings: number;
    delistings: number;
    split_guard: number;
    nav_missing: number;
    prices_without_meta: number;
  };
}

/** Before the first build the API answers 200 with only a null date. */
export type InsightEtfFlowsResponse = InsightEtfFlows | { as_of: null };

/** The eight groups of the index position table, in the report's reading order. */
export type InsightIndexPositionGroupId =
  | "market"
  | "size"
  | "kospi"
  | "kosdaq"
  | "k200"
  | "krx"
  | "theme"
  | "other";

export type InsightIndexPositionExclusion =
  | "mixed"
  | "single_stock"
  | "no_constituents"
  | "no_launch"
  | "no_price";

export interface InsightIndexPositionGroup {
  id: InsightIndexPositionGroupId;
  /** Chip label: "코스피 업종". */
  label: string;
  /** Subject of the group sentence: "시장 지수". */
  noun: string;
  /** Shown before the reader picks groups. */
  default: boolean;
  /** How indices land in this group, for the method note. */
  rule: string;
  count: number;
  /** Indices with a window under three years (no position). */
  short: number;
  top: number;
  bottom: number;
  /** The server's conclusion sentence; null for a group without indices. */
  sentence: string | null;
}

/** One index. Levels are closes; ratios are fractions (0.12 = +12%); dates are "YYYY-MM-DD". */
export interface InsightIndexPositionRow {
  code: string;
  name: string;
  /** The name with its market where the name lacks it: "코스피 화학". */
  display_name: string;
  market: string;
  group: InsightIndexPositionGroupId;
  launch: string;
  close: number;
  /** max(launch, as_of − 10 years). */
  window_start: string;
  /** The window starts at launch (launched within ten years). */
  since_launch: boolean;
  /** Pre-launch closes inside ten years were cut. */
  cut: boolean;
  years: number;
  sessions: number;
  /** Window under three years: pctile, mean, median, p05 and vs_mean are null. */
  short: boolean;
  /** Share of window days with a close at or below today's, 0–100. */
  pctile: number | null;
  mean: number | null;
  median: number | null;
  p05: number | null;
  vs_mean: number | null;
  first: number;
  first_date: string;
  /** Change over the whole window; the trend column sorts by it. */
  chg_window: number;
  high: number;
  high_date: string;
  low: number;
  low_date: string;
  /** Today against the window's highest close, ≤ 0. */
  from_high: number;
  /** Last close on or before as_of − 365 days; null when that day is before launch. */
  year_ago_date: string | null;
  year_ago: number | null;
  chg_1y: number | null;
  /** (close − 52-week low) / (52-week high − 52-week low); null when they are equal. */
  range52: number | null;
  range52_low: number;
  range52_high: number;
  /** The 52 weeks were cut at launch. */
  range52_since_launch: boolean;
  /** Month-end closes from the window's first month; the last value is today's close, null keeps a gap month. */
  spark: { start: string; values: (number | null)[] };
}

/** GET /insight/sector-earnings (spec 2026-12-30): what moved each industry's price, earnings or the PER on them. */
export type InsightSectorEarningsHorizon = "m3" | "y1" | "y3";

export interface InsightSectorEarningsCell {
  /** ok: split · tiny: a PER over 200 · no_per: KRX published none at one end · new: launched after the start day. */
  state: "ok" | "tiny" | "no_per" | "new";
  base_date: string | null;
  price_chg: number | null;
  per_then: number | null;
  per_chg: number | null;
  /** (1 + per_chg) × (1 + eps_chg) = 1 + price_chg. */
  eps_chg: number | null;
  /** Earnings then price: "up_down" is earnings up, price down. */
  quad: "up_up" | "up_down" | "down_up" | "down_down" | "flat" | null;
}

export interface InsightSectorEarningsRow {
  code: string;
  name: string;
  display_name: string;
  market: "KOSPI" | "KOSDAQ";
  /** aggregate and part overlap other industries: shown, never counted. */
  role: "market" | "aggregate" | "industry" | "part";
  launch: string;
  per: number | null;
  per_days: number;
  blank_days: number;
  window_start: string;
  short: boolean;
  pctile: number | null;
  median: number | null;
  horizons: Record<InsightSectorEarningsHorizon, InsightSectorEarningsCell>;
}

export interface InsightSectorEarningsSummary {
  counted: number;
  left_out: number;
  flat: number;
  counts: Record<"up_up" | "up_down" | "down_up" | "down_down", number>;
  up_down: { code: string; name: string; eps_chg: number; price_chg: number }[];
  down_up: { code: string; name: string; eps_chg: number; price_chg: number }[];
  sentence: string | null;
}

export interface InsightSectorEarnings {
  as_of: string;
  data_state: { status: "confirmed"; source: string; cadence: string };
  horizons: { id: InsightSectorEarningsHorizon; label: string }[];
  groups: {
    market: "KOSPI" | "KOSDAQ";
    label: string;
    horizons: Record<InsightSectorEarningsHorizon, InsightSectorEarningsSummary>;
  }[];
  rows: InsightSectorEarningsRow[];
  missing: { code: string; name: string; market: string }[];
  method: { tiny_per: number; window_years: number; min_per_days: number; notes: string[] };
}

export type InsightSectorEarningsResponse = InsightSectorEarnings | { as_of: null };

export interface InsightIndexPosition {
  as_of: string;
  data_state: { status: "confirmed"; source: string; cadence: string };
  /** Always the eight groups in reading order. */
  groups: InsightIndexPositionGroup[];
  /** Grouped in group order, then position high to low. */
  rows: InsightIndexPositionRow[];
  excluded: { code: string; name: string; market: string; reason: InsightIndexPositionExclusion }[];
  coverage: {
    master: number;
    master_asof: string | null;
    shown: number;
    excluded: Record<InsightIndexPositionExclusion, number>;
    short: number;
    cut_before_launch: number;
    prices_without_master: number;
    invalid_closes: number;
  };
  method: {
    window_years: number;
    min_years: number;
    year_ago_days: number;
    range_weeks: number;
    edge: number;
    exclusions: { id: InsightIndexPositionExclusion; label: string }[];
    notes: string[];
  };
}

/** Before the first build the API answers 200 with only a null date. */
export type InsightIndexPositionResponse = InsightIndexPosition | { as_of: null };

// ---- Stock position card and flow columns (/stock, spec 2026-12-11 §2·§3; server/module/stock_position.py)

export type StockPositionKind = "common" | "preferred" | "spac";
/** Why a ratio has or lacks a position today. */
export type StockRatioState = "ok" | "short" | "loss" | "no_book" | "unpublished" | "missing";
export type StockWindowBasis = "ten_years" | "listing" | "spac_merger";

/** Price position: levels are adjusted prices in today's won (price return, no dividends); `close` is today's close. */
export interface InsightStockPrice {
  close: number | null;
  basis: StockWindowBasis;
  /** First session of the stock's own history (listing or SPAC merger); null when the ten years are full. */
  origin: string | null;
  window_start: string;
  years: number;
  sessions: number;
  /** Window under three years: no position, median or 5% line. */
  short: boolean;
  pctile: number | null;
  median: number | null;
  p05: number | null;
  high: number | null;
  high_date: string;
  /** Fraction, 0 or below. */
  from_high: number | null;
  range52: number | null;
  range52_low: number | null;
  range52_high: number | null;
  range52_since_origin: boolean;
  year_ago_date: string | null;
  year_ago: number | null;
  chg_1y: number | null;
}

/**
 * The 1-year change split into earnings per share and PER: (1 + chg_1y) = (1 + eps_chg) × (1 + per_chg). The earnings are
 * the fiscal-year figure KRX divides by, which changes once a year in early May.
 */
export interface InsightStockSplit {
  state: "ok" | "tiny" | "loss" | "unpublished" | "rebased" | "new" | "awaiting";
  /** Which end has no PER (loss, unpublished). */
  end: "now" | "then" | "both" | null;
  base_date: string | null;
  eps_chg: number | null;
  per_chg: number | null;
  per_now: number | null;
  per_then: number | null;
  sentence: string | null;
}

/** PER or PBR position on KRX's published values (trailing), days at or below zero dropped. */
export interface InsightStockRatio {
  state: StockRatioState;
  value: number | null;
  pctile: number | null;
  median: number | null;
  p05: number | null;
  /** Days with a value above zero in the window, and days dropped for being at or below zero. */
  days: number | null;
  dropped: number | null;
  /** For `short`: the price window is under three years, or fewer such days than three years of sessions. */
  short_reason: "listing" | "days" | null;
}

/** Foreign holding as a share of listed stock, on the two-decimal rate KRX publishes (spec §5). */
export interface InsightStockForeign {
  /**
   * `collecting`: some trading day of the window is not collected yet, so there is no position.
   * `rebased`: the share count was reset today and KRX's rate moved with it, so no rate is shown.
   */
  state: "ok" | "short" | "collecting" | "rebased" | "awaiting" | "missing";
  value: number | null;
  pctile: number | null;
  median: number | null;
  p05: number | null;
  days: number | null;
  year_ago_date: string | null;
  year_ago: number | null;
  /** Percentage points between the two published rates. */
  chg_1y: number | null;
}

export type StockFlowInvestor = "frgn" | "inst" | "indiv";

/** One investor's net buying in won; a sum is null before the first recorded session after listing. */
export interface InsightStockFlowRow {
  investor: StockFlowInvestor;
  name: string;
  d1: number | null;
  d5: number | null;
  d20: number | null;
  /** 20-session sum over the last session's market cap, as a fraction. */
  pct20: number | null;
  /** Sessions in a row with the last session's sign (+ buying, − selling), up to 260. */
  streak: number;
}

export interface InsightStockFlows {
  as_of: string;
  /** Recorded sessions of the last 20 on which the stock was listed. */
  observed: number;
  rows: InsightStockFlowRow[];
  sentence: string | null;
}

export interface InsightStockPosition {
  as_of: string;
  calculation_version: string;
  data_state: {
    status: "confirmed";
    source: string;
    cadence: string;
    fundamental_as_of: string | null;
    foreign_as_of?: string | null;
    flows_as_of: string;
    flows_source: string;
  };
  /** Price sessions inside the 20-session flow span that have no flows at all; they are skipped, not zero. */
  flows_missing: string[];
  coverage: {
    listed: number;
    common: number;
    preferred: number;
    spac: number;
    short: number;
    ten_years: number;
    listing: number;
    spac_merger: number;
    per: Record<StockRatioState, number>;
    pbr: Record<StockRatioState, number>;
    /** Absent in files from before 2027-01. */
    split?: Record<InsightStockSplit["state"], number>;
    foreign?: Record<InsightStockForeign["state"], number>;
  };
  method: { notes: string[] };
  ticker: string;
  name: string;
  market: string;
  kind: StockPositionKind;
  /** '우선주' or '스팩' for the flow table; null for common stock. */
  tag: string | null;
  status: "ok" | "excluded";
  sentence: string;
  price: InsightStockPrice | null;
  /** Null for preferred shares and SPACs; absent in files from before 2027-01. */
  split?: InsightStockSplit | null;
  per: InsightStockRatio | null;
  pbr: InsightStockRatio | null;
  /** Absent in files built before the holdings were collected. */
  foreign?: InsightStockForeign | null;
  flows: InsightStockFlows;
}

/** A built file without this ticker (no price on the as-of date: delisted, ETF, US). */
export interface InsightStockPositionUnknown {
  as_of: string | null;
  ticker: string;
  status: "unknown";
}

/** Before the first build the API answers 200 with only a null date. */
export type InsightStockPositionResponse = InsightStockPosition | InsightStockPositionUnknown | { as_of: null };

// GET /insight/stock-feed/{ticker} (spec 2026-12-11 §4). News and intraday notes that named the company, kept for 30
// days by the news poller; DART filings of the last year from the evening batch. The two parts fail apart.
export interface StockFeedNews {
  id: string;
  kind: "news";
  title: string;
  publisher: string;
  url: string;
  headline: string;
  update: boolean;
  published_at: string;
}
export interface StockFeedNote {
  id: string;
  kind: "note";
  /** Why the note named this stock. */
  title: string;
  label: EvidenceLabel;
  headline: string;
  chg_pct: number | null;
  sources: DeskArticle["sources"];
  published_at: string;
}
export interface StockFeedNewsPart {
  state: "ready" | "stale" | "awaiting" | "unavailable";
  since: string | null;
  checked_at: string | null;
  days: number;
  items: (StockFeedNews | StockFeedNote)[];
}
export interface StockFeedFiling {
  id: string;
  date: string;
  type: string;
  ownership: boolean;
  /** The form's name. */
  title: string;
  /** What the company wrote after it. */
  detail: string | null;
  /** 기재정정, 이후 정정됨, 철회됨 … */
  marks: string[];
  /** Who filed it, when it was not the company. */
  filer: string | null;
  url: string;
}
export type StockFeedFilingsPart =
  | { state: "awaiting" | "unavailable" }
  | {
      /** none: the list was read and holds nothing for this company. */
      state: "ready" | "none";
      ticker: string;
      as_of: string;
      /** "최근 1년", or since when until a year is collected. */
      period: string;
      sentence: string | null;
      counts: Record<string, number>;
      filings: StockFeedFiling[];
    };
export interface StockFeedResponse {
  ticker: string;
  news: StockFeedNewsPart;
  filings: StockFeedFilingsPart;
}

// GET /insight/value-chain (spec 2026-12-11 value-chain §2–§4, server/module/value_chain.py). Members of four chains
// (반도체·2차전지·조선·방산) grouped into stages by their filed revenue mix. Returns and weights are fractions
// rounded to six digits, amounts are KRW, chain revenue shares are percents. Chains and stages come in the
// classification's order. The batch computes every number and sentence; the screen only picks and formats. A value it
// could not compute is null, never 0.
export type ValueChainPeriodId = "1d" | "1w" | "1m";
/** aggregated: counted in the stage; thin: listed only (20-session average value under 1억); missing: no base-date price. */
export type ValueChainStatus = "aggregated" | "thin" | "missing";

export interface ValueChainPeriod {
  key: ValueChainPeriodId;
  label: string;
  sessions: number;
  /** The session the period's return starts from; null when the prices are shorter than the period. */
  start: string | null;
}

export interface ValueChainCounts {
  members: number;
  aggregated: number;
  thin: number;
  missing: number;
}

/** One stage over one period, counted over the aggregated members with a return and a start cap (n). */
export interface ValueChainStagePeriod {
  n: number;
  /** Weighted by start-of-period market cap. */
  cap_weighted: number | null;
  equal_weighted: number | null;
  up_ratio: number | null;
  /** Fewer than three stocks counted (n < 3), n = 0 included. */
  few: boolean;
  /** The stage's share of the chain's start-of-period cap. */
  chain_weight: number | null;
  contribution: number | null;
  /** The largest member by start-of-period cap and its weight in the stage. */
  top: { ticker: string; name: string; weight: number | null } | null;
}

export interface ValueChainDivergence {
  sentence: string;
  /** The stock with the largest (wᵢ − 1/n)·rᵢ term on the gap's side; equal_weight is 1/n. */
  driver: {
    ticker: string;
    name: string;
    /** null for a member whose stage the filing cannot settle. */
    stage: string | null;
    chain_weight: number | null;
    equal_weight: number | null;
    return: number | null;
    term: number | null;
  };
}

export interface ValueChainChainPeriod {
  n: number;
  cap_weighted: number | null;
  equal_weighted: number | null;
  gap: number | null;
  up_ratio: number | null;
  /** A stage key, or "unstaged" when the 단계 미정 block moved the chain most. */
  lead_stage: string | null;
  /** Always a real stage key (the 단계 미정 block is never a stage); null when no stage was counted. */
  top_stage: string | null;
  /** The chain sentence (§2); null when nothing could be counted in the period. */
  sentence: string | null;
  /** Only when the printed cap-weighted and equal-weighted returns are 3%p or more apart. */
  divergence: ValueChainDivergence | null;
}

export interface ValueChainFlows {
  frgn: number | null;
  inst: number | null;
  net: number | null;
}

export interface ValueChainStageFlows extends ValueChainFlows {
  /** Foreign plus institutional net over the stage's base-date cap (aggregated members). */
  net_to_cap: number | null;
  covered: number;
}

export interface ValueChainStock {
  ticker: string;
  name: string;
  status: ValueChainStatus;
  /** Base-date market cap; null without a base-date price. */
  mktcap: number | null;
  value_20d: number | null;
  returns: Record<ValueChainPeriodId, number | null>;
  /** Foreign and institutional net over the last five flow sessions. */
  flows: ValueChainFlows;
  /** Chain revenue share in percent (50–100); the lower bound when bounds is set. */
  chain_share_pct: number;
  bounds: { lower: number; upper: number } | null;
  period: string;
  rcept_no: string;
  /** The DART filing the share comes from. */
  source_url: string;
  reason: string;
  /**
   * A row with a chain but no stage has products the filing does not tie to one stage. A member whose stage is
   * settled may carry one only when it is too small to change that stage.
   */
  basis: { item: string; share_pct: number; chain: string | null; stage: string | null }[];
  /** The stages the filing leaves open, for a member whose largest stage it cannot settle; null otherwise. */
  stage_candidates: string[] | null;
}

export interface ValueChainStage extends ValueChainCounts {
  key: string;
  name: string;
  /** Base-date cap of the aggregated members; null when none. */
  cap: number | null;
  flows: ValueChainStageFlows;
  periods: Record<ValueChainPeriodId, ValueChainStagePeriod>;
  /** Aggregated first by cap, then thin, then missing. */
  stocks: ValueChainStock[];
}

export interface ValueChainChain extends ValueChainCounts {
  key: string;
  name: string;
  periods: Record<ValueChainPeriodId, ValueChainChainPeriod>;
  stages: ValueChainStage[];
  /**
   * 단계 미정 — members in the chain whose largest stage the filing cannot settle. Counted in the chain's return and
   * member counts, never in a stage. Same shape as a stage (key "unstaged"); null when the chain has none.
   */
  unstaged: ValueChainStage | null;
}

// GET /insight/value-chain/news (spec §5, server/module/value_chain_news.py): the original articles that named a
// stage's stocks inside each return window. Joined at request time, so it fails apart from the report.
export interface ValueChainArticle {
  ticker: string;
  name: string;
  /** The stock's return over the period (fraction). */
  return: number;
  title: string;
  publisher: string;
  url: string;
  published_at: string;
}
export interface ValueChainNewsPeriod {
  from: string;
  to: string;
  /** How much of the window the news was being collected for. */
  covered: "full" | "partial" | "none";
  /** chain key → stage key (or "unstaged") → articles counted and the ones picked (at most two). */
  chains: Record<string, Record<string, { count: number; items: ValueChainArticle[] }>>;
}
export interface InsightValueChainNews {
  state: "ready" | "stale" | "awaiting" | "unavailable";
  as_of: string;
  since: string | null;
  checked_at: string | null;
  periods: Partial<Record<ValueChainPeriodId, ValueChainNewsPeriod>>;
}
export type InsightValueChainNewsResponse = InsightValueChainNews | { as_of: null };

export interface InsightValueChain {
  as_of: string;
  calculation_version: string;
  classification_version: string;
  basis_period: string;
  data_state: { status: "confirmed"; source: string; cadence: string };
  periods: ValueChainPeriod[];
  flows: { sessions: number; start: string | null; end: string | null; missing_sessions: string[] };
  chains: ValueChainChain[];
  coverage: ValueChainCounts & {
    classification_version: string;
    basis_period: string;
    missing_members: { ticker: string; name: string; chain: string; stage: string | null }[];
    excluded: { out: number; insufficient: number };
    warnings: string[];
  };
  method: {
    min_share_pct: number;
    min_value: number;
    value_sessions: number;
    flow_sessions: number;
    few: number;
    gap_pp: number;
    statuses: { id: ValueChainStatus; label: string }[];
    notes: string[];
  };
}

/** Before the first build the API answers 200 with only a null date. */
export type InsightValueChainResponse = InsightValueChain | { as_of: null };

export interface InsightBreadthRow {
  date: string;
  advances: number;
  declines: number;
  unchanged: number;
  new_high_52w: number;
  new_low_52w: number;
  limit_up: number;
  limit_down: number;
  pct_above_ma20: number;
  total_value: number;
}

export interface InsightBreadthResponse {
  as_of: string;
  rows: InsightBreadthRow[];
}

export interface InsightSignalRow {
  ticker: string;
  name: string;
  market: string;
  close: number;
  chg_pct: number;
  mktcap: number;
  investor: InsightInvestor;
  /** Consecutive net-buy (+) / net-sell (−) days. */
  streak: number;
  net_1d: number;
  net_20d: number;
  /** 20d net value / mktcap, in %. */
  intensity_20d: number;
  ret_20d: number;
  divergence: "bull" | "bear" | null;
  /** Five-day net value (KRW) and whether it passes the record's line; absent in files built before 2026-12-30. */
  net_5d?: number | null;
  amount?: "buy" | "sell" | null;
}

export interface InsightSignalsResponse {
  as_of: string;
  rows: InsightSignalRow[];
}

export type InsightSectorPeriod = "1d" | "1w" | "1m" | "3m" | "ytd";

export type MarketGroupKind = "sector" | "theme";
export type MarketGroupMarket = InsightMarket | "ALL";
export interface MarketGroupQuery {
  kind: MarketGroupKind;
  market: MarketGroupMarket;
  period: InsightSectorPeriod;
}
export interface MarketGroupSummary {
  id: string;
  kind: MarketGroupKind;
  market: MarketGroupMarket;
  name: string;
  description: string;
  period: InsightSectorPeriod;
  as_of: string;
  start_date: string | null;
  classification_as_of: string | null;
  source_as_of: string | null;
  reviewed_at: string | null;
  sources: { label: string; url: string }[];
  history_basis: "dated_classification" | "current_representatives";
  return_pct: number | null;
  benchmark_return_pct: number | null;
  excess_pp: number | null;
  benchmark_name: string;
  ret_1d: number | null;
  member_count: number;
  price_covered_count: number;
  daily_covered_count: number;
  period_covered_count: number;
  advancing_count: number;
  declining_count: number;
  unchanged_count: number;
  advancing_pct: number | null;
  median_return_pct: number | null;
  market_cap: number | null;
  market_weight_pct: number | null;
  top3_weight_pct: number | null;
  frgn_net: number | null;
  inst_net: number | null;
  frgn_covered_count: number;
  inst_covered_count: number;
  flow_days: number;
  flows_as_of: string | null;
  fundamentals_as_of: string | null;
}
export interface MarketGroupMember {
  ticker: string;
  name: string;
  meta_id: number | null;
  market: InsightMarket | null;
  sector: string | null;
  close: number | null;
  price_as_of: string | null;
  weight_pct: number | null;
  return_pct: number | null;
  ret_1d: number | null;
  contribution_1d_pp: number | null;
  value: number | null;
  relative_value20: number | null;
  frgn_net: number | null;
  frgn_days: number | null;
  inst_net: number | null;
  inst_days: number | null;
  per: number | null;
  pbr: number | null;
  div: number | null;
  valuation_as_of: string | null;
  basis: string;
}
export interface MarketGroupDetail {
  summary: MarketGroupSummary | null;
  members: MarketGroupMember[];
  history: { date: string; group_pct: number | null; benchmark_pct: number | null }[];
}

export interface InsightSectorHeatmapRow {
  market: InsightMarket;
  sector: string;
  ret_1d: number | null;
  ret_1w: number | null;
  ret_1m: number | null;
  ret_3m: number | null;
  ret_ytd: number | null;
  n_stocks: number;
  /** Sector's share of market cap within its market, in percent (0–100). */
  mktcap_weight: number;
}

export interface InsightSectorHeatmapResponse {
  as_of: string;
  rows: InsightSectorHeatmapRow[];
}

export interface InsightSectorRotationRow {
  date: string;
  market: InsightMarket;
  sector: string;
  index_value: number;
}

export interface InsightSectorRotationResponse {
  as_of: string;
  rows: InsightSectorRotationRow[];
}

export interface InsightValuationRow {
  date: string;
  per: number | null;
  pbr: number | null;
  div: number | null;
}

export interface InsightValuationCurrent {
  per: number | null;
  pbr: number | null;
  div: number | null;
  /** Historical percentile rank, 0–100 (lower = cheaper). */
  pct_rank_per: number | null;
  pct_rank_pbr: number | null;
  n_stocks: number | null;
  fundamental_name_coverage_pct: number | null;
  fundamental_mktcap_coverage_pct: number | null;
  per_name_coverage_pct: number | null;
  per_mktcap_coverage_pct: number | null;
  pbr_name_coverage_pct: number | null;
  pbr_mktcap_coverage_pct: number | null;
  earnings_name_coverage_pct: number | null;
  earnings_mktcap_coverage_pct: number | null;
  non_positive_eps_name_pct: number | null;
  aggregate_earnings_yield_pct: number | null;
}

export interface InsightValuationResponse {
  as_of: string;
  rows: InsightValuationRow[];
  current: InsightValuationCurrent | null;
  calculation_version: string | null;
  percentile_scope: string | null;
}

export interface InsightIndexRow {
  date: string;
  index: InsightMarket;
  close: number;
}

export interface InsightIndexResponse {
  rows: InsightIndexRow[];
}

/** GET /insight/signals/record (spec 2026-12-30): what followed each flow signal shown in the list, after costs. */
export type FlowRecordSignal = "streak" | "strength" | "divergence" | "amount";
export type FlowRecordSide = "buy" | "sell";
export type FlowRecordOutcome = "more" | "less" | "unclear" | "short";

export interface FlowRecordRow {
  signal: FlowRecordSignal;
  side: FlowRecordSide;
  investor: InsightInvestor;
  horizon: number;
  /** Signals whose sale day has come; `closed` of them could be bought and sold. */
  events: number;
  closed: number;
  no_entry: number;
  no_exit: number;
  quarters: number;
  /** Mean return over the same day's equal-weight mean, %p, with its 95% interval. Null without a closed signal. */
  mean: number | null;
  low: number | null;
  high: number | null;
  outside: boolean;
  /** Bought side only: the mean less the round-trip cost. */
  net: number | null;
  median_vs_all: number | null;
  periods: { id: string; n: number; mean: number | null }[];
  verdict: "edge" | "reverse" | "unclear" | "short";
  outcome: FlowRecordOutcome;
}

export interface FlowSignalRecord {
  as_of: string;
  start: string;
  data_state: { status: "confirmed"; source: string; cadence: string };
  labels: {
    signals: Record<FlowRecordSignal, string>;
    sides: Record<FlowRecordSide, string>;
    investors: Record<InsightInvestor, string>;
    periods: Record<string, string>;
    conditions: Record<FlowRecordSignal, string>;
  };
  cost: { tax: number; fee: number; slippage: number; round_trip: number };
  cells: { total: number; judged: number; outside: number; by_chance: number };
  headline: string;
  texts: { signal: FlowRecordSignal; investor: InsightInvestor; buy: string; sell: string; note: string | null }[];
  rows: FlowRecordRow[];
  method: { notes: string[] };
}

export type FlowSignalRecordResponse = FlowSignalRecord | { as_of: null };

// Types for factor lens & factor exposure (Track B)
export type FactorName = "momentum" | "value" | "size" | "lowvol";

export interface FactorCurrentRow {
  factor: FactorName;
  /** Long-short factor spread returns, %. */
  ret_1d: number;
  ret_1w: number;
  ret_1m: number;
  ret_ytd: number;
}

export interface FactorHistoryPoint {
  date: string;
  factor: FactorName;
  /** Cumulative factor-spread index (rebased client-side). */
  cum_index: number;
}

export interface FactorLensResponse {
  as_of: string | null;
  current: FactorCurrentRow[];
  history: FactorHistoryPoint[];
  return_basis: string | null;
  execution_rule: string | null;
  calculation_version: string | null;
  status?: "rebuild_required_or_unavailable";
}

export interface FactorExposureRow {
  factor: FactorName;
  /** Portfolio factor score as a 0–100 percentile of the universe. */
  percentile: number;
}

export interface FactorExposureResponse {
  as_of: string;
  exposures: FactorExposureRow[];
  /** One-line human tilt summary, e.g. "소형·저변동 쏠림". */
  tilt: string;
  /** Present when the request was partially/fully skipped (e.g. US-only). */
  note?: string;
}

// Types for rebalancing signals (Task 5)
export interface RebalSignalItem {
  ticker: string;
  name: string;
  target_weight: number;
  prev_weight: number;
  action: "enter" | "exit" | "keep";
  rank: number | null;
}

export interface RebalSignal {
  port_id: number;
  port_name: string;
  freq: string;
  next_rebal: string;
  is_stale: boolean;
  items: RebalSignalItem[];
}

export interface RebalSignalsResponse {
  as_of: string | null;
  signals: RebalSignal[];
}

// Types for KR intraday market operations (Task 4)
export interface IntradayStockRow {
  ticker: string;
  name: string;
  /** null when the server's non-finite guard (`_r()`) drops a bad value. */
  close: number | null;
  /** null when the server's non-finite guard (`_r()`) drops a bad value. */
  chg_pct: number | null;
  /** Present (possibly null) on top_value/top_movers rows; absent on my.* rows. */
  value?: number | null;
  /** Present only on my.* rows. */
  meta_id?: number;
}

export interface IntradaySectorRow {
  name: string;
  chg_pct: number | null;
  value_krw: number;
  n: number;
  flow: { t: string; chg_pct: number | null }[];
}

export interface IntradaySectorDetail {
  name: string;
  members: (IntradayStockRow & { market: string })[];
}

export interface IntradayMarketResponse {
  active: boolean;
  unavailable_reason?: "missing" | "empty" | "inconsistent" | "stale" | "error";
  is_open?: boolean;
  as_of?: string;
  trade_date?: string;
  indices?: {
    key: string;
    level: number;
    chg_pct: number | null;
    sparkline: { t: string; level: number }[];
  }[];
  breadth?: { advancers: number; decliners: number; unchanged: number };
  sectors?: IntradaySectorRow[];
  /** Optional drilldown, from the same snapshot as the overview. */
  sector_detail?: IntradaySectorDetail;
  top_value?: IntradayStockRow[];
  top_movers?: { up: IntradayStockRow[]; down: IntradayStockRow[] };
  my?: { watchlist: IntradayStockRow[]; holdings: IntradayStockRow[] };
}

// 기관 리서치 '자료' 화면 (ADR-0038) — 서버 /institutions 응답 모양 그대로
export type InstitutionTextStatus =
  | "ok"
  | "empty"
  | "encrypted"
  | "failed"
  | "unsupported"
  | "pending";

export interface InstitutionSeriesCounts {
  total: number;
  ok: number;
  overdue: number;
  stopped: number;
  failed: number;
  /** Series reset or switched on and not visited yet (absent before stage 1-C). */
  waiting?: number;
  /** Series whose health file could not be read (absent before stage 1-C). */
  unreadable?: number;
}

export interface InstitutionStatusResponse {
  state: "ready" | "awaiting";
  generated_at: string | null;
  last_collected_at: string | null;
  checked_at: string | null;
  series: InstitutionSeriesCounts;
  stopped: { series_id: string; firm?: string; title?: string; status: string; reason: string }[];
  documents: number;
}

export interface InstitutionDocItem {
  doc_id: string;
  series_id: string;
  firm: string;
  division: string;
  series_title: string;
  title: string;
  title_source: "pdf_metadata" | "series" | "listing";
  format: string;
  is_data: boolean;
  first_seen_at: string;
  issue_date: string | null;
  /** Publication time stated by a feed or page (listing documents); null otherwise. */
  published_at: string | null;
  /** Already listed when its series was first read, so first seen after it was published. */
  backfill: boolean;
  url: string;
  text_status: InstitutionTextStatus;
  text_error: string;
  pages: number | null;
  /** Podcast episodes: the audio file named by the feed (http(s) only); absent before 1-C. */
  media_url?: string | null;
  media_type?: string | null;
  topics?: { id: string; name: string }[];
  korea?: boolean | null;
  revision_count: number;
  read: boolean;
  saved: boolean;
}

export type InstitutionDocFormat = "documents" | "data" | "all";
export type InstitutionDocState = "all" | "unread" | "saved";

export interface InstitutionDocsParams {
  firm?: string;
  series?: string;
  format?: InstitutionDocFormat;
  state?: InstitutionDocState;
  topic?: string;
  korea?: boolean;
  query?: string;
  offset?: number;
  limit?: number;
}

export interface InstitutionDocsResponse {
  state: "ready" | "awaiting";
  total: number;
  offset: number;
  limit: number;
  items: InstitutionDocItem[];
  body_search_ready?: boolean | null;
  facets: {
    firms: { firm: string; count: number }[];
    series: { series_id: string; title: string; firm: string; count: number }[];
    topics?: { id: string; name: string; count: number }[];
  };
}

export interface InstitutionDocDetail extends InstitutionDocItem {
  channel: string;
  display: string;
  revisions: { sha256: string; seen_at: string; bytes: number | null }[];
  open_default: "original" | "archive";
  original_note: string;
  previous: InstitutionDocItem[];
}

export interface InstitutionArchiveLink {
  url: string;
  expires_at: string;
  filename: string;
  content_type: string;
}

export interface InstitutionTextResponse {
  status: InstitutionTextStatus;
  error: string;
  parser_version: string | null;
  total_pages: number;
  /** Pages of the original: more than total_pages when a long PDF was cut at the page cap. */
  source_pages: number;
  start: number;
  pages: { n: number; text: string }[];
}

export interface InstitutionStateResponse {
  doc_id: string;
  read: boolean;
  saved: boolean;
}

export type InstitutionAnalysisStatus =
  | "ok"
  | "pending"
  | "waiting_text"
  | "waiting_budget"
  | "failed"
  | "held"
  | "not_allowed"
  | "not_applicable"
  | "no_text";

/**
 * Key points, views and forecasts extracted from one revision (ADR-0040), as the reading aid uses
 * them. The response also carries the quoted evidence, which the screen does not show.
 */
/** A cited passage: its page (a PDF page or a part of a web text) and the quoted sentence, which the screens never
 * show; they link the page only (institutions spec 2026-12-10 §3). */
export interface InstitutionEvidence {
  page: number;
  text: string;
}

/** Where our own data stands against one forecast (institutions spec 2026-12-10 §2.2). The server judges; an API
 * from before the checks sends none. */
export interface ForecastCheck {
  state: "open" | "ended" | "awaiting" | "basis_differs" | "observed_only" | "no_data";
  position: "within" | "above" | "below" | null;
  /** open: change still needed to the nearer end; ended: the miss from it. % for levels, %p for rates. */
  distance: number | null;
  distance_unit: "pct" | "pp" | null;
  period_end: string | null;
  /** Weekdays (holidays counted) to the period's end while it runs. */
  weekdays_left: number | null;
  /** Our latest value, or the value at the period's end once it has ended. */
  actual: { value: number; date: string } | null;
}

export interface InstitutionAnalysis {
  status: InstitutionAnalysisStatus;
  /** The prompt version passed the quality acceptance; until then the screen says '검증 중'. */
  verified: boolean;
  prompt_version: string | null;
  scope: "full" | "excerpt" | null;
  source_chars: number;
  analyzed_chars: number;
  pages: number[];
  analyzed_at: string | null;
  /** The first point is the document's main conclusion (v2). */
  summary: { text: string; evidence?: InstitutionEvidence[] }[];
  /** In the topic order of the design (§7.2). */
  views: {
    topic: string;
    topic_name: string;
    /** The topic's three stance names in order; absent from an API before the stance rail. */
    stances?: string[];
    stance: string;
    /** 0, 1, 2: the topic's first, middle and last stance name. */
    stance_index: number;
    horizon: "tactical" | "strategic";
    speaker: "house" | "author" | "guest";
    kind: "house" | "individual";
    reason: string;
    evidence?: InstitutionEvidence[];
  }[];
  mentions: { topic: string; topic_name: string }[];
  forecasts: {
    variable: string;
    variable_name: string;
    period: string;
    basis: string;
    comparable: boolean;
    value: number;
    value_high: number | null;
    unit: string;
    evidence?: InstitutionEvidence[];
    check?: ForecastCheck;
  }[];
  /** A Korean line per mention (v2); v1 results have none and are not shown. */
  korea_mentions: { text?: string; evidence?: InstitutionEvidence[] }[];
}

/** Institutional research alerts (ADR-0039): off until switched on. */
export interface InstitutionAlertSettings {
  /** A stopped series or a silent collector. */
  collection: boolean;
  /** Series whose new issues are announced. */
  series: string[];
  /** Topics whose house-view stance changes are announced. The screens deploy before the API,
   * so the previous API's response, which has neither of these two, reads as both off. */
  topics?: string[];
  /** New annual outlooks of house-view series are announced. */
  outlooks?: boolean;
  /** Web Push is configured and at least one device is subscribed. */
  push_ready: boolean;
}

export const api = createApi({
  reducerPath: "api",
  baseQuery: fetchBaseQuery({
    // 브라우저는 같은 출처의 Next.js 프록시만 호출한다. Lambda URL과 API 키는
    // 서버 Route Handler 안에 남아 클라이언트 번들·네트워크 패널에 노출되지 않는다.
    baseUrl: "/api/backend/",
  }),
  tagTypes: [
    "Strategy",
    "Portfolio",
    "DeskNews",
    "TechFeed",
    "Watchlist",
    "Holdings",
    "Attention",
    "Actions",
    "Journal",
    "Notifications",
    "Research",
    "ResearchStatus",
    "Institutions",
    "InstitutionAlerts",
    "Earnings",
    "PortfolioLedger",
    "Ipo",
  ],
  endpoints: (builder) => ({
    // Query endpoints
    fetchMetaData: builder.query({
      query: () => "/meta",
    }),
    fetchTickers: builder.query({
      query: () => "/meta/tickers",
    }),
    fetchAlgorithms: builder.query({
      query: () => "/backtest/algorithm",
    }),
    fetchStrategies: builder.query({
      query: () => "/backtest/strategy",
      providesTags: ["Strategy"],
    }),
    fetchPriceCoverage: builder.query<PriceCoverageResponse, number[]>({
      query: (metaIds) => `/price/coverage?meta_ids=${metaIds.join(",")}`,
    }),
    fetchStrategyMonthlyNav: builder.query({
      query: () => "/backtest/strategy/monthlynav",
      providesTags: ["Portfolio"],
    }),
    fetchStrategyById: builder.query({
      query: (port_id) => `backtest/strategy/${port_id}`,
      providesTags: ["Strategy"],
    }),
    fetchStNavById: builder.query({
      query: (port_id) => `backtest/strategy/nav/${port_id}`,
      providesTags: ["Portfolio"],
    }),
    fetchStRebalById: builder.query({
      query: (port_id) => `backtest/strategy/rebal/${port_id}`,
      providesTags: ["Portfolio"],
    }),
    fetchBmById: builder.query<StrategyBenchmarkResponse, number>({
      query: (port_id) => `backtest/strategy/bm/${port_id}`,
    }),
    fetchStrategyLiveById: builder.query<StrategyLiveResponse, number>({
      query: (port_id) => `backtest/strategy/live/${port_id}`,
      providesTags: ["Portfolio"],
    }),
    fetchStrategyAnalytics: builder.query<StrategyAnalyticsResponse, number>({
      query: (portId) => `/backtest/strategy/analytics/${portId}`,
      providesTags: ["Portfolio"],
    }),
    fetchMacroInfo: builder.query({
      query: () => "/regime/info",
    }),
    fetchMacroData: builder.query({
      query: () => "/regime/data",
    }),
    fetchRegimePhase: builder.query<RegimePhaseResponse, void>({
      query: () => "/regime/phase",
    }),
    fetchRegimeGauge: builder.query<RegimeGaugeResponse, void>({
      query: () => "/regime/gauge",
    }),
    fetchRegimeKr: builder.query<RegimeKrResponse, void>({
      query: () => "/regime/kr",
    }),
    fetchRegimePolicyRate: builder.query<RegimePolicyRateResponse, void>({
      query: () => "/regime/policy-rate",
    }),
    fetchRegimePhasePerformance: builder.query<
      RegimePhasePerformanceResponse,
      void
    >({
      query: () => "/regime/phase/performance",
    }),
    fetchRegimeBaseRates: builder.query<RegimeBaseRatesResponse, void>({
      query: () => "/regime/base-rates",
    }),

    // Regime model lab endpoints (/regimes) — 산출물이 없으면 200 + RegimeUnavailable
    fetchRegimesBoard: builder.query<
      RegimeBoard | RegimeUnavailable,
      { region: RegimeRegionParam }
    >({
      query: ({ region }) => `/regimes/board?${new URLSearchParams({ region })}`,
    }),
    fetchRegimesCatalog: builder.query<RegimeCatalog | RegimeUnavailable, void>({
      query: () => "/regimes/catalog",
    }),
    fetchRegimeModel: builder.query<
      RegimeModelDetail | RegimeUnavailable,
      { id: string; region: RegimeRegionParam }
    >({
      query: ({ id, region }) =>
        `/regimes/models/${encodeURIComponent(id)}?${new URLSearchParams({ region })}`,
    }),
    fetchRegimeModelSeries: builder.query<
      RegimeSeries | RegimeUnavailable,
      {
        id: string;
        region: RegimeRegionParam;
        mode: RegimeSeriesMode;
        from?: string;
        to?: string;
      }
    >({
      query: ({ id, region, mode, from, to }) => {
        const query = new URLSearchParams({ region, mode });
        if (from) query.set("from", from);
        if (to) query.set("to", to);
        return `/regimes/models/${encodeURIComponent(id)}/series?${query}`;
      },
    }),
    fetchRegimeModelEvaluation: builder.query<
      RegimeEvaluation | RegimeUnavailable,
      { id: string; region: RegimeRegionParam }
    >({
      query: ({ id, region }) =>
        `/regimes/models/${encodeURIComponent(id)}/evaluation?${new URLSearchParams({ region })}`,
    }),
    fetchRegimesMap: builder.query<
      RegimeMap | RegimeUnavailable,
      { region: RegimeRegionParam; question: string }
    >({
      query: ({ region, question }) =>
        `/regimes/map?${new URLSearchParams({ region, question })}`,
    }),

    // Price endpoints for stock search
    fetchSparklines: builder.query<SparklineResponse, string>({
      query: (metaIds) => `/price/sparklines?meta_ids=${metaIds}`,
    }),
    fetchPriceHistory: builder.query<
      PriceHistoryResponse,
      { metaId: number; startDate?: string; endDate?: string }
    >({
      query: ({ metaId, startDate, endDate }) => {
        const params = new URLSearchParams();
        if (startDate) params.append("start_date", startDate);
        if (endDate) params.append("end_date", endDate);
        const queryString = params.toString();
        return `/price/${metaId}${queryString ? `?${queryString}` : ""}`;
      },
    }),
    fetchPriceSummary: builder.query<PriceSummaryResponse, number>({
      query: (metaId) => `/price/${metaId}/summary`,
    }),
    fetchCompareData: builder.query<CompareResponse, { metaIds: string; period?: string }>({
      query: ({ metaIds, period = "1y" }) =>
        `/price/compare?meta_ids=${metaIds}&period=${period}`,
    }),

    // Stock detail / watchlist endpoints
    fetchStockDetail: builder.query<StockDetailResponse, number>({
      query: (metaId) => `/stock/${metaId}`,
      // in_watchlist / holding must refresh when either mutates
      providesTags: ["Watchlist", "Holdings"],
    }),
    fetchStockFundamentals: builder.query<StockFundamentalsResponse, number>({
      query: (metaId) => `/stock/${metaId}/fundamentals`,
    }),
    fetchWatchlist: builder.query<WatchlistResponse, void>({
      query: () => "/watchlist",
      providesTags: ["Watchlist"],
    }),
    addToWatchlist: builder.mutation<
      WatchlistMutationResponse,
      { meta_id: number; note?: string }
    >({
      query: (body) => ({
        url: "/watchlist",
        method: "POST",
        body,
      }),
      invalidatesTags: ["Watchlist", "Attention", "Actions"],
    }),
    removeFromWatchlist: builder.mutation<WatchlistMutationResponse, number>({
      query: (metaId) => ({
        url: `/watchlist/${metaId}`,
        method: "DELETE",
      }),
      invalidatesTags: ["Watchlist", "Attention", "Actions"],
    }),
    updateWatchlist: builder.mutation<
      WatchlistMutationResponse,
      UpdateWatchlistPayload
    >({
      query: ({ meta_id, ...body }) => ({
        url: `/watchlist/${meta_id}`,
        method: "PUT",
        body,
      }),
      invalidatesTags: ["Watchlist", "Attention", "Actions"],
    }),

    // Holdings (real positions) endpoints
    fetchHoldings: builder.query<HoldingsResponse, void>({
      query: () => "/holdings",
      transformResponse: (response: HoldingsResponse) => {
        // 프런트/API가 순차 배포되어도 가격 누락을 0원으로 오인하지 않는다.
        const positions = response.positions.map((position) => ({
          ...position,
          weight:
            position.market_value_krw == null
              ? null
              : (position.weight ?? null),
        }));
        const pricedPositions = positions.filter(
          (position) => position.market_value_krw != null,
        ).length;
        const unpricedPositions = positions.length - pricedPositions;
        return {
          ...response,
          positions,
          summary: {
            ...response.summary,
            asset_alloc: response.summary.asset_alloc ?? [],
            top3_weight: response.summary.top3_weight ?? null,
            effective_positions:
              response.summary.effective_positions ?? null,
            priced_positions:
              response.summary.priced_positions ?? pricedPositions,
            unpriced_positions:
              response.summary.unpriced_positions ?? unpricedPositions,
            valuation_complete:
              response.summary.valuation_complete ?? unpricedPositions === 0,
          },
        };
      },
      providesTags: ["Holdings"],
    }),
    fetchHoldingsRisk: builder.query<HoldingsRiskResponse, void>({
      query: () => "/holdings/risk",
      providesTags: ["Holdings"],
    }),
    fetchPortfolioLedger: builder.query<PortfolioLedgerResponse, void>({
      query: () => "/portfolio-ledger",
      providesTags: ["PortfolioLedger"],
    }),
    addPortfolioLedgerEvent: builder.mutation<
      { event_id: string; created: boolean; summary: LedgerSummary },
      AddLedgerEventPayload
    >({
      query: (body) => ({ url: "/portfolio-ledger", method: "POST", body }),
      invalidatesTags: ["PortfolioLedger", "Holdings", "Attention", "Actions"],
    }),

    fetchOverview: builder.query<OverviewResponse, void>({
      query: () => "/overview",
      providesTags: ["Holdings"],
    }),
    fetchDataStatus: builder.query<DataStatusResponse, void>({
      query: () => "/overview/data-status",
    }),
    fetchLakeStatus: builder.query<LakeStatusResponse, string | void>({
      query: (group) => ({ url: "/overview/lake-status", params: group ? { group } : undefined }),
    }),
    fetchJournal: builder.query<JournalResponse, void>({
      query: () => "/journal",
      providesTags: ["Journal"],
    }),
    createJournal: builder.mutation<
      { entry_id: string; count: number },
      CreateJournalPayload
    >({
      query: (body) => ({ url: "/journal", method: "POST", body }),
      invalidatesTags: ["Journal", "Actions"],
    }),
    reviewJournal: builder.mutation<
      { review_id: string },
      { entry_id: string; outcome: string; lesson?: string }
    >({
      query: ({ entry_id, ...body }) => ({
        url: `/journal/${entry_id}/reviews`,
        method: "POST",
        body,
      }),
      invalidatesTags: ["Journal", "Actions"],
    }),
    addHolding: builder.mutation<HoldingMutationResponse, AddHoldingPayload>({
      query: (body) => ({
        url: "/holdings",
        method: "POST",
        body,
      }),
      invalidatesTags: ["Holdings", "Attention", "Actions"],
    }),
    updateHoldingMetadata: builder.mutation<
      HoldingMutationResponse,
      UpdateHoldingMetadataPayload
    >({
      query: ({ meta_id, ...body }) => ({
        url: `/holdings/${meta_id}/metadata`,
        method: "PUT",
        body,
      }),
      invalidatesTags: ["Holdings", "Attention", "Actions"],
    }),
    removeHolding: builder.mutation<HoldingMutationResponse, number>({
      query: (metaId) => ({
        url: `/holdings/${metaId}`,
        method: "DELETE",
      }),
      invalidatesTags: ["Holdings", "Attention", "Actions"],
    }),

    // Attention ("오늘 주목") endpoint
    fetchAttention: builder.query<AttentionResponse, void>({
      query: () => "/attention",
      providesTags: ["Attention"],
    }),

    fetchActions: builder.query<
      ActionCenterResponse,
      { horizonDays?: number; includeDismissed?: boolean } | void
    >({
      query: (params) => {
        const query = new URLSearchParams();
        if (params?.horizonDays) query.set("horizon_days", String(params.horizonDays));
        if (params?.includeDismissed) query.set("include_dismissed", "true");
        const suffix = query.toString();
        return `/actions${suffix ? `?${suffix}` : ""}`;
      },
      providesTags: ["Actions"],
    }),
    fetchReadingLibrary: builder.query<ReadingLibraryResponse, void>({
      query: () => "/research/library",
    }),
    fetchResearch: builder.query<ResearchFeedResponse, ResearchFeedParams | void>({
      query: (params) => {
        const query = new URLSearchParams();
        if (params?.sourceId) query.set("source_id", params.sourceId);
        if (params?.view && params.view !== "all") query.set("view", params.view);
        if (params?.lane && params.lane !== "core") query.set("lane", params.lane);
        if (params?.query?.trim()) query.set("q", params.query.trim());
        if (params?.entryId) query.set("entry_id", params.entryId);
        if (params?.offset) query.set("offset", String(params.offset));
        if (params?.limit) query.set("limit", String(params.limit));
        const suffix = query.toString();
        return `/research${suffix ? `?${suffix}` : ""}`;
      },
      providesTags: ["Research"],
    }),
    fetchResearchStatus: builder.query<ResearchStatusResponse, void>({
      query: () => "/research/status",
      providesTags: ["ResearchStatus"],
    }),
    acknowledgeResearchSeen: builder.mutation<
      ResearchStatusResponse,
      { through: string }
    >({
      query: (body) => ({
        url: "/research/seen",
        method: "PUT",
        body,
      }),
      invalidatesTags: ["ResearchStatus"],
    }),
    updateResearchReadState: builder.mutation<
      { entry_id: string; is_read: boolean },
      { entryId: string; read: boolean }
    >({
      query: ({ entryId, read }) => ({
        url: `/research/${entryId}/read`,
        method: "PUT",
        body: { read },
      }),
      invalidatesTags: ["Research"],
    }),
    updateResearchSavedState: builder.mutation<
      { entry_id: string; is_saved: boolean },
      { entryId: string; saved: boolean }
    >({
      query: ({ entryId, saved }) => ({
        url: `/research/${entryId}/saved`,
        method: "PUT",
        body: { saved },
      }),
      invalidatesTags: ["Research"],
    }),
    markAllResearchRead: builder.mutation<
      { updated: number; total: number; unread: number; lane: ResearchLane },
      { lane: ResearchLane }
    >({
      query: ({ lane }) => ({
        url: `/research/read/all?lane=${encodeURIComponent(lane)}`,
        method: "PUT",
      }),
      invalidatesTags: ["Research"],
    }),
    fetchInstitutionsStatus: builder.query<InstitutionStatusResponse, void>({
      query: () => "/institutions/status",
      providesTags: ["Institutions"],
    }),
    fetchInstitutionDocs: builder.query<InstitutionDocsResponse, InstitutionDocsParams | void>({
      query: (params) => {
        const query = new URLSearchParams();
        if (params?.firm) query.set("firm", params.firm);
        if (params?.series) query.set("series", params.series);
        if (params?.format && params.format !== "documents") query.set("format", params.format);
        if (params?.state && params.state !== "all") query.set("state", params.state);
        if (params?.topic) query.set("topic", params.topic);
        if (params?.korea !== undefined) query.set("korea", String(params.korea));
        if (params?.query?.trim()) query.set("q", params.query.trim());
        if (params?.offset) query.set("offset", String(params.offset));
        if (params?.limit) query.set("limit", String(params.limit));
        const suffix = query.toString();
        return `/institutions/docs${suffix ? `?${suffix}` : ""}`;
      },
      providesTags: ["Institutions"],
    }),
    fetchInstitutionDoc: builder.query<InstitutionDocDetail, string>({
      query: (docId) => `/institutions/docs/${docId}`,
      providesTags: ["Institutions"],
    }),
    // 서명 링크는 300초만 유효하다 — 화면이 240초마다 다시 받는다.
    fetchInstitutionArchiveLink: builder.query<
      InstitutionArchiveLink,
      { docId: string; sha?: string }
    >({
      query: ({ docId, sha }) =>
        `/institutions/docs/${docId}/archive${sha ? `?sha=${encodeURIComponent(sha)}` : ""}`,
      keepUnusedDataFor: 30,
    }),
    fetchInstitutionText: builder.query<
      InstitutionTextResponse,
      { docId: string; start?: number; count?: number }
    >({
      query: ({ docId, start = 1, count = 10 }) =>
        `/institutions/docs/${docId}/text?start=${start}&count=${count}`,
    }),
    updateInstitutionReadState: builder.mutation<
      InstitutionStateResponse,
      { docId: string; read: boolean }
    >({
      query: ({ docId, read }) => ({
        url: `/institutions/docs/${docId}/read`,
        method: "PUT",
        body: { read },
      }),
      invalidatesTags: ["Institutions"],
    }),
    updateInstitutionSavedState: builder.mutation<
      InstitutionStateResponse,
      { docId: string; saved: boolean }
    >({
      query: ({ docId, saved }) => ({
        url: `/institutions/docs/${docId}/saved`,
        method: "PUT",
        body: { saved },
      }),
      invalidatesTags: ["Institutions"],
    }),
    fetchInstitutionAnalysis: builder.query<InstitutionAnalysis, string>({
      query: (docId) => `/institutions/docs/${docId}/analysis`,
      providesTags: ["Institutions"],
    }),
    fetchInstitutionAlerts: builder.query<InstitutionAlertSettings, void>({
      query: () => "/institutions/alerts",
      providesTags: ["InstitutionAlerts"],
    }),
    updateInstitutionCollectionAlert: builder.mutation<
      InstitutionAlertSettings,
      { enabled: boolean }
    >({
      query: ({ enabled }) => ({
        url: "/institutions/alerts/collection",
        method: "PUT",
        body: { enabled },
      }),
      invalidatesTags: ["InstitutionAlerts"],
    }),
    updateInstitutionSeriesAlert: builder.mutation<
      InstitutionAlertSettings,
      { seriesId: string; enabled: boolean }
    >({
      query: ({ seriesId, enabled }) => ({
        url: `/institutions/alerts/series/${encodeURIComponent(seriesId)}`,
        method: "PUT",
        body: { enabled },
      }),
      invalidatesTags: ["InstitutionAlerts"],
    }),
    updateInstitutionTopicAlert: builder.mutation<
      InstitutionAlertSettings,
      { topic: string; enabled: boolean }
    >({
      query: ({ topic, enabled }) => ({
        url: `/institutions/alerts/topics/${encodeURIComponent(topic)}`,
        method: "PUT",
        body: { enabled },
      }),
      invalidatesTags: ["InstitutionAlerts"],
    }),
    updateInstitutionOutlookAlert: builder.mutation<
      InstitutionAlertSettings,
      { enabled: boolean }
    >({
      query: ({ enabled }) => ({
        url: "/institutions/alerts/outlooks",
        method: "PUT",
        body: { enabled },
      }),
      invalidatesTags: ["InstitutionAlerts"],
    }),
    fetchEarnings: builder.query<
      EarningsResponse,
      { scope?: EarningsScope; days?: number; resultsDays?: number; query?: string } | void
    >({
      query: (params) => {
        const query = new URLSearchParams();
        if (params?.scope) query.set("scope", params.scope);
        if (params?.days) query.set("days", String(params.days));
        if (params?.resultsDays) query.set("results_days", String(params.resultsDays));
        if (params?.query?.trim()) query.set("q", params.query.trim());
        const suffix = query.toString();
        return `/earnings${suffix ? `?${suffix}` : ""}`;
      },
      providesTags: ["Earnings"],
    }),
    updateActionState: builder.mutation<
      { event_id: string; state: ActionState; snoozed_until: string | null },
      { event_id: string; state: ActionState; snoozed_until?: string }
    >({
      query: ({ event_id, ...body }) => ({
        url: `/actions/${event_id}/state`,
        method: "PUT",
        body,
      }),
      invalidatesTags: ["Actions"],
    }),
    fetchIpo: builder.query<IpoResponse, void>({
      query: () => "/ipo",
      providesTags: ["Ipo"],
    }),
    updateIpoPosition: builder.mutation<
      { event_id: string; user: IpoUserInput | null },
      { eventId: string; body: IpoPositionInput }
    >({
      query: ({ eventId, body }) => ({
        url: `/ipo/positions/${encodeURIComponent(eventId)}`,
        method: "PUT",
        body,
      }),
      invalidatesTags: ["Ipo"],
    }),
    fetchNotificationConfig: builder.query<NotificationConfigResponse, void>({
      query: () => "/notifications/config",
      providesTags: ["Notifications"],
    }),
    subscribeNotifications: builder.mutation<
      { subscription_id: string; subscribed: boolean },
      PushSubscriptionPayload
    >({
      query: (body) => ({ url: "/notifications/subscriptions", method: "POST", body }),
      invalidatesTags: ["Notifications"],
    }),
    unsubscribeNotifications: builder.mutation<
      { unsubscribed: boolean },
      { endpoint: string }
    >({
      query: (body) => ({ url: "/notifications/subscriptions", method: "DELETE", body }),
      invalidatesTags: ["Notifications"],
    }),
    sendTestNotification: builder.mutation<
      {
        enabled: boolean;
        subscriptions: number;
        events: number;
        sent: number;
        failed: number;
        disabled: number;
      },
      void
    >({
      query: () => ({ url: "/notifications/test", method: "POST" }),
    }),

    // Market spotlight ("오늘의 신호 종목") endpoint
    fetchSpotlight: builder.query<SpotlightResponse, void>({
      query: () => "/insight/spotlight",
    }),

    // 편집 발행본 — 시장 해설과 뉴스
    fetchMarketDesk: builder.query<MarketDeskResponse, void>({
      query: () => "/market-desk",
    }),
    fetchDeskNews: builder.query<DeskNewsResponse, void>({
      query: () => "/market-desk/news",
      providesTags: ["DeskNews"],
    }),
    fetchDeskNewsStatus: builder.query<DeskNewsStatus, void>({
      query: () => "/market-desk/news/status",
      providesTags: ["DeskNews"],
    }),
    acknowledgeDeskNewsSeen: builder.mutation<DeskNewsStatus, { through: string }>({
      query: (body) => ({ url: "/market-desk/news/seen", method: "PUT", body }),
      // A failed record changes nothing on the server, so there is nothing to read again.
      invalidatesTags: (_result, error) => (error ? [] : ["DeskNews"]),
    }),
    fetchTechFeed: builder.query<TechFeedResponse, void>({
      query: () => "/market-desk/tech",
      providesTags: ["TechFeed"],
    }),
    acknowledgeTechFeedSeen: builder.mutation<{ seen_through: string }, { through: string }>({
      query: (body) => ({ url: "/market-desk/tech/seen", method: "PUT", body }),
      invalidatesTags: (_result, error) => (error ? [] : ["TechFeed"]),
    }),

    // KR insight endpoints (수급·시장폭·신호)
    fetchInsightFlowsTop: builder.query<
      InsightFlowsTopResponse,
      { window: InsightWindow; investor: InsightInvestor }
    >({
      query: ({ window, investor }) =>
        `/insight/flows/top?window=${window}&investor=${investor}`,
    }),
    fetchInsightFlowsMarket: builder.query<
      InsightFlowsMarketResponse,
      { days?: number }
    >({
      query: ({ days = 365 }) => `/insight/flows/market?days=${days}`,
    }),
    fetchInsightFlowsTicker: builder.query<
      InsightFlowsTickerResponse,
      { ticker: string; months?: number }
    >({
      query: ({ ticker, months = 6 }) =>
        `/insight/flows/ticker/${ticker}?months=${months}`,
    }),
    fetchInsightFlowsBrief: builder.query<
      InsightFlowsBriefResponse,
      { investor: InsightFlowsBriefInvestor; market: InsightMarket }
    >({
      query: ({ investor, market }) =>
        `/insight/flows/brief?${new URLSearchParams({ investor, market })}`,
    }),
    fetchInsightEtfFlows: builder.query<InsightEtfFlowsResponse, void>({
      query: () => "/insight/etf-flows",
    }),
    fetchInsightIndexPosition: builder.query<InsightIndexPositionResponse, void>({
      query: () => "/insight/index-position",
    }),
    fetchInsightSectorEarnings: builder.query<InsightSectorEarningsResponse, void>({
      query: () => "/insight/sector-earnings",
    }),
    fetchInsightStockPosition: builder.query<InsightStockPositionResponse, string>({
      query: (ticker) => `/insight/stock-position/${encodeURIComponent(ticker)}`,
    }),
    fetchInsightStockFeed: builder.query<StockFeedResponse, string>({
      query: (ticker) => `/insight/stock-feed/${encodeURIComponent(ticker)}`,
    }),
    fetchInsightValueChain: builder.query<InsightValueChainResponse, void>({
      query: () => "/insight/value-chain",
    }),
    fetchInsightValueChainNews: builder.query<InsightValueChainNewsResponse, void>({
      query: () => "/insight/value-chain/news",
    }),
    fetchInsightBreadth: builder.query<
      InsightBreadthResponse,
      { days?: number; market: InsightMarket }
    >({
      query: ({ days = 365, market }) =>
        `/insight/breadth?days=${days}&market=${market}`,
    }),
    fetchInsightSignals: builder.query<
      InsightSignalsResponse,
      { type: InsightSignalType; investor: InsightInvestor }
    >({
      query: ({ type, investor }) =>
        `/insight/flows/signals?type=${type}&investor=${investor}`,
    }),
    fetchInsightIndex: builder.query<InsightIndexResponse, { days?: number }>({
      query: ({ days = 365 }) => `/insight/index?days=${days}`,
    }),
    fetchIntradayMarket: builder.query<IntradayMarketResponse, { sector: string } | void>({
      query: (args) => args?.sector
        ? `intraday/market?${new URLSearchParams({ sector: args.sector })}`
        : "intraday/market",
    }),
    fetchMarketGroups: builder.query<
      {
        as_of: string | null;
        /** 다른 KR 정산 산출물에 반영된 최신 거래일. */
        market_as_of?: string | null;
        /** 이 판이 최신 거래일보다 늦다. */
        stale?: boolean;
        rows: MarketGroupSummary[];
      },
      MarketGroupQuery
    >({
      query: (args) => `/insight/groups?${new URLSearchParams({ ...args })}`,
    }),
    fetchMarketGroupDetail: builder.query<MarketGroupDetail, MarketGroupQuery & { group: string }>({
      query: (args) => `/insight/groups/detail?${new URLSearchParams({ ...args })}`,
    }),
    fetchInsightSectorHeatmap: builder.query<InsightSectorHeatmapResponse, void>(
      {
        query: () => "/insight/sector/heatmap",
      }
    ),
    fetchInsightSectorRotation: builder.query<
      InsightSectorRotationResponse,
      { months?: number }
    >({
      query: ({ months = 12 }) => `/insight/sector/rotation?months=${months}`,
    }),
    fetchInsightValuation: builder.query<
      InsightValuationResponse,
      { market: InsightMarket }
    >({
      query: ({ market }) => `/insight/valuation?market=${market}`,
    }),
    fetchFlowSignalRecord: builder.query<FlowSignalRecordResponse, void>({
      query: () => "/insight/signals/record",
    }),
    fetchInsightFactors: builder.query<FactorLensResponse, void>({
      query: () => "/insight/factors",
    }),
    // POST query: auto-fetches for a holdings meta_id set; server skips US.
    fetchInsightFactorExposure: builder.query<
      FactorExposureResponse,
      number[]
    >({
      query: (metaIds) => ({
        url: "/insight/factor-exposure",
        method: "POST",
        body: { meta_id: metaIds },
      }),
    }),

    // Rebalancing signals (next rebalancing window)
    fetchRebalSignals: builder.query<RebalSignalsResponse, void>({
      query: () => "/backtest/rebal-signals",
    }),

    // Mutation endpoints
    runBacktest: builder.mutation<BacktestRunResult, BacktestPayload>({
      query: (payload) => ({
        url: "/backtest",
        method: "POST",
        body: payload,
      }),
    }),
    runBacktestFromWeights: builder.mutation<BacktestRunResult, FromWeightsPayload>({
      query: (payload) => ({
        url: "/backtest/from-weights",
        method: "POST",
        body: payload,
      }),
    }),
    saveStrategy: builder.mutation<SaveStrategyResponse, SaveStrategyPayload>({
      query: (payload) => ({
        url: "/backtest/savestrategy",
        method: "POST",
        body: payload,
      }),
      invalidatesTags: ["Strategy", "Portfolio"],
    }),
    setStrategyStatus: builder.mutation<
      { port_id: number; status: string },
      { portId: number; status: "saved" | "active" }
    >({
      query: ({ portId, status }) => ({
        url: `/backtest/strategy/${portId}/status`,
        method: "POST",
        body: { status },
      }),
      invalidatesTags: ["Strategy", "Actions"],
    }),

    // Optimization endpoints
    calculateEfficientFrontier: builder.mutation<EfficientFrontierResponse, OptimizationPayload>({
      query: (payload) => ({
        url: "/optimization/efficient-frontier",
        method: "POST",
        body: payload,
      }),
    }),
    calculateRiskParity: builder.mutation<OptimizedPortfolio, OptimizationPayload>({
      query: (payload) => ({
        url: "/optimization/risk-parity",
        method: "POST",
        body: payload,
      }),
    }),
    calculateCorrelation: builder.mutation<CorrelationResponse, CorrelationPayload>({
      query: (payload) => ({
        url: "/optimization/correlation",
        method: "POST",
        body: payload,
      }),
    }),

  }),
});

export const {
  // Query hooks
  useFetchMetaDataQuery,
  useFetchTickersQuery,
  useFetchAlgorithmsQuery,
  useFetchStrategiesQuery,
  useFetchPriceCoverageQuery,
  useFetchStrategyMonthlyNavQuery,
  useFetchStrategyByIdQuery,
  useFetchStNavByIdQuery,
  useFetchStRebalByIdQuery,
  useFetchBmByIdQuery,
  useFetchStrategyLiveByIdQuery,
  useFetchStrategyAnalyticsQuery,
  useFetchMacroInfoQuery,
  useFetchMacroDataQuery,
  useFetchRegimePhaseQuery,
  useFetchRegimeGaugeQuery,
  useFetchRegimeKrQuery,
  useFetchRegimePolicyRateQuery,
  useFetchRegimePhasePerformanceQuery,
  useFetchRegimeBaseRatesQuery,
  // Regime model lab hooks (/regimes)
  useFetchRegimesBoardQuery,
  useFetchRegimesCatalogQuery,
  useFetchRegimeModelQuery,
  useFetchRegimeModelSeriesQuery,
  useFetchRegimeModelEvaluationQuery,
  useFetchRegimesMapQuery,
  // Price/Stock search hooks
  useFetchSparklinesQuery,
  useFetchPriceHistoryQuery,
  useFetchPriceSummaryQuery,
  useFetchCompareDataQuery,
  // Stock detail / watchlist hooks
  useFetchStockDetailQuery,
  useFetchStockFundamentalsQuery,
  useFetchWatchlistQuery,
  useAddToWatchlistMutation,
  useRemoveFromWatchlistMutation,
  useUpdateWatchlistMutation,
  // Holdings hooks
  useFetchHoldingsQuery,
  useFetchHoldingsRiskQuery,
  useFetchPortfolioLedgerQuery,
  useAddPortfolioLedgerEventMutation,
  useFetchOverviewQuery,
  useFetchDataStatusQuery,
  useFetchLakeStatusQuery,
  useFetchJournalQuery,
  useCreateJournalMutation,
  useReviewJournalMutation,
  useAddHoldingMutation,
  useUpdateHoldingMetadataMutation,
  useRemoveHoldingMutation,
  // Attention hook
  useFetchAttentionQuery,
  useFetchActionsQuery,
  useFetchReadingLibraryQuery,
  useFetchResearchQuery,
  useFetchResearchStatusQuery,
  useAcknowledgeResearchSeenMutation,
  useUpdateResearchReadStateMutation,
  useUpdateResearchSavedStateMutation,
  useMarkAllResearchReadMutation,
  useFetchInstitutionsStatusQuery,
  useFetchInstitutionDocsQuery,
  useFetchInstitutionDocQuery,
  useFetchInstitutionArchiveLinkQuery,
  useFetchInstitutionTextQuery,
  useUpdateInstitutionReadStateMutation,
  useUpdateInstitutionSavedStateMutation,
  useFetchInstitutionAnalysisQuery,
  useFetchInstitutionAlertsQuery,
  useUpdateInstitutionCollectionAlertMutation,
  useUpdateInstitutionSeriesAlertMutation,
  useUpdateInstitutionTopicAlertMutation,
  useUpdateInstitutionOutlookAlertMutation,
  useFetchEarningsQuery,
  useUpdateActionStateMutation,
  useFetchIpoQuery,
  useUpdateIpoPositionMutation,
  useFetchNotificationConfigQuery,
  useSubscribeNotificationsMutation,
  useUnsubscribeNotificationsMutation,
  useSendTestNotificationMutation,
  // Market spotlight hook
  useFetchSpotlightQuery,
  // News hooks
  useFetchMarketDeskQuery,
  useFetchDeskNewsQuery,
  useFetchDeskNewsStatusQuery,
  useAcknowledgeDeskNewsSeenMutation,
  useFetchTechFeedQuery,
  useAcknowledgeTechFeedSeenMutation,
  // KR insight hooks
  useFetchInsightFlowsTopQuery,
  useFetchInsightFlowsMarketQuery,
  useFetchInsightFlowsTickerQuery,
  useFetchInsightFlowsBriefQuery,
  useFetchInsightEtfFlowsQuery,
  useFetchInsightIndexPositionQuery,
  useFetchInsightSectorEarningsQuery,
  useFetchInsightStockPositionQuery,
  useFetchInsightStockFeedQuery,
  useFetchInsightValueChainQuery,
  useFetchInsightValueChainNewsQuery,
  useFetchInsightBreadthQuery,
  useFetchInsightSignalsQuery,
  useFetchInsightIndexQuery,
  useFetchIntradayMarketQuery,
  useFetchInsightSectorHeatmapQuery,
  useFetchMarketGroupsQuery,
  useFetchMarketGroupDetailQuery,
  useFetchInsightSectorRotationQuery,
  useFetchInsightValuationQuery,
  useFetchFlowSignalRecordQuery,
  useFetchInsightFactorsQuery,
  useFetchInsightFactorExposureQuery,
  // Rebalancing signals hook
  useFetchRebalSignalsQuery,
  // Mutation hooks
  useRunBacktestMutation,
  useRunBacktestFromWeightsMutation,
  useSaveStrategyMutation,
  useSetStrategyStatusMutation,
  // Optimization hooks
  useCalculateEfficientFrontierMutation,
  useCalculateRiskParityMutation,
  useCalculateCorrelationMutation,
} = api;
