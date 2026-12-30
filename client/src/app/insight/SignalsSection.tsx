"use client";

import React, { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  InsightInvestor,
  InsightSignalRow,
  InsightSignalType,
  useFetchInsightSignalsQuery,
  useFetchMetaDataQuery,
} from "@/state/api";
import Card from "@/components/ui/Card";
import InfoTip from "@/components/ui/InfoTip";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import { krwUnitFor } from "@/components/info/format";
import {
  fmtEok,
  fmtJo,
  fmtPct,
  MarketBadge,
  Segmented,
  signClass,
} from "./format";
import SignalRecordPanel from "./SignalRecordPanel";

const MAX_ROWS = 30;

const TYPE_OPTIONS: { id: InsightSignalType; label: string }[] = [
  { id: "streak", label: "연속" },
  { id: "intensity", label: "강도" },
  { id: "divergence", label: "엇갈림" },
  { id: "amount", label: "금액" },
];

const INVESTOR_OPTIONS: { id: InsightInvestor; label: string }[] = [
  { id: "frgn", label: "외국인" },
  { id: "inst", label: "기관" },
];

const HELP_KEYS: Record<InsightSignalType, string> = {
  streak: "signal.streak",
  intensity: "signal.intensity",
  divergence: "signal.divergence",
  amount: "signal.amount",
};

const CAPTIONS: Record<InsightSignalType, string> = {
  streak: "여러 거래일 이어서 순매수하거나 순매도한 종목입니다. 과거 성적은 10거래일 이상 이어진 경우만 셉니다.",
  intensity: "최근 20거래일 순매수를 시가총액으로 나눈 값이 큰 종목입니다. 과거 성적은 1% 이상만 셉니다.",
  divergence: "최근 20거래일 동안 주가가 내렸는데 사들인 종목과, 올랐는데 판 종목입니다.",
  amount: "최근 5거래일 순매수나 순매도가 30억 원과 시가총액의 0.2% 중 큰 금액을 넘은 종목입니다.",
};

const NameCell: React.FC<{ row: InsightSignalRow }> = ({ row }) => (
  <td className="table-cell">
    <span className="font-medium text-ink">{row.name}</span>
    <span className="ml-1.5 text-meta text-ink-muted num">{row.ticker}</span>
  </td>
);

