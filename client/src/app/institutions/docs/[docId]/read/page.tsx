"use client";

import { ArrowLeft, SearchX } from "lucide-react";
import Link from "next/link";
import { use, useEffect, useState } from "react";

import EmptyState from "@/components/ui/EmptyState";
import ErrorState from "@/components/ui/ErrorState";
import LoadingState from "@/components/ui/LoadingState";
import { chunkStart, readerPage } from "@/lib/institutionsNotes.mjs";
import {
  useFetchInstitutionDocQuery,
  useFetchInstitutionTextQuery,
  useUpdateInstitutionReadStateMutation,
} from "@/state/api";

import {
  documentByline,
  isNotFound,
  isWebFormat,
  partLabel,
  textStatusMessage,
} from "../../../format";
import { InstitutionsStatusStrip } from "../../../InstitutionsStatusLine";

const CHUNK = 10;
/** How long a page opened from a page note stays outlined. */
const MARK_MS = 2400;

export default function InstitutionReaderPage({
  params,
  searchParams,
}: PageProps<"/institutions/docs/[docId]/read">) {
  const { docId } = use(params);
  // ?page=N from a page note opens the chunk that holds the page and scrolls to it (spec 2026-12-10 §3).
  const requested = readerPage(use(searchParams).page);
  const [start, setStart] = useState(() => chunkStart(requested, CHUNK));
  const [target, setTarget] = useState(requested);
  const [marked, setMarked] = useState<number | null>(null);
  const { data: doc, error: docError } = useFetchInstitutionDocQuery(docId);
  const {
    data: text,
    isLoading,
    error,
    refetch,
  } = useFetchInstitutionTextQuery({ docId, start, count: CHUNK });
  const [updateRead] = useUpdateInstitutionReadStateMutation();

  // Opening the reader counts as reading only when there was text to read.
  const textOk = text?.status === "ok";
  useEffect(() => {
    if (doc && !doc.read && textOk) void updateRead({ docId, read: true });
  }, [doc, docId, textOk, updateRead]);

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [start]);

  // Once the requested page's chunk is on screen (the pages show when both the document and its text are in),
  // scroll to the page and outline it for a moment. A page past the end of the text opens page 1.
  useEffect(() => {
    if (target === null || !doc || text?.status !== "ok" || text.start !== start) return;
    if (target > text.total_pages) {
      setTarget(null);
      setStart(1);
      return;
    }
    const section = document.getElementById(`page-${target}`);
    if (!section) return;
    section.scrollIntoView({ block: "start" });
    setMarked(target);
    setTarget(null);
  }, [target, doc, text, start]);

  useEffect(() => {
    if (marked === null) return;
    const timer = window.setTimeout(() => setMarked(null), MARK_MS);
    return () => window.clearTimeout(timer);
  }, [marked]);

  const back = (
    <div className="flex flex-col gap-2">
      <Link
        href={`/institutions/docs/${docId}`}
        className="inline-flex w-fit items-center gap-1.5 text-sm text-ink-secondary hover:text-ink"
      >
        <ArrowLeft size={15} aria-hidden /> 문서로 돌아가기
      </Link>
      <InstitutionsStatusStrip />
    </div>
  );

  if (docError || error) {
    const notFound = isNotFound(docError ?? error);
    return (
      <div className="flex flex-col gap-5 pb-20">
        {back}
        <div className="card">
          {notFound ? (
            <EmptyState
              icon={<SearchX size={28} />}
              title="이 자료를 찾지 못했습니다. 목록에서 다시 골라 주세요."
              hint={
                <Link href="/institutions" className="text-primary-300 hover:underline">
                  자료 목록으로
                </Link>
              }
            />
          ) : (
            <ErrorState
              message="본문을 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요."
              onRetry={refetch}
            />
          )}
        </div>
      </div>
    );
  }

  const total = text?.total_pages ?? 0;
  const end = Math.min(start + CHUNK - 1, total);
  const unit = partLabel(doc?.format);
  const web = isWebFormat(doc?.format);
  return (
    <div className="flex flex-col gap-5 pb-20">
      {back}
      <header className="space-y-1">
        <h1 className="break-words text-xl font-semibold leading-8 text-ink">
          {doc?.title ?? "본문 읽기"}
        </h1>
        {doc && <p className="text-sm text-ink-secondary">{documentByline(doc)}</p>}
      </header>
      {isLoading || !text || !doc ? (
        <div className="card">
          <LoadingState label="본문을 불러오는 중..." />
        </div>
      ) : text.status !== "ok" ? (
        <div className="card" data-testid="reader-status">
          <p className="text-sm leading-6 text-ink-secondary">
            {textStatusMessage(text.status, text.error, doc.format)}
          </p>
          <Link
            href={`/institutions/docs/${docId}`}
            className="mt-3 inline-block text-sm text-primary-300 hover:underline"
          >
            {web ? "문서 화면에서 원문 열기" : "문서 화면에서 수집본 열기"}
          </Link>
        </div>
      ) : (
        <>
          <p className="num font-mono text-xs text-ink-muted">
            {unit} {start}–{end} / {total}
          </p>
          {text.source_pages > total && (
            <p data-testid="reader-truncated" className="text-sm text-ink-secondary">
              원문 {text.source_pages}쪽 가운데 앞 {total}쪽만 뽑았습니다.
            </p>
          )}
          <div className="space-y-6">
            {text.pages.map((page) => (
              <section
                key={page.n}
                id={`page-${page.n}`}
                className={`card scroll-mt-28 space-y-2 ${marked === page.n ? "ring-2 ring-primary-400" : ""}`}
                data-testid="reader-page"
                data-marked={marked === page.n ? "true" : undefined}
              >
                <p className="num font-mono text-xs text-ink-muted">
                  {unit} {page.n}
                </p>
                <div className="whitespace-pre-wrap break-words text-[15px] leading-7 text-ink">
                  {page.text || "(이 쪽에는 뽑을 수 있는 글자가 없습니다)"}
                </div>
              </section>
            ))}
          </div>
          <nav className="flex items-center justify-between gap-3" aria-label="본문 쪽 이동">
            <button
              type="button"
              className="btn-secondary"
              disabled={start === 1}
              onClick={() => setStart(1)}
            >
              처음으로
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={start + CHUNK > total}
              onClick={() => setStart(start + CHUNK)}
            >
              {web ? "다음 10부분" : "다음 10쪽"}
            </button>
          </nav>
        </>
      )}
    </div>
  );
}
