import PageHeader from "@/components/ui/PageHeader";
import type { InstitutionStatusResponse } from "@/state/api";

import { formatKst } from "./format";

const SCREENS = [
  { key: "overview", label: "한눈에" },
  { key: "topics", label: "주제" },
  { key: "firms", label: "기관" },
  { key: "forecasts", label: "전망" },
  { key: "library", label: "자료" },
] as const;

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

function statusLine(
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
  const { total, ok, overdue, stopped, failed } = status.series;
  const line = `마지막 수집 ${formatKst(status.last_collected_at, "datetime")} · 시리즈 ${total} · 정상 ${ok} · 지연 ${overdue} · 멈춤 ${stopped}`;
  return { text: failed > 0 ? `${line} · 실패 ${failed}` : line, warning: false };
}

export default function InstitutionsHeader({
  status,
  statusFailed = false,
  active,
  actions,
}: {
  status?: InstitutionStatusResponse;
  statusFailed?: boolean;
  active: "library";
  actions?: React.ReactNode;
}) {
  const line = statusLine(status, statusFailed);
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        eyebrow="Institutional research"
        title="기관 리서치"
        description="미국 금융사가 정기적으로 내는 시황·전략·전망의 원문을 모아 찾고, 열고, 읽습니다."
        meta={
          <span
            data-testid="institutions-status"
            role={line.warning ? "status" : undefined}
            className={line.warning ? "normal-case tracking-normal text-warning" : undefined}
          >
            {line.text}
          </span>
        }
        actions={actions}
      />
      {/* Phones: five equal cells so the current screen is never scrolled out of view. */}
      <nav
        className="segmented-control grid w-full grid-cols-5 sm:flex sm:w-fit"
        aria-label="기관 리서치 화면"
      >
        {SCREENS.map((screen) =>
          screen.key === active ? (
            <button
              key={screen.key}
              type="button"
              aria-pressed="true"
              className="px-1 sm:px-4"
            >
              {screen.label}
            </button>
          ) : (
            <button
              key={screen.key}
              type="button"
              aria-pressed="false"
              aria-disabled="true"
              disabled
              title="2·3단계에서 열립니다"
              className="flex cursor-not-allowed flex-col items-center gap-0.5 px-1 opacity-60 sm:flex-row sm:gap-1.5 sm:px-4"
            >
              {screen.label}
              <span className="text-[10px] leading-none text-ink-muted">준비 중</span>
            </button>
          ),
        )}
      </nav>
    </div>
  );
}