/** Flow signal tables: consecutive-day streaks, 20d intensity, price/flow divergence. */
const SignalsSection: React.FC = () => {
  const router = useRouter();
  const [type, setType] = useState<InsightSignalType>("streak");
  const [investor, setInvestor] = useState<InsightInvestor>("frgn");

  const { data, isLoading, error, refetch } = useFetchInsightSignalsQuery({
    type,
    investor,
  });

  const rows = (
    type === "divergence"
      ? (data?.rows ?? []).filter((r) => r.divergence !== null)
      : (data?.rows ?? [])
  ).slice(0, MAX_ROWS);
  const mktcapUnit = krwUnitFor(rows.map((row) => row.mktcap));

  // Signal rows only carry tickers; resolve meta_id via the cached meta list.
  const { data: metaData } = useFetchMetaDataQuery({});
  const tickerToMetaId = useMemo(() => {
    const map = new Map<string, number>();
    const metaRows =
      (metaData as { ticker: string; meta_id: number }[] | undefined) ?? [];
    for (const row of metaRows) map.set(row.ticker, row.meta_id);
    return map;
  }, [metaData]);

  const goToStock = (row: InsightSignalRow) => {
    const metaId = tickerToMetaId.get(row.ticker);
    if (metaId !== undefined) {
      router.push(`/stock/${metaId}`);
    } else {
      router.push(`/stocksearch?q=${encodeURIComponent(row.name)}`);
    }
  };

  return (
    <Card
      title="수급 신호"
      action={
        <div className="flex flex-wrap items-center gap-3">
          {data?.as_of && (
            <span className="text-meta text-ink-muted num">
              기준 {data.as_of}
            </span>
          )}
          <Segmented
            options={INVESTOR_OPTIONS}
            value={investor}
            onChange={setInvestor}
          />
          <Segmented options={TYPE_OPTIONS} value={type} onChange={setType} />
        </div>
      }
    >
      <div className="mb-4">
        <SignalRecordPanel type={type} investor={investor} />
      </div>
      {error ? (
        <ErrorState message="수급 신호를 불러오지 못했습니다" onRetry={refetch} />
      ) : isLoading || !data ? (
        <LoadingState label="수급 신호를 불러오는 중..." />
      ) : rows.length === 0 ? (
        <EmptyState
          title="조건에 맞는 신호가 없습니다"
          hint="조건을 충족하는 종목이 없습니다"
        />
      ) : (
        <div className="flex flex-col gap-3">
          <p className="text-meta text-ink-muted flex items-center gap-1.5">
            <span>{CAPTIONS[type]}</span>
            <InfoTip helpKey={HELP_KEYS[type]} />
          </p>
          <div className="overflow-x-auto">
            {type === "streak" && (
              <table className="w-full text-sm">
                <thead>
                  <tr className="table-header">
                    <th className="py-2.5 px-3 text-left rounded-l-lg">종목</th>
                    <th className="py-2.5 px-3 text-left">시장</th>
                    <th className="py-2.5 px-3 text-right">연속</th>
                    <th className="py-2.5 px-3 text-right">20일 순매수</th>
                    <th className="py-2.5 px-3 text-right rounded-r-lg">등락</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr
                      key={row.ticker}
                      className="table-row cursor-pointer"
                      onClick={() => goToStock(row)}
                    >
                      <NameCell row={row} />
                      <td className="table-cell">
                        <MarketBadge market={row.market} />
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.streak)}>
                          {row.streak > 0
                            ? `${row.streak}일 연속 순매수`
                            : `${Math.abs(row.streak)}일 연속 순매도`}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.net_20d)}>
                          {fmtEok(row.net_20d)}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.chg_pct)}>
                          {fmtPct(row.chg_pct)}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {type === "intensity" && (
              <table className="w-full text-sm">
                <thead>
                  <tr className="table-header">
                    <th className="py-2.5 px-3 text-left rounded-l-lg">종목</th>
                    <th className="py-2.5 px-3 text-left">시장</th>
                    <th className="py-2.5 px-3 text-right">20일 강도</th>
                    <th className="py-2.5 px-3 text-right">20일 순매수</th>
                    <th className="py-2.5 px-3 text-right">시가총액</th>
                    <th className="py-2.5 px-3 text-right rounded-r-lg">등락</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr
                      key={row.ticker}
                      className="table-row cursor-pointer"
                      onClick={() => goToStock(row)}
                    >
                      <NameCell row={row} />
                      <td className="table-cell">
                        <MarketBadge market={row.market} />
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.intensity_20d)}>
                          {fmtPct(row.intensity_20d)}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.net_20d)}>
                          {fmtEok(row.net_20d)}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className="num text-ink-secondary">
                          {fmtJo(row.mktcap, mktcapUnit)}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.chg_pct)}>
                          {fmtPct(row.chg_pct)}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {type === "divergence" && (
              <table className="w-full text-sm">
                <thead>
                  <tr className="table-header">
                    <th className="py-2.5 px-3 text-left rounded-l-lg">종목</th>
                    <th className="py-2.5 px-3 text-left">시장</th>
                    <th className="py-2.5 px-3 text-left">신호</th>
                    <th className="py-2.5 px-3 text-right">20일 수익률</th>
                    <th className="py-2.5 px-3 text-right">20일 강도</th>
                    <th className="py-2.5 px-3 text-right rounded-r-lg">
                      20일 순매수
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr
                      key={row.ticker}
                      className="table-row cursor-pointer"
                      onClick={() => goToStock(row)}
                    >
                      <NameCell row={row} />
                      <td className="table-cell">
                        <MarketBadge market={row.market} />
                      </td>
                      <td className="table-cell">
                        {row.divergence === "bull" ? (
                          <span className="badge-neutral">내렸는데 샀음</span>
                        ) : (
                          <span className="badge-neutral">올랐는데 팔았음</span>
                        )}
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.ret_20d)}>
                          {fmtPct(row.ret_20d)}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.intensity_20d)}>
                          {fmtPct(row.intensity_20d)}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.net_20d)}>
                          {fmtEok(row.net_20d)}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {type === "amount" && (
              <table className="w-full text-sm">
                <thead>
                  <tr className="table-header">
                    <th className="py-2.5 px-3 text-left rounded-l-lg">종목</th>
                    <th className="py-2.5 px-3 text-left">시장</th>
                    <th className="py-2.5 px-3 text-right">5일 순매수</th>
                    <th className="py-2.5 px-3 text-right">시총 대비</th>
                    <th className="py-2.5 px-3 text-right">시가총액</th>
                    <th className="py-2.5 px-3 text-right rounded-r-lg">등락</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr
                      key={row.ticker}
                      className="table-row cursor-pointer"
                      onClick={() => goToStock(row)}
                    >
                      <NameCell row={row} />
                      <td className="table-cell">
                        <MarketBadge market={row.market} />
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.net_5d)}>{fmtEok(row.net_5d)}</span>
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.net_5d)}>
                          {fmtPct(row.net_5d == null ? null : (row.net_5d / row.mktcap) * 100)}
                        </span>
                      </td>
                      <td className="table-cell text-right">
                        <span className="num text-ink-secondary">{fmtJo(row.mktcap, mktcapUnit)}</span>
                      </td>
                      <td className="table-cell text-right">
                        <span className={signClass(row.chg_pct)}>{fmtPct(row.chg_pct)}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}
    </Card>
  );
};

export default SignalsSection;
