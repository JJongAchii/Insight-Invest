import { Bookmark } from "lucide-react";
import Link from "next/link";

import type { InstitutionDocItem } from "@/state/api";

import { documentByline, formatKst, formatLabel } from "./format";

export default function DocumentRow({ item }: { item: InstitutionDocItem }) {
  return (
    <Link
      href={`/institutions/docs/${item.doc_id}`}
      data-testid="institution-row"
      className="flex flex-col gap-2 px-4 py-3.5 transition-colors hover:bg-raised/60 focus-visible:bg-raised/60 sm:flex-row sm:items-start sm:justify-between sm:gap-6"
    >
      <span className="min-w-0 flex-1">
        <span className="flex items-start gap-2">
          {!item.read && (
            <span
              aria-label="안 읽음"
              className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-primary-400"
            />
          )}
          <span
            data-testid="institution-row-title"
            className="min-w-0 break-words text-[15px] font-semibold leading-6 text-ink"
          >
            {item.title}
          </span>
        </span>
        <span
          data-testid="institution-row-byline"
          className="mt-0.5 block truncate text-sm text-ink-secondary"
        >
          {documentByline(item)}
        </span>
        {((item.topics?.length ?? 0) > 0 || item.korea === true) && (
          <span className="mt-2 flex flex-wrap gap-1.5" data-testid="institution-row-topics">
            {item.topics?.map((topic) => (
              <span key={topic.id} className="rounded-md border border-edge px-1.5 py-0.5 text-[11px] text-ink-secondary">
                {topic.name}
              </span>
            ))}
            {item.korea === true && (
              <span className="rounded-md border border-edge px-1.5 py-0.5 text-[11px] text-ink-secondary">
                한국 언급
              </span>
            )}
          </span>
        )}
      </span>
      <span className="flex shrink-0 items-center gap-2 text-xs text-ink-muted">
        {item.saved && <Bookmark size={14} aria-label="보관" className="text-primary-300" />}
        {item.backfill && (
          <span
            data-testid="institution-row-backfill"
            title="수집을 시작할 때 이미 올라와 있던 글"
            className="rounded-md border border-edge px-1.5 py-0.5 text-[10px]"
          >
            지난 글
          </span>
        )}
        <span className="rounded-md border border-edge px-1.5 py-0.5 font-mono text-[10px]">
          {formatLabel(item.format)}
        </span>
        {item.published_at && (
          <time
            data-testid="institution-row-published"
            className="num font-mono"
            dateTime={item.published_at}
            title="발행일"
          >
            발행 {formatKst(item.published_at, "monthday")}
          </time>
        )}
        {/* The list is ordered by first-seen time (the point-in-time key), so it shows that date. */}
        <time className="num font-mono" dateTime={item.first_seen_at} title="처음 본 날">
          {formatKst(item.first_seen_at, "date")}
        </time>
      </span>
    </Link>
  );
}
