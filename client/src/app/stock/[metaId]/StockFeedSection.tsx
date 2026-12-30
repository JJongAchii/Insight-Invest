"use client";

import React, { useState } from "react";
import { ArrowUpRight } from "lucide-react";

import {
  useFetchInsightStockFeedQuery,
  type StockFeedFiling,
  type StockFeedFilingsPart,
  type StockFeedNews,
  type StockFeedNewsPart,
  type StockFeedNote,
} from "@/state/api";
import { ClaimTag, DataState, MethodNote, PanelHeader, fmtSignedPct } from "@/components/info";
import EmptyState from "@/components/ui/EmptyState";
import ErrorState from "@/components/ui/ErrorState";
import LoadingState from "@/components/ui/LoadingState";
import { claimOf } from "@/lib/homeDevices.mjs";
import { countChips, filingsShown, newsHeading, newsSpan, stampText } from "@/lib/stockFeed.mjs";
import { dayText } from "@/lib/stockPosition.mjs";
import { signClass } from "../../insight/format";

// News, intraday notes and DART filings of a domestic stock (spec 2026-12-11 §4). The publisher's own title comes
// first and links to the original; the desk's sentence sits under it. Nothing here judges what a filing means.

const FIRST_ROWS = 8;
const ROW = "min-w-0 border-t border-edge py-3 first:border-t-0 first:pt-0 last:pb-0";
const TITLE = "break-keep [overflow-wrap:anywhere] text-body font-medium text-ink underline-offset-2 hover:underline";
const META = "mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-meta leading-5 text-ink-muted";

function Original({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className={TITLE}>
      {children} <ArrowUpRight size={13} aria-hidden className="inline align-[-1px] text-ink-muted" />
    </a>
  );
}

function Rows({ label, children }: { label: string; children: React.ReactNode[] }) {
  const [all, setAll] = useState(false);
  const rest = children.length - FIRST_ROWS;
  return (
    <div>
      <ul aria-label={label}>{all ? children : children.slice(0, FIRST_ROWS)}</ul>
      {rest > 0 && (
        <button type="button" onClick={() => setAll(!all)} aria-expanded={all}
          className="mt-3 text-meta font-medium text-ink-secondary underline underline-offset-2 hover:text-ink">
          {all ? "접기" : `나머지 ${rest.toLocaleString("ko-KR")}건 보기`}
        </button>
      )}
    </div>
  );
}

function NewsRow({ item }: { item: StockFeedNews }) {
  return (
    <li className={ROW} data-kind="news">
      <Original href={item.url}>{item.title}</Original>
      {item.headline !== item.title && <p className="mt-1 break-keep text-table leading-5 text-ink-secondary">{item.headline}</p>}
      <p className={META}>
        <span>{item.publisher}</span>
        <span aria-hidden>·</span>
        <time dateTime={item.published_at}>{stampText(item.published_at)}</time>
      </p>
    </li>
  );
}

function NoteRow({ item }: { item: StockFeedNote }) {
  const claim = claimOf(item.label);
  return (
    <li className={ROW} data-kind="note">
      <p className="break-keep text-body text-ink">
        {item.title}{" "}
        {item.chg_pct != null && <span className={`${signClass(item.chg_pct)} text-table`}>{fmtSignedPct(item.chg_pct)}</span>}
      </p>
      <p className={META}>
        <ClaimTag kind={claim.kind} />
        <span>장중 노트 ‘{item.headline}’</span>
        <span aria-hidden>·</span>
        <time dateTime={item.published_at}>{stampText(item.published_at)}</time>
        {claim.krx && <><span aria-hidden>·</span><span>KRX</span></>}
        {item.sources.map((source) => (
          <React.Fragment key={source.url}>
            <span aria-hidden>·</span>
            <a href={source.url} target="_blank" rel="noopener noreferrer" aria-label={`${source.publisher} 원문 · ${source.title}`}
              className="underline underline-offset-2 hover:text-ink">{source.publisher}</a>
          </React.Fragment>
        ))}
      </p>
    </li>
  );
}

