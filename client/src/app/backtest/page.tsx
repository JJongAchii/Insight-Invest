import { redirect } from "next/navigation";

/** /backtest 자체 화면은 없다 — 저장된 결과 목록으로 보낸다. */
export default function BacktestIndexPage() {
  redirect("/backtest/strategy_list");
}
