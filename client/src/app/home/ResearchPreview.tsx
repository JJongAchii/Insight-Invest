"use client";

import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { useFetchReadingLibraryQuery } from "@/state/api";
import Card from "@/components/ui/Card";
import ErrorState from "@/components/ui/ErrorState";
import LoadingState from "@/components/ui/LoadingState";
import styles from "./marketBriefing.module.css";

export default function ResearchPreview() {
  const { data, error, refetch } = useFetchReadingLibraryQuery();
  // Home shows research the institutions published; reference papers stay on their own shelf.
  const arrivals = (data?.arrivals ?? []).filter((p) => p.shelf === "institution");
  const items = arrivals.length
    ? arrivals.slice(0, 3).map((p) => ({
        id: p.id, title: p.title, meta: data?.sources.find((src) => src.id === p.source)?.name,
        date: p.issued, description: p.authors,
      }))
    : (data?.papers ?? []).filter((p) => p.shelf === "institution").slice(0, 3).map((p) => ({
        id: p.slug, title: p.title, meta: p.publisher, date: p.year, description: p.question,
      }));
  return <Card headingLevel={2} title={arrivals.length ? "연구 서재에 도착한 원문" : "연구 서재에서 읽을 원문"}
    action={<Link href="/research/library" className={styles.textLink}>서재 전체 <ArrowUpRight size={15} aria-hidden /></Link>}>
    {error ? <ErrorState message="연구 서재를 불러오지 못했습니다" onRetry={refetch} />
      : !data ? <LoadingState label="원문을 불러오는 중…" />
      : !items.length ? <p className="text-ink-muted">등록된 원문이 없습니다.</p>
      : <ul className={styles.researchList}>{items.map((item) => <li key={item.id}>
          <Link href={`/research/library?paper=${encodeURIComponent(item.id)}`} className={styles.researchLink}>
            <div className={styles.researchMeta}><span>{item.meta}</span><span>{item.date}</span></div>
            <h3>{item.title}<ArrowUpRight size={15} aria-hidden /></h3>
            {item.description && <p>{item.description}</p>}
          </Link>
        </li>)}</ul>}
  </Card>;
}
