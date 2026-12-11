/**
 * Korean names for the category codes on action and attention items (design layer 2 §3). The server sends
 * codes such as "macro" or "strategy"; an unknown code shows as it came.
 */
const CATEGORY_LABEL: Record<string, string> = {
  data: "데이터",
  earnings: "실적",
  filing: "공시",
  holding: "보유 종목",
  ipo: "공모주",
  journal: "판단 기록",
  macro: "경제 지표",
  market: "시장",
  price: "가격",
  signal: "수급 신호",
  strategy: "전략",
  watchlist: "관심종목",
};

export const categoryLabel = (category: string | null | undefined): string =>
  category ? (CATEGORY_LABEL[category] ?? category) : "";
