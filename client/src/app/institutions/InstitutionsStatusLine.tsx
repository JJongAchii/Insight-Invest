"use client";

import { useFetchInstitutionsStatusQuery, type InstitutionStatusResponse } from "@/state/api";

import { formatKst } from "./format";
import StatusIcon from "@/components/info/StatusIcon";

// The poller writes its heartbeat every 10 minutes; every enabled series is asked at least once a
// day, so a collector record older than a day and a bit means the collector itself stopped.
const POLLER_STALE_MINUTES = 30;
const COLLECTOR_STALE_MINUTES = 26 * 60;

function minutesSince(iso: string): number {
  return (Date.now() - new Date(iso).getTime()) / 60_000;
}

function duration(minutes: number): string {
  return minutes < 120 ? `${Math.round(minutes)}분` : `${Math.round(minutes / 60)}시간`;
}

export function statusLine(
  status: InstitutionStatusResponse | undefined,
  failedToLoad: boolean,
): { text: string; warning: boolean } {
  if (failedToLoad) {
    return { text: "수집 상태를 불러오지 못했습니다. 1분 뒤 다시 확인합니다.", warning: true };
  }
  if (!status) return { text: "수집 상태 확인 중", warning: false };
  if (status.state === "awaiting" || !status.checked_at) {
    return { text: "화면용 정리를 기다리는 중입니다. 수집기는 10분마다 확인합니다.", warning: false };
  }
  const pollerAge = minutesSince(status.checked_at);
  if (pollerAge > POLLER_STALE_MINUTES) {
    return {
      text: `화면 정리가 ${duration(pollerAge)}째 멈춰 있습니다(마지막 정리 ${formatKst(status.checked_at, "datetime")}). 목록이 갱신되지 않을 수 있습니다.`,
      warning: true,
    };
  }
  if (status.last_collected_at) {
    const collectorAge = minutesSince(status.last_collected_at);
    if (collectorAge > COLLECTOR_STALE_MINUTES) {
      return {
        text: `수집기가 ${duration(collectorAge)}째 새로 확인한 기록이 없습니다(마지막 수집 ${formatKst(status.last_collected_at, "datetime")}).`,
        warning: true,
      };
    }
  }
  const { total, ok, overdue, stopped, failed, waiting = 0, unreadable = 0 } = status.series;
  const parts = [
    `마지막 수집 ${formatKst(status.last_collected_at, "datetime")}`,
    `시리즈 ${total}`,
    `정상 ${ok}`,
    `지연 ${overdue}`,
    `멈춤 ${stopped}`,
    ...(failed > 0 ? [`실패 ${failed}`] : []),
    ...(waiting > 0 ? [`대기 ${waiting}`] : []),
    ...(unreadable > 0 ? [`확인 불가 ${unreadable}`] : []),
  ];
  return { text: parts.join(" · "), warning: false };
}

/** The collection status, polled once a minute; the list, document and reader screens share it. */
export default function InstitutionsStatusLine() {
  const { data: status, isError } = useFetchInstitutionsStatusQuery(undefined, {
    pollingInterval: 60_000,
    refetchOnFocus: true,
  });
  const line = statusLine(status, isError);
  return (
    <span
      data-testid="institutions-status"
      role={line.warning ? "status" : undefined}
      className={line.warning ? "normal-case tracking-normal text-status-warn" : undefined}
    >
      {line.warning && <StatusIcon level="warn" size={12} inline />}
      {line.text}
    </span>
  );
}

/** The status line on its own, set like the page header's meta row (document and reader screens). */
export function InstitutionsStatusStrip() {
  return (
    <p className="text-[10px] uppercase tracking-[0.08em] text-ink-muted">
      <InstitutionsStatusLine />
    </p>
  );
}
