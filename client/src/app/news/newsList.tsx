import { useEffect, useRef, useState } from "react";
import { dayOf } from "../home/deskParts";
import styles from "./news.module.css";

/* 뉴스 화면의 두 탭이 함께 쓰는 것: 날짜별 묶음과 방문 기록. */

export const clock = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
export const monthDayTime = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});
const longDay = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric", weekday: "long" });

/** 날짜 제목 아래 묶은 목록. items는 stamp의 최신순이고, children이 한 줄(li)을 그린다. */
export function Days<T>({ items, stamp, children }: {
  items: T[]; stamp: (item: T) => string; children: (item: T) => React.ReactNode;
}) {
  const today = dayOf(new Date());
  const yesterday = dayOf(new Date(Date.parse(`${today}T00:00:00+09:00`) - 12 * 60 * 60_000));
  const days = new Map<string, T[]>();
  for (const item of items) {
    const day = dayOf(stamp(item));
    const rows = days.get(day);
    if (rows) rows.push(item);
    else days.set(day, [item]);
  }
  return [...days].map(([day, rows]) => <section key={day} aria-labelledby={`news-day-${day}`}>
    <h2 className={styles.day} id={`news-day-${day}`}>
      {day === today ? "오늘 · " : day === yesterday ? "어제 · " : ""}{longDay.format(new Date(stamp(rows[0])))}
      <span>{rows.length}건</span>
    </h2>
    <ul className={styles.list}>{rows.map(children)}</ul>
  </section>);
}

/**
 * 화면에 나온 가장 최신 글까지 본 것으로 한 번 기록하고, 이번 방문을 시작할 때 못 본 글이었는지 답하는 함수를 돌려준다.
 * record는 렌더마다 바뀌지 않아야 한다. 기록에 실패하면 목록을 다음에 읽을 때(readAt) 다시 시도한다.
 */
export function useVisit({ newest, seenThrough, readAt, record }: {
  newest: string | undefined;
  /** 아직 읽지 못했으면 undefined, 본 적이 없으면 null. */
  seenThrough: string | null | undefined;
  readAt: number | undefined;
  record: (through: string) => Promise<unknown>;
}) {
  const recorded = useRef<string | undefined>(undefined);
  // What was unseen when this visit began stays marked while it is being read.
  const [seenAtEntry, setSeenAtEntry] = useState<string | null | undefined>(undefined);
  if (seenThrough !== undefined && seenAtEntry === undefined) setSeenAtEntry(seenThrough);
  useEffect(() => {
    if (!newest || recorded.current === newest) return;
    if (seenThrough && Date.parse(newest) <= Date.parse(seenThrough)) return;
    recorded.current = newest;
    record(newest).catch(() => { recorded.current = undefined; });
  }, [record, newest, seenThrough, readAt]);
  return (stamp: string) => seenAtEntry !== undefined &&
    (seenAtEntry === null || Date.parse(stamp) > Date.parse(seenAtEntry));
}