function NewsCard({ news, onRetry }: { news: StockFeedNewsPart; onRetry: () => void }) {
  const kept = news.state === "ready" || news.state === "stale";
  return (
    <div className="card min-w-0 space-y-4" data-testid="stock-news-card" data-state={news.state}>
      <PanelHeader size="section" eyebrow="뉴스 · 장중 노트" title={kept ? newsHeading(news) : "이 종목이 나온 뉴스"} claim={kept ? "사실" : undefined} />
      {kept && (
        <DataState compact status={news.state === "stale" ? "delayed" : "confirmed"} statusLabel={news.state === "stale" ? "확인 지연" : "수집 중"}
          asOf={`${stampText(news.checked_at)}까지 확인`} source="편집팀 뉴스·장중 노트" />
      )}
      {news.state === "unavailable" && <ErrorState message="뉴스 보관본을 읽지 못했습니다" onRetry={onRetry} />}
      {news.state === "awaiting" && (
        <EmptyState title="뉴스를 아직 모으지 않았습니다" hint="첫 확인이 끝나면 이 종목이 제목에 나온 뉴스를 여기에 쌓습니다." />
      )}
      {kept && news.items.length === 0 && (
        <p className="break-keep text-body text-ink-secondary">
          {newsSpan(news)} 모은 뉴스 가운데 이 회사 이름이 제목에 있는 글이 없습니다. 본문에만 나온 기사는 세지 않습니다.
        </p>
      )}
      {kept && news.items.length > 0 && (
        <Rows label="이 종목이 나온 뉴스와 장중 노트">
          {news.items.map((item) => (item.kind === "news" ? <NewsRow key={item.id} item={item} /> : <NoteRow key={item.id} item={item} />))}
        </Rows>
      )}
    </div>
  );
}

function FilingRow({ filing, asOf }: { filing: StockFeedFiling; asOf: string }) {
  return (
    <li className={ROW} data-kind="filing">
      <Original href={filing.url}>{filing.title}</Original>
      {filing.detail && <p className="mt-1 break-keep text-table leading-5 text-ink-secondary [overflow-wrap:anywhere]">{filing.detail}</p>}
      <p className={META}>
        <time dateTime={filing.date}>{dayText(filing.date, asOf)}</time>
        <span aria-hidden>·</span>
        <span>{filing.type}</span>
        {filing.filer && <><span aria-hidden>·</span><span>제출 {filing.filer}</span></>}
        {filing.marks.map((mark) => (
          <span key={mark} className="rounded border border-edge-strong bg-raised px-1.5 text-ink-secondary">{mark}</span>
        ))}
      </p>
    </li>
  );
}

function FilingsCard({ filings, onRetry }: { filings: StockFeedFilingsPart; onRetry: () => void }) {
  const [withOwnership, setWithOwnership] = useState(false);
  if (!("filings" in filings)) {
    return (
      <div className="card min-w-0 space-y-4" data-testid="stock-filings-card" data-state={filings.state}>
        <PanelHeader size="section" eyebrow="공시" title="이 회사의 공시" />
        {filings.state === "awaiting"
          ? <EmptyState title="공시 목록을 아직 받지 않았습니다" hint="첫 저녁 회차가 끝나면 공시 목록을 여기에 보여 드립니다." />
          : <ErrorState message="공시 목록을 읽지 못했습니다" onRetry={onRetry} />}
      </div>
    );
  }
  const shown = filingsShown(filings.filings, withOwnership);
  const mixed = filings.filings.some((f) => f.ownership) && filings.filings.some((f) => !f.ownership);
  const choice = (label: string, value: boolean) => (
    <button type="button" aria-pressed={withOwnership === value} onClick={() => setWithOwnership(value)}
      className={`rounded-md border px-2.5 py-1 text-meta font-medium ${withOwnership === value ? "border-edge-strong bg-raised text-ink" : "border-transparent text-ink-secondary hover:text-ink"}`}>
      {label}
    </button>
  );
  return (
    <div className="card min-w-0 space-y-4" data-testid="stock-filings-card" data-state={filings.state}>
      <PanelHeader size="section" eyebrow={`공시 · ${filings.period}`} claim="사실"
        title={filings.sentence ?? `${filings.period} 접수된 공시가 없습니다`} chips={countChips(filings.counts)}
        actions={mixed ? <div role="group" aria-label="공시 종류">{choice("지분공시 제외", false)}{choice("전체", true)}</div> : undefined} />
      <DataState compact status="confirmed" asOf={`${dayText(filings.as_of, filings.as_of)} 접수분까지`} source="금융감독원 DART" cadence="거래일 저녁 갱신" />
      {shown.length > 0 && (
        <Rows key={String(withOwnership)} label="공시 목록">
          {shown.map((filing) => <FilingRow key={filing.id} filing={filing} asOf={filings.as_of} />)}
        </Rows>
      )}
    </div>
  );
}

