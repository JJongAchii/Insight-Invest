import { fmtKoCount, fmtNumber, type KrwUnit } from "@/components/info/format";

export type SupportedMarket = "KR" | "US";

export const marketOf = (isoCode?: string | null): SupportedMarket =>
  isoCode === "KR" ? "KR" : "US";

export const formatPrice = (
  value: number | null | undefined,
  isoCode?: string | null
): string => {
  if (typeof value !== "number" || Number.isNaN(value)) return "—";
  const market = marketOf(isoCode);
  return new Intl.NumberFormat(market === "KR" ? "ko-KR" : "en-US", {
    style: "currency",
    currency: market === "KR" ? "KRW" : "USD",
    maximumFractionDigits: market === "KR" ? 0 : 2,
  }).format(value);
};

export const formatMarketCap = (
  value: number | null | undefined,
  isoCode?: string | null,
  /** A table column's one unit (krwUnitFor over the column's values in the same currency). */
  columnUnit?: KrwUnit
): string => {
  if (typeof value !== "number" || Number.isNaN(value)) return "—";
  // Both markets read in Korean units: 1.2조원, 8,120억원; 3.1조 달러, 350억 달러.
  const unit = marketOf(isoCode) === "KR" ? "원" : " 달러";
  if (columnUnit) {
    // In a 억 column a size under 1억 keeps one decimal so it does not read 0; a size of 0 reads 0억 or 0조.
    const text =
      columnUnit === "조" ? fmtNumber(value / 1e12, 1) : fmtNumber(value / 1e8, Math.abs(value) < 1e8 ? 1 : 0);
    return `${Number(text.replace(/,/g, "")) === 0 ? "0" : text}${columnUnit}${unit}`;
  }
  if (value >= 1e12) return `${fmtNumber(value / 1e12, 1)}조${unit}`;
  if (value >= 1e8) return `${fmtNumber(value / 1e8, 0)}억${unit}`;
  if (value >= 1e4 && unit !== "원") return `${fmtNumber(value / 1e4, 0)}만${unit}`;
  return `${fmtNumber(value, 0)}${unit.trim()}`;
};

/** Share counts in 억 and 만: 59억 6,978만. */
/** The asset type code in words: "STOCK" → "주식"; ETF and other codes stay as they are. */
export const securityTypeLabel = (type: string | null | undefined): string =>
  !type ? "—" : type.toUpperCase() === "STOCK" ? "주식" : type;

export const formatShares = (value: number | null | undefined): string => {
  if (typeof value !== "number" || Number.isNaN(value)) return "—";
  return fmtKoCount(value);
};

const REFERENCE_SOURCE_LABELS: Record<string, string> = {
  krx_stock_master: "KRX 종목 기본정보",
  krx_etf_meta: "KRX ETF 기본정보",
  krx_reported_aum: "KRX 공시 순자산",
  krx_shares_x_nav: "KRX 상장좌수 × NAV",
  massive_ticker_details: "Massive 종목 상세",
  massive_close_x_weighted_shares: "Massive 종가 × 가중 발행주식수",
  estimate_close_x_share_class_shares:
    "Massive 종가 × 클래스별 발행좌수 (추정)",
};

export const formatReferenceSource = (value?: string | null): string => {
  if (!value) return "—";
  return REFERENCE_SOURCE_LABELS[value] ?? value.replaceAll("_", " ");
};

export const formatDate = (value?: string | null): string => {
  if (!value) return "—";
  const dateOnly = value.slice(0, 10);
  const date = new Date(`${dateOnly}T00:00:00`);
  if (Number.isNaN(date.getTime())) return dateOnly;
  return new Intl.DateTimeFormat("ko-KR", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(date);
};

export const formatChartDate = (value?: string | null): string => {
  if (!value) return "";
  const date = value.slice(0, 10);
  return date.length === 10 ? `${date.slice(5, 7)}.${date.slice(8, 10)}` : date;
};
