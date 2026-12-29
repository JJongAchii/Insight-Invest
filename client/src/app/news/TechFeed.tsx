"use client";

import { ArrowUpRight } from "lucide-react";
import { useCallback, useState } from "react";
import { useAcknowledgeTechFeedSeenMutation, useFetchTechFeedQuery, type TechPost } from "@/state/api";
import { checked, dayOf, refresh } from "../home/deskParts";
import { Days, clock, useVisit } from "./newsList";
import styles from "./news.module.css";

const monthDay = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric" });
const monthDayTime = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});
// Feeds are read every ten minutes.
const POLL = { ...refresh, pollingInterval: 600_000 };

function Post({ post, publisher, fresh }: { post: TechPost; publisher: string; fresh: boolean }) {
  return <li className={styles.post}>
    <time dateTime={post.received_at}>{clock.format(new Date(post.received_at))}</time>
    <span className={styles.tags}>
      {fresh && <span className={styles.fresh}><span className="sr-only">새 글</span></span>}
      <span>{publisher}</span>
      {dayOf(post.published_at) !== dayOf(post.received_at) &&
        <span className={styles.publisher}>{monthDay.format(new Date(post.published_at))} 발행</span>}
    </span>
    <a href={post.url} target="_blank" rel="noopener noreferrer">{post.title}</a>
    {post.summary && <p>{post.summary}</p>}
    <ArrowUpRight size={16} aria-hidden />
  </li>;
}

/** 테크 피드 탭: 기술 블로그와 커뮤니티의 새 글을 받은 순서로 둔다. 누르면 원문이 새 창으로 열린다. */
export default function TechFeed() {
  const { data, error, isLoading, refetch, fulfilledTimeStamp } = useFetchTechFeedQuery(undefined, POLL);
  const [acknowledge] = useAcknowledgeTechFeedSeenMutation();
  const [source, setSource] = useState("all");
  const items = data?.items ?? [];
  const sources = data?.sources ?? [];
  const record = useCallback((through: string) => acknowledge({ through }).unwrap(), [acknowledge]);
  const fresh = useVisit({ newest: items[0]?.received_at, seenThrough: data?.seen_through, readAt: fulfilledTimeStamp, record });

  const counts = sources.map(entry => ({ ...entry, count: items.filter(post => post.source === entry.id).length }))
    .filter(entry => entry.count > 0).sort((a, b) => b.count - a.count);
  // A source whose last post has aged out of the list falls back to everything.
  const active = counts.some(entry => entry.id === source) ? source : "all";
  const shown = active === "all" ? items : items.filter(post => post.source === active);
  const unseen = items.filter(post => fresh(post.received_at)).length;
  const stopped = sources.filter(entry => entry.stopped);

  return <section className={styles.feed} aria-label="테크 피드 목록">
    {data && <header className={styles.header}>
      <p className={styles.total}>최근 7일 {items.length}건{unseen > 0 && <span className={styles.count}>새 글 {unseen}건</span>}</p>
      {data.checked_at && checked(data.checked_at, !!error || data.state === "stale")}
    </header>}
    {stopped.length > 0 && <p className={styles.notice}>
      새 글을 받지 못하는 소스: {stopped.map(entry => `${entry.publisher}(${
        entry.last_success ? `${monthDayTime.format(new Date(entry.last_success))}부터` : "아직 받은 적 없음"})`).join(", ")}
    </p>}
    {counts.length > 1 && <div className={styles.topics} role="group" aria-label="테크 피드 소스">
      <button type="button" className="filter-chip" aria-pressed={active === "all"} onClick={() => setSource("all")}>전체 {items.length}</button>
      {counts.map(entry => <button type="button" className="filter-chip" key={entry.id}
        aria-pressed={active === entry.id} onClick={() => setSource(entry.id)}>{entry.publisher} {entry.count}</button>)}
    </div>}
    {items.length ? <Days items={shown} stamp={post => post.received_at}>{post => <Post key={post.url} post={post}
      publisher={sources.find(entry => entry.id === post.source)?.publisher ?? post.source}
      // When everything is new a dot on every row tells nothing apart; the count above says it.
      fresh={unseen < items.length && fresh(post.received_at)} />}</Days> : <p className={styles.empty}>
      {error ? <>테크 피드를 불러오지 못했습니다. <button type="button" onClick={() => refetch()}>다시 불러오기</button></>
        : isLoading ? "테크 피드를 불러오는 중입니다."
        : data?.checked_at ? "최근 7일 동안 받은 글이 없습니다."
        : "아직 받은 글이 없습니다. 새 글이 들어오면 여기에 표시됩니다."}
    </p>}
  </section>;
}