export default function StockFeedSection({ ticker }: { ticker: string }) {
  const { currentData, error, isFetching, refetch } = useFetchInsightStockFeedQuery(ticker, { skip: !ticker });
  if (!currentData?.news || !currentData.filings) {
    const settled = !!error || (!!currentData && !isFetching);
    return (
      <section aria-label="뉴스와 공시" className="card min-w-0" data-testid="stock-feed">
        <PanelHeader size="section" title="뉴스 · 공시" />
        {settled ? <ErrorState message="뉴스와 공시를 불러오지 못했습니다" onRetry={refetch} /> : <LoadingState label="뉴스와 공시를 불러오는 중…" />}
      </section>
    );
  }
  return (
    <section aria-label="뉴스와 공시" aria-busy={isFetching} data-testid="stock-feed" data-state="ready" className="grid min-w-0 items-start gap-4 2xl:grid-cols-2">
      {!ticker.endsWith("0") && (
        <p className="min-w-0 break-keep text-body text-ink-secondary 2xl:col-span-2">우선주여서 같은 회사 보통주의 뉴스와 공시를 보여 줍니다.</p>
      )}
      <NewsCard news={currentData.news} onRetry={refetch} />
      <FilingsCard filings={currentData.filings} onRetry={refetch} />
      <div className="min-w-0 2xl:col-span-2">
        <MethodNote title="뉴스·공시를 모으는 방법">
          <p>뉴스는 이 사이트의 뉴스 편집본에서 회사 이름이 원문 제목이나 편집 제목에 있는 글만 고릅니다. 이름의 앞뒤가 다른 글자로 이어지면 다른 회사로 봅니다.</p>
          <p>세 글자 이하이거나 보통명사·그룹 이름과 같은 회사 이름은 다른 뜻과 헷갈릴 수 있어 연결하지 않는 경우가 있습니다. 그래서 빠진 뉴스가 있을 수 있습니다.</p>
          <p>스포츠단 경기 기사와, 증권사가 다른 종목에 의견을 낸 기사는 그 구단의 회사나 증권사에 연결하지 않습니다.</p>
          <p>장중 노트는 노트가 이 종목을 종목코드와 함께 다룬 경우에만 싣습니다. 뉴스와 노트는 30일 동안 보관합니다.</p>
          <p>‘이후 정정됨’과 ‘철회됨’은 DART가 원래 공시에 붙인 표시입니다. 지난 공시는 요일마다 나눠 다시 읽으므로 며칠 늦게 붙을 수 있습니다.</p>
          <p>공시는 DART에 접수된 제목을 그대로 보여 주며 내용이나 중요도를 판단하지 않습니다. 지분공시는 최근 20건, 다른 공시는 최근 100건까지 싣고, 종류별 건수는 카드에 적힌 기간 전체를 셉니다. 1년치를 다 받기 전에는 언제부터인지 적습니다.</p>
        </MethodNote>
      </div>
    </section>
  );
}
