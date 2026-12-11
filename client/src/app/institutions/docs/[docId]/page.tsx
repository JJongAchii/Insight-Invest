"use client";

import {
  ArrowLeft,
  BellRing,
  BookOpen,
  ExternalLink,
  FileArchive,
  Headphones,
  SearchX,
} from "lucide-react";
import Link from "next/link";
import { use } from "react";
import StatusIcon from "@/components/info/StatusIcon";

import EmptyState from "@/components/ui/EmptyState";
import ErrorState from "@/components/ui/ErrorState";
import LoadingState from "@/components/ui/LoadingState";
import { documentDate } from "@/lib/institutionsNotes.mjs";
import {
  useFetchInstitutionAlertsQuery,
  useFetchInstitutionArchiveLinkQuery,
  useFetchInstitutionDocQuery,
  useUpdateInstitutionReadStateMutation,
  useUpdateInstitutionSavedStateMutation,
  useUpdateInstitutionSeriesAlertMutation,
} from "@/state/api";

import AnalysisPanel from "../../AnalysisPanel";
import DocumentRow from "../../DocumentRow";
import {
  documentByline,
  formatBytes,
  formatKst,
  formatLabel,
  isNotFound,
  isWebFormat,
  textStatusMessage,
} from "../../format";
import { InstitutionsStatusStrip } from "../../InstitutionsStatusLine";

function archiveErrorMessage(error: unknown): string {
  const detail =
    typeof error === "object" && error !== null && "data" in error
      ? (error.data as { detail?: unknown } | undefined)?.detail
      : undefined;
  return typeof detail === "string" && detail
    ? detail
    : "수집본 링크를 받지 못했습니다. 잠시 뒤 다시 시도하세요.";
}

function BackLink() {
  return (
    <div className="flex flex-col gap-2">
      <Link
        href="/institutions"
        className="inline-flex w-fit items-center gap-1.5 text-sm text-ink-secondary hover:text-ink"
      >
        <ArrowLeft size={15} aria-hidden /> 자료 목록
      </Link>
      <InstitutionsStatusStrip />
    </div>
  );
}

