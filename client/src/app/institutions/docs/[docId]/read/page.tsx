"use client";

import { ArrowLeft, SearchX } from "lucide-react";
import Link from "next/link";
import { use, useEffect, useState } from "react";

import EmptyState from "@/components/ui/EmptyState";
import ErrorState from "@/components/ui/ErrorState";
import LoadingState from "@/components/ui/LoadingState";
import {
  useFetchInstitutionDocQuery,
  useFetchInstitutionTextQuery,
  useUpdateInstitutionReadStateMutation,
} from "@/state/api";

import { documentByline, isNotFound, textStatusMessage } from "../../../format";

const CHUNK = 10;

export default function InstitutionReaderPage({
  params,
}: PageProps<"/institutions/docs/[docId]/read">) {
  const { docId } = use(params);
  const [start, setStart] = useState(1);
  const { data: doc, error: docError } = useFetchInstitutionDocQuery(docId);
  const {
    data: text,
    isLoading,
    error,
    refetch,
  } = useFetchInstitutionTextQuery({ docId, start, count: CHUNK });
  const [updateRead] = useUpdateInstitutionReadStateMutation();

  useEffect(() => {
    if (doc && !doc.read) void updateRead({ docId, read: true });
  }, [doc, docId, updateRead]);

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [start]);

  const back = (
    <Link
      href={`/institutions/docs/${docId}`}
      className="inline-flex w-fit items-center gap-1.5 text-sm text-ink-secondary hover:text-ink"
    >
      <ArrowLeft size={15} aria-hidden /> 문서로 돌아가기
    </Link>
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
  return (
    <div className="flex flex-col gap-5 pb-20">
      {back}
      <header className="space-y-1">
        <h1 className="break-words text-xl font-semibold leading-8 text-ink">
          {doc?.title ?? "본문 읽기"}
        </h1>
        {doc && <p className="text-sm text-ink-secondary">{documentByline(doc)}</p>}
      </header>
      {isLoading || !text ? (
        <div className="card">
          <LoadingState label="본문을 불러오는 중..." />
        </div>
      ) : text.status !== "ok" ? (
        <div className="card" data-testid="reader-status">
          <p className="text-sm leading-6 text-ink-secondary">
            {textStatusMessage(text.status, text.error)}
          </p>
          <Link
            href={`/institutions/docs/${docId}`}
            className="mt-3 inline-block text-sm text-primary-300 hover:underline"
          >
            문서 화면에서 수집본 열기
          </Link>
        </div>
      ) : (
        <>
          <p className="num font-mono text-xs text-ink-muted">
            p. {start}–{end} / {total}
          </p>
          <div className="space-y-6">
            {text.pages.map((page) => (
              <section key={page.n} className="card space-y-2" data-testid="reader-page">
                <p className="num font-mono text-xs text-ink-muted">p. {page.n}</p>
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
              다음 10쪽
            </button>
          </nav>
        </>
      )}
    </div>
  );
}
