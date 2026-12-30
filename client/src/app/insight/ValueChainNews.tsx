"use client";

import React, { useId, useMemo } from "react";
import Link from "next/link";
import { ArrowUpRight } from "lucide-react";

import {
  useFetchInsightValueChainNewsQuery,
  useFetchMetaDataQuery,
  type InsightValueChainNews,
  type InsightValueChainNewsResponse,
  type ValueChainArticle,
  type ValueChainChain,
  type ValueChainPeriod,
} from "@/state/api";
import { DataState, PanelHeader, fmtSignedRatio } from "@/components/info";
import EmptyState from "@/components/ui/EmptyState";
import ErrorState from "@/components/ui/ErrorState";
import LoadingState from "@/components/ui/LoadingState";
import { stampText } from "@/lib/stockFeed.mjs";
import { signOf, stockHref } from "@/lib/valueChain.mjs";
import { newsCoverage, newsStages, newsTitle } from "@/lib/valueChainNews.mjs";

// Spec 2026-12-11 value-chain §5: under the station map, the original articles that named a stage's stocks inside the
// return window. The server picks them; this block lays them out in the map's order and never calls them the cause.

const TONE = { 1: "metric-positive", [-1]: "metric-negative", 0: "num text-ink-secondary" } as const;
const isAnswer = (value: InsightValueChainNewsResponse | undefined): value is InsightValueChainNews =>
  Boolean(value && "state" in value);

function Article({ item, metaId }: { item: ValueChainArticle; metaId: number | undefined }) {
  const change = fmtSignedRatio(item.return, 1);
  return (
    <li className="min-w-0">
      <a href={item.url} target="_blank" rel="noopener noreferrer"
        className="break-keep text-body font-medium text-ink underline-offset-2 [overflow-wrap:anywhere] hover:underline">
        {item.title} <ArrowUpRight size={13} aria-hidden className="inline align-[-1px] text-ink-muted" />
      </a>
      <p className="mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-meta leading-5 text-ink-muted">
        <span className="whitespace-nowrap">
          <Link href={stockHref(item.ticker, metaId)} className="text-ink-secondary underline underline-offset-2 hover:text-ink">{item.name}</Link>{" "}
          <span className={TONE[signOf(change)]}>{change}</span>
        </span>
        <span aria-hidden>·</span>
        <span>{item.publisher}</span>
        <span aria-hidden>·</span>
        <time dateTime={item.published_at} className="whitespace-nowrap">{stampText(item.published_at)}</time>
      </p>
    </li>
  );
}

function Stages({ chain, news, period }: { chain: ValueChainChain; news: InsightValueChainNews; period: ValueChainPeriod }) {
  const { data: metaData } = useFetchMetaDataQuery({});
  const metaIds = useMemo(() => {
    const rows = (metaData as { ticker: string; meta_id: number; iso_code?: string }[] | undefined) ?? [];
    return new Map(rows.filter((row) => row.iso_code === "KR").map((row) => [row.ticker, row.meta_id]));
  }, [metaData]);
  const titleId = useId();
  const part = news.periods[period.key];
  if (!part) return null;
  const rows = newsStages(chain, part);
  const coverage = newsCoverage(part.covered, news.since);
  return (
    <section aria-labelledby={titleId} className="min-w-0 space-y-4 rounded-xl border border-edge bg-surface p-4" data-covered={part.covered}>
      <PanelHeader id={titleId} size="section" level={3} eyebrow={`단계별 보도 · ${period.label}`}
        title={part.covered === "none" ? "이 기간의 뉴스는 아직 없습니다" : newsTitle(chain, rows)} />
      <DataState compact status={news.state === "stale" ? "delayed" : "confirmed"} statusLabel={news.state === "stale" ? "확인 지연" : "수집 중"}
        asOf={`${stampText(news.checked_at)}까지 확인`} source="편집팀 뉴스" />
      {coverage && <p className="break-keep text-table leading-5 text-ink-secondary" data-testid="value-chain-news-coverage">{coverage}</p>}
      {rows.length > 0 && (
        <ol aria-label="단계별 보도" className="divide-y divide-edge">
          {rows.map((row) => (
            <li key={row.key} data-stage={row.key} className="grid min-w-0 gap-x-4 gap-y-2 py-3 first:pt-0 last:pb-0 sm:grid-cols-[9rem_minmax(0,1fr)]">
              <p className="break-keep text-table font-medium text-ink-secondary">
                {row.name} <span className="num whitespace-nowrap text-meta font-normal text-ink-muted">{row.count}건</span>
              </p>
              <ul className="min-w-0 space-y-3">
                {row.items.map((item) => <Article key={item.url} item={item} metaId={metaIds.get(item.ticker)} />)}
              </ul>
            </li>
          ))}
        </ol>
      )}
      <p className="break-keep text-meta leading-5 text-ink-muted">
        {period.label} 수익률과 같은 기간에 회사 이름이 제목에 나온 글입니다. 단계 시가총액을 많이 움직인 종목부터 두 건까지 싣습니다.
        같은 때 나온 글일 뿐, 움직인 까닭으로 확인한 것은 아닙니다.
      </p>
    </section>
  );
}

export default function ValueChainNews({ chain, period, asOf }: { chain: ValueChainChain; period: ValueChainPeriod; asOf: string }) {
  const { data, error, refetch } = useFetchInsightValueChainNewsQuery();
  const news = isAnswer(data) ? data : undefined;
  let body: React.ReactNode;
  if ((!data && error) || news?.state === "unavailable") {
    body = <div className="card"><ErrorState message="단계별 보도를 불러오지 못했습니다" onRetry={refetch} /></div>;
  } else if (!data) {
    body = <LoadingState label="단계별 보도를 불러오는 중…" />;
  } else if (!news || news.state === "awaiting") {
    body = (
      <div className="card" role="status">
        <EmptyState title="단계별 보도를 아직 모으지 않았습니다" hint="첫 확인이 끝나면 단계마다 종목이 나온 원문 기사를 보여 드립니다." />
      </div>
    );
  } else if (news.as_of !== asOf) {
    body = (
      <div className="card" role="status">
        <EmptyState title="보도와 노선도의 기준일이 다릅니다" hint="새 회차가 막 올라왔습니다. 화면을 새로 열면 같은 날 자료로 맞춰집니다." />
      </div>
    );
  } else {
    body = <Stages chain={chain} news={news} period={period} />;
  }
  return <div data-testid="value-chain-news" data-state={news?.state ?? (data ? "awaiting" : error ? "error" : "loading")} className="min-w-0">{body}</div>;
}