export default function InstitutionDocumentPage({
  params,
}: PageProps<"/institutions/docs/[docId]">) {
  const { docId } = use(params);
  const { data: doc, isLoading, error, refetch } = useFetchInstitutionDocQuery(docId);
  // Articles and episodes are read as text here; their saved page is never opened in the app.
  const web = isWebFormat(doc?.format);
  const archiveAllowed = doc?.display === "full" && !web;
  // 서명 링크는 300초짜리 — 만료 전에 다시 받는다.
  const { data: archive, error: archiveError } = useFetchInstitutionArchiveLinkQuery(
    { docId },
    {
      skip: !archiveAllowed,
      pollingInterval: 240_000,
      // A cached link may be close to its 300-second expiry: fetch a fresh one on every visit.
      refetchOnMountOrArgChange: true,
      refetchOnFocus: true,
    },
  );
  const [updateRead] = useUpdateInstitutionReadStateMutation();
  const [updateSaved] = useUpdateInstitutionSavedStateMutation();
  const { data: alerts } = useFetchInstitutionAlertsQuery();
  const [updateSeriesAlert, { isLoading: savingFollow }] =
    useUpdateInstitutionSeriesAlertMutation();

  if (error) {
    return (
      <div className="flex flex-col gap-5 pb-20">
        <BackLink />
        <div className="card">
          {isNotFound(error) ? (
            <EmptyState
              icon={<SearchX size={28} />}
              title="이 자료를 찾지 못했습니다. 목록에서 다시 골라 주세요."
              hint={
                <Link href="/institutions" className="text-ink underline underline-offset-4">
                  자료 목록으로
                </Link>
              }
            />
          ) : (
            <ErrorState
              message="자료를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요."
              onRetry={refetch}
            />
          )}
        </div>
      </div>
    );
  }
  if (isLoading || !doc) {
    return (
      <div className="flex flex-col gap-5 pb-20">
        <BackLink />
        <div className="card">
          <LoadingState label="자료를 불러오는 중..." />
        </div>
      </div>
    );
  }

  const markRead = () => {
    if (!doc.read) void updateRead({ docId, read: true });
  };
  const readable = doc.display === "full";
  const following = alerts?.series.includes(doc.series_id) ?? false;
  const primary = (kind: "original" | "archive" | "reader") =>
    (web ? kind === "reader" : doc.open_default === kind) ? "btn-primary" : "btn-secondary";

  return (
    <div className="flex flex-col gap-5 pb-20">
      <BackLink />
      <article className="card space-y-4">
        <header className="space-y-1">
          <h1
            data-testid="institution-doc-title"
            className="break-words text-xl font-semibold leading-8 text-ink"
          >
            {doc.title}
          </h1>
          <p className="text-sm text-ink-secondary">{documentByline(doc)}</p>
          <p className="flex flex-wrap gap-x-2 text-meta text-ink-muted">
            <span>
              처음 본 시각{" "}
              <time className="num" dateTime={doc.first_seen_at}>
                {formatKst(doc.first_seen_at, "full")}
              </time>
            </span>
            {doc.issue_date && (
              <span>
                · 호 날짜{" "}
                <time className="num" dateTime={doc.issue_date}>
                  {formatKst(doc.issue_date, "date")}
                </time>
              </span>
            )}
            {doc.published_at && (
              <span data-testid="institution-doc-published">
                · 발행{" "}
                <time className="num" dateTime={doc.published_at}>
                  {formatKst(doc.published_at, "full")}
                </time>
              </span>
            )}
            <span>
              · {formatLabel(doc.format)}
              {doc.pages && !web ? ` · ${doc.pages}쪽` : ""}
            </span>
          </p>
        </header>
        <div className="flex flex-wrap gap-2">
          {doc.url && (
            <a
              href={doc.url}
              target="_blank"
              rel="noopener noreferrer"
              onClick={markRead}
              data-testid="open-original"
              className={`${primary("original")} inline-flex items-center gap-1.5`}
            >
              <ExternalLink size={15} aria-hidden /> 원문
            </a>
          )}
          {archiveAllowed &&
            (archive?.url && !archiveError ? (
              <a
                href={archive.url}
                target="_blank"
                rel="noopener noreferrer"
                onClick={markRead}
                data-testid="open-archive"
                className={`${primary("archive")} inline-flex items-center gap-1.5`}
              >
                <FileArchive size={15} aria-hidden /> 수집본
              </a>
            ) : (
              <button type="button" disabled className="btn-secondary inline-flex items-center gap-1.5">
                <FileArchive size={15} aria-hidden /> {archiveError ? "수집본 열 수 없음" : "수집본 준비 중…"}
              </button>
            ))}
        </div>
        {archiveAllowed && archiveError && (
          <p data-testid="archive-error" className="text-sm text-status-warn">
            <StatusIcon level="warn" inline />
            {archiveErrorMessage(archiveError)}
          </p>
        )}
        {doc.original_note && (
          <p data-testid="original-note" className="text-sm text-ink-secondary">
            {doc.original_note}
          </p>
        )}
        {doc.format === "podcast" && doc.media_url && (
          <div className="space-y-2">
            {/* preload="none": nothing is fetched from the host until the reader presses play. */}
            <audio
              controls
              preload="none"
              src={doc.media_url}
              className="w-full"
              data-testid="episode-audio"
            >
              이 브라우저는 음성 재생을 지원하지 않습니다.
            </audio>
            <a
              href={doc.media_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex w-fit items-center gap-1.5 text-sm text-ink underline underline-offset-4"
            >
              <Headphones size={15} aria-hidden /> 음성 파일 열기
            </a>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2 border-t border-edge pt-4">
          {readable && (
            <Link
              href={`/institutions/docs/${docId}/read`}
              className={`${primary("reader")} inline-flex items-center gap-1.5`}
              data-testid="open-reader"
            >
              <BookOpen size={15} aria-hidden /> 본문 읽기
            </Link>
          )}
          <button
            type="button"
            className="btn-ghost"
            aria-pressed={doc.read}
            onClick={() => void updateRead({ docId, read: !doc.read })}
          >
            {doc.read ? "읽음 표시 해제" : "읽음으로 표시"}
          </button>
          <button
            type="button"
            className="btn-ghost"
            aria-pressed={doc.saved}
            onClick={() => void updateSaved({ docId, saved: !doc.saved })}
          >
            {doc.saved ? "보관 해제" : "보관"}
          </button>
          <button
            type="button"
            className={`${following ? "btn-secondary" : "btn-ghost"} inline-flex items-center gap-1.5`}
            aria-pressed={following}
            disabled={!alerts || savingFollow}
            onClick={() =>
              void updateSeriesAlert({ seriesId: doc.series_id, enabled: !following })
            }
          >
            <BellRing size={15} aria-hidden className={following ? "text-ink" : undefined} />
            이 시리즈 새 호 알림
            {/* The state in words; aria-pressed already tells it to screen readers. */}
            {following && (
              <span
                aria-hidden
                className="rounded-md border border-edge-strong px-1.5 py-0.5 text-meta font-semibold text-ink"
              >
                켜짐
              </span>
            )}
          </button>
        </div>
        {readable && doc.text_status !== "ok" && (
          <p className="text-meta leading-5 text-ink-muted">
            {textStatusMessage(doc.text_status, doc.text_error, doc.format)}
          </p>
        )}
      </article>

      {readable && (
        <AnalysisPanel
          docId={docId}
          source={{
            docId,
            format: doc.format,
            url: doc.url || null,
            // The reader shows extracted text only; without it a page note opens the original.
            reader: doc.text_status === "ok",
            date: documentDate(doc),
          }}
        />
      )}

      <section className="card space-y-3" aria-labelledby="institution-revisions">
        <h2 id="institution-revisions" className="text-sm font-semibold text-ink">
          받은 판
        </h2>
        <ul className="space-y-1.5 text-sm text-ink-secondary">
          {doc.revisions.map((revision) => (
            <li key={revision.sha256} className="flex flex-wrap justify-between gap-2">
              <time className="num" dateTime={revision.seen_at}>
                {formatKst(revision.seen_at, "full")}
              </time>
              <span className="num text-meta text-ink-muted">
                {formatBytes(revision.bytes)}
              </span>
            </li>
          ))}
        </ul>
      </section>

      <section className="space-y-3" aria-labelledby="institution-previous">
        <h2 id="institution-previous" className="text-sm font-semibold text-ink">
          같은 시리즈의 이전 호
        </h2>
        {doc.previous.length ? (
          <div className="divide-y divide-edge overflow-hidden rounded-2xl border border-edge bg-surface">
            {doc.previous.map((item) => (
              <DocumentRow key={item.doc_id} item={item} />
            ))}
          </div>
        ) : (
          <p className="text-sm text-ink-muted">
            이전 호가 아직 없습니다. 수집을 시작한 2026-11-27 이후의 호만 쌓입니다.
          </p>
        )}
      </section>
    </div>
  );
}
